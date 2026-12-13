"""Prove group 26 common suffixes on isolated layers, not on a guessed previous-screen state."""

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from . import audit_ac4902_loop_splices as splice
from . import repair_ac0915_editorial_control as compositor
from .audit_final_media_history import check, sha

island, bc, bg, mix = splice.island, splice.bc, splice.bg, splice.mix
geo, br, history, ass, old = splice.geo, splice.br, splice.history, splice.ass, splice.old
F, SPF, TAILS = splice.F, splice.SPF, splice.TAILS
OUT = "ac4902_editorial_map_v386_20261213"
V385 = "AF9D4C38DD876E5E41D54B6464129C1C1753CFC89367F75C5BE07F5E76BC3274"
V320 = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
BUTTON = "ac4902_025"
SAME = {"ac4902_028": BUTTON, "ac4902_032": BUTTON}
MOKYU = set(TAILS) | {"ac4902_035", "ac4902_038"}


def layers(root, pins, scripts, scenes):
    binary = Path(geo.pinned(pins, mix.PLAN, mix.slots.V265)["binary"]["path"])
    path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    _, hosts, cells, parsed = br.game(root, pins, binary, selection=({F}, (87, 171)))
    records, bindings = [], []
    bc.bind_family(26, root, pins, {str(path): pins[str(path)]}, hosts, cells, parsed,
                   set(), set(), {}, records, bindings)
    prior, sources, positions = geo.readback(root, pins, bc.OUT, mix.V378,
                                             ["HOSTS.csv", "BINDINGS.csv", "BUTTONS.csv"])
    for current, original in ((records, prior), (bindings, sources)):
        def key(x):
            return x["event"], x["host"], x.get("source", "")
        expected = {key(x): x for x in original if x["event"] in scenes}
        for q in current:
            ref = expected.pop(key(q))
            check(all(str(v) == ref[k] for k, v in q.items() if k not in ("focus", "rect")),
                  "changed layer or time")
        check(not expected, "lost scene")
    buttons = [x for x in positions if x["group"] == "26"]
    return hosts, buttons


def verify_empty(e, cuts, runtime, count):
    primary, second = (cuts[k] for k in ("primary", "secondary"))
    check(e in MOKYU and len(cuts) == len(runtime["scenes"]) == 2 and
          (primary["cut"], int(primary["cut_frames"]), second["scene"], second["cut"],
           int(second["cut_frames"])) == (e, count, "CB_mokyu", "ac8002_013", 96), "cut provenance")
    for scene, item in zip(runtime["scenes"], (primary, second), strict=True):
        cut, = scene["cuts"]
        check(scene["name"] == item["scene"] and cut["cut_name"] == item["cut"] and
              int(item["cut_offset"]) == cut["instance_offset_frames"] == cut["cut_start_frame"] == 0 and
              cut["cut_end_frame"]+1 == int(item["cut_frames"]), "wrong nested clock")
        if item is primary:
            check(cut["node_count"] == 0 and not cut["nodes"], "nonempty primary")
        else:
            check(cut["node_count"] and len(cut["nodes"]) == cut["node_count"], "empty button")


