import unittest

from tools.frida_runtime_probe import material_sizes_v633 as z


def source(identity, **kwargs):
    x = dict(identity=identity, dims="416x120", frames="20", source_sha256="hash"+identity,
             frame_sequence="frames", restriction="", prior="", hash_binding="MEASURED",
             audio="ABSENT", named_hits=1, serifu="no", canonical="", approved=False)
    x.update(kwargs)
    return x


class SizeAudit(unittest.TestCase):
    def test_decoded_picture_not_file_or_approval(self):
        old = source("a", prior="U145", dims="416x120/yuv420p")
        known = {z.key(old): old}
        for same in (True, False):
            x = source("b", source_sha256="hasha" if same else "hashb")
            z.assign(x, known)
            self.assertEqual(x["status"], "MATCH_PRIOR_PICTURE")
            self.assertEqual(x["prior_alias"], "U145")
            self.assertEqual(x["exact_file"], same)
            self.assertFalse(x["approved"])
        self.assertEqual(len(known), 1)

    def test_picture_order_canvas_and_hold_are_significant(self):
        seen = {}
        for i, kw in enumerate(({}, {"dims":"120x416"}, {"frames":"40"}, {"frame_sequence":"reverse"})):
            x = source(str(i), **kw)
            z.assign(x, seen)
            self.assertEqual(x["status"], "CHECK_CONTEXT")
        alias = source("b")
        z.assign(alias, seen)
        self.assertEqual(alias["canonical"], "0")
        self.assertEqual(alias["status"], "MATCH_OTHER_PICTURE")
        self.assertEqual(len(seen), 4)

    def test_unverified_audio_and_bad_decodes_do_not_seed_picture_alias(self):
        seen = {}
        for signal, code in (("PRESENT_OR_EMPTY","CHECK_AUDIO"), ("UNVERIFIED","CHECK_ENCODING")):
            x = source("b", audio=signal, frame_sequence="")
            z.assign(x, seen)
            self.assertEqual(x["status"], code)
        for kw in (dict(audio="PRESENT_OR_EMPTY"), dict(prior="X"), dict(restriction="HOLD"),
                   dict(hash_binding="INDEX_PATH_ONLY")):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                z.assign(source("a", **kw), seen)
        self.assertFalse(seen)

    def test_unknown_placement_is_not_a_portrait_cue(self):
        for hits, expected in ((0, "NO_DIRECT_EDGE"), (3, "CHECK_PORTRAIT_OR_FRAME")):
            x = source("a", serifu="yes", named_hits=hits, audio="ZERO")
            z.assign(x, {})
            self.assertEqual(x["status"], expected)

    def test_owner_or_host_can_block(self):
        self.assertEqual(z.restriction("ac0902", ["ac0902_serifu"], {}), "")
        for code in ("ac6003", "ac6004", "ac6005", "ac0921", "ac7204"):
            self.assertEqual(z.restriction("ac0902", [code+"_009"], {}), "QUARANTINE")
        for code in ("ac0931", "ac7107", "ac7114", "ac7117"):
            self.assertTrue(z.restriction(code, [], {}))
            self.assertTrue(z.restriction("ac0902", [code+"_001"], {}))
        self.assertEqual(z.restriction("ac0902", ["ac0908_001"], {"ac0908":True}), "HOLD")
