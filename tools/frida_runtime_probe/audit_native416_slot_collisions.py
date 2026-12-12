"""Verify sound channels against shipped tables, a retained trace and existing edits.

Reports same-slot scheduling risks; it does not turn a nominal OGG duration into
a stop rule, or a successful ASR comparison into subtitle/timing approval.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import io
import json
from pathlib import Path
import re
import struct
import tempfile
from zipfile import ZipFile

import numpy as np

from . import ac4902_slot_contract as ac
from .audit_ac0101_native416_evidence import check, load, rows
from .audit_native416_audio_sources import SOUND_ASSETS, identities, offsets, sha
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan, write_json
from .repair_ac4902_exact_slot_aliases import PLANS, V12
from .transcribe_ac0101_bound_voices import collect, V262

V13 = "FA70F00009202363CD47EBF5187F8493410B7EF9F792FFD3C4F11394CA72D960"
TRACE = ("runtime_recovery_20260715/evidence/"
         "natural_hunter_pid3207_cross_thread_csl_execute_20260715_03/hunt_journal.jsonl")
TRANSLATION_DRAFTS = {"8342": "让您久等了。", "8343": "请慢用。", "4704": "真是的！",
                      "4902": "干嘛呀！", "2444": "这个是……", "2445": "这个说不定很厉害！"}
SYMBOLS = {
    "libGameProc.so": {
        0x4288A00: "ReqData7convert", 0x428F8A0: "getChannelNo", 0x427D104: "getRequestCh",
        0x4282A3C: "performRequest", 0x428336C: "sndOpen", 0x4260464: "SoundMng4play",
        0x425FBDC: "sndPlayReq", 0x425F09C: "wrapSndReq",
    },
    "libAMAIN.so": {
        0x12F004: "CSLMngC2Ei", 0x130888: "SndGetChannel", 0x130124: "SndReq",
        0x12F7C8: "CalcEv", 0x12FA9C: "PlayStart",
    },
}
# ARM64 offsets in these two exact builds, not a pattern search across versions.
POINTS = {
    "libGameProc.so": [(0x4288A14, "ldr x8, [x1]"), (0x428F8A0, "and w8, w1, #0x3f"),
                       (0x428F8A4, "tst w0, #0x40000000"), (0x4282AFC, "@sndStop"),
                       (0x4282B38, "@sndOpen"), (0x42836D4, "@SndReqBySoundCd"),
                       (0x42837D4, "@SndReqBySoundCd"), (0x426079C, "@SndGetChannel"),
                       (0x425FDE4, "@wrapSndReq"), (0x425F190, "@CSndMng6SndReq")],
    "libAMAIN.so": [(0x12F0F4, "mov w2, #7"), (0x12F13C, "mov w8, #0xc"),
                    (0x1308B8, "ldrh w0, [x8, #8]"), (0x1301B4, "ldrh w9, [x20, #8]"),
                    (0x1301C0, "mov w11, #0x38"), (0x1301CC, "str x20, [x22, #0x20]"),
                    (0x12F854, "ldur x1, [x9, #-0x10]"), (0x12F864, "@PlayStart"),
                    (0x12F870, "stur xzr, [x9, #-0x10]"), (0x12FB6C, "ldr x8, [x8, #8]"),
                    (0x12FB70, "blr x8"), (0x12FB94, "@CreateSndCls")],
}


def binary_points(name, raw):
    from elftools.elf.elffile import ELFFile
    import capstone

    elf = ELFFile(io.BytesIO(raw))
    check(elf["e_machine"] == "EM_AARCH64", "wrong ABI")
    dyn = elf.get_section_by_name(".dynsym")
    named = {s["st_value"]: s.name for s in dyn.iter_symbols() if s["st_size"]}
    for va, symbol in SYMBOLS[name].items():
        check(symbol in named.get(va, ""), f"{name} symbol drift: {symbol}")
    plt = elf.get_section_by_name(".plt")["sh_addr"]
    labels = {plt+32+16*i: dyn.get_symbol(r["r_info_sym"]).name
              for i, r in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    arm = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    proofs = {}
    for va, expected in POINTS[name]:
        offset = next(elf.address_offsets(va))
        insn, = arm.disasm(raw[offset:offset+4], va)
        operation = f"{insn.mnemonic} {insn.op_str}"
        if expected.startswith("@"):
            check(insn.mnemonic in ("b", "bl"), f"not a branch at {va:x}")
            label = labels[int(insn.op_str[1:], 0)]
            check(expected[1:] in label, "unexpected call target")
            operation += " "+label
        else:
            check(operation == expected, f"instruction drift at {va:x}: {operation}")
        proofs[hex(va)] = operation
    return dict(sha256=sha(raw), instructions=proofs)


def read_tables(apk, csv_path):
    with ZipFile(apk) as z:
        table = z.read("assets/sound_id.dat")
        raw = z.read("assets/zg_snd_request_tbl.bin")
    check(sha(table) == SOUND_ASSETS["sound_id.dat"] and
          sha(raw) == SOUND_ASSETS["zg_snd_request_tbl.bin"], "package data changed")
    slots = {sid: (idx, chunk, slot) for idx, (sid, chunk, _, slot, _) in
             enumerate(struct.iter_unpack("<HHiHH", table[7:]))}
    check(len(slots) == struct.unpack_from("<H", table, 1)[0] == 9951, "bad slot table")
    requests, names = defaultdict(list), {}
    records = rows(csv_path)
    check(len(records) == 11083, "request scope drift")
    for row in records:
        offset = int(row["request_offset_hex"], 16)
        req = int(row["request_id"])
        data = struct.unpack_from("<24I", raw, int(row["reqdata_offset_hex"], 16))
        name = raw[offset:offset+64].split(b"\0")[0].decode("utf-8").rstrip()
        check(name == row["code_name"].rstrip() and
              struct.unpack_from("<I", raw, offset+64)[0] == int(row["reqdata_count"]) and
              tuple(int(row[f"u32_{i:02}"]) for i in range(24)) == data,
              f"bad request {req}")
        names[req] = name
        requests[req].append(data)
    return slots, requests, names


def check_trace(trace, slots):
    check(trace["complete"] is True and not trace["probe_errors"] and trace["dropped_event_count"] == 0
          and len(trace["events"]) == trace["retained_event_count"] == 130, "incomplete trace")
    pending, channels, overwritten, played, logged = {}, {}, [], [], {}
    last = -1
    for event in trace["events"]:
        check(event["sequence"] > last, "out-of-order trace")
        last = event["sequence"]
        kind = event["kind"]
        if kind.endswith("player_perform_request"):
            channels[event["perform_invocation_id"]] = event["order"]["player_channel_i32"]
        if kind.endswith("csl_mng_snd_req_enqueue"):
            uid = event["csl_enqueue_id"]
            sid = event["requested_sound_resource_id_i32"]
            row, chunk, slot = slots[sid]
            check(uid not in logged and event["enqueue_committed"] is True and event["request_table_valid"]
                  and event["request_table_row_index"] == row and
                  event["request_table_entry_sound_resource_id_u16"] == sid and
                  slot == event["request_table_entry_slot_index_u16"] ==
                  channels[event["perform_invocation_id"]]+1 and
                  event["sound_data_pointer"] == event["pending_sound_data_pointer_after_request"],
                  "enqueue identity or channel drift")
            key = (event["csl_mng_pointer"], slot)
            if key in pending:
                overwritten.append([pending[key], uid])
            pending[key] = uid
            logged[uid] = dict(id=uid, sound_id=sid, slot=slot, chunk=chunk, row=row, sequence=last,
                               pointer=event["sound_data_pointer"])
        if kind.endswith("csl_mng_play_start"):
            uid = event["causal_csl_enqueue_id"]
            key = (event["csl_mng_pointer"], event["play_index_i32"])
            check(pending.pop(key, None) == uid and
                  logged[uid]["sound_id"] == event["causal_sound_resource_id_i32"] and
                  logged[uid]["pointer"] == event["sound"]["sound_data_pointer"] and
                  logged[uid]["chunk"] == event["sound"]["final_sound_id_u16_at_0x02"], "bad consume")
            played.append(uid)
    check(not pending and len(logged) == 9 and played == [1, 3, 4, 5, 6, 7, 8, 9] and
          overwritten == [[2, 3]], "retained slot example not reproduced")
    return dict(enqueues=[{k: v for k, v in rec.items() if k != "pointer"} for rec in logged.values()],
                played=played, replaced_before_consume=overwritten, dropped=0,
                scope="one retained trace; dynamics of other requests not established")


def validate_leaf(requests, slots, parent, leaf, delay, sid):
    matches = [w[0] for w in requests[parent] if w[2] == 1 and w[3] == delay and w[20] == leaf]
    check(matches == [slots[sid][2]-1], f"slot mismatch or ambiguous request: {parent}/{leaf}/{sid}")
    return slots[sid][2]


def risks(components, requests, slots):
    lanes = defaultdict(list)
    for row in components:
        parent, leaf, delay, sid = (int(row[k]) for k in ("parent_request", "request", "start_ms", "sound_id"))
        slot = validate_leaf(requests, slots, parent, leaf, delay, sid)
        if row["bus"] != "BGM":
            lanes[row["event"], slot].append((delay, leaf, sid, int(row["duration_ms"])))
    out = []
    for (event, slot), events in sorted(lanes.items()):
        events.sort(key=lambda t: t[0])
        for a, b in zip(events, events[1:]):
            if a[0]+a[3] > b[0]:
                out.append(dict(event=event, slot=slot, first=a[2], second=b[2], start_ms=b[0],
                                nominal_overhang_ms=a[0]+a[3]-b[0]))
    return out


def burger(source, asr, requests, names, slots):
    data = load(source)
    check(asr["voices"] == collect(source) and not asr["production_allowed"] and
          not data["production_allowed"], "voice input or status drift")
    by_event, captions = defaultdict(list), {}
    for voice in data["no_bgm_cue_candidates"]:
        if voice["bus"] != "VOICE":
            continue
        req, sid = voice["request"], voice["sound_id"]
        slot = validate_leaf(requests, slots, req, req, 0, sid)
        check(names[req].startswith(f"{sid}_") and not voice["subtitle_timing_approved"], "bad VOICE")
        by_event[voice["event"]].append((voice["start_sample"], req, slot, voice["duration_samples"]))
        k = str(req)
        alternatives = [m["results"][k]["text"] for m in asr["models"].values()]
        label = names[req].split("_")[-1]
        ja = voice["ja_display_candidate"]
        if ja:
            basis = "existing_display_text"
        elif k in TRANSLATION_DRAFTS:
            check(len(alternatives) == 2 and
                  all(re.sub(r"[!！。、…\s]", "", t) == label for t in alternatives), "ASR draft drift")
            basis = "label_and_two_decoders_draft"
        else:
            basis = "unresolved_transcription"
        record = dict(label=label, display=ja, decoders=alternatives, slot=slot, basis=basis,
                      zh_draft=TRANSLATION_DRAFTS.get(k), approval=False)
        check(captions.setdefault(k, record) == record, "context mismatch")
    overlaps = []
    for name, entries in by_event.items():
        entries.sort(key=lambda t: t[0])
        for a, b in zip(entries, entries[1:]):
            if a[0]+a[3] > b[0]:
                overlaps.append(dict(event=name, requests=[a[1], b[1]], slots=[a[2], b[2]],
                                     overhang_samples=a[0]+a[3]-b[0], same_slot=a[2] == b[2]))
    stop, = requests[75]
    check(stop[0] == 0xE00380 and stop[2] == 0x40000002 and len(data["voice_stop_75_events"]) == 9,
          "unexpected voice stop")
    v = asr["voices"]["8343"]
    a = audio(Path(v["ogg"]))
    starts = [ev[0][0] for ev in by_event.values() if ev[0][1] == 8343]
    check(starts == [9600]*8 and len(a) == 70743, "8343 voice tail drift")
    tail = a[45*1600-starts[0]:]
    check(len(tail) == 8343 and float(np.max(np.abs(tail))) > .1, "unexpected silent tail")
    return dict(voice_occurrences=sum(map(len, by_event.values())), captions=captions,
                text_classes=dict(Counter(x["basis"] for x in captions.values())), overlaps=overlaps,
                stop_request_75=dict(events=data["voice_stop_75_events"], mask=hex(stop[0]),
                                     channel_bits=[i for i in range(32) if stop[0] & (1 << i)]),
                request_8343=dict(overhang_after_45f=len(tail), peak_stereo=float(np.max(np.abs(tail)))),
                production_allowed=False, unresolved=data["remaining"])


def bind_callbacks(apk, authority_path, sources):
    """Some ac6007 callback leaves never occur in the event-component CSV."""
    authority = load(verified(load(authority_path)["authority"]))
    extras = {}
    with ZipFile(apk) as z:
        table, blob = (z.read("assets/"+k) for k in ("sound_id.dat", "ogg_add.bin"))
        check(sha(table) == SOUND_ASSETS["sound_id.dat"] and
              sha(blob) == SOUND_ASSETS["ogg_add.bin"], "wrong OGG table")
        index = identities(table)
        loc = offsets(blob, len(index)+1, z.getinfo("assets/ogg.bin").file_size)
        with z.open("assets/ogg.bin") as bank:
            for entry in authority["event_manifests"].values():
                for cue in entry["retained_audio"]:
                    chunk, name = index[cue["sound_id"]]
                    check(name == cue["ogg_name"] == Path(cue["ogg_path"]).name, "bad callback OGG")
                    if name in sources or name in extras:
                        continue
                    a, b = loc[chunk:chunk+2]
                    bank.seek(a)
                    raw = bank.read(b-a)
                    check(len(raw) == b-a, "truncated callback OGG")
                    extras[name] = dict(path=cue["ogg_path"], sha256=sha(raw))
                    verified(extras[name])
    return extras


def from_snapshots(manifest, offset, records):
    sources = defaultdict(list)
    for s in manifest["source_snapshots"]:
        sources[Path(s["path"]).name].append(s)
    for event in manifest["timeline"]:
        name = event["event"]
        ref, = (i for i in sources[name+".json"] if "production manifest" in i["label"])
        for cue in load(verified(ref))["audio"]:
            ogg = cue["path"]
            hashes = {i["sha256"] for i in sources[Path(ogg).name] if i["path"] == ogg}
            check(len(hashes) == 1, f"unbound OGG {ogg}")
            # Early archives predate the integer field. Require the exact
            # source snapshot plus agreement with the request code, never event suffix.
            sid = int(cue["code_name"].split("_", 1)[0])
            check(sid == int(cue.get("sound_id", sid)), "code/sound mismatch")
            records.append(dict(event=name, sound_id=sid, request=int(cue["request_id"]),
                                start=offset+event["start_sample"]+int(cue["start_ms"])*48,
                                samples=int(cue["duration_ms"])*48, nominal=True,
                                source=dict(path=ogg, sha256=hashes.pop())))


def same_slot(rows, slots):
    """Enumerate all intersecting pairs, not just overlaps between adjacent rows."""
    occupied = defaultdict(list)
    for entry in sorted(rows, key=lambda x: x["start"]):
        slot = slots[entry["sound_id"]][2]
        lane = occupied[slot]
        lane[:] = [p for p in lane if p["start"]+p["samples"] > entry["start"]]
        for prior in lane:
            yield slot, prior, entry
        lane.append(entry)


def describe(groups, slots, sources, *, start_group=1):
    report, evidence, pairs = [], {}, []
    opaque = []

    def manifest(path, expected=None):
        digest = file_sha256(path)
        check(not expected or expected == digest, f"manifest changed {path}")
        evidence[str(path)] = digest
        return load(path)

    @lru_cache(maxsize=32)
    def decoded(path):
        return audio(path)

    for n, group in enumerate(groups, start_group):
        key = group["family"]
        path = verified(group["evidence"])
        doc = load(path)
        raw, depth, peak = [], "leaf", None
        if n in (1, 2, 3, 5, 6, 7, 8):
            m = Path(group["media"][0]["path"]).parent.parent/"manifests/family_editions_manifest.json"
            from_snapshots(manifest(m), 0, raw)
        elif 9 <= n <= 15:
            pieces = load(verified(doc["plan"]))["editions"][0]["sources"]
            check(len(pieces) == 3, "archive length")
            for idx, piece in enumerate(pieces[:2]):
                m = verified(piece).parent.parent/"manifests/family_editions_manifest.json"
                check(piece["video_frames"] == 2550, "archive cut length")
                from_snapshots(manifest(m), idx*2550*1600, raw)
            depth = "first_two_archives; result_card_not_expanded"
        elif n in (4, 22, 23, 25, 26, 28):
            for cue in doc["mix"]["cues"]:
                chapter = doc["chapters"][cue["chapter"]-1]
                event = chapter.get("event") or chapter["cut"]
                if "sound_id" not in cue:
                    check(cue["basis"] == "verified_no_bgm_route_pcm", "unknown cue provenance")
                    opaque.append(dict(family=key, event=event, source=cue["source"],
                                       start=cue["destination_sample"], samples=cue["samples"]))
                    depth = "mixed_route_pcm_and_leaf"
                    continue
                raw.append(dict(event=event, sound_id=cue["sound_id"], request=cue["request_id"],
                                source=cue["source"], start=cue["destination_sample"],
                                samples=cue["samples"], nominal=False))
        elif n in (24, 27):
            m = path.parent/"manifests/PRODUCTION_MANIFEST.json"
            prod = manifest(m, {24: "952A172BEEEB496C23D6DC35C35808F724141B904882DDE6E16E51482D1F18CF",
                                27: "31A11329D05D1F2FCF852175A1E83EDD825B5319908256CD61E45E2ACC0A1D93"}[n])
            units = (load(verified(prod["authority"]))["event_manifests"] if n == 24 else
                     manifest(m.with_name("UNIT_MANIFESTS.json"),
                              "71A1C0089A8B6E55858C3C2FD3BCA5507FF3EF08DAEEFADAB78D645A25303114"))
            for chapter in prod["chapters"]:
                event = chapter["event"]
                for cue in units[chapter.get("unit_id", event)]["retained_audio"]:
                    binding = cue.get("official_source") or sources[cue["ogg_name"]]
                    frame = cue["start_frame"]
                    start = int(frame)*1600 if frame not in (None, "") else int(cue["start_ms"])*48
                    raw.append(dict(event=event, unit=chapter.get("unit_id", event),
                                    sound_id=int(cue["sound_id"]), request=int(cue["request_id"]),
                                    start=chapter["start_frame"]*1600+start, samples=int(cue["duration_ms"])*48,
                                    nominal=True, source=binding))
        elif n == 33:
            cue = doc["event_audio"]
            source, = (v for k, v in sources.items() if k.startswith("snd_02300_"))
            raw.append(dict(event=cue["event"], sound_id=cue["sound_id"], request=cue["request_id"],
                            start=0, samples=cue["source_samples"], nominal=False, source=source))
        else:
            check(len(group["media"]) == 1, "unexpected unexpanded multi-edition family")
            peak = float(np.max(np.abs(audio(verified(group["media"][0])))))
            check(peak == 0., f"unexplained audio {key}")
            depth = "decoded_silence"
        for cue in raw:
            check(verified(cue["source"]).name.startswith(f"snd_{cue['sound_id']:05d}_"), "wrong source")
        collisions = 0
        for slot, a, b in same_slot(raw, slots):
            collisions += 1
            same_start = a["start"] == b["start"]
            identical = False
            if same_start:
                pcm_a, pcm_b = [decoded(v["source"]["path"]) for v in (a, b)]
                identical = a["samples"] == b["samples"] and np.array_equal(pcm_a, pcm_b)
            pairs.append(dict(family=key, slot=slot, first=a, second=b, same_start=same_start,
                              overhang_samples=a["start"]+a["samples"]-b["start"],
                              exact_simultaneous_pcm_alias=identical,
                              disposition="same_pcm" if identical else "check_order_and_cut_not_auto_trim"))
        report.append(dict(family=key, group=n, depth=depth, cues=len(raw), silent_peak=peak, pairs=collisions))
    return dict(groups=report, pairs=pairs, opaque_route_windows=opaque, additional_manifests=evidence)


def build(root):
    inputs = {}

    def pinned(path, digest):
        check(file_sha256(path) == digest, f"source drift {path}")
        inputs[str(path)] = digest
        return path

    ledger = root/"native416_review_coverage_v268_20261212"
    old = root.parent/"com.universal777.magireco-Ga9DaxEd9F9Lqn9OVKVSfw=="
    apk = old/"split_InstallTimePack.apk"
    native = old/"split_config.arm64_v8a.apk"
    source = pinned(root/"ac0101_native416_evidence_v262_20261212/AC0101_EVIDENCE.json", V262)
    asr = load(pinned(root/"ac0101_asr_v271_20261212/VOICE_ASR.json",
                      "56707158B270ACC8C1AB256F4CDCCDD0BB5DD7C6A80FAF0E38E547BBDB40A723"))
    game = verified(load(source)["inputs"]["binary"])
    check(file_sha256(game) == "5A0AE3CE7F25B89A3B9A13D11BF36AAA1DE04FACEB612357FA04F42426F17EBF",
          "wrong game")
    with ZipFile(native) as z:
        main = z.read("lib/arm64-v8a/libAMAIN.so")
        resources = z.read("lib/arm64-v8a/libARES.so")
    check(sha(main) == "58E3F7A9DBCE2E3D79D1A5A30F1DBFEEAC5BB4712BD4D8FF4E6328D2631DCA5D"
          and sha(resources) == "FFABFD9CB02A9EAD8F390E8A45C0790AE132FCB426FF12A75B30F55FF85ADA37"
          and b"sound_id.dat\0" in resources, "audio binary drift")
    static = dict(game=binary_points("libGameProc.so", game.read_bytes()), game_path=str(game),
                  runtime=binary_points("libAMAIN.so", main), apk=str(native), library_resources=sha(resources))
    csv_path = pinned(old/"asset_manifests/sound_request_struct_reqdata.csv",
                      "B6270A5F65286BEE328672E6B10BE249E474DF0E4786BCE75800C387AC3BC17A")
    slots, requests, names = read_tables(apk, csv_path)
    journal = pinned(root.parent/TRACE, "42081908D49850F992AD7E58F892555505B7A964A6756C0D9947775DCFDD2E52")
    live = check_trace(json.loads(journal.read_text(encoding="utf-8-sig").splitlines()[1])
                       ["sound_logic_request_trace"], slots)
    components = rows(pinned(ledger/"EVENT_COMPONENTS.csv",
                             "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E"))
    sources = load(pinned(ledger/"OGG_SOURCES.json",
                          "9CF7BD8914D3D7441D6030A9D5892F0A231477B7799C563A755BD04A928DA378"))
    schedule = risks(components, requests, slots)
    ac0101 = burger(source, asr, requests, names, slots)
    plans = [read_plan(pinned(PLANS/f"native416_authoritative_longform_review_hub_v{i}_20261212.json", digest))
             for i, digest in ((12, V12), (13, V13))]
    v12, v13 = [p["groups"] for p in plans]
    check(len(v12) == len(v13) == 33 and [i for i, (a, b) in enumerate(zip(v12, v13)) if a != b] == [25],
          "unexpected changed group")
    ac.check_revision(load(verified(v12[25]["evidence"])), load(verified(v13[25]["evidence"])))
    callbacks = bind_callbacks(apk, verified(v12[23]["evidence"]).parent/"manifests/PRODUCTION_MANIFEST.json",
                               sources)
    review = describe(v12, slots, {**sources, **callbacks})
    aliases = [p for p in review["pairs"] if p["exact_simultaneous_pcm_alias"]]
    check([(p["family"], p["first"]["start"], p["first"]["sound_id"], p["second"]["sound_id"])
           for p in aliases] == [("ac4902", start, 3123, 3126) for _, start in ac.WINDOWS.values()],
          "other duplicate evidence needs review")
    for p in aliases:
        p["disposition"] = "removed_in_v272"
    after = describe(v13[25:26], slots, sources, start_group=26)["pairs"]
    check(after == [p for p in review["pairs"] if p["family"] == "ac4902" and p not in aliases],
          "unexpected new P12 pairing")
    return dict(schema="native416_slot_screen_v1", new_render_allowed=False, inputs=inputs, static=static,
                asset_apk=str(apk), asset_digests={k: SOUND_ASSETS[k] for k in ("zg_snd_request_tbl.bin", "sound_id.dat")},
                sound_rows=len(slots), request_rows=sum(map(len, requests.values())), trace=live,
                extra_packed_callbacks=callbacks, ogg_add_sha256=SOUND_ASSETS["ogg_add.bin"],
                event_components=len(components), component_status=dict(Counter(r["disposition"] for r in components)),
                adjacent_non_bgm_nominal_overlaps=schedule, ac0101=ac0101, v12=review,
                v13_removed_duplicate_starts=len(aliases), v13_remaining_pairs=len(review["pairs"])-len(aliases),
                limits="Overhang is not stop evidence. Manifest cues may be rounded. Route PCM not expanded.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    old = report["v12"]
    print("PASS slots", report["sound_rows"], "requests", report["request_rows"], "components",
          report["event_components"], "nominal", len(report["adjacent_non_bgm_nominal_overlaps"]),
          "cues", sum(g["cues"] for g in old["groups"]), "route windows", len(old["opaque_route_windows"]),
          "aliases removed", report["v13_removed_duplicate_starts"], "pairs to check", report["v13_remaining_pairs"])
    if args.out:
        name = "SLOT_SCREEN.json"
        if args.out.exists():
            check(load(args.out/name) == report, "immutable evidence no longer reproduces")
        else:
            with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".slots-") as temp:
                stage = Path(temp)
                write_json(stage/name, report)
                check(load(stage/name) == report, "slot screen reopen failed")
                (stage/"SHA256SUMS.txt").write_text(f"{file_sha256(stage/name)}  {name}\n", encoding="ascii")
                stage.rename(args.out)
        digest = file_sha256(args.out/name)
        check((args.out/"SHA256SUMS.txt").read_text(encoding="ascii").strip() == f"{digest}  {name}", "bad binding")
        print(name, digest)


if __name__ == "__main__":
    main()
