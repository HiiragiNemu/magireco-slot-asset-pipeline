"""Separate parent motion keys, wall-clock capture times and actual v14 voice placement."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import tempfile

from .ac0911_bus_contract import SCREEN
from .audit_ac0101_native416_evidence import check, load, rows
from .build_ac0005_title_audio_revision import audio, verified
from .build_independent_scene_release import parse_srt
from .build_ac7210_rows0_1_timing_authority import walk
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json
from .measure_native416_overlap_audio import match_position

FAMILY = "ac0911"
INDEX = "398C067CFA875D31ABC60F47CE77EEDB992867D202601E5298B409C3D2120B49"
IDA = {
    "IDA_PARENT_CHILD_PSEUDOCODE.json": "F9BFE2D1ADB744BCBD6B3E9ECE2752BFB95A34D593D0960A0F44E01CFE51313B",
    "IDA_Z2D_MOTION_FIELDS.json": "CD3AE5F12CB3952350C0FC19AA023787F9D688C1F04D8C3741F01BF72FE3BEF0",
}


def placement(event, capture, cb):
    scene, = (s for s in capture["scenes"] if s["name"] == event)
    cut, = (c for c in scene["cuts"] if c["cut_name"] == event)
    check(cut["instance_offset_frames"] == cut["cut_start_frame"] == 0, "nonzero parent cut")
    (top, node), = [(top, nd) for top in cut["nodes"] for nd in walk(top)
                 if nd["name"].startswith("cap0911_") and nd["name"].endswith(".z2d")]
    layer, = (x for x in capture["layers"] if (x["hash_low"], x["hash_high"]) ==
              (top["hash_low"], top["hash_high"]))
    check(layer["speed"] == 1 and top["name"] == "字幕" and node["time_remap_pointer"] is None,
          "unexpected parent clock")
    motion, = (m for m in node["motions"] if m["is_z2d_motion"])
    key, = motion["keys"]
    start, end, a, b, c, d, marker = key["floats"]
    check(key["index"] == 0 and start == int(start) == a == c and b == d and marker == -1 and
          0 <= start <= end and key["flags"] in ([0, 1, 0], [0, 1, 1], [0, 2, 1]), "motion changed")
    callback, = (r for r in cb if r["z2d_name"]+".z2d" == node["name"])
    check(callback["function_name"] == "reqSound" and callback["exec_frame"] == "0" and
          callback["sound_request_match_count"] == "1", "missing bound frame-zero callback")
    return int(start), callback


def inspect(root):
    inputs = {}

    def pinned(path, digest):
        record = dict(path=str(path), sha256=digest)
        inputs[str(path)] = digest
        return verified(record)

    release = root/"manual_review_native416_authoritative_longforms/releases/authority_v14_33families_20261212"
    index = load(pinned(release/"HUMAN_REVIEW_INDEX.json", INDEX))
    primary, = (x for x in index if x["family"] == FAMILY and x["primary_review"])
    track = audio(pinned(Path(primary["review_file"]), primary["sha256"]))
    clock = load(pinned(Path(primary["evidence_path"]), primary["evidence_sha256"]))
    scene = load(pinned(root/"runtime_ac0911_scene_motion_v154_20260824/AC0911_RUNTIME_SCENE_MOTION.json",
                        "CF06DFA9B49FD9B8379242BAC6DE28EE50787DDDBE367F453BAE3E5EB65A9BB8"))
    check(len(scene["events"]) == 17 and scene["critical_module_maps_unchanged"] and
          scene["protected_processes_unchanged"] and scene["crash_buffer_unchanged"], "scene capture changed")
    verified(scene["exact_libgameproc"])
    ida = root/"ida_static_scheduler_analysis_v1_20260808/parent_child_timing_authority_v1_20260815"
    for filename, digest in IDA.items():
        check(load(pinned(ida/filename, digest))["status"] == "passed", "missing timing evidence")
    cb = rows(pinned(root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv",
                     "D7C830302197CFEB88679E6E32E5F5C70D1F01E1D9E766ED735ABCD4A538AFD3"))
    cues = rows(pinned(root/"native416_review_coverage_v278_20261212/EVENT_COMPONENTS.csv",
                       "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E"))
    routes = load(pinned(root/"native416_overlap_audit_v275_20261212/OVERLAP_AUDIT.json", SCREEN))["routes"]
    result = []
    for chapter in clock["chapters"]:
        name = chapter["event"]
        if name in {"ac0911_007", "ac0911_013", "ac0911_014", "ac0911_015", "ac0911_016"}:
            check(not any(n["name"].startswith("cap0911_") for s in scene["events"][name]["scenes"]
                          for cut in s["cuts"] for top in cut["nodes"] for n in walk(top)), "unexpected caption")
            continue
        win, = (w for w in routes["windows"] if w["event"] == name)
        meta = load(verified(win["event_binding"]))
        ev = scene["events"][name]
        check(int(scene["requested_events"][name], 16) == int(ev["event_code"], 16) ==
              int(meta["event_code_hex"], 16), "event code mismatch")
        start, callback = placement(name, ev, cb)
        se, = (x for x in cues if x["event"] == name and x["bus"] == "SE")
        check(se["start_ms"] == "0", "SE schedule changed")
        raw, = (q for q in routes["retained"] if q["event"] == name and q["bus"] == "VOICE")
        fx, = (q for q in routes["retained"] if q["event"] == name and q["bus"] == "SE")
        check(raw["request"] == int(callback["sound_request_id"]) and
              raw["sound_id"] == int(callback["sound_resource_id"]) and
              fx["request"] == int(se["request"]) and fx["sound_id"] == int(se["sound_id"]) and
              chapter["start_frame"]*1600 == win["start"], "event audio identity")
        voice, = (s for s in meta["subtitles"] if int(s["voice_request_id"]) == raw["request"])
        pos = win["start"]
        scores = []
        for cue, delay in ((fx, 0), (raw, start*1600)):
            wav = audio(verified(cue["source"]))
            alignment = match_position(wav[:min(len(wav), win["samples"]-delay)], track, pos+delay, 12000)
            check(alignment and alignment["cosine"] > .12, f"source not located: {name}")
            scores.append(dict(request=cue["request"], sound=cue["sound_id"], bus=cue["bus"],
                               parent_sample=delay, placed_sample=delay+alignment["lag"],
                               legacy_manifest_sample=cue["start"]-pos, **alignment))
        route_file = verified(win["file"])
        route = load(route_file.parent.parent/"ROUTE_MANIFEST.json")
        route_root = route_file.parent.parent.parent.parent
        route_index, = (i for i, t in enumerate(route["timeline"]) if t["event"] == name)
        sub_proofs = {}
        visuals = load(verified(clock["source_evidence"]))
        for language in ("ja", "zh"):
            srt = route["subtitles"][language]
            asset = pinned(route_root/srt["path"], srt["sha256"])
            ref = visuals["checks"][language]["picture_inputs"][chapter["timeline_order"]-1]
            check(route["media"][language]["sha256"] == ref["sha256"] and
                  (route_root/route["media"][language]["path"]).samefile(verified(ref)), "wrong subtitle asset")
            line = parse_srt(asset)[route_index]
            relative = line["start_ms"]*48-win["source_start"]
            check(abs(relative-start*1600) <= 48, "subtitle missing at motion key")
            sub_proofs[language] = dict(start_sample=relative, text=line["text"], sha256=srt["sha256"])
        runtime = []
        for ref in meta.get("runtime_event_manifest_sources") or []:
            rt = load(verified(ref))
            check(rt["event"] == name, "wrong historical runtime context")
            runtime.append(dict(context_to_scene_ms=rt["scene_request_unix_ms"]-rt["context_unix_ms"],
                                first_video_ms=rt["video_assets"][0]["relative_ms"],
                                sound_times_ms=[s["relative_ms"] for s in rt["sound_assets"]],
                                path=ref["path"], sha256=ref["sha256"]))
        result.append(dict(event=name, chapter_start_sample=pos, start_frame=start, host=callback["z2d_name"],
                           capture_contexts=runtime, source_caption_ms=voice["start_ms"],
                           actual_route_subtitles=sub_proofs, audio=scores,
                           disposition="investigate_clock_origin" if any(abs(s["lag"]) > 256 for s in scores)
                           else "on_grid" if not any(s["lag"] for s in scores) else "legacy_limiter_and_ms_grid"))
    check(len(result) == 12, "voice coverage changed")
    return dict(schema="ac0911_v14_clocks_v1", inputs=inputs, events=result,
                states=dict(Counter(x["disposition"] for x in result)), render_approved=False,
                interpretation="wall-clock capture is not interchangeable with parent motion time; "
                               "waveform locations compare edits only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = inspect(args.root)
    for row in report["events"]:
        print(row["event"], row["start_frame"], [(q["lag"], q["cosine"]) for q in row["audio"]])
    print("CLOCK_AUDIT", report["states"])
    if args.out:
        name = "CLOCKS.json"
        if args.out.exists():
            check(load(args.out/name) == report, "clock evidence changed")
        else:
            with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".clocks-") as temp:
                stage = Path(temp)
                write_json(stage/name, report)
                check(load(stage/name) == report, "clock evidence readback mismatch")
                (stage/"SHA256SUMS.txt").write_text(f"{file_sha256(stage/name)}  {name}\n", encoding="ascii")
                stage.rename(args.out)
        digest = file_sha256(args.out/name)
        check((args.out/"SHA256SUMS.txt").read_text(encoding="ascii").strip() == f"{digest}  {name}", "bad binding")
        print(name, digest)


if __name__ == "__main__":
    main()
