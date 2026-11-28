# Data profile: NHTSA complaints and recalls

Files downloaded 2026-11-25. The newest record in them is from 2026-11-23.

This page has two parts: the findings in plain language, then the full tables
printed by `python src/profile_data.py`.

## Where the data came from

The old host `www-odi.nhtsa.dot.gov` no longer exists, so everything came from
`https://static.nhtsa.gov/odi/ffdd/`.

| File | Contents | Lines |
| --- | --- | --- |
| `cmpl/FLAT_CMPL.zip` | All complaints since 1995 | 2,270,295 |
| `rcl/FLAT_RCL_PRE_2010.zip` | Older recalls | 81,715 (5 blank) |
| `rcl/FLAT_RCL_POST_2010.zip` | Newer recalls | 248,685 |
| `cmpl/CMPL.txt`, `rcl/RCL.txt` | Column definitions | |

Recalls used to be a single `FLAT_RCL.zip`. They are now two files with the
same 29 columns. No recall campaign appears in both, so they can be stacked
into one table without double counting.

## Key findings

**1. A row is not a complaint.** The complaints table has 2,270,295 rows but only
1,635,218 distinct complaints (`ODINO`). A complaint that names three components
gets three rows. Counting rows overstates totals by 39% and changes rankings:
by rows Chrysler is 9th and GMC 10th, by complaints it is the other way round.
Recalls work the same way: 330,395 rows but 30,491 campaigns (`CAMPNO`). Two
Mercedes-Benz campaigns alone fill 31,204 rows.

**2. `LDATE` is the safe complaint date. `FAILDATE` needs cleaning.** `LDATE` (received by
NHTSA) is always filled in and always plausible, 1995-01-01 to 2026-11-23.
`FAILDATE` (incident) is blank in 110,144 rows and implausible in 5,829 more.
Of those, 5,647 are exactly `19010101`, which is a placeholder and not a real date.
Recall `ODATE` has placeholders too (`11111111`, 67 rows). Its 18 future dates
(2027-08-16) may be planned notifications, so "future" does not have to mean "wrong".

**3. People report late.** Among rows with a usable incident date, the median gap
between the incident and the report is 20 days, but for one row in ten it is 482
days or more. This matters for early warning: an incident cannot be used before
NHTSA received it.

**4. Some blanks mean "does not apply".** `ORIG_OWNER_YN`, `ANTI_BRAKES_YN`,
`CRUISE_CONT_YN` and `VEHICLES_TOWED_YN` are each blank in 72,637 rows. That is
exactly the number of rows that are not vehicles (tires, equipment, child seats,
and 19 rows with no product type). Tire and car-seat columns are nearly empty for
the same reason.

**5. Some missing values are disguised.** Model year `9999` means unknown (82,693
rows). Component `UNKNOWN OR OTHER` covers 120,230 rows. In 2021 NHTSA started
publishing blank Y/N fields as `N` and blank numbers as `0`, so `CRASH = N` can mean
"no crash" or "not answered". A `VEH_SPEED` of 0 (294,318 rows) is just as unclear.

**6. Coverage changes over time.** VIN is missing in 23% of 1990s rows, 26% of 2000s
rows, and only 2% of 2020s rows. `STATE_OF_INCIDENT` and `VEHICLE_OPERATOR` were added in
April 2026 and are filled only for complaints received in 2026 (the first month
with any is February).

**7. The columns that matter most are nearly complete.** Make, model, year and
component are blank in fewer than 150 rows each, and the complaint text in 39.
The text is cut at 2,048 characters.

**8. Names need light cleaning.** `MERCEDES-BENZ` (18,954 rows), `MERCEDES BENZ` (15,190)
and `MERCEDES-BENz` (10) are the same make. Merged they have 25,066 vehicle complaints,
which does not change the top 10.

**9. Small oddities.** 4,684 complaint rows are exact copies apart from their `CMPLID`.
In 584 rows the incident is dated after the complaint was received. Five recall records
(27119, 27402, 29218, 30166, 30168) are blank lines in NHTSA's own file.

