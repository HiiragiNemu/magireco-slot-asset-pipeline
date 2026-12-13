"""Prove common shutter payloads, and keep conditional transition pixels out of dedup decisions."""

import argparse
from pathlib import Path

import numpy as np

from . import audit_ac4901_layer_inventory as inv
from .audit_final_media_history import check, sha

history, geo, old, br, bg, bc, mix, ass = inv.history, inv.geo, inv.old, inv.br, inv.bg, inv.bc, inv.mix, inv.ass
OUT = "ac4901_shutter_overlap_v391_20261213"
V390 = "A45E249865D24EC4B78F76A06CB07C58236AF0EF6DB078B721972585C7C027F0"
V320 = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
F = inv.F
SPF = 1600
END = 498
FIRST = 101
WITNESS = "ac4901_201"


def baseline(root, pins):
    scenes, events, hosts, lp, parts, route, other = inv.load(root, pins)
    positions = inv.routes_after(root, pins, route, events, parts)
    summary, catalog, refs, sources, late, edges = geo.readback(root, pins, inv.OUT, V390, [
        "SUMMARY.json", "EVENTS.csv", "POSITIONS.csv", "SOURCES.csv", "TAILS.csv", "NEXT_LAYER.csv"])
    check(history.csv_bytes(positions) == history.csv_bytes(refs) and summary["new_pairs"] == 18 and
          len(late) == 108 and not summary["approved"], "unbound inventory")
    return scenes, parts, other, positions, sources, edges, late, lp


def sound(root, pins, parts, other):
    evidence, scripts, chapters, nodes, originals = other
    grid, = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["EDIT_PLAN.csv"])
    pages = ass.layout(27, evidence, chapters, parts, nodes, pins, {})
    for lang, path in scripts.items():
        ass.script_bytes(path, lang, pages)
    plan = geo.pinned(pins, mix.PLAN, mix.slots.V265)
    pcm, trace = mix.reproduce(27, root, plan, chapters, evidence, pins)
    units, cues, captions, digest = mix.retime(chapters, [x for x in grid if x["family"] == F],
                                             pcm, trace["cues"], pages)
    mix.check_mix(27, units, cues, originals, [])
    totals, rows, expected, subs = geo.readback(root, pins, mix.OUT, inv.island.V379,
                                               ["FAMILIES.csv", "CHAPTERS.csv", "CUES.csv", "CAPTIONS.csv"])
    family, = [q for q in totals if q["family"] == F]
    check(digest == family["proposed_pcm"] and sha(pcm) == family["old_pcm"], "wrong PCM")
    for values, prior in ((units, rows), (cues, expected), (captions, subs)):
        selected = [q for q in prior if q["event"].startswith(F+"_")]
        check(all(all(str(x[k]) == ref[k] for k in x) for x, ref in zip(values, selected, strict=True)),
              "v379 mismatch")
    check(len(cues) == 421 and len(captions) == 56 and len(units) == 220, "audio scope")
    return geo.keyed(units, "unit"), cues, captions, pcm


