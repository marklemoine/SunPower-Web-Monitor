"""SQLite schema and transactions for raw and normalized telemetry."""

import gzip
import hashlib
import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import timedelta

from telemetry import device_kind, normalize_sample, text, utc_string


_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE gateways (
    id INTEGER PRIMARY KEY,
    address TEXT NOT NULL,
    serial TEXT UNIQUE,
    model TEXT,
    firmware TEXT,
    first_seen_utc TEXT,
    last_seen_utc TEXT
);
CREATE INDEX gateways_address ON gateways(address, id);

CREATE TABLE devices (
    id INTEGER PRIMARY KEY,
    gateway_id INTEGER NOT NULL REFERENCES gateways(id),
    kind TEXT NOT NULL CHECK (kind IN ('inverter', 'meter')),
    serial TEXT NOT NULL,
    device_type TEXT,
    model TEXT,
    module_serial TEXT,
    subtype TEXT,
    display_index INTEGER NOT NULL,
    first_seen_utc TEXT NOT NULL,
    last_seen_utc TEXT NOT NULL,
    UNIQUE (gateway_id, kind, serial),
    UNIQUE (gateway_id, kind, display_index)
);

CREATE TABLE polls (
    id INTEGER PRIMARY KEY,
    gateway_id INTEGER NOT NULL REFERENCES gateways(id),
    collected_at_utc TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    elapsed_ms INTEGER NOT NULL,
    device_count INTEGER,
    unresolved_device_count INTEGER,
    response_hash TEXT,
    raw_payload_gzip BLOB,
    error_category TEXT,
    http_status INTEGER
);
CREATE INDEX polls_gateway_time ON polls(gateway_id, collected_at_utc);
CREATE INDEX polls_raw_time ON polls(collected_at_utc) WHERE raw_payload_gzip IS NOT NULL;

CREATE TABLE inverter_samples (
    poll_id INTEGER NOT NULL REFERENCES polls(id),
    device_id INTEGER NOT NULL REFERENCES devices(id),
    received_at_utc TEXT NOT NULL,
    source_timestamp_raw TEXT,
    source_timestamp_utc TEXT,
    current_time_raw TEXT,
    ac_power_w REAL,
    ac_voltage_v REAL,
    ac_current_a REAL,
    dc_power_w REAL,
    dc_voltage_v REAL,
    dc_current_a REAL,
    heatsink_temp_c REAL,
    lifetime_energy_kwh REAL,
    frequency_hz REAL,
    device_state TEXT,
    state_description TEXT,
    observation_hash TEXT NOT NULL,
    quality_flags TEXT NOT NULL,
    PRIMARY KEY (poll_id, device_id)
);
CREATE INDEX inverter_received ON inverter_samples(device_id, received_at_utc);
CREATE INDEX inverter_source ON inverter_samples(device_id, source_timestamp_utc)
    WHERE source_timestamp_utc IS NOT NULL;

CREATE TABLE meter_samples (
    poll_id INTEGER NOT NULL REFERENCES polls(id),
    device_id INTEGER NOT NULL REFERENCES devices(id),
    received_at_utc TEXT NOT NULL,
    source_timestamp_raw TEXT,
    source_timestamp_utc TEXT,
    current_time_raw TEXT,
    power_kw REAL,
    lifetime_energy_kwh REAL,
    positive_energy_kwh REAL,
    negative_energy_kwh REAL,
    power_factor REAL,
    voltage_v REAL,
    l1_voltage_v REAL,
    l2_voltage_v REAL,
    current_a REAL,
    l1_current_a REAL,
    l2_current_a REAL,
    frequency_hz REAL,
    subtype TEXT,
    device_state TEXT,
    state_description TEXT,
    observation_hash TEXT NOT NULL,
    quality_flags TEXT NOT NULL,
    PRIMARY KEY (poll_id, device_id)
);
CREATE INDEX meter_received ON meter_samples(device_id, received_at_utc);
CREATE INDEX meter_source ON meter_samples(device_id, source_timestamp_utc)
    WHERE source_timestamp_utc IS NOT NULL;

