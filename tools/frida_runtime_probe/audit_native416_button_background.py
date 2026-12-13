"""Trace the button scenes, including empty Type-38 nodes, and test alpha in the real crop."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image

from . import audit_native416_button_states as states
from .audit_final_media_history import check, sha

old, geo, history = states.old, states.geo, states.history
OUT = "native416_button_background_v372_20261213"
V371 = "3F5EE22A5D65FA7417B31EC5BD6AABE3B9479E116E3B04A1D5389D9306200AD3"
TABLE = "25A9393DF3C94633EDBCC5916BAFD480D8D5C6FD435147687F3031DA28027670"
CHAIN = "45BFBBC1FBE7375A02D5E1C0ED70A297BCA6A0A412CAEEFF1CABAE17B0521474"
DRAW = "3923D24B7A85A529BEE3BBF7DAD790CB23AEC4FD67CE3932F001A7C7DF72A9FC"
TARGETS = {25: (40, 42, 21), 26: (113, 70, 64), 27: (112, 162, 205), 28: (42, 22, 12)}
CROP = (128, 0, 1152, 576)
FULL = (0, 0, 1280, 1024)
ALPHA = "raw_y_byte_to_rgba_offset_3_null_lut"


def evidence(root, pins):
    prior, edits, positions = geo.readback(root, pins, states.OUT, V371,
                                           ["INPUTS.json", "BUTTON_PROJECTION.csv", "BUTTON_ROUTES.csv"])
    refs, raw = geo.readback(root, pins, old.OUT, states.V370, ["INPUTS.json", "SOURCE_CLOCKS.csv"])
    ff = Path(shutil.which("ffmpeg")).resolve(strict=True)
    history.link(pins, ff, refs[str(ff)])
    channel, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(channel["game"] == geo.duo.abi.GAME and channel["planar_alpha"] == ALPHA
          and channel["conversion"]["horizontal_flip"] is False and
          all(channel["conversion"][k] == "apply_vflip_exactly_once_before_alphamerge"
              for k in ("color_stream", "alpha_stream")), "unexpected alpha conversion")
    static = root/"ida_static_scheduler_analysis_v1_20260808"
    chain = static/"playlist_chain_evidence_v3"
    cpp = chain/"PLAYLIST_CHAIN_DECOMPILATIONS.cpp"
    history.link(pins, cpp, DRAW)
    report = geo.pinned(pins, chain/"PLAYLIST_CHAIN_EVIDENCE.json", CHAIN)
    clear = geo.pinned(pins, static/"ac0917_clear_tail_v217_20260824"/
                       "IDA_GFDIRECTION_CLEAR_AND_IDLE_TAIL_EVIDENCE.json", old.CLEAR)
    check(report["binary"]["sha256"] == clear["binary"]["sha256"] == geo.duo.abi.GAME
          and clear["mechanism_decision"]["previous_frame_carry"] is False
          and clear["mechanism_decision"]["implicit_last_movie_frame_hold"] is False, "clear evidence")
    history.link(pins, Path(report["binary"]["path"]), geo.duo.abi.GAME)
    functions = geo.keyed(report["functions"], "label")
    check(functions["CGFDirectionPlayer_SetScene"]["ea"] == "0x42c428c"
          and functions["CGFDirectionPlaylist_AdvanceTime"]["ea"] == "0x42c907c", "playlist evidence")
    table = geo.pinned(pins, root/"native_dirinfo_event_tables_v255_20260824"/"dirinfo_event_routes.csv", TABLE)
    return prior, edits, positions, table, geo.keyed(raw, "sha256")


def context(n, root, pins, prior):
    path, = [Path(k) for k in prior if k.endswith("PRODUCTION_MANIFEST.json")
             and f"_{old.GROUPS[n]}_exhaustive_" in Path(k).parents[1].name]
    check(path.resolve(strict=True).is_relative_to(root), "detached plan")
    plan = geo.pinned(pins, path, prior[str(path)])
    visual = old.ass.ref(pins, plan["inputs"]["visual_authority"])
    route = old.ass.ref(pins, plan["inputs"]["route_authority"])
    presentation = old.ass.ref(pins, visual["inputs"][0])
    links = presentation["inputs"]
    captures = geo.pinned(pins, Path(links["runtime_scene_motion"]), links["runtime_scene_motion_sha256"])
    project = geo.pinned(pins, Path(links["gdp_authority"]), geo.duo.GDP)
    check(visual["family"] == plan["family"] == route["family"] == old.GROUPS[n]
          and links["gdp_authority_sha256"] == geo.duo.GDP, "cross-family reference")
    selected = states.resolved(visual, n, pins)
    return route["routes"], presentation["events"], captures["events"], project["project"]["layers"], selected


def layer_map(layers):
    result = {tuple(x["hash_words"]): x["index"] for x in layers}
    check(len(layers) == len(result) == 105 and set(result.values()) == set(range(105)), "ambiguous GDP")
    return result


def roots(event, snapshot, mapping):
    check(snapshot["arch"] == "arm64" and snapshot["layer_count"] == len(snapshot["layers"]) == len(mapping)
          and snapshot["scene_count"] == len(snapshot["scenes"]) == len(event["scenes"]), "snapshot extent")
    for j, layer in enumerate(snapshot["layers"]):
        check(j == layer["index"] == mapping[(layer["hash_low"], layer["hash_high"])], "runtime layer changed")
    rows = []
    for record, actual in zip(event["scenes"], snapshot["scenes"], strict=True):
        cut, = record["cuts"]
        scene, = actual["cuts"]
        check(actual["index"] == record["parallel_scene_order"] and actual["name"] == record["name"]
              and scene["cut_name"] == cut["cut_name"] and actual["cut_count"] == 1
              and cut["instance_offset_frames"] == scene["instance_offset_frames"] ==
              cut["cut_start_frame"] == scene["cut_start_frame"] == record["event_global_start_frame"] == 0
              and cut["cut_end_frame_inclusive"] == scene["cut_end_frame"] == record["type2_presentation_frame_count"]-1
              and scene["node_count"] == len(scene["nodes"]), "cut binding")
        for node in scene["nodes"]:
            idx = mapping[node["hash_low"], node["hash_high"]]
            check(node["type"] == 38 and node["child_count"] == len(node["children"]), "unexpected root")
            hosts = []
            for child in node["children"]:
                check(child["child_count"] == len(child["children"]), "missing nested layer")
                hosts.extend(g["name"] for g in child["children"])
            rows.append(dict(event=event["event_id"], scene=actual["name"], cut=scene["cut_name"],
                             layer=idx, end_exclusive=scene["cut_end_frame"]+1, children=hosts))
    return rows


def match_routes(n, table, routes, snapshots):
    kind, count, events = TARGETS[n]
    groups = defaultdict(list)
    for x in table:
        if int(x["kind"]) == kind:
            check(x["route_status"] == "ok" and x["base_name"] == old.GROUPS[n] and
                  int(x["code_hex"], 16) == int(snapshots[x["scene_name"]]["event_code"], 16),
                  "runtime event code mismatch")
            groups[int(x["row_index"])].append((int(x["selector_raw"]), x["scene_name"]))
    by_id = geo.keyed(routes, "route_index")
    check(len(groups) == len(routes) == count and set(groups) == set(by_id) and
          len(snapshots) == events and {e for row in groups.values() for _, e in row} == set(snapshots),
          "route coverage drift")
    for j, row in groups.items():
        q = by_id[j]
        check(q["dirinfo_kind"] == kind and row == list(zip(q["selector_raw_sequence"], q["event_sequence"],
                                                         strict=True)), "selector or event order mismatch")
    return groups


def unpack(src, clocks, pins, *, alpha_only=False, frame_ids=None):
    """Use packet ordinals, raw planar Y alpha, and cross-check every decoded plane against v370."""
    path = Path(src["path"])
    digest = history.link(pins, path, src["sha256"])
    bind = clocks[digest]
    frames, h, w = (src[k] for k in ("frame_count", "height", "width"))
    check((frames, h, w) == tuple(int(bind[k]) for k in ("frames", "height", "width"))
          and src["frame_rate"] == "30/1" and src["color_stream_index"] == 0 and
          src["alpha_stream_index"] == 1 and w % 2 == h % 2 == 0, "source metadata")
    raw = path.read_bytes()
    check(sha(raw) == digest, "USM replaced")
    packets, _ = old.elementary(raw, frames)
    rgb = None
    for j, key in enumerate(("color_frames", "alpha_frames")):
        if not j and alpha_only:
            continue
        cmd = [*old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0", "-fps_mode", "passthrough",
               "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
        data = subprocess.check_output(cmd, input=packets[old.CHANNELS[j]], timeout=90)
        yuv = np.frombuffer(data, np.uint8).reshape(frames, w*h*3//2)
        hashes = [sha256(f).hexdigest() for f in yuv]
        check(sha("".join(hashes).encode()) == bind[key], "frame decode mismatch")
        if frame_ids is not None:
            frame_ids[key] = hashes
        if not j:
            rgb_bytes = subprocess.check_output([
                *old.FF, "-xerror", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}",
                "-r", "30", "-i", "pipe:0", "-vf", "vflip", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                input=data, timeout=90)
            rgb = np.frombuffer(rgb_bytes, np.uint8).reshape(frames, h, w, 3)
    return rgb, yuv[:, :h*w].reshape(frames, h, w)[:, ::-1].copy()


def project(plane, rect):
    """Map pixel centres through the precise virtual edges. Outside a layer the contribution is zero."""
    check(plane.dtype == np.uint8 and (plane.ndim == 2 or (plane.ndim == 3 and plane.shape[2] == 3)),
          "wrong image plane")
    x, y, right, bottom = rect
    check(0 <= x < right <= FULL[2] and 0 <= y < bottom <= FULL[3], "outside render target")
    w, h = right-x, bottom-y
    image = Image.fromarray(plane)
    if rect == CROP and image.size == (416, 232):
        return plane
    # Evaluate the full movie rectangle at source resolution, then the physical crop;
    # do not round the crop to integer MPEG coordinates.
    dx, dy = image.width/w*CROP_WIDTH, image.height/h*CROP_HEIGHT
    ox, oy = (CROP[0]-x)*image.width/w, (CROP[1]-y)*image.height/h
    return np.asarray(image.transform((416, 232), Image.Transform.AFFINE, (dx/416, 0, ox, 0, dy/232, oy),
                                      resample=Image.Resampling.BILINEAR))


CROP_WIDTH, CROP_HEIGHT = CROP[2]-CROP[0], CROP[3]-CROP[1]


def masks(alpha, rect):
    check(alpha.ndim == 3 and len(alpha) and alpha.dtype == np.uint8, "invalid coverage input")
    actual = np.stack([project(a, rect) for a in alpha])
    check(actual.shape == (len(alpha), 232, 416), "invalid mask size")
    partial = (actual <= 127).sum((1, 2))
    inset = actual[:, 46:229, 3:413]
    check(inset.max((1, 2)).min() > 127 and (inset <= 127).any((1, 2)).all(), "visibility drift")
    if rect[1] == 107:
        check(not actual[:, :43].any(), "leak above lower button")
    # Separately certify low raw alpha samples within the intersection, independent of interpolation.
    clip, _, _ = states.intersect(rect, CROP, (alpha.shape[2], alpha.shape[1]))
    x, y, r, b = rect
    x0, y0, x1, y1 = clip
    h, w = alpha.shape[1:]
    region = alpha[:, (y0-y)*h//(b-y)+2:(y1-y)*h//(b-y)-2, (x0-x)*w//(r-x)+2:(x1-x)*w//(r-x)-2]
    low = (region <= 127).sum((1, 2))
    check(low.min() > 0, "opaque interior")
    return dict(planes=len(alpha), native_sha=sha(alpha), projected_sha=sha(actual),
                min_low_inside_raw=int(low.min()), min_low_projected=int(partial.min()),
                min_low_inside_projected=int((inset <= 127).sum((1, 2)).min()))


def classify(routes, scene_rows, selected, positions, n):
    expected = {(route, j, event) for route, sequence in routes.items()
                for j, (_, event) in enumerate(sequence) if event in selected}
    rows = []
    for q in positions:
        j, k, event = int(q["route"]), int(q["position"]), q["original"]
        check((j, k, event) in expected, "unaccounted route")
        expected.remove((j, k, event))
        seq = routes[j]
        prev = seq[k-1][1] if k else ""
        after = seq[k+1][1] if k+1 < len(seq) else ""
        def touched(e):
            return sorted({x["layer"] for x in scene_rows[e]}) if e else []
        base = [x for x in scene_rows[event] if x["layer"] == 5]
        button, = [x for x in scene_rows[event] if x["layer"] == 47]
        check({z["parent_z2d"]+".z2d" for z in selected[event]} == set(button["children"])
              and len(button["children"]) == 1 and button["end_exclusive"] ==
              max(z["event_end_frame_inclusive"] for z in selected[event])+1, "wrong button host")
        if prev:
            check(not base and 5 in touched(prev), "unexpected background ownership")
            gate = "PRIOR_LAYER_NOT_RESET_BY_BUTTON_CHECK_LIFETIME"
        else:
            check(len(base) == 1 and not base[0]["children"], "not an empty-layer entrance")
            gate = "ENTRY_REPLACES_LAYER_5_WITH_EMPTY_NODE"
        check(after and {5, 47} <= set(touched(after)), "unresolved next scene")
        rows.append(dict(group=n, family=old.GROUPS[n], route=j, position=k, selector=seq[k][0],
                         previous=prev, button=event, host=button["children"][0], next=after,
                         prior_roots=touched(prev), button_roots=touched(event), next_roots=touched(after),
                         button_cut_frames=button["end_exclusive"], unit=q["unit"], disposition=gate,
                         measured_switch_time=False, playback_verified=False))
    check(not expected, "missing route position")
    return rows


def audit(root):
    pins = {}
    prior, edits, positions, table, clocks = evidence(root, pins)
    metrics, snapshots, checks, counts = {}, [], [], []
    cache = {}
    for n in TARGETS:
        routes, records, runtime, gdp, selected = context(n, root, pins, prior)
        by_id = match_routes(n, table, routes, runtime)
        mapping = layer_map(gdp)
        scene_rows = {q["event_id"]: roots(q, runtime[q["event_id"]], mapping) for q in records}
        check(set(scene_rows) == set(runtime) and len(scene_rows) == len(records), "missing event")
        flattened = [x for v in scene_rows.values() for x in v]
        snapshots.extend(dict(group=n, **x) for x in flattened)
        subset = [x for x in positions if int(x["group"]) == n]
        results = classify(by_id, scene_rows, selected, subset, n)
        checks.extend(results)
        by_unit = {x["unit"]: x["original"] for x in subset}
        for x in (a for a in edits if int(a["group"]) == n):
            layer, = [row for row in selected[by_unit[x["unit"]]] if row["source_name"] == x["source"]]
            src = layer["source"]
            key = (src["sha256"], tuple(layer["virtual_layer_rect_ltrb"]))
            check(x["sha256"] == key[0] and src["width"] == 512, "button binding")
            history.link(pins, Path(src["path"]), key[0])
            if key not in metrics:
                if key[0] not in cache:
                    cache[key[0]] = unpack(src, clocks, pins, alpha_only=True)[1]
                metrics[key] = dict(source=x["source"], sha256=key[0], rect=key[1],
                                    **masks(cache[key[0]], key[1]), layer_uses=0)
            metrics[key]["layer_uses"] += 1
        counts.append(dict(group=n, family=old.GROUPS[n], routes=len(routes), events=len(runtime),
                           cells=sum(map(len, by_id.values())), type38_roots=len(flattened),
                           button_positions=len(results), entries=sum(not x["previous"] for x in results),
                           prior_layer_open=sum(bool(x["previous"]) for x in results)))
    totals = {k: sum(f[k] for f in counts) for k in counts[0] if k not in ("group", "family")}
    check((totals["events"], totals["routes"], totals["cells"], totals["type38_roots"]) == (302, 296, 1232, 652)
          and (len(checks), totals["entries"], totals["prior_layer_open"]) == (126, 32, 94)
          and len(cache) == 6 and len(metrics) == 8 and sum(m["layer_uses"] for m in metrics.values()) == 60,
          "changed coverage")
    summary = dict(status="HOLD_DEPENDENT_COMPOSITES", **totals, source_frames=sum(map(len, cache.values())),
                   projected_frames=sum(m["planes"] for m in metrics.values()), distinct_sources=len(cache),
                   model="linear sampler on exact viewport edges; no GPU bit-exact claim",
                   minimum_raw_low_alpha=min(m["min_low_inside_raw"] for m in metrics.values()),
                   minimum_projected_low_alpha=min(m["min_low_inside_projected"] for m in metrics.values()),
                   setscene="only Type38 hash matches reset a playlist; empty nodes also participate",
                   limitation="scene registration is not playback. Active, paused, exited and retriggered remain distinct",
                   approved=False, publishable=False, review_changes=0, media_changes=0)
    return old.speech.previous.policy.outputs(summary, pins, FAMILIES=counts, BUTTONS=checks,
                                              TYPE38=snapshots, MASKS=list(metrics.values()))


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
