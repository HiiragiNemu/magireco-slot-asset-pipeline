"""Audit already recorded requests, pending replacements and PlayStart entries.

IDs are local to one journal record. A scene window is not a causal ID;
PlayStart is not a hardware output time. No device, media or release writes.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_fifo_history as history
from .audit_final_media_history import check, sha

geo, fam, fifo = history.geo, history.fam, history.fifo
OUT = "native416_queue_receipts_v511_20261216"
V510 = "9778B236E535426AC94F8CF4128E85570AD42E1DA8EEB578B85D34BF92B52BED"
JOURNALS = "906F54625596CFAF67ADA4806F0E86072BCCDAB00E5C7BA22953B5E564BDF6CA"
FOCUS = {"ac0908_001": [(765, 2650)], "ac0908_002": [(766, 2651), (3501, 16774)],
         "ac0911_001": [(782, 2750), (8030, 26032)], "ac0911_002": [(783, 2751), (8031, 26033)],
         "ac0911_004": [(785, 2753), (8033, 26035)]}


def matches_start(e, a, chunk):
    return (e["sequence"] < a["sequence"] and e["thread_id"] != a["thread_id"] and
            e["csl_mng_pointer"] == a["csl_mng_pointer"] and
            e["sound_data_pointer"] == a["sound"]["sound_data_pointer"] and
            chunk == a["sound"]["final_sound_id_u16_at_0x02"] and
            e["request_table_entry_slot_index_u16"] == a["play_index_i32"] and
            e["request_table_row_index"] == a["causal_request_table_row_index"] and
            e["requested_sound_resource_id_i32"] == a["causal_sound_resource_id_i32"] and
            all(e[k] == a["causal_"+k] for k in ("csl_enqueue_id", "perform_invocation_id",
                                                 "play_request_call_id", "perform_order_request_id_u32")))


def classify(entries, uses):
    # A missing consumer is not by itself a cancellation.
    replaced = {}
    check(uses.keys() <= entries.keys(), "orphan PlayStart")
    for new_id, new in entries.items():
        old_id = new["replaced_pending_csl_enqueue_id"]
        if old_id is None:
            continue
        check(old_id in entries and old_id not in replaced and old_id not in uses, "replacement conflict")
        old = entries[old_id]
        check(old["sequence"] < new["sequence"] and
              all(old[k] == new[k] for k in ("csl_mng_pointer", "request_table_entry_slot_index_u16",
                                            "active_slot_pointer")), "wrong replacement")
        replaced[old_id] = new_id
    return replaced


def receipt_rows(base, perfs, entries, starts, slots):
    used = geo.keyed([a for a in starts if "causal_csl_enqueue_id" in a], "causal_csl_enqueue_id")
    replaced = classify(entries, used)
    out = []
    for key, e in entries.items():
        sid = e["requested_sound_resource_id_i32"]
        idx, chunk, slot = slots[sid]
        v = perfs[e["perform_invocation_id"]]
        check(v["sequence"] < e["sequence"] and v["thread_id"] == e["thread_id"] and
              v["order_request_id_u32"] == e["perform_order_request_id_u32"] and
              v["order"]["function_type_name"] == "PLAY" and v["order"]["player_channel_i32"]+1 == slot and
              sid == e["request_table_entry_sound_resource_id_u16"] and idx == e["request_table_row_index"] and
              slot == e["request_table_entry_slot_index_u16"] and e["request_mode_i32"] == 0 and
              not e["callback_remap_possible"] and e["request_table_valid"] and e["enqueue_committed"] and
              e["sound_data_pointer"] == e["pending_sound_data_pointer_after_request"] and
              e["pending_enqueue_key"] == f"{e['csl_mng_pointer']}:{slot}:{e['sound_data_pointer']}",
              "enqueue mismatch")
        start = used.get(key)
        check(not start or matches_start(e, start, chunk), "PlayStart mismatch")
        other = entries.get(replaced.get(key))
        out.append(dict(**base, enqueue=key, request=v["order_request_id_u32"], resource=sid, chunk=chunk,
                        slot=slot, perform_seq=v["sequence"], enqueue_seq=e["sequence"],
                        play_start_seq=start["sequence"] if start else None, replaced_by=replaced.get(key),
                        next_request=other["perform_order_request_id_u32"] if other else None,
                        next_resource=other["requested_sound_resource_id_i32"] if other else None,
                        new_start_seq=used[replaced[key]]["sequence"] if other else None,
                        outcome="START_ENTRY" if start else "REPLACED" if other else "UNRESOLVED",
                        audible=None))
    return out


def windows(base, scenes, names, perfs, starts, slots):
    out = []
    for first, last in zip(scenes, scenes[1:]):
        name = names.get(first["event_code_hex"])
        low, high = first["sequence"], last["sequence"]
        for req, sid in FOCUS.get(name, ()):
            _, chunk, slot = slots[sid]
            v, = [v for v in perfs.values() if low < v["sequence"] < high and v["order_request_id_u32"] == req]
            a, = [a for a in starts if low < a["sequence"] < high and a["play_index_i32"] == slot and
                  a["sound"]["final_sound_id_u16_at_0x02"] == chunk]
            direct = "causal_csl_enqueue_id" in a
            check(v["sequence"] < a["sequence"] and v["order"]["function_type_name"] == "PLAY" and
                  v["order"]["player_channel_i32"]+1 == slot, "bad control")
            check(not direct or v["perform_invocation_id"] == a["causal_perform_invocation_id"], "wrong cause")
            out.append(dict(**base, event=name, request=req, resource=sid, chunk=chunk, slot=slot,
                            scene_seq=low, next_scene_seq=high, perform_seq=v["sequence"],
                            start_seq=a["sequence"], scene_ms=first["source_unix_ms"],
                            perform_ms=v["source_unix_ms"], start_ms=a["source_unix_ms"],
                            basis="CHAIN_IN_WINDOW" if direct else "WINDOW_ONLY", event_causality=None,
                            device_sample=None, override=False))
    return out


def exclude_targets(events, reqs, sids, chunks):
    for v in events:
        requests = set(v.get("derived_request_ids", []))
        requests.update(v.get(k) for k in ("request_id_i32", "order_request_id_u32",
                                           "perform_order_request_id_u32", "causal_perform_order_request_id_u32"))
        if "request" in v:
            data = v["request"]
            item, = data["reqdata_rows"]
            check(not data["reqdata_truncated"] and item["delay_time_i32_at_0x0c"] == 0, "delayed or partial")
            requests.add(item["own_id_u32_at_0x48"])
        resources = {v.get(k) for k in ("requested_sound_resource_id_i32", "causal_sound_resource_id_i32",
                                        "sound_resource_id_i32", "request_table_entry_sound_resource_id_u16")}
        check(requests.isdisjoint(reqs) and resources.isdisjoint(sids) and
              v.get("sound", {}).get("final_sound_id_u16_at_0x02") not in chunks, "inspect target evidence")


def build(root):
    pins = {}
    targets, = geo.readback(root, pins, history.OUT, V510, ["EVENTS.csv"])
    events, = geo.readback(root, pins, fifo.matrix.CMD, fifo.matrix.V454, ["EVENTS.csv"])
    names = {history.event_code(z["event_key"]): z["event"] for z in events}
    check(len(names) == len(events), "duplicate event code")
    codes = {int(z["code"], 16) for z in targets}
    reqs = {int(x) for z in targets for k in ("parent_requests", "leaf_requests") for x in z[k].split("|")}
    sids = {int(x) for z in targets for x in z["resource_ids"].split("|")}
    check((len(codes), len(reqs), len(sids)) == (118, 24, 17), "watch scope")
    _, slots, _, _ = fifo.cmd.tables(root, pins)
    chunks = {slots[s][1] for s in sids}
    paths = [p for day in ("13", "14", "15", "16")
             for p in (root.parent/("runtime_recovery_202607"+day)/"evidence").glob("*/hunt_journal.jsonl")]
    logs = history.bind_set(pins, root.parent, paths, 78, JOURNALS)
    batches, chains, controls, seen, kinds = [], [], [], [], Counter()
    lines = 0
    for path in logs:
        for i, d in enumerate(map(json.loads, path.read_bytes().splitlines()), 1):
            lines += 1
            base = dict(log=path.relative_to(root.parent).as_posix(), line=i)
            obs = d.get("observed_event_codes", [])
            scenes = sorted((x for x in obs if x["kind"] == "direction_scene_request"), key=lambda x: x["sequence"])
            scene_codes = Counter(x["event_code_hex"] for x in scenes)
            check(len(obs) == 2*len(scenes) and scene_codes ==
                  Counter(x["event_code_hex"] for x in obs if x["kind"] == "ctrl_snd_req_event_code"), "scene pairs")
            seen.extend(int(x["event_code_hex"], 16) for x in scenes)
            if "sound_logic_request_trace" not in d:
                continue
            t = d["sound_logic_request_trace"]
            stream = t["events"]
            seqs = [x["sequence"] for x in stream]
            counts = Counter(x["kind"] for x in stream)
            check(t["complete"] and t["dropped_event_count"] == 0 and not t.get("probe_errors") and
                  t["retained_event_count"] == len(stream) and list(sorted(set(seqs))) == seqs and
                  counts == Counter(t["event_count_by_kind"]), "trace mismatch")
            kinds.update(counts)
            exclude_targets(stream, reqs, sids, chunks)
            perfs = geo.keyed([x for x in stream if "order_request_id_u32" in x], "perform_invocation_id")
            check(all(x["return_module_offset"] == "0x4281534" and x["perform_arg3_bool"] is False
                      for x in perfs.values()), "different dispatch")
            entries = geo.keyed([x for x in stream if "csl_enqueue_id" in x], "csl_enqueue_id")
            starts = [x for x in stream if x["kind"] == "sound_logic_csl_mng_play_start"]
            current = receipt_rows(base, perfs, entries, starts, slots)
            chains.extend(current)
            controls.extend(windows(base, scenes, names, perfs, starts, slots))
            batches.append(dict(**base, retained=len(stream), performs=len(perfs), commits=len(entries),
                                starts=len(starts), linked=sum(a["outcome"] == "START_ENTRY" for a in current),
                                errors_field_present="probe_errors" in t,
                                overflow=counts["sound_logic_bgm_upstream_trace_overflow"]))
    check((lines, len(seen), len(set(seen)), len(batches), kinds.total()) == (203, 275, 54, 21, 4477)
          and codes.isdisjoint(seen), "inspect scene history")
    totals = {k: sum(z[k] for z in batches) for k in ("performs", "commits", "starts", "linked", "overflow")}
    check(tuple(totals.values()) == (839, 112, 166, 107, 1), "different records")
    states = Counter(z["outcome"] for z in chains)
    check(states == dict(START_ENTRY=107, REPLACED=4, UNRESOLVED=1), "new queue evidence")
    check({(x["request"], x["resource"], x["next_request"], x["next_resource"], x["slot"])
           for x in chains if x["outcome"] == "REPLACED"} == {(108, 302, 109, 303, 2)}, "unexpected replacement")
    check(Counter(a["basis"] for a in controls) == dict(CHAIN_IN_WINDOW=3, WINDOW_ONLY=6), "scope")
    times = geo.keyed(controls, "request")
    gaps = {f"{a}-{b}": times[b]["start_ms"]-times[a]["start_ms"] for a, b in
            ((765, 766), (766, 3501), (782, 8030), (783, 8031), (785, 8033))}
    summary = dict(journals=len(logs), records=lines, traces=len(batches), records_in_traces=kinds.total(),
                   scene_pairs=len(seen), distinct_scene_codes=len(set(seen)), watch_events=len(codes),
                   watch_requests=len(reqs), watch_resources=len(sids), watch_chunks=len(chunks), observed_hits=0,
                   **totals, outcomes=states, unlinked_starts=totals["starts"]-totals["linked"],
                   control_entry_ms=gaps, timing_override=False, render_allowed=False, approved=False,
                   scope="Only the retained rows. One auxiliary upstream overflow. Controls are not target events. "
                         "Pending overwrite observed on another pair; no proof of a delayed tie or audible samples.")
    return fam.stages.policy.outputs(summary, pins, TRACES=batches, QUEUE=chains, STARTS=controls)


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
