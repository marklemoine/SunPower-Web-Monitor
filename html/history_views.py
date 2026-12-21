"""Read-only Flask routes for history, realtime and bounded CSV export."""

import csv
import gzip
import io
import json
import re
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfoNotFoundError

from flask import Blueprint, Response, jsonify, request, send_from_directory, stream_with_context

import history as h
from history_storage import connect, read_status


def _visible_devices(db, gateway, span, margin):
    return [d for d in h.inventory(db, gateway, "inverter")
            if h.seconds(d["first_seen_utc"]) < span.end + margin
            and h.seconds(d["last_seen_utc"]) >= span.start - margin]


def _system_rows(db, gateway, span):
    return db.execute(
        """SELECT p.id, p.collected_at_utc, p.status, p.error_category,
                  s.inverter_sum_w, s.valid_reporting_count, s.expected_device_count, s.quality_flags,
                  (SELECT COUNT(*) FROM inverter_samples i WHERE i.poll_id=p.id AND i.ac_power_w IS NOT NULL
                   AND NOT instr(i.quality_flags, '"duplicate_source"')
                   AND NOT instr(i.quality_flags, '"duplicate_identity"')
                   AND NOT instr(i.quality_flags, '"source_conflict"')) AS changed_count
           FROM polls p LEFT JOIN system_samples s ON p.id=s.poll_id
           WHERE p.gateway_id=? AND p.collected_at_utc>=? AND p.collected_at_utc<?
           ORDER BY p.collected_at_utc, p.id""",
        (gateway, h.iso(span.start), h.iso(span.end)),
    )


def _system_history(db, config, gateway, span, resolution):
    gap = h.gap_seconds(config)
    poll_gap = h.collection_gap_seconds(config)
    inverter = h.Buckets(span, resolution)
    partial = h.Buckets(span, resolution)
    production = h.Buckets(span, resolution)
    comparison = h.Buckets(span, resolution)
    counts = {"successful_polls": 0, "failed_polls": 0, "partial_polls": 0, "complete_polls": 0}
    meter_points = {
        row["collection_id"]: row["power_kw"] for row in h.production_observations(db, gateway, span)
        if not h.row_flag(row) and row["power_kw"] is not None
    }
    for row in _system_rows(db, gateway, span):
        stamp = h.seconds(row["collected_at_utc"])
        if row["status"] != "ok":
            counts["failed_polls"] += 1
            inverter.add(stamp, flag="collection_failure")
            production.add(stamp, flag="collection_failure")
            continue
        counts["successful_polls"] += 1
        full = row["expected_device_count"] is not None and row["expected_device_count"] == row["valid_reporting_count"]
        counts["complete_polls" if full else "partial_polls"] += 1
        if row["changed_count"]:
            bucket = inverter if full else partial
            bucket.add(stamp, row["inverter_sum_w"], None if full else "partial_coverage")
        elif row["inverter_sum_w"] is None:
            inverter.add(stamp, flag="missing")
        meter_kw = meter_points.get(row["id"])
        if meter_kw is not None:
            meter_w = meter_kw * 1000
            production.add(stamp, meter_w)
            if full and row["changed_count"] and row["inverter_sum_w"] is not None:
                comparison.add(stamp, meter_w - row["inverter_sum_w"])
    devices = _visible_devices(db, gateway, span, gap)
    array_stream = ()
    if config.expected_inverters and len(devices) == config.expected_inverters:
        extended = span.extended(gap)
        array_stream = h.full_array(
            h.segments(h.observations(db, gateway, device, extended), "ac_power_w", gap, poll_gap=poll_gap)
            for device in devices
        )
    array_energy = h.energy_summary(array_stream, span)
    meter_energy = h.meter_energy(db, gateway, span, gap, poll_gap)
    lifetime = _latest_lifetime(db, gateway)
    meter_series = production.result()
    inverter_series = inverter.result()
    return {
        **span.info(), "resolution_seconds": resolution, "energy_gap_seconds": gap, "counts": counts,
        "collection_coverage": h.collection_coverage(db, config, gateway, span), "lifetime_meter": lifetime,
        "peak": {"meter_w": max((p["max"] for p in meter_series if p["n"]), default=None),
                 "inverter_w": max((p["max"] for p in inverter_series if p["n"]), default=None)},
        "series": {"inverters": inverter_series, "partial": partial.result(), "meter": meter_series,
                   "difference": comparison.result()},
        "energy": {"array": array_energy, **meter_energy},
    }


