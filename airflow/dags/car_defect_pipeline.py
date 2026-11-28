"""Daily pipeline: NHTSA download -> dbt -> baseline tags -> early-warning alerts.

Each task runs one command of the project in its own virtual env (/opt/pipeline/.venv),
from /opt/pipeline, exactly like the commands in README.md. The order matters:
- tag_complaints needs the marts built by dbt_core.
- dbt_predictions needs the tags; run_alerts needs the marts; dbt_alerts needs the alerts.
The backtest and the LLM eval are not scheduled: they choose settings, which must not
change every day (docs/adr/0007, 0006).
"""

from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

PIPELINE = "/opt/pipeline"
PY = f"{PIPELINE}/.venv/bin/python"
DBT = f"{PIPELINE}/.venv/bin/dbt"
DBT_ARGS = "--project-dir dbt --profiles-dir dbt"

with DAG(
    dag_id="car_defect_early_warning",
    description="NHTSA complaints and recalls -> marts -> part tags -> early-warning alerts",
    schedule="0 6 * * *",  # daily; NHTSA updates the files once a day
    start_date=datetime(2026, 11, 1),
    catchup=False,  # one run for today, not one per missed day
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["nhtsa", "early-warning"],
) as dag:

    def step(task_id, command, **kwargs):
        return BashOperator(task_id=task_id, bash_command=command, cwd=PIPELINE, **kwargs)

    ingest = step("ingest", f"{PY} src/ingest.py")
    dbt_core = step(
        "dbt_core",
        f"{DBT} build {DBT_ARGS} --exclude tag:needs_predictions tag:needs_alerts",
    )
    tag_complaints = step("tag_complaints", f"{PY} src/tag_complaints.py")
    dbt_predictions = step(
        "dbt_predictions", f"{DBT} build {DBT_ARGS} --select tag:needs_predictions"
    )
    run_alerts = step("run_alerts", f"{PY} src/run_alerts.py")
    dbt_alerts = step("dbt_alerts", f"{DBT} build {DBT_ARGS} --select tag:needs_alerts")
    # Fails only when data is past the error limit (complaints 7 days, recalls 21).
    freshness = step("source_freshness", f"{DBT} source freshness {DBT_ARGS}")

    ingest >> dbt_core >> tag_complaints >> dbt_predictions >> run_alerts >> dbt_alerts
    dbt_alerts >> freshness
