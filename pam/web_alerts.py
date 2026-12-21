"""Alerts that also look outside: "this already exists on the web".

The agent loop (agent.py) asks "have *you* done this before?" by searching your
memory. With PAM_WEB_ALERTS=1 it also asks "has *someone* done this before?":

  1. Query    the local model turns what you're working on into a short, generic
              search query (no names, paths, repos, people or secrets), or says
              it isn't something to search for. A second, rule-based pass strips
              anything that still looks private (paths, URLs, emails, hashes, keys).
  2. Search   that query goes to your own SearXNG (web.py). Nothing else leaves.
  3. Judge    the local model reads the results and decides whether one of them is
              genuinely the same thing (a library, tool, article or answer that
              covers this task), with a 0-1 score.
  4. Act      strong enough and no web pop-up recently -> shown, on its own or
              together with the "you did this before" pop-up for the same event.

It is rate-limited twice: at most PAM_WEB_ALERT_MAX_PER_HOUR searches an hour,
and at most one web pop-up per PAM_WEB_ALERT_COOLDOWN_MIN minutes. Every attempt
is logged in `web_suggestions`; web pages are never saved to your memory.
"""

import logging
import re
from dataclasses import dataclass

import psycopg
from pydantic import BaseModel, Field

from pam import config, llm, web

log = logging.getLogger("pam.web_alerts")

QUERY_SYSTEM = """You turn what one person is working on into a web search, to check whether
someone else has already built or written about the same thing.

Write a short, GENERIC query, 3 to 8 words, about the technical task or topic:
a library, error, technique, tool or concept. Use general words only.
Never include: names of people, companies or private projects, repo or file names,
paths, URLs, emails, hostnames, IDs, numbers from their data, keys or anything
that looks personal or confidential.

searchable=false when there is no clear technical task to look up (personal notes,
chat, admin, finance, health, a generic page), or when it can't be described
without private details.
Answer with JSON only."""

JUDGE_SYSTEM = """You help one person notice when what they are working on ALREADY EXISTS elsewhere:
an existing library, tool, guide, answer or article that does or explains the same thing,
so they can reuse it instead of starting from scratch.

You see what they are working on NOW and a numbered list of web search results.
useful=true only if one result is about the same specific task and would save them time.
Generic or loosely related results are not useful.
pick: the number of the best result (1-based), or 0 if none.
score: 0.0 to 1.0, how clearly that result covers their task (0.8+ = clearly the same thing).
reason: one short sentence addressed to the person that names the resource, never its number, e.g.
"pgvector's docs already cover tuning ef_search for HNSW recall."
Answer with JSON only."""


class Query(BaseModel):
    searchable: bool
    query: str = Field(default="", max_length=120)


class WebVerdict(BaseModel):
    useful: bool
    pick: int = Field(ge=0, le=10)
    score: float = Field(ge=0.0, le=1.0)
    reason: str = Field(max_length=300)


@dataclass
class WebAlert:
    id: int | None
    decision: str              # notify | drop | skip
    why: str
    query: str | None = None
    hit: web.WebResult | None = None
    verdict: WebVerdict | None = None


def enabled() -> bool:
    return config.WEB_ALERTS and web.enabled()


# --- 1. Query ------------------------------------------------------------------

_PRIVATE = [
    re.compile(r"\S+@\S+"),                                   # emails
    re.compile(r"\b\w+://\S+"),                               # URLs
    re.compile(r"(?:~|\.{0,2})/\S+|\S+/\S+"),                 # paths, owner/repo
    re.compile(r"\b[0-9a-f]{7,}\b", re.I),                    # hashes, ids
    re.compile(r"\b\S*\d{4,}\S*\b"),                          # long numbers, tokens with numbers
    re.compile(r"\b(?:xox[a-z]-|sk-|ghp_|AKIA)\S*", re.I),    # key prefixes
    re.compile(r"\[REDACTED\]"),
    re.compile(r"\S+\.(?:py|js|ts|tsx|go|rs|md|txt|json|ya?ml|toml|sql|sh|env|local|internal)\b", re.I),
]


def clean_query(q: str, max_words: int = 8) -> str:
    """Drop anything that still looks private, keep plain words. '' if nothing useful is left."""
    for pat in _PRIVATE:
        q = pat.sub(" ", q)
    words = [w for w in re.sub(r"[^\w\s+#.-]", " ", q).split() if len(w) > 1 or w.isalnum()]
    words = [w.strip(".-") for w in words if w.strip(".-")]
    return " ".join(words[:max_words]) if len(words) >= 2 else ""


