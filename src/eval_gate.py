"""CI quality gate: is the committed baseline still as good as its last saved scores?

    python src/eval_gate.py

It scores the committed model (models/baseline.joblib) on the committed tune set
(eval/tune_set.csv) and compares with eval/baseline_scores.json. Rules (ADR 0002):

- FAIL if macro-F1 drops more than 5 points (0.05).
- FAIL if a class with 10+ tune examples has F1 = 0.
- FAIL if a class with 10+ tune examples drops more than 0.20 F1.
- WARN for those two class rules when the class has fewer than 10 tune examples.
- FAIL if the model file is not the one the saved scores belong to.

It never loads the golden set. The LLM is never run here.
"""

import json
import sys

MACRO_DROP = 0.05
CLASS_DROP = 0.20
MIN_SUPPORT = 10


def check(current, saved):
    """Compare two score dicts (from metrics.score). Return (failures, warnings)."""
    failures, warnings = [], []
    drop = saved["tune"]["macro_f1"] - current["macro_f1"]
    if drop > MACRO_DROP:
        failures.append(
            f"macro-F1 dropped {drop:.3f} ({saved['tune']['macro_f1']:.3f} -> "
            f"{current['macro_f1']:.3f}), limit {MACRO_DROP}"
        )

    for name, now in current["per_class"].items():
        before = saved["tune"]["per_class"].get(name)
        if now["support"] == 0:
            continue
        problems = []
        if now["f1"] == 0:
            problems.append("F1 is 0")
        if before and before["f1"] - now["f1"] > CLASS_DROP:
            problems.append(f"F1 dropped {before['f1'] - now['f1']:.3f} (limit {CLASS_DROP})")
        for problem in problems:
            message = f"{name} ({now['support']} tune examples): {problem}"
            (failures if now["support"] >= MIN_SUPPORT else warnings).append(message)
    return failures, warnings


def print_report(current, saved, failures, warnings):
    print(f"macro-F1: saved {saved['tune']['macro_f1']:.3f}, now {current['macro_f1']:.3f}")
    print(f"{'class':30} {'n':>4} {'saved':>6} {'now':>6}")
    for name, now in sorted(current["per_class"].items()):
        before = saved["tune"]["per_class"].get(name, {}).get("f1", float("nan"))
        print(f"{name:30} {now['support']:>4} {before:>6.3f} {now['f1']:>6.3f}")
    for w in warnings:
        print("WARNING:", w)
    for f in failures:
        print("FAIL:", f)


def main():
    # Imported here so the rules above can be tested without scikit-learn loading.
    from baseline import MODEL_FILE, SCORES_FILE, file_fingerprint, load_model, predict
    from metrics import score
    from splits import CLASSES, load_tune_set

    saved = json.loads(SCORES_FILE.read_text())
    failures = []
    if file_fingerprint(MODEL_FILE) != saved["model_sha256_16"]:
        failures.append(
            "models/baseline.joblib is not the model in eval/baseline_scores.json. "
            "Retrain with src/baseline.py so the gate checks the new model."
        )

    _, texts, labels = load_tune_set()
    current = score(labels, predict(load_model(), texts), CLASSES)
    rule_failures, warnings = check(current, saved)
    failures += rule_failures
    print_report(current, saved, failures, warnings)
    if failures:
        sys.exit(1)
    print("Gate passed.")


if __name__ == "__main__":
    main()
