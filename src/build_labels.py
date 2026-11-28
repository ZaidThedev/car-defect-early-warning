"""Turn NHTSA's component field into part labels, and set aside test complaints.

    python src/build_labels.py

Writes data/processed/labelled_complaints.parquet, one row per complaint:
    odino, received_date, text, part_classes (a list), split

Also writes eval/tune_set.csv (the 300 tune complaints). It is the only data file in
git, so that CI can run the quality gate. In all outputs, contact details in the
text are masked, for example as [PHONE] or [VIN].

split is one of:
    golden  final test set. Never tune prompts, models or thresholds on it.
    tune    for trying out prompts. Never trained on, never used for the final score.
    train   everything else.

Why it works this way: docs/taxonomy.md and docs/adr/0001-nhtsa-component-labels.md
"""

import hashlib

from load_data import PROJECT_DIR, load

MAPPING_FILE = PROJECT_DIR / "dbt" / "seeds" / "component_to_class.csv"
OUTPUT_FILE = PROJECT_DIR / "data" / "processed" / "labelled_complaints.parquet"
TUNE_FILE = PROJECT_DIR / "eval" / "tune_set.csv"

GOLDEN_SIZE = 2000
MIN_PER_CLASS = 30
TUNE_SIZE = 300
# Left out of the committed tune set: names a private person in a way the masking misses.
TUNE_EXCLUDE = ["11384337"]
# Complaints received after this day can never enter golden or tune, so a newer
# download does not add new candidates to them.
HELD_OUT_CUTOFF = "20261123"

# In scope: vehicles (not tires or car seats), model years 2015 and newer.
# The part is the text before the first colon: 'STEERING:COLUMN' -> 'STEERING'.
IN_SCOPE = """
    CREATE TABLE in_scope AS
    SELECT ODINO AS odino, LDATE AS received_date, CDESCR AS raw_text,
           trim(split_part(COMPDESC, ':', 1)) AS component
    FROM complaints
    WHERE PROD_TYPE = 'V'
      AND try_cast(YEARTXT AS INTEGER) BETWEEN 2015 AND 2027
"""

# Hide contact details. Each rule is (pattern, replacement), applied in this order.
# They catch common formats only, so some names or unusual formats can remain.
MASK_RULES = [
    (r"https?://\S+|www\.\S+", "[URL]"),
    (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL]"),
    (r"\b[A-HJ-NPR-Za-hj-npr-z0-9]{17}\b", "[VIN]"),
    (r"(\+?1[-. ]?)?\(?\b\d{3}\)?[-. ]{0,3}\d{3}[-. ]{0,3}\d{4}\b", "[PHONE]"),
    (r"\b\d{8,}\b", "[NUMBER]"),
    (
        r"((?i:manager|advisor|writer|technician|salesman|representative|agent))"
        r"\s+[A-Z][a-z]+ [A-Z][a-z]+\b",
        r"\1 [NAME]",
    ),
    (r"\b((?i:named))\s+[A-Z][a-z]+\b", r"\1 [NAME]"),
]
MASK = "raw_text"
for pattern, replacement in MASK_RULES:
    MASK = f"regexp_replace({MASK}, '{pattern}', '{replacement}', 'g')"

# One row per complaint. text_key is the original text, so masking cannot change
# which complaints count as copies. The inner join drops components with no class (unknown,
# equipment, ...), so a complaint left with no class at all disappears here.
LABELLED = f"""
    CREATE TABLE labelled AS
    SELECT odino, received_date, {MASK} AS text,
           list_sort(list(DISTINCT part_class)) AS part_classes,
           lower(trim(regexp_replace(raw_text, '\\s+', ' ', 'g'))) AS text_key
    FROM in_scope JOIN mapping USING (component)
    WHERE part_class IS NOT NULL AND length(trim(raw_text)) >= 20
    GROUP BY odino, received_date, raw_text
"""

# Golden and tune candidates must have a text no other complaint uses. Otherwise a
# copy of one could sit in training. Sorting by md5 gives a random-looking
# order that is the same on every run.
CANDIDATES = f"""
    CREATE TABLE candidates AS
    SELECT odino, text_key, part_classes, md5('golden-v1' || odino) AS pick_order
    FROM labelled
    WHERE received_date <= '{HELD_OUT_CUTOFF}'
    QUALIFY count(*) OVER (PARTITION BY text_key) = 1
"""

