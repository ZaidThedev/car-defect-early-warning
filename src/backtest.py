"""Backtest the detectors against real recall dates, without leakage.

    python src/backtest.py

What counts as what (365-day lead window, agreed 2026-11-27):
- Recall date: the day NHTSA received the manufacturer's defect report.
- An alert is an alert episode (early_warning.py). It can be raised only after its week
  ends, so the alert date is the Monday after the week.
- An alert is a hit if a matching recall comes 1 to 365 days after it, otherwise it is a
  false alarm. A recall is caught if a matching alert came 1 to 365 days before it. Lead
  time is the days from the first such alert to the recall.
- After a recall, alerts for the same group are switched off for 365 days. A live system
  would know about the recall, and the complaint wave it causes is not an early warning.

"Matching" is scored two ways:
- part level (the plan): same make, model, model year and part class.
- vehicle level: same make, model and model year, any part. Owners and manufacturers often
  file the same defect under different parts (Bolt EV battery fires: fuel_propulsion in
  complaints, electrical_system in the recall). Added after the first report run; the
  detector settings are still chosen on the part-level score.
Each comes with a chance precision: how often a random alert would be a hit, among the
weeks where the detector was allowed to fire.

No leakage: settings are chosen on the tune period using only facts dated up to
2021-12-31, then frozen and scored on the report period (2022 onward).
- Tune: alerts dated 2018-01-01..2020-12-31 (so their 365 days end by 2021-12-31),
  recalls dated 2019-01-01..2021-12-31.
- Report: alerts dated 2022-01-01..365 days before the newest data, recalls dated
  2022-01-01..newest data.
The detectors themselves only ever use complaints received before the alert date.
"""

import json
import os
import subprocess
from datetime import UTC, datetime
from itertools import product

import duckdb
import numpy as np

from early_warning import (
    WAREHOUSE,
    Params,
    baseline_and_sigma,
    detect,
    eligible,
    ewma_statistic,
    load_weekly_counts,
)
from load_data import PROJECT_DIR

LEAD = np.timedelta64(365, "D")
WEEK = np.timedelta64(7, "D")
TUNE = {"alerts": ("2018-01-01", "2020-12-31"), "recalls": ("2019-01-01", "2021-12-31")}
REPORT_START = "2022-01-01"
GRID = {
    "ewma": {"threshold": [3.0, 4.0, 5.0], "min_count": [3, 5, 10]},
    "cusum": {"threshold": [4.0, 6.0, 8.0], "min_count": [3, 5, 10]},
}
RESULTS_FILE = PROJECT_DIR / "eval" / "backtest_results.json"
PARAMS_FILE = PROJECT_DIR / "eval" / "early_warning_params.json"


def day(text):
    return np.datetime64(text, "D")


def alert_dates(weeks):
    """An alert for week t can only be raised once the week is over: the Monday after."""
    return weeks + WEEK


class Matching:
    """How groups map to units (part level: group itself; vehicle level: make+model+year),
    the recall events per unit, and pre[unit, week] = a recall of the unit comes 1..365 days
    after that week's alert date."""

    def __init__(self, name, unit_of, events, n_units, weeks):
        self.name, self.unit_of, self.events = name, unit_of, events
        self.n_units, self.weeks = n_units, weeks

    def pre(self, cutoff):
        """Only recalls dated up to `cutoff` are used, so tuning cannot see later recalls."""
        pre = np.zeros((self.n_units, len(self.weeks)), dtype=bool)
        dates = alert_dates(self.weeks)
        for unit, rdate in self.events:
            if rdate <= cutoff:
                pre[unit, (dates < rdate) & (dates >= rdate - LEAD)] = True
        return pre