def cuts(root, pins, targets, scripts):
    path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    doc = geo.pinned(pins, path, pins[str(path)])
    vis, auth = [ass.ref(pins, doc["inputs"][name+"_authority"]) for name in ("visual", "audio")]
    src = ass.ref(pins, vis["inputs"][0])["inputs"]
    actual = geo.pinned(pins, Path(src["runtime_scene_motion"]), src["runtime_scene_motion_sha256"])["events"]
    records, = geo.readback(root, pins, br.sc.OUT, V320, ["CUTS.csv"])
    cuts, instances, results = set(), set(), []
    for e in sorted(targets):
        row = geo.keyed([x for x in records if x["event"] == e], "role")
        a, b = actual[e]["scenes"]
        instances.add(bc.fingerprint([b]))
        for item, role in ((a, "primary"), (b, "secondary")):
            z, = item["cuts"]
            ref = row[role]
            check(item["name"] == ref["scene"] and z["cut_name"] == ref["cut"] and
                  z["instance_offset_frames"] == z["cut_start_frame"] == int(ref["cut_offset"]) == 0 and
                  z["cut_end_frame"]+1 == int(ref["cut_frames"]), "scene/clock drift")
        length = 100 if e in inv.SHUTTERS else 120
        check(a["cuts"][0]["node_count"] == int(e not in inv.SHUTTERS) and
              a["cuts"][0]["cut_end_frame"]+1 == length and row["secondary"]["cut"] == "ac8004_007" and
              int(row["secondary"]["cut_frames"]) == END, "wrong local cut")
        nodes = b["cuts"][0]["nodes"]
        check([x["name"] for x in nodes] == ["通常画面_シャッター", "字幕", "字幕_複合"] and
              all(len(n["children"]) == 1 and n["children"][0]["name"] == "2DLayer" and
                  not n["children"][0]["children"] and not n["children"][0]["motions"]
                  for n in nodes[1:]), "unaccounted text layer")
        cuts.add(row["secondary"]["sha256"])
        results.append(dict(event=e, primary_length=length, primary_sha=row["primary"]["sha256"],
                            secondary_length=END, secondary_sha=row["secondary"]["sha256"],
                            scene=bc.fingerprint([b]), playback_observed=False))
    check(len(results) == 21 and len(cuts) == len(instances) == 1, "different secondary")
    return results, auth


def local_media(root, pins, catalog, needed):
    clocks, = geo.readback(root, pins, old.OUT, bg.states.V370, ["SOURCE_CLOCKS.csv"])
    clocks = geo.keyed(clocks, "sha256")
    assets, raw, specs, cache = {}, {}, {}, {}
    for q in catalog:
        k = int(q["source"])
        if k not in needed:
            continue
        s = needed[k]
        _, digest = old.register(root, pins, specs, s)
        check(q["sha256"] == digest and q["path"] == s["path"] and
              (s["width"], s["height"]) == (416, 232), "different source")
        if digest not in cache:
            ids = {}
            image = bg.unpack(s, clocks, pins, frame_ids=ids)
            keys = [sha((a+b).encode("ascii")) for a, b in
                    zip(ids["color_frames"], ids["alpha_frames"], strict=True)]
            cache[digest] = image, keys
        assets[k], raw[k] = cache[digest]
        check(bc.fingerprint(raw[k]) == q["pairs"] and
              (k == 2417 or np.all(assets[k][1] == 255)), "unproven lower layer")
    check(set(assets) == set(needed), "unmapped source")
    return assets, raw


def overlay_contract(alpha, base):
    check(alpha.shape == (30, 232, 416) and base.shape == (480, 232, 416) and
          alpha.dtype == base.dtype == np.uint8 and np.all(base == 255), "unknown layer dimensions")
    check(np.flatnonzero(alpha.min(axis=(1, 2)) < 255).tolist() == [*range(5), *range(21, 30)] and
          np.all(alpha.max(axis=(1, 2)) > 0), "shutter changed")
    check([(a == 0).sum() for a in alpha[:5]] == [55680, 51968, 41760, 28304, 13920], "mask drift")
    return [dict(frame=t, base_ordinal=t-18 if t >= 18 else "", open_pixels=int((a == 0).sum()),
                 partially_open=int(((a > 0) & (a < 255)).sum()),
                 prior_exposed=t < 5, base_hidden=18 <= t < 21) for t, a in enumerate(alpha)]


