"""Check the v23 speech prefixes and publish a narrower local playlist, never edit a release."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_request_policy as policy
from . import build_native416_review_playlist as base
from .audit_final_media_history import check, sha

geo, history = policy.geo, policy.history
OUT = "native416_ac0917_prefixes_v367_20261213"
NAME = "REVIEW_v23_30groups_skip_01_02_03_05_28.m3u8"
V359 = "EC401AAA49E2E98BD3DEB52241EC21D4795992497611930FC8A6D7278E306EF4"
MANIFEST = "69DB474BD3BAF575DA02AEF84C610835C9DDAA00BCAE7B6B20B1550689E6871B"
EVENTS = "93B3D95288E4609509FDF1EBA4A4538B443FA9C96800B17C8D6D76DC2AC8E190"
ASS = {"ja": "4553206A4872CE58FD0A61FEDD6A4B9C8D57BEB2EF548AC4CE49D4112646433B",
       "zh": "861326222BD277993309B16DFE3EB06CAB6C8E4C41B907CE0B67FE985BDCC7B2"}
PAIRS = {"ac0917_002": "ac0917_004", "ac0917_011": "ac0917_003"}
GROUP = "ac0917_exhaustive_native416_v334"


def restricted(selected):
    target, = [x for x in selected if x["group"] == 28]
    check(target["family"] == "ac0917" and target["review_group_id"] == GROUP, "group changed")
    keep = [x for x in selected if x["group"] != 28]
    check(all(x["family"] != "ac0917" and x["review_group_id"] != GROUP for x in keep), "repeat group")
    return keep


def get_review(root, pins):
    hub = root/base.HUB
    release = (hub/"releases"/base.RELEASE).resolve(strict=True)
    check((hub/"CURRENT_REVIEW").resolve(strict=True) == release and
          release.is_relative_to(hub.resolve(strict=True)), "wrong review release")
    primary = geo.pinned(pins, release/"ONE_PER_GROUP.csv", base.PRIMARY)
    rows = geo.pinned(pins, release/"HUMAN_REVIEW_INDEX.csv", base.INDEX)
    receipt, = geo.readback(root, pins, base.OUT, V359, ["SUMMARY.json"])
    held, = geo.readback(root, pins, geo.parent.OUT, geo.tails.SUMS, ["HOLD_FILES.csv"])
    selected = base.queue(primary, rows, held)
    check(len(rows) == 79 and len(primary) == 35 and len(held) == 12 and len(selected) == 31
          and receipt["playlist_sha256"] == sha(base.playlist(selected)), "review baseline")
    history.link(pins, hub/base.NAME, receipt["playlist_sha256"])
    base.validate_links(release, rows, pins)
    keep = restricted(selected)
    stop = [dict(group=n, family=x["family"], edition=x["edition"], path=x["review_file"],
                 sha256=x["sha256"], status="HOLD_REVIEW_AND_UPLOAD",
                 reason="SHARED_SPEECH_PREFIX" if n == 28 else "PRIOR_HOLD")
            for n, p in enumerate(primary, 1) if n in {*base.PAUSED, 28}
            for x in rows if x["review_group_id"] == p["review_group_id"]]
    check(len(stop) == 15 and not {x["sha256"] for x in stop} & {x["sha256"] for x in keep}
          and len(keep) == 30 and sum(int(x["frame_count"]) for x in keep) == 140301, "hold leak")
    return primary[27], [x for x in rows if x["review_group_id"] == GROUP], keep, stop


def evidence(primary, media, pins):
    current = geo.pinned(pins, Path(primary["evidence_path"]), primary["evidence_sha256"])
    ref = current["source_evidence"]
    sound = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    ref = sound["source_evidence"]
    old = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    check(current["schema"] == "native416_v334" and sound["schema"] == "native416_sample_clock_v1"
          and old["strict_no_bgm"] and sound["samples_per_frame"] == 1600, "unbound legacy plan")
    for x in media:
        lang = x["edition"]
        prev, = [m for m in sound["media"] if m["edition"] == lang]
        now, = [m for m in current["media"] if m["edition"] == lang]
        check(now["sha256"] == x["sha256"] and now["frame_count"] == 2734
              and current["checks"][lang]["action"] == "stream_copy"
              and current["checks"][lang]["previous_sha256"] == prev["sha256"], "wrong revision")
    folder = Path(ref["path"]).parent/"manifests"
    plan = geo.pinned(pins, folder/"PRODUCTION_MANIFEST.json", MANIFEST)
    parts = geo.pinned(pins, folder/"EVENT_MANIFESTS.json", EVENTS)
    for item in plan["inputs"].values():
        history.link(pins, Path(item["path"]), item["sha256"])
    order = plan["ordered_events"]
    check(plan["chapters"] == sound["chapters"] and list(parts) == order and len(order) == 12
          and all(c["event"] == e and parts[e]["presentation_frames"] ==
                  c["end_frame_exclusive"]-c["start_frame"] for e, c in zip(order, plan["chapters"], strict=True)),
          "different edit")
    for lang, expected in ASS.items():
        path = folder/("ac0917_exhaustive_"+lang+".ass")
        history.link(pins, path, expected)
        lines = [x.split(",", 9)[9].replace(r"\N", "\n")
                 for x in path.read_text(encoding="utf-8-sig").splitlines() if x.startswith("Dialogue: ")]
        check(len(lines) == 18 and lines == [s[lang] for e in order for s in parts[e]["subtitles"]],
              "subtitle text drift")
    return parts, sound


def media_keys(part, pins):
    keys = []
    for layer in part["layers"]:
        ref = layer["source"]
        digest = history.link(pins, Path(ref["path"]), ref["sha256"])
        check(ref["width"] == 416 and ref["height"] == 232 and ref["frame_rate"] == "30/1"
              and layer["source_name"] == ref["official_name"] and layer["owning_gdp_layer_index"] == 5
              and layer["output_rect_xywh"] == [0, 0, 416, 232] and layer["effective_renderer_state"] == 1,
              "different projection")
        segment, = layer["loop_aware_render_segments"]
        n = segment["frame_count"]
        check(segment["source_progression"] == "increment_1" and segment["source_start_frame"] == 0
              and segment["source_end_frame_inclusive"]+1 == n == layer["effective_frame_count"]
              and 0 < n <= ref["frame_count"] and segment["event_start_frame"] == len(keys)
              and segment["event_end_frame_inclusive"]+1 == len(keys)+n, "not a contiguous source")
        keys.extend((digest, i) for i in range(n))
    check(keys and len(keys) == part["visual_frames"] == part["scheduled_movie_frame_occurrences"]
          and part["presentation_frames"] == len(keys)+part["final_frame_hold_frames"]
          and not part["runtime_symbolic_nodes"], "unaccounted component")
    return keys


def exact_prefix(smaller, larger, small_audio, large_audio, small_text, large_text):
    check(0 < len(smaller) < len(larger) and smaller == larger[:len(smaller)], "not a strict prefix")
    check(small_audio and small_audio == large_audio, "sound variant")
    check(small_text and small_text == large_text, "text variant")


def audio_keys(sound, parts, pins):
    by_event = {}
    for j, chapter in enumerate(sound["chapters"], 1):
        e = chapter["event"]
        records = [x for x in sound["mix"]["cues"] if x["chapter"] == j]
        out = []
        for x in records:
            old, = [q for q in parts[e]["retained_audio"] if q["request_id"] == x["request_id"]]
            path = Path(x["source"]["path"])
            digest = history.link(pins, path, x["source"]["sha256"])
            pos = x["destination_sample"]-1600*chapter["start_frame"]
            check(old["official_source"]["sha256"] == digest and old["volume_bus"] == x["bus"]
                  and x["bus"] in ("VOICE", "SE") and pos >= 0
                  and pos+x["samples"] <= parts[e]["presentation_frames"]*1600, "audio scope")
            out.append((digest, x["bus"], x["request_id"], pos, x["samples"]))
        check(len(out) == len(parts[e]["retained_audio"]), "missing cue")
        by_event[e] = sorted(out)
    check(sum(map(len, by_event.values())) == len(sound["mix"]["cues"]) == 25, "unknown cue")
    return by_event


def project(rows, order):
    rank = {e: j for j, e in enumerate(order) if e not in PAIRS}
    result = []
    for row, path in sorted(rows.items()):
        new = [PAIRS.get(e, e) for e in path]
        check(all(e in rank for e in new) and [rank[e] for e in new] == sorted({rank[e] for e in new}),
              "missing event or order conflict")
        result.append(dict(row=row, source="|".join(path), proposed="|".join(new), original_cut_length_claim=False))
    return result


def coverage(root, parts, pins):
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, geo.duo.abi.GAME)
    routes = [x for x in policy.directory(root, pins) if x["kind"] == "42"]
    grid = policy.grid(binary, 42, routes)
    events, cuts, hosts = geo.ao.sec.tables(root, pins, "EVENTS.csv", "CUTS.csv", "HOSTS.csv")
    lookup = geo.keyed([x for x in events if x["family"] == "ac0917"], "event")
    check(len(grid) == 22 and len(routes) == 75 and set(lookup) == set(parts), "unexpected grid")
    paths = defaultdict(list)
    for x in sorted(routes, key=lambda x: (int(x["row_index"]), int(x["selector_raw"]))):
        e = x["scene_name"]
        check(x["code_hex"] == lookup[e]["code"] and x["event_info_index"] == lookup[e]["info"], "identity")
        paths[int(x["row_index"])].append(e)
    check(len(paths) == 22 and set(parts) == {e for p in paths.values() for e in p}, "route loss")
    keys = {}
    for e in [*PAIRS, *PAIRS.values()]:
        cut, = [x for x in cuts if x["event"] == e]
        check(cut["role"] == "primary" and cut["cut_offset"] == "0"
              and int(cut["cut_frames"]) == parts[e]["visual_frames"], "structural span")
        keys[e] = sorted((x["host"], x["sha256"], x["start"], x["flags"], x["frames"], x["loop"])
                         for x in hosts if x["event"] == e)
    for a, b in PAIRS.items():
        check(keys[a] == keys[b] and len(keys[a]) == 3, "different native hosts")
    return project(paths, list(parts))


def measure(media, pairs):
    out = []
    for x in media:
        p = Path(x["review_file"])
        y = np.frombuffer(geo.ao.media.decode(p), "u1").reshape(2734, 232*416)
        audio = np.frombuffer(geo.ao.media.decode(p, "0:a:0", fmt="audio"), "<i2").reshape(-1, 2)
        check(0 <= len(audio)-2734*1600 < 1024, "PCM span")
        for item in pairs:
            a, b, n = item["short_start"], item["long_start"], item["visual_frames"]
            end = n+item["hold_frames"]
            delta = np.abs(y[a:a+n].astype("i2")-y[b:b+n]).mean(axis=1)
            tail = y[a+n:a+end].astype("i2")
            frozen = float(np.abs(tail-y[a+n-1]).mean())
            ongoing = float(np.abs(tail-y[b+n:b+end]).mean())
            u, v = (audio[i*1600:(i+end)*1600].astype("f8") for i in (a, b))
            cosine = float((u*v).sum()/np.sqrt((u*u).sum()*(v*v).sum()))
            check(cosine > 0.99 and float(delta.mean()) < 2 and frozen < ongoing, "inspect delivery")
            out.append(dict(edition=x["edition"], short=item["short"], long=item["long"],
                            media_sha256=x["sha256"], pcm_sha256=sha(audio.tobytes()),
                            mean_luma_error=round(float(delta.mean()), 6),
                            held_vs_final=round(frozen, 6), held_vs_continuing=round(ongoing, 6),
                            audio_cosine=round(cosine, 7), byte_alias=False))
        del y, audio
    check(len(out) == 6 and len({x["pcm_sha256"] for x in out}) == 1, "edition mismatch")
    return out


def audit(root):
    pins = {}
    primary, media, keep, holds = get_review(root, pins)
    parts, sound = evidence(primary, media, pins)
    audio = audio_keys(sound, parts, pins)
    routes = coverage(root, parts, pins)
    chapters = geo.keyed(sound["chapters"], "event")
    pairs = []
    for a, b in PAIRS.items():
        def detail(e):
            return [{k: v for k, v in s.items() if k != "event"} for s in parts[e]["subtitles"]]

        x, y = media_keys(parts[a], pins), media_keys(parts[b], pins)
        exact_prefix(x, y, audio[a], audio[b], detail(a), detail(b))
        check(len(y) == 300 and parts[b]["final_frame_hold_frames"] == 0 and len(audio[a]) == 2
              and len(detail(a)) == 2 and parts[a]["presentation_frames"] < len(y), "changed speech")
        pairs.append(dict(short=a, long=b, short_start=chapters[a]["start_frame"],
                          long_start=chapters[b]["start_frame"], visual_frames=len(x),
                          hold_frames=parts[a]["final_frame_hold_frames"], full_frames=len(y),
                          shared_source=x[0][0], shared_mix=sha(history.json_bytes(audio[a])),
                          shared_text=sha(history.json_bytes(detail(a))), keep_source_events=True))
    check([(x["visual_frames"], x["hold_frames"]) for x in pairs] == [(240, 29), (100, 128)], "changed spans")
    playback = measure(media, pairs)
    data = base.playlist(keep)
    summary = dict(status="HOLD_REVIEW_AND_UPLOAD", added_hold=GROUP, review_groups=len(keep),
                   first_watch_seconds=round(sum(int(x["frame_count"]) for x in keep)/30, 3),
                   first_watch_editions=dict(Counter(x["edition"] for x in keep)), held_files=len(holds),
                   held_groups=sorted({x["group"] for x in holds}), indexed_files=79,
                   eligible_files=79-len(holds), earlier_playlist_retained=True,
                   new_playlist=str(root/base.HUB/NAME), playlist_sha256=sha(data),
                   shared_movie_frames=340, held_last_frames=157, redundant_edit_frames=497,
                   proposed_frames_only=2237, chapters_before=12, units_proposed=10,
                   dirinfo_rows=len(routes), nonempty_cells=75, media_changed=False,
                   gate="Preserve all event records; verify longer versions and cross-cuts before replacement",
                   human_approved=False, upload=False)
    report = policy.outputs(summary, pins, PAIRS=pairs, PLAYBACK=playback, COVERAGE=routes,
                            HOLDS=holds, FIRST_WATCH=keep)
    return data, report


def run(root, mode):
    data, report = audit(root)
    folder = root/OUT
    hub = root/base.HUB
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, report)
        check((hub/"CURRENT_REVIEW").resolve(strict=True) == (hub/"releases"/base.RELEASE).resolve(strict=True),
              "review generation switched")
        history.save(hub, {NAME: data})
    if mode != "preflight":
        check((hub/NAME).read_bytes() == data and all((folder/k).read_bytes() == v for k, v in report.items()),
              "report drift")
        paths = [Path(x) for x in data.decode().splitlines() if not x.startswith("#")]
        check(len(paths) == len(set(paths)) == 30 and all(p.is_file() for p in paths), "invalid review links")
    print(report["SUMMARY.json"].decode(), sha(report["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("preflight", "save", "verify"), required=True)
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
