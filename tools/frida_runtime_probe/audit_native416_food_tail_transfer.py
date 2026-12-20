"""Measure where a limiter-tail repair would survive a final AAC encode. No new media."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_held_aac_replay as codec
from . import audit_native416_imported_audio_origins as origin
from . import audit_native416_review_voice_sidecars as captions
from .audit_final_media_history import check, sha

geo, fam, stages, ledger = origin.geo, origin.fam, origin.stages, origin.ledger
OUT = "native416_food_tail_transfer_v558_20261216"
V557 = "B3CA2A08FDDB26FF0DBCC8FE9081F880E7E0F5F84BCC1FA05B47AC04B8F36227"
LEN = origin.LOOK


def overlap(end_sample, page):
    check(int(page["sample"])+int(page["audio_samples"]) == end_sample and
          end_sample <= int(page["chapter_end"])*1600, "tail binding")
    return max(0, end_sample-int(page["end"])*1600)


def projection(actual, reference):
    a, b = [v.ravel().astype("f8") for v in (actual, reference)]
    check(a.shape == b.shape and float(b@b) > 0, "no reference for projection")
    return float((a@b)/(b@b)), float(np.linalg.norm(a-b)/np.linalg.norm(b))


def overlay(before, windows):
    """Add only the missing suffix to the existing edit, not a second lossy route encode."""
    test = before.copy()
    last, total = 0, 0
    for start, suffix in sorted(windows.items()):
        stop = start+LEN
        check(last <= start < stop <= len(before) and suffix.shape == (LEN, 2)
              and np.isfinite(suffix).all(), "invalid or overlapping correction")
        test[start:stop] += suffix
        last, total = stop, total+LEN
    check(total and np.count_nonzero((test != before).any(axis=1)) == total, "unexpected correction count")
    return test


def tail_sources(root, pins, evidence, pcm, byname, recipe, gain, pages):
    windows, snips = [], {}
    for z in sorted(evidence, key=lambda x: int(x["delivery_sample"])):
        if int(z["changed"]) == 0:
            continue
        event, key = z["event"], z["request"]
        where = root/"production_manifests_v20_frame_grid_20260715/events"/(event+".json")
        cues = geo.pinned(pins, where, recipe[str(where)])["audio"]
        layers = [(int(c["start_ms"])*48, pcm(byname[Path(c["path"]).name])) for c in cues]
        i, n = int(z["sample_start"]), int(z["sample_start"])+int(z["available"])
        stop, raw = origin.mix_tail(layers, n)
        check(stop == i and sha(raw) == z["flushed"], "different tail PCM")
        source, = [c for c in cues if str(c["request_id"]) == key]
        ref = byname[Path(source["path"]).name]
        at = int(z["delivery_sample"])
        test = raw[i:i+LEN]*gain
        check(at not in snips and len(test) == LEN, "duplicated control")
        snips[at] = test
        page = pages.get(key)
        if page:
            check(page["event"] == event and ref == page["sound_sha256"], "subtitle or recording mismatch")
        windows.append(dict(request=key, event=event, first=at, end=at+LEN, category="VOICE" if page else "SE",
                            page=page["page"] if page else "", beyond_page=overlap(at+LEN, page) if page else "",
                            pcm_sha256=sha(test), pcm_peak=float(np.abs(test).max())))
    check(len(snips) == 5 and {z["request"] for z in windows if z["category"] == "VOICE"} == {"3501", "3513"},
          "wrong tail selection")
    return windows, snips


def trial(name, before, decoded, previous, windows, snips):
    affected = {z["first"] for z in windows if name == "ALL" or z["category"] == "VOICE"}
    test = overlay(before, {k: snips[k] for k in affected})
    raw, digest, after = codec.transcode(test)
    new = codec.decode(raw, len(before))
    peak = float(np.abs(new).max())
    check(peak < 1, "decoded clipping")
    count = sum(x != y for x, y in zip(previous, after, strict=True))
    drift = (new != decoded).any(axis=1)
    results = []
    for z in windows:
        start, stop = z["first"], z["end"]
        g0, r0 = projection(decoded[start:stop], snips[start])
        g1, r1 = projection(new[start:stop], snips[start])
        if z["category"] == "VOICE":
            check(abs(g0) < .02 and .95 < g1 < 1.05 and r0 > .95 and r1 < .10, "voice control mismatch")
        results.append(dict(mode=name, **z, included=start in affected, legacy_gain=g0, trial_gain=g1,
                            relative_error_before=r0, relative_error_after=r1,
                            decoded_changes=int(drift[start:stop].sum()), apply=False, extend_caption=False))
        if start in affected:
            drift[start:stop] = False
    report = dict(mode=name, windows=len(affected), positions=LEN*len(affected), trial_pcm=sha(test),
                  trial_aac=digest, packet_delta=count, decoded_peak=peak, decoded_changes_outside=int(drift.sum()),
                  max_delta_outside=float(np.max(np.abs(new[drift]-decoded[drift]), initial=0.)), applied=False)
    return report, results


def build(root):
    pins = {}
    evidence, recipe = geo.readback(root, pins, origin.OUT, V557, ["TAILS.csv", "INPUTS.json"])
    files, = geo.readback(root, pins, ledger.OUT, origin.V556, ["FILES.csv"])
    pages, = geo.readback(root, pins, captions.dwell.OUT, captions.V545, ["VOICES.csv"])
    locks = ledger.audio.fifo.locks
    watch, = geo.readback(root, pins, locks.WATCH, locks.V483, ["FIRST_WATCH.csv"])
    group, = (v for v in watch if v["group"] == "4")
    doc = geo.pinned(pins, Path(group["evidence_path"]), group["evidence_sha256"])
    pcm, bank, byname = ledger.audio.fifo.sound_bank(root, pins)
    before, _ = ledger.route(root, pins, 4, doc, int(group["frame_count"])*1600, pcm, bank)
    original = geo.pinned(pins, root/"no_bgm_editions_v291_ac0908_premia_voice_20261212"/
                          "ac0908/PRODUCTION_VERIFICATION.json", origin.grid.V291)
    ref = geo.keyed([z for z in pages if z["group"] == "4"], "request")
    windows, snippets = tail_sources(root, pins, evidence, pcm, byname, recipe, original["mix"]["gain"], ref)
    raw, digest, previous = codec.transcode(before)
    tracks = [z for z in files if z["group"] == "4"]
    check(len(tracks) == 3 and {t["aac"] for t in tracks} == {digest}, "different AAC")
    for t in tracks:
        geo.history.link(pins, Path(t["path"]), t["sha256"])
    base, = (Path(z["path"]) for z in tracks if z["edition"] == "none")
    decoded = codec.decode(raw, len(before))
    check(sha(decoded) == sha(ledger.clock.audio(base)[:len(before)]), "priming or whole track changed")
    reports, outcomes = [], []
    for mode in ("ALL", "VOICE_ONLY"):
        item, rows = trial(mode, before, decoded, previous, windows, snippets)
        reports.append(item)
        outcomes.extend(rows)
    summary = dict(group=4, editions=len(tracks), prior_aac=digest, prior_pcm=sha(before),
                   tests=len(reports), windows=len(windows), voice_windows=2,
                   beyond_page_samples={z["request"]: z["beyond_page"] for z in windows if z["category"] == "VOICE"},
                   media_changed=False, human_approved=False, upload=False, render_allowed=False,
                   scope="In-memory additive PCM suffix trials. Outside-window AAC differences preclude calling "
                         "either a local patch. Keep delivered media and caption timing; no audibility claim.")
    return stages.policy.outputs(summary, pins, TRIALS=reports, WINDOWS=outcomes)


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
