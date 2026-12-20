"""Cross-check two nine-column selection grids and signal tags against the pinned playback build."""
import argparse
from collections import Counter
from io import BytesIO
from pathlib import Path
import struct

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile
import numpy as np

from . import audit_ac5102_content_closure as prior
from .audit_final_media_history import check, sha

geo, sel, cmd = prior.geo, prior.sel, prior.slots.cmd
policy, sc = sel.base.policy, sel.base.sc
OUT = "native416_selector_stages_v462_20261216"
FAMILIES = {142: ("ac5102", 180, 650), 19: ("ac0404", 28, 70)}
TAG_TABLE = 0x44BE080
TAG_INDEX = {"@MCB": 10, "@TA1": 22, "@CT1": 9, "@TG1": 24, "@TG2": 25}
STAGES = (6, 0, 1, 2, 3, 4)
# Ordered full bodies; the 16th (replay adjustment) is checked separately.
FUNCS = {
    0x438ACE4: "fnGetCallSignFlagEt", 0x438B7F4: "fnSetCallSignFlagER9ST_CSInfo",
    0x438B984: "fnSetCallSignFlagAEER9ST_CSInfo", 0x438C02C: "fnSetGlobalMainDirKindEv",
    0x4399F90: "fnGetTskTrgEv", 0x439A1D4: "fnProcTskMngEv",
    0x43B2B14: "C_SetDirInfo6fnMainEv", 0x43B2B38: "fnSetAnmTrgEv",
    0x43B3C8C: "PlayTableDataEv", 0x43B4E9C: "PlayAnimationEv",
    0x43B519C: "C_DirectionControllerBase3preEv", 0x43B6688: "ChangeAnimationDataElht",
    0x43C42A4: "Fuk5_NmlBtn10SetTriggerEv", 0x43C7588: "MainDir3PreEv", 0x43C7804: "MainDir10SetTriggerEv",
}
BODIES = "332B8FEBBBE658D8E47784777E9C8446481E0D7D1CB8881D01510CF9383C0212"
REPLAY = "BB3E555908EADD75DBD0B3423BC4368FCF686D040D4B8F7D58087D780F2929F6"
CALLS = {
    0x438B8F4: "strcmp", 0x438BA84: "strcmp", 0x439A210: "fnGetTskTrgEv",
    0x439A220: "fnTrgRePlayProcEt", 0x439A278: "C_SetDirInfo6fnMainEv",
    0x43B2B24: "fnSetAnmTrgEv", 0x43B51B0: "SETDIRINFOv",
    0x43C430C: "fnGetCallSignFlagEt", 0x43C76C8: "MainDir10SetTriggerEv",
    0x43C76D0: "PlayTableDataEv", 0x43C7718: "PlayAnimationEv",
    0x43B5104: "fnReqSceneEyhtt", 0x43B6888: "fnGetActiveEventCodeEtlt", 0x43B69E0: "fnGetEventCodeEtlt",
}
ANCHORS = {
    0x4399FC0: "bit 4 path after higher priority tests", 0x439A008: "input halfword +0x928",
    0x439A00C: "ordinal +3", 0x439A010: "check against 3", 0x439A018: "above 3 defaults to 3",
    0x439A060: "replay +2 zero returns input", 0x439A068: "replay +3 zero returns input",
    0x439A228: "store adjusted task at +4", 0x43B2B54: "read task +4",
    0x43B2B58: "subtract one", 0x43B2B6C: "out of table path",
    0x43B2B74: "selector page", 0x43B2B78: "selector table", 0x43B2B7C: "load halfword",
    0x43B2B9C: "store selector", 0x43B51BC: "controller +0x2768", 0x43B5214: "possible keep override",
    0x43B5220: "virtual Pre at +0x40", 0x43B5224: "invoke Pre",
    0x438C054: "138..141 test excludes 142", 0x438C090: "store main kind",
    0x43C781C: "global main kind", 0x43C7820: "subtract 23", 0x43C7824: "unsigned width 118",
    0x43C7828: "outside 23..141 return", 0x43B3EC4: "zero: backtrack active index",
    0x43B3ED0: "effective index at +0xdb8", 0x43B50D4: "backtrack code on non-initial path",
    0x43B50EC: "effective index unchanged: no request here", 0x43B514C: "remember effective index",
    0x438B8C8: "call sign table", 0x438B910: "read stored tag id, not array index",
    0x438B91C: "set flag byte", 0x438BAAC: "alternate flag write", 0x438ACFC: "get flag byte",
    0x43C42BC: "NmlBtn: state +0xa72", 0x43C42C0: "guard 82",
    0x43C4308: "flag 10 argument", 0x43C431C: "button trigger 1", 0x43C4328: "possible reset",
}


