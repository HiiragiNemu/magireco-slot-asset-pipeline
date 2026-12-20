"""Audit ac0404 body wraps against the existing local edit and linear audio clocks."""
import argparse
import json
from pathlib import Path

import numpy as np

from . import audit_ac0404_edit_contract as edit
from .audit_final_media_history import check, sha
from .transcribe_ac0404_bound_voices import V468

geo, fam, parent = edit.geo, edit.fam, edit.parent
OUT = "ac0404_loop_seams_v475_20261216"
CASES = {edit.ENTRY: ("main:443", [99, 119]), edit.BRIDGE: ("main:463", [70]),
         edit.picture.LAST: ("main:473", [142, 181, 220, 259])}


def local_clock(host, layer, n):
    first, end = int(layer["loop"]), int(layer["child_frames"])
    check(0 < first < end < n and int(layer["first"]) == first and int(layer["end"]) == end,
          "unsupported loop plate")
    actual = parent.film.branch.movie_clock(json.loads(host["fields"]), json.loads(host["flags"]),
                                             end, first, n)
    expected = list(range(first))+[first+(i-first) % (end-first) for i in range(first, n)]
    check(actual == expected, "non-contiguous body clock")
    wraps = [i for i in range(end, n) if actual[i] == first]
    return actual, wraps


def distances(color, width):
    """Integer sum of absolute luma deltas, before overlays. Zero is not a cut criterion."""
    y = color[:, :width].astype(np.int16)
    check(len(y) > 1 and y.shape[1] == width, "short luma plane")
    return np.abs(y - np.roll(y, 1, axis=0)).sum(axis=1).tolist()


def verify_sound(start, frames, source, edited, pins):
    # Rebuild each time slice at the editorial index, never at the wrapped picture index.
    check(len(source) == len(edited) == 2 and {z["bus"] for z in source} == {"SE", "VOICE"},
          "unexpected sound count")
    keyed = geo.keyed(edited, "request")
    check(set(keyed) == {z["request"] for z in source}, "missing or replayed request")
    waves = {}
    for z in source:
        q, path, n = z["request"], Path(z["path"]), int(z["samples"])
        out = keyed[q]
        check(all(out[k] == z[k] for k in ("parent", "bus", "slot", "pcm_sha256")) and
              out["file_sha256"] == z["sha256"] and
              all(int(out[k]) == start*edit.S+int(z[k]) for k in ("start", "end")) and
              0 <= int(z["start"]) < int(z["end"]) <= len(frames)*edit.S and
              int(z["end"])-int(z["start"]) == n, "retimed or truncated audio")
        pcm = fam.base.ogg.exact(path, z["sha256"], n)
        check(sha(pcm) == z["pcm_sha256"], "PCM drift")
        pins[str(path)] = z["sha256"]
        waves[q] = pcm
    check(all(z["audio"] == edit.audio_key(source, waves, i) for i, z in enumerate(frames)),
          "picture loop changed audio")


def check_plate(frames, clock, base, key, ids, effect):
    check(len(frames) == len(clock) and len(ids) == max(clock)+1-base, "plate length")
    repeats = []
    for i, (z, t) in enumerate(zip(frames, clock)):
        check(int(z["source_frame"]) == (i if effect else t), "wrong editorial frame")
        if effect:
            fx = effect[i]
            check(int(fx["frame"]) == i and z["picture"] == "rgb:"+fx["rgb_sha256"],
                  "composite drift")
            if i >= base:
                check(fx["body"] == key and int(fx["body_frame"]) == t-base, "effect reset with body")
        elif i >= base:
            check(z["picture"] == ids[t-base], "wrong body pair")
        if i > base and ids[t-base] == ids[clock[i-1]-base]:
            repeats.append((i, frames[i-1]["picture"] == z["picture"]))
    return repeats


