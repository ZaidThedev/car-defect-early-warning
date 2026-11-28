"""Download the NHTSA flat files and load them into the raw Parquet zone with dlt.

    python src/ingest.py                 download what changed, load what changed
    python src/ingest.py --force         load every table, even if nothing changed
    python src/ingest.py --raw-dir DIR   use files already in DIR, no download (CI fixture)

Output: data/lake/raw/<table>/*.parquet, every column as text, exactly as NHTSA wrote it.
Why it works this way: docs/adr/0003-ingestion.md
"""

import argparse
import json
import os
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import dlt
import pyarrow as pa
import pyarrow.csv as pacsv
from dlt.sources.helpers import requests  # requests with automatic retries

from load_data import COMPLAINT_COLUMNS, RECALL_COLUMNS

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "data" / "raw"
LAKE_DIR = PROJECT_DIR / "data" / "lake"
BASE_URL = "https://static.nhtsa.gov/odi/ffdd"


@dataclass(frozen=True)
class FlatFile:
    table: str  # raw table it belongs to
    url: str
    folder: str  # sub-folder of the raw directory
    columns: list[str]

    @property
    def stem(self) -> str:  # 'FLAT_CMPL' from '.../FLAT_CMPL.zip'
        return Path(self.url).stem


FILES = [
    FlatFile("complaints", f"{BASE_URL}/cmpl/FLAT_CMPL.zip", "complaints", COMPLAINT_COLUMNS),
    FlatFile(
        "recalls", f"{BASE_URL}/rcl/FLAT_RCL_PRE_2010.zip", "recalls_pre_2010", RECALL_COLUMNS
    ),
    FlatFile(
        "recalls", f"{BASE_URL}/rcl/FLAT_RCL_POST_2010.zip", "recalls_post_2010", RECALL_COLUMNS
    ),
]


# ---------------------------------------------------------------- download


def download(file: FlatFile, raw_dir: Path) -> bool:
    """Download one zip if NHTSA has a newer one. Returns True if it changed."""
    target = raw_dir / file.folder / f"{file.stem}.zip"
    meta_path = target.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text()) if meta_path.exists() and target.exists() else {}

    # Tell the server what we already have. It answers 304 if that is still current.
    headers = {}
    if meta.get("etag"):
        headers["If-None-Match"] = meta["etag"]
    if meta.get("last_modified"):
        headers["If-Modified-Since"] = meta["last_modified"]

    with requests.get(file.url, headers=headers, stream=True, timeout=60) as response:
        if response.status_code == 304:
            print(f"unchanged  {file.url}")
            return False
        response.raise_for_status()
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        with open(partial, "wb") as out:
            for chunk in response.iter_content(chunk_size=1 << 20):
                out.write(chunk)
        new_meta = {
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get("Last-Modified"),
        }

    with zipfile.ZipFile(partial) as z:  # a cut-off download fails here, not later
        if z.testzip() is not None:
            raise ValueError(f"{file.url}: damaged zip")
    partial.replace(target)  # only now replace the old file
    meta_path.write_text(json.dumps(new_meta))
    print(f"downloaded {file.url} ({target.stat().st_size:,} bytes)")
    return True


# ---------------------------------------------------------------- read


def find_file(file: FlatFile, raw_dir: Path) -> Path:
    """The zip in its usual folder, or a plain .txt / .zip directly in raw_dir (CI fixture)."""
    for path in (
        raw_dir / file.folder / f"{file.stem}.zip",
        raw_dir / f"{file.stem}.zip",
        raw_dir / f"{file.stem}.txt",
    ):
        if path.exists():
            return path
    raise FileNotFoundError(f"{file.stem} not found in {raw_dir}")


def read_batches(path: Path, columns: list[str]) -> Iterator[pa.Table]:
    """Stream a tab-separated NHTSA file as Arrow tables. Every value stays text."""
    options = {
        # The files have no header row, so we name the columns ourselves.
        "read_options": pacsv.ReadOptions(column_names=columns, block_size=64 << 20),
        # A " is ordinary text here (e.g. 15" wheels), so quoting is off.
        "parse_options": pacsv.ParseOptions(
            delimiter="\t", quote_char=False, escape_char=False, ignore_empty_lines=True
        ),
        # All text, and an empty field stays an empty string, like in the file.
        "convert_options": pacsv.ConvertOptions(
            column_types=dict.fromkeys(columns, pa.string()),
            strings_can_be_null=False,
            quoted_strings_can_be_null=False,
        ),
    }

    def batches(stream):
        # A line with the wrong number of columns raises an error. Nothing is dropped.
        for batch in pacsv.open_csv(stream, **options):
            table = pa.Table.from_batches([batch])
            yield table.append_column(
                "source_file", pa.array([path.stem] * table.num_rows, pa.string())
            )

    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            (member,) = [n for n in z.namelist() if n.lower().endswith(".txt")]
            with z.open(member) as stream:
                yield from batches(stream)
    else:
        with open(path, "rb") as stream:
            yield from batches(stream)


def make_resource(table: str, paths: list[Path], columns: list[str]):
    @dlt.resource(name=table, write_disposition="replace")
    def rows():
        # NHTSA publishes full snapshots and edits old records, so a changed table is
        # replaced as a whole instead of appended to.
        for path in paths:
            yield from read_batches(path, columns)

    return rows


# ---------------------------------------------------------------- load


def run(raw_dir: Path, lake_dir: Path, download_files: bool, force: bool) -> dict:
    changed_tables = set()
    for file in FILES:
        if download_files and download(file, raw_dir):
            changed_tables.add(file.table)

    tables = {f.table for f in FILES} if force or not download_files else changed_tables
    if not tables:
        print("nothing changed, nothing to load")
        return {}

    resources = [
        make_resource(
            table,
            [find_file(f, raw_dir) for f in FILES if f.table == table],
            next(f.columns for f in FILES if f.table == table),
        )
        for table in sorted(tables)
    ]
    # dlt keeps a copy of every loaded file by default (1.7 GB after three loads, which
    # filled the disk on 2026-11-27). The lake already has the data, so drop the copies.
    os.environ.setdefault("LOAD__DELETE_COMPLETED_JOBS", "true")
    pipeline = dlt.pipeline(
        pipeline_name="nhtsa",
        destination=dlt.destinations.filesystem(bucket_url=lake_dir.as_uri()),
        dataset_name="raw",
        pipelines_dir=str(lake_dir.parent / "dlt"),
    )
    info = pipeline.run(resources, loader_file_format="parquet")
    info.raise_on_failed_jobs()

    counts = pipeline.last_trace.last_normalize_info.row_counts
    loaded = {t: counts.get(t, 0) for t in sorted(tables)}
    print("rows loaded:", loaded)
    return loaded


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="load every table")
    parser.add_argument("--raw-dir", type=Path, help="use files in this folder, no download")
    parser.add_argument("--lake-dir", type=Path, default=LAKE_DIR, help="where Parquet goes")
    args = parser.parse_args()
    run(
        raw_dir=args.raw_dir or RAW_DIR,
        lake_dir=args.lake_dir,
        download_files=args.raw_dir is None,
        force=args.force,
    )


if __name__ == "__main__":
    main()
