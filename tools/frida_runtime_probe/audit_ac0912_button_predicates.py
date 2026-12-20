"""Audit the entire conditional button voice table, not just its MainDir branch.

A predicate is evaluated against one stable snapshot of the named fields. None
of the synthetic examples are recordings or proof of simultaneous game state.
"""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
import re

from elftools.elf.elffile import ELFFile

from . import audit_native416_prompt_devices as devices
from .audit_final_media_history import check, sha

geo, fam, stages, cat = devices.geo, devices.fam, devices.stages, devices.cat
counter = devices.counter
OUT = "ac0912_button_predicates_v526_20261216"
V525 = "315DA38A73F7D69F920801227E758AF5DE41FA834178FF3DB61BEA40D83ABA3C"
BODY = "6A90876C0790D43BFA5C7A9C12D1A0F84A23354E0DC14CEAAE6F1695C5AFF30B"
MAIN = 0xA72
PAIRS = {MAIN: 0xA76, 0xA9A: 0x1ADC, 0xAA2: 0xAA6, 0xAC2: 0xAC6}
LAST = 0x43C0A34


def parse_chain(instructions, getter):
    """Recognize only this comparison grammar; check *every* fallthrough and return."""
    it = iter(instructions)

    def take(name, operand=None):
        inst = next(it, None)
        check(inst and inst.mnemonic == name and (operand is None or inst.op_str == operand),
              f"expected {name} {operand}, found {inst}")
        return inst

    def compare():
        start = take("bl", getter).address
        operand = take("ldrh").op_str
        match = re.fullmatch(r"w8, \[x0, #(0x[0-9a-f]+)\]", operand)
        check(match, "unexpected comparison source")
        first = next(it)
        if first.mnemonic == "mov":
            check(first.op_str.startswith("w9, #"), "unexpected large constant")
            value = int(first.op_str.split("#")[1], 0)
            take("cmp", "w8, w9")
        else:
            check(first.mnemonic == "cmp" and first.op_str.startswith("w8, #"), "not a value")
            value = int(first.op_str.split("#")[1], 0)
        branch = take("b.ne")
        dest = int(branch.op_str[1:], 0)
        check(branch.address < dest <= LAST and 0 <= value <= 65535, "invalid compare")
        return start, int(match[1], 16), value, branch.address+4, dest

    def epilogue():
        take("ldp", "x29, x30, [sp], #0x10")
        take("ret", "")

    take("stp", "x29, x30, [sp, #-0x10]!")
    cursor = take("mov", "x29, sp").address+4
    flat, seen = [], set()
    while cursor < LAST:
        group, first, kind, after, end = compare()
        check(cursor == group and first in PAIRS and after < end and (first, kind) not in seen,
              "ambiguous group or wrong skip")
        seen.add((first, kind))
        cursor, values = after, set()
        while cursor < end:
            pc, second, number, ret, skip = compare()
            check(pc == cursor and second == PAIRS[first] and skip == ret+16 and
                  skip <= end and number not in values, "predicate does not cover its branch")
            take("adrp", "x0, #0x141f000")
            take("add", "x0, x0, #0x632")
            epilogue()
            values.add(number)
            flat.append(dict(group_pc=hex(group), site=hex(pc), first=first, value=kind,
                             second=second, equals=number, code="26495"))
            cursor = skip
        check(values and cursor == end, "empty branch")
    check(take("mov", "x0, xzr").address == LAST, "no null fallback")
    epilogue()
    check(next(it, None) is None, "unprocessed code")
    return flat


def rules(binary):
    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "wrong playback library")
    elf = ELFFile(BytesIO(raw))
    sym = elf.get_section_by_name(".dynsym")
    plt = elf.get_section_by_name(".plt")
    target, = [s for s in sym.iter_symbols() if s.name == "_Z19fnCmnQBBtnSndcmdSetv"]
    pc, length = target["st_value"], target["st_size"]
    off = next(elf.address_offsets(pc, length))
    source = raw[off:off+length]
    start = next(elf.address_offsets(0x141F632, 6))
    check(pc == 0x43BC388 and length == 18104 and sha(source) == BODY and
          raw[start:start+6] == b"26495\0", "button body or output changed")
    getter, = [plt["sh_addr"]+32+16*i for i, x in enumerate(
        elf.get_section_by_name(".rela.plt").iter_relocations())
        if sym.get_symbol(x["r_info_sym"]).name == "_Z9MSTCOMCBKv"]
    dis = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    decoded = list(dis.disasm(source, pc))
    check(len(decoded)*4 == length, "decoder stopped")
    result = parse_chain(decoded, "#"+hex(getter))
    check(Counter(z["first"] for z in result) == {MAIN: 354, 0xA9A: 1, 0xAA2: 36, 0xAC2: 156} and
          len({z["group_pc"] for z in result}) == 35, "comparison census")
    return result


