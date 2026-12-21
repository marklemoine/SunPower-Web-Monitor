"""Opt-in collector settings and platform-specific user data locations."""

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(ValueError):
    pass


def user_data_dir():
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "SunPowerWebMonitor"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "sunpower-web-monitor"


@dataclass(frozen=True)
class HistoryConfig:
    gateway: str
    data_dir: Path
    auth_mode: str = "none"
    gateway_port: int | None = None
    username: str | None = field(default=None, repr=False)
    password: str | None = field(default=None, repr=False)
    verify_tls: bool = True
    poll_seconds: int = 60
    timeout_seconds: int = 20
    timezone: str = "UTC"
    comma_timestamps_are_utc: bool = False
    expected_inverters: int | None = None
    raw_retention_days: int | None = 30
    energy_gap_seconds: int | None = None
    collection_gap_seconds: int | None = None
    latitude: float | None = None
    longitude: float | None = None
    realtime_samples: int = 1
    realtime_window_seconds: int | None = None
    realtime_freshness_seconds: int | None = None
    realtime_outlier_w: int | None = None
    bind: str = "127.0.0.1"
    port: int = 5000

    @property
    def authenticated(self):
        return self.auth_mode == "session"

    @property
    def gateway_url(self):
        host = f"[{self.gateway}]" if ":" in self.gateway else self.gateway
        port = f":{self.gateway_port}" if self.gateway_port else ""
        scheme = "https" if self.authenticated else "http"
        return f"{scheme}://{host}{port}"

    @property
    def database(self):
        return self.data_dir / "telemetry.sqlite3"


def _gateway_name(value):
    if not isinstance(value, str) or not value:
        raise ConfigError("gateway must be an IP address or hostname")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        hostname = value.lower().removesuffix(".")
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(hostname) > 253 or not all(re.fullmatch(label, part) for part in hostname.split(".")):
            raise ConfigError("gateway must be an IP address or hostname") from None
        return hostname


def _integer(settings, key, low, high, default, nullable=False):
    value = settings.get(key, default)
    if nullable and value is None:
        return None
    if type(value) is not int or not low <= value <= high:
        raise ConfigError(f"{key} must be an integer between {low} and {high}")
    return value


def _boolean(settings, key, default):
    value = settings.get(key, default)
    if type(value) is not bool:
        raise ConfigError(f"{key} must be true or false")
    return value


def _coordinate(settings, key, limit):
    value = settings.get(key)
    if value is not None and (type(value) not in (int, float) or not -limit <= value <= limit):
        raise ConfigError(f"{key} must be a number between {-limit} and {limit}")
    return value


def load_config(config_path, environ=None, *, require_credentials=True):
    environ = os.environ if environ is None else environ
    try:
        settings = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise ConfigError("could not read the collector configuration as JSON") from None
    if not isinstance(settings, dict):
        raise ConfigError("collector configuration must be a JSON object")
    if settings.keys() - HistoryConfig.__dataclass_fields__.keys():
        raise ConfigError("unknown collector configuration setting")

    auth_mode = settings.get("auth_mode", "none")
    if auth_mode not in ("none", "session"):
        raise ConfigError("auth_mode must be none or session")
    username = environ.get("SUNPOWER_USERNAME", settings.get("username"))
    password = environ.get("SUNPOWER_PASSWORD", settings.get("password"))
    if require_credentials and auth_mode == "session" and not all(isinstance(value, str) and value for value in (username, password)):
        raise ConfigError("session authentication requires a username and password")
    if require_credentials and auth_mode == "session":
        if ":" in username or any(not 32 <= ord(char) <= 255 for char in username + password):
            raise ConfigError("gateway credentials contain unsupported characters")

    data_dir = settings.get("data_dir")
    if data_dir is not None and (not isinstance(data_dir, str) or not data_dir.strip()):
        raise ConfigError("data_dir must be a nonempty path")
    data_dir = Path(data_dir).expanduser().resolve() if data_dir else user_data_dir().resolve()
    if data_dir.is_relative_to(Path(__file__).resolve().parent):
        raise ConfigError("data_dir must be outside the dashboard directory")
    timezone = settings.get("timezone", "UTC")
    if not isinstance(timezone, str) or not re.fullmatch(r"[A-Za-z0-9_+/-]{1,100}", timezone):
        raise ConfigError("timezone must be an IANA timezone name")
    bind = settings.get("bind", "127.0.0.1")
    try:
        bind = str(ipaddress.ip_address(bind))
    except ValueError:
        raise ConfigError("bind must be an IP address") from None
    realtime_samples = _integer(settings, "realtime_samples", 1, 30, 1)
    realtime_outlier_w = _integer(settings, "realtime_outlier_w", 1, 10000, None, nullable=True)
    if realtime_outlier_w is not None and realtime_samples < 5:
        raise ConfigError("realtime_outlier_w requires at least five realtime_samples")
    latitude = _coordinate(settings, "latitude", 90)
    longitude = _coordinate(settings, "longitude", 180)
    if (latitude is None) != (longitude is None):
        raise ConfigError("provide both latitude and longitude for daylight coverage")
    return HistoryConfig(
        gateway=_gateway_name(settings.get("gateway")),
        data_dir=data_dir,
        auth_mode=auth_mode,
        gateway_port=_integer(settings, "gateway_port", 1, 65535, None, nullable=True),
        username=username if auth_mode == "session" else None,
        password=password if auth_mode == "session" else None,
        verify_tls=_boolean(settings, "verify_tls", True),
        poll_seconds=_integer(settings, "poll_seconds", 1, 3600, 60),
        timeout_seconds=_integer(settings, "timeout_seconds", 1, 120, 20),
        timezone=timezone,
        comma_timestamps_are_utc=_boolean(settings, "comma_timestamps_are_utc", False),
        expected_inverters=_integer(settings, "expected_inverters", 1, 10000, None, nullable=True),
        raw_retention_days=_integer(settings, "raw_retention_days", 1, 36500, 30, nullable=True),
        energy_gap_seconds=_integer(settings, "energy_gap_seconds", 1, 86400, None, nullable=True),
        collection_gap_seconds=_integer(settings, "collection_gap_seconds", 1, 86400, None, nullable=True),
        latitude=latitude,
        longitude=longitude,
        realtime_samples=realtime_samples,
        realtime_window_seconds=_integer(settings, "realtime_window_seconds", 1, 86400, None, nullable=True),
        realtime_freshness_seconds=_integer(settings, "realtime_freshness_seconds", 1, 86400, None, nullable=True),
        realtime_outlier_w=realtime_outlier_w,
        bind=bind,
        port=_integer(settings, "port", 1, 65535, 5000),
    )
