# SunPower telemetry analysis

Range 2026-12-20T19:42:35.452516Z to 2026-12-21T17:03:58.022315Z UTC in the America/Los_Angeles site timezone.

## Collection and device cadence

- 389 polls over 21.35 elapsed hours. Coverage between successful polls was 6.41 hours (1 collection gaps). Failure counts were {'timeout': 1}. The report found 0 missing device observations.
- 4344 repeated observations out of 9312 with interpreted source timestamps (46.65%).
- 120 of 190 polls with distinct inverter updates included multiple source times. Updated panel counts (min / median / p95 / max) 1.00 / 17.00 / 22.00 / 22.00. Largest same-time cohort 1.00 / 11.00 / 16.00 / 17.00.

- Daylight monitoring coverage was unavailable. Coordinates are optional; producing periods can still be analyzed.

| Device | Distinct intervals s (min / median / p95 / max) | Age at receipt s (min / median / p95 / max) | Producing age p95 s | Repeat % | Missing |
|---|---:|---:|---:|---:|---:|
| Panel 1 | 135.00 / 150.00 / 165.00 / 57,255.00 | 5.12 / 98.37 / 2,344.27 / 3,505.38 | 143.58 | 50.77 | 0 |
| Panel 2 | 15.00 / 150.00 / 165.00 / 57,090.00 | 5.12 / 98.02 / 2,179.27 / 3,340.38 | 143.76 | 52.06 | 0 |
| Panel 3 | 15.00 / 150.00 / 165.00 / 57,255.00 | 5.12 / 98.02 / 2,344.27 / 3,505.38 | 143.71 | 51.03 | 0 |
| Panel 4 | 120.00 / 150.00 / 165.00 / 57,090.00 | 7.84 / 97.85 / 2,179.27 / 3,340.38 | 143.71 | 51.55 | 0 |
| Panel 5 | 135.00 / 150.00 / 165.00 / 57,075.00 | 7.84 / 98.02 / 2,164.27 / 3,325.38 | 143.71 | 51.80 | 0 |
| Panel 6 | 15.00 / 150.00 / 165.00 / 57,075.00 | 7.87 / 98.02 / 2,164.27 / 3,325.38 | 143.87 | 51.80 | 0 |
| Panel 7 | 15.00 / 150.00 / 165.00 / 57,075.00 | 7.87 / 98.35 / 2,164.27 / 3,325.38 | 143.95 | 50.52 | 0 |
| Panel 8 | 15.00 / 150.00 / 165.00 / 56,940.00 | 7.87 / 98.35 / 2,164.27 / 3,325.38 | 144.04 | 51.55 | 0 |
| Panel 9 | 15.00 / 150.00 / 165.00 / 56,925.00 | 7.87 / 98.29 / 2,149.27 / 3,310.38 | 144.57 | 50.77 | 0 |
| Panel 10 | 15.00 / 150.00 / 165.00 / 56,925.00 | 7.87 / 98.91 / 2,149.27 / 3,310.38 | 144.57 | 50.77 | 0 |
| Panel 11 | 15.00 / 150.00 / 165.00 / 58,050.00 | 7.87 / 98.91 / 3,274.27 / 4,435.38 | 144.16 | 48.45 | 0 |
| Panel 12 | 120.00 / 150.00 / 165.00 / 57,060.00 | 8.11 / 98.78 / 2,284.27 / 3,445.38 | 144.23 | 50.77 | 0 |
| Panel 13 | 120.00 / 150.00 / 165.00 / 57,060.00 | 8.11 / 98.68 / 2,284.27 / 3,445.38 | 144.17 | 50.77 | 0 |
| Panel 14 | 120.00 / 150.00 / 165.00 / 57,060.00 | 8.11 / 98.78 / 2,284.27 / 3,445.38 | 144.10 | 50.52 | 0 |
| Panel 15 | 120.00 / 150.00 / 165.00 / 57,540.00 | 7.74 / 98.51 / 2,764.27 / 3,925.38 | 144.10 | 50.52 | 0 |
| Panel 16 | 15.00 / 150.00 / 165.00 / 57,060.00 | 7.74 / 98.33 / 2,284.27 / 3,445.38 | 144.17 | 51.80 | 0 |
| Panel 17 | 15.00 / 150.00 / 165.00 / 57,060.00 | 7.74 / 98.09 / 2,284.27 / 3,445.38 | 144.17 | 51.55 | 0 |
| Panel 18 | 15.00 / 150.00 / 165.00 / 58,020.00 | 7.74 / 98.81 / 3,244.27 / 4,405.38 | 144.09 | 48.71 | 0 |
| Panel 19 | 15.00 / 150.00 / 165.00 / 57,045.00 | 7.74 / 98.74 / 2,269.27 / 3,430.38 | 144.09 | 49.74 | 0 |
| Panel 20 | 120.00 / 150.00 / 165.00 / 57,060.00 | 7.74 / 94.50 / 2,269.27 / 3,430.38 | 143.60 | 51.80 | 0 |
| Panel 21 | 15.00 / 150.00 / 165.00 / 57,060.00 | 0.96 / 97.93 / 2,269.27 / 3,430.38 | 143.79 | 51.29 | 0 |
| Panel 22 | 120.00 / 150.00 / 165.00 / 57,045.00 | 7.74 / 98.58 / 2,254.27 / 3,415.38 | 143.61 | 51.03 | 0 |
| NET_CONSUMPTION_LOADSIDE | 9.00 / 60.00 / 61.00 / 53,765.00 | 4.80 / 5.82 / 6.31 / 6.53 | 6.15 | 0.00 | 0 |
| GROSS_PRODUCTION_SITE | 10.00 / 60.00 / 61.00 / 53,765.00 | 5.22 / 6.04 / 6.48 / 6.71 | 6.34 | 0.00 | 0 |

