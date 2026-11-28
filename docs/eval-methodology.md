# Evaluation methodology

How the part classifiers are scored, and which data each step may see.

## What is measured

Each complaint has a list of true part classes (from NHTSA's component field, ADR 0001) and a
list of predicted ones. Each of the 19 classes is scored as its own yes/no question.

| Metric | Meaning |
| --- | --- |
| Precision (per class) | Of the complaints predicted as this part, the share NHTSA also tagged with it |
| Recall (per class) | Of the complaints NHTSA tagged with this part, the share the model found |
| F1 (per class) | The balance of the two (harmonic mean) |
| Macro-F1 | Average F1 over the classes present in the set. Every class counts equally, so rare parts matter |
| Micro-F1 | F1 over all (complaint, class) pairs. Dominated by the big classes |
| Exact match | Share of complaints where the predicted list equals NHTSA's list exactly |
| Misses | Most common (missed class → class predicted instead) pairs: the multi-label confusion table |
| Cost per 1,000 complaints | LLM only, from the token counts the API returns and the price saved with each run |

The code is in `src/metrics.py`, shared by both models, so they are scored the same way.

**These scores mean agreement with NHTSA's component field, not "the correct part".** The
field is filled in by people and is noisy (ADR 0001). The baseline learns NHTSA's tagging
habits from 354,051 examples; the LLM only reads the class descriptions. So the comparison
favours the baseline, and the LLM can be right where it "disagrees".

## Which data each step may use

| Set | Size | Used for | Never used for |
| --- | --- | --- | --- |
| `train` | 354,051 | Fitting the baseline, cross-validation | Final scores |
| `tune` | 300 | LLM prompt tuning, the CI gate, the "last saved baseline" scores | Training |
| `golden` | 2,000 | The final score of each model, once | Tuning anything, reading individual mistakes |

How this is enforced:

- `src/splits.py` refuses to load golden unless the caller passes the `allow_golden` flag.
- A test (`tests/test_eval.py`) fails if any file other than `src/evaluate.py` passes it.
- `src/evaluate.py --final` writes scores only: no texts and no list of wrong complaints.
- `--final` refuses to run a second time for the same model unless `--again` is given.

## Baseline

TF-IDF on words and word pairs, then one logistic regression per class (one-vs-rest).
Settings are chosen by 3-fold cross-validation on a 100,000-complaint sample of `train`, then the
model is fitted on all of `train`. Details and numbers: ADR 0005.

## LLM

Claude Haiku 5.5 with the prompt in `prompts/classify_<version>.txt` and a JSON schema that
only allows the 19 class names. A failed call (refusal, cut off, unreadable) counts as "no
class predicted", so failures lower the score instead of disappearing. Details: ADR 0006.

## Comparing on a subset

If an LLM golden run is incomplete, `src/evaluate.py --compare-on RUN_ID --runs ...` scores the
baseline and the earlier golden LLM runs on exactly the complaints that run answered. It makes no
new API calls, and failures in the other runs still count. Results: `docs/results.md`.

## CI gate

Runs the committed baseline on the committed tune set on every push (ADR 0002, ADR 0005).
