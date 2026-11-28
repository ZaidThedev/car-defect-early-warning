# ADR 0005: Baseline classifier, and committing it for the CI gate

Date: 2026-11-26. Status: accepted.

## Decision

**Model:** TF-IDF on single words and word pairs, then one logistic regression per part class
(one-vs-rest, so a complaint can get several classes). A class is predicted when its probability
is at least 0.5. If no class reaches 0.5, the most likely class is predicted, because every
labelled complaint has at least one part. Code: `src/baseline.py`.

**Vocabulary:**
- Letters only (no numbers), lower case.
- A word or word pair must appear in at least 20 complaints.
- At most 50,000 terms, by frequency.

**Settings by cross-validation:**
- 3 folds on a random sample of 100,000 training complaints.
- Each fold fits TF-IDF on its own training part, so nothing leaks from the scored part.
- Only split = train is used. Tune and golden are never seen in training.

| C | Class weights | CV macro-F1 (mean ± std) |
| --- | --- | --- |
| 1 | none | 0.579 ± 0.005 |
| 1 | balanced | 0.647 ± 0.002 |
| 4 | none | 0.634 ± 0.003 |
| **4** | **balanced** | **0.668 ± 0.002** |

"Balanced" gives rare classes more weight, which helps macro-F1 because every class counts
equally there. The chosen model was then fitted on all 354,051 training complaints. That took
11 minutes, and the cross-validation took 24 minutes.

**Commit the model** (`models/baseline.joblib`, 4,060 KB) so CI can run the gate. CI has no
training data, because data is never committed.

- **Smaller before saving:**
  - The dropped-word list that scikit-learn keeps (`stop_words_`) is deleted.
  - The weights are stored as float32.
- **Size limits:**
  - pre-commit's 1 MB limit skips only this file.
  - A test fails if it grows past 6 MB.
- **Privacy check:**
  - The vocabulary has some common single names ("john", "smith"), each used in 20+ complaints.
  - No word pair has two names in it.
  - No numbers, so no phone numbers, VINs or mileages.

**How the gate works (ADR 0002 rules):**

1. `src/baseline.py` scores a newly trained model on the tune set and applies the gate rules
   against the last saved scores. It refuses to save a worse model unless `--accept-drop` is
   given.
2. It saves the model and `eval/baseline_scores.json`, which holds the tune scores and the
   model's fingerprint.
3. CI runs `src/eval_gate.py` on every push. It fails if the committed model is not the one the
   saved scores belong to, or if the model now scores worse with the committed code and
   libraries. For example, a change to the text preparation or a scikit-learn upgrade.

## Results on the tune set (300 complaints)

| | Value |
| --- | --- |
| Macro-F1 | 0.611 |
| Micro-F1 | 0.669 |
| Exact match (whole part list right) | 0.383 |
| Best classes | steering 0.81, engine 0.79, lighting 0.80, visibility 0.79 |
| Weakest | speed_control 0.28 (12 examples), stability_traction 0.00 (2 examples: a warning, not a failure) |

The tune score is lower than the CV score (0.611 vs 0.668). Two reasons:

- Tune has only 300 complaints, so one complaint moves a small class's F1 a lot.
- The prediction rule differs: CV scored with the 0.5 rule only, and tune adds the top-class
  fallback.

The final number comes from the golden set at the end (`src/evaluate.py --final`).

**Most common misses:** electrical_system confused with power_train, speed_control and the
driver-assist classes. speed_control confused with engine and power_train. These are also
the places where NHTSA's own tagging is most mixed (ADR 0001).

## Tagging all complaints

`src/tag_complaints.py` tags every in-scope complaint: 391,758 in the NHTSA file downloaded on
2026-11-26, with the newest received 2026-11-24. dbt builds `fct_complaint_predictions` from
them, with a contract and 4 tests. The main use is the 34,024 complaints NHTSA tagged only as
unknown, which now have a part. Most of them go to electrical_system (14,021),
structure_latches (9,523), visibility (7,189) and engine (7,063).

The predicted list equals NHTSA's for 53.8% of complaints with a known part. That is **not** a
quality score: most of those complaints were in training.

## Rejected

- **Training in CI:** there is no training data in CI, and it would take over half an hour.
- **Keeping the model out of git:** then the gate could only run on the laptop.
- **Parallel training:** on the 7.8 GB laptop, parallel workers ran out of memory, and then got
  read-only data that the solver refused. Training runs in one process.
- **Tuning thresholds per class:** it would need another held-out set. Thresholds tuned on the
  tune set would make the gate measure its own tuning.

## Limitations

- **The 0.5 threshold over-predicts.**
  - While testing the gate, a threshold of 0.97 (almost always "top class only") scored
    tune macro-F1 0.654, higher than the saved 0.611.
  - The balanced class weights push probabilities up, so 0.5 lets in extra classes.
  - The rule must be chosen by cross-validation on train, not on tune. Tune is the gate's
    yardstick. That is a follow-up, not done here.
- **The gate checks drops, not improvements.** Checked: a broken text step (only the first
  quarter of each complaint) failed the gate, with macro-F1 down 0.091 and back_over_prevention
  down 0.366.
- **The best setting is at the edge of the grid** (C = 4). A larger C might score higher; not
  tried, to keep training under an hour.
- **Agreement, not correctness:** scores measure agreement with NHTSA's component field.
- **Tune is small:** with 300 complaints, per-class scores are noisy. Classes with 10 to 15
  examples can move by about 0.2 F1 between harmless retrains (ADR 0002).
