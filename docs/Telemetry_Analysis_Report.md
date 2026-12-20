# SunPower telemetry analysis

Range 2026-12-20T19:42:35.452516Z to 2026-12-20T20:13:48.629276Z UTC in the America/Los_Angeles site timezone.

## Collection and device cadence

- 33 polls over 0.51 observed hours. Failure counts were zero. The report found 0 missing device observations.
- 439 repeated observations out of 792 with interpreted source timestamps (55.43%).
- 13 of 20 polls with distinct inverter updates included multiple source times. Updated panel counts (min / median / p95 / max) 1.00 / 16.00 / 22.00 / 22.00. Largest same-time cohort 1.00 / 11.00 / 16.00 / 16.00.

| Device | Distinct intervals s (min / median / p95 / max) | Age at receipt s (min / median / p95 / max) | Repeat % | Missing |
|---|---:|---:|---:|---:|
| Panel 1 | 150.00 / 150.00 / 156.75 / 165.00 | 5.12 / 76.11 / 136.15 / 136.48 | 60.61 | 0 |
| Panel 2 | 150.00 / 150.00 / 156.75 / 165.00 | 5.12 / 76.11 / 136.24 / 166.28 | 60.61 | 0 |
| Panel 3 | 150.00 / 150.00 / 156.75 / 165.00 | 5.12 / 76.22 / 142.40 / 166.16 | 60.61 | 0 |
| Panel 4 | 135.00 / 150.00 / 165.00 / 165.00 | 10.68 / 91.07 / 152.81 / 166.16 | 60.61 | 0 |
| Panel 5 | 135.00 / 150.00 / 165.00 / 165.00 | 10.68 / 91.07 / 151.21 / 155.12 | 60.61 | 0 |
| Panel 6 | 135.00 / 150.00 / 165.00 / 165.00 | 10.68 / 91.08 / 151.21 / 155.12 | 60.61 | 0 |
| Panel 7 | 135.00 / 150.00 / 165.00 / 165.00 | 10.68 / 91.08 / 151.21 / 155.12 | 60.61 | 0 |
| Panel 8 | 15.00 / 150.00 / 156.00 / 165.00 | 10.68 / 91.08 / 151.21 / 155.12 | 57.58 | 0 |
| Panel 9 | 135.00 / 150.00 / 165.00 / 165.00 | 10.68 / 91.13 / 151.21 / 155.12 | 60.61 | 0 |
| Panel 10 | 150.00 / 150.00 / 156.75 / 165.00 | 10.68 / 91.22 / 151.21 / 155.12 | 60.61 | 0 |
| Panel 11 | 150.00 / 150.00 / 156.75 / 165.00 | 10.68 / 91.22 / 151.21 / 155.12 | 60.61 | 0 |
| Panel 12 | 150.00 / 150.00 / 165.00 / 165.00 | 31.03 / 91.23 / 152.81 / 160.68 | 60.61 | 0 |
| Panel 13 | 150.00 / 150.00 / 156.75 / 165.00 | 16.53 / 91.08 / 151.08 / 151.28 | 60.61 | 0 |
| Panel 14 | 135.00 / 150.00 / 165.00 / 165.00 | 16.17 / 91.08 / 151.08 / 151.28 | 60.61 | 0 |
| Panel 15 | 135.00 / 150.00 / 165.00 / 165.00 | 16.17 / 91.08 / 151.08 / 151.28 | 60.61 | 0 |
| Panel 16 | 135.00 / 150.00 / 165.00 / 165.00 | 16.17 / 91.08 / 151.08 / 151.28 | 60.61 | 0 |
| Panel 17 | 135.00 / 150.00 / 165.00 / 165.00 | 16.17 / 91.08 / 151.08 / 151.28 | 60.61 | 0 |
| Panel 18 | 135.00 / 150.00 / 165.00 / 165.00 | 16.17 / 85.73 / 151.02 / 151.28 | 60.61 | 0 |
| Panel 19 | 135.00 / 150.00 / 165.00 / 165.00 | 16.15 / 80.45 / 147.82 / 151.02 | 60.61 | 0 |
| Panel 20 | 135.00 / 150.00 / 165.00 / 165.00 | 16.03 / 76.37 / 142.35 / 151.02 | 60.61 | 0 |
| Panel 21 | 135.00 / 150.00 / 165.00 / 165.00 | 0.96 / 76.23 / 142.35 / 151.02 | 60.61 | 0 |
| Panel 22 | 135.00 / 150.00 / 165.00 / 165.00 | 16.03 / 76.37 / 142.35 / 151.02 | 60.61 | 0 |
| NET_CONSUMPTION_LOADSIDE | 9.00 / 60.00 / 61.00 / 61.00 | 5.09 / 5.48 / 6.08 / 6.11 | 0.00 | 0 |
| GROSS_PRODUCTION_SITE | 10.00 / 60.00 / 61.00 / 61.00 | 5.41 / 6.08 / 6.26 / 6.37 | 0.00 | 0 |

