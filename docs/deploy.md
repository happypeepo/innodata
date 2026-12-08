# Deploying RoboSpatial-Synth

Two deployments share one frozen dataset:

| What | Where | Updates |
|---|---|---|
| Frozen dataset (920 tasks, 390 scenes, no depth) | GitHub Release `data-v1`, asset `robospatial-synth-data-v1.tar.gz` (~232 MB) | Never. It is the benchmark. |
| Public demo | Streamlit Community Cloud, `report/demo.py`, https://robospatial-synth.streamlit.app | On every push to `main` |
| Daily eval | GitHub Actions `eval-daily`, results committed to branch `eval-results` | Daily, once the cron is on |

Secrets never go in the repo, issues, PRs or logs. The examples below use empty placeholders.

## 1. Publish the dataset (once, Role C)

```bash
python -m eval.bundle --data data --out dist/robospatial-synth-data-v1.tar.gz
```

- It refuses to build unless `data/tasks.jsonl` starts with `c4586786e815c853`.
- It writes the archive and a `.sha256` next to it. The same data always gives the same archive sha (`e98f0399…`, pinned as `eval/fetch.py:SHA256`).

```bash
gh release create data-v1 dist/robospatial-synth-data-v1.tar.gz dist/robospatial-synth-data-v1.tar.gz.sha256 --title "Frozen dataset v1" --notes-file dist/NOTES.md
```

Check it from a clean folder:

```bash
python -m eval.fetch --data /tmp/rs-check
```

Don't regenerate the set to reproduce it:
- The scenes carry two generator stamps: 287 × `gen@32eb825` and 103 × `gen@9d5dc65`.
- `main` after #35 makes 918 tasks, not 920.
- The release asset is the source of truth (see the Decisions table in `context/handoff.md`).

## 2. Seed the `eval-results` branch (once, Role C)

The workflow refuses to run until this branch exists, so the first push is a deliberate step.

Use a throwaway worktree so your checkout and its untracked files (`data/`, `dist/`) stay untouched:

```bash
git worktree add --detach ../eval-results-seed
cd ../eval-results-seed && git switch --orphan eval-results
mkdir results && cp -a ../innodata/data/results/. results/
git add results && git commit -m "eval-results: seed from local cache"
git push -u origin eval-results
cd ../innodata && git worktree remove ../eval-results-seed
```

The branch holds only `results/`:
- `<model_id>.jsonl` results.
- `<alias>.meta.json`.
- `.cache/<model_id>.jsonl`, the raw answers, so no call is ever paid for twice.

## 3. Repository secrets for the daily eval

In GitHub, open the repo's **Settings → Secrets and variables → Actions → New repository secret**, and add one secret per Gemini key:

```
GEMINI_API_KEY_1=
GEMINI_API_KEY_2=
GEMINI_API_KEY_3=
GEMINI_API_KEY_4=
GEMINI_API_KEY_5=
GEMINI_API_KEY_6=
```

- Unused slots can stay unset: an empty value is skipped.
- A key that returns 403 is dropped for the rest of the run.

## 4. Run the eval

1. Go to **Actions → eval-daily → Run workflow**, keep the default `er2 gemini-flash`, and click **Run**.
2. Read the run summary table. It shows the following for each model:
   - rows;
   - calls asked;
   - real errors;
   - calls left pending because the daily quota ran out;
   - parse failures.
3. Green means everything worked, or only the quota ran out (eval exit 75). Pending calls are retried on the next run; they are not scored as wrong.
4. Red means a real error, such as a bad key, a wrong model id or a bad request. Answers that came back before the error are still committed to `eval-results`.

**Turning on the daily schedule.** Once a manual run looks right, uncomment the `schedule:` block in `.github/workflows/eval-daily.yml`:
- The cron is `"10 8 * * *"`, 08:10 UTC, just after the Gemini free-tier reset at 00:00 Pacific.
- `.github/` is a shared file, so this goes in a PR with one approval.

**Quota math.** Each key gets 20 calls per model per day. The 100-task subset in two conditions is 200 calls per model, so:
- 5 working keys can do it in about 2 days;
- 1 key needs about 10 days.

## 5. Streamlit app secrets and reboot

The app already exists (repo `happypeepo/innodata`, branch `main`, file `report/demo.py`, Python 3.11). Streamlit reads `report/requirements.txt` because it sits next to the entry file.

1. On share.streamlit.io, open the app's **⋮ → Settings → Secrets** and paste the block below, filled in:

   ```toml
   DEMO_PASSCODE = ""
   DEMO_MAX_CALLS_PER_SESSION = "10"
   DEMO_MAX_CALLS_PER_DAY = "40"
   GEMINI_API_KEY_1 = ""
   GEMINI_API_KEY_2 = ""
   ```

   - Keep the keys at the top level, not under a `[section]`. Only top-level secrets become environment variables, and the Gemini adapter reads environment variables.
   - The app works without any of these: real models just stay locked and visitors get `mock`.

2. Click **Save**, then **⋮ → Reboot app**.
3. The first start downloads the dataset, about 230 MB, so allow a minute.
   - Seeds 1000, 1011 and 1006 render in the background.
   - Results refresh from `eval-results` every hour.

**Check:**
- The Benchmark answers tab lists scenes `s_000000`… with ER 2 and Flash answers.
- The live tab offers only `mock` until the passcode is entered.
- Seed 1000 renders instantly.

**Pitch-day tips**
- Use the pre-rendered seeds.
- Enter the passcode once before going on stage.
- If a model hits its daily quota, the app says so and the Benchmark tab still has every stored answer.
- Gemini free-tier quota resets at 00:00 Pacific (13:30 IST).

## When things go wrong

| Symptom | Cause | Fix |
|---|---|---|
| App shows the small fixture set with a red banner | Release missing or download failed | Check `data-v1` exists, then **Reboot app** |
| `eval-daily` fails at "Restore results" | `eval-results` branch missing | Section 2 |
| `eval-daily` fails at "Fetch" with a sha mismatch | Asset re-uploaded with different bytes | Re-upload the original archive. Never change the frozen set |
| Every model pending every day | All keys out of quota or dropped | Add keys (section 3), or wait for the reset |
| Live call says "rate-limited" | Per-minute limit | Wait a minute |
