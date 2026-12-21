# SQLite telemetry collector

The optional collector polls a configured PVS5 or PVS6 gateway while the Python process is running, including when every browser tab is closed. It records the device-list response, normalized inverter and meter readings, and poll failures. The history and real-time views read from SQLite through the local application, so opening multiple tabs does not increase gateway traffic.

## Setup

Install Python 3.10 or newer and use a full checkout. SQLite comes with Python.

On Windows PowerShell, from the checkout:

~~~powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

$collectorDirectory = Join-Path $env:LOCALAPPDATA 'SunPowerWebMonitor'
New-Item -ItemType Directory -Path $collectorDirectory -Force | Out-Null
$env:SUNPOWER_CONFIG = Join-Path $collectorDirectory 'sunpower-history.json'
Copy-Item docs/sunpower-history.example.json $env:SUNPOWER_CONFIG
notepad $env:SUNPOWER_CONFIG
~~~

Set the gateway address and settings in the copied file. For authenticated firmware, enter the gateway credentials when starting the process:

~~~powershell
$gatewayCredential = Get-Credential
$env:SUNPOWER_USERNAME = $gatewayCredential.UserName
$env:SUNPOWER_PASSWORD = $gatewayCredential.GetNetworkCredential().Password
try {
    & .\.venv\Scripts\python.exe .\html\proxy.py
} finally {
    Remove-Item Env:SUNPOWER_USERNAME, Env:SUNPOWER_PASSWORD -ErrorAction SilentlyContinue
}
~~~

On Linux or Raspberry Pi, from the checkout:

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

collector_directory="$HOME/.local/share/sunpower-web-monitor"
mkdir -p -m 700 "$collector_directory"
export SUNPOWER_CONFIG="$collector_directory/sunpower-history.json"
cp docs/sunpower-history.example.json "$SUNPOWER_CONFIG"
chmod 600 "$SUNPOWER_CONFIG"
# Edit the configuration before launch.
(
    read -r -p "PVS username: " SUNPOWER_USERNAME
    read -r -s -p "PVS password: " SUNPOWER_PASSWORD
    printf '\n'
    export SUNPOWER_USERNAME SUNPOWER_PASSWORD
    exec .venv/bin/python html/proxy.py
)
~~~

For pre-authentication firmware, set `auth_mode` to `none` and launch the same Python command without the credential prompt. To enable collection in the existing systemd service, point its working directory and executable at the full checkout and set `SUNPOWER_CONFIG` in the service environment. Keep any credential environment file or private JSON configuration readable only by the service account. Omit `SUNPOWER_CONFIG` to start only the legacy proxy.

