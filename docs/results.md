# Classifier results (golden set)

Scored with `src/evaluate.py` on 2026-11-26. Scores are **agreement with NHTSA's component
field**, not "correct part" (`docs/eval-methodology.md`). The baseline learned NHTSA's tagging
habits from 354,051 examples. The LLMs only read the prompt (`prompts/classify_v2.txt`), which was
chosen on the 300 tune complaints. So the comparison favours the baseline.

There are two tables, because the Sonnet run is incomplete (see Limitations):

1. **All 2,000 golden complaints:** baseline and Haiku.
2. **The 1,594 complaints Sonnet answered:** all three models on exactly the same complaints.

## 1. All 2,000 golden complaints (baseline and Haiku)

| Model | Macro-F1 | Micro-F1 | Exact match | Failed calls | Cost for 2,000 | Cost per 1,000 | Median latency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (TF-IDF + logistic regression) | 0.658 | 0.684 | 0.434 | 0 | ~$0 (laptop) | ~$0 | under 1 ms |
| Claude Haiku 5.5, prompt v2 | **0.684** | **0.713** | **0.564** | 26 (network) | $0.36 | $0.18 | 1.2 s |

- **Macro-F1** gives every part the same weight, so rare parts count as much as engine.
- **Exact match** is the share of complaints where the whole part list equals NHTSA's.
- **LLM cost** comes from the token counts the API returned, at the prices stored with each run in
  `eval/llm_runs.csv`. Baseline training took about 35 minutes on the laptop, done once.

## 2. The 1,594 complaints Sonnet answered (all three models)

Same complaints for every model. No new API calls: the earlier golden runs' answers are scored on
this subset (`src/evaluate.py --compare-on`, saved in
`eval/results/compare_on_20261126T160836-golden-v2-b3f29c.json`).

| Model | Macro-F1 | Micro-F1 | Exact match | Failed calls in subset | Cost per 1,000 |
| --- | --- | --- | --- | --- | --- |
| Baseline | 0.664 | 0.682 | 0.436 | 0 | ~$0 |
| Claude Haiku 5.5, prompt v2 | 0.684 | 0.712 | 0.567 | 26 (network) | $0.18 |
| Claude Sonnet 5.5, prompt v2 | **0.713** | **0.741** | **0.603** | 0 | $2.88 |

Sonnet's cost per 1,000 is from its 1,594 answered calls ($4.60). The 406 failed calls were not
billed.

### Per part on the 1,594 (F1)

| Part | Examples | Baseline | Haiku 5.5 | Sonnet 5.5 |
| --- | --- | --- | --- | --- |
| engine | 430 | 0.803 | 0.805 | **0.818** |
| electrical_system | 325 | **0.668** | 0.614 | 0.667 |
| power_train | 270 | 0.668 | 0.688 | **0.717** |
| brakes | 186 | 0.759 | 0.769 | **0.805** |
| steering | 148 | 0.799 | 0.800 | **0.827** |
| fuel_propulsion | 129 | 0.541 | 0.585 | **0.634** |
| forward_collision_avoidance | 96 | 0.609 | 0.659 | **0.685** |
| structure_latches | 87 | 0.667 | 0.690 | **0.751** |
| visibility | 81 | 0.783 | **0.855** | 0.849 |
| speed_control | 80 | 0.370 | **0.463** | 0.458 |
| air_bags | 79 | 0.881 | 0.839 | **0.902** |
| lighting | 66 | 0.750 | 0.815 | **0.818** |
| suspension | 57 | 0.647 | **0.674** | 0.660 |
| wheels_tires | 53 | 0.689 | 0.741 | **0.755** |
| back_over_prevention | 31 | **0.722** | 0.657 | 0.648 |
| stability_traction | 30 | 0.255 | 0.164 | **0.313** |
| seat_belts | 28 | 0.867 | 0.863 | **0.885** |
| seats | 24 | 0.733 | 0.864 | **0.889** |
| lane_departure | 23 | 0.405 | 0.462 | **0.465** |

Classes with fewer than about 50 examples move by several points from a handful of complaints.
Read them as direction, not exact values.

## What it means

- **Haiku beats the baseline by about 2 to 3 macro-F1 points:** 0.684 vs 0.658 on all 2,000 and
  0.684 vs 0.664 on the subset. Its whole part list matches NHTSA's 13 points more often. That is
  with no training examples, at $0.18 per 1,000 complaints.
- **Sonnet is best on the same 1,594 complaints:** 0.713, about 3 points over Haiku and 5 over
  the baseline. It costs 16 times as much per complaint as Haiku.
- **The baseline still wins where NHTSA's tagging is a habit more than a description:**
  electrical_system and back_over_prevention.
- **All three struggle with speed_control, stability_traction and lane_departure.** NHTSA's
  field mixes symptoms (acceleration, warning lights) with parts there.
- **Prompt tuning did not overfit badly:** prompt v2 scored 0.684 and 0.673 on two tune runs,
  and 0.684 on golden.

## Limitations

- **The Sonnet run is partial.**
  - The API credit ran out after 1,594 of the 2,000 golden complaints.
  - The other 406 calls failed with HTTP 400 and were not billed. The credit could not be
    topped up, so the run was not finished.
  - The 406 are not a random sample. Golden is sent in ODINO order, so they are the **newest**
    complaints, received from 2025-10-22 to 2026-11-21.
  - The subset table covers complaints received up to 2025-10-20. If newer complaints are
    easier or harder, Sonnet's number could shift on the full set.
  - Sonnet's full-2,000 numbers (macro-F1 0.626, with the 406 counted as misses) are kept in
    `eval/results/final_claude-sonnet-5-5.json` but are **not a valid score**.
- **Haiku lost 26 calls to network errors** after the SDK's 2 retries.
  - They count as "no part predicted", so Haiku's scores are slightly understated, in both
    tables.
  - All 26 fall inside the 1,594 subset.
  - The SDK now retries 5 times, and `--resume` can re-send failed calls when there is credit.
- **No repeat runs on golden.** The LLMs are not fully deterministic. On tune, two runs of the
  same prompt differed by about 1 macro-F1 point, so differences of 1 to 2 points between
  models are within noise.
- **Agreement, not correctness**, and the comparison favours the baseline (see the top of this
  page).

## How the prompt was chosen (tune set only)

| Prompt | What changed | Tune macro-F1 |
| --- | --- | --- |
| v1 | Class list with short descriptions | 0.640 |
| **v2** | Tag the failing part, not mentioned parts or warning lights; one part unless clearly two; stalling is engine | **0.684, 0.673 (rerun)** |
| v3 | v2 + "add electrical_system for electronics, screens, software" | 0.655 |

v1 predicted 1.74 parts per complaint against NHTSA's 1.34, so v2 asks for fewer. v3 was worse,
so v2 was kept. Golden mistakes were never looked at; only the totals above were read.
