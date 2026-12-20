"""Check for accidental double-mixing; a waveform fit is not a request ID or device clock."""
import argparse
from collections import defaultdict
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_pending_tail_energy as tail
from . import audit_ac1101_cut_reconciliation as cat
from .audit_final_media_history import check, sha

geo, fam, matrix = tail.geo, tail.fam, tail.matrix
OUT = "native416_effect_overlap_v495_20261216"
V489 = "E23332F4E1529D3440467DC777137260CA3580DA258690F4502CB136BBD75102"
V494 = "935EBCB8CC4D362CE91A93BD24D453762144EB373C3B3243696313B0CA55FE2A"
SLOTS = "native416_pending_slot_clocks_v459_20261216"
V459 = "C030575D6E5A891797795A723B7AAA90BADF6974B86013431244C9749512E7AE"
SPF = tail.SPF


def fit(reference, candidate, nominal):
    """Lag is the offset of candidate sample zero in reference. Use whole-track norms at all lags."""
    a, b = (np.asarray(z, dtype=np.float64) for z in (reference, candidate))
    check(a.ndim == b.ndim == 2 and a.shape[1] == b.shape[1] == 2 and len(a) and len(b),
          "need two nonempty stereo signals")
    norm = np.sqrt((a*a).sum()*(b*b).sum())
    check(np.isfinite(norm) and norm > 0, "silent or nonfinite signal")
    size = len(a)+len(b)-1
    n = 1 << (size-1).bit_length()
    product = np.fft.rfft(a, n=n, axis=0)*np.fft.rfft(b[::-1], n=n, axis=0)
    curve = np.fft.irfft(product.sum(axis=1), n=n)[:size]/norm
    peak = int(np.argmax(np.abs(curve)))
    lag = peak-len(b)+1
    start = max(0, -nominal)
    stop = min(len(b), len(a)-nominal)
    x, y = a[start+nominal:stop+nominal], b[start:stop]
    if start < stop:
        actual = float((x*y).sum()/norm)
        check(abs(actual-curve[nominal+len(b)-1]) < 1e-10, "FFT shift sign")
        active = int(np.count_nonzero(x.any(axis=1) & y.any(axis=1)))
    else:
        actual, active = 0., 0
    return dict(nominal=nominal, overlap=max(0, stop-start), both_nonzero=active,
                nominal_score=round(actual, 9), best_lag=lag, shift=lag-nominal,
                best_score=round(float(curve[peak]), 9), same_pcm=bool(np.array_equal(a, b)))


def windows(left, right, lag, size=24000):
    """Independent half-second controls at a common shift; do not time-warp the files."""
    i, j = max(lag, 0), max(-lag, 0)
    n = min(len(left)-i, len(right)-j)
    result = []
    for pos in range(0, n-size+1, size):
        a = left[i+pos:i+pos+size].astype("f8")
        b = right[j+pos:j+pos+size].astype("f8")
        scale = np.sqrt((a*a).sum()*(b*b).sum())
        result.append(dict(first_a=i+pos, first_b=j+pos, samples=size,
                           score=round(float((a*b).sum()/scale), 9) if scale else None))
    return result


def gather(root, pins):
    inputs, = geo.readback(root, pins, matrix.SOUND, matrix.V445, ["INPUTS.json"])
    sources = tail.source_map(inputs)
    bindings, = geo.readback(root, pins, SLOTS, V459, ["BINDINGS.csv"])
    picked = [z for z in bindings if z["request"] in ("947", "1040")]
    effects = geo.keyed(picked, "event")
    entries = [z for z in bindings if (z["event"] in effects and z["bus"] == "SE") or
               z["family"] == "ac2201" or z["request"] == "9737"]
    cache, by_id, groups = {}, {}, defaultdict(list)
    for z in entries:
        h = z["source_sha256"]
        path = sources[h]
        check(z["blocked"] == "False" and z["bus"] != "BGM" and z["nominal"] == z["projected"],
              "new uncertain onset or bus")
        if h not in cache:
            cache[h] = tail.ogg.exact(path, h, int(z["length"]))
            pins[str(path)] = h
        req = z["request"]
        check(by_id.setdefault(req, h) == h and len(cache[h]) == int(z["length"]), "unstable request source")
        groups[z["event"]].append(z)
    check(len(effects) == 43 and sum(z["request"] == "947" for z in picked) == 32, "effect count")
    return effects, groups, {req: cache[h] for req, h in by_id.items()}


