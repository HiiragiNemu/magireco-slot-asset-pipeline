"""Join MainDir's category to the DirInfo kind via the actual play-pattern table.

Only a fresh object with a stable category/DirNo is covered. No choice or time is observed.
"""
import argparse
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import struct

import numpy as np
from elftools.elf.elffile import ELFFile

from . import audit_native416_main_selector_paths as old
from .audit_final_media_history import check, sha

geo, fam, stages = old.geo, old.fam, old.stages
OUT = "native416_controller_categories_v520r1_20261216"
V454 = "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286"
WATCH = "native416_review_inventory_v483_20261216"
V483 = "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52"
MASTER = 0x44FACD8
CREATE = "_ZN28C_DirectionControllerMainDir8fnCreateElPK33tagDirectionControllerPlayPattern"
# The file is pinned as a whole; record the exact instruction spans used to interpret its tables.
SPANS = {
    "main_master_init": (0x43C69A4, 0x43C6A00),
    "master_readers": (0x43C5B24, 0x43C5B8C),
    "master_lookup_and_fresh_call": (0x43C6F78, 0x43C7370),
    "create_by_number": (0x43C5CD8, 0x43C5D18),
    "main_create": (0x43C5D98, 0x43C5DD0),
    "base_load_pattern": (0x43C5E60, 0x43C5F2C),
    "trigger": (0x43C7804, 0x43C7E20),
}


def dispatch(jump, category):
    check(type(category) is int and 0 <= category <= 65535 and len(jump) == 238, "invalid category")
    if not 23 <= category <= 141:
        return 0x43C7864
    return 0x43C7854 + 4*struct.unpack_from("<H", jump, 2*(category-23))[0]


def validate_pattern(halfwords, label, family, kind, n, row):
    check(halfwords == (row, kind, n, 9, 0) and label == f"{family}_P{row+1:03d}",
          "pattern does not match grid")


def evidence(binary, by_kind):
    old.native(binary)  # v498 verifies the code and jump-table bytes, not its family associations.
    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "changed image")
    elf = ELFFile(BytesIO(raw))
    sym = elf.get_section_by_name(".dynsym")
    rel = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
    init = elf.get_section_by_name(".init_array")
    check(init["sh_addr"] <= 0x4B8E720 < init["sh_addr"]+init["sh_size"], "initializer range")
    keep = ((rel[:, 0] >= MASTER) & (rel[:, 0] < 0x4700000)) | np.isin(
        rel[:, 0], [0x4B8E720, 0x4B8FCC8, 0x4B8FCA0])
    slots = {int(a): (int(t), int(v)) for a, t, v in rel[keep]}
    check(len(slots) == int(keep.sum()), "ambiguous relocation")

    def relative(at):
        t, value = slots[at]
        check(t == 1027 and value > 0, "relative expected")
        return value

    def symbol(at, form, name):
        t, value = slots[at]
        check(t & 0xFFFFFFFF == form and value == 0 and sym.get_symbol(t >> 32).name == name,
              "wrong external symbol")

    def read(pc, size):
        pos = next(elf.address_offsets(pc, size))
        return raw[pos:pos+size]

    check(relative(0x4B8E720) == 0x43C69A4, "wrong initializer")
    symbol(0x4B8FCC8, 1025, "g_usMainDirKind")
    symbol(0x4B8FCA0, 1025, "g_usMainDirNo")
    anchors = []
    dis = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    for reason, (start, end) in SPANS.items():
        data = read(start, end-start)
        instructions = list(dis.disasm(data, start))
        check(len(instructions)*4 == end-start, "short instruction span")
        anchors.append(dict(scope=reason, start=hex(start), end_exclusive=hex(end), sha256=sha(data),
                            instructions=len(instructions)))
    jump = read(0x1571D24, 238)
    check(sha(jump) == old.SWITCH, "wrong branch table")
    categories, patterns = [], []
    for i in range(119):
        master = MASTER + 40*i
        category, tag, count = struct.unpack("<H14xH14xH6x", read(master, 40))
        symbol(master+8, 257, CREATE)
        base = relative(master+24)
        kind = struct.unpack("<H", read(base+2, 2))[0]
        families = {z["base_name"] for z in by_kind[kind]}
        check(len(families) == 1 and count and tag in (0, 9), "incorrect descriptor")
        family, = families
        for row in range(count):
            pos = base + row*32
            label = read(relative(pos+24), 64).split(b"\0", 1)[0].decode("ascii")
            validate_pattern(struct.unpack("<4HQ", read(pos, 16)), label, family, kind, count, row)
            patterns.append(dict(family=family, category=category, dir_no=row+1, kind=kind, row=row,
                                 pattern=hex(pos), master_commands=hex(relative(pos+16)), label=label))
        target, legacy = dispatch(jump, category), dispatch(jump, kind)
        categories.append(dict(family=family, category=category, kind=kind, rows=count, category_ptr=hex(master),
                               patterns=hex(base), tag=tag, target=hex(target), if_kind_used=hex(legacy),
                               different_target=target != legacy, observed=False))
    for k in ("category", "kind", "family"):
        check(len({z[k] for z in categories}) == 119, "non-unique "+k)
    return categories, patterns, anchors


