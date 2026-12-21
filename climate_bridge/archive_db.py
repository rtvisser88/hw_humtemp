"""Private, per-meter archive. The two-day MQTT cache remains independent."""
import climate
import csv
import io
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

PERIODS = (1, 7, 30, 365)


class Archive:
    def __init__(self, directory, zone):
        self.path = directory / "klimaat.sqlite3"
        self.zone = zone
        self.checked = False

    def check(self):
        if self.path.is_symlink():
            raise sqlite3.DatabaseError("Ongeldig archiefpad")
        if self.checked or not self.path.exists():
            return
        with closing(sqlite3.connect(self.path.absolute().as_uri()+"?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
                raise sqlite3.DatabaseError("Archiefcontrole mislukt")
        self.checked = True

    def write(self, history, *, fill_only=False):
        self.check()
        rows = {}
        for day in history.values():
            for i, kind in enumerate(("temperature", "humidity")):
                for key, value in day.get(kind, {}).items():
                    if type(value) not in (int, float) or not (-50 if i == 0 else 0) <= value <= (80 if i == 0 else 100):
                        continue
                    try:
                        stamp = int(key)
                        datetime.fromtimestamp(stamp / 1000, self.zone)
                    except (ValueError, OverflowError, OSError):
                        continue
                    rows.setdefault(stamp, [None, None])[i] = value
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS samples (
                stamp INTEGER PRIMARY KEY, temperature REAL, humidity REAL)""")
            # Historical imports may supply a missing channel, never replace a reading.
            first, second = ("samples","excluded") if fill_only else ("excluded","samples")
            db.executemany(f"""INSERT INTO samples VALUES (?, ?, ?)
                ON CONFLICT(stamp) DO UPDATE SET
                    temperature=coalesce({first}.temperature, {second}.temperature),
                    humidity=coalesce({first}.humidity, {second}.humidity)
                WHERE (excluded.temperature IS NOT NULL AND excluded.temperature IS NOT samples.temperature)
                   OR (excluded.humidity IS NOT NULL AND excluded.humidity IS NOT samples.humidity)""",
                ((stamp, *pair) for stamp, pair in rows.items()))

    def missing(self, day):
        self.check()
        lo, hi = self.bounds(day, 1)
        with closing(sqlite3.connect(self.path)) as db:
            counts = db.execute("""SELECT count(temperature), count(humidity) FROM samples
                WHERE stamp>=? AND stamp<? AND stamp%300000=0""",(lo,hi)).fetchone()
        return [k for k,n in zip(("temperature","humidity"),counts) if n < (hi-lo)//300000]

    def position(self, stamp, end, period):
        moment = datetime.fromtimestamp(stamp/1000, self.zone)
        return (period-1-(end-moment.date()).days)*1440 + moment.hour*60 + moment.minute

    def bounds(self, end, period):
        if period not in PERIODS:
            raise ValueError("Ongeldige periode")
        def midnight(offset):
            day = end + timedelta(days=offset)
            return int(datetime(day.year, day.month, day.day, tzinfo=self.zone).timestamp()*1000)
        return midnight(1-period), midnight(1)

    def series(self, end, period):
        self.check()
        bounds = self.bounds(end, period)
        with closing(sqlite3.connect(self.path)) as db:
            if period in (1, 7):
                return [[self.position(t,end,period), temp, hum]
                        for t, temp, hum in db.execute(
                            "SELECT * FROM samples WHERE stamp>=? AND stamp<? ORDER BY stamp", bounds)]
            # Convert each local midnight independently for DST. Only aggregates leave SQLite.
            ranges = []
            for i in range(period):
                day = end - timedelta(days=period-1-i)
                ranges.append((i, *self.bounds(day, 1)))
            db.execute("CREATE TEMP TABLE days (idx INTEGER, lo INTEGER, hi INTEGER)")
            db.executemany("INSERT INTO days VALUES (?, ?, ?)", ranges)
            return db.execute("""SELECT idx, avg(temperature), avg(humidity)
                FROM days CROSS JOIN samples WHERE stamp>=lo AND stamp<hi
                GROUP BY idx ORDER BY idx""").fetchall()

    def export(self, end, period):
        bounds = self.bounds(end, period)
        self.check()
        buf = io.StringIO()
        out = csv.writer(buf, delimiter=";")
        out.writerow(["Tijdstip", "Temperatuur (°C)", "Luchtvochtigheid (%)"])
        def cell(v):
            return str(v).replace(".", ",") if type(v) in (float, int) and math.isfinite(v) else ""
        with closing(sqlite3.connect(self.path)) as db:
            for stamp, temp, hum in db.execute(
                    "SELECT * FROM samples WHERE stamp>=? AND stamp<? ORDER BY stamp", bounds):
                t = datetime.fromtimestamp(stamp/1000, self.zone)
                out.writerow([t.isoformat(), cell(temp), cell(hum)])
        return buf.getvalue().encode("utf-8-sig")

    def derived(self, end, period, room, csv_output=False):
        """One pass with a 60-minute lead-in, no new persisted measurements."""
        self.check()
        lo, hi = self.bounds(end, period)
        groups = {}
        if csv_output:
            buf = io.StringIO()
            writer = csv.writer(buf, delimiter=";")
            writer.writerow(["Tijdstip", "Temperatuur (°C)", "Luchtvochtigheid (%)"] +
                            [f"{label} ({unit})" if unit else label
                             for _, label, unit in climate.FIELDS[:9]])
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT * FROM samples WHERE stamp>=? AND stamp<? ORDER BY stamp",
                              (lo-climate.HOUR, hi))
            for stamp, t, h, values in climate.derive(rows, room):
                if stamp < lo:
                    continue
                when = datetime.fromtimestamp(stamp/1000, self.zone)
                if csv_output:
                    cells = [t,h,*climate.rounded(values[:8])]
                    writer.writerow([when.isoformat()] +
                                    ["" if v is None else str(v).replace(".", ",") for v in cells] +
                                    ["" if h is None else climate.BANDS[values[8]]])
                    continue
                if period in (1, 7):
                    groups[self.position(stamp,end,period)] = climate.rounded(values)
                    continue
                index = period-1-(end-when.date()).days
                if index not in groups:
                    groups[index] = [[0.,0] for _ in values]
                for cell, value in zip(groups[index], [*values[:8],h]):
                    if value is not None:
                        cell[0] += value
                        cell[1] += 1
        if csv_output:
            return buf.getvalue().encode("utf-8-sig")
        result = []
        for i, cells in sorted(groups.items()):
            if period not in (1, 7):
                cells = [s/n if n else None for s,n in cells]
                cells[-1] = climate.comfort(cells[-1], room)
            result.append([i, *climate.rounded(cells)])
        return result
