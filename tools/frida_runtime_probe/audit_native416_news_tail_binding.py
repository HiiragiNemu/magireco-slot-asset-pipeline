"""Identify the isolated 10389 and 8310 tails in existing news AAC and test edit-boundary feasibility."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_news_hold_scope as hold
from . import audit_native416_news_slot_edges as slot
from .audit_final_media_history import check, sha

geo, fam, clocks, mix, SPF = hold.geo, hold.fam, hold.clocks, hold.mix, hold.SPF
OUT = "native416_news_tail_binding_v589_20261216"
V587 = "D41E43F948971CCDD37114189CAB2150835DB1334162BBD77BE1C04CFA50D08F"
SHIFTS = (-SPF, -768, -1, 0, 1, 768, SPF)


def correlation(a, b):
    check(a.ndim == 2 and a.shape == b.shape and a.shape[1] == 2 and len(a), "unequal stereo inputs")
    x, y = a.astype("d"), b.astype("d")
    energy = np.sqrt((x*x).sum()*(y*y).sum())
    check(energy > 0 and np.isfinite(energy), "no signal")
    return round(float((x*y).sum()/energy), 9)


def compare(audio, start, ref, shifts):
    end = start+len(ref)
    check(shifts.count(0) == 1 and len(set(shifts)) == len(shifts) > 1 and
          0 <= start+min(shifts) and end+max(shifts) <= len(audio), "shifted tail outside mix")
    scores = {k: correlation(ref, audio[start+k:end+k]) for k in shifts}
    return scores[0], max(scores, key=scores.get), max(v for k, v in scores.items() if k), scores


def test_overrun(start, end, wave, following, mix_end):
    check(0 <= start < end <= mix_end == len(following) and wave.ndim == 2 and
          wave.shape[1] == 2 and len(wave) > 0, "edit extent")
    beyond = max(0, start+len(wave)-end)
    tail = wave[len(wave)-beyond:]
    next_block = following[end:end+beyond]
    check(len(tail) == len(next_block) == beyond, "spill outside following edit")
    return dict(beyond=beyond, nonzero=int(tail.any(axis=1).sum()),
                both=int((tail.any(axis=1) & next_block.any(axis=1)).sum()),
                peak=float(np.abs(tail).max(initial=0)), available=end-start-len(wave))


def no_others(item, a, b, others):
    check(item["sample"] <= a < b == item["sample"]+item["samples"], "not a source suffix")
    check(all(q is item or q["sample"] >= b or q["sample"]+q["samples"] <= a for q in others),
          "overlapping stem in control")


def build(root):
    pins = {}
    files, slots, master = mix.plan.sound.binding(root, pins)
    pcm, bank, _ = clocks.audio.fifo.sound_bank(root, pins)
    raw, old = mix.held.replay(master, pins, pcm, bank, "1")
    track = clocks.base.clock.audio(Path(slots["none"]["path"]))
    check(len(track) == len(raw)+320 and sha(raw) == master["pcm_sha256"], "decoded length")
    sites, ends = geo.readback(root, pins, slot.OUT, V587, ["SITES.csv", "ENDS.csv"])
    pieces, calls = geo.readback(root, pins, mix.plan.OUT, mix.V570, ["MAP.csv", "TRACKS.csv"])
    prior, = geo.readback(root, pins, mix.OUT, hold.captions.V571, ["SUMMARY.json"])
    actual, = geo.readback(root, pins, *clocks.V365, ["EDGES.csv"])
    cut = [t for t in pieces if t["role"] == "KEEP"]
    proposed, _ = mix.primary(cut, [t for t in calls if t["emit"] == "True"], raw, master["gain"], pcm)
    check(sha(proposed) == prior["pcm"], "primary drift")
    by_key = clocks.entries(sites)
    sizes, isolated, controls = [], [], []
    for label, timeline, sections in [
        ("v23", raw, [(t["event"], t["start_frame"], t["end_frame_exclusive"]) for t in master["chapters"]]),
        ("v570", proposed, [(t["unit"], int(t["out"]), int(t["stop"])) for t in cut])
    ]:
        for i, (e, first, stop) in enumerate(sections):
            successor = sections[i+1][0] if i+1 < len(sections) else ""
            visits = sum(int(t["row_visits"]) for t in actual if (t["earlier"], t["later"]) == (e, successor))
            a, b = first*SPF, stop*SPF
            for z in [s for s in old if s["event"] == e]:
                site = by_key[e, z["request"]]
                wave = pcm(site["raw"])
                check(int(site["ms"]) == z["local"] and len(wave) == int(site["samples"]) and
                      site["raw"] == z["sha256"] and a+z["local"]+z["samples"] <= b and
                      (label != "v23" or a+z["local"] == z["sample"]), "site drift")
                for clock in ("ms", "grid"):
                    start = a+int(site[clock])
                    spill = test_overrun(start, b, wave, timeline, len(timeline))
                    if clock == "ms":
                        check(spill["beyond"] == len(wave)-z["samples"], "legacy endpoint drift")
                    sizes.append(dict(edit=label, event=e, following=successor, adjacent_rows=visits, clock=clock,
                                      request=z["request"], first=start, boundary=b, **spill, apply=False))
    for req in ("10389", "8310"):
        candidates = [s for s in old if s["request"] == req]
        tail, = {int(z["outside"]) for z in ends if z["request"] == req and z["clock"] == "ms" and
                 z["terminal"] == z["adjacent"] == "True" and z["kind"] == "ACTIVE"}
        check(len(candidates) == 2 and len({z["sha256"] for z in candidates}) == 1, "tail group")
        pair = []
        for z in candidates:
            e = z["event"]
            b = z["sample"]+z["samples"]
            a = b-tail
            no_others(z, a, b, old)
            ref = pcm(z["sha256"])[-tail:]
            direct = [s for s in sizes if s["edit"] == "v23" and s["clock"] == "ms" and
                      s["request"] == req and s["event"] == e]
            row, = direct
            origin = z["sample"]-z["local"]
            check(b <= row["boundary"] and not raw[b:row["boundary"]].any() and row["adjacent_rows"] == 0 and
                  row["following"] != slot.END and np.array_equal(ref*master["gain"], raw[a:b]),
                  "not an isolated editorial control")
            actual_score, lag, alt, scores = compare(track, a, ref, SHIFTS)
            check(lag == 0 and actual_score > .999 and actual_score > alt, "alignment ambiguous")
            pair.append(track[a:b])
            isolated.append(dict(event=e, request=req, following=row["following"], first=a, end=b,
                                 local_first=a-origin, parent=int(by_key[e, req]["cut"])*SPF,
                                 samples=tail, gap=row["boundary"]-b, raw_tail=sha(ref),
                                 decoded_tail=sha(track[a:b]), aligned=actual_score, largest_control=alt,
                                 decoded_nonzero_gap=int(track[b:row["boundary"]].any(1).sum()),
                                 master_nonzero_gap=0, native_018_observation=False))
            controls.extend(dict(event=e, request=req, offset=k, cosine=v) for k, v in scores.items())
        cross = correlation(*pair)
        check(cross > .999, "same source not matched")
        for record in isolated[-2:]:
            record["same_recording_cross"] = cross
    risk = [z for z in sizes if z["nonzero"]]
    check(len(sizes) == 2*(41+28) and len(controls) == 28 and
          Counter((z["request"], z["clock"], z["nonzero"]) for z in risk) ==
          {("10385", "ms", 1): 2, ("10385", "grid", 1): 2, ("10389", "grid", 568): 4} and
          all(z["both"] == 568 and not z["adjacent_rows"] for z in risk if z["request"] == "10389"),
          "unexpected overrun")
    summary = dict(group=1, isolated=len(isolated), checked_extents=len(sizes), control_lags=len(controls)-len(isolated),
                   minimum_aligned=min(z["aligned"] for z in isolated), extra_10389_grid_conflicts=4,
                   old_aac=files[0]["aac"], unchanged_pcm=sha(raw), projected_pcm=sha(proposed),
                   new_sounds_added=0, original_route_evidence=False, still_held=True,
                   render_allowed=False, media_changed=False, human_approved=False, upload=False,
                   scope="All v23 and v570 primary source boundaries. Incoming mix held at its editorial clock. "
                         "Correlation measures old AAC only, not a game visit. No actual cut or added audio.")
    return fam.stages.policy.outputs(summary, pins, EXTENTS=sizes, ISOLATED=isolated, CONTROLS=controls)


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
