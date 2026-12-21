"""Offline contract checks. All credentials, hosts and measurements are synthetic."""
import base64
import csv
import io
import json
import os
import sqlite3
import ssl
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "climate_bridge"))
import bridge as b

METER_ID = "abcdef123456"
OPTIONS = dict(hw_user="demo@example.invalid", hw_password="fake-account-value",
               mqtt_user="fake-publisher", mqtt_password="fake-mqtt-value",
               device_name="Ruimte X", publish=True, device_id=METER_ID)
PROFILE = dict(id=METER_ID, name="Test", base="old/room", entity="sensor.existing",
               uids=dict(temperature="old_temp", humidity="old_hum"),
               topics=dict(temperature="sensor/t/config", humidity="sensor/h/config"))


def encode(obj):
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode()


class Settings(unittest.TestCase):
    def test_existing_defaults(self):
        opts = b.settings(dict(hw_user="test", hw_password="test"))
        self.assertEqual(opts, dict(b.DEFAULTS, hw_user="test", hw_password="test"))

    def test_legacy_profile(self):
        self.assertEqual(b.parse_profile(encode(PROFILE)), PROFILE)

    def test_tls_verification(self):
        self.check_transport(True)

    def test_internal_transport(self):
        self.check_transport(False)

    def check_transport(self, tls):
        b.cfg = b.settings(dict(OPTIONS, mqtt_tls=tls))
        package = MagicMock()
        with patch.dict(sys.modules, {"paho":package,"paho.mqtt":package.mqtt,
                                      "paho.mqtt.publish":package.mqtt.publish}):
            b.send([("test/topic","demo",1,False)])
        args = package.mqtt.publish.multiple.call_args.kwargs
        self.assertEqual(args["hostname"], "core-mosquitto")
        self.assertEqual(args["tls"], {"cert_reqs":ssl.CERT_REQUIRED} if tls else None)

    def test_redirect_between_fields(self):
        page = MagicMock()
        type(page).url = unittest.mock.PropertyMock(side_effect=[b.URL,"https://other.invalid/"])
        with self.assertRaises(b.LoginError):
            b.login(page, OPTIONS)
        self.assertEqual(page.locator.return_value.first.fill.call_count, 1)
        self.assertNotIn(OPTIONS["hw_password"], str(page.mock_calls))

    def test_login_submit(self):
        self.login_flow(True)

    def test_login_enter(self):
        self.login_flow(False)

    def login_flow(self, submit):
        page = MagicMock(url=b.URL)
        button = page.locator.return_value.first
        button.count.return_value = int(submit)
        page.get_by_text.return_value.first.count.return_value = 0
        page.get_by_text.return_value.all.return_value = [Mock()]
        b.login(page, OPTIONS)
        self.assertEqual(button.click.called, submit)
        self.assertEqual(button.press.called, not submit)

    def test_login_unconfirmed(self):
        page = MagicMock(url=b.URL)
        page.locator.return_value.wait_for.side_effect = TimeoutError()
        with self.assertRaises(b.LoginError):
            b.login(page, OPTIONS)

    def test_login_existing_session(self):
        page = MagicMock(url=b.URL)
        page.locator.return_value.first.is_visible.return_value = False
        b.login(page, OPTIONS)
        page.locator.return_value.first.fill.assert_not_called()


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b.ROOT = Path(tmp.name)
        b.TZ = b.ZoneInfo("Europe/Amsterdam")
        b.cfg = b.settings(OPTIONS)
        b.legacy = {}
        b.INTERVAL = 300
        b.MAX_AGE = 5400
        self.m = b.Meter(METER_ID, True)
        self.enterContext(patch.object(b, "active", (self.m,)))
        self.now = datetime.now(b.TZ).replace(microsecond=0)

    def test_recent_previous_day_filters_label_and_range(self):
        day = self.now.date() - timedelta(days=1)
        page = Mock()
        chart = page.frame_locator.return_value.locator.return_value
        chart.bounding_box.return_value = {"width": 800, "height": 400}
        chart.first.evaluate.side_effect = ["Today 00:00 15°", "Gisteren 23:50 81°"] + ["Yesterday 23:55 19,9°C"] * 18
        points = self.m.read_recent(page, "temperature", day, True)
        self.assertEqual([(t.date(), t.hour, t.minute, v) for t,v in points.items()], [(day,23,55,19.9)])

    def test_recent_today_hidden_tooltips(self):
        page = Mock()
        chart = page.frame_locator.return_value.locator.return_value
        chart.bounding_box.return_value = {"width": 480, "height": 240}
        chart.first.count.return_value = 0
        self.assertEqual(self.m.read_recent(page, "humidity", self.now.date()), {})
        chart.first.evaluate.assert_not_called()

    def test_yesterday_full_day_both_channels(self):
        day = datetime(2024,1,16).date()
        clock = self.enterContext(patch.object(b, "datetime", wraps=datetime))
        clock.now.return_value = datetime(2024,1,17,12,tzinfo=b.TZ)
        page = Mock()
        chart = page.frame_locator.return_value.locator.return_value
        for kind, label, value in (("temperature","19,9°",19.9),("humidity","66%",66)):
            chart.evaluate.return_value = [f"Gisteren {i//60:02}:{i%60:02} {label}" for i in range(0,1440,5)]
            points = self.m.read_day(page, kind, day, True)
            self.assertEqual(len(points), 288)
            self.assertEqual(set(points.values()), {value})
            self.assertEqual(max(points).strftime("%H:%M"), "23:55")

    def request(self, path="/", ip="172.30.32.2"):
        req = Mock(path=path, client_address=(ip,1))
        b.GraphHandler.do_GET(req)
        return req

    def test_private_logs(self):
        buf = io.StringIO()
        with redirect_stdout(buf), patch.object(b.Meter, "publish"), patch.object(b, "send"):
            self.m.report(({self.now: 19.87}, {self.now: 66.61}), self.now.date())
        self.assertIn("MQTT verzonden",buf.getvalue())
        for value in ["19.87","66.61",METER_ID[-6:],self.m.name,self.m.entity,self.now.isoformat()]:
            self.assertNotIn(value,buf.getvalue())

    def test_exception_text_hidden(self):
        buf = io.StringIO()
        with redirect_stdout(buf), patch.object(b, "send",side_effect=ConnectionError(OPTIONS["mqtt_password"])):
            self.m.report(({self.now: 20}, {self.now: 65}), self.now.date())
        self.assertIn("ConnectionError",buf.getvalue())
        self.assertNotIn(OPTIONS["mqtt_password"],buf.getvalue())

    def test_nonce_changes_and_matches(self):
        policies = []
        for _ in range(2):
            r = self.request()
            headers = dict(c.args for c in r.send_header.call_args_list)
            policy = headers["Content-Security-Policy"]
            policies.append(policy)
            self.assertNotIn("unsafe-inline",policy)
            nonce = policy.split("nonce-")[1].split("'")[0]
            self.assertEqual(r.wfile.write.call_args.args[0].decode().count('nonce="'+nonce+'"'),2)
        self.assertNotEqual(*policies)

    def test_malformed_database_is_preserved(self):
        self.m.archive.path.write_bytes(b"damaged database fixture")
        old = self.m.archive.path.read_bytes()
        m = b.Meter(METER_ID, True)
        self.assertFalse(m.archive_save())
        self.assertEqual(m.archive.path.read_bytes(),old)
        self.assertIsNotNone(m.finish({self.now:21},{self.now:65},self.now.date()))

    def test_bad_archive_web_response(self):
        with patch.object(self.m.archive,"series",side_effect=sqlite3.DatabaseError):
            self.request("/?end=2025-01-01&period=1").send_error.assert_called_once_with(503)

    def test_numeric_csv_only(self):
        with closing(sqlite3.connect(self.m.archive.path)) as db, db:
            db.execute("INSERT INTO samples VALUES(?,?,?)",(int(self.now.timestamp()*1000),"invalid",61))
        data = self.m.archive.export(self.now.date(),1).decode("utf-8-sig")
        self.assertNotIn("invalid",data)
        self.assertEqual(list(csv.reader(io.StringIO(data),delimiter=";"))[1][1:],["","61,0"])

    @unittest.skipUnless(os.name=="posix","Linux app permissions")
    def test_permissions_upgrade(self):
        self.m.cache.chmod(0o755)
        self.m.archive.path.chmod(0o644)
        m = b.Meter(METER_ID,True)
        self.assertEqual(m.cache.stat().st_mode & 0o777,0o700)
        self.assertEqual(m.archive.path.stat().st_mode & 0o777,0o600)

    @unittest.skipUnless(os.name=="posix","Linux app permissions")
    def test_symbolic_link_ignored(self):
        dest=b.ROOT/"other"
        dest.write_text("unchanged")
        (self.m.cache/"klimaat-link").symlink_to(dest)
        with self.assertRaises(OSError):
            b.Meter(METER_ID,True)
        self.assertEqual(dest.read_text(),"unchanged")

    def test_upgrade_020_archive_and_mqtt(self):
        # Recreate 0.2.0 schema, cache and existing MQTT discovery identifiers.
        self.m.archive.path.unlink()
        past = self.now - timedelta(days=40)
        with closing(sqlite3.connect(self.m.archive.path)) as db, db:
            db.execute("CREATE TABLE samples(stamp INTEGER PRIMARY KEY,temperature REAL,humidity REAL)")
            db.execute("INSERT INTO samples VALUES(?,?,?)",(int(past.timestamp()*1000),17,62))
        self.m.latest_file.write_text(json.dumps([self.now.isoformat(),21,60]))
        b.legacy = PROFILE
        m = b.Meter(METER_ID,True)
        self.assertEqual(m.archive.series(past.date(),1)[0][1:],[17,62])
        self.assertEqual(m.archive.series(self.now.date(),1)[0][1:],[21,60])
        with patch.object(b,"send") as send,patch.object(b.time,"sleep"):
            m.publish(*m.latest_pair)
        self.assertEqual(send.call_args_list[0].args[0][0][0],"homeassistant/sensor/t/config")
        self.assertEqual(send.call_args.args[0][-1][0],"old/room/state")
        with closing(sqlite3.connect(m.archive.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM samples").fetchone()[0],2)


def case(cls, name, fn, *args):
    def check(self):
        fn(self, *args)
    setattr(cls, "test_"+name, check)


def invalid_setting(self, field, value):
    with self.assertRaises(ValueError):
        b.settings(dict(OPTIONS, **{field:value}))


for key, value in dict(hw_user="", hw_password="", mqtt_user="", mqtt_password="",
        device_id="short", device_name=" ", mqtt_host=" ", mqtt_base="bad topic",
        discovery_prefix="", history_entity="light.room").items():
    case(Settings,"invalid_"+key,invalid_setting,key,value)
for key, low, high in [("interval_seconds",300,3600),("max_age_minutes",10,360),
                       ("scan_minutes",5,180),("mqtt_port",1,65535)]:
    case(Settings,key+"_low",invalid_setting,key,low-1)
    case(Settings,key+"_high",invalid_setting,key,high+1)


def profile(self, field, value):
    with self.assertRaises(ValueError):
        b.parse_profile(encode(dict(PROFILE, **{field:value})))


for name, value in dict(id="not-an-id", base=" ", entity="other.abc", name=None,
        uids=dict(temperature="same",humidity="same"),
        topics=dict(temperature="sensor/a/config",humidity="sensor/a/config")).items():
    case(Settings,"profile_"+name,profile,name,value)


def origin(self, url):
    page = MagicMock(url=url)
    with self.assertRaises(b.LoginError):
        b.login(page,OPTIONS)
    page.locator.return_value.first.fill.assert_not_called()


for name, url in dict(http="http://hwenergy.app/", other="https://other.invalid/",
                      blank="about:blank",port="https://hwenergy.app:8443/").items():
    case(Settings,"origin_"+name,origin,url)


def warning(self, host, tls, publish, expected):
    buf=io.StringIO()
    with redirect_stdout(buf):
        b.warn_transport(dict(OPTIONS,mqtt_host=host,mqtt_tls=tls,publish=publish))
    self.assertEqual(bool(buf.getvalue()), expected)
    self.assertNotIn(host,buf.getvalue())


for name, args in dict(internal=("core-mosquitto",False,True,False),
        disabled=("other.invalid",False,False,False),tls=("other.invalid",True,True,False),
        external=("other.invalid",False,True,True)).items():
    case(Settings,"transport_"+name,warning,*args)


def invalid_query(self, query):
    self.request("/?"+query).send_error.assert_called_once_with(400)


for name, query in dict(extra="end=2025-01-01&period=1&extra=1",
        repeated="end=2025-01-01&period=1&period=7",missing="end=2025-01-01",
        empty="period=",compact="end=20250101&period=1",zero="period=0&end=2025-01-01",
        unsupported="period=31&end=2025-01-01",future="period=1&end=2099-12-31",
        epoch="period=7&end=1969-12-31",invalid="period=7&end=2025-02-29",
        too_many="a=1&b=2&c=3&d=4",unknown="option=bad").items():
    case(Local,"query_"+name,invalid_query,query)


def ingress(self,path):
    req=self.request(path,"192.0.2.1")
    req.send_error.assert_called_once_with(403)
    req.wfile.write.assert_not_called()


def response(self,path):
    req=self.request(path.replace("TOKEN",self.m.export_id))
    req.send_response.assert_called_once_with(200)
    headers=dict(c.args for c in req.send_header.call_args_list)
    self.assertEqual(headers["Cache-Control"],"no-store")
    self.assertEqual(headers["Referrer-Policy"],"no-referrer")
    self.assertEqual(headers["X-Content-Type-Options"],"nosniff")
    body=req.wfile.write.call_args.args[0]
    for key in ("hw_user","hw_password","mqtt_user","mqtt_password"):
        self.assertNotIn(OPTIONS[key].encode(),body)


for name,path in dict(home="/",live="/?data",day="/?period=1&end=2025-01-01",
        week="/?period=7&end=2025-01-01",month="/?period=30&end=2025-01-01",
        year="/?period=365&end=2025-01-01",csv="/?period=1&end=2025-01-01&csv=TOKEN").items():
    case(Local,"ingress_"+name,ingress,path)
    case(Local,"private_"+name,response,path)


class Startup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.options = root / "options.json"
        self.options.write_text(json.dumps(OPTIONS))
        def local_path(value):
            if str(value).startswith("/data"):
                return root / str(value).removeprefix("/data").lstrip("/")
            return root / "migration.json" if value=="migration.json" else Path(value)
        self.enterContext(patch.object(b, "Path", side_effect=local_path))
        self.enterContext(patch.object(os,"getuid",return_value=10001,create=True))
        self.enterContext(patch.object(os,"umask"))
        self.server = self.enterContext(patch.object(b,"start_server"))
        self.sleep = self.enterContext(patch.object(b.time,"sleep"))
        self.launch = self.enterContext(patch.object(b,"sync_playwright")).return_value.__enter__.return_value.chromium.launch
        self.login = self.enterContext(patch.object(b,"login",side_effect=b.LoginError))
        self.addCleanup(setattr,b,"legacy",{})

    def test_existing_settings_and_cooldown(self):
        with patch.dict(os.environ, {"SUPERVISOR_TOKEN":"fake-token"}):
            with self.assertRaises(SystemExit):
                b.main()
        self.server.assert_called_once()
        self.login.assert_called_once()
        self.sleep.assert_called_once_with(300)
        self.assertNotIn("SUPERVISOR_TOKEN", self.launch.call_args.kwargs["env"])
        self.assertEqual(json.loads(self.options.read_text()),OPTIONS)

    def test_profile_boot(self):
        self.options.write_text(json.dumps(dict(OPTIONS,migration_profile=encode(PROFILE))))
        with self.assertRaises(SystemExit):
            b.main()
        self.login.assert_called_once()
        self.assertEqual(b.cfg["history_entity"],PROFILE["entity"])
        self.assertEqual(b.primary_id(),METER_ID)

    def test_wrong_meter_stops_before_browser(self):
        self.options.write_text(json.dumps(dict(OPTIONS,migration_profile=encode(PROFILE),
                                                device_id="111111111111")))
        with self.assertRaises(SystemExit):
            b.main()
        self.launch.assert_not_called()

    def test_bad_options_private(self):
        self.options.write_text("invalid "+OPTIONS["hw_password"])
        with self.assertRaises(SystemExit) as exc:
            b.main()
        self.assertNotIn(OPTIONS["hw_password"],str(exc.exception))
        self.launch.assert_not_called()

    def test_disconnected_browser(self):
        self.login.side_effect=ConnectionError()
        self.launch.return_value.is_connected.return_value=False
        with self.assertRaises(SystemExit):
            b.main()
        self.sleep.assert_not_called()

    def test_wait_for_pair(self):
        self.login.side_effect=[b.WaitForPair(),b.LoginError()]
        self.enterContext(patch.object(b,"sync",b.SyncState()))
        wait = self.enterContext(patch.object(b.sync.wake,"wait"))
        with self.assertRaises(SystemExit):
            b.main()
        wait.assert_called_once_with(30)
        self.sleep.assert_called_once_with(300)
