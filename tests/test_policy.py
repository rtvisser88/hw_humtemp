"""Exercise the actual HTTP policy with the local dashboard in offline Chromium."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"climate_bridge"))
import bridge as b


class DashboardPolicy(unittest.TestCase):
    def test_ingress_with_real_policy(self):
        with tempfile.TemporaryDirectory() as d, b.sync_playwright() as pw:
            b.ROOT = Path(d)
            b.TZ = b.ZoneInfo("Europe/Amsterdam")
            b.legacy = {}
            b.cfg = b.settings(dict(hw_user="test", hw_password="test", device_name="Werk & hobby"))
            b.cfg["rooms"] = [dict(device_id="000000abcdef", volume_m3=22.75, target_pct=55)]
            meter = b.Meter("000000abcdef", True)
            from datetime import datetime, timedelta
            yesterday = b.local_date() - timedelta(days=1)
            start = datetime.combine(yesterday,datetime.min.time(),tzinfo=b.TZ)
            points = [start+timedelta(minutes=i*5) for i in range(13)]
            meter.save_history(b.local_date(),dict.fromkeys(points,19.9),dict.fromkeys(points,66))
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width":390,"height":844},has_touch=True,is_mobile=True)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.add_init_script("""window.violations=[];
                document.addEventListener('securitypolicyviolation',e=>violations.push(e.violatedDirective))""")

            def route(r):
                path = r.request.url.split("/ingress/",1)[1]
                req = Mock(path="/"+path, client_address=("172.30.32.2", 1))
                with patch.object(b,"active",(meter,)):
                    b.GraphHandler.do_GET(req)
                headers = dict(args.args for args in req.send_header.call_args_list)
                r.fulfill(headers=headers, body=req.wfile.write.call_args.args[0])

            page.route("**/*",route)
            page.goto("http://test.invalid/ingress/")
            self.assertEqual(page.locator("canvas").count(),2)
            page.get_by_text("Gisteren",exact=True).tap()
            self.assertIn("Vochtig",page.locator(".band").inner_text())
            for name,expected in [("Klimaat",["11,3 g/m³","13,4 °C"]),
                                  ("Trends",["0,00 °C/u","0,00 pp/u","0,00 g/m³/u"]),
                                  ("Ruimte",["257,4 g","42,9 ml","11,0 pp"])]:
                page.get_by_text(name,exact=True).tap()
                self.assertEqual(page.locator("strong").all_text_contents(),expected)
                self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
                page.get_by_label("Inzoomen",exact=True).tap()
                self.assertEqual(page.evaluate("span"),720)
                page.get_by_label("Hele dag").tap()
            self.assertTrue(page.locator(".expanded").get_attribute("href").endswith("-all"))
            gear=page.get_by_role("button",name="Instellingen",exact=True)
            dialog=page.locator("#settings")
            self.assertTrue(dialog.is_hidden())
            gear.tap()
            self.assertTrue(dialog.is_visible())
            self.assertIn("Werk & hobby",dialog.inner_text())
            page.get_by_text("Dashboardkaart",exact=True).tap()
            page.locator("textarea").first.tap()
            self.assertTrue(page.locator("textarea").first.evaluate("t=>t.selectionEnd===t.value.length"))
            dialog.get_by_role("button",name="Sluiten").tap()
            self.assertTrue(dialog.is_hidden())
            gear.tap()
            self.assertTrue(dialog.locator("textarea").first.is_hidden())
            page.keyboard.press("Escape")
            self.assertTrue(dialog.is_hidden())
            page.locator(".calendar summary").tap()
            page.locator("#period").select_option("30")
            for _ in range(100):
                if page.evaluate("count") == 30:
                    break
                page.wait_for_timeout(50)
            self.assertEqual(page.evaluate("count"), 30)
            page.evaluate("refresh()")
            self.assertEqual(page.evaluate("window.violations"),[])
            self.assertEqual(errors,[])
            browser.close()
