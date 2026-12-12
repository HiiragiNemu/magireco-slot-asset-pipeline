"""Remove proven AAC decoder padding at the v98 chapter boundaries, retaining H.264."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from .build_exhaustive_unique_longform import chapter_audio_command, validate_plan_structure
from .build_native416_authoritative_longform_review_hub import read_plan, write_json
from .rebuild_native416_sample_clock import (
    audio, binding, chapters, clean, ff, file_sha256, load, packets, probe_media, require,
    similarity, stream_sha, validate_media_contract, verified,
)


FAMILIES = {f"ac710{i}" for i in range(1, 8)}
ENDPOINTS = [0, 4080000, 8160000, 8208000]


def chapter_cosine(a, b):
    require(len(a) == len(b), "chapter size drift")
    norm = np.sqrt(np.sum(a*a, dtype=np.float64) * np.sum(b*b, dtype=np.float64))
    require(norm > 0, "missing chapter sound")
    return float(np.sum(a*b, dtype=np.float64)/norm)


def run(group, root, verify):
    k = group["family"]
    evidence = load(verified(group["evidence"]))
    plan_path = Path(evidence["plan_path"])
    require(file_sha256(plan_path) == evidence["plan_file_sha256"] and
            evidence["result"] == "PASS_HUMAN_PLAYBACK_REQUIRED", "unbound prior plan")
    plan = validate_plan_structure(load(plan_path))
    require(plan["family"] == k and plan["audio_profile"] == "no_bgm" and k in FAMILIES
            and group["review_group_id"] == k + "_exhaustive_native416_v98", "unexpected prior edition")
    for item in plan["authority"]:
        verified(item)
    inputs = {e["edition"]: e["sources"] for e in plan["editions"]}
    require(set(inputs) == {"none", "ja", "zh"} and
            [s["video_frames"] for s in inputs["none"]] == [2550, 2550, 30], "unexpected cuts")
    for sources in zip(*inputs.values(), strict=True):
        require(len({stream_sha(verified(s), "a:0") for s in sources}) == 1, "edition source audio drift")
    clips = [audio(Path(s["path"])) for s in inputs["none"]]
    require([len(x) for x in clips] == [4080640, 4080640, 48128] and not clips[2].any(),
            "old padding signature changed")
    target = np.concatenate([x[:b-a] for x, a, b in zip(clips, ENDPOINTS, ENDPOINTS[1:])])
    cuts = [dict(start_frame=a//1600, end_frame_exclusive=b//1600)
            for a, b in zip(ENDPOINTS, ENDPOINTS[1:])]
    dest = root/k
    manifest = dest/"PRODUCTION_VERIFICATION.json"
    require(verify or not dest.exists(), "immutable output already exists")
    media, checks, tracks, old_tracks = [], {}, set(), set()
    with tempfile.TemporaryDirectory(dir=root, prefix="."+k+"-") as tmp:
        stage = dest if verify else Path(tmp)/"candidate"
        aac = Path(tmp)/"sample.m4a"
        if not verify:
            (stage/"video").mkdir(parents=True)
            subprocess.run(chapter_audio_command("ffmpeg", inputs["none"], aac), check=True)
        for previous in group["media"]:
            path = verified(previous)
            ed = previous["edition"]
            old_tracks.add(stream_sha(path, "a:0"))
            if not media:
                old = audio(path)
                offset = chapter_cosine(target[4080000:8160000], old[4080640:8160640])
                zero = chapter_cosine(target[4080000:8160000], old[4080000:8160000])
                require(offset > .98 and zero < .1, "unconfirmed decoder padding")
            output = stage/"video"/path.name
            if not verify:
                ff("-n", "-i", path, "-i", aac, "-map", "0:v:0", "-map", "1:a:0",
                   "-c", "copy", "-movflags", "+faststart", output)
            probe = probe_media(output)
            validate_media_contract(previous, probe, k)
            video = stream_sha(output, "v:0")
            require(video == stream_sha(path, "v:0") and chapters(output) == chapters(path),
                    "picture or metadata drift")
            clock = packets(output, 5130)
            require(clean(clock), "non-uniform replacement clock")
            track = stream_sha(output, "a:0")
            tracks.add(track)
            if not media:
                decoded = audio(output)
                match = similarity(target, decoded, cuts)
                zero_after = chapter_cosine(target[4080000:8160000], decoded[4080000:8160000])
                require(zero_after > .98, "repaired chapter alignment failed")
            checks[ed] = dict(before=packets(path, 5130), after=clock, aac_sha256=track, h264_sha256=video)
            media.append(dict(edition=ed, path=str(dest/"video"/output.name), sha256=file_sha256(output), **probe))
        require(len(tracks) == len(old_tracks) == 1 and len(media) == 3, "AAC edition mismatch")
        record = dict(schema="native416_priming_v1", family=k, source_evidence=group["evidence"],
                      status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", plan=binding(plan_path),
                      supersedes=group["review_group_id"], strict_no_bgm=True, source_media_modified=False,
                      blocked_p16_p17_p18_leak_count=0, child_local_only_timing_leak_count=0,
                      publication_approved=False, bilibili_uploaded=False, media=media, checks=checks,
                      chapter_two_before_zero=zero, chapter_two_before_plus640=offset,
                      chapter_two_after_zero=zero_after, minimum_audible_chapter_cosine=match,
                      sample_boundaries=ENDPOINTS, trimmed_decoder_padding=[640, 640, 128])
        if verify:
            require(load(manifest) == record, "verification differs")
        else:
            write_json(stage/manifest.name, record)
            stage.rename(dest)
        print(f"PASS {'VERIFY' if verify else 'BUILD'} {k} chapter2={zero_after:.6f} "
              f"sha256={file_sha256(manifest)}", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--family", choices=sorted(FAMILIES), action="append")
    args = cli.parse_args()
    base = read_plan(args.base)
    groups = {g["family"]: g for g in base["groups"]}
    require(FAMILIES <= groups.keys() and base["release_id"] == "authority_v11_33families_20261212",
            "expected the v11 checkpoint")
    if not args.verify:
        args.out.mkdir(exist_ok=True)
    for name in args.family or sorted(FAMILIES):
        run(groups[name], args.out, args.verify)
