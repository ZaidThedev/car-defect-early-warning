"""Early-warning detectors: EWMA and CUSUM on weekly complaint counts.

    from early_warning import load_weekly_counts, detect, Params

Unit of watch: one group = make x model x model year x part class (NHTSA's part field,
fct_complaint_parts). Each week, the number of complaints NHTSA *received* that week is
compared with the group's own recent past. Only complaints received by the end of a week
are used for that week (backtest rule, ADR 0007), so a detector never sees the future.

In plain words, for one group and one week t:
- baseline  = average weekly count over the previous 26 weeks (weeks before t only).
- sigma     = sqrt(baseline): complaint counts behave roughly like Poisson counts.
- EWMA      = a smoothed count, 0.3 * this week + 0.7 * the previous EWMA. It alerts when it
              rises above baseline + L * sigma * sqrt(0.3 / 1.7).
- CUSUM     = a running sum of "how many sigmas above baseline", minus a 0.5 allowance,
              never below 0. It alerts when the sum passes h, then restarts at 0.
- Either alert also needs at least min_count complaints in the last 4 weeks (plan
  problem 5), and at least 8 weeks since the group's first complaint, so there is a past
  to compare with.
- An alert episode is the first alert week after 13 quiet weeks, so one problem that keeps
  firing counts once.
Why these choices: docs/adr/0007-early-warning-backtest.md
"""

import os
from dataclasses import asdict, dataclass

import duckdb
import numpy as np

from load_data import PROJECT_DIR

WAREHOUSE = os.environ.get("WAREHOUSE_PATH", str(PROJECT_DIR / "data" / "warehouse.duckdb"))
FIRST_WEEK = "2014-01-06"  # a Monday; model year 2015 vehicles were sold from 2014

BASELINE_WEEKS = 26
RECENT_WEEKS = 4
WARMUP_WEEKS = 8
COOLDOWN_WEEKS = 13
LAMBDA = 0.3  # EWMA weight of the newest week
CUSUM_K = 0.5  # CUSUM allowance, in sigmas
MIN_BASELINE = 0.1  # floor, so a group with an empty past still has a sigma


@dataclass(frozen=True)
class Params:
    detector: str  # "ewma" or "cusum"
    threshold: float  # L for EWMA, h for CUSUM
    min_count: int  # complaints needed in the last RECENT_WEEKS weeks

    def as_dict(self):
        return asdict(self)


@dataclass
class WeeklyCounts:
    groups: list  # (make, model, model_year, part_class) per row
    weeks: np.ndarray  # week start dates (datetime64[D]), Mondays
    counts: np.ndarray  # float32 [groups x weeks]
    last_received: np.datetime64  # newest received date in the data


def load_weekly_counts(warehouse=WAREHOUSE):
    """Complaint counts per group and received week, as a dense matrix.

    The last week is dropped if it is not complete yet.
    """
    con = duckdb.connect(warehouse, read_only=True)
    rows = con.execute(f"""
        SELECT make, model, model_year, part_class,
               date_trunc('week', received_date)::DATE AS week, count(DISTINCT odino) AS n
        FROM fct_complaint_parts
        WHERE received_date >= DATE '{FIRST_WEEK}'
        GROUP BY ALL
    """).fetchall()
    last = con.execute("SELECT max(received_date) FROM fct_complaint_parts").fetchone()[0]
    con.close()

    last_received = np.datetime64(last, "D")
    first = np.datetime64(FIRST_WEEK, "D")
    # A week is complete when its Sunday is on or before the newest received date.
    n_weeks = int((last_received - first).astype(int) + 1) // 7
    weeks = first + np.arange(n_weeks) * np.timedelta64(7, "D")

    group_index = {}
    for make, model, year, part, *_ in rows:
        group_index.setdefault((make, model, year, part), len(group_index))
    counts = np.zeros((len(group_index), n_weeks), dtype=np.float32)
    for make, model, year, part, week, n in rows:
        w = int((np.datetime64(week, "D") - first).astype(int)) // 7
        if w < n_weeks:
            counts[group_index[(make, model, year, part)], w] = n
    return WeeklyCounts(list(group_index), weeks, counts, last_received)


