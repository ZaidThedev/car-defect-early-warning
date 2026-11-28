"""Tests for src/ingest.py. They use the made-up files in tests/fixtures/raw, never real data."""

import io
import json
import zipfile
from pathlib import Path

import pyarrow as pa
import pytest

import ingest
from load_data import COMPLAINT_COLUMNS, RECALL_COLUMNS

FIXTURES = Path(__file__).parent / "fixtures" / "raw"


def read_all(path, columns):
    return pa.concat_tables(ingest.read_batches(path, columns)).to_pylist()


# ---------------------------------------------------------------- reading


def test_reads_every_complaint_row_as_text():
    rows = read_all(FIXTURES / "FLAT_CMPL.txt", COMPLAINT_COLUMNS)
    assert len(rows) == 9
    assert all(isinstance(v, str) for row in rows for v in row.values())
    assert rows[0]["CMPLID"] == "1"
    assert rows[0]["source_file"] == "FLAT_CMPL"


def test_a_field_starting_with_a_quote_does_not_swallow_rows():
    rows = read_all(FIXTURES / "FLAT_CMPL.txt", COMPLAINT_COLUMNS)
    assert rows[3]["CDESCR"] == '"Made-up: 18" wheel cracked.'
    assert rows[4]["CMPLID"] == "5"  # the next row is still its own row


def test_empty_fields_stay_empty_strings_not_null():
    rows = read_all(FIXTURES / "FLAT_CMPL.txt", COMPLAINT_COLUMNS)
    assert rows[0]["VIN"] == ""


def test_blank_lines_and_crlf_are_handled():
    rows = read_all(FIXTURES / "FLAT_RCL_PRE_2010.txt", RECALL_COLUMNS)
    assert [r["RECORD_ID"] for r in rows] == ["1", "3"]
    assert not rows[-1]["PARK_OUTSIDE"].endswith("\r")


def test_a_line_with_the_wrong_number_of_columns_fails(tmp_path):
    bad = tmp_path / "bad.txt"
    bad.write_text("1\t2\t3\n", encoding="utf-8")
    with pytest.raises(pa.ArrowInvalid):
        read_all(bad, RECALL_COLUMNS)


def test_reads_inside_a_zip(tmp_path):
    zip_path = tmp_path / "FLAT_CMPL.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.write(FIXTURES / "FLAT_CMPL.txt", "FLAT_CMPL.txt")
    assert len(read_all(zip_path, COMPLAINT_COLUMNS)) == 9


# ---------------------------------------------------------------- finding files


def test_find_file_prefers_the_zip_in_its_folder(tmp_path):
    complaints = ingest.FILES[0]
    (tmp_path / "complaints").mkdir()
    (tmp_path / "complaints" / "FLAT_CMPL.zip").touch()
    (tmp_path / "FLAT_CMPL.txt").touch()
    assert ingest.find_file(complaints, tmp_path) == tmp_path / "complaints" / "FLAT_CMPL.zip"


def test_find_file_explains_what_is_missing(tmp_path):
    with pytest.raises(FileNotFoundError, match="FLAT_CMPL"):
        ingest.find_file(ingest.FILES[0], tmp_path)


# ---------------------------------------------------------------- downloading


class FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, chunk_size):
        yield self.body


def zip_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("FLAT_CMPL.txt", "made-up\n")
    return buffer.getvalue()


def test_download_saves_file_and_remembers_version(tmp_path, monkeypatch):
    response = FakeResponse(200, zip_bytes(), {"ETag": '"v1"', "Last-Modified": "day 1"})
    monkeypatch.setattr(ingest.requests, "get", lambda *a, **k: response)
    assert ingest.download(ingest.FILES[0], tmp_path) is True
    meta = json.loads((tmp_path / "complaints" / "FLAT_CMPL.meta.json").read_text())
    assert meta == {"etag": '"v1"', "last_modified": "day 1"}


def test_download_sends_known_version_and_skips_on_304(tmp_path, monkeypatch):
    folder = tmp_path / "complaints"
    folder.mkdir()
    (folder / "FLAT_CMPL.zip").write_bytes(zip_bytes())
    (folder / "FLAT_CMPL.meta.json").write_text(json.dumps({"etag": '"v1"'}))
    sent = {}

    def fake_get(url, headers, **kwargs):
        sent.update(headers)
        return FakeResponse(304)

    monkeypatch.setattr(ingest.requests, "get", fake_get)
    assert ingest.download(ingest.FILES[0], tmp_path) is False
    assert sent["If-None-Match"] == '"v1"'


def test_a_damaged_download_keeps_the_old_file(tmp_path, monkeypatch):
    folder = tmp_path / "complaints"
    folder.mkdir()
    old = zip_bytes()
    (folder / "FLAT_CMPL.zip").write_bytes(old)
    monkeypatch.setattr(
        ingest.requests, "get", lambda *a, **k: FakeResponse(200, b"not a zip at all")
    )
    with pytest.raises(zipfile.BadZipFile):
        ingest.download(ingest.FILES[0], tmp_path)
    assert (folder / "FLAT_CMPL.zip").read_bytes() == old


# ---------------------------------------------------------------- end to end


def test_run_loads_fixture_into_parquet(tmp_path):
    loaded = ingest.run(FIXTURES, tmp_path / "lake", download_files=False, force=False)
    assert loaded == {"complaints": 9, "recalls": 6}
    assert list((tmp_path / "lake" / "raw" / "complaints").glob("*.parquet"))
