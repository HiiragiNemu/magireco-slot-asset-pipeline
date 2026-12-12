import unittest

from tools.frida_runtime_probe import audit_native416_external_hosts as audit


class ExternalHosts(unittest.TestCase):
    def setUp(self):
        self.route = dict(kind="0", row_index="5", selector_raw="4", code_ascii_le="ABCDEFGH",
                          code_hex="0x4847464544434241", base_name="parent", scene_name="label",
                          route_status="ok")
        self.event = dict(event_key="ABCDEFGH", root="parent", main_animations="a;b;c",
                          main_animation_count="3", primary_animation="a", overlays="")

    def parse(self, routes, event):
        return audit.bindings(routes, [event], ["parent"], {"parent"})

    def test_eventinfo_not_label_and_multiple_locations(self):
        rows = [self.route, dict(self.route, row_index="6")]
        events, locations = self.parse(rows, self.event)
        e = events["ABCDEFGH"]
        self.assertEqual((len(events), len(locations)), (1, 2))
        self.assertEqual((e["main"], e["different"], e["slots"]), ("a;b;c", True, ["5:4", "6:4"]))

    def test_slot_and_key_mismatch(self):
        for changes in ({"kind": "-1"}, {"code_hex": "0x12"}, {"route_status": "unbound"}):
            with self.assertRaises(ValueError):
                self.parse([dict(self.route, **changes)], self.event)
        with self.assertRaises(ValueError):
            self.parse([self.route, self.route], self.event)
        with self.assertRaises(ValueError):
            self.parse([self.route, dict(self.route, row_index="7", scene_name="probe")], self.event)

    def test_inconsistent_main(self):
        for changes in ({"main_animations": "a;a;b"}, {"main_animation_count": "1"},
                        {"root": "elsewhere"}, {"primary_animation": "label"}):
            with self.assertRaises(ValueError):
                self.parse([self.route], dict(self.event, **changes))

    def test_match_by_ordinal_not_suffix(self):
        cut = dict(name="other_009", scene_start_frame=0, frame_count=24)
        link = dict(type3_ordinal=7, target_name=cut["name"], instance_offset_frames=5)
        scene = dict(name="family_002", scene_references=[link], presentation_frame_count=29)
        self.assertEqual(audit.resolve(scene, {7: cut}), (cut, 5))
        for change in ({"target_name": "family_002"}, {"instance_offset_frames": 0}):
            with self.assertRaises(ValueError):
                audit.resolve(dict(scene, scene_references=[dict(link, **change)]), {7: cut})
        with self.assertRaises(ValueError):
            audit.resolve(dict(scene, scene_references=[link, link]), {7: cut})


if __name__ == "__main__":
    unittest.main()