def branch_targets(words, address):
    """Immediate B/BL only. Sign-extend imm26 before scaling to a byte offset."""
    sites = np.flatnonzero((words & 0x7C000000) == 0x14000000)
    delta = ((words[sites] & 0x03FFFFFF).astype(np.int64) ^ 0x02000000)-0x02000000
    pc = address+4*sites.astype(np.int64)
    return pc, pc+4*delta


def flag_argument(window):
    # Bounded straight-line shape immediately preceding each call, no inferred indirect paths.
    for i in reversed(window):
        if i.mnemonic == "mov" and i.op_str.startswith("w0, #"):
            return i.address, int(i.op_str[5:], 0)
        check(i.mnemonic in ("str", "strh", "strb", "ldrh", "ldr", "and") and
              not i.op_str.startswith(("w0,", "x0,")), "unbound argument")
    raise ValueError("unresolved call sign")


def native(path):
    data = path.read_bytes()
    check(sha(data) == geo.duo.abi.GAME, "different route image")
    elf = ELFFile(BytesIO(data))
    sym = elf.get_section_by_name(".dynsym")
    rel = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
    plt = elf.get_section_by_name(".plt")
    calls = {plt["sh_addr"]+32+16*i: sym.get_symbol(x["r_info_sym"]).name
             for i, x in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    dis = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)

    def chunk(va, size):
        pos = next(elf.address_offsets(va, size))
        return data[pos:pos+size]

    def target(va, typ):
        (_, info, value), = rel[rel[:, 0] == va]
        check(int(info) & 0xffffffff == typ, "relocation type")
        return sym.get_symbol(int(info) >> 32).name, int(value)

    for va, name in ((0x4B8FC60, "s_abCallSignFlagE"), (0x4B8FCC8, "g_usMainDirKind"),
                     (0x480E790, "C_DirectionControllerBase3preEv"), (0x480E7B8, "MainDir3PreEv")):
        actual, add = target(va, 1025 if va >= 0x4B80000 else 257)
        check(not add and actual.endswith(name), "wrong main/flag binding")
    defs = {**FUNCS, 0x439A058: "fnTrgRePlayProcEt"}
    found = {s["st_value"]: s for s in sym.iter_symbols() if s["st_value"] in defs and
             s.name.endswith(defs[s["st_value"]]) and s["st_info"]["type"] == "STT_FUNC"}
    bodies = {k: chunk(k, found[k]["st_size"]) for k in defs}
    check(sha(b"".join(bodies[k] for k in FUNCS)) == BODIES and sha(bodies[0x439A058]) == REPLAY,
          "changed playback path")
    proof = []
    for pc, why in sorted({**ANCHORS, **CALLS}.items()):
        entry, = [a for a, raw in bodies.items() if a <= pc < a+len(raw)]
        i, = dis.disasm(chunk(pc, 4), pc)
        if pc in CALLS:
            check(i.mnemonic == "bl" and calls[int(i.op_str[1:], 0)].endswith(why), "different call")
        proof.append(dict(pc=hex(pc), symbol=found[entry].name, code=i.bytes.hex(), op=i.mnemonic,
                          operands=i.op_str, evidence=why, function_sha256=sha(bodies[entry])))
    check(struct.unpack("<6H", chunk(0x14C1ED8, 12)) == STAGES, "different phase table")
    flags = []
    for index in range(113):
        p = TAG_TABLE+16*index
        name, loc = target(p+8, 1027)
        flag, = struct.unpack("<H", chunk(p, 2))
        tag, sep, _ = chunk(loc, 32).partition(b"\0")
        check(not name and sep and tag.startswith(b"@") and flag < 113, "tag record")
        flags.append(dict(record=index, entry=hex(p), flag=flag, tag=tag.decode("ascii")))
    by_name = geo.keyed(flags, "tag")
    check(all(by_name[t]["flag"] == f for t, f in TAG_INDEX.items()), "tag identity")
    text = elf.get_section_by_name(".text")
    pcs, destinations = branch_targets(np.frombuffer(text.data(), "<u4"), text["sh_addr"])
    stub, = [a for a, s in calls.items() if s.endswith("fnGetCallSignFlagEt")]
    check(not (destinations == 0x438ACE4).any(), "additional direct reader")
    reads = []
    for pc in map(int, pcs[destinations == stub]):
        seq = list(dis.disasm(chunk(pc-16, 20), pc-16))
        check(len(seq) == 5 and seq[-1].mnemonic == "bl", "unexpected tag reader path")
        arg, flag = flag_argument(seq[:-1])
        tags = "|".join(t["tag"] for t in flags if t["flag"] == flag)
        check(tags, "unmapped reader")
        reads.append(dict(site=hex(pc), argument_at=hex(arg), flag=flag, tags=tags,
                          window_sha256=sha(chunk(arg, pc+4-arg))))
    check(len(reads) == 171 and [x["site"] for x in reads if x["flag"] in (10, 22)] == ["0x43c430c"],
          "signal reader change")
    return proof, flags, reads