def trailing_sum(x, window):
    """Sum of the previous `window` columns, not including the current one."""
    c = np.cumsum(np.pad(x, ((0, 0), (1, 0))), axis=1, dtype=np.float64)
    # c[:, t] = sum of columns 0..t-1
    t = np.arange(x.shape[1])
    return (c[:, t] - c[:, np.maximum(t - window, 0)]).astype(np.float32)


def baseline_and_sigma(counts):
    """Mean of the previous BASELINE_WEEKS weeks (fewer at the start) and its Poisson sigma."""
    t = np.arange(counts.shape[1])
    weeks_available = np.minimum(t, BASELINE_WEEKS).astype(np.float32)
    mean = trailing_sum(counts, BASELINE_WEEKS) / np.maximum(weeks_available, 1)
    mean = np.maximum(mean, MIN_BASELINE)
    return mean, np.sqrt(mean)


def eligible(counts, min_count):
    """Weeks where an alert is allowed: enough recent complaints and enough history."""
    recent = trailing_sum(counts, RECENT_WEEKS - 1) + counts  # this week and the 3 before it
    has_any = np.cumsum(counts > 0, axis=1) > 0
    first_week = np.where(has_any.any(axis=1), has_any.argmax(axis=1), counts.shape[1])
    weeks_since_first = np.arange(counts.shape[1])[None, :] - first_week[:, None]
    return (recent >= min_count) & (weeks_since_first >= WARMUP_WEEKS)


def ewma_statistic(counts, mean):
    """EWMA of counts, started at the baseline. Returns the statistic per group and week."""
    z = np.empty_like(counts)
    prev = mean[:, 0].copy()
    for t in range(counts.shape[1]):
        prev = LAMBDA * counts[:, t] + (1 - LAMBDA) * prev
        z[:, t] = prev
    return z


def ewma_limit(mean, sigma, L):
    return mean + L * sigma * np.sqrt(LAMBDA / (2 - LAMBDA))


def cusum_alerts(counts, mean, sigma, h, allowed):
    """One-sided CUSUM on standardised counts; restarts at 0 after each alert.

    Returns (statistic, alert) matrices. Only `allowed` weeks can alert.
    """
    s = np.zeros(counts.shape[0], dtype=np.float32)
    stat = np.empty_like(counts)
    alert = np.zeros(counts.shape, dtype=bool)
    for t in range(counts.shape[1]):
        s = np.maximum(0, s + (counts[:, t] - mean[:, t]) / sigma[:, t] - CUSUM_K)
        stat[:, t] = s
        fire = (s > h) & allowed[:, t]
        alert[:, t] = fire
        s = np.where(fire, 0, s)
    return stat, alert


def episodes(alert):
    """First alert week of each episode: an alert after COOLDOWN_WEEKS quiet weeks."""
    recent_alert = trailing_sum(alert.astype(np.float32), COOLDOWN_WEEKS) > 0
    return alert & ~recent_alert


def detect(counts, params, mean=None, sigma=None, z=None, blocked=None):
    """Alert episodes (bool matrix) for one parameter set.

    blocked: optional bool matrix of weeks where alerts are not wanted, for example the year
    after a recall of the same group (already known, see backtest.py). mean, sigma and z can
    be passed in to reuse them across parameter sets.
    """
    if mean is None or sigma is None:
        mean, sigma = baseline_and_sigma(counts)
    allowed = eligible(counts, params.min_count)
    if blocked is not None:
        allowed &= ~blocked
    if params.detector == "ewma":
        if z is None:
            z = ewma_statistic(counts, mean)
        alert = (z > ewma_limit(mean, sigma, params.threshold)) & allowed
    elif params.detector == "cusum":
        _, alert = cusum_alerts(counts, mean, sigma, params.threshold, allowed)
    else:
        raise ValueError(params.detector)
    return episodes(alert)
