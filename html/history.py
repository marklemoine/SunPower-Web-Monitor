"""Bounded SQLite history and energy accounting on the device measurement clock."""

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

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
    return [dict(row) for row in db.execute(
        """SELECT id, kind, serial, display_index, model, device_type, subtype, first_seen_utc, last_seen_utc
           FROM devices WHERE gateway_id=? AND (? IS NULL OR kind=?) ORDER BY kind, display_index""",
        (gateway, kind, kind),
    )]


def production_meter(devices):
    candidates = [d for d in devices if d["kind"] == "meter" and d["device_type"] == "PVS5-METER-P"
                  and d["subtype"] in (None, "GROSS_PRODUCTION_SITE", "GROSS_PRODUCTION")]
    return candidates[0] if len(candidates) == 1 else None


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


def segments(rows, field, gap, *, counter=False, scale=1):
    previous = None
    last_source_seen = None
    for row in rows:
        flag = row_flag(row)
        if flag == "duplicate_source":
            continue
        value = row[field]
        if flag or value is None:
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


def meter_energy(db, gateway, meter, span, gap):
    if meter is None:
        return {"counter": energy_summary((), span), "integrated": energy_summary((), span)}
    extended = span.extended(gap)
    return {
        "counter": energy_summary(segments(observations(db, gateway, meter, extended), "lifetime_energy_kwh", gap,
                                           counter=True), span),
        "integrated": energy_summary(segments(observations(db, gateway, meter, extended), "power_kw", gap,
                                              scale=1000), span),
    }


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


def panel_energy(db, gateway, device, span, gap):
    extended = span.extended(gap)
    counter = energy_summary(segments(observations(db, gateway, device, extended), "lifetime_energy_kwh",
                                      gap, counter=True), span)
    power = energy_summary(segments(observations(db, gateway, device, extended), "ac_power_w", gap), span)
    return {"counter": counter, "integrated": power}
