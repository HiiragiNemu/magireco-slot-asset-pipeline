import unittest

from tools.frida_runtime_probe import audit_native416_movie_lookup as audit


class MovieLookupTests(unittest.TestCase):
    def test_no_suffix_or_case_fallback(self):
        table = {"Fx": dict(package="patch", package_index="1"),
                 "Fx_add": dict(package="main", package_index="9")}
        hit = dict(source="Fx_add", identity="main:9", status="STRUCTURAL_KEY")
        self.assertEqual(audit.classify(hit, table), "TABLE_HIT_ONLY")
        absent = dict(source="Fx_add_LP", identity="", status="NO_TABLE_NAME")
        for name in ("Fx_add_LP", "fx", "Fx_ADd"):
            self.assertEqual(audit.classify(dict(absent, source=name), table), "DEFAULT_EXACT_NAME_MISS")
        for layer in (dict(hit, identity="patch:1"), dict(absent, source="Fx"),
                      dict(absent, source="Fx.usm"), dict(absent, source="x\0Fx"), dict(hit, source="fx")):
            with self.assertRaises(ValueError):
                audit.classify(layer, table)

    def test_only_resource_name_not_display_label(self):
        row = dict(authored="layer_MF", source="layer_MR", identity="main:8", status="HOLD_SPAN_MISMATCH")
        table = {"layer_MR": dict(package="main", package_index="8")}
        self.assertEqual(audit.classify(row, table), "TABLE_HIT_ONLY")
        with self.assertRaises(ValueError):
            audit.classify(dict(row, source=row["authored"]), table)

    def test_separate_authored_sibling_not_alias(self):
        x = dict(name="a_add", bound_same_span="a", event="x", host="h", slot="5", child_order="1",
                 host_first="0", host_frames="10", local_first="0", local_end="10", mode="1",
                 loop="0", tag="0", rectangle="r", parameter_sha256="hash", renderer_state="3", identity="")
        peer = dict(x, name="a", identity="main:1", tag="1", renderer_state="1")
        self.assertIs(audit.exact_peer(x, [peer]), peer)
        for change in (dict(local_end="9"), dict(host_first="1"), dict(child_order="0"),
                       dict(tag="0"), dict(identity=""), dict(parameter_sha256="different"),
                       dict(event="y"), dict(renderer_state="3")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.exact_peer(x, [dict(peer, **change)])
        with self.assertRaises(ValueError):
            audit.exact_peer(x, [peer, peer])

    def test_string_set_is_never_an_open_result(self):
        entry = dict(kind="z2d_string_set", symbol="_ZN2zg10CZ2DString9SetStringEPKc",
                     text_utf8="[abc.dgm]", unix_ms=1030, read_error="")
        x = dict(official_name="abc", dgm_name="abc.dgm", source_exists="yes", line_number=3, relative_ms=30)
        for hit in (True, False):
            out = audit.observation(dict(x, source_exists="yes" if hit else ""), entry, 1000,
                                    {"abc": 0} if hit else {})
            self.assertEqual(out["table_hit"], hit)
            self.assertEqual(out["open_result"], "NOT_OBSERVED")
            self.assertEqual(out["displayed"], "NOT_OBSERVED")
        for change in (dict(unix_ms=1031), dict(text_utf8="[ABC.dgm]"), dict(read_error="bad"),
                       dict(kind="movie_open"), dict(symbol="other")):
            with self.assertRaisesRegex(ValueError, "name write"):
                audit.observation(x, dict(entry, **change), 1000, {"abc": 0})


if __name__ == "__main__":
    unittest.main()
