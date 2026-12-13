"""Distinguish omitted movie loops from emitted loops with unreliable container timestamps."""
import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_ac0915_layer_coverage as island
from .audit_final_media_history import check, sha

bc, mix, bg, geo, ass, history = island.bc, island.mix, island.bg, island.geo, island.ass, island.history
old, br = island.old, island.br
OUT = "native416_branch_loop_delivery_v382_20261213"
V381 = "633EF4F6C2B938490260CE700B45091BEA2CCBCFB14D517CC5692F0842F79FD7"


def wanted(host, native):
    first, end, loop = (int(host[k]) for k in ("first_pass_end", "end_exclusive", "scene_loop"))
    check(host["layer"] == "5" and host["cut_sha256"] and host["z2d_sha256"] == native["sha256"] and
          int(host["offset"]) == int(native["cut_offset"]) == int(native["start"]) == 0 and
          int(native["frames"]) == first and int(native["cut_frames"]) == end == int(host["active"]) and
          0 < loop == int(native["loop"]) < first < end and
          host["flags"] == native["flags"] == "[0, 3, 1]", "not a continuing single layer")
    ticks = br.movie_clock(json.loads(native["fields"]), json.loads(native["flags"]), first, loop, end)
    actual = [x-loop for x in ticks[loop:]]
    check(actual == [j % (first-loop) for j in range(end-loop)], "loop progression")
    return actual


def emitted(segments, loop, wanted_frames):
    out = []
    for j, s in enumerate(segments, 1):
        n = s["frame_count"]
        a = loop+len(out)
        check(s["segment_index"] == j and s["source_progression"] == "increment_1" and n > 0 and
              s["event_start_frame"] == a and s["event_end_frame_inclusive"] == a+n-1 and
              (s["source_start_frame"], s["source_end_frame_inclusive"]) == (0, n-1) and
              (s["scene_start_frame"], s["scene_end_frame_inclusive"]) == (loop, loop+n-1),
              "segment gap, restart or truncation")
        out.extend(range(n))
    check(out == wanted_frames, "emitted schedule differs from source")
    return len(out)


def overhang(n, p, graph, loop, first, end, want):
    length = p["presentation_frames"]
    check(first < end <= length and len(want) == end-loop, "invalid window")
    pad = length-end
    if n == 26:
        check(p["visual_frames"] == first and p["event_global_visual_frames"] == end and
              graph.count("tpad=stop_mode=clone:stop=") == 1 and
              f"tpad=stop_mode=clone:stop={length-first}," in graph and
              "loop_aware_render_segments" not in p["layers"][0], "not a proven clone")
        return "CLONE_INSTEAD_OF_LOOP", end-first, pad
    check(n == 27 and pad == 0 and "tpad=" not in graph, "unexpected layer history")
    emitted(p["layers"][0]["loop_aware_render_segments"], loop, want)
    return "LOOP_EMITTED_RECHECK_PTS", 0, 0


def sound_boundary(chapter, first, end, audio, text):
    # v379 windows have already been relocated. Never intersect them with the old absolute origin.
    base = int(chapter["start_frame"])
    stop = int(chapter["end_frame_exclusive"])-base
    check(0 <= first < end <= stop, "episode range")
    cues = [x for x in audio if x["unit"] == chapter["unit"]]
    pages = [x for x in text if x["unit"] == chapter["unit"]]
    check(all(base*mix.SPF <= int(x["start"]) < int(x["end"]) <= (base+stop)*mix.SPF for x in cues)
          and all(base <= int(x["start"]) < int(x["end"]) <= base+stop for x in pages), "foreign cues")
    check(not any(int(x["end"]) > base+first for x in pages), "caption extends into loop")

    def active(a, b):
        return sorted(x["bus"]+":"+x["request"] for x in cues if
                      int(x["end"]) > (base+a)*mix.SPF and int(x["start"]) < (base+b)*mix.SPF)

    inside, outside = active(first, end), active(end, stop) if end < stop else []
    check(all(x.startswith("SE:") for x in inside+outside), "unexpected line in tail")
    return inside, outside


