from __future__ import annotations

import tempfile
import time
import unittest
from datetime import datetime
from datetime import timezone
from pathlib import Path

try:
    from fastapi.testclient import TestClient
except Exception:
    TestClient = None

from market_dashboard.app import main as app_main
from market_dashboard.app.live_bridge import DashboardLiveFileWriter
from market_dashboard.app.live_bridge import LiveBridgeSettings
from market_dashboard.app.live_bridge import NautilusLiveBridge
from market_dashboard.app.main import app


@unittest.skipIf(TestClient is None, "fastapi test client requires httpx")
class DashboardApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()

    def test_status_endpoint_exposes_live_and_catalog_sections(self) -> None:
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertEqual(payload["service_status"], "ready")
        self.assertIn("live", payload)
        self.assertIn("catalogs", payload)
        self.assertIn("catalog_count", payload["catalogs"])

    def test_catalogs_endpoint_returns_consistent_shape(self) -> None:
        response = self.client.get("/api/catalogs")
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertIn("catalog_count", payload)
        self.assertIn("catalogs", payload)

    def test_datasets_endpoint_returns_historical_items(self) -> None:
        response = self.client.get("/api/datasets")
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertGreaterEqual(len(payload), 3)
        dataset_ids = {item["dataset_id"] for item in payload}
        self.assertIn("eurusd_futures_1m", dataset_ids)
        self.assertIn("synthetic_eurusd_quickstart", dataset_ids)

    def test_series_endpoint_returns_bars_and_summary(self) -> None:
        response = self.client.get("/api/series/eurusd_futures_1m?limit=60&interval=1min")
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertEqual(payload["dataset"]["dataset_id"], "eurusd_futures_1m")
        self.assertEqual(payload["summary"]["chart_rows"], 60)
        self.assertEqual(len(payload["bars"]), 60)
        self.assertIn("price_min", payload["summary"])
        self.assertIn("price_max", payload["summary"])

    def test_live_snapshot_endpoint_returns_consistent_shape_when_disabled(self) -> None:
        response = self.client.get("/api/live/snapshot?limit=40")
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertIn("dataset", payload)
        self.assertIn("bars", payload)
        self.assertIn("status", payload)
        self.assertIn("live", payload)
        self.assertIn("provider", payload["live"])


class LiveBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.event_path = Path(self.temp_dir.name) / "events.jsonl"
        self.settings = LiveBridgeSettings(
            enabled=True,
            provider="nt-file-bridge",
            symbol="EURUSD",
            venue="SIM",
            bar_type="EURUSD.SIM-1-MINUTE-LAST-EXTERNAL",
            history_limit=64,
            event_path=self.event_path,
            poll_interval_ms=50,
        )
        self.bridge = NautilusLiveBridge(self.settings)
        self.writer = DashboardLiveFileWriter(
            self.event_path,
            instrument_id=self.settings.instrument_id,
            provider=self.settings.provider,
        )
        self.bridge.start()

    def tearDown(self) -> None:
        self.bridge.stop()
        self.temp_dir.cleanup()

    def wait_for(self, predicate, timeout: float = 2.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        self.fail("Timed out waiting for live bridge state")

    def test_bridge_tails_events_and_builds_snapshot(self) -> None:
        self.writer.emit_status("started")
        self.writer.emit_quote(bid=1.0998, ask=1.1002, time="2026-03-24T10:00:05Z")
        self.writer.emit_trade(price=1.1005, amount=3.0, side="BUY", time="2026-03-24T10:00:25Z")

        self.wait_for(lambda: self.bridge.status_payload()["messages_total"] >= 3)

        status = self.bridge.status_payload()
        snapshot = self.bridge.snapshot(limit=10)

        self.assertTrue(status["available"])
        self.assertEqual(status["instrument_id"], "EURUSD.SIM")
        self.assertEqual(status["latest_trade"]["price"], 1.1005)
        self.assertEqual(status["latest_quote"]["mid"], 1.1)
        self.assertEqual(snapshot["summary"]["chart_rows"], 1)
        self.assertEqual(snapshot["bars"][0]["open"], 1.1)
        self.assertEqual(snapshot["bars"][0]["close"], 1.1005)
        self.assertEqual(snapshot["bars"][0]["volume"], 3.0)

    def test_subscribers_receive_streamed_events(self) -> None:
        subscription = self.bridge.subscribe()
        initial = subscription.get(timeout=1.0)
        self.assertEqual(initial["type"], "status")

        self.writer.emit_bar(
            open=1.2000,
            high=1.2010,
            low=1.1995,
            close=1.2004,
            volume=12.0,
            time="2026-03-24T10:01:00Z",
        )

        self.wait_for(lambda: self.bridge.snapshot(limit=10)["summary"]["chart_rows"] == 1)
        event = subscription.get(timeout=1.0)
        self.assertEqual(event["type"], "bar")
        self.assertEqual(event["payload"]["close"], 1.2004)

    def test_writer_accepts_datetime_payloads(self) -> None:
        self.writer.emit_bar(
            open=1.3000,
            high=1.3010,
            low=1.2990,
            close=1.3005,
            volume=9.0,
            time=datetime(2026, 3, 24, 10, 2, tzinfo=timezone.utc),
        )

        self.wait_for(lambda: self.bridge.snapshot(limit=10)["summary"]["chart_rows"] == 1)
        snapshot = self.bridge.snapshot(limit=10)
        self.assertEqual(snapshot["bars"][0]["close"], 1.3005)


@unittest.skipIf(TestClient is None, "fastapi test client requires httpx")
class DashboardApiLiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.event_path = Path(self.temp_dir.name) / "events.jsonl"
        self.settings = LiveBridgeSettings(
            enabled=True,
            provider="nt-file-bridge",
            symbol="EURUSD",
            venue="SIM",
            bar_type="EURUSD.SIM-1-MINUTE-LAST-EXTERNAL",
            history_limit=64,
            event_path=self.event_path,
            poll_interval_ms=50,
        )
        self.bridge = NautilusLiveBridge(self.settings)
        self.writer = DashboardLiveFileWriter(
            self.event_path,
            instrument_id=self.settings.instrument_id,
            provider=self.settings.provider,
        )
        self.previous_bridge = app_main.LIVE_BRIDGE
        app_main.LIVE_BRIDGE = self.bridge
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        app_main.LIVE_BRIDGE = self.previous_bridge
        self.temp_dir.cleanup()

    def wait_for(self, predicate, timeout: float = 2.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        self.fail("Timed out waiting for live API state")

    def test_live_endpoints_expose_file_bridge_stream(self) -> None:
        self.writer.emit_status("started")
        self.writer.emit_trade(price=1.2345, amount=5.0, side="BUY", time="2026-03-24T10:05:00Z")
        self.wait_for(lambda: self.bridge.status_payload()["messages_total"] >= 2)

        status_response = self.client.get("/api/live/status")
        snapshot_response = self.client.get("/api/live/snapshot?limit=10")
        datasets_response = self.client.get("/api/datasets")

        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(snapshot_response.status_code, 200)
        self.assertEqual(datasets_response.status_code, 200)

        status_payload = status_response.json()
        snapshot_payload = snapshot_response.json()
        datasets_payload = datasets_response.json()

        self.assertTrue(status_payload["enabled"])
        self.assertTrue(status_payload["available"])
        self.assertEqual(status_payload["latest_trade"]["price"], 1.2345)
        self.assertEqual(snapshot_payload["summary"]["chart_rows"], 1)
        self.assertEqual(snapshot_payload["bars"][0]["close"], 1.2345)
        self.assertIn(self.settings.dataset_id, {item["dataset_id"] for item in datasets_payload})


if __name__ == "__main__":
    unittest.main()
