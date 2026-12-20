import unittest

from tools.frida_runtime_probe import audit_native416_news_edit_map as plan


class NewsEditMap(unittest.TestCase):
    def test_option_never_double_assigns_a_body(self):
        rows = list(plan.ab_units({"ab": "b", "ac": "c"}))
        self.assertEqual([x[0] for x in rows], ["DD", "DE", "ED", "EE"])
        self.assertEqual(rows[1][1], {"b": "b", "c": "ac"})

    def test_unverified_terminal_or_wrong_projection_rejected(self):
        row = dict(row="r", retained="a|ab", native="a|ab", terminal_deferred="False", selectors="1|2")
        order = ["a", plan.INTRO, "b"]
        refs = {("r", str(i)): dict(native=row["native"], event=e, mode=mode, projection="|".join(order))
                for i, (e, mode) in enumerate([("a", "BODY"), ("ab", "EMBEDDED")])}
        data, = plan.route_map([row], order, {"ab": "b"}, refs)
        self.assertEqual(data["required_alt"], "ab")
        with self.assertRaises(ValueError):
            plan.route_map([row], order[::-1], {"ab": "b"}, refs)
        with self.assertRaises(ValueError):
            plan.route_map([dict(row, terminal_deferred="True")], order, {"ab": "b"}, refs)

    def test_one_picture_excludes_mismatching_content(self):
        spans = {plan.INTRO: (0, 2), "b": (2, 3), "ab": (3, 5)}
        old = {k: dict(start_frame=i, end_frame_exclusive=j) for k, (i, j) in spans.items()}
        frames = [dict(prior_frame=i, frame=i-a, event=k, held_tuple="h", aligned_tuple="xyzxz"[i])
                  for k, (a, b) in spans.items() for i in range(a, b)]
        kept = {k: old[k] for k in (plan.INTRO, "b")}
        rows, n = plan.visual_map(frames, old, kept, {"ab": "b"}, 1)
        self.assertEqual((len(rows), n), (4, 3))
        frames[4]["aligned_tuple"] = "y"
        with self.assertRaises(ValueError):
            plan.visual_map(frames, old, kept, {"ab": "b"}, 1)

    def test_signed_preroll_is_not_sent_to_the_primary(self):
        cue = dict(unit="ab", request="10390", bus="SE", start_sample=0, destination_sample=0,
                   samples=122299, sha256="h")
        args = ({"ab": dict(start_frame=0, end_frame_exclusive=140)},
                {plan.INTRO: dict(start_frame=0, end_frame_exclusive=77)},
                {"ab": "b"}, {(plan.INTRO, "10390"): cue})
        row = plan.map_call(cue, *args)
        self.assertEqual(row["body_relative"], -32000)
        self.assertFalse(row["stack_allowed"] or row["emit"])
        with self.assertRaises(ValueError):
            plan.map_call(dict(cue, bus="BGM"), *args)


if __name__ == "__main__":
    unittest.main()
