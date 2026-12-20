"""Cross-check ac0912 result audio at three boundaries: scheduled, requested, audible.

Read-only evidence. No emulator, capture, playlist mutation or media output.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
from zipfile import ZipFile

from . import audit_native416_review_lock_audio as watch
from . import audit_native416_shutter_stops as stops
from .audit_final_media_history import check, sha

geo, fam, matrix = watch.geo, watch.fam, watch.matrix
edit = watch.guide.edit
dispatch = watch.clk.dispatch
OUT = "native416_guide_replacement_v505_20261216"
V504 = "961EE60971AF97E2AB71A5A3DF19186CA4E0E3056FD073F3FAFBAB0778E09E88"
OBSERVED = "ac0912_104"
LOGS = {"screens": "5CBFE629B8AA1FD9FE04F4B885868C1ADA9AF1D80AA3482553855A54576CF262",
        "screenrecord": "ACACDC34F5A3B07DE6D89BAEAB8D061C09CBE455B8773DC8243E9E5F55A79910"}
VIDEO = "4FFFF7B4FF97EA2D49BF228E9093E44173089A49CC5184C2961F0922EC508C2F"
SOURCE = "F84DAF9D91502A090E73C2C3DA0424A668662FE7852D45FEECE480417BB1F189"

# In addition to v283 STOP dispatch and v299 delay/priority. Keep the two
# alternatives explicit: active voice stopped, or old object replaced at start.
GAME = {
    0x4288A28: "str x8, [x0]", 0x428C670: "ldur x3, [x29, #-0xd0]",
    0x428C67C: "ldur w2, [x29, #-0xc8]", 0x427D1F8: "tbnz w25, #0x1e, #0x427d284",
    0x427D204: "@getGroupNo", 0x427D208: "cbz w0, #0x427d2ac", 0x427D2B4: "@getChannelNo",
    0x427D2C8: "str w20, [x24], #4", 0x427D368: "str x24, [x19, #8]",
    0x428F8B0: "ubfx w8, w1, #0x10, #6", 0x428F8A0: "and w8, w1, #0x3f",
    0x428C9D0: "str x9, [sp, #0x298]", 0x428CA00: "ldr w1, [x26]",
    0x4282AB8: "cbz w8, #0x4282ac8", 0x4282AD8: "ldr x8, [x8, #0x80]",
    0x4282AF4: "mov w1, wzr", 0x4282AF8: "mov w2, wzr",
    0x4282B3C: "tbz w0, #0, #0x42830dc", 0x4282B48: "@FadeCtrl5reset",
    0x4282B54: "@DuckingCtrl5reset", 0x4282BA4: "ldr w5, [x19, #0x58]",
    0x42825BC: "str wzr, [x19, #0x168]", 0x4282664: "@PlayerImpl5reset",
    0x425F9B8: "ldr x9, [x8, #8]", 0x425F9C0: "b.lt #0x425f9cc",
    0x425F9C4: "ldr w0, [x8]", 0x425F9DC: "@SndGetID", 0x425FA30: "@SndPause",
    0x42836D4: "@SndReqBySoundCd", 0x42837D4: "@SndReqBySoundCd",
    0x4254688: "mov w3, wzr", 0x425468C: "@SoundMng_play_bySoundCd",
    0x425ED08: "@setType", 0x4260BB8: "str w1, [x0, #0x8b0]", 0x425ED28: "@SoundMng4playEPhii",
    0x426079C: "@SndGetChannel", 0x4260818: "@IsFastAutoMode", 0x4260824: "cbz w6, #0x4260850",
    0x426084C: "b #0x42608e4", 0x42608A0: "cbz w27, #0x42608d0", 0x42608E0: "@sndPlayReq",
    0x425FBF4: "tbz w8, #0, #0x425fc10", 0x425FDE4: "@wrapSndReq",
    0x425F17C: "ldr w2, [x20, #0x8b0]", 0x425F190: "@CSndMng6SndReq",
}
RUNTIME = {
    0x1282AC: "@CSLMng6SndReq", 0x130134: "cmp w2, #1", 0x13013C: "b.ne #0x130154",
    0x130164: "ldrh w9, [x20]", 0x1301B4: "ldrh w9, [x20, #8]",
    0x1301C4: "umaddl x22, w9, w11, x8", 0x1301CC: "str x20, [x22, #0x20]",
    0x130908: "ldr x9, [x8, #0x20]", 0x130910: "ldrh w0, [x9]", 0x130924: "ldr x1, [x8, #0x70]",
    0x12F818: "mov w25, #0x30", 0x12F834: "add x25, x25, #0x38",
    0x12F854: "ldur x1, [x9, #-0x10]", 0x12F860: "mov w2, w20",
    0x12F864: "@PlayStart", 0x12F870: "stur xzr, [x9, #-0x10]",
    0x12FAF8: "umaddl x20, w2, w9, x8", 0x12FAFC: "ldr x22, [x20]",
    0x12FB04: "cbz x22, #0x12fb88", 0x12FB1C: "b.ne #0x12fb60",
    0x12FB3C: "ldr x8, [x8, #8]", 0x12FB40: "blr x8", 0x12FB84: "str xzr, [x20]",
    0x1312D4: "@CSLNormalD1", 0x131180: "@CSLHandler5Clear", 0x1345CC: "@CSLStreamD1",
    0x134438: "@CSLStream7Dispose", 0x13454C: "@CSLHandler5Clear",
}
DELETING = {0x234C30: (257, "_ZN9CSLNormalD0Ev", 0x1312C4),
            0x234E60: (257, "_ZN9CSLStreamD0Ev", 0x1345BC)}


def native(root, pins):
    clock = geo.pinned(pins, root/"native416_dispatch_clock_v299_20261212/DISPATCH.json", watch.clk.V299)
    ref = clock["inputs"]["stops"]
    old = geo.pinned(pins, Path(ref["path"]), ref["sha256"])["proof"]
    proof = clock["proof"]
    check(proof["hz"] == 60 and proof["increment_ms"] == dispatch.STEP_MS and
          clock["exact_device_samples"] is None, "invalid reference clock")
    package = Path(proof["split"])
    geo.history.link(pins, package, proof["split_sha256"])
    with ZipFile(package) as archive:
        game, runtime = [archive.read("lib/arm64-v8a/lib"+n+".so") for n in ("GameProc", "AMAIN")]
    new = dispatch.elf_evidence(game, old["game"]["sha256"], dispatch.SOUND, dispatch.RELOCS,
                                {"_ZN8SoundMng4playEPhii": 0x4260464})
    check(new["instructions"] == proof["sound"]["instructions"], "scheduler reference changed")
    bindings = dispatch.elf_evidence(runtime, old["runtime"]["sha256"], {}, DELETING, {})
    out = []
    for label, blob, previous, extra, key in (
            ("libGameProc.so", game, stops.GAME, GAME, "game"),
            ("libAMAIN.so", runtime, stops.RUNTIME, RUNTIME, "runtime")):
        readings = stops.instructions(label, blob, old[key]["sha256"], {**previous, **extra})["observations"]
        check(all(readings[k] == v for k, v in old[key]["observations"].items()), "prior stop binding drift")
        if key == "game":
            elf = watch.locks.alt.paths.ELFFile(watch.locks.alt.paths.BytesIO(blob))
            check(struct.unpack_from("<H", blob, next(elf.address_offsets(0x1452316)))[0] == 0,
                  "opcode 1 no longer maps to the PLAY branch")
            readings.update(new["instructions"])
        else:
            readings.update(bindings["relocations"])
        out.extend(dict(module=label, site=k, observation=v) for k, v in sorted(readings.items()))
    return out


def stop_policy(sound_id):
    """Special pause dispatch is a predicate on the current sound ID, not its request number."""
    delta = sound_id-0x2F2
    return "MODE_DEPENDENT_PAUSE" if 0 <= delta <= 14 and (1 << delta) & 0x4221 else "DIRECT_CSL_STOP"


def playback_pair(words, slots, ids):
    check(len(words) in (4, 5) and words[0][0:4] == (2, 0, 2, 0), "unexpected STOP")
    first, second = words[1:3]
    for w in (first, second):
        # Direct, unmasked and ungrouped: both channel and final CSL slot must agree.
        check(w[:3] == (3, 0, 1) and w[4] == 0 and w[18] == 2 and w[20] == w[21]
              and slots[ids[w[20]]][2] == 4, "unsupported assignment/priority")
    check(first[20] == 797 and first[3] == 0 and second[20] in watch.LEAVES and ids[797] == 2804
          and stop_policy(ids[797]) == "DIRECT_CSL_STOP", "unexpected playback")
    return dict(first_sid=ids[797], next_sid=ids[second[20]], player_channel=3, csl_slot=4,
                same_priority=first[4] == second[4], early_flag=(second[18] >> 8) & 255,
                normal_due_tick=watch.clk.event_tick(second[3]), if_active="STOP_BEFORE_OPEN",
                if_started_on_occupied_slot="DISPOSE_PREVIOUS_BEFORE_CREATE")


def projection_window(cut, tracks):
    start = int(cut["frame"])*watch.SPF
    a, b = int(cut["sample_start"]), int(cut["sample_end_exclusive"])
    check((a-start, b-start) == (47200, 71200), "changed residual window")
    present = [z for z in tracks if int(z["sample"]) < b and int(z["stop"]) > a]
    check(Counter(z["request"] for z in present) == Counter(("797", "796", cut["second"]))
          and all(z["event"] == cut["event"] and z["bus"] == "SE" and
                  int(z["sample"]) <= a and int(z["stop"]) >= b for z in present), "unmodeled stem")
    prior = max((x for x in tracks if int(x["stop"]) <= start), key=lambda x: int(x["stop"]))
    check(prior["request"] == "795" and start-int(prior["stop"]) == 271, "unexpected wheel tail")
    voices = [int(x["sample"])-b for x in tracks if x["event"] == cut["event"] and x["bus"] == "VOICE"]
    check(voices == ([8800] if cut["voice"] else []), "call timing disagreement")
    return dict(preceding_wheel_gap=271, call_gap_after_window=voices[0] if voices else "",
                stems_in_window=len(present))


def log_calls(payloads, tag, event_key, expected):
    def one(kind):
        item, = [v for v in payloads if v.get("kind") == kind]
        return item

    setup = one("hooks_installed")
    begin = one("forced_event_context_started")
    entry = one("scene_request_executed")
    req = begin["request"]
    label = OBSERVED+("_recorded" if tag == "screenrecord" else "")
    code = hex(int.from_bytes(event_key.encode("ascii"), "little"))
    check(req["label"] == label and req == entry["request"] and req["code_hex"] == code
          and req["official"] is True and req["with_sound"] is False
          and entry["execution_source"] == "CScnSlot::Calc", "different event")
    sounds = [x for x in payloads if x.get("kind") == "forced_sound_play"]
    callback, lookup = one("forced_z2d_sound_callback"), one("forced_sound_code_lookup")
    check(len(sounds) == len(expected) == 4 and len({x["thread_id"] for x in sounds+[callback, lookup]}) == 1
          and [z["code_name"] for z in sounds] == [z["code"] for z in expected], "missing or extra sound")
    key = expected[-1]
    check(callback["callback"]["function_name"] == "reqSound" and callback["callback"]["arg_count"] == 1
          and callback["callback"]["args"][0]["value_string"] == key["code"] == lookup["code_name"]
          and str(lookup["request_id"]) == key["request"] == "8244"
          and callback["callback"]["exec_frame"] == 0, "missing local callback")
    ordered = [begin, entry, *sounds[:3], callback, lookup, sounds[3]]
    times = [z["forced_event_relative_ms"] for z in ordered]
    check(times == sorted(times) and all(z["forced_event_label"] == label and z["forced_event_code"] == code
          and z["forced_event_request_id"] == req["id"] and z["unix_ms"]-begin["unix_ms"] == ms
          for z, ms in zip(ordered, times)), "mixed trace or clock")
    check(int(setup["sound_play_bytes_address"], 16)-int(setup["status"]["module_base"], 16) == 0x4260464
          and all(z["address"] == setup["sound_play_bytes_address"] and z["arg2_i32"] == z["arg3_i32"] == 0
                  for z in sounds), "wrong call source")
    return [dict(run=tag, event=OBSERVED, representative="ac0912_114", request=row["request"], code=row["code"],
                 request_ms=z["forced_event_relative_ms"], relative_to_first_ms=z["unix_ms"]-sounds[0]["unix_ms"],
                 nominal_sample=row["start_sample"], source_clock=row["clock"], call_scope="ENTRY_ONLY",
                 accepted="UNKNOWN", exact_device_sample="", local_frame=0 if row["request"] == "8244" else "")
            for row, z in zip(expected, sounds)]


def evidence(root, pins, event, audio):
    # The current emitter source documents the field semantics, not an assertion
    # that the historical log came from this exact revision or APK hash.
    source = Path(__file__).with_name("event_scene_probe.js")
    check(sha(source.read_bytes().replace(b"\r\n", b"\n")) == SOURCE, "call schema changed")
    root_dir = root/"runtime_validation_20260613"
    expected = sorted(audio[OBSERVED], key=lambda z: int(z["start_sample"]))
    check([z["request"] for z in expected] == ["797", "796", "416", "8244"]
          and [int(z["start_sample"]) for z in expected] == [0, 16800, 46656, 80000], "incorrect request order")
    records = []
    for tag, digest in LOGS.items():
        path = root_dir/(OBSERVED+"_"+tag)/"event.jsonl"
        geo.history.link(pins, path, digest)
        data = [json.loads(line).get("message", {}).get("payload", {}) for line in path.read_bytes().splitlines()]
        records.extend(log_calls(data, tag, event["event_key"], expected))
    video = root_dir/(OBSERVED+"_screenrecord")/(OBSERVED+"_runtime.mp4")
    geo.history.link(pins, video, VIDEO)
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                                     "-of", "json", str(video)])
    check([s["codec_type"] for s in json.loads(probe)["streams"]] == ["video", "data"], "revisit audio evidence")
    return records


def build(root):
    pins = {}
    anchors = native(root, pins)
    cuts, routes = geo.readback(root, pins, watch.OUT, V504, ["RESULTS.csv", "ROUTES.csv"])
    events, ops = geo.readback(root, pins, matrix.CMD, matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    sounds, = geo.readback(root, pins, edit.base.OUT, edit.V441, ["AUDIO.csv"])
    tracks, = geo.readback(root, pins, edit.OUT, watch.guide.V442, ["MIX.csv"])
    _, slots, requests, names = watch.locks.cmd.tables(root, pins)
    members = [x for x in ops if x["operation"] == "PLAY" and x["ref20"] == "797"]
    aliases = edit.bucket(routes, "result")
    check(len(members) == len(aliases) == 98 and all(z["family"] == "ac0912" for z in members)
          and {z["event"] for z in members} == aliases.keys(), "other direct uses of 797")
    check({(x["row"], x["representative"], x["deferred"]) for x in aliases[OBSERVED]}
          == {("15", "ac0912_114", ""), ("137", "ac0912_114", "ac0912_191")}, "wrong historic link")
    audio = edit.bucket(sounds)
    table, commands = geo.keyed(events, "event"), edit.bucket(ops)
    calls = evidence(root, pins, table[OBSERVED], audio)
    ids = {}
    for z in sounds:
        k, sid = int(z["request"]), int(z["sound_id"])
        check(names[k] == z["code"] and ids.setdefault(k, sid) == sid, "request identity drift")
    out = []
    for cut in cuts:
        rep = cut["event"]
        relatives = [e for e, rows in aliases.items() if rows[0]["representative"] == rep]
        for e in relatives:
            parent, second, delay = watch.sequence(commands[e], requests, slots)
            check((str(parent), str(second), str(delay)) == (cut["parent"], cut["second"], cut["delay_ms"])
                  and edit.sound_key(audio[e]) == edit.sound_key(audio[rep]), "changed acoustic grouping")
        model = playback_pair(requests[int(cut["parent"])], slots, ids)
        check(model["normal_due_tick"] == 59 and cut["retained"] == "True", "guide screen drift")
        out.append(dict(event=rep, parent=cut["parent"], result_request=cut["second"], siblings=len(relatives),
                        selector_rows=sum(len(aliases[e]) for e in relatives), **model,
                        **projection_window(cut, tracks), retained_797=True, observed_event=OBSERVED
                        if OBSERVED in relatives else "", status="HOLD_AUDIO_AUTHORITY", replace_at_sample="",
                        publish=False))
    delta = [z["relative_to_first_ms"] for z in calls if z["request"] == "416"]
    check(sum(z["siblings"] for z in out) == 98 and sum(z["selector_rows"] for z in out) == 244
          and len(out) == 14 and delta == [946, 954], "lost a result or historical call")
    result = dict(anchors=len(anchors), direct_event_commands=len(ops), direct_event_records=len(events),
                  event_records_using_797=len(members), affected_families=["ac0912"], affected_watch_group=41,
                  result_chapters=len(out), affected_editions=3, isolated_windows=len(out), parent_requests=7,
                  entry_trace_event=OBSERVED, entry_trace_parent=799, entry_delta_ms=delta, history_has_audio=False,
                  emitter_lf_sha256=SOURCE, exact_device_stop=None, automatic_cut=False, authorized_final=False,
                  render_allowed=False, human_approved=False, upload=False,
                  scope="Normal direct route with successful first play, no competing requests or remap. "
                        "A new same-slot start disposes the prior object; active replacement can clear it earlier. "
                        "An entry log proves neither success nor old state. No exact hardware sample, no device "
                        "audio from the old video, and no authority transfer to other cuts. No playlist changes.")
    return fam.stages.policy.outputs(result, pins, ANCHORS=anchors, CALLS=calls, REPLACEMENTS=out)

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
