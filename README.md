# Car defect early warning

**Stack:** Python · dlt · DuckDB · dbt · scikit-learn · Claude API · Airflow · Docker · GitHub Actions · Microsoft Fabric · Power BI

A portfolio project: an early-warning system for car defects, built on public NHTSA complaint and
recall data. The project is production-style, not production. It covers:
- a tested data pipeline
- a part classifier compared with an LLM
- an early-warning backtest that cannot see the future
- a Power BI report on Microsoft Fabric

## Headline: complaint volume predicts recalls, complaint spikes do not

Take any week in 2022–2025 and any make × model × model year × part, for example "2019 Chevrolet
Bolt EV, electrical system":

| Complaints in the last 4 weeks | Followed by a same-part recall within 365 days |
| --- | --- |
| 1 or more | **5%** |
| 3 or more | 9% |
| 10 or more | 18% |
| 20 or more | **22%** |

![Volume predicts recalls page](docs/Screenshots/03-report-volume.png)
*The same finding in the Power BI report: 5.0% at 1+ complaints in 4 weeks, 22.4% at 20+.*

Groups with many recent complaints get recalled about 4 times as often as groups with few.

**Honest negative result:** the classic spike detectors (EWMA and CUSUM control charts) add
nothing on top of volume.

- **How they were tested:**
  - Their thresholds were tuned on 2018–2021 and then scored once on 2022–2025.
  - Only complaints NHTSA had already received count.
- **Result:**
  - Precision was 8.0–8.7%, against 9.4% for a random week with the same minimum volume.
  - They caught 5.5–6.7% of recalls, with a median warning of about 6 months.

Nothing was retuned after seeing the 2022–2025 results. The volume table is a description, found
after that backtest. It has not been tested as a detector of its own.

Details: [docs/backtest-results.md](docs/backtest-results.md), ADR 0007.

**Part classifier:** on 2,000 held-out complaints, Claude Haiku 5.5 agrees with NHTSA's part field
at macro-F1 0.684, against 0.658 for a TF-IDF baseline, at $0.18 per 1,000 complaints
([docs/results.md](docs/results.md)). Claude Sonnet 5.5 scored 0.713 on the 1,594 complaints it
answered before the API credit ran out.

## Architecture

```mermaid
flowchart LR
    NHTSA["NHTSA flat files<br/>complaints, recalls"] -->|"dlt: ingest.py"| RAW[("Raw Parquet zone")]
    RAW -->|"dbt: staging, intermediate, marts<br/>contracts, tests, freshness"| WH[("DuckDB warehouse")]
    WH --> LABELS["build_labels.py<br/>train / tune / golden"]
    LABELS --> BASE["Baseline<br/>TF-IDF + logistic regression"]
    LABELS --> LLM["Claude Haiku / Sonnet<br/>JSON schema, run by hand"]
    BASE --> EVAL["evaluate.py<br/>CI quality gate"]
    LLM --> EVAL
    BASE -->|"tag_complaints.py"| WH
    WH -->|"run_alerts.py<br/>EWMA, CUSUM, audit log"| WH
    WH --> BT["backtest.py<br/>tune 2018-21, report 2022+"]
    BT -->|"frozen settings"| WH
    WH -->|"export_marts.py"| PQ["Parquet export"]
    PQ --> LH[("Fabric lakehouse<br/>Delta tables")]
    LH --> SM["Direct Lake<br/>semantic model"]
    SM --> PBI["Power BI report"]
    AF{{"Airflow, daily"}} -.->|"runs"| RAW
```

Airflow (or `docker compose up`) runs ingest → dbt → tagging → dbt → alerts → dbt → freshness.
The backtest, the LLM runs and the Fabric upload are run by hand.

## Quickstart

With Docker:

```powershell
docker compose up --build
```

