"""Internal ac0917 longform: prove silent suffix aliases, distinguish asset trim from player time."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_button_background as bg
from . import repair_ac1103_dual_stream as enc
from .audit_final_media_history import check, file_sha256, sha

old, geo, history = bg.old, bg.geo, bg.history
speech = old.speech
prev, clock, SPF = speech.previous, speech.clock, speech.SPF
OUT = "native416_ac0917_editorial_control_v373_20261213"
V372 = "65E2360795E87B51A7FA159011DC1838CCC6C06CCFE7C5D3057977478727DC46"
E1, E3, E4, E5, E6, E7, E8, E9 = (f"ac0917_{n:03d}" for n in (1, 3, 4, 5, 6, 7, 8, 9))
FRAMES = 2013
SUMS = "4DCD22E997DF7C494823AB0E870BD0639BA4573FF5C834A29C49743CEBFB2EDB"
RGB = "F4AEA7DD894FC13C837AAD87645407DF7134E76414891A44B1715C244EE47CB2"
PCM = "BDD4436A5B93AA5BFC23F0D6EB381C43AC6D9A448E435C256A86E5880672C727"
LANG = ("none", "ja", "zh")


def limits(cut):
    return cut["start_frame"], cut["end_frame_exclusive"]


def source_data(root):
    pins = {}
    primary, idx = old.ass.indexes(root, pins)
    media = [x for x in idx if x["review_group_id"] == primary[27]["review_group_id"]]
    check({m["edition"] for m in media} == set(LANG) and len(media) == 3, "wrong group")
    parts, sound = prev.evidence(primary[27], media, pins)
    folder = Path(sound["source_evidence"]["path"]).parent/"manifests"
    plan = geo.pinned(pins, folder/"PRODUCTION_MANIFEST.json", prev.MANIFEST)
    loops, voices, visual = (old.ass.ref(pins, plan["inputs"][k])
                             for k in ("loop_authority", "audio_authority", "visual_authority"))
    binary = loops["exact_slot_binary"]
    history.link(pins, Path(binary["path"]), geo.duo.abi.GAME)
    coverage, = geo.readback(root, pins, prev.OUT, speech.V367, ["COVERAGE.csv"])
    check({int(c["row"]) for c in coverage} == set(range(22)) and len(coverage) == 22
          and sum(len(x["source"].split("|")) for x in coverage) == 75, "branch coverage")
    prior = speech.recut(sound["chapters"], coverage)
    sources = speech.source_grid(parts, loops, prior, pins)
    ref = dict(path=str(folder/"EVENT_MANIFESTS.json"), sha256=prev.EVENTS)
    _, pcm, cues = speech.audio_plan(sound, parts, binary, ref, prior, voices["excluded_audio_rows"])
    pages = speech.caption_plan(folder, parts, sound["chapters"], prior, sound["mix"]["cues"])
    proof, = geo.readback(root, pins, speech.OUT, old.V368, ["SUMMARY.json"])
    check(sha(pcm) == proof["retained_pcm_sha256"] and pcm.shape == (2237*SPF, 2), "edited audio baseline")
    *_, clocks = bg.evidence(root, pins)
    masks, buttons = geo.readback(root, pins, bg.OUT, V372, ["MASKS.csv", "BUTTONS.csv"])
    active = {(int(b["route"]), int(b["position"]), b["button"]) for b in buttons
              if b["group"] == "28" and b["previous"]}
    check(len(active) == 8 and active == {(int(c["row"]), i, e) for c in coverage
          for i, e in enumerate(c["source"].split("|")) if e in (E6, "ac0917_010")}, "button coverage")
    projection = geo.keyed(visual["events"], "event")
    for e, part in parts.items():
        check([{k: v for k, v in x.items() if k != "loop_aware_render_segments"} for x in part["layers"]]
              == projection[e]["layers_in_render_pass_order_under_to_top"], "layer order or crop")
    check([(e, len(p["runtime_symbolic_nodes"])) for e, p in parts.items() if p["runtime_symbolic_nodes"]]
          == [(E5, 5)], "counter scope")
    extra, = projection[E7]["loadable_layers_excluded_by_exact_parent_clock"]
    check(extra in loops["parent_clock_excluded_occurrences"], "missing authored loop")
    return pins, parts, folder, prior, pcm, cues, pages, coverage, sources, clocks, masks, loops, extra


def authored_tail(part, parent, extra):
    # Authoring continues through position 329. No claim that the runtime reaches 280.
    movie, = part["layers"]
    check(movie["parent_z2d"] == parent["parent_z2d"] == extra["parent_z2d"] and
          movie["event"] == parent["event"] == extra["event"] == E7 and
          (parent["scene_start_frame"], parent["scene_loop_frame"], parent["scene_end_frame_inclusive"],
           parent["active_event_start_frame"], parent["active_event_end_frame_inclusive"]) == (0, 300, 329, 0, 279)
          and parent["mapping_policy"] == "intro_then_scene_loop" and
          (movie["source"]["global_index"], movie["authored_event_start_frame"],
           movie["authored_event_end_frame_inclusive"], movie["source"]["frame_count"]) == (2348, 0, 299, 300)
          and (extra["source"]["global_index"], extra["authored_event_start_frame"],
               extra["authored_event_end_frame_inclusive"], extra["source"]["frame_count"]) == (2349, 300, 329, 30)
          and extra["effective_frame_count"] == 0 and extra["runtime_load_disposition"] == "LOADABLE_BY_EXACT_NAME"
          and part["final_frame_hold_frames"] == 7, "unverified extension")
    return [(2348, j) for j in range(280, 300)] + [(2349, j) for j in range(30)]


def decode_all(parts, clocks, masks, extra, pins):
    """Read both decoded YUV planes; do not identify different sources from RGB alone."""
    rows = [l for p in parts.values() for l in p["layers"]] + [extra]
    assets, cache, signatures = {}, {}, {}
    for l in rows:
        s = l["source"]
        idx, digest = s["global_index"], s["sha256"]
        if idx in assets:
            continue
        if digest not in cache:
            hashes = {}
            rgb, alpha = bg.unpack(s, clocks, pins, frame_ids=hashes)
            ids = list(zip(hashes["color_frames"], hashes["alpha_frames"], strict=True))
            if s["width"] == 512:
                rect = tuple(l["virtual_layer_rect_ltrb"])
                ref, = [x for x in masks if x["sha256"] == digest and x["rect"] == str(rect)]
                check(l["owning_gdp_layer_index"] == 47 and sha(alpha) == ref["native_sha"], "button mask")
                rgb, alpha = (np.stack([bg.project(f, rect) for f in stream]) for stream in (rgb, alpha))
                check(sha(alpha) == ref["projected_sha"], "projection drift")
                rgb = geo.duo.source_over(np.zeros_like(rgb), rgb, alpha)
            else:
                check(rgb.shape[1:] == (232, 416, 3) and alpha.min() == 255, "unknown transparent movie")
            cache[digest] = rgb, ids
        assets[idx], ids = cache[digest]
        signatures.update({(idx, i): sig for i, sig in enumerate(ids)})
    check((len(assets), len(cache), len(signatures)) == (21, 19, 2214), "source loss")
    return assets, signatures


def schedule(part):
    """Map one event to native source ordinals, in render order, without assuming a carry-in."""
    table = [[] for _ in range(part["visual_frames"])]
    for l in part["layers"]:
        idx = l["source"]["global_index"]
        blend = l["renderer_contract"]
        add = idx in (7154, 7155)
        check(blend["equation"] == 32774 and blend["gl_blend_func_separate"] ==
              ([770, 1, 1, 1] if add else [770, 771, 1, 771]) and
              tuple(l["physical_viewport_crop_ltrb"]) == bg.CROP and
              (l["source"]["width"] == 512 or tuple(l["virtual_layer_rect_ltrb"]) == bg.CROP),
              "unexpected blend or surface")
        for s in l["loop_aware_render_segments"]:
            check(s["source_name"] == l["source_name"], "segment identity")
            for i in range(s["frame_count"]):
                dst = table[s["event_start_frame"]+i]
                check((add and len(dst) == 1 and dst[0][0] == 7150) or (not add and not dst),
                      "lost base or unexpected overlap")
                dst.append((idx, s["source_start_frame"]+i))
    e = part["event"]
    n = 84 if e == E6 else len(table)
    check(all(len(frame) == (2 if e == E5 else 1) for frame in table[:n]) and
          not any(table[n:]) and (e != E6 or len(table)-n == 34), "unaccounted blank span")
    return table


def common_runs(left, right):
    same = [x == y for x, y in zip(left, right, strict=True)]
    return np.flatnonzero(np.diff(np.r_[False, same, False])).reshape(-1, 2).tolist()


def aliases(table, ids, prior, pcm, pages, cues):
    """Only remove a fully silent, uncaptioned suffix mapped to surviving transparent+color samples."""
    def sig(e):
        check(all(len(f) == 1 for f in table[e]), "not a single source")
        return [ids[f[0]] for f in table[e]]
    pairs, results = [], []
    for a, b in ((E4, E3), (E8, E9)):
        runs = common_runs(sig(a), sig(b))
        until = len(table[a])
        check(runs and runs[0] == [0, 26] and runs[-1][1] == until, "prefix/suffix changed")
        for start, end in runs:
            x, y = [pcm[(prior[e]["start_frame"]+start)*SPF:(prior[e]["start_frame"]+end)*SPF]
                    for e in (a, b)]
            if start == 0:
                check(not np.array_equal(x, y), "recheck common opening")
            pairs.append(dict(left=a, right=b, start=start, end=end, pcm_equal=np.array_equal(x, y),
                              disposition="SHARE_TAIL" if end == until else
                              "RETAIN_DISTINCT_SOUND" if start == 0 else "RETAIN_INTERIOR"))
        results.append((a, runs[-1][0], b))
    results.append((E9, 180, E9))
    check(results == [(E4, 270, E3), (E8, 143, E9), (E9, 180, E9)], "unreviewed edit")
    sizes = {e: c["end_frame_exclusive"]-c["start_frame"] for e, c in prior.items()}
    sizes.update({e: n for e, n, _ in results})
    sizes[E7] = 330
    edits = []
    for e, start, dest in results:
        for i in range(start, len(table[e])):
            j = i if dest == E3 or i < 150 else 150+(i-150) % 30
            left, right = table[e][i][0], table[dest][j][0]
            check(j < sizes[dest] and ids[left] == ids[right], "changed frame or absent representative")
            for ev, pos in ((e, i), (dest, j)):
                k = prior[ev]["start_frame"]+pos
                check(not pcm[k*SPF:(k+1)*SPF].any() and not any(
                    c["start"] < (k+1)*SPF and c["end"] > k*SPF for c in cues) and not any(
                    p["retained"] and p["new_start"] <= k < p["new_end"] for p in pages),
                    "nonempty suffix")
            edits.append(dict(event=e, local_frame=i, source=left[0], ordinal=left[1],
                              target_event=dest, target_local=j, target_source=right[0], target_ordinal=right[1],
                              yuv=ids[left][0], alpha=ids[left][1]))
    check(len(edits) == 267, "unexpected suffix count")
    return sizes, pairs, edits


def recut(prior, sizes, pcm, cues, pages):
    result = np.zeros((sum(sizes.values())*SPF, 2), dtype="float32")
    cuts, moved, shifted = {}, [], []
    cursor = 0
    for e, c in prior.items():
        start, stop = limits(c)
        count = sizes[e]
        keep = min(count, stop-start)
        check(count > 0 and not pcm[(start+keep)*SPF:stop*SPF].any(), "nonzero audio would be lost")
        samples = pcm[start*SPF:(start+keep)*SPF]
        result[cursor*SPF:(cursor+keep)*SPF] = samples
        check(sha(samples) == sha(result[cursor*SPF:(cursor+keep)*SPF]), "audio copy drift")
        cuts[e] = dict(c, v368_start=start, v368_end=stop, start_frame=cursor, end_frame_exclusive=cursor+count,
                       pcm_kept_sha256=sha(samples), retained_samples=len(samples), silent_pad=(count-keep)*SPF)
        cursor += count
    clock.grid(list(cuts.values()), FRAMES)
    for q in cues:
        cut = cuts[q["event"]]
        start, stop = limits(cut)
        shift = (start-cut["v368_start"])*SPF
        x, y = q["start"]+shift, q["end"]+shift
        check(start*SPF <= x < y <= stop*SPF and
              np.array_equal(pcm[q["start"]:q["end"]], result[x:y]), "clip crossed splice")
        moved.append(dict(q, start=x, end=y, slack=stop*SPF-y))
    for p in pages:
        row = p.copy()
        if row["retained"]:
            cut = cuts[p["event"]]
            start, stop = limits(cut)
            a, b = [p[k]+start-cut["v368_start"] for k in ("new_start", "new_end")]
            check(start <= a < b <= stop, "subtitle crossed splice")
            row.update(new_start=a, new_end=b, start_cs=speech.cs_for_frame(a), end_cs=speech.cs_for_frame(b))
        shifted.append(row)
    check(np.isfinite(result).all() and np.max(np.abs(result)) < 1, "clipped mix")
    return cuts, result, moved, shifted


def compose(layers, assets):
    base, *extra = layers
    image = assets[base[0]][base[1]]
    if extra:
        (idx, pos), = extra
        check(idx in (7154, 7155) and base[0] == 7150, "wrong additive order")
        image = np.minimum(255, image.astype("u2")+assets[idx][pos]).astype("u1")
    return image


def render(cuts, schedule_by_event, extra, assets, ids, edits):
    film = np.zeros((FRAMES, 232, 416, 3), dtype="u1")
    places, seen = [], set()
    for e, c in cuts.items():
        seq = schedule_by_event[e].copy()
        if e == E7:
            seq.extend([[x] for x in extra])
        if e == E1:
            seq.extend([seq[-1]]*65)
        a, b = limits(c)
        check(len(seq) >= b-a, "implicit frame extension")
        for i, layers in enumerate(seq[:b-a]):
            kind = ("EDITORIAL_SOURCE_EXTENSION" if e == E7 and i >= 280 else
                    "EDITORIAL_HOLD" if e == E1 and i >= 187 else
                    "ISOLATED_CLEAR" if not layers else "BUTTON_ON_ZERO" if layers[0][0] >= 6900 and e != E5 else
                    "ADDITIVE_NO_COUNTER" if e == E5 else "MOVIE")
            if layers:
                film[a+i] = compose(layers, assets)
            else:
                check(e == E6 and 84 <= i < 118, "unclassified clear")
            seen.update(layers)
            places.append(dict(frame=a+i, event=e, local=i, role=kind,
                               sources="|".join(f"{j}:{k}" for j, k in layers), rgb=sha(film[a+i])))
    for row in edits:
        dest = cuts[row["target_event"]]["start_frame"]+row["target_local"]
        pair = row["source"], row["ordinal"]
        check((row["target_source"], row["target_ordinal"]) in seen and
              np.array_equal(film[dest], assets[pair[0]][pair[1]]), "alias RGB differs")
        row["representative_frame"] = dest
    represented = seen | {(a["source"], a["ordinal"]) for a in edits}
    check(represented == set(ids) and len(places) == FRAMES, "lost source address")
    extra_ids = {ids[p] for p in extra}
    check(len(extra_ids) == 50 and not extra_ids.intersection(ids[p] for p in seen-set(extra)),
          "unverified extra images")
    return film, places, len(seen)


def build(root):
    (pins, parts, folder, prior, pcm, cues, pages, coverage, sources, clocks,
     masks, loops, extra) = source_data(root)
    parent, = geo.keyed(loops["events"], "event")[E7]["parent_z2d_schedules_in_gfdirection_order"]
    extension = authored_tail(parts[E7], parent, extra)
    table = {e: schedule(parts[e]) for e in prior}
    assets, ids = decode_all(parts, clocks, masks, extra, pins)
    sizes, pairs, edits = aliases(table, ids, prior, pcm, pages, cues)
    cuts, mix, moved, shifted = recut(prior, sizes, pcm, cues, pages)
    film, places, direct = render(cuts, table, extension, assets, ids, edits)
    joins = speech.joins(cuts, coverage, moved, shifted)
    for edge in joins:
        edge["duration_changed"] = sizes[edge["left"]] != parts[edge["left"]]["presentation_frames"]
    for row in coverage:
        path = row["proposed"].split("|")
        check([e for e in cuts if e in path] == path, "out of order")
        row.update(start_frames="|".join(str(cuts[e]["start_frame"]) for e in path),
                   single_play_claim=False, exact_visual_carry=False)
    pages_only = [x for x in shifted if x["retained"]]
    scripts = {}
    for lang in LANG[1:]:
        name = "ac0917_exhaustive_"+lang+".ass"
        baseline = speech.project_ass(folder/name, pages)
        history.link(pins, root/speech.OUT/name, sha(baseline))
        scripts[name] = speech.project_ass(folder/name, shifted)
    check(len(pages_only) == 14 and len(moved) == 21 and len(extension) == 50 and
          sum(c["silent_pad"] for c in cuts.values()) == 43*SPF, "timeline loss")
    summary = dict(status="INTERNAL_EDITORIAL_CONTROL_ONLY", approved=False, publishable=False, review_changes=0,
                   scope="cross-route collection, not a native session", versions=3, groups=1, routes=len(coverage),
                   frames=FRAMES, v23_frames=2734, v368_frames=2237, removed_silent_frames=len(edits),
                   unique_source_addresses=len(ids), direct_addresses=direct, aliased_addresses=len(ids)-direct,
                   raw_source_addresses_beyond_parent=len(extension), replacing_held_frames=7,
                   extension_silent_samples=43*SPF, roles=dict(Counter(x["role"] for x in places)),
                   retained_cues=dict(Counter(q["bus"] for q in moved)), excluded_bgm=3, captions_per_language=14,
                   rgb_sha256=sha(film), pcm_sha256=sha(mix), samples_per_channel=len(mix),
                   open=["006/010 background playback and 006 sound tail", "001 visual continuation",
                         "005 dynamic value and effect composition", "007 editorial extension outside player",
                         "bilinear crop model vs device"])
    check(summary["rgb_sha256"] == RGB and summary["pcm_sha256"] == PCM, "preflight master drift")
    tables = dict(CUTS=list(cuts.values()), JOINS=joins, ROUTES=coverage, AUDIO=moved, SUBTITLES=shifted,
                  SOURCES=sources, TIMELINE=places, TAIL_ALIASES=edits, COMMON_RUNS=pairs)
    return summary, pins, tables, scripts, film, mix


def path_at(folder, lang):
    return folder/f"INTERNAL_ONLY_ac0917_editorial__{lang}.mp4"


def luma_error(film, decoded):
    check(film.shape == (*decoded.shape, 3) and len(film), "luma alignment")
    worst = 0.
    for i in range(0, len(film), 30):
        x = film[i:i+30].astype(np.float32)
        y = x[..., 0]*.299 + x[..., 1]*.587 + x[..., 2]*.114
        worst = max(worst, float(np.abs(y-decoded[i:i+30]).mean((1, 2)).max()))
    check(worst < 6, f"luma mismatch {worst}")
    return round(worst, 6)


def playback(folder, data, *, create):
    summary, pins, tables, scripts, film, mix = data
    files = {}
    for name, blob in scripts.items():
        target = folder/name
        if create:
            with target.open("xb") as f:
                f.write(blob)
        check(target.read_bytes() == blob, "caption drift")
        files[name] = sha(blob)
    pages = [dict(observed_start=p["new_start"], observed_end=p["new_end"])
             for p in tables["SUBTITLES"] if p["retained"]]
    windows = [(x["observed_start"], x["observed_end"]) for x in pages]
    for name in scripts:
        speech.page_masks(speech.text_control(folder/name, "grid", FRAMES), windows)
    filters = {lang: old.ass.STABLE.format(name=f"ac0917_exhaustive_{lang}.ass") for lang in LANG[1:]}
    slots = [dict(start_ms=p["start_cs"]*10, end_ms=p["end_cs"]*10)
             for p in tables["SUBTITLES"] if p["retained"]]
    if create:
        enc.encode(folder, film, mix, filters, path_for=path_at)
    checks = {}
    for lang in LANG:
        path = path_at(folder, lang)
        record = enc.probe(path, FRAMES)
        audio = clock.audio(path)
        record["peak"] = round(float(np.abs(audio).max()), 8)
        check(record["peak"] < 1, "decoded AAC clipping")
        record["min_chapter_cosine"] = round(clock.similarity(mix, audio, tables["CUTS"]), 8)
        y = np.frombuffer(geo.ao.media.decode(path), "u1").reshape(FRAMES, 232, 416)
        if lang == "none":
            clean = y
            record["max_frame_luma_mae"] = luma_error(film, clean)
            ref = enc.grid.pix.bottom(path, FRAMES)
            spans = speech.dark_spans(clean)
            check(spans == [[990, 1024]], f"unexpected dark spans: {spans}")
            record["dark_spans"] = spans
            record["min_dark_rms"] = round(float(np.sqrt(np.mean(
                audio[990*SPF:1024*SPF].astype("f8").reshape(34, -1)**2, axis=1)).min()), 9)
            check(record["min_dark_rms"] > 0, "silent tail")
        else:
            record["page_transitions"] = speech.verify_caption_frames(clean, y, pages)
            record["glyphs"] = enc.grid.burn_check(path_at(folder, "none"), ref, path, filters[lang],
                                                    slots, "ac0917", lang)
        checks[lang] = record
        files[path.name] = record["sha256"]
    check(len({q["aac"] for q in checks.values()}) == 1 and
          len({q["sha256"] for q in checks.values()}) == 3, "language or audio track drift")
    out = prev.policy.outputs(summary, pins, **tables)
    out["PLAYBACK.json"] = history.json_bytes(checks)
    files.update({k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(files.items())).encode()
    if create:
        history.save(folder, out)
    check(all((folder/k).read_bytes() == v for k, v in out.items()) and
          {p.name for p in folder.iterdir()} == set(files) | {"SHA256SUMS.txt"}, "unbound output")
    return sha(out["SHA256SUMS.txt"])


def run(root, mode):
    out = root/OUT
    check(mode in ("preflight", "save", "verify"), "unknown mode")
    if mode == "verify":
        check(out.resolve(strict=True).parent == root and file_sha256(out/"SHA256SUMS.txt") == SUMS,
              "detached or unbound output")
    check(mode != "save" or not out.exists(), "preserve existing output")
    data = build(root)
    print(history.json_bytes(data[0]).decode(), flush=True)
    if mode == "save":
        with TemporaryDirectory(dir=root, prefix="ac0917_internal_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            digest = playback(stage, data, create=True)
            check(digest == SUMS and not out.exists(), "unreviewed media change or concurrent output")
            stage.rename(out)
            print(out, digest)
    elif mode == "verify":
        digest = playback(out, data, create=False)
        check(digest == SUMS, "checkpoint mismatch")
        print(out, digest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--mode", choices=("preflight", "save", "verify"), required=True)
    args = p.parse_args()
    run(args.root.resolve(strict=True), args.mode)
