"""Trace group 19 back to all six source slices, including the short night-sky entrance."""

import argparse
import json
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_zero_loop as zero
from .audit_final_media_history import check, sha

cz = zero.seed
geo, history, sb, br, dual = cz.geo, cz.history, cz.sb, cz.br, cz.lookup.dual
OUT = "ac7002_source_coverage_v397_20261213"
V396 = "144134638EB5D0F93856B9AF64736E5711B5D3FBF19219E934E7D531096558DA"
SNAPSHOT = "EEC318FCCF4B58B9EB3020A7F38482B236C11041703A2A27A55D312B03800880"
W, H = 416, 232
Y = W*H


def review(root, pins):
    base, = geo.readback(root, pins, "native416_review_coverage_v342_20261213", cz.V342, ["SUMMARY.json"])
    ref = base["inputs"]["index"]
    index = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    q, = [x for x in index if x["family"] == "ac7002"]
    v = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    ref = v["source_evidence"]
    record = Path(ref["path"])
    orig = geo.pinned(pins, record, ref["sha256"])
    plan = geo.pinned(pins, Path(__file__).resolve().parent/"series_proposals"/Path(orig["plan_path"]).name,
                      orig["plan_file_sha256"])
    saved = geo.pinned(pins, record.with_name("PLAN_SNAPSHOT.json"), SNAPSHOT)
    saved.pop("canonical_plan_sha256")
    check(plan == saved and plan["family"] == "ac7002" and plan["expected_total_video_frames"] == 2619,
          "changed source plan")
    edition, = plan["editions"]
    media, = v["media"]
    old, = orig["outputs"]
    path = Path(q["review_file"])
    prior = record.parents[1]/old["relative_path"]
    check(q["edition"] == media["edition"] == old["edition"] == "none" and not v["publication_approved"] and
          q["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and v["strict_no_bgm"] and
          q["source_file"] == media["path"] and path.samefile(media["path"]) and
          media["sha256"] == q["sha256"], "review state or hardlink changed")
    history.link(pins, prior, old["sha256"])
    report = dual.probe(path, 2619)
    pins[str(path)] = report["sha256"]
    pcm = br.clock.audio(path)
    meta = v["checks"]["none"]
    check(report["sha256"] == q["sha256"] and report["aac"] == meta["aac_sha256"] and
          len(pcm) >= 2619*1600 and not pcm.any() and
          dual.cap.stream_sha(prior, "v:0") == meta["old_picture_sha256"] ==
          meta["picture_sha256"] == dual.cap.stream_sha(path, "v:0"), "unexpected stream")
    return path, edition["sources"], meta["picture_sha256"]


def expand(host, layers, zero_ref):
    n, cut, loop = (int(host[k]) for k in ("frames", "cut_frames", "loop"))
    fields, flags = (json.loads(host[k]) for k in ("fields", "flags"))
    check(host["status"] == "STRUCTURAL_KEY" and host["role"] == "primary" and
          host["calls"] == host["start"] == host["cut_offset"] == "0" and
          int(host["layers"]) == len(layers) and flags[2] == 1, "unbound clock")
    first = []
    for item in layers:
        a, b = int(item["first"]), int(item["end"])
        check(item["host"] == host["host"] and item["event"] == host["event"] and
              a == len(first) and a < b and b-a == int(item["source_frames"]) == int(item["layout_frames"]) and
              (item["width"], item["height"], item["opacity"], item["blend"]) == ("416", "232", "1.0", "0"),
              "different layer")
        first.extend((item["identity"], t) for t in range(b-a))
    check(len(first) == n and len(set(first)) == n, "layer coverage")
    if flags[1] == 3 and loop == 0:
        # v396 separately checked the actual header, native key and initial player assumptions.
        header = dict(scene_frame_count=n, scene_start_frame=0, scene_loop_frame=0,
                      scene_end_frame_inclusive=n-1, frame_rate=30)
        prefix, suffix = zero.samples(fields, flags, header, cut, transferred=False, same_player_size=True)
        clock = prefix + suffix
        check(zero_ref["event"] == host["event"] and zero_ref["host_sha256"] == host["sha256"] and
              cz.inv.bc.fingerprint(clock) == zero_ref["clock"], "different zero-loop replay")
    else:
        clock = br.movie_clock(fields, flags, n, loop, cut)
    check(clock[:n] == list(range(n)) and len(clock) == cut and all(0 <= i < n for i in clock), "incomplete pass")
    return [first[i] for i in clock], "HOLD" if flags[1] == 1 else "REPLAY"


def coverage(root, pins, parts):
    tables = geo.readback(root, pins, cz.sc.OUT, cz.V320, ["HOSTS.csv", "CUTS.csv", "LAYERS.csv"])
    hosts, cuts, layers = [[x for x in rows if x["family"] == "ac7002"] for rows in tables]
    prior, = geo.readback(root, pins, zero.OUT, V396, ["HOSTS.csv"])
    replay, = [x for x in prior if x["family"] == "ac7002"]
    check(len(hosts) == len(cuts) == len(parts) == 5 and len(layers) == 6 and
          len({p["event"] for p in parts}) == 5, "changed chapter inventory")
    timeline, order, base = [], [], 0
    for j, p in enumerate(parts):
        e, n = p["event"], p["video_frames"]
        host, = [x for x in hosts if x["event"] == e]
        cut, = [x for x in cuts if x["event"] == e]
        here = sorted((x for x in layers if x["event"] == e), key=lambda x: int(x["first"]))
        check(all(cut[k] == host[k] for k in ("address", "cut_frames", "role")) and j == p["order"] and
              int(host["frames"]) == n and [x["identity"] for x in here] == p["source_identities"],
              "editorial order differs from layer map")
        clock, tail = expand(host, here, replay)
        offsets = {key: base+i for i, key in enumerate(clock[:n])}
        for i, (k, pos) in enumerate(clock):
            timeline.append(dict(event=e, tick=i, identity=k, source_frame=pos, review_frame=offsets[k, pos],
                                 kind="FIRST" if i < n else tail, cut_sha256=cut["sha256"], observed=False))
        order.extend(here)
        base += n
    check([x["review_frame"] for x in timeline if x["kind"] == "FIRST"] == list(range(2619)) and
          len(timeline) == 4200 and sum(x["kind"] == "HOLD" for x in timeline) == 127, "cut accounting")
    return order, timeline


def decode(path, n):
    return np.frombuffer(geo.ao.media.decode(path, fmt="yuv420p"), np.uint8).reshape(n, Y*3//2)


def flip(planes, width, height):
    size = width*height
    layout = [(0, size, height, width), (size, size+size//4, height//2, width//2),
              (size+size//4, size*3//2, height//2, width//2)]
    return np.concatenate([planes[:, a:b].reshape(-1, h, w)[:, ::-1].reshape(len(planes), -1)
                           for a, b, h, w in layout], axis=1)


def source(raw, n):
    streams, _ = cz.old.elementary(raw, n)
    def plane(name):
        buf = subprocess.check_output([*cz.old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0", "-fps_mode",
                                       "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
                                      input=streams[name], timeout=45)
        return np.frombuffer(buf, np.uint8).reshape(n, Y*3//2)
    color, alpha = plane(b"@SFV"), plane(b"@ALP")[:, :Y]
    check(alpha.min() == 255, "requires compositing")
    keys = [sha((sha(x)+sha(y)).encode("ascii")) for x, y in zip(color, alpha, strict=True)]
    return flip(color, W, H), keys


def compare(a, b):
    """Use within-slice neighbors only. Decoder similarity never authorizes a deletion."""
    check(a.shape == b.shape and a.ndim == 2 and len(a) >= 2, "comparison shape")
    def mae(x, y):
        return np.abs(x.astype("i2")-y).mean(axis=1)
    def blocks(x):
        return x[:, :Y].reshape(-1, H//4, 4, W//4, 4).sum((2, 4), dtype="i2").reshape(len(x), -1)
    result = {}
    for name, u, v, scale in (("yuv", a, b, 1), ("luma4", blocks(a), blocks(b), 16)):
        errors = mae(u, v)/scale
        gap = mae(u[1:], u[:-1])/scale
        for i, change in enumerate(gap):
            result.setdefault(i+1, {})[name+"_step"] = round(float(change), 8)
        for label, aa, bb in (("left", slice(1, None), slice(None, -1)),
                              ("right", slice(None, -1), slice(1, None))):
            margins = (mae(u[aa], v[bb])/scale - errors[bb])
            for i, margin in enumerate(margins):
                result[i+1][name+"_"+label+"_margin"] = round(float(margin), 8)
    return result


def summarize(rows, key):
    visible = [x for x in rows if x[key+"_step"] >= 1.5]
    return len(visible), sum(x[key+"_"+side+"_margin"] <= 0 for x in visible for side in ("left", "right"))

def audit(root):
    pins = {}
    path, parts, picture = review(root, pins)
    layers, timeline = coverage(root, pins, parts)
    plan = geo.pinned(pins, sb.PLAN, sb.PLAN_SHA)
    archive = Path(plan["cri"]).parent.parent/"Unpacked_patch"/"cri2.bin"
    idx = archive.with_name("cri2_add.bin")
    history.link(pins, idx, sb.PATCH_INDEX)
    offsets = sb.media.cri.read_offsets(archive, idx)
    bindings = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", cz.sc.BINDINGS)
    catalog = geo.pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                         "ALL_COMPILED_CRI_MEDIA_PROBES.csv", cz.sc.CATALOG)
    bind = geo.keyed([x for x in bindings if x["owner"] == "ac7002"], "identity")
    official = geo.keyed([x for x in catalog if x["group"] == "ac7002"], "official_name")
    check(len(official) == len(bind) == len({x["identity"] for x in layers}) == 6, "family denominator changed")
    frames = decode(path, 2619)
    start = 0
    for p in parts:
        n = p["video_frames"]
        chapter = Path(p["path"])
        history.link(pins, chapter, p["sha256"])
        check(np.array_equal(frames[start:start+n], decode(chapter, n)), "decoded chapter differs")
        start += n
    first, sources, repeated, steps = {}, [], [], []
    start = 0
    with archive.open("rb") as fh:
        for layer in layers:
            k = layer["identity"]
            q = bind[k]
            src = official[q["name"]]
            n = int(q["frames"])
            j = int(src["package_index"])
            lo, hi = sb.media.cri.slice_bounds(offsets, j)
            check(src["package"] == "patch" and k == f"patch:{j}" and
                  q["name"] == layer["source"] and q["frames"] == src["frame_count"] == layer["source_frames"]
                  and (src["width"], src["height"], src["frame_rate"]) == ("416", "232", "30/1")
                  and (int(q["offset"]), int(q["size"])) == (lo, hi-lo), "changed source")
            fh.seek(lo)
            raw = fh.read(hi-lo)
            check(len(raw) == hi-lo and all(q[a] == b for a, b in sb.fingerprint(raw).items()), "slice drift")
            a, keys = source(raw, n)
            for t, key in enumerate(keys):
                if key in first:
                    identity, prior = first[key]
                    check(identity == k, "new cross-source overlap")
                    repeated.append(dict(identity=k, local=t, first=prior, review_frame=start+t, pair=key))
                else:
                    first[key] = k, t
            converted = Path(q["path"])
            history.link(pins, converted, q["mp4_sha256"])
            b, c = decode(converted, n), frames[start:start+n]
            delta = compare(a, c)
            from_mp4 = compare(b, c)
            for i, row in delta.items():
                steps.append(dict(identity=k, event=layer["event"], local=i, review_frame=start+i,
                                  raw_equal=keys[i] == keys[i-1], mp4_equal=np.array_equal(b[i], b[i-1]),
                                  current_equal=np.array_equal(c[i], c[i-1]), **row,
                                  **{"mp4_"+key: val for key, val in from_mp4[i].items()}))
            sources.append(dict(identity=k, event=layer["event"], name=q["name"], file=str(archive),
                                offset=lo, bytes=hi-lo, sha256=q["raw_sha256"], pairs=cz.inv.bc.fingerprint(keys),
                                frames=n, distinct=len(set(keys)), start=start, end=start+n,
                                decoded_review_sha256=sha(c), converted=str(converted)))
            start += n
    lost = [x for x in steps if x["mp4_equal"] and not x["raw_equal"]]
    yuv, flags = summarize(steps, "yuv")
    luma, uncertain = summarize(steps, "luma4")
    converted, mismatches = summarize(steps, "mp4_yuv")
    check(len(first) == 2559 and len(repeated) == 60 and start == 2619 and len(steps) == 2613 and
          (luma, uncertain, converted, mismatches) == (1698, 0, 1687, 0), "changed comparison")
    check(len(lost) == 52 and max(x["luma4_step"] for x in lost) < 0.12, "inspect conversion")
    summary = dict(family="ac7002", review_group=19, chapters=len(parts), sources=len(sources), frames=start,
                   review_seconds=start/30, review_sha256=pins[str(path)], video_stream_sha256=picture,
                   distinct_opaque_pairs=len(first), repeated_within_source=len(repeated),
                   conditional_ticks=len(timeline), projected_hold=127, projected_replay=1454,
                   raw_yuv_neighbor_edges=yuv, ambiguous_yuv_directions=flags,
                   raw_luma4_edges=luma, ambiguous_luma4_directions=uncertain,
                   converted_yuv_edges=converted, ambiguous_converted_directions=mismatches,
                   collapsed_adjacent_pairs=len(lost), max_collapsed_luma4=max(x["luma4_step"] for x in lost),
                   exact_decoded_chapters=5, decoded_audio_silent=True, low_change_proven=False,
                   observed=False, media_changes=0, review_changes=0, approved=False)
    return br.speech.previous.policy.outputs(summary, pins, SOURCES=sources, TICKS=timeline,
                                              WITHIN_SOURCE=repeated, NEIGHBORS=steps)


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
