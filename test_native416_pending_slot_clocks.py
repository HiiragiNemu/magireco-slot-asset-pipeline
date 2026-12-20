import unittest

from tools.frida_runtime_probe import audit_native416_pending_slot_clocks as p


def line(req, start, order=0, slot=3, origin="event"):
    return dict(event="x", family="f", bus="SE", slot=slot, order=order, command=req, origin=origin,
                nominal=start, projected=start, tick=None if start is None else start//800,
                request=req, blocked=False, length=72000)


class TestPendingSlotClocks(unittest.TestCase):
    def test_quantization_not_rational_or_round_to_nearest(self):
        self.assertEqual([p.event_tick(x) for x in [0, 700, 710, 719, 1500]], [0, 43, 43, 44, 91])
        for x in (-1, 0.5, True):
            with self.assertRaises(ValueError):
                p.event_tick(x)

    def test_all_pairs_not_just_neighbors_and_not_table_order(self):
        a, b, c = line(7, 0), line(9, 2000), line(8, 4000)
        pairs, order = p.candidates([a, c, b], {})
        self.assertEqual(len(pairs), 3)
        self.assertEqual([z["kind"] for x, y, z in pairs],
                         ["SAME_ROOT_SEQUENCE", "INTERVENING_PLAY", "SAME_ROOT_SEQUENCE"])
        self.assertEqual(pairs[1][2]["intervening"], "9")
        self.assertEqual(order[0]["due"], "7|9|8")

    def test_coincident_is_not_an_implicit_replacement(self):
        a, b = line(1, 0), line(2, 0, order=1)
        pairs, _ = p.candidates([b, a], {})
        self.assertEqual(pairs[0][2]["kind"], "TIED_PLAY_NO_WINNER")
        self.assertEqual(p.candidates([a, b | {"bus": "BGM"}], {})[0], [])

    def test_mask_scope_and_order(self):
        a, b = line(438, 0), line(439, 35200)
        op = dict(operation="STOP_MASK", sound_order="0", delay_ms="700",
                  nominal_slots_1="3|4|5|8|9|10", request="464", raw_w1="0")
        for change, tick in [({}, 43), (dict(raw_w1="1"), None), (dict(sound_order="1"), None),
                             (dict(nominal_slots_1="13|23"), None), (dict(delay_ms="719"), None),
                             (dict(operation="OP4_MASK"), None)]:
            record = p.schedule((a, b), [a, b], [op | change])
            self.assertEqual(record["same_root_prior_stop_tick"], tick)

    def test_unknown_parent_is_not_zero_and_no_cross_event_pair(self):
        a = line(1, 0)
        b = line(2, None)
        self.assertEqual(p.candidates([a, b, a | {"event": "y"}], {})[0], [])
        with self.assertRaisesRegex(ValueError, "unrelated"):
            p.intersections(a, b, "nominal")
        with self.assertRaisesRegex(ValueError, "clock-sensitive"):
            p.candidates([a, line(2, 71999) | {"projected": 72000}], {})
        self.assertEqual(p.candidates([a, line(2, 72000)], {})[0], [])


if __name__ == "__main__":
    unittest.main()
