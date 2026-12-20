"""ac1101: join precomputed frame signatures to local audio and page clocks, not a render plan."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_ac1101_picture_deltas as pixels
from . import audit_ac1101_secondary_scope as sound
from .audit_final_media_history import check, sha

geo, fam, prev, draft, clocks = pixels.geo, pixels.fam, pixels.prev, sound.draft, pixels.clocks
OUT = "ac1101_cut_reconciliation_v489_20261216"
V486 = "E3F30E4A67B093A00C705212828F3B0BDC9B0E22FA4C25CF74B7D36402687F9B"
V487 = "32C9BCA7BC8EBB5335C34B34D78A82ADD295F999FAB75C656550EF145CB2F92E"
SPF = 1600
PAD = "ac1101_006"
EMPTY = sha(repr(()).encode())


def offsets(parts, extra):
    """Only add a contiguous missing tail to 006. No inference about the other omitted positions."""
    fresh = [x for x in extra if x["also_in_draft"] == "False"]
    check([(x["event"], int(x["local"])) for x in fresh] == [(PAD, i) for i in range(261, 265)] and
          len({x["rgb"] for x in fresh}) == 4, "different new frames")
    cursor, out = 0, {}
    for z in parts:
        name = z["event"]
        start, end = int(z["out"]), int(z["out_end"])
        pad = len(fresh) if name == PAD else 0
        check(name not in out and cursor == start and start < end and (not pad or end-start == 261),
              "noncontiguous old edit")
        delta = len(fresh) if PAD in out else 0
        out[name] = dict(event=name, prior=start, prior_end=end, out=start+delta, out_end=end+delta+pad,
                         shift=delta, added=pad)
        cursor = end
    check(PAD in out and out[PAD]["prior_end"] == 1676 and cursor == 2588 and len(out) == 13,
          "unknown insertion point")
    return out, fresh


def move_span(a, b, owner, unit=1):
    check(owner["prior"]*unit <= a < b <= owner["prior_end"]*unit, "span crosses edit")
    return a+unit*owner["shift"], b+unit*owner["shift"]


def retime_calls(calls, old, edit, source, table):
    """Do not confuse an alias destination with the place where a prefix is kept."""
    origins = {(z["event"], z["request"]): z for z in source}
    check(len(origins) == len(calls) == 49, "cue coverage")
    updated = []
    for z in calls:
        owner, target = table[z["event"]], table[z["mapped_event"]]
        ref = origins.pop((z["event"], z["request"]))
        count = int(z["samples_kept"])
        out, end = None, None
        if count:
            start = int(z["kept_start"])
            out, end = move_span(start, start+count, owner, SPF)
            check(out == owner["out"]*SPF+int(ref["local"]) and
                  sha(edit[out:end]) == sha(old[start:start+count]), "local audio shift")
        check(bool(count) == (z["action"] != "ALIAS_FULL_VOICE") and ref["pcm_sha256"] == z["pcm_sha256"],
              "unexpected kept prefix")
        mapped = target["out"]*SPF+int(ref["local"])
        tail = int(z["nonzero_end"])+target["shift"]*SPF
        check(mapped == int(z["mapped_start"])+target["shift"]*SPF and
              mapped <= tail <= target["out_end"]*SPF and
              tail-mapped == int(ref["nonzero_end"])-int(ref["start"]), "cut real signal")
        updated.append(dict(z, kept_start=out, kept_end=end, mapped_start=mapped, nonzero_end=tail))
    return updated


def retime_pages(pages, refs, table):
    revised = []
    for x in pages:
        a, b = move_span(int(x["first"]), int(x["end"]), table[x["event"]])
        revised.append(dict(x, first=a, end=b))
    dest = geo.keyed(revised, "source_page")
    anchor = []
    for x in refs:
        y = dest[x["via_page"]]
        check(x["request"] == y["request"] and
              (int(x["first"])+table[y["event"]]["shift"], int(x["end"])+table[y["event"]]["shift"]) ==
              (y["first"], y["end"]), "different words or destination")
        anchor.append(dict(x, first=y["first"], end=y["end"]))
    check(len(anchor) == 31 and len(dest) == 29 and revised[-2]["end"] == 2592, "last page missing")
    return revised, anchor


def new_mix(root, pins, parts, calls, expected):
    inputs, = geo.readback(root, pins, prev.OUT, draft.hub.V482, ["INPUTS.json"])
    path, = [Path(p) for p in inputs if "v316_" in p and p.endswith("PRODUCTION_VERIFICATION.json")]
    mix = geo.pinned(pins, path, inputs[str(path)])["mix"]
    ops, = geo.readback(root, pins, prev.commands.OUT, prev.V454, ["COMMANDS.csv"])
    signal, journal = prev.samples(mix, pins, ops)
    check(geo.history.csv_bytes(journal) == geo.history.csv_bytes(calls), "different origin PCM")
    spans = {p["event"]: {k: v if k == "event" else int(v) for k, v in p.items()} for p in parts}
    old, _ = draft.compact_mix(spans, signal, calls)
    check(sha(old) == expected, "draft master drift")
    pos = 1676*SPF
    check(not old[pos-4*SPF:pos].any(), "prior audio crosses inserted picture")
    buf = np.concatenate([old[:pos], np.zeros((4*SPF, 2), "<f4"), old[pos:]])
    check(len(buf) == 2592*SPF and sha(np.concatenate((buf[:pos], buf[pos+4*SPF:]))) == expected,
          "not reversible")
    return old, buf


def bind_frames(prior, ref, table, fresh, pages, mix):
    out = []
    for e, item in table.items():
        for i in range(item["prior"], item["prior_end"]):
            before = prior[i]
            p = ref[int(before["frame"])]
            check(int(before["out"]) == i == int(p["draft"]) and p["event"] == e and
                  int(p["local"]) == i-item["prior"] and p["old_rgb"] == before["rgb"], "wrong prior frame")
            mode = "CONDITIONAL_PARENT" if p["expected_rgb"] else "OUTSIDE_PARENT_KEEP_FOR_STUDY"
            out.append(dict(out=len(out), event=e, local=int(p["local"]), prior=i, basis=mode,
                            rgb=p["expected_rgb"] or before["rgb"], pcm=before["pcm"], text=before["text"]))
        if item["added"]:
            for f in fresh:
                out.append(dict(out=len(out), event=e, local=int(f["local"]), prior=None, basis="CONDITIONAL_TAIL",
                                rgb=f["rgb"], pcm=sha(np.zeros((SPF, 2), "<f4")), text=EMPTY))
        check(len(out) == item["out_end"], "wrong frame count")
    glyphs = [[] for _ in out]
    for z in pages:
        for i in range(z["first"], z["end"]):
            glyphs[i].append((z["ja"], z["zh"]))
    for z, text, block in zip(out, glyphs, mix.reshape(-1, SPF, 2), strict=True):
        check(z["pcm"] == sha(block) and z["text"] == sha(repr(tuple(text)).encode()), "changed PCM or page")
    return out


def map_parent(frames, comparisons, outside):
    wanted = {(z["event"], int(z["local"])): z["expected_rgb"] for z in comparisons if z["expected_rgb"]}
    for x in outside:
        k = x["event"], int(x["local"])
        check(wanted.setdefault(k, x["rgb"]) == x["rgb"], "contradictory parent")
    direct = {(z["event"], z["local"]): z for z in frames}
    by_rgb = {}
    for z in frames:
        if z["basis"].startswith("CONDITIONAL"):
            by_rgb.setdefault(z["rgb"], z)
    result = []
    for k, rgb in sorted(wanted.items()):
        z = direct.get(k, by_rgb.get(rgb))
        check(z and z["rgb"] == rgb and z["basis"].startswith("CONDITIONAL"), "lost conditional picture")
        result.append(dict(event=k[0], local=k[1], out=z["out"], via_event=z["event"], via_local=z["local"],
                           rgb=rgb, alias=k not in direct, picture_only=True))
    return result


def build(root):
    pins = {}
    report, parts, prior, pages, refs, calls, paths = geo.readback(root, pins, draft.OUT, clocks.V484,
        ["SUMMARY.json", "PARTS.csv", "FRAMES.csv", "PAGES.csv", "PAGE_MAP.csv", "CALLS.csv", "ROUTES.csv"])
    original, = geo.readback(root, pins, prev.OUT, draft.hub.V482, ["CALLS.csv"])
    analysis, comparisons, outside = geo.readback(root, pins, pixels.OUT, V486,
        ["SUMMARY.json", "PIXELS.csv", "PARENT_ONLY.csv"])
    fx, = geo.readback(root, pins, sound.OUT, V487, ["EFFECTS.csv"])
    scope, = geo.readback(root, pins, draft.hub.OUT, draft.V483, ["HOLDS.csv"])
    check(sum(z["family"] == clocks.F for z in scope) == 3 and not report["render_allowed"] and
          not analysis["render_allowed"] and len(fx) == 2 and all(z["add"] == "False" for z in fx), "hold status")
    table, fresh = offsets(parts, outside)
    old, master = new_mix(root, pins, parts, original, report["pcm_sha256"])
    audio = retime_calls(calls, old, master, original, table)
    captions, links = retime_pages(pages, refs, table)
    frames = bind_frames(prior, comparisons, table, fresh, captions, master)
    routes = draft.check_order(paths, table)
    mapping = map_parent(frames, comparisons, outside)
    keys = [(z["rgb"], z["pcm"], z["text"]) for z in frames]
    matches = {k: max(t["frames"] for t in prev.pairs.all_runs([x[:n] for x in keys]))
               for k, n in (("none", 2), ("captioned", 3))}
    for x in fx:
        check(table[x["event"]]["out"]+int(x["local"]) == int(x["draft"]) and
              x["request"] not in {z["request"] for z in audio}, "effect appeared")
    changes = Counter(z["event"] for z in frames if z["prior"] is not None and
                      z["rgb"] != prior[z["prior"]]["rgb"])
    distinct = len({v["rgb"] for v in mapping})
    check(len(mapping) == 2607 and distinct == analysis["parent_distinct_rgb"] and
          sum(z["alias"] for z in mapping) == 333 and sum(changes.values()) == 384 and
          len(set(keys)) == 2571 and matches == dict(none=8, captioned=3), "unresolved edit discrepancy")
    summary = dict(events=len(table), routes=len(routes), frames=len(frames), inserted=len(fresh),
                   changed=dict(changes), distinct_parent_rgb=distinct, parent_ticks=len(mapping),
                   parent_picture_aliases=333, unresolved_extensions=sum(not z["basis"].startswith("CONDITIONAL")
                   for z in frames), longest_repeat=matches, voice=sum(z["bus"] == "VOICE" and
                   z["samples_kept"] != "0" for z in audio), pcm_sha256=sha(master), prior_pcm=sha(old),
                   render_allowed=False, human_approved=False, upload=False, status="INTERNAL_CLOCK_TEST",
                   scope="Four silent frames inserted in 006. Outside-parent tails retained only for study. Audio "
                         "and text data unchanged. No inferred voice trigger or official exit. No media.")
    return fam.stages.policy.outputs(summary, pins, CHAPTERS=list(table.values()), FRAMES=frames, PARENT_MAP=mapping,
        ROUTES=routes, PAGES=captions, PAGE_MAP=links, CALLS=audio)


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
