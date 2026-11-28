# Part taxonomy

19 classes. A complaint can have more than one. The exact mapping from NHTSA's names is in
[`dbt/seeds/component_to_class.csv`](../dbt/seeds/component_to_class.csv), which is the only place to change it.
Run `python src/build_labels.py` to rebuild the labels and the counts below.

The label is the part of NHTSA's `COMPDESC` before the first colon, for example
`STEERING:COLUMN` becomes `STEERING`.

| Class | What it covers | NHTSA names |
| --- | --- | --- |
| `engine` | Engine, cooling, oil, stalling | ENGINE, ENGINE AND ENGINE COOLING |
| `electrical_system` | Battery, wiring, electronics, software, communication | ELECTRICAL SYSTEM, COMMUNICATION(S) |
| `power_train` | Transmission, driveline, axles | POWER TRAIN |
| `brakes` | Service and parking brakes | SERVICE BRAKES (all types), PARKING BRAKE |
| `steering` | Steering, including power steering | STEERING |
| `suspension` | Springs, shocks, control arms | SUSPENSION |
| `fuel_propulsion` | Fuel system and hybrid propulsion | FUEL/PROPULSION SYSTEM, FUEL SYSTEM (all types), HYBRID PROPULSION SYSTEM |
| `speed_control` | Throttle, accelerator, cruise control | VEHICLE SPEED CONTROL |
| `forward_collision_avoidance` | Automatic emergency braking, collision warning | FORWARD COLLISION AVOIDANCE |
| `lane_departure` | Lane keeping and lane warning | LANE DEPARTURE |
| `back_over_prevention` | Rear camera, rear sensors | BACK OVER PREVENTION |
| `stability_traction` | Stability control, traction control | ELECTRONIC STABILITY CONTROL, TRACTION CONTROL SYSTEM |
| `air_bags` | Air bags and their sensors | AIR BAGS |
| `seat_belts` | Seat belts | SEAT BELTS |
| `seats` | Seats | SEATS |
| `structure_latches` | Body, doors, hood, latches | STRUCTURE, LATCHES/LOCKS/LINKAGES |
| `visibility` | Windshield, windows, wipers, mirrors | VISIBILITY, VISIBILITY/WIPER |
| `lighting` | Exterior and interior lights | EXTERIOR LIGHTING, INTERIOR LIGHTING |
| `wheels_tires` | Wheels and tires | WHEELS, TIRES |

The "what it covers" column is our short description, not an official NHTSA definition.

**Merged on purpose:** old and new names for the same part, for example ENGINE AND ENGINE COOLING
with ENGINE. Small groups went into a close neighbour, for example the parking brake into `brakes`.

**Left out:** unknown components, general equipment, trailer hitches, child-seat parts, and
FIRERELATED and ROLLOVER, which are outcomes rather than parts. If a complaint also has a usable
component, only the unusable tag is dropped and the complaint stays.

A component name that is not in the CSV stops the script, so new NHTSA names are never lost silently.

## How many complaints get a label

| Step | Complaints |
| --- | --- |
| In scope (vehicles, model years 2015–2027) | 391,490 |
| Only unknown components | −32,503 |
| Only other unusable components | −1,505 |
| Text blank or under 20 characters | −1,131 |
| **Labelled** | **356,351** |

Of these, 101,545 (28.5%) have two or more classes.

## Class sizes (snapshot of 2026-11-25)

A complaint with two classes counts in both, so shares add up to more than 100%.

| Class | Labelled complaints | Share | In golden set | In tuning set |
| --- | --- | --- | --- | --- |
| `engine` | 92,281 | 25.9% | 538 | 84 |
| `electrical_system` | 73,098 | 20.5% | 425 | 75 |
| `power_train` | 62,203 | 17.5% | 349 | 54 |
| `brakes` | 37,993 | 10.7% | 228 | 27 |
| `steering` | 32,185 | 9.0% | 185 | 20 |
| `fuel_propulsion` | 31,610 | 8.9% | 168 | 27 |
| `structure_latches` | 21,993 | 6.2% | 108 | 10 |
| `forward_collision_avoidance` | 21,960 | 6.2% | 130 | 14 |
| `visibility` | 17,724 | 5.0% | 93 | 16 |
| `air_bags` | 17,508 | 4.9% | 99 | 7 |
| `speed_control` | 17,288 | 4.9% | 91 | 12 |
| `suspension` | 13,192 | 3.7% | 70 | 9 |
| `lighting` | 12,414 | 3.5% | 70 | 10 |
| `wheels_tires` | 9,846 | 2.8% | 65 | 8 |
| `back_over_prevention` | 7,598 | 2.1% | 49 | 12 |
| `lane_departure` | 6,803 | 1.9% | 35 | 7 |
| `seat_belts` | 5,912 | 1.7% | 37 | 4 |
| `seats` | 5,436 | 1.5% | 34 | 5 |
| `stability_traction` | 4,229 | 1.2% | 30 | 2 |

## Three separate sets

| Set | Complaints | Used for | Fingerprint |
| --- | --- | --- | --- |
| `golden` | 2,000 | The final score only. Never tune on it. | `a7a63488b7b660f8` |
| `tune` | 300 | LLM prompt tuning and the CI gate. Never trained on. | `cf701157332ddac2` |
| `train` | 354,051 | Training the baseline | |

No complaint and no exact text appears in two sets.

The golden set is 2,000 complaints in a fixed pseudo-random order (md5 of the ODINO): the first 30 of every class
are reserved, then the rest is filled in the same order. Only 3 of the 2,000 differ from a plain
random draw, so class shares stay close to real life. Every golden text is used by one complaint
only, so no exact copy of it is in training.

The tuning set is the next 300 complaints in the same order, minus one that named a private person.
It is committed as `eval/tune_set.csv` with contact details masked (ADR 0002). It is a plain random
draw with no minimum per class, so its rarest class (`stability_traction`) has only 2 examples.

A fingerprint is a hash of the ODINO list. If a new download changes the golden one, NHTSA has
edited an old record and scores are no longer directly comparable.