def _latest_lifetime(db, gateway):
    rows = db.execute(
        """SELECT s.lifetime_energy_kwh, s.source_timestamp_utc, s.received_at_utc, s.poll_id
           FROM polls p JOIN meter_samples s ON p.id=s.poll_id JOIN devices d ON d.id=s.device_id
           WHERE p.gateway_id=? AND p.status='ok' AND d.device_type='PVS5-METER-P'
             AND (s.subtype IS NULL OR s.subtype IN ('GROSS_PRODUCTION_SITE', 'GROSS_PRODUCTION'))
           ORDER BY p.collected_at_utc DESC, p.id DESC LIMIT 2""", (gateway,),
    ).fetchall()
    if not rows or rows[0]["lifetime_energy_kwh"] is None or rows[0]["lifetime_energy_kwh"] < 0:
        return None
    if len(rows) == 2 and rows[0]["poll_id"] == rows[1]["poll_id"]:
        return None
    return {"kwh": rows[0]["lifetime_energy_kwh"], "at": rows[0]["source_timestamp_utc"] or rows[0]["received_at_utc"]}


def _panel_history(db, config, gateway, span, resolution, devices, metric):
    series = []
    summaries = []
    gap = h.gap_seconds(config)
    for device in devices:
        readings = h.Buckets(span, resolution)
        watts = h.Buckets(span, resolution)
        for row in h.observations(db, gateway, device, span.extended(gap)):
            flag = h.row_flag(row)
            stamp = h.seconds(row["collected_at_utc"]) if flag else h.sample_time(row)
            if flag:
                readings.add(stamp, flag=flag)
            else:
                quality = "source_time_uncertain" if row["source_timestamp_utc"] is None else None
                readings.add(stamp, row[metric], quality if row[metric] is not None else "missing")
                if row["ac_power_w"] is not None:
                    watts.add(stamp, row["ac_power_w"])
        production = [point for point in watts.result() if point["n"]]
        n = sum(point["n"] for point in production)
        summary = {
            "id": device["id"], "display_index": device["display_index"], "observations": n,
            "label": h.panel_label(device), "roof_group": device["roof_group"], "rated_watts": device["rated_watts"],
            "mean_w": sum(point["avg"] * point["n"] for point in production) / n if n else None,
            "peak_w": max((point["max"] for point in production), default=None),
            "energy": h.panel_energy(db, gateway, device, span, gap, h.collection_gap_seconds(config)),
        }
        summaries.append(summary)
        series.append({"id": device["id"], "label": h.panel_label(device), "points": readings.result()})
    return {**span.info(), "series": series, "panels": summaries, "metric": metric,
            "unit": h.METRICS[metric][1], "resolution_seconds": resolution, "energy_gap_seconds": gap}


def _selection(db, gateway, ids):
    if not ids:
        return []
    keys = list(dict.fromkeys(int(item) for item in ids.split(",")))
    if len(keys) > h.MAX_PANELS or any(key < 1 for key in keys):
        raise ValueError(f"Choose up to {h.MAX_PANELS} valid panel IDs")
    available = {item["id"]: item for item in h.inventory(db, gateway, "inverter")}
    if any(key not in available for key in keys):
        raise ValueError("One or more panel IDs are unavailable")
    return [available[key] for key in keys]


def _age(stamp, now):
    return round(now - h.seconds(stamp), 1) if stamp else None


def _eligible(row, status, now, config):
    if row is None or status is None:
        return False, "unavailable"
    if row["poll_id"] != status["id"] or status["status"] != "ok":
        return False, "missing from latest successful collection" if status["status"] == "ok" else "collection failed"
    if now - h.seconds(status["collected_at_utc"]) > config.poll_seconds + 3 * config.timeout_seconds:
        return False, "collector overdue"
    if _fault(row):
        return False, "reported device fault"
    quality = json.loads(row["quality_flags"])
    if quality.get("source_conflict") or quality.get("duplicate_identity"):
        return False, "conflicting observation"
    age = _age(row["source_timestamp_utc"], now)
    if age is None or age < 0:
        return False, "source time unverified"
    if config.realtime_freshness_seconds is not None:
        return (True, "within configured age limit") if age <= config.realtime_freshness_seconds else (False, "stale")
    if quality.get("duplicate_source"):
        return False, "repeated source observation"
    return True, "new observation in latest poll"


