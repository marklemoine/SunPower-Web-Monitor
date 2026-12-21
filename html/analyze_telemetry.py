"""Produce a privacy-safe cadence, production and storage report from SQLite."""

import argparse
import json
import math
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import StatisticsError, correlation, mean, median

import history as h
from history_config import load_config
from history_storage import connect


def describe(values):
    values = sorted(values)
    if not values:
        return None
    rank = .95 * (len(values) - 1)
    left, right = math.floor(rank), math.ceil(rank)
    return {"n": len(values), "min": values[0], "median": median(values),
            "p95": values[left] + (values[right] - values[left]) * (rank - left),
            "max": values[-1], "mean": mean(values)}


def event_runs(events, gap):
    durations = []
    start = last = None
    for stamp, active in events:
        if start is not None and (not active or stamp - last > gap):
            durations.append(last - start)
            start = last = None
        if active:
            start = stamp if start is None else start
            last = stamp
    if start is not None:
        durations.append(last - start)
    return durations


def _correlation(left, right):
    if len(left) < 10:
        return None
    try:
        return correlation(left, right)
    except StatisticsError:
        return None


def _profile_groups(profiles):
    """Suggest similar panels while requiring every pair in a proposed group to agree."""
    pairs = []
    scores = {}
    for i, (a, left) in enumerate(profiles):
        for b, right in profiles[i + 1:]:
            common = sorted(left.keys() & right.keys())
            days = {key[0] for key in common}
            if len(common) < 12:
                continue
            score = _correlation([median(left[key]) for key in common], [median(right[key]) for key in common])
            if score is None:
                continue
            scores[frozenset((a, b))] = score
            if score >= .90:
                pairs.append({"panels": [a, b], "profile_correlation": score, "shared_days": len(days),
                              "shared_bins": len(common)})
    groups = [{index} for index, _ in profiles]
    for pair in sorted(pairs, key=lambda item: -item["profile_correlation"]):
        a, b = pair["panels"]
        left = next(group for group in groups if a in group)
        right = next(group for group in groups if b in group)
        if left is not right and all(scores.get(frozenset((x, y)), 0) >= .90 for x in left for y in right):
            left.update(right)
            groups.remove(right)
    return {"provisional_groups": [sorted(group) for group in groups if len(group) > 1],
            "correlation_distribution": describe(scores.values()), "similar_pairs": pairs}


def _storage(db, polls, span, panel_count, interval):
    tables = [row[0] for row in db.execute(
        """SELECT name FROM sqlite_schema WHERE type='table' AND name IN
           ('gateways','devices','polls','inverter_samples','meter_samples','system_samples','collector_events',
            'app_metadata','storage_daily','panel_metadata') ORDER BY name"""
    )]
    counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables}
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    used = (db.execute("PRAGMA page_count").fetchone()[0] - db.execute("PRAGMA freelist_count").fetchone()[0]) * page_size
    days = defaultdict(lambda: {"polls": 0, "raw_payload_bytes": 0, "inverter_rows": 0, "meter_rows": 0})
    for poll in polls:
        day = h.to_datetime(h.seconds(poll["collected_at_utc"])).astimezone(span.zone).date().isoformat()
        days[day]["polls"] += 1
        days[day]["raw_payload_bytes"] += poll["raw_bytes"] or 0
        days[day]["inverter_rows"] += poll["inverter_rows"]
        days[day]["meter_rows"] += poll["meter_rows"]
    snapshots = []
    if "storage_daily" in tables:
        snapshots = [dict(row) for row in db.execute("SELECT * FROM storage_daily ORDER BY site_day")
                     if h.seconds(row["recorded_at_utc"]) <= span.end]
    for prior, row in zip([None, *snapshots], snapshots):
        if row["site_day"] in days:
            item = days[row["site_day"]]
            item["used_db_bytes"] = row["used_bytes"]
            item["wal_bytes_at_snapshot"] = row["wal_bytes"]
            item["used_db_change_bytes"] = row["used_bytes"] - prior["used_bytes"] if prior else None
    projection = None
    if len(snapshots) >= 2:
        first, last = snapshots[0], snapshots[-1]
        elapsed_days = (h.seconds(last["recorded_at_utc"]) - h.seconds(first["recorded_at_utc"])) / 86400
        if elapsed_days >= 1 and last["used_bytes"] >= first["used_bytes"]:
            projection = int((last["used_bytes"] - first["used_bytes"]) / elapsed_days * 365)
    retained_sizes = [poll["raw_bytes"] for poll in polls if poll["raw_bytes"] is not None]
    raw_projection = int(mean(retained_sizes) * 365 * 86400 / interval) if retained_sizes else None
    annual_polls = 365 * 86400 / interval
    per_poll_projection = int(used / counts["polls"] * annual_polls) if counts.get("polls", 0) >= 100 else None
    return {"row_counts": counts, "used_bytes": used, "daily": dict(sorted(days.items())),
            "observed_annual_bytes_at_current_retention": projection,
            "annual_compressed_raw_bytes_at_poll_interval": raw_projection,
            "annual_total_bytes_by_observed_poll_size": per_poll_projection,
            "annual_inverter_rows_at_poll_interval": int(panel_count * 365 * 86400 / interval),
            "capture_seconds": h.seconds(polls[-1]["collected_at_utc"]) - h.seconds(polls[0]["collected_at_utc"])
            if len(polls) >= 2 else 0}


