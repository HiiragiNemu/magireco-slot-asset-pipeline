import unittest

from tools.frida_runtime_probe import audit_native416_release_order as audit


class NativeReviewOrderTests(unittest.TestCase):
    def test_static_grid_includes_last_column_even_if_usually_empty(self):
        cells = [dict(row_index=0, selector_raw=9, route_status="ok", event_info_index=1, code_hex="0xc")]
        indices = [[0]*9+[1]]
        match = audit.policy.match_cells
        self.assertEqual(match(indices, cells, 2, [0, 12].__getitem__), [[0]*9+[12]])
        for grid, rows in ((indices, []), (indices, cells*2), ([[0]*10], cells),
                           ([[0]*9+[2]], cells), (indices, [dict(cells[0], code_hex="0xf")])):
            with self.assertRaises(ValueError):
                match(grid, rows, 2, [0, 12].__getitem__)
        with self.assertRaises(ValueError):
            audit.policy.sequence(indices[0], 0)  # player fallback is a separate, nine-slot contract

    def test_selector_grid_is_not_unique_event_count(self):
        for paths, expected in (([], "NO_TABLE"), ([["a"], ["b"]], "SINGLE_ONLY"),
                                ([["a", "b"], ["a", "c"]], "MULTI"), ([["a", "a"]], "CYCLE"),
                                ([["a", "b"], ["b", "a"]], "CYCLE")):
            kind, witness = audit.graph_status(paths)
            self.assertEqual(kind, expected)
            if witness:
                self.assertEqual(witness.split(">")[0], witness.split(">")[-1])
        with self.assertRaises(ValueError):
            audit.graph_status([[]])

    def test_underlay_stays_with_button(self):
        parent = "ac4901_025"
        unit = "ac4901_091@"+parent
        before = ["start", "result", parent, "other", unit]
        paths = [["start", parent, unit, "result"], ["start", parent, "other", "result"]]
        self.assertEqual(audit.plan(before, paths), ["start", parent, unit, "other", "result"])
        for bad in ([["start", "other", unit, "result"], [parent]],
                    [["start", parent, unit, "other"], ["result", "other", parent]],
                    [["start", parent, unit, "result"]], [["start", parent, unit], ["other", "other", "result"]]):
            with self.assertRaises(ValueError):
                audit.plan(before, bad)

    def test_return_is_only_allowed_for_exact_paired_paths(self):
        a = [[audit.LOOP, str(i), "x"] for i in range(21)]
        b = [["ac0915_017", str(i), "x", audit.LOOP] for i in range(21)]
        stages = [[0, 2, 4]]*21+[[0, 2, 4, 8]]*21
        result = audit.paired_return(a+b, stages)
        self.assertEqual(result, a+[row[:-1] for row in b])
        self.assertEqual(b[-1][-1], audit.LOOP)
        for bad, selectors in ((a+b[:-1], stages), (a+b[::-1], stages),
                               (a+b, stages[:-1]+[[0, 2, 4, 7]])):
            with self.assertRaises(ValueError):
                audit.paired_return(bad, selectors)

    def test_alias_order_bound_to_actual_source_and_selector(self):
        row = dict(row=0, kind=112, selectors=[1, 4], events=["a", "b"])
        item = dict(route_index=0, dirinfo_kind=112, selector_raw_sequence=[1, 4],
                    event_sequence=["a", "b"], canonical_route_state_sequence=["a", "alias"])
        doc = dict(routes=[item], canonicalization=[dict(event="a", canonical_event="a"),
                   dict(event="b", canonical_event="alias"), dict(event="alias", canonical_event="alias")],
                   canonical_signature_payloads={"a": {}, "alias": {}},
                   editorial_timeline=[{"event": "alias"}, {"event": "a"}])
        prior = ["alias", "a"]
        second = dict(row=1, kind=112, selectors=[0], events=["alias"])
        doc["routes"].append(dict(item, route_index=1, selector_raw_sequence=[0], event_sequence=["alias"],
                                  canonical_route_state_sequence=["alias"]))
        self.assertEqual(audit.map_routes(doc, [row, second], prior), [["a", "alias"], ["alias"]])
        for bad in (dict(row, selectors=[1, 5]), dict(row, events=["b", "a"]), dict(row, kind=113)):
            with self.assertRaises(ValueError):
                audit.map_routes(doc, [bad, second], prior)
        with self.assertRaises(ValueError):
            audit.map_routes(doc, [row, second], prior[::-1])

    def test_partial_paths_cannot_pass_by_skipping_absent_nodes(self):
        rows = [dict(row=i, kind=201, selectors=[0, 2], events=e) for i, e in
                enumerate((["a", "b"], ["a", "c"], ["c", "d"]))]
        parts = [dict(event="b", start_frame=0, end_frame_exclusive=20),
                 dict(event="a", start_frame=20, end_frame_exclusive=30)]
        status, plan = audit.compare(8, "f", rows, parts, [["a", "b"], ["a"], []], ["a", "b"],
                                     {"c": "DEFERRED_512", "d": "DEFERRED_512"}, "CHAPTERS")
        self.assertEqual([s["result"] for s in status], ["REORDER", "PARTIAL", "FULLY_DEFERRED"])
        self.assertEqual([s["linear_after"] for s in status], [True, False, False])
        self.assertEqual([s["proposed_end"] for s in plan], [10, 30])
        with self.assertRaises(ValueError):
            audit.compare(8, "f", rows, parts, [["a", "b"], ["a"], []], ["a", "b"], {}, "CHAPTERS")

    def test_external_visual_result_not_double_counted(self):
        rows = [dict(row=i, events=[str(i), "r"+str(i)], selectors=[0, 4]) for i in range(3)]
        edits = [dict(host=str(i), interval=[120+i*10, 130+i*10], lp_tail=1) for i in range(3)]
        cells = [dict(row=i, selector=s, event=e, visual_alias_of=str(i) if s else None,
                      keys=[dict(host=str(i))], frames=9)
                 for i, x in enumerate(rows) for s, e in zip(x["selectors"], x["events"])]
        doc = dict(edits=edits, cells=cells)
        audit.countdown(doc, rows, 150)
        cells[-1]["keys"][0]["host"] = "different"
        with self.assertRaises(ValueError):
            audit.countdown(doc, rows, 150)
