"""Bind all retained audio input buffers to their own packed sources, without inferring stops."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from . import audit_native416_buffer_observations as old
from . import audit_native416_review_audio_equivalence as audio
from .audit_final_media_history import check, sha

geo, fam, bank, hist = old.geo, old.fam, audio.bank, old.history
OUT = "native416_retained_queue_scope_v600_20261216"
V511 = "39E65869DD056C8044E7B705A239EEC36A82949883BE4874C8C93407EDE2C96D"
V513 = "C00538CDFE714673337C9FBB1B4FF11F8EDA1E61B048D5119A4984B92ED20937"
WATCH = {"ac0401_021": 4242, "ac4911_003": 2760, "ac7211_018": 3284, "ac6002_016": 2132,
         "ac2202_001": 8056, "ac2202_002": 8057, "ac2202_003": 8058,
         **{f"ac4920_{i:03d}": 2009 for i in range(7, 17)}}


def sources(root, pins):
    prior, = geo.readback(root, pins, *bank.V269, ["PACKAGE_AUDIO_AUDIT.json"])
    apk, slots, _, _ = bank.cmd.tables(root, pins)
    check(Path(prior["apk"]) == apk, "different archive")
    with ZipFile(apk) as arc:
        data = {n: arc.read("assets/"+n) for n in ("sound_id.dat", "ogg_add.bin")}
        check(all(sha(v) == bank.pkg.SOUND_ASSETS[k] for k, v in data.items()), "bad sound table")
        idx = bank.pkg.identities(data["sound_id.dat"])
        ogg = bank.bind_ogg(arc, prior, idx, slots, data["ogg_add.bin"])
        first = bank.pkg.offsets(data["ogg_add.bin"], len(idx)+1, arc.getinfo("assets/ogg.bin").file_size)[1]
        with arc.open("assets/ogg.bin") as f:
            unnamed = bank.pkg.ogg_samples(f.read(first))
    by_key = {v["ogg_index"]: dict(v, resource=k) for k, v in ogg.items()}
    check(set(by_key) == set(range(1, 9952)) and len({z["digest"] for z in ogg.values()}) == 9951,
          "sound identity changed")
    return apk, by_key, slots, unnamed


def watch(root, pins, slots, table):
    from .audit_native416_revival_clocks import V445
    sites, = geo.readback(root, pins, *V445, ["AUDIO_SITES.csv"])
    events, = geo.readback(root, pins, *bank.cat.clocks.V320, ["EVENTS.csv"])
    by_event = geo.keyed(events, "event")
    selected = []
    for event, req in WATCH.items():
        z, = [v for v in sites if v["event"] == event and v["request"] == str(req)]
        sid = int(z["sound_id"])
        _, chunk, slot = slots[sid]
        leaf = table[chunk]
        code = hist.event_code(by_event[event]["key"])
        check(leaf["digest"] == z["sha256"] and leaf["samples"] == int(z["samples"])
              and code == by_event[event]["code"], "target identity")
        selected.append(dict(event=event, code=code, request=req, resource=sid, chunk=chunk,
                             slot=slot, digest=leaf["digest"], clock=z["clock"], override=False))
    return selected


def scan(root, pins, targets):
    """Use only the exact archive memberships of v510, v511 and v513."""
    codes = {z["code"] for z in targets}
    reqs = {z["request"] for z in targets} | {2010, 2134, 98, 102}
    resources = {z["resource"] for z in targets}
    chunks = {z["chunk"] for z in targets}
    early, = geo.readback(root, pins, hist.OUT, old.receipts.V510, ["INPUTS.json"])
    journals, = geo.readback(root, pins, old.receipts.OUT, V511, ["INPUTS.json"])
    recordings, prev = geo.readback(root, pins, old.OUT, V513, ["INPUTS.json", "BUFFERS.csv"])
    logs = [Path(p) for p in early if Path(p).suffix == ".jsonl" and
            any(Path(p).is_relative_to(root/d) for d in hist.ROOTS)]
    hist.bind_set(pins, root, logs, 263, hist.EARLY)
    cohort = [Path(k) for k in journals if Path(k).name == "hunt_journal.jsonl"]
    hist.bind_set(pins, root.parent, cohort, 78, old.receipts.JOURNALS)
    dirs = [root/"runtime_av_repair_20260627"/(d+"_20260628") for d in old.DIRECTORIES]
    files = [Path(k) for k in recordings if Path(k).parent in dirs]
    hist.bind_set(pins, root, files, 16, old.ARCHIVE)
    tally = Counter()
    for path in logs+[d/"runtime_probe.jsonl" for d in dirs]:
        for _, z in hist.lines(path):
            kind = z.get("kind")
            check(all(str(z.get(k)).lower() not in codes for k in
                      ("active_event_code", "forced_event_code", "event_code_hex")), "inspect active scene")
            if kind in {"request_get", "sound_system_get_request"}:
                check(z["arg0_i32"] not in reqs, "inspect lookup")
                tally["lookups"] += 1
            if kind in {"sound_mng_play_request", "sound_mng_wrap_request"}:
                check(z["arg0_i32"] not in resources, "inspect direct call")
                tally["numeric"] += 1
            if kind in {"forced_sound_play", "sound_mng_play_bytes"}:
                sid = hist.audio_id(z["code_name" if kind == "forced_sound_play" else "text_utf8"])
                check(sid not in resources, "inspect byte play")
                tally["labeled"] += 1
    for log in cohort:
        for record in map(json.loads, log.read_bytes().splitlines()):
            tally["journal_records"] += 1
            check(all(x["event_code_hex"].lower() not in codes for x in record.get("observed_event_codes", [])),
                  "inspect scene event")
            trace = record.get("sound_logic_request_trace", {}).get("events", [])
            old.receipts.exclude_targets(trace, reqs, resources, chunks)
            tally["retained"] += len(trace)
            tally["overflow"] += sum(z["kind"] == "sound_logic_bgm_upstream_trace_overflow" for z in trace)
    check((tally["journal_records"], tally["retained"], tally["overflow"]) == (203, 4477, 1),
          "trace coverage changed")
    return dirs, {(z["session"], int(z["queue_line"])): z for z in prev}, tally


def bind(entry, row):
    chunk = entry["sound_id_u16_at_0x2"]
    head = entry["sound"]["u32_at_0x0"]
    check(chunk == entry["sound"]["sound_id_u16_at_0x2"] == row["ogg_index"] == head >> 16
          and head & 65535 == row["resource"] and entry["play_start_index_i32"] == row["physical"]
          and entry["buffer_bytes"] == 2*row["ogg_channels"]*row["samples"], "buffer identity or clock")


def compare_queue(folders, apk, records, previous, targets):
    chunks = {z["chunk"] for z in targets}
    resources = {z["resource"] for z in targets}
    cache, out = {}, []
    with ZipFile(apk) as arc, arc.open("assets/ogg.bin") as f:
        for d in folders:
            start = None
            for line, text in enumerate((d/"csl_audio_queue.jsonl").read_bytes().splitlines(), 1):
                packet = json.loads(text)
                q = packet.get("message", {}).get("payload", packet)
                if q.get("kind") == "csl_mng_snd_req_enter":
                    check(q["request_id_i32"] not in resources, "target resource")
                if q.get("kind") == "csl_mng_play_start_enter":
                    check(start is None, "unpaired starts")
                    start = (line, q)
                if q.get("kind") not in {"queue_enqueue_chunk", "queue_enqueue_metadata"}:
                    continue
                chunk = q["sound_id_u16_at_0x2"]
                z = records[chunk]
                bind(q, z)
                check(chunk not in chunks and start and start[0] < line and
                      start[1]["sound"]["sound_id_u16_at_0x2"] == chunk and
                      start[1]["play_index_i32"] == z["physical"] and
                      start[1]["this_pointer"] == q["play_start_this_pointer"] and
                      start[1]["unix_ms"] <= q["unix_ms"], "unmatched start or target")
                base = dict(session=d.name, start_line=start[0], queue_line=line, chunk=chunk,
                            resource=z["resource"], slot=z["physical"], sha256=z["digest"],
                            frames=z["samples"], channels=z["ogg_channels"], device_output=False)
                start = None
                if q["kind"] == "queue_enqueue_metadata":
                    check(not packet.get("data_base64") and not q["dumped"], "unexpected audio bytes")
                    out.append(dict(base, state="METADATA_ONLY", buffer="", prefix="", mismatch="",
                                    zero_after_prefix="", known_v513=False))
                    continue
                data = base64.b64decode(packet["data_base64"], validate=True)
                check(q["dumped"] and q["buffer_bytes"] == len(data), "partial input buffer")
                if chunk not in cache:
                    f.seek(z["ogg_offset"])
                    cache[chunk] = audio.decode(f.read(z["size"]), z)[1]
                stats = old.compare(cache[chunk], z["ogg_channels"], data)
                digest = sha(data)
                past = previous.pop((d.name, line), None)
                if past:
                    check(past["buffer_sha256"] == digest and past["source_sha256"] == z["digest"]
                          and stats["prefix"] == int(past["prefix"]), "previous comparison changed")
                left = np.frombuffer(data, dtype="<i2")[stats["prefix"]*z["ogg_channels"]:]
                state = "COMPLETE" if stats["agreement"] else "MISMATCH"
                out.append(dict(base, state=state, buffer=digest, prefix=stats["prefix"],
                                mismatch=stats["mismatched_frames"],
                                zero_after_prefix=not left.any() if left.size else "", known_v513=bool(past)))
            check(start is None, "orphan start")
    check(not previous and len(out) == 88 and len(cache) == 28, "receipt coverage")
    return out


def build(root):
    pins = {}
    apk, table, slots, unnamed = sources(root, pins)
    wanted = watch(root, pins, slots, table)
    folders, previous, checked = scan(root, pins, wanted)
    rows = compare_queue(folders, apk, table, previous, wanted)
    anomaly, = geo.readback(root, pins, bank.OUT, audio.V596, ["DIAGNOSTICS.csv"])
    voice, = [z for z in anomaly if z["request"] == "2132"]
    reference = int(voice["smz_frames"])
    delta, nearest = min((abs(z["samples"]-reference), k) for k, z in table.items())
    check(delta > 48 and abs(unnamed-reference) > 48 and table[9900]["samples"] == 499681,
          "inspect other bank clock")
    counts = Counter(z["state"] for z in rows)
    check(counts["METADATA_ONLY"] == 1 and sum(z["known_v513"] for z in rows) == 19, "metadata drift")
    summary = dict(events=len(wanted), early=263, journals=78, cohorts=4, checked=dict(checked),
                   counts=dict(counts), unique_sources=len({z["chunk"] for z in rows}), newly_compared=68,
                   zero_after_difference=sum(z["zero_after_prefix"] is True for z in rows),
                   indexed_chunks=len(table), unnamed_frames=unnamed, nearest_named=nearest, distance=delta,
                   matching_target_rows=0, human_approved=False, upload=False, media_changed=False,
                   render_allowed=False, timing_override=False,
                   scope="Selected archived fields only; input at enqueue is not final audio. "
                         "No proof of silence, natural stop, scheduling, replacement, or asset absence outside this bank.")
    return fam.stages.policy.outputs(summary, pins, BUFFERS=rows, WATCH=wanted)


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
