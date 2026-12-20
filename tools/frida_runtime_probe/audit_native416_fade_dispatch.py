"""Identify the targets of native416 OP4 and high-word stop masks, without mixing audio.

Frozen v454 is the source of event and command keys, not a 64-bit target list.
This report never infers an active voice from a command, or a hardware sample
from a dispatch delay. All output is an internal audit, not a cut list.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import audit_native416_guide_replacement as prev
from .audit_final_media_history import check, sha

geo, fam, matrix = prev.geo, prev.fam, prev.matrix
clk, locks = prev.watch.clk, prev.watch.locks
cmd = locks.cmd
OUT = "native416_fade_dispatch_v506_20261216"
V505 = "DF85BBEBCB12AAD14029A56F77830A151EB7B9CDE9C251671C8BE39D910660B6"
V459 = "C030575D6E5A891797795A723B7AAA90BADF6974B86013431244C9749512E7AE"
ATTR = ("None", "IN", "OUT-Mute", "OUT-Pause", "OUT-Off")
CURVE = ("NONE", "LINE", "EASE_IN", "EASE_OUT")
MASK = 0x40000000

# Binary table reader -> ReqData -> order -> PlayerCtrl -> FadeCtrl -> SndFade.
# Both halves of the mask survive conversion; unmasked controls use group zero.
GAME = {
    0x428826C: "add x1, sp, #0x220",
    0x4288274: "mov w2, #0x60",
    0x428828C: "ldrsw x8, [sp, #0x278]",
    0x42882C0: "str w8, [sp, #0x278]",
    0x42882C4: "cbz w8, #0x42882f0",
    0x42882CC: "add x22, sp, #0xe0",
    0x42882DC: "add x1, sp, #0xe0",
    0x42882E4: "mov w2, #0xc",
    0x42882E8: "blr x8",
    0x42882F4: "ldrsw x8, [sp, #0x27c]",
    0x4288324: "str w8, [sp, #0x27c]",
    0x4288328: "b.ne #0x4288358",
    0x428834C: "mov w2, #0x28",
    0x42883AC: "add x1, sp, #0x220",
    0x42883B0: "mov x2, x22",
    0x42883B8: "@_ZN2zg3snd7ReqData7convertEPK18TagZGSndBinReqDataPK15TagZGSndFadeReqPK18TagZGSndDuckingReq",
    0x4288A14: "ldr x8, [x1]",
    0x4288A28: "str x8, [x0]",
    0x4288A80: "ldr q0, [x22, #0x50]",
    0x4288A84: "stur q0, [x20, #0x48]",
    0x4288A8C: "ldr w8, [x21]",
    0x4288A90: "str w8, [x20, #0x58]",
    0x4288A94: "ldur d0, [x21, #4]",
    0x4288A98: "stur d0, [x20, #0x5c]",
    0x428BFC8: "ldur q0, [x23, #0x48]",
    0x428BFE0: "stur q0, [x9, #0x48]",
    0x428BFE4: "ldur q0, [x23, #0x58]",
    0x428BFF8: "stur q0, [x9, #0x58]",
    0x428BCD8: "add x24, sp, #0x210",
    0x428C9D8: "ldur q0, [x10, #0x58]",
    0x428C9DC: "ldur q1, [x10, #0x48]",
    0x428C9E8: "stp q1, q0, [x24, #0x90]",
    0x428C124: "and w8, w25, #0xffff",
    0x428C670: "ldur x3, [x29, #-0xd0]",
    0x428C67C: "ldur w2, [x29, #-0xc8]",
    0x428C694: "@_ZN2zg3snd10PlayerCtrl12getRequestChERNSt6__ndk16vectorI9ZGSndChNoNS2_9allocatorIS4_EEEE13ZGSndFuncTypeyjjjb",
    0x427D1F8: "tbnz w25, #0x1e, #0x427d284",
    0x427D204: "@_ZN2zg3snd4util10getGroupNoE13ZGSndFuncTypey",
    0x427D208: "cbz w0, #0x427d2ac",
    0x427D2B4: "@_ZN2zg3snd4util12getChannelNoE13ZGSndFuncTypey",
    0x427D2C8: "str w20, [x24], #4",
    0x428F8A0: "and w8, w1, #0x3f",
    0x428F8A4: "tst w0, #0x40000000",
    0x428F8A8: "csinv w0, w8, wzr, eq",
    0x428F8B0: "ubfx w8, w1, #0x10, #6",
    0x428F8B4: "cmp w8, #0x20",
    0x428F8B8: "csel w8, wzr, w8, hi",
    0x428F8BC: "tst w0, #0x40000000",
    0x428F8C0: "csel w0, w8, wzr, eq",
    0x4271AC8: "str w1, [x0, #8]",
    0x4271AD0: "ldr x9, [x2]",
    0x4271AFC: "cmp w11, #0x100",
    0x4271B00: "csel w21, w11, w13, lo",
    0x4271BB4: "ldr w9, [x19, #8]",
    0x4271BD0: "lsr w2, w8, #8",
    0x427D284: "mov x0, x26",
    0x427D2A8: "@_ZN2zg3snd4util18getReqChannelByBitEyRNSt6__ndk16vectorI9ZGSndChNoNS2_9allocatorIS4_EEEE",
    0x428F9E0: "mov x20, x0",
    0x428FA64: "mov w24, wzr",
    0x428FA68: "mov w25, #1",
    0x428FA74: "str w24, [x28], #4",
    0x428FA7C: "add w24, w24, #1",
    0x428FA80: "lsl x25, x25, #1",
    0x428FA84: "cmp w24, #0x40",
    0x428FA8C: "tst x25, x20",
    0x42823F4: "mov w8, #0x42a4",
    0x42823FC: "add w9, w21, #1",
    0x4282400: "str w9, [x20, x8]",
    0x4282A68: "ldr w25, [x2, #0x50]",
    0x4282A6C: "sub w8, w25, #1",
    0x4282A84: "adr x10, #0x4282aa0",
    0x4282A9C: "br x10",
    0x4282EA8: "ldr w8, [x20, #0x168]",
    0x4282EAC: "cbz w8, #0x4283280",
    0x4282EB0: "ldrb w8, [x19, #0xd8]",
    0x4282EB4: "ldr w5, [x19, #0x94]",
    0x4282EB8: "cbz w8, #0x4282edc",
    0x4282EBC: "cmn w5, #1",
    0x4282EC0: "b.eq #0x4282edc",
    0x4282EDC: "ldr w8, [x19, #0x98]",
    0x4282EE0: "adrp x9, #0x44b7000",
    0x4282EE4: "add x9, x9, #0x40",
    0x4282EE8: "ldr w2, [x26, #0x2a4]",
    0x4282EF4: "add x1, x1, #0xc92",
    0x4282EF8: "ldr x3, [x9, x8, lsl #3]",
    0x4282F04: "ldr w1, [x19, #0x98]",
    0x4282F08: "ldr w3, [x26, #0x2a4]",
    0x4282F0C: "mov w8, #0x41a0",
    0x4282F14: "add x2, x19, #0xa0",
    0x4282F18: "@_ZN2zg3snd8FadeCtrl7requestE13ZGSndFadeAttrRKNS0_7FadeReqEj",
    0x4282F20: "cmp w8, #4",
    0x4271AC4: "ldrh w8, [x2]",
    0x4271ACC: "mov x10, x0",
    0x4271AD4: "ldrh w11, [x2, #2]",
    0x4271ADC: "ldr w12, [x2, #8]",
    0x4271AE8: "str x9, [x10, #0xc]!",
    0x4271AEC: "ldr w9, [x10, #0x10]",
    0x4271B04: "cmp w1, #1",
    0x4271B08: "csel w22, w8, w9, eq",
    0x4271B0C: "b.ne #0x4271b34",
    0x4271B34: "subs w8, w9, w21",
    0x4271B38: "strh w21, [x19, #0xe]",
    0x4271B3C: "b.hs #0x4271b74",
    0x4271B74: "mov w9, #2",
    0x4271B80: "ldr s0, [x19, #0x10]",
    0x4271B88: "@_ZN2zg3snd4util9msec2SmplEd",
    0x4271BBC: "ldr w3, [x19, #0x10]",
    0x4271BC0: "mov w4, wzr",
    0x4271BDC: "cmp w9, #4",
    0x4271BE4: "cset w5, eq",
    0x4271BF0: "asr w1, w9, #8",
    0x4271C04: "@SndFade",
    0x425477C: "@SoundMng_setFade",
    0x425ED94: "mov w6, w19",
    0x425EDA8: "@_ZN8SoundMng7setFadeEiiijjb",
    0x4260BF0: "cmp w8, #0x3d",
    0x4260BF8: "b.lo #0x4260c7c",
    0x4260DD0: "@_ZN7CSndMng8SndGetIDEi",
    0x4260DD4: "tbnz w0, #0x1f, #0x4260ea8",
    0x4260E00: "ucvtf s0, w24",
    0x4260E04: "ucvtf s1, w23",
    0x4260E08: "and w4, w25, #1",
    0x4260E34: "@_ZN7CSndMng10SndSetFadeEiiiffb",
}

# CSound::FadeSet stores N, Calc steps i=0..N with a separate final flag.
RUNTIME = {
    0x12829C: "@_ZN6CSLMng10SndSetFadeEiiiffb",
    0x131500: "@_ZN6CSound4CalcEv",
    0x133B48: "@_ZN6CSound4CalcEv",
    0x134890: "@_ZN6CSound4CalcEv",
    0x12FE14: "umaddl x20, w9, w10, x8",
    0x12FE24: "ldr x0, [x20, #0x30]!",
    0x12FE3C: "stp w21, w19, [x0]",
    0x12FE40: "stp s9, s8, [x0, #8]",
    0x12FE44: "strb w8, [x0, #0x10]",
    0x12FE48: "str x0, [x20]",
    0x12F818: "mov w25, #0x30",
    0x12F8A0: "ldr x9, [x8, x25]",
    0x12F8A8: "ldp w1, w2, [x9]",
    0x12F8AC: "ldp s0, s1, [x9, #8]",
    0x12F8B4: "ldrb w3, [x9, #0x10]",
    0x12F8B8: "@_ZN6CSound7FadeSetEiiffb",
    0x1364B8: "adrp x9, #0x236000",
    0x1364C4: "ldr x9, [x9, #0xed8]",
    0x1364D0: "stp w8, w2, [x0, #0x10]",
    0x1364D4: "mov w8, #0x447a0000",
    0x1364D8: "fmov s3, w8",
    0x1364DC: "ldr s2, [x9, #4]",
    0x1364E0: "strb w3, [x0, #0x24]",
    0x1364EC: "fmul s0, s2, s0",
    0x1364F4: "fdiv s0, s0, s3",
    0x1364FC: "stp wzr, w8, [x0, #0x1c]",
    0x136500: "fcvtzs w9, s0",
    0x136504: "str w9, [x0, #0x18]",
    0x136358: "ldr w8, [x0, #0x18]",
    0x136374: "mov w0, #1",
    0x13637C: "cbz w8, #0x1363d4",
    0x136388: "ldp w10, w11, [x0, #0x10]",
    0x136394: "sub w11, w11, w10",
    0x13639C: "add w11, w9, #1",
    0x1363B0: "fcvtzs w10, s0",
    0x1363C4: "str w9, [x0, #0x18]",
    0x136380: "ldr w9, [x0, #0x1c]",
    0x136390: "cmp w9, w8",
    0x1363A0: "fdiv s0, s1, s0",
    0x1363A8: "str w11, [x0, #0x1c]",
    0x1363AC: "fmadd s0, s2, s0, s1",
    0x1363B4: "str w10, [x0, #8]",
    0x1363B8: "b.lt #0x136374",
    0x1363BC: "ldrb w8, [x0, #0x24]",
    0x1363C8: "cbz w8, #0x136374",
    0x1363CC: "mov w0, wzr",
}


def native(root, pins):
    clock = geo.pinned(pins, root/"native416_dispatch_clock_v299_20261212/DISPATCH.json", clk.V299)
    ref = clock["inputs"]["stops"]
    old = geo.pinned(pins, Path(ref["path"]), ref["sha256"])["proof"]
    proof = clock["proof"]
    check(proof["hz"] == 60 and clock["exact_device_samples"] is None, "clock scope changed")
    package = Path(proof["split"])
    geo.history.link(pins, package, proof["split_sha256"])
    with ZipFile(package) as archive:
        game, runtime = [archive.read("lib/arm64-v8a/lib"+n+".so") for n in ("GameProc", "AMAIN")]
    observed = prev.stops.instructions("libGameProc.so", game, old["game"]["sha256"], GAME)["observations"]
    mixer = prev.stops.instructions("libAMAIN.so", runtime, old["runtime"]["sha256"], RUNTIME)["observations"]
    system = prev.dispatch.elf_evidence(runtime, old["runtime"]["sha256"], {},
                                        {0x236ED8: (1025, "gcp_SysCtrl", 0)}, {})
    mixer.update(system["relocations"])
    paths = locks.alt.paths
    elf = paths.ELFFile(paths.BytesIO(game))
    case = 0x4282AA0 + 4*struct.unpack_from("<17H", game, next(elf.address_offsets(0x1452316)))[3]
    check(case == 0x4282EA8, "unexpected fourth case")
    observed["command_4"] = hex(case)
    names = {0x44B7040 + 8*i: name for i, name in enumerate(ATTR+CURVE)}
    for entry in elf.get_section_by_name(".rela.dyn").iter_relocations():
        addr = entry["r_offset"]
        if addr in names:
            pos = next(elf.address_offsets(entry["r_addend"]))
            name = game[pos:pos+32].split(b"\0")[0].decode("ascii")
            check(entry["r_info_type"] == 1027 and name == names.pop(addr), "different fade names")
            observed[hex(addr)] = name
    pos = next(elf.address_offsets(0x1080C92))
    msg = game[pos:pos+64].split(b"\0")[0].decode("ascii").strip()
    check(not names and msg == "[zgSnd] ch%2d : VOL Fade %s reqId=%d, targetId=%d", "missing fade table")
    observed["0x1080c92"] = msg
    return [dict(module=module, site=k, observation=v)
            for module, data in [("libGameProc.so", observed), ("libAMAIN.so", mixer)]
            for k, v in sorted(data.items())]


def control_slots(low, high, opcode):
    """One-based slots, for these event controls only. Never infer a group from a bit mask."""
    check(0 <= low < 2**32 and 0 <= high < 2**32 and opcode in (2, 4, MASK|2, MASK|4),
          "unknown audio control")
    if opcode & MASK:
        mask = low | (high << 32)
        check(mask, "empty control mask")
        return tuple(i+1 for i in range(64) if mask & (1 << i))
    check(not high and low < 64, "unmodeled group or channel")
    return (low+1,)


def unpack_row(data, row, expected):
    offset = int(row["reqdata_offset_hex"], 16)
    check(0 <= offset <= len(data)-96, "invalid row offset")
    w = struct.unpack_from("<24I", data, offset)
    check(w == expected and w[22] < len(ATTR) and w[23] < 3, "different request words")
    cursor = offset+96
    for field, length in (("fade_extra_hex", 12 if w[22] else 0), ("ducking_extra_hex", 40 if w[23] == 2 else 0)):
        check(cursor+length <= len(data) and data[cursor:cursor+length].hex().upper() == row[field],
              "invalid request extension "+field)
        cursor += length
    check((w[2] & 0xFFFF == 4) == bool(w[22]), "fade attribute mismatch")
    if not w[22]:
        return cursor, None
    start, target, ms, curve = struct.unpack_from("<HHII", data, offset+96)
    check(curve < len(CURVE) and w[21] == 0xFFFFFFFF and w[20] == int(row["request_id"]),
          "unexpected fade filter or curve")
    slots = control_slots(*w[:3])
    return cursor, dict(parent=w[20], command=int(row["reqdata_index"]), offset=hex(offset),
                        selector=hex(w[0] | w[1]<<32), attr=ATTR[w[22]], start_raw=start,
                        target_raw=target, duration_ms=ms, curve=CURVE[curve], delay_ms=w[3],
                        slots="|".join(map(str, slots)))


def unpack_all(root, pins):
    package, slots, reqs, _ = cmd.tables(root, pins)
    path, = [Path(p) for p in pins if p.endswith("sound_request_struct_reqdata.csv")]
    table = geo.pinned(pins, path, cmd.REQDATA)
    with ZipFile(package) as archive:
        data = archive.read("assets/zg_snd_request_tbl.bin")
    check(sha(data) == cmd.channels.SOUND_ASSETS["zg_snd_request_tbl.bin"], "wrong request table")
    seen, fades = {}, {}
    for z in table:
        p, i = int(z["request_id"]), int(z["reqdata_index"])
        check((p, i) not in seen and (i == 0 or seen[p, i-1] == int(z["reqdata_offset_hex"], 16)),
              "duplicate or discontinuous command")
        seen[p, i], fd = unpack_row(data, z, reqs[p][i])
        if fd:
            fades[p, i] = fd
    check(set(seen) == {(p, i) for p in reqs for i in range(len(reqs[p]))} and
          len(seen) == 11083 and len(fades) == 34, "request table coverage")
    return slots, reqs, fades


def profile(fd):
    check(fd["start_raw"] == fd["target_raw"] == 0 and fd["curve"] == "LINE" and
          (fd["attr"], fd["slots"], fd["duration_ms"]) in {
              ("OUT-Mute", "38|48", 2000), ("OUT-Off", "1", 500), ("OUT-Off", "1", 4000)},
          "unmodeled direct fade")
    count = fd["duration_ms"]*60//1000
    return dict(start_from="CURRENT", terminal_calc_return=int(fd["attr"] == "OUT-Mute"),
                due_tick=clk.event_tick(fd["delay_ms"]), intervals=count,
                updates_including_initial=count+1, observed_active="UNKNOWN", exact_stop_sample="")


def window(wave, begin, end):
    """Remaining *source* signal after each projection, not evidence of audible gain."""
    check(0 <= begin < end and len(wave) > 0, "bad projected interval")
    def peak(index):
        return round(float(np.max(np.abs(wave[index:]), initial=0)), 8)
    return dict(after_start=max(0, len(wave)-begin), after_endpoint=max(0, len(wave)-end),
                source_peak_after_start=peak(begin), source_peak_after_endpoint=peak(end))


def targets(fades, bindings, clocks, pins):
    ix = defaultdict(list)
    for z in bindings:
        ix[z["event"]].append(z)
    sources = {z["sha256"]: z for z in clocks}
    waves, out = {}, []
    for f in fades:
        event = f["event"]
        if f["slots"] == "1":
            check(all(z["slot"] != "1" for z in ix[event]), "another slot 1 placement")
            continue
        tracks = ix[event]
        check(Counter(z["slot"] for z in tracks if z["bus"] != "BGM") == {"4": 1, "38": 1, "48": 1}
              and all(z["slot"] == "50" for z in tracks if z["bus"] == "BGM"), "unexpected ac0904 mix")
        for z in tracks:
            if z["slot"] == "4":
                check(z["bus"] == "SE" and int(z["tick"]) == f["due_tick"], "result SE not aligned")
            if z["slot"] not in ("38", "48"):
                continue
            check(z["origin"] == "event" and z["bus"] == "SE" and z["projected"] == z["nominal"] == "0"
                  and int(z["request"]) in ((716, 717) if z["slot"] == "38" else range(718, 724)),
                  "unexpected pre-fade binding")
            h = z["source_sha256"]
            if h not in waves:
                src = sources[h]
                path = Path(src["path"])
                geo.history.link(pins, path, h)
                waves[h] = clk.base.ogg.exact(path, h, int(src["eos"]))
            check(len(waves[h]) == int(z["length"]), "different source length")
            start = f["due_tick"]*800
            end = start+f["intervals"]*800
            out.append(dict(event=event, fade_parent=f["parent"], slot=z["slot"], play_parent=z["parent"],
                            request=z["request"], source_sha256=h, samples=len(waves[h]), tick_sample=start,
                            end_projection=end, **window(waves[h], start, end), active_at_dispatch="UNKNOWN"))
    check(len(out) == 364 and len({(z["event"], z["slot"]) for z in out}) == 364, "lost fade target")
    return out


def resolve(ops, scope, reqs, records):
    stops, fades, uses = [], [], Counter()
    for z in ops:
        parent, index = int(z["request"]), int(z["command_index"])
        w = reqs[parent][index]
        fields = cmd.decode_operation(w, parent)
        check(all(str(v) == z[k] for k, v in fields.items()), "v454 command changed")
        if z["operation"] == "PLAY":
            continue
        slots = control_slots(*w[:3])
        base = dict(event=z["event"], event_key=z["event_key"], family=z["family"], status=scope[z["family"]],
                    sound_order=z["sound_order"], operation=z["operation"])
        if w[2] & 0xFFFF == 4:
            rec = records[parent, index]
            uses[parent, index] += 1
            check((z["family"] == "ac0904") == (slots == (38, 48)), "wrong fade family")
            fades.append(dict(**base, **rec, **profile(rec)))
        elif w[1]:
            check(w[2] == MASK|2 and w[1] == 1 and parent in (72, 73, 74) and
                  slots[-1] == 33, "unexplained high stop bit")
            stops.append(dict(**base, parent=parent, command=index, mask=hex(w[0] | w[1]<<32),
                              low_slots=z["nominal_slots_1"], slots="|".join(map(str, slots)), added_slot=33))
    outside = {p for p, i in records.keys()-uses.keys()}
    check(len(uses) == 24 and outside == {80, 82, 85, 89, 90, 91, 92, 93, 94, 2072}, "changed fade scope")
    package = [dict(**rec, direct_event_uses=uses[key]) for key, rec in sorted(records.items())]
    return fades, stops, package


def build(root):
    pins = {}
    previous, = geo.readback(root, pins, prev.OUT, V505, ["SUMMARY.json"])
    events, ops = geo.readback(root, pins, matrix.CMD, matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    scope_rows, = geo.readback(root, pins, locks.WATCH, locks.V483, ["FAMILY_SCOPE.csv"])
    bindings, = geo.readback(root, pins, clk.OUT, V459, ["BINDINGS.csv"])
    clocks, = geo.readback(root, pins, clk.base.ogg.OUT, cmd.delivery.guide.story.audit.V436, ["CLOCKS.csv"])
    scope = {z["family"]: z["status"] for z in scope_rows}
    check(len(scope) == 116 and len(events) == previous["direct_event_records"] == 3969
          and len(ops) == previous["direct_event_commands"] == 5908 and len(bindings) == 5417,
          "incomplete event or binding set")
    anchors = native(root, pins)
    slots, reqs, records = unpack_all(root, pins)
    fades, high, package = resolve(ops, scope, reqs, records)
    plays = [z for z in ops if z["operation"] == "PLAY"]
    check(len(slots) == 9951 and all(v[2] != 33 for v in slots.values())
          and len(plays) == 4427 and all(z["nominal_slots_1"] not in ("1", "33") for z in plays),
          "unreviewed potential direct target")
    check(Counter(z["duration_ms"] for z in fades) == {2000: 182, 500: 4, 4000: 13}
          and len({z["event"] for z in fades}) == 199
          and [z["event"] for z in fades if z["status"].startswith("FIRST_WATCH")] == ["ac7210_008"]
          and not any(z["family"] == "ac0912" for z in fades), "event fade drift")
    check(len(high) == 238 and sum(z["family"] == "ac5102" for z in high) == 80, "lost high slots")
    check({(z["ref20"], z["nominal_slots_1"], z["delay_ms"]) for z in plays if z["event"] == "ac6002_016"}
          == {("2132", "3", "0"), ("225", "50", "14520")} and
          [(z["slots"], z["delay_ms"]) for z in fades if z["event"] == "ac6002_016"] == [("1", 10000)],
          "recheck ac6002_016 before excluding the fade")
    body = targets(fades, bindings, clocks, pins)
    summary = dict(anchors=len(anchors), direct_events=len(events), commands=len(ops), package_records=11083,
                   package_op4=len(records), used_op4=24, fade_events=len(fades), out_mute=182, out_off=17,
                   matched_slot_placements=len(body), unique_audio=len({z["source_sha256"] for z in body}),
                   source_past_start=sum(z["after_start"] > 0 for z in body),
                   source_past_endpoint=sum(z["after_endpoint"] > 0 for z in body),
                   signal_past_endpoint=sum(z["source_peak_after_endpoint"] > 0 for z in body),
                   high_stop_masks=len(high), affected_stop_families=len({z["family"] for z in high}),
                   added_slot=33, slot33_sound_ids=0, ac6002_fade_targets_2132=False, group41_direct_fades=0,
                   scope="Nominal targets, not a hardware timeline. Slot 1 may carry prior or external sound. "
                         "Uninterrupted 60 Hz Calc estimates do not establish active state, a device sample or "
                         "the end of an event. No BGM admission or cut inferred.",
                   exact_device_samples=None, render_allowed=False, human_approved=False, upload=False)
    return fam.stages.policy.outputs(summary, pins, ANCHORS=anchors, PACKAGE=package, FADES=fades,
                                     STOP_HIGH=high, TARGETS=body)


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
