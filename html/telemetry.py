"""Normalize device-list records without inferring freshness or meter semantics."""

import math
import re
from datetime import datetime, timezone


INVERTER_FIELDS = {
    "ac_power_w": ("p_3phsum_kw", 1000),
    "ac_voltage_v": ("vln_3phavg_v", 1),
    "ac_current_a": ("i_3phsum_a", 1),
    "dc_power_w": ("p_mppt1_kw", 1000),
    "dc_voltage_v": ("v_mppt1_v", 1),
    "dc_current_a": ("i_mppt1_a", 1),
    "heatsink_temp_c": ("t_htsnk_degc", 1),
    "lifetime_energy_kwh": ("ltea_3phsum_kwh", 1),
    "frequency_hz": ("freq_hz", 1),
}
METER_FIELDS = {
    "power_kw": ("p_3phsum_kw", 1),
    "lifetime_energy_kwh": ("net_ltea_3phsum_kwh", 1),
    "positive_energy_kwh": ("pos_ltea_3phsum_kwh", 1),
    "negative_energy_kwh": ("neg_ltea_3phsum_kwh", 1),
    "power_factor": ("tot_pf_rto", 1),
    "voltage_v": ("v12_v", 1),
    "l1_voltage_v": ("v1n_v", 1),
    "l2_voltage_v": ("v2n_v", 1),
    "current_a": ("i_a", 1),
    "l1_current_a": ("i1_a", 1),
    "l2_current_a": ("i2_a", 1),
    "frequency_hz": ("freq_hz", 1),
}
_COMMA_TIME = re.compile(r"[0-9]{4}(?:,[0-9]{1,2}){5}")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def text(value):
    if isinstance(value, str):
        return value.strip() or None
    return None


def utc_string(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def source_time(raw, comma_timestamps_are_utc):
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    try:
        if _COMMA_TIME.fullmatch(raw):
            if not comma_timestamps_are_utc:
                return None
            reading = datetime(*map(int, raw.split(",")), tzinfo=timezone.utc)
        else:
            reading = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
        return utc_string(reading) if reading.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def device_kind(device):
    if device.get("DEVICE_TYPE") in ("PVS", "Gateway"):
        return "gateway"
    if device.get("TYPE") == "SOLARBRIDGE" or device.get("DEVICE_TYPE") == "Inverter":
        return "inverter"
    if device.get("TYPE") in ("PVS5-METER-P", "PVS5-METER-C") or device.get("DEVICE_TYPE") == "Power Meter":
        return "meter"
    return None


def _number(value, factor):
    if isinstance(value, str):
        value = value.strip()
        if not _DECIMAL.fullmatch(value):
            return None
    elif type(value) not in (float, int):
        return None
    try:
        number = float(value) * factor
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def normalize_sample(kind, device, comma_timestamps_are_utc):
    fields = INVERTER_FIELDS if kind == "inverter" else METER_FIELDS
    raw_source_time = device.get("DATATIME")
    raw_current_time = device.get("CURTIME")
    sample = {
        "source_timestamp_raw": raw_source_time if isinstance(raw_source_time, str) else None,
        "source_timestamp_utc": source_time(raw_source_time, comma_timestamps_are_utc),
        "current_time_raw": raw_current_time if isinstance(raw_current_time, str) else None,
        "device_state": text(device.get("STATE")),
        "state_description": text(device.get("STATEDESCR")),
    }
    flags = {}
    if sample["source_timestamp_utc"] is None:
        flags["source_time_uncertain"] = True
    for column, (field, factor) in fields.items():
        value = device.get(field)
        sample[column] = _number(value, factor)
        if value is not None and sample[column] is None:
            flags.setdefault("invalid_fields", []).append(field)
    if kind == "meter":
        sample["subtype"] = text(device.get("subtype")) or text(device.get("SUBTYPE"))
    power_field = "p_3phsum_kw"
    if device.get(power_field) is None:
        flags["missing_power"] = True
    return sample, flags
