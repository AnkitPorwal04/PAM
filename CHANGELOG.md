# Changelog

Notable changes to PAM. Versions follow the `version` in `pyproject.toml`; a GitHub release publishes to PyPI.

## Unreleased

## 0.3.0 (2026-12-21)

### Added
- **Web alerts** (`PAM_WEB_ALERTS=1`, off by default): when you commit or edit a watched file, PAM also checks whether the same thing already exists on the web, and pops up "Similar on the web", on its own or alongside "you did this before". It uses generic queries written by the local model and filtered for private details, at most 6 an hour. `pam suggestions --web` shows every check. `pam setup` asks whether to turn it on. ([#13](https://github.com/namasteadi/PAM/pull/13))
- Web results drop tracking parameters (`utm_*`, `srsltid`, ...).
- With Jev on, every Jev call logs its score in `llm_usage.score` (migration 006), so a gate-mode trial can be reviewed. No page text is logged. ([#14](https://github.com/namasteadi/PAM/pull/14))

## 0.2.0 (2026-12-21)

### Added
- **Web search through your own SearXNG** (off until `PAM_SEARXNG_URL` is set): `pam web`, `pam recall --web`, a `search_web` tool for the chat agent (`pam ask --no-web` to skip it), a `web` command in Slack, and `GET /web` on the local API. Only search words leave your Mac, and web results are never saved to memory. ([#10](https://github.com/namasteadi/PAM/pull/10))
- `pam setup` offers web search: it uses a SearXNG already running on port 8888 or 8080, or, if you say yes, starts one in Docker bound to localhost. `pam doctor` checks it with a real query. ([#11](https://github.com/namasteadi/PAM/pull/11))

## 0.1.0 (2026-12-21)

First public release: capture from Chrome, git, folders and terminal history; semantic recall; chat with your memory; "you've done this before" alerts that tune themselves; daily notes and facts; Slack bot.
