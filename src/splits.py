"""Load labelled complaints by split, and keep the golden set locked away.

    from splits import load_split, load_tune_set, CLASSES
    odinos, texts, labels = load_split("train")

The golden set is only for the final score (ADR 0002). Loading it needs
the allow_golden flag, and only src/evaluate.py's --final path passes that. A test checks
that no other file in src/ does.
"""

import csv

import duckdb

from load_data import PROJECT_DIR

LABELLED_FILE = PROJECT_DIR / "data" / "processed" / "labelled_complaints.parquet"
TUNE_FILE = PROJECT_DIR / "eval" / "tune_set.csv"
MAPPING_FILE = PROJECT_DIR / "dbt" / "seeds" / "component_to_class.csv"


class GoldenAccessError(RuntimeError):
    """Raised when code that is not the final evaluation asks for the golden set."""


def load_classes():
    """The 19 part classes, sorted, read from the mapping seed (docs/taxonomy.md)."""
    with MAPPING_FILE.open(newline="", encoding="utf-8") as f:
        return sorted({row["part_class"] for row in csv.DictReader(f) if row["part_class"]})


CLASSES = load_classes()


def load_split(split, *, allow_golden=False, path=LABELLED_FILE):
    """Return (odinos, texts, labels) for one split; labels is a list of class lists."""
    if split not in {"train", "tune", "golden"}:
        raise ValueError(f"Unknown split: {split}")
    if split == "golden" and not allow_golden:
        raise GoldenAccessError("The golden set is only for the final score (src/evaluate.py).")
    rows = duckdb.execute(
        f"SELECT odino, text, part_classes FROM read_parquet('{path.as_posix()}') "
        "WHERE split = ? ORDER BY odino",
        [split],
    ).fetchall()
    return [r[0] for r in rows], [r[1] for r in rows], [list(r[2]) for r in rows]


def load_tune_set(path=TUNE_FILE):
    """Return (odinos, texts, labels) from the committed tune set. Works without data/."""
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return (
        [r["odino"] for r in rows],
        [r["text"] for r in rows],
        [[c for c in r["part_classes"].split("|") if c] for r in rows],
    )
