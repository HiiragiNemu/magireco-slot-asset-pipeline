"""Rebuild six existing longform audio tracks on a 1600-sample picture grid.

This is an editorial repair, not permission to promote source events or to
infer missing parent timings. Never take audio from the damaged longforms.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from .audit_ac0101_native416_evidence import ogg_samples
from .build_ac0005_title_audio_revision import audio, chapters, ff, load, require, verified
from .build_native416_authoritative_longform_review_hub import (
    file_sha256, probe_media, validate_media_contract, write_json,
)
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

SPF = 1600
EDITS = {"ac0908": 14, "ac0911": 17, "ac4903": 16, "ac0915": 18, "ac4902": 48, "ac0917": 12}
OUTCOMES = {"hatten": (6974, 1005), "cz": (6975, 1008), "zenchou": (6972, 1004), "win": (6970, 1010)}
DISHES = [(0, 0), (1, 0), *((n, 139) for n in range(1, 7)),
          (1, 409), (7, 0), (8, 0), (9, 0), (10, 0), (11, 0)]
EXACT_TIMING = {
    "official_event_audio_component_event_global_start",
    "official_event_audio_component_event_global_start_ms",
    "same_run_parent_DGM_event_global_Z2D_key_plus_exact_child_callback_frame_0",
    *(v + "_exact_event_global_parent_host_start_plus_exact_child_callback_frame_0"
      for v in ("v178_v179", "v187_v188", "v208_v209")),
}


def grid(chapter_rows, frames):
    cursor = 0
    for row in chapter_rows:
        start, end = row["start_frame"], row["end_frame_exclusive"]
        require(start == cursor and start < end <= frames, "non-contiguous chapter grid")
        cursor = end
    require(cursor == frames, "missing final chapter")


def start_sample(cue):
    require(cue["timing_evidence"] in EXACT_TIMING, "no event-global clock")
    require((cue["volume_kind_value"], cue["volume_bus"]) in {(1, "SE"), (2, "VOICE")},
            "non-voice/SE request")
    pos = cue["start_ms"] * 48
    frame = cue.get("start_frame")
    require(isinstance(pos, int) and pos >= 0, "invalid audio offset")
    if frame not in (None, ""):
        require(abs(frame * SPF - pos) <= 16, "contradictory timing")
        return frame * SPF
    return pos


def packet_metrics(packets, frames):
    require(len(packets) >= 2, "missing AAC packets")
    last = packets[-1]
    end = int(last["pts"]) + int(last["duration"])
    return {
        "packets": len(packets), "end_error_samples": end - frames * SPF,
        "max_pts_error_samples": max(abs(int(p["pts"]) - (i-1)*1024) for i, p in enumerate(packets)),
        "internal_duration_errors": sum(int(p["duration"]) != 1024 for p in packets[:-1]),
        "single_tick_packets": sum(int(p["duration"]) == 1 for p in packets),
    }


def packets(path, frames):
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=time_base:packet=pts,duration", "-of", "json", str(path)])
    p = json.loads(raw)
    require(p["streams"][0]["time_base"] == "1/48000", "unexpected time base")
    return packet_metrics(p["packets"], frames)


def clean(clock):
    return (clock["max_pts_error_samples"] == clock["internal_duration_errors"]
            == clock["single_tick_packets"] == 0 and abs(clock["end_error_samples"]) <= 48)


def stream_sha(path, stream):
    return ff("-i", path, "-map", stream, "-c", "copy", "-f", "hash", "-").decode().strip().split("=")[1].upper()


def binding(path):
    return {"path": str(path), "sha256": file_sha256(path)}


def prior_inputs(plan_path):
    plan = load(plan_path)
    base = plan["base_plan"]
    base_path = plan_path.parent / base["filename"]
    require(file_sha256(base_path) == base["sha256"], "base plan changed")
    groups = {g["family"]: g for g in load(base_path)["groups"] if g["family"] in EDITS}
    require(set(groups) == set(EDITS) == set(plan["families"]), "wrong replacement set")
    return plan, groups


def shutter_sources(plan, visual):
    # These four aliases have matching request components in BOTH scene manifests.
    scene = {x["event"]: x["components"] for x in load(verified(plan["scene"]))["event_audio"]}
    shared = load(verified(plan["families"]["ac0911"]["authority"]))["shared_exact_outcomes"]
    result = {}
    for i, event in enumerate(("ac0911_013", "ac0911_014", "ac0911_015", "ac0911_016")):
        row = shared[event]
        name = Path(row["path"]).stem
        chapter = visual["chapters"][(9, 10, 11, 13)[i]]
        info = visual["outcome_bindings"][name.upper()]
        require((info["cri_index"], info["effect"]) == OUTCOMES[name]
                and info["result_start"] == 18 and info["shutter_end_exclusive"] == 30
                and chapter["cut"] == info["cut"]
                and chapter["frames"] == row["presentation_frames"], "shutter map drift")
        cues = [c for c in scene[chapter["source_events"][0]] if c["volume_kind_value"] == 1]
        left = [(c["leaf_sound_code"], c["start_ms"], c["duration_ms"]) for c in cues]
        right = [(q["sound_id"], q["start_ms"], q["duration_ms"]) for q in row["audio"]]
        require(left == right and [s for s, _, _ in left] == [1035, 1036, info["effect"]]
                and all(q["kind"] == "SE" for q in row["audio"]), "shutter sound divergence")
        result[name] = (event, row["audio"])
    require(result.keys() == OUTCOMES.keys(), "missing shutter")
    return result


def chapter_inputs(family, m, visual, edition):
    if family == "ac0908":
        return [(Path(visual["edition_source_inputs"][edition][n]), start) for n, start in DISHES]
    items = m["edition_source_inputs"][edition]
    require(len(items) == len(m["chapters"]), "missing source cuts")
    paths = {Path(p).stem: Path(p) for p in visual["edition_source_inputs"]["none"][-5:]}
    sources = []
    for c, part in zip(m["chapters"], items):
        require(c["event"] == part["event"] and c["frames"] == part["frames"]
                == part["end_frame_exclusive"] - part["start_frame"], "edit drift")
        path = Path(part["path"])
        sources.append((paths[path.stem] if path.stem in OUTCOMES else path, part["start_frame"]))
    return sources


def duration_matches(ogg, decoded, duration_ms):
    expected = duration_ms * 48
    if abs(decoded - expected) <= 48:
        return True
    # Short 48k Vorbis files can drop the 128-sample priming block. Confirm
    # against the actual EOS granule, not a broader tolerance on the cue.
    granule = ogg_samples(ogg.read_bytes())
    return granule - decoded == 128 and abs(granule - expected) <= 48


def mix(plan, family, m, visual, frames):
    rows = m["chapters"]
    require(len(rows) == EDITS[family], "chapter count changed")
    grid(rows, frames)
    pcm = np.zeros((frames * SPF, 2), dtype="<f4")
    log, kinds = [], {}
    if family in ("ac0908", "ac0911"):
        cuts = chapter_inputs(family, m, visual, "none")
        shutters = shutter_sources(plan, visual)
        if family == "ac0908":
            require(visual["chapters"] == rows, "revised cut order differs")
    else:
        ev = load(verified(plan["families"][family]["events"]))
        if family == "ac4903":
            ev = ev["event_manifests"]

    @lru_cache(maxsize=3)
    def decode(path):
        return audio(path), binding(path)

    for i, row in enumerate(rows):
        start, end = row["start_frame"] * SPF, row["end_frame_exclusive"] * SPF
        target = pcm[start:end]
        if family in ("ac0908", "ac0911"):
            path, offset = cuts[i]
            if path.stem not in shutters:
                src, bound = decode(path)
                a, b = offset * SPF, offset * SPF + len(target)
                require(len(src) >= b, f"source underflow: {path} {len(src)}/{b}")
                target[:] = src[a:b]
                log.append(dict(chapter=i+1, source=bound, source_sample=a, samples=len(target),
                                destination_sample=start, basis="verified_no_bgm_route_pcm"))
                continue
            event, cues = shutters[path.stem]
            require(not offset and (family == "ac0908" or event == row["event"]), "shutter mismatch")
        else:
            cues = ev[row["event"]]["retained_audio"]
        for q in cues:
            if "timing_evidence" in q:
                require(q["event"] == row["event"], "cue belongs to another event")
                pos = start_sample(q)
                source = q.get("official_source") or {"path": q["ogg_path"], "size_bytes": q["ogg_bytes"]}
                bus = q["volume_bus"]
            else:
                require(family in ("ac0908", "ac0911") and q["kind"] == "SE", "unknown cue")
                source, pos, bus = q["source"], q["start_ms"] * 48, "SE"
            ogg = Path(source["path"])
            require(ogg.stat().st_size == source["size_bytes"] and
                    ogg.name.startswith(f"snd_{q['sound_id']:05d}_"), "wrong OGG identity")
            samples, bound = decode(ogg)
            require(source.get("sha256", bound["sha256"]) == bound["sha256"], "OGG digest mismatch")
            require(0 <= pos < len(target) and len(target) - pos >= len(samples) - 48,
                    f"unresolved sound tail {ogg.name} {pos+len(samples)-len(target)}")
            require(duration_matches(ogg, len(samples), q["duration_ms"]),
                    f"duration mismatch {ogg.name} {len(samples)} vs {q['duration_ms']*48}")
            count = min(len(samples), len(target)-pos)
            target[pos:pos+count] += samples[:count]
            kinds[q["sound_id"]] = bus
            log.append(dict(chapter=i+1, source=bound, samples=count, destination_sample=start+pos,
                            sound_id=q["sound_id"], bus=bus, request_id=q["request_id"],
                            basis=q.get("timing_evidence", "matched_shutter_event_components")))
    decode.cache_clear()
    _, buses = read_sound_divide_values(verified(plan["binary"]), set(kinds))
    require(all(VOLUME_BUS[buses[k]] == v for k, v in kinds.items()), "sound table mismatch")
    peak = float(max(pcm.max(), -pcm.min()))
    require(np.isfinite(peak) and peak > 0, "empty or invalid mix")
    gain = min(1.0, .97/peak)
    pcm *= gain
    return pcm, {"cues": log, "peak_before_gain": peak, "gain": gain,
                 "pcm_sha256": hashlib.sha256(pcm).hexdigest().upper()}


def similarity(pcm, decoded, rows):
    require(len(pcm)-48 <= len(decoded) <= len(pcm)+1024, "decoded length mismatch")
    scores = []
    for c in rows:
        a, b = c["start_frame"]*SPF, min(len(decoded), c["end_frame_exclusive"]*SPF)
        x, y = pcm[a:b], decoded[a:b]
        energy = float(np.sum(x*x, dtype=np.float64))
        if energy <= 1e-8:
            require(float(np.max(np.abs(y[1024:-1024]), initial=0)) < .002, "silent chapter leak")
            continue
        denom = np.sqrt(energy * np.sum(y*y, dtype=np.float64))
        score = float(np.sum(x*y, dtype=np.float64) / denom) if denom else 0.0
        require(score >= .96, f"audio does not match chapter at frame {a//SPF}: {score}")
        scores.append(score)
    require(scores, "no audible chapter")
    return min(scores)


def render(out, old, aac, family, m, visual, edition):
    opts = ["-n", "-i", old, "-i", aac]
    sources = []
    if family == "ac0911":
        filters = []
        for i, (c, (path, start)) in enumerate(zip(m["chapters"], chapter_inputs(family, m, visual, edition))):
            opts.extend(["-i", path])
            sources.append(binding(path))
            filters.append(f"[{2+i}:v]trim=start_frame={start}:end_frame={start+c['frames']},"
                           f"settb=1/30,setpts=N,format=yuv420p[v{i}]")
        labels = "".join(f"[v{i}]" for i in range(len(filters)))
        filters.append(f"{labels}concat=n={len(filters)}:v=1:a=0,settb=1/30,setpts=N[v]")
        opts += ["-filter_complex", ";".join(filters), "-map", "[v]", "-c:v", "libx264",
                 "-crf", "18", "-preset", "medium", "-r", "30", "-fps_mode", "cfr"]
    else:
        opts += ["-map", "0:v:0", "-c:v", "copy"]
    ff(*opts, "-map", "1:a:0", "-map_metadata", 0, "-map_chapters", 0, "-c:a", "copy",
       "-movflags", "+faststart", out)
    return sources


def build_family(plan_path, plan, family, group, mode, *, revision=None):
    final = Path(plan["output"]) / family
    m = load(verified(plan["families"][family]["production"]))
    visual = load(verified(plan["visual_revision"])) if family in ("ac0908", "ac0911") else {}
    frames = group["media"][0]["frame_count"]
    require({x["edition"] for x in group["media"]} == {"none", "ja", "zh"}, "edition set drift")
    pcm, trace = mix(plan, family, m, visual, frames)
    if revision:
        trace = revision.apply(pcm, trace, m["chapters"], group)
    print(f"MIX {family} frames={frames} inputs={len(trace['cues'])} gain={trace['gain']:.5f}", flush=True)
    if mode == "preflight":
        return
    writing = mode == "build"
    require(not writing or not final.exists(), f"immutable output exists: {final}")
    manifest = final / "PRODUCTION_VERIFICATION.json"
    previous = {} if writing else load(manifest)
    if writing:
        final.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=final.parent, prefix=f".{family}-") as tmp:
        stage = Path(tmp)/"candidate" if writing else final
        aac = Path(tmp)/"mix.m4a"
        if writing:
            (stage/"video").mkdir(parents=True)
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-n", "-f", "f32le",
                            "-ar", "48000", "-ac", "2", "-i", "pipe:0", "-af", "asettb=1/48000,asetpts=N",
                            "-c:a", "aac", "-b:a", "192k", str(aac)], input=memoryview(pcm).cast("B"), check=True)
        media, tracks, checks = [], set(), {}
        for original in group["media"]:
            edition = original["edition"]
            old = verified(original)
            picture = old
            if family == "ac0908":
                picture = verified(next(q for q in visual["outputs"] if q["edition"] == edition))
            relative = Path("video") / old.name
            out = stage / relative
            if revision:
                # Audio-only replacement: even a family previously assembled
                # from separate cuts must reuse the final approved picture grid.
                cuts = []
                if writing:
                    ff("-n", "-i", old, "-i", aac, "-map", "0:v:0", "-map", "1:a:0",
                       "-map_metadata", 0, "-map_chapters", 0, "-c", "copy", "-movflags", "+faststart", out)
            elif writing:
                cuts = render(out, picture, aac, family, m, visual, edition)
            else:
                cuts = [binding(p) for p, _ in chapter_inputs(family, m, visual, edition)] if family == "ac0911" else []
            measured = probe_media(out)
            validate_media_contract(original, measured, family)
            clock = packets(out, frames)
            require(clean(clock), f"non-grid AAC {clock}")
            track = stream_sha(out, "a:0")
            if not tracks:
                decoded = audio(out)
                minimum = similarity(pcm, decoded, m["chapters"])
                if revision:
                    trace["window_qa"] = revision.compare(pcm, decoded, audio(old))
                del decoded
            tracks.add(track)
            require(len(tracks) == 1, "editions have different audio")
            ch = chapters(out)
            require(ch == chapters(old) and len(ch) == EDITS[family], "chapter metadata changed")
            require(all(abs(float(item["start_time"])*30 - c["start_frame"]) < .04
                        for item, c in zip(ch, m["chapters"])), "chapter offset drift")
            vsha = stream_sha(out, "v:0")
            require(cuts or vsha == stream_sha(picture, "v:0"), "H.264 changed during remux")
            checks[edition] = dict(before=packets(old, frames), after=clock, aac_sha256=track,
                                   h264_sha256=vsha, picture_inputs=cuts or [binding(picture)],
                                   chapter_count=len(ch))
            media.append(dict(edition=edition, path=str(final/relative), sha256=file_sha256(out), **measured))
        report = dict(schema="native416_sample_clock_v1", family=family,
            status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", strict_no_bgm=True,
            publication_approved=False, source_media_modified=False, bilibili_uploaded=False,
            blocked_p16_p17_p18_leak_count=0, child_local_only_timing_leak_count=0,
            plan_sha256=file_sha256(plan_path), supersedes=group["review_group_id"],
            source_evidence=group["evidence"], event_container_count=group["event_container_count"],
            unique_complete_presentation_count=group["unique_complete_presentation_count"],
            minimum_audible_chapter_cosine=minimum, samples_per_frame=SPF, mix=trace, checks=checks,
            chapters=m["chapters"], media=media, shutter_order_basis=visual.get("layer_order_basis"))
        if revision:
            report["schema"] = revision.SCHEMA
            revision.validate(report)
        if writing:
            write_json(stage/manifest.name, report)
            stage.rename(final)
        else:
            require(report == previous, f"verification no longer matches {family}")
    print(f"PASS_{mode.upper()} {family} min_correlation={minimum:.6f} sha256={file_sha256(manifest)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--family", choices=EDITS, action="append")
    parser.add_argument("--mode", choices=["preflight", "build", "verify"], default="preflight")
    args = parser.parse_args()
    plan, groups = prior_inputs(args.plan)
    for k in args.family or EDITS:
        build_family(args.plan, plan, k, groups[k], args.mode)


if __name__ == "__main__":
    main()
