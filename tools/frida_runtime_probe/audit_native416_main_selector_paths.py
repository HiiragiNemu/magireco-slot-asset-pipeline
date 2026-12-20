"""Conditional MainDir selector overrides. No claim that a row or signal ran on device.

Historical reproduction only. Family-level trigger inferences are superseded by
v520r1/v521: the MainDir category is not the DirInfo lookup index. Do not use
these legacy trigger assignments as eligibility or timing evidence.
"""
import argparse
from io import BytesIO
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile

from . import audit_native416_pending_contexts as contexts
from .audit_final_media_history import check, sha

geo, fam, stages = contexts.geo, contexts.fam, contexts.stages
OUT = "native416_main_selector_paths_v498_20261216"
V497 = "F3518215952B5104432A0C8C698F6D848BC670986AFAEF604FD5F0D39CA06AA4"
KINDS = {"ac0913": 38, "ac4904": 115, "ac4908": 119, "ac4911": 122}
TARGET = {38: 0x43C7CD0, 115: 0x43C7864, 119: 0x43C7890, 122: 0x43C7BC4}
SWITCH = "456576FF594DB9887FA67BBBD09CF39B2E2507DF8E1F82BAA10AAB4C67D9F0B9"
# Additional complete function coverage beyond the common v462 playback path.
EXTRA = {
    0x4386BC8: ("fnSetCmnDataEv", "378AC32BF5B33C0029DCC6B5B055FAB08D87AB6ACB7FB43652B62BAF8B22F8B0"),
    0x43897C8: ("fnDataSetDir_CBTNEv", "C7202F1CC3FF2BF50320AC8731F765C4C3249A3C22F3B96B1B64C34F1128D6B0"),
    0x438AFCC: ("fnClearCallSignFlagEt", "8D5155DA7C07C7175806B3299E3812CBC02AA00AE2B3E92DED46CE3C42D276A8"),
    0x439E884: ("C_ObjNml9fnDataSetEv", "B9FCDD0698637B6CC1108D32F7513FA1B743D23A82E4F13ECF2CE6E396BE4EFC"),
    0x43C5D98: ("MainDir8fnCreateElPK33tagDirectionControllerPlayPattern",
                "0927C1A7EB771180955B5544C3DD0A9E92F3529F85B30A381C8CB8F532889B2C"),
    0x43C8FF4: ("MainDir9fnStopANMEv", "562BB65CECD12B9F98D20AE485385A45BC8A0536AFA521365B7D05DD507C3127"),
}
ANCHORS = {
    0x438C068: "119..122 take flag path", 0x438C07C: "global flag index 31",
    0x438C084: "zero flag substitutes global kind zero", 0x438C090: "write global kind",
    0x43C7680: "previous latch", 0x43C768C: "119..122 special range",
    0x43C769C: "read state +b64", 0x43C76A4: "value other than 39 sets latch",
    0x43C76C0: "sticky within this pre path", 0x43C7848: "kind minus 23 indexes jump halfword",
    0x43C7850: "relative jump", 0x43C785C: "common selector 7", 0x43C7860: "selector store",
    0x43C7864: "return path; kind 115 preserves incoming selector",
    0x43C7890: "119 button field +282", 0x43C789C: "select zero or two",
    0x43C78A4: "write before latch", 0x43C78B8: "clear 5 on edge",
    0x43C7BC4: "122 first button field", 0x43C7BC8: "122 second field",
    0x43C7BE4: "third selector takes precedence", 0x43C7BE8: "write before latch",
    0x43C7BFC: "clear 5 on edge", 0x43C7C0C: "clear 7 on edge",
    0x43C7CD0: "38 field +2aa", 0x43C7CDC: "incoming must be 0 or 1", 0x43C7CE4: "select 2",
    0x43C7E08: "flag 35 argument", 0x43C7E14: "flag nonzero leads to 7", 0x43C7E18: "else 8",
    0x43B3EA8: "scan lower columns", 0x43B3ED0: "store effective column",
    0x43B3EE8: "alternative keep path, not modeled", 0x43B50E8: "compare column, not event ID",
    0x43B50EC: "same column suppresses request", 0x43B5104: "candidate scene request",
}
CALLS = {0x439E8DC: "fnSetGlobalMainDirKindEv", 0x4386C74: "fnDataSetDir_CBTNEv",
         0x43C7650: "fnSetCmnDataEv", 0x43C7C04: "fnClearCallSignFlagEt",
         0x43C7E04: "fnClearCallSignFlagEt", 0x43C7E0C: "fnGetCallSignFlagEt",
         0x43C7720: "fnStopANMEv"}