def local_opening(scene, assets):
    layers = scene[bc.VISIBLE]
    check(not scene["runtime_symbolic_nodes"] and not scene["non_movie_text_z2d_nodes"] and
          scene["presentation_frame_count"] == END, "unclassified scene")
    direct = scene["event"] not in inv.SHUTTERS
    check([(z["source"]["global_index"], z["event_start_frame"], z["event_end_frame_inclusive"],
            z["owning_gdp_layer_index"]) for z in layers[-2:]] == [(6974, 18, 497, 11), (2417, 0, 29, 11)]
          and all(z["effective_renderer_state"] == 1 and tuple(z["virtual_layer_rect_ltrb"]) == bg.CROP
                  for z in layers), "changed paint order")
    top, alpha = assets[2417]
    if direct:
        check(len(layers) == 4 and [(x["event_start_frame"], x["event_end_frame_inclusive"],
              x["owning_gdp_layer_index"]) for x in layers[:2]] == [(60, 119, 5), (0, 59, 5)],
              "incorrect opening")
        key = layers[1]["source"]["global_index"]
        lower = assets[key][0][:5]
    else:
        check(len(layers) == 2, "unexpected underlay")
        key, lower = "", np.zeros_like(top[:5])
    frames = np.stack([geo.duo.source_over(lower[t], top[t], alpha[t]) for t in range(5)])
    return dict(event=scene["event"], source=key, direct=direct, recipe=sha(frames), local_only=not direct,
                **{"rgb_"+str(t): sha(frame) for t, frame in enumerate(frames)})


def exact_audio(auth, pins, targets):
    excluded = auth["excluded_audio_rows"]
    check(len(excluded) == len(targets) and {x["event"] for x in excluded} == targets and
          all(mix.cue_key(27, x, pins)[:4] == (226, 551, "BGM", 64704) for x in excluded),
          "lost BGM exclusion")
    rows = [x for x in auth["retained_audio_rows"] if x["event"] in targets and x["request_id"] == 419]
    path, = {Path(q["official_source"]["path"]) for q in rows}
    check(len(rows) == len(targets) and all(mix.cue_key(27, x, pins)[:4] == (419, 1005, "SE", 34080)
                                          for x in rows), "wrong event sound")
    wave = br.clock.audio(path)
    check(wave.shape == (126002, 2) and wave.dtype == np.dtype("<f4") and np.isfinite(wave).all() and
          int(np.flatnonzero(wave.any(axis=1))[-1])+34081 == 153568 and not wave[-82:].view("u1").any(),
          "tail evidence changed")
    return sha(wave[-82:])


def witness(unit, cues, captions, pcm):
    e = unit["unit"]
    a, b = unit["old_start"], unit["old_end"]
    payload = pcm[a*SPF:b*SPF]
    check(0 <= a < b and b-a == unit["end_frame_exclusive"]-unit["start_frame"] == END and
          payload.shape == (END*SPF, 2) and np.isfinite(payload).all() and
          sha(payload) == unit["pcm_sha256"] and payload.any() and
          not any(x["unit"] == e for x in captions) and
          int(np.flatnonzero(payload.any(axis=1))[-1])+1 == 153568, "PCM or caption drift")
    offset = unit["start_frame"]*SPF
    hits = [(x["request"], x["sound"], x["bus"], x["start"]-offset, x["end"]-offset)
            for x in cues if x["unit"] == e]
    basic = [(438, 1035, "SE", 0, 70236), (419, 1005, "SE", 34080, 160082),
             (439, 1036, "SE", 34512, 141617)]
    extra = basic[:1]+[(893, 3125, "SE", 0, 151013)]+basic[1:]
    check(hits == basic or hits == extra, "wrong sound order")
    check(max(q[-1] for q in hits) == 100*SPF+82 and not payload[100*SPF:].view("u1").any(),
          "cross-boundary tail is not zero")
    return dict(unit=e, start=unit["start_frame"], extra_se=hits == extra, requests=[x[0] for x in hits],
                last_sound_exclusive=160082, last_nonzero_exclusive=153568, pcm_sha=sha(payload),
                main_overrun_samples=82 if e in inv.SHUTTERS else 0,
                safe_suffix_sha=sha(payload[FIRST*SPF:]), protected_until=FIRST)


