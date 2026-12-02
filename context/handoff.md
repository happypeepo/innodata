# Handoff & Context

> Living doc. **Read before you start, append to the log when you stop.** Decisions go in the Decisions table; don't bury them in chat.

## Current state

- **Phase:** build. **Idea 1 (Tabletop manipulation spatial QA) is locked**, with F9/F10 borrowed from Idea 3.
- **Repo:** scaffolding + full work split in `AGENTS.md`
- **Next:** everyone claims a role in `AGENTS.md` → B commits `schema/` + `fixtures/` (hour 0) → all four streams run in parallel

---

## Background: Gemini Robotics-ER 2

Google DeepMind's embodied-reasoning VLM, launched **2026-07-30**, replacing ER 1.6. It's the "robot brain" that plans and reasons over what the robot sees; low-level control is a separate model.

- **Model IDs:** `gemini-robotics-er-2-preview` (standard) plus a streaming variant for the Live API. Public preview on the Gemini API / AI Studio.
- **Inputs → output:** text, image, video, audio → text. ~131k input / ~65k output tokens.
- **Strengths it claims:** spatial reasoning (pointing, boxes, trajectories), **video moment-finding and task-progress classification**, tool/function calling, multi-robot coordination, safety instruction following / human-proximity awareness.
- **Reported numbers (third-party, unverified):** ~91% moment finding, ~57% progress classification. Progress/success detection is a **visibly weak spot**, which makes it a good target for us.
- **Pricing:** sources disagree. **Check Google's pricing page before any big run.**