def group_index(groups, scope):
    # Do not parse titles: ac7109 shares a heading with ac7108, and ac4913 follows a space.
    mapping = {}
    for z in groups:
        group = str(int(z["group"])).zfill(2)
        check(mapping.setdefault(z["family"], group) == group, "ambiguous watch group")
    check(set(mapping) == {k for k, v in scope.items() if v.startswith("FIRST_WATCH")}, "watch scope")
    return mapping


def assess(events, groups, categories, cells):
    mapping = {z["kind"]: z for z in categories}
    items = defaultdict(list)
    for event in events:
        keys = [tuple(map(int, visit.split(":"))) for visit in event["selector_visits"].split("|")]
        check(keys and len({k for k, _, _ in keys}) == 1 and len(set(keys)) == len(keys), "visit keys")
        for key in keys:
            z = cells[key]
            check((z["scene_name"], z["code_ascii_le"], int(z["event_info_index"])) ==
                  (event["event"], event["event_key"], int(event["event_info"])), "visit mismatch")
        items[event["family"]].append((keys[0][0], event["status"], len(keys)))
    out = []
    for family, entries in sorted(items.items()):
        (kind, status), = {(k, s) for k, s, _ in entries}
        main = mapping.get(kind)
        impact = ("NOT_MAIN_TABLE" if main is None else
                  "DIFFERENT_TARGET" if main["different_target"] else "SAME_TARGET")
        out.append(dict(family=family, kind=kind, category=main["category"] if main else "",
                        status_v454=status, group_v483=groups.get(family, ""), events=len(entries),
                        visits=sum(n for _, _, n in entries), comparison=impact, video_error_proven=False))
    return out


def build(root):
    pins = {}
    refs = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    check(refs["binary"]["sha256"] == geo.duo.abi.GAME, "source identity")
    pins[str(binary)] = geo.duo.abi.GAME
    routes = geo.pinned(pins, Path(refs["routes"]["path"]), refs["routes"]["sha256"])
    by_kind = defaultdict(list)
    for route in routes:
        by_kind[int(route["kind"])].append(route)
    categories, patterns, anchors = evidence(binary, by_kind)
    events, = geo.readback(root, pins, "native416_event_commands_v454_20261216", V454, ["EVENTS.csv"])
    primary, members, ledger = geo.readback(root, pins, WATCH, V483,
                                            ["FIRST_WATCH.csv", "GROUP_FAMILIES.csv", "FAMILY_SCOPE.csv"])
    scope = {z["family"]: z["status"] for z in ledger}
    groups = group_index(primary+members, scope)
    check(len(primary) == len(set(groups.values())) == 30 and len(groups) == 32 and
          len(scope) == len(ledger) == 116 and scope["ac1101"] == "HOLD", "inventory change")
    cells = {(int(z["kind"]), int(z["row_index"]), int(z["selector_raw"])): z for z in routes}
    check(len(cells) == len(routes), "duplicate catalog cell")
    impact = assess(events, groups, categories, cells)
    kinds = {z["kind"] for z in categories + impact}
    check(scope.keys()-{z["family"] for z in impact} == {"ac7111"}, "unmapped family")
    impact.append(dict(family="ac7111", kind="", category="", status_v454="", group_v483="",
                       events=0, visits=0, comparison="NO_V454_GRID", video_error_proven=False))
    for z in impact:
        z["status_v483"] = scope[z["family"]]
    grids = stages.policy.grids(binary, {k: by_kind[k] for k in kinds})
    for z in categories:
        g = grids[z["kind"]]
        check(len(g) == z["rows"] and all(len(row) == 9 for row in g), "grid shape")
    affected = {z["family"]: z["group_v483"] for z in impact
                if z["group_v483"] and z["comparison"] == "DIFFERENT_TARGET"}
    check(len(impact) == 116 and len(events) == 3969 and len(patterns) == 6231 and
          affected == {"ac0906": "41", "ac0911": "22", "ac0912": "41", "ac5101": "38"},
          "watch scope changed")
    summary = dict(main_categories=len(categories), patterns=len(patterns), audited_families=len(impact),
                   audited_events=len(events), visits=sum(z["visits"] for z in impact),
                   without_v454_grid="ac7111", first_watch_groups=len(set(groups.values())),
                   kind_differs=sum(z["kind"] != z["category"] for z in categories),
                   target_differs=sum(z["different_target"] for z in categories),
                   different_target_first_watch=affected, image=geo.duo.abi.GAME,
                   scope="Supersedes kind-as-trigger joins, not grid cells. Fresh creation, stable globals only. "
                         "No playback trace, reachability, completeness or media defect inferred.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, ANCHORS=anchors, CATEGORIES=categories, PATTERNS=patterns, IMPACT=impact)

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
