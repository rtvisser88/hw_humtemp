"""Regression tests for import, calendar, exports, and isolation."""
import csv
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "climate_bridge"))
import bridge as b


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b.ROOT = Path(tmp.name)
        b.TZ = b.ZoneInfo("Europe/Amsterdam")
        b.cfg = b.settings(dict(hw_user="test", hw_password="private-pass", device_name="Berging"))
        b.legacy = {}
        self.key = "abcdef123456"
        self.when = datetime(2026, 1, 15, 23, 55, tzinfo=b.TZ)
        self.end = self.when.date()
        self.enterContext(patch.object(b, "local_date", return_value=self.end))
        folder = b.ROOT / self.key
        folder.mkdir()
        self.stamp = str(int(self.when.timestamp()*1000))
        self.old = folder / "klimaat-dagen.json"
        self.old.write_text(json.dumps({str(self.end): {
            "temperature": {self.stamp: 19.9}, "humidity": {self.stamp: 66}}}))
        self.m = b.Meter(self.key, True)

    def call(self, query):
        r = Mock(path="/?"+query, client_address=("172.30.32.2", 1))
        with patch.object(b, "active", (self.m,)):
            b.GraphHandler.do_GET(r)
        return r

    def test_upgrade_restart_and_rollover(self):
        m = b.Meter(self.key, True)
        m.save_history(self.end + timedelta(days=2), {}, {})
        self.assertEqual(json.loads(self.old.read_text()), {})
        self.assertEqual(b.Meter(self.key, True).archive.series(self.end, 1), [[1435, 19.9, 66]])
        self.assertEqual(b.Meter("000000123456", False).archive.series(self.end, 1), [])

    def test_merge_and_daily_mean(self):
        self.m.archive.write({"partial": {"humidity": {self.stamp: 62}}})
        self.m.archive.write({"partial": {"temperature": {str(int(self.stamp)-300000): 20.1}}})
        for n in (30, 365):
            req = self.call(f"end={self.end}&period={n}")
            payload = json.loads(req.wfile.write.call_args.args[0])
            self.assertEqual(payload["meters"][0]["rows"], [[n-1, 20, 62]])

    def test_csv_raw(self):
        self.m.archive.write({"partial": {"temperature": {str(int(self.stamp)-300000): 20.1}}})
        req = self.call(f"csv={self.m.export_id}&period=365&end={self.end}")
        body = req.wfile.write.call_args.args[0].decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(body), delimiter=";"))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][1:], ["20,1", ""])
        self.assertEqual(rows[2], [self.when.isoformat(), "19,9", "66,0"])

    def test_invalid_queries(self):
        for q in ["period=8&end=2026-01-15", "period=1&end=2026-02-31", "csv=x",
                  "period=1&end=2026-01-16"]:
            self.call(q).send_error.assert_called_once_with(400)
        self.call("period=7&end=2026-01-15&csv=../x").send_error.assert_called_once_with(404)

    def test_dst(self):
        for date, hours in [("2026-03-29",23),("2026-10-25",25)]:
            lo, hi = self.m.archive.bounds(b.date.fromisoformat(date), 1)
            self.assertEqual(hi-lo, hours*3600000)

    def test_archive_failure_preserves_cache(self):
        original = self.old.read_bytes()
        with patch.object(self.m.archive, "write", side_effect=sqlite3.OperationalError):
            self.m.save_history(self.end, {self.when: 22}, {})
            self.assertEqual(self.old.read_bytes(), original)
        self.m.save_history(self.end+timedelta(days=2), {}, {})
        self.assertEqual(self.m.archive.series(self.end, 1), [[1435, 22, 66]])

    def test_period_mobile(self):
        data = b.chart_data([self.m])
        html = b.chart_page([self.m], data)
        def route(r):
            if "?" in r.request.url:
                req = self.call(r.request.url.split("?")[1])
                r.fulfill(content_type="application/json", body=req.wfile.write.call_args.args[0])
            else:
                r.fulfill(content_type="text/html; charset=utf-8", body=html)
        with b.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            page.route("**/*", route)
            page.goto("http://test.invalid/ingress/")
            page.locator(".calendar summary").tap()
            page.locator("#period").select_option("7")
            page.wait_for_function("count===7", timeout=5000)
            self.assertEqual(page.locator("time").all_text_contents(), ["15-01 · 23:55"]*2)
            self.assertIn("1 van 7 dagen", page.locator("article").inner_text())
            page.locator("canvas").first.press("ArrowLeft")
            self.assertEqual(page.locator("time").first.inner_text(),"15-01 · 23:50")
            self.assertIn("period=7", page.locator(".export").get_attribute("href"))
            self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
            page.get_by_label("Hele dag").tap()
            self.assertEqual(page.locator("time").first.inner_text(), "23:55")
            page.locator("#until").fill("2026-01-10")
            page.wait_for_function("last==='2026-01-10'", timeout=5000)
            self.assertEqual(page.locator(".stats").first.inner_text(), "Geen meetpunten")
            browser.close()
