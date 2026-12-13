import json
import struct
import unittest

from tools.frida_runtime_probe import audit_ac1102_ranch_replay as audit


class RanchTests(unittest.TestCase):
    def test_both_structural_holds_bind_count_and_flag_bytes(self):
        for e, (name, n) in audit.geo.HOLDS.items():
            fields = [0, n-1, 0, n-1, 0, n-1, -1]
            h = dict(event=e, host=name, role="primary", status="STRUCTURAL_KEY", frames=str(n),
                     key_offset=4, fields=json.dumps(fields), flags="[0,1,1]", loop="0")
            raw = struct.pack("<I7f4B", 1, *fields, 0, 1, 1, 0)
            audit.geo.require_hold(h, 0, raw)
            for cut in [raw[:-1], b"\x02"+raw[1:], raw[:-2]+b"\x00\x00"]:
                with self.assertRaisesRegex(ValueError, "hold key"):
                    audit.geo.require_hold(h, 0, cut)
            for k, v in [("role", "secondary"), ("flags", "[0,1,0]"), ("fields", "[0]"),
                         ("host", "ANTEN"), ("frames", str(n+1)), ("loop", "1")]:
                with self.assertRaisesRegex(ValueError, "hold key"):
                    audit.geo.require_hold(dict(h, **{k: v}), 0, raw)
            with self.assertRaisesRegex(ValueError, "hold key"):
                audit.geo.require_hold(h, 1, raw)

    def test_chronology_is_strict_but_allows_other_options_in_between(self):
        self.assertTrue(audit.chronological("ACD", "ABCDE"))
        self.assertFalse(audit.chronological("ADC", "ABCDE"))
        self.assertFalse(audit.chronological("AAC", "ABCDE"))
        with self.assertRaises(ValueError):
            audit.chronological("AXC", "ABCDE")

    def test_missing_variant_or_different_alpha_does_not_collapse_a_loop(self):
        a = list(range(450))
        b = a[:1]+list(range(1000, 1064))+a[65:]
        tracks = {"main:2515": a, "main:2517": b}
        self.assertEqual(audit.compare_loops(tracks)["shared_tail_frames"], 385)
        for i in (0, 1, 65, 137, 449):
            copy = b[:]
            copy[i] = a[i] if b[i] != a[i] else -2
            with self.assertRaisesRegex(ValueError, "loop"):
                audit.compare_loops({**tracks, "main:2517": copy})

    def test_splice_requires_exact_audio_text_and_visual_keys(self):
        keys = list(range(3400))
        rows = []
        for i, (event, (other, a, b, n)) in enumerate(audit.PAIR.items()):
            l, r = 1000*i, 1000*i+500
            rows += [dict(event=event, start_frame=l, end_frame_exclusive=l+a+n),
                     dict(event=other, start_frame=r, end_frame_exclusive=r+b+n)]
            keys[r+b:r+b+n] = keys[l+a:l+a+n]
        self.assertEqual(sum(q["frames"] for q in audit.verify_pairs(keys, rows)[0]), 564)
        keys[3100:3130] = keys[3000:3030]
        with self.assertRaisesRegex(ValueError, "additional"):
            audit.verify_pairs(keys, rows)
        keys[2176] = -1
        with self.assertRaisesRegex(ValueError, "boundary"):
            audit.verify_pairs(keys, rows)

    def test_replayed_callback_log_is_not_a_second_cue(self):
        ctx = [dict(kind="forced_event_context_started", unix_ms=11),
               dict(kind="scene_request_executed", unix_ms=54)]
        with self.assertRaisesRegex(ValueError, "unexpected playback"):
            audit.match_sounds(ctx+[dict(kind="forced_sound_play")]*4, [], [{}, {}, {}], {}, {})
