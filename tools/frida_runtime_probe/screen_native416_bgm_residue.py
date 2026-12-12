"""Detect retained instances of the six BGM IDs in the 416 event component table.

This is a fixed-rate waveform screen, not proof of the absence of all music.
The withdrawn ac0911 waveform is a mandatory positive control for 551/552.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
from pathlib import Path
import tempfile

import numpy as np

from .audit_ac0101_native416_evidence import check, load, rows
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan, write_json
from .measure_native416_overlap_audio import INDEX_SHA, SCREEN_SHA
from .rebuild_native416_sample_clock import stream_sha
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

IDS = {550, 551, 552, 553, 554, 556}
THRESHOLD = .35
DOWNSAMPLE = 8
SEGMENT = 12000


def reduce_audio(track):
    return track[:len(track)//DOWNSAMPLE*DOWNSAMPLE].reshape(-1, 2*DOWNSAMPLE).mean(1, dtype=np.float64)


def normalize(x):
    norm = np.linalg.norm(x)
    check(norm > .01, "silent BGM reference")
    return x/norm


def find_references(signal, templates):
    """Fixed-rate normalized dot product in overlapped blocks; no FFT wrap."""
    check(len(signal) >= SEGMENT, "clip too short for two-second template")
    scores = {sid: (0., 0) for sid in templates}
    n = 1 << 18
    step = n-SEGMENT+1
    for start in range(0, len(signal)-SEGMENT+1, step):
        b = signal[start:start+n]
        summed = np.cumsum(np.r_[0., b*b])
        norms = np.sqrt(np.maximum(summed[SEGMENT:]-summed[:-SEGMENT], 1e-8))
        if max(norms.max(), 0) < .001:
            continue
        x = np.fft.rfft(b, n)
        for sid, wave in templates.items():
            corr = np.fft.irfft(x*spectrum(wave, n), n)[SEGMENT-1:len(b)]/norms
            i = int(corr.argmax())
            if corr[i] > scores[sid][0]:
                scores[sid] = (float(corr[i]), (start+i)*DOWNSAMPLE)
    return {str(k): dict(score=round(v, 6), sample=a) for k, (v, a) in sorted(scores.items())}


@lru_cache(maxsize=12)
def spectrum(wave, n):
    return np.fft.rfft(normalize(np.frombuffer(wave, dtype="<f8"))[::-1], n)


def audit(plan_path):
    plan = read_plan(plan_path)
    root = Path(plan["hub_root"]).parent
    screen = verified(dict(path=str(root/"native416_slot_screen_v273_20261212/SLOT_SCREEN.json"),
                           sha256=SCREEN_SHA))
    src = load(screen)
    paths = {Path(p).name: dict(path=p, sha256=v) for p, v in src["inputs"].items()}
    refs = load(verified(paths["OGG_SOURCES.json"]))
    music = {int(r["sound_id"]): refs[r["ogg_name"]] for r in rows(verified(paths["EVENT_COMPONENTS.csv"]))
             if r["bus"] == "BGM"}
    binary = verified(dict(path=src["static"]["game_path"], sha256=src["static"]["game"]["sha256"]))
    _, buses = read_sound_divide_values(binary, set(music))
    check(set(music) == IDS and all(VOLUME_BUS[buses[k]] == "BGM" for k in music), "BGM coverage changed")
    templates = {sid: reduce_audio(audio(verified(ref)))[:SEGMENT].astype("<f8").tobytes()
                 for sid, ref in music.items()}
    prior = root/"manual_review_native416_authoritative_longforms/releases/authority_v13_33families_20261212"
    index = verified(dict(path=str(prior/"HUMAN_REVIEW_INDEX.json"), sha256=INDEX_SHA))
    withdrawn, = [x for x in load(index) if x["family"] == "ac0911" and x["primary_review"]]
    old = verified(dict(path=withdrawn["source_file"], sha256=withdrawn["sha256"]))
    ctrl = find_references(reduce_audio(audio(old)), templates)
    for k, start in (("551", 2009600), ("552", 3694400)):
        check(ctrl[k]["score"] >= .85 and abs(ctrl[k]["sample"]-start-239) <= 8,
              f"missed known positive {k} {ctrl[k]}")
    results, flagged = [], []
    cached = {}
    files = 0
    for g in plan["groups"]:
        entries = []
        for m in g["media"]:
            path = verified(m)
            digest = stream_sha(path, "a:0")
            if digest not in cached:
                cached[digest] = find_references(reduce_audio(audio(path)), templates)
            scores = cached[digest]
            entries.append(dict(edition=m["edition"], sha256=m["sha256"], aac_sha256=digest))
            files += 1
            for key, row in scores.items():
                if row["score"] >= THRESHOLD:
                    flagged.append(dict(family=g["family"], edition=m["edition"], id=key, **row))
        results.append(dict(family=g["family"], files=entries))
    check(files == plan["expected_edition_file_count"], "missing edition")
    print("BGM_SCREEN", files, "files", len(cached), "distinct AAC",
          "positive controls", ctrl["551"], ctrl["552"], "hits", flagged)
    return dict(plan_sha256=file_sha256(plan_path), music={str(k): v for k, v in music.items()},
                status="HOLD" if flagged else "NO_MATCH_IN_TESTED_TEMPLATES",
                threshold=THRESHOLD, mono_rate=6000, reference_seconds=2,
                prior_index_sha256=INDEX_SHA, positive_control=ctrl, groups=results,
                scores_by_aac=cached, flagged=flagged, files=files, owner_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit(args.plan)
    if args.out:
        name = "BGM_SCREEN.json"
        if args.out.exists():
            check(load(args.out/name) == result, "screen drift")
        else:
            with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".bgm-") as temp:
                stage = Path(temp)
                write_json(stage/name, result)
                check(load(stage/name) == result, "readback failed")
                (stage/"SHA256SUMS.txt").write_text(f"{file_sha256(stage/name)}  {name}\n", encoding="ascii")
                stage.rename(args.out)
        digest = file_sha256(args.out/name)
        check((args.out/"SHA256SUMS.txt").read_text(encoding="ascii").strip() == f"{digest}  {name}", "bad binding")
        print(name, digest)
    check(not result["flagged"], "candidate BGM found; withhold affected files")


if __name__ == "__main__":
    main()
