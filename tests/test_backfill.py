"""Offline regression tests for historical tooltips, queue and week chart."""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"climate_bridge"))
import bridge as b


class BackfillTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.multiple(b,create=True,ROOT=Path(tmp.name),TZ=b.ZoneInfo("Europe/Amsterdam"),
            cfg=b.settings(dict(hw_user="demo",hw_password="example")),legacy={},sync=b.SyncState()))
        self.now=datetime(2026,12,21,15,38,tzinfo=b.TZ)
        self.today=self.now.date()
        self.enterContext(patch.object(b,"local_date",return_value=self.today))
        self.day=self.today-timedelta(days=2)
        self.m=b.Meter("000000abcdef",True)
        self.db=self.m.archive
        self.job=b.Backfill()
        self.main=Mock()
        self.main.context.new_page.return_value.url=b.URL

    def test_progress(self):
        sync=b.sync
        sync.begin()
        sync.phase="reading"
        sync.plan(5)
        self.assertEqual(sync.snapshot()["percent"],0)
        with patch.object(self.m,"read_recent",return_value={}),patch.object(self.m,"scan_day"):
            self.m.collect(None,self.today,False,({},{}))
            self.assertEqual(sync.snapshot()["percent"],40)
            sync.phase="history"
            self.m.collect(None,self.today-timedelta(days=1),True,({},{}))
            self.assertEqual(sync.snapshot()["percent"],80)
        sync.advance()
        self.assertLess(sync.snapshot()["percent"],100)
        with patch.object(b,"INTERVAL",300,create=True):
            sync.finish([Mock(outcome="ok")])
            self.assertEqual(sync.snapshot()["percent"],100)
            sync.request()
            self.assertEqual(sync.snapshot()["percent"],0)
            sync.begin()
            sync.finish([])
            self.assertIsNone(sync.snapshot()["percent"])

    def test_screenshot(self):
        points=b.parse_points(["za 19 dec. 09:25\n20,0°","Sat, Dec 19 09:30 20.1 °C"],
                              "temperature",self.day,None,self.now)
        self.assertEqual([(t.hour,t.minute,v) for t,v in points.items()],[(9,25,20),(9,30,20.1)])

    def test_reject_stale_wrong_and_future(self):
        for label in ["Gisteren","Today","zo 19 dec.","za 12 dec.","19 dec 2025","04/03",""]:
            self.assertFalse(b.parse_points([label+" 09:25 63%"],"humidity",self.day,None,self.now))

    def test_two_letter_weekdays_in_archive(self):
        # Synthetic measurements, with the two-letter tooltip labels used by Energy Web.
        for i, label in enumerate("Mo Tu We Th Fr Sa Su".split()):
            day = self.today - timedelta(days=14-i)
            prefix = f"{label} {day.day} Dec 09:25\n"
            for kind, raw in [("temperature", "21.5°"), ("humidity", f"{50+i}%")]:
                points = b.parse_points([prefix+raw], kind, day, None, self.now)
                self.assertEqual(len(points), 1)
                values = {int(t.timestamp()*1000):v for t,v in points.items()}
                self.db.write({str(day):{kind:values}}, fill_only=True)
        self.assertEqual(self.db.series(day,7),
                         [[i*1440+565,21.5,50+i] for i in range(7)])

    def test_short_weekday_must_match_date(self):
        for label in "Mo Tu We Th Fr Su".split():
            self.assertFalse(b.parse_points([label+" 19 Dec 09:25 55%"],
                                            "humidity", self.day, None, self.now))

    def test_boundary(self):
        self.assertTrue(b.dated_label("Thu, 31 Dec 2026",datetime(2026,12,31).date()))
        self.assertFalse(b.dated_label("Thu, 31 Dec 2026",datetime(2025,12,31).date()))
        self.assertTrue(b.dated_label("za 19 dec.",self.day))

    def test_week(self):
        lo,hi=self.db.bounds(self.today,7)
        points={t:20 for t in range(lo,hi,300000)}
        self.db.write({"week":{"temperature":points,"humidity":dict.fromkeys(points,55)}})
        rows=self.db.series(self.today,7)
        self.assertEqual(len(rows),2016)
        self.assertEqual([r[0] for r in rows],list(range(0,10080,5)))
        self.assertEqual([r[0] for r in self.db.derived(self.today,7,self.m.room)],[r[0] for r in rows])
        self.assertEqual(len(self.db.series(self.today,30)),7)
        self.assertEqual(self.db.missing(self.day),[])

    def test_gap_and_merge(self):
        lo,hi=self.db.bounds(self.day,1)
        self.db.write({"a":{"temperature":{lo:17}}})
        self.db.write({"b":{"temperature":{lo:99,hi-300000:19},"humidity":{lo:66}}},fill_only=True)
        self.db.write({"c":{"temperature":{lo:23}}},fill_only=True)
        self.assertEqual(self.db.series(self.today,7),[[5760,17,66],[7195,19,None]])
        self.assertFalse(self.m.history)

    def test_first_week_then_older_without_mqtt(self):
        seen=[]
        def read(page,kind,day,deadline):
            seen.append(day)
            if day==self.today-timedelta(days=7):
                b.sync.wake.set()
            return {datetime.combine(day,datetime.min.time(),tzinfo=b.TZ):20}
        with patch.object(b,"login") as login,patch.object(b,"navigate",return_value=True),patch.object(
                self.m,"read_archive",side_effect=read),patch.object(b,"send") as send:
            self.job.run(self.main,(self.m,),300)
            self.assertEqual(seen[::2],[self.today-timedelta(days=n) for n in range(2,8)])
            self.assertEqual(len(self.db.series(self.today,7)),5)
            self.assertEqual(len(self.db.series(self.today,30)),6)
            self.assertIn("onderbroken",self.m.backfill)
            self.assertEqual(self.m.coverage,[5,5])
            self.assertTrue(login.call_args.kwargs["existing_only"])
            send.assert_not_called()

    def test_finished_days_skipped(self):
        lo,hi=self.db.bounds(self.day,1)
        points=dict.fromkeys(range(lo,hi,300000),20)
        self.db.write({"a":{"temperature":points}})
        with patch.object(b,"login"),patch.object(b,"navigate",return_value=True),patch.object(
                self.m,"read_archive",return_value={}) as read:
            self.job.step(self.main,(self.m,),self.today,float("inf"))
            self.assertEqual(read.call_count,1)
            self.assertEqual(read.call_args.args[1],"humidity")

    def test_retry_before_live_sync(self):
        clock=[100.]
        delays=[]
        def wait(seconds):
            delays.append(seconds)
            clock[0]+=seconds
            return False
        with patch.object(b.time,"monotonic",side_effect=lambda:clock[0]),patch.object(
                b.sync.wake,"wait",side_effect=wait),patch.object(b,"login"),patch.object(
                b,"navigate",return_value=False):
            self.job.idle(self.main,(self.m,),300)
            self.assertEqual(delays,[15,45])
            self.assertEqual(self.main.context.new_page.call_count,3)
            self.assertIn("Vorige dag openen mislukt",self.m.backfill)
            clock[0]+=301
            self.job.run(self.main,(self.m,),300)
            self.assertEqual(self.main.context.new_page.call_count,4)
        self.assertEqual(self.db.series(self.today,7),[])

    def test_archive_owns_reader_beyond_live_interval(self):
        clock=[100.]
        b.sync.phase="ready"
        def read(page,kind,day,deadline):
            clock[0]+=160
            self.assertTrue(b.sync.snapshot()["archiving"])
            self.assertEqual(b.sync.request(),409)
            self.assertFalse(b.sync.wake.is_set())
            return {datetime.combine(day,datetime.min.time(),tzinfo=b.TZ):20}
        with patch.object(b.time,"monotonic",side_effect=lambda:clock[0]),patch.object(
                b,"login"),patch.object(b,"navigate",return_value=True),patch.object(
                self.db,"missing",side_effect=lambda day:b.FIELDS if (self.today-day).days<=3 else []),patch.object(
                self.m,"read_archive",side_effect=read) as scan:
            self.job.idle(self.main,(self.m,),300)
        self.assertEqual(scan.call_count,4)
        self.assertEqual(len(self.db.series(self.today,7)),2)
        self.assertEqual(self.job.offset,30)
        self.main.context.new_page.return_value.close.assert_called_once()
        self.assertFalse(b.sync.snapshot()["archiving"])
        self.assertEqual(b.sync.request(),202)

    def test_archive_releases_reader_after_error(self):
        b.sync.phase="ready"
        with patch.object(self.job,"run",side_effect=RuntimeError),self.assertRaises(RuntimeError):
            self.job.idle(self.main,(self.m,),300)
        self.assertFalse(b.sync.snapshot()["archiving"])
        self.assertEqual(b.sync.request(),202)

    def test_already_queued_refresh_precedes_archive(self):
        b.sync.phase="ready"
        self.assertEqual(b.sync.request(),202)
        with patch.object(self.job,"run") as run:
            self.job.idle(self.main,(self.m,),300)
            run.assert_not_called()
        self.assertTrue(b.sync.begin())

    def test_interrupted_retry_wait(self):
        with patch.object(b.sync.wake,"wait",return_value=True) as wait,patch.object(
                b,"login"),patch.object(b,"navigate",return_value=False):
            self.job.idle(self.main,(self.m,),300)
            wait.assert_called_once()
            self.assertEqual(self.main.context.new_page.call_count,1)

    def test_archive_login_cooldown(self):
        with patch.object(b,"login",side_effect=b.LoginError),patch.object(b.sync.wake,"wait") as wait:
            self.job.idle(self.main,(self.m,),300)
            wait.assert_not_called()
            self.assertIn("Archiefsessie",self.m.backfill)

    def test_stop_after_thirty_days(self):
        with patch.object(self.db,"missing",return_value=[]) as missing:
            self.job.run(self.main,(self.m,),300)
            self.assertEqual(missing.call_args.args[0],self.today-timedelta(days=29))
            self.main.context.new_page.assert_not_called()
            self.assertEqual(self.m.backfill,"Historie gecontroleerd")

    def test_manual_interrupt(self):
        b.sync.wake.set()
        self.job.run(self.main,(self.m,),300)
        self.main.context.new_page.assert_not_called()
        self.assertEqual(self.job.offset,2)

    def test_chunks(self):
        page=Mock()
        chart=page.frame_locator.return_value.locator.return_value
        chart.evaluate.return_value=["za 19 dec. 09:25 20,0°","Gisteren 09:20 22°"]
        points=self.m.read_archive(page,"temperature",self.day,float("inf"))
        self.assertEqual(list(points.values()),[20])
        self.assertEqual(chart.evaluate.call_count,20)
        b.sync.wake.set()
        with self.assertRaises(InterruptedError):
            self.m.read_archive(page,"temperature",self.day,float("inf"))

    def test_browser_archive_in_dashboard_context(self):
        with b.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
            page=b.open_dashboard(browser)
            page.context.route("**/*",lambda route:route.fulfill(
                content_type="text/html",body='<div id="homeSelect">Home</div><iframe src="/thermohygrometer_test.html"></iframe>'
                if route.request.url==b.URL else "<p>Chart</p>"))
            page.goto(b.URL)
            page.evaluate("localStorage.setItem('test','shared')")
            with patch.object(b,"navigate",return_value=True),patch.object(self.m,"read_archive",
                    return_value={datetime.combine(self.day,datetime.min.time(),tzinfo=b.TZ):20}):
                self.job.step(page,(self.m,),self.today,float("inf"))
            self.assertEqual(self.job.page.evaluate("localStorage.getItem('test')"),"shared")
            self.assertEqual(len(page.context.pages),2)
            self.assertEqual(self.job.offset,3)
            self.job.close()
            self.assertFalse(page.is_closed())
            browser.close()

    def test_empty_retry_and_success(self):
        points={datetime.combine(self.day,datetime.min.time(),tzinfo=b.TZ):20}
        with patch.object(b,"login"),patch.object(b,"navigate",return_value=True),patch.object(
                self.m,"read_archive",side_effect=[{},points,points]) as read:
            self.job.step(self.main,(self.m,),self.today,float("inf"))
            self.assertEqual(self.job.offset,2)
            self.job.step(self.main,(self.m,),self.today,float("inf"))
            self.assertEqual(self.job.offset,3)
            self.assertEqual(read.call_count,3)
            self.job.update_coverage(self.m,self.today)
            self.assertEqual(self.m.coverage,[1,1])
            self.assertFalse(self.m.archive_note)
            self.main.context.new_page.return_value.bring_to_front.assert_called()

    def test_empty_retry_bounded(self):
        with patch.object(b,"login"),patch.object(b,"navigate",return_value=True),patch.object(
                self.m,"read_archive",return_value={}) as read:
            for _ in range(3):
                self.job.step(self.main,(self.m,),self.today,float("inf"))
            self.assertEqual(self.job.offset,3)
            self.assertEqual(read.call_count,4)
            self.job.update_coverage(self.m,self.today)
            self.assertEqual(self.m.coverage,[0,0])

    def test_wrong_date(self):
        page=Mock()
        chart=page.frame_locator.return_value.locator.return_value
        chart.evaluate.return_value=["Yesterday 14:25 20.3°"]
        self.assertFalse(self.m.read_archive(page,"temperature",self.day,float("inf")))
        self.assertIn("20-12",self.m.scan_note)
        self.assertTrue(b.dated_label("Sat, Dec 19th, 2026",self.day))

    def test_browser_previous(self):
        with b.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path="/usr/bin/chromium")
            page=browser.new_page()
            page.set_content("""<div style="width:300px;display:flex;justify-content:space-between">
              <button onclick="document.querySelector('span').textContent='vr 18 dec.'">‹</button>
              <span>za 19 dec.</span><button>›</button></div>""")
            self.assertTrue(b.navigate(page,older=True))
            self.assertEqual(page.locator("span").inner_text(),"vr 18 dec.")
            browser.close()
