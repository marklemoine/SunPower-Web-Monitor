import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "html"))

import history as h
import history_storage as storage
from analyze_telemetry import analyze, describe, markdown
from history_config import HistoryConfig
from history_views import _process_power, _rolling_values, register_views
from panel_metadata import save_panel_metadata
from pvs_client import PollError


BASE = datetime(2026, 12, 20, 19, tzinfo=timezone.utc)


class HistoryTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.config = HistoryConfig("192.0.2.10", Path(root.name), expected_inverters=2)
        storage.initialize(self.config)
        self.db = storage.connect(self.config.database)
        self.addCleanup(self.db.close)
        app = Flask(__name__)
        app.add_url_rule("/devices", "devices", lambda: "legacy response")
        register_views(app, self.config)
        self.browser = app.test_client()

    def collect(self, minute, power=100, *, duplicate=False, missing=False, counter=None, fault=False, meter="M"):
        received = BASE + timedelta(minutes=minute)
        source = h.utc_string(received - timedelta(minutes=int(duplicate)))
        devices = [
            {"DEVICE_TYPE": "PVS", "SERIAL": "G"},
            {"TYPE": "PVS5-METER-P", "SERIAL": meter, "subtype": "GROSS_PRODUCTION_SITE", "p_3phsum_kw": .210,
             "net_ltea_3phsum_kwh": minute * .004 if counter is None else counter, "DATATIME": h.utc_string(received)},
            {"TYPE": "PVS5-METER-C", "SERIAL": "C", "subtype": "NET_CONSUMPTION_LOADSIDE", "p_3phsum_kw": -.350,
             "DATATIME": h.utc_string(received)},
            {"TYPE": "SOLARBRIDGE", "SERIAL": "P1", "DATATIME": source, "p_3phsum_kw": power / 1000,
             "v_mppt1_v": 32.7, "t_htsnk_degc": 47, "STATEDESCR": "Fault" if fault else None},
        ]
        if not missing:
            devices.append({"TYPE": "SOLARBRIDGE", "SERIAL": "P2", "DATATIME": source, "p_3phsum_kw": .1})
        storage.record_success(self.db, self.config, received, 20, json.dumps({"devices": devices}).encode(), devices)

    @property
    def query(self):
        return {"start": BASE.isoformat(), "end": (BASE + timedelta(minutes=8)).isoformat()}

    def test_system_gap_partial_and_preferred_counter_energy(self):
        self.collect(0)
        self.collect(1, power=220)
        self.collect(2, power=0, missing=True)
        storage.record_failure(self.db, self.config, BASE + timedelta(minutes=3), 1, PollError("timeout"))
        self.collect(4)
        self.collect(5, counter=0)
        result = self.browser.get("/api/v1/history/system", query_string=self.query).get_json()
        self.assertEqual(result["counts"], {"successful_polls": 5, "failed_polls": 1, "partial_polls": 1, "complete_polls": 4})
        self.assertEqual(result["series"]["partial"][0]["avg"], 0)
        self.assertTrue(any(item["flags"].get("collection_failure") for item in result["series"]["inverters"]))
        self.assertAlmostEqual(result["energy"]["counter"]["kwh"], .008)
        self.assertEqual(result["energy"]["counter"]["covered_seconds"], 120)
        self.assertEqual(result["energy"]["integrated"]["covered_seconds"], 180)
        self.assertEqual(result["energy"]["array"]["covered_seconds"], 120)

    def test_panel_history_and_csv_skip_repeats_and_keep_zero(self):
        self.collect(0, power=0)
        self.collect(1, power=0, duplicate=True)
        self.collect(2, power=200)
        devices = self.browser.get("/api/v1/devices").get_json()["devices"]
        panel = next(device for device in devices if device["serial"] == "P1")
        query = {**self.query, "ids": str(panel["id"])}
        chart = self.browser.get("/api/v1/history/inverters", query_string=query).get_json()
        self.assertEqual(chart["panels"][0]["observations"], 2)
        self.assertEqual(chart["panels"][0]["mean_w"], 100)
        self.assertTrue(any(point["flags"].get("duplicate_source") for point in chart["series"][0]["points"]))
        exported = self.browser.get("/api/v1/history/export", query_string=query)
        self.assertEqual(exported.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(exported.get_data(as_text=True))))
        self.assertEqual([row["value"] for row in rows if row["metric"] == "ac_power_w"], ["0.0", "200.0"])
        bad = self.browser.get("/api/v1/history/inverters", query_string={**query, "ids": "999"})
        self.assertEqual(bad.status_code, 400)
        huge = self.browser.get("/api/v1/history/system", query_string={"start": "2024-01-01", "end": "2025-01-01"})
        self.assertEqual(huge.status_code, 400)

    def test_realtime_primary_meter_signed_ct_and_fault_visibility(self):
        self.collect(0, fault=True)
        with patch("history_views.datetime") as clock:
            clock.now.return_value = BASE
            result = self.browser.get("/api/v1/realtime").get_json()
        self.assertEqual(result["production"]["source"], "production_meter")
        self.assertEqual(result["production"]["watts"], 210)
        self.assertEqual(result["production"]["inverter_w"], 100)
        self.assertEqual(result["production"]["snapshot_inverter_w"], 200)
        self.assertEqual(result["panels"][0]["raw"]["state_description"], "Fault")
        self.assertFalse(result["panels"][0]["eligible"])
        self.assertEqual(result["meters"][0]["raw"]["power_kw"], -.35)
        before = storage.read_status(self.db, self.config)
        for address in ("/solar_historical.html", "/solar_realtime.html"):
            with closing(self.browser.get(address)) as page:
                self.assertEqual(page.status_code, 200)
        self.assertEqual(before, storage.read_status(self.db, self.config))

    def test_analysis_profiles_repeats_and_signed_ct(self):
        self.collect(0, power=0)
        self.collect(1, power=0, duplicate=True)
        self.collect(2)
        report = analyze(self.db, self.config, h.parse_range(self.query, ZoneInfo("UTC")))
        self.assertEqual(report["reporting"]["duplicate_observations"], 2)
        self.assertEqual(report["reporting"]["polls"], 3)
        self.assertEqual(report["consumption_ct"][0]["phases"]["solar_production"]["negative"], 3)
        self.assertEqual(report["production"]["paired_polls"], 2)
        self.assertIn("separate sessions", markdown(report))
        self.assertAlmostEqual(describe([0, 10])["p95"], 9.5)

    def test_schema_upgrade_preserves_version_1_capture(self):
        self.collect(0)
        with self.db:
            self.db.execute("DROP TABLE panel_metadata")
            self.db.execute("DROP TABLE storage_daily")
            self.db.execute("PRAGMA user_version = 1")
        storage.initialize(self.config)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], 3)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM polls").fetchone()[0], 1)
        storage.record_storage_snapshot(self.db, self.config, BASE, "2026-12-20")
        storage.record_storage_snapshot(self.db, self.config, BASE + timedelta(hours=1), "2026-12-20")
        saved = self.db.execute("SELECT recorded_at_utc FROM storage_daily").fetchone()[0]
        self.assertEqual(saved, h.utc_string(BASE))

    def test_daytime_gap_recovery_stays_out_of_daily_results_and_exports(self):
        self.collect(0, counter=10)
        self.collect(1, counter=10.1)
        self.collect(30, counter=12.1)
        self.collect(31, counter=12.2)
        query = {**self.query, "end": (BASE + timedelta(minutes=32)).isoformat()}
        result = self.browser.get("/api/v1/history/system", query_string=query).get_json()
        self.assertEqual(result["collection_coverage"]["gap_count"], 1)
        self.assertEqual(result["collection_coverage"]["observed_seconds"], 120)
        self.assertEqual(result["collection_coverage"]["gaps"][0]["seconds"], 29 * 60)
        self.assertAlmostEqual(result["energy"]["counter"]["daily"]["2026-12-20"]["kwh"], .2)
        self.assertAlmostEqual(result["energy"]["recovered"]["kwh"], 2)
        self.assertAlmostEqual(result["lifetime_meter"]["kwh"], 12.2)
        self.assertEqual(result["peak"]["meter_w"], 210)
        response = self.browser.get("/api/v1/history/export", query_string=query)
        exported = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
        recovery = next(row for row in exported if row["metric"] == "recovered_counter_delta")
        self.assertAlmostEqual(float(recovery["value"]), 2)
        self.assertTrue(recovery["interval_end_utc"])

    def test_overnight_stop_and_restart_keep_recovery_unallocated(self):
        self.collect(0, counter=100.0)
        self.collect(1, counter=100.1)
        self.db.close()
        storage.initialize(self.config)
        self.db = storage.connect(self.config.database)
        self.addCleanup(self.db.close)
        self.collect(1100, counter=102.1)
        self.collect(1101, counter=102.2)
        query = {**self.query, "end": (BASE + timedelta(minutes=1102)).isoformat()}
        result = self.browser.get("/api/v1/history/system", query_string=query).get_json()
        self.assertEqual(result["counts"]["successful_polls"], 4)
        self.assertEqual(result["collection_coverage"]["observed_seconds"], 120)
        energy = result["energy"]
        self.assertAlmostEqual(energy["recovered"]["kwh"], 2)
        self.assertTrue(energy["recovered"]["intervals"][0]["crosses_site_day"])
        self.assertAlmostEqual(energy["counter"]["daily"]["2026-12-20"]["kwh"], .1)
        self.assertAlmostEqual(energy["counter"]["daily"]["2026-12-21"]["kwh"], .1)
        day = self.browser.get("/api/v1/history/system", query_string={"day": "2026-12-21"}).get_json()
        self.assertIsNone(day["energy"]["recovered"]["kwh"])

    def test_invalid_resets_and_replacement_never_bridge_counters(self):
        self.collect(0, counter=10)
        self.collect(10, counter=1)
        self.collect(20, counter="bad")
        self.collect(30, counter=5)
        self.collect(40, counter=9000, meter="NEW")
        self.collect(41, counter=9000.2, meter="NEW")
        query = {**self.query, "end": (BASE + timedelta(minutes=42)).isoformat()}
        report = self.browser.get("/api/v1/history/system", query_string=query).get_json()
        energy = report["energy"]
        self.assertIsNone(energy["recovered"]["kwh"])
        self.assertAlmostEqual(energy["counter"]["kwh"], .2)
        self.assertEqual(energy["counter_quality"]["counter_resets"], 1)
        self.assertEqual(energy["counter_quality"]["replacements"], 1)
        self.assertEqual(energy["counter_quality"]["invalid_readings"], 1)

    def test_rolling_window_drops_values_before_missing_poll_interval(self):
        self.collect(0, power=150)
        self.collect(1, power=160)
        self.collect(5, power=20)
        self.collect(6, power=10)
        gateway = h.gateway_id(self.db, self.config)
        device = next(d for d in h.inventory(self.db, gateway, "inverter") if d["serial"] == "P1")
        span = h.parse_range(self.query, ZoneInfo("UTC"))
        trimmed = _rolling_values(h.observations(self.db, gateway, device, span), 150, span.start)
        self.assertEqual(trimmed, [20, 10])

    def test_panel_metadata_preserves_identity_and_order(self):
        self.collect(0)
        gateway = h.gateway_id(self.db, self.config)
        devices = h.inventory(self.db, gateway, "inverter")
        p1, p2 = devices
        save_panel_metadata(self.db, gateway, "P1", {"display_order": 3, "roof_group": "West", "rated_watts": 400})
        save_panel_metadata(self.db, gateway, "P2", {"display_order": 1, "name": "W2",
                                                     "roof_group": "West", "orientation": "SW"})
        save_panel_metadata(self.db, gateway, "P2", {"orientation": None})
        self.collect(1)
        storage.initialize(self.config)
        ordered = h.inventory(self.db, gateway, "inverter")
        self.assertEqual([d["id"] for d in ordered], [p2["id"], p1["id"]])
        self.assertEqual(ordered[0]["name"], "W2")
        self.assertEqual(ordered[1]["rated_watts"], 400)
        self.assertIsNone(ordered[0]["orientation"])

    def test_daylight_coverage_differs_from_all_hours(self):
        self.collect(0)
        self.collect(1)
        self.collect(720)
        self.collect(721)
        zone = ZoneInfo("America/Los_Angeles")
        span = h.Range(BASE.timestamp(), (BASE + timedelta(hours=13)).timestamp(), zone)
        config = replace(self.config, latitude=37.77, longitude=-122.42)
        info = h.collection_coverage(self.db, config, h.gateway_id(self.db, config), span)
        self.assertEqual(info["observed_seconds"], 120)
        self.assertAlmostEqual(info["daylight_observed_seconds"], 60)
        self.assertLess(info["daylight_seconds"], info["requested_seconds"])


