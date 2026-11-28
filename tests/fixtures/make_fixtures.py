"""Write the small made-up NHTSA files that tests and CI use. Not real complaints.

    python tests/fixtures/make_fixtures.py

Each row is built on purpose to hit one edge case. The text says "Made-up" so nobody
mistakes it for real data.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from load_data import COMPLAINT_COLUMNS, RECALL_COLUMNS

OUT = Path(__file__).parent / "raw"


def complaint(cmplid, odino, compdesc, **values):
    row = dict.fromkeys(COMPLAINT_COLUMNS, "")
    row.update(
        CMPLID=str(cmplid),
        ODINO=odino,
        MFR_NAME="Made-up Motors",
        MAKETXT="TESTMAKE",
        MODELTXT="ALPHA",
        YEARTXT="2020",
        CRASH="N",
        FIRE="N",
        INJURED="0",
        DEATHS="0",
        COMPDESC=compdesc,
        STATE="CA",
        LDATE="20260110",
        DATEA="20260110",
        FAILDATE="20260105",
        CDESCR="Made-up complaint for tests.",
        CMPL_TYPE="IVOQ",
        PROD_TYPE="V",
    )
    row.update(values)
    return "\t".join(row[c] for c in COMPLAINT_COLUMNS)


def recall(record_id, campno, compname, **values):
    row = dict.fromkeys(RECALL_COLUMNS, "")
    row.update(
        RECORD_ID=str(record_id),
        CAMPNO=campno,
        MAKETXT="TESTMAKE",
        MODELTXT="ALPHA",
        YEARTXT="2020",
        COMPNAME=compname,
        MFGNAME="Made-up Motors",
        RCLTYPECD="V",
        POTAFF="100",
        ODATE="20260301",
        INFLUENCED_BY="MFR",
        RCDATE="20260201",
        DATEA="20260202",
        DESC_DEFECT="Made-up recall for tests.",
        DO_NOT_DRIVE="No",
        PARK_OUTSIDE="No",
    )
    row.update(values)
    return "\t".join(row[c] for c in RECALL_COLUMNS)


complaints = [
    # one complaint, two parts -> two rows with the same ODINO
    complaint(1, "90000001", "ENGINE:OIL LEAK"),
    complaint(2, "90000001", "POWER TRAIN:AUTOMATIC TRANSMISSION"),
    # unknown component only -> in scope, but no known part
    complaint(3, "90000002", "UNKNOWN OR OTHER"),
    # a field starting with a quote must not swallow the next rows
    complaint(4, "90000003", "WHEELS", CDESCR='"Made-up: 18" wheel cracked.'),
    # placeholder incident date and unknown model year (9999 -> out of scope)
    complaint(5, "90000004", "STEERING", FAILDATE="19010101", YEARTXT="9999"),
    # incident date after the complaint was added -> impossible, becomes null
    complaint(6, "90000005", "AIR BAGS", FAILDATE="20990101"),
    # a tire complaint, not a vehicle -> out of scope
    complaint(7, "90000006", "TIRES:TREAD", PROD_TYPE="T"),
    # model year before 2015 -> out of scope
    complaint(8, "90000007", "SERVICE BRAKES", YEARTXT="2012"),
    # newest model year in scope, sub-component of a mapped part
    complaint(9, "90000008", "SERVICE BRAKES, HYDRAULIC:ANTILOCK", YEARTXT="2027"),
]

recalls_pre = [
    recall(1, "09V000001", "SEAT BELTS:FRONT", YEARTXT="2008", RCDATE="20090101"),
    "",  # NHTSA's own file has a few blank lines
    recall(3, "09V000002", "ENGINE", YEARTXT="2009", RCDATE="20090501"),
]

recalls_post = [
    recall(4, "26V000001", "ENGINE:OIL PUMP"),
    recall(5, "26V000001", "ENGINE:OIL PUMP", MODELTXT="BETA"),
    recall(6, "26V000002", "OTHER", DO_NOT_DRIVE="Yes"),
    recall(7, "26E000001", "EQUIPMENT", RCLTYPECD="E"),
]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows, newline in (
        ("FLAT_CMPL.txt", complaints, "\n"),
        ("FLAT_RCL_PRE_2010.txt", recalls_pre, "\r\n"),  # the real recall files use CRLF
        ("FLAT_RCL_POST_2010.txt", recalls_post, "\r\n"),
    ):
        (OUT / name).write_bytes((newline.join(rows) + newline).encode("utf-8"))
        print(f"wrote {OUT / name}")
