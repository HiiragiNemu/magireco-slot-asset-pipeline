import struct
import unittest

from tools.frida_runtime_probe import audit_ac0912_counter_scope as scope


def sample(overlays=scope.BASE, value=0):
    names = ["left", "primary", "button"]
    strings = [s.encode() for s in ("group", *names, *overlays)]
    words = [0, 3, 1, 2, 3, len(overlays)]
    for i in range(len(overlays)):
        words.extend((i+4, value))
    payload = struct.pack(f"<{len(words)}I", *words)
    data = struct.pack("<4sII4sI", b"EVT_", 20+len(payload), 1, b"ANIM", 8+len(payload))+payload
    return data, strings, dict(root="group", primary_animation="primary", main_animation_count=3,
                               main_animations=";".join(names), overlay_count=len(overlays), sound_count=0,
                               overlays=";".join(f"{key}:{value}" for key in overlays))


class Scope(unittest.TestCase):
    def test_shared_digit_alias_is_not_a_new_physical_source(self):
        separate = [scope.digit_hosts(k, False) for k in scope.BASE[1:]]
        shared = [scope.digit_hosts(k, True) for k in scope.BASE[1:]]
        self.assertEqual(len(set().union(*separate)), 40)
        self.assertEqual(shared, [separate[0]]*4)

    def test_three_scenes_non_first_primary(self):
        names, targets, controls = scope.animation(*sample(scope.SUB))
        self.assertEqual((names[1], targets, controls), ("primary", scope.SUB, 0))

    def test_partial_or_reordered_or_nonzero_rejected(self):
        for args in (sample(scope.BASE[1:]), sample(scope.BASE[::-1]), sample(value=1)):
            with self.assertRaisesRegex(ValueError, "different counter"):
                scope.animation(*args)
        self.assertIsNone(scope.animation(*sample(("unrelated",))))

    def test_offsets_do_not_extend_parent(self):
        self.assertEqual(scope.interval(40, 0, 240, 280)["shared_frames"], 240)
        value = scope.interval(0, 480, 600, 600)
        self.assertEqual((value["first"], value["motion_end_exclusive"], value["overhang"]), (480, 720, 120))
        with self.assertRaises(ValueError):
            scope.interval(2, 0, 240, 240)

    def test_motion_slot_and_time(self):
        words = (6, 721154, 0, 1, 7, 246, 7, 246, 7, 246, -1, 0, 3, 1, 0, 121)
        self.assertEqual(scope.motion_start(words, 121), 7)
        with self.assertRaises(ValueError):
            scope.motion_start(words, 120)
        with self.assertRaises(ValueError):
            scope.motion_start((*words[:7], 247, *words[8:]), 121)