def load_matchings(groups, weeks, warehouse=WAREHOUSE):
    """Part-level and vehicle-level matchings, plus how many recall rows matched."""
    con = duckdb.connect(warehouse, read_only=True)
    rows = con.execute("""
        SELECT DISTINCT make, model, model_year, part_class, campaign_number, report_received_date
        FROM fct_recall_parts WHERE part_class IS NOT NULL
    """).fetchall()
    con.close()

    group_index = {g: i for i, g in enumerate(groups)}
    vehicle_index = {}
    for g in groups:
        vehicle_index.setdefault(g[:3], len(vehicle_index))
    vehicle_of = np.array([vehicle_index[g[:3]] for g in groups])

    part_events, vehicle_events = set(), set()
    for mk, md, yr, pc, campaign, d in rows:
        rdate = np.datetime64(d, "D")
        if (mk, md, yr, pc) in group_index:
            part_events.add((group_index[(mk, md, yr, pc)], campaign, rdate))
        if (mk, md, yr) in vehicle_index:
            # One campaign counts once per vehicle, even if it names several parts.
            vehicle_events.add((vehicle_index[(mk, md, yr)], campaign, rdate))
    stats = {
        "recall_rows_with_part": len(rows),
        "part_level_events": len(part_events),
        "vehicle_level_events": len(vehicle_events),
    }
    part = Matching(
        "part", np.arange(len(groups)), [(u, d) for u, _, d in part_events], len(groups), weeks
    )
    vehicle = Matching(
        "vehicle", vehicle_of, [(u, d) for u, _, d in vehicle_events], len(vehicle_index), weeks
    )
    return part, vehicle, sorted(part_events), stats


def blocked_matrix(part_events, weeks, shape):
    """Weeks within 365 days after a recall of the same group (known at the alert date)."""
    blocked = np.zeros(shape, dtype=bool)
    dates = alert_dates(weeks)
    for g, _, rdate in part_events:
        blocked[g, (dates >= rdate) & (dates < rdate + LEAD)] = True
    return blocked


def score(alerts, matching, pre, alert_range, recall_range):
    """Precision, recall, lead time and false alarms per month for one period."""
    dates = alert_dates(matching.weeks)
    a0, a1 = day(alert_range[0]), day(alert_range[1])
    g_idx, t_idx = np.nonzero(alerts)
    in_period = (dates[t_idx] >= a0) & (dates[t_idx] <= a1)
    units = matching.unit_of[g_idx]
    hits = pre[units[in_period], t_idx[in_period]]
    n_alerts = int(in_period.sum())
    months = int((a1 - a0) / np.timedelta64(1, "D")) / 30.44

    alerts_by_unit = {}
    for u, t in zip(units, t_idx, strict=True):
        alerts_by_unit.setdefault(u, []).append(dates[t])
    r0, r1 = day(recall_range[0]), day(recall_range[1])
    caught, leads, n_recalls = 0, [], 0
    for unit, rdate in matching.events:
        if not r0 <= rdate <= r1:
            continue
        n_recalls += 1
        before = [d for d in alerts_by_unit.get(unit, []) if rdate - LEAD <= d < rdate]
        if before:
            caught += 1
            leads.append(int((rdate - min(before)) / np.timedelta64(1, "D")))
    precision = float(hits.sum()) / n_alerts if n_alerts else 0.0
    recall = caught / n_recalls if n_recalls else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "alerts": n_alerts,
        "hits": int(hits.sum()),
        "precision": round(precision, 4),
        "recall_events": n_recalls,
        "caught": caught,
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "median_lead_days": int(np.median(leads)) if leads else None,
        "false_alarms_per_month": round((n_alerts - int(hits.sum())) / months, 1),
    }


def chance_precision(allowed, matching, pre, alert_range):
    """Precision of a random alert among the weeks where the detector was allowed to fire."""
    dates = alert_dates(matching.weeks)
    in_period = (dates >= day(alert_range[0])) & (dates <= day(alert_range[1]))
    g_idx, t_idx = np.nonzero(allowed[:, in_period])
    if len(g_idx) == 0:
        return None
    return round(float(pre[matching.unit_of[g_idx], np.flatnonzero(in_period)[t_idx]].mean()), 4)


VOLUME_LEVELS = [1, 3, 5, 10, 20]