def _scan_device(db, config, gateway, device, span, meter_power, peers, advances, anomalies, ratio, discrepancy):
    gap, poll_gap = h.gap_seconds(config), h.collection_gap_seconds(config)
    fields = defaultdict(list)
    flags = Counter()
    times = set()
    solar_zeros, lows, temperatures, residuals = [], [], [], []
    profile = defaultdict(list)
    daily = defaultdict(lambda: defaultdict(list))
    repeated = verified = 0
    last_receipt = None
    previous_solar = None
    for row in h.observations(db, gateway, device, span):
        receipt = h.seconds(row["collected_at_utc"])
        flag = h.row_flag(row)
        if last_receipt is not None and receipt - last_receipt > poll_gap:
            previous_solar = None
        last_receipt = receipt
        peer = peers.get((row["collection_id"], device["roof_group"]))
        meter_w = meter_power.get(row["collection_id"])
        solar = meter_w > discrepancy if meter_w is not None else peer is not None and peer > 30
        if not solar:
            previous_solar = None
        if row["source_timestamp_utc"] is not None and flag != "duplicate_identity":
            verified += 1
            repeated += flag == "duplicate_source"
            age = receipt - h.sample_time(row)
            fields["measurement_age_seconds"].append(age)
            if solar and age >= 0 and flag in (None, "duplicate_source"):
                fields["solar_measurement_age_seconds"].append(age)
        if flag:
            flags[flag] += 1
            if flag != "duplicate_source":
                solar_zeros.append((receipt, False))
                lows.append((receipt, False))
                previous_solar = None
            continue
        source = row["source_timestamp_utc"]
        stamp = h.sample_time(row)
        if source is not None:
            times.add(stamp)
        if device["kind"] == "meter":
            if row["power_kw"] is not None:
                fields["signed_power_kw"].append(row["power_kw"])
            continue
        if source is not None:
            advances[row["collection_id"]][source] += 1
        for field in ("ac_power_w", "dc_voltage_v", "dc_current_a", "heatsink_temp_c"):
            if row[field] is not None:
                fields[field].append(row[field])
        watts = row["ac_power_w"]
        if solar and source and watts is not None:
            if previous_solar and stamp > previous_solar[0]:
                fields["solar_distinct_interval_seconds"].append(stamp - previous_solar[0])
                fields["solar_absolute_step_w"].append(abs(watts - previous_solar[1]))
            previous_solar = stamp, watts
        zero = watts == 0 and solar
        low = watts is not None and peer is not None and peer > 30 and watts < ratio * peer
        solar_zeros.append((stamp, zero))
        lows.append((stamp, low))
        if zero or low:
            anomalies[row["collection_id"]].add(device["display_index"])
        if watts is not None and peer is not None and peer > 30 and row["heatsink_temp_c"] is not None:
            temperatures.append(row["heatsink_temp_c"])
            residuals.append(watts / peer - 1)
        if watts is not None:
            local = h.to_datetime(stamp).astimezone(span.zone)
            day = local.date().isoformat()
            daily[day]["watts"].append(watts)
            if row["heatsink_temp_c"] is not None:
                daily[day]["temperature_c"].append(row["heatsink_temp_c"])
            if solar:
                profile[day, local.hour * 4 + local.minute // 15].append(watts)
    ordered = sorted(times)
    result = {
        "kind": device["kind"], "label": device["display_index"], "subtype": device["subtype"],
        "interval_seconds": describe([b - a for a, b in zip(ordered, ordered[1:])]),
        "repeat_percent": 100 * repeated / verified if verified else None, "repeated": repeated,
        "verified_source_observations": verified, "quality_counts": dict(flags),
        **{key: describe(values) for key, values in fields.items()},
    }
    if device["kind"] == "inverter":
        zero_runs = event_runs(solar_zeros, gap)
        low_runs = event_runs(lows, gap)
        result.update(
            energy=h.panel_energy(db, gateway, device, span, gap, poll_gap), zero_while_generating_runs=len(zero_runs),
            zero_while_generating_observations=sum(active for _, active in solar_zeros),
            zero_run_seconds=describe(zero_runs), low_peer_runs=len(low_runs),
            sustained_low_peer_runs=sum(duration >= 3 * config.poll_seconds for duration in low_runs),
            low_run_seconds=describe(low_runs), temperature_peer_relative_output_correlation=_correlation(temperatures, residuals),
            daily_profile={day: {key: describe(values) for key, values in metrics.items()} for day, metrics in daily.items()},
        )
    return result, profile


def _ct_phases(polls, meter_power, ct_rows, zone, gap, solar_w):
    clock = [(h.seconds(p["collected_at_utc"]), meter_power[p["id"]]) for p in polls if p["id"] in meter_power]
    times = [stamp for stamp, _ in clock]
    sunsets = []
    for index, ((older, prior), (stamp, power)) in enumerate(zip(clock, clock[1:]), start=1):
        if stamp - older > gap or not prior > solar_w >= power or not 14 <= h.to_datetime(stamp).astimezone(zone).hour < 22:
            continue
        limit = bisect_left(times, stamp + 1800, lo=index)
        if (limit < len(clock) and clock[limit][0] - stamp <= 1800 + gap
                and all(times[i] - times[i - 1] <= gap and clock[i][1] <= solar_w for i in range(index + 1, limit + 1))):
            sunsets.append(stamp)
    report = []
    for meter, rows in ct_rows:
        phases = defaultdict(list)
        for row in rows:
            value = row["power_kw"]
            if value is None:
                continue
            stamp = h.seconds(row["collected_at_utc"])
            hour = h.to_datetime(stamp).astimezone(zone).hour
            paired = meter_power.get(row["collection_id"])
            if any(abs(stamp - sunset) <= 1800 for sunset in sunsets):
                phase = "sunset_transition"
            elif paired is not None and paired > solar_w:
                phase = "solar_production"
            elif paired is not None and paired <= solar_w and (hour >= 22 or hour < 5):
                phase = "overnight"
            else:
                phase = "unclassified"
            phases[phase].append(value)
        report.append({"subtype": meter["subtype"], "phases": {
            phase: {"signed_kw": describe(values), "negative": sum(v < 0 for v in values),
                    "positive": sum(v > 0 for v in values), "zero": sum(v == 0 for v in values)}
            for phase, values in sorted(phases.items())}})
    return report


def analyze(db, config, span, *, discrepancy_w=200, low_peer_ratio=.65):
    gateway = h.gateway_id(db, config)
    devices = h.inventory(db, gateway)
    panels = [device for device in devices if device["kind"] == "inverter"]
    gap = h.gap_seconds(config)
    poll_gap = h.collection_gap_seconds(config)
    coverage = h.collection_coverage(db, config, gateway, span)
    polls = list(db.execute(
        """SELECT p.id, p.collected_at_utc, p.status, p.error_category, length(p.raw_payload_gzip) AS raw_bytes,
                  (SELECT count(*) FROM inverter_samples WHERE poll_id=p.id) AS inverter_rows,
                  (SELECT count(*) FROM meter_samples WHERE poll_id=p.id) AS meter_rows,
                  s.inverter_sum_w, s.valid_reporting_count, s.expected_device_count
           FROM polls p LEFT JOIN system_samples s ON s.poll_id=p.id
           WHERE p.gateway_id=? AND p.collected_at_utc>=? AND p.collected_at_utc<?
           ORDER BY p.collected_at_utc, p.id""", (gateway, h.iso(span.start), h.iso(span.end)),
    ))
    meter_power = {row["collection_id"]: row["power_kw"] * 1000
                   for row in h.production_observations(db, gateway, span) if not h.row_flag(row) and row["power_kw"] is not None}
    ct_rows = []
    for meter in (device for device in devices if device["kind"] == "meter"):
        readings = [row for row in h.observations(db, gateway, meter, span) if not h.row_flag(row)]
        if meter["device_type"] == "PVS5-METER-C":
            ct_rows.append((meter, readings))
    peer_samples = defaultdict(list)
    for device in panels:
        for row in h.observations(db, gateway, device, span):
            if h.row_flag(row) in (None, "duplicate_source") and row["ac_power_w"] is not None:
                peer_samples[row["collection_id"], device["roof_group"]].append(row["ac_power_w"])
    peers = {key: median(values) for key, values in peer_samples.items() if len(values) >= (2 if key[1] else 3)}
    del peer_samples
    advances = defaultdict(Counter)
    anomalies = defaultdict(set)
    reports, profiles = [], []
    for device in devices:
        result, profile = _scan_device(db, config, gateway, device, span, meter_power, peers, advances, anomalies,
                                       low_peer_ratio, discrepancy_w)
        reports.append(result)
        if device["kind"] == "inverter":
            profiles.append((device["display_index"], profile))
    differences, discrepancies = [], []
    for poll in polls:
        stamp = h.seconds(poll["collected_at_utc"])
        meter_w = meter_power.get(poll["id"])
        full = poll["expected_device_count"] is not None and poll["valid_reporting_count"] == poll["expected_device_count"]
        if meter_w is None or not full or poll["inverter_sum_w"] is None or not advances.get(poll["id"]):
            discrepancies.append((stamp, False))
            continue
        difference = meter_w - poll["inverter_sum_w"]
        differences.append(difference)
        discrepancies.append((stamp, abs(difference) > discrepancy_w))
    verified = sum(row["verified_source_observations"] for row in reports)
    repeated = sum(row["repeated"] for row in reports)
    storage = _storage(db, polls, span, len(panels), config.poll_seconds)
    report = {
        "range": span.info(), "storage": storage, "collection_coverage": coverage, "analysis_limits": {
            "discrepancy_w": discrepancy_w, "peer_low_ratio": low_peer_ratio, "maximum_gap_seconds": gap,
            "poll_interval_seconds": config.poll_seconds,
        },
        "reporting": {
            "polls": len(polls), "failed_polls": dict(Counter(p["error_category"] for p in polls if p["status"] != "ok")),
            "source_observations": verified, "duplicate_observations": repeated,
            "duplicate_percent": 100 * repeated / verified if verified else None,
            "polls_with_inverter_updates": len(advances), "polls_with_mixed_source_times": sum(len(c) > 1 for c in advances.values()),
            "updated_inverters_per_poll": describe([sum(c.values()) for c in advances.values()]),
            "largest_same_timestamp_cohort": describe([max(c.values()) for c in advances.values()]),
            "missing_device_observations": sum(row["quality_counts"].get("missing", 0) for row in reports),
        },
        "production": {
            "paired_polls": len(differences), "meter_minus_array_w": describe(differences),
            "discrepant_polls": sum(active for _, active in discrepancies),
            "discrepancy_run_seconds": describe(event_runs(discrepancies, gap)),
            "energy": h.meter_energy(db, gateway, span, gap, poll_gap),
            "isolated_anomaly_polls": sum(len(group) == 1 for group in anomalies.values()),
            "multiple_panel_anomaly_polls": sum(len(group) > 1 for group in anomalies.values()),
        },
        "devices": reports, "panel_profiles": _profile_groups(profiles),
        "consumption_ct": _ct_phases(polls, meter_power, ct_rows, span.zone, gap, discrepancy_w),
    }
    report["calibration"] = _calibration(report)
    return report


def _fmt(value):
    return "—" if value is None else f"{value:,.2f}" if isinstance(value, (float, int)) else str(value)


def _stats(data, keys=("min", "median", "p95", "max")):
    return "—" if not data else " / ".join(_fmt(data[key]) for key in keys)


def markdown(report):
    span, collection, production, storage = (report[key] for key in ("range", "reporting", "production", "storage"))
    coverage = report["collection_coverage"]
    rows = [
        "# SunPower telemetry analysis", "",
        f"Range {span['start']} to {span['end']} UTC in the {span['timezone']} site timezone.", "",
        "## Collection and device cadence", "",
        f"- {collection['polls']} polls over {_fmt(storage['capture_seconds'] / 3600)} elapsed hours. "
        f"Coverage between successful polls was {_fmt(coverage['observed_seconds'] / 3600)} hours "
        f"({coverage['gap_count']} collection gaps). "
        f"Failure counts were {collection['failed_polls'] or 'zero'}. "
        f"The report found {collection['missing_device_observations']} missing device observations.",
        f"- {collection['duplicate_observations']} repeated observations out of {collection['source_observations']} "
        f"with interpreted source timestamps ({_fmt(collection['duplicate_percent'])}%).",
        f"- {collection['polls_with_mixed_source_times']} of {collection['polls_with_inverter_updates']} polls "
        "with distinct inverter updates included multiple source times. Updated panel counts (min / median / p95 / max) "
        f"{_stats(collection['updated_inverters_per_poll'])}. Largest same-time cohort "
        f"{_stats(collection['largest_same_timestamp_cohort'])}.", "",
        ("- Daylight monitoring coverage was " +
         (_fmt(100 * coverage["daylight_observed_seconds"] / coverage["daylight_seconds"]) + "%."
          if coverage["daylight_seconds"] else "unavailable. Coordinates are optional; producing periods can still be analyzed.")),
        "", "| Device | Distinct intervals s (min / median / p95 / max) | Age at receipt s (min / median / p95 / max) | Producing age p95 s | Repeat % | Missing |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for device in report["devices"]:
        label = f"Panel {device['label']}" if device["kind"] == "inverter" else (device["subtype"] or f"Meter {device['label']}")
        rows.append(f"| {label} | {_stats(device['interval_seconds'])} | {_stats(device.get('measurement_age_seconds'))} | "
                    f"{_stats(device.get('solar_measurement_age_seconds'), ('p95',))} | "
                    f"{_fmt(device['repeat_percent'])} | {device['quality_counts'].get('missing', 0)} |")
    counter, power = (production["energy"][key] for key in ("counter", "integrated"))
    recovery = production["energy"]["recovered"]
    rows.extend([
        "", "## Production", "",
        f"- {production['paired_polls']} comparable polls, with {production['discrepant_polls']} above "
        f"the {report['analysis_limits']['discrepancy_w']} W absolute difference used for this report. "
        f"Meter minus array W (min / median / p95 / max) {_stats(production['meter_minus_array_w'])}.",
        f"- Discrepancy run durations in seconds (min / median / p95 / max) {_stats(production['discrepancy_run_seconds'])}. "
        "A single occurrence has no observed duration.",
        f"- Meter counter deltas {_fmt(counter['kwh'])} kWh over {_fmt(counter['covered_seconds'])} s. "
        f"Integrated meter power {_fmt(power['kwh'])} kWh over {_fmt(power['covered_seconds'])} s. "
        "The two methods may cover different intervals.",
        f"- Recovered meter energy {_fmt(recovery['kwh'])} kWh over {recovery['interval_count']} bounded gaps. "
        "These deltas are kept outside the daily totals.",
        f"- Suspected low or zero output appeared on one inverter in {production['isolated_anomaly_polls']} polls "
        f"and on multiple panels in {production['multiple_panel_anomaly_polls']} polls. "
        "Peer comparisons are exploratory because orientation and shading are unknown.",
        "", "## Panel performance", "",
        "| Panel | AC W min / max / mean | DC V range | DC A range | Heat sink °C range | Solar zero observations / runs | Zero duration s (min / median / p95 / max) | Short / sustained low | Temperature correlation |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    if coverage["gaps"] or recovery["intervals"]:
        traces = [("Collection gap", item, None) for item in coverage["gaps"]]
        traces += [(item["reason"].replace("_", " "), item, item["kwh"]) for item in recovery["intervals"]]
        index = rows.index("## Panel performance")
        gap_rows = ["| Interval | From UTC | To UTC | Recovered kWh |", "|---|---|---|---:|"]
        gap_rows.extend(f"| {label} | {item['start']} | {item['end']} | {_fmt(value)} |" for label, item, value in traces)
        rows[index:index] = [*gap_rows, ""]
    panels = [device for device in report["devices"] if device["kind"] == "inverter"]
    for device in panels:
        stat = lambda key, fields: _stats(device.get(key), fields)
        sustained = device["sustained_low_peer_runs"]
        rows.append(f"| {device['label']} | {stat('ac_power_w', ('min', 'max', 'mean'))} | "
                    f"{stat('dc_voltage_v', ('min', 'max'))} | {stat('dc_current_a', ('min', 'max'))} | "
                    f"{stat('heatsink_temp_c', ('min', 'max'))} | "
                    f"{device['zero_while_generating_observations']} / {device['zero_while_generating_runs']} | "
                    f"{_stats(device['zero_run_seconds'])} | {device['low_peer_runs'] - sustained} / {sustained} | "
                    f"{_fmt(device['temperature_peer_relative_output_correlation'])} |")
    rows.extend(["", "| Panel | Site day | Counter kWh | Integrated AC kWh | Power coverage s | Mean W | Median heat sink °C |",
                 "|---|---|---:|---:|---:|---:|---:|"])
    for device in panels:
        counter, integrated = (device["energy"][key]["daily"] for key in ("counter", "integrated"))
        for day in sorted(counter.keys() | integrated.keys() | device["daily_profile"].keys()):
            profile = device["daily_profile"].get(day, {})
            rows.append(f"| {device['label']} | {day} | {_fmt(counter.get(day, {}).get('kwh'))} | "
                        f"{_fmt(integrated.get(day, {}).get('kwh'))} | {_fmt(integrated.get(day, {}).get('covered_seconds'))} | "
                        f"{_stats(profile.get('watts'), ('mean',))} | {_stats(profile.get('temperature_c'), ('median',))} |")
    groups = report["panel_profiles"]["provisional_groups"]
    rows.extend(["", (f"Provisional similar-profile groups were {groups}. " if groups else "No groups met the current profile criteria. ") +
                 "These comparisons use overlapping producing quarter-hours and cannot identify roof assignment on their own. "
                 "Confirm with additional clear and variable days and the physical roof layout.", "",
                 "## Signed consumption CT", "",
                 "| Subtype | Phase | Signed kW (min / median / p95 / max) | Negative / zero / positive |",
                 "|---|---|---:|---:|"])
    for meter in report["consumption_ct"]:
        for phase, row in meter["phases"].items():
            rows.append(f"| {meter['subtype']} | {phase.replace('_', ' ')} | {_stats(row['signed_kw'])} | "
                        f"{row['negative']} / {row['zero']} / {row['positive']} |")
    rows.extend([
        "", "The subtype and signed values support investigating a bidirectional measurement. Confirm the relationship "
        "to household load or grid flow against independent import/export or known-load observations.", "",
        "## SQLite storage", "",
        f"- SQLite used {storage['used_bytes']:,} bytes. Table row counts were " +
        ", ".join(f"{name} {count:,}" for name, count in storage["row_counts"].items()) + ".",
        (f"- Estimated annual SQLite growth is {_fmt(storage['observed_annual_bytes_at_current_retention'])} bytes. "
         if storage["observed_annual_bytes_at_current_retention"] is not None else "- Measured annual SQLite growth is pending. ") +
        f"At the configured poll interval, {storage['annual_inverter_rows_at_poll_interval']:,} inverter rows/year before meter, poll, "
        f"and raw data. The observed payload sizes project "
        f"{_fmt(storage['annual_compressed_raw_bytes_at_poll_interval'])} compressed raw bytes/year before SQLite overhead, "
        "assuming continuous polling and indefinite retention. Measured database growth needs two daily snapshots at least a day apart.",
        f"- Based on the current SQLite bytes per recorded poll, the continuous collection scenario is approximately "
        f"{_fmt(storage['annual_total_bytes_by_observed_poll_size'])} total bytes/year. Intermittent use reduces that rate in "
        "proportion to captured polls. Initial schema overhead and short-run page allocation make this preliminary.",
        "", "| Site day | Polls | Compressed raw bytes | Inverter rows | Meter rows | Used database bytes | Change bytes |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for day, item in storage["daily"].items():
        rows.append(f"| {day} | {item['polls']} | {item['raw_payload_bytes']} | {item['inverter_rows']} | "
                    f"{item['meter_rows']} | {_fmt(item.get('used_db_bytes'))} | {_fmt(item.get('used_db_change_bytes'))} |")
    rows.extend([
        "", "## Real-time calibration", "",
        "Producing intervals and age use periods with solar generation evidence. Collection gaps and stale after-sunset "
        "cache ages are excluded from the calibration sample. Non-contiguous monitoring is supported.", "",
    ])
    calibration = report["calibration"]
    if calibration["inverters"]:
        rows.extend([
            f"Replay a {calibration['samples']}-observation average with a {calibration['window_seconds']} s source window "
            f"and a {calibration['freshness_seconds']} s source age limit. The median inverter p95 distinct interval was "
            f"{_fmt(calibration['p95_cadence_seconds'])} s and the highest inverter p95 age while producing was "
            f"{_fmt(calibration['p95_age_seconds'])} s across {calibration['inverters']} inverters.",
            f"Use {calibration['step_review_w']} W as a review threshold for step changes during replay, based on observed "
            "producing steps. Keep automatic rejection disabled pending validation against real shading and shutdowns. "
            "A power step alone cannot identify a telemetry error.", "",
        ])
    else:
        rows.extend(["Collect at least 20 distinct producing intervals per inverter across most panels before "
                     "setting numeric defaults. The intervals can come from separate sessions.", ""])
    rows.extend(["Verify the candidates during dawn and dusk, uneven shade, rapid clouds, and sustained device faults. "
                 "The signed CT flow direction still needs an independent comparison.", ""])
    return "\n".join(rows)


def _calibration(report):
    panels = [d for d in report["devices"] if d["kind"] == "inverter"]
    measured = [d for d in panels if d.get("solar_distinct_interval_seconds", {}).get("n", 0) >= 20
                and d.get("solar_measurement_age_seconds") and d.get("solar_absolute_step_w")]
    if not measured or len(measured) < .8 * len(panels):
        return {"inverters": 0}
    cadence = median(d["solar_distinct_interval_seconds"]["p95"] for d in measured)
    age = max(d["solar_measurement_age_seconds"]["p95"] for d in measured)
    interval = report["analysis_limits"]["poll_interval_seconds"]
    step = max(d["solar_absolute_step_w"]["p95"] for d in measured)
    return {"inverters": len(measured), "samples": 3, "window_seconds": math.ceil(2 * cadence + interval),
            "freshness_seconds": math.ceil(age + interval), "p95_age_seconds": age, "p95_cadence_seconds": cadence,
            "step_review_w": max(5, math.ceil(step / 5) * 5), "realtime_outlier_w": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--day")
    parser.add_argument("--discrepancy-w", type=float, default=200)
    parser.add_argument("--low-peer-ratio", type=float, default=.65)
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not math.isfinite(args.discrepancy_w) or args.discrepancy_w <= 0 or not 0 < args.low_peer_ratio < 1:
        parser.error("use a positive discrepancy limit and a low peer ratio between zero and one")
    config = load_config(args.config, require_credentials=False)
    span = h.parse_range(vars(args), h.site_zone(config))
    if span.seconds > 32 * 86400:
        parser.error("analyze up to 31 days per report")
    with closing(connect(config.database, read_only=True)) as db:
        db.execute("BEGIN")
        report = analyze(db, config, span, discrepancy_w=args.discrepancy_w, low_peer_ratio=args.low_peer_ratio)
    output = markdown(report) if args.format == "markdown" else json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as target:
            target.write(output)
    else:
        print(output)


if __name__ == "__main__":
    main()
