"""Verify the normal sound update clock and test v18 overlaps, without writing media.

This is conditional native command timing, NOT an output-sample or device capture.
Anchors are virtual addresses in the hash-pinned arm64 libraries, not file offsets.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import io
from pathlib import Path
import struct
import tempfile
from zipfile import ZipFile

import numpy as np

from .audit_ac0101_native416_evidence import check, load, rows
from .audit_native416_shutter_stops import INPUTS as PRIOR, SE, isolate, schedule
from .audit_native416_slot_collisions import read_tables, validate_leaf
from .measure_native416_overlap_audio import match_position, projection
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json

INPUTS = {
    "screen": PRIOR["screen"], "overlap": PRIOR["overlap"],
    "stops": ("native416_shutter_stops_v283_20261212/STOP_AUDIT.json",
              "0E16E244742341FDDA941CD6D5FA0B4231E0623E6A8CA6B9A9786689DDC0C00D"),
    "mapping": ("native416_shutter_event_map_v287_20261212/EVENT_MAP.json",
                "B8C93CA32E078266DC17F77B0B67246880BCA728A4FB9D7940BDE6856EACC23A"),
    "components": ("native416_review_coverage_v298_20261212/EVENT_COMPONENTS.csv",
                   "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E"),
    "review": ("manual_review_native416_authoritative_longforms/releases/"
               "authority_v18_34families_20261212/HUMAN_REVIEW_INDEX.json",
               "B4DA38EAD2330D602FBD4A1FBCBA868D78B7D0CA5CEF2CEA2DC6D02D232E10E9"),
}
BASE = "536167CA265983CC60E783287CEFD45D88D3A16ED50542C46E79ACF6C9978EF7"
DEX = "89CDE7BD037DECB3BDD5530C849B41D1BB7BA2D6190B751A58DC761086687F24"
SPLIT = "89ACC81D02FF63697603FCE2E5F4281850C092FA833FD8CF3E636B44AB624E24"
ARES = "FFABFD9CB02A9EAD8F390E8A45C0790AE132FCB426FF12A75B30F55FF85ADA37"
HZ = 60
STEP_MS, = struct.unpack("<f", struct.pack("<f", 1000 / HZ))
SAMPLES_PER_TICK = 48000 // HZ


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def due_tick(delay_ms):
    """First unpaused request pass satisfying elapsed >= delay. No seek/extra delay.

    FDIV is *single* precision. The increment is widened before addition; bounded
    integer multiples of this binary fraction are exact in the local double clock.
    Do not cancel 1000/60 as a rational before comparing against an integer.
    """
    check(type(delay_ms) is int and 0 <= delay_ms <= 0xffffffff, "invalid delay")
    step, scale = STEP_MS.as_integer_ratio()
    return (delay_ms * scale + step - 1) // step


def dex_evidence(data):
    check(digest(data) == DEX, "different classes.dex")

    def u32(off):
        return struct.unpack_from("<I", data, off)[0]

    def string(idx):
        pos = u32(u32(0x3c) + 4*idx)
        while data[pos] & 128:
            pos += 1
        return data[pos+1:data.index(b"\0", pos+1)].decode("ascii")

    def typename(idx):
        return string(u32(u32(0x44) + 4*idx))

    owner, proto, name = struct.unpack_from("<HHI", data, u32(0x5c) + 8*0x190f)
    _, ret, args = struct.unpack_from("<III", data, u32(0x4c) + 12*proto)
    check(u32(args) == 1, "wrong parameter count")
    arg, = struct.unpack_from("<H", data, args+4)
    call = f"{typename(owner)}.{string(name)}:({typename(arg)}){typename(ret)}"
    check(call == "Lmlib/sys/SysMng;.nsysmInit:(I)V", "different clock initializer")
    # Two SysMng constructors, both arms of the first constructor.
    points = {}
    for off, register, calls in ((0xaf71e, 2, (0xaf726, 0xaf768)), (0xaf81e, 1, (0xaf822,))):
        check(struct.unpack_from("<HH", data, off) == (0x13 | register << 8, HZ), "const/16 drift")
        for pc in calls:
            check(struct.unpack_from("<HHH", data, pc) == (0x2070, 0x190f, 3 | register << 4),
                  "wrong invoke-direct or FPS register")
            points[hex(pc)] = dict(const16=hex(off), register=register, value=HZ)
    check(data[0xaf722:0xaf726] == bytes.fromhex("38012300"), "constructor branch drift")
    return dict(sha256=DEX, method=call, sites=points)


SYS = {
    0x1bc00: "mov w20, w2", 0x1bc08: "mov x19, x0", 0x1bc0c: "mov w1, w20",
    0x1bc10: "@_ZN7CSysMngC1Ei", 0x1bc14: "adrp x8, #0x22000",
    0x1bc18: "ldr x8, [x8, #0x150]", 0x1bc1c: "str x19, [x8]",
    0x1ba5c: "mov x19, x0", 0x1ba64: "mov w20, w1", 0x1ba7c: "str w20, [x19, #4]",
}
SOUND = {
    0x428f638: "ldr x8, [x8, #0xa28]", 0x428f63c: "ldr x8, [x8]", 0x428f640: "ldr s0, [x8, #4]",
    0x428f644: "mov w8, #0x447a0000", 0x428f648: "fmov s1, w8", 0x428f650: "scvtf s0, s0",
    0x428f654: "ldr x8, [x8, #0x2f0]", 0x428f658: "fdiv s0, s1, s0", 0x428f65c: "ldr d1, [x8]",
    0x428f660: "fcvt d0, s0", 0x428f664: "fadd d0, d1, d0", 0x428f668: "str d0, [x8]",
    0x428f67c: "ldr x8, [x8, #0x200]", 0x428f684: "ldr x9, [x9, #0x2f0]",
    0x428f688: "ldr x10, [x10, #0x1f8]", 0x428f690: "csel x8, x9, x10, eq",
    0x428f694: "ldr d0, [x8]", 0x428e24c: "@isCaptureEnable", 0x428e250: "tbz w0, #0, #0x428e284",
    0x428e288: "@SndSystem11execRequest", 0x428e294: "@execDecode", 0x428e29c: "@updateOutputBuf",
    0x428e2a4: "@updateSndInfo", 0x428e2a8: "@calcTimeMsec",
    # Entry -> native req -> normal channel order. Words 3, 4 and 18 contain
    # delay, priority and the packed play flags; order+0x89 is NOT the priority.
    0x4288a2c: "ldur q0, [x1, #8]", 0x4288a30: "stur q0, [x0, #8]",
    0x4288a70: "add x1, x1, #0x28", 0x4288a78: "add x0, x0, #0x28", 0x4288a7c: "@PlayReq7convert",
    0x42899b4: "ldr w8, [x1, #0x20]", 0x42899b8: "str w8, [x0, #0x18]",
    0x428bd40: "@isSequenceReq", 0x428bd5c: "@getTimeMsec", 0x428bd60: "fmov d8, d0",
    0x428bea0: "ldr x8, [x23, #0x10]", 0x428bea4: "ldr q0, [x23]",
    0x428beac: "stur x8, [x29, #-0xc0]", 0x428bebc: "stur q0, [x29, #-0xd0]",
    0x428c180: "ldur w22, [x29, #-0xc4]", 0x428c1b0: "orr w8, w26, w8",
    0x428c1b8: "csel w20, wzr, w22, ne", 0x428c1bc: "csel w8, w22, wzr, ne",
    0x428c1c0: "ldr w9, [x10, #0x44]", 0x428c1c4: "add w19, w9, w8",
    0x428c694: "@getRequestCh", 0x428c6a8: "ucvtf d9, w19",
    0x428c8ac: "str w9, [sp, #0x238]", 0x428c8b0: "ldur x9, [x29, #-0xc0]",
    0x428c8c0: "str d9, [sp, #0x240]", 0x428c8cc: "str d8, [sp, #0x250]",
    0x428c8d0: "stur x9, [x12, #0x58]", 0x428c9d0: "str x9, [sp, #0x298]",
    0x428c9fc: "strb w8, [sp, #0x2e9]", 0x428ca10: "@setReqOrder",
    0x427e7f0: "ldr x3, [x8, #0x48]", 0x428d574: "@PlayerCtrl11execRequest",
    0x427f0f0: "ldr x8, [x8, #0x78]", 0x427f0f4: "blr x8",
    # A queued node has a 16-byte prefix before ReqOrder.
    0x4281540: "ldr d0, [x23, #0x40]", 0x4281544: "fcmp d0, #0.0", 0x4281548: "b.le #0x4281520",
    0x4281560: "@ReqOrderC2", 0x42811e8: "@getTimeMsec", 0x42811ec: "ldr d1, [x22, #0x50]",
    0x42811f0: "fsub d8, d0, d1", 0x42811f4: "ldr d1, [x22, #0x40]",
    0x42811f8: "fcmp d8, d1", 0x42811fc: "b.ge #0x4281260", 0x4281208: "b.ne #0x4281268",
    0x428120c: "ldrb w8, [x22, #0x99]", 0x4281214: "b.ne #0x4281268",
    0x4281260: "str xzr, [x22, #0x40]", 0x428126c: "b.hi #0x42811c4", 0x4281488: "@performRequest",
    0x4282aa0: "ldr w8, [x19, #0x58]", 0x4282aa4: "ldr w9, [x26, #0x2ac]",
    0x4282aa8: "cmp w8, w9", 0x4282aac: "b.lo #0x42832f8", 0x4282ab0: "ldrb w8, [x19, #0x89]",
    0x4282ae0: "cbnz w0, #0x4282af0", 0x4282ae4: "ldrsh w8, [x26, #0x2a0]",
    0x4282aec: "b.lt #0x4282b00", 0x4282afc: "@sndStop", 0x4282b38: "@sndOpen",
    0x4282ba8: "str w5, [x26, #0x2ac]", 0x42838fc: "mov w19, w1", 0x4283950: "@sndStop",
    0x428396c: "cmn w21, #1", 0x4283980: "b #0x4283a24", 0x4283a24: "ldr w3, [x22, #0x38]",
    0x4283a28: "cmp w3, w19", 0x4283a2c: "b.eq #0x4283a14",
}
RELOCS = {
    0x4b8ea28: (1025, "gcp_SysCtrl", 0),
    0x4b8f1f8: (1025, "_ZN2zg3snd11CaptureCtrl17m_capturePassTimeE", 0x4c2c7b0),
    0x4b8f200: (1025, "_ZN2zg3snd11CaptureCtrl15m_captureEnableE", 0x4c2c7a8),
    0x4b8f2f0: (1025, "_ZN2zg3snd4util8timeMsecE", 0x4c395b8),
    0x44b6f80: (257, "_ZN2zg3snd10PlayerImpl11setReqOrderERNS0_8ReqOrderE", 0x4280d70),
    0x44b6fb0: (257, "_ZN2zg3snd10PlayerImpl7requestERNS0_11RequestCtrlE", 0x4281158),
}


def elf_evidence(raw, expected, points, relocations, exports):
    import capstone
    from elftools.elf.elffile import ELFFile

    check(digest(raw) == expected, "different native binary")
    elf = ELFFile(io.BytesIO(raw))
    dyn = elf.get_section_by_name(".dynsym")
    check(elf["e_machine"] == "EM_AARCH64", "wrong architecture")
    for name, addr in exports.items():
        symbol, = dyn.get_symbol_by_name(name)
        check(symbol["st_value"] == addr, f"wrong export: {name}")
    refs = {}
    for rec in elf.get_section_by_name(".rela.dyn").iter_relocations():
        addr = rec["r_offset"]
        if addr in relocations:
            symbol = dyn.get_symbol(rec["r_info_sym"])
            check((rec["r_info_type"], symbol.name, symbol["st_value"]) == relocations[addr],
                  f"unexpected relocation at {addr:x}")
            refs[hex(addr)] = symbol.name
    check(len(refs) == len(relocations), "missing relocation")
    plt = elf.get_section_by_name(".plt")["sh_addr"]
    labels = {plt+32+16*i: dyn.get_symbol(rec["r_info_sym"]).name
              for i, rec in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    arm = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    seen = {}
    for pc, want in points.items():
        off = next(elf.address_offsets(pc))
        op, = arm.disasm(raw[off:off+4], pc)
        text = f"{op.mnemonic} {op.op_str}"
        if want.startswith("@"):
            check(op.mnemonic == "bl", f"missing call {pc:x}")
            target = labels[int(op.op_str[1:], 0)]
            check(want[1:] in target, f"changed call {pc:x}")
            text += " "+target
        else:
            check(text == want, f"instruction drift {pc:x}: {text}")
        seen[hex(pc)] = text
    return dict(sha256=expected, exports=exports, relocations=refs, instructions=seen)


def clock_proof(static):
    split = Path(static["apk"])
    base = split.with_name("base.apk")
    check(file_sha256(base) == BASE and file_sha256(split) == SPLIT, "different APK")
    with ZipFile(base) as archive:
        java = dex_evidence(archive.read("classes.dex"))
    with ZipFile(split) as archive:
        ctrl = elf_evidence(archive.read("lib/arm64-v8a/libARES.so"), ARES, SYS,
                            {0x22150: (1025, "gcp_SysCtrl", 0x26780)},
                            {"Java_mlib_sys_SysMng_nsysmInit": 0x1bbf0, "_ZN7CSysMngC1Ei": 0x1ba4c})
        snd = elf_evidence(archive.read("lib/arm64-v8a/libGameProc.so"), static["game"]["sha256"],
                           SOUND, RELOCS, {"_ZN2zg3snd4util12calcTimeMsecEv": 0x428f634,
                                           "_ZN2zg3snd4util11getTimeMsecEv": 0x428f670})
    return dict(base=str(base), base_sha256=BASE, split=str(split), split_sha256=SPLIT,
                dex=java, controller=ctrl, sound=snd, hz=HZ, increment_ms=STEP_MS)


def command_model(words, first, second, delay):
    """Only direct same-channel sequence commands with a zero-delay first PLAY."""
    check(len(words) > 1, "not a sequence")
    plays, masks = [], []
    for w in words:
        cmd, channel = w[2], w[0]
        if cmd == 0x40000002:
            if channel & 4:
                masks.append(w)
        elif cmd == 2:
            check(channel != 2, "unexpected direct stop")
        elif cmd == 1:
            if channel == 2:
                plays.append(w)
        else:
            raise ValueError(f"unmodeled command {cmd}")
    check([(w[20], w[3]) for w in plays] == [(first, 0), (second, delay)] and delay > 0,
          "ambiguous same-channel sequence")
    check(all((w[18] >> 8) & 255 == 0 for w in plays), "special early PLAY")
    check(plays[1][4] >= plays[0][4], "lower priority replacement")
    check(len(masks) <= 1, "multiple mask stops")
    stop = None
    if masks:
        w, = masks
        check(w[0] == 0x39c and w[20] == 464 and w[21] == 0xffffffff, "unknown stop filter")
        stop = w[3]
        check(0 < due_tick(stop) < due_tick(delay), "ambiguous stop order")
    return dict(first_request=first, second_request=second, delay_ms=delay, stop_ms=stop,
                stop_tick=due_tick(stop) if stop is not None else None, play_tick=due_tick(delay),
                priorities=[w[4] for w in plays], special_flags=[(w[18] >> 8) & 255 for w in plays])


def bind_sequence(requests, slots, parent, leaves, sounds, delay):
    for leaf, sid, ms in zip(leaves, sounds, [0, delay], strict=True):
        check(validate_leaf(requests, slots, parent, leaf, ms, sid) == 3, "not channel 2")
    model = command_model(requests[parent], *leaves, delay)
    check((model["stop_ms"] is not None) == (parent == 464), "wrong stop parent")
    return dict(parent=parent, **model)


def event_map(mapping, components, requests, slots):
    """Retain shared cuts and presentation aliases as separate event identities."""
    schedule(requests, slots)
    result = []
    for event in mapping["events"]:
        parent = event["parent"]
        model = bind_sequence(requests, slots, parent, (438, 439), (1035, 1036), 719)
        check((model["stop_ms"] or "") == event["channel_2_stop_ms"]
              and event["channel_2_reopen_ms"] == model["delay_ms"], "mask map disagrees")
        source = [c for c in components if c["event_key"] == event["event_key"]
                  and c["event"] == event["event"] and int(c["parent_request"]) == parent]
        for leaf, delay, sid in ((438, 0, 1035), (439, 719, 1036)):
            check(sum((v["request"], v["start_ms"], v["sound_id"], v["bus"])
                      == (str(leaf), str(delay), str(sid), "SE") for v in source) == 1, "component drift")
        bgm = [int(c["sound_id"]) for c in source if c["bus"] == "BGM"]
        check(bgm == ([event["exclude_bgm"]] if event["exclude_bgm"] else []), "BGM scope drift")
        result.append(dict(**event, stop_tick=model["stop_tick"], play_tick=model["play_tick"]))
    check(len(result) == len({v["event_key"] for v in result}) == 109, "shutter coverage drift")
    return result


def sequence_for(pair, window, components, shutters, requests, slots):
    left, right = pair["first"], pair["second"]
    leaves = (left["request"], right["request"])
    delay, remainder = divmod(right["start"]-left["start"], 48)
    check(not remainder and window["slot"] == 3, "off-grid delay or unexpected slot")
    parallel = False
    if window["sequence"] is not None:
        parent = window["sequence"]
        key = (pair["family"], left["event"], left["start"], parent)
        record = shutters.pop(key)
        check(leaves in ((parent, parent), (438, 439)) and window["sound_ids"] == [1035, 1036]
              and delay == 719, "different shutter cue")
        leaves, parallel = (438, 439), record["parallel_3125"]
    else:
        matches = []
        for leaf, sid, t in zip(leaves, window["sound_ids"], (0, delay), strict=True):
            row, = [v for v in components if (v["event"], v["request"], v["sound_id"], v["start_ms"], v["bus"])
                    == (left["event"], str(leaf), str(sid), str(t), "SE")]
            matches.append(int(row["parent_request"]))
        check(matches[0] == matches[1], "different parents")
        parent = matches[0]
    return bind_sequence(requests, slots, parent, leaves, window["sound_ids"], delay), parallel


def fit_sequence(first, second, mix, model, extra):
    """Test existing (table-aligned) stems AFTER the normal-path eligibility tick.

    Regressors remain at their *exported* offsets. The tick is only a window
    selector. Repositioning the regressors to fit the hypothesis would bias QA.
    """
    delay = model["delay_ms"]*48
    due = model["play_tick"]*SAMPLES_PER_TICK
    stop = model["stop_tick"]
    end = min(len(first), delay+len(second), due+24000, len(mix))
    stems = [(0, first), (delay, second), *extra]

    def project(start, finish):
        check(0 <= start < finish <= end, "invalid diagnostic window")
        arrays = []
        for lag, signal in stems:
            n = finish-start
            part = np.zeros_like(mix[start:finish])
            i, j = max(start, lag), min(finish, lag+len(signal))
            if i < j:
                part[i-start:j-start] = signal[i-lag:j-lag]
            check(len(part) == n, "short waveform")
            arrays.append(part)
        return dict(start=start, finish=finish, **isolate([*arrays, mix[start:finish]]))

    baseline = project(delay-4800, delay-960)
    tail = project(due, end)
    gap = project(stop*SAMPLES_PER_TICK, due) if stop is not None else None
    supported = bool(baseline["cosine"] > .8 and baseline["gain"] > .1 and tail["cosine"] > .3
                     and .7*baseline["gain"] < tail["gain"] < 1.3*baseline["gain"])
    return dict(pre=baseline, gap=gap, post=tail, old_tail_supported=supported)


def remeasure(index, screen, overlap, stops, components, mapped, slots, requests):
    pending = {}
    for pair in screen["v12"]["pairs"]:
        if pair["disposition"] == "removed_in_v272":
            check(pair["exact_simultaneous_pcm_alias"] and pair["family"] == "ac4902", "unexpected exclusion")
            continue
        a, b = pair["first"], pair["second"]
        key = (pair["family"], a["event"], pair["slot"], a["start"], a["sound_id"], b["sound_id"])
        check(key not in pending and a["event"] == b["event"], "ambiguous pair")
        pending[key] = pair
    shutters = {(v["family"], v["event"], v["first_sample"], v["sequence"]): v for v in stops["windows"]}
    mapped_keys = {(v["family"], v["review_cut"], v["first_sample"], v["parent"]) for v in mapped
                   if v["review_cut"]}
    check(mapped_keys == set(shutters) and len(shutters) == 29 and len(pending) == 73,
          "inconsistent review coverage")
    refs, result = {}, []

    def decode(ref):
        key = ref["path"], ref["sha256"]
        if key not in refs:
            refs[key] = audio(verified(ref))
        return refs[key]

    for family in sorted({k[0] for k in pending}):
        row, = [v for v in index if v["family"] == family and v["primary_review"]]
        check(row["edition"] == "zh" and row["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and row["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "unexpected promotion")
        track = audio(verified(dict(path=row["review_file"], sha256=row["sha256"])))
        for w in overlap["windows"]:
            if w["family"] != family:
                continue
            key = family, w["event"], w["slot"], w["slot_start_sample"], *w["sound_ids"]
            pair = pending.pop(key)
            a, b = pair["first"], pair["second"]
            left, right = (decode(i["source"]) for i in (a, b))
            delta = w["measurement_adjustment"]
            fit = [match_position(signal, track, src["start"]) for signal, src in ((left, a), (right, b))]
            check(all(not x or x["cosine"] < .2 or x["lag"] == d for x, d in zip(fit, delta)),
                  f"inconsistent export alignment: {key} {fit}")
            start, second = a["start"]+delta[0], b["start"]+delta[1]
            offset = second-start
            n = min(len(left)-offset, a["samples"]-offset, len(right), b["samples"])
            check(second == w["second_start_sample"] and offset >= 0 and n == w["samples"] > 0, "span drift")
            observed = projection(left[offset:offset+n], right[:n], track[second:second+n])
            entry = dict(family=family, event=w["event"], slot=w["slot"], sound_ids=w["sound_ids"],
                         review_file=row["review_file"], sha256=row["sha256"], sources=[a["source"], b["source"]],
                         start=start, second=second, adjustment=delta, alignment=fit, measured=observed)
            if w["slot"] == 3:
                check(delta[0] == delta[1], "different export clocks")
                model, parallel = sequence_for(pair, w, components, shutters, requests, slots)
                extra = []
                if w["sequence"] is not None:
                    extra.append((710*48, decode(stops["assets"][str(SE[model["parent"]][1])])))
                if parallel:
                    extra.append((0, decode(stops["assets"]["3125"])))
                estimate = fit_sequence(left[:a["samples"]], right[:b["samples"]], track[start:], model, extra)
                entry.update(model=model, parallel_3125=parallel, estimate=estimate,
                             kind="SE_MASK_STOP" if model["stop_ms"] else "SE_ACTIVE_REPLACEMENT")
            elif w["slot"] == 8:
                entry.update(kind="VOICE_SEPARATE_REQUESTS_UNMODELED")
            else:
                check(w["slot"] in (5, 49) and offset == 0, "unknown overlap type")
                entry.update(kind="SIMULTANEOUS_UNMODELED")
            result.append(entry)
        del track
    check(not pending and not shutters and len(result) == 73, "missing proof window")
    return result


def build(root):
    paths = {k: dict(path=str(root/name), sha256=h) for k, (name, h) in INPUTS.items()}
    files = {k: verified(v) for k, v in paths.items()}
    screen, overlap, stops, mapping, index = (load(files[k]) for k in ("screen", "overlap", "stops", "mapping", "review"))
    proof = clock_proof(screen["static"])
    table, = [p for p in screen["inputs"] if Path(p).name == "sound_request_struct_reqdata.csv"]
    slots, requests, _ = read_tables(Path(screen["asset_apk"]),
                                     verified(dict(path=table, sha256=screen["inputs"][table])))
    components = rows(files["components"])
    mapped = event_map(mapping, components, requests, slots)
    windows = remeasure(index, screen, overlap, stops, components, mapped, slots, requests)
    counts = dict(Counter(w["kind"] for w in windows))
    check(counts == {"SE_MASK_STOP": 23, "SE_ACTIVE_REPLACEMENT": 15,
                     "VOICE_SEPARATE_REQUESTS_UNMODELED": 21, "SIMULTANEOUS_UNMODELED": 14}, "class drift")
    support = Counter(w["kind"] for w in windows if w.get("estimate", {}).get("old_tail_supported"))
    return dict(schema="native416_conditional_dispatch_v1", inputs=paths, proof=proof, counts=counts,
                retained_old_tail=dict(support), windows=windows, shutter_events=mapped,
                render_permission=False, exact_device_samples=None,
                limit="Conditional normal 60 Hz sound clock: no capture/seek/pause, no extra delay, "
                "queue drop, competing request or early PLAY. Assumes assigned channel, active first PLAY, "
                "accepted commands and no clock discontinuity. A tick is not an output sample. "
                "The WAV projections test v18 primary exports only; do not trim, promote or mix BGM.")


def publish(report, out):
    check(not out.exists(), "preserve immutable report")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".dispatch-") as temp:
        path = Path(temp)
        write_json(path/"DISPATCH.json", report)
        check(load(path/"DISPATCH.json") == report, "JSON drift")
        focus = []
        for w in report["windows"]:
            model, est = w.get("model", {}), w.get("estimate", {})
            focus.append(dict(family=w["family"], event=w["event"], slot=w["slot"], kind=w["kind"],
                              start_sec=round(w["start"]/48000, 6), second_sec=round(w["second"]/48000, 6),
                              sound_ids="/".join(map(str, w["sound_ids"])), parent=model.get("parent"),
                              stop_tick=model.get("stop_tick"), play_tick=model.get("play_tick"),
                              post_cosine=est.get("post", {}).get("cosine"),
                              retained_old_tail=est.get("old_tail_supported"),
                              observed=w["measured"]["status"], review_sha256=w["sha256"]))
        for filename, records in (("WINDOWS.csv", focus), ("SHUTTER_EVENTS.csv", report["shutter_events"])):
            with (path/filename).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(records[0]))
                writer.writeheader()
                writer.writerows(records)
            check(len(rows(path/filename)) == len(records), "CSV drift")
        sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
        (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
        path.rename(out)
    print(sums)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print("DISPATCH", report["counts"], "retained tail", report["retained_old_tail"])
    if args.out:
        publish(report, args.out)


if __name__ == "__main__":
    main()
