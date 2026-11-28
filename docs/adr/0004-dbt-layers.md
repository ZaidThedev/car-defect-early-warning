# ADR 0004: dbt layers, scope and tests

Date: 2026-11-26. Status: accepted.

## Decision

| Layer | Models | What it does | Scope |
| --- | --- | --- | --- |
| staging | `stg_complaints`, `stg_recalls` | Types, blanks to null, impossible values to null | All rows |
| intermediate | `int_complaint_components`, `int_recall_components` | Joins each component to its part class | In scope |
| marts | `fct_complaints`, `fct_complaint_parts`, `fct_recall_parts` | Tables Day 2 and 3 use | In scope |

In scope means vehicles (`PROD_TYPE = V`) with model years 2015 to 2027. The years are dbt
variables, so the scope is defined in one place.

**Staging keeps every row.** A test fails if a single raw row is missing. Bad values (model year
9999, the 1901-01-01 placeholder, incident dates after the complaint was added) become null, not
deleted rows. `stg_complaints.is_incident_date_invalid` marks the dates that were impossible, not
blank (6,786 rows on 2026-11-26).

**`fct_complaints` has one row per complaint (ODINO), never per raw row.** A unique test on ODINO
would fail if a complaint ever had two vehicles.

**Marts have enforced contracts.** dbt refuses to build a mart whose columns or types differ from
`_marts.yml`, so a change cannot silently break Day 2 or 3.

**Every component must be mapped.** A test fails if NHTSA adds a component name that
`component_to_class.csv` does not have. Removing ENGINE from the seed made that test fail and
stopped the 11 steps that depend on it.

## Tests

28 tests run in `dbt build`: 21 generic tests (unique, not null, accepted values, relationships)
and 7 written for this project. Among them:

- no raw row lost in staging (complaints and recalls)
- one row per grain in both part tables
- marts contain only the scope
- the part list in `fct_complaints` matches `fct_complaint_parts`

**Source freshness:** complaints warn after 3 days and fail after 7; recalls warn after 7 and fail
after 21. It runs as `dbt source freshness`, not in `dbt build`, because CI uses old made-up dates.

## Found by the tests

- **Null part list:** complaints with no known part first got a null part list instead of an empty
  one, so `has_known_part` was null for 34,008 complaints. Fixed with `coalesce`, and both columns
  now have a not-null constraint.
- **Unmapped recall component:** one recall component, `OTHER` (43 in-scope rows), was missing from the seed.
  It is now mapped as unknown.

## Rejected

- **dbt_utils for tests:** it would add a package. The project's own SQL tests do the same job here.
- **Filtering bad rows out in staging:** it would hide how much is bad. Nulls and flags keep that
  visible.

## Limitations

- **Recall dates are per campaign.** `fct_recall_parts.report_received_date` is the earliest
  report date of the campaign. Day 3 must decide whether that is the right "recall started" date.
- **Recalls without a usable part:** 11,022 of 58,103 in-scope recall rows (2026-11-26 data) have
  no part class (unknown, equipment and similar). The backtest can only use recalls with a part class.
