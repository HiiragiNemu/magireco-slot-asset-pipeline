import unittest

from tools.frida_runtime_probe import audit_ac4901_button_lineage as job


class ButtonLineageTests(unittest.TestCase):
    def setUp(self):
        e = "ac4901_025"
        u = job.BUTTON+"@"+e
        self.route = dict(unit=u, button=job.BUTTON, previous=e, logical_cut="142",
                          button_cut_frames="84", measured_switch_time="False", playback_verified="False")
        self.part = dict(event=job.BUTTON, underlay_unit_id=e, presentation_frames=142)
        self.prev = dict(unit=e, old_position=25, proposed_position=73, proposed_end=800)
        self.button = dict(unit=u, old_position=31, proposed_position=74, proposed_start=800)
        self.clock = dict(cut="142", loop_start="30", loop_length="50", terminal="hash:11", advance="hash:12")

    def bind(self):
        return job.bind(self.route, self.part, self.prev, self.button, self.clock)

    def test_old_and_proposed_orders_are_distinct(self):
        self.assertFalse(self.bind())
        self.button["old_position"] = 26
        self.assertTrue(self.bind())
        self.button["proposed_start"] = 801
        with self.assertRaises(ValueError):
            self.bind()

    def test_wrong_predecessor_rejected(self):
        self.part["underlay_unit_id"] = "ac4901_026"
        with self.assertRaises(ValueError):
            self.bind()

    def test_not_interchangeable_clock_sources(self):
        for new in (dict(terminal="hash:10"), dict(advance="other:12"), dict(advance="hash:11")):
            with self.assertRaises(ValueError):
                job.bind(self.route, self.part, self.prev, self.button, dict(self.clock, **new))

    def test_hash_differs_after_compression_not_before(self):
        current = dict(asset_sha="a", intended_terminal="a", model_terminal="b", decoded_terminal="c",
                       old_button="o", decoded_button="d", published_button="h", button_pcm="m",
                       button_payload="p", **{k: "v" for k in job.bc.MODES})
        rows = [dict(current, unit="x"), dict(current, unit="y", published_button="other")]
        groups, counts = job.group_signatures(rows)
        self.assertEqual(counts["published_button"], 2)
        self.assertEqual(counts["intended_terminal"], 1)
        self.assertEqual(counts["button_pcm"], 1)
        self.assertFalse(any(x["approved"] for x in groups))


if __name__ == "__main__":
    unittest.main()
