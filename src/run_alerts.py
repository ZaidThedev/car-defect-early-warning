"""Run the early-warning detectors on the current data and log every decision.

    python src/run_alerts.py

Uses the settings chosen by the backtest (eval/early_warning_params.json) and writes:
- <out>/alerts.parquet: one row per alert episode, for both detectors. dbt builds the
  fct_alerts mart from it.
- <out>/alert_decisions.parquet: the audit log. One row per detector, group and week in
  which the group had at least 1 complaint in the last 4 weeks (in all other weeks no
  setting can fire, because every min_count is 3 or more). Each row has the numbers
  behind the decision and the reason: fired, new_episode, below_min_count, warming_up,
  recently_recalled, below_threshold.
- eval/early_warning_runs.csv: one row per run (append only): when, code version, data
  date, settings and how many alerts. No complaint data, so it is committed.
<out> is $PREDICTIONS_DIR, by default data/processed.
"""

import csv
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from backtest import PARAMS_FILE, alert_dates, blocked_matrix, git_commit, load_matchings
from early_warning import (
    RECENT_WEEKS,
    WARMUP_WEEKS,
    Params,
    baseline_and_sigma,
    cusum_alerts,
    eligible,
    episodes,
    ewma_limit,
    ewma_statistic,
    load_weekly_counts,
    trailing_sum,
)
from load_data import PROJECT_DIR

# In a container the run log goes to the data volume (compose.yaml), not into the image.
RUN_LOG = Path(
    os.environ.get("EARLY_WARNING_RUN_LOG", PROJECT_DIR / "eval" / "early_warning_runs.csv")
)
RUN_FIELDS = [
    "run_id",
    "started_at",
    "git_commit",
    "data_up_to",
    "groups",
    "weeks",
    "params",
    "ewma_episodes",
    "cusum_episodes",
    "episodes_last_4_weeks",
    "decisions_logged",
]


DECISION_SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("detector", pa.string()),
        ("make", pa.string()),
        ("model", pa.string()),
        ("model_year", pa.int32()),
        ("part_class", pa.string()),
        ("week_start", pa.date32()),
        ("alert_date", pa.date32()),
        ("complaints_week", pa.int32()),
        ("complaints_last_4_weeks", pa.int32()),
        ("baseline_per_week", pa.float32()),
        ("statistic", pa.float32()),
        ("limit", pa.float32()),
        ("decision", pa.string()),
    ]
)


def decision_table(wc, params, mean, sigma, z, blocked, run_id):
    """Every logged decision of one detector, as columns for a Parquet table."""
    counts = wc.counts
    recent = trailing_sum(counts, RECENT_WEEKS - 1) + counts
    warmed = eligible(counts, 0)  # enough weeks since the group's first complaint
    if params.detector == "ewma":
        stat, limit = z, ewma_limit(mean, sigma, params.threshold)
        raw = (z > limit) & eligible(counts, params.min_count) & ~blocked
    else:
        allowed = eligible(counts, params.min_count) & ~blocked
        stat, raw = cusum_alerts(counts, mean, sigma, params.threshold, allowed)
        limit = np.full_like(stat, params.threshold)
    new_episode = episodes(raw)

    g_idx, t_idx = np.nonzero(recent >= 1)
    reason = np.full(len(g_idx), "below_threshold", dtype=object)
    reason[recent[g_idx, t_idx] < params.min_count] = "below_min_count"
    reason[~warmed[g_idx, t_idx]] = "warming_up"
    reason[blocked[g_idx, t_idx]] = "recently_recalled"
    reason[raw[g_idx, t_idx]] = "fired"
    reason[new_episode[g_idx, t_idx]] = "new_episode"

    groups = wc.groups
    return {
        "run_id": [run_id] * len(g_idx),
        "detector": [params.detector] * len(g_idx),
        "make": [groups[g][0] for g in g_idx],
        "model": [groups[g][1] for g in g_idx],
        "model_year": np.array([groups[g][2] for g in g_idx], dtype=np.int32),
        "part_class": [groups[g][3] for g in g_idx],
        "week_start": wc.weeks[t_idx],
        "alert_date": alert_dates(wc.weeks)[t_idx],
        "complaints_week": counts[g_idx, t_idx].astype(np.int32),
        "complaints_last_4_weeks": recent[g_idx, t_idx].astype(np.int32),
        "baseline_per_week": mean[g_idx, t_idx].round(3),
        "statistic": stat[g_idx, t_idx].round(3),
        "limit": limit[g_idx, t_idx].astype(np.float32).round(3),
        "decision": reason.astype(str),
    }


def main():
    out_dir = Path(os.environ.get("PREDICTIONS_DIR", PROJECT_DIR / "data" / "processed"))
    out_dir.mkdir(parents=True, exist_ok=True)
    chosen = {d: Params(**p) for d, p in json.loads(PARAMS_FILE.read_text()).items()}
    started_at = datetime.now(UTC)
    run_id = f"{started_at:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"

    wc = load_weekly_counts()
    _, _, part_events, _ = load_matchings(wc.groups, wc.weeks)
    blocked = blocked_matrix(part_events, wc.weeks, wc.counts.shape)
    mean, sigma = baseline_and_sigma(wc.counts)
    z = ewma_statistic(wc.counts, mean)
    print(f"run {run_id}: {len(wc.groups):,} groups, data up to {wc.last_received}")

    tables = [decision_table(wc, p, mean, sigma, z, blocked, run_id) for p in chosen.values()]
    # A fixed schema, so an empty result (as in CI's small fixture) still has typed columns.
    decisions = pa.concat_tables([pa.table(t, schema=DECISION_SCHEMA) for t in tables])
    pq.write_table(decisions, out_dir / "alert_decisions.parquet")
    alerts = decisions.filter(pc.equal(decisions["decision"], "new_episode"))
    pq.write_table(alerts.drop_columns(["decision"]), out_dir / "alerts.parquet")

    per_detector = {d: 0 for d in chosen}
    for d in alerts["detector"].to_pylist():
        per_detector[d] += 1
    # The start of the last 4 weeks (the first week if the data is shorter than that).
    recent_cut = pa.scalar(wc.weeks[max(len(wc.weeks) - RECENT_WEEKS, 0)].item(), pa.date32())
    last_4 = int(pc.sum(pc.greater_equal(alerts["week_start"], recent_cut)).as_py() or 0)
    row = {
        "run_id": run_id,
        "started_at": started_at.isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "data_up_to": str(wc.last_received),
        "groups": len(wc.groups),
        "weeks": len(wc.weeks),
        "params": json.dumps({d: p.as_dict() for d, p in chosen.items()}, sort_keys=True),
        "ewma_episodes": per_detector.get("ewma", 0),
        "cusum_episodes": per_detector.get("cusum", 0),
        "episodes_last_4_weeks": last_4,
        "decisions_logged": decisions.num_rows,
    }
    new_file = not RUN_LOG.exists()
    with RUN_LOG.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RUN_FIELDS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        writer.writerow(row)
    print({k: row[k] for k in ["ewma_episodes", "cusum_episodes", "episodes_last_4_weeks"]})
    print(f"{decisions.num_rows:,} decisions logged; warm-up is {WARMUP_WEEKS} weeks")


if __name__ == "__main__":
    main()
