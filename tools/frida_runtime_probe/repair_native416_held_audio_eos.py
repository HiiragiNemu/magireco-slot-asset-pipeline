"""Replay four held control mixes from their bound sources, restoring only evidenced decoder tails."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import repair_native416_held_reflow as reflow
from . import audit_native416_vorbis_origin as ogg
from .audit_final_media_history import check, sha

prev, repair = reflow.prev, reflow.repair
fam, geo = prev.fam, prev.geo
OUT = "native416_held_audio_eos_v478_20261216"
V436 = "5A858B564396D7EEAE2DEE46958BA4D56EBA7398ECD77F237229F00A8235E84F"
V473 = "042CF9C864373E6691FCB7CFF70BBB214617B9294601F23E8318468728829E2E"
V477 = "69089C72BFC66F5898536E0D575E304F3B2E1A27AD05894E656C09D716E5E0CB"
SPF = 1600


def source_clock(path, digest, prior, correction):
    """Only trust packet-derived end positions, not an earlier edit's declared sample count."""
    raw = path.read_bytes()
    check(sha(raw) == digest, "source changed")
    serial, pages = ogg.unwrap(raw)
    channels, sizes = ogg.modes(pages[0][2]+pages[1][2])
    timing = ogg.clock(pages, sizes)
    n = timing["eos"]
    if prior:
        check(Path(prior["path"]) == path and int(prior["eos"]) == n and
              int(prior["channels"]) == channels, "conflicting source clock")
    if len(pages) == 3:
        pcm, proof = ogg.recover(raw, timing, serial, pages)
        check(correction and all(proof[k] == correction[k] for k in ("ordinary_pcm", "corrected_pcm")) and
              proof["demux_delta"] == int(correction["demux_delta"]) == -128, "unclassified decoder tail")
        delta = proof["demux_delta"]
    else:
        pcm = ogg.decode(raw)
        check(not correction and len(pcm) == n, "unexpected demux length")
        delta = 0
    check(pcm.shape == (n, 2) and np.isfinite(pcm).all(), "PCM or channel drift")
    return pcm, dict(sha256=digest, path=str(path), in_v436=bool(prior), channels=channels,
                     eos=n, decoder_delta=delta, pcm_sha256=sha(pcm))


def extent(wave, start, end, stop, delta, bus):
    """A deliberate silent suffix may be omitted. Never extend into another chapter."""
    n = end-start
    check(0 < n <= len(wave) and 0 <= start < end <= stop and bus in ("VOICE", "SE"), "cue bounds")
    if n == len(wave):
        return "FULL", end
    if delta and n == len(wave)+delta:
        check(start+len(wave) <= stop, "decoder tail crosses cut")
        return ("RESTORE_SIGNAL" if wave[n:].any() else "RESTORE_ZERO"), start+len(wave)
    check(not delta and bus == "SE" and not wave[n:].any(), "unexplained truncation")
    return "ZERO_SUFFIX", end


def versions(root, pins, number):
    family, version, digest, _ = prev.CONTROLS[number]
    folder = prev.control_folder(number)
    records, info, cuts, cues = geo.readback(root, pins, folder, digest,
        ["INPUTS.json", "SUMMARY.json", "CHAPTERS.csv" if number == 26 else "CUTS.csv",
         "CUES.csv" if number == 26 else "AUDIO.csv"])
    which = {24: 312, 25: 265, 26: 272, 28: 265}[number]
    path, = [Path(p) for p in records if Path(p).name == "PRODUCTION_VERIFICATION.json"
             and Path(p).parent.name == family and Path(p).parent.parent.name.startswith(f"no_bgm_editions_v{which}_")]
    check(path.resolve().is_relative_to(root) and info["approved"] is False and info["publishable"] is False,
          "source not held")
    mix = geo.pinned(pins, path, records[str(path)])["mix"]
    sources = {}
    for z in mix["cues"]:
        source = z["source"]
        ref = source if isinstance(source, dict) else dict(path=source, sha256=z["sha256"])
        q = str(z.get("request_id") or z["request"])
        key = q, ref["sha256"], z["bus"]
        value = Path(ref["path"]), int(z["sound_id"])
        check(sources.setdefault(key, value) == value, "ambiguous source identity")
    return info, geo.keyed(cuts, "event"), cues, sources, mix["gain"]


def diff_regions(before, after, fixes):
    """Require a bit-identical stereo matrix outside the logged edit windows."""
    mask = np.zeros(len(before), dtype=bool)
    for z in fixes:
        if z["action"] != "RESTORE_SIGNAL":
            continue
        a, b = z["old_end"], z["end"]
        check(not mask[a:b].any(), "overlapping repair ranges")
        mask[a:b] = True
    delta = (before.view("<u4") != after.view("<u4")).any(axis=1)
    check(np.array_equal(mask, delta), "unbound mix difference or missing signal")
    return int(mask.sum()), float(np.max(np.abs(after-before)))


