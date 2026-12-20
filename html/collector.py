"""One background writer per configured gateway, independent of web requests."""

import hashlib
import logging
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Event, Lock, Thread
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import history_storage as storage
from history_config import user_data_dir
from pvs_client import PollError, PvsClient
from telemetry import utc_string


log = logging.getLogger(__name__)


class CollectorBusy(RuntimeError):
    pass


class GatewayLock:
    def __init__(self, gateway, directory):
        name = hashlib.sha256(gateway.encode()).hexdigest()
        self.path = directory / f"{name}.lock"
        self.handle = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise CollectorBusy("a collector is already running for this gateway or its lock is unavailable") from None
        self.handle = handle

    def release(self):
        if self.handle is not None:
            self.handle.close()
            self.handle = None


class Collector:
    def __init__(self, config, *, lock_dir=None, client_factory=PvsClient):
        self.config = config
        self.client_factory = client_factory
        self.gateway_lock = GatewayLock(config.gateway, lock_dir or user_data_dir() / "locks")
        self.stop = Event()
        self.thread = Thread(target=self._run, name="pvs-collector")
        self._state_lock = Lock()
        self._state = {"state": "starting", "next_poll_utc": None}

    def __enter__(self):
        self.gateway_lock.acquire()
        try:
            storage.initialize(self.config)
            self.thread.start()
        except BaseException:
            self.gateway_lock.release()
            raise
        return self

    def __exit__(self, *exc_info):
        self.stop.set()
        self.thread.join()
        self.gateway_lock.release()

    def _set_state(self, state, next_poll=None):
        with self._state_lock:
            self._state = {"state": state, "next_poll_utc": utc_string(next_poll) if next_poll else None}

    def status(self):
        with self._state_lock:
            state = self._state.copy()
        state["poll_interval_seconds"] = self.config.poll_seconds
        state["expected_inverter_count"] = self.config.expected_inverters
        state["timezone"] = self.config.timezone
        try:
            with closing(storage.connect(self.config.database, read_only=True)) as connection:
                connection.execute("BEGIN")
                state.update(storage.read_status(connection, self.config))
        except sqlite3.Error:
            state.update(state="storage_error", last_poll=None, last_success=None)
        return state

    def _poll_once(self, connection, client):
        started = time.monotonic()
        try:
            raw, devices = client.fetch_devices()
        except PollError as error:
            storage.record_failure(
                connection, self.config, datetime.now(timezone.utc), round((time.monotonic() - started) * 1000), error
            )
            return False
        storage.record_success(
            connection, self.config, datetime.now(timezone.utc), round((time.monotonic() - started) * 1000), raw, devices
        )
        return True

    def _run(self):
        failures = 0
        next_retention = None
        previous_storage_day = None
        try:
            zone = ZoneInfo(self.config.timezone)
        except ZoneInfoNotFoundError:
            zone = timezone.utc
        try:
            with closing(self.client_factory(self.config)) as client, closing(storage.connect(self.config.database)) as db:
                while not self.stop.is_set():
                    started = time.monotonic()
                    self._set_state("polling")
                    try:
                        success = self._poll_once(db, client)
                        state = "ready" if success else "backoff"
                        now = datetime.now(timezone.utc)
                        site_day = now.astimezone(zone).date().isoformat()
                        if site_day != previous_storage_day:
                            storage.record_storage_snapshot(db, self.config, now, site_day)
                            previous_storage_day = site_day
                        if next_retention is None or now >= next_retention:
                            storage.expire_raw_payloads(db, now, self.config.raw_retention_days)
                            next_retention = now + timedelta(days=1)
                    except sqlite3.Error:
                        log.error("Telemetry write failed")
                        success = False
                        state = "storage_error"
                    interval = self.config.poll_seconds
                    if success:
                        failures = 0
                        delay = max(1, interval - (time.monotonic() - started))
                    else:
                        failures = min(failures + 1, 6)
                        delay = min(interval * 2 ** failures, max(interval, 900))
                    self._set_state(state, datetime.now(timezone.utc) + timedelta(seconds=delay))
                    self.stop.wait(delay)
        except (OSError, sqlite3.Error):
            log.error("Collector could not open telemetry storage")
            self._set_state("storage_error")
        finally:
            if self.stop.is_set():
                self._set_state("stopped")
