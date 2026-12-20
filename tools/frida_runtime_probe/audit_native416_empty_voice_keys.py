"""Separate a declared voice resource from a selectable parent key in four no-key cut sites."""
import argparse
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_ac0912_counter_roots as base
from . import audit_native416_player_loops as loops
from . import audit_native416_review_voice_grid as review
from .audit_final_media_history import check, sha

geo, fam, stages, link, scope = base.geo, base.fam, base.stages, base.link, base.scope
sc, gd = scope.sc, link.gd
OUT = "native416_empty_voice_keys_v538_20261216"
SNAP = "8E4A2469FB3356A9FDDD54A8C376DA63E59634B9F33BC4746E05CAC353CE2ED6"
# No borrowing: each entry binds both the zero-key visit and a separate, keyed witness if one exists.
COMPARE = {
    "4242": ("ac0401_021", 22, "", None),
    "4034": ("ac1102_008", 10, "ac1102_005", 5),
    "2760": ("ac4911_003", 31, "ac4911_001", 6),
    "3284": ("ac7211_018", 38, "ac7211_016", 10),
}


def code(binary):
    # Fresh Z2D path only. A pooled/reused object is not assumed to be fresh.
    return loops.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", {
        0x42CEFF4: ("1f180071", "motion tag 6"),
        0x42CF030: ("9f0a0071", "subtype 2"),
        0x42B33EC: ("60c20091", "Z2D motion keys at +0x30"),
        0x4292240: ("1f0000b9", "new key array size zero"),
        0x42925D0: ("000040b9", "key array GetSize reads first word"),
        0x42B1AB4: ("1f040071", "compare count to one"),
        0x42B1AB8: ("6b100054", "count < 1 goes to epilogue before creating keys"),
        0x42B1CD4: ("c0035fd6", "Load returns"),
        0x42B12EC: ("a0c20091", "GetKey size query +0x30"),
        0x42B12F8: ("0b060054", "empty array goes to null"),
        0x42B13B8: ("e8031faa", "null result"),
        0x42B13BC: ("e00308aa", "return selection"),
        0x42B43E4: ("1f2800f9", "clear current selection at Calc entry"),
        0x42B43E8: ("c80e0034", "disabled returns"),
        0x42B4414: ("083140f9", "GetKey vtable slot +0x60"),
        0x42B4424: ("00013fd6", "GetKey end comparison branch"),
        0x42B442C: ("200c00b4", "null skips creation and key time"),
        0x42B444C: ("00013fd6", "GetKey normal branch"),
        0x42B4458: ("c00a00b4", "null skips creation and key time"),
        0x42B44D8: ("084540f9", "CreateKeyResource"),
        0x42B45A0: ("083540f9", "SetKeyTime"),
        0x42B45C0: ("c0035fd6", "Calc returns"),
    }, {
        0x42CEFF0: "ReadIntEiii", 0x42CF018: "ReadUCharEhhh", 0x42CF054: "NodeMotionZ2DC1Ev",
        0x42CF22C: "ReadUCharEv", 0x42CF25C: "ReadUCharEhhh", 0x42CF274: "ReadPaddingEj",
        0x42CF280: "ReadFloatEv", 0x42CF2D4: "NodeMotionBase4LoadE",
        0x42B33F0: "MOTIONKEYEEC1Ev", 0x42B1AB0: "ReadIntEv",
        0x42B1BE0: "MOTIONKEYEE6Create", 0x42B1C58: "ReadIntEv", 0x42B12F0: "MOTIONKEYEE7GetSizeEv",
    }, {
        0x4B8F4F0: (0x44B8CB0, "CGFDirectionNodeMotionZ2D"),
        0x44B8D20: (0x42B12BC, "GetKeyEdPi"), 0x44B8D28: (0x42B342C, "SetKeyTime"),
        0x44B8D48: (0x42B3DC4, "CreateKeyResource"), 0x44B8D58: (0x42B43E0, "NodeMotionZ2D4Calc"),
    })


