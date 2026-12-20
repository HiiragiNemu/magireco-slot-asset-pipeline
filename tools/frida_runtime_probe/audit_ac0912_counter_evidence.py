"""Cross-check group 41's deferred counter across the 244 ac0912 patterns.

A static macro, a named sound command and an audible recording are different facts.
No guessing a payout, pressing buttons, rendering or audio replacement.
"""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
import struct

import numpy as np
from elftools.elf.elffile import ELFFile

from . import audit_ac5102_pattern_alignment as align
from . import audit_native416_event_commands as commands
from . import resolve_ac7206_event_audio_authority as div
from .audit_final_media_history import check, sha

geo, fam, stages, cat = align.geo, align.fam, align.stages, align.cat
OUT = "ac0912_counter_evidence_v524_20261216"
V441 = "A05B1B1CAC83AC95CEDA2A555974369552C62DACC0C5AA4430A642AE46958E2C"
COUNTER = "ac0912_188"
BUTTON = "ac0912_190"
TARGETS = ("ac8050_null_uwa_suji_keta",) + tuple(f"ac8050_tx_count_uwa_suji_{p:04d}" for p in (1, 10, 100, 1000))
DECIMAL = ("Keta1", "XXX1", "XX1X", "X1XX", "1XXX")
BRANCHES = {
    0x43B5F6C: "16Macro_CHOICE_SET", 0x43B5FB0: "19Macro_SND_FADE_PLAY",
    0x43B5FF0: "15Macro_CLEAR_IDX", 0x43B6164: "14Macro_LED_PLAY",
    0x43B61BC: "17Macro_SND_SE_PLAY", 0x43B623C: "14Macro_CALL_TBL", 0x43B6298: "14Macro_CALL_TBL",
}


def choices(value):
    """Stable uint16 input. -1 is the callback result, not a claim about glyph visibility."""
    check(type(value) is int and 0 <= value <= 65535, "counter word")
    tens = value*0xCCCD >> 19
    hundreds = (value >> 2)*0x147B >> 17
    thousands = (value >> 3)*0x20C5 >> 20
    return (sum(value >= n for n in (10, 100, 1000)), value-10*tens,
            tens-10*(tens*0x199A >> 16) if value >= 10 else -1,
            hundreds-10*(hundreds*0x199A >> 16) if value >= 100 else -1,
            thousands-10*(thousands*103 >> 10) if value >= 1000 else -1)


def normal(value):
    check(type(value) is int and 0 <= value <= 65535, "sound selector")
    return 1049+sum(value >= n for n in (10, 50, 100, 300))


def eligible(previous, current, tick, flag, skip):
    """AnalyzeCallTableAll, for the current bank and a nonzero enabled opcode."""
    check(-1 <= previous and current >= 0 and 0 <= tick < 65536 and
          type(skip) is bool and flag in (0, 256, 257), "call table state")
    return previous < tick and (bool(flag >> 8) if skip else tick <= current)


def samples():
    results = []
    for value in range(65536):
        v = choices(value)
        ref = (min(3, len(str(value))-1),) + tuple(value//n % 10 if value >= n or n == 1 else -1
                                                  for n in (1, 10, 100, 1000))
        check(v == ref, "decimal logic")
        if value in (0, 4, 5, 9, 10, 49, 50, 99, 100, 299, 300, 999, 1000, 9999, 10000, 65535):
            results.append(dict(synthetic_word=value, length_index=v[0], units=v[1], tens=v[2],
                                hundreds=v[3], thousands=v[4], normal_code=normal(value), observed=False))
    return results


def row_scope(row, choice):
    ix = int(row["row"])
    actual = {k: row["slot_"+str(k)] for k in range(9) if row["slot_"+str(k)]}
    check(0 <= ix < 244 and actual == choice and row["entry"] == actual.get(8 if ix >= 122 else 1)
          and row["wheel"] == actual.get(2) and row["result"] == actual.get(4), "guide grid drift")
    check((actual.get(7) == COUNTER) == (row["lock_frame"] == "40") == (5 in actual) ==
          (row["title"] in ("S_uwa", "L_uwa")), "wrong counter context")
    check((actual.get(0) == "ac0912_191") == (ix >= 122), "entry mismatch")
    return actual


