"""Load the raw NHTSA complaint and recall files into DuckDB.

Run it directly to check that the files load:
    python src/load_data.py

Other scripts use it like this:
    from load_data import load
    con = load()
    con.sql("SELECT count(*) FROM complaints")
"""

from pathlib import Path

import duckdb

# This file is in src/, so the project folder is one level up.
PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "data" / "raw"

COMPLAINT_FILES = [RAW_DIR / "complaints" / "FLAT_CMPL.txt"]

# NHTSA splits recalls into two files with the same columns.
RECALL_FILES = [
    RAW_DIR / "recalls_pre_2010" / "FLAT_RCL_PRE_2010.txt",
    RAW_DIR / "recalls_post_2010" / "FLAT_RCL_POST_2010.txt",
]

# The raw files have no header row. Names and order come from NHTSA's CMPL.txt
# and RCL.txt. NHTSA's misspellings (OCCURENCES, CONEQUENCE_DEFECT) are kept on
# purpose, so each name can be looked up in the official document.
COMPLAINT_COLUMNS = """
    CMPLID ODINO MFR_NAME MAKETXT MODELTXT YEARTXT CRASH FAILDATE FIRE INJURED
    DEATHS COMPDESC CITY STATE VIN DATEA LDATE MILES OCCURENCES CDESCR
    CMPL_TYPE POLICE_RPT_YN PURCH_DT ORIG_OWNER_YN ANTI_BRAKES_YN CRUISE_CONT_YN
    NUM_CYLS DRIVE_TRAIN FUEL_SYS FUEL_TYPE TRANS_TYPE VEH_SPEED DOT TIRE_SIZE
    LOC_OF_TIRE TIRE_FAIL_TYPE ORIG_EQUIP_YN MANUF_DT SEAT_TYPE RESTRAINT_TYPE
    DEALER_NAME DEALER_TEL DEALER_CITY DEALER_STATE DEALER_ZIP PROD_TYPE
    REPAIRED_YN MEDICAL_ATTN VEHICLES_TOWED_YN STATE_OF_INCIDENT VEHICLE_OPERATOR
""".split()

RECALL_COLUMNS = """
    RECORD_ID CAMPNO MAKETXT MODELTXT YEARTXT MFGCAMPNO COMPNAME MFGNAME BGMAN
    ENDMAN RCLTYPECD POTAFF ODATE INFLUENCED_BY MFGTXT RCDATE DATEA RPNO FMVSS
    DESC_DEFECT CONEQUENCE_DEFECT CORRECTIVE_ACTION NOTES RCL_CMPT_ID
    MFR_COMP_NAME MFR_COMP_DESC MFR_COMP_PTNO DO_NOT_DRIVE PARK_OUTSIDE
""".split()


def load_table(con, table, files, columns):
    """Read one or more tab-separated files into a single DuckDB table."""
    for file in files:
        if not file.exists():
            raise FileNotFoundError(
                f"{file} is missing. Run src/ingest.py, then unzip "
                f"{file.with_suffix('.zip').name} into {file.parent}."
            )

    con.read_csv(
        [str(file) for file in files],
        # We state the format ourselves instead of letting DuckDB guess it.
        auto_detect=False,
        header=False,
        sep="\t",
        # A " is ordinary text here (e.g. 15" wheels). With normal CSV quoting,
        # a field starting with " could swallow the rows that follow it.
        quotechar="",
        escapechar="",
        encoding="utf-8",
        # Every column loads as text, so the raw values stay exactly as NHTSA
        # published them (a bad date is kept and counted, not silently changed).
        columns={name: "VARCHAR" for name in columns},
        # One bad line stops the load, so rows are never dropped silently.
        ignore_errors=False,
    ).create(table)


def load():
    """Return an in-memory DuckDB connection with both tables loaded."""
    con = duckdb.connect()
    load_table(con, "complaints", COMPLAINT_FILES, COMPLAINT_COLUMNS)
    load_table(con, "recalls", RECALL_FILES, RECALL_COLUMNS)
    return con


if __name__ == "__main__":
    con = load()
    for table in ["complaints", "recalls"]:
        rows = con.sql(f"SELECT count(*) FROM {table}").fetchall()[0][0]
        columns = len(con.table(table).columns)
        print(f"{table}: {rows:,} rows, {columns} columns")