def bind(leaf, declared, all_ids, fixed, expected):
    check(declared >= 0 and fixed <= all_ids, "invalid header")
    if expected is None:
        check(leaf["keys"] == 0 and leaf["slot"] == leaf["first"] == leaf["last"] == "" and
              declared not in all_ids, "zero-key header disagreement")
        return "NO_SELECTION_ON_FRESH_LOAD"
    check(leaf["keys"] == 1 and leaf["slot"] == declared and declared in fixed and
          (leaf["first"], leaf["last"]) == (expected, expected+29), "wrong keyed witness")
    return "SEPARATE_KEYED_VISIT"


def snapshot(snap, event, meta, host, expected):
    if meta["family"] != "ac1102":
        return "NO_PAIR_IN_SNAPSHOT"
    entry = snap["events"][event]
    mod = int(entry["module"]["base"], 16)
    check(int(entry["event_code"], 16) == int(meta["code"], 16) and entry["group_name"] == "ac1102",
          "wrong snapshot")
    scene, = entry["scenes"]
    cut, = scene["cuts"]
    node, = [v for v in review.walk(cut["nodes"]) if v["name"] == host+".z2d"]
    mot, = node["motions"]
    check(mot["is_z2d_motion"] and int(mot["calc_implementation"], 16)-mod == 0x42B43E0 and
          int(mot["vtable"], 16)-mod == 0x44B8CC0 and not node["time_remap_pointer"], "player mismatch")
    if expected is None:
        review.no_key(snap, event, host)
        return "EMPTY_ARRAY_OBSERVED"
    key, = mot["keys"]
    check(mot["key_count"] == 1 and key["floats"] == [expected, expected+29]*3+[-1]
          and key["flags"] == [0, 2, 0], "runtime positive control mismatch")
    return "ONE_KEY_OBSERVED"


def case(gdb, offsets, index, slots, site, callback, meta, expected):
    host, event, family = site["host"], site["event"], site["family"]
    n = index[family]
    a, b = offsets[n:n+2]
    group = gdb[a:b]
    records = gd.parse_group_chunk(group)["records"]
    header, = [z for z in records if z["record_type"] == 1]
    names, _ = link.inst.declared(group, header)
    slot, = [i for i, v in enumerate(names) if v == host]
    check(slot == COMPARE[callback["request"]][1], "changed Type1 slot")
    rec, = [z for z in records if z["record_type"] == 3 and a+z["offset"] == int(site["address"], 16)]
    raw = group[rec["offset"]:rec["offset"]+rec["total_size"]]
    check(sha(raw) == callback["type3_sha256"] == rec["sha256"] and site["role"] == "primary" and
          event == site["cut"] == site["scene"] and site["cut_offset"] == "0" and
          int(site["address"], 16) == int(callback["type3_address"], 16), "different cut")
    options = {"unkeyed": {(event, host+".z2d")} if expected is None else set()}
    if meta["overlays"]:
        check(family == "ac7211" and meta["overlays"] == "ac7211_sub_taiki_wht.z2dSet:0", "unknown selector")
        options["selectors"] = {"ac7211_sub_taiki_wht.z2dSet": 44}
    tree = base.scene(raw, event, int(site["cut_frames"]), slots, additional=options)
    rd = base.nodes.Reader(raw, 28)
    check(rd.string255() == event, "cut name")
    all_ids, fixed = base.vector(rd), base.vector(rd)
    layer, = [k for k, item in tree.items() if any(v["name"] == host+".z2d" for v in item["leaves"])]
    check(layer == 35, "caption layer")
    sibling = tree[layer]["leaves"]
    leaf, = [v for v in sibling if v["name"] == host+".z2d"]
    state = bind(leaf, slot, all_ids, fixed, expected)
    check(site["frames"] == "30" and site["calls"] == "1" and site["layers"] == "0" and
          site["status"] == ("NO_KEY" if expected is None else "STRUCTURAL_KEY") and
          site["start"] == str(leaf["first"]) and callback["predicted_frame"] == leaf["first"] and
          (callback["motion"] is None) == (expected is None), "site disagreement")
    return dict(event=event, request=callback["request"], host=host, host_sha256=site["sha256"],
                type1_sha256=header["sha256"], declared_slot=slot, type3_sha256=rec["sha256"],
                address=site["address"], layer=layer, leaf=leaf["leaf"], key_count=leaf["keys"],
                selected_slot=leaf["slot"], local_first=leaf["first"], state=state,
                all_slots="|".join(map(str, sorted(all_ids))), fixed_slots="|".join(map(str, sorted(fixed))),
                siblings="|".join(f'{v["name"]}:{v["first"]}' for v in sibling if v != leaf),
                routes=meta["routes"], may_transfer=False, playback_proven=False)


