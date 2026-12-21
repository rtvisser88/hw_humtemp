"""Offline browser test for the application container."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"climate_bridge"))
import bridge as b


class BrowserTest(unittest.TestCase):
    def test_two_days_two_meters(self):
        b.TZ=b.ZoneInfo('Europe/Amsterdam')
        b.cfg=b.settings(dict(hw_user='test',hw_password='test',all_meters=True))
        b.legacy={}
        b.INTERVAL=300
        b.MAX_AGE=172800
        keys=['000001000001','000002000002']
        with tempfile.TemporaryDirectory() as d,b.sync_playwright() as pw:
            b.ROOT=Path(d)
            browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--disable-dev-shm-usage'])
            page=browser.new_page()
            def mock(route):
                url=route.request.url
                if url==b.URL:
                    html="""<button id="prevday" onclick="switchDay('Yesterday')">Previous day</button>
                    <button id="nextday" onclick="switchDay('Today')">Next day</button>
                    <script>function switchDay(d){for(let f of document.querySelectorAll('iframe'))f.contentWindow.day=d}</script>"""
                    html+=''.join(f'<iframe src="thermohygrometer_{key}_{kind}.html"></iframe>' for key in keys for kind in b.FIELDS)
                else:
                    val=['20.3°','18.6°'] if 'temperature' in url else ['61%','66%']
                    v=val[int(keys[1] in url)]
                    html=f"""<canvas width="36" height="80" id="chart"></canvas><div id="chartjs-tooltip"></div>
                    <script>window.day='Today';document.querySelector('canvas').onmousemove=()=>document.querySelector('div').innerText=window.day+' 00:00 {v}'</script>"""
                route.fulfill(content_type='text/html; charset=utf-8',body=html)
            page.route('**/*',mock)
            page.goto(b.URL)
            known={}
            with patch.object(page,'wait_for_timeout',lambda ms: None):
                b.refresh(page,known,None)
            assert len(known)==2
            for i,k in enumerate(keys):
                meter=known[k]
                self.assertEqual(len(list(meter.cache.glob("*.png"))), 0)
                self.assertEqual(len(meter.history), 2)
                for day in meter.history.values():
                    assert list(day['temperature'].values())==[[20.3,18.6][i]]
                    assert list(day['humidity'].values())==[[61,66][i]]
            browser.close()
