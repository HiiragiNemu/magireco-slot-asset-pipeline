"""Cross-check ac5102 pattern records, visible prompt starts and source placement clocks.

Field values are compared numerically: no unit conversion or playback time is inferred.
"""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
import struct

import numpy as np
from elftools.elf.elffile import ELFFile

from . import audit_native416_category_queries as query
from .audit_final_media_history import check, sha

geo, fam, stages, cat = query.geo, query.fam, query.stages, query.cat
OUT = "ac5102_pattern_alignment_v522_20261216"
V521 = "9864DA09DFADCC6C08186A51D244F6DB6C59F74B41942296BB6B0DEFEBDEB104"
V519 = "879E298D6AF607198BDD225FB23CD4DDB6FF632AA7F00981DAC0914E2D72950E"
V461 = "7670637886C9B3817CF836EE46F1B20C644BE96E8DA0DD03A4E55157EC381D60"
CODES = {"oshite_001": 81, "rengeki_002": 82, "nagaoshi_003": 85, "renda_004": 86}
WIDTH = 48


def table(read, address, limit):
    records = []
    for i in range(limit+1):
        block = read(address+WIDTH*i, WIDTH)
        check(len(block) == WIDTH, "truncated descriptor")
        fields = struct.unpack("<6Q", block)
        if not any(fields):
            return records
        records.append(fields)
    raise ValueError("unterminated descriptors")


def validate(column, records, site, voices):
    check(column in (0, 2, 4, 7) and records, "selector")
    if column == 7:
        check(records == [(0, 256, 65537, 0, 0, 256), (0, 256, 65538, 0, 0, 256)]
              and not site and not voices, "expected control pair")
        return ""
    check(all((b, c, e, f) == (128, 65536+i, 0, 256)
              for i, (_, b, c, _, e, f) in enumerate(records)), "field layout")
    code = records[0][3]
    check(records[0][0] == 0 and code in (range(765, 785, 2) if column == 0 else range(785, 795)),
          "primary record")
    if not site:
        check(not voices and (len(records) == 1 or column == 2 and len(records) == 2),
              "unexpected extra record")
    else:
        check(column == 4 and len(records) in (2, 3) and records[1][3] == CODES[site["kind"]],
              "prompt class")
        frame = int(site["before"])
        check(sorted((v["bus"], int(v["slot"]), int(v["start"])) for v in voices)
              == [("SE", 25, frame*1600), ("VOICE", 29, frame*1600)], "prompt source clocks")
        check(records[1][0]-frame == 5, "record/start relation")
    if len(records) > 1+int(bool(site)):
        check(records[-1][0] == 0 and records[-1][3] == code+10, "secondary identity")
    return records[1][0] - int(site["before"]) if site else ""


def extract(read, refs, patterns, grids, sites, prompts):
    visits, entries = [], []
    identities = defaultdict(set)
    for pat in patterns:
        row, addr = int(pat["row"]), int(pat["master_commands"], 16)
        check(int(pat["category"]) == 82 and int(pat["kind"]) == 142 and
              int(pat["dir_no"]) == row+1, "wrong family")
        outer = table(read, addr, 4)
        check([x[0] for x in outer] == sorted(grids[row]), "master selector drift")
        for idx, record in enumerate(outer):
            col = record[0]
            check(record[1:] == (32768, 0, 0, 0, 256), "outer structure")
            event = grids[row][col]
            ptr = addr + WIDTH*idx + 24
            check(ptr in refs and refs[ptr][0] == 1027, "missing inner relocation")
            inner = refs[ptr][1]
            data = table(read, inner, 3)
            identities[event].add(inner)
            site = sites.get(event)
            delta = validate(col, data, site, prompts.get(event, []))
            visits.append(dict(row=row, column=col, event=event, outer=hex(ptr-24), inner=hex(inner),
                               entries=len(data), kind=site["kind"] if site else "",
                               button_start=site["before"] if site else "", field0=data[1][0] if site else "",
                               numeric_delta=delta, units_proven=False, shift_authorized=False))
            for i, (a, b, c, d, e, f) in enumerate(data):
                entries.append(dict(row=row, column=col, event=event, ordinal=i, address=hex(inner+WIDTH*i),
                                    field0=a, field8=b, field16=c, field24=d, field32=e, field40=f))
    check(all(len(x) == 1 for x in identities.values()) and
          len({next(iter(x)) for x in identities.values()}) == len(identities), "aliasing descriptors")
    return visits, entries


def build(root):
    pins = {}
    patterns, = geo.readback(root, pins, cat.OUT, query.V520, ["PATTERNS.csv"])
    cells, = geo.readback(root, pins, query.OUT, V521, ["POSITIONS.csv"])
    sites, = geo.readback(root, pins, "ac5102_prefix_boundaries_v519_20261216", V519, ["SITES.csv"])
    placements, = geo.readback(root, pins, "ac5102_content_closure_v461_20261216", V461, ["PLACEMENTS.csv"])
    grids, prompts = defaultdict(dict), defaultdict(list)
    for z in cells:
        if z["family"] == "ac5102":
            row, col = int(z["row"]), int(z["col"])
            check(col not in grids[row] and z["in_query"] == "True", "position")
            grids[row][col] = z["event"]
    for z in placements:
        if z["slot"] in ("25", "29"):
            prompts[z["event"]].append(z)
    index = geo.keyed(sites, "event")
    check(set(grids) == set(range(180)) and set(index) == set(prompts) and len(index) == 120,
          "prompt census")
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    raw = binary.read_bytes()
    check(sha(raw) == ref["sha256"] == geo.duo.abi.GAME, "wrong game")
    pins[str(binary)] = geo.duo.abi.GAME
    elf = ELFFile(BytesIO(raw))
    rel = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
    subset = [z for z in patterns if z["family"] == "ac5102"]
    addresses = [int(x["master_commands"], 16) for x in subset]
    data = rel[(rel[:, 0] >= min(addresses)) & (rel[:, 0] < max(addresses)+240)]
    refs = {int(a): (int(t), int(v)) for a, t, v in data}
    check(len(refs) == len(data), "ambiguous pointer")

    def read(addr, n):
        pos = next(elf.address_offsets(addr, n))
        return raw[pos:pos+n]

    visits, entries = extract(read, refs, subset, grids, index, prompts)
    covered = {z["event"] for z in visits if z["kind"]}
    counts = Counter(z["kind"] for z in visits if z["kind"])
    check(covered == set(index) and counts == {key: 40 for key in CODES} and
          len(visits) == 650 and len(entries) == 1090 and len({z["inner"] for z in visits}) == 260 and
          {(z["row"], z["column"]) for z in visits} == {(k, c) for k, g in grids.items() for c in g},
          "descriptor totals")
    summary = dict(visits=len(visits), records=len(entries), unique_inner=260, button_events=len(covered),
                   prompt_positions=dict(counts), control_pairs=sum(z["column"] == 7 for z in visits),
                   field0_minus_prompt_start=5, apply_as_shift=False, units_proven=False, render_allowed=False,
                   human_approved=False, upload=False,
                   scope="Field 0 minus button start is a numerical relation, not evidence of five frames of delay. "
                         "The second record is not a proven cue, duration or stop clock.")
    return stages.policy.outputs(summary, pins, POSITIONS=visits, RECORDS=entries)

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