class EnergyTest(unittest.TestCase):
    def test_dst_day_lengths_and_split_intervals(self):
        zone = ZoneInfo("America/Los_Angeles")
        spring = h.parse_range({"day": "2026-03-08"}, zone)
        fall = h.parse_range({"day": "2026-11-01"}, zone)
        self.assertEqual(spring.seconds, 23 * 3600)
        self.assertEqual(fall.seconds, 25 * 3600)
        self.assertAlmostEqual(h.energy_summary([h.Segment(spring.start, spring.end, 1000, 1000)], spring)["kwh"], 23)
        around = h.Range(spring.end - 60, spring.end + 60, zone)
        hits = h.energy_summary([h.Segment(around.start, around.end, 0, 1200)], around)["daily"]
        self.assertAlmostEqual(hits["2026-03-08"]["kwh"], .005)
        self.assertAlmostEqual(hits["2026-03-09"]["kwh"], .015)

    def test_array_only_integrates_intersection(self):
        segments = list(h.full_array([[h.Segment(0, 100, 100, 200)], [h.Segment(30, 50, 100, 100)]]))
        self.assertEqual(segments, [h.Segment(30, 50, 230, 250)])

    def test_smoothing_infrastructure_keeps_confirmed_step(self):
        self.assertEqual(_process_power([180, 181, 179, 0, 180], 60)[0], 180)
        self.assertEqual(_process_power([180, 181, 179, 0, 0], 60), (0, 2, 0))


if __name__ == "__main__":
    unittest.main()