CREATE TABLE system_samples (
    poll_id INTEGER PRIMARY KEY REFERENCES polls(id),
    gateway_id INTEGER NOT NULL REFERENCES gateways(id),
    collected_at_utc TEXT NOT NULL,
    inverter_sum_w REAL,
    valid_reporting_count INTEGER NOT NULL,
    expected_device_count INTEGER,
    production_meter_w REAL,
    quality_flags TEXT NOT NULL
);
CREATE INDEX system_gateway_time ON system_samples(gateway_id, collected_at_utc);

CREATE TABLE collector_events (
    id INTEGER PRIMARY KEY,
    poll_id INTEGER NOT NULL REFERENCES polls(id),
    gateway_id INTEGER NOT NULL REFERENCES gateways(id),
    occurred_at_utc TEXT NOT NULL,
    event_type TEXT NOT NULL
);
CREATE TABLE app_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
PRAGMA user_version = 1;
COMMIT;
"""

_SAMPLE_TABLES = {"inverter": "inverter_samples", "meter": "meter_samples"}
_NON_OBSERVATION_FIELDS = {"source_timestamp_raw", "source_timestamp_utc", "current_time_raw"}
_STORAGE_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE storage_daily (
    site_day TEXT PRIMARY KEY,
    recorded_at_utc TEXT NOT NULL,
    allocated_bytes INTEGER NOT NULL,
    used_bytes INTEGER NOT NULL,
    wal_bytes INTEGER NOT NULL
);
PRAGMA user_version = 2;
COMMIT;
"""
_PANEL_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE panel_metadata (
    device_id INTEGER PRIMARY KEY REFERENCES devices(id),
    name TEXT,
    roof_group TEXT,
    orientation TEXT,
    rated_watts INTEGER CHECK (rated_watts > 0),
    display_order INTEGER CHECK (display_order > 0)
);
PRAGMA user_version = 3;
COMMIT;
"""


def connect(path, read_only=False):
    target = path.resolve().as_uri() + "?mode=ro" if read_only else path
    connection = sqlite3.connect(target, uri=read_only, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(config):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    with closing(connect(config.database)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, 2, 3):
            raise ValueError("unsupported telemetry database version")
        if version == 0 and connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table'").fetchone():
            raise ValueError("refusing to initialize a nonempty unversioned database")
        connection.execute("PRAGMA journal_mode = WAL")
        if version == 0:
            connection.executescript(_SCHEMA)
        if version < 2:
            connection.executescript(_STORAGE_SCHEMA)
        if version < 3:
            connection.executescript(_PANEL_SCHEMA)
        with connection:
            connection.execute(
                "INSERT INTO app_metadata VALUES ('timezone', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (config.timezone,),
            )


def _gateway_id(connection, address, received, gateway=None):
    serial = text(gateway.get("SERIAL")) if gateway is not None else None
    active = connection.execute(
        "SELECT id, serial FROM gateways WHERE address=? ORDER BY last_seen_utc DESC, id DESC LIMIT 1",
        (address,),
    ).fetchone()
    match = connection.execute("SELECT id FROM gateways WHERE serial=?", (serial,)).fetchone() if serial else None
    if match is None and active is not None and (not serial or active["serial"] is None):
        match = active
    if match is None:
        gateway_id = connection.execute(
            "INSERT INTO gateways(address, serial) VALUES (?, ?)", (address, serial)
        ).lastrowid
    else:
        gateway_id = match["id"]
    if gateway is not None:
        connection.execute(
            """UPDATE gateways SET address=?, serial=COALESCE(?, serial), model=COALESCE(?, model),
               firmware=COALESCE(?, firmware), first_seen_utc=COALESCE(first_seen_utc, ?), last_seen_utc=?
               WHERE id=?""",
            (address, serial, text(gateway.get("MODEL")), text(gateway.get("SWVER")), received, received, gateway_id),
        )
    return gateway_id


def _save_device(connection, gateway_id, kind, serial, device, received):
    fields = (
        text(device.get("TYPE")) or text(device.get("DEVICE_TYPE")),
        text(device.get("MODEL")),
        text(device.get("module_serial")) or text(device.get("MOD_SN")),
        text(device.get("subtype")) or text(device.get("SUBTYPE")),
    )
    row = connection.execute(
        "SELECT id FROM devices WHERE gateway_id=? AND kind=? AND serial=?", (gateway_id, kind, serial)
    ).fetchone()
    if row is not None:
        connection.execute(
            """UPDATE devices SET device_type=COALESCE(?, device_type), model=COALESCE(?, model),
               module_serial=COALESCE(?, module_serial), subtype=COALESCE(?, subtype), last_seen_utc=? WHERE id=?""",
            (*fields, received, row["id"]),
        )
        return row["id"]
    return connection.execute(
        """INSERT INTO devices(gateway_id, kind, serial, device_type, model, module_serial, subtype, display_index,
                               first_seen_utc, last_seen_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?,
                   (SELECT COALESCE(MAX(display_index), 0)+1 FROM devices WHERE gateway_id=? AND kind=?),
                   ?, ?)""",
        (gateway_id, kind, serial, *fields, gateway_id, kind, received, received),
    ).lastrowid


def _save_sample(connection, kind, poll_id, device_id, received, sample, flags):
    table = _SAMPLE_TABLES[kind]
    signature = json.dumps({key: value for key, value in sample.items() if key not in _NON_OBSERVATION_FIELDS})
    observation_hash = hashlib.sha256(signature.encode()).hexdigest()
    if sample["source_timestamp_utc"] is not None and "duplicate_identity" not in flags:
        previous = connection.execute(
            f"""SELECT observation_hash FROM {table} WHERE device_id=? AND source_timestamp_utc=?
                AND NOT instr(quality_flags, '"duplicate_identity"') ORDER BY poll_id LIMIT 1""",
            (device_id, sample["source_timestamp_utc"]),
        ).fetchone()
        if previous is not None:
            flag = "duplicate_source" if previous["observation_hash"] == observation_hash else "source_conflict"
            flags[flag] = True
    values = dict(
        poll_id=poll_id, device_id=device_id, received_at_utc=received,
        **sample, observation_hash=observation_hash, quality_flags=json.dumps(flags),
    )
    connection.execute(
        f"INSERT INTO {table}({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})", tuple(values.values())
    )


def record_success(connection, config, received_at, elapsed_ms, raw, devices):
    received = utc_string(received_at)
    gateway_devices = [device for device in devices if device_kind(device) == "gateway"]
    gateway = gateway_devices[0] if len(gateway_devices) == 1 else None
    samples = {}
    counts = Counter()
    unresolved = 0
    for device in devices:
        kind = device_kind(device)
        if kind not in _SAMPLE_TABLES:
            continue
        serial = text(device.get("SERIAL"))
        if serial is None:
            unresolved += 1
            continue
        key = (kind, serial)
        samples.setdefault(key, device)
        counts[key] += 1

    with connection:
        gateway_id = _gateway_id(connection, config.gateway_url, received, gateway)
        poll_id = connection.execute(
            """INSERT INTO polls(gateway_id, collected_at_utc, status, elapsed_ms, device_count,
                                 unresolved_device_count, response_hash, raw_payload_gzip)
               VALUES (?, ?, 'ok', ?, ?, ?, ?, ?)""",
            (gateway_id, received, elapsed_ms, len(devices), unresolved, hashlib.sha256(raw).hexdigest(),
             gzip.compress(raw, compresslevel=3)),
        ).lastrowid
        power = []
        production = []
        for (kind, serial), device in sorted(samples.items()):
            device_id = _save_device(connection, gateway_id, kind, serial, device, received)
            sample, flags = normalize_sample(kind, device, config.comma_timestamps_are_utc)
            if counts[kind, serial] > 1:
                flags["duplicate_identity"] = True
            elif kind == "inverter" and sample["ac_power_w"] is not None:
                power.append(sample["ac_power_w"])
            elif kind == "meter" and device.get("TYPE") == "PVS5-METER-P":
                production.append(sample["power_kw"])
            _save_sample(connection, kind, poll_id, device_id, received, sample, flags)

        flags = {}
        if config.expected_inverters is None:
            flags["coverage_unknown"] = True
        elif len(power) != config.expected_inverters:
            flags["coverage_mismatch"] = True
        if unresolved or any(count > 1 for count in counts.values()):
            flags["unresolved_identity"] = True
        if len(gateway_devices) != 1:
            flags["gateway_identity_uncertain"] = True
        production_kw = production[0] if len(production) == 1 else None
        production_w = production_kw * 1000 if production_kw is not None else None
        inverter_sum_w = sum(power) if power else None
        if production_w is not None and not math.isfinite(production_w):
            production_w = None
            flags["invalid_production_meter_w"] = True
        if inverter_sum_w is not None and not math.isfinite(inverter_sum_w):
            inverter_sum_w = None
            flags["invalid_inverter_sum_w"] = True
        connection.execute(
            """INSERT INTO system_samples(poll_id, gateway_id, collected_at_utc, inverter_sum_w, valid_reporting_count,
                                          expected_device_count, production_meter_w, quality_flags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (poll_id, gateway_id, received, inverter_sum_w, len(power), config.expected_inverters,
             production_w, json.dumps(flags)),
        )
    return len(devices), len(power)


