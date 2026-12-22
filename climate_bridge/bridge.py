"""Climate Bridge · metingen per meter."""
import json, os, pwd, re, time, ssl, shutil
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from datetime import date
import climate
import sqlite3
import hashlib
import secrets
import itertools
from archive_db import Archive, PERIODS
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

DEFAULTS = {'all_meters': False, 'hw_user': '', 'hw_password': '', 'device_id': '', 'device_name': 'Klimaat', 'device_model': 'HWE-TMP-11', 'timezone': 'Europe/Amsterdam', 'interval_seconds': 300, 'max_age_minutes': 90, 'scan_minutes': 30, 'publish': False, 'mqtt_host': 'core-mosquitto', 'mqtt_port': 1883, 'mqtt_tls': False, 'mqtt_user': '', 'mqtt_password': '', 'mqtt_base': '', 'discovery_prefix': 'homeassistant', 'history_entity': '', 'migration_profile': ''}
CHROMIUM = "/usr/bin/chromium-headless-shell"
URL = "https://hwenergy.app/"
FIELDS = {"temperature": ("Temperatuur", "°C"), "humidity": ("Luchtvochtigheid", "%")}
FRAME = re.compile(r"thermohygrometer_([a-f0-9]{12})_(temperature|humidity)\.html", re.I)

class LoginError(Exception):
    pass

def settings(options):
    c = dict(DEFAULTS, **options)
    if not c.get('hw_user') or not c.get('hw_password'):
        raise ValueError('Vul het HomeWizard-account in.')
    if c['publish'] and not (c.get('mqtt_user') and c.get('mqtt_password')):
        raise ValueError('Vul het MQTT-account in.')
    c['device_id'] = (c.get('device_id') or '').strip().lower()
    if c['device_id'] and not re.fullmatch('[a-f0-9]{12}',c['device_id']):
        raise ValueError('Meter-ID moet uit 12 hexadecimale tekens bestaan.')
    if not c['device_name'].strip() or not c['mqtt_host'].strip():
        raise ValueError('Naam of broker ontbreekt.')
    for key in ('mqtt_base','discovery_prefix'):
        if (key=='discovery_prefix' or c.get(key)) and not re.fullmatch(r'[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*',c[key]):
            raise ValueError('Ongeldig MQTT-topic.')
    if c.get('history_entity') and not re.fullmatch('sensor[.][a-z0-9_]+',c['history_entity']):
        raise ValueError('Ongeldige historie-entiteit.')
    for key,lo,hi in [('interval_seconds',300,3600),('max_age_minutes',10,360),('scan_minutes',5,180),('mqtt_port',1,65535)]:
        if not lo<=c[key]<=hi:
            raise ValueError('Ongeldige instelling '+key)
    climate.rooms(c.get("rooms", []))
    return c

def send(batch):
    import paho.mqtt.publish as mqtt
    mqtt.multiple(batch,hostname=cfg['mqtt_host'],port=cfg['mqtt_port'],
                  auth=dict(username=cfg['mqtt_user'],password=cfg['mqtt_password']),
                  tls={'cert_reqs':ssl.CERT_REQUIRED} if cfg['mqtt_tls'] else None)

def check_login_origin(page):
    if urlsplit(page.url)[:2] != ("https", "hwenergy.app"):
        raise LoginError


def warn_transport(options):
    if (options["publish"] and not options["mqtt_tls"] and
            options["mqtt_host"].lower() not in ("core-mosquitto", "localhost", "127.0.0.1", "::1")):
        print("Let op, MQTT zonder TLS. Gebruik TLS op een extern netwerk.")


def login(page, cfg, *, existing_only=False):
    page.goto(URL, wait_until="domcontentloaded")
    page.locator('input[type=password]:visible, #homeSelect:visible').first.wait_for()
    password = page.locator('input[type=password]:visible').first
    if password.is_visible():
        if existing_only:
            raise LoginError
        check_login_origin(page)
        page.locator('input[type=email]:visible, input[type=text]:visible, input:not([type]):visible').first.fill(cfg["hw_user"])
        check_login_origin(page)
        password.fill(cfg["hw_password"])
        submit = page.locator('button[type=submit]:visible, input[type=submit]:visible').first
        if not submit.count():
            submit = page.get_by_text(re.compile(r"^(log\s?in|inloggen|aanmelden|sign in)$", re.I)).first
        check_login_origin(page)
        if submit.count() and submit.is_visible():
            submit.click()
        else:
            password.press("Enter")
        try:
            page.locator("#homeSelect").wait_for(timeout=30000)
        except Exception as exc:
            raise LoginError from exc
    page.locator("#homeSelect").wait_for()
    check_login_origin(page)
    day=page.get_by_text(re.compile("^(Day|Dag)$",re.I))
    for control in day.all():
        if control.is_visible():
            control.click(timeout=5000)
            break
    page.locator('iframe[src*="thermohygrometer_"]').first.wait_for(state="attached")
    page.wait_for_timeout(1200)


def discover(page):
    frames = {}
    for src in page.locator("iframe[src]").evaluate_all("els => els.map(el => el.src)"):
        match = FRAME.search(src)
        if match:
            frames.setdefault(match[1].lower(), {})[match[2].lower()] = match[0]
    return {key: pair for key, pair in frames.items() if FIELDS.keys() <= pair.keys()}


from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread, Event, Lock
from pathlib import Path
import base64

def local_date():
    return datetime.now(TZ).date()

def parse_profile(code):
    try:
        if len(code)>4096:
            raise ValueError
        m=json.loads(base64.b64decode(code.strip(),altchars=b'-_',validate=True))
        if not re.fullmatch('[a-f0-9]{12}',m['id']) or not re.fullmatch('[a-zA-Z0-9_/-]+',m['base']):
            raise ValueError
        if not re.fullmatch('sensor[.][a-z0-9_]+',m['entity']) or not isinstance(m['name'],str):
            raise ValueError
        for kind in FIELDS:
            if not re.fullmatch('[a-zA-Z0-9_.:-]+',m['uids'][kind]):
                raise ValueError
            if not re.fullmatch('sensor/[a-zA-Z0-9_./-]+/config',m['topics'][kind]):
                raise ValueError
        if m["uids"]["temperature"]==m["uids"]["humidity"] or m["topics"]["temperature"]==m["topics"]["humidity"]:
            raise ValueError
        return m
    except (ValueError,TypeError,KeyError,IndexError):
        raise ValueError("Ongeldige overstapcode. Kopieer de volledige code uit de lokale app.") from None

