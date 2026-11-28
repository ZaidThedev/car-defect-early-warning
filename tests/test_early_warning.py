"""Detector and backtest tests on hand-made weekly series (no data files needed)."""

import numpy as np

from backtest import Matching, alert_dates, blocked_matrix, score
from early_warning import (
    COOLDOWN_WEEKS,
    WARMUP_WEEKS,
    Params,
    baseline_and_sigma,
    detect,
    episodes,
    trailing_sum,
)

EWMA = Params("ewma", 3.0, 3)
CUSUM = Params("cusum", 4.0, 3)
WEEKS = np.datetime64("2020-01-06") + np.arange(120) * np.timedelta64(7, "D")


def series(*values):
    return np.array([values], dtype=np.float32)


def flat_then_jump(n=120, jump_at=60, before=1.0, after=8.0):
    x = np.full((1, n), before, dtype=np.float32)
    x[0, jump_at:] = after
    return x


def test_trailing_sum_excludes_the_current_week():
    assert trailing_sum(series(1, 2, 3, 4), 2).tolist() == [[0, 1, 3, 5]]


def test_no_detector_sees_the_future():
    """Changing weeks after t must not change any alert up to t (the backtest rule)."""
    x = flat_then_jump()
    changed = x.copy()
    changed[0, 70:] = 50  # a different future
    for params in (EWMA, CUSUM):
        a, b = detect(x, params), detect(changed, params)
        assert (a[:, :70] == b[:, :70]).all()
        mean_a, _ = baseline_and_sigma(x)
        mean_b, _ = baseline_and_sigma(changed)
        assert (mean_a[:, :71] == mean_b[:, :71]).all()


def test_both_detectors_fire_on_a_jump_and_not_on_a_flat_series():
    for params in (EWMA, CUSUM):
        alerts = detect(flat_then_jump(), params)
        assert alerts[0, 60:63].any(), params
        assert not alerts[0, :60].any(), params
        assert not detect(np.full((1, 120), 2.0, np.float32), params).any(), params


def test_min_count_blocks_tiny_groups():
    x = np.zeros((1, 120), np.float32)
    x[0, 0] = 1  # first complaint, so the warm-up is over later
    x[0, 60] = 2  # from 0 to 2: a big jump in sigmas, but only 2 complaints
    for params in (EWMA, CUSUM):
        assert not detect(x, params).any()


def test_no_alert_during_warm_up():
    x = np.zeros((1, 120), np.float32)
    x[0, 50] = 1  # first complaint
    x[0, 50 + WARMUP_WEEKS - 1] = 10  # a jump before the warm-up is over
    for params in (EWMA, CUSUM):
        assert not detect(x, params)[0, : 50 + WARMUP_WEEKS].any()


def test_one_episode_per_problem():
    alert = np.zeros((1, 40), bool)
    alert[0, [5, 6, 7, 5 + COOLDOWN_WEEKS + 3]] = True
    assert np.flatnonzero(episodes(alert)).tolist() == [5, 5 + COOLDOWN_WEEKS + 3]


def test_blocked_weeks_cannot_alert():
    x = flat_then_jump()
    blocked = np.zeros_like(x, dtype=bool)
    blocked[0, 55:80] = True
    for params in (EWMA, CUSUM):
        assert not detect(x, params, blocked=blocked)[0, 55:80].any()


# --- backtest scoring -------------------------------------------------------


def one_group(events):
    return Matching("part", np.array([0]), events, 1, WEEKS)


def test_score_counts_hits_misses_and_lead_time():
    alerts = np.zeros((1, len(WEEKS)), bool)
    alerts[0, [10, 30]] = True
    d = alert_dates(WEEKS)
    recall = d[10] + np.timedelta64(100, "D")  # 100 days after the first alert
    m = one_group([(0, recall)])
    pre = m.pre(cutoff=np.datetime64("2030-01-01"))
    s = score(alerts, m, pre, ("2019-01-01", "2030-01-01"), ("2019-01-01", "2030-01-01"))
    # Alert 10 is a hit. Alert 30 is ~140 days after the recall: a false alarm.
    assert (s["alerts"], s["hits"], s["caught"], s["median_lead_days"]) == (2, 1, 1, 100)


def test_tuning_cannot_see_recalls_after_its_cutoff():
    m = one_group([(0, alert_dates(WEEKS)[10] + np.timedelta64(30, "D"))])
    assert not m.pre(cutoff=alert_dates(WEEKS)[10]).any()
    assert m.pre(cutoff=np.datetime64("2030-01-01")).any()


def test_blocked_for_365_days_after_a_recall():
    recall = alert_dates(WEEKS)[20]
    blocked = blocked_matrix([(0, "C1", recall)], WEEKS, (1, len(WEEKS)))
    weeks_blocked = np.flatnonzero(blocked[0])
    assert weeks_blocked[0] == 20 and len(weeks_blocked) == 53  # 365 days = 52.1 weeks
