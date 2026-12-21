"""Search the web through your own SearXNG.

SearXNG (https://docs.searxng.org) is a self-hosted metasearch engine: it asks
Google, DuckDuckGo, Brave, Wikipedia and friends for you and returns the merged
results, with no account, no API key and no tracking cookies. PAM talks only to
the SearXNG instance you point it at (normally one on this Mac), and SearXNG
does the talking to the search engines.

Off until you set PAM_SEARXNG_URL (e.g. http://127.0.0.1:8888). Only the search
words leave your machine, never your memory, and web results are not saved to
memory: they are shown to you (or to the chat model) and then forgotten.
"""

import logging
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from pam import config

log = logging.getLogger("pam.web")


class WebSearchError(RuntimeError):
    """SearXNG couldn't be reached or didn't answer with JSON."""


@dataclass
class WebResult:
    title: str
    url: str
    snippet: str
    engines: list[str]
    published: str | None = None

    @property
    def domain(self) -> str:
        return urlparse(self.url).netloc.removeprefix("www.")


def enabled() -> bool:
    return bool(config.SEARXNG_URL)


def is_local(url: str | None = None) -> bool:
    host = urlparse(url or config.SEARXNG_URL).hostname or ""
    return host in ("127.0.0.1", "localhost", "::1") or host.endswith(".localhost")


def search(query: str, limit: int | None = None, *, time_range: str | None = None,
           client: httpx.Client | None = None) -> list[WebResult]:
    """Top web results for `query`. time_range: day, week, month or year.

    Raises WebSearchError when web search is off or SearXNG fails, so callers can
    say so instead of pretending the web had nothing.
    """
    if not enabled():
        raise WebSearchError("web search is off: set PAM_SEARXNG_URL to your SearXNG address")
    query = (query or "").strip()
    if not query:
        return []
    limit = max(1, min(int(limit or config.WEB_RESULTS), 20))
    params = {"q": query, "format": "json", "safesearch": config.WEB_SAFESEARCH}
    if config.WEB_LANGUAGE:
        params["language"] = config.WEB_LANGUAGE
    if time_range in ("day", "week", "month", "year"):
        params["time_range"] = time_range
    # SearXNG's bot detection wants to know who is asking; we are the local machine.
    headers = {"Accept": "application/json", "X-Forwarded-For": "127.0.0.1", "X-Real-IP": "127.0.0.1"}
    url = config.SEARXNG_URL.rstrip("/") + "/search"
    try:
        if client is None:
            with httpx.Client(timeout=config.WEB_TIMEOUT) as c:
                r = c.get(url, params=params, headers=headers)
        else:
            r = client.get(url, params=params, headers=headers)
    except httpx.HTTPError as e:
        raise WebSearchError(f"can't reach SearXNG at {config.SEARXNG_URL}: {type(e).__name__}") from e
    if r.status_code == 403:
        raise WebSearchError("SearXNG refused JSON: add `json` under search.formats in its settings.yml")
    if r.status_code != 200:
        raise WebSearchError(f"SearXNG answered {r.status_code}")
    try:
        data = r.json()
    except ValueError as e:
        raise WebSearchError("SearXNG didn't answer with JSON") from e
    return parse(data, limit)


_TRACKING = ("utm_", "srsltid", "fbclid", "gclid", "mc_eid")


def strip_tracking(url: str) -> str:
    """Drop tracking parameters search engines and newsletters add (utm_*, srsltid, ...)."""
    parts = urlparse(url)
    if not parts.query:
        return url
    keep = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith(_TRACKING)]
    return urlunparse(parts._replace(query=urlencode(keep)))


def parse(data: dict, limit: int) -> list[WebResult]:
    out: list[WebResult] = []
    seen: set[str] = set()
    for item in data.get("results") or []:
        url = strip_tracking((item.get("url") or "").strip())
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        out.append(WebResult(
            title=" ".join((item.get("title") or url).split())[:200],
            url=url,
            snippet=" ".join((item.get("content") or "").split())[:400],
            engines=list(item.get("engines") or ([item["engine"]] if item.get("engine") else [])),
            published=(item.get("publishedDate") or None),
        ))
        if len(out) >= limit:
            break
    return out


def status_at(url: str, timeout: float = 5) -> bool:
    """True if a SearXNG at url answers a JSON search. For setup and doctor, before PAM_SEARXNG_URL is set."""
    try:
        r = httpx.get(url.rstrip("/") + "/search", params={"q": "searxng", "format": "json"}, timeout=timeout,
                      headers={"X-Forwarded-For": "127.0.0.1", "X-Real-IP": "127.0.0.1"})
        return r.status_code == 200 and isinstance(r.json().get("results"), list)
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def status(client: httpx.Client | None = None) -> tuple[bool, str]:
    """(ok, detail) for `pam doctor`: one real query, so we know JSON works end to end."""
    try:
        hits = search("searxng", 3, client=client)
    except WebSearchError as e:
        return False, str(e)
    return True, f"{config.SEARXNG_URL} ({len(hits)} results for a test query)"
