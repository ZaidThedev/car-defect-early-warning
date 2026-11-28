# Early-warning backtest results

From `src/backtest.py`, run on 2026-11-27 with data received up to 2026-11-24
(`eval/backtest_results.json`). Method and rules: ADR 0007.

## Headline

**The EWMA and CUSUM spike detectors do not beat chance.** Their alerts are followed by a recall
about as often as a randomly chosen week in which the same group already had 3 or more
complaints in 4 weeks. The signal is complaint **volume**, not a sudden jump:

| Complaints in the last 4 weeks (any week, no detector) | Followed by a same-part recall within 365 days | Same vehicle, any part |
| --- | --- | --- |
| 1 or more | 5.0% | 34.7% |
| 3 or more | 9.4% | 42.1% |
| 5 or more | 12.2% | 44.7% |
| 10 or more | 17.7% | 48.9% |
| 20 or more | 22.4% | 51.0% |

Report period: weeks of 2022-01-01 to 2025-11-24, excluding the year after a recall of the same
group.

## Results table (report period, frozen settings)

Settings were chosen on 2018–2021 by the best part-level F1:
- EWMA: L = 3, at least 3 complaints in 4 weeks.
- CUSUM: h = 4, at least 3 complaints in 4 weeks.

They were then scored once on 2022 onward.

| Detector | Matching | Alerts | Precision | Chance precision | Recall | Median lead time | False alarms per month |
| --- | --- | --- | --- | --- | --- | --- | --- |
| EWMA | same part | 3,798 | 8.7% | 9.4% | 5.5% (432 of 7,860) | 171 days | 74 |
| CUSUM | same part | 5,092 | 8.0% | 9.4% | 6.7% (527 of 7,860) | 178 days | 100 |
| EWMA | same vehicle, any part | 3,798 | 42.1% | 42.1% | 16.8% (1,732 of 10,331) | 214 days | 47 |
| CUSUM | same vehicle, any part | 5,092 | 41.5% | 42.1% | 18.8% (1,940 of 10,331) | 231 days | 64 |

How to read the columns:

- **Precision:** the share of alerts followed by a matching recall within 365 days.
- **Chance precision:** the same share for a random week in which the detector was allowed to
  fire.
- **Recall:** the share of recalls that had an alert 1 to 365 days before.
- **Lead time:** the days from that first alert to the recall.

The tune period (2018–2021) shows the same pattern: part-level precision was 7.3% (EWMA) and
7.5% (CUSUM), against a chance precision of 7.6%.

## What this means

- **Most recalls do not show up as a complaint spike first.** Only about 6% of same-part
  recalls had an alert in the year before. Many recalls come from the manufacturer's own
  testing, or from problems too rare to move weekly counts.
- **When alerts do come before a recall, they come early,** with a median lead of about 6
  months. The Chevrolet Bolt EV 2019 battery recall (2020-11-13) had an electrical_system
  alert 25 days before.
- **Matching on the part is harsh.** Owners and manufacturers file the same defect under
  different parts. The Bolt EV fires were fuel_propulsion in complaints, more than a year
  before the electrical_system recall. Vehicle-level matching shows this, but it also has a
  high chance rate (42%), because high-volume vehicles get many recalls of all kinds.
- **The false-alarm rate is too high to use as is:** 47–100 per month across all groups, depending on detector and matching.

## Not done (follow-ups)

- **Rank groups by complaint volume or rate** (complaints per vehicle sold) instead of
  detecting spikes. The table above suggests that is where the signal is. This needs fleet
  sizes, which NHTSA does not publish.
- **Pick the alert setting for a fixed false-alarm budget** (for example 10 per month) instead
  of best F1. F1 chose the most sensitive end of the grid.
- **Match parts more loosely:** for example, electrical_system together with fuel_propulsion
  for electric vehicles.

Any of these must be tuned on 2018–2021 only. The report period has now been seen, so a second
look at it must be reported as such.
