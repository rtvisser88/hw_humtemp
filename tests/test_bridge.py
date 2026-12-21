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
        self.m = b.Meter('abcdef012345', True)
        b.active = (self.m,)

    def test_select(self):
        self.assertEqual(b.select_meters({'x':1},''),['x'])
        self.assertEqual(b.select_meters({'a':1,'b':2},''), [])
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
            self.m.publish(t,19,66)
            self.m.save_history(t.date(),{t:19},{t:66})
            for call in (send.call_args_list[0],send.call_args_list[2]):
                topic,data,*_=call.args[0][0]
                self.assertTrue(topic.startswith('ha/sensor/'))
                self.assertEqual(json.loads(data)['device']['name'],'Test <&>')
            self.assertEqual(send.call_args.args[0][-1][1],'2')
            self.m.save_history(t.date()+timedelta(days=2),{}, {})
            self.assertFalse(self.m.history)

    def test_ingress(self):
        x=Mock(path='/')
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
        self.m = b.Meter(m["id"], True)
        with patch.object(Path,'is_file',return_value=True):
            token=self.m.transfer_code()
        data=b.parse_profile(token)
        self.assertEqual(data['uids'],m['uids'])
        self.assertEqual(data['topics'],m['topics'])
        self.assertNotIn('password',base64.urlsafe_b64decode(token).decode())
        with self.assertRaises(ValueError):
            b.parse_profile('invalid')
        self.assertEqual(self.m.dashboard_text().count(self.m.entity),2)
        b.legacy=data
        self.m = b.Meter(m['id'], True)
        with patch.object(b,'send') as send,patch.object(b.time,'sleep'):
            self.m.publish(datetime.now(b.TZ),20,60)
            self.assertEqual(send.call_args_list[0].args[0][0][0],'ha/sensor/prior_temperature/config')

    def test_provider(self):
        t=datetime(2026,12,16,0,14,tzinfo=b.TZ)
        self.assertEqual(list(b.parse_points(['Gisteren 09:10 20,3°'],'temperature',t.date()-timedelta(days=1),True,t).values()),[20.3])

    def test_multiple(self):
        a, c = self.m.key, '000000012345'
        b.cfg.update(all_meters=True, publish=True, history_entity='sensor.keuken')
        self.assertEqual(b.primary_id(), a)
        page = Mock()
        page.locator.return_value.evaluate_all.return_value = [
            f'https://hwenergy.app/thermohygrometer_{key}_{kind}.html'
            for key in [c, a] for kind in b.FIELDS
        ] + ['thermohygrometer_123456abcdef_temperature.html']
        known = {}
        t = datetime.now(b.TZ).replace(microsecond=0)
        def read(m, page, kind, day, yesterday):
            value = (21 if m.key == a else 16) if kind == 'temperature' else 60
            return {t - timedelta(days=int(yesterday)): value}
        with patch.object(b.Meter,'read_recent',read), patch.object(b.Meter,'scan_day'), \
             patch.object(b,'navigate',return_value=True) as nav, patch.object(b,'send') as send, \
             patch.object(b.time,'sleep'):
            b.refresh(page,known,b.primary_id())
        self.assertEqual(nav.call_count,2)
        self.assertEqual(list(known),[a,c])
        self.assertEqual(b.primary_id(),a)
        self.assertEqual(known[a].entity,'sensor.keuken')
        self.assertNotEqual(known[a].entity,known[c].entity)
        messages = {topic:data for call in send.call_args_list for topic,data,*_ in call.args[0]}
        configs = [json.loads(v) for k,v in messages.items() if k.endswith('/config')]
        self.assertEqual(len({x['unique_id'] for x in configs}),24)
        for key, base, val in [(a,'house/a',21),(c,'climate_bridge_'+c,16)]:
            self.assertEqual(json.loads(messages[base+'/state'])['temperature'],val)
            self.assertEqual([x[1] for x in json.loads(messages[base+'/historie/data'])['temperature']],[val,val])
            self.assertEqual(b.Meter(key,key==a).latest_pair[1],val)
        x=Mock(path="/",client_address=('172.30.32.2',10000))
        b.GraphHandler.do_GET(x)
        html=x.wfile.write.call_args.args[0].decode()
        for meter in known.values():
            self.assertIn(meter.entity,html)

    def test_missing_pair_and_recovery(self):
        a,c = self.m.key,'000000123456'
        b.cfg.update(all_meters=True,publish=True,device_id=a)
        known={}
        t=datetime.now(b.TZ)
        def read(m,page,kind,day,yesterday):
            if m.key==a and kind=='humidity':
                raise TimeoutError
            return {t: 20 if kind=='temperature' else 60}
        with patch.object(b,'discover',return_value={a:{},c:{}}), patch.object(b.Meter,'read_recent',read), \
             patch.object(b.Meter,'scan_day'),patch.object(b,'navigate',return_value=False), \
             patch.object(b,'send') as send, patch.object(b.time,'sleep'):
            b.refresh(Mock(),known,a)
            topics=[msg[0] for call in send.call_args_list for msg in call.args[0]]
            self.assertIn('house/a/historie/data',topics)
            self.assertNotIn('house/a/state',topics)
            self.assertIn('climate_bridge_'+c+'/state',topics)
            known[a].report(({t:20},{t:60}),t.date())
            self.assertEqual(send.call_args.args[0][-1][0],'house/a/state')

    def test_selection(self):
        self.assertEqual(b.select_meters({'b':{},'a':{}},'b'),['b'])
        b.cfg.update(all_meters=True)
        self.assertEqual(b.select_meters({'b':{},'a':{}},'b'),['b','a'])
        self.assertEqual(b.select_meters({'a':{}},'b'),['a'])
