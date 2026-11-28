"""Baseline part classifier: TF-IDF + one logistic regression per part class.

    python src/baseline.py            # cross-validate, train on all of train, save
    python src/baseline.py --accept-drop   # save even if the CI gate rules fail

How it works, in plain words:
1. TF-IDF turns each complaint into word weights. Words that are frequent in this
   complaint but rare overall get a high weight. Single words and word pairs are used.
2. For each of the 19 part classes, a logistic regression learns "is this complaint
   about this part?" (one-vs-rest, so a complaint can get several parts).
3. A class is predicted if its probability is at least 0.5. Every complaint in the
   training data has at least one part, so if no class reaches 0.5, the most likely
   class is predicted anyway.

Only split = train is used for training and cross-validation. The tune set is scored
once at the end, to save the "last saved baseline" scores for the CI gate (ADR 0002).
Why this model and why it is committed: docs/adr/0005-baseline-classifier.md
"""

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, KFold
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MultiLabelBinarizer

from eval_gate import check, print_report
from load_data import PROJECT_DIR
from metrics import score
from splits import CLASSES, load_split, load_tune_set

MODEL_FILE = PROJECT_DIR / "models" / "baseline.joblib"
SCORES_FILE = PROJECT_DIR / "eval" / "baseline_scores.json"

THRESHOLD = 0.5
CV_SAMPLE = 100_000  # cross-validation runs on a random sample of train, to fit the laptop
SEED = 42

# Letters only: no numbers, so mileage, dates or case numbers never enter the vocabulary.
# min_df=20: a word must appear in 20+ complaints, so rare words such as names are left out.
VECTORIZER = {
    "lowercase": True,
    "token_pattern": r"(?u)\b[a-z][a-z]+\b",
    "ngram_range": (1, 2),
    "min_df": 20,
    "max_features": 50_000,
    "sublinear_tf": True,
    "dtype": np.float32,
}
GRID = {
    "clf__estimator__C": [1.0, 4.0],
    "clf__estimator__class_weight": [None, "balanced"],
}


def make_pipeline():
    return Pipeline(
        [
            ("tfidf", TfidfVectorizer(**VECTORIZER)),
            (
                "clf",
                OneVsRestClassifier(LogisticRegression(solver="liblinear", max_iter=1000)),
            ),
        ]
    )


def predict(model, texts):
    """Return a list of predicted class lists, using THRESHOLD and the top-1 fallback."""
    # Columns are in CLASSES order, because training used MultiLabelBinarizer(classes=CLASSES).
    proba = model.predict_proba(texts)
    classes = CLASSES
    out = []
    for row in proba:
        chosen = [classes[i] for i in np.flatnonzero(row >= THRESHOLD)]
        out.append(sorted(chosen) if chosen else [classes[int(row.argmax())]])
    return out


def file_fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def shrink(model):
    """Remove what is not needed to predict, before the model is committed.

    TfidfVectorizer keeps every dropped word in stop_words_ (millions, rare words
    included). Predicting does not use it, so it is deleted. Weights become float32.
    """
    vectorizer = model.named_steps["tfidf"]
    vectorizer.stop_words_ = None
    for est in model.named_steps["clf"].estimators_:
        est.coef_ = est.coef_.astype(np.float32)
    return model


def load_model(path=MODEL_FILE):
    return joblib.load(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--accept-drop", action="store_true", help="save even if the CI gate rules fail"
    )
    args = parser.parse_args()

    binarizer = MultiLabelBinarizer(classes=CLASSES)
    _, texts, labels = load_split("train")
    y = binarizer.fit_transform(labels)
    print(f"train complaints: {len(texts):,}")

    # 1. Choose C and class weights by 3-fold cross-validation on a sample of train.
    rng = np.random.default_rng(SEED)
    sample = rng.choice(len(texts), size=min(CV_SAMPLE, len(texts)), replace=False)
    started = time.time()
    search = GridSearchCV(
        make_pipeline(),
        GRID,
        scoring="f1_macro",
        cv=KFold(3, shuffle=True, random_state=SEED),
        # One process: parallel workers ran out of RAM (7.8 GB laptop) and got read-only data.
        n_jobs=1,
    )
    search.fit([texts[i] for i in sample], y[sample])
    cv_results = [
        {
            "C": p["clf__estimator__C"],
            "class_weight": p["clf__estimator__class_weight"],
            "macro_f1_mean": round(float(m), 4),
            "macro_f1_std": round(float(s), 4),
        }
        for p, m, s in zip(
            search.cv_results_["params"],
            search.cv_results_["mean_test_score"],
            search.cv_results_["std_test_score"],
            strict=True,
        )
    ]
    for row in cv_results:
        print("cv:", row)
    print(f"best: {search.best_params_} ({time.time() - started:.0f} s)")

    # 2. Train the chosen settings on all of train.
    started = time.time()
    model = make_pipeline().set_params(**search.best_params_)
    model.fit(texts, y)
    model = shrink(model)
    print(f"final fit: {time.time() - started:.0f} s")

    # 3. Score the tune set, and apply the CI gate rules against the last saved scores.
    _, tune_texts, tune_labels = load_tune_set()
    tune = score(tune_labels, predict(model, tune_texts), CLASSES)
    saved = json.loads(SCORES_FILE.read_text()) if SCORES_FILE.exists() else None
    if saved:
        failures, warnings = check(tune, saved)
        print_report(tune, saved, failures, warnings)
        if failures and not args.accept_drop:
            raise SystemExit("Not saved: the new model fails the CI gate (use --accept-drop).")

    MODEL_FILE.parent.mkdir(exist_ok=True)
    joblib.dump(model, MODEL_FILE, compress=3)
    result = {
        "saved_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model_file": MODEL_FILE.relative_to(PROJECT_DIR).as_posix(),
        "model_sha256_16": file_fingerprint(MODEL_FILE),
        "model_kb": round(MODEL_FILE.stat().st_size / 1024),
        "train_complaints": len(texts),
        "vocabulary": len(model.named_steps["tfidf"].vocabulary_),
        "settings": {k.split("__")[-1]: v for k, v in search.best_params_.items()},
        "threshold": THRESHOLD,
        "cv": {"folds": 3, "sample": len(sample), "results": cv_results},
        "tune": tune,
    }
    SCORES_FILE.write_text(json.dumps(result, indent=2) + "\n", newline="\n")
    print(f"saved {MODEL_FILE.name} ({result['model_kb']} KB), tune macro-F1 {tune['macro_f1']}")


if __name__ == "__main__":
    main()
