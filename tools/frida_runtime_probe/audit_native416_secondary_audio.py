"""Reconcile secondary scene requests against actual v21 chapters, without remixing.

A bound host is not proof that a callback fired, survived a stop or should be
included in a clean edit. Keep ambiguous omissions separate from true PCM aliases.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from . import audit_native416_scene_clocks as census
from . import audit_native416_limiter_release as v21
from . import repair_native416_limiter_clock as fx
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_shared_endings import pinned
from .measure_native416_overlap_audio import match_position

OUT = "native416_secondary_audio_v321_20261213"
SUMS = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
CAPTURES = {
    "ac1101": ("runtime_ac1101_story_scene_motion_v127_20260824/AC1101_RUNTIME_SCENE_MOTION.json",
               "1F30375A17D140241987077EF3F97CC50595800CC33F325D7ABFAE07D252DB98"),
    "ac1102": ("runtime_ac1102_story_scene_motion_v77_20260818/AC1102_RUNTIME_SCENE_MOTION.json",
               "8E4A2469FB3356A9FDDD54A8C376DA63E59634B9F33BC4746E05CAC353CE2ED6"),
    "ac1103": ("runtime_ac1103_story_scene_motion_v78_20260818/AC1103_RUNTIME_SCENE_MOTION.json",
               "1D2C15F0242686438EE2BF2AFCD905B1A021459B1535ACB206AF760FC38FCCD5"),
    "ac1104": ("runtime_ac1104_story_scene_motion_v122r1_20260823/AC1104_RUNTIME_SCENE_MOTION.json",
               "B160C01F745381D97ACB9C305EFB9A2A56E8E8FF23DA9C0F9379C61A8F2618ED"),
    "ac7210": ("runtime_ac7210_rows0_1_scene_motion_v18_20260817/AC7210_ROWS0_1_RUNTIME_SCENE_MOTION.json",
               "97F69DAF3C0D59C68B5196F8334C24579CE96E6AFB77E9969C7B91C77432BD9E"),
}


def tables(root, pins, *names):
    folder = root/census.OUT
    manifest = folder/"SHA256SUMS.txt"
    history.link(pins, manifest, SUMS)
    sums = {name: digest for digest, name in (line.split() for line in manifest.read_text().splitlines())}
    return [pinned(pins, folder/name, sums[name]) for name in names]


def nodes(items):
    for node in items:
        yield node
        yield from nodes(node["children"])


def verify_host(event, host, runtime):
    check(int(runtime["event_code"], 16) == int(event["code"], 16)
          and event["event"] == host["event"] and event["family"] == runtime["group_name"],
          "runtime event mismatch")
    scene, = [s for s in runtime["scenes"] if s["name"] == host["scene"]]
    cut, = scene["cuts"]
    check(cut["cut_name"] == host["cut"] and cut["instance_offset_frames"] == int(host["cut_offset"])
          and cut["cut_start_frame"] == 0 and cut["cut_end_frame"]+1 == int(host["cut_frames"]),
          "runtime cut mismatch")
    node, = [n for n in nodes(cut["nodes"]) if n["name"] == host["host"]+".z2d"]
    motion, = [m for m in node["motions"] if m["is_z2d_motion"]]
    key, = motion["keys"]
    check(host["status"] == "STRUCTURAL_KEY" and node["time_remap_pointer"] is None
          and key["floats"] == json.loads(host["fields"]) and key["flags"] == json.loads(host["flags"])
          and cut["instance_offset_frames"]+key["floats"][0] == int(host["start"]),
          "runtime host mismatch")
    return int(host["start"])


def source(cue, pins):
    ref = cue["source"]
    p, h = (ref["path"], ref["sha256"]) if isinstance(ref, dict) else (ref, cue["sha256"])
    return history.link(pins, Path(p), h)


def positions(mix, event, request):
    """A repeated event has independent destinations. Never collapse chapter ids."""
    return [(i, row, [c for c in mix["cues"]
                     if str(c.get("request", c.get("request_id"))) == request
                     and (c["chapter"] == i if "chapter" in c else c["unit"] == event)])
            for i, row in enumerate(mix["chapters"], 1) if row["event"] == event]


def confirm(cue, asset, start, pins):
    check(cue["bus"] == asset["bus"] and int(cue["sound_id"]) == asset["sound_id"]
          and cue["samples"] == asset["samples"] and cue["destination_sample"] == start
          and source(cue, pins) == asset["sha256"], "mix cue mismatch")


def confirmed_alias(mix, event, chapter, request, asset, start, pins):
    aliases = [a for a in mix.get("exact_pcm_aliases", []) if a["event"] == event
               and a["chapter"] == chapter and str(a["omitted"]["request_id"]) == request]
    if not aliases:
        return False
    a, = aliases
    kept, removed = a["kept"], a["omitted"]
    confirm(removed, asset, start, pins)
    check(kept in mix["cues"] and kept["bus"] == removed["bus"]
          and all(x["chapter"] == chapter and x["destination_sample"] == start and x["samples"] == asset["samples"]
                  for x in (a, kept, removed)), "unbound alias")
    source(kept, pins)
    x, y = (fx.audio(Path(c["source"]["path"])) for c in (kept, removed))
    check(len(x) == asset["samples"] and np.array_equal(x, y), "alias PCM mismatch")
    return True


def verify_media(pins, index, release, group, report):
    items = [row for row in index if row["family"] == group["family"]]
    check([(x["edition"], x["sha256"]) for x in items] ==
          [(x["edition"], x["sha256"]) for x in group["media"]] and len(items) == 3, "edition mismatch")
    hashes = set()
    for row in items:
        path = Path(row["review_file"])
        check(path.is_relative_to(release) and path.samefile(row["source_file"])
              and row["review_group_id"] == group["review_group_id"]
              and row["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and row["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "release altered")
        history.link(pins, path, row["sha256"])
        digest = fx.stream_sha(path, "a:0")
        check(digest == report["checks"][row["edition"]]["aac_sha256"], "wrong audio stream")
        hashes.add(digest)
    digest, = hashes
    primary, = [i for i in items if i["primary_review"]]
    return digest, Path(primary["review_file"])


def correlate(asset, decoded, start, end):
    wave = fx.audio(Path(asset["path"]))
    check(len(wave) == asset["samples"] and start < end <= len(decoded), "source length or window")
    obs = match_position(wave[:end-start], decoded, start, 8000)
    return obs or dict(cosine="", lag="")


def audit(root):
    pins, rows = {}, []
    extra, sources, events, hosts = tables(root, pins, "SECONDARY.csv", "SOURCES.json", "EVENTS.csv", "HOSTS.csv")
    event_map = {x["event"]: x for x in events}
    history.link(pins, fx.PLAN, v21.PLAN)
    plan = fx.read_plan(fx.PLAN)
    release = Path(plan["hub_root"])/"releases"/fx.RELEASE
    check(release.parents[2] == root and release.samefile(release.parents[1]/"CURRENT_REVIEW"), "wrong hub")
    index = pinned(pins, release/"HUMAN_REVIEW_INDEX.json", v21.INDEX)
    sites = defaultdict(list)
    for y in extra:
        sites[y["family"]].append(y)
    verified = []
    for number, group in enumerate(plan["groups"], 1):
        f = group["family"]
        if f not in sites:
            continue
        entry = group["evidence"]
        report = pinned(pins, Path(entry["path"]), entry["sha256"])
        digest, path = verify_media(pins, index, release, group, report)
        verified.append(f)
        mix = dict(report["mix"])
        mix.setdefault("chapters", report.get("chapters"))
        decoded = fx.audio(path) if f in CAPTURES or f == "ac6007" else None
        if f in CAPTURES:
            p, h = CAPTURES[f]
            captures = pinned(pins, root/p, h)["events"]
        for y in sites[f]:
            k, req = y["event"], y["request"]
            asset = sources[req]
            history.link(pins, Path(asset["path"]), asset["sha256"])
            check(asset["bus"] == y["bus"] and int(y["sample"]) == int(y["frame"])*fx.SPF,
                  "request or clock changed")
            base = dict(group=number, family=f, event=k, scene=y["scene"], host=y["host"],
                        frame=y["frame"], bus=y["bus"], request=req, sha256=asset["sha256"],
                        aac_sha256=digest, primary=str(path), chapter="", sample="", seconds="",
                        runtime_host=False, overlay="", spill_samples="", cosine="", lag="", auto_add=False)
            uses = positions(mix, k, req)
            if not uses:
                rows.append(dict(base, state="NO_DIRECT_CHAPTER"))
            for chapter, t, cues in uses:
                start = int(y["sample"]) + t["start_frame"]*fx.SPF
                end = t["end_frame_exclusive"]*fx.SPF
                row = dict(base, chapter=chapter, sample=start, seconds=round(start/48000, 6),
                           spill_samples=max(0, start+asset["samples"]-end))
                if cues:
                    cue, = cues
                    confirm(cue, asset, start, pins)
                    row["state"] = "EXACT_CUE"
                    if f == "ac6007":
                        row.update(correlate(asset, decoded, start, end))
                        check(row["lag"] == 0 and row["cosine"] > .1, "positive control lost")
                elif confirmed_alias(mix, k, chapter, req, asset, start, pins):
                    row["state"] = "EXACT_PCM_ALIAS"
                else:
                    check(f in CAPTURES and req in ("947", "1040"), "unclassified missing sound")
                    host, = [x for x in hosts if x["event"] == k and x["role"] == "secondary"
                             and x["host"] == y["host"] and x["scene"] == y["scene"]]
                    check(verify_host(event_map[k], host, captures[k]) == int(y["frame"]), "not local zero")
                    ref, = [p for p in mix["sources"] if Path(p).parts[-2:] == ("events", k+".json")]
                    data = pinned(pins, Path(ref), mix["sources"][ref])
                    layers = [x for x in data["clips"] if x["dgm_name"].startswith(("ac80", "ac90"))]
                    if layers:
                        check(all(x["dgm_name"] in (host["host"], host["host"]+"_LP") for x in layers)
                              and round(layers[0]["event_start_ms"]*.03) == int(y["frame"]), "unrelated overlay")
                    row.update(state="HOLD_VISUAL_WITHOUT_SE" if layers else "HOLD_EDIT_SCOPE",
                               overlay="|".join(x["dgm_name"] for x in layers), runtime_host=True,
                               **correlate(asset, decoded, start, end))
                rows.append(row)
    holds = [x for x in rows if x["state"].startswith("HOLD_")]
    counts = Counter(x["state"] for x in rows)
    stats = dict(release=str(release), groups=verified, tracks=len(verified)*3,
                 static_sites=sum(len(sites[f]) for f in verified), chapter_audit_rows=len(rows),
                 results=dict(counts), hold_groups=sorted({x["group"] for x in holds}),
                 holds_by_request=dict(Counter(x["request"] for x in holds)),
                 runtime_host_matches=sum(x["runtime_host"] for x in rows),
                 publication_approved=False, automatic_repairs=0,
                 scope="Host timing is not audible playback. Absence from the edit list is not a stop time. "
                       "No direct chapter: trace editorial aliases or unselected routes separately.")
    check(len(verified) == 10 and stats["static_sites"] == 156 and stats["hold_groups"] == [2, 3, 5, 6, 8]
          and counts == dict(EXACT_CUE=148, EXACT_PCM_ALIAS=3, NO_DIRECT_CHAPTER=10,
                            HOLD_VISUAL_WITHOUT_SE=2, HOLD_EDIT_SCOPE=10)
          and stats["holds_by_request"] == {"1040": 5, "947": 7}, "v21 coverage drift: "+str(stats))
    return {"SUMMARY.json": history.json_bytes(stats), "INPUTS.json": history.json_bytes(pins),
            "MATCHES.csv": history.csv_bytes(rows), "HOLDS.csv": history.csv_bytes(holds)}


def run_cli(description, folder, run):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("root", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    data = run(root)
    print(data["SUMMARY.json"].decode())
    if args.save:
        out = root/folder
        out.mkdir(exist_ok=True)
        data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
        history.save(out, data)
        print(out, file_sha256(out/"SHA256SUMS.txt"))


if __name__ == "__main__":
    run_cli(__doc__, OUT, audit)
