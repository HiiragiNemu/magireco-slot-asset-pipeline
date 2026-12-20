import unittest

from tools.frida_runtime_probe import audit_native416_caption_origins as a


def node(text, label=""):
    data = label.encode()
    cb = b"reqSound\0\1\3"+bytes([len(data)])+data if data else b""
    return bytes([48, 0, 0, int(bool(data)), 0])+text.encode()+b"\0\0"+cb


def row(text, display):
    chars = "" if text == a.EMPTY else "".join(sorted(set(text)))
    return dict(display_text=display, glyph_dependency_count=str(len(chars)), glyph_characters_unique=chars)


class CaptionOriginTests(unittest.TestCase):
    def test_empty_layer_vs_empty_placeholder(self):
        label = "88_a_b_いいね-"
        result = a.assess(node(a.EMPTY, label), row(a.EMPTY, "いいね"), label)
        self.assertEqual(result["origin"], "LABEL_IN_CATALOG")
        self.assertTrue(result["needs_wording_evidence"])
        self.assertTrue(result["open_suffix"])
        self.assertFalse(result["use_catalog_as_verbatim"])
        self.assertEqual(a.assess(node(a.EMPTY), row(a.EMPTY, a.gap.BLANK), "")["origin"], "EMPTY_NO_CALL")
        with self.assertRaisesRegex(ValueError, "unexplained"):
            a.assess(node(a.EMPTY, label), row(a.EMPTY, "別"), label)

    def test_boundary_does_not_consume_words_from_the_following_page(self):
        label = "01_a_b_かつて希望をいだきいつか-"
        first = "かつて希望をいだき"
        result = a.assess(node(first, label), row(first, first+"いつか"), label)
        self.assertEqual(result["origin"], "LABEL_OVERRIDES_GLYPHS")
        self.assertEqual(result["text"], first)
        self.assertFalse(result["use_catalog_as_verbatim"])

    def test_leading_punctuation_whitespace_and_silent_ellipsis(self):
        for raw, old, reason in [("……", "", "OMITTED_ELLIPSIS"), ("…で 誰？", "で 誰？", "TEXT_DIFFERENCE"),
                                 ("４％", "４", "TEXT_DIFFERENCE"), ("あ　 い", "あ い", "SPACE_ONLY"),
                                 ("あい", "あい", "EXACT")]:
            result = a.assess(node(raw), row(raw, old), "")
            self.assertEqual(result["origin"], reason)
            self.assertEqual(result["text"], raw)

    def test_wrong_character_set_marker_and_length_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "character"):
            a.assess(node("あ"), row("い", "あ"), "")
        with self.assertRaisesRegex(ValueError, "marker"):
            a.field(node("あ")+node("い"), "")
        with self.assertRaisesRegex(ValueError, "callback"):
            a.field(node("あ", "一"), "")
        with self.assertRaisesRegex(ValueError, "label"):
            a.field(node("あ", "一").replace(b"\x03\x03", b"\x03\x01"), "一")
        with self.assertRaisesRegex(ValueError, "unterminated"):
            a.field(node("あ")[:-2], "")
