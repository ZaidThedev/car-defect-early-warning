"""Export the final marts as Parquet files for the Fabric lakehouse and Power BI.

    python src/export_marts.py               writes data/export/*.parquet
    python src/export_marts.py --out DIR

A star schema, shaped for Power BI (docs/fabric-guide.md):
- dim_vehicle, dim_part, dim_date: what the report filters by.
- fact_complaints (one row per complaint, with the baseline's predicted parts),
  fact_complaint_parts (complaint x part, the bridge to dim_part), fact_recalls
  (campaign x vehicle x part), fact_alerts (one row per alert episode).
- backtest_results, volume_vs_recall, classifier_summary, classifier_per_class: the
  evaluation results, so the report shows the same numbers as the docs.
- export_info: when, from which commit and up to which data date.

Why the shape: Power BI cannot use list columns, so part lists become text. Fabric's
Direct Lake models cannot add calculated tables or columns, so the date table, the
vehicle key and the alert outcome are made here. Nothing is retuned: the backtest numbers
come from eval/backtest_results.json, and volume_vs_recall uses the same rules on the
same report period.
"""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from backtest import (
    LEAD,
    REPORT_START,
    RESULTS_FILE,
    TUNE,
    blocked_matrix,
    day,
    git_commit,
    load_matchings,
    volume_table,
)
from early_warning import WAREHOUSE, load_weekly_counts
from load_data import PROJECT_DIR

OUT_DIR = PROJECT_DIR / "data" / "export"
RESULTS_DIR = PROJECT_DIR / "eval" / "results"
TAXONOMY = PROJECT_DIR / "docs" / "taxonomy.md"
SUBSET_RESULTS = "compare_on_20261126T160836-golden-v2-b3f29c.json"
BACKTEST_FIELDS = (
    "alerts",
    "hits",
    "precision",
    "chance_precision",
    "recall_events",
    "caught",
    "recall",
    "median_lead_days",
    "false_alarms_per_month",
)

# make|model|year: one text key, because Power BI relationships use a single column.
VEHICLE_KEY = "make || '|' || model || '|' || model_year::varchar"

SQL = {
    "fact_complaints": f"""
        SELECT c.odino, {VEHICLE_KEY} AS vehicle_key, c.received_date, c.incident_date,
               c.state, c.crash, c.fire, c.injured, c.deaths, c.miles,
               c.has_known_part,
               coalesce(nullif(array_to_string(c.part_classes, ', '), ''), '(none known)')
                   AS nhtsa_parts,
               array_to_string(p.predicted_part_classes, ', ') AS predicted_parts,
               p.agrees_with_nhtsa,
               c.complaint_text
        FROM fct_complaints AS c
        LEFT JOIN fct_complaint_predictions AS p USING (odino)
    """,
    "fact_complaint_parts": "SELECT DISTINCT odino, part_class FROM fct_complaint_parts",
    "fact_recalls": f"""
        SELECT campaign_number, {VEHICLE_KEY} AS vehicle_key,
               coalesce(part_class, 'other') AS part_class,
               report_received_date, owner_notification_date, potentially_affected,
               manufacturer, initiated_by, do_not_drive
        FROM fct_recall_parts
    """,
}


def alerts_sql(data_up_to):
    """Each alert gets an outcome and the backtest period it falls in."""
    report_end = str(day(data_up_to) - LEAD)
    return f"""
        SELECT row_number() OVER (ORDER BY alert_date, detector, make, model, model_year,
                                  part_class) AS alert_id,
               detector, {VEHICLE_KEY} AS vehicle_key, part_class, week_start, alert_date,
               complaints_week, complaints_last_4_weeks, baseline_per_week, statistic,
               alert_limit, next_recall_campaign, next_recall_date, days_to_recall,
               CASE WHEN next_recall_date IS NOT NULL THEN 'Recall within 365 days'
                    WHEN alert_date + INTERVAL 365 DAY > DATE '{data_up_to}'
                        THEN 'Too early to tell'
                    ELSE 'No recall within 365 days' END AS outcome,
               CASE WHEN alert_date BETWEEN DATE '{TUNE["alerts"][0]}'
                                        AND DATE '{TUNE["alerts"][1]}'
                        THEN 'Tune 2018-2020'
                    WHEN alert_date BETWEEN DATE '{REPORT_START}' AND DATE '{report_end}'
                        THEN 'Report 2022 onward'
                    ELSE 'Not scored' END AS backtest_period
        FROM fct_alerts
    """


def write(table, name, out_dir):
    path = out_dir / f"{name}.parquet"
    pq.write_table(table, path, compression="zstd")
    print(f"{name:<22} {table.num_rows:>9,} rows  {path.stat().st_size / 1e6:7.1f} MB")


def dims(con):
    vehicles = con.execute(f"""
        SELECT DISTINCT {VEHICLE_KEY} AS vehicle_key, make, model, model_year,
               model_year::varchar || ' ' || make || ' ' || model AS vehicle
        FROM (SELECT make, model, model_year FROM fct_complaints
              UNION SELECT make, model, model_year FROM fct_recall_parts
              UNION SELECT make, model, model_year FROM fct_alerts)
        ORDER BY make, model, model_year
    """).to_arrow_table()
    lo, hi = con.execute("""
        SELECT least(min(d), (SELECT min(report_received_date) FROM fct_recall_parts)),
               greatest(max(d), (SELECT max(report_received_date) FROM fct_recall_parts),
                        (SELECT max(alert_date) FROM fct_alerts))
        FROM (SELECT received_date AS d FROM fct_complaints)
    """).fetchone()
    dates = con.execute(f"""
        SELECT d::DATE AS date, year(d) AS year, month(d) AS month,
               strftime(d, '%Y-%m') AS year_month, date_trunc('week', d)::DATE AS week_start
        FROM range(DATE '{lo.year}-01-01', DATE '{hi.year}-12-31' + INTERVAL 1 DAY,
                   INTERVAL 1 DAY) AS t(d)
    """).to_arrow_table()
    return vehicles, dates