def decide(predicate, known):
    """Partial snapshot: distinguish a definite match, a possible one and a fully ruled out row."""
    check(known.keys() <= set(PAIRS) | set(PAIRS.values()) and
          all(type(v) is int and 0 <= v < 65536 for v in known.values()), "invalid field snapshot")
    unknown = False
    for z in predicate:
        a, b = z["first"], z["second"]
        if known.get(a, z["value"]) != z["value"] or known.get(b, z["equals"]) != z["equals"]:
            continue
        if a in known and b in known:
            return "RETURNS_26495"
        unknown = True
    return "DEPENDS_ON_OTHER_FIELDS" if unknown else "NULL"


def inspect_rows(predicates, uses, comparisons):
    only_main = [z for z in predicates if z["first"] == MAIN]
    slots = defaultdict(list)
    for z in comparisons:
        if z["slot"] == "29":
            slots[z["row"]].append(z)
    result = []
    for z in uses:
        n = int(z["dir_no"])
        check(n == int(z["row"])+1 and 1 <= n <= 244 and z["counter"] == counter.COUNTER, "numbering")
        fields = {MAIN: 31, 0xA76: n}
        main = decide(only_main, fields)
        state = decide(predicates, fields)
        check((main == "RETURNS_26495") == (z["qb_direct_match"] == "True") and
              ((state == "RETURNS_26495") if main == "RETURNS_26495" else
               state == "DEPENDS_ON_OTHER_FIELDS"), "counter confirmation")
        contacts = slots[z["row"]]
        check(len(contacts) == 1+bool(z["entry_button"]) and
              all(v["bus"] == "VOICE" and v["mask_299"] == "POTENTIAL_MASK" for v in contacts),
              "voice slots")
        result.append(dict(row=n-1, dir_no=n, button=z["button"], result=z["result"], entry=z["entry_button"],
                           direct=main, full=state, source_voices="|".join(v["request"] for v in contacts),
                           potential_same_slot=len(contacts), observed=False, apply=False))
    return result


def build(root):
    pins = {}
    uses, sounds = geo.readback(root, pins, counter.OUT, devices.V524, ["COUNTERS.csv", "SOUNDS.csv"])
    comp, = geo.readback(root, pins, devices.OUT, V525, ["COMPARISONS.csv"])
    sound, = [s for s in sounds if s["code"] == "26495"]
    check((sound["request"], sound["slots"], sound["bus"]) == ("8295", "29", "VOICE"), "voice identity")
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    check(ref["sha256"] == geo.duo.abi.GAME, "wrong image")
    pins[str(binary)] = geo.duo.abi.GAME
    gates = rules(binary)
    rows = inspect_rows(gates, uses, comp)
    tail = [z for z in rows if z["full"] == "DEPENDS_ON_OTHER_FIELDS"]
    special = [z["row"] for z in tail if z["button"] == counter.BUTTON]
    check(len(rows) == len({x["row"] for x in rows}) == 72 and len(tail) == 54 and
          special == [216, 222, 228, 232, 236, 242], "extra branch coverage")
    # Independent records: these comparisons are test vectors, not inferred game observations.
    synthetic = []
    for name, updates in (("NO_MATCH", {}), ("ALTERNATE_1", {0xA9A: 79, 0x1ADC: 3}),
                          ("ALTERNATE_2", {0xAA2: 117, 0xAA6: 57}),
                          ("ALTERNATE_3", {0xAC2: 20, 0xAC6: 109})):
        values = {k: 0 for k in (*PAIRS, *PAIRS.values())}
        values.update(updates)
        for z in rows:
            values.update({MAIN: 31, 0xA76: z["dir_no"]})
            verdict = decide(gates, values)
            check(verdict == ("NULL" if not updates and z in tail else "RETURNS_26495"), "truth table")
            synthetic.append(dict(row=z["row"], synthetic=name, result=verdict, observed=False))
    grouping = defaultdict(list)
    for z in gates:
        grouping[z["first"], z["value"], z["second"]].append(z["equals"])
    groups = [dict(first=hex(a), value=k, second=hex(b), count=len(v), allowed="|".join(map(str, v)))
              for (a, k, b), v in grouping.items()]
    summary = dict(branches=len(gates), tests=len(synthetic), main_conditions=354, other_conditions=193,
                   main_direct=18, secondary_dependent=len(tail), affected_qb_rows=special,
                   possible_slot29_if_secondary_matches=sum(z["potential_same_slot"] for z in tail),
                   ordinary_button_voices=sum("8208" in z["source_voices"].split("|") for z in tail),
                   scope="Complete comparison table under stable reads. 26495 and NULL are the only returns. "
                         "No proof of co-occurrence, device admission, sound stop, or replacement.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, PREDICATES=gates, GROUPS=groups, ROWS=rows, SYNTHETIC=synthetic)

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
