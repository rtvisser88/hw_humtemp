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
            meter = b.Meter("000000abcdef", True)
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
            page.get_by_text("Dashboardkaart",exact=True).tap()
            page.locator("textarea").first.tap()
            self.assertTrue(page.locator("textarea").first.evaluate("t=>t.selectionEnd===t.value.length"))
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
