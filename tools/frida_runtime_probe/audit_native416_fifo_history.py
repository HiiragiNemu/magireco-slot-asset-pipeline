"""Join the four recorded result calls to v509. Classify table lookups separately.

All operations are on historical files. A SoundMng::play entry is neither a
return code nor a mixer/queue observation. No device or renderer is used.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import subprocess

from . import audit_native416_fifo_review as review
from .audit_final_media_history import check, sha

fifo, geo, fam = review.fifo, review.geo, review.fam
OUT = "native416_fifo_history_v510_20261216"
V509 = "ABB6B1DDF4F34B4A1D367C2FAF3BC42114C8B451F64C535EC9110B980DA83247"
V287 = "44A2F156553C75B69DBA911927D22B49A45DE20E847733B16478E33B1640C3ED"
CAPTURE = "F3566E5409A1F2969A9D3D894856C5AFC7519DE5AA6CF8073089D447A27C07FC"
EARLY = "E55BBAA3D4E32B4654D0AD16537D200A823B184BC5F17CD17BDA5F4664A6D0E9"
SCREENS = "6CAA69E937ACE9591D6F4C4270B3E84101C4081797CE39C85FC862FA03E30A8C"
ROOTS = ("runtime_probe", "runtime_sequence_20260613", "runtime_sequence_20260618",
         "runtime_sequence_20260619", "runtime_sequence_20260619_next", "runtime_validation_20260613")
SCENES = {"464": "SHUTTER_HATTEN", "465": "SHUTTER_ZENCHOU", "466": "SHUTTER_CZ", "467": "SHUTTER_WIN"}


def bind_set(pins, base, paths, count, expected):
    ordered = sorted(paths)
    check(len(set(ordered)) == len(ordered) == count, "archive membership drift")
    body = "".join(geo.history.link(pins, f)+"  "+f.relative_to(base).as_posix()+"\n" for f in ordered)
    check(sha(body.encode()) == expected, "different archive contents or paths")
    return ordered


def lines(path):
    with path.open("rb") as stream:
        for i, line in enumerate(stream, 1):
            doc = json.loads(line)
            yield i, doc.get("message", {}).get("payload", doc.get("payload", doc))


def event_code(key):
    check(len(key) == 8 and key.isascii(), "invalid event code")
    return f"0x{int.from_bytes(key.encode(), 'little'):016x}"


def event_object(event, obj, parts):
    key, name = event["event_key"], event["event"]
    anim, = obj["animations"]
    ordered = [v for v in parts if v["command_index"] == "0"]
    expected = [int.from_bytes(bytes.fromhex(v["hash_le_hex"]), "little") for v in ordered]
    sounds = obj["sounds"]
    check(obj["exists"] and obj["code_hex"] == event_code(key) and obj["anim_count"] == 1
          and anim["group_name"] == event["dispatcher"] and anim["scenes"][0] == name
          and obj["sound_count"] == int(event["sound_count"]) == len(sounds)
          and [(z["index"], int(z["hash_code_hex"], 16)) for z in sounds] == list(enumerate(expected))
          and [int(z["sound_order"]) for z in ordered] == list(range(len(sounds))),
          "different event object, parent list or order")
    if ordered[-1]["request"] in SCENES:
        check(anim["scenes"] == [name, SCENES[ordered[-1]["request"]]], "wrong outcome")
    return "|".join(f"{h:016X}" for h in expected)


def audio_id(text):
    match = re.match(r"^([0-9]+)(?:$|[ _])", text)
    check(match is not None, "unknown sound label")
    return int(match.group(1))


def link_calls(plays, commands, origin, addr):
    """Compare every occurrence, including music calls excluded from the delivered track."""
    expected = sorted((x for x in commands if x["operation"] == "PLAY"), key=lambda x: int(x["delay_ms"]))
    check(len(plays) == len(expected) and len({v["thread_id"] for _, v in plays}) == 1,
          "extra, missing or unordered sound calls")
    output = []
    delta = plays[0][1]["forced_event_relative_ms"]
    for (line, p), c in zip(plays, expected, strict=True):
        check((p["forced_event_code"], p["forced_event_label"], p["forced_event_request_id"]) ==
              (origin["forced_event_code"], origin["forced_event_label"], origin["forced_event_request_id"])
              and p["address"] == addr and p["arg2_i32"] == p["arg3_i32"] == 0
              and audio_id(p["code_name"]) == int(c["sound_id"])
              and abs(p["unix_ms"]-origin["unix_ms"]-p["forced_event_relative_ms"]) <= 1,
              "wrong sound, event, clock, flags or function")
        output.append(dict(event=c["event"], line=line, parent=c["request"], command=c["command_index"],
                           leaf=c["ref20"], sound_id=c["sound_id"], bus=c["bus"],
                           table_ms=int(c["delay_ms"]), context_ms=p["forced_event_relative_ms"],
                           delta_from_first_call_ms=p["forced_event_relative_ms"]-delta,
                           accepted=None, started=None, audible=None, render=False))
    check(output[0]["delta_from_first_call_ms"] == 0 and
          all(a["context_ms"] < b["context_ms"] for a, b in zip(output, output[1:])), "bad call clock")
    return output


def official_capture(root, pins, events, by_event, sites):
    folder = root/"runtime_ac0911_missing_endpoints_audio_v153_20260824"
    path = folder/"AC0911_MISSING_ENDPOINTS_CAPTURE.jsonl"
    order = folder/"AC0911_MISSING_ENDPOINTS_SEQUENCE.json"
    gates = folder/"CAPTURE_PREFLIGHT_AND_POSTCHECK.json"
    auth = root/"ac0911_exhaustive_native416_authority_v156r1_20260824/AC0911_EXHAUSTIVE_NATIVE416_AUTHORITY.json"
    bind_set(pins, root, [path, order, gates, auth], 4, CAPTURE)
    gate, proof, requests = [json.loads(p.read_bytes()) for p in (gates, auth, order)]
    ref = proof["authority_inputs"]["runtime_audio"]
    check(Path(ref["path"]) == path and ref["size_bytes"] == path.stat().st_size and gate["host_exit_status"] == 0
          and gate["sequence_count"] == len(requests) == 5 and gate["crash_buffer_unchanged"], "wrong capture")
    raw = list(lines(path))
    head, tail = raw[0][1], raw[-1][1]
    status = head["status"]
    binding = status["module_resolution"]
    anchor, = [v for v in sites if v["role"] == "play" and v["module"] == "GameProc"]
    candidate, = binding["candidates"]
    addr = head["sound_play_bytes_address"]
    check(head["kind"] == "hooks_installed" and status["event_count"] == 9732 and candidate["matched"]
          and binding["matched_count"] == binding["candidate_count"] == 1
          and binding["elf_sha256"] == anchor["sha256"] and candidate["module_base"] == status["module_base"]
          and int(status["module_base"], 16)+int(anchor["start"], 16) == int(addr, 16)
          and len(candidate["anchors"]) == 5 and all(z["matched"] and z["expected_hex"] == z["actual_hex"]
                                                     for z in candidate["anchors"])
          and any(z["symbol"] == "_ZN8SoundMng4playEPhii" and z["offset"] == anchor["start"]
                  for z in candidate["anchors"]), "unsupported playback entry")
    check(tail["event"] == "result" and tail["result"]["final_status"]["module_base"] == status["module_base"]
          and tail["result"]["sequence"] == [dict(index=i, label=v["label"], code=v["code"],
                                                  delay_after=v["delay_after"]) for i, v in enumerate(requests)]
          and len(raw) == 349 and not any(v.get("kind") == "forced_event_sound_request_sent" for _, v in raw),
          "sequence completion drift")
    calls, objects = [], {}
    for idx, setup in enumerate(requests):
        name, code = setup["label"], setup["code"]
        qline, q = next((i, v) for i, v in raw if v.get("event") == "sequence_request_queued"
                        and v["sequence_index"] == idx)
        req = q["result"]["request"]
        context = [(i, v) for i, v in raw if v.get("forced_event_request_id") == req["id"]]
        entries = [(i, v) for i, v in context if v["kind"] == "forced_sound_play"]
        start, origin = context[0]
        (exec_line, run), = [(i, v) for i, v in context if v["kind"] == "scene_request_executed"]
        check(name == req["label"] == q["label"] == origin["forced_event_label"] and req["official"]
              and req["id"] == idx+1 and code == q["code"] == req["code_hex"] == origin["forced_event_code"]
              and setup["with_sound"] is req["with_sound"] is False and q["result"]["accepted"]
              and qline < start < exec_line < entries[0][0] and origin["kind"] == "forced_event_context_started"
              and run["request"] == origin["request"] == req and run["execution_source"] == "CScnSlot::Calc"
              and run["thread_id"] == origin["thread_id"] != entries[0][1]["thread_id"], "bad event context")
        objects[name] = event_object(events[name], q["result"]["event"], by_event[name])
        calls.extend(link_calls(entries, by_event[name], origin, addr))
    check([z["line"] for z in calls] == [i for i, v in raw if v.get("kind") == "forced_sound_play"]
          and len(calls) == 16 and Counter(z["bus"] for z in calls) == {"SE": 13, "BGM": 3},
          "unmapped call or bus")
    return calls, objects


def historical(root, pins, events, by_event, targets, reqs, sounds):
    logs = bind_set(pins, root, [p for d in ROOTS for p in (root/d).rglob("*.jsonl")], 263, EARLY)
    screens = bind_set(pins, root, [p for d in ROOTS for p in (root/d).rglob("*.mp4")], 7, SCREENS)
    catalog = {}
    for stem, field in (("event_info_full", "rows"), ("gboss_event_codes_full", "events")):
        result = list(lines(root/"runtime_probe"/(stem+".jsonl")))[-1][1]["result"][field]
        check(len(result) == 9732, "wrong registry size")
        catalog[field] = geo.keyed([z for z in result if z["code_hex"] in targets], "code_hex")
        check(set(catalog[field]) == set(targets), "incomplete registry")
    for code, name in targets.items():
        row, state, ev = catalog["rows"][code], catalog["events"][code], events[name]
        check((row["index"], row["base_name"], row["scene_name"], state["anim_count"], state["sound_count"])
              == (int(ev["event_info"]), ev["dispatcher"], name, 1, int(ev["sound_count"])), "wrong registry")
    video = []
    for path in screens:
        args = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(path)]
        info = subprocess.run(args, capture_output=True, check=True, timeout=30)
        streams = [s["codec_type"] for s in json.loads(info.stdout)["streams"]]
        check(not info.stderr and streams.count("video") == 1 and "audio" not in streams, "recheck device audio")
        video.append(dict(path=str(path), sha256=pins[str(path)], streams="|".join(streams), audio=False))
    objects, unrelated, count = {}, [], Counter()
    for path in logs:
        for i, z in lines(path):
            kind = z.get("kind", z.get("event"))
            count[kind] += 1
            if kind == "result" and isinstance(z["result"], dict):
                obj = z["result"]
                name = targets.get(obj.get("code_hex"))
                if name:
                    check(name.startswith("ac0908_") and path.stem == name and i == 3 and name not in objects,
                          "new event object")
                    objects[name] = event_object(events[name], obj, by_event[name])
            if kind in ("request_get", "sound_system_get_request"):
                check(z["arg0_i32"] not in reqs, "new request trace")
            check(not any(z.get(k) in targets for k in ("active_event_code", "forced_event_code",
                                                        "event_code_hex")), "new context")
            sid = None
            if kind in ("sound_mng_play_request", "sound_mng_wrap_request"):
                sid = z["arg0_i32"]
            if kind in ("forced_sound_play", "sound_mng_play_bytes"):
                sid = audio_id(z["code_name"] if kind == "forced_sound_play" else z["text_utf8"])
            if sid in sounds:
                # The same resource occurs outside the shutter. Require independent context, not a title guess.
                if kind == "forced_sound_play":
                    event, = [v for v in ("ac0911_011", "ac0912_104")
                              if event_code(events[v]["event_key"]) == z["forced_event_code"]]
                else:
                    check(path.relative_to(root).as_posix() ==
                          "runtime_probe/capture_ac0911_011_v1/ac0911_011__runtime.jsonl", "unknown call")
                    event = "ac0911_011"
                parent, = [v["request"] for v in by_event[event] if v["sound_id"] == str(sid)]
                check(int(parent) not in reqs, "different request scope")
                unrelated.append(dict(path=str(path.relative_to(root)), line=i, kind=kind, event=event,
                                      parent=parent, sound_id=sid, target_witness=False))
    check(sum(count.values()) == 6797 and len(objects) == 7 and len(unrelated) == 6 and
          count["forced_sound_play"] == 121, "recheck early captures")
    return objects, unrelated, video


def scope_rows(batches, scope):
    """The event catalog predates the cat hold; it is not an admission list."""
    out = []
    for z in batches:
        now = scope[z["family"]]["status"]
        if now != z["status"]:
            check((z["family"], z["status"], now) == ("ac1101", "FIRST_WATCH", "HOLD"),
                  "unreviewed admission change")
        out.append(dict(family=z["family"], event=z["event"], slot=z["slot"], tick=z["tick"],
                        kind=z["kind"], catalog_status=z["status"], current_status=now,
                        admission_changed=now != z["status"], render=False, approved=False))
    return out


def build(root):
    pins = {}
    events, ops = geo.readback(root, pins, fifo.matrix.CMD, fifo.matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    sites, batches, selected = geo.readback(root, pins, fifo.OUT, review.V508,
                                            ["REGIONS.csv", "BATCHES.csv", "SHUTTERS.csv"])
    given, ties = geo.readback(root, pins, review.OUT, V509, ["RESULTS.csv", "TIES.csv"])
    source, = geo.readback(root, pins, "native416_shutter_event_map_v287_20261212", V287, ["EVENT_MAP.csv"])
    states, = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["FAMILY_SCOPE.csv"])
    scope = geo.keyed(states, "family")
    current = scope_rows(batches, scope)
    check(len(current) == 185 and sum(x["admission_changed"] for x in current) == 3 and
          sum(x["current_status"] == "FIRST_WATCH" for x in current) == 3, "unexpected scope")
    index = geo.keyed(events, "event")
    by_event = defaultdict(list)
    for z in ops:
        by_event[z["event"]].append(z)
    full, limited = geo.keyed(source, "event"), geo.keyed(selected, "event")
    check(len(full) == 109 and len(limited) == 101 and
          {e for e, v in full.items() if v["parent"] in SCENES} == set(limited), "missing auxiliary shutter")
    for name, row in full.items():
        check(index[name]["event_key"] == row["event_key"] and
              [z["sound_id"] for z in by_event[name] if z["request"] == row["parent"]
               and z["operation"] == "PLAY" and z["bus"] == "SE"] == ["1035", "1036", row["channel_3_se"]],
              "shutter membership drift")
    chosen = [z for z in ties if z["family"] == "ac5102"]
    linked = {z["event"] for z in chosen}
    code_map = {event_code(index[e]["event_key"]): e for e in set(full) | linked}
    checks = {(z["event"], z["slot"]) for z in chosen}
    parts = [z for z in ops if z["operation"] == "PLAY" and z["bus"] == "SE" and
             ((z["event"] in full and z["request"] == full[z["event"]]["parent"])
              or (z["event"], z["nominal_slots_1"]) in checks)]
    reqs = {int(z[key]) for z in parts for key in ("request", "ref20")}
    sounds = {int(z["sound_id"]) for z in parts}
    check((len(code_map), len(linked), len(checks), len(parts), len(reqs), len(sounds)) ==
          (118, 9, 10, 347, 24, 17), "watchlist drift")
    calls, named = official_capture(root, pins, index, by_event, sites)
    old, unrelated, video = historical(root, pins, index, by_event, code_map, reqs, sounds)
    objects = {**old, **named}
    chapters = {name: z for z in given for name in z["source_events"].split("|")}
    check(set(chapters) == set(objects)-{"ac0911_007"} and len(chapters) == 11, "missing editorial mapping")
    out = []
    for code, name in sorted(code_map.items(), key=lambda item: item[1]):
        family = index[name]["family"]
        commands = [z for z in parts if z["event"] == name]
        play = [z for z in calls if z["event"] == name and z["bus"] == "SE"]
        chapter = chapters.get(name)
        if play:
            check(len(play) == 3 and play[1]["leaf"] == chapter["result"] and
                  play[1]["parent"] == chapter["parent"], "play vs chapter mismatch")
        out.append(dict(family=family, event=name, code=code, status=scope[family]["status"],
                        parent_requests="|".join(dict.fromkeys(z["request"] for z in commands)),
                        leaf_requests="|".join(z["ref20"] for z in commands),
                        resource_ids="|".join(z["sound_id"] for z in commands), event_registry=True,
                        object_hashes=objects.get(name), group=chapter["group"] if chapter else None,
                        representative=chapter["representative"] if chapter else None,
                        evidence="PLAY_ENTRY" if play else "OBJECT_ONLY" if name in old else "REGISTRY_ONLY",
                        play_entry_lines="|".join(str(z["line"]) for z in play),
                        result_after_close_ms=play[1]["delta_from_first_call_ms"] if play else None,
                        open_after_result_ms=play[2]["context_ms"]-play[1]["context_ms"] if play else None,
                        exact_stop_sample=None, device_audible=None, approved=False))
    counts = dict(Counter(z["evidence"] for z in out))
    check(counts == {"PLAY_ENTRY": 4, "OBJECT_ONLY": 7, "REGISTRY_ONLY": 107}, "new evidence")
    summary = dict(events=len(out), shutter_events=len(source), ac5102_events=len(linked), evidence=counts,
                   calls=len(calls), early_logs=263, silent_screen_files=len(video), other_parent_rows=len(unrelated),
                   held_cat_batches=3, exact_device_samples=None, render_allowed=False, human_approved=False,
                   upload=False, scope="Historical table, event object and call-site evidence only. "
                                       "No proof of real device output, STOP, voice consumption or mix. "
                                       "Current status from v483, not the old event catalog.")
    return fam.stages.policy.outputs(summary, pins, EVENTS=out, CALLS=calls, OTHER_PARENTS=unrelated,
                                     SCREENS=video, CURRENT_BATCHES=current)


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
