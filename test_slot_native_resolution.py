import unittest

from tools.frida_runtime_probe import audit_slot_native_resolution as scan


def picture(w=416, h=232):
    return scan.SEQUENCE + ((w << 12) | h).to_bytes(3, "big") + b"\x15"


def packet(tag, payload, channel=0):
    head = bytearray(32)
    head[:4] = tag
    head[4:8] = (24+len(payload)).to_bytes(4, "big")
    head[9] = 24
    head[12] = channel
    return bytes(head) + payload


class EncodedDimensions(unittest.TestCase):
    def test_no_confusion_with_metadata_or_audio(self):
        raw = packet(b"CRID", picture(1920, 1080)) + packet(b"@SFA", picture(1280, 720))
        raw += packet(b"@SFV", picture()+picture()[:2]) + packet(b"@SFV", picture()[2:])
        raw += packet(b"@ALP", picture())
        x = scan.entry(dict(width="416", height="232", media_open_status="PASS",
                            package="patch", package_index="4", official_name="test", group="test"), raw)
        self.assertEqual((x["width"], x["height"], x["color_headers"], x["alpha_headers"]), (416, 232, 2, 1))

    def test_hd_detection_and_unsupported_extensions(self):
        for w, h in ((1920, 1080), (1280, 720), (720, 1280), (512, 416)):
            self.assertEqual(scan.dimensions(picture(w, h)), (w, h, 1))
        for data in (picture()+picture(1280, 720), picture()+b"\0\0\1\xb5\x10", picture()[:-1], picture(0, 0)):
            with self.assertRaises(ValueError):
                scan.dimensions(data)

    def test_extra_video_stream_fails_closed(self):
        raw = packet(b"CRID", b"") + packet(b"@SFV", picture()) + packet(b"@ALP", picture())
        for tail in (packet(b"@SFV", picture(1280, 720), 1), packet(b"@FOO", picture()), b"\0"):
            with self.assertRaises(ValueError):
                scan.streams(raw+tail)
        with self.assertRaises(ValueError):
            scan.streams(raw[:-3])

    def test_alpha_is_not_an_hd_variant(self):
        stub = dict(width="416", height="232", media_open_status="PASS")
        raw = packet(b"CRID", b"") + packet(b"@SFV", picture()) + packet(b"@ALP", picture(1920, 1080))
        with self.assertRaises(ValueError):
            scan.entry(stub, raw)
