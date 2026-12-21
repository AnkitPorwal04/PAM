"""Web search through SearXNG: parsing, errors, and how chat, Slack and the CLI use it.

No real SearXNG needed: httpx.MockTransport plays it.
"""

import json
from types import SimpleNamespace as NS

import httpx
import pytest

from pam import chat, config, slack_bot, web

SEARXNG = {
    "query": "pgvector release",
    "results": [
        {"title": "pgvector 0.9  released", "url": "https://www.postgresql.org/about/news/pgvector-090/",
         "content": "pgvector 0.9 adds   iterative index scans.", "engines": ["duckduckgo", "brave"],
         "publishedDate": "2026-11-02T00:00:00"},
        {"title": "dup", "url": "https://www.postgresql.org/about/news/pgvector-090/", "content": "same"},
        {"title": "not a link", "url": "javascript:alert(1)", "content": "x"},
        {"title": "GitHub - pgvector/pgvector", "url": "https://github.com/pgvector/pgvector",
         "content": "Open-source vector similarity search for Postgres", "engine": "google"},
    ],
}


def searxng(status=200, body=SEARXNG, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(body, dict):
            return httpx.Response(status, json=body)
        return httpx.Response(status, text=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def web_on(monkeypatch):
    monkeypatch.setattr(config, "SEARXNG_URL", "http://127.0.0.1:8888")


@pytest.fixture
def web_off(monkeypatch):
    monkeypatch.setattr(config, "SEARXNG_URL", "")


def test_search_parses_dedups_and_drops_non_links(web_on):
    seen = []
    hits = web.search("pgvector release", 5, time_range="month", client=searxng(seen=seen))
    assert [h.url for h in hits] == ["https://www.postgresql.org/about/news/pgvector-090/",
                                     "https://github.com/pgvector/pgvector"]
    assert hits[0].title == "pgvector 0.9 released"            # whitespace squeezed
    assert hits[0].snippet == "pgvector 0.9 adds iterative index scans."
    assert hits[0].domain == "postgresql.org" and hits[1].engines == ["google"]
    q = seen[0].url.params
    assert seen[0].url.path == "/search" and q["format"] == "json" and q["time_range"] == "month"
    assert q["q"] == "pgvector release"


def test_search_respects_limit(web_on):
    assert len(web.search("x", 1, client=searxng())) == 1


def test_search_errors_are_explicit(web_on):
    with pytest.raises(web.WebSearchError, match="json"):
        web.search("x", client=searxng(403, "Forbidden"))
    with pytest.raises(web.WebSearchError, match="500"):
        web.search("x", client=searxng(500, "boom"))
    with pytest.raises(web.WebSearchError, match="JSON"):
        web.search("x", client=searxng(200, "<html>"))

    def down(request):
        raise httpx.ConnectError("refused")
    with pytest.raises(web.WebSearchError, match="can't reach"):
        web.search("x", client=httpx.Client(transport=httpx.MockTransport(down)))


def test_search_is_off_without_a_url(web_off):
    assert not web.enabled()
    with pytest.raises(web.WebSearchError, match="PAM_SEARXNG_URL"):
        web.search("x")


def test_is_local():
    assert web.is_local("http://127.0.0.1:8888") and web.is_local("http://localhost:8080")
    assert not web.is_local("https://searx.example.org")


# --- chat ---------------------------------------------------------------------

def test_chat_offers_search_web_only_when_configured(web_off, monkeypatch):
    assert "search_web" not in chat.available()
    assert "unknown tool" in chat.run_tool(None, "search_web", {"query": "x"})
    monkeypatch.setattr(config, "SEARXNG_URL", "http://127.0.0.1:8888")
    assert "search_web" in chat.available()
    assert "search_web" not in chat.available(use_web=False)
    names = [t["function"]["name"] for t in chat.tool_schemas()]
    assert names[-1] == "search_web" and "search_memory" in names


def test_search_web_tool_returns_small_results_or_an_error(web_on, monkeypatch):
    hits = web.parse(SEARXNG, 5)
    monkeypatch.setattr(web, "search", lambda q, limit, time_range=None: hits)
    out = json.loads(chat.run_tool(None, "search_web", {"query": "pgvector"}))
    assert out[0]["site"] == "postgresql.org" and out[0]["published"] == "2026-11-02"

    def fail(*a, **k):
        raise web.WebSearchError("can't reach SearXNG")
    monkeypatch.setattr(web, "search", fail)
    assert "can't reach" in json.loads(chat.run_tool(None, "search_web", {"query": "x"}))["error"]


def scripted(*replies):
    seen = []

    def chat_fn(**kw):
        seen.append(kw)
        return NS(message=replies[len(seen) - 1])
    return chat_fn, seen


def call(name, **args):
    return NS(function=NS(name=name, arguments=args))


def test_chat_loop_blends_memory_and_web(web_on, monkeypatch):
    """The model checks memory first, then the web; both results reach it, and the prompt says how to cite."""
    monkeypatch.setattr(chat, "tool_search_memory", lambda conn, query, limit=6, source=None: [
        {"id": 1, "title": "pgvector HNSW notes", "url": "https://example.com/pgvector"}])
    monkeypatch.setitem(chat.TOOLS, "search_memory", (chat.tool_search_memory, *chat.TOOLS["search_memory"][1:]))
    monkeypatch.setattr(web, "search", lambda q, limit, time_range=None: web.parse(SEARXNG, limit))
    fake, seen = scripted(
        NS(content="", tool_calls=[call("search_memory", query="pgvector")]),
        NS(content="", tool_calls=[call("search_web", query="pgvector latest release")]),
        NS(content="You read about HNSW; the latest is 0.9.", tool_calls=None),
    )
    ans = chat.ask(None, "what's new in pgvector since I last looked?", chat=fake)
    assert [s[0] for s in ans.steps] == ["search_memory", "search_web"]
    system = seen[0]["messages"][0]["content"]
    assert "search_web" in system and "Never put private details" in system
    tool_msgs = [m for m in seen[2]["messages"] if isinstance(m, dict) and m["role"] == "tool"]
    assert "example.com/pgvector" in tool_msgs[0]["content"] and "postgresql.org" in tool_msgs[1]["content"]


def test_chat_without_web_has_no_web_rules(web_off):
    fake, seen = scripted(NS(content="Nothing yet.", tool_calls=None))
    chat.ask(None, "hi", chat=fake)
    assert "search_web" not in seen[0]["messages"][0]["content"]
    assert all(t["function"]["name"] != "search_web" for t in seen[0]["tools"])


# --- Slack --------------------------------------------------------------------

def test_slack_web_command(web_on, monkeypatch):
    assert slack_bot.is_command("web pgvector release")
    monkeypatch.setattr(web, "search", lambda q, limit=None, time_range=None: web.parse(SEARXNG, 5))
    out = slack_bot.answer("web pgvector release")
    assert out.startswith("*From the web*")
    assert "<https://github.com/pgvector/pgvector|GitHub - pgvector/pgvector>" in out
    assert "What should I look up?" in slack_bot.answer("web")


def test_slack_web_command_when_off(web_off):
    assert "isn't set up" in slack_bot.answer("web anything")


# --- CLI ----------------------------------------------------------------------

def test_cli_web(web_on, monkeypatch, capsys):
    from pam import cli

    monkeypatch.setattr(web, "search", lambda q, limit, time_range=None: web.parse(SEARXNG, limit))
    with pytest.raises(SystemExit) as done:
        cli.main(["web", "pgvector", "release", "-n", "1"])
    out = capsys.readouterr().out
    assert done.value.code == 0
    assert "1. pgvector 0.9 released" in out and "github.com" not in out


def test_cli_web_when_off(web_off, capsys):
    from pam import cli

    with pytest.raises(SystemExit) as done:
        cli.main(["web", "x"])
    assert done.value.code == 1 and "PAM_SEARXNG_URL" in capsys.readouterr().out