## Production

- 20 comparable polls, with 0 above the 200 W absolute difference used for this report. Meter minus array W (min / median / p95 / max) -37.30 / 9.60 / 36.65 / 54.60.
- Discrepancy run durations in seconds (min / median / p95 / max) —. A single occurrence has no observed duration.
- Meter counter deltas 2.79 kWh over 1,844.55 s. Integrated meter power 2.79 kWh over 1,844.55 s. The two methods may cover different intervals.
- Suspected low or zero output appeared on one inverter in 3 polls and on multiple panels in 17 polls. Peer comparisons are exploratory because orientation and shading are unknown.

## Panel performance

| Panel | AC W min / max / mean | DC V range | DC A range | Heat sink °C range | Solar zero observations / runs | Zero duration s (min / median / p95 / max) | Short / sustained low | Temperature correlation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 146.70 / 165.40 / 156.16 | 38.45 / 38.70 | 3.84 / 4.36 | 26.00 / 28.00 | 0 / 0 | — | 1 / 1 | 0.94 |
| 2 | 299.10 / 304.30 / 301.08 | 37.36 / 37.73 | 8.26 / 8.39 | 34.00 / 36.00 | 0 / 0 | — | 0 / 0 | -0.65 |
| 3 | 298.40 / 302.40 / 300.44 | 37.39 / 37.82 | 8.36 / 8.48 | 33.00 / 36.00 | 0 / 0 | — | 0 / 0 | 0.37 |
| 4 | 145.60 / 164.10 / 155.08 | 38.51 / 38.73 | 3.84 / 4.38 | 28.00 / 30.00 | 0 / 0 | — | 1 / 3 | 0.92 |
| 5 | 292.30 / 297.80 / 294.58 | 36.30 / 36.73 | 8.32 / 8.44 | 41.00 / 43.00 | 0 / 0 | — | 0 / 0 | -0.36 |
| 6 | 147.10 / 166.00 / 156.69 | 38.43 / 38.73 | 3.83 / 4.37 | 27.00 / 29.00 | 0 / 0 | — | 1 / 2 | 0.88 |
| 7 | 299.70 / 305.90 / 302.36 | 37.19 / 37.56 | 8.31 / 8.45 | 38.00 / 40.00 | 0 / 0 | — | 0 / 0 | -0.25 |
| 8 | 297.10 / 303.00 / 299.44 | 37.12 / 37.49 | 8.37 / 8.51 | 38.00 / 40.00 | 0 / 0 | — | 0 / 0 | -0.04 |
| 9 | 144.80 / 162.60 / 153.66 | 38.42 / 38.63 | 3.80 / 4.33 | 25.00 / 28.00 | 0 / 0 | — | 2 / 1 | 0.91 |
| 10 | 143.60 / 161.20 / 152.41 | 38.31 / 38.55 | 3.86 / 4.38 | 28.00 / 30.00 | 0 / 0 | — | 1 / 1 | 0.89 |
| 11 | 296.30 / 300.90 / 298.34 | 36.79 / 37.17 | 8.39 / 8.50 | 35.00 / 38.00 | 0 / 0 | — | 0 / 0 | -0.39 |
| 12 | 296.70 / 301.70 / 299.10 | 37.10 / 37.42 | 8.26 / 8.36 | 36.00 / 38.00 | 0 / 0 | — | 0 / 0 | -0.07 |
| 13 | 302.10 / 307.80 / 304.70 | 37.09 / 37.47 | 8.35 / 8.45 | 37.00 / 39.00 | 0 / 0 | — | 0 / 0 | 0.01 |
| 14 | 299.60 / 305.30 / 302.24 | 37.18 / 37.56 | 8.31 / 8.39 | 36.00 / 39.00 | 0 / 0 | — | 0 / 0 | 0.04 |
| 15 | 144.50 / 162.80 / 153.57 | 38.26 / 38.49 | 3.85 / 4.37 | 27.00 / 30.00 | 0 / 0 | — | 1 / 2 | 0.85 |
| 16 | 144.10 / 163.30 / 153.75 | 38.41 / 38.57 | 3.82 / 4.34 | 27.00 / 29.00 | 0 / 0 | — | 1 / 2 | 0.86 |
| 17 | 292.00 / 296.90 / 293.91 | 36.97 / 37.23 | 8.26 / 8.35 | 38.00 / 40.00 | 0 / 0 | — | 0 / 0 | 0.13 |
| 18 | 147.00 / 164.40 / 156.25 | 37.86 / 38.09 | 3.86 / 4.37 | 28.00 / 30.00 | 0 / 0 | — | 1 / 4 | 0.83 |
| 19 | 302.10 / 307.70 / 304.32 | 37.26 / 37.58 | 8.31 / 8.42 | 37.00 / 38.00 | 0 / 0 | — | 0 / 0 | 0.01 |
| 20 | 301.40 / 306.80 / 304.16 | 37.23 / 37.56 | 8.35 / 8.47 | 33.00 / 36.00 | 0 / 0 | — | 0 / 0 | 0.26 |
| 21 | 292.80 / 297.80 / 295.30 | 36.74 / 37.03 | 8.32 / 8.44 | 38.00 / 40.00 | 0 / 0 | — | 0 / 0 | 0.23 |
| 22 | 296.30 / 301.00 / 298.73 | 37.41 / 37.68 | 8.15 / 8.26 | 35.00 / 37.00 | 0 / 0 | — | 0 / 0 | 0.55 |