def native(binary):
    # Revalidate v462 code, tag records, reader and MainDir vtable. Also bind the jump table bytes.
    _, flags, reads = stages.native(binary)
    tags = {z["tag"]: z["flag"] for z in flags}
    check([tags[k] for k in ("@CBS", "@CG2", "@CS1", "@CCE")] == [5, 7, 31, 35]
          and any(z["site"] == "0x43c7e0c" and z["flag"] == 35 for z in reads), "flag identity")
    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "changed native input")
    image = ELFFile(BytesIO(raw))
    sym = image.get_section_by_name(".dynsym")
    plt = image.get_section_by_name(".plt")
    calls = {plt["sh_addr"]+32+16*i: sym.get_symbol(x["r_info_sym"]).name
             for i, x in enumerate(image.get_section_by_name(".rela.plt").iter_relocations())}
    def chunk(pc, size):
        offset = next(image.address_offsets(pc, size))
        return raw[offset:offset+size]
    jump = chunk(0x1571D24, 238)
    check(sha(jump) == SWITCH and all(0x43C7854+4*struct.unpack_from("<H", jump, 2*(k-23))[0] == dst
                                     for k, dst in TARGET.items()), "main kind targets")
    defs = {**stages.FUNCS, **{a: v[0] for a, v in EXTRA.items()}}
    bound = {s["st_value"]: s for s in sym.iter_symbols() if s["st_value"] in defs
             and s.name.endswith(defs[s["st_value"]]) and s["st_info"]["type"] == "STT_FUNC"}
    bodies = {k: chunk(k, bound[k]["st_size"]) for k in defs}
    check(sha(b"".join(bodies[k] for k in stages.FUNCS)) == stages.BODIES and
          all(sha(bodies[a]) == h for a, (_, h) in EXTRA.items()), "changed function")
    dis = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    result = []
    for pc, why in sorted({**ANCHORS, **CALLS}.items()):
        entry, = [k for k in bodies if k <= pc < k+len(bodies[k])]
        op, = dis.disasm(chunk(pc, 4), pc)
        if pc in CALLS:
            check(op.mnemonic == "bl" and calls[int(op.op_str[1:], 0)].endswith(why), "different call")
        result.append(dict(pc=hex(pc), symbol=bound[entry].name, instruction=op.mnemonic,
                           operands=op.op_str, evidence=why, sha256=sha(bodies[entry])))
    return result


def requested(kind, incoming, *, cs1=False, first=False, other=False, promote=False, latch=False, cce=False):
    """Incoming is after base override. Latch is read at SetTrigger, not inferred from a row."""
    check(kind in TARGET and type(incoming) is int and 0 <= incoming <= 8 and
          all(type(k) is bool for k in (cs1, first, other, promote, latch, cce)), "selector inputs")
    if kind == 38:
        return 2 if promote and incoming <= 1 else incoming
    if kind == 115 or not cs1:
        return incoming
    if latch:
        return 7 if cce else 8
    return 3 if kind == 122 and other else 2 if first else 0


def lookup(row, requested_col):
    check(type(requested_col) is int and 0 <= requested_col <= 8, "invalid target")
    return next(((i, row[i]) for i in range(requested_col, -1, -1) if i in row), (None, ""))


def probe(z):
    kind = int(z["kind"])
    check(KINDS[z["family"]] == kind, "family mismatch")
    row = {int(c): e for c, e in (s.split(":") for s in z["assignments"].split("|"))}
    check(len(row) == int(z["cells"]) and set(row) <= set(range(9)) and all(row.values()), "cell shape")
    # Independent queries. No inference that either flag, stage or latched state occurs in this row.
    possible = {requested(kind, c, cs1=True, first=b, other=d, latch=l, cce=k)
                for c in range(9) for b in (True, False) for d in (True, False)
                for l in (True, False) for k in (True, False)}
    covered = {lookup(row, n)[1] for n in possible}
    final = [lookup(row, n) for n in (7, 8)]
    return dict(family=z["family"], kind=kind, row=int(z["row"]), target=hex(TARGET[kind]),
                conditional_choices="|".join(map(str, sorted(possible))),
                direct=z["assignments"], **{f"effective_{i}": lookup(row, i)[1] for i in range(9)},
                changed_on_early_promotion=kind == 38 and lookup(row, 0) != lookup(row, 2),
                latch_applies=kind in (119, 122), same_final_index=final[0][0] == final[1][0],
                same_final_id=final[0][1] == final[1][1], repeated=z["repeated_event"],
                repeated_columns=z["repeated_columns"],
                missing_in_flagged_model="|".join(sorted(set(row.values())-covered)),
                render_allowed=False, merge_allowed=False)


def build(root):
    pins = {}
    refs = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    check(refs["binary"]["sha256"] == geo.duo.abi.GAME, "source identity")
    pins[str(binary)] = geo.duo.abi.GAME
    evidence = native(binary)
    source, = geo.readback(root, pins, contexts.OUT, V497, ["ROWS.csv"])
    rows = [probe(z) for z in source if z["family"] in KINDS]
    repeats = [z for z in rows if z["repeated"]]
    check(len(repeats) == sum(bool(z["repeated_event"]) for z in source), "unclassified repeat")
    totals, exceptions = {}, []
    for f, k in KINDS.items():
        subset = [z for z in rows if z["family"] == f]
        entries = {item.split(":")[1] for z in subset for item in z["direct"].split("|")}
        hit = {z["effective_"+i] for z in subset for i in z["conditional_choices"].split("|")}
        totals[f] = dict(rows=len(subset), events=len(entries), same_7_8=sum(z["same_final_index"] for z in subset),
                         same_code=sum(z["same_final_id"] for z in subset), uncovered=len(entries-hit))
        for e in sorted(entries-hit):
            exceptions.append(dict(family=f, event=e, rows="|".join(str(z["row"]) for z in subset
                if e in z["missing_in_flagged_model"].split("|")), require_other_path=True, exclude_event=False))
    promoted = [z["row"] for z in rows if z["changed_on_early_promotion"]]
    check(len(rows) == 567 and len(repeats) == 97 and promoted == [9] and
          totals["ac4908"]["same_7_8"] == 284 and totals["ac4911"]["same_7_8"] == 6 and
          totals["ac4908"]["uncovered"] == 19 and totals["ac4911"]["uncovered"] == 2, "path totals")
    summary = dict(totals=totals, ac0913_promoted_rows=promoted, repeated_rows=len(repeats), image=geo.duo.abi.GAME,
        jump_table=SWITCH, render_allowed=False, human_approved=False, upload=False,
        scope="One global-kind and base-selector snapshot. Positive non-initial slots only, no keep, reentry, "
              "external overrides, macro/device playback or observed timing. Clear on latch edge is not a play.")
    return stages.policy.outputs(summary, pins, ANCHORS=evidence, PATHS=rows, REPEATS=repeats, OTHER_PATH=exceptions)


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
