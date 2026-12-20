"""Audit default and flagged selector contexts separately, without treating either as a playlist.

Historical reproduction only. Family-level trigger inferences are superseded by
v520r1/v521: the MainDir category is not the DirInfo lookup index. Do not use
these legacy trigger assignments as eligibility or timing evidence.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_call_sign_origins as signals
from .audit_final_media_history import check, sha

paths = signals.paths
geo, fam, stages, matrix = paths.geo, paths.fam, paths.stages, signals.matrix
OUT = "native416_alternate_slots_v502_20261216"
KINDS = {119: "ac4908", 122: "ac4911"}
# Within v462/v498 pinned function bodies; explicit control-flow anchors for the common path.
WORDS = {
    0x4399FA4: "bit 2 before bit 3", 0x4399FB0: "bit 3 before bit 4", 0x4399FC0: "bit 4 reads ordinal",
    0x4399FC8: "bit 7 consults option", 0x4399FD8: "otherwise bit 9 maps to task 8, else 0",
    0x4399FE8: "task 1", 0x4399FF8: "task 2", 0x439A048: "option 4: task 7 instead of 6",
    0x439A228: "replay-adjusted task +4", 0x439A234: "edge field +6 has a different value on repeat",
    0x43B2B54: "read +4 not +6", 0x43B2B84: "outside table: selector 5",
    0x43B2B90: "test byte +95d", 0x43B2B98: "alternate 6",
    0x43B51C8: "byte +8ee", 0x43B51D8: "controller opt-out", 0x43B51DC: "6 can become 5",
    0x43B51E4: "keep elapsed", 0x43B51E8: "keep duration", 0x43B51F4: "expired nonzero bypass",
    0x43B51FC: "keep threshold", 0x43B5204: "lower selector", 0x43B5208: "sentinel 9",
    0x43B5210: "held selector", 0x43B5224: "then Pre",
    0x438C084: "CS1 absent: global kind zero", 0x43C7828: "kind zero preserves base",
    0x43B3E20: "independent active index keep duration", 0x43B3E30: "index keep threshold",
    0x43B3EE8: "retained index", 0x43B50E8: "effective versus last index",
}


def anchors(root, pins):
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    check(ref["sha256"] == geo.duo.abi.GAME, "unexpected playback image")
    pins[str(binary)] = geo.duo.abi.GAME
    paths.native(binary)
    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "changed playback image")
    image = paths.ELFFile(paths.BytesIO(raw))
    decoder = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    funcs = {s["st_value"]: s for s in image.get_section_by_name(".dynsym").iter_symbols()
             if s["st_value"] in stages.FUNCS and s.name.endswith(stages.FUNCS[s["st_value"]])}
    result = []
    for pc, why in sorted(WORDS.items()):
        start, = [a for a, s in funcs.items() if a <= pc < a+s["st_size"]]
        i = next(image.address_offsets(pc, 4))
        op, = decoder.disasm(raw[i:i+4], pc)
        result.append(dict(site=hex(pc), name=funcs[start].name, word=op.bytes.hex(), op=op.mnemonic,
                           args=op.op_str, meaning=why))
    return result


def task(bits, ordinal=0, option4=False):
    """Assume stable reads and no subsequent replay adjustment."""
    check(all(type(n) is int and 0 <= n < 65536 for n in (bits, ordinal)) and type(option4) is bool,
          "input domain")
    if bits & 4:
        return 1
    if bits & 8:
        return 2
    if bits & 16:
        return 3+ordinal if ordinal <= 3 else 3
    if bits & 128:
        return 7 if option4 else 6
    return 8 if bits & 512 else 0


def base(adjusted, alternate=False, lower=False, opt_out=False, keep=None):
    """Model the base Pre field only; a second retention test on the active index is separate."""
    check(type(lower) is bool and type(opt_out) is bool, "selector flags")
    value = stages.trigger_after_replay(adjusted, alternate)
    if value == 6 and lower and not opt_out:
        value = 5
    if keep is not None:
        elapsed, duration, threshold, held = keep
        check(all(type(i) is int and 0 <= i < 2**63 for i in keep)
              and threshold <= 9 and held < 9, "unsupported keep")
        if (duration == 0 or elapsed < duration) and (value < threshold or threshold == 9):
            value = held
    return value


def witnesses():
    # One explicit pre-replay witness per default selector. No need for keep/demotion to cover 0..6.
    return {i: (bits, ordinal, task(bits, ordinal)) for i, (bits, ordinal) in enumerate(
        ((8, 0), (16, 0), (16, 1), (16, 2), (16, 3), (0, 0), (4, 0)))}


def split(row, kind):
    """Index-based: a duplicated name at a second slot is still a second table entry."""
    check(kind in KINDS and row and all(type(i) is int and 0 <= i <= 8 and e for i, e in row.items()),
          "selector domain")
    queries = {}
    for i, (_, _, k) in witnesses().items():
        col = paths.requested(kind, base(k), cs1=False)
        check(i == col, "base task mapping")
        queries[i] = paths.lookup(row, col)
    flagged = {paths.requested(kind, 0, cs1=True, first=b, other=d, latch=l, cce=c)
               for b in (False, True) for d in (False, True) for l in (False, True) for c in (False, True)}
    def invert(values):
        by = defaultdict(list)
        for n, (c, e) in sorted(values.items()):
            if e:
                by[c].append(n)
        return by
    normal = invert(queries)
    special = invert({n: paths.lookup(row, n) for n in flagged})
    check(normal.keys() | special.keys() == row.keys(), "missing effective position")
    return normal, special


def join(items):
    return "|".join(map(str, items))


def build(root):
    pins = {}
    evidence = anchors(root, pins)
    grids, records, _ = paths.contexts.read_grids(root, pins)
    prior, unknown = geo.readback(root, pins, paths.OUT, signals.V498, ["PATHS.csv", "OTHER_PATH.csv"])
    before = {(z["family"], int(z["row"])): z for z in prior if int(z["kind"]) in KINDS}
    checks = witnesses()
    cells, visits, normal, special = [], defaultdict(list), set(), set()
    for z, kind, entries in grids:
        if kind not in KINDS:
            continue
        row = dict(entries)
        f, idx = z["family"], int(z["row"])
        ref = before.pop((f, idx))
        a, b = split(row, kind)
        check(f == KINDS[kind] and z["assignments"] == ref["direct"] and
              all(paths.lookup(row, i)[1] == ref["effective_"+str(i)] for i in range(9)), "row mismatch")
        for c, e in entries:
            if a[c]:
                normal.add(e)
            if b[c]:
                special.add(e)
            how = "BOTH" if a[c] and b[c] else "BASE_ONLY" if a[c] else "FLAG_ONLY"
            item = dict(family=f, row=idx, col=c, event=e, signature=records[e]["signature"],
                        via_base=join(a[c]), via_flag=join(b[c]), scope=how, base_tasks=join(checks[i][2] for i in a[c]),
                        observed=False, render_allowed=False)
            visits[e].append(item)
            cells.append(item)
    check(not before and len({(z["family"], z["row"]) for z in cells}) == 310, "missing row")
    missing = geo.keyed(unknown, "event")
    check(set(missing) == normal-special and special-normal == {"ac4908_014"}, "event coverage")
    tracks = []
    for e, uses in sorted(visits.items()):
        if e in missing:
            check(missing[e]["exclude_event"] == "False" and join(u["row"] for u in uses) == missing[e]["rows"],
                  "scope differs from v498")
        tracks.append(dict(event=e, direct=len(uses), base=e in normal, flagged=e in special,
                           raw_columns=join(sorted({u["col"] for u in uses})),
                           row_col=join(str(u["row"])+":"+str(u["col"]) for u in uses),
                           voice_sites=records[e]["voice"], issues=records[e]["issues"], render_allowed=False))
    exceptions = [u for u in cells if u["event"] in missing]
    summary = dict(events=len(visits), occupied=len(cells), cells=Counter(z["scope"] for z in cells),
        default_events=len(normal), flagged_events=len(special), shared_events=len(normal & special),
        base_only_events=len(normal-special), flagged_only_events=sorted(special-normal),
        base_only_event_rows=len({(u["family"], u["row"]) for u in exceptions}),
        base_only_event_slots=Counter(str(u["col"]) for u in exceptions),
        render_allowed=False, human_approved=False, upload=False,
        scope="Separate conditional lookups. Assumes populated row, unchanged tasks, both keep paths bypassed, "
              "no macro or external overrides. Not a joint trace, reachability proof or playback count.")
    check(len(cells) == 1266 and summary["cells"] == {"BOTH": 474, "BASE_ONLY": 634, "FLAG_ONLY": 158}
          and len(normal) == 78 and len(special) == 58 and len(exceptions) == 211
          and summary["base_only_event_rows"] == 175, "population")
    return fam.stages.policy.outputs(summary, pins, ANCHORS=evidence, EVENTS=tracks, SLOTS=cells,
        WITNESSES=[dict(bits=bits, ordinal=ord_, task=k, base=i, observed=False)
                   for i, (bits, ord_, k) in checks.items()])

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