## What not to conclude

- **More complaints does not mean a worse car.** Ford leads, but these counts are not
  adjusted for how many Fords are on the road.
- **Complaints are not verified.** Anyone can file one, and news coverage or a recall
  can itself trigger more of them.
- **2026 is a partial year.** Do not compare its total with full years.
- **Complaint text can contain personal details.** A rough search for US-style phone
  numbers matched 35,379 rows (some will be company or hotline numbers). The examples
  below leave out any text with a phone number or email address.

## How the load was checked

- Row counts match an independent count of the raw lines, and every non-blank line has
  exactly 51 (complaints) or 29 (recalls) columns.
- Both files were also parsed with plain Python. The number of blanks and the total
  characters in each of the 80 columns matched DuckDB exactly.

## Full tables

In these tables "Suspicious" means before 1950 or after the newest record in the
complaints file. Percentages are rounded, so 100.0% can still leave a few filled rows.

### Row counts

| Table | Rows | Distinct events | Event ID column |
| --- | --- | --- | --- |
| complaints | 2,270,295 | 1,635,218 | ODINO |
| recalls | 330,395 | 30,491 | CAMPNO |

### Date ranges

| Column | Meaning | Earliest | Latest | Blank | Not a date | Suspicious |
| --- | --- | --- | --- | --- | --- | --- |
| complaints.LDATE | complaint received by NHTSA | 1995-01-01 | 2026-11-23 | 0 | 0 | 0 |
| complaints.FAILDATE | incident happened | 0003-10-20 | 2203-07-26 | 110,144 | 0 | 5,829 |
| recalls.RCDATE | recall report received | 1966-01-19 | 2026-11-20 | 0 | 0 | 0 |
| recalls.ODATE | owners notified | 1111-11-11 | 2027-08-16 | 13,875 | 0 | 93 |

### Complaints received per year

| Year | Complaints |
| --- | --- |
| 1995 | 25,601 |
| 1996 | 24,988 |
| 1997 | 24,963 |
| 1998 | 26,427 |
| 1999 | 41,617 |
| 2000 | 49,744 |
| 2001 | 43,924 |
| 2002 | 41,724 |
| 2003 | 45,366 |
| 2004 | 49,086 |
| 2005 | 40,172 |
| 2006 | 30,700 |
| 2007 | 33,117 |
| 2008 | 37,626 |
| 2009 | 38,162 |
| 2010 | 65,778 |
| 2011 | 49,420 |
| 2012 | 41,921 |
| 2013 | 50,425 |
| 2014 | 77,631 |
| 2015 | 76,541 |
| 2016 | 72,515 |
| 2017 | 69,385 |
| 2018 | 65,559 |
| 2019 | 75,263 |
| 2020 | 58,601 |
| 2021 | 49,195 |
| 2022 | 53,447 |
| 2023 | 62,994 |
| 2024 | 67,762 |
| 2025 | 74,370 |
| 2026 | 71,517 |

### Top 10 makes by complaints

| Make | Complaints | Rows |
| --- | --- | --- |
| FORD | 294,560 | 387,381 |
| CHEVROLET | 186,542 | 254,476 |
| DODGE | 111,748 | 154,413 |
| TOYOTA | 108,743 | 141,259 |
| HONDA | 96,209 | 128,695 |
| JEEP | 88,244 | 126,222 |
| NISSAN | 72,710 | 98,033 |
| HYUNDAI | 56,502 | 79,314 |
| GMC | 48,948 | 65,455 |
| CHRYSLER | 46,978 | 67,520 |

### Top 10 makes by recall campaigns

| Make | Campaigns | Rows |
| --- | --- | --- |
| FORD | 1,764 | 15,272 |
| CHEVROLET | 1,205 | 4,823 |
| DODGE | 833 | 2,902 |
| GMC | 727 | 2,915 |
| FREIGHTLINER | 625 | 4,870 |
| BMW | 549 | 4,897 |
| MERCEDES-BENZ | 514 | 45,425 |
| FOREST RIVER | 451 | 2,925 |
| MACK | 433 | 3,166 |
| HONDA | 432 | 10,222 |

