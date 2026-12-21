"""Exercise the actual Ingress handlers with synthetic readings."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"climate_bridge"))
import bridge as b


class Synchronization(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sync=b.SyncState()
        self.enterContext(patch.multiple(b,create=True,ROOT=Path(tmp.name),TZ=b.ZoneInfo("Europe/Amsterdam"),
                                        cfg=b.settings(dict(hw_user="demo",hw_password="example")),
                                        legacy={},active=(),MAX_AGE=5400,INTERVAL=300,sync=self.sync))
        self.m=b.Meter("000000abcdef",True)
        b.active=(self.m,)
        self.sync.phase="ready"
        self.when=datetime.now(b.TZ).replace(microsecond=0)-timedelta(minutes=10)

    def post(self, path="/?action=refresh", ip="172.30.32.2", token=None):
        req=Mock(path=path,client_address=(ip,1),headers={"X-Climate-Refresh": self.sync.token if token is None else token})
        b.GraphHandler.do_POST(req)
        return req

    def test_only_ingress(self):
        self.post(ip="192.0.2.1").send_error.assert_called_once_with(403)
        self.assertFalse(self.sync.wake.is_set())

    def test_missing_header(self):
        self.post(token="").send_error.assert_called_once_with(403)
        self.assertFalse(self.sync.wake.is_set())

    def test_wrong_endpoint(self):
        self.post("/?action=refresh&x=1").send_error.assert_called_once_with(404)
        self.assertFalse(self.sync.wake.is_set())

    def test_cannot_wake_with_get(self):
        req=Mock(path="/?action=refresh",client_address=("172.30.32.2",1))
        b.GraphHandler.do_GET(req)
        req.send_error.assert_called_once_with(400)
        self.assertFalse(self.sync.wake.is_set())

    def test_request_coalescing(self):
        self.post().send_response.assert_called_once_with(202)
        self.post().send_response.assert_called_once_with(409)
        self.assertTrue(self.sync.begin())
        self.assertFalse(self.sync.begin())
        self.m.outcome="ok"
        self.assertEqual(self.sync.finish([self.m]),300)
        self.assertEqual(self.sync.request(),429)
        self.assertGreater(self.sync.snapshot()["cooldown"],0)

    def test_no_bypass_cooldown(self):
        for phase in ["login_error","starting","reading","saving","history","connecting","retry"]:
            self.sync.phase=phase
            self.assertEqual(self.sync.request(),409)
        self.assertFalse(self.sync.wake.is_set())

    def test_failure_then_recovery(self):
        self.assertEqual(self.sync.finish([]),30)
        self.assertEqual(self.sync.phase,"retry")
        self.assertEqual(self.sync.finish([]),300)
        self.assertEqual(self.sync.phase,"failed")
        self.m.outcome="ok"
        self.assertEqual(self.sync.finish([self.m]),300)
        self.assertEqual(self.sync.failures,0)

    def test_partial(self):
        self.m.outcome="waiting"
        self.sync.finish([self.m])
        self.assertEqual(self.sync.phase,"waiting")
        self.sync.finish([self.m,Mock(outcome="ok")])
        self.assertEqual(self.sync.phase,"partial")

    def test_manual_forces_rescan(self):
        today=b.local_date()
        for kind in self.m.kinds:
            self.m.scans[(today,False,kind)]=b.time.monotonic()
        with patch.object(b,"discover",return_value={self.m.key:{}}), patch.object(self.m,"needs_history",return_value=False), patch.object(self.m,"read_recent",return_value={}), patch.object(self.m,"read_day",return_value={}) as scan:
            b.refresh(Mock(),{self.m.key:self.m},self.m.key,True)
            self.assertEqual(scan.call_count,2)

    def test_cached_pair_is_not_a_new_sync(self):
        self.m.latest_pair=(self.when,20,60)
        self.m.report(({},{}),b.local_date())
        self.assertIsNone(self.m.synced_at)
        self.assertEqual(self.m.outcome,"failed")

    def test_latest_and_sync_are_distinct(self):
        self.m.report(({self.when:20},{self.when:60}),b.local_date())
        self.assertEqual(self.m.outcome,"ok")
        snap=b.chart_data(b.active)["meters"][0]
        self.assertEqual(snap["last"],self.when.strftime("%d-%m %H:%M"))
        self.assertNotEqual(snap["last"],snap["synced"])
        self.assertFalse(snap["stale"])

    def test_live_query_forms(self):
        for query in ["data","data=","data=live"]:
            req=Mock(path="/?"+query,client_address=("172.30.32.2",1))
            b.GraphHandler.do_GET(req)
            payload=json.loads(req.wfile.write.call_args.args[0])
            self.assertEqual(payload["sync"]["phase"],"ready")
            self.assertNotIn(self.sync.token,str(payload))

    def test_dashboard_cards_grouped_by_meter(self):
        other=b.Meter("000000123456",False)
        self.m.name="Berging & tuin @@CARDS@@"
        meters=[self.m,other]
        html=b.chart_page(meters,b.chart_data(meters)).decode()
        self.assertNotIn("Dashboardkaart",html.split("</main>")[0])
        panel=html.split('<dialog id="settings"')[1].split("</dialog>")[0]
        self.assertEqual(panel.count("<summary>Dashboardkaart</summary>"),2)
        self.assertIn("Berging &amp; tuin @@CARDS@@ · abcdef",panel)
        self.assertIn("Klimaat · 123456",panel)
        self.assertIn(other.entity,panel)

    def test_browser_recovery_and_layout(self):
        today=b.local_date()
        t=datetime.combine(today,datetime.min.time(),tzinfo=b.TZ)
        self.m.save_history(today,{t:20},{t:60})
        self.m.name="Berging"
        fail=[True]
        requests=[]
        def route(r):
            path="/"+r.request.url.split("/ingress/",1)[1]
            if path=="/?data=live" and fail:
                fail.pop()
                r.fulfill(status=503,body="temporary")
                return
            req=Mock(path=path,client_address=("172.30.32.2",1))
            if r.request.method=="POST":
                requests.append(path)
                req.headers={"X-Climate-Refresh":r.request.headers.get("x-climate-refresh","")}
                b.GraphHandler.do_POST(req)
                r.fulfill(status=req.send_response.call_args.args[0],body="")
                return
            b.GraphHandler.do_GET(req)
            r.fulfill(headers=dict(a.args for a in req.send_header.call_args_list),
                      body=req.wfile.write.call_args.args[0])
        with b.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
            page=browser.new_page(has_touch=True,is_mobile=True)
            page.set_default_timeout(5000)
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.route("**/*",route)
            page.goto("http://test.invalid/ingress/")
            name=page.locator(".meter-name")
            ident=page.locator(".meter-id")
            self.assertEqual(name.inner_text(),"Berging")
            self.assertEqual(ident.inner_text(),"ID abcdef")
            self.assertEqual(ident.evaluate("e=>getComputedStyle(e).fontSize"),"12px")
            self.assertIn("abcdef",page.locator(".expanded").get_attribute("aria-label"))
            self.assertNotIn("Veeg over de grafiek",page.locator("body").inner_text())
            self.assertTrue(page.locator("#until").is_hidden())
            self.assertLess(page.locator("canvas").first.bounding_box()["y"],480)
            page.locator(".calendar summary").tap()
            for width in [320,375,390,402,430,768]:
                page.set_viewport_size({"width":width,"height":844})
                refresh=page.get_by_role("button",name="Ophalen",exact=True)
                gear=page.locator("#open-settings").bounding_box()
                self.assertEqual(refresh.inner_text(),"")
                self.assertEqual(refresh.locator("svg").count(),1)
                button=refresh.bounding_box()
                self.assertEqual(button["y"],gear["y"])
                self.assertGreater(gear["x"],button["x"]+button["width"])
                self.assertEqual((button["width"],gear["width"]),(44,44))
                title=name.bounding_box()
                tag=ident.bounding_box()
                self.assertGreaterEqual(tag["y"],title["y"]+title["height"]-0.1)
                self.assertEqual(title["x"],tag["x"])
                links=page.locator(".downloads").bounding_box()
                self.assertGreater(links["y"],page.locator("canvas").last.bounding_box()["y"])
                a=page.locator("#until").bounding_box()
                d=page.locator("#period").bounding_box()
                self.assertEqual((a["height"],d["height"]),(44,44))
                self.assertAlmostEqual(a["width"],d["width"],delta=0.1)
                self.assertAlmostEqual(d["x"]-a["x"]-a["width"],8,delta=0.1)
                self.assertEqual(a["y"],d["y"])
                self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
            page.set_viewport_size({"width":320,"height":700})
            page.locator(".calendar summary").tap()
            reset=page.get_by_label("Hele dag",exact=True)
            for label in ["12 u","6 u","3 u","1u30","1 u"]:
                page.get_by_label("Inzoomen",exact=True).tap()
                self.assertEqual(reset.inner_text(),label)
                self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
            page.get_by_label("Uitzoomen",exact=True).tap()
            self.assertEqual(reset.inner_text(),"2 u")
            reset.tap()
            self.assertEqual(reset.inner_text(),"24 u")
            page.evaluate("refresh()")
            self.assertIn("30 seconden",page.locator("#network").inner_text())
            self.assertEqual(page.locator("strong").first.inner_text(),"20,0 °C")
            page.locator("canvas").first.press("End")
            self.assertEqual(page.locator("time").first.inner_text(),"00:00")
            page.get_by_text("Vandaag",exact=True).tap()
            later=t+timedelta(minutes=5)
            self.m.history_file.write_text(json.dumps({str(today):{
                "temperature":{str(int(later.timestamp()*1000)):21},
                "humidity":{str(int(later.timestamp()*1000)):55}}}))
            page.evaluate("refresh()")
            self.assertEqual(page.locator("#network").inner_text(),"")
            self.assertEqual(page.locator("time").first.inner_text(),"00:05")
            self.assertEqual(page.locator("#progress").inner_text(),"Actuele metingen gecontroleerd")
            self.assertTrue(page.locator("#sync-dialog").is_hidden())
            self.m.coverage=[2,2]
            page.evaluate("refresh()")
            page.locator("#open-sync").tap()
            self.assertIn("2/7 dagen",page.locator("#sync-dialog").inner_text())
            self.assertTrue(page.evaluate("syncDialog.scrollWidth<=syncDialog.clientWidth"))
            self.assertTrue(self.sync.start_archive())
            page.evaluate("refresh()")
            self.assertTrue(page.locator("#refresh").is_disabled())
            self.assertIn("gepauzeerd",page.locator("#progress").inner_text())
            self.sync.end_archive()
            page.evaluate("refresh()")
            self.assertFalse(page.locator("#refresh").is_disabled())
            page.locator("#close-sync").tap()
            page.locator("#refresh").tap()
            page.locator("#open-sync").tap()
            page.get_by_text("Ophalen aangevraagd… · 0%",exact=True).wait_for()
            self.assertTrue(self.sync.wake.is_set())
            self.sync.begin()
            self.sync.phase="reading"
            self.sync.plan(5)
            self.sync.advance()
            page.evaluate("refresh()")
            self.assertEqual(page.locator("#progress").inner_text(),"Meetgegevens ophalen… · 20%")
            self.assertEqual(requests,["/?action=refresh"])
            self.assertEqual(page.locator("#refresh svg").count(),1)
            page.locator("#close-sync").tap()
            page.locator("#open-settings").tap()
            self.assertTrue(page.locator("#settings").is_visible())
            self.assertTrue(page.evaluate("settingsDialog.scrollWidth<=settingsDialog.clientWidth"))
            self.assertTrue(page.locator("#refresh").is_disabled())
            self.assertEqual(errors,[])
            browser.close()