def _process_power(samples, threshold):
    accepted = []
    pending = None
    rejected = 0
    for value in samples:
        if threshold is not None and len(accepted) >= 3 and abs(value - median(accepted)) > threshold:
            center = median(accepted)
            if pending is not None and (value - center) * (pending - center) > 0 and abs(value - pending) <= threshold:
                accepted = [pending, value]
                pending = None
                rejected -= 1
            else:
                pending = value
                rejected += 1
        else:
            accepted.append(value)
            pending = None
    return (mean(accepted) if accepted else None), len(accepted), rejected


def _rolling_values(rows, poll_gap, source_start):
    accepted = []
    previous = None
    for sample in rows:
        receipt = h.seconds(sample["collected_at_utc"])
        if previous is not None and receipt - previous > poll_gap:
            accepted.clear()
        previous = receipt
        flag = h.row_flag(sample)
        if flag == "duplicate_source":
            continue
        if flag or sample["ac_power_w"] is None or _fault(sample):
            accepted.clear()
        elif sample["source_timestamp_utc"] and h.sample_time(sample) >= source_start:
            accepted.append(sample["ac_power_w"])
    return accepted


def _fault(row):
    return re.search(r"\b(?:fault|error|offline)\b", " ".join(filter(None, (row["device_state"], row["state_description"]))),
                     flags=re.IGNORECASE)


def _realtime(db, config, gateway):
    now = datetime.now(timezone.utc).timestamp()
    status = db.execute(
        "SELECT id, status, collected_at_utc FROM polls WHERE gateway_id=? ORDER BY collected_at_utc DESC, id DESC LIMIT 1",
        (gateway,),
    ).fetchone()
    devices = h.inventory(db, gateway)
    gateway_meta = db.execute("SELECT model, firmware FROM gateways WHERE id=?", (gateway,)).fetchone()
    gateway_info = dict(gateway_meta) if gateway_meta else {}
    exact = {}
    raw_row = db.execute(
        """SELECT raw_payload_gzip FROM polls WHERE gateway_id=? AND status='ok'
           ORDER BY collected_at_utc DESC, id DESC LIMIT 1""", (gateway,),
    ).fetchone()
    if raw_row and raw_row["raw_payload_gzip"]:
        try:
            payload = json.loads(gzip.decompress(raw_row["raw_payload_gzip"]))
            records = payload.get("devices", []) if isinstance(payload, dict) else payload
            for record in records:
                if record.get("DEVICE_TYPE") in ("PVS", "Gateway"):
                    keys = ("HWVER", "STATE", "STATEDESCR", "dl_mem_used", "panid")
                    gateway_info.update({key: record.get(key) for key in keys if isinstance(record.get(key), (str, int))})
                if isinstance(record.get("p_3phsum_kw"), (str, int, float)):
                    exact[record.get("SERIAL")] = str(record["p_3phsum_kw"])
        except (ValueError, OSError, EOFError, TypeError, AttributeError):
            pass
    panels = []
    meters = []
    for device in devices:
        table = "inverter_samples" if device["kind"] == "inverter" else "meter_samples"
        row = db.execute(f"SELECT * FROM {table} WHERE device_id=? ORDER BY received_at_utc DESC LIMIT 1",
                         (device["id"],)).fetchone()
        raw = dict(row) if row else {}
        flags = json.loads(raw.pop("quality_flags", "{}"))
        raw.pop("observation_hash", None)
        eligible, state = _eligible(row, status, now, config)
        item = {"device": device, "raw": raw, "flags": flags, "measurement_age_seconds": _age(
            raw.get("source_timestamp_utc"), now), "freshness": state, "eligible": eligible,
                "latest_payload_ac_kw": exact.get(device["serial"]) if status and row and row["poll_id"] == status["id"] else None}
        if device["kind"] == "meter":
            meters.append(item)
            continue
        processed = raw.get("ac_power_w")
        processed_count = int(processed is not None)
        rejected = 0
        if eligible and processed is not None and config.realtime_samples > 1:
            # Follow the latest contiguous run and preserve failures or missing readings as boundaries.
            window = config.realtime_window_seconds or config.realtime_samples * config.poll_seconds
            span = h.Range(now - window, now + 1, h.site_zone(config))
            accepted = _rolling_values(h.observations(db, gateway, device, span), h.collection_gap_seconds(config), span.start)
            if accepted:
                processed, processed_count, rejected = _process_power(
                    accepted[-config.realtime_samples:], config.realtime_outlier_w)
        item.update(processed_w=processed, accepted_observations=processed_count, rejected_candidates=rejected)
        panels.append(item)
    candidates = [item for item in meters if h.is_production_meter(item["device"]) and item["raw"]]
    newest = max((item["raw"]["poll_id"] for item in candidates), default=None)
    active = [item for item in candidates if item["raw"]["poll_id"] == newest]
    meter = active[0] if len(active) == 1 else None
    now_health = None if status is None else round(now - h.seconds(status["collected_at_utc"]), 1)
    valid = [item["processed_w"] for item in panels if item["eligible"] and item["processed_w"] is not None]
    array = sum(valid) if valid else None
    # The raw snapshot remains inspectable when names and powers are present but
    # the gateway has repeated their source timestamps.
    snapshot = [item["raw"]["ac_power_w"] for item in panels
                if status and item["raw"].get("poll_id") == status["id"] and item["raw"].get("ac_power_w") is not None
                and not item["flags"].get("duplicate_identity") and not item["flags"].get("source_conflict")]
    meter_kw = meter["raw"].get("power_kw") if meter else None
    meter_w = meter_kw * 1000 if meter_kw is not None else None
    selected = meter_w if meter is not None and meter["eligible"] and meter_w is not None and meter_w >= 0 else None
    source = "production_meter" if selected is not None else None
    if selected is None and array is not None and len(valid) == config.expected_inverters:
        selected, source = array, "inverter_sum_fallback"
    return {
        "status": dict(read_status(db, config), timezone=config.timezone), "last_poll": dict(status) if status else None,
        "panels": panels,
        "collector_health": "waiting" if status is None else "overdue" if now_health > config.poll_seconds + 3 * config.timeout_seconds
        else "collecting" if status["status"] == "ok" else "latest poll failed",
        "production": {"watts": selected, "source": source, "meter_w": meter_w, "inverter_w": array,
                       "meter_device_id": meter["device"]["id"] if meter else None,
                       "valid_inverters": len(valid), "expected_inverters": config.expected_inverters,
                       "snapshot_inverter_w": sum(snapshot) if snapshot else None,
                       "snapshot_reporting_inverters": len(snapshot),
                       "difference_w": meter_w - array if meter_w is not None and array is not None
                       and len(valid) == config.expected_inverters and meter["eligible"] else None},
        "meters": meters, "freshness_seconds": config.realtime_freshness_seconds,
        "gateway": gateway_info,
        "smoothing": {"samples": config.realtime_samples, "window_seconds": config.realtime_window_seconds,
                      "outlier_w": config.realtime_outlier_w},
    }