def volume_table(counts, blocked, matchings, pres, alert_range, levels=VOLUME_LEVELS):
    """The volume finding: for weeks with at least N complaints in 4 weeks (no detector),
    how often a matching recall followed within 365 days. Same rules as chance_precision:
    warm-up done, not in the year after a recall of the same group."""
    rows = []
    for n in levels:
        allowed = eligible(counts, n) & ~blocked
        row = {"min_complaints_4_weeks": n}
        for matching, pre in zip(matchings, pres, strict=True):
            row[f"{matching.name}_level_rate"] = chance_precision(
                allowed, matching, pre, alert_range
            )
        dates = alert_dates(matchings[0].weeks)
        in_period = (dates >= day(alert_range[0])) & (dates <= day(alert_range[1]))
        row["group_weeks"] = int(allowed[:, in_period].sum())
        rows.append(row)
    return rows


def git_commit():
    """The code version for the run logs. Images have no .git, so they get it at build time."""
    if os.environ.get("GIT_COMMIT"):
        return os.environ["GIT_COMMIT"]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            cwd=PROJECT_DIR,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main():
    wc = load_weekly_counts()
    shape = wc.counts.shape
    newest = wc.last_received
    part, vehicle, part_events, match_stats = load_matchings(wc.groups, wc.weeks)
    report = {"alerts": (REPORT_START, str(newest - LEAD)), "recalls": (REPORT_START, str(newest))}
    print(f"groups {shape[0]:,}, weeks {shape[1]}, data up to {newest}")

    mean, sigma = baseline_and_sigma(wc.counts)
    z = ewma_statistic(wc.counts, mean)
    blocked = blocked_matrix(part_events, wc.weeks, shape)
    pre = {
        ("part", "tune"): part.pre(day(TUNE["recalls"][1])),
        ("part", "report"): part.pre(newest),
        ("vehicle", "tune"): vehicle.pre(day(TUNE["recalls"][1])),
        ("vehicle", "report"): vehicle.pre(newest),
    }

    # 1. Tune: every setting scored on the tune period, part level. Best F1 wins.
    tuning, chosen = [], {}
    for detector, grid in GRID.items():
        best = None
        for threshold, min_count in product(grid["threshold"], grid["min_count"]):
            params = Params(detector, threshold, min_count)
            alerts = detect(wc.counts, params, mean, sigma, z, blocked)
            s = score(alerts, part, pre[("part", "tune")], TUNE["alerts"], TUNE["recalls"])
            tuning.append({**params.as_dict(), **s})
            print("tune", params, f"P {s['precision']} R {s['recall']} F1 {s['f1']}")
            if best is None or s["f1"] > best[1]["f1"]:
                best = (params, s)
        chosen[detector] = best[0]

    # 2. Score the frozen settings on both periods and both matchings.
    results = {}
    for detector, params in chosen.items():
        alerts = detect(wc.counts, params, mean, sigma, z, blocked)
        allowed = eligible(wc.counts, params.min_count) & ~blocked
        results[detector] = {"params": params.as_dict()}
        for matching in (part, vehicle):
            for period, ranges in (("tune", TUNE), ("report", report)):
                p = pre[(matching.name, period)]
                s = score(alerts, matching, p, ranges["alerts"], ranges["recalls"])
                s["chance_precision"] = chance_precision(allowed, matching, p, ranges["alerts"])
                results[detector][f"{matching.name}_{period}"] = s
                print(detector, matching.name, period, s)

    out = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "data_up_to": str(newest),
        "groups": shape[0],
        "weeks": shape[1],
        "lead_days": int(LEAD / np.timedelta64(1, "D")),
        "periods": {"tune": TUNE, "report": report},
        "recall_matching": match_stats,
        "selection": "highest part-level F1 of precision and recall on the tune period",
        "results": results,
        "tuning": tuning,
    }
    RESULTS_FILE.write_text(json.dumps(out, indent=2) + "\n", newline="\n")
    PARAMS_FILE.write_text(
        json.dumps({d: p.as_dict() for d, p in chosen.items()}, indent=2) + "\n", newline="\n"
    )
    print(f"saved {RESULTS_FILE.name} and {PARAMS_FILE.name}")


if __name__ == "__main__":
    main()
