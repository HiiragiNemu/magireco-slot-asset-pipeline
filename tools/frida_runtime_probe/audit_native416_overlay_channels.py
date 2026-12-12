"""Test what the legacy 'screen' edits retained of the named second picture streams.

The masks below are loss diagnostics, not a new alpha transfer function,
a renderer-state mapping or permission to add audio to the clean story.
"""
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_secondary_audio as sec
from . import audit_native416_source_bindings as bindings
from . import build_ac4001_standby_material as media
from . import repair_native416_limiter_clock as fx
from . import render_event_manifest as renderer
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned


OUT = "native416_overlay_channels_v327_20261213"
HOLDS = "BEDB5A2C099A373E0649575662B088C1026318B8809D50984EDC866A7FA45170"
FILES = "C37FEE7A9A5A0C4ED227CC1283BAAD194DF4F42BCAA66119D848426707E2A4A9"
RAW = {
    "patch:1803": "98B597841B7E2D69789AA015F88FC1BB97C106CF7D80EE40A8BBDA809E81C86F",
    "patch:1811": "5A0916C79090F9DBA6258607E35E5CA02E5F2E728FD1510BA2A0894D778E14B8",
    "patch:1812": "F1E4E1D0F2998F6525DD9577B42AA7B707F4878D8009C7463966026409A250D1",
}
CLIPS = ("screen_overlay", "loop_screen_overlay")


def containers(pins):
    spec = pinned(pins, media.PLAN, "E3F804FCBC99803F7C8C101CAF740E62B3FF0B3949ABD0B0E50AC897C4C31D46")
    main = Path(spec["cri"])
    patch = main.parent.parent/"Unpacked_patch/cri2.bin"
    index = spec["inputs"]["index"]
    result = {}
    for kind, path, idx, digest in [("main", main, Path(index["path"]), index["sha256"]),
                                    ("patch", patch, patch.with_name("cri2_add.bin"), bindings.PATCH_INDEX)]:
        history.link(pins, idx, digest)
        result[kind] = (path, media.cri.read_offsets(path, idx))
    return result


def picture_mask(rgb, alpha):
    check(rgb.shape == (*alpha.shape, 3) and rgb.dtype == alpha.dtype == np.uint8, "channel mismatch")
    # No conversion of alpha to legal video range. Ignore translucent edges.
    return (alpha >= 200) & (rgb.max(axis=3) < 55)