def trigger_after_replay(value, bit95d):
    check(type(value) is int and 0 <= value <= 65535 and type(bit95d) is bool, "unsupported task value")
    return STAGES[value-1] if 1 <= value <= 6 else (6 if bit95d else 5)


def replay_row(codes, names, selectors):
    """No keep, reset, initial seek, macro trigger, replay override or external transition."""
    check(len(codes) == 9 and all(0 <= z < 2**63 for z in codes), "unsupported selector domain")
    current = None
    trace = []
    for requested in selectors:
        code = policy.sequence(codes, requested)
        active = next((i for i in range(requested, -1, -1) if codes[i]), None)
        check((code is None and active is None) or (active is not None and codes[active] == code),
              "wrong active event")
        changed = active is not None and current != active
        trace.append((requested, active, names[code] if code else "", changed))
        current = active
    return trace


def stages(routes, grids, known):
    reports, fallback = [], []
    for kind, (family, size, occupied) in FAMILIES.items():
        subset = [x for x in routes if int(x["kind"]) == kind]
        check(len(grids[kind]) == size and len(subset) == occupied and
              all(z["base_name"] == family for z in subset), "grid denominator")
        names = {int(z["code_hex"], 16): z["scene_name"] for z in subset}
        check(len(names) == len(set(names.values())) == (260 if kind == 142 else 16) and
              all(names[int(z["code_hex"], 16)] == z["scene_name"] for z in subset), "event code alias")
        for index, row in enumerate(grids[kind]):
            direct = [names[z] if z else "" for z in row]
            if kind == 142:
                ref = known[index]
                check(ref["row"] == str(index) and direct == [ref.get(f"col_{j}", "") for j in range(9)],
                      "v452 grid changed")
            trace = replay_row(row, names, [trigger_after_replay(t, False) for t in range(2, 7)])
            for asked, actual, event, changed in trace:
                fallback.append(dict(family=family, row=index, task=asked+2, requested=asked, active=actual,
                                     event=event, changed_index_only=changed, measured=False))
            check(not trace[3][-1] and trace[4][-1] and trace[3][2] == trace[2][2], "not a fallback")
            reports.append(dict(family=family, kind=kind, row=index,
                                **{f"col_{i}": name for i, name in enumerate(direct)},
                                active_3=trace[3][2], active_4=trace[4][2],
                                via_2_if_visited=direct[2], ticks_between="UNKNOWN",
                                render_allowed=False))
    return reports, fallback


def build(root):
    pins = {}
    refs = geo.pinned(pins, root/sc.COVER/"SUMMARY.json", sc.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    check(refs["binary"]["sha256"] == geo.duo.abi.GAME, "image mismatch")
    pins[str(binary)] = geo.duo.abi.GAME
    proof, flags, reads = native(binary)
    routes = geo.pinned(pins, Path(refs["routes"]["path"]), refs["routes"]["sha256"])
    grids = policy.grids(binary, {k: [z for z in routes if int(z["kind"]) == k] for k in FAMILIES})
    events, known = geo.readback(root, pins, sel.OUT, prior.audio.prompts.V452, ["EVENTS.csv", "ROWS.csv"])
    rows, steps = stages(routes, grids, known)
    signals = []
    for x in events:
        if x["signal"]:
            tag = x["signal"]
            check((tag, x["column"]) in {("@TA1", "0"), ("@MCB", "4")}, "unexpected tag")
            signals.append(dict(event=x["event"], frame=x["signal_at"], tag=tag, flag=TAG_INDEX[tag],
                                direct_getter="|".join(z["site"] for z in reads if z["flag"] == TAG_INDEX[tag]),
                                advances_to_action_proven=False))
    check(Counter(x["tag"] for x in signals) == {"@MCB": 20, "@TA1": 10}, "tag count")
    indexed = Counter(z["family"] for z in rows if z["col_2"])
    check(indexed == {"ac5102": 130, "ac0404": 14}, "different preparation population")
    summary = dict(selector_rows=len(rows), grid_cells=9*len(rows), occupied=sum(n for _, _, n in FAMILIES.values()),
                   preparation=indexed, signals=len(signals), flags=len(flags), direct_getters=len(reads),
                   tag_read_sites={tag: [z["site"] for z in reads if z["flag"] == flag]
                                   for tag, flag in TAG_INDEX.items()},
                   signal_scope="Static direct calls to the flag getter via its PLT. Not direct byte loads, "
                                "indirect dispatch, other callback systems or proof a flag fired.",
                   path="Bit 4 path after higher priority tests, ordinals 0..3, unchanged after replay, "
                        "no hold or override: selectors 1..4. Task 2 selects 0. No wall clock implied.",
                   render_allowed=False, upload=False, human_approved=False)
    return policy.outputs(summary, pins, ANCHORS=proof, TAGS=flags, READS=reads, SIGNALS=signals,
                          GRID=rows, CONDITIONS=steps)


def run(root, mode):
    docs = build(root)
    cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
