"""Derived values. Stamps are UTC milliseconds, including across local midnight."""
import math
import re
from collections import deque

# Keep these columns in the same order in the chart and CSV protocols.
FIELDS = (
    ("absolute_humidity", "Absolute luchtvochtigheid", "g/m³"),
    ("dew_point", "Dauwpunt", "°C"),
    ("temperature_trend", "Temperatuurtrend", "°C/h"),
    ("humidity_trend", "Vochtigheidstrend", "pp/h"),
    ("absolute_trend", "Absolute vochttrend", "g/m³/h"),
    ("water_mass", "Waterdamp in de lucht", "g"),
    ("remove_ml", "Theoretisch te verwijderen vocht", "mL"),
    ("target_delta", "Afwijking van doel", "pp"),
    ("comfort", "Vochtcomfort", None),
    ("last_sample", "Laatste meetmoment", None),
    ("age", "Ouderdom meting", "min"),
    ("status", "Meetstatus", None),
)
BANDS = ("Zeer droog", "Droog", "Comfortabel", "Vochtig", "Zeer vochtig")
HOUR = 3600000


def valid(x, low, high):
    return type(x) in (float, int) and low <= x <= high


def rooms(entries):
    if not isinstance(entries, list) or len(entries) > 100:
        raise ValueError
    result = {}
    limits = {"volume_m3": (0.01, 100000), "target_pct": (1, 100),
              "comfort_min": (30, 69), "comfort_max": (31, 70)}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) - {"device_id", *limits}:
            raise ValueError
        key = entry.get("device_id")
        if not isinstance(key, str) or not re.fullmatch("[a-fA-F0-9]{12}", key) or key.lower() in result:
            raise ValueError
        room = {}
        for name, bounds in limits.items():
            value = entry.get(name)
            if value is not None:
                if not valid(value, *bounds):
                    raise ValueError
                room[name] = value
        if room.get("comfort_min", 40) >= room.get("comfort_max", 60):
            raise ValueError
        result[key.lower()] = room
    return result


def comfort(h, room):
    if h is None:
        return None
    if h < 30:
        return 0
    if h < room.get("comfort_min", 40):
        return 1
    if h <= room.get("comfort_max", 60):
        return 2
    return 3 if h <= 70 else 4


def enabled(room):
    volume, target = "volume_m3" in room, "target_pct" in room
    return [True]*5 + [volume, volume and target, target] + [True]*4


def instant(t, h, room):
    delta = h-room["target_pct"] if h is not None and "target_pct" in room else None
    if t is None or h is None:
        return None, None, None, None, delta
    # Magnus over liquid water, Sonntag coefficients for -45 to 60 °C.
    if not -45 <= t <= 60:
        return None, None, None, None, delta
    gamma = 17.62*t/(243.12+t)
    saturated = 216.7*6.112*math.exp(gamma)/(273.15+t)
    absolute = saturated*h/100
    dew = mass = remove = None
    if h > 0:
        g = gamma+math.log(h)-math.log(100)
        dew = 243.12*g/(17.62-g)
    if "volume_m3" in room:
        volume = room["volume_m3"]
        mass = absolute*volume
        if delta is not None:
            remove = max(0, saturated*volume*delta/100)
    return absolute, dew, mass, remove, delta


def slope(window, stamp):
    while window and stamp-window[0][0] > HOUR:
        window.popleft()
    if len(window) < 3 or window[-1][0] != stamp or stamp-window[0][0] < HOUR//2:
        return None
    sx = sy = sxx = sxy = 0.
    for when, value in window:
        x = (when-stamp)/HOUR
        sx += x
        sy += value
        sxx += x*x
        sxy += x*value
    n = len(window)
    return (n*sxy-sx*sy)/(n*sxx-sx*sx)


def derive(rows, room):
    """Stream ordered rows, ignoring missing values and resetting after 15 min gaps."""
    windows = [deque() for _ in range(3)]
    for stamp, t, h in rows:
        t = t if valid(t, -50, 80) else None
        h = h if valid(h, 0, 100) else None
        absolute, dew, mass, remove, delta = instant(t, h, room)
        trends = []
        for window, value in zip(windows, (t, h, absolute)):
            if window and stamp-window[-1][0] > HOUR//4:
                window.clear()
            if value is not None:
                window.append((stamp, value))
            trends.append(slope(window, stamp))
        yield stamp, t, h, [absolute, dew, *trends, mass, remove, delta, comfort(h, room)]


def rounded(values):
    return [round(v, 2) if v is not None else None for v in values]


def messages(meter, prefix, interval, max_age, now, pair):
    t, temp, hum = pair
    stamp = int(t.timestamp()*1000)
    seconds = int(now.timestamp()-t.timestamp())
    if seconds < 0:
        raise ValueError
    fresh = seconds < max_age
    samples = {}
    for day in meter.history.values():
        if not isinstance(day, dict):
            continue
        for i, kind in enumerate(("temperature", "humidity")):
            channel = day.get(kind, {})
            if not isinstance(channel, dict):
                continue
            for k, v in channel.items():
                if isinstance(k, str) and len(k) <= 15 and k.isdecimal() and stamp-HOUR <= int(k) < stamp:
                    samples.setdefault(int(k), [None, None])[i] = v
    samples[stamp] = [temp, hum]
    for _, _, _, values in derive(((s, *samples[s]) for s in sorted(samples)), meter.room):
        pass
    values = rounded(values)
    values[8] = BANDS[values[8]] if values[8] is not None else None
    values += [t.isoformat(), seconds//60, "Actueel" if fresh else "Verouderd"]
    configs, data = [], {}
    for i, (name, label, unit) in enumerate(FIELDS):
        uid = "cb_" + meter.export_id + "_" + name
        topic = prefix + "/sensor/" + uid + "/config"
        if not meter.enabled[i]:
            # Remove only discovery records published by this meter when options change.
            if name in meter.previous_fields:
                configs.append((topic, "", 1, True))
            continue
        if not fresh and i < 9:
            continue
        data[name] = values[i]
        lifetime = min(max_age-seconds, interval) if i < 9 else interval
        conf = dict(name=label, unique_id=uid, device=meter.device,
                    state_topic=meter.base+"/climate", expire_after=lifetime,
                    value_template="{{ value_json." + name + " | default(none) }}")
        if unit:
            conf.update(unit_of_measurement=unit, state_class="measurement")
        if name in ("last_sample", "dew_point", "age"):
            conf["device_class"] = {"last_sample":"timestamp", "dew_point":"temperature", "age":"duration"}[name]
        configs.append((topic, conf, 1, True))
    return configs, data