def _csv_rows(db, config, gateway, span, devices):
    yield ["utc_timestamp", "local_timestamp", "timezone", "device_id", "series", "metric", "value", "unit",
           "quality", "interval_end_utc"]
    if devices:
        for device in devices:
            for row in h.observations(db, gateway, device, span):
                flag = h.row_flag(row)
                if flag in ("duplicate_source", "source_conflict", "duplicate_identity"):
                    continue
                stamp = h.seconds(row["collected_at_utc"]) if flag else h.sample_time(row)
                if span.start <= stamp < span.end:
                    prefix = [h.iso(stamp), h.to_datetime(stamp).astimezone(span.zone).isoformat(), span.zone.key,
                              device["id"], f"Panel {device['display_index']}"]
                    if flag:
                        yield [*prefix, "", "", "", flag, ""]
                    else:
                        for field, (_, unit) in h.METRICS.items():
                            yield [*prefix, field, row[field], unit, row["quality_flags"], ""]
        return
    meter_by_poll = {
        row["collection_id"]: row["power_kw"] for row in h.production_observations(db, gateway, span)
        if not h.row_flag(row) and row["power_kw"] is not None
    }
    for row in _system_rows(db, gateway, span):
        stamp = row["collected_at_utc"]
        prefix = [stamp, h.to_datetime(h.seconds(stamp)).astimezone(span.zone).isoformat(), span.zone.key, ""]
        if row["changed_count"] or row["status"] != "ok" or row["inverter_sum_w"] is None:
            yield [*prefix, "inverter_sum", "ac_power_w", row["inverter_sum_w"], "W",
                   row["quality_flags"] or row["error_category"] or "", ""]
        if row["id"] in meter_by_poll:
            yield [*prefix, "production_meter", "power_kw", meter_by_poll[row["id"]], "kW", "", ""]
    coverage = h.collection_coverage(db, config, gateway, span)
    records = h.meter_energy(db, gateway, span, h.gap_seconds(config), h.collection_gap_seconds(config))
    for gap in coverage["gaps"]:
        stamp = gap["start"]
        yield [stamp, h.to_datetime(h.seconds(stamp)).astimezone(span.zone).isoformat(), span.zone.key, "",
               "collector", "gap_seconds", gap["seconds"], "s", "missing", gap["end"]]
    for item in records["recovered"]["intervals"]:
        stamp = item["start"]
        yield [stamp, h.to_datetime(h.seconds(stamp)).astimezone(span.zone).isoformat(), span.zone.key, "",
               "production_meter", "recovered_counter_delta", item["kwh"], "kWh", item["reason"], item["end"]]