def navigate(page, terug=False, *, older=False):
    for frame in page.frames:
        if frame!=page.main_frame and (not frame.url.startswith("https://hwenergy.app/") or "thermohygrometer_" in frame.url):
            continue
        try:
            status=frame.evaluate(r"""([terug,older])=>{
              const van=terug?/^(gisteren|yesterday)$/i:/^(vandaag|today)$/i;
              const naar=terug?/^(vandaag|today)$/i:/^(gisteren|yesterday)$/i;
              const hint=terug?/^(volgende dag|next day|nextday|daynext)$/i:/^(vorige dag|previous day|previousday|prevday|dayprevious)$/i;
              const all=[...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length && !e.closest('canvas,#chartjs-tooltip,form,option'));
              const click=e=>{e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));return 'clicked'};
              const labels=re=>all.filter(e=>re.test(e.textContent.trim()) && ![...e.children].some(c=>re.test(c.textContent.trim())));
              const anchors=labels(older?/^(?:yesterday|gisteren|(?:[a-z]{2,10}[.,]?\s+)?(?:\d{1,2}\s+[a-z]{3,10}\.?|[a-z]{3,10}\.?\s+\d{1,2})(?:,?\s+\d{4})?|\d{1,4}[-/]\d\d[-/]\d{2,4})$/iu:van);
              if(!older && !anchors.length && labels(naar).length)return 'ready';
              const explicit=all.filter(e=>[e.id,e.title,e.getAttribute('aria-label'),e.getAttribute('alt')].some(s=>s && hint.test(s)));
              if(explicit.length===1)return click(explicit[0]);
              for(const a of anchors){
                const b=a.getBoundingClientRect(), mid=b.left+b.width/2, y=b.top+b.height/2;
                let row=a.parentElement;
                for(let i=0;i<4 && row && row!==document.body;i++,row=row.parentElement){
                  const r=row.getBoundingClientRect();
                  if(r.height>140)break;
                  const icons=[];
                  for(const e of row.querySelectorAll('*')){
                    if(e.contains(a)||a.contains(e)||e.closest('form,input,select'))continue;
                    const q=e.getBoundingClientRect(), dx=(q.left+q.width/2-mid)*(terug?1:-1);
                    if(dx<8 || !q.width || !q.height || q.width>r.width*.45 || Math.abs(q.top+q.height/2-y)>24)continue;
                    const s=e.textContent.trim(),css=getComputedStyle(e);
                    if(s && !/^[‹›«»←→❮❯<>❰❱]$/.test(s))continue;
                    if(e.matches('button,a,img,svg,[role=button],[onclick],i')||css.cursor==='pointer'||css.backgroundImage!=='none'||s)
                       icons.push([dx,e]);
                  }
                  if(icons.length)return click(icons.sort((x,y)=>x[0]-y[0])[0][1]);
                }
              }
              return 'missing';
            }""",[terug,older])
            if status in ('clicked','ready'):
                page.wait_for_timeout(2000)
                return True
        except Exception:
            continue
    return False

class WaitForPair(Exception):
    pass

def best_pair(temp,vocht,nu,oud=None):
    kandidaten=[(t,temp[t],vocht[t]) for t in temp.keys() & vocht.keys()]
    if oud:
        kandidaten.append(oud)
    geldig=[p for p in kandidaten if 0<=nu.timestamp()-p[0].timestamp()<MAX_AGE]
    return max(geldig,key=lambda p:p[0].timestamp()) if geldig else None




# Relative labels only apply to the live two-day reader. Earlier days
# need their own explicit date on each tooltip, even after a successful click.
MONTHS = ("jan januari january", "feb februari february", "mrt maart mar march",
          "apr april", "mei may", "jun juni june", "jul juli july", "aug augustus august",
          "sep sept september", "okt oktober oct october", "nov november", "dec december")
WEEKDAYS = ("ma maandag mon monday mo", "di dinsdag tue tues tuesday tu", "wo woensdag wed wednesday we",
            "do donderdag thu thur thurs thursday th", "vr vrijdag fri friday fr",
            "za zaterdag sat saturday sa", "zo zondag sun sunday su")


def dated_label(label, day):
    label = re.sub(r"(?i)(?<=\d)(?:st|nd|rd|th)\b", "", label)
    words = label.lower().replace(",", " ").replace(".", " ").split()
    if not words:
        return False
    if words[0] in WEEKDAYS[day.weekday()].split():
        words.pop(0)
    if not words:
        return False
    if len(words) == 1:
        return words[0] in (day.isoformat(), day.strftime("%d-%m-%Y"), day.strftime("%d/%m/%Y"))
    if len(words) == 3 and words[-1] == str(day.year):
        words.pop()
    if len(words) != 2:
        return False
    a,b = words
    months = MONTHS[day.month-1].split()
    numbers = (str(day.day),day.strftime("%d"))
    return (a in numbers and b in months) or (a in months and b in numbers)


def matches_day(label, day, yesterday, today):
    if yesterday is None:
        return day < today-timedelta(days=1) and dated_label(label, day)
    return (day == today-timedelta(days=int(yesterday)) and
            label.lower() in (("yesterday","gisteren") if yesterday else ("today","vandaag")))


def parse_points(teksten,soort,dag,gisteren,nu):
    punten={}
    unit=r"°\s*C?" if soort=="temperature" else "%"
    for s in teksten:
        m=re.fullmatch(r"([\s\S]{1,60}?)\s+(\d{1,2}):(\d\d)\s+([-+]?\d+(?:[.,]\d+)?)\s*"+unit,s.strip(),re.I)
        if not m or not matches_day(m[1].strip(),dag,gisteren,nu.date()):
            continue
        if int(m[2])>=24 or int(m[3])>=60:
            continue
        t=datetime(dag.year,dag.month,dag.day,int(m[2]),int(m[3]),tzinfo=TZ)
        if t.utcoffset()!=t.replace(fold=1).utcoffset() or t.timestamp()>nu.timestamp():
            continue
        v=float(m[4].replace(",","."))
        if (-50<=v<=80 if soort=="temperature" else 0<=v<=100):
            punten[t]=v
    return punten