def make_query(title: str | None, text: str, source: str, model: str | None = None) -> str:
    """A generic, cleaned search query for this work, or '' when it shouldn't be searched."""
    user = f"Source: {source}\nTitle: {title or '(untitled)'}\nText: {text[:1200]}"
    q, _ = llm.ask(QUERY_SYSTEM, user, Query, model, max_tokens=200, kind="web_query")
    return clean_query(q.query) if q.searchable else ""


# --- 3. Judge ------------------------------------------------------------------

def judge(title: str | None, text: str, hits: list[web.WebResult],
          model: str | None = None) -> WebVerdict:
    listing = "\n".join(f"{i}. {h.title} ({h.domain})\n   {h.snippet[:300]}" for i, h in enumerate(hits, 1))
    user = f"NOW: {title or '(untitled)'}\n{text[:config.COMPRESS_JUDGE_CHARS]}\n\n---\n\nWEB RESULTS:\n{listing}"
    verdict, _ = llm.ask(JUDGE_SYSTEM, user, WebVerdict, model, max_tokens=300, kind="web_judge")
    if verdict.pick > len(hits):
        verdict.pick, verdict.useful = 0, False
    return verdict


# --- rate limits and records ---------------------------------------------------

def searches_last_hour(conn: psycopg.Connection) -> int:
    return conn.execute("SELECT count(*) FROM web_suggestions WHERE query IS NOT NULL "
                        "AND created_at > now() - interval '1 hour'").fetchone()[0]


def recently_shown(conn: psycopg.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM web_suggestions WHERE decision = 'notify' "
        "AND created_at > now() - make_interval(secs => %s) LIMIT 1",
        (config.WEB_ALERT_COOLDOWN_MIN * 60,)).fetchone() is not None


def already_shown(conn: psycopg.Connection, url: str) -> bool:
    return conn.execute("SELECT 1 FROM web_suggestions WHERE decision = 'notify' AND url = %s LIMIT 1",
                        (url,)).fetchone() is not None


def record(conn, event_id: int, alert: WebAlert) -> int:
    h, v = alert.hit, alert.verdict
    return conn.execute(
        """INSERT INTO web_suggestions (event_id, query, url, title, score, reason, decision, why)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (event_id, alert.query, h.url if h else None, h.title if h else None,
         v.score if v else None, v.reason if v else None, alert.decision, alert.why),
    ).fetchone()[0]


# --- the step ------------------------------------------------------------------

def check(conn: psycopg.Connection, event_id: int, source: str, title: str | None, text: str,
          search=None, model: str | None = None) -> WebAlert:
    """Run steps 1-3 for one event and decide. Never raises: a web problem must not break the agent.

    search: replaceable in tests (defaults to web.search).
    """
    if not enabled():
        return WebAlert(None, "skip", "web alerts are off")
    if source not in config.WEB_ALERT_SOURCES:
        return WebAlert(None, "skip", f"web alerts don't look at {source} items")
    if searches_last_hour(conn) >= config.WEB_ALERT_MAX_PER_HOUR:
        return WebAlert(None, "skip", f"already {config.WEB_ALERT_MAX_PER_HOUR} web searches this hour")
    search = search or web.search
    alert = WebAlert(None, "drop", "")
    try:
        alert.query = make_query(title, text, source, model)
        if not alert.query:
            alert.why = "nothing generic to search for"
        elif not (hits := search(alert.query, config.WEB_RESULTS)):
            alert.why = "the web search found nothing"
        else:
            alert.verdict = judge(title, text, hits, model)
            v = alert.verdict
            alert.hit = hits[v.pick - 1] if v.pick else None
            if not v.useful or alert.hit is None or v.score < config.WEB_ALERT_SCORE:
                alert.why = f"no web result close enough (score {v.score:.2f})"
            elif already_shown(conn, alert.hit.url):
                alert.why = "that page was shown before"
            elif recently_shown(conn):
                alert.why = f"a web pop-up was shown in the last {config.WEB_ALERT_COOLDOWN_MIN:.0f} min"
            else:
                alert.decision, alert.why = "notify", f"strong web match (score {v.score:.2f})"
    except web.WebSearchError as e:
        alert.why = f"web search failed: {e}"
    except Exception as e:  # the local model or the database; log and move on
        log.warning("web alert check failed for event #%s: %s", event_id, e)
        alert.why = f"failed: {type(e).__name__}"
    alert.query = alert.query or None
    try:
        alert.id = record(conn, event_id, alert)
    except Exception:
        log.exception("could not record web alert for event #%s", event_id)
    log.info("event #%s web -> %s (%s) query=%r", event_id, alert.decision, alert.why, alert.query)
    return alert
