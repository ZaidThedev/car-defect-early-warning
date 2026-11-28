# ADR 0009: Fabric lakehouse and Power BI report

Date: 2026-11-27. Status: accepted.

## Decision

- **Hand-off as Parquet files:** `src/export_marts.py` writes 12 Parquet files to
  `data/export/`. They are uploaded to a Fabric lakehouse and loaded as Delta tables, either
  with "Load to Tables" or with one notebook cell (`docs/fabric-guide.md`).
- **A star schema, made in the export:**
  - **Dimensions:** `dim_vehicle` (key `make|model|year`), `dim_part` and `dim_date`.
  - **Facts:** complaints, recalls and alerts.
  - **Bridge:** `fact_complaint_parts` links complaints to parts, because one complaint can
    name several parts. It is the only two-way relationship.
- **Direct Lake semantic model:** Fabric's default. It reads the Delta tables with no import
  refresh. Direct Lake cannot add calculated columns or tables, so these are made in Python
  instead:
  - the date table
  - the vehicle key
  - the alert outcome
  - list columns turned into text
- **The report shows the saved results, not new ones:**
  - `backtest_results` and the classifier tables come from the JSON files in `eval/`.
  - `volume_vs_recall` uses the same rules and report period as the backtest's chance
    precision (`backtest.volume_table`).
  - Checked: the export gives 5.0% to 22.4%, and EWMA's report-period hit rate in
    `fact_alerts` is 8.7% on 3,798 alerts, the same as `eval/backtest_results.json`.
- **Measures in the model:**
  - **From the guide:** Complaints, Unknown-part complaints, Recall campaigns, Alerts, Alerts
    followed by recall, Alert hit rate, Median days to recall, Data up to.
  - **Added while building the report (2026-11-27), 11 measures:**
    - **Volume page:** Same-part recall rate, Same-vehicle recall rate.
    - **Backtest page:** Precision %, Chance precision %, Recall %, F1 score, Precision
      (report, same part), Chance precision (report, same part).
    - **Classifier page:** F1 (all 2,000), F1 baseline, F1 Claude Haiku.
  - **They read the small results tables** (`volume_vs_recall`, `backtest_results`,
    `classifier_per_class`), so the report shows the same numbers as the docs. Nothing is
    retuned in Power BI.
- **Left out on purpose:** the baseline's agreement on all complaints. Most of them are its
  training data, so the number looks better than the held-out score.

## Rejected

- **Connecting Fabric to the laptop:** an on-premises data gateway or a pipeline. Too much
  setup for a trial workspace and a one-off load.
- **Fabric's own Spark doing the dbt work:** the transformations and tests already run, are
  tested in dbt-duckdb, and run in CI. Moving them would duplicate the work, not improve it.
- **Import mode:** it needs scheduled refreshes. Direct Lake reads the tables as they are.
- **Exporting the dbt marts unchanged:** the list columns and the missing date table would not
  work in Power BI.

## Limitations

- **Loading is manual:** upload, then "Load to Tables" or a notebook. It is not part of the
  Airflow DAG.
- **The Fabric trial ends,** so the report is kept as screenshots and a short video
  (`docs/Screenshots/`).
- **An alert's outcome uses the recalls known on export day.** It is for reading alerts.
  Detector scores come from the backtest (ADR 0007).
