## What and why

<!-- What does this change, and what problem does it solve? Link the issue: "Fixes #12". -->

## How I tested it

- [ ] `uv run pytest -m "not chat_model"` passes
- [ ] `uv run pytest` passes (needed if you touched the agent, judge, chat or memory jobs)
- [ ] Added or updated a test

## Checklist

- [ ] README / `.env.example` updated if users will notice the change
- [ ] Nothing new leaves the user's machine unless they turn it on
- [ ] Database changes are a new migration in `pam/migrations/`
