"""Join the full event sound sheet to ordered play leaves; keep v483 review scope separate."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re

from . import audit_native416_stage_change_variants as stage
from .audit_ac0101_native416_evidence import ogg_samples
from .audit_final_media_history import check, sha

geo, fam, clocks = stage.geo, stage.fam, stage.clocks
OUT = "native416_parent_audio_catalog_v591_20261216"
V342 = ("native416_review_coverage_v342_20261213",
        "29E08BB8D6F46FCE6E808BDBEF3D1D8AACEDCBA1AB98E41A54CAC2061BC4CCF8")
V483 = ("native416_review_inventory_v483_20261216",
        "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52")
V590 = "A4ED8B04C3A26ED128E1EE835B9A4EBEA70D27F973A970550A96331C73C7B3D6"
REJECTED = "snd_08830_bank15_ogg_09750.ogg"


def indexed(items, *cols):
    table = {tuple(z[k] for k in cols): z for z in items}
    check(len(table) == len(items), "duplicate position: " + "/".join(cols))
    return table


def load(root, pins):
    summary, = geo.readback(root, pins, *V342, ["SUMMARY.json"])
    current, = geo.readback(root, pins, *V483, ["FAMILY_SCOPE.csv"])
    events, ops, refs = geo.readback(root, pins, stage.slot.pairs.matrix.CMD, stage.slot.pairs.matrix.V454,
                                     ["EVENTS.csv", "COMMANDS.csv", "INPUTS.json"])

    def source(name):
        ref = summary["inputs"][name]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    def reference(name):
        path, = [Path(p) for p in refs if Path(p).name == name]
        return geo.pinned(pins, path, refs[str(path)])

    check(refs[summary["inputs"]["events"]["path"]] == summary["inputs"]["events"]["sha256"],
          "v342 and v454 differ")
    return (geo.keyed(current, "family"), geo.keyed(events, "event_key"), ops,
            geo.keyed(source("events"), "event_key"), reference("event_timeline_sounds.csv"),
            source("components"), geo.keyed(source("requests"), "request_id"),
            reference("sound_request_struct_reqdata.csv"))


def relation(parent, names):
    if not names:
        check(not parent, "named file on control-only request")
        return "CONTROL_ONLY"
    if not parent:
        return "EXPAND"
    if parent not in names:
        return "WRONG"
    return "PARTIAL" if len(names) != 1 else "SAME"


def positions(event, sounds):
    check(len(sounds) == int(event["sound_count"]), "missing parent request")
    # Keep even leading or trailing blank entries. They can name compound commands.
    check([z["sound_order"] for z in sounds] == list(map(str, range(len(sounds)))) and
          ";".join(z["request_id"] for z in sounds) == event["sound_request_ids"] and
          ";".join(z["ogg_name"] for z in sounds) == event["ogg_names"], "parent order or name")


def bind(component, op, label):
    c = component
    check((c["leaf_request_id"], c["start_ms"], c["reqdata_type"], c["smz_media"]) ==
          (op["u32_20"], op["u32_03"], op["u32_00"], op["smz_media"])
          and op["u32_02"] == "1" and c["smz_matches_leaf_request"] == "yes"
          and (label["first_smz_media"], label["duration_ms_u32"], label["code_name"]) ==
          (c["smz_media"], c["duration_ms"], c["leaf_code_name"]), "leaf identity")
    name = c["ogg_name"]
    check(re.fullmatch(r"snd_[0-9]{5}_bank[0-9]{2}_ogg_[0-9]{5}\.ogg", name) and
          name.startswith(f'snd_{int(c["leaf_sound_code"]):05d}_bank{int(c["reqdata_type"])+1:02d}_'),
          "leaf sound or bank mismatch")


def sources(root, pins, names):
    table, = geo.readback(root, pins, "native416_vorbis_origin_v436_20261214",
                           "5A858B564396D7EEAE2DEE46958BA4D56EBA7398ECD77F237229F00A8235E84F", ["CLOCKS.csv"])
    existing = {Path(z["path"]).name: z for z in table}
    directory, = {Path(z["path"]).parent for z in table}
    check(directory == root.parent/"magireco_bili_fulltest_20260603/audio_assets/audio/ogg_raw"
          and len(existing) == len(table), "unexpected source directory")
    assets = {}
    for name in sorted(names):
        check(re.fullmatch(r"snd_[0-9]{5}_bank[0-9]{2}_ogg_[0-9]{5}\.ogg", name), "unexpected file")
        path = directory/name
        buf = path.read_bytes()
        digest, n = sha(buf), ogg_samples(buf)
        if name in existing:
            ref = existing[name]
            check(ref["sha256"] == digest and int(ref["eos"]) == n, "v436 mismatch")
        pins[str(path)] = digest
        assets[name] = dict(ogg=name, sha256=digest, samples=n, in_v436=name in existing,
                            parent_only=name == REJECTED)
    check(assets[REJECTED]["sha256"] == "A54BD97B3562FCDCC3FB68E984C669D0D7C8F0AF95106364A5AADD3536780D41",
          "rejected control changed")
    return assets


def build(root):
    pins = {}
    scope, selected, ops, events, sounds, components, labels, req = load(root, pins)
    check((len(scope), len(selected), len(ops), len(events), len(sounds), len(components), len(labels), len(req))
          == (116, 3969, 5908, 9732, 7996, 8153, 10420, 11083), "inventory")
    audio = sources(root, pins, {c["ogg_name"] for c in components} | {s["ogg_name"] for s in sounds if s["ogg_name"]})
    parent = defaultdict(list)
    for s in sounds:
        parent[s["event_key"]].append(s)
    lookup = indexed(req, "request_id", "reqdata_index")
    placed = indexed(components, "event_key", "parent_sound_order", "reqdata_index")
    selected_ops = indexed(ops, "event_key", "sound_order", "command_index")
    details, leaves, rows = [], [], []
    for key, e in events.items():
        name = e["primary_animation"]
        item = selected.get(key)
        family = item["family"] if item else e["root"]
        status = scope[family]["status"] if item else "OUTSIDE_SELECTED_KEYS"
        if item:
            check((item["dispatcher"], item["event"], item["requests"]) ==
                  (e["root"], name, e["sound_request_ids"]), "wrong native event")
        positions(e, parent[key])
        where = dict(family=family, root=e["root"], event=name, key=key, status=status)
        begin = len(leaves)
        for s in parent[key]:
            order, request = s["sound_order"], s["request_id"]
            label = labels[request]
            check(all(s[k] == e[k] for k in ("event_index", "root", "primary_animation")) and
                  (s["hash_le_hex"], s["code_name"].rstrip(), s["duration_ms"]) ==
                  (label["hash_le_hex"], label["code_name"], label["duration_ms_u32"]), "parent binding")
            part = []
            for index in map(str, range(int(label["reqdata_count"]))):
                op = lookup[request, index]
                slot = (key, order, index)
                actual = selected_ops.pop(slot) if item else None
                if actual:
                    check((actual["request"], actual["delay_ms"], actual["ref20"], int(actual["raw_opcode"], 16)) ==
                          (request, op["u32_03"], op["u32_20"], int(op["u32_02"])), "command disagreement")
                if op["u32_02"] != "1":
                    check(slot not in placed, "control with audio")
                    continue
                c = placed.pop(slot)
                leaf = c["leaf_request_id"]
                check(c["parent_request_id"] == request and c["parent_code_name"].rstrip() == s["code_name"].rstrip()
                      and all(c[k] == e[k] for k in ("event_index", "root", "primary_animation")), "parent->leaf")
                bind(c, op, labels[leaf])
                info = audio[c["ogg_name"]]
                if actual:
                    check((actual["ogg"], actual["sound_id"], actual["nominal_slots_1"]) ==
                          (c["ogg_name"], c["leaf_sound_code"], str(int(op["u32_00"])+1)), "v454 disagreement")
                diff = info["samples"]-int(c["duration_ms"])*48
                check((abs(diff) <= 96) == (c["ogg_duration_match"] == "yes"), "clock difference")
                part.append(dict(**where, order=order, parent=request, command=index, leaf=leaf,
                                 sound=c["leaf_sound_code"], delay_ms=c["start_ms"], **info,
                                 bus=actual["bus"] if actual else "NOT_EVALUATED", delta_samples=diff,
                                 duration_block=abs(diff) > 96))
            file = s["ogg_name"]
            mapping = relation(file, [q["ogg"] for q in part])
            if file:
                check((abs(audio[file]["samples"]-int(s["duration_ms"])*48) <= 96) ==
                      (s["ogg_duration_match"] == "yes"), "parent duration")
            details.append(dict(**where, order=order, parent=request, legacy=file, mapping=mapping,
                                legacy_ms=s["duration_ms"], leaf_ids="|".join(z["leaf"] for z in part),
                                names="|".join(z["ogg"] for z in part), play_count=len(part)))
            leaves.extend(dict(q, mapping=mapping) for q in part)
        check(len(leaves)-begin == int(e["audio_component_count"]), "leaf count")
        rows.append(dict(**where, parent_count=len(parent[key]), plays=len(leaves)-begin))
    check(not placed and not selected_ops and len(details) == 7996 and len(leaves) == 8153, "unused command")
    wrong = {z["event"] for z in details if z["mapping"] == "WRONG"}
    check(len(wrong) == 10 and {q["event"] for q in leaves if q["duration_block"]} == {"ac6002_016"},
          "mismatch scope")
    reviewed, = geo.readback(root, pins, stage.OUT, V590, ["EVENTS.csv"])
    check({(x["event"], x["source_sha256"]) for x in reviewed if x["rejected_mapping"] == "True"} ==
          {(q["event"], q["sha256"]) for q in leaves if q["mapping"] == "WRONG"}, "v590 mismatch")
    first = [q for q in leaves if q["status"].startswith("FIRST_WATCH")]
    check(all(q["mapping"] in ("EXPAND", "SAME") and not q["duration_block"] for q in first),
          "hold for review")
    summary = dict(events=len(rows), parents=len(details), plays=len(leaves), files=len(audio),
                   global_mapping=Counter(z["mapping"] for z in details), selected_events=len(selected),
                   selected_plays=sum(z["bus"] != "NOT_EVALUATED" for z in leaves),
                   first_family_bus=Counter(z["bus"] for z in first),
                   first_expand=Counter(z["bus"] for z in first if z["mapping"] == "EXPAND"),
                   first_groups_changed=0, human_approved=False, upload=False, render_allowed=False,
                   media_changed=False, scope="All event-table keys, including non-416. Not callback audio. "
                   "First family membership is not actual mix inclusion. Voice and bus from v454 only.")
    return fam.stages.policy.outputs(summary, pins, EVENTS=rows, PARENTS=details, PLAY=leaves,
                                     SOURCES=list(audio.values()))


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
