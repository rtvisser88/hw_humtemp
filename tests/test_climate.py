"""Synthetic fixtures only. No account, broker, network or filesystem outside temp."""
import csv
import io
import json
import math
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"climate_bridge"))
import bridge as b
import climate as c

METER = "000000123456"
ROOM = dict(volume_m3=22.75, target_pct=55)


class Calculation(unittest.TestCase):
    def test_reference(self):
        absolute, dew, mass, remove, delta = c.instant(19.9,66,ROOM)
        for value, expected in zip((absolute,dew,mass,remove,delta),(11.31,13.36,257.39,42.90,11)):
            self.assertAlmostEqual(value,expected,delta=0.02)

    def test_saturated(self):
        for t in [-45,-20,0,20,60]:
            self.assertAlmostEqual(c.instant(t,100,{})[1],t)

    def test_no_negative_removal(self):
        self.assertEqual(c.instant(20,40,ROOM)[3:],(0,-15))

    def test_dry(self):
        self.assertEqual(c.instant(20,0,ROOM),(0,None,0,0,-55))

    def test_single_setting(self):
        self.assertEqual(c.enabled({"target_pct":45})[5:8],[False,False,True])
        self.assertEqual(c.enabled({"volume_m3":20})[5:8],[True,False,False])

    def test_no_extrapolation(self):
        for t in [-46,61,None]:
            self.assertEqual(c.instant(t,60,ROOM),(None,None,None,None,5))

    def test_no_humidity(self):
        self.assertEqual(c.instant(20,None,ROOM),(None,)*5)

    def test_bands(self):
        self.assertEqual([c.comfort(h,{}) for h in [None,29,30,39,40,60,61,70,71]],
                         [None,0,1,1,2,2,3,3,4])

    def test_custom_comfort(self):
        room = dict(comfort_min=45,comfort_max=65)
        self.assertEqual([c.comfort(h,room) for h in [42,45,65,68]],[1,2,2,3])

    def test_regression(self):
        rows = [(i*300000, 20+i/12, 60-i/4) for i in range(13)]
        data = list(c.derive(rows,ROOM))
        self.assertEqual(data[5][-1][2:5],[None]*3)
        self.assertAlmostEqual(data[-1][-1][2],1)
        self.assertAlmostEqual(data[-1][-1][3],-3)
        self.assertTrue(math.isfinite(data[-1][-1][4]))

    def test_expire_old_outlier(self):
        rows = [(0,80,40)]+[(i*300000,20,40) for i in range(1,14)]
        self.assertAlmostEqual(list(c.derive(rows,{}))[-1][-1][2],0)

    def test_missing_channel(self):
        rows = [(i*300000,20,50 if i<6 else None) for i in range(7)]
        self.assertEqual(c.rounded(list(c.derive(rows,{}))[-1][-1][2:5]),[0,None,None])

    def test_gap_resets(self):
        rows = [(i*300000,20,40) for i in [0,1,2,3,4,5,6,11]]
        self.assertEqual(list(c.derive(rows,{}))[-1][-1][2:5],[None]*3)

    def test_invalid_sample(self):
        for x in [True,"=1+1",math.nan,math.inf,-100,101]:
            self.assertEqual(next(c.derive([(1,x,x)],ROOM))[-1],[None]*9)

    def test_valid_rooms(self):
        r=c.rooms([dict(device_id="ABCD12345678",volume_m3=23,target_pct=None)])
        self.assertEqual(r,{"abcd12345678":{"volume_m3":23}})


def invalid_options(raw):
    def test(self):
        with self.assertRaises(ValueError):
            b.settings(dict(hw_user="demo", hw_password="demo",rooms=raw))
    return test


for label,value in dict(mapping={}, string="bad", duplicate=[dict(device_id=METER)]*2,
                        unknown=[dict(device_id=METER,secret=1)], bad_id=[dict(device_id="../../")],
                        count=[{}]*101, missing_id=[{}], entry=[None]).items():
    setattr(Calculation,"test_reject_"+label,invalid_options(value))

for label,value in dict(zero=dict(volume_m3=0), infinity=dict(volume_m3=math.inf),
                        large=dict(volume_m3=100001), negative=dict(target_pct=-1),
                        upper=dict(target_pct=101), bool_value=dict(target_pct=True),
                        expression=dict(target_pct="=1+1"), invalid=dict(comfort_min=63),
                        limits=dict(comfort_min=55,comfort_max=55), not_number=dict(volume_m3=math.nan)).items():
    setattr(Calculation,"test_reject_"+label,invalid_options([dict(device_id=METER,**value)]))


