"""Fresh all-file packet audit and focused shutter regression of an editorial release."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from .build_ac0005_title_audio_revision import ff, load, require, verified
from .build_ac0908_exhaustive_authoritative_longform import _outcome_bindings
from .build_native416_authoritative_longform_review_hub import PRIMING_FAMILIES, read_plan, write_json
from .rebuild_native416_sample_clock import EDITS, binding, clean, packets, stream_sha


def frames(path, first):
    # Compare only the fully uncovered part. This is not a draw order proof.
    buf = ff("-i", path, "-map", "0:v:0", "-vf",
             f"trim=start_frame={first}:end_frame={first+4},vflip,extractplanes=y",
             "-frames:v", "4", "-fps_mode", "passthrough", "-f", "rawvideo", "-")
    return np.frombuffer(buf, np.uint8).reshape(4, 232, 416).astype(np.int16)


def shutter_refs(plan):
    visual = load(verified(plan["visual_revision"]))
    scene = load(verified(plan["scene"]))
    paths = visual["authority_inputs"]
    docs = load(Path(paths["cri_argb"]))
    bindings = _outcome_bindings(scene, load(Path(paths["movie_geometry"])), docs)
    require(bindings == visual["outcome_bindings"], "origin proof differs")
    sources = {i["global_index"]: Path(i["path"]) for i in docs["artifacts"]}
    return {name: (z, frames(sources[z["cri_index"]], 8)) for name, z in bindings.items()}


def clock_status(clock, revised):
    if clean(clock):
        return "EXACT"
    require(not revised and abs(clock["end_error_samples"]) <= 48
            and clock["single_tick_packets"] == 0 and clock["max_pts_error_samples"] <= 2048,
            f"audio clock defect: {clock}")
    return "LEGACY_NONUNIFORM_REVIEW_REQUIRED"


def check_segments(group, path, evidence):
    """Resolve the three legacy nonuniform packet layouts against their own units."""
    family = group["family"]
    if family == "ac7002":
        from .build_ac0005_title_audio_revision import audio
        require(not audio(path).any(), "non-silent ac7002")
        return dict(silent=True)
    if family not in ("ac4901", "ac6007"):
        raise ValueError(f"unexplained nonuniform packets: {family}")
    from .build_ac0005_title_audio_revision import audio
    pcm = audio(path)
    root = Path(group["evidence"]["path"]).parent
    manifest = root/"manifests"/"PRODUCTION_MANIFEST.json"
    parts = load(manifest)["chapters"]
    scores = []
    for row in parts:
        if family == "ac4901":
            name = row["unit_id"].replace("@", "__on__") + ".nut"
            source = root/"intermediate"/"units"/name
        else:
            source = root/"intermediate"/"events"/(row["event"] + ".mp4")
        a = row["start_frame"] * 1600
        b = row["end_frame_exclusive"] * 1600
        x, y = audio(source)[:b-a], pcm[a:b]
        require(len(x) == len(y) == b-a, "chapter length mismatch")
        energy = np.sum(x*x, dtype=np.float64)
        if energy <= 1e-8:
            require(np.max(np.abs(y[1024:-1024]), initial=0) < .002, "silent unit leak")
            score = None
        else:
            norm = np.sqrt(energy * np.sum(y*y, dtype=np.float64))
            score = float(np.sum(x*y, dtype=np.float64) / norm) if norm else 0
            require(score > .98, f"misaligned chapter {source}: {score}")
        scores.append(dict(source=binding(source), start_sample=a, end_sample=b, cosine=score))
    require(len(scores) == {"ac4901": 220, "ac6007": 10}[family]
            and evidence["decoded_audio_identical_across_editions"] is True, "missing chapter checks")
    return dict(manifest=binding(manifest), units=scores)


def inspect(plan_path):
    plan = read_plan(plan_path)
    checked, transitions = [], []
    refs, legacy = None, {}
    for g in plan["groups"]:
        k = g["family"]
        m = load(verified(g["evidence"]))
        points = []
        if k in ("ac0908", "ac0911"):
            if not refs:
                refs = shutter_refs(load(verified(g["clock_plan"])))
            for c in m["chapters"]:
                name = (next((n for n, (z, _) in refs.items() if z["cut"] == c["cut"]), None)
                        if k == "ac0908" else {"ac0911_013": "HATTEN", "ac0911_014": "CZ",
                        "ac0911_015": "WIN", "ac0911_016": "ZENCHOU"}.get(c["event"]))
                if name:
                    points.append((name, c["start_frame"] + 26))
            require({n for n, _ in points} == set(refs) and len(points) == 4, "incomplete shutters")
        for media in g["media"]:
            path = verified(media)
            edition = media["edition"]
            clock = packets(path, media["frame_count"])
            revised = k in EDITS or k in PRIMING_FAMILIES
            state = clock_status(clock, revised)
            checked.append(dict(family=k, edition=edition, sha256=media["sha256"],
                                status=state, **clock))
            if not revised and state != "EXACT":
                track = stream_sha(path, "a:0")
                if k not in legacy:
                    legacy[k] = dict(aac_sha256=track, **check_segments(g, path, m))
                require(track == legacy[k]["aac_sha256"], "legacy AAC differs across editions")
            if revised:
                require(m["checks"][edition]["after"] == clock and
                        m["checks"][edition]["aac_sha256"] == stream_sha(path, "a:0"), "AAC drift")
            for name, first in points:
                ref = refs[name][1]
                # ffmpeg vertically flips the decoded USM reference; undo the
                # helper's flip for already-oriented output pictures.
                observed = frames(path, first)[:, ::-1, :]
                errors = abs(observed - ref).mean(axis=(1, 2)).tolist()
                require(max(errors) < 6, f"shutter mismatch: {path.name} {name} {errors}")
                transitions.append(dict(family=k, edition=edition, outcome=name, first=first,
                                        index=refs[name][0]["cri_index"], luma_mae=errors))
    require(len(checked) == plan["expected_edition_file_count"], "file count drift")
    return dict(plan=binding(plan_path), tracks=checked, shutters=transitions, legacy=legacy)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plan", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    report = inspect(args.plan)
    if args.out:
        require(not args.out.exists(), "immutable report already exists")
        write_json(args.out, report)
        require(load(args.out) == report, "report reopen failure")
    print(f"PASS files={len(report['tracks'])} exact={sum(t['status']=='EXACT' for t in report['tracks'])} "
          f"transitions={len(report['shutters'])} max_luma_mae={max(max(t['luma_mae']) for t in report['shutters']):.4f}")
