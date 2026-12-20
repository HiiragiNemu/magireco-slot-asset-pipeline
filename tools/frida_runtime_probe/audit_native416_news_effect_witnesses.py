"""Compare aligned ac7205 chapter pairs with the actual held AAC, not just their cue identities."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_news_visibility_bounds as bounds
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = bounds.geo, bounds.fam, bounds.stages, bounds.clocks
terminal = bounds.prior.old.terminal
SPF = clocks.SPF
OUT = "native416_news_effect_witnesses_v568_20261216"


def partition(full, plain, opener):
    check(len(opener) == 77 and len(full) == 20+len(plain) and
          full[:20] == opener[:20] and full[20:] == plain, "different body or opening")
    check(opener[20:] == [opener[19]]*57, "changed standalone intro")
    return len(plain)


def clocks_match(left, right, voice):
    check(left.keys()-right.keys() == {"10390"} and right.keys() <= left.keys() and voice in right,
          "extra or missing call")
    for q, other in right.items():
        first = left[q]
        check(first["sha256"] == other["sha256"] and first["bus"] == other["bus"] ==
              ("VOICE" if q == voice else "SE"), "different voice, effect or bus")
    a, b = left[voice], right[voice]
    check((a["start_sample"], b["start_sample"]) == (21*SPF, SPF) and
          a["granule"] == b["granule"] == a["samples"] == b["samples"], "voice not exactly aligned")


def entry_witness(track, clocks_a, clocks_b, voice):
    # Compare only the part after the shared voice comes in. Other stems are nuisance regressors.
    (pos, intro) = clocks_a["10390"]
    delay = clocks_a[voice][0]-pos
    tail = intro[delay:]
    check(delay == 21*SPF and len(tail) == 88699, "intro overlap drift")
    stats = []
    for mode, entries in (("EMBEDDED", clocks_a), ("DIRECT_CONTROL", clocks_b)):
        first = entries[voice][0]
        companions = [v for k, v in entries.items() if k != "10390"]
        fit = clocks.audio.fifo.fit(track, first, first+len(tail), (first, tail), companions)
        if mode == "EMBEDDED":
            check(fit["cosine"] > .88 and .44 < fit["gain"] < .49, "intro missing at voice")
        else:
            check(abs(fit["cosine"]) < .03 and abs(fit["gain"]) < .005, "intro present in control")
        stats.append(dict(mode=mode, start=first, end=first+len(tail), samples=len(tail), tail_sha256=sha(tail),
                          **fit))
    return stats


def compare_offsets(track, placements, request, alternative_delta):
    start, wave = placements[request]
    check(alternative_delta != 0 and start+alternative_delta >= 0, "missing alternate clock")
    others = [v for k, v in placements.items() if k != request]
    fit = clocks.audio.fifo.fit(track, start, start+len(wave), (start, wave), others, start+alternative_delta)
    check(fit["cosine"] > .97 and .44 < fit["gain"] < .49 and abs(fit["alternative_gain"]) < .005,
          "ambiguous effect timing")
    return dict(start=start, alternative=start+alternative_delta, request=request, samples=len(wave), **fit)


def binding(root, pins):
    files, sites = geo.readback(root, pins, clocks.OUT, terminal.V562, ["FILES.csv", "SITES.csv"])
    slots = geo.keyed(files, "edition")
    check(slots.keys() == {"ja", "zh", "none"} and len({z["aac"] for z in files}) == 1, "edition boundary")
    for z in files:
        p = Path(z["path"])
        geo.history.link(pins, p, z["sha256"])
        check(p.samefile(z["delivery"]) and (z["hold"], z["upload"]) == ("True", "False")
              and clocks.base.clock.stream_sha(p, "a:0") == z["aac"], "not held or different AAC")
    mix = clocks.base.held.reference(root, pins, "1")["mix"]
    refs = clocks.entries(sites)
    for cue in mix["cues"]:
        origin = refs.pop((cue["unit"], cue["request"]))
        check(cue["bus"] in ("VOICE", "SE") and (cue["sha256"], cue["bus"], cue["samples"], cue["start_sample"])
              == (origin["sha256"], origin["bus"], int(origin["old_kept"]), int(origin["local"])), "cue drift")
    check(not refs and len(mix["excluded"]) == 3 and
          all(t["request"] == "226" and t["bus"] == "BGM" for t in mix["excluded"]), "bus scope changed")
    return files, slots, mix


def build(root):
    pins = {}
    files, slots, mix = binding(root, pins)
    pairs, = geo.readback(root, pins, *clocks.V366, ["PAIRS.csv"])
    effects, = geo.readback(root, pins, *clocks.V440, ["EFFECTS.csv"])
    trace, = geo.readback(root, pins, bounds.prior.OUT, bounds.V566, ["TRACE.csv"])
    nodes, = geo.readback(root, pins, clocks.OUT, terminal.V562, ["NODES.csv"])
    nrefs = Counter(z["event"] for z in nodes)
    ls = {}
    for z in trace:
        chapter = ls.setdefault(z["event"], [])
        check(int(z["frame"]) == len(chapter), "incomplete frame sequence")
        chapter.append(z["aligned_tuple"])
    track = clocks.base.clock.audio(Path(slots["none"]["path"]))
    pcm, _, _ = clocks.audio.fifo.sound_bank(root, pins)
    cases, detail, entries = [], [], []
    for pair in pairs:
        a, b, q = pair["prefixed"], pair["direct"], pair["request"]
        count = partition(ls[a], ls[b], ls[clocks.INTRO])
        left, right = [{z["request"]: z for z in mix["cues"] if z["unit"] == e} for e in (a, b)]
        clocks_match(left, right, q)
        check(left[q]["sha256"] == pair["voice_sha256"] and int(pair["body_frames"]) == count, "alias change")

        def layers(items):
            result = {}
            for k, v in items.items():
                samples = pcm(v["sha256"])
                check(len(samples) == v["granule"] >= v["samples"], "unknown sample length")
                result[k] = (v["destination_sample"], samples[:v["samples"]])
            return result

        embedded, direct = layers(left), layers(right)
        check(np.array_equal(embedded[q][1], direct[q][1]), "different voice samples")
        for t in entry_witness(track, embedded, direct, q):
            entries.append(dict(prefixed=a, direct=b, request="10390", voice=q, **t))
        comparison = {z["request"]: z for z in effects if z["prefixed"] == a}
        check(right.keys()-{q} == comparison.keys(), "unaccounted body effect")
        for rq, ref in comparison.items():
            delay = left[rq]["start_sample"]-right[rq]["start_sample"]-20*SPF
            check(ref["direct"] == b and ref["sha256"] == left[rq]["sha256"] and
                  delay == int(ref["after_align_samples"]), "different effect clock")
            for event, place, sign in ((a, embedded, -1), (b, direct, 1)):
                detail.append(dict(event=event, paired=b if event == a else a, sha256=ref["sha256"],
                                   **compare_offsets(track, place, rq, sign*delay)))
        cases.append(dict(prefixed=a, direct=b, voice=q, voice_hash=sha(embedded[q][1]),
                          frames=count, intro=20, voice_samples=len(embedded[q][1]),
                          embedded_refs=nrefs[a], direct_refs=nrefs[b], effects=len(comparison),
                          exact_audio_alias=False, drop_allowed=False))
    positive = [z for z in entries if z["mode"] == "EMBEDDED"]
    negative = [z for z in entries if z["mode"] == "DIRECT_CONTROL"]
    check(len(positive) == len(negative) == 4 and len(detail) == 10 and
          len({z["tail_sha256"] for z in entries}) == 1 and sum(z["frames"] for z in cases) == 622,
          "wrong number of pairs")
    summary = dict(group=1, paired_bodies=len(cases), identical_frames=622, repeated_lead_frames=80,
                   shared_voice_samples=sum(z["voice_samples"] for z in cases),
                   embedded=sum(z["embedded_refs"] for z in cases), direct=sum(z["direct_refs"] for z in cases),
                   min_intro_cosine=min(z["cosine"] for z in positive),
                   largest_control_gain=max(abs(z["gain"]) for z in negative), effect_tests=len(detail),
                   min_effect_cosine=min(z["cosine"] for z in detail),
                   max_other_gain=max(abs(z["alternative_gain"]) for z in detail),
                   still_held=True, render_allowed=False, human_approved=False, upload=False,
                   scope="AAC of the existing edit confirms the onset differences, not device playback. "
                         "The direct-only visual projection is not a complete soundtrack.")
    return stages.policy.outputs(summary, pins, FILES=files, PAIRS=cases, EFFECTS=detail, INTRO=entries)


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
