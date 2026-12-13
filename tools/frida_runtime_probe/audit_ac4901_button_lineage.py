"""Why 18 different encoded ac4901_091 chapters are not evidence of 18 unique button movies."""

import argparse
import subprocess
from pathlib import Path

import numpy as np

from . import audit_ac4901_loop_phase as phase
from .audit_final_media_history import check, sha

geo, ass, old, history = phase.geo, phase.ass, phase.old, phase.history
bc, mix, island, br, bg = phase.loops.bc, phase.loops.mix, phase.loops.island, phase.br, phase.bg
OUT = "ac4901_button_lineage_v389_20261213"
V388 = "2AAAD7E18A9123EDFD94C58A3EFB82EC7E895586C4BE341345A5E3224B85354F"
BUTTON = "ac4901_091"


def decode(root, pins, ref):
    u = ref["unit"]
    path = Path(ref["command"]).parents[2]/"intermediate/units"/(u.replace("@", "__on__")+".nut")
    check(path.resolve(strict=True).is_relative_to(root) and ref["frames"] == "142", "detached intermediate")
    digest = history.link(pins, path)
    data = subprocess.check_output([*old.FF, "-xerror", "-i", str(path), "-map", "0:v:0",
                                    "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
                                   timeout=60)
    check(len(data) == 142*old.FRAME, "clock drift")
    return path, digest, np.frombuffer(data, "u1").reshape(142, old.FRAME)


def convert(images):
    a = subprocess.check_output([*old.FF, "-xerror", "-f", "rawvideo", "-pix_fmt", "yuv420p",
                                 "-s", "416x232", "-r", "30", "-i", "pipe:0",
                                 "-vf", "format=rgb24,format=yuv420p", "-f", "rawvideo", "-"],
                                input=images.tobytes(), timeout=60)
    return np.frombuffer(a, "u1").reshape(images.shape)


def bind(q, part, before, after, clock):
    e, u = q["previous"], q["unit"]
    check(q["button"] == BUTTON and u == BUTTON+"@"+e and part["underlay_unit_id"] == e and
          part["event"] == BUTTON and part["presentation_frames"] == 142 and
          q["button_cut_frames"] == "84" and q["logical_cut"] == "142" and
          q["playback_verified"] == q["measured_switch_time"] == "False", "wrong button origin")
    check(before["unit"] == e and after["unit"] == u and
          int(after["proposed_position"]) == int(before["proposed_position"])+1 and
          after["proposed_start"] == before["proposed_end"], "detached button")
    check((clock["cut"], clock["loop_start"], clock["loop_length"]) == ("142", "30", "50") and
          clock["terminal"].endswith(":11") and clock["advance"] == clock["terminal"][:-2]+"12",
          "not the phase-11 terminal")
    return int(after["old_position"]) == int(before["old_position"])+1


def inputs(root, pins, ref, part, clocks):
    paths = old.inspect_layers(27, ref["unit"], part, root, pins, {}, [])
    graph = old.rebuild(27, part, {part.get("underlay_unit_id"): dict(presentation_frames=142)})
    old.compare_log(Path(ref["command"]), graph, paths, pins)
    fixed = old.ordinal(graph, len(paths), int(ref["retained_previous_underlay"]))
    check((sha(graph.encode()), sha(fixed.encode())) == (ref["old_graph_sha"], ref["ordinal_graph_sha"]),
          "prior graph mismatch")
    errors = {p for p in paths if int(clocks[pins[str(p)]]["demux_errors"])}
    return paths, graph, fixed, errors


def group_signatures(rows):
    """Partitions are evidence classes; differing byte counts do not identify the winning runtime mode."""
    output, table = [], {}
    for field in ("asset_sha", "intended_terminal", "model_terminal", "decoded_terminal",
                  "old_button", "decoded_button", "published_button", "button_pcm", "button_payload", *bc.MODES):
        groups = {}
        for row in rows:
            groups.setdefault(row[field], []).append(row["unit"])
        for digest, members in groups.items():
            output.append(dict(source=field, digest=digest, count=len(members),
                               units="|".join(members), approved=False))
        table[field] = len(groups)
    return output, table


def audit(root):
    pins = {}
    primary, index = ass.indexes(root, pins)
    media, _, _, _, _, _, parts, _ = ass.evidence(primary, index, 27, pins)
    segs, = geo.readback(root, pins, phase.OUT, V388, ["SEGMENTS.csv"])
    ends = geo.keyed([q for q in segs if q["period"] == "50" and q["restart"] == "2"], "unit")
    refs, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["UNITS.csv", "SOURCE_CLOCKS.csv"])
    prior = geo.keyed([q for q in refs if q["family"] == phase.F], "unit")
    clocks = geo.keyed(clocks, "sha256")
    sheet, = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["EDIT_PLAN.csv"])
    plan = geo.keyed([q for q in sheet if q["group"] == "27"], "unit")
    positions, preds = geo.readback(root, pins, bc.OUT, mix.V378, ["BUTTONS.csv", "PREDECESSORS.csv"])
    pred = geo.keyed(preds, "previous")
    chapters, cues, captions, buttons = geo.readback(root, pins, mix.OUT, island.V379,
                                                    ["CHAPTERS.csv", "CUES.csv", "CAPTIONS.csv", "BUTTON_TAILS.csv"])
    payload = geo.keyed([q for q in chapters if q["event"] == BUTTON], "unit")
    tails = geo.keyed([q for q in buttons if q["unit"] in payload], "unit")
    target = [q for q in positions if q["button"] == BUTTON]
    check(len(target) == len(payload) == len(tails) == 18 and
          set(payload) == {k for k in parts if "@" in k} == {q["unit"] for q in target}, "missing button")
    rows, lineage = [], []
    for q in target:
        u, e = q["unit"], q["previous"]
        ref, prev = prior[u], prior[e]
        adjacent = bind(q, parts[u], plan[e], plan[u], pred[e])
        path, digest, y = decode(root, pins, prev)
        dest, encoded, image = decode(root, pins, ref)
        paths, graph, fixed, errors = inputs(root, pins, prev, parts[e], clocks)
        x, expected = (old.render(paths, g, 142, errors) for g in (graph, fixed))
        source = parts[e]["layers"][0]["source"]
        check(sha(x) == prev["old_yuv_sha"] and sha(expected) == prev["ordinal_yuv_sha"] and
              sha(x[130:]) == ends[e]["old_sha"] and sha(expected[130:]) == ends[e]["ordinal_sha"] and
              source["sha256"]+":11" == pred[e]["terminal"] and
              np.array_equal(x[-1], expected[40]) and np.array_equal(expected[-1], expected[41]) and
              not np.array_equal(x[-1], expected[-1]), "different terminal")
        paths, graph, _, errors = inputs(root, pins, ref, parts[u], clocks)
        check(graph.startswith("[0:v:0]trim=start_frame=141:end_frame=142,setpts=PTS-STARTPTS,"
                               "tpad=stop_mode=clone:stop=141,trim=end_frame=142,format=rgb24[base0]") and
              ref["retained_previous_underlay"] == "1", "not the historical freeze")
        output = old.render([path]+paths, graph, 142, errors)
        frozen, old_end, proper_end = convert(np.stack([y[-1], x[-1], expected[-1]]))
        check(sha(output) == ref["old_yuv_sha"] and np.all(output[85:] == frozen) and
              sha(output[84:]) == tails[u]["old_tail_sha"] and tails[u]["extra_pts_ticks"] == "1" and
              tails[u]["graph_tail"] == "FROZEN_PRIOR", "not an inherited last frame")
        distances = old.measure(np.repeat(old_end[None], 57, axis=0),
                                np.repeat(proper_end[None], 57, axis=0), image[85:])
        c = payload[u]
        offset = int(c["start_frame"])
        audio = [(z["request"], z["sound"], z["bus"], int(z["start"])-offset*1600,
                  int(z["end"])-offset*1600, z["source"]) for z in cues if z["unit"] == u]
        page, = [z for z in captions if z["unit"] == u]
        check([x[0] for x in audio] == ["451", "2439"] and page["request"] == "2439" and
              (int(page["start"])-offset, int(page["end"])-offset) == (0, 30), "button payload changed")
        signature = bc.fingerprint([audio, page["ja"], page["zh"], page["recording"], tails[u]["signature"]])
        rows.append(dict(unit=u, previous=e, route=q["route"], adjacent_was=adjacent, adjacent_proposed=True,
                         asset_sha=source["sha256"], intended_terminal=sha(expected[-1]), model_terminal=sha(x[-1]),
                         decoded_terminal=sha(y[-1]), old_button=sha(output), decoded_button=sha(image),
                         published_button=ref["published_sha"], button_pcm=c["pcm_sha256"],
                         button_payload=signature, **{k: q[k] for k in bc.MODES}, **distances))
        lineage.append(dict(unit=u, predecessor_path=str(path), predecessor_sha=digest, button_path=str(dest),
                            button_sha=encoded, legacy_src=10, ordinal_src=11, continuing_src=12,
                            from_frame=int(ref["start"])+85, end=int(ref["start"])+142,
                            decoded_plateau=sha(image[85:]), owner_verified=False, cut=False))
    path = Path(media["none"]["review_file"])
    history.link(pins, path, media["none"]["sha256"])
    with old.published(path) as stream:
        for u, ref in sorted(prior.items(), key=lambda item: int(item[1]["start"])):
            block = stream.read(int(ref["frames"])*old.FRAME)
            check(sha(block) == ref["published_sha"], "wrong chapter "+u)
    groups, classes = group_signatures(rows)
    check(classes == dict(asset_sha=5, intended_terminal=5, model_terminal=5, decoded_terminal=6,
                          old_button=6, decoded_button=6, published_button=18, button_pcm=1, button_payload=1,
                          CLEAR=1, FREEZE=5, ADVANCE=5, RESTART=18, ONE_TICK_LATE=5),
          "different equivalence classes")
    check(all(not q["adjacent_was"] and q["closer_old"] == 57 for q in rows) and len(prior) == 220,
          "unexpected adjacency or freeze comparison")
    for a in rows:
        for b in rows:
            check((a["decoded_terminal"] == b["decoded_terminal"]) ==
                  (a["old_button"] == b["old_button"]) == (a["decoded_button"] == b["decoded_button"]) and
                  (a["intended_terminal"] == b["intended_terminal"]) ==
                  (a["asset_sha"] == b["asset_sha"]) == (a["FREEZE"] == b["FREEZE"]),
                  "partition mismatch")
    summary = dict(family=phase.F, event=BUTTON, parents=len(rows), verified_none_units=len(prior),
                   different_payload_classes=classes, direct_before=sum(q["adjacent_was"] for q in rows),
                   direct_proposed=len(rows), frozen_frames=57*len(rows),
                   closer_legacy=sum(q["closer_old"] for q in rows),
                   closer_ordinal=sum(q["closer_ordinal"] for q in rows),
                   observed_class="legacy freeze of compressed predecessor, not native state",
                   context_resolved=False, cut_permitted=False, review_changes=0, media_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, CASES=rows, CLASSES=groups, ORIGINS=lineage)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