def propose(witnesses, frames):
    check(len(frames) == END and len(set(frames[FIRST:])) == END-FIRST and
          len({x["safe_suffix_sha"] for x in witnesses}) == 1 and
          all((x["last_sound_exclusive"]+SPF-1)//SPF == x["protected_until"] == FIRST
              for x in witnesses), "not a silent shared suffix")
    retained = geo.keyed(witnesses, "unit")[WITNESS]
    check(retained["start"] == max(x["start"] for x in witnesses), "wrong final representative")
    rows = []
    for q in witnesses:
        if q["unit"] == WITNESS:
            continue
        check(q["start"]+END <= retained["start"], "overlapping chapters")
        rows.append(dict(unit=q["unit"], local_first=FIRST, count=END-FIRST, first=q["start"]+FIRST,
                         end=q["start"]+END, peer=WITNESS, peer_first=retained["start"]+FIRST,
                         frame_pairs=bc.fingerprint(frames[FIRST:]), pcm=q["safe_suffix_sha"],
                         local_only=True, release=False))
    return rows


def audit(root):
    pins = {}
    scenes, parts, other, positions, catalog, edges, late, lp = baseline(root, pins)
    targets = {e for e, s in scenes.items() if any(z["source"]["global_index"] == 6974 for z in s[bc.VISIBLE])}
    clock, auth = cuts(root, pins, targets, other[1])
    references = [q for q in positions if q["event"] in targets]
    check(len(references) == 36 and all(not q["following"] for q in references), "transition is not terminal")
    needed = {z["source"]["global_index"]: z["source"] for e in targets for z in scenes[e][bc.VISIBLE]
              if z["event_start_frame"] < 30}
    assets, raw = local_media(root, pins, catalog, needed)
    masks = overlay_contract(assets[2417][1], assets[6974][1])
    intros = [local_opening(scenes[e], assets) for e in sorted(targets)]
    direct = [q for q in intros if q["direct"]]
    check(len(direct) == 18 and all(len({x["rgb_"+str(t)] for x in direct}) == 18 for t in range(5)),
          "opening equivalence changed")
    check(len(set(raw[6974])) == 480, "repeated base frame")
    # Only the unoverlaid suffix is eligible for raw plane identity.
    frames = [None]*30+raw[6974][12:]
    zero = exact_audio(auth, pins, targets)
    units, cues, captions, pcm = sound(root, pins, parts, other)
    rows = [witness(u, cues, captions, pcm) for e, u in units.items() if e in targets]
    check(len(rows) == 19 and
          {q["unit"] for q in rows if q["extra_se"]} == {f"ac4901_{i}" for i in range(184, 190)} and
          len({q["pcm_sha"] for q in rows}) == 2 and sum(x["main_overrun_samples"] for x in rows) == 82,
          "chapter scope")
    cuts_plan = propose(rows, frames)
    common = [dict(local=t, source=6974, ordinal=t-18, pair=frames[t]) for t in range(FIRST, END)]
    summary = dict(family=F, routes=len(references), events=len(clock), old_chapters=len(rows), different_intros=18,
                   unresolved_contexts=len([q for q in edges if q["state"] == "POSSIBLE_UNDER_SHUTTER"]),
                   excluded_bgm=len(targets), pcm_classes=2, optional_se_893=6, sound_419_extra_sha=zero,
                   shared_picture_first=5, last_scheduled_sample_exclusive=160082, first_free_frame=FIRST,
                   silent_shared_frames=len(common), suffixes=len(cuts_plan), total_alias_frames=len(common)*len(cuts_plan),
                   old_family_frames=35654, isolated_proposal_frames=35654-len(common)*len(cuts_plan),
                   approved=False, cut_live_source=False, media_changes=0, review_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, CUTS=clock, MASKS=masks, OPENINGS=intros,
                                              AUDIO=rows, SUFFIXES=cuts_plan, FRAMES=common)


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