class Integration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        options=b.settings(dict(hw_user="test",hw_password="test",publish=True,
                                mqtt_user="test",mqtt_password="test",rooms=[dict(device_id=METER,**ROOM)]))
        self.enterContext(patch.multiple(b,create=True,ROOT=Path(tmp.name),TZ=b.ZoneInfo("Europe/Amsterdam"),
                                        cfg=options,legacy={},active=(),MAX_AGE=5400,INTERVAL=300))
        self.m=b.Meter(METER,True)
        b.active=(self.m,)
        self.now=datetime.now(b.TZ).replace(microsecond=0)
        self.send=self.enterContext(patch.object(b,"send"))
        self.enterContext(patch.object(b.time,"sleep"))

    def test_topics_and_discovery(self):
        self.m.publish(self.now,19.9,66)
        configs=[json.loads(x[1]) for x in self.send.call_args_list[0].args[0]]
        self.assertEqual(len({x["unique_id"] for x in configs}),14)
        self.assertEqual(configs[0]["state_topic"],self.m.base+"/state")
        self.assertEqual(configs[-1]["state_topic"],self.m.base+"/climate")
        payload=self.send.call_args.args[0]
        self.assertTrue(all(not msg[3] for msg in payload))
        self.assertEqual(json.loads(payload[0][1])["comfort"],"Vochtig")
        self.assertEqual(json.loads(payload[0][1])["target_delta"],11)
        self.assertEqual(set(json.loads(payload[-1][1])),{"temperature","humidity","meettijd"})

    def test_same_suffix_isolated(self):
        second=b.Meter("ffffff123456",False)
        self.assertEqual(second.room,{})
        a,_=self.m.climate_messages((self.now,20,55))
        d,s=second.climate_messages((self.now,20,55))
        self.assertFalse({x[0] for x in a}&{x[0] for x in d})
        self.assertEqual(len(d),9)
        self.assertNotIn("remove_ml",json.loads(s[1]))

    def test_options_removed_on_restart(self):
        self.m.publish(self.now,20,66)
        b.cfg["rooms"]=[]
        m=b.Meter(METER,True)
        m.publish(self.now,19,66)
        removed=[x for x in self.send.call_args_list[-2].args[0] if not x[1]]
        self.assertEqual(len(removed),3)
        self.assertTrue(all(x[3] for x in removed))
        self.assertNotIn("target_delta",m.previous_fields)

    def test_stale_status_only(self):
        self.m.latest_pair=(self.now-timedelta(hours=2),19,65)
        self.m.report(({},{}),self.now.date())
        value=json.loads(self.send.call_args.args[0][0][1])
        self.assertEqual(value["status"],"Verouderd")
        self.assertGreaterEqual(value["age"],120)
        self.assertNotIn("dew_point",value)

    def test_future_rejected(self):
        with self.assertRaises(ValueError):
            self.m.climate_messages((self.now+timedelta(days=1),23,60))

    def test_new_topics_do_not_add_meter_id(self):
        conf, _ = self.m.climate_messages((self.now,20,50))
        for topic, encoded, *_ in conf:
            self.assertNotIn(METER, topic)
            self.assertNotIn(METER, json.loads(encoded)["unique_id"])

    def test_corrupt_extra_history(self):
        self.m.history = {"old":None,"today":{"humidity":None,"temperature":{"bad":25}}}
        _, msg = self.m.climate_messages((self.now,20,60))
        data = json.loads(msg[1])
        self.assertIsNone(data["temperature_trend"])
        self.assertAlmostEqual(data["absolute_humidity"],10.35,delta=0.02)

    def test_age_and_timestamp(self):
        t=self.now-timedelta(minutes=21)
        _, msg=self.m.climate_messages((t,19,50))
        data=json.loads(msg[1])
        self.assertEqual(data["last_sample"],t.isoformat())
        self.assertEqual(data["age"],21)
        self.assertEqual(data["status"],"Actueel")

    def test_midnight_and_history(self):
        then=datetime(2026,1,1,tzinfo=b.TZ)
        stamps=[str(int((then+timedelta(minutes=i*5)).timestamp()*1000)) for i in range(-12,1)]
        m=self.m
        m.history={"test":{"temperature":dict.fromkeys(stamps,20),"humidity":dict.fromkeys(stamps,65)}}
        m.archive.write(m.history)
        day=m.archive.derived(then.date(),1,ROOM)
        self.assertEqual(len(day),1)
        self.assertEqual(day[0][3:6],[0,0,0])
        _,data=c.messages(m,"ha",600,5400,then,(then,20,65))
        self.assertEqual(data["humidity_trend"],0)

    def test_average_after_conversion(self):
        day=self.now.date()
        start=self.m.archive.bounds(day,1)[0]
        self.m.archive.write({"d":{"temperature":{start:10,start+300000:30},
                                   "humidity":{start:60,start+300000:60}}})
        for n in (7,30,365):
            row=self.m.archive.derived(day,n,ROOM)[0]
            self.assertEqual(row[0],n-1)
            expected=sum(c.instant(t,60,ROOM)[0] for t in (10,30))/2
            self.assertAlmostEqual(row[1],expected,places=2)
            self.assertNotEqual(row[1],round(c.instant(20,60,ROOM)[0],2))

    def test_extended_csv_ingress(self):
        day=self.now.date()
        start=self.m.archive.bounds(day,1)[0]
        with closing(sqlite3.connect(self.m.archive.path)) as db,db:
            db.execute("INSERT INTO samples VALUES(?,?,?)",(start,"=bad",55))
        req=Mock(path=f"/?end={day}&period=1&csv={self.m.export_id}-all",client_address=("172.30.32.2",1))
        b.GraphHandler.do_GET(req)
        text=req.wfile.write.call_args.args[0].decode("utf-8-sig")
        self.assertNotIn("=bad",text)
        header,row=list(csv.reader(io.StringIO(text),delimiter=";"))
        self.assertEqual(len(header),12)
        self.assertEqual(row[1:4],["","55,0",""])
        self.assertEqual(row[-1],"Comfortabel")

    def test_no_extended_csv_for_unknown_meter(self):
        req=Mock(path="/?end=2025-01-01&period=1&csv=bad-all",client_address=("172.30.32.2",1))
        b.GraphHandler.do_GET(req)
        req.send_error.assert_called_once_with(404)
