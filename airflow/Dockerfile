# Airflow in one small container (ADR 0008): `airflow standalone` runs the scheduler, the
# API server and the web UI together, with SQLite for its own metadata.
# The project's packages live in their own virtual env (/opt/pipeline/.venv), so Airflow's
# packages and the pipeline's (dbt, dlt, scikit-learn) can never clash.
FROM apache/airflow:slim-3.4.0-python3.12

USER root
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
RUN mkdir /opt/pipeline && chown airflow /opt/pipeline

# Everything below is created by the airflow user, so no chown layer copies it all again.
USER airflow
WORKDIR /opt/pipeline
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/pipeline/.venv

# Same locked versions as the laptop and CI. The image activates its own Airflow env
# (VIRTUAL_ENV); the project gets a separate one.
COPY --chown=airflow pyproject.toml uv.lock .python-version ./
RUN env -u VIRTUAL_ENV uv sync --frozen --no-dev --python /usr/bin/python3.12

COPY --chown=airflow src ./src
COPY --chown=airflow dbt ./dbt
COPY --chown=airflow models ./models
COPY --chown=airflow eval/tune_set.csv eval/baseline_scores.json eval/early_warning_params.json ./eval/
COPY --chown=airflow airflow/dags /opt/airflow/dags

# The image has no .git, so the commit is passed in at build time for the run logs
# (compose.yaml: GIT_COMMIT). "unknown" if not given.
ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=$GIT_COMMIT
