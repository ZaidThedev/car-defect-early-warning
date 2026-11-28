"""Scores for multi-label part predictions. Used for both the baseline and the LLM.

    from metrics import score
    result = score(true_labels, predicted_labels, CLASSES)

Each complaint has a list of true classes and a list of predicted classes. Each class
is scored on its own, as a yes/no question ("is this complaint about brakes?").
"""

from collections import Counter


def score(y_true, y_pred, classes):
    """Return per-class and overall scores as a plain dict (easy to save as JSON).

    macro_f1 averages over the classes that appear at least once in y_true, so a class
    with no examples in this set does not count as a 0.
    """
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have the same length")

    per_class = {}
    for c in classes:
        tp = sum(c in t and c in p for t, p in zip(y_true, y_pred, strict=True))
        fp = sum(c not in t and c in p for t, p in zip(y_true, y_pred, strict=True))
        fn = sum(c in t and c not in p for t, p in zip(y_true, y_pred, strict=True))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[c] = {
            "support": tp + fn,
            "predicted": tp + fp,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }

    present = [c for c in classes if per_class[c]["support"] > 0]
    n = len(y_true)
    tp_all = sum(len(set(t) & set(p)) for t, p in zip(y_true, y_pred, strict=True))
    true_all = sum(len(set(t)) for t in y_true)
    pred_all = sum(len(set(p)) for p in y_pred)
    micro_p = tp_all / pred_all if pred_all else 0.0
    micro_r = tp_all / true_all if true_all else 0.0
    return {
        "complaints": n,
        # 0.0 when nothing is scored (no complaints, or none with a true class).
        "macro_f1": round(sum(per_class[c]["f1"] for c in present) / len(present), 4)
        if present
        else 0.0,
        "micro_f1": round(2 * micro_p * micro_r / (micro_p + micro_r), 4)
        if micro_p + micro_r
        else 0.0,
        # Exact match: the predicted list is exactly the true list.
        "exact_match": round(
            sum(set(t) == set(p) for t, p in zip(y_true, y_pred, strict=True)) / n, 4
        )
        if n
        else 0.0,
        "per_class": per_class,
    }


def confusions(y_true, y_pred, top=15):
    """Most common (missed class, predicted instead) pairs.

    For each complaint, every true class the model missed is paired with every class it
    predicted that was not true. That is the multi-label version of a confusion matrix.
    """
    pairs = Counter()
    for t, p in zip(y_true, y_pred, strict=True):
        missed, extra = set(t) - set(p), set(p) - set(t)
        for m in missed:
            for e in extra or {"(nothing else)"}:
                pairs[(m, e)] += 1
    return pairs.most_common(top)