def buttons(root, pins, vis, scenes, candidates):
    raw, = geo.readback(root, pins, br.sc.OUT, V320, ["CUTS.csv"])
    p = ass.ref(pins, vis["inputs"][0])["inputs"]
    runtime = geo.pinned(pins, Path(p["runtime_scene_motion"]), p["runtime_scene_motion_sha256"])["events"]
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", br.sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        gdb = apk.read("assets/gdb.bin")
    check(sha(gdb) == direct["members"]["gdb"], "wrong cut table")
    proof = []
    for e in sorted(MOKYU):
        cut = geo.keyed([x for x in raw if x["event"] == e], "role")
        count = scenes[e]["presentation_frame_count"]
        verify_empty(e, cut, runtime[e], count)
        for q in cut.values():
            offset = int(q["address"], 16)
            n = int.from_bytes(gdb[offset+4:offset+8], "little")+8
            check(sha(gdb[offset:offset+n]) == q["sha256"], "wrong cut bytes")
        links = [x for x in candidates if x["button"] == e]
        check(len(links) == 2 and len({x["previous"] for x in links}) == 2 and
              all(x["button_roots"] == "[47]" and x["next"] == "ac4902_022" and
                  x["playback_verified"] == x["measured_switch_time"] == "False" for x in links),
              "button context")
        for link in links:
            proof.append(dict(event=e, route=link["route"], previous=link["previous"],
                              primary=count, primary_sha=cut["primary"]["sha256"], primary_nodes=0,
                              button=96, button_sha=cut["secondary"]["sha256"], unbound=count-96,
                              prior_owner="UNVERIFIED", merge_scope="ISOLATED_LAYER_ONLY"))
    check(len({x["button_sha"] for x in proof}) == 1 and len({x["previous"] for x in proof}) == 10,
          "wrong predecessor count")
    return proof


def paired(root, pins, scenes, render):
    old_clocks, = geo.readback(root, pins, old.OUT, bg.states.V370, ["SOURCE_CLOCKS.csv"])
    masks, = geo.readback(root, pins, bg.OUT, bc.ctl.V372, ["MASKS.csv"])
    clocks = geo.keyed(old_clocks, "sha256")
    cache, catalog, specs, raw, layers, proof = {}, {}, {}, {}, {}, []
    for scene in scenes.values():
        check(not scene[island.UNLOADED] and scene["output_canvas"] == [416, 232], "unresolved local source")
        for layer in scene[bc.VISIBLE]:
            src = layer["source"]
            key, digest = src["global_index"], src["sha256"]
            blend, gl = layer["effective_renderer_state"], layer["renderer_contract"]["gl_blend_func_separate"]
            rect = tuple(layer["virtual_layer_rect_ltrb"])
            check((blend == 1 and gl == [770, 771, 1, 771]) or
                  (key in (7154, 7155) and blend == 3 and gl == [770, 1, 1, 1]), "blend")
            check(layer["output_rect_xywh"] == [0, 0, 416, 232] and
                  tuple(layer["physical_viewport_crop_ltrb"]) == bg.CROP and
                  catalog.setdefault(key, (src, rect, blend)) == (src, rect, blend), "crop or remap")
            if key in raw:
                continue
            old.register(root, pins, specs, src)
            if digest not in cache:
                ids = {}
                rgb, alpha = bg.unpack(src, clocks, pins, frame_ids=ids)
                pairs = [sha((a+b).encode("ascii")) for a, b in
                         zip(ids["color_frames"], ids["alpha_frames"], strict=True)]
                if src["width"] == 512:
                    mask, = [q for q in masks if q["sha256"] == digest and q["rect"] == str(rect)]
                    check(key in (6924, 6925, 6927, 6928) and layer["owning_gdp_layer_index"] == 47 and
                          mask["native_sha"] == sha(alpha) and
                          mask["projected_sha"] == sha(np.stack([bg.project(a, rect) for a in alpha])),
                          "different button")
                else:
                    check((src["width"], src["height"]) == (416, 232) and rect == bg.CROP, "projection")
                if blend == 3:
                    check(np.all(alpha == 255), "partial additive")
                cache[digest] = rect, pairs, compositor.project(rgb, alpha, rect) if render else None
                del rgb, alpha
            bound, raw[key], layers[key] = cache[digest]
            check(bound == rect and len(raw[key]) == src["frame_count"], "wrong plane count")
            proof.append(dict(source=key, path=src["path"], sha256=digest, native_frames=len(raw[key]),
                              plane_pairs=bc.fingerprint(raw[key]), blend=blend, rect=rect))
    check(len(catalog) == 56 and len(specs) == len(cache) == 54 and sum(map(len, raw.values())) == 9426,
          "wrong asset coverage")
    return raw, layers, proof


