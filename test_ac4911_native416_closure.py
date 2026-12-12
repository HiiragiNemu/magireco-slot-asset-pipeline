from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools.frida_runtime_probe import audit_ac4911_native416_closure as audit
from tools.frida_runtime_probe import transcribe_ac4911_voice_sources as asr
from tools.frida_runtime_probe import audit_ac4911_voice_tails as tails


def fixture():
    # Membership only. Simulate repeated selectors without specifying playback order.
    names = [f"ac4911_{n:03}" for n in range(1, 14)]
    events = {name: dict(event_key=f"k{n:02}") for n, name in enumerate(names, 1)}
    variants = [5, 6, 9, 10, 11]
    groups = [[1, 12, v, 2] for v in variants]
    groups.extend([1, out, 13, v, out] for v in variants for out in (4, 7, 8))
    groups.append([3, 5, 2, 5])
    groups.extend([3, v, 4, 13, v] for v in variants)
    cells = []
    for i, group in enumerate(groups):
        for j, k in enumerate(group):
            name = names[k-1]
            code = events[name]["event_key"]
            cells.append(dict(scene_name=name, code_ascii_le=code, row_index=i, selector_raw=j,
                              code_hex=hex(int.from_bytes(code.encode("ascii"), "little")), route_status="ok"))
    return events, cells


class Ac4911Tests(unittest.TestCase):
    def test_selectors_are_membership_not_an_edit_list(self):
        events, cells = fixture()
        routes, witness = audit.route_sets(cells[::-1], events)
        self.assertEqual(len(routes), 26)
        self.assertEqual(sum(r["cells"] for r in routes), 124)
        self.assertEqual(sum(r["distinct"] for r in routes), 103)
        self.assertEqual(witness, [0, 1, 12, 16, 25])
        self.assertEqual(set.union(*(set(routes[i]["membership"].split("|")) for i in witness)), set(events))
        self.assertEqual([r["outcome"] for r in routes[5:8]], ["under", "large", "mokyu"])

    def test_reject_ambiguous_or_dropped_cells(self):
        for key, value in (("selector_raw", 1), ("code_hex", "0x1"), ("code_ascii_le", "k99"),
                           ("scene_name", "wrong"), ("route_status", "unresolved")):
            events, cells = fixture()
            cells[0][key] = value
            with self.assertRaises(ValueError):
                audit.route_sets(cells, events)
        events, cells = fixture()
        with self.assertRaises(ValueError):
            audit.route_sets(cells[:-1], events)

    def test_no_assumption_on_keyless_host_or_loop_count(self):
        self.assertIsNone(audit.tail(None, 110856, 120, 30)["natural_end_frames"])
        self.assertEqual(audit.tail(6, 411073, 110, 188),
                         dict(natural_end_frames=262.920625, beyond_parent=True, beyond_child=True))
        self.assertEqual(audit.tail(6, 260712, 120, 188),
                         dict(natural_end_frames=168.945, beyond_parent=True, beyond_child=False))
        self.assertFalse(audit.tail(6, 114*1600, 120, 188)["beyond_parent"])
        with self.assertRaises(ValueError):
            audit.tail(-1, 1, 1, 1)

    def test_voice_sources_once_per_hash_preserving_shared_callback(self):
        with tempfile.TemporaryDirectory() as d:
            data = dict(cues=[], sources={})
            for k in sorted(asr.EXPECTED):
                path = Path(d)/f"{k}.ogg"
                path.write_bytes(str(k).encode())
                data["sources"][str(k)] = dict(path=str(path), sha256=asr.digest(path), samples=1, sound_id=k)
                data["cues"].append(dict(request=k, sound_id=k, bus="VOICE", samples=1))
            data["cues"].extend([data["cues"][0], dict(bus="SE")])
            self.assertEqual(len(asr.collect(data)), 8)
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "voice changed"):
                asr.collect(data)
            data["cues"] = [q for q in data["cues"] if q.get("request") != 8209]
            with self.assertRaisesRegex(ValueError, "voice set"):
                asr.collect(data)

    def test_source_tail_is_not_a_derived_cut_point(self):
        pcm = np.zeros((411073, 2), dtype=np.float32)
        pcm[166400:168800] = .125
        tail = tails.tail_metrics(pcm, 6, 110, 188)
        self.assertEqual(tail["beyond_child_samples"], 119873)
        self.assertEqual(tail["full_50ms_bins_over_minus26_dBFS"], 1)
        self.assertEqual(tail["last_hot_bin_end_sample"], 168800)
        self.assertEqual(tail["discarded_energy_fraction"], 1.0)
        self.assertIsNone(tails.tail_metrics(pcm, 6, 120, 188)["last_hot_bin_end_sample"])
        with self.assertRaises(ValueError):
            tails.tail_metrics(pcm, None, 110, 188)
        with self.assertRaises(ValueError):
            tails.tail_metrics(pcm[:100], 6, 110, 188)

    def test_no_invented_speaker_or_event_timing(self):
        draft = audit.load(tails.TOOL/"translations/ac4911_listening_draft_v302.json")
        registry = audit.load(tails.TOOL/"speaker_display_registry_v1.json")["speakers"]
        codes = {str(k): dict(code="1_iro") for k in asr.EXPECTED}
        codes["2439"]["code"] = "15100"
        codes["8209"]["code"] = "26401_sqb"
        lines = tails.check_text(draft, codes, registry)
        self.assertIsNone(lines[2439]["speaker"])
        lines[2439]["speaker"] = "iro"
        with self.assertRaisesRegex(ValueError, "unproved"):
            tails.check_text(draft, codes, registry)
        lines[2439]["speaker"] = None
        lines[2760]["start_frame"] = 0
        with self.assertRaisesRegex(ValueError, "timing"):
            tails.check_text(draft, codes, registry)

    def test_preserve_existing_output(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "immutable"):
                audit.publish({}, Path(d))