## Production

- 190 comparable polls, with 45 above the 200 W absolute difference used for this report. Meter minus array W (min / median / p95 / max) -4,649.40 / -19.80 / 448.64 / 1,704.00.
- Discrepancy run durations in seconds (min / median / p95 / max) 0.00 / 0.00 / 60.17 / 60.29. A single occurrence has no observed duration.
- Meter counter deltas 14.46 kWh over 23,082.55 s. Integrated meter power 14.55 kWh over 23,082.55 s. The two methods may cover different intervals.
- Recovered meter energy 0.00 kWh over 1 bounded gaps. These deltas are kept outside the daily totals.
- Suspected low or zero output appeared on one inverter in 19 polls and on multiple panels in 107 polls. Peer comparisons are exploratory because orientation and shading are unknown.

| Interval | From UTC | To UTC | Recovered kWh |
|---|---|---|---:|
| Collection gap | 2026-12-21T01:42:25.375261Z | 2026-12-21T16:38:29.755373Z | — |
| collection gap | 2026-12-21T01:42:19.000000Z | 2026-12-21T16:38:24.000000Z | 0.00 |

## Panel performance

| Panel | AC W min / max / mean | DC V range | DC A range | Heat sink °C range | Solar zero observations / runs | Zero duration s (min / median / p95 / max) | Short / sustained low | Temperature correlation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.00 / 207.30 / 68.54 | 10.83 / 40.68 | 0.01 / 5.27 | 13.00 / 28.00 | 0 / 0 | — | 0 / 1 | -0.51 |
| 2 | 0.00 / 309.30 / 188.00 | 9.92 / 40.36 | 0.00 / 8.50 | 13.00 / 36.00 | 0 / 0 | — | 0 / 0 | -0.13 |
| 3 | 0.00 / 305.10 / 185.43 | 10.25 / 40.33 | 0.03 / 8.51 | 13.00 / 36.00 | 0 / 0 | — | 0 / 0 | -0.11 |
| 4 | 0.00 / 208.50 / 66.33 | 11.26 / 40.72 | 0.03 / 5.34 | 14.00 / 30.00 | 0 / 0 | — | 0 / 1 | -0.35 |
| 5 | 0.00 / 299.00 / 184.10 | 9.70 / 40.21 | 0.00 / 8.46 | 13.00 / 43.00 | 0 / 0 | — | 0 / 0 | -0.40 |
| 6 | 0.00 / 210.10 / 66.82 | 10.43 / 40.41 | 0.02 / 5.35 | 13.00 / 29.00 | 0 / 0 | — | 0 / 1 | -0.38 |
| 7 | 0.00 / 308.00 / 189.10 | 11.30 / 40.55 | 0.01 / 8.45 | 13.00 / 40.00 | 0 / 0 | — | 0 / 0 | -0.35 |
| 8 | 0.00 / 304.90 / 185.37 | 18.32 / 40.61 | 0.03 / 8.51 | 14.00 / 40.00 | 0 / 0 | — | 0 / 0 | 0.07 |
| 9 | 0.00 / 200.80 / 62.89 | 15.64 / 45.67 | 0.03 / 5.21 | 12.00 / 33.00 | 0 / 0 | — | 0 / 2 | -0.33 |
| 10 | 0.00 / 199.60 / 65.19 | 15.82 / 40.68 | 0.01 / 5.25 | 13.00 / 30.00 | 0 / 0 | — | 0 / 1 | -0.44 |
| 11 | 0.00 / 303.90 / 189.57 | 20.27 / 40.44 | 0.04 / 8.50 | 13.00 / 38.00 | 0 / 0 | — | 0 / 0 | -0.15 |
| 12 | 0.00 / 304.60 / 180.92 | 12.84 / 44.97 | 0.02 / 8.40 | 12.00 / 38.00 | 0 / 0 | — | 0 / 1 | 0.69 |
| 13 | 0.00 / 310.10 / 187.88 | 10.70 / 40.60 | 0.01 / 8.49 | 14.00 / 39.00 | 0 / 0 | — | 0 / 0 | -0.11 |
| 14 | 0.00 / 307.90 / 189.26 | 11.44 / 40.58 | 0.02 / 8.43 | 13.00 / 39.00 | 0 / 0 | — | 0 / 0 | -0.02 |
| 15 | 0.00 / 202.80 / 66.70 | 28.57 / 40.71 | 0.02 / 5.28 | 13.00 / 30.00 | 0 / 0 | — | 0 / 1 | -0.44 |
| 16 | 0.00 / 205.80 / 65.63 | 16.49 / 40.70 | 0.02 / 5.30 | 13.00 / 29.00 | 0 / 0 | — | 0 / 1 | -0.39 |
| 17 | 0.00 / 299.80 / 179.78 | 10.23 / 40.49 | 0.02 / 8.38 | 13.00 / 40.00 | 0 / 0 | — | 0 / 0 | -0.16 |
| 18 | 0.00 / 204.40 / 70.94 | 17.23 / 40.06 | 0.02 / 5.26 | 14.00 / 30.00 | 0 / 0 | — | 0 / 1 | -0.46 |
| 19 | 0.00 / 310.40 / 191.43 | 11.44 / 40.71 | 0.01 / 8.47 | 13.00 / 38.00 | 0 / 0 | — | 0 / 0 | -0.07 |
| 20 | 0.00 / 309.40 / 187.72 | 12.54 / 40.57 | 0.02 / 8.49 | 13.00 / 36.00 | 0 / 0 | — | 0 / 0 | -0.22 |
| 21 | 0.00 / 300.70 / 182.46 | 10.29 / 40.09 | 0.02 / 8.47 | 13.00 / 40.00 | 0 / 0 | — | 0 / 0 | -0.16 |
| 22 | 0.00 / 303.20 / 179.66 | 9.29 / 44.90 | 0.00 / 8.30 | 13.00 / 47.00 | 1 / 1 | 0.00 / 0.00 / 0.00 / 0.00 | 1 / 0 | -0.35 |

