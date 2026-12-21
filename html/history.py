"""Bounded SQLite history and energy accounting on the device measurement clock."""

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from itertools import groupby
from zoneinfo import ZoneInfo

from solar_window import daylight_intervals
from telemetry import utc_string


METRICS = {
    "ac_power_w": ("AC power", "W"),
    "ac_voltage_v": ("AC voltage", "V"),
    "ac_current_a": ("AC current", "A"),
    "dc_power_w": ("DC power", "W"),
    "dc_voltage_v": ("DC voltage", "V"),
    "dc_current_a": ("DC current", "A"),
    "heatsink_temp_c": ("Heat-sink temperature", "°C"),
    "lifetime_energy_kwh": ("Lifetime energy", "kWh"),
}
OBSOLETE_OBSERVATION = ("duplicate_source", "source_conflict", "duplicate_identity")
MAX_RANGE_DAYS = 93
MAX_PANELS = 8
MAX_EXPORT_ROWS = 250_000


def to_datetime(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc)


def iso(seconds):
    return utc_string(to_datetime(seconds))


def seconds(stamp):
    return datetime.fromisoformat(stamp.rstrip("Z") + "+00:00" if stamp.endswith("Z") else stamp).timestamp()


def site_zone(config):
    return ZoneInfo(config.timezone)


@dataclass(frozen=True)
class Range:
    start: float
    end: float
    zone: ZoneInfo

    @property
    def seconds(self):
        return self.end - self.start

    def extended(self, margin):
        return Range(self.start - margin, self.end + margin, self.zone)

    def info(self):
        return {"start": iso(self.start), "end": iso(self.end), "timezone": self.zone.key}


def _local_time(value, zone):
    result = datetime.fromisoformat(value.rstrip("Z") + "+00:00" if value.endswith("Z") else value)
    if result.tzinfo is None:
        local = result.replace(tzinfo=zone)
        # A custom wall-clock timestamp in a DST transition needs an explicit offset.
        if local.utcoffset() != local.replace(fold=1).utcoffset():
            raise ValueError("Use an explicit UTC offset for a custom time in a DST transition")
        result = local
    return result.timestamp()


def parse_range(params, zone, now=None):
    now = datetime.now(timezone.utc) if now is None else now
    day = params.get("day")
    if day:
        local_day = date.fromisoformat(day)
        start = datetime.combine(local_day, time.min, zone).timestamp()
        end = datetime.combine(local_day + timedelta(days=1), time.min, zone).timestamp()
    else:
        end = _local_time(params["end"], zone) if params.get("end") else now.timestamp()
        start = _local_time(params["start"], zone) if params.get("start") else end - 86400
    if not 0 < end - start <= (MAX_RANGE_DAYS + 1) * 86400:
        raise ValueError(f"Choose a positive range of at most {MAX_RANGE_DAYS} days")
    # Bound timestamp conversion and database inputs to practical telemetry dates.
    if to_datetime(start).year < 2000 or to_datetime(end).year > 2100:
        raise ValueError("Choose dates between 2000 and 2100")
    return Range(start, end, zone)


def gateway_id(db, config):
    row = db.execute(
        "SELECT id FROM gateways WHERE address=? ORDER BY last_seen_utc DESC, id DESC LIMIT 1",
        (config.gateway_url,),
    ).fetchone()
    return row["id"] if row else None


def inventory(db, gateway, kind=None):
    metadata = db.execute("SELECT 1 FROM sqlite_schema WHERE name='panel_metadata' AND type='table'").fetchone()
    details = ("m.name, m.roof_group, m.orientation, m.rated_watts, m.display_order"
               if metadata else "NULL AS name, NULL AS roof_group, NULL AS orientation, NULL AS rated_watts, NULL AS display_order")
    join = "LEFT JOIN panel_metadata m ON m.device_id=d.id" if metadata else ""
    return [dict(row) for row in db.execute(
        f"""SELECT d.id, d.kind, d.serial, d.display_index, d.model, d.device_type, d.subtype, d.first_seen_utc,
            d.last_seen_utc, {details} FROM devices d {join}
            WHERE d.gateway_id=? AND (? IS NULL OR d.kind=?)
            ORDER BY d.kind, COALESCE(display_order, d.display_index), d.display_index""",
        (gateway, kind, kind),
    )]