def dim_part():
    """Names and descriptions from docs/taxonomy.md, plus 'other' for unmapped recalls."""
    # Only the first table (the class list), not the class-size tables after it.
    first_table = TAXONOMY.read_text(encoding="utf-8").split("\n## ")[0]
    rows = re.findall(r"^\| `(\w+)` \| ([^|]+) \|", first_table, flags=re.M)
    parts = [
        {"part_class": c, "part": c.replace("_", " ").capitalize(), "covers": d.strip()}
        for c, d in rows
    ]
    parts.append(
        {"part_class": "other", "part": "Other", "covers": "Recall component not in the 19"}
    )
    return pa.Table.from_pylist(parts)


def backtest_tables(data_up_to):
    """The frozen backtest results, and the volume finding on the same report period."""
    saved = json.loads(RESULTS_FILE.read_text())
    if saved["data_up_to"] != str(data_up_to):
        print(f"note: backtest data is up to {saved['data_up_to']}, the marts to {data_up_to}")
    names = {"part": "Same part", "vehicle": "Same vehicle, any part"}
    periods = {"tune": "Tune 2018-2020", "report": "Report 2022 onward"}
    rows = []
    for detector, result in saved["results"].items():
        p = result["params"]
        for matching in names:
            for period in periods:
                s = result[f"{matching}_{period}"]
                rows.append(
                    {
                        "detector": detector.upper(),
                        "settings": f"threshold {p['threshold']}, min {p['min_count']} in 4 weeks",
                        "matching": names[matching],
                        "period": periods[period],
                        **{k: s[k] for k in BACKTEST_FIELDS},
                    }
                )
    backtest = pa.Table.from_pylist(rows)

    wc = load_weekly_counts()
    part, vehicle, part_events, _ = load_matchings(wc.groups, wc.weeks)
    blocked = blocked_matrix(part_events, wc.weeks, wc.counts.shape)
    report_alerts = saved["periods"]["report"]["alerts"]
    newest = np.datetime64(saved["periods"]["report"]["recalls"][1], "D")
    volume = volume_table(
        wc.counts,
        blocked,
        (part, vehicle),
        (part.pre(newest), vehicle.pre(newest)),
        report_alerts,
    )
    return backtest, pa.Table.from_pylist(volume)


def classifier_tables():
    """Golden-set scores: all 2,000 (baseline, Haiku) and the 1,594 Sonnet answered (all
    three). Sonnet's full-2,000 score is not valid (its credit ran out) and is left out."""
    labels = {
        "baseline": "Baseline (TF-IDF + LR)",
        "claude-haiku-5-5": "Claude Haiku 5.5",
        "claude-sonnet-5-5": "Claude Sonnet 5.5",
    }
    cost = {}
    for model in ("claude-haiku-5-5", "claude-sonnet-5-5"):
        c = json.loads((RESULTS_DIR / f"final_{model}.json").read_text())["cost"]
        answered = c["complaints_sent"] - c["failed_calls"]
        cost[model] = round(c["cost_usd"] / answered * 1000, 2)  # failed calls are not billed
    cost["baseline"] = 0.0

    scopes = []
    for model in ("baseline", "claude-haiku-5-5"):
        scopes.append(
            ("All 2,000", model, json.loads((RESULTS_DIR / f"final_{model}.json").read_text()))
        )
    subset = json.loads((RESULTS_DIR / SUBSET_RESULTS).read_text())
    for key, s in subset["models"].items():
        scopes.append(("The 1,594 Sonnet answered", key.split(" ")[0], s))

    summary, per_class = [], []
    for scope, model, s in scopes:
        summary.append(
            {
                "scope": scope,
                "model": labels[model],
                "complaints": s["complaints"],
                "macro_f1": s["macro_f1"],
                "micro_f1": s["micro_f1"],
                "exact_match": s["exact_match"],
                "usd_per_1000_complaints": cost[model],
            }
        )
        for part_class, m in s["per_class"].items():
            per_class.append(
                {
                    "scope": scope,
                    "model": labels[model],
                    "part_class": part_class,
                    **{k: m[k] for k in ("support", "precision", "recall", "f1")},
                }
            )
    return pa.Table.from_pylist(summary), pa.Table.from_pylist(per_class)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(WAREHOUSE, read_only=True)
    data_up_to = con.execute("SELECT max(received_date) FROM fct_complaint_parts").fetchone()[0]
    vehicles, dates = dims(con)
    write(vehicles, "dim_vehicle", args.out)
    write(dim_part(), "dim_part", args.out)
    write(dates, "dim_date", args.out)
    for name, sql in SQL.items():
        write(con.execute(sql).to_arrow_table(), name, args.out)
    write(con.execute(alerts_sql(data_up_to)).to_arrow_table(), "fact_alerts", args.out)
    con.close()

    backtest, volume = backtest_tables(data_up_to)
    write(backtest, "backtest_results", args.out)
    write(volume, "volume_vs_recall", args.out)
    summary, per_class = classifier_tables()
    write(summary, "classifier_summary", args.out)
    write(per_class, "classifier_per_class", args.out)

    info = {
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "data_up_to": str(data_up_to),
    }
    write(pa.Table.from_pylist([info]), "export_info", args.out)


if __name__ == "__main__":
    main()