def record_failure(connection, config, received_at, elapsed_ms, error):
    received = utc_string(received_at)
    with connection:
        gateway_id = _gateway_id(connection, config.gateway_url, received)
        poll_id = connection.execute(
            """INSERT INTO polls(gateway_id, collected_at_utc, status, elapsed_ms, error_category, http_status)
               VALUES (?, ?, 'error', ?, ?, ?)""",
            (gateway_id, received, elapsed_ms, error.category, error.status),
        ).lastrowid
        connection.execute(
            "INSERT INTO collector_events(poll_id, gateway_id, occurred_at_utc, event_type) VALUES (?, ?, ?, ?)",
            (poll_id, gateway_id, received, error.category),
        )


def expire_raw_payloads(connection, now, retention_days):
    if retention_days is not None:
        with connection:
            connection.execute(
                "UPDATE polls SET raw_payload_gzip=NULL WHERE raw_payload_gzip IS NOT NULL AND collected_at_utc<?",
                (utc_string(now - timedelta(days=retention_days)),),
            )


def record_storage_snapshot(connection, config, now, site_day):
    pages = connection.execute("PRAGMA page_count").fetchone()[0]
    page_size = connection.execute("PRAGMA page_size").fetchone()[0]
    unused = connection.execute("PRAGMA freelist_count").fetchone()[0]
    wal = config.database.with_name(config.database.name + "-wal")
    try:
        wal_bytes = wal.stat().st_size
    except FileNotFoundError:
        wal_bytes = 0
    with connection:
        connection.execute(
            "INSERT INTO storage_daily VALUES (?, ?, ?, ?, ?) ON CONFLICT(site_day) DO NOTHING",
            (site_day, utc_string(now), pages * page_size, (pages - unused) * page_size, wal_bytes),
        )


def read_status(connection, config):
    gateway = connection.execute(
        "SELECT id FROM gateways WHERE address=? ORDER BY last_seen_utc DESC, id DESC LIMIT 1",
        (config.gateway_url,),
    ).fetchone()
    if gateway is None:
        return {"last_poll": None, "last_success": None}
    previous = connection.execute(
        """SELECT p.collected_at_utc, p.status, p.elapsed_ms, p.error_category, p.http_status,
                  s.valid_reporting_count, p.device_count, p.unresolved_device_count
           FROM polls p LEFT JOIN system_samples s ON p.id=s.poll_id
           WHERE p.gateway_id=? ORDER BY p.collected_at_utc DESC, p.id DESC LIMIT 1""",
        (gateway["id"],),
    ).fetchone()
    latest_success = connection.execute(
        """SELECT p.collected_at_utc, p.device_count, s.valid_reporting_count, p.unresolved_device_count
           FROM system_samples s JOIN polls p ON p.id=s.poll_id
           WHERE s.gateway_id=? ORDER BY s.collected_at_utc DESC LIMIT 1""",
        (gateway["id"],),
    ).fetchone()
    return {"last_poll": dict(previous) if previous else None,
            "last_success": dict(latest_success) if latest_success else None}