def is_production_meter(device):
    return (device["kind"] == "meter" and device["device_type"] == "PVS5-METER-P"
            and device["subtype"] in (None, "GROSS_PRODUCTION_SITE", "GROSS_PRODUCTION"))


def panel_label(device):
    return device["name"] or f"Panel {device['display_index']}"


def production_meter(devices):
    candidates = [d for d in devices if is_production_meter(d)]
    return candidates[0] if len(candidates) == 1 else None


def production_observations(db, gateway, span):
    rows = db.execute(
        """SELECT p.id AS collection_id, p.collected_at_utc, p.status, p.error_category, s.*
           FROM polls p LEFT JOIN meter_samples s ON s.poll_id=p.id
                AND s.device_id IN (SELECT id FROM devices WHERE gateway_id=? AND kind='meter'
                                    AND device_type='PVS5-METER-P')
                AND (s.subtype IS NULL OR s.subtype IN ('GROSS_PRODUCTION_SITE', 'GROSS_PRODUCTION'))
           WHERE p.gateway_id=? AND p.collected_at_utc>=? AND p.collected_at_utc<?
           ORDER BY p.collected_at_utc, p.id""", (gateway, gateway, iso(span.start), iso(span.end)),
    )
    for _, group in groupby(rows, key=lambda row: row["collection_id"]):
        first = next(group)
        if next(group, None) is None:
            yield first
        else:
            yield dict(first, status="ambiguous", device_id=None)


def observations(db, gateway, device, span):
    table = {"meter": "meter_samples", "inverter": "inverter_samples"}[device["kind"]]
    return db.execute(
        f"""SELECT p.id AS collection_id, p.collected_at_utc, p.status, p.error_category, s.*
            FROM polls p LEFT JOIN {table} s ON s.poll_id=p.id AND s.device_id=?
            WHERE p.gateway_id=? AND p.collected_at_utc>=? AND p.collected_at_utc<?
            ORDER BY p.collected_at_utc, p.id""",
        (device["id"], gateway, iso(span.start), iso(span.end)),
    )


def row_flag(row):
    if row["status"] == "ambiguous":
        return "ambiguous_meter"
    if row["status"] != "ok":
        return "collection_failure"
    if row["device_id"] is None:
        return "missing"
    flags = row["quality_flags"] or ""
    return next((flag for flag in OBSOLETE_OBSERVATION if f'"{flag}"' in flags), None)


def sample_time(row):
    return seconds(row["source_timestamp_utc"] or row["collected_at_utc"])


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    first: float
    last: float

    def value_at(self, stamp):
        return self.first + (self.last - self.first) * (stamp - self.start) / (self.end - self.start)

    def clip(self, start, end):
        return Segment(start, end, self.value_at(start), self.value_at(end))

    @property
    def energy(self):
        return (self.first + self.last) / 2 * (self.end - self.start) / 3_600_000


def segments(rows, field, gap, *, counter=False, scale=1, poll_gap=None):
    previous = None
    last_source_seen = None
    last_receipt = None
    last_device = None
    for row in rows:
        receipt = seconds(row["collected_at_utc"])
        if last_receipt is not None and receipt - last_receipt > (poll_gap if poll_gap is not None else gap):
            previous = None
        last_receipt = receipt
        if row["device_id"] is not None and row["device_id"] != last_device:
            previous = last_source_seen = None
            last_device = row["device_id"]
        flag = row_flag(row)
        if flag == "duplicate_source":
            continue
        value = row[field]
        if flag or value is None or (counter and value < 0):
            previous = None
            continue
        stamp = sample_time(row)
        if last_source_seen is not None and stamp <= last_source_seen:
            continue
        last_source_seen = stamp
        if previous is not None:
            earlier, prior, prior_trusted = previous
            duration = stamp - earlier
            if 0 < duration <= gap:
                if counter:
                    if value >= prior and prior_trusted and row["source_timestamp_utc"]:
                        watts = (value - prior) * 3_600_000 / duration
                        if math.isfinite(watts):
                            yield Segment(earlier, stamp, watts, watts)
                else:
                    yield Segment(earlier, stamp, prior * scale, value * scale)
        previous = (stamp, value, row["source_timestamp_utc"] is not None)


