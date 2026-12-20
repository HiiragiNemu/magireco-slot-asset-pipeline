"""What would changing pending PLAY selection actually recover in ac5102?

Compare request and decoded-wave inventories across four hypotheses. This
is a source-coverage audit, not permission to mix, trim or deduplicate.
"""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_ac5102_content_closure as closure
from . import audit_native416_queue_receipts as receipts
from .audit_final_media_history import check, sha

geo, fam, fifo = receipts.geo, receipts.fam, receipts.fifo
ogg = fifo.last.clk.base.ogg
OUT = "ac5102_fifo_coverage_v512_20261216"
V461 = "7670637886C9B3817CF836EE46F1B20C644BE96E8DA0DD03A4E55157EC381D60"
V511 = "39E65869DD056C8044E7B705A239EEC36A82949883BE4874C8C93407EDE2C96D"
RULES = {"UNRESOLVED": (), "LAST_PENDING": ("b",), "FIRST_ONLY": ("a",), "BOTH_BOUND": ("a", "b")}


def differences(x, y):
    """Return a half-open envelope, not a count of consecutive unequal frames."""
    n = min(len(x), len(y))
    check(x.ndim == y.ndim == 2 and n and x.shape[1] == y.shape[1] and
          np.isfinite(x).all() and np.isfinite(y).all(), "incompatible source")
    d = np.max(np.abs(x[:n].astype(np.float64)-y[:n]), axis=1)
    pos = np.flatnonzero(d)
    return dict(compared=n, different=len(pos), first=int(pos[0]) if len(pos) else None,
                end_exclusive=int(pos[-1])+1 if len(pos) else None, max_delta=float(d.max()),
                a_extra=len(x)-n, b_extra=len(y)-n, a_extra_peak=float(np.max(abs(x[n:]), initial=0)),
                b_extra_peak=float(np.max(abs(y[n:]), initial=0)),
                wave_equal=not len(pos) and len(x) == len(y))


def compare(a, b, waves, packets, count):
    u, v = packets[a], packets[b]
    diffs = [i for i, (x, y) in enumerate(zip(u, v)) if x != y]
    return dict(first_request=a, second_request=b, sites=count, packets_a=len(u), packets_b=len(v),
                mismatched_common_packets=len(diffs), first_packet_difference=diffs[0] if diffs else None,
                extra_one_byte_packets=sum(len(x) == 1 for x in u[len(v):]+v[len(u):]),
                **differences(waves[a], waves[b]), merge=False)


def link(places, pairs, claims):
    by_slot = {}
    for z in places:
        by_slot.setdefault((z["event"], z["slot"]), []).append(z)
    predictions = {(z["event"], z["slot"]): z for z in claims}
    check(len(predictions) == len(claims) == len(pairs), "nonunique claim")
    links = {}
    for p in pairs:
        k = p["event"], p["slot"]
        t = predictions.pop(k)
        active = by_slot[k]
        check(t["device_observed"] == t["release"] == "False" and p["bus"] == "SE" and
              p["kind"] == "TIED_PLAY_NO_WINNER" and t["conditional"] == p["b_request"] and
              int(p["a_order"]) < int(p["b_order"]) and len(active) == 2 and
              len({z["parent_end"] for z in active}) == 1, "scope/order changed")
        match = geo.keyed(active, "request")
        for role in "ab":
            z = match.pop(p[role+"_request"])
            check(z["condition"] == "TIE_UNRESOLVED" and z["start"] == int(p[role+"_start"]) == 0 and
                  z["bus"] == "SE" and z["prefix_under_test"] == 0 and
                  z["source_sha256"] == p[role+"_sha256"] == t[role+"_sha256"], "changed placement")
            links[z["event"], z["request"]] = role
    check(not predictions and len(links) == len(pairs)*2 == sum(
        z["condition"] == "TIE_UNRESOLVED" for z in places), "unaccounted tie")
    return links


def project(places, links, rule):
    selected = RULES[rule]
    out = []
    for z in places:
        role = links.get((z["event"], z["request"]))
        if role is None:
            out.append(z)
            continue
        n = min(z["samples"], z["parent_end"]-z["start"]) if role in selected else 0
        check(z["bus"] == "SE" and n >= 0, "unexpected tie")
        out.append(dict(z, prefix_under_test=n, missing_under_test=z["samples"]-n))
    return out


