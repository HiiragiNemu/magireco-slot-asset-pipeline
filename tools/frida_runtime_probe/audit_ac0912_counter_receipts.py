"""Locate real counter observations, if any, in the two pinned historical cohorts.

Event registration and a nearby scene are not playback evidence. Never assign
a generic STOP operation to a specific button on timing proximity alone.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_ac0912_counter_choices as link
from . import audit_native416_queue_receipts as journal
from .audit_final_media_history import check, sha

geo, fam, stages, hist = link.geo, link.fam, link.stages, journal.history
OUT = "ac0912_counter_receipts_v530_20261216"
V511 = "39E65869DD056C8044E7B705A239EEC36A82949883BE4874C8C93407EDE2C96D"
STEPS = ("code_name_to_request_id", "zg_snd_req_id", "request_ctrl_get_request",
         "request_ctrl_set_request_list", "player_perform_request")
DEFERRED = {f"ac0912_{x}" for x in range(187, 192)}


def index(root, events):
    event_info = list(hist.lines(root/"runtime_probe/event_info_full.jsonl"))[-1][1]["result"]["rows"]
    runtime = list(hist.lines(root/"runtime_probe/gboss_event_codes_full.jsonl"))[-1][1]["result"]["events"]
    members = {hist.event_code(z["event_key"]): z for z in events if z["family"] == "ac0912"}
    names = geo.keyed(event_info, "code_hex")
    objects = geo.keyed(runtime, "code_hex")
    check(len(members) == 191 and len(names) == len(objects) == 9732, "registry size")
    result = []
    for code, row in members.items():
        name = row["event"]
        ref, state = names[code], objects[code]
        check((ref["index"], ref["base_name"], ref["scene_name"], state["anim_count"], state["sound_count"])
              == (int(row["event_info"]), "ac0912", name, 1, int(row["sound_count"])), "event registry drift")
        if name in DEFERRED:
            check(not any(state[k] for k in ("sound_count", "lamp_count", "control_count")), "auxiliary entry")
        result.append(dict(event=name, code=code, event_info=ref["index"], direct_sound_count=state["sound_count"],
                           deferred=name in DEFERRED, evidence="REGISTRATION_NOT_PLAYBACK"))
    check(sum(z["direct_sound_count"] for z in result) == 274 and
          {z["event"] for z in result if z["deferred"]} == DEFERRED, "wrong family")
    return result, {k: v["scene_name"] for k, v in names.items()}


def early_cases(root, logs, codes, requests, sids):
    result, total = [], 0
    for path in logs:
        for i, z in hist.lines(path):
            total += 1
            kind = z.get("kind", z.get("event"))
            if kind == "result" and isinstance(z["result"], dict):
                check(z["result"].get("code_hex") not in codes, "event object to review")
            if kind in ("request_get", "sound_system_get_request"):
                check(z["arg0_i32"] not in requests, "new request witness")
            if kind in ("sound_mng_play_request", "sound_mng_wrap_request"):
                check(z["arg0_i32"] not in sids, "new resource witness")
            sid = None
            if kind in ("forced_sound_play", "forced_sound_code_lookup", "sound_mng_play_bytes"):
                sid = hist.audio_id(z["text_utf8"] if kind == "sound_mng_play_bytes" else z["code_name"])
                check(sid not in sids, "new playback witness")
            check(not any(z.get(k) in codes for k in ("active_event_code", "event_code_hex")), "new context")
            if z.get("forced_event_code") in codes:
                name = codes[z["forced_event_code"]]
                check(name == "ac0912_104", "new guide context")
                if kind == "forced_sound_code_lookup":
                    check((sid, z["request_id"]) == (26444, 8244), "different voice lookup")
                result.append(dict(trace=path.relative_to(root).as_posix(), line=i, event=name,
                                   operation=kind, code=sid, request_lookup=z.get("request_id"),
                                   counter_witness=False))
    check(total == 6797 and len(result) == 41 and len({u["trace"] for u in result}) == 2 and
          Counter(z["code"] for z in result if z["operation"] == "forced_sound_play") ==
          {2804: 2, 2803: 2, 1002: 2, 26444: 2} and sum(z["request_lookup"] == 8244 for z in result) == 2,
          "review archived contexts")
    return result


def stop_identity(order):
    check((order["function_type_name"], order["function_type_u32_at_0x50"], order["player_channel_i32"],
           order["raw_u32_at_0x28"]) == ("STOP", 2, 9, 100), "wrong stop")


def stop_group(hits):
    check(tuple(z["kind"] for z in hits) == tuple("sound_logic_"+step for step in STEPS), "receipt shape")
    head, req, get, put, done = hits
    check(len({z["thread_id"] for z in hits}) == 1 and len({z["context_id"] for z in hits[:4]}) == 1 and
          all(z["sequence"] == head["sequence"]+i and z["request_id_i32"] == 100
              for i, z in enumerate(hits[:4])) and done["sequence"] > put["sequence"] and
          head["code_string"] == req["context_code"] == get["context_code"] == put["context_code"]
          == done["order_code"] == "295" and done["order_request_id_u32"] == 100 and
          put["derived_request_ids"] == [100] and get["get_request_success_i32"] == 1, "wrong request group")
    for record in (get, put):
        item, = record["request"]["reqdata_rows"]
        check(item["own_id_u32_at_0x48"] == 100 and item["function_type_name"] == "STOP" and
              item["channel_hex_at_0x00"] == "0x9" and item["delay_time_i32_at_0x0c"] == 0, "STOP fields")
    stop_identity(done["order"])


def retained(base, logs, names, targets, watch, reqs, sids, chunks):
    result, seen = [], set()
    lines = scenes = traces = 0
    for path in logs:
        for line, item in enumerate(map(json.loads, path.read_bytes().splitlines()), 1):
            lines += 1
            observed = item.get("observed_event_codes", [])
            frame = sorted((v for v in observed if v["kind"] == "direction_scene_request"),
                           key=lambda v: v["sequence"])
            scenes += len(frame)
            check(len(observed) == 2*len(frame) and not any(v["event_code_hex"] in targets for v in observed),
                  "review new ac0912 observations")
            if "sound_logic_request_trace" not in item:
                continue
            trace = item["sound_logic_request_trace"]
            events = trace["events"]
            key = path.relative_to(base).as_posix(), str(line)
            check(key not in seen and trace["complete"] and not trace["dropped_event_count"] and
                  len(events) == int(watch[key]["retained"]) == trace["retained_event_count"], "trace shape")
            seen.add(key)
            traces += len(events)
            journal.exclude_targets(events, reqs-{100}, sids, chunks)
            hits = [z for z in events if 100 in (z.get("request_id_i32"), z.get("order_request_id_u32"))]
            journal.exclude_targets([z for z in events if z not in hits], {100}, set(), set())
            if not hits:
                continue
            stop_group(hits)
            prior = [v for v in frame if v["sequence"] < hits[0]["sequence"]]
            check(bool(prior), "no preceding scene")
            result.append(dict(trace=key[0], line=line, preceding_scene=names[prior[-1]["event_code_hex"]],
                               lookup_seq=hits[0]["sequence"], perform_seq=hits[-1]["sequence"],
                               request=100, code=295, operation="STOP", slot=10, ac0912_attribution=False,
                               device_sample=None, playback_confirmed=False))
    check((lines, scenes, traces, len(seen), len(result)) == (203, 275, 4477, 21, 15)
          and seen == set(watch), "coverage change")
    return result


def build(root):
    pins = {}
    events, = geo.readback(root, pins, journal.fifo.matrix.CMD, journal.fifo.matrix.V454, ["EVENTS.csv"])
    sources, = geo.readback(root, pins, link.counter.OUT, link.devices.V524, ["SOUNDS.csv"])
    traces, = geo.readback(root, pins, journal.OUT, V511, ["TRACES.csv"])
    watch = {(z["log"], z["line"]): z for z in traces}
    check(len(watch) == 21 and sum(int(z["overflow"]) for z in traces) == 1, "trace coverage")
    early = hist.bind_set(pins, root, [p for d in hist.ROOTS for p in (root/d).rglob("*.jsonl")],
                          263, hist.EARLY)
    paths = [p for d in ("13", "14", "15", "16")
             for p in (root.parent/("runtime_recovery_202607"+d)/"evidence").glob("*/hunt_journal.jsonl")]
    logs = hist.bind_set(pins, root.parent, paths, 78, journal.JOURNALS)
    registry, names = index(root, events)
    codes = {z["code"]: z["event"] for z in registry}
    reqs = {int(z["request"]) for z in sources}
    sids = {int(z["code"]) for z in sources if z["command"] == "PLAY"}
    _, slots, _, _ = journal.fifo.cmd.tables(root, pins)
    chunks = {slots[s][1] for s in sids}
    check(reqs == {100, 104, 444, 445, 446, 447, 448, 8295} and sids == {1049, 1050, 1051, 1052, 1053, 26495}
          and chunks == {411, 412, 413, 414, 415, 6693}, "sound scope")
    contexts = early_cases(root, early, codes, reqs, sids)
    stops = retained(root.parent, logs, names, codes, watch, reqs, sids, chunks)
    summary = dict(registered=len(registry), dynamic_auxiliaries=len(DEFERRED), early_logs=len(early),
                   control="ac0912_104", control_lookup=8244, journals=len(logs), traces=len(traces),
                   retained_events=4477, upstream_overflow=1, stop_100_records=len(stops),
                   stop_100_prior_scene_counts=dict(Counter(z["preceding_scene"] for z in stops)),
                   counter_observations=0, voice_8295_observed=False, render_allowed=False, human_approved=False,
                   scope="Two pinned cohorts, selected recorded fields only. An earlier scene is not a cause. "
                         "No proof of silence, device samples, displayed values or counter timing.", upload=False)
    return stages.policy.outputs(summary, pins, REGISTRY=registry, EARLY_CONTROL=contexts, STOP_CONTROL=stops)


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