def full_array(streams):
    """Add independent panel power only on the intersection of their valid intervals."""
    streams = list(map(iter, streams))
    active = [next(stream, None) for stream in streams]
    while active and all(segment is not None for segment in active):
        start = max(segment.start for segment in active)
        end = min(segment.end for segment in active)
        if start < end:
            yield Segment(start, end, sum(segment.value_at(start) for segment in active),
                          sum(segment.value_at(end) for segment in active))
        for index, segment in enumerate(active):
            if segment.end == end:
                active[index] = next(streams[index], None)


def energy_summary(stream, span):
    daily = {}
    energy = coverage = 0.0
    for segment in stream:
        start, end = max(segment.start, span.start), min(segment.end, span.end)
        while start < end:
            day = to_datetime(start).astimezone(span.zone).date()
            next_day = datetime.combine(day + timedelta(days=1), time.min, span.zone).timestamp()
            stop = min(end, next_day)
            if stop <= start:
                break
            portion = segment.clip(start, stop).energy
            item = daily.setdefault(day.isoformat(), {"kwh": 0.0, "covered_seconds": 0.0})
            item["kwh"] += portion
            item["covered_seconds"] += stop - start
            energy += portion
            coverage += stop - start
            start = stop
    return {"kwh": energy if coverage else None, "covered_seconds": coverage, "daily": daily}


def gap_seconds(config):
    return config.energy_gap_seconds or config.poll_seconds * 2.5


def collection_gap_seconds(config):
    return config.collection_gap_seconds or config.poll_seconds * 2.5


def _counter_ledger(rows, span, gap, poll_gap, recovered, issues):
    previous = None
    previous_device = None
    last_receipt = None
    interrupted = False
    for row in rows:
        receipt = seconds(row["collected_at_utc"])
        in_range = span.start <= receipt < span.end
        if last_receipt is not None and receipt - last_receipt > poll_gap:
            interrupted = True
        last_receipt = receipt
        flag = row_flag(row)
        if flag in ("collection_failure", "missing"):
            interrupted = True
            continue
        device = row["device_id"]
        if device is not None and device != previous_device:
            if previous_device is not None and in_range:
                issues["replacements"] += 1
            previous_device = device
            previous = None
        value = row["lifetime_energy_kwh"]
        if flag == "duplicate_source" and value is not None and value >= 0:
            continue
        if flag or value is None or value < 0 or not row["source_timestamp_utc"]:
            if in_range:
                issues["invalid_readings"] += 1
            previous = None
            continue
        stamp = sample_time(row)
        if previous is not None:
            earlier, prior = previous
            delta = value - prior
            if stamp <= earlier or delta < 0:
                if in_range:
                    issues["counter_resets" if delta < 0 else "clock_regressions"] += 1
            elif interrupted or stamp - earlier > gap:
                # The endpoints identify total energy across the gap, with no hourly or daily allocation.
                if span.start <= earlier and stamp < span.end:
                    recovered.append({"start": iso(earlier), "end": iso(stamp), "kwh": delta,
                                      "reason": "collection_gap" if interrupted else "meter_source_gap",
                                      "crosses_site_day": to_datetime(earlier).astimezone(span.zone).date()
                                      != to_datetime(stamp).astimezone(span.zone).date()})
            else:
                watts = delta * 3_600_000 / (stamp - earlier)
                if math.isfinite(watts):
                    yield Segment(earlier, stamp, watts, watts)
        previous = (stamp, value)
        interrupted = False


def meter_energy(db, gateway, span, gap, poll_gap):
    extended = span.extended(gap)
    recovered = []
    issues = defaultdict(int, {"counter_resets": 0, "replacements": 0, "invalid_readings": 0, "clock_regressions": 0})
    counter = energy_summary(_counter_ledger(production_observations(db, gateway, extended), span, gap, poll_gap,
                                             recovered, issues), span)
    return {
        "counter": counter,
        "integrated": energy_summary(segments(production_observations(db, gateway, extended), "power_kw", gap,
                                              scale=1000, poll_gap=poll_gap), span),
        "recovered": {"kwh": sum(item["kwh"] for item in recovered) if recovered else None,
                      "interval_count": len(recovered), "intervals": recovered[:200]},
        "counter_quality": dict(issues),
    }