| Panel | Site day | Counter kWh | Integrated AC kWh | Power coverage s | Mean W | Median heat sink °C |
|---|---|---:|---:|---:|---:|---:|
| 1 | 2026-12-20 | 0.28 | 0.28 | 16,689.55 | 60.51 | 23.00 |
| 1 | 2026-12-21 | 0.06 | 0.06 | 1,365.00 | 160.06 | 14.50 |
| 2 | 2026-12-20 | 0.88 | 0.88 | 16,509.55 | 189.71 | 31.00 |
| 2 | 2026-12-21 | 0.06 | 0.07 | 1,365.00 | 168.05 | 15.50 |
| 3 | 2026-12-20 | 0.89 | 0.89 | 16,824.55 | 186.88 | 29.50 |
| 3 | 2026-12-21 | 0.06 | 0.07 | 1,365.00 | 168.62 | 15.00 |
| 4 | 2026-12-20 | 0.27 | 0.28 | 16,959.55 | 58.18 | 24.50 |
| 4 | 2026-12-21 | 0.06 | 0.06 | 1,365.00 | 160.97 | 16.50 |
| 5 | 2026-12-20 | 0.88 | 0.88 | 16,674.55 | 185.52 | 36.00 |
| 5 | 2026-12-21 | 0.06 | 0.07 | 1,365.00 | 167.70 | 16.50 |
| 6 | 2026-12-20 | 0.27 | 0.27 | 16,794.55 | 58.61 | 23.00 |
| 6 | 2026-12-21 | 0.06 | 0.06 | 1,365.00 | 162.79 | 15.50 |
| 7 | 2026-12-20 | 0.90 | 0.90 | 16,824.55 | 190.69 | 33.00 |
| 7 | 2026-12-21 | 0.06 | 0.07 | 1,365.00 | 170.47 | 15.50 |
| 8 | 2026-12-20 | 0.89 | 0.89 | 16,824.55 | 187.49 | 34.00 |
| 8 | 2026-12-21 | 0.07 | 0.07 | 1,500.00 | 162.84 | 16.00 |
| 9 | 2026-12-20 | 0.27 | 0.27 | 16,689.55 | 57.31 | 23.00 |
| 9 | 2026-12-21 | 0.05 | 0.05 | 1,500.00 | 122.71 | 14.00 |
| 10 | 2026-12-20 | 0.26 | 0.27 | 16,524.55 | 57.01 | 25.00 |
| 10 | 2026-12-21 | 0.06 | 0.06 | 1,500.00 | 150.72 | 15.00 |
| 11 | 2026-12-20 | 0.89 | 0.89 | 16,524.55 | 192.03 | 31.00 |
| 11 | 2026-12-21 | 0.07 | 0.07 | 1,500.00 | 164.06 | 16.00 |
| 12 | 2026-12-20 | 0.89 | 0.89 | 16,824.55 | 187.79 | 32.00 |
| 12 | 2026-12-21 | 0.05 | 0.05 | 1,500.00 | 109.10 | 14.00 |
| 13 | 2026-12-20 | 0.90 | 0.91 | 16,974.55 | 189.85 | 33.00 |
| 13 | 2026-12-21 | 0.07 | 0.07 | 1,500.00 | 167.05 | 16.00 |
| 14 | 2026-12-20 | 0.90 | 0.90 | 16,704.55 | 191.64 | 32.00 |
| 14 | 2026-12-21 | 0.07 | 0.07 | 1,515.00 | 164.65 | 16.00 |
| 15 | 2026-12-20 | 0.27 | 0.27 | 16,704.55 | 58.38 | 24.00 |
| 15 | 2026-12-21 | 0.07 | 0.07 | 1,515.00 | 152.98 | 15.00 |
| 16 | 2026-12-20 | 0.26 | 0.27 | 16,524.55 | 57.17 | 24.00 |
| 16 | 2026-12-21 | 0.07 | 0.07 | 1,515.00 | 154.82 | 15.00 |
| 17 | 2026-12-20 | 0.87 | 0.88 | 16,824.55 | 181.52 | 33.00 |
| 17 | 2026-12-21 | 0.07 | 0.07 | 1,515.00 | 161.31 | 16.00 |
| 18 | 2026-12-20 | 0.29 | 0.29 | 16,539.55 | 62.77 | 25.00 |
| 18 | 2026-12-21 | 0.07 | 0.07 | 1,515.00 | 154.84 | 16.00 |
| 19 | 2026-12-20 | 0.91 | 0.91 | 16,539.55 | 193.92 | 33.00 |
| 19 | 2026-12-21 | 0.07 | 0.07 | 1,515.00 | 165.63 | 15.00 |
| 20 | 2026-12-20 | 0.90 | 0.91 | 16,659.55 | 189.50 | 29.50 |
| 20 | 2026-12-21 | 0.07 | 0.07 | 1,500.00 | 169.00 | 15.00 |
| 21 | 2026-12-20 | 0.88 | 0.88 | 16,719.55 | 184.33 | 33.00 |
| 21 | 2026-12-21 | 0.07 | 0.07 | 1,500.00 | 162.80 | 15.00 |
| 22 | 2026-12-20 | 0.86 | 0.86 | 16,659.55 | 181.22 | 31.00 |
| 22 | 2026-12-21 | 0.07 | 0.07 | 1,500.00 | 163.41 | 15.00 |