def build(root):
    pins = {}
    layers, hosts = geo.readback(root, pins, parent.OUT, edit.picture.V466, ["LAYERS.csv", "HOSTS.csv"])
    sources, effect = geo.readback(root, pins, edit.picture.OUT, edit.V467, ["SOURCES.csv", "EFFECT.csv"])
    timeline, tracks, chapters = geo.readback(root, pins, edit.OUT, V468,
                                              ["TIMELINE.csv", "TRACKS.csv", "CHAPTERS.csv"])
    audio, = geo.readback(root, pins, fam.OUT, parent.prior.V464, ["AUDIO.csv"])
    db = geo.pinned(pins, root/"native416_source_bindings_v308_20261212"/"ALL_SOURCES.csv", parent.sc.BINDINGS)
    db = geo.keyed([z for z in db if z["owner"] == fam.F], "identity")
    sources = geo.keyed(sources, "identity")
    packs = geo.duo.overlay.containers(pins)
    loops, joins, same = [], [], []
    for event, (key, expected) in CASES.items():
        chapter, = [z for z in chapters if z["event"] == event]
        a, b = int(chapter["first"]), int(chapter["end"])
        frames = timeline[a:b]
        check(len(frames) == b-a and all(z["event"] == event and int(z["frame"]) == i+a
              for i, z in enumerate(frames)), "chapter mismatch")
        layer, = [z for z in layers if z["event"] == event and z["identity"] == key and z["role"] == "BODY"]
        host, = [z for z in hosts if z["event"] == event and z["host"] == layer["host"] and z["slot"] == "5"]
        clock, wraps = local_clock(host, layer, b-a)
        check(wraps == expected, "changed wrap schedule")
        base = int(layer["loop"])
        color, mask, ids, info = fam.base.decode_one(packs, db[key])
        ref = sources[key]
        check(ref["event"] == event and int(mask.min()) == 255 and len(ids) == int(ref["frames"]) and
              info["sha_pairs"] == ref["frame_pairs"], "body identity")
        is_fx = event == edit.picture.LAST
        repeats = check_plate(frames, clock, base, key, ids, effect if is_fx else [])
        src = [z for z in audio if z["event"] == event]
        verify_sound(a, frames, src, [z for z in tracks if z["event"] == event], pins)
        delta = distances(color, 416*232)
        loops.append(dict(event=event, identity=key, start=base, period=len(ids), duration=b-a,
                          added=int(chapter["editorial_hold"]), wraps=len(wraps), final_run=b-a-wraps[-1],
                          seam_luma_sum=delta[0], internal_max=max(delta[1:]),
                          seam_above_internal_max=delta[0] > max(delta[1:])))
        for i in wraps:
            sounding = [z for z in src if int(z["start"]) <= i*edit.S < int(z["end"])]
            joins.append(dict(event=event, local_frame=i, edit_frame=a+i, body_before=clock[i-1],
                              body_after=clock[i], active="|".join(z["request"] for z in sounding),
                              elapsed_samples="|".join(str(i*edit.S-int(z["start"])) for z in sounding)))
        for i, equal in repeats:
            same.append(dict(event=event, local_frame=i, edit_frame=a+i, plate_before=clock[i-1]-base,
                             plate_after=clock[i]-base, same_picture=equal))
    check(len(same) == 4 and all(z["event"] == edit.picture.LAST and not z["same_picture"] for z in same),
          "unexpected composite repetition")
    summary = dict(plates=len(loops), wraps=len(joins), same_body=len(same), different_composites=len(same),
                   linear_audio_frames=sum(z["duration"] for z in loops),
                   added_frames=sum(z["added"] for z in loops), render_allowed=False, human_approved=False,
                   upload=False, scope="v468 edit, not game exit timing. Luma measures are descriptive; "
                   "no inferred cut, listening verdict or mixed audio claim.")
    return fam.stages.policy.outputs(summary, pins, LOOPS=loops, WRAPS=joins, SAME_BODY=same)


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
