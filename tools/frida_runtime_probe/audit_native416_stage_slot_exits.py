"""Test the same-slot replacement hypothesis against every named slot-32 position and selector row."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_fade_dispatch as fade
from . import audit_native416_stage_marker_clock as marker
from . import audit_native416_review_direct_sound as review
from .audit_final_media_history import check, sha

cat = marker.cat
geo, fam, clocks, stage = cat.geo, cat.fam, cat.clocks, cat.stage
OUT = "native416_stage_slot_exits_v595_20261216"
V459 = ("native416_pending_slot_clocks_v459_20261216",
        "C030575D6E5A891797795A723B7AAA90BADF6974B86013431244C9749512E7AE")
V520R = ("native416_controller_categories_v520r1_20261216",
         "31339712F570A82302E11DDA1D6EAD67286E8F80DCF24467966B53D3E2E6554A")
V594 = "BC6FB0734385431D0EE24806098AC9697A545CCF625CEA646B19C9B83DF3BAA8"
FAMILIES = {"ac4905": (104, 116), "ac4906": (105, 117), "ac4920": (103, 131), "ac9022": (None, 225)}


def targets(words):
    low, high, op = words[:3]
    if op != 1:
        return fade.control_slots(low, high, op)
    check(not high and 0 <= low < 64, "unmodeled PLAY")
    return (low+1,)


def row_slots(assignments, plays):
    # A row is a set of selector choices. This is not a call order.
    cells = [(int(k), e) for k, e in (c.split(":") for c in assignments.split("|"))]
    check([k for k, _ in cells] == sorted({k for k, _ in cells}), "reused or unordered selector")
    return cells, [(k, e) for k, e in cells if e in plays]


def catalog(root, pins, sounds, table):
    slots, requests, _ = fade.unpack_all(root, pins)
    callbacks = geo.pinned(pins, root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv", marker.CHILD)
    usage = Counter(int(z["request_id"]) for z in sounds)
    children = Counter(int(z["sound_request_id"]) for z in callbacks)
    results, touched = [], {}
    for parent, items in requests.items():
        for i, words in enumerate(items):
            if 32 not in targets(words):
                continue
            operation = fade.cmd.OPCODES[words[2]]
            touched[str(parent), str(i)] = words
            if operation == "PLAY":
                check(words[3:5] == (0, 0) and words[18:20] == (2, 0) and words[22:] == (0, 0),
                      "new slot-32 timing, loop, seek, fade or duck")
            results.append(dict(parent=parent, command=i, operation=operation, ref20=words[20],
                                delay=words[3], priority=words[4], master=words[5],
                                event_sites=usage[parent], child_sites=children[parent]))
    tags = Counter(z["operation"] for z in results)
    check(tags == {"PLAY": 31, "STOP_CHANNEL": 1, "STOP_MASK": 1} and
          not any(z["child_sites"] or (z["operation"] != "PLAY" and z["event_sites"]) for z in results),
          "new slot-32 reference")
    refs = [z for z in table if (z["parent"], z["command"]) in touched]
    check(len(refs) == sum(z["event_sites"] for z in results) == 74, "lost occurrence")
    for z in refs:
        words = touched[z["parent"], z["command"]]
        _, chunk, slot = slots[int(z["sound"])]
        check(words[20] == int(z["leaf"]) and slot == 32 and
              z["ogg"] == f'snd_{int(z["sound"]):05d}_bank32_ogg_{chunk:05d}.ogg', "physical slot mismatch")
    return results, refs


def build(root):
    pins = {}
    _, selected, ops, _, sounds, _, _, req = cat.load(root, pins)
    all_plays, = geo.readback(root, pins, cat.OUT, review.V591, ["PLAY.csv"])
    registry, refs = catalog(root, pins, sounds, all_plays)
    outside = [z for z in refs if z["key"] not in selected]
    check({z["event"] for z in outside} == {"ac9011_002", "ac9027_001"}, "out of grid")
    focus = [z for z in refs if z["key"] in selected]
    by_event = geo.keyed(focus, "event")
    keyed = geo.keyed(focus, "key")
    check(len(keyed) == 72 and {z["family"] for z in focus} == set(FAMILIES), "selected scope")
    clocks_by_event, = geo.readback(root, pins, marker.OUT, V594, ["CLOCKS.csv"])
    markers = geo.keyed([z for z in clocks_by_event if z["key"] in keyed], "key")
    cuts, = geo.readback(root, pins, *clocks.V320, ["CUTS.csv"])
    main = geo.keyed([z for z in cuts if z["role"] == "primary"], "event")
    ends = defaultdict(int)
    for z in cuts:
        ends[z["event"]] = max(ends[z["event"]], int(z["cut_offset"])+int(z["cut_frames"]))
    bindings, missing = geo.readback(root, pins, *V459, ["BINDINGS.csv", "BLOCKED_SITES.csv"])
    check(not any(z["family"] in FAMILIES for z in missing), "incomplete callback scope")
    b = geo.keyed([z for z in bindings if z["slot"] == "32"], "event")
    check(set(b) == set(by_event) and all(z["origin"] == "event" for z in b.values()), "extra callback")
    prior, = geo.readback(root, pins, *stage.V494, ["TAILS.csv"])
    overlaps = geo.keyed([z for z in prior if z["request"] in {a["leaf"] for a in focus}], "event")
    stream = defaultdict(list)
    for z in ops:
        if z["family"] in FAMILIES:
            stream[z["event_key"]].append(z)
    commands = cat.indexed(req, "request_id", "reqdata_index")
    pcm, _, _ = clocks.audio.fifo.sound_bank(root, pins)
    tails, envelopes = [], []
    for z in focus:
        event, key = z["event"], z["key"]
        ref = b[event]
        check((ref["bus"], ref["parent"], ref["request"], ref["length"], ref["source_sha256"]) ==
              ("SE", z["parent"], z["leaf"], z["samples"], z["sha256"]) and
              selected[key]["event"] == event and ref["projected"] == ref["nominal"] == "0",
              "SE identity drift")
        frames = int(main[event]["cut_frames"])
        seq = stream[key]
        play, = [c for c in seq if "32" in c["nominal_slots_1"].split("|")]
        check(play["operation"] == "PLAY" and play["ogg"] == z["ogg"] and not selected[key]["other_ctrl_hex"],
              "unexpected command")
        wave = pcm(z["sha256"])
        head = clocks.extent(wave, frames*1600)
        limit = clocks.extent(wave, ends[event]*1600)
        check((event in overlaps) == bool(head["outside"]), "prior tail differs")
        if event in overlaps:
            old = overlaps[event]
            check(int(old["cut_sample"]) == frames*1600 and int(old["tail_samples"]) == head["outside"]
                  and int(old["blocks_ge_minus48"]) == head["active"], "delta")
        cue = markers.get(key, {})
        stops = [q for q in seq if q["operation"].startswith("STOP")]
        if cue.get("name") == "magizen_stop":
            check([(s["nominal_slots_1"], s["delay_ms"]) for s in stops] == [("3", cue["value"])],
                  "named marker and explicit stop")
        for c in seq:
            row = commands[c["request"], c["command_index"]]
            if row["u32_23"] != "0":
                check(c["bus"] == "BGM" and row["u32_23"] == "2" and c["nominal_slots_1"] == "50"
                      and len(row["ducking_extra_hex"]) == 80, "new envelope")
                envelopes.append(dict(event=event, parent=z["parent"], command=c["command_index"],
                                      bgm_leaf=c["ref20"], delay_ms=c["delay_ms"], slot=50,
                                      extra=row["ducking_extra_hex"], before_se_eos=int(c["delay_ms"])*48 < len(wave),
                                      no_bgm_included=False, attenuation_proven=False))
        tails.append(dict(family=z["family"], event=event, key=key, parent=z["parent"], leaf=z["leaf"],
                          sha256=z["sha256"], samples=len(wave), primary=frames, max_cut_end=ends[event],
                          marker=cue.get("name", ""), marker_value=cue.get("value", ""),
                          stops="|".join(s["nominal_slots_1"]+"@"+s["delay_ms"] for s in stops),
                          **head, outside_all=limit["outside"], active_all=limit["active"], trim=False))
    categories, patterns = geo.readback(root, pins, *V520R, ["CATEGORIES.csv", "PATTERNS.csv"])
    rows, = geo.readback(root, pins, stage.contexts.OUT, stage.V497, ["ROWS.csv"])
    proofs, = geo.readback(root, pins, stage.contexts.prior.OUT, stage.contexts.V496, ["EVENTS.csv"])
    proof = geo.keyed(proofs, "event")
    catalog_rows = cat.indexed(patterns, "family", "row")
    grid, visits = [], 0
    for family, (category, kind) in FAMILIES.items():
        group = [z for z in selected.values() if z["family"] == family]
        expected = [z for z in categories if z["family"] == family]
        check([(int(z["category"]), int(z["kind"])) for z in expected] ==
              ([] if category is None else [(category, kind)]), "category mismatch")
        section = []
        for z in rows:
            if z["family"] != family:
                continue
            cells, uses = row_slots(z["assignments"], by_event)
            pattern = catalog_rows.get((family, z["row"]), {})
            check((not pattern and category is None) or
                  (category is not None and int(pattern["category"]) == category and
                   int(pattern["dir_no"]) == int(z["row"])+1 and int(pattern["kind"]) == kind),
                  "wrong playback record")
            check(z["ordered"] == stage.contexts.row_key(cells, proof) and len(uses) <= 1, "recheck later PLAY")
            section.append(dict(family=family, category=category if category else "", kind=kind, row=z["row"],
                                pattern=pattern.get("pattern", ""), master=pattern.get("master_commands", ""),
                                selectors="|".join(str(k) for k, _ in cells), native="|".join(e for _, e in cells),
                                ordered=z["ordered"], hits=len(uses), event=uses[0][1] if uses else "",
                                slot_selector=uses[0][0] if uses else "", same_row_replacement=False,
                                external_release_proven=False, merge_allowed=False))
        visits += stage.slot.validate_visits(group, section, kind)
        grid.extend(section)
    check({z["event"] for z in grid if z["hits"]} == set(by_event) and visits == 523 and len(grid) == 167,
          "grid coverage")
    summary = dict(package_slot32_plays=31, named_parent_plays=len(refs), outside_grid=len(outside),
                   events=len(tails), positions=visits, rows=len(grid), affected_rows=sum(z["hits"] for z in grid),
                   multiple_per_row=sum(z["hits"] > 1 for z in grid), tails_primary=len(overlaps),
                   tails_all=sum(bool(z["outside_all"]) for z in tails),
                   active_all=sum(bool(z["active_all"]) for z in tails), music_envelopes=len(envelopes),
                   music_before_eos=sum(z["before_se_eos"] for z in envelopes),
                   media_changed=False, human_approved=False, upload=False, render_allowed=False,
                   scope="No second named slot-32 PLAY per selector row; no proof of actual order, external "
                         "replacement, replay, global gain, stop or tail. Secondary horizon is hypothetical.")
    return fam.stages.policy.outputs(summary, pins, REQUESTS=registry, OUTSIDE=outside, ROWS=grid,
                                     TAILS=tails, EXCLUDED_MUSIC=envelopes)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