### Missing values: complaints

| Column | Missing rows | Share |
| --- | --- | --- |
| VEHICLE_OPERATOR | 2,270,236 | 100.0% |
| RESTRAINT_TYPE | 2,264,268 | 99.7% |
| MANUF_DT | 2,263,702 | 99.7% |
| SEAT_TYPE | 2,263,535 | 99.7% |
| DOT | 2,256,934 | 99.4% |
| ORIG_EQUIP_YN | 2,254,853 | 99.3% |
| TIRE_FAIL_TYPE | 2,254,765 | 99.3% |
| TIRE_SIZE | 2,253,920 | 99.3% |
| LOC_OF_TIRE | 2,253,489 | 99.3% |
| DEALER_TEL | 2,244,358 | 98.9% |
| REPAIRED_YN | 2,228,573 | 98.2% |
| STATE_OF_INCIDENT | 2,195,780 | 96.7% |
| DEALER_ZIP | 2,094,685 | 92.3% |
| DEALER_STATE | 2,035,671 | 89.7% |
| DEALER_CITY | 2,035,225 | 89.6% |
| DEALER_NAME | 1,989,461 | 87.6% |
| TRANS_TYPE | 1,939,392 | 85.4% |
| FUEL_SYS | 1,930,965 | 85.1% |
| PURCH_DT | 1,887,966 | 83.2% |
| NUM_CYLS | 1,811,861 | 79.8% |
| DRIVE_TRAIN | 1,756,824 | 77.4% |
| FUEL_TYPE | 1,678,686 | 73.9% |
| OCCURENCES | 1,297,903 | 57.2% |
| MILES | 1,138,634 | 50.2% |
| VEH_SPEED | 1,095,069 | 48.2% |
| VIN | 333,941 | 14.7% |
| FAILDATE | 110,144 | 4.9% |
| ORIG_OWNER_YN | 72,637 | 3.2% |
| ANTI_BRAKES_YN | 72,637 | 3.2% |
| CRUISE_CONT_YN | 72,637 | 3.2% |
| VEHICLES_TOWED_YN | 72,637 | 3.2% |
| COMPDESC | 149 | 0.0% |
| CDESCR | 39 | 0.0% |
| MFR_NAME | 24 | 0.0% |
| MAKETXT | 24 | 0.0% |
| MODELTXT | 24 | 0.0% |
| YEARTXT | 24 | 0.0% |
| PROD_TYPE | 19 | 0.0% |
| CITY | 13 | 0.0% |
| STATE | 10 | 0.0% |
| CMPLID | 0 | 0.0% |
| ODINO | 0 | 0.0% |
| CRASH | 0 | 0.0% |
| FIRE | 0 | 0.0% |
| INJURED | 0 | 0.0% |
| DEATHS | 0 | 0.0% |
| DATEA | 0 | 0.0% |
| LDATE | 0 | 0.0% |
| CMPL_TYPE | 0 | 0.0% |
| POLICE_RPT_YN | 0 | 0.0% |
| MEDICAL_ATTN | 0 | 0.0% |

### Missing values: recalls