def decode_picture(ref, packages, files):
    n, w, h = (int(ref[k]) for k in ("frame_count", "width", "height"))
    pack, i, name = ref["package"], int(ref["package_index"]), ref["official_name"]
    identity = f"{pack}:{i}"
    path, offsets = packages[pack]
    a, b = media.cri.slice_bounds(offsets, i)
    with path.open("rb") as fh:
        fh.seek(a)
        raw = fh.read(b-a)
    digest = sha(raw)
    if identity in RAW:
        check((w, h) in ((208, 120), (256, 144)) and digest == RAW[identity], "effect slice mismatch")
    else:
        bound = files[identity]
        check((w, h) == (416, 232) and bound["name"] == name and bound["raw_sha256"] == digest
              and a == int(bound["offset"]) and b-a == int(bound["size"]), "raw slice mismatch")
    rgb = np.frombuffer(media.decode(raw, fmt="rgb24"), "u1").reshape(n, h, w, 3)[:, ::-1]
    yuv = np.frombuffer(media.decode(raw, "0:v:1", "yuv420p"), "u1").reshape(n, h*w*3//2)
    alpha = yuv[:, :h*w].reshape(n, h, w)[:, ::-1]
    return dict(source=name, identity=identity, width=w, height=h, frames=n, pack=str(path),
                offset=a, size=b-a, raw_sha256=digest, raw_y_sha256=sha(yuv[:, :h*w].tobytes()),
                alpha_min=int(alpha.min()), alpha_max=int(alpha.max())), rgb, alpha


def channels(ref, packages, files, pins):
    meta, rgb, alpha = decode_picture(ref, packages, files)
    mask = picture_mask(rgb, alpha)
    return dict(**meta,
                varying_frames=int(np.count_nonzero(alpha.max((1, 2)) != alpha.min((1, 2)))),
                rgb_peak=int(rgb.max()), dark_opaque=int(mask.sum()),
                color_mp4_sha256=history.link(pins, Path(ref["durable_media_path"]))), alpha, mask


def edits(root, pins, plans, layers):
    all_rows, chapters, movies = [], {}, {}
    for group_id, g in enumerate(plans["groups"], 1):
        f = g["family"]
        if f not in fx.TARGETS:
            continue
        mix = pinned(pins, Path(g["evidence"]["path"]), g["evidence"]["sha256"])["mix"]
        media_none, = [m for m in g["media"] if m["edition"] == "none"]
        movies[f] = Path(media_none["path"])
        for m in g["media"]:
            history.link(pins, Path(m["path"]), m["sha256"])
        for i, t in enumerate(mix["chapters"], 1):
            k = t["event"]
            p, = [Path(z) for z in mix["sources"] if Path(z).parts[-2:] == ("events", k+".json")]
            d = pinned(pins, p, mix["sources"][str(p)])
            check(k not in chapters and d["event"] == k, "ambiguous chapter")
            chapters[k] = (t, d, i)
            for x in (d.get("composition_plan") or {}).get("clips", []):
                if x["role"] not in CLIPS:
                    continue
                name = x["dgm_name"]
                layer, = [l for l in layers[k] if l["source"] == name]
                clip, = [c for c in d["clips"] if c["dgm_name"] == name]
                digest = history.link(pins, Path(clip["path"]), clip["source_sha256"])
                start = round(x["start_ms"]*.03)
                check(x.get("blend_mode", "screen") == "screen" and layer["blend"] == "0"
                      and layer["status"] == "STRUCTURAL_KEY" and start == round(clip["event_start_ms"]*.03),
                      "unexpected layer clock or blend")
                end = t["end_frame_exclusive"]-t["start_frame"]
                if x["role"] == "screen_overlay":
                    end = min(end, round(clip["event_end_ms"]*.03),
                              start+round(.03*x["duration_ms"]) if "duration_ms" in x else end)
                check(0 <= start < end, "empty layer window")
                all_rows.append(dict(group=group_id, family=f, event=k, chapter=i, role=x["role"], source=name,
                                     identity=layer["identity"], color_sha256=digest, chapter_first=t["start_frame"],
                                     plan_start=start, plan_end=end, static_start=int(layer["first"]),
                                     static_end=int(layer["end"]), start_delta=start-int(layer["first"]),
                                     blend=x.get("blend_mode", "default_screen"), authored_enum=layer["blend"],
                                     admission="HOLD_ALPHA_AND_LIFETIME"))
    check(len(movies) == 7 and len(chapters) == 98 and len(all_rows) == 71, "edit population drift")
    return all_rows, chapters, movies


def classify(root, pins, h, d):
    k, f = h["event"], h["family"]
    if f in ("ac1102", "ac1103"):
        ref = d["timing_repair_provenance"]["timing_authority"]
        excluded = pinned(pins, Path(ref["path"]), ref["sha256"])["events"][k]["excluded_effect_scenes"]
        check(any(x["name"] == h["scene"] and "excluded from clean story" in x["reason"] for x in excluded),
              "not in the exclusion list")
        return "EXPLICIT_VISUAL_EXCLUSION"
    if k == "ac7210_004":
        source = root/"ac7210_exhaustive_native416_longform_inputs_v142r1_20260824"
        policy = pinned(pins, source/"AC7210_EXHAUSTIVE_NATIVE416_EDITORIAL_AUTHORITY.json",
                        "2AD08E59896B3878C16EEA73CD86FABA6676C12970EC83B655E6BC25F6DD76A4")
        check(h["scene"] == "ANTEN" and policy["separated_boundaries"]["native208_dark_overlay"] ==
              "separate_material_or_effect_not_clean_story", "wrong dark layer policy")
        return "EXPLICIT_VISUAL_EXCLUSION"
    if f == "ac1104":
        check(not h["overlay"], "unexpected overlay")
        return "NO_EXPLICIT_DECISION_IN_EDIT"
    check(f == "ac1101" and h["overlay"], "unexpected overlay scope")
    return "PICTURE_PLAN_LOST_ALPHA"


def scope(root, pins, chapters, sources, layers):
    holds = pinned(pins, root/sec.OUT/"HOLDS.csv", HOLDS)
    rows = []
    for h in holds:
        k, req = h["event"], h["request"]
        t, d, i = chapters[k]
        ref = sources[req]
        check(h["sha256"] == ref["sha256"] and h["bus"] == ref["bus"] == "SE"
              and i == int(h["chapter"]) and h["auto_add"] == "False", "effect binding mismatch")
        p = Path(ref["path"])
        history.link(pins, p, ref["sha256"])
        wave, _ = fx.source_wave(p, ref["samples"])
        start = int(h["sample"])
        check(start == (t["start_frame"]+int(h["frame"]))*fx.SPF, "effect clock mismatch")
        available = t["end_frame_exclusive"]*fx.SPF-start
        overflow = max(0, len(wave)-available)
        check(available > 0 and overflow == int(h["spill_samples"]), "effect tail mismatch")
        end = max(int(x["end"]) for x in layers[k] if x["scene"] == h["scene"])
        length = (end-int(h["frame"]))*fx.SPF
        check(length > 0, "unbound visual stop")
        rows.append(dict(group=h["group"], event=k, scene=h["scene"], request=req, sample=start,
                         visual_scope=classify(root, pins, h, d), beyond_picture=max(0, len(wave)-length),
                         beyond_picture_peak=float(abs(wave[length:]).max(initial=0)),
                         beyond_edit=overflow, beyond_edit_peak=float(abs(wave[available:]).max(initial=0)),
                         near_end_sample_margin=available-len(wave), observed_start=False,
                         observed_stop=False, auto_add=False))
    check(Counter(x["visual_scope"] for x in rows) == Counter(EXPLICIT_VISUAL_EXCLUSION=6,
          NO_EXPLICIT_DECISION_IN_EDIT=4, PICTURE_PLAN_LOST_ALPHA=2), "unexpected hold counts")
    return rows


def compare_dark_pixels(output, mask):
    check(output.shape == mask.shape and mask.dtype == bool, "misaligned control")
    y = output[mask]
    return dict(mask_samples=len(y), mask_min=int(y.min()) if len(y) else "",
                bright_samples=int((y >= 155).sum()), bright_frames=int(((output >= 155) & mask).any((1, 2)).sum()))


def verify_dark_fade(d, output, alpha, row, pins):
    check(row["identity"] == "patch:1803" and row["plan_end"]-row["plan_start"] == 30,
          "wrong fade")
    levels = alpha.max((1, 2))
    low = alpha.min((1, 2))
    # Frame ten has some pixels at 101, not a perfectly uniform 102.
    check(levels.tolist() == [i*153//15 for i in range(15)] + [153]*15
          and (levels-low).tolist() == [0]*10+[1]+[0]*19, "fade levels changed")
    bg, black = d["clips"]
    check(black["dgm_name"] == row["source"] and not any(media.decode(Path(black["path"]), fmt="rgb24")),
          "legacy overlay is not RGB black")
    path = Path(bg["path"])
    history.link(pins, path, bg["source_sha256"])
    base = np.frombuffer(media.decode(path), "u1").reshape(120, 232, 416)[53:83]
    delta = abs(output.astype(np.int16)-base)
    check(delta.max() < 20 and base[15:].mean() > 55, "background changed")
    return dict(event=row["event"], levels=levels.tolist(), lowest=low.tolist(), max_abs_difference=int(delta.max()),
                avg_abs_difference=float(delta.mean()), background_mean_last15=float(base[15:].mean()),
                output_mean_last15=float(output[15:].mean()), color_only_screen_noop=True)


def audit(root):
    pins = {}
    c = sec.census
    inputs = pinned(pins, root/c.COVER/"SUMMARY.json", c.BASE)["inputs"]
    history.link(pins, fx.PLAN, inputs["plan"]["sha256"])
    plan = fx.read_plan(fx.PLAN)
    catalog = pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                     "ALL_COMPILED_CRI_MEDIA_PROBES.csv", c.CATALOG)
    files = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", FILES)
    table, sources = sec.tables(root, pins, "LAYERS.csv", "SOURCES.json")
    layers = defaultdict(list)
    for x in table:
        layers[x["event"]].append(x)
    rows, chapters, movies = edits(root, pins, plan, layers)
    effects = scope(root, pins, chapters, sources, layers)
    packages = containers(pins)
    files = {x["identity"]: x for x in files}
    grouped = defaultdict(list)
    for x in rows:
        grouped[x["source"]].append(x)
    # Only three state-1 assignments are rechecked here; enum zero alone
    # is not enough to infer the final shader/blending equation.
    folder = root/"ac1101_movie_layer_reachability_authority_v129r1_20260824"
    states = pinned(pins, folder/"AC1101_MOVIELAYERS.csv",
                    "D9A6AAF908AFA1116180E8C1C0F4DD816FAEDBA8B3DF9802593976EBDCDA2D9C")
    sources, fade = [], {}
    current, movie = "", None
    for name, uses in sorted(grouped.items(), key=lambda kv: kv[1][0]["family"]):
        ref, = [x for x in catalog if x["official_name"] == name]
        item, alpha, dark = channels(ref, packages, files, pins)
        sources.append(item)
        for x in uses:
            f, k = x["family"], x["event"]
            check(item["identity"] == x["identity"] and item["color_mp4_sha256"] == x["color_sha256"],
                  "different layer source")
            x.update(mask_samples="", mask_min="", bright_samples="", bright_frames="")
            if f == "ac1101" and k in ("ac1101_003", "ac1101_005"):
                record, = [q for q in states if q["z2d_reference"] == name+".dgm"]
                check(record["effective_renderer_state"] == "1" and record["authored_blend_enum"] == "0",
                      "different state")
            if (item["width"], item["height"]) != (416, 232) and name != "ac8040_kyo_anten":
                x["check"] = "NOT_PIXEL_MATCHED_DIFFERENT_LAYER_SIZE"
                continue
            if current != f:
                movie = np.frombuffer(media.decode(movies[f]), "u1").reshape(-1, 232, 416)
                current = f
            a = x["chapter_first"]+x["plan_start"]
            count = min(item["frames"], x["plan_end"]-x["plan_start"])
            window = movie[a:a+count]
            if name == "ac8040_kyo_anten":
                fade = verify_dark_fade(chapters[k][1], window, alpha, x, pins)
                x["check"] = "BLACK_SCREEN_NOOP"
            else:
                x.update(compare_dark_pixels(window, dark[:count]))
                x["check"] = "DARK_MASK_CONTRAST" if x["bright_samples"] else "INCONCLUSIVE"
    check(len(sources) == 25 and len(fade) > 0, "missing second stream")
    blocked = {x["color_mp4_sha256"]: x["source"] for x in sources
               if x["identity"] in ("patch:1717", "patch:1718", "patch:1803")}
    check(blocked == renderer.LOST_ALPHA_COLOR_TRACKS, "render guard binding drift")
    guard = []
    for k, (_, doc, _) in chapters.items():
        try:
            renderer.reject_lost_alpha_overlays(doc)
        except RuntimeError as error:
            check("color-only overlay" in str(error), "unexpected renderer rejection")
            guard.append(k)
    check(sorted(guard) == ["ac1101_003", "ac1101_005"], "unexpected renderer rejection scope")
    tuduku = [x for x in rows if x["event"] == "ac1101_003"]
    check([x["mask_samples"] for x in tuduku] == [9438, 11028]
          and all(x["mask_min"] >= 155 for x in tuduku), "NEXT contrast changed")
    counts = {f: dict(uses=len(items), chapters=len({x["event"] for x in items}),
                      contrast_checks=sum(x["check"] == "DARK_MASK_CONTRAST" for x in items))
              for f in sorted(movies) if (items := [x for x in rows if x["family"] == f])}
    summary = dict(checked_groups=len(movies), checked_chapters=len(chapters), groups_with_screen=counts,
                   blocked_in_legacy_renderer=sorted(guard),
                   sources=len(sources), effects_by_scope=dict(Counter(x["visual_scope"] for x in effects)),
                   screen_calls=len(rows), contrast=dict(Counter(x["check"] for x in rows)), fade=fade,
                   different_starts=[x["event"] for x in rows if x["start_delta"]],
                   scope="All seven v316 remixes; raw mask vs NONE on the legacy plan's first cycle. "
                         "Not proof of native equation, layer priority, precise stops or final clock.",
                   human_approval=False, auto_replace=False, auto_add_audio=False)
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "SOURCES.csv": history.csv_bytes(sources), "OVERLAYS.csv": history.csv_bytes(rows),
            "EFFECTS.csv": history.csv_bytes(effects)}


if __name__ == "__main__":
    sec.run_cli(__doc__, OUT, audit)
