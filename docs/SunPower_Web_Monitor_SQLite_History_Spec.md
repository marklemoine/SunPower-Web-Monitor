# SunPower Web Monitor — SQLite telemetry, historical and smoothed real-time dashboards

**Implementation specification for Codex**  
**Target:** [thomastech/SunPower-Web-Monitor](https://github.com/thomastech/SunPower-Web-Monitor) (existing Python/Flask + vanilla HTML/JavaScript project)  
**Goal:** A standalone, cross-platform, local solar-monitoring application that preserves the existing dashboard and can be contributed upstream.

## 1. Scope and non-negotiable requirements

Add three complementary views:

| View | Purpose |
|---|---|
| `solar_dashboard.html` | Existing upstream dashboard. Preserve its original live/raw behavior and URL compatibility. |
| `solar_realtime.html` | New view presenting equivalent information to the existing dashboard, using recent averaged, quality-checked readings and explicit data-quality indicators. |
| `solar_historical.html` | New view presenting historical system production and individual-panel production, including drilldown to electrical and temperature telemetry. |

- Use Python's built-in `sqlite3`; no MySQL, external database, cloud service, Node.js or mandatory new runtime infrastructure.
- Preserve native Windows, Linux and Raspberry Pi compatibility. WSL/Docker must not be required.
- Keep the original Apache 2.0 license, attribution and compatibility with upstream installation and gateway authentication.
- Monitoring only: do not issue commissioning, configuration, write, restart or control commands to the PVS.
- Do not silently conceal genuine failures or sustained underperformance. Reject isolated telemetry anomalies only from the derived real-time display; retain the underlying measurements for diagnosis.
- All collection and historical analysis must continue when no browser is open.
- Do not rewrite the existing dashboard in a new frontend framework. Use local HTML, CSS and vanilla JavaScript; a small local/vendored chart library is acceptable if needed, with appropriate license notices.

## 2. Background / motivating observations

The original dashboard uses a small Flask proxy (Requests sessions for authenticated newer firmware; direct HTTP for older firmware) and a self-contained browser dashboard. The original service installation is Linux-oriented, but the Python application has already been run successfully on Windows.

The test system is a PVS6 with 22 inverters. Two snapshots showed approximately 3.60 kW and 3.57 kW of summed inverter output, respectively, while the top-level production, consumption and net power tiles showed zero and lifetime energy remained unchanged. Several inverter display slots showed transient 0 W or unusually low output and elevated temperature, then changed on a later snapshot. These observations are not proof of hardware failure or a particular meter bug.

Investigate and account for:
- Separate timestamps and measurement sources for power meters and inverters.
- Missing fields, stale data, different meter subtypes, signed power and parser fallbacks.
- Whether display panel numbering depends on PVS response order; never use a transient array index as device identity.
- Legitimate low generation due to clouds, shadows, orientation, nighttime, faults and real shutdowns.

Before implementation, inspect the current checkout and actual JSON returned by the test gateway (or a sanitized fixture). Report the exact discovered payload fields, units, device types, meter subtypes, timestamps and current parsing behavior. Do not make irreversible assumptions based solely on this specification.

## 3. Proposed architecture

```
                   SunPower PVS5 / PVS6 (local LAN)
                                |
                      PVS client (shared code)
                                |
                    Single background collector
                      /         |           \
               Raw payload   Normalized    Health / quality
                      \         |           /
                             SQLite
                                |
                  Flask read-only JSON endpoints
                       /                     \
              solar_realtime.html      solar_historical.html

Legacy solar_dashboard.html and /devices remain supported.
```

Suggested modules (adapt to existing project conventions):

- `pvs_client.py`: reusable gateway authentication, session expiry/re-login, HTTP/HTTPS retrieval, timeout handling.
- `collector.py`: scheduler, acquisition, validation, normalization, persistence, health.
- `storage.py`: SQLite initialization, migrations, write transactions, bounded read queries.
- `quality.py`: validity, staleness, outlier detection and smoothing functions; deterministic and independently testable.
- `history.py`: time ranges, aggregation and energy calculations.
- existing `proxy.py`: integrate startup and routes with minimal changes.
- `solar_realtime.html`, `solar_historical.html`, optional shared local assets.
- `tests/`: sanitized fixtures, unit and integration tests.

Keep the reusable client separate from Flask request handling. New pages read SQLite/API results and must not create additional upstream polling loops. The legacy endpoint should remain backward compatible; where safely feasible, serve the most recent configured-gateway raw response from the shared collector in a way that preserves its contract. Otherwise document that an open legacy page may still request the gateway independently. Do not introduce multiple background collectors via Flask's debug reloader, multiple workers or concurrent startup. Use a singleton collector per configured gateway and process-safe ownership if more than one application instance is possible.

## 4. Configuration, scheduling and reliability

- Support a single configured PVS gateway for v1, with schema designed to support multiple gateways later.
- Accept gateway address, firmware/auth mode, credentials, poll interval, timeout, time zone and storage location from local configuration or environment variables. Document both Windows and Linux setup. Never persist credentials in the database, URLs generated by the new views, logs or fixtures. Do not change legacy URL handling unnecessarily.
- Default poll interval: **60 seconds**, configurable (e.g. 20/30/60/120 seconds). Default timeout: 20 seconds, or honor existing upstream timeout. Prevent overlapping requests; do not create retry storms. Back off on outages/auth failure and recover automatically.
- Background collector starts with the application and stops cleanly on shutdown. SQLite data and configuration reside in a persistent, writable user-data directory outside the static web root/executable bundle. First launch creates DB/schema. Existing users can still run legacy dashboard without setting up history.
- Dashboard/API refresh may be more frequent than collection (e.g. every 20 seconds) but refreshes cached/local data only. Display last collection time, latest device measurement age and next poll/health as appropriate.
- Record failed polls as events with reason/category, not fake zero measurements. Do not overwrite last successful observations when offline. Treat stale data explicitly.
- Preserve PVS authentication functionality without weakening the application's security. The upstream client tolerates gateway self-signed certificates; keep any necessary exception scoped to the configured local gateway and document it.
- New APIs bind locally by default when practical; LAN viewing must be explicit and access limitations documented. Do not expose credentials, arbitrary proxy targets or sensitive debug payloads through new public routes.
- Graceful restart, non-destructive recovery, backup and configurable retention. No automatic wiping of history on upgrade.

## 5. SQLite data model

Use versioned migrations (e.g. `PRAGMA user_version`, transactional). Enable WAL, busy_timeout and foreign keys where appropriate; use a single writer/thread-owned connections and short read transactions. Use parameterized SQL and batch insertion in one transaction per successful poll. Avoid long locks from history queries. Keep old databases readable or migrate them without dropping data.

Proposed logical tables (names/columns may be refined after actual payload discovery):

| Table | Core purpose and fields |
|---|---|
| `gateways` | id, stable gateway serial or provisioned identity, display name, model, firmware, first_seen_utc, last_seen_utc |
| `devices` | id, gateway_id, device_type, serial (stable identity), model, module_serial if present, subtype, persisted display label/index, first_seen_utc, last_seen_utc |
| `polls` | id, gateway_id, collected_at_utc, status, elapsed_ms, device_count, response_hash, optional raw payload text or compressed blob, error_category (sanitized) |
| `inverter_samples` | poll_id, device_id, received_at_utc, source_timestamp_raw, source_timestamp_utc (nullable unless reliably interpreted), ac_power_w, ac_voltage_v, ac_current_a, dc_power_w, dc_voltage_v, dc_current_a, heatsink_temp_c, lifetime_energy_kwh, device_state, quality_flags |
| `meter_samples` | poll_id, device_id, source_timestamp_raw/utc, recorded power kW (signed, as reported), lifetime counter kWh, power factor, voltage/current/frequency fields supported by payload, subtype, quality_flags |
| `system_samples` | poll_id, gateway_id, collected_at_utc, raw inverter sum W, valid_reporting_count, expected_device_count, reported meter production W, reported consumption/net power when semantically supported, discrepancy/status flags |
| `collector_events` | timestamp, gateway_id, severity, event_type, short sanitized message, optional device_id |
| `app_metadata` | migration/config metadata, non-secret settings and optional derived algorithm version |

Rules:
- Unique device identity: gateway + device type + serial (or a verified stable identifier). If serial unavailable, explicitly mark identity unresolved; never assume response order identifies a physical panel. Maintain labels across restart and shuffled response ordering. Persist mapping; allow optional later user labels/roof group.
- Unique sample per poll/device; index by (device_id, received_at_utc) and (gateway_id, collected_at_utc). Consider source timestamp indexes if justified by real query patterns.
- Store canonical power in W for inverter/system derived fields, kWh for energy, Celsius, V, A. Preserve meter sign/units explicitly as above. Convert kW -> W once; document all conversions.
- Use UTC for acquisition times. Preserve raw gateway time values and parse only if format and timezone semantics are confirmed. Use selected local tz (e.g. America/Los_Angeles) for display, local-day aggregation and DST handling; do not assume PVS timestamps are UTC.
- NULL represents unavailable or invalid values; zero is a real value only if explicitly reported. Reject non-finite/unparseable values from normalized calculations; raw remains available.
- Record each poll even when source readings repeat. Detect duplicate device observations by reliable source timestamp + identity; identical repeated source observations must not receive multiple statistical weights or appear as newly collected physical data. If source time is unreliable/absent, flag freshness as uncertain and do not deduplicate purely by equal power values.
- Store the full available raw JSON payload per successful poll, independently from normalized data, to aid parser debugging. Default raw-payload retention recommendation: 30 days, configurable; permit user-controlled export. Normalized history and daily summaries default to no automatic expiration. Never purge normalized history silently. Use gzip compression or deduplication of identical raw payloads only if beneficial and transparent.
- Provide a SQLite-safe backup facility (online backup API or documented stopped-process backup), including WAL considerations. Data should remain available after upgrades.

For 22 inverters sampled once per minute continuously, approximately 11.56 million inverter rows/year are possible, before meter and poll rows. Benchmark realistic data size and indexed history query latency; report measured storage rather than relying on theoretical row sizes.

## 6. Data quality / real-time smoothing

### 6.1 Keep three distinct concepts

1. **Raw:** exact gateway data, including legitimate zeros, device states and malformed or missing readings in raw payloads.
2. **Normalized:** parsed measurements in consistent units, with timestamps and validity/quality flags.
3. **Smoothed:** derived presentation values used by the new real-time view, with explicit method/source, sample count, time window, last valid reading, and status.

Persist raw and normalized data. Compute derived metrics from a bounded recent window; if derived values are cached or persisted, record algorithm version and inputs. Never overwrite raw data with smoothed values.

### 6.2 Age and validity

- Exclude invalid, missing, stale or repeated observations from averaging. Flag reason: `missing`, `invalid`, `stale`, `duplicate`, `suspected_outlier`, `insufficient_history`, etc. Multiple flags allowed. Treat gateway-level staleness separately from device-level staleness.
- Initial source-age cutoff: max(3 × poll interval, 180 seconds), configurable after measuring actual gateway update cadence. If no trustworthy source timestamp, use receipt time with freshness marked uncertain; do not assert the device measurement itself is fresh.
- An explicit error/offline device state is displayed immediately and never filtered away.
- With fewer than 3 distinct valid readings, show the newest valid value (or `unavailable`) with `warming up / insufficient history`, not a fabricated average.
- Use an independent recent series per stable inverter and metric; do not reject a panel merely because it differs from neighboring panels. Different roof orientations and shading are legitimate.

### 6.3 Recommended deterministic v1 smoothing algorithm

Implement and unit test a configurable robust trailing average, not an averaging function that simply discards all zeros or all low readings.

Default settings:
- Trailing window: up to the latest **5 distinct valid measurements**, no older than **5 minutes** (configurable).
- At least 3 baseline measurements for statistical rejection.
- For inverter AC power in W: median baseline `m`, median absolute deviation `MAD`; reject an isolated candidate when `abs(x - m) > max(30 W, 0.30 × abs(m), 4.5 × MAD)`. Thresholds are initial engineering defaults, not validated PV performance limits.
- Use arithmetic mean of accepted recent observations; round only for display. For other electrical/temperature measurements, specify unit-appropriate thresholds and validation rather than reusing watt thresholds; where no justified rule exists, average valid fresh values without rejection.
- An isolated outlier is retained in raw/history, excluded from the current displayed average and flagged with raw value and time. Show a small data-quality indicator, not an alarming hardware diagnosis.
- **Regime changes:** If two consecutive distinct valid observations agree with one another (difference <= max(30 W, 20% of larger absolute reading)) and both deviate in the same direction beyond the prior baseline threshold, accept the new regime and restart the local smoothing window with those two points. Subsequent points establish a new baseline. Do not keep averaging with outdated high-power samples indefinitely. A persistent zero is a real condition to report, not a permanently rejected outlier.
- Consider a common-mode change safeguard: if a majority of comparable active panels exhibit a contemporaneous coherent production change, accept the event promptly rather than classifying an entire cloud/shutdown as bad telemetry. If implemented, document/test the exact rule; do not require common orientation metadata in v1.
- If all readings are absent, stale, invalid or the accepted window is exhausted, show unavailable, not zero or an ancient average.
- Provide optional view toggle/tooltip to see latest raw value, smoothed value, accepted sample count, window, device source time/age and flags. Do not conceal persistent undervoltage, overtemperature, states or faults.

Examples (AC power only, W):

| Chronological observations | Expected interpretation |
|---|---|
| 180, 182, 179, 0, 181 | Single zero rejected; display near 180; zero still in raw history |
| 180, 182, 179, 0, 0 | Two agreeing new points; display near 0, indicate low production/new regime |
| 180, 182, 179, 850, 181 | Isolated spike rejected; raw spike retained |
| 180, 182, 179, 90, 92 | Confirmed step down; display near 91, not near 180 |
| 0, 0, 0, 0, 0 | Valid sustained zero, e.g. at night |
| 180, 182, missing, stale | Do not convert unavailable data into zero; excessive age eventually yields unavailable |
| repeated timestamp at 180, 180, 180 | One unique observation if source timestamp trustworthy |

Treat these as acceptance fixtures. Avoid excessive smoothing lag. Report and document any deviation from the recommended filter, including tests that show its effect.

## 7. solar_realtime.html

Retain the original dashboard's functional layout/categories: summary production/consumption/net/lifetime, AC voltage, power factor, inverter panel grid with AC W, AC V, DC V/A, heatsink temperature and device status, and system information. Maintain responsive behavior. Preserve the existing dashboard separately; distinguish this new view with clear navigation and label.

### System output and meter handling

- Primary solar output: sum of the latest **smoothed AC power of unique, valid/fresh inverters**; label clearly as inverter-derived output. The sum of normalized raw inverter AC readings is separately available. Never sum DC power as if it were AC.
- Display valid inverter count / expected count. If devices are missing/stale, label the sum partial and do not imply complete system production. Exclude invalid/missing measurements but include genuine zero.
- Show independent reported production-meter output when present, its timestamp and the difference from inverter sum. Flag material disagreement, e.g. meter reports 0 while inverter sum exceeds 200 W across two distinct polls; make threshold configurable. Do not silently substitute the inverter sum into a meter field or claim the meter is faulty without evidence.
- Parse meter types/subtypes explicitly and retain signed raw readings. Consumption CTs can represent net grid flow or gross consumption depending on provisioning. Do not clamp negatives to zero or assume a sign convention or calculate gross load, net power, import/export unless supported by confirmed meter semantics. Display unavailable/ambiguous with explanation rather than a false zero.
- Lifetime production: use a valid documented cumulative meter or inverter-derived sum distinctly labeled; do not fabricate a combined lifetime value or silently mix sources/counters. Flag stale/disagreeing cumulative data.
- Display freshness and collection health at system level. Allow users to inspect raw vs processed data. Distinguish actual sustained low output from a dropped sample.

### Panel grid

- Stable panel label/order by inverter identity. Provide serial/model via details/tooltip, not as a credential.
- Show smoothed AC W, electrical telemetry, and temperature with clear unit conversions. Label heat-sink temperature as such if confirmed, not PV cell or ambient temperature.
- Color normal and relatively low output comparably to legacy (e.g. below 85% of suitable peers) only when peers/irradiance are comparable or clearly describe the comparison as provisional. Suppress relative-output warnings when the array is near zero or insufficient data exists. Use a separate status marker/color for stale, invalid, offline and suspected telemetry outliers.
- Clicking a panel opens its historical chart (stable device identifier) and details.
- Do not interpret a single anomalous point as a hardware failure. Persistent low output should remain visible, with raw readings and duration; advanced degradation/failure diagnosis is a future feature.

## 8. solar_historical.html

Local historical dashboard with:

**Range controls:** last hour, 24 hours, 7 days, 30 days, custom date/time; today and selectable local calendar day. Display timezone, sampling resolution, data coverage and requested range.

**System production:**
- Power (W/kW) over time; raw inverter sum by default, optional smoothed overlay and independent production-meter series if available.
- Clearly show missing data as gaps (not interpolated zeroes); show partial sums distinctly or omit them from full-system totals. Flag meter discrepancy, stale/gap intervals.
- Total energy (kWh) for chosen period and daily production bar chart when data supports it; show method and coverage. If unavailable, show unavailable, not zero.
- Optional consumption/net power only when valid semantics are established, otherwise defer.

**Panel production:**
- Select a stable inverter/panel, support selecting multiple panels for comparison on same time axis and units. Provide an overview/table showing panel identity, energy/coverage and average/peak watts for selected range.
- Show panel AC power over time, raw vs optional smoothed/quality-checked reading. Clicking a panel in real-time links directly to this view.
- Drilldown: DC voltage/current, AC voltage, heat-sink temperature and available lifetime energy. Use separate charts for different units rather than misleading combined axes. Filter by date, preserve selected panel when changing range.
- Display valid data coverage, stale/outlier markers and persistent underproduction where appropriate.
- Optional export current selection to CSV with UTC timestamp, local timezone/display timestamp, device identifier, units and quality flags. No credentials.

**Energy accounting:**
- Prefer verified fresh cumulative kWh deltas within the same physical device and meter source; handle reset, rollover and replacement as distinct segments. Do not bridge decreases or gaps with invented energy; report coverage and limitations.
- Where cumulative measurements are not appropriate, integrate valid power observations using trapezoidal integration: kWh = ((W1 + W2) / 2) × elapsed_seconds / 3,600,000. Deduplicate reliable source observations. Only integrate intervals with acceptable endpoints/coverage and gaps no larger than configurable max (initially 2.5 × polling interval); no extrapolation across unavailable/stale periods or unknown gaps.
- For full-array energy integrate full-coverage sums or sum per-device verified energy with explicitly labeled coverage. Never present a partial-array estimate as the full system.
- Local day boundaries must use the configured timezone and handle 23/25-hour DST days. Allocate intervals across day boundaries correctly; do not aggregate UTC calendar days and relabel them local.
- Treat derived/integrated energy as an estimate, not a utility revenue-grade measurement. Keep raw/normalized history intact, document filtering and optional smoothed overlays.

**Query performance:** server-side range limits and adaptive aggregation for large ranges; return appropriate bucket min/max/average/count/coverage (preserve significant dips/spikes rather than silently averaging them away). Avoid sending millions of observations to the browser. Use indexed queries and, if needed, incremental hourly/daily rollups. Return gaps and quality markers, not misleading interpolations. Target approximately 500–2,000 plotted points per series and ensure full raw export can be handled separately/bounded.

## 9. Flask API and navigation

Keep legacy routes operational. Proposed new routes (adjust names to existing convention):

| Endpoint | Purpose |
|---|---|
| `GET /solar_realtime.html` | New realtime page |
| `GET /solar_historical.html` | New historical page |
| `GET /api/v1/status` | Collector health, timestamps, configured and last-seen device counts, last error category |
| `GET /api/v1/realtime` | System + per-device smoothed/raw latest telemetry and quality metadata |
| `GET /api/v1/devices` | Stable inventory and display mapping |
| `GET /api/v1/history/system?start=...&end=...&resolution=...` | Bounded system/meter time series, coverage, energy summary |
| `GET /api/v1/history/inverters?ids=...&start=...&end=...&resolution=...` | Bounded panel series and quality metadata |
| `GET /api/v1/history/export?...` | Optional bounded CSV export |

Use explicit UTC ISO-8601 timestamps, units, nulls, statuses and source provenance in JSON (e.g., `inverter_sum_smoothed`, `production_meter`). Validate time ranges, device IDs and resolution; consistent HTTP errors. Avoid credentials in URL parameters, debug output and client-accessible API data. No remote writes.

Add lightweight navigation between original, realtime and historical views; make it possible to bookmark without secrets. If preserving the original file byte-for-byte is preferred for upstream, add navigation via a separate index/landing page and links in new views instead of modifying it.

## 10. Deployment and documentation

- Supply `requirements.txt` documenting Flask, Requests and any direct runtime dependencies; SQLite is from Python standard library.
- Maintain upstream Linux setup instructions/service and add native Windows PowerShell instructions/start script. Existing legacy launch remains valid; document how to opt into configured background collection, data location, database initialization, one-process limitation, ports, retention, backup/restore and upgrade.
- Keep dependencies lightweight; no CDN/cloud runtime requirement.
- Include examples for local configuration with placeholders, not real IPs, serials or credentials. Ensure secrets, SQLite files/WAL/SHM, raw payloads and private config are gitignored.
- Structure code so a future PyInstaller executable can include HTML/static assets without storing user data inside the install or unpack directory. Standalone Windows binary packaging is a separate deliverable unless needed now.

## 11. Implementation order and acceptance

### Phase A — discovery + SQLite collector

1. Inspect current source and sanitized JSON; identify field semantics, timestamps, device ordering and meter handling.
2. Introduce reusable client + collection loop, SQLite migrations/schema, fixture-based normalization, storage, config and status.
3. Validate authentication/re-authentication, older firmware handling and resilience. Collect live gateway data on the owner's machine when available.
4. Provide a short discovery/validation note documenting interpretation uncertainties, field mapping and collected row counts.

### Phase B — real-time dashboard

1. Implement testable quality and smoothing functions.
2. Implement realtime endpoint, view, stable identity mappings, raw/filtered states, meter diagnostics, coverage indicators and navigation.
3. Validate output against original dashboard and raw JSON.

### Phase C — historical dashboard

1. Implement bounded history endpoints, aggregation and kWh calculation with explicit data quality/coverage.
2. Implement system and panel charts, filters, comparison, drilldown and optional CSV export.
3. Benchmark representative database size/query load, update docs and prepare upstream-friendly PR(s).

### Required tests / definition of done

- Unit tests for normalized field parsing, units, missing versus zero, signed meter readings, timestamps/timezone, duplicate timestamps, shuffled device order, device replacement, source staleness, DST, reset/gaps and energy integration.
- Test every smoothing fixture above; additionally test sustained true faults, nighttime zeros, genuine cloud/ramp changes, missing/old data and different panel orientations. Ensure faults are not hidden.
- Regression fixture based on observed condition: 22 inverters sum ~3.6 kW while production/consumption meters report zero and cumulative production appears unchanged. Realtime primary output must reflect valid inverter sum and show meter discrepancy/quality rather than invent consumption or display misleading zero.
- Simulate gateway/auth failures and recovery; no fake zero rows, no overlapping requests, no logging credentials.
- Poll with no web browser open, then start multiple dashboard tabs; collector remains independent and new views generate no extra PVS polls.
- Stop/restart process and reopen same DB; history and device mappings persist. Migrations and backups preserve data.
- With a simulated shuffled PVS device list, the same serial continues to correspond to the same panel label and chart.
- System historical output reconciles with valid inverter observations, and full-array vs partial data is explicitly distinguished. History and realtime can be navigated without entering credentials into browser URLs.
- No loss of legacy dashboard functionality for existing users.
- Run automated tests and smoke tests on a clean native Windows setup and Linux (or document what is untested if unavailable). Validate both recent and long-range history performance and responsive browser display.
- Include exact test results, known limitations, data validation findings, and any assumptions or design deviations. Do not claim validation against real PVS hardware unless tested.

**Deliverables for review:** source changes, migration(s), tests and sanitized fixtures, updated README/install instructions, example config, and a concise implementation/validation report. Keep commits focused (collector/schema, smoothing/realtime, historical/aggregation) to simplify upstream contributions.

## 12. Explicitly out of scope for this iteration

Cloud synchronization, MySQL, home automation, tariff/savings optimization, weather/irradiance retrieval, inferred panel degradation forecasts, automated detection of specific hardware failure causes, battery telemetry not validated by the gateway, remote PVS management, paid services, and standalone executable distribution. Design clean modules so these can be evaluated later without destabilizing the core collector.