# First reserve the first 30 complaints of every class, then fill up to 2,000 with
# the next complaints in the same order. A complaint with two classes can be
# reserved twice, so DISTINCT keeps it once.
GOLDEN = f"""
    CREATE TABLE golden AS
    WITH per_class AS (
        SELECT odino, pick_order, unnest(part_classes) AS part_class FROM candidates
    ),
    reserved AS (
        SELECT DISTINCT odino FROM (
            SELECT odino FROM per_class
            QUALIFY row_number() OVER (PARTITION BY part_class ORDER BY pick_order)
                    <= {MIN_PER_CLASS}
        )
    )
    SELECT odino, text_key FROM candidates
    ORDER BY (odino IN (SELECT odino FROM reserved)) DESC, pick_order
    LIMIT {GOLDEN_SIZE}
"""

# The next 300 complaints that are not golden.
TUNE = f"""
    CREATE TABLE tune AS
    SELECT odino, text_key FROM candidates
    WHERE odino NOT IN (SELECT odino FROM golden)
      AND odino NOT IN ({", ".join(f"'{o}'" for o in TUNE_EXCLUDE)})
    ORDER BY pick_order LIMIT {TUNE_SIZE}
"""

HELD_OUT = """
    CREATE TABLE held_out AS
    SELECT odino, text_key, 'golden' AS split FROM golden
    UNION ALL
    SELECT odino, text_key, 'tune' AS split FROM tune
"""


def build(con):
    con.execute(
        f"CREATE TABLE mapping AS SELECT * FROM read_csv('{MAPPING_FILE.as_posix()}', "
        "header=true, all_varchar=true, delim=',', quote='\"')"
    )
    con.execute(IN_SCOPE)

    # A component name we have never seen must be mapped on purpose, not lost.
    unmapped = con.execute(
        "SELECT DISTINCT component FROM in_scope ANTI JOIN mapping USING (component)"
    ).fetchall()
    if unmapped:
        raise ValueError(f"Add these to {MAPPING_FILE.name}: {unmapped}")

    con.execute(LABELLED)
    con.execute(CANDIDATES)
    con.execute(GOLDEN)
    con.execute(TUNE)
    con.execute(HELD_OUT)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"""
        COPY (
            SELECT odino, received_date, text, part_classes,
                   coalesce(held_out.split, 'train') AS split
            FROM labelled LEFT JOIN held_out USING (odino)
            -- A complaint added later could repeat a golden or tune text: leave it out.
            WHERE held_out.split IS NOT NULL
               OR labelled.text_key NOT IN (SELECT text_key FROM held_out)
            ORDER BY odino
        ) TO '{OUTPUT_FILE.as_posix()}' (FORMAT parquet)
    """)

    TUNE_FILE.parent.mkdir(exist_ok=True)
    con.execute(f"""
        COPY (
            SELECT odino, text, array_to_string(part_classes, '|') AS part_classes
            FROM read_parquet('{OUTPUT_FILE.as_posix()}') WHERE split = 'tune' ORDER BY odino
        ) TO '{TUNE_FILE.as_posix()}' (FORMAT csv, HEADER)
    """)


if __name__ == "__main__":
    con = load()
    build(con)

    out = f"read_parquet('{OUTPUT_FILE.as_posix()}')"
    print("split counts:", con.execute(f"SELECT split, count(*) FROM {out} GROUP BY 1").fetchall())

    for split in ["golden", "tune"]:
        ids = con.execute(
            f"SELECT odino FROM {out} WHERE split = '{split}' ORDER BY odino"
        ).fetchall()
        fingerprint = hashlib.sha256(",".join(row[0] for row in ids).encode()).hexdigest()
        print(f"{split} fingerprint:", fingerprint[:16])

    print("\n| Class | Labelled complaints | Share | In golden set | In tuning set |")
    print("| --- | --- | --- | --- | --- |")
    for name, total, share, golden, tune in con.execute(f"""
        WITH exploded AS (SELECT split, unnest(part_classes) AS part_class FROM {out})
        SELECT part_class, count(*), count(*) / (SELECT count(*) FROM {out}),
               count(*) FILTER (split = 'golden'), count(*) FILTER (split = 'tune')
        FROM exploded GROUP BY 1 ORDER BY 2 DESC
    """).fetchall():
        print(f"| `{name}` | {total:,} | {share:.1%} | {golden} | {tune} |")
