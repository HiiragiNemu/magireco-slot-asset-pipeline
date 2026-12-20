import unittest

from tools.frida_runtime_probe import audit_native416_news_terminal_pairs as audit


class TerminalPairs(unittest.TestCase):
    def test_select_by_path_not_row_delta(self):
        row = dict(row="52", selectors="1|4|6", native="A|B|"+audit.END, retained="A|B")
        v = dict(row="52", registered="1:A|4:B|6:"+audit.END, asked="6", effective="6", col="6", layer="27",
                 kind="199", observed="False", playback_proven="False", event=audit.END, final_event=audit.END,
                 role="FINAL_IF_CHANGED")
        control = dict(row="9", native="A|B", selectors="1|4", terminal_deferred="False")
        self.assertEqual(audit.endpoint([control, row], row, v), ("9", "B"))
        for bad in ([], [control, control], [control | dict(selectors="1|3")]):
            with self.assertRaises(ValueError):
                audit.endpoint(bad, row, v)
        with self.assertRaises(ValueError):
            audit.endpoint([control], row, v | dict(registered="1:A|4:B"))

    def test_only_final_successor_can_differ(self):
        a = dict(row="1", position="0", event="A", request="8", successor="B", local="0")
        b = a | dict(position="1", event="B", successor="")
        seq = [a, b, a | dict(row="7"), b | dict(row="7", successor=audit.END)]
        self.assertEqual([x["terminal_edge"] for x in audit.compare(seq, "7", "1", "B")], [False, True])
        for bad in (seq[:-1], seq+[a], seq[:-1]+[seq[-1] | dict(local="1")]):
            with self.assertRaises(ValueError):
                list(audit.compare(bad, "7", "1", "B"))

    def test_empty_is_not_absent(self):
        self.assertNotIn("35", audit.states(dict(touched="5", states="EMPTY_ROOT")))
        for keys in ("5|5", "5"):
            with self.assertRaises(ValueError):
                audit.states(dict(touched=keys, states="OTHER_ROOT|EMPTY_ROOT"))


if __name__ == "__main__":
    unittest.main()
