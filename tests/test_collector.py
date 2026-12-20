import gzip
import json
import sys
import tempfile
import time
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "html"))

import history_storage as storage
from collector import Collector, CollectorBusy
from history_config import ConfigError, HistoryConfig, load_config
from pvs_client import PollError, PvsClient
from telemetry import normalize_sample, source_time


RAW = (Path(__file__).parent / "fixtures" / "devices.json").read_bytes()
NOW = datetime(2026, 12, 20, 18, 46, 20, tzinfo=timezone.utc)


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = HistoryConfig("192.0.2.10", Path(temp.name), comma_timestamps_are_utc=True, expected_inverters=2)
        storage.initialize(self.config)
        self.db = storage.connect(self.config.database)
        self.addCleanup(self.db.close)

    def poll(self, at=NOW, devices=None, config=None):
        if devices is None:
            devices = json.loads(RAW)["devices"]
            raw = RAW
        else:
            raw = json.dumps({"result": "succeed", "devices": devices}).encode()
        storage.record_success(self.db, config or self.config, at, 50, raw, devices)

    def test_preserves_raw_zero_signed_values_and_missing_fields(self):
        self.poll()
        poll = self.db.execute("SELECT * FROM polls").fetchone()
        self.assertEqual(gzip.decompress(poll["raw_payload_gzip"]), RAW)
        self.assertEqual(poll["device_count"], 5)
        first, second = self.db.execute("SELECT * FROM inverter_samples ORDER BY device_id")
        self.assertEqual(first["ac_power_w"], 187.5)
        self.assertIsNone(first["ac_voltage_v"])
        self.assertIn("vln_3phavg_v", json.loads(first["quality_flags"])["invalid_fields"])
        self.assertEqual(second["ac_power_w"], 0)
        self.assertEqual(second["dc_power_w"], 12.5)
        self.assertEqual(second["source_timestamp_utc"], "2026-12-20T18:45:30.000000Z")
        meter = self.db.execute("SELECT * FROM meter_samples WHERE subtype='NET_CONSUMPTION_LOADSIDE'").fetchone()
        self.assertEqual(meter["power_kw"], -2.0522)
        self.assertEqual(meter["power_factor"], -0.974)
        self.assertNotEqual(meter["l1_voltage_v"], meter["l2_voltage_v"])
        total = self.db.execute("SELECT * FROM system_samples").fetchone()
        self.assertEqual(total["inverter_sum_w"], 187.5)
        self.assertEqual(total["valid_reporting_count"], 2)
        self.assertEqual(total["production_meter_w"], 0)

    def test_duplicate_and_conflicting_source_times_keep_every_poll_and_stable_labels(self):
        self.poll()
        devices = list(reversed(json.loads(RAW)["devices"]))
        devices[0]["CURTIME"] = "2026,12,20,18,47,16"
        self.poll(NOW + timedelta(minutes=1), devices)
        devices[0]["p_3phsum_kw"] = "0.200"
        self.poll(NOW + timedelta(minutes=2), devices)
        rows = self.db.execute(
            """SELECT display_index, quality_flags FROM inverter_samples
               JOIN devices ON devices.id=device_id WHERE serial='FIXTURE-I1' ORDER BY poll_id"""
        ).fetchall()
        self.assertEqual([row["display_index"] for row in rows], [1, 1, 1])
        self.assertEqual([json.loads(row["quality_flags"]) for row in rows],
                         [{"invalid_fields": ["vln_3phavg_v"]},
                          {"invalid_fields": ["vln_3phavg_v"], "duplicate_source": True},
                          {"invalid_fields": ["vln_3phavg_v"], "source_conflict": True}])

    def test_partial_inventory_and_replacement_after_restart(self):
        self.poll()
        self.db.close()
        storage.initialize(self.config)
        self.db = storage.connect(self.config.database)
        self.addCleanup(self.db.close)
        devices = json.loads(RAW)["devices"]
        devices[-1]["SERIAL"] = ""
        self.poll(NOW + timedelta(minutes=1), devices)
        system = self.db.execute("SELECT * FROM system_samples ORDER BY poll_id DESC LIMIT 1").fetchone()
        self.assertEqual(system["inverter_sum_w"], 0)
        self.assertEqual(system["valid_reporting_count"], 1)
        self.assertIn("coverage_mismatch", json.loads(system["quality_flags"]))
        devices[-1]["SERIAL"] = "FIXTURE-REPLACEMENT"
        self.poll(NOW + timedelta(minutes=2), devices)
        labels = self.db.execute("SELECT serial, display_index FROM devices WHERE kind='inverter' ORDER BY display_index")
        self.assertEqual([tuple(row) for row in labels], [("FIXTURE-I1", 1), ("FIXTURE-I2", 2), ("FIXTURE-REPLACEMENT", 3)])

    def test_duplicate_identity_is_excluded_from_system_sum(self):
        devices = json.loads(RAW)["devices"]
        self.poll(devices=devices + [devices[-1]])
        system = self.db.execute("SELECT * FROM system_samples").fetchone()
        self.assertEqual(system["inverter_sum_w"], 0)
        self.assertEqual(system["valid_reporting_count"], 1)
        flags = self.db.execute(
            """SELECT quality_flags FROM inverter_samples JOIN devices ON devices.id=device_id
               WHERE serial='FIXTURE-I1'"""
        ).fetchone()[0]
        self.assertTrue(json.loads(flags)["duplicate_identity"])

    def test_overflow_in_derived_power_is_flagged(self):
        devices = json.loads(RAW)["devices"]
        devices[1]["p_3phsum_kw"] = "1e308"
        devices[-2]["p_3phsum_kw"] = devices[-1]["p_3phsum_kw"] = "1e305"
        self.poll(devices=devices)
        system = self.db.execute("SELECT * FROM system_samples").fetchone()
        self.assertIsNone(system["inverter_sum_w"])
        self.assertIsNone(system["production_meter_w"])
        self.assertEqual(json.loads(system["quality_flags"]),
                         {"invalid_production_meter_w": True, "invalid_inverter_sum_w": True})

    def test_failures_keep_last_success_and_retention_only_removes_raw_bytes(self):
        storage.record_failure(self.db, self.config, NOW - timedelta(seconds=60), 20, PollError("timeout"))
        self.poll()
        storage.record_failure(self.db, self.config, NOW + timedelta(seconds=60), 20, PollError("authentication", 403))
        status = storage.read_status(self.db, self.config)
        self.assertEqual(status["last_success"]["device_count"], 5)
        self.assertEqual(status["last_poll"]["error_category"], "authentication")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM system_samples").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM collector_events").fetchone()[0], 2)
        storage.expire_raw_payloads(self.db, NOW + timedelta(days=31), 30)
        self.assertEqual(self.db.execute("SELECT COUNT(raw_payload_gzip) FROM polls").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM polls").fetchone()[0], 3)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM inverter_samples").fetchone()[0], 2)


