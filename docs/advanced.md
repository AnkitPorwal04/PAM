# Advanced: token saving and Jev

These are optional experiments on top of PAM's core. You don't need either to use PAM.

## Token saving with JAX

Every token the chat model reads costs time on your Mac (and would cost money on a cloud model). PAM now trims each prompt on-device before the model sees it, using small [JAX](https://docs.jax.dev) functions in `pam/compress.py`. No extra model calls are made.

| Prompt | Before | With compression |
|---|---|---|
| Judge ("would this past item help now?") | first 1,500 characters of each item | the sentences of each item that overlap the other one, up to 700 characters |
| 10-minute session summary | up to 40 events, first 500 characters each | near-identical events dropped (cosine ≥ 0.95 on their stored embeddings), then the sentences of each event that match what the block is about, up to 300 characters |
| Daily note | every session of the day | sessions that repeat an earlier one dropped |
| Weekly facts | every existing fact | at most 40, the ones closest to this week's notes (picked with maximal marginal relevance) |
| Chat: `search_memory` (off by default, `PAM_COMPRESS_CHAT=1` to try it) | 240-character snippets | near-duplicate hits dropped; 160 characters relevant to the question |
| Chat: `read_item` (off by default, `PAM_COMPRESS_CHAT=1` to try it) | first 3,000 characters | the passages that relate to the question, up to 1,200 characters |

How it works: cosine similarity, greedy de-duplication and maximal marginal relevance are written in `jax.numpy` and compiled with `jax.jit` (inputs are padded to a few fixed sizes so each compiles once). Sentences are compared with hashed TF-IDF vectors, which are instant to compute; embedding every sentence with Ollama would cost more time than it saves.

It is on by default, except for chat. Turn it all off with `PAM_COMPRESS=0` in your settings file; the budgets are in `.env.example`.

**Results on the author's memory** (qwen3.8:27b, December 2026): judge prompts got 37% smaller (943 → 593 tokens on average) with the same decision in 17 of 18 replays (the other went from no alert to a pop-up), and session summary prompts got 31% smaller (625 → 429). Daily notes and facts were unchanged, as there is little to trim at their current size. Trimming chat made the agent look things up more, so it read more tokens overall (5,590 → 6,877 on 5 questions); that is why it is off by default.

**See what it saves.** Every model call's token counts are logged to the `llm_usage` table:

```bash
pam usage --days 7
```

`pam usage` also prices the traffic at cloud list prices, as a yardstick (PAM itself calls no paid API). Note that Ollama doesn't count the start of a prompt it has cached from the previous call, so these numbers are a little lower than a cloud API would bill.

**Benchmark on your own memory.** This replays recent judge decisions, session summaries, daily notes, the facts job and a few chat questions twice, with compression off and on, and compares tokens, time and answers. It saves nothing to your memory; results go to `bench-results/` (git-ignored, since they contain snippets of your data). It takes 20-40 minutes with a ~27B model.

```bash
uv run python scripts/token_bench.py            # options: --judge 16 --sessions 10 --days 3 --chat 5
```

The full write-up of this experiment is in [docs/jax-experiment.md](jax-experiment.md).

## Alert decisions with Jev (optional, sends data to the cloud)

[Jev](https://typesafe.ai/blog/introducing-system-one-models-and-jev) is TypeSafe's hosted "System One" model. Instead of writing text, it answers typed questions (yes/no, multiple choice, a score) with calibrated probabilities, in well under a second. It's priced per input token ($0.042 per million, Dec 2026), and output is free. In PAM it can make the alert judge's decision ("would this past item help now?"); `pam/jev.py` asks it one yes/no question and uses the probability as the judge score.

**Privacy:** with hosted Jev on, the judge prompt (text from the page you're on and one past page) is sent to TypeSafe's API. Everything else in PAM stays on your Mac. It is off by default, and when it's on the server log says so at every start. See [PRIVACY.md](../PRIVACY.md).

**Run it locally instead:** `PAM_JEV_URL` can point to any server that speaks the same `/v1/systemone` API, for example [OpenJev](https://github.com/GitHub30/OpenJev) with a small open model (`openjev serve -m Qwen/Qwen2.5-1.5B-Instruct --host 127.0.0.1 --port 8000 --device mps --dtype float16`, then `PAM_JEV_URL=http://127.0.0.1:8000/v1/systemone` and any non-empty key). Nothing then leaves your Mac. In the author's tests, small open models (1.5B and 3B) were not accurate enough to gate alerts. Hosted Jev was: as a gate at 0.3 it skipped about half the local judge calls without losing an alert. See [jev-experiment.md](jev-experiment.md).

| `PAM_JEV` | What happens |
|---|---|
| `off` (default) | the local model judges, as before |
| `gate` | Jev answers first. Below `PAM_JEV_GATE` (0.15) the item is dropped with no local model call; otherwise the local model judges and writes the reason |
| `replace` | Jev decides alone; pop-ups say "You looked at <title> on <date>." because Jev writes no text |

If a Jev call fails, PAM uses the local judge for that decision. Jev calls are logged to `llm_usage` with model `jev-…`.

```bash
# get a key at https://console.typesafe.ai/keys (new signups were paused in late 2026), save it outside the repo, then in your settings file:
PAM_TYPESAFE_API_KEY_FILE=~/path/outside/the/repo/typesafe-api-key
PAM_JEV=gate
```

**Benchmark on your own memory.** Replays recent judge decisions and the hand-labelled pairs from `eval_judge.py` through the local model and Jev and works out gate mode for several gate values:

```bash
uv run python scripts/jev_bench.py --send --judge 30    # --send confirms that prompts go to TypeSafe
```

The write-up of this experiment is in [docs/jev-experiment.md](jev-experiment.md). It combines with JAX trimming: the local judge reads the trimmed prompt, Jev always gets the untrimmed one (that's what was benchmarked).