def bind_native(raw, patterns, rows, grids, aux):
    elf = ELFFile(BytesIO(raw))
    sym = elf.get_section_by_name(".dynsym")
    plt = elf.get_section_by_name(".plt")
    calls = {plt["sh_addr"]+32+16*i: sym.get_symbol(x["r_info_sym"]).name
             for i, x in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    dis = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)

    def read(addr, n):
        pos = next(elf.address_offsets(addr, n))
        return raw[pos:pos+n]

    def ops(pc, n):
        return list(dis.disasm(read(pc, n), pc))

    rel = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
    data = rel[(rel[:, 0] >= 0x4570000) & (rel[:, 0] < 0x4590000)]
    refs = {int(a): (int(t), int(v)) for a, t, v in data}
    check(len(refs) == len(data), "duplicate relocation")

    def relative(pc):
        t, val = refs[pc]
        check(t == 1027, "expected relative pointer")
        return val

    def text(addr):
        value, sep, _ = read(addr, 80).partition(b"\0")
        check(bool(sep), "unterminated name")
        return value.decode("ascii")

    def function(pc):
        info, addend = refs[pc]
        check((info & 0xFFFFFFFF) == 257 and addend == 0, "function pointer")
        ptr = sym.get_symbol(info >> 32)
        check(ptr["st_info"]["type"] == "STT_FUNC" and ptr["st_size"], "function expected")
        return ptr.name, ptr["st_value"], sha(read(ptr["st_value"], ptr["st_size"]))

    check(struct.unpack("<qq", read(0x143EAE0, 16)) == (0, -1), "initial call clock")
    for pc, op, args in (
            (0x43BC948, "cmp", "w8, #0x1f"), (0x43B5F1C, "and", "x8, x2, x1"),
            (0x43B5FC8, "cmp", "x8, #0x80"), (0x43B5FE4, "mov", "w2, #2"),
            (0x43B628C, "mov", "w2, #1"), (0x43B6230, "mov", "w2, #2"),
            (0x43C1E24, "ldrb", "w10, [x1, #0x20]"), (0x43B5BB8, "ldrb", "w8, [x26, #0x29]"),
            (0x43B5C10, "cmp", "x27, x9"), (0x43B5C18, "cmp", "x28, x9"),
            (0x43B5CF8, "cmp", "x27, x9"), (0x43B5D00, "cmp", "x28, x9")):
        inst, = ops(pc, 4)
        check((inst.mnemonic, inst.op_str) == (op, args), f"call clock or device branch at {pc:#x}")
    for pc, marker in BRANCHES.items():
        inst, = ops(pc, 4)
        check(inst.mnemonic == "bl" and marker in calls[int(inst.op_str[1:], 0)], "macro dispatch")
    check(sha(read(0x43B7E34, 0x43B800C-0x43B7E34)) ==
          "B4CBA4F71E3F9AC06B2D930881BFDA24731A5FF3F3C9ECFCBB1F53E2EE08B0AE", "digit bodies")
    check([text(k) for k in (0x133A577, 0x13D2688, 0xF9C33E, 0x12C8523, 0x12538B6)]
          == [str(x) for x in range(1049, 1054)], "normal command names")
    direct = set()
    for pc in range(0x43BC950, 0x43BCB90, 32):
        block = ops(pc, 32)
        check(block[1].op_str == "w8, [x0, #0xa76]" and block[2].mnemonic == "cmp" and
              block[3].mnemonic == "b.ne" and int(block[3].op_str[1:], 0) == pc+32 and
              block[4].op_str == "x0, #0x141f000" and block[5].op_str == "x0, x0, #0x632" and
              block[-1].mnemonic == "ret", "button comparison")
        direct.add(int(block[2].op_str.split("#")[1], 0))
    check(text(0x141F632) == "26495" and len(direct) == 18, "button return")
    seen, uses, layers, links = defaultdict(set), [], [], []
    for i, p in enumerate(patterns):
        check((int(p["category"]), int(p["kind"]), int(p["row"]), int(p["dir_no"])) ==
              (31, 37, i, i+1), "numbering")
        g = row_scope(rows[i], grids[i])
        start = int(p["master_commands"], 16)
        outer = align.table(read, start, 10)
        check([c for c, op, *_ in outer if op == 32768] == sorted(g), "missing LED position")
        check([w for w in outer if w[1] == 16777216] ==
              ([(4, 16777216, 65536, 4, 40, 0)] if 7 in g else []), "keep header")
        for idx, (col, op, b, d, e, flag) in enumerate(outer):
            event = g[col]
            if event not in aux:
                continue
            ptr = relative(start+48*idx+24)
            inner = align.table(read, ptr, 5)
            seen[event].add((op, flag, ptr))
            if event != COUNTER:
                if op == 8192:
                    check(col == 0 and flag == 257 and inner == [(0, 4, 65536, 0, 0, 257)] and
                          text(relative(ptr+24)) == "295", "fade descriptor")
                else:
                    check(op == 32768 and inner == [(5, 128, 65538, 81, 0, 256)], "button LED")
            links.append(dict(row=i, column=col, event=event, outer=hex(start+48*idx),
                              opcode=hex(op), bank_flag=flag & 255, inner=hex(ptr), count=len(inner)))
        if 7 in g:
            uses.append(dict(row=i, dir_no=i+1, entry_button=g.get(0, ""), entry=rows[i]["entry"],
                             panel=rows[i]["panel"], result=g[4], button=g[5], counter=g[7],
                             qb_direct_match=i+1 in direct, qb_code="26495" if i+1 in direct else "",
                             fallback_unresolved=i+1 not in direct, rendered=False))
    check(direct <= {z["dir_no"] for z in uses if z["button"] == BUTTON}
          and len(uses) == 72 and len({z["result"] for z in uses}) == 12, "guide button rows")
    check({k: len(v) for k, v in seen.items()} == {"ac0912_187": 1, COUNTER: 3, "ac0912_189": 1,
                                                  BUTTON: 1, "ac0912_191": 2}, "descriptor alias")
    check(seen[COUNTER] == {(8192, 257, 0x458C218), (8192, 256, 0x458C338),
                            (32768, 256, 0x458C3F8)}, "ungrouped counter macros")
    check(align.table(read, 0x458C218, 5) == [(0, 4194304, 196608, 0, 0, 257)]*5, "digit layout")
    for idx, target in enumerate(TARGETS):
        addr = 0x458C218+48*idx
        fn, at, digest = function(addr+24)
        check(text(relative(addr+32)) == target and fn.endswith("fnUwaGmCmn"+DECIMAL[idx]+"ChoiceSetv")
              and at == (0x43B7E34, 0x43B7ECC, 0x43B7EFC, 0x43B7F54, 0x43B7FB0)[idx], "choice target")
        layers.append(dict(target=target, role=DECIMAL[idx], callback=fn, pc=hex(at), sha256=digest,
                           known_value=False, native_scene_binding=False))
    check(align.table(read, 0x458C338, 3) == [(0, 1, 196608, 0, 0, 0), (0, 1, 65537, 0, 0, 0),
          (0, 1, 196610, 0, 0, 256)] and text(relative(0x458C380)) == "299", "se layout")
    check(align.table(read, 0x458C3F8, 2) == [(0, 128, 196608, 0, 0, 256), (0, 256, 65538, 0, 0, 256)],
          "lamp layout")
    for addr, name, pc in ((0x458C350, "_Z20fnCmnNmlBtnSndcmdSetv", 0x43B8048),
                           (0x458C3B0, "_Z19fnCmnQBBtnSndcmdSetv", 0x43BC388),
                           (0x458C410, "_Z15fnLedFN_Uwanosev", 0x43BBCAC)):
        check(function(addr)[:2] == (name, pc), "macro callback")
    conditional = []
    for bank, start, n in [(1, 0x458C218, 5), (0, 0x458C338, 3), (0, 0x458C3F8, 2)]:
        for i, (tick, op, sel, _, _, flag) in enumerate(align.table(read, start, n)):
            conditional.append(dict(bank=bank, table=hex(start), item=i, tick=tick, opcode=hex(op),
                                    device_index=sel & 65535, flag=flag,
                                    ordinary=eligible(-1, 0, tick, flag, False),
                                    skip=eligible(-1, 0, tick, flag, True),
                                    repeated=eligible(0, 0, tick, flag, False), actual_state_known=False))
    check(sum(z["skip"] for z in conditional) == 8 and all(z["ordinary"] and not z["repeated"]
                                                           for z in conditional), "clock coverage")
    return uses, layers, links, conditional


