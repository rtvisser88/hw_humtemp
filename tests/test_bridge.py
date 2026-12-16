import json, tempfile, unittest, sys
from unittest.mock import patch, Mock
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"climate_bridge"))
import bridge as b

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b.ROOT=Path(tmp.name)
        b.cfg=b.settings(dict(hw_user='test',hw_password='test',device_name="Test <&>",mqtt_base="house/a",discovery_prefix="ha"))
        b.legacy={}
        b.TZ=ZoneInfo('Europe/Amsterdam')
        b.MAX_AGE=5400
        b.INTERVAL=300
        b.prepare('abcdef012345')

    def test_select(self):
        self.assertEqual(b.select_meter({'x':1},''),'x')
        with self.assertRaises(ValueError):
            b.select_meter({'a':1,'b':2},'')
        with self.assertRaises(ValueError):
            b.settings(dict(hw_user='a',hw_password='b',mqtt_base='a/#'))

    def test_dates(self):
        n=datetime(2026,12,16,0,14,tzinfo=b.TZ)
        t=n-timedelta(minutes=59)
        points=b.parse_points(['Gisteren 23:15 19,9°','Today 00:20 22°'],'temperature',t.date(),True,n)
        self.assertEqual(points,{t:19.9})
        self.assertIsNone(b.best_pair(points,{n:66},n))
        self.assertEqual(b.best_pair(points,{t:66},n),(t,19.9,66))
        self.assertIsNone(b.best_pair(points,{t:66},n+timedelta(hours=1)))
        labels=[f'Yesterday {i//60:02}:{i%60:02} 60%' for i in range(0,1440,5)]
        self.assertEqual(len(b.parse_points(labels,'humidity',t.date(),True,n)),288)

    def test_mqtt(self):
        b.cfg['publish']=True
        t=datetime.now(b.TZ)-timedelta(seconds=10)
        with patch.object(b,'send') as send, patch.object(b.time,'sleep'):
            b.publish(t,19,66)
            b.save_history(t.date(),{t:19},{t:66})
            for call in (send.call_args_list[0],send.call_args_list[2]):
                topic,data,*_=call.args[0][0]
                self.assertTrue(topic.startswith('ha/sensor/'))
                self.assertEqual(json.loads(data)['device']['name'],'Test <&>')
            self.assertEqual(send.call_args.args[0][-1][1],'2')
            b.save_history(t.date()+timedelta(days=2),{}, {})
            self.assertFalse(b.history)

    def test_ingress(self):
        x=Mock()
        x.client_address=('172.30.32.2',10000)
        b.GraphHandler.do_GET(x)
        data=x.wfile.write.call_args.args[0]
        self.assertIn(b'Test &lt;&amp;&gt;',data)
        self.assertIn(b'data:image/png',data)
        x.client_address=('192.168.1.1',99)
        b.GraphHandler.do_GET(x)
        x.send_error.assert_called_once_with(403)

    def test_profile(self):
        import base64
        m=dict(id='abcdef012345',base='house/a',entity='sensor.study_history',name='Study',
               uids={k:'prior_'+k for k in b.FIELDS},topics={k:'sensor/prior_'+k+'/config' for k in b.FIELDS})
        b.legacy=m
        with patch.object(Path,'is_file',return_value=True):
            token=b.transfer_code()
        data=b.parse_profile(token)
        self.assertEqual(data['uids'],m['uids'])
        self.assertEqual(data['topics'],m['topics'])
        self.assertNotIn('password',base64.urlsafe_b64decode(token).decode())
        with self.assertRaises(ValueError):
            b.parse_profile('invalid')
        self.assertEqual(b.dashboard_text().count(b.entity),2)
        b.legacy=data
        b.prepare(m['id'])
        with patch.object(b,'send') as send,patch.object(b.time,'sleep'):
            b.publish(datetime.now(b.TZ),20,60)
            self.assertEqual(send.call_args_list[0].args[0][0][0],'ha/sensor/prior_temperature/config')

    def test_provider(self):
        t=datetime(2026,12,16,0,14,tzinfo=b.TZ)
        self.assertEqual(list(b.parse_points(['Gisteren 09:10 20,3°'],'temperature',t.date()-timedelta(days=1),True,t).values()),[20.3])
