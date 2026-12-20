import unittest

from tools.frida_runtime_probe import audit_native416_page_continuations as audit


class ContinuationTests(unittest.TestCase):
    def test_strictly_inside_one_source(self):
        v = dict(start=1600, end=4800)
        self.assertIs(audit.covering([v], 2), v)
        for t in (0, 1, 3):
            with self.assertRaises(ValueError):
                audit.covering([v], t)
        for second in (dict(v), dict(v, start=3200)):
            with self.assertRaises(ValueError):
                audit.covering([v, second], 2)

    def test_only_declared_tail_can_differ(self):
        row = dict(event="e", host="h2", candidate="q", trigger="h1", trigger_sha256="p",
                   source_sha256="s", start=1600, end=6100, first=2, key_end=3)
        voice = dict(event="e", request="q", host="h1", parent_sha256="p", sha256="s",
                     sample=17600, samples=4500, chapter_first=10, chapter_end=20)
        for g, b, delta in (("9", 13, 0), ("40", 14, 1), ("40", 15, None), ("9", 14, None)):
            page = dict(group=g, page="1", ordinal="2", request="q", first=12, end=b, part="2")
            lines = {}
            for lang in ("ja", "zh"):
                text = lang+"：一\n二"
                page[lang+"_sha256"] = audit.sha(text.encode())
                lines[g, "1", lang] = dict(text=text, first=12, end=b)
            if delta is None:
                with self.assertRaisesRegex(ValueError, "page end"):
                    audit.edited(row, "一 二", page, voice, lines)
            else:
                self.assertEqual(audit.edited(row, "一 二", page, voice, lines)["extension"], delta)
                with self.assertRaisesRegex(ValueError, "glyph"):
                    audit.edited(row, "三", page, voice, lines)

    def test_ambiguous_occurrence(self):
        with self.assertRaisesRegex(ValueError, "ambiguous key"):
            audit.index([dict(k=1), dict(k=1)], "k")
