# Changelog

Notable changes to PAM. Versions follow the `version` in `pyproject.toml`; a GitHub release publishes to PyPI.

## Unreleased

## 0.2.0 (2026-12-21)

### Added
- **Web search through your own SearXNG** (off until `PAM_SEARXNG_URL` is set): `pam web`, `pam recall --web`, a `search_web` tool for the chat agent (`pam ask --no-web` to skip it), a `web` command in Slack, and `GET /web` on the local API. Only search words leave your Mac, and web results are never saved to memory. ([#10](https://github.com/namasteadi/PAM/pull/10))
- `pam setup` offers web search: it uses a SearXNG already running on port 8888 or 8080, or, if you say yes, starts one in Docker bound to localhost. `pam doctor` checks it with a real query. ([#11](https://github.com/namasteadi/PAM/pull/11))

## 0.1.0 (2026-12-21)

First public release: capture from Chrome, git, folders and terminal history; semantic recall; chat with your memory; "you've done this before" alerts that tune themselves; daily notes and facts; Slack bot.
