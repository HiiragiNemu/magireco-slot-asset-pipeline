"""Bound the visibility of the missing ac7205 picture and test two border phase hypotheses."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_news_source_coverage as prior
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = prior.geo, prior.fam, prior.stages, prior.clocks
OUT = "native416_news_visibility_bounds_v567_20261216"
V566 = "2AE542CE3AF9D95675CF703D452F9205C8C8146C33827DA7F7E954C7A621B3E3"
AREA = 416*232


def masks(alpha):
    check(alpha.dtype == np.uint8 and alpha.ndim == 2 and min(alpha.shape) > 0, "alpha layout")
    return alpha.max(axis=0) == 0, alpha.min(axis=0) == 255


def difference(y, earlier, later, mask):
    check(y.ndim == 2 and mask.shape == (y.shape[1],) and mask.dtype == bool and mask.any()
          and 0 <= earlier < later < len(y), "bad comparison")
    delta = y[later, mask].astype(np.int16)-y[earlier, mask]
    return int(np.count_nonzero(delta)), int(np.abs(delta).max())


def picture_bounds(root, pins, census, trace):
    packs, bound = geo.pictures(root, pins)
    keys = {}
    for z in census:
        k = z["identity"]
        check(int(z["index"]) == len(keys.setdefault(k, [])), "nonlinear input key")
        keys[k].append(z["yuv_sha256"]+z["alpha_sha256"])

    def decode(k):
        source = bound[k]
        color, alpha, ids, info = prior.channels.planes(
            packs, dict(source, width=416, height=232), source["raw_sha256"])
        check(ids == keys[k] and (info["alpha_min"], info["alpha_max"]) ==
              (0 if k in prior.FRAME else 255, 255), "wrong plane or alpha")
        return color[:, :AREA], alpha

    body, = [z for z in census if z["role"] == "BODY" and z["status"] == "RECOVER_ON_INTEGER_GRID"]
    target, at = body["identity"], int(body["index"])
    check((target, at) == ("patch:1497", 59), "new missing body")
    clear = np.ones(AREA, bool)
    opaque = clear.copy()
    borders = {}
    for k in sorted(prior.FRAME):
        y, a = decode(k)
        transparent, solid = masks(a)
        clear &= transparent
        opaque &= solid
        borders[k] = y
    check(clear.any() and opaque.any() and not (clear & opaque).any(), "no stable region")
    witness, proofs = {}, []
    for k in sorted(keys):
        if k in borders:
            y, region = borders[k], opaque
        else:
            y, _ = decode(k)
            region = clear
        digest = [sha(f[region]) for f in y]
        witness[k] = digest
        proofs.append(dict(identity=k, region="OPAQUE" if k in borders else "CLEAR", frames=len(y),
                           distinct=len(set(digest)), samples=int(region.sum()),
                           ordered_sha256=sha("".join(digest).encode("ascii"))))
        if k == target:
            whole = difference(y, at-1, at, np.ones(AREA, bool))
            stable = difference(y, at-1, at, region)
    occurrences = [(k, i) for k, entries in witness.items() if k not in borders
                   for i, d in enumerate(entries) if d == witness[target][at]]
    check(occurrences == [(target, at)], "body is not distinct on the clear region")
    missing, pools = [], {"held": set(), "aligned": set(), "projected": set()}
    for z in trace:
        for mode, name in (("held", "held"), ("cfr", "aligned")):
            k, idx = z[mode+"_source"], int(z[mode+"_at"])
            border = z["border"]
            frame = int(z[mode+"_border"]) if border else None
            check(0 <= idx < len(keys[k]) and (not border or 0 <= frame < len(keys[border])), "invalid ordinal")
            key = keys[k][idx]+(keys[border][frame] if border else "")
            check(sha(key.encode()) == z[name+"_tuple"], "wrong input tuple")
            # With no border the base is exposed on both masks, not a fictitious blank foreground.
            if not border:
                continue
            pair = witness[k][idx], witness[border][frame]
            pools[name].add(pair)
            if mode == "cfr" and z["projected"] == "True":
                pools["projected"].add(pair)
            if (k, idx) == (target, at):
                check(mode == "cfr" and (z["held_source"], int(z["held_at"])) == (k, at-1),
                      "unexpected predecessor")
                missing.append(dict(event=z["event"], local=int(z["frame"]), held_at=at-1, corrected_at=at,
                                    border=border, clear_changes=stable[0], max_delta=stable[1],
                                    whole_changes=whole[0], whole_max=whole[1], pre_encode_only=True))
    check(len(missing) == 2 and {z["border"] for z in missing} == prior.FRAME and
          pools["aligned"] == pools["projected"], "witness coverage changed")
    result = dict(clear=int(clear.sum()), opaque=int(opaque.sum()), clear_sha256=sha(clear), opaque_sha256=sha(opaque),
                  unique_clear_picture=target, at=at, clear_changes=stable[0], max_delta=stable[1],
                  distinct_solid=len({d for k in borders for d in witness[k]}),
                  distinct_clear=len({d for k in keys.keys()-borders.keys() for d in witness[k]}),
                  bordered_pairs={k: len(v) for k, v in pools.items()},
                  aligned_only=len(pools["aligned"]-pools["held"]), held_only=len(pools["held"]-pools["aligned"]))
    return result, proofs, missing


def exposure(size, entry, branches, carry):
    """Union across mutually exclusive options, never a serial walk of the options."""
    check(0 < entry <= size and branches and all(n > 0 for n in branches), "invalid phase extent")
    end = max(entry, (entry if carry else 0)+max(branches))
    return dict(visited=min(size, end), outside=max(0, size-end), beyond_eof=max(0, end-size))


def phase_bounds(root, pins, chapters, trace):
    nodes, edges = geo.readback(root, pins, *clocks.V365, ["NODES.csv", "EDGES.csv"])
    layers, = geo.readback(root, pins, *clocks.V320, ["LAYERS.csv"])
    lengths = {z["event"]: int(z["frames"]) for z in chapters}
    paths, alternatives = [], []
    for border in sorted(prior.FRAME):
        group = [z for z in layers if z["identity"] == border and z["family"] == "ac7205"]
        records = {z["event"]: z for z in group}
        check(len(group) == len(records) == 5 and records.keys() == {z["event"] for z in trace
              if z["border"] == border}, "wrong placements")
        host, = {z["host"] for z in group}
        tracks = {z["event"]: z for z in nodes if z["host"] == host}
        check(records.keys() == tracks.keys() and len({(z["path"], z["single"], z["host_sha"])
              for z in tracks.values()}) == 1, "inconsistent border identity")
        for e, z in tracks.items():
            ref = records[e]
            check((z["start"], z["resume_enabled"], z["observed_handoff"], z["slot"], ref["cut_frames"],
                   ref["source_frames"], ref["layout_frames"]) == (ref["first"], "1", "False", "5", "100",
                   "625", "625"), "phase evidence changed")
        entry, = [e for e in tracks if tracks[e]["start"] == "1"]
        choices = [e for e in tracks if tracks[e]["start"] == "0"]
        check(len(choices) == 4 and sorted(lengths[e] for e in choices) == [130, 160, 170, 510], "new choice")
        for e in choices:
            edge, = [z for z in edges if z["earlier"] == entry and z["later"] == e]
            check(edge["row_visits"] == "10" and edge["link"] == "NATIVE_SELECTOR_NEIGHBORS" and
                  host in edge["shared_hosts"].split("|"), "not a selector edge")
            paths.append(dict(identity=border, entry=entry, option=e, host=host, sha256=tracks[e]["host_sha"],
                              nominal_lead=99, retained_lead=lengths[entry]-1, option_frames=lengths[e],
                              need_lead=625-lengths[e], rows=10, observed=False))
        for mode, lead, spans in (("NOMINAL", 99, [100]*4),
                                  ("NOMINAL_ENTRY_EDIT_OPTIONS", 99, [lengths[e] for e in choices]),
                                  ("EDIT", lengths[entry]-1, [lengths[e] for e in choices])):
            for carry in (False, True):
                alternatives.append(dict(identity=border, entry=entry, clock=mode, carry=carry, lead=lead,
                                         longest=max(spans), selected=False, **exposure(625, lead, spans, carry)))
    return paths, alternatives


def build(root):
    pins = {}
    census, trace, chapters = geo.readback(root, pins, prior.OUT, V566,
                                          ["INPUT_KEYS.csv", "TRACE.csv", "CHAPTERS.csv"])
    paths, alternatives = phase_bounds(root, pins, chapters, trace)
    result, samples, changes = picture_bounds(root, pins, census, trace)
    result.update(group=1, edges=len(paths), cases=len(alternatives), observed=0, still_held=True,
                  render_allowed=False, human_approved=False, upload=False,
                  scope="Luma only on always clear or opaque pixels, at native registration before encoding. "
                        "These are bounds, not human perception or proof of final game pixels. "
                        "Beyond EOF is unassigned. No wrap, hold, reset or carry selected.")
    return stages.policy.outputs(result, pins, MASKS=samples, CHANGES=changes, PATHS=paths, PHASES=alternatives)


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
