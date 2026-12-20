"""Check active post-caption regions for a delayed copy of earlier sound, not just threshold crossings."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_review_audio_replay as replay
from .audit_final_media_history import check, sha

geo, fam, stages, audio = replay.geo, replay.fam, replay.stages, replay.audio
trial = replay.trial
OUT = "native416_review_tail_recurrence_v552_20261216"
V551 = "2E9A9E810BDA1A46913E68C236EC3D470EE8D7F96741E89E60F3793076A6F451"
V550 = "B97BFAA89E42934159CD6FB19BD1356EB372710F6F362AB79182CFF577E11E4E"


def scores(signal, first, n, limit):
    """Lag k compares [first,first+n) with [first-k,first-k+n), preserving channel order."""
    check(0 < n <= limit <= first and first+n <= len(signal) and signal.shape[1:] == (2,),
          "invalid delay search")
    x = signal[first-limit:first+n].astype("f8")
    check(np.isfinite(x).all(), "nonfinite tail")
    y = x[-n:]
    length = 1 << (len(x)+n-2).bit_length()
    product = np.fft.rfft(x, length, axis=0)*np.fft.rfft(y[::-1], length, axis=0)
    corr = np.fft.irfft(product, length, axis=0)[n-1:len(x)].sum(axis=1)
    energy = np.r_[0., np.cumsum((x*x).sum(axis=1))]
    both = (energy[n:]-energy[:-n])*(y*y).sum()
    return np.divide(corr, np.sqrt(np.maximum(both, 0)), out=np.zeros_like(corr), where=both > 1e-14)[::-1]


def probe(wave, first):
    # Both halves use the same search range; every reference sample precedes the tested tail.
    n = min(6000, (len(wave)-first)//2)
    limit = min(first, 48000)
    check(n >= 2400 and 2*n+960 < limit, "too little audio for two independent lag peaks")
    a, b = [scores(wave, first+i*n, n, limit) for i in range(2)]
    lead, confirm = [2*n+int(np.argmax(t[2*n:])) for t in (a, b)]
    candidates = np.arange(2*n, limit+1)
    other = float(a[candidates[np.abs(candidates-lead) > 480]].max())

    def power(pos):
        return float(np.mean(wave[pos:pos+n*2].astype("f8")**2))
    before = power(first-lead)
    after = power(first)
    ratio = 10*np.log10(after/before) if min(before, after) > 0 else None
    match = bool(lead == confirm and a[lead] >= .40 and b[lead] >= .70 and
                 a[lead]-other >= .10 and ratio is not None and ratio <= -6.)
    return dict(half_samples=n, limit=limit, lag=lead, heldout_lag=confirm,
                lag_ms=round(lead/48, 4), correlation=round(float(a[lead]), 6),
                heldout_correlation=round(float(b[lead]), 6), runner_up=round(other, 6),
                level_delta_db=round(float(ratio), 3) if ratio is not None else None, recurrence=match)


def windows(wave, first, lag):
    """Local matches at the fixed delay. Later bins can refer to a preceding echo, not a new onset."""
    for off in range(0, min(48000, len(wave)-first)-2399, 2400):
        pos = first+off
        x, y = [wave[i:i+2400].astype("f8") for i in (pos-lag, pos)]
        norm = np.sqrt((x*x).sum()*(y*y).sum())
        check(norm > 0, "empty local comparison")
        yield dict(offset_ms=off//48, cosine=round(float((x*y).sum()/norm), 6),
                   rms_db=round(float(10*np.log10((y*y).mean())), 4),
                   strong_10ms=audio.window_power(y)["strong"], before_caption_end=pos-lag+2400 <= first)


def build(root):
    pins = {}
    totals, = geo.readback(root, pins, replay.OUT, V551, ["MATCHES.csv"])
    check(len(totals) == 15 and all(t["recorded"] == t["reproduced"] for t in totals), "different replay")
    changes, = geo.readback(root, pins, trial.OUT, V550, ["CHANGES.csv"])
    earlier, = geo.readback(root, pins, trial.trial.dwell.OUT, trial.trial.V545, ["TAILS.csv"])
    recent, = geo.readback(root, pins, audio.OUT, trial.coverage.V548, ["WINDOWS.csv"])
    cues, = audio.binding(root, pins, "STEMS.csv")
    roster = {(s["group"], s["ordinal"]): s for s in cues}
    pcm, bank, _ = audio.fifo.sound_bank(root, pins)
    ledger = {(z["group"], z["page"]): z for z in changes}
    jobs = []
    for z in earlier:
        jobs.append((z, z["sound_sha256"], int(z["sample"]), int(z["end"])*1600, int(z["past_end"]), None))
    for z in recent:
        if z["kind"] == "TAIL" and int(z["active"]):
            s = roster[z["group"], z["ordinal"]]
            check(s["bus"] == "VOICE" and all(z[k] == s[k] for k in ("event", "request", "sha256")),
                  "not this voice")
            jobs.append((z, z["sha256"], int(s["sample"]), int(z["first_sample"]),
                         int(z["stop_sample"])-int(z["first_sample"]), s))
    detail, local, seen = [], [], {}
    for z, h, start, at, n, s in jobs:
        first = at-start
        key = h, first, n
        if key not in seen:
            if h in bank:
                wave = pcm(h)
            else:
                check(s and s["group"] == "39", "unknown recording")
                path = Path(s["path"])
                wave = audio.ogg.exact(path, h, int(s["samples"]))
                check(sha(wave) == s["pcm_sha256"], "unbound story audio")
                pins[str(path)] = h
            check(len(wave) == first+n and at % 1600 == 0, "voice duration")
            p = seen[key] = probe(wave, first)
            if p["recurrence"]:
                local.extend(dict(request=z["request"], sha256=h, **q) for q in windows(wave, first, p["lag"]))
        p = seen[key]
        edit = ledger.get((z["group"], z["page"]))
        check(not edit or (int(edit["previous_end"])*1600 == at and edit["request"] == z["request"]),
              "wrong change")
        stop = int(edit["end"]) if edit else at//1600
        flag = ("AB_LISTEN_ONLY" if stop > at//1600 else "KEEP_ORIGINAL") if p["recurrence"] else "NO_MATCH"
        detail.append(dict(group=z["group"], event=z["event"], request=z["request"], page=z["page"],
                           sha256=h, tail_start=first, tail_samples=n, end=at//1600, trial_end=stop,
                           **p, action=flag))
    hits = [z for z in detail if z["recurrence"]]
    check(len(jobs) == 28 and len(seen) == len({z["sha256"] for z in detail}) == 22 and
          Counter(z["request"] for z in hits) == {"2833": 1, "2845": 6, "9169": 1}, "recurrence set")
    summary = dict(tails=len(detail), recordings=len(seen), matches=len(hits),
                   distinct_matches=len({z["sha256"] for z in hits}), actions=dict(Counter(
                       t["action"] for t in detail)), human_approved=False, upload=False,
                   render_allowed=False, changes_applied=False,
                   scope="Two adjacent windows agree on a prior delay within a single recording. "
                         "Not proof of an effect or absent speech. Keep v550 reversible; check 37 and 39.")
    return stages.policy.outputs(summary, pins, TAILS=detail, BINS=local)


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
