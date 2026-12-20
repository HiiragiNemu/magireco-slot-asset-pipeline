import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_delivery as audit


class Delivery(unittest.TestCase):
    def test_inventory_contains_holds(self):
        editions = [dict(family="a", group="07", status="FIRST_WATCH"),
                    dict(family="b", group="25", status="HOLD")]
        self.assertEqual(audit.first_watch(editions), {"a": 7})

    def setUp(self):
        self.row = dict(entry="a", wheel="b", panel="p", row="1", title="title", result="c",
                        representative="c", prefix_start="200", body_start="215", contiguous="True",
                        deferred="counter", pair_key="pair")
        self.prefix = dict(event="a", panel="p", wheel="b", transition=200)
        self.body = dict(title_key="title", result="c", transition=200, end_frame_exclusive=455)

    def test_title_does_not_replace_counter(self):
        got = audit.coverage(self.row, self.prefix, self.body, 455)
        self.assertTrue(got["contiguous"])
        self.assertFalse(got["includes_counter"])
        self.assertEqual(got["pending"], "counter")

    def test_factored_pair_not_contiguous(self):
        factored = dict(self.row, result="d", contiguous="False", prefix_start="120")
        prefix = dict(self.prefix, transition=120)
        self.assertFalse(audit.coverage(factored, prefix, self.body, 455)["contiguous"])
        with self.assertRaises(ValueError):
            audit.coverage(dict(factored, contiguous="True"), prefix, self.body, 455)

    def test_changed_end(self):
        with self.assertRaises(ValueError):
            audit.coverage(self.row, self.prefix, self.body, 454)

    def test_subtitle_shift(self):
        block = "\n\n".join(f"{i+1}\n00:00:00,033 --> 00:00:01,033\n啾！" for i in range(66))
        data = [dict(start_ms=33, end_ms=1033, text="啾！") for _ in range(66)]
        audit.sidecar(block, data)
        data[-1]["start_ms"] += 1
        with self.assertRaises(ValueError):
            audit.sidecar(block, data)
