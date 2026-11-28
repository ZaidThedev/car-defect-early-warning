# ADR 0007: Early-warning detectors and a leak-free backtest

Date: 2026-11-27. Status: accepted. Results: `docs/backtest-results.md`.

## Decision

**What is watched.** Weekly complaint counts per make × model × model year × part class.

- **Part field:** only NHTSA's part field is used (agreed 2026-11-27). The baseline's tags are
  not, because that model was trained on complaints up to 2026 and would leak the future into
  the backtest.
- **Received date only:** a complaint counts in the week NHTSA received it (LDATE). An alert for
  a week is dated the Monday after, when the whole week is known (the backtest rule).
- **Unfinished weeks are dropped:** a test checks that changing later weeks never changes an
  earlier alert.

**Two detectors** (`src/early_warning.py`), each comparing a group with its own past.

- **Baseline:** the average of the previous 26 weeks. Sigma is its square root (Poisson).
- **EWMA:** a smoothed count (30% newest week). It alerts above baseline + L × sigma × √(0.3/1.7).
- **CUSUM:** a running sum of (count − baseline)/sigma − 0.5. It alerts above h, then
  restarts.
- **Both also need these, fixed and not tuned:**
  - at least N complaints in the last 4 weeks (plan problem 5, agreed);
  - 8 weeks since the group's first complaint;
  - no recall of the same group in the past 365 days (a live system would know about it).
- **Episodes:** an episode is the first alert after 13 quiet weeks.

**Backtest** (`src/backtest.py`).

- **Recall date:** the day NHTSA received the manufacturer's defect report.
- **Lead window: 365 days** (agreed). An alert is a hit if a matching recall comes 1 to 365
  days after it. A recall is caught if an alert came 1 to 365 days before it.
- **Matching is exact on make, model, model year and part,** after checking spelling (plan
  problem 6, below).
- **Scored two ways:**
  - **Same part:** the plan.
  - **Same vehicle, any part:** added after the first report run, because owners and recalls
    often name different parts for one defect.
- **Every score comes with a chance precision:** how often a random allowed week would be a
  hit.

**No leakage between tuning and reporting.**

- **Tuning period:**
  - alerts from 2018–2020, so their 365-day windows end by 2021-12-31;
  - recalls from 2019–2021.
  - Nothing dated after 2021-12-31 is used.
- **Grid** (9 settings per detector):
  - EWMA: L ∈ {3, 4, 5}.
  - CUSUM: h ∈ {4, 6, 8}.
  - Both: N ∈ {3, 5, 10}.
- **Choice:** the best part-level F1 of precision and recall.
- **Report period:** the chosen settings are frozen and scored on alerts from 2022-01-01 to
  2025-11-24 (the last date with a full year after it) and recalls from 2022 onward.

**Audit log** (`src/run_alerts.py`).

- **Per decision:** every detector × group × week with at least 1 complaint in the last 4
  weeks gets a row in `alert_decisions.parquet`. It holds the inputs (counts, baseline,
  statistic, limit) and the reason: `new_episode`, `fired`, `below_threshold`,
  `below_min_count`, `warming_up` or `recently_recalled`.
- **Weeks left out:** those with no recent complaint, because no setting can fire there.
- **Per run:** each run also appends one row to a run log, with the code version, data date
  and settings.
- **Size:** 2.4 million rows, 11 MB.

## Result (short)

The detectors are **no better than chance**. The report-period precision is:

| Detector | Same part | Same vehicle | Chance (same part / vehicle) |
| --- | --- | --- | --- |
| EWMA | 8.7% | 42.1% | 9.4% / 42.1% |
| CUSUM | 8.0% | 41.5% | 9.4% / 42.1% |

- **Recall:** 5.5–6.7% (same part), with a median lead of 171–178 days.
- **Complaint volume alone predicts recalls:** 5% of weeks with 1+ complaints in 4 weeks are
  followed by a same-part recall, against 22% with 20+.
- **The result is reported as it is.** The method was not changed after seeing the report
  period, apart from adding the vehicle-level view and chance precision, which make it
  easier to read.

## Plan problem 6: recall name matching (measured)

| | Make/model/year combinations with a recall part |
| --- | --- |
| All | 16,593 |
| Exact match in complaints | 5,658 (34%) |
| Extra matches after normalising case, spaces and hyphens | 15 |
| Make never in complaints (trailers, fire trucks, buses) | 3,484 (21%) |
| Same make and year, same first word of the model (possible name variants, upper bound) | 1,261 (7.6%) |

Normalising adds almost nothing. The large gap is vehicles nobody complained about, so exact
matching stays. Fuzzy matching was not used.

## Rejected

- **Tuning on 2018–2025 together:** the report period would leak into the settings.
- **Counting by incident date:** NHTSA often receives complaints months later (median 20
  days, 10% after 482+ days), so incident dates see the future.
- **Using the baseline's tags for unknown-part complaints:** future data leaks in through the
  model's training data.
- **Logging only fired alerts:** "why did it not fire?" could not be answered later.

## Limitations

- **The chosen settings are at the sensitive edge of the grid** (lowest L, h and N). Choosing
  by F1 rewards recall. A fixed false-alarm budget would choose differently.
- **The recall date is when the manufacturer reports a defect,** not when they first knew about
  it. Lead times measure "before the public recall", nothing earlier.
- **Recalls of vehicles with no complaints count as missed,** although no complaint-based
  method could catch them.
- **No exposure data:** a big group looks busy because many cars are on the road, not because
  it is worse. NHTSA does not publish fleet sizes.