def effect_pairs(root, pins, effects, groups, waves):
    sites, pairs, controls = [], [], []
    for e, item in effects.items():
        others = [x for x in groups[e] if x["origin"] == "event" and x["bus"] == "SE"]
        check(item["slot"] == "5" and item["origin"] in ("primary", "secondary"), "effect slot")
        sites.append(dict(event=e, effect=item["request"], host=item["host"], slot=item["slot"],
                          start=int(item["nominal"]), effect_sha256=item["source_sha256"], root_se=len(others)))
        for v in others:
            q, other = item["request"], v["request"]
            dst, src = waves[other], waves[q]
            probe = fit(dst, src, int(item["nominal"])-int(v["nominal"]))
            pairs.append(dict(event=e, effect=q, root=other, root_slot=v["slot"], root_sha256=v["source_sha256"],
                              **probe, risk=abs(probe["best_score"]) >= .8, auto_mix=False))
            if pairs[-1]["risk"]:
                controls.extend(dict(event=e, **z) for z in windows(dst, src, probe["best_lag"]))
    check(len(pairs) == 23 and {z["event"] for z in pairs if z["risk"]} ==
          {"ac2101_002", "ac2201_002", "ac4911_002"} and not any(z["same_pcm"] for z in pairs),
          "recheck effect overlap")
    fx, overlaps = geo.readback(root, pins, cat.sound.OUT, cat.V487, ["EFFECTS.csv", "OVERLAPS.csv"])
    mix_inputs, = geo.readback(root, pins, cat.OUT, V489, ["INPUTS.json"])
    path, = [Path(p) for p in mix_inputs if "v316_" in p and p.endswith("PRODUCTION_VERIFICATION.json")]
    mix = geo.pinned(pins, path, mix_inputs[str(path)])["mix"]
    held = []
    for z in fx:
        e, q = z["event"], z["request"]
        prior, = [x for x in overlaps if x["event"] == e and x["bus"] == "SE"]
        target, = [c for c in mix["cues"] if c["unit"] == e and c["bus"] == "SE"]
        path = Path(target["source"])
        wave = tail.ogg.exact(path, target["sha256"], target["granule"])
        pins[str(path)] = target["sha256"]
        check(sha(waves[q]) == z["pcm_sha256"] and not wave[target["samples"]:].any() and
              target["request"] == prior["other_request"] and
              z["stop_known"] == z["gain_known"] == z["start_observed_in_cat"] == "False", "held source drift")
        fit_result = fit(wave[:target["samples"]], waves[q], int(z["local"])*SPF-target["start_sample"])
        check(fit_result["both_nonzero"] == int(prior["both_nonzero"]) == 0, "unexpected direct overlap")
        held.append(dict(event=e, effect=q, root=target["request"], **fit_result, auto_mix=False))
    return sites, pairs, controls, held


def kuroe(root, pins, groups, waves):
    clips, audio = geo.readback(root, pins, matrix.old.OUT, matrix.V492, ["CLIPS.csv", "AUDIO.csv"])
    layers, = geo.readback(root, pins, matrix.SCENE, matrix.V320, ["LAYERS.csv"])
    selectors, = geo.readback(root, pins, matrix.OUT, tail.V493, ["SELECTORS.csv"])
    tails, = geo.readback(root, pins, tail.OUT, V494, ["TAILS.csv"])
    binding, = [x for x in audio if int(x["nonzero"])]
    source, = [x for x in clips if x["identity"] == binding["identity"]]
    entry, = [x for x in layers if x["identity"] == source["identity"]]
    path = Path(binding["source"])
    geo.history.link(pins, path, source["sha256"])
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-map", "0:a:0", "-c:a", "pcm_s32le", "-f", "s32le", "-"])
    reference = np.frombuffer(raw, "<i4").reshape(-1, 2).astype("f8")/2**31
    check(binding["identity"] == "main:3170" and binding["audio_in_output"] == "False" and
          entry["event"] == "ac2201_006" and entry["source"] == binding["name"] and
          sha(raw) == binding["sha256_s32"] and (int(entry["end"])-int(entry["first"]))*SPF == len(reference),
          "embedded track mismatch")
    profiles, shared, checks = [], [], []
    for event, units in groups.items():
        for x in units:
            q = x["request"]
            if q == "9737":
                t, = [z for z in tails if z["event"] == event and z["request"] == q]
                check(t["source_sha256"] == x["source_sha256"] and t["boundary"] == "primary+own",
                      "unbound shared speech")
                shared.append(dict(event=event, request=q, start=x["nominal"], cut=t["cut_sample"],
                    sha256=x["source_sha256"], tail=t["tail_samples"], share=t["tail_energy_fraction"]))
            if x["family"] != "ac2201":
                continue
            dst = int(x["nominal"])-int(entry["first"])*SPF
            fit_result = fit(reference, waves[q], dst)
            profiles.append(dict(event=event, request=q, bus=x["bus"], slot=x["slot"], **fit_result))
            if q == "8055":
                checks = windows(reference, waves[q], fit_result["best_lag"])
    order = sorted(profiles, key=lambda x: -abs(x["best_score"]))
    check(len(order) == 8 and order[0]["request"] == "8055" and order[0]["best_lag"] == 1573 and
          order[0]["nominal"] == SPF and abs(order[1]["best_score"]) < .1 and
          len([q for q in checks if (q["score"] or 0.) > .5]) >= 7 and len(shared) == 3 and
          len({(x["sha256"], x["start"]) for x in shared}) == 1, "review mixed-in speech")
    edits = [z for z in selectors if z["family"] == "ac2201"]
    check(len(edits) == 5 and all(z["sources"] == z["old_catalog_refs"] and z["render_allowed"] == "False"
                                   for z in edits), "material is not a scene")
    return profiles, checks, shared


def build(root):
    pins = {}
    effects, grouped, waves = gather(root, pins)
    sites, pairs, samples, cat_rows = effect_pairs(root, pins, effects, grouped, waves)
    fits, controls, reused = kuroe(root, pins, grouped, waves)
    summary = dict(pending_effect_sites=len(sites), compared_root_pairs=len(pairs),
        high_similarity=[x["event"] for x in pairs if x["risk"]], same_pcm=sum(x["same_pcm"] for x in pairs),
        held_cat=len(cat_rows), kuroe_top=max(fits, key=lambda z: abs(z["best_score"])),
        shared_9737=len(reused), render_allowed=False, human_approved=False, upload=False,
        scope="No signal added or removed. Similarity indicates double-mix risk, not equal source, gain, "
              "or observed onset. The historical silent material remains unchanged.")
    return fam.stages.policy.outputs(summary, pins, EFFECTS=sites, PAIRS=pairs, WINDOWS=samples, CAT=cat_rows,
        EMBEDDED=fits, EMBEDDED_WINDOWS=controls, SHARED_9737=reused)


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
