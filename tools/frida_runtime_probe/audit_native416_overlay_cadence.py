"""Compare archived clean renders with exact-CFR filter graphs, entirely in memory.

Never publish the comparison. Only a change in the overlay clock is tested;
the choice of layer, original alpha, parent duration and loop policy are separate.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_archive_index as index
from . import build_ac4001_standby_material as media
from . import composition_contract as contract
from . import render_event_manifest as render
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_overlay_cadence_v346_20261213"
OVERLAYS = "57FF031EA57981E68C3751C5DFA6E4EEBC5DDCC3F6F148EAD2BBFF9338565B21"
INDEX = "7356BF0FA2D04821D3E869699F17921C0B7F80CBD8D64BE8C219C1CB03317B31"
OLD = {
    "ac7205": "no_bgm_editions_v150_ac7205_exhaustive_native416_authoritative_20260824",
    "ac1103": "no_bgm_editions_v121r1_ac1103_exhaustive_authoritative_20260823",
    "ac1102": "no_bgm_editions_v120_ac1102_exhaustive_authoritative_20260823",
    "ac1104": "no_bgm_editions_v126_ac1104_exhaustive_authoritative_20260824",
}
BLOCK = 416 * 232 * 3 // 2


def legacy_graph(projection, info):
    """Reproduce only the previous 30 fps screen plans, never use for new output."""
    plan = projection["composition_plan"]["clips"]
    req, n = projection["render_duration_ms"], projection["render_frame_count"]
    bg = sorted([x for x in plan if "background" in x["role"]], key=lambda y: y["start_ms"])
    fg = sorted([x for x in plan if "overlay" in x["role"]],
                key=lambda y: (y["role"].startswith("loop"), y["start_ms"]))
    check(bg and bg[0]["start_ms"] == 0 and len(bg)+len(fg) == len(plan) and
          all(x.get("blend_mode", "screen") == "screen" and "duration_ms" not in x for x in fg),
          "unknown historical filter plan")
    args, filters, labels = [], [], []
    def add(row):
        path, probe = info[row["dgm_name"]]
        if row["role"].startswith("loop"):
            args.extend(["-stream_loop", "-1"])
        args.extend(["-i", str(path)])
        return round(float(probe["format"]["duration"])*1000)
    for i, row in enumerate(bg):
        src = add(row)
        ms = (bg[i+1]["start_ms"] if i+1 < len(bg) else req) - row["start_ms"]
        pad = ""
        if ms > src+34 and row["role"] == "background":
            pad = f"tpad=stop_mode=clone:stop_duration={(ms-src)/1000:.6f},"
        filters.append(f"[{i}:v:0]{pad}trim=duration={ms/1000:.6f},setpts=PTS-STARTPTS[bg{i}]")
        labels.append(f"[bg{i}]")
    filters.append("".join(labels)+f"concat=n={len(bg)}:v=1:a=0[base0]")
    for j, row in enumerate(fg):
        src = add(row)
        start = row["start_ms"]/1000
        loop = row["role"].startswith("loop")
        sec = req/1000-start if loop else src/1000
        enabled = f"gte(t,{start:.6f})" if loop else f"between(t,{start:.6f},{start+sec:.6f})"
        scale = "scale=416:232:flags=lanczos," if row.get("scale_to_native") else ""
        filters.extend([f"[base{j}]format=gbrp[under{j}]",
                        f"[{len(bg)+j}:v:0]trim=duration={sec:.6f},{scale}format=gbrp,"
                        f"setpts=PTS-STARTPTS+{start:.6f}/TB[over{j}]",
                        f"[under{j}][over{j}]blend=all_mode=screen:enable='{enabled}'[base{j+1}]"])
    filters.append(f"[base{len(fg)}]fps=30/1,tpad=stop_mode=clone:stop=2,trim=end_frame={n},"
                   "setpts=PTS-STARTPTS,format=yuv420p[v]")
    return args, filters


def pipeline(args, filters, *opts):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", *args, "-filter_complex",
           ";".join(filters), "-map", "[v]", *opts, "-"]
    return subprocess.check_output(cmd, timeout=120)


def frames(raw, total):
    check(len(raw) == BLOCK * total, "wrong YUV420P length")
    return np.frombuffer(raw, np.uint8).reshape(total, BLOCK)


def replay(old_graph, total):
    encoded = pipeline(*old_graph, "-c:v", "libx264", "-preset", "slow", "-crf", "14",
                       "-pix_fmt", "yuv420p", "-frames:v", str(total), "-f", "h264")
    return frames(media.decode(encoded, fmt="yuv420p"), total)


def raw_graph(graph, n):
    return frames(pipeline(*graph, "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo"), n)


def compare(event, first, old, new):
    check(old.shape == new.shape and old.ndim == 2, "cannot compare different timelines")
    return [dict(event=event, frame=int(i), global_frame=first+int(i), old_sha256=sha(old[i]),
                 revised_sha256=sha(new[i])) for i in np.flatnonzero(np.any(old != new, axis=1))]


def layer_counter():
    """Use synthetic frame numbers, including the tick after the effect ends."""
    def source(n, value):
        return (f"nullsrc=size=16x16:rate=30,trim=end_frame={n},format=gbrp,"
                f"geq=r='{value}':g='0':b='0',settb=1/15360,setpts=N*512")
    bg = [source(n, "0") + f"[bg{i}]" for i, n in enumerate((61, 60, 140))]
    def marker(fixed):
        base = "[bg0][bg1][bg2]concat=n=3:v=1:a=0"
        fg = source(200, "N+1")
        if fixed:
            graph = [*bg, base+","+render.layer_clock("30/1")+"[base]", fg+"[fg]"]
            graph += render.overlay_filters(source="fg", base="base", output="v", row={},
                                            first=60, end=260, rate="30/1", width=16, height=16)
        else:
            graph = [*bg, base+"[base]", fg+",setpts=PTS-STARTPTS+2/TB[fg]",
                     "[base][fg]blend=all_mode=screen:enable='between(t,2,8.666667)',fps=30[v]"]
        return list(pipeline([], graph, "-fps_mode", "passthrough", "-pix_fmt", "gbrp",
                             "-f", "rawvideo")[512::768])
    old, new = marker(False), marker(True)
    check(new == [0]*60 + list(range(1, 201)) + [0] and len(old) == len(new), "layer clock changed")
    return dict(previous=old, corrected=new, distinct_old=len(set(old[60:260])),
                distinct_new=len(set(new[60:260])), wrong_in_span=sum(a != b for a, b in zip(old[60:260], new[60:260])),
                previous_frame_260=old[260], corrected_frame_260=new[260])


def evidence(path, pins, cache):
    # Never reinterpret an old hash as a post-fix rendering assertion.
    report = pinned(pins, path, None)
    ref = report["source_manifest"]
    source = pinned(pins, Path(ref["path"]), ref["sha256"])
    current = contract.composition_contract_projection(source)
    check(current.pop("layer_clock") == "native_cfr_integer_pts_half_open_v1", "missing revised clock")
    legacy = sha(json.dumps(current, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    check(current == report["source_composition_contract"] and legacy == report["source_composition_contract_sha256"]
          and legacy != contract.composition_contract_sha256(source), "unexpected historical projection")
    check(current["native_frame_rate"] == "30/1" and current["native_dimensions"] == dict(width=416, height=232),
          "wrong canvas")
    info = {}
    for c in current["clips"]:
        p = Path(c["path"])
        history.link(pins, p, c["source_sha256"])
        if p not in cache:
            cache[p] = render.probe(p, "ffprobe")
        info[c["dgm_name"]] = (p, cache[p])
    history.link(pins, Path(report["output"]), report["output_sha256"])
    return current, info, report


def audit(root):
    pins, cache, results, changed = {}, {}, [], []
    layers = pinned(pins, root/"native416_overlay_channels_v327_20261213"/"OVERLAYS.csv", OVERLAYS)
    grouped = defaultdict(list)
    for row in layers:
        if row["family"] in OLD:
            grouped[row["event"]].append(row)
    check(len(grouped) == 32 and sum(map(len, grouped.values())) == 54, "legacy overlay coverage changed")
    versions = subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]
    marker = layer_counter()
    media_rows = pinned(pins, root/index.OUT/"MEDIA.csv", INDEX)
    hub = root/"manual_review_native416_authoritative_longforms"
    active = hub/"releases"/index.release.fix.RELEASE
    check((hub/"CURRENT_REVIEW").samefile(active), "current release changed")
    history.link(pins, active/"HUMAN_REVIEW_INDEX.json", index.release.INDEX)
    for f, directory in OLD.items():
        film, = [x for x in media_rows if x["family"] == f and x["edition"] == "none"]
        path = Path(film["path"])
        history.link(pins, path, film["sha256"])
        full = frames(media.decode(path, fmt="yuv420p"), int(film["frames"]))
        for k, rows in grouped.items():
            if rows[0]["family"] != f:
                continue
            first, = {int(x["chapter_first"]) for x in rows}
            p = root/directory/"_event_clean_visuals"/k/"render_manifest.json"
            c, info, report = evidence(p, pins, cache)
            n = c["render_frame_count"]
            check(c["event"] == k and first >= 0 and first+n <= len(full), "chapter bounds")
            expected = frames(media.decode(report["output"], fmt="yuv420p"), n)
            check(np.array_equal(full[first:first+n], expected), f"{k}: not the released sequence")
            legacy = legacy_graph(c, info)
            corrected = render.timed_overlay_graph(c["composition_plan"], info, "30/1", 416, 232,
                                                    n, c["render_duration_ms"], "yuv420p")
            encoded = replay(legacy, n)
            exact = np.array_equal(encoded, expected)
            if not exact:
                # Codec/library variability is not a license to claim a match.
                # Still collect the other chapter controls; never promote this result.
                print(f"HOLD_ENCODER_REPLAY: {k}", flush=True)
            a, b = raw_graph(legacy, n), raw_graph(corrected, n)
            delta = compare(k, first, a, b)
            changed.extend(delta)
            results.append(dict(group=int(rows[0]["group"]), family=f, event=k, first=first, end=first+n,
                                overlay_sites=len(rows), frames=n, different=len(delta), unchanged=n-len(delta),
                                first_change=delta[0]["global_frame"] if delta else "",
                                last_change=delta[-1]["global_frame"] if delta else "",
                                delivered_yuv=sha(expected), replay_identical=exact,
                                previous_raw=sha(a), revised_raw=sha(b),
                                status="HOLD_ENCODER_REPLAY" if not exact else
                                "HOLD_REVIEW_LAYER_CLOCK" if delta else "NO_CLOCK_PIXEL_DELTA"))
        del full
    summary = dict(version=versions, groups=len(OLD), events=len(results), overlays=sum(len(x) for x in grouped.values()),
                   different_events=sum(x["different"] > 0 for x in results), raw_delta=len(changed),
                   total_frames=sum(x["frames"] for x in results), inputs_checked=len(cache),
                   by_family={f: sum(x["different"] for x in results if x["family"] == f) for f in OLD},
                   old_counter=marker["distinct_old"], new_counter=marker["distinct_new"],
                   identical_clean_to_none=len(results), replay_exact=sum(x["replay_identical"] for x in results),
                   comparison="Q: compare legacy encode to archived clean YUV and released NONE chapters. "
                              "Delta: pre-encode YUV between legacy and revised graphs. Not a number of lost frames.",
                   scope="Only timing under the previous editorial blend, not approval of alpha, start, EOF or loop. "
                         "No subtitle variants decoded. No media written or replaced.",
                   changed_hub=False, approved=False)
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "CHAPTERS.csv": history.csv_bytes(results), "DELTA.csv": history.csv_bytes(changed),
            "COUNTER.json": history.json_bytes(marker)}


if __name__ == "__main__":
    index.hosts.story.cli.run_cli(__doc__, OUT, audit)
