import unittest

from tools.frida_runtime_probe import audit_ac5102_unplaced_sources as audit


class TestCaptionSite(unittest.TestCase):
    def setUp(self):
        self.host = dict(event=audit.EMPTY[0], host=audit.EMPTY[1], address="0x10", frames="30",
                         start="1", fields="[1,30,1,30,1,30,-1]", calls="0", layers="0",
                         sha256="host", key_offset="123")
        self.timing = dict(gdb_record_offset_hex="0x10", timeline_confidence="exact_gdb_frame_only",
                           display_text=audit.BLANK, srt_text=audit.BLANK, sound_request_id="",
                           start_frame="1.0", end_frame="30.0")

    def test_only_the_known_site_can_have_no_call(self):
        self.assertEqual(audit.resolve(self.host, self.timing, None, None), "PLACEHOLDER_NO_LOCAL_VOICE")
        for change in (dict(event="ac5102_157"), dict(calls="1"), dict(layers="1")):
            with self.assertRaisesRegex(ValueError, "callback gap"):
                audit.resolve(self.host | change, self.timing, None, None)
        with self.assertRaisesRegex(ValueError, "callback gap"):
            audit.resolve(self.host, self.timing, None, dict(request="4346"))

    def test_placeholder_text_does_not_mute_actual_voice(self):
        host = self.host | dict(event="ac5102_157", host="cap5102_magiatc_san_024", calls="1")
        call = dict(function_name="reqSound", exec_frame="0", sound_request_match_count="1",
                    sound_request_id="4345", sound_resource_id="18203")
        site = dict(request="4345", sound_id="18203", host_sha256="host", address="0x10",
                    key_offset="123", parent_frame="1", start_sample="1600")
        self.assertEqual(audit.resolve(host, self.timing, call, site), "BOUND_REQUEST_NOT_TRANSCRIPT")
        for change in (dict(request="4346"), dict(start_sample="0"), dict(key_offset="124"),
                       dict(host_sha256="other"), dict(address="0x11")):
            with self.assertRaisesRegex(ValueError, "voice binding"):
                audit.resolve(host, self.timing, call, site | change)
        with self.assertRaisesRegex(ValueError, "clock drift"):
            audit.resolve(host, self.timing | dict(end_frame="31"), call, site)

    def test_duplicate_instance_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit.index([self.host, self.host])

    def test_new_audio_reference_is_not_silently_ignored(self):
        reqs = {4346: [[0]*20+[4346, 0]]}
        audit.check_unused([], [], [], reqs)
        for args in (([dict(sound_request_id="", sound_resource_id="18204")], [], [], reqs),
                     ([], [dict(parent_request_id="4346", leaf_request_id="1")], [], reqs),
                     ([], [], [dict(parent_request="", request="4346")], reqs),
                     ([], [], [], reqs | {1: [[0]*20+[0, 4346]]})):
            with self.assertRaisesRegex(ValueError, "new reference"):
                audit.check_unused(*args)

    def test_matched_index_or_name_requires_review(self):
        src = dict(identity="patch:187", source="one_lp")
        dep = dict(package="patch", package_index="189", dgm_name="one_MR_lp", official_name="one_MR_lp")
        audit.no_edge(src, [], [dep], [])
        for args in (([], [dep | dict(package_index="187")], []), ([], [dep | dict(dgm_name="one_lp")], []),
                     ([dict(name="one_lp")], [], []), ([], [], [dict(source="patch:187")])):
            with self.assertRaisesRegex(ValueError, "new edge"):
                audit.no_edge(src, *args)


if __name__ == "__main__":
    unittest.main()
