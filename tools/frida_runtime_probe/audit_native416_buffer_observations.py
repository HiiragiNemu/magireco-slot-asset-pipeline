"""Audit archived input queue buffers, not microphone audio or final mixer output."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import wave

import numpy as np

from . import audit_native416_queue_receipts as receipts
from .audit_final_media_history import check, sha

geo, fam, fifo = receipts.geo, receipts.fam, receipts.fifo
ogg, history = fifo.last.clk.base.ogg, receipts.history
OUT = "native416_buffer_observations_v513_20261216"
V436 = "5A858B564396D7EEAE2DEE46958BA4D56EBA7398ECD77F237229F00A8235E84F"
ARCHIVE = "52A70819EC7546A1E11DBAB16FF95E7C71EB95356343310A9469B4D105EDE610"
DIRECTORIES = ("outer_bgm_enter_slot_capture", "slot_gameplay_input_probe",
               "slot_gameplay_input_probe_large_chunk", "slot_targeted_814_probe")
KITCHEN = {2650: 765, 2651: 766, 2652: 767, 16774: 3501, 16775: 3502}


def compare(stereo, channels, raw):
    check(channels in (1, 2) and stereo.ndim == 2 and stereo.shape[1] == 2 and len(stereo) > 0 and
          np.isfinite(stereo).all() and len(raw) == 2*channels*len(stereo), "not a complete buffer span")
    if channels == 1:
        check(np.array_equal(stereo[:, 0], stereo[:, 1]), "nonmono reference")
        ref = stereo[:, :1]*np.sqrt(2.0)
    else:
        ref = stereo
    got = np.frombuffer(raw, dtype="<i2").astype(np.float64).reshape(ref.shape)/32768.0
    delta = np.max(abs(np.clip(ref, -1, 1)-got), axis=1)
    different = np.flatnonzero(delta > 1e-4)
    start = int(different[0]) if len(different) else len(got)
    return dict(frames=len(got), prefix=start, agreement=start == len(got),
                mismatched_frames=len(different), peak_error=float(np.max(delta)),
                reference_after=float(np.max(abs(ref[start:]), initial=0)),
                buffer_after=float(np.max(abs(got[start:]), initial=0)))


def clocks(root, pins):
    index, = geo.readback(root, pins, ogg.OUT, V436, ["CLOCKS.csv"])
    chunks = {int(Path(z["path"]).stem.split("_")[-1]): z for z in index}
    check(len(chunks) == len(index) == 2406, "ambiguous clock map")
    return chunks


def source(pins, row):
    p = Path(row["path"])
    geo.history.link(pins, p, row["sha256"])
    return ogg.exact(p, row["sha256"], int(row["eos"]))


def read_session(folder, targets, slots, catalog, pins):
    path = folder/"csl_audio_queue.jsonl"
    meta, = folder.glob("*metadata.json")
    wav, = folder.glob("*.wav")
    info = json.loads(meta.read_bytes())
    # Absolute historical names refer to a retired drive. Check the entire
    # project-relative identity lexically; never open files through metadata.
    def relocated(name, expected):
        old = Path(info[name])
        return old.anchor == "A:\\" and old.parts[1:] == expected.relative_to(folder.parents[1].parent).parts

    with wave.open(str(wav), "rb") as stream:
        check(stream.getparams()[:4] == (2, 2, 48000, info["frame_count"]) and
              relocated("output_wav", wav) and relocated("source_jsonl", path), "timeline mismatch")
    codes, requests, sids, chunks = targets
    gets, calls, starts, enqueues = [], [], [], []
    for line, v in history.lines(folder/"runtime_probe.jsonl"):
        code = v.get("active_event_code")
        check(not code or int(code, 16) not in codes, "recheck event hit")
        if v.get("kind") == "request_get":
            check(v["arg0_i32"] not in requests, "recheck parent/leaf ID")
            gets.append((line, v))
    for line, raw in enumerate(path.read_bytes().splitlines(), 1):
        packet = json.loads(raw)
        v = packet.get("message", {}).get("payload", packet)
        kind = v.get("kind")
        if kind == "csl_mng_snd_req_enter":
            check(v["request_id_i32"] not in sids, "recheck resource ID")
            calls.append((line, v))
        elif kind == "csl_mng_play_start_enter":
            check(v["sound"]["sound_id_u16_at_0x2"] not in chunks, "recheck chunk")
            starts.append((line, v))
        elif kind in ("queue_enqueue_metadata", "queue_enqueue_chunk"):
            enqueues.append((line, v, packet.get("data_base64")))
    index = geo.keyed(info["chunks"], "line_number")
    check(len(starts) == len(enqueues) and len(index) == info["chunk_count"], "stream length")
    observations, examples = [], []
    for (ln, start), (line, v, text) in zip(starts, enqueues):
        k = v["sound_id_u16_at_0x2"]
        check(ln < line and start["unix_ms"] <= v["unix_ms"] and
              start["sound"]["sound_id_u16_at_0x2"] == k == v["sound"]["sound_id_u16_at_0x2"] and
              start["play_index_i32"] == v["play_start_index_i32"] and
              start["this_pointer"] == v["play_start_this_pointer"] and v["request_id_i32"] is None,
              "unmatched queue record")
        if v["kind"] == "queue_enqueue_metadata":
            check(not text and not v["dumped"] and line not in index, "metadata only")
            continue
        row = index.pop(line)
        check(row["sound_id_u16_at_0x2"] == k and v["dumped"] and text and
              v["buffer_bytes"] == row["source_byte_count"], "chunk metadata")
        if k not in catalog:
            continue
        entry = catalog[k]
        sid = int(Path(entry["path"]).stem.split("_")[1])
        _, chunk, slot = slots[sid]
        check((k, v["play_start_index_i32"]) == (chunk, slot), "wrong bank or slot")
        raw = base64.b64decode(text, validate=True)
        check(len(raw) == v["buffer_bytes"], "short attachment")
        stats = compare(source(pins, entry), int(entry["channels"]), raw)
        observations.append(dict(session=folder.name, start_line=ln, queue_line=line, resource=sid, slot=slot,
                                 chunk=k, buffer_sha256=sha(raw), source_sha256=entry["sha256"],
                                 channels=entry["channels"], **stats, final_output=False))
        if sid in KITCHEN:
            q = KITCHEN[sid]
            at = start["unix_ms"]
            (ci, c), = [(i, o) for i, o in calls if o["request_id_i32"] == sid and i < ln and
                        0 <= at-o["unix_ms"] <= 50]
            (gi, g), = [(i, o) for i, o in gets if o["arg0_i32"] == q and
                        0 <= at-o["unix_ms"] <= 50 and o["unix_ms"] <= c["unix_ms"]]
            examples.append(dict(session=folder.name, request=q, resource=sid, chunk=k, context=g["active_event_code"],
                                 get_line=gi, resource_line=ci, start_line=ln, queue_line=line, get_ms=g["unix_ms"],
                                 resource_ms=c["unix_ms"], start_ms=at, queue_ms=v["unix_ms"], prefix=stats["prefix"],
                                 frames=stats["frames"], basis="UNIQUE_IN_50MS_NOT_CAUSAL", exact_output_ms=None))
    check(not index, "missing chunk")
    return dict(session=folder.name, request_get=len(gets), resource_calls=len(calls), starts=len(starts),
                chunks=info["chunk_count"], timeline_frames=info["frame_count"], comparisons=len(observations),
                device_recording=False), observations, examples


def build(root):
    pins = {}
    catalog = clocks(root, pins)
    target, = geo.readback(root, pins, history.OUT, receipts.V510, ["EVENTS.csv"])
    _, slots, _, _ = fifo.cmd.tables(root, pins)
    codes = {int(z["code"], 16) for z in target}
    reqs = {int(x) for z in target for k in ("parent_requests", "leaf_requests") for x in z[k].split("|")}
    sids = {int(x) for z in target for x in z["resource_ids"].split("|")}
    targets = (codes, reqs, sids, {slots[s][1] for s in sids})
    folders = [root/"runtime_av_repair_20260627"/(d+"_20260628") for d in DIRECTORIES]
    files = [p for d in folders for p in d.iterdir() if p.name in ("csl_audio_queue.jsonl", "runtime_probe.jsonl")
             or p.suffix == ".wav" or p.name.endswith("metadata.json")]
    history.bind_set(pins, root, files, 16, ARCHIVE)
    sessions, checks, controls = [], [], []
    for folder in folders:
        result, rows, examples = read_session(folder, targets, slots, catalog, pins)
        sessions.append(result)
        checks.extend(rows)
        controls.extend(examples)
    totals = {k: sum(z[k] for z in sessions) for k in ("request_get", "resource_calls", "starts", "chunks")}
    check(tuple(totals.values()) == (139, 99, 88, 87), "different records")
    distinct = len({z["chunk"] for z in checks})
    check(len(checks) == 19 and distinct == 16 and
          sum(z["agreement"] for z in checks) == 5, "different source matches")
    check(Counter(z["request"] for z in controls) == {765: 2, 766: 1, 767: 1, 3501: 1, 3502: 1},
          "different kitchen scope")
    summary = dict(**totals, matched_records=len(checks), distinct_chunks=distinct, agree_to_floor=5, divergent=14,
                   unexamined=totals["chunks"]-len(checks), metadata_only=1, watch_hits=0, timing_override=False,
                   render_allowed=False, approved=False, scope="Four archived sessions only. "
                   "Queue bytes on entry, not final output. Different prefixes do not prove a stop or silence.")
    return fam.stages.policy.outputs(summary, pins, SESSIONS=sessions, BUFFERS=checks, KITCHEN=controls)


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
