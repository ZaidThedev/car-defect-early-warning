"""Tests for the metrics, the CI gate rules and the golden-set guard."""

import re
from pathlib import Path

import pytest

from eval_gate import check
from metrics import confusions, score
from splits import CLASSES, GoldenAccessError, load_split, load_tune_set

SRC = Path(__file__).resolve().parent.parent / "src"


# --- metrics ---------------------------------------------------------------


def test_score_counts_each_class_as_yes_no():
    y_true = [["brakes"], ["brakes", "engine"], ["engine"]]
    y_pred = [["brakes"], ["brakes"], ["brakes"]]
    result = score(y_true, y_pred, ["brakes", "engine", "seats"])
    brakes, engine = result["per_class"]["brakes"], result["per_class"]["engine"]
    assert (brakes["precision"], brakes["recall"]) == (round(2 / 3, 4), 1.0)
    assert (engine["support"], engine["f1"]) == (2, 0.0)
    # seats has no examples, so it is left out of macro-F1 instead of counting as 0.
    assert result["macro_f1"] == round((brakes["f1"] + 0.0) / 2, 4)
    assert result["exact_match"] == round(1 / 3, 4)


def test_perfect_predictions_score_one():
    y = [["brakes"], ["engine", "seats"]]
    result = score(y, y, CLASSES)
    assert result["macro_f1"] == result["micro_f1"] == result["exact_match"] == 1.0


def test_score_of_nothing_is_zero_not_a_crash():
    empty = score([], [], CLASSES)
    assert (empty["complaints"], empty["macro_f1"], empty["exact_match"]) == (0, 0.0, 0.0)
    no_true_class = score([[]], [["brakes"]], CLASSES)
    assert no_true_class["macro_f1"] == 0.0


def test_confusions_pair_missed_with_predicted_instead():
    pairs = dict(confusions([["brakes"], ["engine"]], [["steering"], []]))
    assert pairs == {("brakes", "steering"): 1, ("engine", "(nothing else)"): 1}


# --- CI gate rules (ADR 0002) ----------------------------------------------


def scores(macro, **classes):
    """Build a score dict: classes are name=(support, f1)."""
    per_class = {n: {"support": s, "f1": f} for n, (s, f) in classes.items()}
    return {"macro_f1": macro, "per_class": per_class}


def saved(macro, **classes):
    return {"tune": scores(macro, **classes)}


def test_gate_passes_small_changes():
    failures, warnings = check(
        scores(0.70, brakes=(40, 0.80), seats=(12, 0.55)),
        saved(0.72, brakes=(40, 0.82), seats=(12, 0.60)),
    )
    assert failures == warnings == []


def test_gate_fails_macro_drop_over_5_points():
    failures, _ = check(scores(0.66, brakes=(40, 0.80)), saved(0.72, brakes=(40, 0.80)))
    assert any("macro-F1" in f for f in failures)


def test_gate_fails_zero_f1_only_for_classes_with_10_examples():
    failures, warnings = check(
        scores(0.70, brakes=(10, 0.0), lighting=(9, 0.0)),
        saved(0.70, brakes=(10, 0.0), lighting=(9, 0.0)),
    )
    assert [f.split(" ")[0] for f in failures] == ["brakes"]
    assert [w.split(" ")[0] for w in warnings] == ["lighting"]


def test_gate_fails_class_drop_over_020():
    failures, warnings = check(
        scores(0.70, brakes=(30, 0.55), seats=(15, 0.61), lighting=(5, 0.1)),
        saved(0.70, brakes=(30, 0.80), seats=(15, 0.80), lighting=(5, 0.5)),
    )
    assert [f.split(" ")[0] for f in failures] == ["brakes"]  # 0.25 drop; seats 0.19 is fine
    assert [w.split(" ")[0] for w in warnings] == ["lighting"]


# --- golden guard (ADR 0002: never tune on golden) --------------------------


def test_golden_cannot_be_loaded_without_permission():
    with pytest.raises(GoldenAccessError):
        load_split("golden")


def test_only_the_final_evaluation_may_load_golden():
    """Tuning code (LLM prompts, baseline training, CI gate) must not unlock golden."""
    allowed = {"evaluate.py"}
    unlocking = {
        p.name for p in SRC.glob("*.py") if re.search(r"allow_golden\s*=\s*True", p.read_text())
    }
    assert unlocking <= allowed


def test_tune_set_has_no_golden_complaints_and_known_classes():
    odinos, texts, labels = load_tune_set()
    assert len(odinos) == len(set(odinos)) == 300
    assert all(texts) and all(set(lbl) <= set(CLASSES) for lbl in labels)


def test_committed_model_stays_small():
    """ADR 0005: the model is committed, so it must stay small (no rare-word vocabulary)."""
    model = SRC.parent / "models" / "baseline.joblib"
    if model.exists():
        assert model.stat().st_size < 6 * 1024 * 1024