def read_windows(path, schedule):
    """Select whole test intervals on the video clock, not approximate time seeks or player thumbnails."""
    check(len(schedule) == 8, "expected the eight group 26 chapters")
    frames, expr = 0, []
    previous = 0
    for item in schedule:
        lo, hi = item["file_first"]-1, item["file_end"]
        check(previous <= lo < hi, "disordered test sections")
        frames += hi-lo
        expr.append(f"between(n,{lo},{hi-1})")
        previous = hi
    cmd = [*old.FF, "-xerror", "-i", str(path), "-map", "0:v:0", "-vf",
           "select='"+"+".join(expr)+"',extractplanes=y", "-fps_mode", "passthrough",
           "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    data = subprocess.check_output(cmd, timeout=150)
    check(len(data) == frames*232*416, "missing luma sample")
    return np.frombuffer(data, "u1").reshape(frames, 232, 416)


def compare(planes, reference, wanted_tail):
    check(len(planes) == len(wanted_tail)+1 and planes.shape[1:] == reference.shape[1:] and
          wanted_tail and min(wanted_tail) >= 0 and max(wanted_tail) < len(reference), "alignment")
    seen = planes[1:].astype("f")
    delta = np.abs(seen-planes[0]).mean(axis=(1, 2))
    expected = np.abs(seen-reference[wanted_tail]).mean(axis=(1, 2))
    return dict(first_frame_mae_peak=round(float(delta.max()), 4),
                first_frame_mae_mean=round(float(delta.mean()), 4),
                predicted_loop_mae_mean=round(float(expected.mean()), 4),
                luma_sha256=sha(planes))


def probe(files, measured, sources, clocks, pins):
    luma, results = {}, []
    for key, src in sources.items():
        rgb, alpha = bg.unpack(src, clocks, pins)
        check(rgb.shape[1:] == (232, 416, 3) and np.all(alpha == 255), "unexpected layer transparency")
        x = rgb.astype("f")
        luma[key] = 16 + (x[..., 0]*.299+x[..., 1]*.587+x[..., 2]*.114)*(219/255)
    check(set(luma) == {4048, 4056, 4076}, "different loop sources")
    for lang, p in sorted(files.items()):
        planes = read_windows(p, measured)
        cursor = 0
        for item in measured:
            count = item["missing_loop"]
            end = cursor+count+1
            reference = luma[item["asset"]]
            stats = compare(planes[cursor:end], reference, [i % len(reference) for i in range(count)])
            check(stats["first_frame_mae_peak"] < 1.5 and
                  stats["first_frame_mae_mean"] < stats["predicted_loop_mae_mean"], "revisit frozen tail")
            results.append(dict(edition=lang, path=str(p), file_sha256=pins[str(p)], event=item["event"],
                                first=item["file_first"], end=item["file_end"], frames=count, **stats))
            cursor = end
        check(cursor == len(planes), "unread luma")
    return results


def audit(root):
    pins = {}
    previous, = geo.readback(root, pins, island.OUT, V381, ["SUMMARY.json"])
    check(previous["status"] == "HOLD_REBUILD_PREMIUM_BASE", "changed group 25 outcome")
    hosts, cells = geo.readback(root, pins, bc.OUT, mix.V378, ["HOSTS.csv", "BINDINGS.csv"])
    native = geo.pinned(pins, root/br.sc.OUT/"HOSTS.csv", br.lp.spans.HOSTS)
    raw = {(x["event"], x["host"]): x for x in native if int(x["layers"])}
    units, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["UNITS.csv", "SOURCE_CLOCKS.csv"])
    timing, audio, pages, seen = geo.readback(root, pins, mix.OUT, island.V379,
                                             ["CHAPTERS.csv", "CUES.csv", "CAPTIONS.csv", "MEDIA.csv"])
    primary, index = ass.indexes(root, pins)
    sheet, aliases, measured, sources, inputs = [], [], [], {}, {}
    for n in (26, 27):
        family = bc.FAMILIES[n]
        records = geo.keyed([x for x in units if int(x["group"]) == n], "unit")
        order = geo.keyed([x for x in timing if x["unit"].startswith(family+"_")], "unit")
        bound = geo.keyed([x for x in seen if x["family"] == family], "edition")
        media, _, _, _, scripts, chapters, parts, _ = ass.evidence(primary, index, n, pins)
        for lang, m in media.items():
            path = Path(m["review_file"])
            check(m["sha256"] == bound[lang]["sha256"] and str(path) == bound[lang]["final_file"] and
                  (m["width"], m["height"], m["fps"]) == ("416", "232", "30/1"), "different edition")
            history.link(pins, path, m["sha256"])
            if n == 26:
                inputs[lang] = path
        path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
        doc = geo.pinned(pins, path, pins[str(path)])
        v = geo.keyed(ass.ref(pins, doc["inputs"]["visual_authority"])["events"], "event")
        mapping = geo.keyed(ass.ref(pins, doc["inputs"]["route_authority"])["canonicalization"], "event")
        active = [h for h in hosts if h["event"].startswith(family+"_") and
                  json.loads(h["flags"]) == [0, 3, 1] and int(h["end_exclusive"]) > int(h["first_pass_end"])]
        check(len(active) == (10 if n == 26 else 108), "loop denominator")
        known = {}
        for h in active:
            e = h["event"]
            target = mapping[e]["canonical_event"]
            want = wanted(h, raw[e, h["host"]])
            first, end, loop = (int(h[k]) for k in ("first_pass_end", "end_exclusive", "scene_loop"))
            layer = v[e][bc.VISIBLE][0]
            src = layer["source"]
            cell, = [q for q in cells if q["event"] == e and q["source"] == layer["source_name"]
                     and q["host"] == h["host"]]
            check(layer["owning_gdp_layer_index"] == 5 and layer["parent_z2d"] == h["host"] and
                  (layer["event_start_frame"], layer["event_end_frame_inclusive"]+1) == (loop, first) and
                  (int(cell["start"]), int(cell["end"]), cell["sha256"]) == (loop, first, src["sha256"]) and
                  tuple(layer["virtual_layer_rect_ltrb"]) == bg.CROP and
                  (src["width"], src["height"], src["frame_count"]) == (416, 232, first-loop) and
                  layer["effective_renderer_state"] == 1, "different loop plane")
            history.link(pins, Path(src["path"]), src["sha256"])
            known[e] = src["sha256"], want, loop, first, end
            if target != e:
                aliases.append(dict(event=e, chapter=target, sha256=src["sha256"]))
                continue
            p, receipt, chart = parts[e], records[e], order[e]
            stripped = [{k: value for k, value in x.items() if k != "loop_aware_render_segments"}
                        for x in p["layers"]]
            check(stripped == v[e][bc.VISIBLE] and not p.get("underlay_unit_id") and
                  all(x["event_end_frame_inclusive"] < first and
                      all(s["event_end_frame_inclusive"] < first for s in x.get("loop_aware_render_segments", []))
                      for x in p["layers"][1:]), "other layers over loop")
            length, start = p["presentation_frames"], int(receipt["start"])
            graph = old.rebuild(n, p, parts)
            check(sha(graph.encode()) == receipt["old_graph_sha"] and
                  (start, start+length) == (int(chart["old_start"]), int(chart["old_end"])) and
                  length == int(chart["end_frame_exclusive"])-int(chart["start_frame"]), "old graph or cut")
            disposition, missing, pad = overhang(n, p, graph, loop, first, end, want)
            active_cues, extra = sound_boundary(chart, first, end, audio, pages)
            row = dict(group=n, event=e, host=h["host"], asset=src["global_index"], sha256=src["sha256"],
                       loop=loop, first_pass_end=first, end=end, chapter_frames=length,
                       file_first=start+first, file_end=start+end, required_loop=end-first,
                       missing_loop=missing, outside_cut=pad, during=active_cues, outside=extra,
                       disposition=disposition, ordinal_sha=bc.fingerprint(want),
                       old_graph_sha=receipt["old_graph_sha"], chapter_pts_difference_ge2=int(receipt["delta_ge_2"]),
                       release=False)
            sheet.append(row)
            if n == 26:
                measured.append(row)
                check(sources.setdefault(src["global_index"], src) == src, "inconsistent loop asset")
        for pair in aliases:
            if pair["event"].startswith(family+"_"):
                check(known[pair["event"]] == known[pair["chapter"]], "alias loop differs")
    measured.sort(key=lambda r: r["file_first"])
    result = probe(inputs, measured, sources, geo.keyed(clocks, "sha256"), pins)
    missing = sum(q["missing_loop"] for q in sheet)
    outside = sum(q["outside_cut"] for q in sheet)
    recheck = sum(q["required_loop"] for q in sheet if q["group"] == 27)
    check((len(sheet), len(result), len(aliases), missing, outside, recheck) == (116, 24, 2, 602, 52, 4392)
          and all(q["outside"] == (["SE:1689"] if q["outside_cut"] else []) for q in measured),
          "changed impact")
    summary = dict(status="HOLD_REPLACE_CLONE_NOT_EXISTING_LOOP", pre_aliases=len(sheet)+len(aliases),
                   affected_group26=len(measured), cloned_inside=missing, beyond_parent=outside,
                   old_group26_checked_intervals=len(result), group27_with_segments=len(sheet)-len(measured),
                   group27_in_loop=recheck, source_positions_repaired=0,
                   limits="Group 27 checks intended segments. Actual frame delivery and inherited layers remain open.",
                   media_changes=0, review_changes=0, approved=False, publishable=False)
    return br.speech.previous.policy.outputs(summary, pins, WINDOWS=sheet, ALIASES=aliases, MEASURED=result)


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
