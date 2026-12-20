"""Reconcile a single-body no-BGM news master with all four independent alternative mixes in RAM."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_held_aac_replay as codec
from . import audit_native416_news_edit_map as plan
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = plan.geo, plan.fam, plan.stages, plan.clocks
held, SPF = clocks.base.held, plan.SPF
OUT = "native416_news_mix_conservation_v571_20261216"
V570 = "F3376F4878CAA8CDF986D4AF489ED5D987AFDF08368ADB74AF3B4D4BA1AC0EEA"


def overlap(start, end, placed, pcm):
    """Report the displaced earlier cues, even when they are quiet. Do not mix the pre-roll."""
    check(0 <= start < end, "invalid pre-roll")
    for t in placed:
        x = int(t["primary_sample"])
        i, j = max(start, x), min(end, x+int(t["primary_length"]))
        if i >= j:
            continue
        part = pcm(t["sha256"])[i-x:j-x]
        check(len(part) == j-i and np.isfinite(part).all(), "invalid recording")
        yield dict(previous=t["unit"], request=t["request"], bus=t["bus"], first=i, end=j,
                   length=len(part), nonzero=int(np.count_nonzero(part.any(axis=1))),
                   peak=round(float(np.max(np.abs(part))), 8), sample_hash=sha(part), stack=False)


def block(entries, source, pcm, gain, base, n):
    """An alternate clock includes its own complete opening, even for the common 007 picture."""
    data = [z for z in entries if z["original"] == source]
    check(data and len({t["request"] for t in data}) == len(data), "duplicate request")
    layers = []
    for z in data:
        check(z["bus"] in ("VOICE", "SE") and z["request"] != "226" and z["stack_allowed"] == "False"
              and z["emit"] == str(z["role"] == "PRIMARY"), "invalid role or music")
        p = int(z["old_sample"])-base
        wave = pcm(z["sha256"])
        used = int(z["old_length"])
        check(0 <= p < p+used <= n and used <= len(wave) and
              (z["bus"] != "VOICE" or used == len(wave)), "source truncated")
        layers.append((p, wave[:used]))
    return held.ledger.replay.compose(n, n, gain, layers)


def primary(edit, placed, previous, gain, pcm):
    n = int(edit[-1]["stop"])*SPF
    check(n == 5000000 and len(edit) == 17, "unexpected projected length")
    parts, joins, calls, positions = [], [], [], set()
    prior = None
    for piece in edit:
        unit = piece["unit"]
        i, j, a, b = [int(piece[k])*SPF for k in ("start", "end", "out", "stop")]
        check(piece["original"] == unit and piece["role"] == "KEEP" and 0 <= i < j <= len(previous)
              and 0 <= a < b <= n and b-a == j-i and a == (int(prior["stop"])*SPF if prior else 0),
              "unbound interval")
        if prior and i != int(prior["end"])*SPF:
            last = int(prior["end"])*SPF
            zeroes = last-1-int(np.flatnonzero(previous[:last].any(axis=1))[-1])
            check(last < i and zeroes > 0, "discontinuous splice with no preceding quiet samples")
            joins.append(dict(earlier=prior["unit"], later=unit, sample=a, frame=a//SPF,
                              omitted_frames=(i-last)//SPF, preceding_zeroes=zeroes,
                              max_step=round(float(np.max(np.abs(previous[i]-previous[last-1]))), 8),
                              native_edge=False))
        parts.append(previous[i:j])
        for z in placed:
            if z["unit"] != unit:
                continue
            p, length = int(z["primary_sample"]), int(z["primary_length"])
            check((unit, z["request"]) not in positions and z["bus"] in ("VOICE", "SE") and
                  z["request"] != "226" and a <= p < p+length <= b and p-a == int(z["old_sample"])-i
                  and z["old_length"] == z["primary_length"] and z["original"] == unit, "primary clock")
            calls.append((p, pcm(z["sha256"])[:length]))
            positions.add((unit, z["request"]))
        prior = piece
    check(len(calls) == len(placed) == 28 and len(joins) == 2, "short or extra set")
    bed = held.ledger.replay.compose(n, n, gain, calls)
    check(np.array_equal(bed, np.concatenate(parts)), "stem reconstruction and original cut differ")
    return bed, joins


def check_alt(timeline, tracks, held_pcm, bed, pcm, gain):
    controls, conflicts = [], []
    primary_rows = [z for z in tracks if z["emit"] == "True"]
    for row in timeline:
        if row["role"] != "SHARED_BODY":
            continue
        e = row["original"]
        intro, = [z for z in timeline if z["original"] == e and z["role"] == "SHARED_PICTURE_NOT_CLOCK"]
        lead = (int(row["start"])-int(intro["start"]))*SPF
        check(lead == 32000 and intro["end"] == row["start"], "lost pre-roll")
        i, j, a, b = (int(row[k])*SPF for k in ("start", "end", "out", "stop"))
        check(a >= lead and j-i == b-a and i >= lead, "unbound alternate window")
        alt = block(tracks, e, pcm, gain, i-lead, j-i+lead)
        check(np.array_equal(held_pcm[i-lead:j], alt), "alternative mix is not reversible")
        part = [z for z in tracks if z["original"] == e]
        q, = [z for z in part if z["bus"] == "VOICE"]
        voice = pcm(q["sha256"])
        check(int(q["primary_sample"]) == a+SPF and int(q["old_sample"]) == i+SPF and
              len(voice) == int(q["old_length"]) == int(q["primary_length"]), "voice move")
        delta = np.flatnonzero((bed[a:b] != alt[lead:]).any(axis=1))
        check(len(delta) > 0 and np.any(alt[:lead]), "variant does not differ")
        conflicts.extend(dict(alternative=e, replaces=row["unit"], **z)
                         for z in overlap(a-lead, a, primary_rows, pcm))
        controls.append(dict(alternative=e, primary=row["unit"], lead=lead, lead_sha=sha(alt[:lead]),
                             window_start=i-lead, window_end=j, preceding_start=a-lead, primary_start=a,
                             primary_end=b, changed=len(delta), first_changed=int(delta[0]),
                             last_changed=int(delta[-1]), shared_voice_samples=len(voice), voice=q["request"],
                             primary_body_sha=sha(bed[a:b]), alternative_body_sha=sha(alt[lead:]),
                             alternative_full_sha=sha(alt), recovered=True, stack=False))
    check(len(controls) == 4 and len({z["lead_sha"] for z in controls}) == 1 and
          {z["alternative"] for z in conflicts} == {z["alternative"] for z in controls}, "pre-roll coverage")
    return controls, conflicts


def zero_source(t, wave):
    """Zero energy has no measurable start. Keep its placement and verify even the EOS sample."""
    expected = t["unit"] == "ac7205_011" and t["request"] == "10391"
    if expected:
        check(t["bus"] == "SE" and t["sha256"] ==
              "4B32C1CBE12ECA6C8DECC4F20315CB3256F17C4F43D57BCEA149E1F9FB9F6196"
              and wave.shape == (160001, 2) and not wave.any(), "expected exact silent effect")
    else:
        check(wave.any(), "unexpected silent recording")
    return expected


def build(root):
    pins = {}
    files, slots, mix = plan.sound.binding(root, pins)
    timeline, tracks, old_files = geo.readback(root, pins, plan.OUT, V570, ["MAP.csv", "TRACKS.csv", "FILES.csv"])
    check(files == old_files and len(tracks) == 41, "master changed")
    pcm, bank, _ = clocks.audio.fifo.sound_bank(root, pins)
    previous, _ = held.replay(mix, pins, pcm, bank, "1")
    keep = [z for z in timeline if z["role"] == "KEEP"]
    placed = [z for z in tracks if z["emit"] == "True"]
    check(Counter(z["bus"] for z in placed) == {"VOICE": 5, "SE": 23}
          and len({z["sha256"] for z in placed}) == 17, "sound sources lost")
    bed, joins = primary(keep, placed, previous, mix["gain"], pcm)
    alts, conflicts = check_alt(timeline, tracks, previous, bed, pcm, mix["gain"])
    buf, digest, packets = codec.transcode(bed)
    actual = codec.decode(buf, len(bed))
    check(len(actual) == len(bed) and np.abs(actual).max() < 1 and digest != slots["none"]["aac"],
          "incorrect projected AAC")
    fits = []
    for t in placed:
        def layer(z):
            return int(z["primary_sample"]), pcm(z["sha256"])[:int(z["primary_length"])]
        p, w = layer(t)
        other = [layer(z) for z in placed if z["unit"] == t["unit"] and z["request"] != t["request"]]
        silent = zero_source(t, pcm(t["sha256"]))
        if silent:
            fit = dict(cosine=None, gain=None, alternative_gain=None, negative_gain=None)
        else:
            fit = clocks.audio.fifo.fit(actual, p, p+len(w), (p, w), other)
            check(fit["cosine"] > .94 and .41 < fit["gain"] < .52, "source not evident in replay")
        fits.append(dict(unit=t["unit"], request=t["request"], bus=t["bus"], sha256=t["sha256"],
                         first=p, end=p+len(w), pcm=sha(w), silent=silent, **fit))
    result = dict(group=1, frames=len(bed)//SPF, samples=len(bed), aac=digest, packets=len(packets),
                  gain=mix["gain"], pcm=sha(bed), decoded=sha(actual), peak=round(float(np.abs(actual).max()), 8),
                  min_voice_cosine=min(z["cosine"] for z in fits if z["bus"] == "VOICE"),
                  min_effect_cosine=min(z["cosine"] for z in fits if z["bus"] == "SE" and not z["silent"]),
                  zero_source_calls=sum(z["silent"] for z in fits),
                  voices=5, effects=23, independent_alternatives=len(alts), collisions=len(conflicts),
                  preceding_voices=sorted(z["request"] for z in conflicts if z["bus"] == "VOICE"),
                  voice_positions=sum(z["length"] for z in conflicts if z["bus"] == "VOICE"),
                  new_joins=len(joins), still_held=True, render_allowed=False, human_approved=False, upload=False,
                  scope="In-memory diagnostic; two independent PCM reconstructions agree. No primary or alternate "
                        "file emitted. Alternate full spans stay addressable in the source edit, never superimposed.")
    return stages.policy.outputs(result, pins, FILES=files, JOINS=joins, FITS=fits, ALTERNATIVES=alts,
                                 CONFLICTS=conflicts)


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
