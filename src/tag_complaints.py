"""Tag every in-scope complaint with the baseline model.

    python src/tag_complaints.py

Reads fct_complaints from the dbt warehouse, masks the text the same way as the
training data (build_labels.MASK), predicts part classes with models/baseline.joblib,
and writes data/processed/baseline_predictions.parquet. dbt turns that file into the
fct_complaint_predictions mart, so it runs between two dbt steps:

    dbt build --exclude tag:needs_predictions
    python src/tag_complaints.py
    dbt build --select tag:needs_predictions

Most useful for the 8% of complaints NHTSA tagged only as unknown: they get a part too.
"""

import argparse
import os
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from baseline import MODEL_FILE, file_fingerprint, load_model, predict
from build_labels import MASK
from load_data import PROJECT_DIR

BATCH = 50_000  # complaints per batch, so memory stays flat
# A fixed schema, so an empty result still has typed columns for the dbt contract.
SCHEMA = pa.schema(
    [
        ("odino", pa.string()),
        ("predicted_part_classes", pa.list_(pa.string())),
        ("model_version", pa.string()),
    ]
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--warehouse",
        default=os.environ.get("WAREHOUSE_PATH", str(PROJECT_DIR / "data" / "warehouse.duckdb")),
    )
    parser.add_argument(
        "--out-dir",
        default=os.environ.get("PREDICTIONS_DIR", str(PROJECT_DIR / "data" / "processed")),
    )
    args = parser.parse_args()

    con = duckdb.connect(args.warehouse, read_only=True)
    rows = con.execute(f"""
        SELECT odino, {MASK} AS text
        FROM (SELECT odino, coalesce(complaint_text, '') AS raw_text FROM fct_complaints)
        ORDER BY odino
    """).fetchall()
    con.close()

    model = load_model()
    version = file_fingerprint(MODEL_FILE)
    odinos, predicted = [], []
    for start in range(0, len(rows), BATCH):
        batch = rows[start : start + BATCH]
        odinos += [r[0] for r in batch]
        predicted += predict(model, [r[1] for r in batch])
        print(f"tagged {len(odinos):,} of {len(rows):,}")

    out = Path(args.out_dir) / "baseline_predictions.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "odino": odinos,
            "predicted_part_classes": predicted,
            "model_version": [version] * len(odinos),
        },
        schema=SCHEMA,
    )
    pq.write_table(table, out)
    print(f"wrote {out} (model {version})")


if __name__ == "__main__":
    main()