def stacks(scenes, hosts, raw, certified):
    models, clock, used, ledger = {}, {}, defaultdict(set), []
    bank, combined = {}, {}
    for e, scene in sorted(scenes.items()):
        frames, picked = island.schedule(scene, geo.keyed([h for h in hosts if h["event"] == e], "host"), raw)
        for k, span in picked.items():
            used[k].update(span)
        keys = island.stack_keys(frames, raw)
        stop = 96 if e in MOKYU else len(keys)
        check(all(keys[:stop]) and not any(keys[stop:]), "unknown layer hole")
        local = bc.fingerprint(keys[:stop])
        timed = bc.fingerprint(keys)
        sound = certified[e]["audio_text_sha"]
        ev = combined.setdefault((timed, sound), e)
        check(ev == certified[e]["mapped"], "original alias is not an exact match")
        ledger.append(dict(event=e, timed_unit=ev, local_visual=bank.setdefault(local, e),
                           frames=len(keys), active=stop, visible_recipe_hash=local, timed_hash=timed,
                           sound_text=sound, prior_verified=False))
        models[e], clock[e] = keys, frames
    check(set(raw) == set(used) and all(used[k] == set(range(len(v))) for k, v in raw.items()),
          "unsampled source frames")
    check(len(combined) == 48, "complete equivalence drift")
    return models, clock, ledger


