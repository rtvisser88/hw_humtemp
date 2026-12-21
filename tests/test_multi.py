"""Regression tests for meter selection and isolation in Climate Bridge 0.1.8."""
import itertools
import json
import sys
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "climate_bridge"))
import bridge as b

A, B, C = "aaaaaa111111", "bbbbbb222222", "cccccc333333"
VALUES = {A: (18, 50), B: (22, 65), C: (14, 78)}


def graph(key, kind):
    return f"https://hwenergy.app/thermohygrometer_{key}_{kind}.html"


def graphs(*keys):
    return [graph(k, field) for k in keys for field in b.FIELDS]


class Multi(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        cfg = b.settings(dict(hw_user="test", hw_password="test", publish=True,
                              mqtt_user="test", mqtt_password="test", all_meters=True,
                              device_name="Keuken", mqtt_base="test/keuken",
                              history_entity="sensor.keuken_daghistorie"))
        stack.enter_context(patch.multiple(b, create=True, ROOT=root, cfg=cfg,
                            legacy={}, active=(), TZ=ZoneInfo("Europe/Amsterdam"),
                            MAX_AGE=5400, INTERVAL=300))
        self.now = datetime(2026, 12, 21, 12, 0, tzinfo=b.TZ)
        clock = stack.enter_context(patch.object(b, "datetime", wraps=datetime))
        clock.now.return_value = self.now
        stack.enter_context(patch.object(b.Meter, "needs_history", return_value=False))
        stack.enter_context(patch.object(b.Meter, "scan_day"))
        stack.enter_context(patch.object(b.time, "sleep"))
        self.send = stack.enter_context(patch.object(b, "send"))
        self.samples = {(key, kind): {self.now: val}
                        for key, pair in VALUES.items() for kind, val in zip(b.FIELDS, pair)}
        def read(meter, page, kind, day, yesterday):
            return self.samples[meter.key, kind]
        stack.enter_context(patch.object(b.Meter, "read_recent", read))
        self.page = Mock()
        self.restart()

    def restart(self):
        self.known = {}
        self.primary = b.primary_id()

    def cycle(self, sources):
        self.page.locator.return_value.evaluate_all.return_value = sources
        self.send.reset_mock()
        self.primary = b.refresh(self.page, self.known, self.primary)
        self.messages = [msg for call in self.send.call_args_list for msg in call.args[0]]
        return [m.key for m in b.active]

    def states(self):
        return {topic: json.loads(value) for topic, value, *_ in self.messages
                if topic.endswith("/state")}

    def test_explicit_primary_does_not_filter_second_or_third(self):
        b.cfg["device_id"] = B
        self.restart()
        self.assertEqual(self.cycle(graphs(A, C, B)), [B, A, C])
        self.assertEqual(self.known[B].entity, "sensor.keuken_daghistorie")
        self.assertEqual(self.known[B].base, "test/keuken")
        for key in (A, C):
            self.assertEqual(self.known[key].base, "climate_bridge_" + key)
        states = self.states()
        self.assertEqual(len(states), 3)
        for key, pair in VALUES.items():
            state = states[self.known[key].base + "/state"]
            self.assertEqual((state["temperature"], state["humidity"]), pair)
        configs = [json.loads(v) for topic, v, *_ in self.messages if topic.endswith("/config")]
        self.assertEqual(len({c["unique_id"] for c in configs}), 36)
        self.assertEqual(len({c["device"]["identifiers"][0] for c in configs}), 3)

    def test_all_720_graph_orders_without_id(self):
        for order in itertools.permutations(graphs(A, B, C)):
            self.page.locator.return_value.evaluate_all.return_value = order
            self.assertEqual(b.select_meters(b.discover(self.page), None), [A, B, C])

    def test_reboot_preserves_original_meter_when_lower_id_appears(self):
        self.assertEqual(self.cycle(graphs(B)), [B])
        self.restart()
        self.assertEqual(self.cycle(graphs(A, B)), [B, A])
        self.assertEqual(self.states()["test/keuken/state"]["temperature"], 22)
        self.restart()
        self.assertEqual(self.cycle(graphs(B, A)), [B, A])
        self.assertEqual(self.known[A].latest_pair[1:], VALUES[A])

    def test_missing_primary_does_not_transfer_identity(self):
        b.cfg["device_id"] = B
        self.restart()
        self.assertEqual(self.cycle(graphs(A)), [A])
        self.assertNotIn("test/keuken/state", self.states())
        self.assertEqual(self.cycle(graphs(B, A)), [B, A])
        self.assertEqual(self.states()["test/keuken/state"]["humidity"], 65)
        self.assertEqual(self.cycle([]), [])
        self.assertEqual(self.messages, [])

    def test_no_pairing_across_incomplete_meters(self):
        partial = [graph(A, "temperature"), graph(B, "humidity"), graph("bad", "humidity")]
        self.assertEqual(self.cycle(partial), [])
        self.assertFalse(self.messages)
        self.assertEqual(self.cycle(partial + graphs(C)), [C])
        self.assertEqual(len(self.states()), 1)

    def test_one_meter_mode_cannot_silently_switch(self):
        b.cfg["all_meters"] = False
        self.assertEqual(self.cycle(graphs(A, B)), [])
        self.assertEqual(self.cycle(graphs(B)), [B])
        self.assertEqual(self.cycle(graphs(A)), [])
        self.assertFalse(self.messages)

    def test_stale_pair_and_offset_timestamps(self):
        for kind, value in zip(b.FIELDS, VALUES[A]):
            self.samples[A, kind] = {self.now - timedelta(minutes=90): value}
        self.samples[B, "humidity"] = {self.now - timedelta(minutes=5): 65}
        self.cycle(graphs(A, B, C))
        self.assertEqual(set(self.states()), {"climate_bridge_" + C + "/state"})
        self.assertEqual(len([t for t, *_ in self.messages if t.endswith("/historie/data")]), 3)

    def test_mqtt_failure_isolated(self):
        delivered = []
        def broker(batch):
            if any(topic.startswith("test/keuken/") for topic, *_ in batch):
                raise ConnectionError
            delivered.extend(topic for topic, *_ in batch)
        self.send.side_effect = broker
        self.cycle(graphs(A, B))
        self.assertIn("climate_bridge_" + B + "/state", delivered)
        self.assertNotIn("test/keuken/state", delivered)
        self.send.side_effect = None
        self.cycle(graphs(A, B))
        self.assertEqual(len(self.states()), 2)
        self.assertIn("test/keuken/historie/data", [t for t, *_ in self.messages])

    def test_conflicting_base_does_not_overwrite_primary(self):
        b.cfg["mqtt_base"] = "climate_bridge_" + B
        self.assertEqual(self.cycle(graphs(A, B)), [A])
        self.assertEqual(self.states()[b.cfg["mqtt_base"] + "/state"]["humidity"], 50)

    def test_dry_run_no_mqtt(self):
        b.cfg["publish"] = False
        self.assertEqual(self.cycle(graphs(B, A)), [A, B])
        self.send.assert_not_called()
        for meter in b.active:
            self.assertTrue(meter.history_file.is_file())