| Setting | Behavior |
|---|---|
| `gateway`, `gateway_port` | Hostname or IP address with no URL scheme or path, and optional port. |
| `auth_mode`, `verify_tls` | `session` uses HTTPS with login cookies and one re-login after session expiry. `none` uses HTTP. Keep TLS verification enabled when the gateway certificate is trusted. Set `verify_tls` to `false` only for a known local gateway that requires a self-signed certificate exception. |
| `username`, `password` | Optional in a private config file. `SUNPOWER_USERNAME` and `SUNPOWER_PASSWORD` take precedence. The collector sends credentials in the login request header. |
| `poll_seconds`, `timeout_seconds` | Default to 60 seconds between poll starts and a 20-second request timeout. Failed polls back off and retry automatically. |
| `expected_inverters` | Set to the number of active inverters if known. `null` leaves coverage unconfirmed. |
| `timezone`, `comma_timestamps_are_utc` | `timezone` records the intended local calendar timezone for future views. Set the UTC timestamp option only after comparing the gateway's comma-separated `DATATIME` and `CURTIME` with a known UTC clock. With the default `false`, these strings are retained and their source time is marked uncertain. |
| `data_dir` | Optional absolute data directory outside `html/`. Defaults to `%LOCALAPPDATA%\SunPowerWebMonitor` on Windows and `~/.local/share/sunpower-web-monitor` on Linux (or under `XDG_DATA_HOME`). |
| `raw_retention_days` | Defaults to 30. Use `null` to keep raw responses indefinitely. Poll metadata and normalized history are retained. |
| `energy_gap_seconds` | Maximum interval bridged by the history energy calculation. The default is 2.5 times `poll_seconds`. Explicit missing records and failed polls interrupt integration. |
| `collection_gap_seconds` | Receipt-time threshold for detecting collector gaps and resetting rolling windows. Defaults to 2.5 polling intervals. Explicit poll failures interrupt monitored coverage. |
| `latitude`, `longitude` | Optional decimal site coordinates, with longitude positive east. Configure both to calculate approximate daylight coverage locally. [NOAA solar position equations](https://www.gml.noaa.gov/grad/solcalc/solareqns.PDF) |
| `realtime_samples`, `realtime_window_seconds` | Default to one observation and no smoothing. A configured multi-sample window uses distinct observations and restarts at a missing or failed sample. |
| `realtime_freshness_seconds`, `realtime_outlier_w` | Optional device age and AC power limits. Both default to `null`. Without an age limit, the production tile uses a newly observed source timestamp from the latest successful poll. At least five samples are required when enabling outlier rejection, so a sustained step can be accepted. |
| `bind`, `port` | The opt-in server defaults to `127.0.0.1:5000`. Use a free port such as `5001` to run alongside an existing legacy proxy. Binding to a LAN address exposes the legacy proxy as well as collector status. Use loopback unless LAN access is required and appropriate network controls are in place. |

Open [collector status](http://127.0.0.1:5000/api/v1/status) on the configured port. The endpoint reports the latest attempt, last success, next scheduled poll, and reporting counts. Viewing it reads the local database.

Run one collector per gateway under a single local service account, using one configured address for that gateway. Multiple browsers may read the same server. The gateway lock prevents duplicate collection for the same configured host under that account, including when a second instance points at a different database directory. Stop the collector with Ctrl+C or a normal systemd stop.

## Dashboards and analysis

Open `/solar_historical.html` on the collector port for system power, daily, weekly and monthly energy, panel comparison, electrical and temperature drilldown, and CSV export. The system overview shows acquisition-aligned meter and inverter power. An inverter sum containing only repeated device observations is skipped. Panel plots use verified device time where available and receipt time with an uncertainty flag otherwise. Plotted buckets show mean and min/max; blank spans and red marks indicate gaps. CSV retains individual observations and their quality metadata. Exports are limited to 250,000 rows, with up to eight selected panels.

Energy uses positive or zero deltas of a verified cumulative counter when available. Integrated power is shown separately, and the full-array estimate only covers the intersection of valid intervals for the expected inverter inventory. Historical queries use normalized readings, including genuine zero and unusually high or low observations, with repeat and conflict handling by source timestamp. Daily boundaries use the configured site timezone, including DST transitions.

The collector can stop overnight or at other times. History shades gaps between successful polling sessions, displays coverage for the whole range and for approximate daylight if coordinates are configured, and keeps unobserved power blank. A nondecreasing counter with verified timestamps on the same production meter can recover a total between observations. The recovery ledger and system CSV list the endpoints and delta. Both endpoints must fall inside the selected range. Recovered totals stay outside the hour, day, week and month estimates. Counter resets, meter replacements, invalid readings and ambiguous overlaps break the counter chain. A reset that happened entirely out of view and left a higher reading cannot be detected from the endpoints alone.

Open `/solar_realtime.html` for the current production source, collector health, independent meter and inverter readings, voltages, power factors and panel details. The collector can identify a production meter, but requires evidence about CT provisioning and flow direction before deriving household consumption or grid import/export. Candidate smoothing and outlier settings are opt-in. Explicit failures, unavailable readings and extended collection gaps restart the rolling window.

Generate a Markdown or JSON report from the local SQLite database. Analysis needs no PVS credentials. The default window is the last 24 hours, and `--start` and `--end` accept ISO timestamps. A site calendar day can be selected with `--day`. Use a report window of up to 31 days.

~~~text
python html/analyze_telemetry.py --config <private-config.json> --output telemetry-report.md
~~~

The report shows cadence, repeat rates, signed CT readings by phase, device comparisons, energy and storage estimates. Its peer-relative flags are exploratory. Thermal correlation and production-profile similarity can help decide what to investigate, while differences in orientation, shade and provisioning require independent confirmation. The local status endpoint shows whether collection is active. A read-only instance can be launched with `SUNPOWER_READ_ONLY=1` and a different bind port, for example to inspect a copied database without creating a gateway client.

### Optional roof groups and panel labels

Set panel metadata from the local command line after starting the updated collector once. The list command includes the inverter serials for matching physical devices. The set command updates fields on the existing inverter, while `--clear` removes an optional field. Names, groups, orientation, rated watts and display order persist across restarts. The historical view can filter by roof group and compare selected group peers. Peer comparisons use observed mean AC power and normalize by rated watts when all compared panels have ratings. Confirm the physical roof assignment before recording it.

~~~text
python html/panel_metadata.py --config <private-config.json> list
python html/panel_metadata.py --config <private-config.json> set <serial> --name "West 1" --roof-group "West roof" --orientation SW --rated-watts 400 --display-order 1
~~~

## Optional automatic start on Windows

Run the registration script from the checkout under the Windows account that owns the collector files. The task starts at that user's Windows sign-in and runs without an open terminal or browser. For authenticated firmware, the script can prompt for gateway credentials and store them in a Windows-protected file readable by the same account on the same computer. A private config containing credentials can also be used.

~~~powershell
& .\scripts\Register-SunPowerCollector.ps1
& .\scripts\Remove-SunPowerCollector.ps1
~~~

Register to enable automatic start. Use the removal script when you no longer want automatic start; it leaves the configuration and database on disk. The scheduled task and the collector's gateway lock guard against duplicate writers. Task Scheduler supports restarting an exited process, and the collector itself backs off and retries gateway or network failures. Keep the Windows account signed in and the computer running for continuous collection.

## Database, backups and cadence

The collector creates and versions `telemetry.sqlite3` automatically. Place the database on a local disk. Back up by stopping the collector and copying the database plus any remaining matching SQLite WAL and SHM files together. Restore while the collector is stopped. Keep raw exports private because the gateway payload includes device identifiers.

Schema version 3 adds an optional `panel_metadata` table keyed to the stable inverter ID. Upgrading preserves polls, payloads, device identities, and normalized samples in the existing database. The dashboard and analyzer can read older snapshots, and the metadata editor requires the migration.

Export one retained raw poll to a new file:

~~~text
python html/export_poll.py <path-to-telemetry.sqlite3> <poll-id> raw-poll-123.json
~~~

To measure how frequently distinct inverter readings appear, run this read-only query in a SQLite client. The interval is calculated on the reported device clock. Repeated sightings of the same source time contribute one row per device, and devices with unverified source times are omitted.

~~~sql
WITH source_times AS (
    SELECT DISTINCT device_id, source_timestamp_utc
    FROM inverter_samples
    WHERE source_timestamp_utc IS NOT NULL
), changes AS (
    SELECT device_id, unixepoch(source_timestamp_utc) -
        LAG(unixepoch(source_timestamp_utc)) OVER (
            PARTITION BY device_id ORDER BY source_timestamp_utc
        ) AS seconds
    FROM source_times
)
SELECT device_id, COUNT(seconds) AS intervals, MIN(seconds) AS shortest_seconds,
       ROUND(AVG(seconds), 1) AS mean_seconds, MAX(seconds) AS longest_seconds
FROM changes
GROUP BY device_id
ORDER BY device_id;
~~~

## Initial field discovery

Two authenticated local PVS snapshots taken 66 seconds apart returned a JSON object containing `result` and `devices`. Both contained one `PVS` gateway, 22 `SOLARBRIDGE` inverters, a `PVS5-METER-P` with subtype `GROSS_PRODUCTION_SITE`, and a `PVS5-METER-C` with subtype `NET_CONSUMPTION_LOADSIDE`.

- The inverter AC and DC power fields are `p_3phsum_kw` and `p_mppt1_kw`. The collector converts them to W. Voltage, current, temperature and cumulative energy arrive as numeric strings in fields including `vln_3phavg_v`, `v_mppt1_v`, `i_3phsum_a`, `i_mppt1_a`, `t_htsnk_degc` and `ltea_3phsum_kwh`.
- The signed meter `p_3phsum_kw`, `net_ltea_3phsum_kwh` and `tot_pf_rto` remain as reported in kW, kWh and ratio units. The production sample is also recorded in W for comparison with the inverter sum. Positive and negative counter fields retain their sign and identity without labeling them as import or export.
- `CURTIME` moved forward while all 22 inverter `DATATIME` values stayed fixed. Both meter `DATATIME` values advanced. Comma-separated readings aligned with UTC on this gateway. Collection receipt time, both device time strings and interpreted source time are separate columns.
- Repeated source observations and conflicting readings with the same source time have distinct flags. Every poll and normalized sample is retained. Measurements with unavailable or unverified source time are flagged and are not deduplicated by power.
- The production meter was positive in both live discovery samples. A synthetic fixture covers zero production-meter readings alongside inverter generation. Device update cadence and CT direction will need further evidence.

## Collector validation

On native Windows, a live collection and restart produced three successful polls in the same database, with 66 inverter samples, six meter samples, and three system samples. All three retained raw responses matched their stored hashes, and SQLite's integrity check passed. Twenty-two of the inverter samples had repeated source observations across these polls. This short run verifies the collector and duplicate tracking. A longer run is needed to characterize cadence.

Run the collector tests with `python -m unittest discover -s tests -v`. The automated suite was run on Windows. Linux and Raspberry Pi smoke tests and a live pre-authentication gateway test are pending. The pre-authentication HTTP path was exercised with a simulated gateway.

Phase B passed 28 automated tests on Windows. The live migration was verified against a backup of 388 poll rows, including the exact stored raw payloads and all associated normalized readings. The collector resumed writing to the same database after restart.

The historical and real-time screens were also exercised in Chromium using an isolated synthetic database. Checks covered Yesterday, recovered energy, roof groups, temperature, CSV, mobile layout, and a reported hardware fault. [Historical overview](screenshots/solar_history_overview.png) · [Panel comparison](screenshots/solar_history_panel_temperature.png) · [Real-time overview](screenshots/solar_realtime_overview.png) · [Live telemetry report](Telemetry_Analysis_Report.md)

A separate 30-day benchmark used 43,200 polls and 950,400 inverter rows across 22 panels. The synthetic database occupied 396 MB, including 2.2 KB of stored raw bytes per poll. On this Windows machine, the 1-day system query took 0.24 s and the 30-day query took 6.07 s. Two-panel queries took 0.12 s and 2.78 s respectively. The largest system response in these runs was about 600 KB.
