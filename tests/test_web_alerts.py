"""Web alerts: "this already exists on the web", next to "you did this before".

The model calls are scripted here; one test at the end uses the real model.
"""

from datetime import datetime, timezone

import pytest

from pam import agent, config, events, notify, web, web_alerts

COMMIT = ("git", None, "commit in pam: add retry with exponential backoff to the http client",
          "Retry failed HTTP requests with exponential backoff and jitter; give up after 5 attempts. "
          "Changed: pam/sources/post.py " * 3)
HITS = [web.WebResult("Tenacity: retrying library for Python", "https://tenacity.readthedocs.io/",
                      "Retry with exponential backoff, jitter and stop conditions.", ["brave"]),
        web.WebResult("Retry pattern", "https://learn.example.com/retry", "Cloud design patterns.", ["bing"])]


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(config, "SEARXNG_URL", "http://127.0.0.1:8888")
    monkeypatch.setattr(config, "WEB_ALERTS", True)
    monkeypatch.setattr(config, "WEB_ALERT_SOURCES", {"git", "file"})


@pytest.fixture
def model(monkeypatch):
    """Script the two model calls: the query, then the verdict."""
    state = {"query": web_alerts.Query(searchable=True, query="python http retry exponential backoff"),
             "verdict": web_alerts.WebVerdict(useful=True, pick=1, score=0.9,
                                              reason="Tenacity already does retries with backoff and jitter.")}

    def ask(system, user, schema, model=None, **kw):
        return (state["query"] if schema is web_alerts.Query else state["verdict"]), 0.1
    monkeypatch.setattr(web_alerts.llm, "ask", ask)
    return state


def store(conn, item=COMMIT):
    r = events.store_event(conn, item[0], item[1], item[2], item[3])
    assert r.status == "stored"
    return r.id


def searcher(hits=HITS):
    seen = []

    def search(q, limit):
        seen.append(q)
        return hits
    return search, seen


def test_clean_query_drops_private_bits():
    q = web_alerts.clean_query("fix acme-corp/billing-api retry in src/http/client.py for bob@acme.com "
                               "https://intra.acme.local/x deadbeefcafe [REDACTED] ghp_abc123 exponential backoff")
    assert q.split() == ["fix", "retry", "in", "for", "exponential", "backoff"]
    assert web_alerts.clean_query("~/secret/notes.md") == ""
    assert len(web_alerts.clean_query("a b c d e f g h i j k l").split()) == 8


def test_web_alert_notifies_and_records(clean_db, on, model):
    search, seen = searcher()
    eid = store(clean_db)
    a = web_alerts.check(clean_db, eid, *COMMIT[:1], COMMIT[2], COMMIT[3], search=search)
    assert a.decision == "notify" and a.hit.url == "https://tenacity.readthedocs.io/"
    assert seen == ["python http retry exponential backoff"]
    row = clean_db.execute("SELECT query, url, decision FROM web_suggestions WHERE id = %s", (a.id,)).fetchone()
    assert row == ("python http retry exponential backoff", "https://tenacity.readthedocs.io/", "notify")


def test_same_page_and_cooldown_are_not_shown_again(clean_db, on, model, monkeypatch):
    search, _ = searcher()
    first = web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=search)
    again = web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=search)
    assert first.decision == "notify" and again.decision == "drop" and "shown before" in again.why
    other, _ = searcher([HITS[1]])
    later = web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=other)
    assert later.decision == "drop" and "last 60 min" in later.why


def test_rate_limit_and_sources(clean_db, on, model, monkeypatch):
    search, seen = searcher([])
    monkeypatch.setattr(config, "WEB_ALERT_MAX_PER_HOUR", 2)
    for _ in range(3):
        a = web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=search)
    assert len(seen) == 2 and a.decision == "skip" and "2 web searches" in a.why
    assert web_alerts.check(clean_db, 1, "browser", "t", "x").decision == "skip"   # pages: not by default


