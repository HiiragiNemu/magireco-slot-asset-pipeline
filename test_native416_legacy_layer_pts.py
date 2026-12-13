import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.frida_runtime_probe import audit_native416_legacy_layer_pts as audit


def packet(tag, body, clock=0, kind=0):
    return (tag + (24+len(body)).to_bytes(4, "big") + bytes([0, 24, 0, 0, 0, 0, 0, kind])
            + clock.to_bytes(4, "big") + (3000).to_bytes(4, "big") + bytes(8) + body)


def sample():
    data = packet(b"CRID", b"test", kind=1) + packet(b"@SFA", b"excluded_audio")
    for tick in (0, 99, 199):
        data += packet(b"@SFV", b"V", tick) + packet(b"@ALP", b"A", tick)
    return data + b"".join(packet(t, b"#CONTENTS END", kind=2) for t in audit.CHANNELS)


def framehash(ticks):
    buf = ""
    for j, times in enumerate(ticks):
        buf += f"#dimensions {j}: 416x232\n#tb {j}: 1/30\n"
        for t in times:
            buf += f"{j}, {t}, {t}, 1, {audit.FRAME}, " + "4"*64 + "\n"
    return buf


class HistoricalLayerTests(unittest.TestCase):
    def test_chunk_clock_distinguishes_decoder_gap_from_content_gap(self):
        data = sample()
        streams, audio = audit.elementary(data, 3)
        self.assertEqual(streams, {b"@SFV": b"VVV", b"@ALP": b"AAA"})
        self.assertEqual(audio, 1)
        for bad in (data[:-1], data+b"trailing", data+packet(b"@ALP", b"A"),
                    data.replace(packet(b"@ALP", b"A", 99), packet(b"@ALP", b"A", 199))):
            with self.assertRaises(ValueError):
                audit.elementary(bad, 3)

    def test_decode_must_agree_across_alpha_and_color(self):
        def classify(a, b):
            return audit.decode_clock(framehash([a, b]), (3, 416, 232))[0]
        self.assertEqual(classify([0, 1, 2], [0, 1, 2]), "ORDINAL")
        self.assertEqual(classify([0, 2, 3], [0, 2, 3]), "MISSING_TICK_1")
        for a, b in (([0, 2, 3], [0, 1, 2]), ([0, 1], [0, 1]), ([0, 3, 4], [0, 3, 4])):
            with self.assertRaises(ValueError):
                classify(a, b)

    def test_unknown_demux_error_stops(self):
        message = b"[in#2/usm @ 0000abc] Error during demuxing: Invalid data found when processing input\r\n"
        self.assertEqual(audit.demux_notes(message), 1)
        self.assertEqual(audit.demux_notes(b""), 0)
        with self.assertRaises(ValueError):
            audit.demux_notes(message + b"decoder rejected a packet")

    def test_shift_only_on_movie_inputs_preserving_previous_underlay(self):
        base = "[0:v:0]trim=start_frame=41:end_frame=42,setpts=PTS-STARTPTS[base];"
        graph = (base+"[1:v:0]format=rgb24,vflip[c];[1:v:1]format=gray,vflip[a];"
                 "[c][a]alphamerge,trim=start_frame=12:end_frame=18,setpts=PTS-STARTPTS+36/30/TB[v]")
        fixed = audit.ordinal(graph, 1, 1)
        self.assertTrue(fixed.startswith(base))
        self.assertEqual(fixed.count("vflip,settb=1/30,setpts=N"), 2)
        self.assertIn("trim=start_frame=12:end_frame=18,settb=1/30,setpts=N+36[v]", fixed)
        for bad in (fixed, graph.replace(":1]format", ":0]format"), graph.replace("30/TB", "25/TB")):
            with self.assertRaises(ValueError):
                audit.ordinal(bad, 1, 1)

    def test_recorded_command_is_not_executed_and_order_matters(self):
        with TemporaryDirectory() as folder:
            log = Path(folder)/"render.txt"
            log.write_text("never_run -i a.usm -i b.usm -filter_complex filter[v];audio", encoding="utf-8")
            paths = [Path("a.usm"), Path("b.usm")]
            audit.compare_log(log, "filter[v]", paths, {})
            with self.assertRaises(ValueError):
                audit.compare_log(log, "filter[v]", paths[::-1], {})
            with self.assertRaises(ValueError):
                audit.compare_log(log, "different[v]", paths, {})

    def test_yuv_difference_not_equal_to_all_frames_wrong(self):
        old = np.zeros((35, 5), dtype=np.uint8)
        new = old.copy()
        new[:3] = [255], [2], [1]
        published = old.copy()
        published[1:3] = 1
        row = audit.measure(old, new, published)
        self.assertEqual((row["changed"], row["closer_old"], row["closer_ordinal"], row["changed_ties"]),
                         (3, 1, 1, 1))
        self.assertEqual((row["delta_ge_2"], row["ge_2_closer_old"], row["total_abs_difference"]),
                         (2, 1, 1290))
        with self.assertRaises(ValueError):
            audit.measure(old, new[:-1], published)

    def test_chroma_is_not_visible_luma(self):
        frames = np.full((4, audit.FRAME), 128, np.uint8)
        frames[:, :audit.PIXELS] = 16
        with self.assertRaises(ValueError):
            audit.clear_start(frames)
        frames[1, 0] = 80
        self.assertEqual(audit.clear_start(frames), 2)
