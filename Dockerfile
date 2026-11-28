# One image for the whole pipeline: ingest with dlt, then build with dbt.
FROM python:3.12-slim

# uv, the same version as on the laptop
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

COPY src ./src
COPY dbt ./dbt
COPY models ./models
COPY eval/tune_set.csv eval/baseline_scores.json eval/early_warning_params.json ./eval/

# Run as a normal user, not root.
RUN useradd --create-home pipeline && chown -R pipeline /app
USER pipeline

# dbt runs in three steps: tagging needs the marts, the predictions mart needs the tags,
# and the alerts mart needs the alerts. Same order as the Airflow DAG.
ENV EARLY_WARNING_RUN_LOG=/app/data/early_warning_runs.csv
# The image has no .git, so the commit is passed in at build time for the run logs.
ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=$GIT_COMMIT
CMD ["sh", "-c", "python src/ingest.py \
 && dbt build --project-dir dbt --profiles-dir dbt --exclude tag:needs_predictions tag:needs_alerts \
 && python src/tag_complaints.py \
 && dbt build --project-dir dbt --profiles-dir dbt --select tag:needs_predictions \
 && python src/run_alerts.py \
 && dbt build --project-dir dbt --profiles-dir dbt --select tag:needs_alerts \
 && dbt source freshness --project-dir dbt --profiles-dir dbt"]