def collection_coverage(db, config, gateway, span):
    gap = collection_gap_seconds(config)
    before = db.execute(
        """SELECT collected_at_utc FROM polls WHERE gateway_id=? AND status='ok' AND collected_at_utc<?
           ORDER BY collected_at_utc DESC, id DESC LIMIT 1""", (gateway, iso(span.start)),
    ).fetchone()
    query_start = before["collected_at_utc"] if before else iso(span.start)
    rows = db.execute(
        """SELECT collected_at_utc, status FROM polls WHERE gateway_id=? AND collected_at_utc>=?
           AND collected_at_utc<? ORDER BY collected_at_utc, id""", (gateway, query_start, iso(span.end + gap)),
    )
    observed, gaps = [], []
    previous = None
    failures = 0
    for row in rows:
        stamp = seconds(row["collected_at_utc"])
        if row["status"] != "ok":
            failures += 1
            continue
        if previous is not None:
            left, right = max(previous, span.start), min(stamp, span.end)
            if right > left:
                if not failures and stamp - previous <= gap:
                    if observed and observed[-1][1] == left:
                        observed[-1] = observed[-1][0], right
                    else:
                        observed.append((left, right))
                else:
                    gaps.append({"start": iso(previous), "end": iso(stamp), "seconds": stamp - previous,
                                 "failed_polls": failures})
        previous, failures = stamp, 0
    effective_end = min(span.end, datetime.now(timezone.utc).timestamp())
    if previous is not None and effective_end - previous > gap and effective_end > span.start:
        gaps.append({"start": iso(previous), "end": iso(effective_end), "seconds": effective_end - previous,
                     "failed_polls": failures, "no_resumption_in_range": True})
    monitor_seconds = sum(end - start for start, end in observed)
    daylight = daylight_observed = None
    if config.latitude is not None and config.longitude is not None:
        intervals = list(daylight_intervals(span.start, span.end, config.latitude, config.longitude))
        daylight = sum(end - start for start, end in intervals)
        daylight_observed = sum(max(0, min(b, y) - max(a, x)) for a, b in observed for x, y in intervals)
    return {"requested_seconds": span.seconds, "observed_seconds": monitor_seconds, "daylight_seconds": daylight,
            "daylight_observed_seconds": daylight_observed,
            "gap_threshold_seconds": gap, "gap_count": len(gaps), "gaps": gaps[:200]}


class Buckets:
    def __init__(self, span, resolution):
        self.span = span
        self.resolution = resolution
        self.items = {}

    def add(self, stamp, value=None, flag=None):
        if not self.span.start <= stamp < self.span.end:
            return
        number = int((stamp - self.span.start) // self.resolution)
        item = self.items.setdefault(number, [0, 0.0, None, None, defaultdict(int), None, None])
        if flag:
            item[4][flag] += 1
        if value is not None:
            item[0] += 1
            item[1] += value
            item[2] = value if item[2] is None else min(item[2], value)
            item[3] = value if item[3] is None else max(item[3], value)
            item[5] = stamp if item[5] is None else min(item[5], stamp)
            item[6] = stamp if item[6] is None else max(item[6], stamp)

    def result(self):
        return [{"t": iso(self.span.start + number * self.resolution), "n": item[0],
                 "avg": item[1] / item[0] if item[0] else None, "min": item[2], "max": item[3],
                 "flags": dict(item[4]), "first": iso(item[5]) if item[5] is not None else None,
                 "last": iso(item[6]) if item[6] is not None else None}
                for number, item in sorted(self.items.items())]


def resolution_seconds(span, requested, poll_interval):
    minimum = max(1, math.ceil(span.seconds / 1200))
    if requested in (None, "auto"):
        return max(minimum, poll_interval)
    value = int(requested)
    if not 1 <= value <= 86400:
        raise ValueError("resolution must be auto or a positive number of seconds up to 86400")
    return max(minimum, value)


def panel_energy(db, gateway, device, span, gap, poll_gap=None):
    extended = span.extended(gap)
    counter = energy_summary(segments(observations(db, gateway, device, extended), "lifetime_energy_kwh",
                                      gap, counter=True, poll_gap=poll_gap), span)
    power = energy_summary(segments(observations(db, gateway, device, extended), "ac_power_w", gap, poll_gap=poll_gap), span)
    return {"counter": counter, "integrated": power}
