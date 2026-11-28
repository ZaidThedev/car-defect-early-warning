# ADR 0008: Airflow in one small container

Date: 2026-11-27. Status: accepted (plan problem 8, agreed 2026-11-27).

## Tested (2026-11-27)

- **The whole DAG, inside the container, on the real data:** `airflow dags test
  car_defect_early_warning` ran all 7 tasks with state `success` in 6.5 minutes.
  - ingest downloaded the 3 NHTSA files.
  - dbt_core: 36 of 36 steps passed.
  - tag_complaints tagged 391,758 complaints.
  - dbt_predictions: 4 of 4 passed.
  - run_alerts: 18,152 alert episodes and 2.4 million logged decisions, the same as the local run.
  - dbt_alerts: 4 of 4 passed.
  - source_freshness: a warning on complaints, whose newest are 3 days old.
- **`airflow standalone`:** the health endpoint reports the metadata DB, scheduler, triggerer and
  DAG processor as healthy, using about 1 GB of RAM. The DAG loads with no import errors.
- **The DAG starts paused,** which is Airflow's default. Unpause it in the UI to run it daily.
- **The first build attempt filled the disk.** C: went down to 2.8 GB free, and Docker and WSL hung
  until a reboot. The image is now built as the airflow user, so no `chown` layer copies the
  project env a second time, and it is 2.2 GB.
- **Code version in the run logs:** the image has no `.git`, so the commit is passed in at
  build time (`GIT_COMMIT` build argument). Without it, the run logs say `unknown`.

## Decision

- **Airflow 3.4.0, `airflow standalone`, in one container.**
  - Standalone runs the scheduler, the API server and the web UI together.
  - Airflow's own metadata is in SQLite.
  - Image: `apache/airflow:slim-3.4.0-python3.12` (`airflow/Dockerfile`).
- **Two virtual envs in one image:**
  - Airflow keeps its own env.
  - The project is installed from `uv.lock` into `/opt/pipeline/.venv`. Airflow's packages and
    the pipeline's (dbt, dlt, scikit-learn, DuckDB) never have to agree on versions.
- **The DAG only calls the project's commands** (`airflow/dags/car_defect_pipeline.py`):
  - ingest
  - dbt (marts)
  - tag complaints
  - dbt (predictions mart)
  - run alerts
  - dbt (alerts mart)
  - source freshness
- **The same order runs everywhere:** in `docker compose up`, and in CI on the fixture.
- **Schedule:** daily at 06:00 UTC, no catch-up, one run at a time, each task retried twice.
- **Not scheduled:**
  - **The backtest:** it chooses detector settings, and these must not change every day.
  - **The LLM eval:** it costs money and is run by hand (ADR 0006).
- **Start:** `docker compose --profile airflow up --build airflow`. It is a profile, so the
  plain `docker compose up` still runs only the pipeline.
- **Security:**
  - The web UI is bound to `127.0.0.1:8080` only.
  - Airflow generates the admin password and shows it in the container log. It is not stored
    in the repo.
- **Memory:** the container is capped at 3.5 GB, with DuckDB at 1.5 GB. Docker has 4 GB on
  this laptop.

## Rejected

- **The official multi-service setup** (Postgres, scheduler, API server, triggerer, workers):
  it needs about 4 GB+ RAM and several containers. Too much for a 7.8 GB laptop for one daily
  linear DAG.
- **Installing the pipeline into Airflow's own env:** the package versions would clash.
- **DockerOperator** (start the pipeline image from Airflow): it needs the Docker socket inside
  the Airflow container, which gives that container control of the host's Docker.

## Limitations

- **SQLite runs one task at a time.** That fits a linear DAG, but would not scale to parallel
  tasks.
- **This is a local, production-style setup, not a deployment:** no remote logging, no
  alerting on failures, one machine.