class NormalizationTests(unittest.TestCase):
    def test_missing_and_bad_numbers_do_not_become_zero(self):
        for value in (None, True, "NaN", "inf", "45W", "1e308", "1_000"):
            with self.subTest(value=value):
                sample, _ = normalize_sample("inverter", {"p_3phsum_kw": value}, False)
                self.assertIsNone(sample["ac_power_w"])

    def test_source_time_requires_a_known_offset(self):
        self.assertIsNone(source_time("2026,12,20,18,46,14", False))
        self.assertIsNone(source_time("2026,02,30,18,46,14", True))
        self.assertIsNone(source_time("2026-12-20T10:46:14", True))
        self.assertEqual(source_time("2026-12-20T10:46:14-08:00", False), "2026-12-20T18:46:14.000000Z")

    def test_untrusted_source_time_is_not_used_for_deduplication(self):
        sample, flags = normalize_sample("inverter", {"DATATIME": "2026,12,20,18,46,14"}, False)
        self.assertIsNone(sample["source_timestamp_utc"])
        self.assertEqual(sample["source_timestamp_raw"], "2026,12,20,18,46,14")
        self.assertTrue(flags["source_time_uncertain"])


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.config = HistoryConfig("192.0.2.10", Path("."), auth_mode="session", username="fixture-user",
                                    password="fixture-secret", verify_tls=False)

    def test_login_uses_cookies_and_reauthenticates_once(self):
        session = Mock()
        session.cookies = requests.cookies.RequestsCookieJar()
        statuses = iter([200, 403, 200, 200])

        def get(url, **kwargs):
            if url.endswith("/auth?login"):
                session.cookies.set("fixture", "session-token")
            return Mock(status_code=next(statuses), content=RAW)

        session.get.side_effect = get
        with patch("pvs_client.requests.Session", return_value=session):
            raw, devices = PvsClient(self.config).fetch_devices()
        self.assertEqual(raw, RAW)
        self.assertEqual(len(devices), 5)
        calls = session.get.call_args_list
        self.assertIn("auth", calls[0].kwargs)
        self.assertNotIn("auth", calls[1].kwargs)
        self.assertIn("auth", calls[2].kwargs)
        self.assertFalse(calls[3].kwargs["allow_redirects"])
        self.assertIn("https://", calls[3].args[0])

    def test_old_gateway_uses_http_and_rejects_invalid_envelopes(self):
        config = replace(self.config, auth_mode="none", gateway_port=8080)
        with patch("pvs_client.requests.Session") as session_type:
            session = session_type.return_value
            session.get.return_value = Mock(status_code=200, content=b'{"devices":"invalid"}')
            with self.assertRaisesRegex(PollError, "^invalid_payload$"):
                PvsClient(config).fetch_devices()
            session.get.return_value = Mock(status_code=200, content=b"[]")
            self.assertEqual(PvsClient(config).fetch_devices(), (b"[]", []))
        self.assertEqual(session.get.call_args.args[0], "http://192.0.2.10:8080/cgi-bin/dl_cgi/devices/list")

    def test_config_validates_settings_and_keeps_credentials_out_of_repr(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            path.write_text('{"gateway":"PVS.local.","auth_mode":"session"}', encoding="utf-8")
            config = load_config(path, {"SUNPOWER_USERNAME": "fixture-user", "SUNPOWER_PASSWORD": "fixture-secret"})
            self.assertEqual(config.gateway_url, "https://pvs.local")
            self.assertNotIn("fixture-secret", repr(config))
            with self.assertRaises(ConfigError):
                load_config(path, {})


class CollectorTests(unittest.TestCase):
    def test_legacy_dashboard_starts_without_history_configuration(self):
        from proxy import app

        with app.test_client() as browser:
            with closing(browser.get("/solar_dashboard.html")) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"PVS Solar Energy Dashboard", response.data)
            self.assertEqual(browser.get("/devices").status_code, 400)
            self.assertEqual(browser.get("/api/v1/status").status_code, 404)

    def test_collects_without_requests_and_recovers_with_single_gateway_ownership(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = HistoryConfig("192.0.2.10", root / "first", poll_seconds=1)
            client = Mock()
            client.fetch_devices.side_effect = [PollError("timeout"), (RAW, json.loads(RAW)["devices"])]
            lock_dir = root / "locks"
            with Collector(config, lock_dir=lock_dir, client_factory=lambda _: client) as collector:
                other_config = replace(config, data_dir=root / "second")
                with self.assertRaises(CollectorBusy):
                    with Collector(other_config, lock_dir=lock_dir, client_factory=lambda _: client):
                        self.fail("a second writer started")
                deadline = time.monotonic() + 8
                while collector.status()["last_success"] is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                status = collector.status()
                self.assertIsNotNone(status["last_success"])
                self.assertEqual(status["last_success"]["valid_reporting_count"], 2)
                self.assertNotIn("SERIAL", repr(status))
            self.assertEqual(client.fetch_devices.call_count, 2)
            with closing(storage.connect(config.database, read_only=True)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM polls").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
