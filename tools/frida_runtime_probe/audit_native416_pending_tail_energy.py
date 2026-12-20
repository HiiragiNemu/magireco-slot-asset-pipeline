"""Measure both cut boundaries in all pending no-BGM overruns. No inferred stops."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import audit_native416_pending_source_matrix as matrix
from . import audit_native416_vorbis_origin as ogg
from . import audit_ac5102_audio_scope as policy
from .audit_final_media_history import check, sha

geo, fam = matrix.geo, matrix.fam
OUT = "native416_pending_tail_energy_v494_20261216"
V493 = "894E75CF810599414CB086D1957C591E4658BEE282F8729108C84A509F0C9E6A"
V455 = "91112DBDBBF7E1D997189FCB9C8FE4E9CD1F516AE97C776A6723BE07AEED536C"
SPF = 1600


def source_map(inputs):
    paths = {}
    for name, digest in inputs.items():
        path = Path(name)
        if path.suffix.lower() == ".ogg":
            check(digest not in paths, "ambiguous sound path")
            paths[digest] = path
    return paths


def boundaries(z):
    check(z["bus"] in {"VOICE", "SE"} and z["timing"] == "REVIEW_STOP_OR_CARRY", "wrong timing class")
    start = int(z["start_sample"])
    end = int(z["end_sample"])
    check(end == start+int(z["samples"]) and start >= 0, "wrong sample clock")
    distinct = defaultdict(list)
    for token, name, key in [("primary", "parent_frames", "past_primary"),
                             ("own", "local_end_frame", "past_own_cut")]:
        limit = int(z[name])*SPF
        check(limit > start and max(0, end-limit) == int(z[key]), "wrong cut")
        if end > limit:
            distinct[limit].append(token)
    check(distinct, "no actual overrun")
    return distinct


def describe(wave, offset, energy):
    check(0 < offset < len(wave), "not an interior boundary")
    tail = wave[offset:]
    stats, peak, blocks = policy.metrics(tail)
    share = float(np.square(tail, dtype=np.float64).sum())/energy if energy else 0.
    nonzero = np.flatnonzero(peak)
    return dict(tail_samples=len(tail), tail_energy_fraction=share, nonzero=len(nonzero),
                last_nonzero=int(nonzero[-1]) if len(nonzero) else "", **stats,
                signal="WINDOW_GE_MINUS48" if blocks.any() else "NONZERO" if len(nonzero) else "ZERO",
                action="NO_AUTO_TRIM")


def decode(job):
    path, digest, entries = job
    n, = {int(z["samples"]) for _, z in entries}
    wave = ogg.exact(path, digest, n)
    energy = float(np.square(wave, dtype=np.float64).sum())
    cache, result = {}, []
    for order, z in entries:
        start = int(z["start_sample"])
        for limit, kinds in boundaries(z).items():
            offset = limit-start
            if offset not in cache:
                cache[offset] = describe(wave, offset, energy)
            result.append(dict(site=order, family=z["family"], event=z["event"], bus=z["bus"],
                origin=z["origin"], host=z["host"], request=z["request"], sound_id=z["sound_id"],
                source_sha256=digest, start_sample=start, cut_sample=limit, boundary="+".join(kinds),
                **cache[offset]))
    return dict(path=str(path), sha256=digest, pcm_sha256=sha(wave), samples=n, sites=len(entries),
                measured_offsets=len(cache)), result


def retain_baseline(tails, baseline):
    by_key = {(z["event"], z["request"]): z for z in baseline}
    check(len(by_key) == len(baseline) == 168, "ac5102 baseline")
    for x in tails:
        if x["family"] == "ac5102":
            orig = by_key.pop((x["event"], x["request"]))
            check(all(str(x[k]) == orig[k] for k in ("bus", "cut_sample", "tail_samples", "peak", "complete_10ms",
                  "blocks_ge_minus48", "first_above_floor", "last_above_floor", "samples_above_floor")) and
                  abs(x["tail_energy_fraction"]-float(orig["tail_energy_fraction"])) < 1e-12, "v455 mismatch")
    check(not by_key, "lost prior timing")


def aggregate(tails):
    def stats(token, bus):
        subset = [z for z in tails if token in z["boundary"].split("+") and z["bus"] == bus]
        return dict(total=len(subset), windows=sum(z["signal"] == "WINDOW_GE_MINUS48" for z in subset),
                    zero=sum(z["signal"] == "ZERO" for z in subset),
                    half_energy=sum(z["tail_energy_fraction"] >= .5 for z in subset))
    return {f"{t}_{b}": stats(t, b) for t in ("primary", "own") for b in ("VOICE", "SE")}


def build(root):
    pins = {}
    families, events = geo.readback(root, pins, matrix.OUT, V493, ["FAMILIES.csv", "EVENTS.csv"])
    inputs, sites = geo.readback(root, pins, matrix.SOUND, matrix.V445, ["INPUTS.json", "AUDIO_SITES.csv"])
    base, = geo.readback(root, pins, policy.OUT, V455, ["TAILS.csv"])
    owners, by_event = geo.keyed(families, "family"), geo.keyed(events, "event")
    sounds = [x for x in sites if x["family"] in owners]
    stalled = [x for x in sounds if x["comparison"] == "BLOCK_DURATION" or x["timing"] == "MISSING_PARENT"]
    check({(x["event"], x["request"]) for x in stalled} == {("ac6002_016", "2132"), ("ac0401_021", "4242"),
          ("ac4911_003", "2760"), ("ac7211_018", "3284")} and len(stalled) == 4 and
          sum(x["bus"] == "BGM" for x in sounds) == 264, "recheck excluded requests")
    selected = [z for z in sounds if z["bus"] != "BGM" and z["timing"] == "REVIEW_STOP_OR_CARRY"]
    counts = Counter(z["event"] for z in selected)
    check(len(counts) == 1138 and all(counts[k] == int(z["outside"]) for k, z in by_event.items()),
          "site count mismatched")
    mapping = source_map(inputs)
    by_hash = defaultdict(list)
    for i, z in enumerate(selected):
        check(z["comparison"] != "BLOCK_DURATION" and z["render_allowed"] == "False", "unknown duration")
        by_hash[z["sha256"]].append((i, z))
    jobs = [(mapping[h], h, rows) for h, rows in sorted(by_hash.items())]
    sources, rows = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for record, spans in pool.map(decode, jobs):
            pins[record["path"]] = record["sha256"]
            sources.append(record)
            rows.extend(spans)
    rows.sort(key=lambda t: (t["site"], t["cut_sample"]))
    totals = aggregate(rows)
    check(len(sources) == 479 and len(selected) == 1557 and
          len({x["site"] for x in rows}) == len(selected) and totals["primary_VOICE"]["total"] == 250
          and totals["primary_SE"]["total"] == 1276 and totals["own_SE"]["total"] == 1278,
          "coverage mismatch")
    retain_baseline(rows, base)
    by_family = []
    for k in owners:
        items = [z for z in rows if z["family"] == k]
        values = aggregate(items)
        by_family.append(dict(family=k, sites=len({z["site"] for z in items}),
            events=len({z["event"] for z in items}),
            **{name+"_"+kind: value for name, stats in values.items() for kind, value in stats.items()}))
    summary = dict(families=len(owners), affected_families=sum(bool(z["sites"]) for z in by_family),
                   events=len(counts), sites=len(selected), measurements=len(rows), waveforms=len(sources),
                   counts=totals, unresolved=len(stalled), render_allowed=False, human_approved=False, upload=False,
                   scope="No BGM. Primary and own boundaries can overlap; do not sum them. "
                         "10 ms windows measured from each boundary. No automatic truncation or admission.")
    return fam.stages.policy.outputs(summary, pins, SOURCES=sources, TAILS=rows, FAMILIES=by_family, BLOCKED=stalled)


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
