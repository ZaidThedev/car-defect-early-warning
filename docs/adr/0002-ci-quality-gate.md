# ADR 0002: CI quality gate on the tune set

Date: 2026-11-25. Status: accepted. The gate code itself is built on Day 2.

## Context

CI should stop a change that makes the classifier worse. The first plan was to score the golden set
on every commit and fail on a drop of 2 points. Two problems: the golden set would start deciding
which changes survive, which is a form of tuning on it, and CI cannot see data that is not in git.

## Decision

1. CI runs the **baseline** on the **committed tune set** (`eval/tune_set.csv`, 300 complaints).
2. CI fails if macro-F1 is more than **5 points** below the recorded score.
3. CI also looks at each class whose **F1 is 0**:
   - 10 or more tune examples: **fail**.
   - Fewer than 10: **warning** only, because a few complaints can cause it by chance.

   The example counts are read from the tune file, not typed into the code.
4. CI also fails if a class with 10 or more tune examples drops **more than 0.20 F1** below its score
   in the last saved baseline. The saved per-class scores are committed with the model.
5. The **LLM evaluation is run by hand**, never in CI, so CI needs no API key and costs nothing. Each
   run is written to the cost log.
6. The **golden set is only for final results** and is never in git or CI.

`eval/tune_set.csv` is the only exception to "never commit data files". Contact details are masked
before it is written, and one complaint naming a private person was left out.

## Why 5 points

On 2026-11-25 we trained a throwaway baseline five times, on five different random 40,000-complaint
slices of `train`, and scored each on `tune`. Nothing was broken, so all differences are noise.
(One of the 300 tune complaints was replaced after this test.)

- Macro-F1 ranged from 0.586 to 0.605, a spread of 1.9 points.
- A 2-point limit would sit almost on top of that noise. A 5-point limit is clear of it.

These five scores only test the gate. They are not a project result.

## Why 10 examples for the zero rule

Today 12 classes have 10 or more tune examples and can fail the build. The other 7 only warn:
`suspension` (9), `wheels_tires` (8), `lane_departure` (7), `air_bags` (7), `seats` (5),
`seat_belts` (4) and `stability_traction` (2).

On three of the throwaway baselines, retrained and scored on the final tune set, the weakest of the
12 was `speed_control` at F1 0.25. So the rule would not have failed a healthy model.
`stability_traction` was at 0 all three times, so expect a warning for it unless the real baseline
does better.

## Risk of the 0.20 per-class rule

In the five harmless retrains, two 10-example classes already moved about this much on their own:
`structure_latches` by 0.21 and `visibility` by 0.19 (max minus min). With 10 examples, one
complaint changes recall by 0.10. So this rule may fail a build that broke nothing. If it does,
compare with the retrain spread before treating it as a real problem.

## Rejected

- **Golden set in CI:** turns the final exam into a practice test.
- **2-point limit:** too close to the noise.
- **LLM in CI:** needs a secret, costs money on every commit, and can change when the provider
  changes the model.

## Limitations

- **The gate can miss one class getting much worse.** Macro-F1 averages 19 classes, so a class that
  drops from 0.60 to 0.10 costs only 2.6 points and passes. The 0.20 rule catches bigger drops,
  but only in the 12 larger classes.
- **The score itself is uncertain.** For one of the five models the bootstrap 95% interval was
  0.532 to 0.622. The gate compares the same 300 complaints each time, so it shows change, not true
  quality. Do not quote it as the project's result.
- **Rare classes are tiny.** `stability_traction` has only 2 tune examples.
- **Prompts are tuned on the same 300 complaints.** That is fine for a regression check, and is why
  the LLM's final score comes from golden only.
- **CI needs a trained model.** CI cannot train the full baseline because the training data is not in
  git. Decided on Day 2: the model is committed (ADR 0005). The gate is `src/eval_gate.py`.
- **Masking is not perfect.** It catches common formats. Dealer names and addresses remain, because they
  are businesses.
