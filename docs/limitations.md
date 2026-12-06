# Limitations

What this benchmark does not show, and why a reader should be careful with the numbers.

## Sim-to-real gap

- **Rendering.** Scenes come from PyBullet's CPU renderer: simple shading with one light direction
  and three brightness presets, hard shadows, and no textures, reflections, motion blur or sensor noise. A model that does well here may still fail on a real
  camera image, and a model tuned on real photos may be slightly handicapped by the synthetic look.
- **Physics.** PyBullet contact and friction are approximations. F8 (what moves when an object is
  removed) and F9 (did the placement succeed) are labelled by re-simulating. They are right *for the
  simulator*, which can differ from a real stack on edge cases (objects that barely balance, rolling
  spheres). We keep a label only when the rerun settles, or when everything still moving has already
  moved more than 2 cm, but the threshold itself is a choice.
- **One fixed camera per scene.** Camera elevation and azimuth vary between scenes, but each
  question is asked from one view. A real robot can move its camera or use a second one.

## Primitive objects

- Objects are boxes, cylinders and spheres in six flat colours, not real household items (YCB
  meshes were left for later). Referring expressions are therefore colour + shape + size + position;
  there is no "the mug with the chipped handle".
- Real objects have handles, transparency, deformable parts and brand text. None of that is tested,
  so the results say little about grasp-point choice on real items.
- F9 places only flat-topped objects (boxes, cylinders) on a target wider than the object, so it
  tests on/off-the-edge outcomes, not careful placement on awkward shapes.

## Template language

- Questions come from templates (at least 3 phrasings per family). Real instructions are messier:
  vague ("the thing next to the cup"), wrong ("the red one" when there are two), or multi-step.
- Every referring expression matches exactly one object by construction. Ambiguity handling,
  asking for clarification, or refusing is not tested.
- In 4 of 64 F9 questions the object is described relative to its own placement target ("the red
  sphere left of the purple cylinder ... on the purple cylinder"), which hints the answer is "no".
  Fixing it changes the frozen set, so it waits until after submission (#38). We make no claim from
  F9 text-only accuracy.
- All models get the same prompt and answer format (normalised `[y, x]` points, the ER-native
  format). That is fair to ER 2 by design. General models were not prompt-tuned, so a model-specific
  prompt might raise their scores.

## Small N

- 920 tasks over 10 families: 100 per family for F1–F8, 64 for F9 and 56 for F10, fewer once
  split by difficulty knob. While model runs are limited by free-tier quota, results start on a
  100-task subset (10 per family), where intervals are wider still. Confidence intervals are wide for single cells (for example, F10 with high occlusion).
  The report always shows 95% bootstrap intervals; differences inside them are not claimed.
- 300 seeds (390 scenes, counting F10 after-images) are generated from one seed range. Tasks from the same scene are not independent,
  but the bootstrap resamples tasks, not scenes, so intervals are somewhat too narrow.
- Repeat runs (variance) cover only a 100-task subset, not the full set.
- F9 and F10 need goal placements and paired renders, so they have fewer tasks than the
  single-image families.

## Budget and model limits

- Our Gemini keys are free tier: 20 calls a day per model per key. The harness rotates several
  keys and caches every answer, so actual spend is $0, but runs take days: the 100-task subset
  comes first, then the full set. The `cost_usd` in results is a list-price estimate. There is no
  room for a sweep over prompts, image sizes or sampling settings.
- Sampling uses each provider's default (several current models reject temperature 0), so answers
  are not deterministic. Variance from the repeat runs is reported instead.
- So far two models are compared: ER 2 and one general model, Gemini 3 Flash. Gemini 3.1 Pro has
  no free-tier quota, and we have no Claude or GPT keys; they can be added through the same
  harness if keys appear. Flash is a fast, cheaper model, so "ER 2 beats a generalist" here
  means beating Flash, not the strongest general models. No open-weight model is included, and
  model versions are previews that may change after our runs.

## Reference answers

- References come from simulator state, never from a model, but the generator and task code can
  still have bugs. Two checks bound this: `validate/independent.py` re-derives answers from the raw
  seg/depth arrays (F8 and F9 can't be re-derived from one image, nor can 41 F5–F7 tasks, mostly F6;
  all are reported as not checkable), and a 49-task human spot-check estimates the reference error
  rate. A 49-task sample can only bound that rate roughly (0/49 allows up to ~6%).
- The visibility thresholds (30% to be a target, 10% to be counted) and the F4 3 cm depth margin are
  design choices. Changing them changes which tasks exist, not how they are scored.