def fences(q, cues, pages, scene):
    start, stop = q["start_frame"], q["end_frame_exclusive"]
    ends = [(x["end"]+SPF-1)//SPF-start for x in cues if x["unit"] == q["unit"]]
    ends += [x["end"]-start for x in pages if x["unit"] == q["unit"]]
    ends += [n["event_global_end_frame_inclusive"]+1 for n in scene["non_movie_text_z2d_nodes"]]
    if scene["runtime_symbolic_node_occurrences"]:
        ends.append(stop-start)
    return max([0]+ends)


def common(a, b, left, right):
    """A same-origin suffix cannot start before either side's final scheduled boundary."""
    check(len(a) == len(b) and all(a) and all(b), "incomplete stacks")
    check(0 <= min(left, right) <= max(left, right) <= len(a), "invalid fence")
    diff = max((i+1 for i, (x, y) in enumerate(zip(a, b)) if x != y), default=0)
    return max(left, right, diff)


def button_key(stack, pcm, cues, pages):
    check(len(stack) > 96 and all(stack[:96]) and not any(stack[96:]) and
          pcm.shape == (len(stack)*SPF, 2) and splice.zero_bits(pcm[96*SPF:]), "occupied hold")
    check(len(cues) == 2 and len(pages) == 1 and
          [q[:3] for q in cues] == [(450, "SE", 0), (8209, "VOICE", 0)] and
          all(0 < q[3] <= 96*SPF for q in cues) and pages[0][:3] == (8209, 0, 96),
          "additional button content")
    return bc.fingerprint([stack[:96], sha(pcm[:96*SPF]), cues, pages])


def trim(rows, models, cues, pages, scenes, pcm):
    keys, keeps, removed, proof, limits = {}, {}, [], [], {}
    for q in rows:
        e = q["unit"]
        seq = models[e]
        start = q["start_frame"]
        check(len(seq) == q["end_frame_exclusive"]-start, "chapter timing")
        limits[e] = fences(q, cues, pages, scenes[e])
        if e in TAILS:
            audio = [(x["request"], x["bus"], x["start"]-start*SPF, x["end"]-start*SPF,
                      x["source"], x["sound"]) for x in cues if x["unit"] == e]
            captions = [(x["request"], x["start"]-start, x["end"]-start, x["ja"], x["zh"], x["recording"])
                        for x in pages if x["unit"] == e]
            check(limits[e] == 96 and len(seq) == 96+TAILS[e], "unresolved tail")
            keys[e] = button_key(seq, pcm[start*SPF:q["end_frame_exclusive"]*SPF], audio, captions)
            keeps[e] = 0 if e in SAME else 96
            continue
        options = []
        for peer, n in keeps.items():
            if peer in TAILS or n != len(seq) or len(models[peer]) != n:
                continue
            first = common(seq, models[peer], limits[e], limits[peer])
            if 0 < first < n:
                options.append((first, peer))
        if not options:
            keeps[e] = len(seq)
            continue
        first, peer = min(options)
        keep = next(x for x in rows if x["unit"] == peer)
        for loc in (start, keep["start_frame"]):
            check(splice.zero_bits(pcm[(loc+first)*SPF:(loc+len(seq))*SPF]), "nonzero replacement")
        check(seq[first:] == models[peer][first:], "layer mismatch")
        keeps[e] = first
        removed.append(dict(unit=e, first=first, end=len(seq), witness=peer, frames=len(seq)-first,
                            fence=limits[e], peer_fence=limits[peer], suffix_sha=bc.fingerprint(seq[first:])))
        for t in range(first, len(seq)):
            proof.append(dict(unit=e, local=t, witness=peer, peer_local=t, stack=bc.fingerprint(seq[t])))
    check(set(keys) == set(TAILS) and len(set(keys.values())) == 1, "button is not an isolated duplicate")
    return keeps, removed, proof, keys


def rebuild(rows, keeps, pcm, cues, pages, positions):
    cuts, clips, text, chunks = [], [], [], []
    cursor = 0
    for row in rows:
        e, lo = row["unit"], row["start_frame"]
        n = keeps[e]
        if not n:
            check(e in SAME, "unexplained elimination")
            continue
        piece = pcm[lo*SPF:(lo+n)*SPF]
        chunks.append(piece)
        cuts.append(dict(event=e, unit=e, v385_start=lo, start_frame=cursor, end_frame_exclusive=cursor+n,
                         samples=len(piece), pcm_sha256=sha(piece)))
        for target, source, caption in ((clips, cues, False), (text, pages, True)):
            for x in source:
                if x["unit"] != e:
                    continue
                y = splice.relocate(x, lo, n, cursor, caption=caption)
                check(y["end"]-y["start"] == x["end"]-x["start"], "clipped payload")
                target.append(y)
        cursor += n
    joined = np.concatenate(chunks)
    br.clock.grid(cuts, cursor)
    check(len(joined) == cursor*SPF and len(clips) == len(cues)-4 and len(text) == len(pages)-2 and
          Counter((x["unit"], x["request"]) for x in clips if x["bus"] == "VOICE") ==
          Counter((x["unit"], x["request"]) for x in text) and
          all(a["end"] <= b["start"] for a, b in zip(text, text[1:])), "payload loss")
    before = [x for x in cues if x["unit"] not in SAME]
    for orig, x in zip(before, clips, strict=True):
        check(sha(joined[x["start"]:x["end"]]) == sha(pcm[orig["start"]:orig["end"]]), "sample drift")
    lookup = geo.keyed(cuts, "unit")
    projected, last = [], defaultdict(int)
    for x in positions:
        unit = SAME.get(x["unit"], x["unit"])
        y = lookup[unit]
        check(last[x["row"]] <= y["start_frame"], "order inversion after button collapse")
        last[x["row"]] = y["end_frame_exclusive"]
        projected.append(dict(row=x["row"], index=x["index"], event=x["event"], v385_unit=x["unit"],
                              chapter=unit, start=y["start_frame"], end=y["end_frame_exclusive"],
                              isolated_only=True))
    check(len(last) == 70 and len(projected) == 260 and len({x["event"] for x in projected}) == 64,
          "route coverage")
    return cuts, clips, text, joined, projected


def build(root, render=False):
    pins = {}
    saved, *baseline = geo.readback(root, pins, splice.OUT, V385, [
        "SUMMARY.json", "CHAPTERS.csv", "CUTS.csv", "CUES.csv", "CAPTIONS.csv", "LOOPS.csv", "POSITIONS.csv"])
    data, (parts, scripts, pcm, vis, _) = splice.base(root, pins)
    rows, cuts, cues, pages, loops, digest, pointers, certified = data
    for new, prior in zip((rows, cuts, cues, pages, loops, pointers), baseline, strict=True):
        check(history.csv_bytes(new) == history.csv_bytes(prior), "lost v385 binding")
    scenes = geo.keyed(vis["events"], "event")
    check(all(scenes[e][bc.VISIBLE] == p["layers"] for e, p in parts.items()), "changed layers")
    ordered = np.concatenate([pcm[q["old_start"]*SPF:(q["old_start"]+q["end_frame_exclusive"]-
                              q["start_frame"])*SPF] for q in rows])
    check(sha(ordered) == digest == saved["pcm_sha256"], "v385 PCM drift")
    hosts, candidates = layers(root, pins, scripts, scenes)
    context = buttons(root, pins, vis, scenes, candidates)
    raw, assets, sources = paired(root, pins, scenes, render)
    models, clock, ledger = stacks(scenes, hosts, raw, geo.keyed(certified, "event"))
    keeps, removed, proof, keys = trim(rows, models, cues, pages, scenes, ordered)
    sheet, audio, text, edited, paths = rebuild(rows, keeps, ordered, cues, pages, pointers)
    retained = {e: seq[:keeps[e]] for e, seq in clock.items() if keeps.get(e)}
    used = {(k, i) for seq in retained.values() for frame in seq for k, i, _, _ in frame}
    pairs = {raw[k][i] for k, i in used}
    all_pairs = {key for v in raw.values() for key in v}
    check(pairs == all_pairs and all(q["peer_local"] < keeps[q["witness"]] for q in proof),
          "no retained source witness")
    for q in sources:
        k = q["source"]
        q["sampled_direct"] = sum((k, i) in used for i in range(len(raw[k])))
        q["matched_by_planes"] = q["native_frames"]-q["sampled_direct"]
    compact = [dict(unit=e, retained=SAME.get(e, e), frames=96, exact_key=d,
                    parent_tail=TAILS[e], prior_context_verified=False) for e, d in keys.items()]
    summary = dict(family=F, group=26, events=len(models), routes=70, positions=len(paths),
                   original_units=len(rows), isolated_units=len(sheet), frames=len(edited)//SPF,
                   reduction=len(ordered)//SPF-len(edited)//SPF, suffixes=len(removed), shared_frames=len(proof),
                   unbound_button_time=sum(TAILS.values()), repeated_button_frames=192,
                   source_positions=sum(map(len, raw.values())), distinct_native_pairs=len(pairs),
                   direct_positions=len(used), visual_recipes=len({q["local_visual"] for q in ledger}),
                   voice=sum(q["bus"] == "VOICE" for q in audio), se=sum(q["bus"] == "SE" for q in audio),
                   captions=len(text), pcm_sha256=sha(edited), units_are_isolated=True,
                   unresolved="predecessor ownership, button duration, shutter onset, dynamic digits",
                   approved=False, media_changes=0, review_changes=0)
    check((len(sheet), len(proof), len(removed), len(used), len(pairs), len(edited)) ==
          (46, 6311, 22, 9036, 8686, 11933*SPF) and
          summary["reduction"] == len(proof)+summary["repeated_button_frames"]+sum(TAILS.values()) and
          summary["pcm_sha256"] == "DAAD1BE4F0BF7B5E46F89FA5ADF654D2E1C89A01CC481B5F1A03A5A4EDB7674E",
          "wrong coverage or splice")
    tables = dict(CHAPTERS=sheet, CUES=audio, CAPTIONS=text, POSITIONS=paths, BUTTONS=compact,
                  CONTEXT=context, SUFFIXES=removed, WITNESSES=proof, SCENES=ledger, SOURCES=sources)
    return summary, pins, tables, (scripts, retained, assets, edited)


def audit(root):
    summary, pins, tables, _ = build(root)
    return br.speech.previous.policy.outputs(summary, pins, **tables)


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