def sound(root, pins, binary):
    _, slots, req, labels = commands.tables(root, pins)
    ids = {100: "295", 104: "299", 8295: "26495", **{q: str(q+605) for q in range(444, 449)}}
    _, buses = div.read_sound_divide_values(binary, {int(ids[q]) for q in ids if q > 104})
    result = []
    for q, label in sorted(ids.items()):
        check([n for n, value in labels.items() if value == label] == [q], "ambiguous name")
        w, = req[q]
        op = commands.decode_operation(w, q)
        bus = ""
        if q > 104:
            sid = int(label)
            channel = commands.channels.validate_leaf(req, slots, q, q, 0, sid)
            bus = div.VOLUME_BUS[buses[sid]]
            check((channel, bus) == ((29, "VOICE") if q == 8295 else (27, "SE")), "sound identity")
        else:
            check((op["operation"], op["nominal_slots_1"]) == (("STOP_CHANNEL", "10") if q == 100
                  else ("STOP_MASK", "8|9|10|22|23|24|25|29")), "control identity")
        result.append(dict(event=COUNTER if q != 100 else "ac0912_191", code=label, request=q, bus=bus,
                           command=op["operation"], slots=op["nominal_slots_1"], invocation_observed=False,
                           allow_mix=False))
    return result


def build(root):
    pins = {}
    patterns, = geo.readback(root, pins, cat.OUT, align.query.V520, ["PATTERNS.csv"])
    cells, = geo.readback(root, pins, align.query.OUT, align.V521, ["POSITIONS.csv"])
    routes, pending = geo.readback(root, pins, "native416_guide_coverage_v441_20261214", V441,
                                   ["ROUTES.csv", "DEFERRED.csv"])
    aux = geo.keyed(pending, "event")
    grids = defaultdict(dict)
    for z in cells:
        if z["family"] == "ac0912":
            check(int(z["col"]) not in grids[int(z["row"])], "duplicate route")
            grids[int(z["row"])][int(z["col"])] = z["event"]
    patterns = [z for z in patterns if z["family"] == "ac0912"]
    index = {int(z["row"]): z for z in routes}
    check(len(routes) == len(grids) == len(patterns) == len(index) == 244 and len(aux) == 5 and
          sum(map(len, grids.values())) == 998 and aux[COUNTER]["secondary"] == "Uwanose",
          "guide census")
    for e, item in aux.items():
        check(set(item["selectors"].split("|")) == {f"{i}:{c}" for i, g in grids.items()
                                                    for c, entry in g.items() if entry == e}, "selector mismatch")
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    raw = binary.read_bytes()
    check(sha(raw) == ref["sha256"] == geo.duo.abi.GAME, "wrong playback file")
    pins[str(binary)] = geo.duo.abi.GAME
    uses, layers, links, conditional = bind_native(raw, patterns, index, grids, aux)
    sounds = sound(root, pins, binary)
    summary = dict(rows=244, cells=998, counter_positions=len(uses), targets=len(layers),
                   counter_buttons=Counter(z["button"] for z in uses), direct_qb=sum(z["qb_direct_match"] for z in uses),
                   fallback_unknown=sum(z["fallback_unresolved"] for z in uses),
                   conditional_play_names=sum(z["command"] == "PLAY" for z in sounds),
                   synthetic_checks=65536, lamp_clock_is_audio=False, mix_authorized=False,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Only static conditional bindings. Fallback states, counter values, clock and runtime "
                         "acceptance unknown. A callback is not a recorded cue. LED calls are not audio stops.")
    return stages.policy.outputs(summary, pins, COUNTERS=uses, LAYERS=layers, SOUNDS=sounds, LINKS=links,
                                 SYNTHETIC=samples(), ELIGIBILITY=conditional)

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