Provisional similar-profile groups were [[1, 4, 6, 9, 10, 15, 16, 18], [2, 3, 5, 7, 8, 11, 12, 13, 14, 17, 19, 20, 21, 22]]. These comparisons use overlapping producing quarter-hours and cannot identify roof assignment on their own. Confirm with additional clear and variable days and the physical roof layout.

## Signed consumption CT

| Subtype | Phase | Signed kW (min / median / p95 / max) | Negative / zero / positive |
|---|---|---:|---:|
| NET_CONSUMPTION_LOADSIDE | solar production | -3.85 / -2.33 / -0.45 / 0.06 | 174 / 0 / 1 |
| NET_CONSUMPTION_LOADSIDE | sunset transition | -2.17 / 1.50 / 6.97 / 7.17 | 12 / 0 / 47 |
| NET_CONSUMPTION_LOADSIDE | unclassified | -3.51 / 1.08 / 1.77 / 1.89 | 26 / 0 / 128 |

The subtype and signed values support investigating a bidirectional measurement. Confirm the relationship to household load or grid flow against independent import/export or known-load observations.

## SQLite storage

- SQLite used 5,357,568 bytes. Table row counts were app_metadata 1, collector_events 1, devices 24, gateways 1, inverter_samples 8,536, meter_samples 776, panel_metadata 0, polls 389, storage_daily 2, system_samples 388.
- Measured annual SQLite growth is pending. At the configured poll interval, 11,563,200 inverter rows/year before meter, poll, and raw data. The observed payload sizes project 1,133,994,191.00 compressed raw bytes/year before SQLite overhead, assuming continuous polling and indefinite retention. Measured database growth needs two daily snapshots at least a day apart.
- Based on the current SQLite bytes per recorded poll, the continuous collection scenario is approximately 7,238,914,500.00 total bytes/year. Intermittent use reduces that rate in proportion to captured polls. Initial schema overhead and short-run page allocation make this preliminary.

| Site day | Polls | Compressed raw bytes | Inverter rows | Meter rows | Used database bytes | Change bytes |
|---|---:|---:|---:|---:|---:|---:|
| 2026-12-20 | 362 | 780727 | 7964 | 724 | 512,000.00 | — |
| 2026-12-21 | 27 | 56392 | 572 | 52 | 5,013,504.00 | 4,501,504.00 |

## Real-time calibration

Producing intervals and age use periods with solar generation evidence. Collection gaps and stale after-sunset cache ages are excluded from the calibration sample. Non-contiguous monitoring is supported.

Replay a 3-observation average with a 390 s source window and a 205 s source age limit. The median inverter p95 distinct interval was 165.00 s and the highest inverter p95 age while producing was 144.57 s across 22 inverters.
Use 80 W as a review threshold for step changes during replay, based on observed producing steps. Keep automatic rejection disabled pending validation against real shading and shutdowns. A power step alone cannot identify a telemetry error.

Verify the candidates during dawn and dusk, uneven shade, rapid clouds, and sustained device faults. The signed CT flow direction still needs an independent comparison.