class SyncState:
    """One reader. Ingress can only wake it while idle, never during login cooldown."""
    def __init__(self):
        self.lock = Lock()
        self.wake = Event()
        self.archiving = False
        self.done = self.total = 0
        self.phase = "starting"
        self.failures = 0
        self.manual_after = 0
        self.token = secrets.token_urlsafe(24)

    def start_archive(self):
        with self.lock:
            if self.archiving or self.wake.is_set():
                return False
            self.archiving = True
            return True

    def end_archive(self):
        with self.lock:
            self.archiving = False

    def request(self):
        with self.lock:
            if self.archiving or self.phase not in ("ready", "waiting", "failed", "partial"):
                return 409
            now = time.monotonic()
            if now < self.manual_after:
                return 429
            self.manual_after = now + 60
            self.phase = "queued"
            self.wake.set()
            return 202

    def begin(self):
        with self.lock:
            manual = self.wake.is_set()
            self.wake.clear()
            self.done = self.total = 0
            self.phase = "connecting"
            return manual

    def finish(self, meters):
        with self.lock:
            success = [m for m in meters if m.outcome == "ok"]
            if not meters or all(m.outcome == "failed" for m in meters):
                self.failures += 1
                self.phase = "retry" if self.failures == 1 else "failed"
            else:
                self.failures = 0
                self.phase = ("ready" if len(success) == len(meters) else
                              "partial" if success or any(m.outcome == "failed" for m in meters)
                              else "waiting")
            return 30 if self.phase == "retry" else INTERVAL

    def plan(self, total):
        with self.lock:
            self.done, self.total = 0, total

    def advance(self):
        with self.lock:
            self.done += 1

    def snapshot(self):
        with self.lock:
            percent = None
            if self.phase == "ready":
                percent = 100
            elif self.phase in ("connecting", "queued"):
                percent = 0
            elif self.phase in ("reading", "history", "saving"):
                percent = min(99, 100*self.done//max(1,self.total))
            return dict(phase=self.phase, archiving=self.archiving, percent=percent, cooldown=max(0, int(self.manual_after-time.monotonic()+0.99)))


sync = SyncState()
active = ()
meter_numbers = itertools.count(1)


class Meter:
    def __init__(self, key, primary):
        if not re.fullmatch("[0-9a-f]{12}", key):
            raise ValueError("Ongeldige meter-ID")
        self.number = next(meter_numbers)
        self.synced_at = None
        self.outcome = "pending"
        self.key = key
        self.room = climate.rooms(cfg.get("rooms", [])).get(key, {})
        self.enabled = climate.enabled(self.room)
        self.legacy = legacy if legacy.get('id') == key else {}
        options = cfg if primary else {}
        self.base = options.get('mqtt_base') or self.legacy.get('base') or 'climate_bridge_' + key
        self.backfill = ''
        self.coverage = None
        self.archive_note = ''
        self.scan_note = ''
        self.primary = primary
        self.name = cfg["device_name"] if primary else "Klimaat " + key[-6:]
        self.device = dict(identifiers=[self.base], name=self.name,
                           manufacturer='HomeWizard', model=cfg['device_model'])
        suffix = key[-6:] if primary else key
        self.entity = options.get('history_entity') or 'sensor.climate_' + suffix + '_daghistorie'
        self.cache = ROOT / key
        self.cache.mkdir(mode=0o700, exist_ok=True)
        if self.cache.is_symlink():
            raise OSError("Ongeldige opslagmap")
        self.cache.chmod(0o700)
        for file in self.cache.iterdir():
            if file.is_symlink():
                raise OSError("Ongeldig bestand")
            if file.is_file() and file.name.startswith("klimaat"):
                file.chmod(0o600)
        self.field_file = self.cache/"klimaat-fields.txt"
        try:
            self.previous_fields = set(self.field_file.read_text().split())
        except OSError:
            self.previous_fields = set()
        self.load_cache()
        self.export_id = hashlib.sha256(key.encode()).hexdigest()[:16]
        self.archive = Archive(self.cache, TZ)
        self.archive_pending = self.history.copy()
        if self.latest_pair:
            when, temp, hum = self.latest_pair
            stamp = str(int(when.timestamp()*1000))
            pair = {"temperature": {stamp: temp}, "humidity": {stamp: hum}}
            self.archive_pending = {"last": pair, **self.archive_pending}
        self.archive_save()

    def archive_save(self):
        # Keep any unimported dates in memory until a transaction succeeds.
        self.archive_pending.update(self.history)
        try:
            self.archive.write(self.archive_pending)
        except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError) as exc:
            self.log("Archief opslaan mislukt", type(exc).__name__)
            return False
        self.archive_pending.clear()
        return True

    def log(self, *args):
        print(f"[Meter {self.number}]", *args)

    def publish(self,t,temp,vocht):
        data=dict(temperature=temp,humidity=vocht,meettijd=t.isoformat())
        remaining=MAX_AGE-int(datetime.now(TZ).timestamp()-t.timestamp())
        if not 0<remaining<=MAX_AGE:
            raise WaitForPair()
        configs=[]
        for kind,(label,unit) in FIELDS.items():
            uid=self.legacy.get('uids',{}).get(kind,self.base.replace('/','_')+'_'+kind)
            topic=self.legacy.get('topics',{}).get(kind,'sensor/'+uid+'/config')
            discovery=dict(name=label,unique_id=uid,device_class=kind,state_class="measurement",
                unit_of_measurement=unit,state_topic=self.base+"/state",expire_after=min(INTERVAL*2+300*max(1,len(active)),remaining),
                value_template="{{ value_json."+kind+" }}",json_attributes_topic=self.base+"/time",device=self.device)
            configs.append((cfg['discovery_prefix']+'/'+topic,json.dumps(discovery),1,True))
        extra, state = self.climate_messages((t,temp,vocht))
        send(configs+extra)
        time.sleep(1)
        send([state, (self.base+'/time',json.dumps(dict(meettijd=data['meettijd'])),1,False),
              (self.base+'/state',json.dumps(data),1,False)])

        self.remember_fields()

    def remember_fields(self):
        names = {field[0] for field, on in zip(climate.FIELDS,self.enabled) if on}
        if names != self.previous_fields:
            tmp = self.field_file.with_suffix(".tmp")
            tmp.write_text(" ".join(sorted(names)))
            tmp.replace(self.field_file)
            self.previous_fields = names

    def climate_messages(self, pair):
        interval = INTERVAL*2 + 300*max(1,len(active))
        extras, values = climate.messages(self, cfg["discovery_prefix"], interval,
                                          MAX_AGE, datetime.now(TZ), pair)
        configs = [(topic, json.dumps(conf) if conf else "", qos, retain)
                   for topic,conf,qos,retain in extras]
        return configs, (self.base+"/climate",json.dumps(values,allow_nan=False),1,False)

    def transfer_code(self):
        if not self.legacy or not Path("migration.json").is_file():
            return ""
        info = dict(id=self.key,base=self.base,uids=self.legacy["uids"],topics=self.legacy["topics"],
                    name=cfg["device_name"],entity=self.entity)
        return base64.urlsafe_b64encode(json.dumps(info,separators=(",",":")).encode()).decode()

    def dashboard_text(self):
        return Path(__file__).with_name("dashboard.yaml").read_text().replace("sensor.klimaat_daghistorie",self.entity)

    def panel(self):
        label = self.name if self.primary else "Klimaat"
        out='<section><h3>'+escape(label)+' · '+self.key[-6:]+'</h3>'
        out+='<details><summary>Dashboardkaart</summary><p>Kopieer de volledige YAML naar een handmatige kaart. Controleer de geregistreerde sensor-ID.</p><textarea readonly rows="9">'+escape(self.dashboard_text())+'</textarea></details>'
        code=self.transfer_code()
        if code:
            out+='<details><summary>Overstapcode</summary><p>Alleen voor de overstap naar je eigen GitHub-app. Kopieer deze privécode en deel hem niet.</p><textarea readonly rows="4">'+escape(code)+'</textarea></details>'
        return out+'</section>'

    def read_recent(self,page, soort, dag, gisteren=False):
        frame=page.frame_locator(f'iframe[src*="thermohygrometer_{self.key}_{soort}.html"]')
        chart=frame.locator("canvas#chart")
        chart.scroll_into_view_if_needed(timeout=6000)
        box=chart.bounding_box()
        tip=frame.locator("#chartjs-tooltip").first
        nu=datetime.now(TZ)
        fractie=(nu.hour*60+nu.minute)/1440
        pos=[i/100 for i in range(99,83,-1)]
        if not gisteren:
            pos += [fractie + i/100 for i in range(5,-19,-1)]
            pos += [0.002,0.008,0.015,0.025,0.04,0.06,0.08]
        else:
            pos += [0.75,0.50,0.25,0.10]
        punten={}
        unit=r"°\s*C?" if soort=="temperature" else "%"
        for x in dict.fromkeys(pos):
            if not 0 < x < 1:
                continue
            chart.hover(position={"x":(box["width"]-2)*x,"y":box["height"]*0.5},timeout=3000)
            page.wait_for_timeout(170)
            if not tip.count():
                continue
            s=tip.evaluate("""e=>Number(getComputedStyle(e).opacity)>.9 && e.getClientRects().length ? e.innerText : ''""")
            m=re.fullmatch(r"([\s\S]{1,60}?)\s+(\d{1,2}):(\d\d)\s+([-+]?\d+(?:[.,]\d+)?)\s*"+unit,s.strip(),re.I)
            if not m or not matches_day(m[1].strip(),dag,gisteren,nu.date()):
                continue
            tijd=nu.replace(year=dag.year,month=dag.month,day=dag.day,hour=int(m[2]),minute=int(m[3]),second=0,microsecond=0)
            v=float(m[4].replace(",","."))
            if (-50<=v<=80 if soort=="temperature" else 0<=v<=100):
                punten[tijd]=v
        return punten

    def read_archive(self, page, kind, day, deadline):
        """Read the chart in short batches."""
        frame=page.frame_locator(f'iframe[src*="thermohygrometer_{self.key}_{kind}.html"]')
        chart=frame.locator("canvas#chart")
        chart.scroll_into_view_if_needed(timeout=6000)
        points = {}
        seen = set()
        for start in range(0,900,45):
            if sync.wake.is_set() or time.monotonic()>=deadline:
                raise InterruptedError
            labels=chart.evaluate("""async (c,start)=>{
              const r=c.getBoundingClientRect(),data=new Set();
              for(let i=start;i<start+45;i++){
                c.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,view:window,
                  clientX:r.left+(i+.5)*r.width/900,clientY:r.top+r.height/2}));
                await new Promise(resolve=>setTimeout(resolve,29));
                const t=document.querySelector('#chartjs-tooltip');
                if(t && Number(getComputedStyle(t).opacity)>0 && t.getClientRects().length)data.add(t.innerText.trim());
              }
              c.dispatchEvent(new MouseEvent('mouseout',{bubbles:true,view:window}));
              return Array.from(data);
            }""",start)
            seen.update(labels)
            points.update(parse_points(labels,kind,day,None,datetime.now(TZ)))
            if not points and seen and start >= 90:
                # Reject a stale day before spending the full scan on it.
                break
        if not points:
            self.scan_note = "geen zichtbare meetpunten" if not seen else "datum of meetformaat niet herkend"
            for value in sorted(seen)[:6]:
                match = re.match(r"^(.{1,60}?)\s+\d{1,2}:\d{2}",value.strip(),re.S)
                if match:
                    today=local_date()
                    for i in range(31):
                        actual=today-timedelta(days=i)
                        if matches_day(match[1],actual,None if i>1 else bool(i),today):
                            if actual != day:
                                self.scan_note = f"andere datum getoond ({actual:%d-%m})"
                            break
        return points

    def read_day(self,page,soort,dag,gisteren):
        frame=page.frame_locator(f'iframe[src*="thermohygrometer_{self.key}_{soort}.html"]')
        chart=frame.locator("canvas#chart")
        chart.scroll_into_view_if_needed(timeout=6000)
        teksten=chart.evaluate("""async c=>{
          const r=c.getBoundingClientRect(),data=new Set(),end=Date.now()+42000;
          const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
          const step=Math.max(0.5,r.width/900);
          for(let x=1;x<r.width && Date.now()<end;x+=step){
            c.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,view:window,clientX:r.left+x,clientY:r.top+r.height/2}));
            await wait(29);
            const t=document.querySelector('#chartjs-tooltip');
            if(t && Number(getComputedStyle(t).opacity)>0 && t.getClientRects().length)data.add(t.innerText.trim());
          }
          c.dispatchEvent(new MouseEvent('mouseout',{bubbles:true,view:window}));
          return Array.from(data);
        }""")
        return parse_points(teksten,soort,dag,gisteren,datetime.now(TZ))

    def scan_day(self,page,soort,dag,gisteren,doel):
        k=(dag,gisteren,soort)
        if time.monotonic()-self.scans.get(k,-100000)<(21600 if gisteren else 60*cfg["scan_minutes"]):
            return
        try:
            extra=self.read_day(page,soort,dag,gisteren)
            if local_date()!=dag+timedelta(days=int(gisteren)):
                return
            doel.update(extra)
            if extra:
                if not gisteren or len(extra)>=270:
                    self.scans[k]=time.monotonic()
                self.log("Dagscan",dag,soort,len(extra))
            else:
                self.log("Geen bevestigde punten",dag,soort)
        except Exception as fout:
            self.log("Dagscan",soort,type(fout).__name__)

    def save_history(self,dag,temp,vocht):
        dagen=[str(dag-timedelta(days=1)),str(dag)]
        for d in list(self.history):
            if d not in dagen:
                del self.history[d]
        for k in list(self.scans):
            if str(k[0]) not in dagen:
                del self.scans[k]
        series={}
        for soort,bron in zip(self.kinds,(temp,vocht)):
            for t,v in bron.items():
                ds=str(t.date())
                if ds in dagen and t.timestamp()<=datetime.now(TZ).timestamp() and t.utcoffset()==t.replace(fold=1).utcoffset():
                    self.history.setdefault(ds,{}).setdefault(soort,{})[str(int(t.timestamp()*1000))]=v
            series[soort]=sorted([int(t),v] for d in dagen for t,v in self.history.get(d,{}).get(soort,{}).items())
        archived = self.archive_save()
        self.archive_ok = archived
        payload=json.dumps(series,separators=(",",":"))
        if payload==self.last_sent and not getattr(self, "retry_cache", False):
            return
        self.retry_cache = not archived
        if archived:
            tmp=self.history_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.history))
            tmp.replace(self.history_file)
        if not cfg.get("publish") or payload==self.last_sent:
            return
        uid=self.base.replace('/','_')+"_daghistorie"
        topic=self.base+"/historie"
        config=dict(name="Daghistorie",unique_id=uid,default_entity_id=self.entity,
            state_topic=topic+"/aantal",json_attributes_topic=topic+"/data",
            device=self.device)
        aantal=sum(map(len,series.values()))
        send([(cfg['discovery_prefix']+"/sensor/"+uid+"/config",json.dumps(config),1,True),
            (topic+"/data",payload,1,True),(topic+"/aantal",str(aantal),1,True)])
        self.last_sent=payload
        self.log("Daghistorie verzonden",aantal,"punten")

    def load_cache(self):
        self.last_attempt=None
        self.latest_file=self.cache/"klimaat-laatste.json"
        try:
            tijd014,t014,h014=json.loads(self.latest_file.read_text())
            self.latest_pair=(datetime.fromisoformat(tijd014),float(t014),float(h014))
            if self.latest_pair[0].tzinfo is None or not (-50<=self.latest_pair[1]<=80 and 0<=self.latest_pair[2]<=100):
                self.latest_pair=None
        except (OSError,ValueError,TypeError):
            self.latest_pair=None

        self.history_file=self.cache/"klimaat-dagen.json"
        self.kinds=("temperature","humidity")
        try:
            self.history=json.loads(self.history_file.read_text())
            if not isinstance(self.history,dict):
                self.history={}
        except (OSError,ValueError):
            self.history={}
        self.last_sent=None
        self.scans={}

    def finish(self,temp,vocht,dag):
        try:
            self.save_history(dag,temp,vocht)
        except Exception as fout:
            self.log("Daghistorie mislukt",type(fout).__name__)
        oud=self.latest_pair
        self.latest_pair=best_pair(temp,vocht,datetime.now(TZ),self.latest_pair)
        if not self.latest_pair:
            raise WaitForPair()
        if self.latest_pair!=oud:
            try:
                t,v,h=self.latest_pair
                tmp=self.latest_file.with_suffix(".tmp")
                tmp.write_text(json.dumps([t.isoformat(),v,h]))
                tmp.replace(self.latest_file)
            except OSError:
                self.log("Cache niet opgeslagen")
        return self.latest_pair


    def collect(self, page, day, yesterday, points):
        for kind, target in zip(self.kinds, points):
            try:
                target.update(self.read_recent(page, kind, day, yesterday))
            except Exception as exc:
                self.log(day, kind, type(exc).__name__)
                # Retry via the canvas when native hover timed out, even with cached scans.
                if not yesterday:
                    page.bring_to_front()
                    self.scans.pop((day, False, kind), None)
            self.scan_day(page, kind, day, yesterday, target)
            sync.advance()

    def needs_history(self, day):
        yesterday = day - timedelta(days=1)
        now = datetime.now(TZ)
        slot = (now.hour * 60 + now.minute) // 15
        complete = all((yesterday, True, kind) in self.scans for kind in self.kinds)
        attempt = (day, slot // 24 if complete and slot >= 6 else slot + 10)
        if self.last_attempt == attempt:
            return False
        self.last_attempt = attempt
        for path in self.cache.glob('????-??-??-*.png'):
            if path.name[:10] < str(yesterday):
                path.unlink(missing_ok=True)
        return True

    def report(self, points, day):
        self.outcome = 'failed'
        previous = self.latest_pair or getattr(self, "last_known", None)
        self.last_known = previous
        try:
            t, temp, h = self.finish(*points, day)
            # A cached pair alone does not confirm a successful web read.
            if t in points[0] and t in points[1] and self.archive_ok:
                self.synced_at = datetime.now(TZ)
                self.outcome = "ok"
            elif self.archive_ok and any(points):
                self.outcome = "waiting"
            self.log('Meetpaar ontvangen' if t in points[0] and t in points[1] else 'Eerder opgeslagen meetpaar gebruikt')
            if cfg['publish']:
                self.publish(t, temp, h)
                self.log('MQTT verzonden')
        except WaitForPair:
            if any(points) and getattr(self, "archive_ok", False):
                self.outcome = "waiting"
            self.log('Nog geen recent meetpaar.')
            if cfg['publish'] and previous and datetime.now(TZ).timestamp()-previous[0].timestamp() >= MAX_AGE:
                try:
                    extra, state = self.climate_messages(previous)
                    send(extra)
                    time.sleep(1)
                    send([state])
                except Exception as exc:
                    self.log("Meetstatus mislukt",type(exc).__name__)
        except Exception as exc:
            self.log('Verwerking mislukt', type(exc).__name__)


def primary_id():
    if cfg['device_id']:
        return cfg['device_id']
    if cfg['all_meters'] and (ROOT / 'primary.txt').is_file():
        saved = (ROOT / 'primary.txt').read_text().strip()
        if re.fullmatch('[a-f0-9]{12}', saved):
            return saved
    # Preserve the identity of a single previously configured meter.
    cached = [p.name for p in ROOT.iterdir() if p.is_dir() and re.fullmatch('[a-f0-9]{12}', p.name)]
    return cached[0] if cfg["all_meters"] and len(cached) == 1 else None


def select_meters(frames, primary):
    if not cfg['all_meters']:
        if primary:
            return [primary] if primary in frames else []
        if len(frames) != 1:
            print('Kies een meter-ID of zet Alle meters aan.')
            return []
    return sorted(frames, key=lambda k: (k != primary, k))


def refresh(page, known, primary, manual=False):
    global active
    sync.phase = "reading"
    frames = discover(page)
    keys = select_meters(frames, primary)
    if not keys:
        active = ()
        print('Geen grafiekpaar gevonden. Controleer het overzicht en de meter-ID.')
        return primary
    if not primary:
        primary = keys[0]
    if cfg['all_meters'] and not cfg['device_id'] and not (ROOT / 'primary.txt').exists():
        (ROOT / 'primary.txt').write_text(primary)
    selected = []
    if primary not in known and primary not in keys:
        known[primary] = Meter(primary, True)
    for key in keys:
        try:
            if key not in known:
                meter = Meter(key, key == primary)
                if any(m.base.replace('/', '_') == meter.base.replace('/', '_') or
                       m.entity == meter.entity for m in known.values()):
                    meter.log('Conflicterend MQTT-topic of historie-ID. Controleer de hoofdinstellingen.')
                    continue
                known[key] = meter
                meter.log('Historie-entiteit ingesteld')
            selected.append(known[key])
        except OSError as exc:
            print('Opslag mislukt', type(exc).__name__)
    active = tuple(selected)
    day = local_date()
    points = {m: ({}, {}) for m in selected}
    pending = []
    for m in selected:
        try:
            if m.needs_history(day):
                pending.append(m)
        except OSError as exc:
            m.log('Historie', type(exc).__name__)
    # One task per graph and one report per meter.
    sync.plan(3*len(selected) + 2*len(pending))
    for m in selected:
        if local_date() != day:
            return primary
        m.outcome = "failed"
        if manual:
            for kind in m.kinds:
                m.scans.pop((day, False, kind), None)
        m.collect(page, day, False, points[m])
    if pending and local_date() == day:
        sync.phase = "history"
        try:
            if navigate(page):
                for m in pending:
                    if local_date() != day:
                        break
                    m.collect(page, day - timedelta(days=1), True, points[m])
            else:
                print('Knop voor gisteren niet gevonden')
        except Exception as exc:
            print('Historie', type(exc).__name__)
        finally:
            # The next cycle opens the dashboard afresh.
            try:
                navigate(page, True)
            except Exception:
                print('Terug naar vandaag niet bevestigd')
    sync.phase = "saving"
    if local_date() == day:
        for m in selected:
            m.report(points[m], day)
            sync.advance()
    return primary


class Backfill:
    """One history tab in the signed-in context. Owns the reader until the scan finishes or pauses."""
    def __init__(self):
        self.page = None
        self.signature = None
        self.offset = 2
        self.position = 0
        self.gaps = set()
        self.scanned = set()
        self.failures = 0
        self.retried = set()
        self.retry_at = 0
        self.stage = "Archief"

    def close(self):
        page, self.page = self.page, None
        self.position = 0
        if page is not None:
            try:
                page.close()
            except Exception:
                pass

    def step(self, main, meters, today, deadline):
        day = today - timedelta(days=self.offset)
        work = [(m,k) for m in meters for k in m.archive.missing(day) if (m,k) not in self.scanned]
        if work and self.page is None:
            self.stage = "Archieftabblad openen"
            self.page = main.context.new_page()
            self.page.set_default_timeout(10000)
            self.stage = "Archiefsessie openen"
            login(self.page, cfg, existing_only=True)
        if work:
            self.stage = "Archieftabblad activeren"
            self.page.bring_to_front()
        while work and self.position < self.offset:
            if sync.wake.is_set() or time.monotonic() >= deadline:
                return
            check_login_origin(self.page)
            self.stage = "Vorige dag openen"
            if not navigate(self.page, older=self.position>0):
                raise ValueError("Dagknop niet gevonden")
            self.position += 1
        for meter, kind in work:
            check_login_origin(self.page)
            if sync.wake.is_set() or time.monotonic()+3 >= deadline or local_date()!=today:
                return
            try:
                meter.scan_note = "geen bevestigde metingen"
                points = meter.read_archive(self.page,kind,day,deadline)
                if not points:
                    meter.log("Archiefscan",day,kind,meter.scan_note)

                    if (meter,kind) not in self.retried:
                        self.retried.add((meter,kind))
                        meter.log("Archief opnieuw proberen",day,kind)
                        if meter.scan_note.startswith("andere datum"):
                            self.close()
                        else:
                            self.page.wait_for_timeout(800)
                        return
                    meter.archive_note = f"{day:%d-%m} · {meter.scan_note}"
                if local_date()!=today:
                    return
                if points:
                    values = {int(t.timestamp()*1000):v for t,v in points.items() if t.date()==day}
                    meter.archive.write({str(day):{kind:values}},fill_only=True)
                    if meter.archive_note.startswith(f"{day:%d-%m} · " + ("Temperatuur" if kind=="temperature" else "Luchtvochtigheid")):
                        meter.archive_note = ""
                meter.log("Archiefscan",day,kind,len(points))
            except InterruptedError:
                if not sync.wake.is_set() and time.monotonic() < deadline:
                    raise
                return
            except Exception as exc:
                meter.log("Archiefscan",day,kind,type(exc).__name__)
                channel = "Temperatuur" if kind=="temperature" else "Luchtvochtigheid"
                cause = "time-out" if type(exc).__name__=="TimeoutError" else "opslagfout" if isinstance(exc,sqlite3.Error) else "uitlezen mislukt"
                meter.archive_note = f"{day:%d-%m} · {channel} · {cause}"
                if (meter,kind) not in self.retried:
                    self.retried.add((meter,kind))
                    if type(exc).__name__=="TimeoutError":
                        self.page.wait_for_timeout(800)
                    else:
                        self.close()
                    return
            self.scanned.add((meter,kind))
        self.scanned.clear()
        self.retried.clear()
        for meter in meters:
            if meter.archive.missing(day):
                self.gaps.add(meter)
        self.offset += 1

    def update_coverage(self,m,today):
        # Count only days containing both channels. A day may be partial.
        rows = m.archive.series(today,30)
        days = [idx for idx,t,h in rows if t is not None and h is not None]
        m.coverage = [sum(i>=23 for i in days),len(days)]

    def run(self, main, meters, seconds):
        today = local_date()
        signature = (today, tuple(meters))
        if self.signature != signature:
            self.close()
            self.signature = signature
            self.offset = 2
            self.failures = self.retry_at = 0
            self.gaps.clear()
            self.scanned.clear()
            self.retried.clear()
            for m in meters:
                m.archive_note = ""
                m.coverage = None
                m.backfill = ""
        if self.offset >= 30 or time.monotonic() < self.retry_at:
            return
        self.retry_at = 0
        deadline = time.monotonic()+seconds
        try:
            while self.offset < 30 and local_date()==today and not sync.wake.is_set() and time.monotonic()+3<deadline:
                day = today-timedelta(days=self.offset)
                for m in meters:
                    m.backfill = f"Historie aanvullen · {day:%d-%m} · dag {self.offset+1} van 30"
                    self.update_coverage(m,today)
                before = self.offset
                self.stage = "Archief lezen"
                self.step(main,meters,today,deadline)
                if self.offset > before:
                    self.failures = 0
            if self.offset >= 30:
                self.close()
                for m in meters:
                    self.update_coverage(m,today)
                    m.backfill = "Historie gecontroleerd · niet alle meetpunten beschikbaar" if m in self.gaps else "Historie gecontroleerd"
            elif self.offset < 30:
                for m in meters:
                    self.update_coverage(m,today)
                    m.backfill = "Historie onderbroken"
        except Exception as exc:
            self.close()
            self.failures += 1
            wait = (15,45,300,900)[min(3,self.failures-1)]
            if isinstance(exc, LoginError):
                wait = max(300,wait)
            self.retry_at = time.monotonic()+wait
            retry = datetime.now(TZ)+timedelta(seconds=wait)
            print("Archief aanvullen onderbroken",self.stage,type(exc).__name__,"herkansing na",wait,"s")
            for m in meters:
                m.backfill = f"{self.stage} mislukt · nieuwe poging vanaf {retry:%H:%M:%S}"

    def idle(self, main, meters, seconds):
        """The live interval limits retry waits, never an active archive scan."""
        if not sync.start_archive():
            return
        try:
            end = time.monotonic()+seconds
            while not sync.wake.is_set():
                self.run(main, meters, float("inf"))
                if not self.retry_at or self.retry_at >= end-3:
                    break
                if sync.wake.wait(max(0,self.retry_at-time.monotonic())):
                    break
        finally:
            self.close()
            sync.end_archive()


def chart_data(meters):
    today = local_date()
    days = [str(today - timedelta(days=1)), str(today)]
    result = []
    for meter in meters:
        # The writer replaces this file atomically after each collection.
        try:
            history = json.loads(meter.history_file.read_text())
        except (OSError, ValueError):
            history = {}
        series = []
        raw = {}
        for day in days:
            points = {}
            for kind in FIELDS:
                values = history.get(day, {}).get(kind, {})
                for stamp, value in values.items():
                    if not isinstance(value, (int, float)) or not -50 <= value <= 100:
                        continue
                    try:
                        t = datetime.fromtimestamp(int(stamp) / 1000, TZ)
                    except (ValueError, OverflowError, OSError):
                        continue
                    if str(t.date()) == day:
                        raw.setdefault(int(stamp), {})[kind] = value
                        points.setdefault(t.hour * 60 + t.minute, {})[kind] = value
            series.append([[minute, v.get('temperature'), v.get('humidity')]
                           for minute, v in sorted(points.items())])
        extra = [[], []]
        rows = ((s, v.get("temperature"), v.get("humidity")) for s,v in sorted(raw.items()))
        for stamp, _, _, values in climate.derive(rows, meter.room):
            t = datetime.fromtimestamp(stamp/1000, TZ)
            extra[int(t.date()==today)].append([t.hour*60+t.minute, *climate.rounded(values)])
        stamps = [s for s,p in raw.items() if all(k in p for k in FIELDS)]
        last = datetime.fromtimestamp(max(stamps)/1000, TZ) if stamps else None
        age = int(datetime.now(TZ).timestamp()-last.timestamp()) if last else None
        result.append(dict(age_minutes=max(0,age//60) if age is not None else None,backfill=meter.backfill,coverage=meter.coverage,note=meter.archive_note, last=last.strftime("%d-%m %H:%M") if last else None,
                           synced=meter.synced_at.strftime("%d-%m %H:%M") if meter.synced_at else None,
                           outcome=meter.outcome, stale=age is not None and age >= cfg["max_age_minutes"]*60,
                           label=meter.name+' · '+meter.key[-6:], series=series,
                           extra=extra, enabled=meter.enabled[:8]))
    return dict(days=days, meters=result, sync=sync.snapshot())


def chart_page(meters, snapshot, nonce=""):
    logo = base64.b64encode(Path(__file__).with_name('logo.png').read_bytes()).decode()
    panels = ''.join('<article data-key="'+m.export_id+'"><div class="meter-head"><div class="identity">'+
                     '<div class="meter-name">'+escape(m.name if m.primary else "Klimaat")+'</div>'+
                     '<small class="meter-id">ID '+m.key[-6:]+'</small></div>'+
                     '<div class="downloads"></div></div><div class="plots"></div></article>' for m in meters)
    template = Path(__file__).with_name('charts.html').read_text()
    blocks = {"PANELS": panels, "CARDS": "".join(m.panel() for m in meters),
              "DATA": json.dumps(snapshot).replace('<', r'\u003c')}
    template = template.replace('@@SYNC@@', sync.token).replace('@@NONCE@@', nonce).replace('@@LOGO@@', logo)
    return re.sub(r'@@(PANELS|CARDS|DATA)@@', lambda m: blocks[m[1]], template).encode()


class GraphHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.client_address[0] != "172.30.32.2" or not secrets.compare_digest(
                self.headers.get("X-Climate-Refresh", "").encode(), sync.token.encode()):
            self.send_error(403)
            return
        if self.path != "/?action=refresh":
            self.send_error(404)
            return
        self.send_response(sync.request())
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        if self.client_address[0] != "172.30.32.2":
            self.send_error(403)
            return
        meters = active
        nonce = secrets.token_urlsafe(24)
        try:
            parts = urlsplit(self.path)
            if parts.path != "/" or parts.scheme or parts.netloc:
                self.send_error(404)
                return
            query = parts.query
            params = parse_qs(query, keep_blank_values=True, max_num_fields=3)
            live = query in ("data", "data=", "data=live")
            if query and not live and (
                set(params) not in ({"end","period"}, {"end","period","csv"})
                or any(len(v) != 1 for v in params.values())
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", params["end"][0])
                or params["period"][0] not in ("1","7","30","365")
            ):
                raise ValueError
        except ValueError:
            self.send_error(400)
            return
        if "end" in params or "csv" in params or "period" in params:
            try:
                end = date.fromisoformat(params["end"][0])
                period = int(params["period"][0])
                if period not in PERIODS or not date(1970, 1, 1) <= end <= local_date():
                    raise ValueError
                if "csv" in params:
                    token = params["csv"][0]
                    key = token.removesuffix("-all")
                    meter = next((m for m in meters if m.export_id == key), None)
                    if meter is None:
                        self.send_error(404)
                        return
                    data = (meter.archive.derived(end, period, meter.room, True)
                            if token != key else meter.archive.export(end, period))
                    mime = "text/csv"
                    filename = f"klimaat-{meter.key[-6:]}-{end}-{period}d.csv"
                else:
                    data = json.dumps(dict(today=str(local_date()), meters=[
                        dict(label=m.name+' · '+m.key[-6:], rows=m.archive.series(end, period),
                             extra=m.archive.derived(end,period,m.room))
                        for m in meters])).encode()
                    mime = "application/json"
            except (ValueError, KeyError, OverflowError):
                self.send_error(400)
                return
            except (sqlite3.Error, OSError):
                self.send_error(503)
                return
        elif live:
            snapshot = chart_data(meters)
            data = json.dumps(snapshot).encode()
            mime = 'application/json'
        else:
            data = chart_page(meters, chart_data(meters), nonce)
            mime = 'text/html'
        self.send_response(200)
        if mime == "text/csv":
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                         "img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

def start_server():
    server = ThreadingHTTPServer(("0.0.0.0",8099),GraphHandler)
    Thread(target=server.serve_forever,daemon=True).start()

def open_dashboard(browser):
    context=browser.new_context(timezone_id=cfg['timezone'],locale='en-GB',viewport={'width':1363,'height':940})
    page=context.new_page()
    page.set_default_timeout(20000)
    return page


def main():
    os.umask(0o077)
    global cfg,legacy,MAX_AGE,INTERVAL,TZ,ROOT
    config=Path('/data/options.json')
    migration=Path('migration.json')
    try:
        legacy=json.loads(migration.read_text()) if migration.exists() else {}
        if legacy and not re.fullmatch("[0-9a-f]{12}", legacy["id"]):
            raise ValueError
        cfg=settings(json.loads(config.read_text()))
        if cfg.get('migration_profile'):
            legacy=parse_profile(cfg['migration_profile'])
            if cfg['device_id'] and cfg['device_id']!=legacy['id']:
                raise ValueError('De overstapcode hoort bij een andere meter.')
            if cfg.get('mqtt_base') and cfg['mqtt_base']!=legacy['base']:
                raise ValueError('Het basistopic wijkt af van de overstapcode.')
            cfg['history_entity']=cfg.get('history_entity') or legacy['entity']
            if cfg['device_name']==DEFAULTS['device_name']:
                cfg['device_name']=legacy['name']
        if legacy:
            cfg['device_id']=cfg['device_id'] or legacy['id']
        TZ=ZoneInfo(cfg['timezone'])
    except (ValueError, TypeError, OSError, AttributeError):
        raise SystemExit('Controleer de configuratie en eventuele overstapcode.') from None
    except KeyError:
        raise SystemExit('Controleer de tijdzone en appopties.')
    MAX_AGE=cfg['max_age_minutes']*60
    INTERVAL=cfg['interval_seconds']
    ROOT=Path('/data/climate-cache')
    ROOT.mkdir(mode=0o700,exist_ok=True)
    if ROOT.is_symlink():
        raise SystemExit('Ongeldige opslagmap')
    ROOT.chmod(0o700)
    if os.getuid()==0:
        u=pwd.getpwnam('climate')
        os.chown(ROOT,u.pw_uid,u.pw_gid)
        # Transfer only the selected legacy cache before dropping privileges.
        if legacy and migration.is_file():
            dest=ROOT/legacy['id']
            dest.mkdir(mode=0o700,exist_ok=True)
            if dest.is_symlink():
                raise SystemExit('Ongeldige opslagmap')
            os.chown(dest,u.pw_uid,u.pw_gid)
            if not (dest/'.migrated').exists():
                for f in Path('/data').iterdir():
                    if re.fullmatch(r'klimaat-(laatste|dagen)\.json|\d{4}-\d\d-\d\d-(temperature|humidity)\.png',f.name) and not (dest/f.name).exists():
                        shutil.copyfile(f,dest/f.name)
                        os.chown(dest/f.name,u.pw_uid,u.pw_gid)
                (dest/'.migrated').touch()
        os.setgroups([])
        os.setgid(u.pw_gid)
        os.setuid(u.pw_uid)
        os.environ['HOME']=u.pw_dir
    print('Climate Bridge 0.3.11')
    warn_transport(cfg)
    known = {}
    primary = primary_id()
    try:
        start_server()
    except OSError:
        print('Webinterface kon niet starten')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=CHROMIUM,args=['--disable-dev-shm-usage'],
                                   env={k: os.environ[k] for k in ("PATH","HOME","LANG","TZ","TMPDIR") if k in os.environ})
        page=open_dashboard(browser)
        backfill = Backfill()
        while True:
            manual = sync.begin()
            completed = ()
            try:
                page.bring_to_front()
                login(page,cfg)
                primary = refresh(page, known, primary, manual)
                completed = active
            except LoginError:
                sync.phase = "login_error"
                print("Aanmelding niet bevestigd. Controleer het account. Pauze van 5 minuten.")
                time.sleep(300)
                raise SystemExit(1) from None
            except WaitForPair:
                print('Nog geen recent meetpaar.')
            except Exception as exc:
                print('Cyclus mislukt',type(exc).__name__)
                if not browser.is_connected():
                    raise SystemExit(1)
            delay = sync.finish(completed)
            if completed and sync.phase in ("ready","waiting","partial"):
                deadline = time.monotonic()+delay
                backfill.idle(page, completed, delay)
                delay = max(0,deadline-time.monotonic())
            elif sync.phase in ("retry","failed"):
                backfill.close()
                for meter in active:
                    if backfill.offset < 30:
                        meter.backfill = "Historie gepauzeerd tot ophalen weer lukt"

            sync.wake.wait(delay)

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit("App gestopt: " + type(exc).__name__) from None
