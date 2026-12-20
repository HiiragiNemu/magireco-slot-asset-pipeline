"""Compare silent-by-policy file audio against independent scheduled requests. No retiming or mixing."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_pending_mana_audio as mana
from .audit_final_media_history import check, sha

geo, fam, matrix, overlap = mana.geo, mana.fam, mana.matrix, mana.overlap
OUT = "native416_embedded_request_pairs_v501_20261216"
V500 = "D4B35492C9E264A7CBD4F663AC04F48AF2C5F77D8DADC6C6CFBA6DF8885B6753"
SPF = overlap.SPF
BLOCK = 4800


def clocks(layer, cue):
    check(layer["event"] == cue["event"] and layer["status"] == "STRUCTURAL_KEY" and
          int(layer["cut_offset"]) == 0 and cue["blocked"] == "False" and cue["bus"] in ("VOICE", "SE"),
          "unsupported layer or request")
    base = int(layer["first"])*SPF
    nominal, projected = int(cue["nominal"]), int(cue["projected"])
    check(min(base, nominal, projected) >= 0 and (nominal == projected or cue["bus"] == "SE"),
          "unresolved clock")
    return nominal-base, projected-base


def contrast(left, right, expected):
    check(left.ndim == right.ndim == 2 and left.shape[1] == right.shape[1] == 2 and left.any()
          and len(right) and np.isfinite(left).all() and np.isfinite(right).all(), "invalid comparison")
    if not right.any():
        length = max(0, min(len(left), expected+len(right))-max(0, expected))
        return dict(silent_request=True, nominal=expected, overlap=length, both_nonzero=0,
                    nominal_score=None, best_lag=None, shift=None, best_score=None, same_pcm=False,
                    windows=0, supporting=0, screen_hit=False, mix_embedded=False, retime=False)
    probe = overlap.fit(left, right, expected)
    # Test the *same* lag in several full non-overlapping windows; never fit each one separately.
    windows = overlap.windows(left, right, probe["best_lag"], BLOCK)
    sign = 1 if probe["best_score"] >= 0 else -1
    support = sum(sign*(z["score"] or 0.) >= .5 for z in windows)
    return dict(silent_request=False, **probe, windows=len(windows), supporting=support,
                screen_hit=support >= 3 and abs(probe["shift"]) <= SPF,
                mix_embedded=False, retime=False)


def read_track(job):
    row, track = job
    path = Path(row["path"])
    check(track["use_embedded"] == row["use_embedded"] == "False" and track["identity"] == row["identity"]
          and track["name"] == row["name"] and sha(path.read_bytes()) == row["mp4_sha256"], "container mismatch")
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", str(path),
        "-map", "0:a:0", "-c:a", "pcm_s32le", "-f", "s32le", "-"], timeout=60)
    check(sha(raw) == track["pcm_sha256"] and len(raw) == int(track["samples"])*8 == int(row["frames"])*SPF*8,
          "changed file audio")
    return np.frombuffer(raw, "<i4").reshape(-1, 2).astype("f8")/2**31


def build(root):
    pins = {}
    sources, audio, roster = geo.readback(root, pins, mana.OUT, V500, ["SOURCES.csv", "AUDIO.csv", "EVENTS.csv"])
    layers, = geo.readback(root, pins, matrix.SCENE, matrix.V320, ["LAYERS.csv"])
    bindings, = geo.readback(root, pins, overlap.SLOTS, overlap.V459, ["BINDINGS.csv"])
    inputs, = geo.readback(root, pins, matrix.SOUND, matrix.V445, ["INPUTS.json"])
    paths = overlap.tail.source_map(inputs)
    by_id = geo.keyed(sources, "identity")
    tracks = geo.keyed([z for z in audio if int(z["nonzero"])], "identity")
    owners = {(z["event"], i) for z in roster for i in z["nonzero"].split("|") if i}
    uses = [z for z in layers if z["identity"] in tracks]
    check(len(uses) == len(owners) and {(z["event"], z["identity"]) for z in uses} == owners
          and {i for _, i in owners} == set(tracks) and all(z["playback_policy"] == mana.OFF for z in roster),
          "layer ownership or player policy")
    events = {e for e, _ in owners}
    pending = [z for z in bindings if z["event"] in events]
    cues = [z for z in pending if z["bus"] != "BGM"]
    groups = fam.stages.sel.grouped(cues)
    check(set(groups) == events and len(pending)-len(cues) == 9 and
          Counter(z["bus"] for z in cues) == {"VOICE": 60, "SE": 44}, "pending requests")
    lengths = {}
    for z in cues:
        h, n = z["source_sha256"], int(z["length"])
        check(lengths.setdefault(h, n) == n and h in paths, "unbound request")
    with ThreadPoolExecutor(max_workers=5) as pool:
        files = dict(zip(tracks, pool.map(read_track, [(by_id[i], t) for i, t in tracks.items()]), strict=True))
        sounds = dict(zip(lengths, pool.map(overlap.tail.ogg.exact, [paths[h] for h in lengths],
                                              lengths, lengths.values()), strict=True))
    pins.update({by_id[i]["path"]: by_id[i]["mp4_sha256"] for i in files})
    pins.update({str(paths[h]): h for h in lengths})
    pairs = []
    for layer in uses:
        event, ident = layer["event"], layer["identity"]
        check(layer["source"] == tracks[ident]["name"] and
              len(files[ident]) == SPF*(int(layer["end"])-int(layer["first"])), "layer extent")
        for cue in groups[event]:
            raw, projected = clocks(layer, cue)
            h = cue["source_sha256"]
            result = contrast(files[ident], sounds[h], projected)
            pairs.append(dict(event=event, identity=ident, embedded_sha256=tracks[ident]["pcm_sha256"],
                first=layer["first"], end=layer["end"], bus=cue["bus"], request=cue["request"],
                request_sha256=h, slot=cue["slot"], request_samples=lengths[h], raw_relative=raw,
                projected_event_sample=cue["projected"], **result))
    check((len(tracks), len(uses), len(events), len(pairs)) == (35, 40, 38, 109), "scope changed")
    old, = geo.readback(root, pins, overlap.OUT, mana.V495, ["SUMMARY.json"])
    kuroe, = [z for z in pairs if z["event"] == "ac2201_006" and z["request"] == "8055"]
    check(all(kuroe[k] == v for k, v in old["kuroe_top"].items()), "Kuroe control")
    hits = [z for z in pairs if z["screen_hit"]]
    silent = [z for z in pairs if z["silent_request"]]
    check(len(silent) == 3 and {(z["event"], z["bus"], z["request"], z["request_samples"]) for z in silent}
          == {("ac4908_"+suffix, "SE", "1808", 51121) for suffix in ("026", "039", "067")},
          "recheck silent requests")
    summary = dict(events=len(events), layers=len(uses), container_tracks=len(tracks),
        distinct_pcm=len({z["pcm_sha256"] for z in tracks.values()}), cues=Counter(z["bus"] for z in cues),
        excluded_bgm=len(pending)-len(cues), distinct_recordings=len(sounds), pairs=len(pairs),
        raw_clock_deltas=sum(z["nominal"] != z["projected"] for z in cues),
        exact_pcm=sum(z["same_pcm"] for z in pairs), screen_hits=Counter(z["bus"] for z in hits),
        hit_events=len({z["event"] for z in hits}), hit_tracks=len({z["identity"] for z in hits}),
        silent_request_pairs=len(silent), tested=len(pairs)-len(silent),
        window=BLOCK, render_allowed=False, human_approved=False, upload=False,
        scope="Compare only co-owned requests at the projected layer-relative start (nominal in PAIRS). "
              "A hit means at least three 100 ms windows with signed support >=0.5 at one best lag within "
              "one frame of projection. Not a source identity, a stop rule or permission to shift or mix. "
              "A miss never implies missing dialogue.")
    return fam.stages.policy.outputs(summary, pins, PAIRS=pairs)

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