def register_views(app, config):
    root = Path(__file__).resolve().parent
    routes = Blueprint("telemetry_views", __name__)

    @routes.get("/solar_historical.html")
    def historical_page():
        return send_from_directory(root, "solar_historical.html")

    @routes.get("/solar_realtime.html")
    def realtime_page():
        return send_from_directory(root, "solar_realtime.html")

    @routes.get("/telemetry/<path:name>")
    def telemetry_asset(name):
        if name not in {"shared.js", "history.js", "realtime.js", "dashboard.css"}:
            return "", 404
        return send_from_directory(root / "telemetry_assets", name)

    def run_query(query, ranged=False):
        try:
            with closing(connect(config.database, read_only=True)) as db:
                db.execute("BEGIN")
                gateway = h.gateway_id(db, config)
                if not ranged:
                    return jsonify(query(db, gateway))
                span = h.parse_range(request.args, h.site_zone(config))
                resolution = h.resolution_seconds(span, request.args.get("resolution"), config.poll_seconds)
                return jsonify(query(db, gateway, span, resolution))
        except (ValueError, OverflowError, ZoneInfoNotFoundError) as error:
            return jsonify(error=str(error) if isinstance(error, ValueError) else "Invalid date or site timezone"), 400

    @routes.get("/api/v1/devices")
    def devices():
        return run_query(lambda db, gateway: {"devices": h.inventory(db, gateway), "timezone": config.timezone,
                                              "poll_interval_seconds": config.poll_seconds})

    @routes.get("/api/v1/realtime")
    def realtime():
        return run_query(lambda db, gateway: _realtime(db, config, gateway))

    @routes.get("/api/v1/history/system")
    def history_system():
        return run_query(lambda db, gateway, span, step: _system_history(db, config, gateway, span, step), ranged=True)

    @routes.get("/api/v1/history/inverters")
    def history_inverters():
        def query(db, gateway, span, step):
            metric = request.args.get("metric", "ac_power_w")
            if metric not in h.METRICS:
                raise ValueError("Unknown inverter metric")
            return _panel_history(db, config, gateway, span, step,
                                  _selection(db, gateway, request.args.get("ids")), metric)
        return run_query(query, ranged=True)

    @routes.get("/api/v1/history/export")
    def export():
        def query(db, gateway, span, step):
            selected = _selection(db, gateway, request.args.get("ids"))
            polls = db.execute("SELECT COUNT(*) FROM polls WHERE gateway_id=? AND collected_at_utc>=? "
                               "AND collected_at_utc<?", (gateway, h.iso(span.start), h.iso(span.end))).fetchone()[0]
            if polls * (len(selected) * len(h.METRICS) if selected else 2) > h.MAX_EXPORT_ROWS:
                raise ValueError("CSV export is limited to 250,000 rows. Select a shorter range or fewer panels.")

            @stream_with_context
            def data():
                with closing(connect(config.database, read_only=True)) as reader:
                    output = io.StringIO()
                    writer = csv.writer(output)
                    for row in _csv_rows(reader, config, gateway, span, selected):
                        writer.writerow(row)
                        if output.tell() >= 32768:
                            yield output.getvalue()
                            output.seek(0)
                            output.truncate(0)
                    yield output.getvalue()

            return Response(data(), mimetype="text/csv", headers={
                "Content-Disposition": 'attachment; filename="sunpower-history.csv"',
                "Cache-Control": "no-store",
            })

        # The CSV response is already a Flask response and is streamed from its own read connection.
        try:
            span = h.parse_range(request.args, h.site_zone(config))
            with closing(connect(config.database, read_only=True)) as db:
                return query(db, h.gateway_id(db, config), span, None)
        except (ValueError, OverflowError, ZoneInfoNotFoundError) as error:
            return jsonify(error=str(error)), 400

    app.register_blueprint(routes)
