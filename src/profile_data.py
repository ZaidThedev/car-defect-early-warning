"""Print a profile of the NHTSA data as Markdown tables.

python src/profile_data.py
"""

import sys

from load_data import COMPLAINT_COLUMNS, RECALL_COLUMNS, load

# Windows consoles do not always default to UTF-8, and some complaints need it.
sys.stdout.reconfigure(encoding="utf-8")


def print_table(title, headers, rows):
    """Print rows as a Markdown table. Big numbers get thousands separators."""
    print(f"\n### {title}\n")
    print("| " + " | ".join(headers) + " |")
    print("|" + " --- |" * len(headers))
    for row in rows:
        cells = [f"{v:,}" if isinstance(v, int) else str(v) for v in row]
        print("| " + " | ".join(cells) + " |")


def row_counts(con):
    """Rows vs real events: one complaint or recall can fill many rows."""
    rows = con.sql("""
        SELECT 'complaints', count(*), count(DISTINCT ODINO), 'ODINO' FROM complaints
        UNION ALL
        SELECT 'recalls', count(*), count(DISTINCT CAMPNO), 'CAMPNO' FROM recalls
    """).fetchall()
    print_table("Row counts", ["Table", "Rows", "Distinct events", "Event ID column"], rows)


def date_ranges(con):
    """Earliest and latest value of the main date columns, plus suspicious ones."""
    date_columns = [
        ("complaints", "LDATE", "complaint received by NHTSA"),
        ("complaints", "FAILDATE", "incident happened"),
        ("recalls", "RCDATE", "recall report received"),
        ("recalls", "ODATE", "owners notified"),
    ]
    rows = []
    for table, column, meaning in date_columns:
        # try_strptime turns '20240131' into a date, or NULL if it is not one.
        # 'Suspicious' = before 1950 or after the newest record in the files.
        result = con.sql(f"""
            WITH parsed AS (
                SELECT {column} AS raw, try_strptime({column}, '%Y%m%d')::DATE AS d
                FROM {table}
            ),
            newest AS (SELECT max(strptime(DATEA, '%Y%m%d'))::DATE AS day FROM complaints)
            SELECT min(d), max(d),
                   count(*) FILTER (raw IS NULL),
                   count(*) FILTER (raw IS NOT NULL AND d IS NULL),
                   count(*) FILTER (d < DATE '1950-01-01' OR d > newest.day)
            FROM parsed, newest
        """).fetchall()[0]
        rows.append((f"{table}.{column}", meaning, *result))
    headers = ["Column", "Meaning", "Earliest", "Latest", "Blank", "Not a date", "Suspicious"]
    print_table("Date ranges", headers, rows)


def complaints_per_year(con):
    rows = con.sql("""
        SELECT left(LDATE, 4) AS year, count(DISTINCT ODINO)
        FROM complaints GROUP BY year ORDER BY year
    """).fetchall()
    print_table("Complaints received per year", ["Year", "Complaints"], rows)


def top_makes(con):
    """PROD_TYPE / RCLTYPECD = 'V' keeps vehicles and drops tires, car seats, etc."""
    rows = con.sql("""
        SELECT MAKETXT, count(DISTINCT ODINO) AS complaints, count(*) AS row_count
        FROM complaints WHERE PROD_TYPE = 'V'
        GROUP BY MAKETXT ORDER BY complaints DESC LIMIT 10
    """).fetchall()
    print_table("Top 10 makes by complaints", ["Make", "Complaints", "Rows"], rows)

    rows = con.sql("""
        SELECT MAKETXT, count(DISTINCT CAMPNO) AS campaigns, count(*) AS row_count
        FROM recalls WHERE RCLTYPECD = 'V'
        GROUP BY MAKETXT ORDER BY campaigns DESC LIMIT 10
    """).fetchall()
    print_table("Top 10 makes by recall campaigns", ["Make", "Campaigns", "Rows"], rows)


def missing_values(con, table, columns):
    """Share of rows where each column is empty or only spaces."""
    # One expression per column, so DuckDB counts them all in a single pass.
    counts = ", ".join(
        f"count(*) FILTER ({column} IS NULL OR trim({column}) = '')" for column in columns
    )
    total, *missing = con.sql(f"SELECT count(*), {counts} FROM {table}").fetchall()[0]
    rows = [(c, m, f"{100 * m / total:.1f}%") for c, m in zip(columns, missing, strict=True)]
    rows.sort(key=lambda row: row[1], reverse=True)
    print_table(f"Missing values: {table}", ["Column", "Missing rows", "Share"], rows)


def hidden_missing_values(con):
    """Filled-in values that really mean 'unknown', so blank counts miss them."""
    checks = [
        ("YEARTXT = 9999 (unknown year)", "YEARTXT = '9999'"),
        ("COMPDESC starts with UNKNOWN", "COMPDESC ILIKE 'UNKNOWN%'"),
        ("MODELTXT starts with UNKNOWN", "MODELTXT ILIKE 'UNKNOWN%'"),
        ("VEH_SPEED = 0 (parked, or not given?)", "VEH_SPEED = '0'"),
        ("MILES = 0 (new car, or not given?)", "MILES = '0'"),
    ]
    counts = ", ".join(f"count(*) FILTER ({condition})" for _, condition in checks)
    values = con.sql(f"SELECT {counts} FROM complaints").fetchall()[0]
    rows = [(label, n) for (label, _), n in zip(checks, values, strict=True)]
    print_table("Hidden missing values: complaints", ["Value", "Rows"], rows)


def example_complaints(con):
    """Five vehicle complaints, skipping any text with a phone number or email."""
    # Sorting by md5 gives a random-looking pick that is the same on every run.
    rows = con.sql(r"""
        SELECT ODINO, LDATE, YEARTXT, MAKETXT, MODELTXT, COMPDESC, CDESCR
        FROM complaints
        WHERE PROD_TYPE = 'V'
          AND LDATE >= '20150101'
          AND length(CDESCR) BETWEEN 150 AND 600
          AND NOT regexp_matches(CDESCR, '@|\d{3}\D{0,2}\d{3}\D?\d{4}')
        ORDER BY md5(CMPLID) LIMIT 5
    """).fetchall()
    print("\n### Example complaints")
    for odino, received, year, make, model, component, text in rows:
        print(f"\n**{year} {make} {model}** | {component} | received {received} | ODINO {odino}\n")
        print(f"> {text}")


if __name__ == "__main__":
    con = load()
    row_counts(con)
    date_ranges(con)
    complaints_per_year(con)
    top_makes(con)
    missing_values(con, "complaints", COMPLAINT_COLUMNS)
    missing_values(con, "recalls", RECALL_COLUMNS)
    hidden_missing_values(con)
    example_complaints(con)