def build(root):
    pins = {}
    binary = link.resources(root, pins)
    proof = code(binary)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    snap = geo.pinned(pins, root/"runtime_ac1102_story_scene_motion_v77_20260818/AC1102_RUNTIME_SCENE_MOTION.json",
                      SNAP)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    events, hosts = geo.readback(root, pins, sc.OUT, link.V320, ["EVENTS.csv", "HOSTS.csv"])
    meta = geo.keyed(events, "event")
    with ZipFile(direct["apk"]) as apk:
        gdb = apk.read("assets/gdb.bin")
        table = apk.read("assets/gdb_add.bin")
    check(sha(gdb) == direct["members"]["gdb"] and sha(table) == direct["members"]["gdb_add"], "archive drift")
    offsets = struct.unpack("<292I", table)
    index = gd.archive_indices(gd.read_scene_group_names(binary), gd.read_gdb_archive_names(binary), offsets, gdb)
    callbacks = [z for z in direct["callbacks"] if z["request"] in COMPARE]
    check(len(callbacks) == 7 and not any(z["request"] in COMPARE for z in direct["non_direct"]) and
          {z["event"] for z in hosts if z["status"] == "NO_KEY"} == {v[0] for v in COMPARE.values()},
          "different callback scope")
    result, pairs = [], []
    for req, (zero, slot, control, frame) in COMPARE.items():
        audio = direct["sources"][req]
        geo.history.link(pins, Path(audio["path"]), audio["sha256"])
        group = []
        for event, start in [(zero, None)] + ([(control, frame)] if control else []):
            cb, = [z for z in callbacks if z["event"] == event and z["request"] == req]
            site, = [z for z in hosts if z["event"] == event and z["host"] == cb["host"]]
            check(audio["bus"] == cb["bus"] == "VOICE" and audio["sound_id"] == cb["sound_id"], "voice identity")
            row = case(gdb, offsets, index, slots, site, cb, meta[event], start)
            row["snapshot"] = snapshot(snap, event, meta[event], site["host"], start)
            group.append(row)
        check(len({z["host_sha256"] for z in group}) == len({z["host"] for z in group}) == 1,
              "different host")
        check(not control or set(group[0]["routes"].split("|")).isdisjoint(group[1]["routes"].split("|")),
              "overlapping controls")
        pairs.append(dict(request=req, zero_event=zero, declared_slot=slot, separate_event=control,
                          keyed_first=frame if control else "", voice_sha256=audio["sha256"],
                          sound_id=audio["sound_id"], borrow=False, automatic_omit=False, render=False))
        result.extend(group)
    summary = dict(unkeyed=4, separate_visits=3, snapshot_sites=2, anchors=len(proof), render_allowed=False,
                   human_approved=False, upload=False, runtime_silence_proven=False,
                   scope="Fresh Z2D object, no later assignment. A declaration and a callback do not make a key. "
                         "The ac1102 pair verifies the two loaded key arrays, not audibility. No conclusion on "
                         "reuse, dynamic assignments or a separate sound path. No frame-zero insertion or omission.")
    return stages.policy.outputs(summary, pins, SITES=result, PAIRS=pairs, CODE=proof)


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