Or with [uv](https://docs.astral.sh/uv/):

```powershell
uv sync
uv run python src/ingest.py
uv run dbt build --project-dir dbt --profiles-dir dbt --exclude tag:needs_predictions tag:needs_alerts
uv run python src/tag_complaints.py
uv run dbt build --project-dir dbt --profiles-dir dbt --select tag:needs_predictions
uv run python src/run_alerts.py
uv run dbt build --project-dir dbt --profiles-dir dbt --select tag:needs_alerts
uv run python src/export_marts.py
```

The first run downloads about 400 MB from NHTSA. Later runs download only the files that changed.

## How it works

1. **Ingest:** `src/ingest.py` downloads the NHTSA zips if they changed. dlt writes them to a
   raw Parquet zone (`data/lake/raw/`), every column as text.
2. **Warehouse:** dbt builds `data/warehouse.duckdb` in three layers:
   - staging: clean types
   - intermediate: part classes
   - marts: one row per complaint, plus tables for recalls and alerts
   - Every mart has a contract. The project has 34 dbt tests and source freshness checks.
3. **Labels:** `src/build_labels.py` turns NHTSA's component field into 19 part classes
   (`docs/taxonomy.md`). It also sets aside a golden test set (2,000) and a tuning set (300).
   The golden set is locked in code, so no tuning code can load it.
4. **Baseline classifier:** `src/baseline.py` trains a TF-IDF + logistic regression
   classifier. `src/tag_complaints.py` then tags every complaint with it, including the 34,000
   that NHTSA marked as unknown.
5. **LLM classifier and evaluation:** `src/classify_llm.py` classifies the same complaints with
   Claude, run by hand. It logs the tokens and cost of every run. `src/evaluate.py` scores both
   classifiers the same way (`docs/eval-methodology.md`).
6. **CI gate:** CI runs `src/eval_gate.py`. The committed model must still score as well on
   the tune set.
7. **Alerts and backtest:**
   - `src/run_alerts.py` runs EWMA and CUSUM on weekly complaint counts per make × model × model
     year × part, by received date. It logs every decision, and dbt builds `fct_alerts`.
   - `src/backtest.py` tunes and scores the detectors against real recall dates. It is run by
     hand.
8. **Orchestration:** Airflow runs steps 1, 2, 4 and 7 daily (ADR 0008). To start it:
   `docker compose --profile airflow up --build airflow`.
9. **Report:** `src/export_marts.py` writes a star schema as Parquet. It is loaded into a
   Fabric lakehouse, with a Direct Lake semantic model and a Power BI report on top. The
   click-by-click steps are in [docs/fabric-guide.md](docs/fabric-guide.md) (ADR 0009).

## Power BI report

The report has five pages, built on a Microsoft Fabric semantic model. The volume page is shown
under the headline above. The Fabric trial ends, so these screenshots keep the report visible.

![Overview page](docs/Screenshots/07-report-overview.png)
*Overview: 392K complaints, 10K recall campaigns and 18K alerts, with complaints per week and
by part. The last week is incomplete.*

![Backtest page](docs/Screenshots/04-report-backtest.png)
*Backtest on 2022 onward: EWMA (8.7%) and CUSUM (8.0%) precision is below chance (9.4%).*

![Alert explorer page](docs/Screenshots/05-report-alert-explorer.png)
*Alert explorer: every alert, its complaint volume and whether a recall followed. Filter by
make, model year and part.*

![Part classifier page](docs/Screenshots/06-report-classifier.png)
*Part classifier: TF-IDF baseline vs Claude on 2,000 held-out complaints. The scores measure
agreement with NHTSA's part field.*

![Fabric lakehouse tables](docs/Screenshots/01-lakehouse-tables.png)
*The Fabric lakehouse: the 12 exported tables loaded as Delta tables.*

![Semantic model diagram](docs/Screenshots/02-semantic-model.png)
*The Direct Lake semantic model: a star schema on vehicle, part and date. Complaints reach
parts through a two-way bridge table.*

### Pipeline and CI

![Airflow DAG run](docs/Screenshots/08-airflow-dag.png)
*Airflow: all 7 tasks of the daily DAG succeeded on the real data.*

![GitHub Actions run](docs/Screenshots/09-ci-green.png)
*GitHub Actions passed every step: lint, unit tests, the baseline quality gate, and the
pipeline on a test fixture.*

## Limitations

- **Labels:**
  - The classifier is scored against NHTSA's own part field, so the scores mean "agrees with
    NHTSA", not "correct part".
  - The baseline learns NHTSA's tagging habits and the LLM does not, which favours the
    baseline.
- **Incomplete LLM runs:**
  - Sonnet only answered 1,594 of 2,000 golden complaints before the API credit ran out.
  - Haiku lost 26 of 2,000 calls to network errors. They count as wrong.
- **Detectors:**
  - The spike detectors perform at chance level, and raise 47–100 false alarms a month.
  - The volume finding is descriptive and has not been tested as a detector.
- **Counts, not rates:** NHTSA does not publish fleet sizes, so a popular vehicle gets more
  complaints just by being popular.
- **Matching recalls to complaints:**
  - Matching is exact on make, model and year. Only 34% of the vehicles in recalls appear in
    complaints at all: many are trailers, buses or vehicles nobody complained about.
  - Matching on the part misses defects that owners and manufacturers file under different
    parts.
- **Late reports:** NHTSA receives complaints a median of 20 days after the incident, and 10%
  take more than 480 days. The detectors only see what had arrived.
- **One machine:**
  - Airflow uses SQLite and runs tasks one at a time, with no alerting on failures.
  - Loading into Fabric is a manual upload.
  - The Fabric trial ends, so the report is kept as screenshots.

## How I built this

I used [Claude Code](https://claude.com/claude-code) as a pair programmer.
- **I made the design decisions:** the scope, the labels, the golden-set and backtest rules,
  and what to report.
- **Claude Code proposed options and wrote part of the code.** I checked each step's results
  before moving on.
- **The Fabric lakehouse, semantic model and Power BI report** I built myself in Fabric.

Each decision, with the options I rejected, is in [docs/adr/](docs/adr/).

## Project layout

| Path | What it is |
| --- | --- |
| `src/ingest.py` | Download and load into the raw zone (dlt) |
| `dbt/` | dbt project: models, tests, the part-class mapping seed |
| `src/build_labels.py` | Labels, golden set (2,000) and tuning set (300) |
| `src/load_data.py`, `src/profile_data.py` | First data profile (`docs/data-profile.md`) |
| `src/baseline.py`, `src/eval_gate.py` | Baseline classifier and the CI quality gate |
| `src/classify_llm.py`, `prompts/` | LLM classifier and its versioned prompts |
| `src/evaluate.py`, `src/metrics.py`, `src/splits.py` | Eval harness; the golden set is locked in `splits.py` |
| `src/tag_complaints.py` | Baseline tags every in-scope complaint |
| `src/early_warning.py`, `src/run_alerts.py`, `src/backtest.py` | Detectors, daily alert run with audit log, backtest |
| `src/export_marts.py` | Star schema as Parquet for Fabric and Power BI |
| `airflow/` | Airflow image and the daily DAG |
| `models/baseline.joblib` | The trained baseline, committed so CI can run the gate (ADR 0005) |
| `eval/tune_set.csv` | 300 masked complaints for the CI quality gate, the only data file in git |
| `eval/baseline_scores.json`, `eval/llm_runs.csv` | Last saved baseline scores; LLM cost log (one row per run) |
| `eval/backtest_results.json`, `eval/early_warning_params.json` | Backtest results and the frozen detector settings |
| `eval/results/` | Golden-set scores, one file per model |
| `tests/` | pytest tests and the made-up fixture files CI uses |
| `docs/` | Data profile, taxonomy, results, Fabric guide, decision records (`docs/adr/`) |

## LLM classifier (optional, costs money)

Copy `.env.example` to `.env` and add an Anthropic API key, then:

```powershell
uv run python src/classify_llm.py --limit 20
```

## Development

```powershell
uv run pytest
uv run pre-commit install
uv run pre-commit run --all-files
```

Data source: [NHTSA Office of Defects Investigation](https://www.nhtsa.gov/nhtsa-datasets-and-apis).
