"""The volume table and the export's part list (no data files needed)."""

import numpy as np

from backtest import Matching, alert_dates, volume_table
from early_warning import WARMUP_WEEKS
from export_marts import dim_part
from splits import CLASSES

WEEKS = np.datetime64("2020-01-06") + np.arange(60) * np.timedelta64(7, "D")


def test_volume_table_rate_is_the_share_of_busy_weeks_followed_by_a_recall():
    # Two groups with 5 complaints every week. Only group 0 gets a recall, 100 days after
    # the alert date of week 30, so weeks 16..30 of group 0 are followed by it.
    counts = np.full((2, len(WEEKS)), 5, dtype=np.float32)
    recall = alert_dates(WEEKS)[30] + np.timedelta64(100, "D")
    part = Matching("part", np.array([0, 1]), [(0, recall)], 2, WEEKS)
    blocked = np.zeros(counts.shape, dtype=bool)
    period = (str(WEEKS[WARMUP_WEEKS]), str(alert_dates(WEEKS)[-1]))

    (low, high) = volume_table(counts, blocked, (part,), (part.pre(recall),), period, [1, 50])

    pre = part.pre(recall)
    expected = pre[:, WARMUP_WEEKS:].mean()  # warm-up weeks are not allowed to count
    assert low["part_level_rate"] == round(float(expected), 4)
    assert 0 < low["part_level_rate"] < 0.5
    assert low["group_weeks"] == 2 * (len(WEEKS) - WARMUP_WEEKS)
    assert high["part_level_rate"] is None  # no week has 50 complaints
    assert high["group_weeks"] == 0


def test_dim_part_has_every_class_once_plus_other():
    parts = dim_part().column("part_class").to_pylist()
    assert sorted(parts) == sorted([*CLASSES, "other"])
