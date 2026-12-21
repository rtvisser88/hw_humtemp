"""Offline checks for the local web interface."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "climate_bridge"))
import bridge as b


class Charts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b.ROOT = Path(tmp.name)
        b.legacy = {}
        b.TZ = b.ZoneInfo("Europe/Amsterdam")
        b.cfg = b.settings(dict(hw_user="test", hw_password="private-pass", device_name="Berging"))
        self.m = b.Meter("000000abcdef", True)
        self.today = datetime(2026, 12, 21, tzinfo=b.TZ)
        self.yesterday = self.today - timedelta(days=1)
        self.enterContext(patch.object(b, "local_date", return_value=self.today.date()))
        def points(day, count, value):
            return {str(int(day.timestamp()+300*i)*1000): value for i in range(count)}
        self.history = {
            "2026-12-20": {"temperature": points(self.yesterday, 288, 19.9),
                           "humidity": points(self.yesterday, 288, 66)},
            "2026-12-21": {"temperature": points(self.today, 7, 20.1),
                           "humidity": points(self.today, 7, 58)}}
        self.m.history_file.write_text(json.dumps(self.history))

    def test_ingress_json(self):
        req = Mock(path="/?data", client_address=("172.30.32.2", 1))
        with patch.object(b, "active", (self.m,)):
            b.GraphHandler.do_GET(req)
        raw = req.wfile.write.call_args.args[0]
        self.assertNotIn(b"private-pass", raw)
        yesterday, today = json.loads(raw)["meters"][0]["series"]
        self.assertEqual(len(yesterday), 288)
        self.assertEqual(yesterday[-1], [1435, 19.9, 66])
        self.assertEqual(today[-1], [30, 20.1, 58])

    def test_empty_and_rollover(self):
        with patch.object(b, "local_date", return_value=self.today.date()+timedelta(days=1)):
            yesterday, today = b.chart_data([self.m])["meters"][0]["series"]
            self.assertEqual(len(yesterday), 7)
            self.assertEqual(today, [])
        self.m.history_file.unlink()
        self.assertEqual(b.chart_data([self.m])["meters"][0]["series"], [[], []])

    def test_missing_and_escape(self):
        self.m.name = "</script><script>bad()</script>"
        self.history["2026-12-21"].pop("humidity")
        self.m.history_file.write_text(json.dumps(self.history))
        data = b.chart_data([self.m])
        self.assertEqual(data["meters"][0]["series"][1][-1], [30, 20.1, None])
        self.assertNotIn(b"<script>bad()", b.chart_page([self.m], data))

    def test_mobile(self):
        data = b.chart_data([self.m])
        with b.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            html = b.chart_page([self.m], data)
            def route(r):
                if r.request.url.endswith("?data=live"):
                    r.fulfill(json=data)
                else:
                    r.fulfill(content_type="text/html; charset=utf-8", body=html)
            page.route("**/*", route)
            page.goto("http://test.invalid/ingress/")
            self.assertEqual(page.locator("time").all_text_contents(), ["00:30"]*2)
            page.get_by_text("Gisteren", exact=True).tap()
            plot = page.locator("canvas").first
            rect = plot.bounding_box()
            page.touchscreen.tap(rect["x"]+6+(rect["width"]-48)/2, rect["y"]+70)
            self.assertEqual(page.locator("time").all_text_contents(), ["12:00"]*2)
            self.assertEqual(page.locator("strong").all_text_contents(), ["19,9 °C", "66%"])
            plot.press("ArrowRight")
            self.assertEqual(page.locator("time").all_text_contents(), ["12:05"]*2)
            page.get_by_label("Inzoomen", exact=True).tap()
            self.assertIn("06:05", page.locator("#date").inner_text())
            page.get_by_label("Hele dag").tap()
            plot.evaluate("""c=>{
                const touch=x=>new Touch({identifier:x,target:c,clientX:x,clientY:100});
                for(const [type,points] of [['touchstart',[120,200]],['touchmove',[80,240]],['touchend',[]]])
                    c.dispatchEvent(new TouchEvent(type,{touches:points.map(touch),cancelable:true}));
            }""")
            self.assertEqual(page.evaluate("span"), 720)
            page.get_by_text("Vandaag", exact=True).tap()
            data["meters"][0]["series"][1].append([35, 20.2, 60])
            page.evaluate("refresh()")
            self.assertEqual(page.locator("time").all_text_contents(), ["00:35"]*2)
            self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
            self.assertEqual(errors, [])
            browser.close()