def apply_mix(root, pins, k, ledger, short, cache, identities, subtitles):
    info, cuts, cues, sources, gain = versions(root, pins, k)
    family, version, _, _ = prev.CONTROLS[k]
    old = np.zeros((info["frames"]*SPF, 2), "<f4")
    corrected = np.zeros_like(old)
    placements, fixes = [], []
    for z in cues:
        q, event, bus = z["request"], z["event"], z["bus"]
        digest = z.get("sha256") or z.get("source") or z["source_sha256"]
        path, sound = sources[q, digest, bus]
        if digest not in cache:
            cache[digest], identities[digest] = source_clock(path, digest, ledger.get(digest), short.get(digest))
            pins[str(path)] = digest
        wave, proof = cache[digest], identities[digest]
        check(Path(proof["path"]) == path and str(sound) == z.get("sound", str(sound)), "source mismatch")
        start, end = int(z["start"]), int(z["end"])
        alias = z.get("alias_of", "")
        if alias:
            check(k == 24 and event in ("ac6007_007", "ac6007_010") and alias == "ac6007_008" and
                  q == "946" and bus == "SE" and any(t["event"] == alias and
                  all(t[key] == z[key] for key in ("sha256", "start", "end", "request", "bus")) for t in cues),
                  "alias drift")
        chapter = cuts[alias or event]
        a, b = int(chapter["start_frame"])*SPF, int(chapter["end_frame_exclusive"])*SPF
        check(a <= start < end <= b <= len(old), "cue escapes chapter")
        action, updated = extent(wave, start, end, b, proof["decoder_delta"], bus)
        if alias:
            action = "ALIAS_NO_REPLAY"
        else:
            old[start:end] += wave[:end-start]
            corrected[start:updated] += wave[:updated-start]
        row = dict(group=k, family=family, clock="v"+str(version), event=event, request=q, sound=sound,
                   bus=bus, start=start, old_end=end, end=updated, source_samples=len(wave), sha256=digest,
                   action=action, alias=alias)
        placements.append(row)
        if end != updated:
            tail = wave[end-start:updated-start]
            slack = ""
            if bus == "VOICE":
                page, = [t for t in subtitles if t["event"] == event and t["request"] == q
                         and t["edition"] == "ja" and int(t["first"])*SPF == start]
                slack = int(page["end"])*SPF-updated
                check(slack >= 0, "tail crosses page")
            fixes.append(dict(**row, added=len(tail), peak=float(np.abs(tail).max()), page_slack=slack,
                              chapter_slack=b-updated, tail_pcm_sha256=sha(tail)))
    old *= gain
    corrected *= gain
    check(sha(old) == info["pcm_sha256"] and np.isfinite(corrected).all() and
          float(np.abs(corrected).max()) < 1, "mix drift or clipping")
    changed, error = diff_regions(old, corrected, fixes)
    stats = dict(group=k, family=family, clock="v"+str(version), gain=gain, frames=info["frames"],
                 samples=len(old), cues=len(cues), fixes=len(fixes), modified_positions=changed,
                 legacy_pcm=sha(old), corrected_pcm=sha(corrected), peak=float(np.abs(corrected).max()),
                 max_abs_difference=error)
    return stats, placements, fixes


def build(root):
    pins, cache, identities = {}, {}, {}
    ledger, short = geo.readback(root, pins, ogg.OUT, V436, ["CLOCKS.csv", "CORRECTIONS.csv"])
    ledger, short = geo.keyed(ledger, "sha256"), geo.keyed(short, "sha256")
    pages, = geo.readback(root, pins, reflow.OUT, V477, ["PAGES.csv"])
    speech, = geo.readback(root, pins, repair.OUT, V473, ["CUES.csv"])
    totals, placements, fixes = [], [], []
    for k in prev.CONTROLS:
        result, cues, tails = apply_mix(root, pins, k, ledger, short, cache, identities, pages+speech)
        totals.append(result)
        placements.extend(cues)
        fixes.extend(tails)
    classes = Counter(z["action"] for z in placements)
    check(len(placements) == 202 and len(cache) == 112 and classes["ALIAS_NO_REPLAY"] == 2 and
          classes["RESTORE_SIGNAL"] == 10 and classes["RESTORE_ZERO"] == 18 and
          all(t["added"] == 128 and (t["bus"] == "VOICE") == (t["peak"] > 0) for t in fixes),
          "changed correction set")
    summary = dict(groups=4, sources=len(cache), outside_v436=sum(not z["in_v436"] for z in identities.values()),
                   calls=len(placements), actions=dict(classes), signal_changes=sum(
                   z["modified_positions"] for z in totals), retained_gain=True, human_approved=False,
                   render_allowed=False, upload=False,
                   scope="Unencoded control mixes only. Reconstruct the prior PCM exactly, then restore verified "
                         "decoder tails in place. No click, stop, app timing or audibility verdict.")
    return fam.stages.policy.outputs(summary, pins, RECORDINGS=list(identities.values()), MIXES=totals,
                                     CALLS=placements, TAILS=fixes)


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