| Column | Missing rows | Share |
| --- | --- | --- |
| RPNO | 312,670 | 94.6% |
| FMVSS | 245,872 | 74.4% |
| BGMAN | 187,846 | 56.9% |
| ENDMAN | 187,610 | 56.8% |
| MFR_COMP_PTNO | 156,410 | 47.3% |
| MFR_COMP_DESC | 156,014 | 47.2% |
| MFR_COMP_NAME | 152,415 | 46.1% |
| MFGCAMPNO | 127,851 | 38.7% |
| NOTES | 34,954 | 10.6% |
| CONEQUENCE_DEFECT | 17,631 | 5.3% |
| ODATE | 13,875 | 4.2% |
| DESC_DEFECT | 8,225 | 2.5% |
| CORRECTIVE_ACTION | 8,137 | 2.5% |
| INFLUENCED_BY | 1 | 0.0% |
| RECORD_ID | 0 | 0.0% |
| CAMPNO | 0 | 0.0% |
| MAKETXT | 0 | 0.0% |
| MODELTXT | 0 | 0.0% |
| YEARTXT | 0 | 0.0% |
| COMPNAME | 0 | 0.0% |
| MFGNAME | 0 | 0.0% |
| RCLTYPECD | 0 | 0.0% |
| POTAFF | 0 | 0.0% |
| MFGTXT | 0 | 0.0% |
| RCDATE | 0 | 0.0% |
| DATEA | 0 | 0.0% |
| RCL_CMPT_ID | 0 | 0.0% |
| DO_NOT_DRIVE | 0 | 0.0% |
| PARK_OUTSIDE | 0 | 0.0% |

### Hidden missing values: complaints

| Value | Rows |
| --- | --- |
| YEARTXT = 9999 (unknown year) | 82,693 |
| COMPDESC starts with UNKNOWN | 120,230 |
| MODELTXT starts with UNKNOWN | 16,000 |
| VEH_SPEED = 0 (parked, or not given?) | 294,318 |
| MILES = 0 (new car, or not given?) | 13,762 |

### Example complaints

**2013 MINI COOPER** | AIR BAGS | received 20220323 | ODINO 11457950

> The vehicle has a faulty seat sensor that causes the vehicle to default to having a non-occupied seat with warning lights. In this situation, a passenger will not have an air bag deploy even if they’re heavy enough to otherwise trigger the weight sensor. This is happening on my vehicle and, based on internet research, most other R56 models to the point of a market existing for electronic bypass modules. Mini will not repair for a reasonable cost.

**2023 HONDA CR-V** | FORWARD COLLISION AVOIDANCE: AUTOMATIC EMERGENCY BRAKING | received 20260525 | ODINO 11739957

> I was driving on the freeway on Saturday 5/23/26 when a helium balloon flew into my lane. The vehicle suddenly applied maximum braking on its own without any dashboard warning, alert sound, or driver notification. It was so severe the tires were screeching. The accelerator was unresponsive for several seconds before I was able to accelerate again.  This created a dangerous situation because I could have been rear-ended by another car.

**2015 PORSCHE MACAN** | SERVICE BRAKES | received 20240317 | ODINO 11577902

> BREAKS FAILED WITHOUT ANY WARNING ALMOST GOT INTO NEAR FATAL ACCIDENT DUE TO FRONT BREAK HOSE LEAK/SNAP (without any warning) MECHANIC HAD ANOTHER PORSHE MACAN TOWED IN WITH SIMILAR PROBLEMS.

**2017 FORD F-350 SD** | SUSPENSION | received 20190801 | ODINO 11241042

> AT 45-65 MPH IF THE TRUCK HITS THE SLIGHTEST BUMP IN THE ROAD THE TIRES AND STEERING WHEEL START SHAKING UNCONTROLLABLY. YOU LOSE ALL CONTROL OF THE VEHICLE UNLESS YOU CAN STOP THE VEHICLE BEFORE CAUSING A CRASH. THE FIRST TIME THIS HAPPENED THE TRUCK DRIFTED THROUGH 4 LANES BEFORE COMING TO A STOP.

**2009 FORD ESCAPE HYBRID** | STEERING | received 20220405 | ODINO 11459667

> The contact owns a 2009 Ford Escape Hybrid. The contact stated that while driving at an undisclosed speed, the power steering assist failed, causing the steering wheel to be difficult to maneuver. The power steering sensor failed warning message was displayed. The vehicle was not diagnosed nor repaired by an independent mechanic or dealer. The manufacturer was made aware of the failure but informed the contact that there was no recall associated with the VIN. The failure mileage was approximately 140,000.