| Panel | Site day | Counter kWh | Integrated AC kWh | Power coverage s |
|---|---|---:|---:|---:|
| 1 | 2026-12-20 | 0.07 | 0.07 | 1,554.55 |
| 2 | 2026-12-20 | 0.13 | 0.13 | 1,554.55 |
| 3 | 2026-12-20 | 0.13 | 0.13 | 1,554.55 |
| 4 | 2026-12-20 | 0.06 | 0.06 | 1,320.00 |
| 5 | 2026-12-20 | 0.11 | 0.11 | 1,320.00 |
| 6 | 2026-12-20 | 0.06 | 0.06 | 1,485.00 |
| 7 | 2026-12-20 | 0.13 | 0.12 | 1,485.00 |
| 8 | 2026-12-20 | 0.14 | 0.14 | 1,650.00 |
| 9 | 2026-12-20 | 0.06 | 0.06 | 1,485.00 |
| 10 | 2026-12-20 | 0.07 | 0.07 | 1,650.00 |
| 11 | 2026-12-20 | 0.14 | 0.14 | 1,650.00 |
| 12 | 2026-12-20 | 0.12 | 0.12 | 1,500.00 |
| 13 | 2026-12-20 | 0.13 | 0.13 | 1,569.55 |
| 14 | 2026-12-20 | 0.13 | 0.12 | 1,485.00 |
| 15 | 2026-12-20 | 0.06 | 0.06 | 1,485.00 |
| 16 | 2026-12-20 | 0.06 | 0.06 | 1,485.00 |
| 17 | 2026-12-20 | 0.11 | 0.11 | 1,320.00 |
| 18 | 2026-12-20 | 0.05 | 0.05 | 1,155.00 |
| 19 | 2026-12-20 | 0.11 | 0.11 | 1,320.00 |
| 20 | 2026-12-20 | 0.11 | 0.11 | 1,320.00 |
| 21 | 2026-12-20 | 0.11 | 0.11 | 1,320.00 |
| 22 | 2026-12-20 | 0.11 | 0.11 | 1,320.00 |

No groups met the daily profile criteria. Comparison requires three overlapping days and uses quarter-hour profiles.

## Signed consumption CT

| Subtype | Phase | Signed kW (min / median / p95 / max) | Negative / zero / positive |
|---|---|---:|---:|
| NET_CONSUMPTION_LOADSIDE | solar production | -2.15 / -2.03 / -1.88 / -1.85 | 33 / 0 / 0 |

The subtype and signed values support investigating a bidirectional measurement. Confirm the relationship to household load or grid flow against independent import/export or known-load observations.

## SQLite storage

- SQLite used 540,672 bytes. Table row counts were app_metadata 1, collector_events 0, devices 24, gateways 1, inverter_samples 726, meter_samples 66, polls 33, storage_daily 1, system_samples 33.
- Measured annual SQLite growth is pending. At the configured poll interval, 11,563,200 inverter rows/year before meter, poll, and raw data. The observed payload sizes project 1,171,753,527.00 compressed raw bytes/year before SQLite overhead, assuming continuous polling and indefinite retention. Measured database growth needs two daily snapshots at least a day apart.

| Site day | Polls | Compressed raw bytes | Inverter rows | Meter rows | Used database bytes | Change bytes |
|---|---:|---:|---:|---:|---:|---:|
| 2026-12-20 | 33 | 73569 | 726 | 66 | 512,000.00 | — |

## Real-time calibration

Use device measurement intervals and age at collection as separate inputs. Repeated timestamps show when the gateway provides cached data. Compare daylight, ramp, sunset and overnight runs before setting exposure windows, freshness limits or anomaly thresholds. Panel profile comparisons need several days.

A full day with distinct inverter samples in daylight and overnight is needed before recommending numeric settings. The report can be regenerated during collection.
