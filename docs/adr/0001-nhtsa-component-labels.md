# ADR 0001: Use NHTSA's component field as the labels

Date: 2026-11-25. Status: accepted.

## Context

The classifier needs labels to train on and an answer key to be scored on. The first plan was to
let an LLM pre-label 300 complaints and correct them by hand. That gives too few labels to train
on, takes hours, and favors the LLM, because corrected labels stay close to its first guess.

## Decision

1. The labels are NHTSA's own component field, mapped to 19 classes (`docs/taxonomy.md`).
   There is no manual labelling.
2. Unknown components are dropped. So are components that are not one vehicle part.
3. The task is multi-label: a complaint keeps every class it has.
4. The golden test set is 2,000 random in-scope complaints, with at least 30 per class, never used
   in training. It was first 500, which left 2 complaints in the smallest class.
5. A separate 300 complaints (`tune`) are for prompt tuning and the CI gate (ADR 0002). They are in neither the golden set nor
   the training data. Nothing is ever tuned on the golden set.

## Why multi-label and not "the first component"

We measured the order of components in the 120,277 in-scope complaints with several parts:

- Some parts are nearly always first or last. Air bags come first in 82% of the multi-part
  complaints that include them, lane departure in 13%.
- The order changed over time. From 2016 to 2020 the parts were in A–Z order in 66% to 71% of
  complaints. From 2022 it was 47% to 49%.

So position partly reflects how NHTSA lists components, not which part matters most. Picking the
first would add noise. Multi-label is simple in scikit-learn (one yes/no model per class), and the
LLM can return a list.

## Rejected

- **Manual or LLM-corrected labels:** too few, slow, and biased toward the LLM.
- **First component only:** see above.
- **Keeping "unknown" as a class:** it is the absence of an answer, so nothing useful is learned.

## Limitations

**Label noise**

- **The labels are not a verified truth.** Nobody in this project checked them against the text. A
  score means "agreement with NHTSA's component field", not "correct part".
- **Symptoms and causes get mixed.** A stall may be tagged engine, fuel or electrical. Any of them
  can be reasonable, and a sensible prediction can be scored as wrong.
- **Tags can be incomplete.** Only 0.04% of labelled complaints have more than three classes, so
  further parts may be missing and a correct extra prediction may count as wrong.
- **We could not measure the noise well.** 1,260 texts are shared by several labelled complaints, and 1,168
  (93%) of them always have the same classes. Many of these are probably repeat
  submissions by the same person, so this shows consistency, not accuracy.

**Evaluation**

- **The baseline has a home advantage.** It learns NHTSA's tagging habits from 354,051 examples, while the LLM
  only sees class descriptions. Say this whenever the two are compared, and give the LLM the class
  definitions.
- **Rare classes are still small.** The smallest has 30 golden complaints, so its own score is
  uncertain even though one complaint now barely moves macro-F1. Report the number of examples per
  class and a bootstrap interval.
- **The golden set is for the final score.** Choosing prompts, models or thresholds on it would make
  the score look better than it is. Prompts are tuned on the 300 `tune` complaints. The baseline's own
  settings are chosen by cross-validation on `train`.
- **Re-reading golden results is also tuning.** If prompts are changed after looking at golden
  mistakes, the score is no longer a fair final score. Look at mistakes on `tune` instead.
- **Unknown complaints cannot be scored.** The classifier would help most with the 32,503
  complaints tagged only unknown, but they have no label. They may differ from the ones we test on.
- **Random split, not a time split.** Golden and training complaints come from the same period, so
  scores may be better than on future complaints. In the backtest, a model trained on later
  complaints must not tag earlier ones.
- **Only exact copies are kept out of training.** Reworded copies may remain.