def evaluate(places, links, refs, key, baseline):
    nominal = geo.keyed(baseline, "identity")
    summary, out = [], []
    for rule in RULES:
        case = project(places, links, rule)
        scan = closure.summarize(case, refs, key)
        check(len(scan) == len(baseline), "lost source")
        for z in scan:
            was = nominal[z["identity"]]
            if rule == "UNRESOLVED" or z["bus"] == "VOICE":
                check({k: str(v) for k, v in z.items()} == was, "changed baseline or voice")
            out.append(dict(rule=rule, **z, baseline_prefix=int(was["best_prefix"]),
                            added=z["best_prefix"]-int(was["best_prefix"]), device_proven=False))
        summary.append(dict(rule=rule, key=key, placements=len(case), identities=len(scan),
                            fits=sum(z["fits_without_tie_or_cut"] for z in scan),
                            zero_prefix=sum(not z["best_prefix"] for z in scan),
                            gaps_with_peak=sum(z["peak_in_uncovered"] for z in scan),
                            voice_gaps=sum(z["peak_in_uncovered"] and z["bus"] == "VOICE" for z in scan),
                            render=False))
    return summary, out


def source_check(pins, refs, pairs, coverage):
    waves, packets = {}, {}
    counts = Counter((p["a_request"], p["b_request"]) for p in pairs)
    for q in sorted({q for key in counts for q in key}):
        z = refs[q]
        path = Path(z["path"])
        geo.history.link(pins, path, z["sha256"])
        x = ogg.exact(path, z["sha256"], int(z["samples"]))
        check(sha(x) == z["pcm_sha256"], "decoded waveform drift")
        waves[q] = x
        _, pages = ogg.unwrap(path.read_bytes())
        packets[q] = [packet for _, _, group in pages for packet in group]
    diff = [compare(a, b, waves, packets, count) for (a, b), count in sorted(counts.items())]
    check(len(waves) == 8 and len(diff) == 4 and not any(z["wave_equal"] for z in diff), "new alias")
    near, = [z for z in diff if z["first_request"] == "1543" and z["second_request"] == "1533"]
    check((near["different"], near["first"], near["end_exclusive"], near["compared"], near["a_extra"],
           near["a_extra_peak"], near["mismatched_common_packets"], near["first_packet_difference"],
           near["extra_one_byte_packets"]) == (128, 0, 128, 133645, 26356, 0.0, 1, 3, 26), "packet comparison")
    tails = []
    for z in coverage:
        q = z["identity"]
        if q not in waves:
            continue
        tail = np.max(abs(waves[q][z["best_prefix"]:]), axis=1)
        check(bool(np.any(tail >= 1e-4)) == z["peak_in_uncovered"], "threshold mismatch")
        tails.append(dict(rule=z["rule"], request=q, sites=z["occurrences"], samples=z["samples"],
                          prefix=z["best_prefix"], added=z["added"], remaining=len(tail),
                          max_remaining=float(tail.max(initial=0)), nonzero=int(np.count_nonzero(tail)),
                          above_floor=int(np.count_nonzero(tail >= 1e-4)), no_trim=True))
    return diff, tails


def build(root):
    pins = {}
    sources, = geo.readback(root, pins, closure.audio.OUT, closure.slots.V455, ["SOURCES.csv"])
    refs = geo.keyed(sources, "request")
    places, req, pcm = geo.readback(root, pins, closure.OUT, V461, ["PLACEMENTS.csv", "REQUESTS.csv", "PCM.csv"])
    rows, = geo.readback(root, pins, fifo.last.OUT, fifo.V507, ["PAIRS.csv"])
    ties, = geo.readback(root, pins, receipts.history.review.OUT, receipts.history.V509, ["TIES.csv"])
    obs, = geo.readback(root, pins, receipts.OUT, V511, ["SUMMARY.json"])
    check(obs["observed_hits"] == 0 and not obs["timing_override"], "revisit archive")
    for z in places:
        for k in ("samples", "start", "parent_end", "prefix_under_test", "missing_under_test"):
            z[k] = int(z[k])
        check(z["samples"] == int(refs[z["request"]]["samples"]) and z["render_allowed"] == "False",
              "unexpected sample span")
    pairs = [p for p in rows if p["family"] == "ac5102"]
    claims = [t for t in ties if t["family"] == "ac5102"]
    links = link(places, pairs, claims)
    check((len(places), len(links), len({key[0] for key in links})) == (732, 20, 9), "tie scope")
    rq, per_req = evaluate(places, links, refs, "request", req)
    wv, per_pcm = evaluate(places, links, refs, "pcm_sha256", pcm)
    diff, tails = source_check(pins, refs, pairs, per_req)
    summary = dict(events_with_ties=9, tied_pairs=len(pairs), distinct_pairs=len(diff), hypotheses=rq+wv,
                   transfer=False, release=False, render=False, approved=False,
                   scope="Best prefix anywhere, not a legal sequence or a gain/mixer model. "
                         "The two-source bound is deliberately optimistic. No trim, merge or device observation.")
    return fam.stages.policy.outputs(summary, pins, PAIRS=diff, TAILS=tails, REQUESTS=per_req, PCM=per_pcm,
                                     SUMMARY_BY_RULE=rq+wv)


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
