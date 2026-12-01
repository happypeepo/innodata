# Role C (Eval Harness): implementation plan

> Owner: `@happypeepo`. Status: **approved 2026-11-25**. Phases 0–2 merged to main 2026-12-01 (#9, #10, #11), with A's F8–F10 (#16), B's stack and D's report (#14). **Next: live pilot, then Phase 3.** Updated 2026-12-01; §1 table below is the 2026-11-30 snapshot.
> Contracts this builds on: `AGENTS.md` (v1) + B's `schema/result.schema.json` and `validate/checkers.py` (PR #1, #2).

## 1. Where the project stands (2026-11-30)

| Role | Owner | State | What it means for C |
|---|---|---|---|
| A, Generator | @Raj-Shah19 | **Merged** (#12, 27 Nov): 300 scenes in ~8 min, deterministic. **#13** (opened by @hritz23 for A's list, needs Raj's review) adds counterfactuals (F8), F9 goal and F10 pair scenes plus a contact sheet. Owner per Decisions row 27 Nov: Raj, F8 by 28 Nov, F9 + F10 by 30 Nov. | F8/F9/F10 only reach real data once #13 merges. C runs F1–F7 first (D10) and adds the rest incrementally; the cache means nothing is re-asked. |
| B, Tasks & Validation | @Dhruvk2004 | #1, #2 merged. **#3 → #4 → #5 → #7 → #8 → #15** still stacked and unreviewed. #15 is the first real-data run: **700 tasks** (F1–F7 × 100) from 280 of 300 scenes, 100% independent agreement on 661 checkable tasks, every closed family near chance after the F5 "table" fix. `tasks.jsonl` sha256 `36d18cb87bafccef…`. Human spot-check not run yet. | This is the task set C evaluates. **Freezing is C's call** (Dhruv, #15): freeze after the human spot-check and once F8–F10 are in (§5 Phase 3). F7 is 89% two-object stacks, so a blind guess scores ~46%; flag that in D's write-up. |
| C, Eval | @happypeepo | Harness, real adapters, retries, pricing, dry run, budget cap built and tested offline (45 eval tests). **No live call yet**: the pilot was started, then interrupted. **#9 has no approval yet**, so `main` still shows C as `<NAME_C>` and has no `Makefile`. | Get #9 approved (A/B/D are all building on its `Makefile`). Run the pilot. |
| D, Analysis | @hritz23 | **#14 open**: `python -m report`, failure gallery, `docs/application.md` + `limitations.md`, Streamlit demo, `docs/pitch.md` with `‹…›` placeholders for real numbers. Tested end to end with C's mock eval on a scratch merge (213 tests). | D reads `tasks_file` and `data` from C's `<model>.meta.json`, and C writes both (checked). D is waiting on **real results** and **`data/subset_100.txt`** (C Phase 3). #14 conflicts with #9 on one `AGENTS.md` line (D row next to the C row). |
| Shared | n/a | `Makefile` / `make smoke` lives in #9 and everyone else's branches already use it. | Merge order matters; see below. |

**Suggested merge order (lead):**
1. #9 (needs one approval)
2. #10 → #11, pointed at `main` in turn
3. B's stack #3 → #4 → #5 → #7 → #8 → #15
4. A's #13
5. D's #14

Expected conflicts are only `context/handoff.md` log lines and the one `AGENTS.md` line; keep both sides. Merge with merge commits and **don't delete a branch another PR is based on** (deleting `schema/v1-contracts-fixtures` closed #2 on 25 Nov).

## 2. What C delivers

```
eval/
  __main__.py      # CLI: python -m eval --model <name> --tasks <file> [--data DIR] [--condition image|text_only] [--runs N] [--limit N] [--subset FILE]
  models/
    __init__.py    # registry: name -> adapter
    base.py        # Adapter interface: ask(images: list[Path], prompt: str) -> Reply(text, tokens_in, tokens_out, latency_ms)
    mock.py        # seeded random *valid* answers per answer_type (doubles as the random baseline)
    gemini.py      # google-genai SDK: ER 2 + general Gemini
    anthropic.py   # anthropic SDK
    openai.py      # openai SDK
  prompt.py        # one prompt builder, identical for every model
  parse.py         # raw text -> parsed dict in storage format (pixels), or None
  cache.py         # append-only JSONL cache keyed by (model, task_id, condition, run, prompt_hash)
  pricing.py       # $/token table + cost estimate for a planned run (--dry-run)
  tests/           # parser, prompt, cache/resume, end-to-end on fixtures with mock
Makefile           # (shared) smoke / test / gen / tasks / eval / report
```

Output: `data/results/<model>.jsonl` (one row per task × condition × run, valid against `schema/result.schema.json`), plus `data/results/<model>.meta.json` with the run config (model id, SDK version, temperature, thinking budget, prompt version, git sha, date).

## 3. Design

**Prompt (same for all models).** A short system line: *"You are looking at a photo of a tabletop. Answer with JSON only."* Then the task's `question`, then its `answer_format` string verbatim (B already writes the ER-native `[y, x]` 0–1000 format there). F10 sends both images in order with "Image 1 (before)" and "Image 2 (after)" labels. Images are sent as the original 1024×768 PNG, no resizing. `prompt_hash` = sha256 of the system line + text + image file hashes, so any template change misses the cache.

**Parsing (lenient on wrapping, strict on meaning).**
1. Pull out the JSON: strip code fences, take the last `{...}` or `[...]` that parses. Accept the ER habit of `[{"point": [y, x], "label": ...}]` and take the first item.
2. The key must match `answer_type`. Types are coerced only where it's unambiguous: `"3"` → 3, `"a"` → `"A"`, `"true"` → true. No guessing from prose ("yes it worked" is a parse failure).
3. Coordinates: `[y, x]` 0–1000 → `[x, y]` px with `x = xn/1000·W`, `y = yn/1000·H`. Boxes `[ymin, xmin, ymax, xmax]` → `[x1, y1, x2, y2]` px. Values aren't clamped: off-image points stay off-image and `score()` gives them 0.
4. Parse failure → `parsed: null, parse_ok: false, score: 0` (B's schema enforces this). D reports the parse-failure rate separately from accuracy.

**Scoring.** `validate.checkers.score(task, parsed, load_scene(data, scene_id))`. No stub: C's branch sits on top of PR #2 until it merges (D2). F8 keeps the raw F1 in `score`; headline accuracy counts only `score == 1.0` (decided 24 Nov).

**Running.**
- Thread pool with a per-model concurrency limit (default 4) and retry with exponential backoff and jitter on 429/5xx/timeouts (max 5 tries). After that the row gets `error: "<type>"`, `parse_ok: false`, `score: 0`, and isn't cached, so a rerun retries it.
- **Resume = cache.** Every finished call is appended to `data/cache/<model>.jsonl` straight away. A rerun only calls what's missing, so stopping halfway costs nothing.
- `--dry-run` prints the call count and estimated cost before any money is spent. A hard `--budget-usd` stops the run when spend passes it. A warning at 70% goes in the handoff (AGENTS rule).
- Seeds: `--seed` fixes mock answers and subset sampling. Temperature 0 where the API allows it, otherwise the provider default, written to `meta.json`.

**Conditions and baselines (what proves the questions need vision).**
| Run | What | Tasks |
|---|---|---|
| `image` | main eval | all (~1,000) |
| `text_only` | same prompt, no image | all, or a 300-task stratified subset if budget is tight (D5) |
| `random` | `mock` model, seeded | all (free) |
| majority | already in B's `validation_report.json` | n/a |
| repeats | `--runs 3` | 100-task stratified subset (`data/subset_100.txt`, seeded, balanced per family) |

## 4. Decisions for you

| # | Decision | My recommendation | Why |
|---|---|---|---|
| **D1** | **Which models?** | `gemini-robotics-er-2-preview` (primary) + **one Gemini generalist** (same vendor, isolates "specialist vs generalist") + **one Claude** + **one GPT**. Optional: an open model (Qwen-VL via OpenRouter) as a cheap baseline. | 4 models is enough for the story and keeps cost and time down. **I need the exact model IDs you have keys for.** |
| **D2** | How C uses B's `score()` before PR #2 merges | **Merge #1 and #2 now** (you're the lead; both are reviewed by tests: 146 green). Fallback: stack `eval/harness` on `validate/checkers`. | Skips a throwaway stub. Unblocks A as well (A needs #1's schema on main). |
| **D3** | SDKs | Official SDKs per provider (`google-genai`, `anthropic`, `openai`), ~40 lines each. Not LiteLLM. | Fewer moving parts. ER 2's thinking-budget and point-format options are Gemini-specific anyway. |
| **D4** | Who writes the `Makefile` / `make smoke` | **C.** `make smoke` = `schema.check fixtures` → `tasks --data fixtures` → `eval --model mock` → `report` (skipped until D's exists) → `pytest`. | It's the cross-role pipe and C sits in the middle. A and B are both blocked on it. It's the first thing I'd push. |
| **D5** | `text_only` coverage | Full set if budget ≥ ~$60, else 300-task subset | Text-only calls are cheap (no image tokens), but they're still ~25% of calls |
| **D6** | ER 2 thinking budget | Main run at the **API default**. One ablation on the 100-subset at budget 0 vs. high. | Thinking trades latency for accuracy. An ablation is a cheap, interesting finding; doing it on everything doubles cost. |
| **D7** | Parse strictness | Lenient extraction, strict meaning (§3). Report parse failures separately. | Fair to models that wrap JSON in prose, without the scorer guessing intent |
| **D8** | Data for real runs | C regenerates locally: `python -m gen --seed 0 --n 300` then `python -m tasks --data data/ --seed 0`. **Freeze** that `tasks.jsonl` (sha in `meta.json`) before any paid run. | Every model is scored on byte-identical tasks. Same seed means the same data for anyone. |
| **D9** | API budget | **Need a number.** Rough estimate below. | Gates D1/D5/D6 |
| **D10** | F8 / F10 on real data | Ask A and B to name an owner and date for counterfactuals + paired renders. If they're not ready by CP2, run F1–F7 + F9 and add F8/F10 later (cache makes it incremental). | Don't block the eval on it |
| **D11** | Role D | Ask @hritz23 to accept the invite and claim D today. If not, C also builds a minimal `report/analyze.py` (accuracy tables + 2 charts) so the pipeline is end to end. | Judges score "runs end to end". D is currently empty. |

**Rough cost** (verify prices first; handoff notes sources disagree): ~1,000 tasks × 4 models × (image + text-only) + 3 × 100 repeats ≈ **9–10k calls**, ~1.3k input tokens per image call. At ~$1–3 per M input tokens that's **~$15–45**, plus output/thinking tokens, which can match or beat that on thinking models. Budget **$50–100** for headroom. `--dry-run` gives the real figure before anything is spent.

## 5. Checklist

### Phase 0: unblock (first, ~1 h)
- [x] Claim role C in `AGENTS.md` (in this branch)
- [x] D2: merged B's #1 → #2. **D1 (model IDs) and D9 (budget) still open.**
- [x] `Makefile` with `test` and `smoke` (fixtures → tasks → mock eval → pytest). PR, needs one approval. Tell A and B they're unblocked.
- [x] `requirements.txt`: add `google-genai`, `anthropic`, `openai`, `python-dotenv`. `.env.example` with the key names (no values).

### Phase 1: harness on fixtures, no API keys (~3 h)
- [x] `models/base.py` + `models/mock.py` (seeded, valid answers in model format: `[y, x]` 0–1000, letters, etc.)
- [x] `prompt.py` + `prompt_hash`. Test: every fixture task gets a prompt, F10 gets 2 images.
- [x] `parse.py` + tests: fences, prose around JSON, ER list-of-points form, swapped/missing keys, out-of-range, `[y,x]`→`[x,y]` maths on a known pixel, bbox order
- [x] `cache.py` + resume test: kill halfway, rerun, no repeated calls
- [x] `__main__.py`: writes `results/<model>.jsonl` + `meta.json`. **Every row passes `python -m schema.check`.**
- [x] End-to-end test: mock on fixtures → rescoring rows with `score()` matches the stored scores
- [x] `make smoke` green. Open PR `eval/harness` → main.

Phase 1 notes:
- Rows are validated against `schema/result.schema.json` inside `python -m eval` itself, because `schema.check` only looks in `<data>/results/`.
- `text_only` adds one line, *"(The image is not available. Give your best guess in the required format.)"*, so models guess instead of refusing. Otherwise the no-image baseline would measure refusals, not guessing.
- The results file is **rebuilt from the cache** on every run (all conditions and runs so far, current prompt only). A parser fix just needs a rerun, with no API calls.
- `cost_usd` is 0 until `pricing.py` lands in Phase 2.

### Phase 2: real models (~3 h)
- [x] `gemini_adapter.py` (ER 2 + generalist; `--thinking-budget`), `anthropic_adapter.py`, `openai_adapter.py`, each with token counts from the response (tested against fake clients)
- [x] Retry/backoff, concurrency limit, `error` field, `--budget-usd`, `--dry-run` with `pricing.py`
- [x] **Live pilot** (2026-12-01, fixtures, image + text_only): ER 2 and Gemini 3 Flash work (0 parse failures; Flash 100% image vs ~10% text-only). Gemini 3.1 Pro: 429, free-tier keys have no quota. No Claude/OpenAI keys (#24). Fixes: key rotation across `GEMINI_API_KEY_1..N`, `api_version=v1beta` (preview models 404 on v1 in google-genai 3.x). Real tokens ≈ 1.2k in / 300 out per image call.

Phase 2 notes:
- **Defaults applied (D1, D9, 2026-11-26):** `--model er2` → `gemini-robotics-er-2-preview`, `gemini-pro` → `gemini-3.1-pro-preview`, `claude` → `claude-opus-5-5`, `gpt` → `gpt-6.1-sol`. Override any of them with `--model-id`. Team budget **$100**, posting in the handoff at $70. **VERIFY the gemini-pro and gpt ids and all prices** before the paid run: third-party listings disagree, and where they conflict `eval/pricing.py` uses the higher price. A wrong id fails on the first call (404, not retried).
- **D12 (new): sampling = provider defaults, no temperature 0.** Several current models reject or advise against temperature 0 (reasoning models, Gemini 3). The 3× repeats on the 100-task subset measure the variance instead. Recorded in `meta.json`.
- Retries: 408/429/5xx/timeouts/connection errors, 5 tries, back-off 2,4,8,16 s + jitter. 400/401/404 fail at once.
- `--budget-usd` caps **this invocation**. Calls after the cap fail with `BudgetExceeded`, aren't cached, and run next time. `total_cost_usd` in `meta.json` is the running total across runs.
- Rough cost for the full plan from `--dry-run` maths (~1,000 tasks, 4 models, image + text-only, 3× repeats on 100): **~$30–60** before thinking tokens. The pilot replaces the guesses.

### Phase 3: real run (CP2 → CP3)
- [x] Generate 300 scenes + tasks locally (D8). With #16 on main this should give B's 2026-11-30 run: 390 scenes, 920 tasks (F1–F8 100 each, F9 64, F10 56). Compare counts with B before freezing. **Done 2026-12-01: identical counts.**
- [x] Write `data/subset_100.txt`: seeded, stratified by family (D's report and demo expect it).
- [x] **Freeze** `tasks.jsonl`: unblocked (B's spot-check is in, 49/49 agree; F8–F10 merged via #16). Record its sha in the handoff Decisions table. **Done: sha `c4586786e815c853…` (handoff Decisions).**
- [x] Dry run: ER 2 1,840 calls ≈ $10.6, Flash ≈ $3.0 at list prices (actual $0 on free tier).
- [ ] ER 2 on all tasks first (CP2 = "≥1 model, ≥100 tasks") → hand to D early. **Blocked (#23): free tier = 20 calls/day/model/key (~100/day with 5 keys); paid billing or ~18 days. Subset_100 image runs first on free quota; queued for the 2026-12-01 13:30 IST reset. `--offline` (#26) rebuilds results from cache for D meanwhile.**
- [ ] Remaining models, `text_only`, `random`, 3× repeats on the subset, ER thinking ablation (D6) Claude/GPT/Pro blocked on keys (#24).
- [ ] Sanity: image accuracy ≫ text-only ≈ random on spatial families. Parse-failure rate < 5% per model, otherwise fix the prompt and rerun that model.
- [ ] Post spend + headline numbers in the handoff log. Hand `data/results/` (incl. `<model>.meta.json`) to D (zip on the team drive; `data/` isn't in git). D fills the `‹…›` numbers in `docs/pitch.md` from it.

### Done when
`python -m eval --model <any> --tasks data/tasks.jsonl` resumes safely, rows are schema-valid, `make smoke` is green in a fresh clone, and `data/results/` holds all models × conditions with spend logged.

## 6. Risks
- **Rate limits on preview models** (ER 2 is in preview): low concurrency, backoff, run ER first, cache everything.
- **Prompt changes after paid runs** cost a full rerun. Freeze after the Phase 2 pilot.
- **A model refuses or answers in the wrong coordinate order:** counted as a parse failure or a wrong answer, *reported* not hidden. Swapped-axis errors are a finding for D, not a reason to change scoring.
- **Bbox convention:** B's reference boxes use inclusive integer max, the parser produces continuous pixels. That's ≤1 px off, irrelevant at IoU ≥ 0.5.