def test_nothing_private_or_generic_means_no_search(clean_db, on, model):
    model["query"] = web_alerts.Query(searchable=False, query="")
    search, seen = searcher()
    a = web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=search)
    assert a.decision == "drop" and seen == [] and a.query is None


def test_weak_match_and_failures_drop_quietly(clean_db, on, model):
    model["verdict"] = web_alerts.WebVerdict(useful=True, pick=2, score=0.4, reason="loosely related")
    search, _ = searcher()
    assert web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=search).decision == "drop"
    model["verdict"] = web_alerts.WebVerdict(useful=True, pick=9, score=0.95, reason="out of range")
    assert web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=search).decision == "drop"

    def down(q, limit):
        raise web.WebSearchError("can't reach SearXNG")
    a = web_alerts.check(clean_db, store(clean_db), "git", COMMIT[2], COMMIT[3], search=down)
    assert a.decision == "drop" and "can't reach" in a.why and a.id


def test_off_by_default(clean_db, monkeypatch):
    monkeypatch.setattr(config, "WEB_ALERTS", False)
    assert not web_alerts.enabled()
    assert web_alerts.check(clean_db, 1, "git", "t", "x").decision == "skip"


# --- the agent shows memory, web or both ----------------------------------------

@pytest.fixture
def popups(monkeypatch):
    shown = {"memory": [], "web": []}
    monkeypatch.setattr(notify, "suggestion", lambda *a, **k: shown["memory"].append((a, k)))
    monkeypatch.setattr(notify, "web_suggestion", lambda *a, **k: shown["web"].append(a))
    return shown


def test_agent_web_only_popup_when_memory_has_nothing(clean_db, on, model, popups, monkeypatch):
    monkeypatch.setattr(web, "search", lambda q, limit: HITS)
    out = agent.process_event(clean_db, store(clean_db))
    assert out.decision == "drop" and out.web.decision == "notify"
    assert popups["memory"] == [] and popups["web"][0][1] == "https://tenacity.readthedocs.io/"


def test_agent_combines_memory_and_web_in_one_popup(clean_db, on, model, popups, monkeypatch):
    monkeypatch.setattr(web, "search", lambda q, limit: HITS)
    past_id = store(clean_db, ("browser", "https://example.com/old", "My old retry helper",
                               "A small helper that retries HTTP calls with a growing delay between attempts. " * 4))
    past = agent.Candidate(past_id, "https://example.com/old", "My old retry helper", "x",
                           datetime(2026, 11, 1, tzinfo=timezone.utc), 0.8)
    monkeypatch.setattr(agent, "retrieve", lambda conn, e, m=None: [past])
    from pam import judge

    monkeypatch.setattr(agent, "judge_best", lambda e, c: (past, judge.Verdict(useful=True, score=0.9,
                                                                               reason="You wrote this before."), 0.1))
    eid = store(clean_db)
    out = agent.process_event(clean_db, eid)
    assert out.decision == "notify" and out.web.decision == "notify"
    (args, kw), = popups["memory"]
    assert kw["web"].url == "https://tenacity.readthedocs.io/" and "Tenacity" in kw["web_reason"]
    assert popups["web"] == []


def test_agent_without_web_alerts_is_unchanged(clean_db, popups, monkeypatch):
    monkeypatch.setattr(config, "WEB_ALERTS", False)
    out = agent.process_event(clean_db, store(clean_db))
    assert out.web is None and popups == {"memory": [], "web": []}


@pytest.mark.chat_model
def test_real_model_writes_a_generic_query():
    q = web_alerts.make_query("commit in acme-billing: retry stripe webhooks with backoff",
                              "Retry failed Stripe webhook deliveries with exponential backoff. "
                              "Changed: services/acme_billing/webhooks.py", "git")
    assert q and "acme" not in q.lower() and ".py" not in q
    assert any(w in q.lower() for w in ("retry", "backoff", "webhook"))
