# ADR 0003: Ingestion with dlt into a Parquet raw zone

Date: 2026-11-26. Status: accepted.

## Context

NHTSA publishes each dataset as one full zip, replaced daily. There is no API for "what changed
since yesterday". Old records are edited too: on 2026-11-26 the *pre-2010* recall file changed. The
laptop has 7.8 GB of RAM.

## Decision

1. **Download only what changed.** `src/ingest.py` saves each file's ETag and Last-Modified date
   and sends them back next time. The server answers "304 Not Modified" if nothing is new.
   Downloads retry automatically (dlt's `requests` helper), go to a temporary file, and replace the
   old zip only after the new one passes a zip check.
2. **Replace a changed table as a whole.** dlt loads with `write_disposition="replace"`. Appending
   would keep old versions of edited records.
3. **Raw zone = Parquet files, all text.** dlt's filesystem destination writes
   `data/lake/raw/<table>/*.parquet`. Every column stays text, exactly as published. dbt does the
   cleaning, so it can always be redone from the raw zone.
4. **Read the zip directly** with Arrow in 64 MB blocks, with quoting off. A line with the wrong
   number of columns stops the load.
5. **DuckDB reads the Parquet** through dbt-duckdb, and writes `data/warehouse.duckdb`.
6. **Python 3.12 and DuckDB 1.x**, because dlt 1.32 does not support DuckDB 2 or Python 3.15.

## Checked

- **Exact copy:** the raw zone matched the original text files in all 80 columns, by row count, blank
  count and a hash sum of every value.
- **Incremental:** a second run right after a download reported all three files unchanged and loaded
  nothing.

## Rejected

- **Row-level incremental loading** (merge on `CMPLID`): NHTSA says CMPLID can change between
  files, and only a full file is published anyway.
- **dlt straight into DuckDB:** this works too, but a Parquet raw zone can be read by any tool, which
  helps the Fabric step on Day 4.
- **Unzipping to disk first:** it doubles disk use for no benefit.

## Limitations

- **"Incremental" means per file, not per row.** A one-line change still reloads the whole table:
  about 2 minutes with the download, 47 seconds without.
- **If NHTSA's server stops sending ETag or Last-Modified,** every run downloads again. That is
  slower, but still correct.
- **`src/load_data.py` and `src/profile_data.py` from the first profiling session** still read the
  unzipped text files in `data/raw/`. They are kept to reproduce `docs/data-profile.md`, not as part
  of the pipeline.
