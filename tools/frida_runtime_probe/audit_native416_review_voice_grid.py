"""Verify event input, subtitle timing and encoded audio separately in seven review families."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from pathlib import Path
import re
import tempfile

from .audit_ac0101_native416_evidence import check, load, walk
from .audit_native416_shutter_stops import INPUTS
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import write_json, file_sha256
from .measure_native416_overlap_audio import match_position

MANIFESTS = {
    "ac1101": "5BB20AE0E83B771B3C5BB69C0B384E0CDBA5683A1180A667DF788E052411DAF5",
    "ac1102": "AE31C35235FD20DB000167CD471EE8B3E3C9126A1357BE124477055B1FE05232",
    "ac1103": "BAB0C2A9FD82D5C653C8C34D0A7A1A1D3CE65B6B0758F7ABE2889D14E5CB25A4",
    "ac1104": "752851569DD2C7C1D183879A2387B28F10E59538F84040C4A2D3302884EC12E1",
    "ac7205": "A5C88AC07A10F0F5AAAAE6C73C63BF8CA211825C29BE72647682CC7897A39C80",
    "ac7206": "ABDCA6C40F4BD828AE9AC8AC026564AEEDD165FBEEA99B0169C366DE21972614",
    "ac7210": "8C0B24D04EFF4428D6E44871FA542DABE899A020A99E11EF6C2223B3AC579604",
}


def subtitle_clock(path):
    def ms(timestamp):
        h, m, s, part = map(int, re.split("[:,]", timestamp))
        return 3600000*h+60000*m+1000*s+part
    cues = re.findall(r"^(\d\d:\d\d:\d\d,\d\d\d) --> (\d\d:\d\d:\d\d,\d\d\d)$",
                      path.read_text(encoding="utf-8-sig"), re.M)
    return [(ms(a), ms(b)) for a, b in cues]


def no_key(snapshot, event, host):
    scene, = snapshot["events"][event]["scenes"]
    cut, = scene["cuts"]
    node, = [n for n in walk(cut["nodes"]) if n["name"] == host+".z2d"]
    motion, = node["motions"]
    check(motion["is_z2d_motion"] and motion["key_count"] == 0 and motion["keys"] == []
          and not node["time_remap_pointer"], "runtime no-key classification changed")


def build(root):
    inputs = {}

    def record(path, sha):
        inputs[str(path)] = sha
        return verified(dict(path=str(path), sha256=sha))

    direct = load(record(root/"native416_direct_callbacks_v288_20261212/DIRECT.json",
                         "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985"))
    prior = load(record(root/"runtime_ac1102_story_scene_motion_v77_20260818/AC1102_RUNTIME_SCENE_MOTION.json",
                        "8E4A2469FB3356A9FDDD54A8C376DA63E59634B9F33BC4746E05CAC353CE2ED6"))
    index = load(record(root/INPUTS["review"][0], INPUTS["review"][1]))
    report, subtitles = [], {}
    for family, digest in MANIFESTS.items():
        zh, = [x for x in index if x["family"] == family and x["edition"] == "zh"]
        folder = Path(zh["source_file"]).parents[1]
        m = load(record(folder/"manifests/family_editions_manifest.json", digest))
        paths = {}
        for role in ("video_zh", "subtitles_ja", "subtitles_zh"):
            binding = m["artifacts"][role]
            paths[role] = record(folder/binding["path"], binding["sha256"])
        check(paths["video_zh"].samefile(zh["review_file"])
              and m["artifacts"]["video_zh"]["sha256"] == zh["sha256"], "wrong edition")
        track = audio(paths["video_zh"])
        clocks = [subtitle_clock(paths[f"subtitles_{lang}"]) for lang in ("ja", "zh")]
        check(clocks[0] == clocks[1] and len(clocks[0]) == m["dialogue_cue_count"], "subtitle pair mismatch")
        subtitles[family] = len(clocks[0])
        events = {q["event"]: q for q in m["timeline"]}
        binding = m["series_proposal_binding"]
        manifests = {event: load(record(Path(binding["production_manifest_root"])/"events"/(event+".json"),
                                        binding["event_manifest_sha256"][event])) for event in events}
        for v in direct["callbacks"]:
            if v["family"] != family:
                continue
            event, request = v["event"], v["request"]
            result = dict(family=family, event=event, request=request, host=v["host"],
                          predicted_frame=v["predicted_frame"], legacy_frame=v["legacy_frame"])
            report.append(result)
            if event not in events:
                check(event in {"ac7210_006", "ac7210_007", "ac7210_008"}, "unexpected missing event")
                result["state"] = "COMPONENT_OUTSIDE_416"
                continue
            doc, section = manifests[event], events[event]
            cues = [c for c in doc["audio"] if c["request_id"] == request]
            if not cues:
                check((event, request, v["comparison"]) == ("ac1102_008", "4034", "NO_INLINE_KEY"),
                      "unexpected omission")
                no_key(prior, event, v["host"])
                result["state"] = "NO_MOTION_KEY_IN_STATIC_AND_RUNTIME"
                continue
            cue, = cues
            # Some v120/v123 snapshots predate the bus field. Re-bind against the
            # table-derived voice and the exact code, file and OGG hash in v288.
            check(cue.get("volume_bus", v["bus"]) == v["bus"] == "VOICE" and
                  cue["code_name"] == direct["sources"][request]["code"] and
                  Path(cue["path"]) == Path(direct["sources"][request]["path"]), "voice source drift")
            start = cue["start_ms"]
            if abs(30*start-1000*v["predicted_frame"]) <= 30:
                state = "PARENT_GRID"
            else:
                check(event == "ac1103_013" and cue["evidence"] == "official_runtime_capture",
                      "unexplained event clock")
                manifest, = doc["runtime_event_manifest_sources"]
                runtime = load(record(Path(manifest["path"]), manifest["sha256"]))
                sound, = [s for s in runtime["sound_assets"] if s["request_id"] == request]
                check(sound["relative_ms"] == start and sound["ogg_name"] == cue["ogg_name"],
                      "runtime timestamp drift")
                state = "RUNTIME_CLOCK"
            source = audio(verified(direct["sources"][request]))
            begin = section["start_sample"] + start*48
            end = min(section["end_sample"]-begin, len(source))
            check(end > 0, "source outside current chapter")
            fit = match_position(source[:end], track, begin, radius=1536)
            result.update(state=state, release_sec=round(begin/48000, 6), input_ms=start,
                          cosine=fit["cosine"] if fit else None, lag_samples=fit["lag"] if fit else None)
            captions = [s for s in doc["subtitles"] if s["voice_request_id"] == request]
            if captions:
                sub, = captions
                check(sub["voice_start_ms"] == start, "unbound caption")
                expected = section["start_sample"]/48 + sub["start_ms"]
                check(any(abs(a-expected) < 1.1 for a, b in clocks[0]), "SRT clock drift")
                result["caption"] = "DIRECT"
            elif request == "4059":
                check(event == "ac1103_013" and any(s["voice_request_id"] == "4058"
                      and "しゃあ" in s["text"] and s["start_ms"] <= start < s["end_ms"]
                      for s in doc["subtitles"]), "missing combined caption")
                result["caption"] = "COMBINED_4058"
            else:
                check(family == "ac1102" and request in {"4036", "4043", "4044", "4046"},
                      "unaccounted caption")
                result["caption"] = "VOICE_WITHOUT_DISPLAY_TEXT"
        del track
    counts = dict(Counter(x["state"] for x in report))
    check(counts == {"COMPONENT_OUTSIDE_416": 6, "NO_MOTION_KEY_IN_STATIC_AND_RUNTIME": 1,
                     "RUNTIME_CLOCK": 5, "PARENT_GRID": 169}, "review binding drift")
    return dict(schema="native416_review_voice_grid_v1", inputs=inputs, counts=counts, srt_pair_cues=subtitles,
                captions=dict(Counter(x["caption"] for x in report if "caption" in x)),
                clear_matches=sum((x.get("cosine") or 0) >= .2 for x in report), review=report,
                scope="Seven current ZH AAC tracks and paired sidecar timings; not a lip-sync or text verdict. "
                      "Lag relative to manifest samples; treat low correlations as unresolved.", approve=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print(report["counts"], report["captions"], "clear", report["clear_matches"])
    print(Counter(x["lag_samples"] for x in report["review"] if (x.get("cosine") or 0) >= .2).most_common(10))
    if args.out:
        check(not args.out.exists(), "preserve immutable report")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".voice-grid-") as temp:
            path = Path(temp)
            write_json(path/"VOICE_GRID.json", report)
            check(load(path/"VOICE_GRID.json") == report, "JSON drift")
            with (path/"FOCUS.csv").open("w", encoding="utf-8-sig", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for x in report["review"] for k in x)))
                writer.writeheader()
                writer.writerows(report["review"])
            with (path/"FOCUS.csv").open(encoding="utf-8-sig", newline="") as stream:
                check(len(list(csv.DictReader(stream))) == len(report["review"]), "CSV drift")
            sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
            (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
            print(sums)
            path.rename(args.out)


if __name__ == "__main__":
    main()