Sources: [Google blog](https://blog.google/innovation-and-ai/models-and-research/google-deepmind/gemini-robotics-er-2/) · [API model page](https://ai.google.dev/gemini-api/docs/models/gemini-robotics-er-2-preview) · [Robotics ER overview](https://ai.google.dev/gemini-api/docs/robotics-overview)

**Why build around it:** it's new, it was built for exactly this kind of spatial question, and its output formats (normalised points/boxes) are **machine-checkable**. Comparing it against general-purpose frontier models (Gemini 3.x, Claude, GPT) gives a clean "does a specialist beat generalists, and where?" story.

---

## Shortlisted ideas

All three use **procedural generation**, so ground truth comes free from the generator's own scene data and never from a model.

### Idea 1 — Tabletop manipulation spatial QA ("RoboSpatial-Synth") ✅ CHOSEN

**Application:** a robot arm deciding *what* to grab and *where* on a cluttered table (warehouse picking, kitchen, lab automation).
**Why errors matter:** point at the wrong object and the robot grabs the wrong item. Misjudge "behind/under" and it knocks things over. Say "graspable" when an object is occluded and the grasp fails or damages the item.

- **Images:** cluttered tabletop scenes rendered with Blender / PyBullet / MuJoCo (pick one; PyBullet or BlenderProc is fastest to set up). Free assets: YCB objects or primitives.
- **Task families (the "meaningful variation" axis):**
  1. *Referring pointing:* "point to the red mug left of the bowl" → checked with `point_in_mask`
  2. *Counting under occlusion:* "how many screwdrivers?" → exact match
  3. *3D relations:* behind / on top of / inside / closer to the camera → choice
  4. *Affordance / reachability:* "which object can be picked up without moving another?" → derived from the support/occlusion graph
  5. *Action planning:* "order to clear the table safely" → any valid topological order of the stacking graph
  6. *Counterfactual:* "if the box is removed, what falls?" → physics-sim check
- **Difficulty knobs:** occlusion %, clutter count, distractors (same colour, different shape), lighting, camera angle, object scale.
- **Validation:** geometric checkers built on masks and depth; each task has a `visible_frac` threshold so the evidence really is in the image; human spot-check of ~50 samples to estimate the error rate of the references themselves.
- **Risk:** setting up a 3D renderer can eat a day. **Mitigation:** start with simple primitives and fixed lighting, and add realism later.

### Idea 2 — Industrial gauge & instrument reading (inspection robots)

**Application:** quadruped or wheeled robots doing plant inspection rounds and reading analog gauges, valves and indicator lights (oil & gas, utilities, data centres).
**Why errors matter:** misread a pressure gauge and you miss an overpressure alarm, a safety incident, or an unnecessary shutdown. Numeric errors have a direct cost.

- **Images:** procedurally drawn gauges (PIL/SVG → render) composited onto plant-like backgrounds with perspective warp, glare, blur and dirt.
- **Task families:** single-needle reading (number with tolerance), multi-needle / dual-scale, **non-linear or log scales**, "is the reading in the red zone?" (bool), valve open/closed, comparing two gauges ("which is higher?"), unit conversion.
- **Difficulty knobs:** viewing angle, glare, motion blur, tick density, partially hidden needle, mirror-image scales.
- **Validation:** the needle angle comes from the generator, so the value is analytic. The tolerance comes from tick spacing. Very clean.
- **Pros:** fastest to build and cleanest to verify (safe fallback). **Cons:** less variety in visual *relationships*, which matters for the 20% criterion. Add the multi-gauge/comparison families to cover it.

### Idea 3 — Task-progress & success detection from multi-frame episodes

**Application:** a robot (or a supervising monitor) deciding "is this step done? did it fail? is a human hand too close?", the core of closed-loop autonomy and safety.
**Why errors matter:** a false "success" makes the robot move on with a failed grasp, and errors compound. A missed hand near the gripper is a safety incident.

- **Images:** short simulated episodes (4–8 frames or a short clip) of stacking, sorting or pouring in PyBullet/MuJoCo, with scripted failures injected (drop, misalignment, wrong bin) plus a synthetic hand/arm intruder.
- **Task families:** success / failure (bool), "which frame did the failure happen in?" (index, ±1 tolerance), progress % bucket, "which subgoal is next?", human-proximity violation (distance threshold from sim state), multi-view consistency.
- **Validation:** labels come straight from the simulator state, e.g. object pose vs. goal pose under a threshold.
- **Pros:** targets ER 2's headline feature *and* its reported weak spot (~57% progress classification). Strong findings story. **Cons:** video and multi-frame calls cost more, and the sim plus failure scripting is the most engineering work.

### Recommendation

**Go with Idea 1 as the core, and borrow 1–2 families from Idea 3** (single-frame "is this placement successful?" and a two-frame before/after). That gives the widest reasoning variety (20%) and the strongest geometric validation (25%), and it plays to ER 2's pointing strength. **Keep Idea 2 as the fallback** if 3D rendering isn't working by checkpoint 1.

---

## Evaluation plan (applies to any idea)

- **Models:** `gemini-robotics-er-2-preview` (primary) vs. 2–3 general frontier VLMs. Optionally one open model (e.g. Qwen-VL) as a cheap baseline.
- **Scoring:** deterministic checker per `answer_type` (point-in-mask, IoU ≥ 0.5, exact count, numeric tolerance, set/order validity). No LLM-as-judge for correctness.
- **Breakdowns:** accuracy by task family × difficulty knob, so we can say *where* models break (e.g. "accuracy drops from 90% to 40% once occlusion > 50%").
- **Sanity baselines:** a text-only (no image) run to prove the questions need vision, and a random/majority baseline.
- **Repeatability:** fixed seeds, temperature 0 where supported, 3 runs on a subset to measure variance.

## Async workstreams (no one waits on anyone)

| Stream | Can start immediately with | Hands off |
|---|---|---|
| A — Generator | idea choice | `data/` with `scene.json` + images |
| B — Tasks/Validation | `fixtures/scene.json` | `tasks.jsonl` + validators |
| C — Eval harness | `fixtures/tasks.jsonl` + mock model | `results.jsonl` |
| D — Analysis/Story | `fixtures/results.jsonl` (fake) | report, charts, demo, pitch |

Contracts live in `AGENTS.md`. Integration is a data swap (`--data data/`), not a code merge.

## Checkpoints (fill in times)

- [ ] **CP0** `<time>`: idea locked, AGENTS.md names filled in, schema + fixtures committed
- [ ] **CP1** `<time>`: each stream runs on fixtures; `make smoke` green
- [ ] **CP2** `<time>`: real data → real eval on ≥1 model, ≥100 tasks
- [ ] **CP3** `<time>`: all models, breakdown charts, limitations written
- [ ] **CP4** `<time>`: demo rehearsed, README final

## Budget

- API budget: `<$X>` total. Owner C tracks spend in `results.jsonl`; stop and post here at 70%.

## Decisions

| Date | Decision | By | Why |
|---|---|---|---|
| 2026-11-22 | Repo scaffolded; 3 ideas shortlisted | `<name>` | Kickoff |
| 2026-11-22 | **Idea 1 chosen** + F9/F10 from Idea 3. Idea 2 stays the fallback. | team | Best variation + geometric validation; plays to ER 2 pointing |
| 2026-11-22 | Renderer = PyBullet. Model I/O in ER-native `[y,x]` 0–1000, stored in pixels. | team | Free masks/depth/physics, no GPU; fair to ER 2 |
| 2026-11-24 | **Seg PNG:** 8-bit grayscale. `0` = nothing and the floor plane; table and objects get remapped ids (next row). | Raj (A), Dhruv (B) | ≤20 objects fit in 8 bits; B's point checker scores a `0` pixel as a miss |
| 2026-11-24 | **Table:** not in `objects[]`; fixed seg value `1`; objects get `seg_id` 2, 3, …; `contacts` use `"table"`. | Raj (A), Dhruv (B) | B's generators only loop over `objects[]`, so the table is never a target; F5 can still answer "table" |
| 2026-11-24 | **Colours:** exactly 6 names, each one fixed RGB: red, green, blue, yellow, orange, purple. | Raj (A), Dhruv (B) | Far-apart hues keep referring expressions unambiguous; B's schema allows only these. Check yellow/orange contrast on the wooden table in renders |
| 2026-11-24 | **Shapes/sizes:** box (sides 4–10 cm each), cylinder (Ø 4–8 cm, height 5–15 cm), sphere (Ø 4–8 cm); uniform draws from the seeded rng; no meshes. | Raj (A), Dhruv (B) | Fits the colour + shape naming scheme; B uses size words only when the gap is clearly visible |
| 2026-11-24 | **Fallen/hidden objects:** objects that fall off the table are removed before rendering. Fully hidden objects stay in `objects[]` with `visible_frac: 0`, `pixel_area: 0`, and `null` for `bbox_2d`, `centroid_2d`, `depth_mean_m`. | Raj (A), Dhruv (B) | Keeps the physical scene intact for contacts/occlusion; B's schema accepts the nulls and B skips these objects as targets |
| 2026-11-24 | **Camera:** looks at the table-top centre `(0, 0, 0.625)` from 0.9 m, vertical FOV 50°, near 0.05 m, far 3.0 m. Objects spawn in a 0.6 × 0.4 m area centred on the table. `elevation_deg` = downward pitch, `azimuth_deg` = yaw about +z (default 45°/30°, as in the AGENTS example). | Raj (A) | All spawn-area corners in frame at 1024×768; a 5 cm cube is ~55–90 px wide |
| 2026-11-24 | **Settling:** still = every object < 1 mm/s linear and < 0.01 rad/s angular, checked each step at 240 Hz and held for 24 steps (0.1 s) in a row, cap 2,400 steps (10 s simulated). If the cap is hit, the scene is rendered as-is and a warning is printed. | Raj (A) | Avoids rendering objects mid-roll; bounded runtime |
| 2026-11-24 | **Seed rule:** scene *i* (0-based) uses `seed = --seed + i`; `scene_id = s_{seed:06d}`. | Raj (A) | Matches the AGENTS example (`s_000123` ↔ 123); B's `task_id` builds on it |
| 2026-11-24 | **Paths in `scene.json` are relative to the data folder**, e.g. `"images/s_000123.png"`, `"depth/…npy"`, `"seg/…png"` (AGENTS example shows `data/images/…`). **`AGENTS.md` still needs updating in B's contract PR** (rule 7). | Raj (A), Dhruv (B) | `--data fixtures/` and `--data data/` both resolve the same paths |
| 2026-11-24 | **Per-object number formats:** `bbox_2d = [x_min, y_min, x_max, y_max]` with **inclusive** max (the last mask pixel; width = x_max − x_min + 1). `centroid_2d` = mean `[x, y]` of mask pixels **rounded to int**. `visible_frac` to 3 decimals, `depth_mean_m` to 4. | Raj (A) | Matches the AGENTS example's integer pixels; B's IoU checker must use the same inclusive convention |
| 2026-11-24 | **Contacts top/bottom:** average the pair's contact normals (from `getContactPoints` after settling). If the average is within ~72° of vertical (\|n_z\| ≥ 0.3), the upper body is `top`. Flatter (side-by-side) contacts are not recorded. (First set at 60° / 0.5; lowered the same day after a box leaning ~30° on a cube's edge, n_z = 0.497, was dropped although it falls without the cube. In 60 random scenes, pure side contacts sit below 0.1.) Pairs are object–object and object–table. | Raj (A) | Robust for tipped objects and a sphere wedged between two others; `contacts` only expresses support |
| 2026-11-24 | **Occlusion:** for each object, the full-scene seg pixels under its render-alone mask that belong to another object; `frac` = those pixels ÷ alone pixels, rounded to 3 decimals. A pair is recorded only when `frac` ≥ 0.01. Only objects occlude (the table never does from above). | Raj (A) | Drops few-pixel edge overlaps that would make "free to pick" checks noisy |
| 2026-11-24 | **Knobs are ranges sampled per scene** from that scene's seeded rng (a flag like `--n-objects 9 9` pins a value). Defaults: `--n-objects 3 20`, `--elevation 30 70`, `--azimuth 0 360` (spawn-area corners stay in frame over all of these), `--distractors 0 3`, `--lighting bright normal dim`, `--scale-range 1.0 1.0`. Drawn angles are rounded to 0.1° and the scale to 0.01 before use, so the stored value is the one used. | Raj (A) | One run covers the whole difficulty spread, so D can plot curves |
| 2026-11-24 | **`occlusion` is measured, not controlled:** `difficulty.occlusion` = max over objects of `1 − visible_frac` (a fully hidden object counts as 1.0). | Raj (A) | Spreads naturally with n_objects and elevation; no extra renders |
| 2026-11-24 | **`distractors` = exactly k:** per scene draw k; pick one anchor object; k others share its colour (different shape) or its shape (different colour), 50/50; every other object shares neither, so exactly k objects share an attribute with the anchor and the anchor's colour+shape is unique. Records k. | Raj (A) | Controlled confusers; B still counts per-task distractors itself |
| 2026-11-24 | **`lighting` presets** `bright`, `normal`, `dim` (fixed ambient/diffuse coefficients, same light direction), picked per scene; records the name. Setting light parameters turns on shadows in PyBullet's CPU renderer, so the main render costs ~2×; the render-alone masks don't need lighting and stay at the cheap default. | Raj (A) | Matches the example's `"dim"` |
| 2026-11-24 | **`scale_range` = per-scene size multiplier:** each scene draws f from `--scale-range LO HI` and multiplies every object's size draw by f; records `difficulty.scale = f`. Default 1.0–1.0 keeps the agreed sizes; widening it needs Dhruv's OK (it changes his size ranges). | Raj (A) | Object scale as a difficulty axis without breaking the agreed sizes by default |
| 2026-11-24 | **`counterfactuals: {}` and `pair: null`** are written in every generated scene (B's schema requires both). `{}` means "none computed"; whoever builds counterfactuals/F10 pairs fills them in. | Raj (A) | Scenes validate against `schema/scene.schema.json`; B's F8/F10 generators simply produce no tasks from them |
| 2026-11-24 | **If the distractor anchor falls off the table, the scene is rebuilt** from the same seed's rng stream (next draws; knob values kept), up to 10 attempts. `distractors` is therefore always an exact integer. | Raj (A) | Happened in 1 of 300 scenes; keeps the field schema-valid and exact |
| 2026-11-25 | **Stacking knob `--stack-frac LO HI`** (default 0.0–0.35): each scene draws a fraction f and drops round(f × n) of its objects (the last ones spawned) onto an earlier box or cylinder (±1 cm). Records **`difficulty.stacked`** = measured number of objects resting on another object (an additive optional key, like `scale`). | Raj (A) | Before: 0.73 object-on-object contacts/scene, 47% of scenes with any stack, 3% with a 3-high chain, too thin for F5/F7. In a 60-scene test, planting 20% gave 97% / 23%, and 35% gave 100% / 53% |
| 2026-11-25 | **`manifest.json` per output folder** records the full knob ranges and each run (`seed`, `n`, `generator_version`). `python -m gen` refuses to write into a folder whose manifest has other ranges. **Shared rebuild API in `gen/scene.py`** (agreed with Dhruv for F8/F10; Role A owns and fills the `counterfactuals`, `goal` and `pair` data, B reads it, see the 2026-11-27 row): `build_scene(seed, ranges) -> Sim` (the settled world, objects carrying scene.json's ids), `settle(sim) -> bool`, `render(sim, camera=None) -> rgb, depth, seg` (seg already in our values). `ranges` must be the run's (`load_ranges(data_dir)`), because the knobs are drawn from the scene's rng before the objects. | Raj (A), Dhruv (B) | The same seed with other ranges is a different scene. One rebuild path keeps counterfactuals/pairs consistent with scene.json |
| 2026-11-27 | **Role A owns the F8/F9/F10 scene data:** `counterfactuals` (F8), `goal` (F9) and `pair` (F10) in `scene.json`, built with the shared rebuild API. B's generators read them; B's validators check them. Targets: **F8 by 28 Nov, F9 + F10 by 30 Nov**; if either misses CP2, C runs F1–F7 first. | Raj (A), Dhruv (B) | `AGENTS.md` lists these under A; they need the simulator in `gen/`; and the role that makes the labels shouldn't also be the one that checks them (proposed by Dhruv on PR #9) |
| 2026-11-27 | **Counterfactuals (F8):** for each object that supports another one (the `bottom` of an object-on-object contact), the settled state is saved, that object is moved out of the world (same as deleting it), the rest re-settles with the agreed stillness rule, and every object whose **centre moved > 2 cm** is listed in `counterfactuals[o].moved` (objects that fall off count). Then the state is restored exactly. If the re-settle hits the 2,400-step cap, positions are measured at the cap and a warning is printed. | Raj (A) | AGENTS.md's "> 2 cm" taken literally; every supporting object gets an entry; starting from the saved state means the removal starts from exactly the world in scene.json |
| 2026-11-27 | **F10 pairs:** `--pair-frac` (default 0.33). Each scene decides from its own rng *after* all other draws, so unpaired scenes are unchanged. A paired scene is written as `s_XXXXXXa` (a normal scene, so F1–F9 still apply) plus an after-scene `s_XXXXXXb`, both with `pair: {before, after, moved: [id]}`. The moved object is picked at random among objects with nothing resting on them and ≥ 30% visible. It is relocated (same tilt, random yaw) to a free spot in the spawn area 10–25 cm away, then everything settles. A placement counts only if no other object moved > 5 mm, the object ended ≥ 10 cm from where it was, and it is ≥ 30% visible after. Up to 10 attempts; otherwise the scene stays unpaired as `s_XXXXXX`. `pair_frac` is recorded in `manifest.json`. | Raj (A) | Exactly one moved object (B rejects more); about 100 pairs per 300 scenes; the before-scene stays usable for F1–F9 |
| 2026-11-27 | **F9 goal scenes:** `--goal-frac` (default 0.33), using the same per-scene draw as pairs (r < pair_frac → pair; next goal_frac → goal; else plain), so plain scenes and pairs are unchanged. A free object (nothing on it) is placed `"on"` a flat-topped free object (a box, or an upright cylinder; never the table): it is dropped from 2 cm above the target top with a horizontal offset aimed near the centre (half the attempts) or near/past the edge (the other half), then everything settles. **`success`** = after settling, the contacts include {top: object, bottom: target} and the object does not touch the table. The label always comes from re-settling, never from the aim. An attempt is kept only if both objects are ≥ 30% visible, the placed object stays on the table, and the result isn't ambiguous: resting on the target *and* on other objects (but not the table) is discarded and retried, so every success rests on the target alone. Up to 10 attempts, else the scene stays plain. The goal scene keeps its normal id (it is a normal scene for F1–F8). `goal_frac` is recorded in `manifest.json`. | Raj (A) | AGENTS.md: F9 labels come from re-simulating; B supports only `"on"`; centre/edge aims keep success and failure roughly balanced |
| 2026-11-30 | **Run time accepted at ~17–19 min per 300 seeds** (390 scenes, 8 workers on Raj's MacBook), over the ~15 min target in AGENTS.md's Role A "Done when". No output-changing speed-up (counterfactuals on `b` scenes, an earlier counterfactual re-settle cap and shadowed main renders all stay). Measured idle: 1,121 s wall, 6,107 s CPU. | Raj (A) | The ~15 min target was set before F8–F10 moved to Role A; they add ~1/3 of the per-scene CPU. The remaining levers would change labels or reverse the lighting decision for a few minutes saved |
| 2026-12-01 | **Task set frozen**: `gen --seed 0 --n 300` @ main + `tasks --seed 0` → 390 scenes, 920 tasks (F1–F8 100, F9 64, F10 56); `data/tasks.jsonl` sha256 `c4586786e815c853…`, `data/subset_100.txt` (`python -m eval.subset --seed 0`) sha256 `818607a719357450…`. Identical counts to B's 2026-11-30 run. | `@happypeepo` (C) | All results are on this set; regenerate with the same seeds to reproduce. |
| 2026-12-01 | **Models: ER 2 + Gemini 3 Flash** (`gemini-3-flash-preview`). Our Gemini keys are free tier: Gemini 3.1 Pro returns 429 (no quota); no Claude/OpenAI keys. Harness rotates across `GEMINI_API_KEY_1..N`. Costs in results are list-price estimates; actual spend $0. | `@happypeepo` (C) | Claude/GPT/Pro join later via cache if keys appear (issue). |
| 2026-11-24 | `parsed` is in storage format: points `[x, y]` pixels, boxes `[x1, y1, x2, y2]` pixels. C converts from the model's `[y, x]` 0–1000. Fixes the `[350, 441]` results example. | lead (proposed by B) | Checker reads `parsed`; one coordinate order everywhere |
| 2026-11-24 | Answer shapes per `answer_type`: `point`, `bbox`, `count`, `choice`, `bool`, `sequence`, `set` as same-named keys in `parsed` and `reference`. | lead (proposed by B) | C's parser and B's checker agree |
| 2026-11-24 | Choice/sequence/set questions list lettered options; models answer with letters; `reference.options` maps letter → object id. | lead (proposed by B) | Exact grading without an AI judge |
| 2026-11-24 | Paths in `scene.json` / `tasks.jsonl` are relative to the data folder (`images/s_000123.png`). | lead (proposed by B) | `--data fixtures/` and `--data data/` both work |
| 2026-11-24 | F3 counts `visible_frac ≥ 0.10` and drops tasks with a match in (0, 0.10). F6 free-to-pick = nothing rests on it and `visible_frac ≥ 0.30`. | lead (proposed by B) | Fair counting; graspable means visible |
| 2026-11-24 | F8: `score()` returns raw F1 (partial credit); headline accuracy counts F1 = 1.0 only. | lead (proposed by B) | Docs gave no threshold |
| 2026-11-24 | Human spot-check results committed as `validate/evidence/human_check_seed<N>.jsonl`. | lead (proposed by B) | `data/` is gitignored; judges need the evidence |
| 2026-11-24 | Unit tests in `validate/tests/` with pytest and a `make test` target. | lead (proposed by B) | |
| 2026-11-25 | **C plan approved** (`eval/PLAN.md`): one prompt for all models, lenient-extraction/strict-meaning parser, B's `score()` used directly (no stub), cache = resume, `--dry-run` + `--budget-usd`, run config in `results/<model>.meta.json` (no result-schema change). | lead (C) | See PLAN.md §3–4 |
| 2026-11-25 | PRs #1 and #2 merged (merge commits, so #3–#8 stay stacked cleanly; #3 now targets `main`). | lead | Unblocks C (`score()`) and A (schema on main) |
| 2026-11-25 | **`Makefile` owned by C.** `make smoke` = schema.check fixtures → tasks → mock eval → report → pytest; each stage runs only once its package is on `main`, so nobody needs to edit the Makefile in their PR. `make test`, `make gen`, `make tasks` too. | lead (C) | A and B were both blocked on it |
| 2026-11-25 | Models: ER 2 + one Gemini generalist + one Claude + one GPT (IDs TBD by lead). Official SDKs (`google-genai`, `anthropic`, `openai`). ER 2 main run at default thinking budget, ablation on a 100-task subset. | lead (C) | Specialist-vs-generalist story at sane cost |
| 2026-11-25 | Real eval runs on locally regenerated `gen --seed 0 --n 300` + `tasks --seed 0`; `tasks.jsonl` frozen (sha in meta.json) before any paid run. If F8/F10 data isn't ready by CP2, run the other families first and add those later. | lead (C) | Same tasks for every model; don't block on counterfactuals |
| 2026-11-26 | **Models (defaults):** ER 2 `gemini-robotics-er-2-preview`, `gemini-3.1-pro-preview`, `claude-opus-5-5`, `gpt-6.1-sol` (`--model er2|gemini-pro|claude|gpt`, `--model-id` overrides). gemini-pro/gpt ids and all prices still to verify. **API budget $100**, post here at $70. | lead (C) | Lead said "use your defaults" |
| 2026-11-26 | **Sampling = provider defaults** (no temperature 0); variance from 3× repeats on the 100-task subset. | lead (C) | Several current models reject/advise against temp 0 |

## Open questions

- Which comparison models do we have API access to? (list keys/accounts here)
- Who owns which role? (claim in `AGENTS.md`)
- API budget amount?

## Log (append newest at the bottom)

```
[YYYY-MM-DD HH:MM] <name> (<role>): done: ... | next: ... | blocked on: ...
[2026-11-24 12:19] Dhruvk2004 (B): done: claimed Role B in AGENTS.md; sent contract questions (parsed coord order, answer shapes, option naming, paths) to lead | next: schema/ + fixtures/ on branch schema/v1-contracts-fixtures | blocked on: none
[2026-11-24 15:20] Dhruvk2004 (B): done: schema/ (3 JSON Schemas + python -m schema.check --data <dir>), fixtures/ (5 scene files, 16 tasks F1–F10, mock results), validate/tests, AGENTS.md contract updates + Decisions rows for the 8 lead-approved defaults | next: validate/checkers.py | blocked on: team confirming Raj's Role A option-A picks (seg 0/1, 6 colours, 3 shapes, hidden-object nulls) that the schema uses
[2026-11-24 15:21] Raj-Shah19 (A): done: Phase 0 (py3.11 venv, pybullet), Phase 1 decisions logged above, Phase 2 one scene end to end (gen/scene.py: spawn, settle, RGB/depth/seg, scene.json job-1 fields, byte-identical per seed) | next: Phase 3 per-object facts (bbox, centroid, pixel_area, visible_frac, depth_mean_m) | blocked on: B's schema/ to validate scene.json against; AGENTS.md path example needs B's contract PR; Role A claim not pushed (no write access yet)
[2026-11-24 16:13] Dhruvk2004 (B): done: validate/checkers.py (point_in_mask, point_in_any_mask, bbox_iou, exact, topo_order_valid, set_f1 + score() and load_scene()), 65 new unit tests, mock results re-score to the stored values | next: tasks/ pipeline + F1, F2, F4, F9 templates | blocked on: Phase 1 PR review (this branch is stacked on it); C to swap eval/checkers_stub.py for validate.checkers once merged
[2026-11-24 16:18] Raj-Shah19 (A): done: Phase 3 per-object facts in scene.json (bbox_2d inclusive, centroid_2d int, pixel_area, visible_frac via render-alone, depth_mean_m; fully hidden objects get nulls), byte-identical per seed | next: Phase 4 contacts + occludes | blocked on: B's schema/ to validate against; pushes (no write access yet)
[2026-11-24 16:22] Dhruvk2004 (B): done: tasks/ pipeline (python -m tasks --data <dir> --seed N [--out]), referring-expression builder with uniqueness check, F1/F2/F4/F9 templates (3 phrasings each), 18 tests; 25 schema-valid tasks from fixtures, byte-identical per seed | next: F3, F5, F6, F7, F8, F10 | blocked on: phase 1 and 2 PR reviews (this branch is stacked on them)
[2026-11-24 16:34] Raj-Shah19 (A): done: Phase 4 contacts (contact-normal rule, |n_z| >= 0.3; side contacts skipped) + occludes (>= 1% of the back object's alone-pixels) in scene.json, byte-identical per seed | next: Phase 5 CLI + difficulty knobs | blocked on: B's schema/; pushes (no write access yet); render speed (~2 s/render) to fix in Phase 6
[2026-11-24 16:37] Dhruvk2004 (B): done: F3, F5, F6, F7, F8, F10 generators + shared lettered-option builder (tasks/options.py); all ten families generate from fixtures (43 schema-valid tasks, byte-identical per seed); 108 tests | next: validity rules, balancing, data/validation_report.json | blocked on: PR #1-#3 reviews (this branch is stacked on #3)
[2026-11-24 17:16] Dhruvk2004 (B): done: validate/rules.py (re-checks every task: visibility, uniqueness, F4 margin, re-simulation labels, contacts), validate/balance.py (even answers, F3 count cap, per-family cap 100, correct letter spread), validate/report.py; python -m tasks now writes validation_report.json; 126 tests | next: run on A's real scenes (phase 6) | blocked on: A's first data/ batch; PR #1-#4 reviews (this branch is stacked on #4)
[2026-11-24 17:47] Dhruvk2004 (B): done: validate/independent.py re-derives answers from seg/depth/camera only (never contacts/counterfactuals/goal/pair.moved): F1-F7 + F10 checked, F8/F9 reported as not checkable (physics). Report now has independent agreement % per family (100% on fixtures, 35 checkable tasks). Fixture depth is now per-pixel ray-cast surface depth (images/seg unchanged). 139 tests | next: human spot-check tool (phase 8) | blocked on: A's real scenes for phase 6; PR #1-#5 reviews (stacked on #5)
[2026-11-24 18:04] Dhruvk2004 (B): done: validate/spotcheck.py (50 tasks spread across families, seeded; reference drawn as outlines so true colours stay visible; y/n/s/q with notes; saves to validate/evidence/human_check_seed<N>.jsonl and resumes); python -m tasks copies verdicts into validated.human and the agreement % / reference error rate into the report; 146 tests | next: run the 50-task check on A's real scenes, then phase 9 | blocked on: A's real scenes; PR #1-#5, #7 reviews (stacked on #7)
[2026-11-24 18:07] Raj-Shah19 (A): done: Phase 5 CLI `python -m gen --seed --n --out` + knob ranges (n_objects, elevation, azimuth, distractors exact-k, lighting presets, scale) and the difficulty block; byte-identical per seed | next: Phase 6 300-scene run + speed-up | blocked on: speed (~50-85 s/scene single process); pushes (no write access yet); B's schema/
[2026-11-24 18:46] Raj-Shah19 (A): done: Phase 6: `python -m gen --seed 0 --n 300 --out data/` makes 300 scenes in 11.3 min (8 workers), byte-identical on re-run; `python -m gen.check` passes 300/300 | next: Phase 7 (needs push access, Makefile/make smoke) | blocked on: pushes (no write access yet); B's schema/; note stacking is thin (221 object-on-object contacts in 300 scenes) for F5/F7
[2026-11-24 18:56] Raj-Shah19 (A): done: scene.json now validates against B's schema/scene.schema.json (counterfactuals {}, pair null; anchor-fell scenes rebuilt); 300 scenes regenerated in 7.7 min, schema.check + gen.check pass | next: Phase 7 | blocked on: pushes (no write access yet); Makefile/make smoke
[2026-11-25 18:08] Raj-Shah19 (A): done: --stack-frac knob (default 0-0.35) + difficulty.stacked; 300 scenes regenerated: 631 object-on-object contacts (was 221), 87% of scenes stacked, 21% with 3-high chains; schema.check + gen.check pass | next: Phase 7 | blocked on: pushes (no write access yet); Makefile/make smoke; re-time 300-scene run on a quiet machine (13.5 min under load avg 66-190)
[2026-11-25 18:27] Raj-Shah19 (A): done: manifest.json per output folder (ranges + runs; mismatched ranges refused) and the build_scene/settle/render API for B's counterfactuals/F10. Output unchanged: 8 seeds byte-identical to the 300-scene set, and a rebuilt Sim reproduces scene.json ids/poses and the saved images exactly | next: Phase 7 | blocked on: pushes (no write access yet); Makefile/make smoke
[2026-11-25 18:34] Raj-Shah19 (A): done: pushed: Role A claim on main (7014db1); branch gen/scene-generator with the generator (scene.json valid against B's schema, 300 scenes, --stack-frac) | next: tell Dhruv; Phase 7 (make smoke + PR) | blocked on: Makefile/make smoke
[2026-11-25 23:30] happypeepo (C): done: claimed Role C; eval/PLAN.md; merged #1 + #2; Makefile (`make smoke` / `make test`, stages auto-enable as packages land) green on main (76 tests) and with B's stack (146); SDK deps + .env.example | next: Phase 1 eval harness on fixtures with the mock model | blocked on: model IDs + API budget (lead); F8/F10 real data needs an owner (A/B); Role D unclaimed
[2026-11-26 00:30] happypeepo (C): done: Phase 1 eval harness (branch eval/phase1-harness, stacked on #9): mock model, one prompt for all models, parser ([y,x] 0-1000 -> [x,y] px), cache = resume, results rebuilt + schema-validated every run; `make smoke` now runs mock eval (image + text_only); 34 eval tests, smoke green alone (110) and with B's stack (180) | next: Phase 2 real adapters | blocked on: model IDs + API budget (lead)
[2026-11-26 01:30] happypeepo (C): done: Phase 2 (branch eval/phase2-adapters, stacked on #10): Gemini/ER 2, Claude, OpenAI adapters (tested against fake clients), retries with back-off, pricing table, --dry-run, --budget-usd, .env loading; 45 eval tests, smoke green (121) | next: live pilot (3 tasks per model) as soon as keys are in .env, then freeze prompt; Phase 3 needs A's 300 scenes regenerated locally | blocked on: API keys; verifying gemini-pro/gpt ids + prices
[2026-11-27 16:01] Raj-Shah19 (A): done: accepted ownership of counterfactuals/goal/pair (F8/F9/F10) data; Phase 8 added to gen/tasks-raj.md | next: 8.1 counterfactuals (target 28 Nov), then F10 pairs + F9 goal scenes (target 30 Nov) | blocked on: design calls for 8.1–8.3 (Raj); Makefile/make smoke (C's PR #9)
[2026-11-27 16:38] Raj-Shah19 (A): done: 8.1 F8 counterfactuals in scene.json (615 entries / 300 scenes; schema.check + gen.check pass; B's tasks gives 188 F8 tasks on real data) | next: 8.2 F10 pairs + 8.3 F9 goal scenes (target 30 Nov) | blocked on: design calls for 8.2/8.3 (Raj); Makefile/make smoke (C's PR #9)
[2026-11-27 16:40] Dhruvk2004 (B): done: first run on A's real scenes (gen --seed 0 --n 300 @fd58561 + tasks --seed 0): 700 tasks F1-F7 (100 each), 0 rule failures, independent check 100% on 661 checkable tasks, closed-answer baselines near chance; fixed F5 blind 'table' guess (56% vs 25% chance: table now always offered and kept at chance share; baseline measures fixed-option guessing) and F7 leaning stacks (skipped); 151 tests | next: 50-task human spot-check on these tasks, then F8/F9/F10 once A's data lands | blocked on: PR #3-#5, #7, #8 reviews (stacked on #8); Makefile in #9
[2026-11-27 17:07] Raj-Shah19 (A): done: 8.2 F10 pairs (--pair-frac 0.33): 300 seeds -> 390 scenes, 90 a/b pairs; schema.check + gen.check pass 390/390; B's tasks gives 69 F10 tasks on real data | next: 8.3 F9 goal scenes (target 30 Nov) | blocked on: 8.3 design calls (Raj); re-time the full run on a quiet machine (18 min under load avg 150+)
[2026-11-27 18:00] hritz23 (D): done: claimed Role D; report/ (python -m report --results <dir> [--tasks] [--out report/out]): accuracy by model x family and x each difficulty knob, bootstrap 95% CIs over tasks (runs averaged per task), image vs text-only gap, run spread, cost/latency -> summary.json/.md, CSVs, index.html with inline SVG charts (no new deps); make smoke green with C's Makefile + mock eval | next: failure gallery, docs/application.md + limitations.md | blocked on: push access for hritz23 (gen/counterfactuals with F8/F9/F10 data is ready locally)
[2026-11-27 20:00] hritz23 (D): done: docs/application.md + docs/limitations.md; failure gallery in python -m report (wrong answers drawn on the image vs the reference, grouped: wrong referent, off-object, relation flip, over/under-count, wrong support, unsafe order, wrong fallout set, false success/failure, wrong change, unparseable; counts per model); make smoke green with C's branch (135 tests) | next: Streamlit demo, README, pitch | blocked on: push access for hritz23
[2026-11-27 21:00] hritz23 (D): done: README rewritten (setup, make smoke, full-run commands checked end to end on a scratch merge of all branches with 12 real scenes: F8 8 / F9 1 / F10 2 tasks, smoke 213 tests); Streamlit demo report/demo.py (browse stored answers with overlay + ✓/✗, or render a new seed and ask models live; mock tested, real models untested without keys) | next: pitch talk track | blocked on: push access for hritz23; nothing writes data/subset_100.txt yet (C phase 3)
[2026-11-27 22:00] hritz23 (D): done: pushed gen/counterfactuals and report/analyze (PRs to open from the browser); docs/pitch.md: 5-minute talk track, one section per judging criterion, with speaker suggestions, demo checklist and likely judge questions; real numbers left as ‹…› to fill from report/out/summary.md and validation_report.json after the full run | next: fill pitch numbers once real model runs land; slides if the team wants them | blocked on: real model results (keys + C's full run)
[2026-11-28 09:30] Raj-Shah19 (A): done: 8.3 F9 goal scenes (--goal-frac 0.33): 99 goal scenes, 51 success / 48 fail; schema.check + gen.check 390/390; B's tasks: F8=192, F9=69, F10=69 on real data. Phase 8 complete (F8/F9/F10 all ahead of the 30 Nov target) | next: re-time the full run awake + on power (CPU time ≈ 14 min over 8 workers); PR for these commits | blocked on: Makefile/make smoke (C's PR #9)
[2026-11-30 11:41] Raj-Shah19 (A): done: re-timed the full run awake + on power: 300 seeds (390 scenes) in 16.8 min wall / 5,253 s CPU with 8 workers, under load avg 55-128 from other apps; byte-identical to the 28 Nov set | next: decide whether to speed up (target ~15 min) | blocked on: none
[2026-11-30 12:25] Raj-Shah19 (A): done: most-expensive-first scheduling (stragglers 4.6% -> 0.5%, output unchanged); 300 seeds still 18.1 min wall under load avg up to 60 from other apps (CPU time suggests ~11-12.5 min idle) | next: time once on an idle machine, or apply an output-changing speed-up | blocked on: none
[2026-11-30 13:32] Raj-Shah19 (A): done: idle re-time: 300 seeds (390 scenes) = 18.7 min on this MacBook (6,107 s CPU, 8 workers). Correction: the high load averages come from the generator itself, not other apps; realistic time is ~17-19 min with F8-F10 | next: decide how to get under ~15 min (cut per-scene work) | blocked on: Raj's call
[2026-11-30 13:45] Raj-Shah19 (A): done: accepted ~17-19 min per 300 seeds as Role A's run time (Decisions row); no output-changing speed-up | next: 8.4 PR for the commits since #12 | blocked on: Makefile/make smoke (C's PR #9)
[2026-11-30 16:19] Dhruvk2004 (B): done: ran tasks on A's F8/F9/F10 scenes (gen --seed 0 --n 300 @1df3ed2: 390 scenes in 12.8 min): 920 tasks (F1-F8 100 each, F9 64, F10 56), 0 rule failures, independent check 100% on 715 checkable tasks (F10 56/56; F8/F9 are physics, not checkable), F9 labels match A's contacts 99/99; added an F8 blind baseline to the report (exact match, the headline: best blind 0.24 vs 0.265 chance; 'tick every option' gets raw F1 0.437, so report F8 as exact match); moved the 27 Nov line inside the log block; 153 tests | next: 50-task human spot-check on these tasks | blocked on: PR #3-#5, #7, #8, #15 reviews; a PR for A's F8/F9/F10 commits
[2026-11-30 20:17] Dhruvk2004 (B): done: 50-task human spot-check on the 920 F1-F10 tasks (data from gen @1df3ed2, tasks seed 0, spotcheck seed 0): 49 checked (5 per family, F6 4; 1 skipped), 49 agree = 100%, reference error rate 0%; one F9 'n' was a typo and is corrected in its note; verdicts in validate/evidence/human_check_seed0.jsonl, picked up by python -m tasks (validated.human + report human_check) | next: re-check any stale verdicts if A's generator output changes; final numbers for D | blocked on: PR #3-#5, #7, #8, #15 reviews; a PR for A's F8/F9/F10 commits
[2026-12-01 01:37] happypeepo (C): done: merged #9 #10 #11 (C), #3 #4 #5 #7 #8 #15 (B), #16 (A: F8-F10), #14 (D) into main; handoff/AGENTS/.gitignore conflicts kept both sides; make smoke green (218 tests). #13 left open: duplicates #16 (only contact_sheet.py still wanted) | next: live pilot, regenerate 300 seeds, subset_100, freeze tasks | blocked on: none
[2026-12-01 03:30] happypeepo (C): done: live pilot (ER 2 + Gemini 3 Flash OK; Pro no free quota); regenerated 300 seeds = 920 tasks identical to B's run, frozen (sha c4586786e815c853…), subset_100; issues #17-#24 filed per role, AGENTS rule 9 (issues = to-do list); PR #25. Early read on ~37 answered tasks/model: image ~0.85 vs text-only 0.24-0.33, parse failures ≤2 | next: full runs | blocked on: free-tier quota 20 calls/day/model/key (#23), Claude/GPT/Pro keys (#24)
[2026-12-01 09:50] happypeepo (C): done: merged #25 (C phase 3), #13 (both F8-F10 paths now on main, dedupe tracked in #17), #26 (eval --offline: rebuild results from cache, no API calls); D's report runs end to end on real ER 2 + Flash rows (153 rows, preliminary) | next: subset_100 image for both models at the 13:30 IST quota reset, then zip results for D (#21) | blocked on: free-tier quota (#23), Claude/GPT/Pro keys (#24)
[2026-12-02 15:50] Dhruvk2004 (B): done: #19 ticked the 8 Role B boxes in AGENTS.md (read as the one final tick before rule 9) + a status line: 920 tasks on the frozen set, F9/F10 limited by 99 goal / 90 pair scenes; confirmed the frozen sha c4586786e815c853 is byte-identical to B's 2026-11-30 run, so the #20 numbers hold (920 tasks, 0 rule failures, independent 100% on 715, human 49/49) | next: comment on #20; pitch section 2 numbers with D; optional bbox_iou inclusive-max fix if C agrees | blocked on: none
```
