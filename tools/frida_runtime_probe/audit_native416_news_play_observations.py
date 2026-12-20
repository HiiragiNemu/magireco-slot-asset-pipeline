"""Reconcile archived news sound notifications with logged play requests, not presumed playback."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_news_terminal_pairs as terminal
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = terminal.geo, terminal.fam, terminal.stages, terminal.previous
OUT = "native416_news_play_observations_v564_20261216"
ARCHIVE = "ac7205_runtime_audio_capture_v147_20260824"
SEQUENCE = "3865D9F8CB55509883C858828B699183A8272ECF3A984722A012C0339B7B7DFF"
CAPTURE = "07AB2E8B97C483577EE53E97226CB51A92AD76574F22F6A20FDAB844B10F2C71"


def session(records, spec, index):
    items = [p for p in records if p.get("forced_event_request_id") == index]
    check(items and all(p["forced_event_label"] == spec["label"] and p["forced_event_code"] == spec["code"]
                        for p in items), "different event in session")
    opened, = [p for p in items if p["kind"] == "forced_event_context_started"]
    executed, = [p for p in items if p["kind"] == "scene_request_executed"]
    check(opened["request"] == executed["request"] and executed["request"]["official"] is True and
          executed["request"]["with_sound"] is spec["with_sound"] is False and
          opened["request"]["id"] == executed["request_id"] == index and
          opened["request"]["code_hex"] == spec["code"] and opened["request"]["label"] == spec["label"],
          "session boundary")
    return items


def verify_voice(items, voice):
    name = voice["code_name"]
    cb = [p for p in items if p["kind"] == "forced_z2d_sound_callback"]
    lookups = [p for p in items if p["kind"] == "forced_sound_code_lookup"]
    plays = [p for p in items if p["kind"] == "forced_sound_play" and p["code_name"] == name]
    check(len(cb) >= 2 and len(lookups) == len(plays) == 1, "unexpected callback or play count")
    lookup, play = lookups[0], plays[0]
    check(str(lookup["request_id"]) == voice["request_id"] and lookup["code_name"] == name
          and len({z["player"] for z in cb}) == 1 and len({z["thread_id"] for z in cb+[lookup, play]}) == 1,
          "lookup drift")
    times = []
    for z in cb:
        hook = z["callback"]
        arg, = hook["args"]
        check(hook["function_name"] == "reqSound" and hook["exec_frame"] == 0
              and hook["arg_count"] == 1 and arg["value_string"] == name, "wrong local callback")
        times.append(z["forced_event_relative_ms"])
    check(times == sorted(set(times)) and
          times[0] <= lookup["forced_event_relative_ms"] <= play["forced_event_relative_ms"] < times[1],
          "no first-cycle association")
    return times, lookup["forced_event_relative_ms"], play["forced_event_relative_ms"]


def requests(doc):
    by_name = {}
    for z in doc["audio"]:
        bus, name = z["volume_bus"], z["code_name"]
        check(bus in ("VOICE", "SE") and name not in by_name and
              z["strict_no_bgm_disposition"] == "RETAIN_VERIFIED_"+bus, "unknown or conflicting identity")
        by_name[name] = (z["request_id"], bus)
    for z in doc["strict_no_bgm_sound_bus_contract"]["excluded_occurrences"]:
        name = str(z["sound_id"])
        check(name == "551" and name not in by_name and z["request_id"] == "226"
              and z["volume_bus"] == "BGM" and z["disposition"] == "EXCLUDE_VERIFIED_BGM", "music boundary")
        by_name[name] = (z["request_id"], "BGM")
    return by_name


def build(root):
    pins = {}
    sites, = geo.readback(root, pins, clocks.OUT, terminal.V562, ["SITES.csv"])
    refs, = geo.readback(root, pins, *clocks.V440, ["INPUTS.json"])
    entries, = geo.readback(root, pins, *clocks.V320, ["EVENTS.csv"])
    info = geo.keyed([z for z in entries if z["family"] == "ac7205"], "event")
    folder = root/ARCHIVE
    seq = geo.pinned(pins, folder/"AC7205_BOUNDED_OFFICIAL_SEQUENCE.json", SEQUENCE)
    capture = folder/"AC7205_BOUNDED_OFFICIAL_SEQUENCE_CAPTURE.jsonl"
    geo.history.link(pins, capture, CAPTURE)
    log = [json.loads(s) for s in capture.read_text("utf-8-sig").splitlines() if s.strip()]
    queue = [z for z in log if z.get("event") == "sequence_request_queued"]
    started = [z for z in log if z.get("event") == "sequence_request_started"]
    records = [z["message"]["payload"] for z in log if "message" in z and
               z["message"]["payload"]["kind"] != "hooks_installed"]
    check(len(seq) == len(queue) == len(started) == 8 and
          {p["forced_event_request_id"] for p in records} == set(range(1, 9)), "archive scope")
    slots = clocks.entries(sites)
    voices = {t["event"]: t for t in sites if t["bus"] == "VOICE"}
    sessions, callbacks, plays = [], [], []
    for i, (spec, queued, start) in enumerate(zip(seq, queue, started, strict=True)):
        event = spec["label"].removesuffix("_control")
        path, = [Path(p) for p in refs if Path(p).parent.name == "events" and Path(p).stem == event]
        doc = geo.pinned(pins, path, refs[str(path)])
        check(spec["label"] == queued["label"] == start["label"] and
              spec["code"] == queued["code"] == info[event]["code"] == doc["event_code_hex"] and
              i == queued["sequence_index"] == start["sequence_index"] and doc["event"] == event,
              "wrong archive binding")
        items = session(records, spec, i+1)
        source, = [z for z in doc["audio"] if z["volume_bus"] == "VOICE"]
        times, lookup, called = verify_voice(items, source)
        t = voices[event]
        check(t["request"] == source["request_id"] and
              source["event_global_start_resolved"] and source["event_global_start_frame"]*1600 == int(t["local"]),
              "different manifest source")
        requests_by_name = requests(doc)
        logged = [p for p in items if p["kind"] == "forced_sound_play"]
        check(Counter(p["code_name"] for p in logged) == Counter(requests_by_name.keys()), "play set or count")
        for p in logged:
            request, bus = requests_by_name[p["code_name"]]
            ref = slots.get((event, request))
            check((ref is None and bus == "BGM") or (ref is not None and ref["bus"] == bus != "BGM"),
                  "bus not reconciled")
            plays.append(dict(event=event, run=i+1, request=request, bus=bus, time_ms=p["forced_event_relative_ms"],
                              local_sample=ref["local"] if ref else None, source_sha256=ref["sha256"] if ref else None,
                              excluded=bus == "BGM", audible_confirmed=False))
        for index, value in enumerate(times):
            callbacks.append(dict(run=i+1, event=event, request=t["request"], index=index, local_frame=0,
                                  context_ms=value, next_delta=times[index+1]-value if index+1 < len(times) else None,
                                  play_in_window=index == 0, shift_allowed=False))
        sessions.append(dict(run=i+1, event=event, request=t["request"], voice_sha256=t["sha256"],
                             manifest_frame=source["event_global_start_frame"], callbacks=len(times),
                             first_callback_ms=times[0], lookup_ms=lookup, voice_call_ms=called, last_callback_ms=times[-1],
                             play_minus_first=called-times[0], native_transition=False, timing_override=False))
    observed = {z["event"] for z in sessions}
    check(len(observed) == 8 and set(voices)-observed == {"ac7205_012"} and
          {clocks.DEFER, clocks.INTRO}.isdisjoint(observed) and
          len(callbacks) == 55 and Counter(z["bus"] for z in plays) == {"SE": 14, "VOICE": 8, "BGM": 2},
          "unreviewed context")
    coverage = [dict(event=e, request=t["request"], voice_sha256=t["sha256"],
                     observed_in_archive=e in observed, infer_from_pair=False)
                for e, t in sorted(voices.items())]
    summary = dict(group=1, contexts=len(sessions), callbacks=len(callbacks), logged_calls=len(plays),
                   voice_calls=len(sessions), no_new_voice_call=sum(not z["play_in_window"] for z in callbacks),
                   effects=14, excluded_bgm=2, voice_context_not_sampled="ac7205_012",
                   delay_ms_range=[f(z["play_minus_first"] for z in sessions) for f in (min, max)],
                   render_allowed=False, human_approved=False, upload=False, still_held=True,
                   scope="Recorded calls, not audibility. Child frame 0 may recur without another voice call. "
                         "Forced isolated scenes, not natural transitions. No new clock or inference to 007/012/018.")
    return stages.policy.outputs(summary, pins, RUNS=sessions, CALLBACKS=callbacks, CALLS=plays, COVERAGE=coverage)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
