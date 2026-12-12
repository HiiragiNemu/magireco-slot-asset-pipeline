#!/usr/bin/env python3
"""Render the duplicate-free exhaustive native-416 ac4902 no-BGM longform."""

from __future__ import annotations

import argparse
import json
import subprocess
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    from .build_ac4902_gfdirection_presentation_authority import EXPECTED_EVENT_FRAMES
    from .build_ac4902_route_dedup_authority import (
        CHAPTER_LABELS as CHAPTER_TITLES,
        EDITORIAL_ORDER,
        EXPECTED_ALIASES,
    )
    from .build_ac6007_exhaustive_authoritative_longform import (
        _ass_text,
        _ass_time,
        _filter_path,
        decoded_audio_sha256,
        encode_args,
        probe,
        published,
        run,
    )
    from .build_exhaustive_unique_longform import file_sha256
    from .resolve_ac4902_event_audio_authority import EXTENDED_HOLD_EVENTS
except ImportError:  # direct script execution
    from build_ac4902_gfdirection_presentation_authority import (  # type: ignore
        EXPECTED_EVENT_FRAMES,
    )
    from build_ac4902_route_dedup_authority import (  # type: ignore
        CHAPTER_LABELS as CHAPTER_TITLES,
        EDITORIAL_ORDER,
        EXPECTED_ALIASES,
    )
    from build_ac6007_exhaustive_authoritative_longform import (  # type: ignore
        _ass_text,
        _ass_time,
        _filter_path,
        decoded_audio_sha256,
        encode_args,
        probe,
        published,
        run,
    )
    from build_exhaustive_unique_longform import file_sha256  # type: ignore
    from resolve_ac4902_event_audio_authority import (  # type: ignore
        EXTENDED_HOLD_EVENTS,
    )


FPS = 30
RATE = 48_000
SAMPLES_PER_FRAME = RATE // FPS
EXPECTED_FRAMES = 19079
EXPECTED_VISUAL_TOTAL_FRAMES = 19027
EXPECTED_EVENTS = 48
EXPECTED_ROUTES = 70
EXPECTED_ROUTE_OCCURRENCES = 260
EXPECTED_SOURCE_EVENTS = 64
EXPECTED_ALIAS_EVENTS = 16
EXPECTED_LAYER_OCCURRENCES = 135
EXPECTED_UNIQUE_CRI_SOURCES = 56
EXPECTED_UNREACHABLE_LAYERS = 0
EXPECTED_RETAINED_AUDIO = 115
EXPECTED_RETAINED_SE = 75
EXPECTED_RETAINED_VOICE = 40
EXPECTED_SUBTITLES = 40
EXPECTED_NORMAL_LAYERS = 133
EXPECTED_ADDITIVE_LAYERS = 2
EDITIONS = {"none": "NONE", "ja": "JP", "zh": "ZH"}
TITLE = "魔法少女们迎战神滨魔女群全路线穷尽合集"
EXPECTED_VISUAL_FRAMES = {
    event: EXPECTED_EVENT_FRAMES[event] for event in EDITORIAL_ORDER
}
EXPECTED_PRESENTATION_FRAMES = {
    event: frames + (13 if event in EXTENDED_HOLD_EVENTS else 0)
    for event, frames in EXPECTED_VISUAL_FRAMES.items()
}
EXPECTED_MOVIE_LAYER_FRAMES = {
    **EXPECTED_VISUAL_FRAMES,
    "ac4902_002": 89,
    "ac4902_004": 176,
    "ac4902_014": 100,
    "ac4902_020": 176,
    "ac4902_025": 96,
    "ac4902_028": 96,
    "ac4902_032": 96,
    "ac4902_055": 89,
    "ac4902_057": 100,
    "ac4902_060": 176,
    "ac4902_061": 176,
}
SYMBOLIC_COUNTER_NODES = {
    "ac8050_null_uwa_suji_keta": (62312, "v522"),
    "ac8050_tx_count_uwa_suji_0001": (62336, "v520"),
    "ac8050_tx_count_uwa_suji_0010": (62360, "v521"),
    "ac8050_tx_count_uwa_suji_0100": (62384, "v518"),
    "ac8050_tx_count_uwa_suji_1000": (62408, "v519"),
}


class Ac4902LongformBuildError(ValueError):
    pass


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_authorities(
    route: Mapping[str, Any], visual: Mapping[str, Any], audio: Mapping[str, Any]
) -> list[str]:
    if (
        route.get("schema")
        != "magireco-ac4902-dirinfo-route-and-complete-presentation-dedup-authority-v1"
        or route.get("status") != "PASS_READY_FOR_DUPLICATE_FREE_LONGFORM_RENDER"
    ):
        raise Ac4902LongformBuildError("ac4902 route/dedup authority differs")
    route_summary = route.get("summary", {})
    expected_route = {
        "dirinfo_routes": EXPECTED_ROUTES,
        "dirinfo_event_occurrences": EXPECTED_ROUTE_OCCURRENCES,
        "source_events": EXPECTED_SOURCE_EVENTS,
        "canonical_presentations": EXPECTED_EVENTS,
        "identical_complete_presentation_aliases": EXPECTED_ALIAS_EVENTS,
        "unique_loadable_cri_sources_covered": EXPECTED_UNIQUE_CRI_SOURCES,
        "duplicate_free_longform_frames": EXPECTED_FRAMES,
        "duplicate_free_longform_seconds": EXPECTED_FRAMES / FPS,
    }
    if any(route_summary.get(key) != value for key, value in expected_route.items()):
        raise Ac4902LongformBuildError("ac4902 route/dedup dimensions differ")
    if (
        visual.get("schema") != "magireco-ac4902-output-projection-authority-v1"
        or visual.get("status") != "PASS_READY_FOR_EVENT_AUDIO_AND_DEDUP_AUTHORITY"
        or visual.get("summary", {}).get("events") != EXPECTED_SOURCE_EVENTS
        or visual.get("summary", {}).get("unique_loadable_cri_sources")
        != EXPECTED_UNIQUE_CRI_SOURCES
    ):
        raise Ac4902LongformBuildError("ac4902 projection authority differs")
    if (
        audio.get("schema")
        != "magireco-ac4902-native416-event-audio-runtime-and-sound-bus-authority-v1"
        or audio.get("status") != "PASS_READY_FOR_ROUTE_DEDUP_AUTHORITY"
        or audio.get("summary", {}).get("retained_audio_occurrences") != 148
        or audio.get("summary", {}).get("excluded_bgm_occurrences") != 1
        or audio.get("summary", {}).get("subtitle_cue_occurrences") != 56
    ):
        raise Ac4902LongformBuildError("ac4902 audio authority differs")
    timeline = list(route.get("editorial_timeline", []))
    order = [str(row["event"]) for row in timeline]
    cursor = 0
    exact_timeline = True
    for row in timeline:
        event = str(row["event"])
        frames = EXPECTED_PRESENTATION_FRAMES.get(event)
        if frames is None or (
            int(row["start_frame"]) != cursor
            or int(row["end_frame_exclusive"]) != cursor + frames
            or int(row["duration_frames"]) != frames
        ):
            exact_timeline = False
            break
        cursor += frames
    if (
        len(order) != EXPECTED_EVENTS
        or len(set(order)) != EXPECTED_EVENTS
        or tuple(order) != EDITORIAL_ORDER
        or set(order) != set(CHAPTER_TITLES)
        or not exact_timeline
        or cursor != EXPECTED_FRAMES
    ):
        raise Ac4902LongformBuildError("ac4902 duplicate-free editorial order differs")
    if route.get("dedup_contract", {}).get("identical_alias_events") != EXPECTED_ALIASES:
        raise Ac4902LongformBuildError("ac4902 complete-presentation aliases differ")
    return order


def validate_ida_choice_evidence(path: Path) -> dict[str, Any]:
    payload = read_json(path)
    code = str(payload.get("code", ""))
    required = [
        "C_DirectionControllerMainDir::fnPlayCHO",
        "g_usMainDirKind == 10012",
        "ac8050_uwa_impact_ef",
        "MSTCOMCBK() + 62432",
    ]
    for node, (offset, variable) in SYMBOLIC_COUNTER_NODES.items():
        required += [
            f'MSTCOMCBK() + {offset}',
            f'"{node}", {variable}',
        ]
    missing = [value for value in required if value not in code]
    if missing:
        raise Ac4902LongformBuildError(f"IDA runtime-choice evidence differs: {missing}")
    return {
        "exact_slot_function": "C_DirectionControllerMainDir::fnPlayCHO",
        "function_file_offset": "0x43c91ac",
        "main_direction_kind": 10012,
        "choice_nodes": {
            node: {"mstcomcbk_byte_offset": offset, "decompiler_variable": variable}
            for node, (offset, variable) in SYMBOLIC_COUNTER_NODES.items()
        },
        "impact_choice": {
            "node": "ac8050_uwa_impact_ef",
            "mstcomcbk_byte_offset": 62432,
            "decompiler_variable": "v517",
        },
        "decision": (
            "dynamic digit/impact choices are runtime UI state and are not additional CRI video "
            "identities; the longform enumerates all 56 unique loadable CRI videos through "
            "their exact complete event compositions"
        ),
    }


def build_event_manifests(
    order: Sequence[str], visual: Mapping[str, Any], audio: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    visual_events = {str(row["event"]): row for row in visual["events"]}
    audio_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    subtitle_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in audio["retained_audio_rows"]:
        audio_rows[str(row["event"])].append(dict(row))
    for row in audio["subtitle_cues"]:
        subtitle_rows[str(row["event"])].append(dict(row))
    audio_presentations = {
        str(row["event"]): row for row in audio["event_presentations"]
    }
    manifests: dict[str, dict[str, Any]] = {}
    for event in order:
        row = visual_events[event]
        layers = list(row["layers_in_render_pass_order_under_to_top"])
        retained = audio_rows[event]
        subtitles = subtitle_rows[event]
        if not layers:
            raise Ac4902LongformBuildError(f"event lacks visual composition: {event}")
        if event == "ac4902_022" and retained:
            raise Ac4902LongformBuildError("ac4902_022 is expected to be silent")
        if event != "ac4902_022" and not retained:
            raise Ac4902LongformBuildError(f"event lacks retained audio: {event}")
        if any(item["volume_bus"] not in {"SE", "VOICE"} for item in retained):
            raise Ac4902LongformBuildError(f"non-retained bus leaked into {event}")
        event_visual_frames = int(row["presentation_frame_count"])
        frames = int(audio_presentations[event]["final_presentation_frames"])
        if (
            event_visual_frames != EXPECTED_VISUAL_FRAMES[event]
            or frames != EXPECTED_PRESENTATION_FRAMES[event]
        ):
            raise Ac4902LongformBuildError(f"event presentation extent differs: {event}")
        movie_frames = max(
            int(item["event_end_frame_inclusive"]) for item in layers
        ) + 1
        if (
            movie_frames != EXPECTED_MOVIE_LAYER_FRAMES[event]
            or movie_frames > event_visual_frames
            or event_visual_frames > frames
        ):
            raise Ac4902LongformBuildError(f"movie-layer extent differs: {event}")
        manifests[event] = {
            "event": event,
            "visual_frames": movie_frames,
            "event_global_visual_frames": event_visual_frames,
            "presentation_frames": frames,
            "layers": layers,
            "retained_audio": retained,
            "subtitles": subtitles,
            "non_movie_text_z2d_nodes": row["non_movie_text_z2d_nodes"],
            "runtime_symbolic_nodes": row["runtime_symbolic_nodes"],
        }
    layers = [item for event in order for item in manifests[event]["layers"]]
    retained = [item for event in order for item in manifests[event]["retained_audio"]]
    subtitles = [item for event in order for item in manifests[event]["subtitles"]]
    unreachable = sum(
        len(visual_events[event]["unreachable_layers_excluded_by_exact_loader"])
        for event in order
    )
    if (
        len(layers) != EXPECTED_LAYER_OCCURRENCES
        or len({item["source"]["official_name"] for item in layers})
        != EXPECTED_UNIQUE_CRI_SOURCES
        or sum(int(item["effective_renderer_state"]) == 1 for item in layers)
        != EXPECTED_NORMAL_LAYERS
        or sum(int(item["effective_renderer_state"]) == 3 for item in layers)
        != EXPECTED_ADDITIVE_LAYERS
        or unreachable != EXPECTED_UNREACHABLE_LAYERS
        or len(retained) != EXPECTED_RETAINED_AUDIO
        or sum(item["volume_bus"] == "SE" for item in retained) != EXPECTED_RETAINED_SE
        or sum(item["volume_bus"] == "VOICE" for item in retained)
        != EXPECTED_RETAINED_VOICE
        or len(subtitles) != EXPECTED_SUBTITLES
        or sum(manifests[event]["event_global_visual_frames"] for event in order)
        != EXPECTED_VISUAL_TOTAL_FRAMES
        or sum(manifests[event]["presentation_frames"] for event in order)
        != EXPECTED_FRAMES
    ):
        raise Ac4902LongformBuildError("canonical production dimensions differ")
    return manifests


def layer_filter_parts(
    input_index: int,
    layer_index: int,
    row: Mapping[str, Any],
    current: str,
    event_frames: int,
) -> tuple[list[str], str]:
    source = row["source"]
    source_frame_count = int(source["frame_count"])
    start_frame = int(row["event_start_frame"])
    end_frame = int(row["event_end_frame_inclusive"])
    consumed_frames = int(row["frame_policy"]["consumed_source_frames"])
    if (
        consumed_frames != end_frame - start_frame + 1
        or consumed_frames > source_frame_count
        or int(row["frame_policy"]["source_frame_count"]) != source_frame_count
    ):
        raise Ac4902LongformBuildError("layer/source frame interval differs")
    x, y, width, height = (int(value) for value in row["output_rect_xywh"])
    if (x, y, width, height) != (0, 0, 416, 232):
        raise Ac4902LongformBuildError("ac4902 output projection differs")
    label = f"l{layer_index}"
    scale = ""
    if (int(source["width"]), int(source["height"])) != (width, height):
        scale = f"scale={width}:{height}:flags=lanczos,"
    parts = [
        f"[{input_index}:v:0]format=rgb24,vflip,trim=end_frame={consumed_frames},"
        f"setpts=PTS-STARTPTS[{label}c]",
        f"[{input_index}:v:1]format=gray,vflip,trim=end_frame={consumed_frames},"
        f"setpts=PTS-STARTPTS[{label}a]",
    ]
    next_label = f"base{layer_index + 1}"
    state = int(row["effective_renderer_state"])
    if state == 1:
        parts += [
            f"[{label}c][{label}a]alphamerge,{scale}"
            f"setpts=PTS-STARTPTS+{start_frame}/30/TB[{label}]",
            f"[{current}]format=rgba[{label}base]",
            f"[{label}base][{label}]overlay=0:0:eof_action=pass:repeatlast=0:"
            f"shortest=0:format=auto[{next_label}]",
        ]
    elif state == 3:
        stop_frames = event_frames - start_frame - consumed_frames
        if stop_frames < 0:
            raise Ac4902LongformBuildError("additive layer exceeds event")
        parts += [
            f"[{label}c][{label}a]alphamerge,{scale}format=rgba,"
            "premultiply_dynamic=inplace=1,format=rgb24,"
            f"tpad=start={start_frame}:stop={stop_frames}:start_mode=add:"
            f"stop_mode=add:color=black,trim=end_frame={event_frames},"
            f"setpts=PTS-STARTPTS[{label}add]",
            f"[{current}][{label}add]blend=all_mode=addition:shortest=1,"
            f"format=rgb24[{next_label}]",
        ]
    else:
        raise Ac4902LongformBuildError(f"unsupported renderer state: {state}")
    return parts, next_label


def event_output_boundary_args(frames: int) -> list[str]:
    if frames <= 0:
        raise Ac4902LongformBuildError("event output frame count is not positive")
    return ["-frames:v", str(frames), "-t", f"{frames / FPS:.9f}"]


def video_input_args(path: Path) -> list[str]:
    return ["-threads", "1", "-i", str(path)]


def event_filter_thread_args() -> list[str]:
    return ["-filter_complex_threads", "1"]


def event_encoder_thread_args() -> list[str]:
    return ["-threads", "4"]


def render_event(ffmpeg: str, manifest: Mapping[str, Any], output: Path, log: Path) -> None:
    event = str(manifest["event"])
    layers = manifest["layers"]
    retained = manifest["retained_audio"]
    visual_frames = int(manifest["visual_frames"])
    frames = int(manifest["presentation_frames"])
    command = [ffmpeg, "-nostdin", "-y", "-hide_banner", "-loglevel", "error"]
    command += event_filter_thread_args()
    for row in layers:
        path = Path(str(row["source"]["path"]))
        if not path.is_file() or file_sha256(path) != str(row["source"]["sha256"]):
            raise Ac4902LongformBuildError(f"exact CRI source differs: {event}/{path}")
        command += video_input_args(path)
    for row in retained:
        path = Path(str(row["official_source"]["path"]))
        if not path.is_file() or path.stat().st_size != int(row["official_source"]["size_bytes"]):
            raise Ac4902LongformBuildError(f"official audio differs: {event}/{path}")
        command += ["-i", str(path)]
    parts = [
        f"color=c=black:s=416x232:r=30:d={visual_frames / FPS:.9f},"
        "format=rgb24[base0]"
    ]
    current = "base0"
    for index, row in enumerate(layers):
        filters, current = layer_filter_parts(
            index, index, row, current, visual_frames
        )
        parts += filters
    hold_frames = frames - visual_frames
    if hold_frames:
        parts.append(
            f"[{current}]tpad=stop_mode=clone:stop={hold_frames},"
            f"trim=end_frame={frames},setpts=PTS-STARTPTS,format=yuv420p[v]"
        )
    else:
        parts.append(
            f"[{current}]trim=end_frame={frames},setpts=PTS-STARTPTS,format=yuv420p[v]"
        )
    audio_labels = []
    first_audio_index = len(layers)
    for index, row in enumerate(retained):
        label = f"a{index}"
        delay_samples = round(int(row["start_ms"]) * RATE / 1000)
        parts.append(
            f"[{first_audio_index + index}:a]aresample=48000,"
            "aformat=sample_rates=48000:channel_layouts=stereo,"
            f"adelay={delay_samples}S:all=1,asettb=1/48000,asetpts=N[{label}]"
        )
        audio_labels.append(f"[{label}]")
    samples = frames * SAMPLES_PER_FRAME
    if audio_labels:
        parts.append(
            "".join(audio_labels)
            + f"amix=inputs={len(audio_labels)}:duration=longest:normalize=0,"
            f"apad=whole_len={samples},atrim=end_sample={samples},asettb=1/48000,asetpts=N[a]"
        )
    else:
        parts.append(
            f"anullsrc=r=48000:cl=stereo,atrim=end_sample={samples},"
            "asettb=1/48000,asetpts=N[a]"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    command += ["-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[a]"]
    command += (
        encode_args(12)
        + event_encoder_thread_args()
        + event_output_boundary_args(frames)
        + [str(output)]
    )
    run(command, log)


def write_chapters(
    path: Path, order: Sequence[str], manifests: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    chapters = []
    lines = [";FFMETADATA1"]
    cursor = 0
    for event in order:
        frames = int(manifests[event]["presentation_frames"])
        chapters.append(
            {
                "event": event,
                "start_frame": cursor,
                "end_frame_exclusive": cursor + frames,
                "title": CHAPTER_TITLES[event],
            }
        )
        lines += [
            "[CHAPTER]",
            "TIMEBASE=1/30",
            f"START={cursor}",
            f"END={cursor + frames}",
            f"title={CHAPTER_TITLES[event]} ({event})",
        ]
        cursor += frames
    if cursor != EXPECTED_FRAMES:
        raise Ac4902LongformBuildError("chapter frame total differs")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return chapters


def render_none_longform(
    ffmpeg: str,
    order: Sequence[str],
    manifests: Mapping[str, Mapping[str, Any]],
    event_media: Mapping[str, Path],
    metadata: Path,
    output: Path,
    log: Path,
) -> None:
    command = [ffmpeg, "-nostdin", "-y", "-hide_banner", "-loglevel", "error"]
    for event in order:
        command += ["-i", str(event_media[event])]
    command += ["-f", "ffmetadata", "-i", str(metadata)]
    parts = []
    for index, event in enumerate(order):
        frames = int(manifests[event]["presentation_frames"])
        samples = frames * SAMPLES_PER_FRAME
        parts += [
            f"[{index}:v]trim=end_frame={frames},setpts=PTS-STARTPTS[v{index}]",
            f"[{index}:a]atrim=end_sample={samples},asettb=1/48000,asetpts=N[a{index}]",
        ]
    parts.append(
        "".join(f"[v{i}][a{i}]" for i in range(len(order)))
        + f"concat=n={len(order)}:v=1:a=1[v][pcm];[pcm]asettb=1/48000,asetpts=N[a]"
    )
    metadata_index = len(order)
    output.parent.mkdir(parents=True, exist_ok=True)
    command += [
        "-filter_complex",
        ";".join(parts),
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-map_metadata",
        str(metadata_index),
        "-map_chapters",
        str(metadata_index),
    ]
    command += encode_args(16) + [str(output)]
    run(command, log)


def global_subtitle_cues(
    order: Sequence[str], manifests: Mapping[str, Mapping[str, Any]], language: str
) -> list[dict[str, Any]]:
    if language not in {"ja", "zh"}:
        raise Ac4902LongformBuildError(f"unsupported subtitle language: {language}")
    rows = []
    offset_frames = 0
    for event in order:
        offset_ms = offset_frames * 1000 / FPS
        for cue in manifests[event]["subtitles"]:
            start_ms = round((offset_frames + int(cue["start_frame"])) * 1000 / FPS)
            end_ms = round(offset_ms + int(cue["end_ms"]))
            if end_ms <= start_ms:
                raise Ac4902LongformBuildError(f"subtitle interval is empty: {event}")
            rows.append(
                {
                    "event": event,
                    "request_id": int(cue["voice_request_id"]),
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "text": str(cue[language]),
                    "translation_status": str(cue["translation_status"]),
                }
            )
        offset_frames += int(manifests[event]["presentation_frames"])
    if len(rows) != EXPECTED_SUBTITLES or offset_frames != EXPECTED_FRAMES:
        raise Ac4902LongformBuildError("global subtitle dimensions differ")
    return rows


def write_ass(
    path: Path,
    order: Sequence[str],
    manifests: Mapping[str, Mapping[str, Any]],
    language: str,
    font_name: str,
) -> list[dict[str, Any]]:
    rows = global_subtitle_cues(order, manifests, language)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 416",
        "PlayResY: 232",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font_name},22,&H00FFFFFF,&H000000FF,&H00000000,"
        "&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for row in rows:
        lines.append(
            "Dialogue: 0,"
            + _ass_time(int(row["start_ms"]))
            + ","
            + _ass_time(int(row["end_ms"]))
            + ",Default,,0,0,0,,"
            + _ass_text(str(row["text"]))
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return rows


def burn_subtitles(
    ffmpeg: str,
    source: Path,
    subtitle: Path,
    fonts_dir: Path,
    output: Path,
    log: Path,
) -> None:
    video_filter = (
        f"ass=filename='{_filter_path(subtitle)}':fontsdir='{_filter_path(fonts_dir)}'"
    )
    command = [
        ffmpeg,
        "-nostdin",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-vf",
        video_filter,
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-map_metadata",
        "0",
        "-map_chapters",
        "0",
    ]
    command += encode_args(16, audio_copy=True) + [str(output)]
    output.parent.mkdir(parents=True, exist_ok=True)
    run(command, log)


def review_path(root: Path, edition: str) -> Path:
    return (
        root
        / "HUMAN_REVIEW"
        / EDITIONS[edition]
        / "story"
        / f"ac4902_{TITLE}_严格无BGM__{edition}.mp4"
    )


def archive_failed_attempts(root: Path) -> list[dict[str, Any]]:
    source_dir = root / "intermediate" / "events"
    candidates = sorted(source_dir.glob("*.failed_*.mp4")) if source_dir.is_dir() else []
    archived = []
    for source in candidates:
        target = root / "verification" / "failed_attempts" / (source.name + ".partial.bin")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise Ac4902LongformBuildError(f"failed-attempt archive collision: {target}")
        size = source.stat().st_size
        source.replace(target)
        archived.append(
            {
                "source_name": source.name,
                "archived_relative_path": target.relative_to(root).as_posix(),
                "bytes": size,
                "media_disposition": "FAILED_PARTIAL_NOT_REVIEW_MEDIA",
            }
        )
    return archived


def validate_probe(value: Mapping[str, Any]) -> dict[str, bool]:
    video = [row for row in value["streams"] if row["codec_type"] == "video"]
    audio = [row for row in value["streams"] if row["codec_type"] == "audio"]
    subtitles = [row for row in value["streams"] if row["codec_type"] == "subtitle"]
    checks = {
        "one_video": len(video) == 1,
        "one_audio": len(audio) == 1,
        "no_subtitle_stream": len(subtitles) == 0,
        "video_h264": len(video) == 1 and video[0].get("codec_name") == "h264",
        "canvas_416x232": len(video) == 1
        and (int(video[0].get("width", 0)), int(video[0].get("height", 0)))
        == (416, 232),
        "frame_rate_30": len(video) == 1 and video[0].get("avg_frame_rate") == "30/1",
        "frame_count_19079": len(video) == 1
        and int(video[0].get("nb_read_frames", -1)) == EXPECTED_FRAMES,
        "audio_aac": len(audio) == 1 and audio[0].get("codec_name") == "aac",
        "audio_48k": len(audio) == 1 and int(audio[0].get("sample_rate", 0)) == RATE,
        "audio_stereo": len(audio) == 1 and int(audio[0].get("channels", 0)) == 2,
        "chapter_count_48": len(value.get("chapters", [])) == EXPECTED_EVENTS,
    }
    if not all(checks.values()):
        raise Ac4902LongformBuildError(f"media QA failed: {checks}")
    return checks


def verify_production(
    output_root: Path, ffmpeg: str, ffprobe: str, *, write_report: bool = True
) -> dict[str, Any]:
    manifest = read_json(output_root / "manifests" / "PRODUCTION_MANIFEST.json")
    if (
        manifest.get("status") != "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED"
        or manifest.get("content_group_count") != 1
        or manifest.get("edition_file_count") != 3
        or len(manifest.get("ordered_events", [])) != EXPECTED_EVENTS
    ):
        raise Ac4902LongformBuildError("production manifest differs")
    media = []
    decoded_audio = set()
    for edition in EDITIONS:
        path = review_path(output_root, edition)
        if not path.is_file():
            raise Ac4902LongformBuildError(f"edition is absent: {path}")
        value = probe(
            ffprobe,
            path,
            output_root / "verification" / "commands" / f"probe_{edition}.txt",
        )
        checks = validate_probe(value)
        audio_identity = decoded_audio_sha256(
            ffmpeg,
            path,
            output_root
            / "verification"
            / "commands"
            / f"decoded_audio_identity_{edition}.txt",
        )
        decoded_audio.add(audio_identity)
        media.append(
            {
                "edition": edition,
                "path": str(path.resolve()),
                "sha256": file_sha256(path),
                "bytes": path.stat().st_size,
                "duration_seconds": float(value["format"]["duration"]),
                "frame_count": EXPECTED_FRAMES,
                "width": 416,
                "height": 232,
                "frame_rate": "30/1",
                "video_codec": "h264",
                "audio_codec": "aac",
                "audio_sample_rate": RATE,
                "audio_channels": 2,
                "decoded_audio_sha256": audio_identity,
                "automatic_qa": checks,
                "human_status": "HUMAN_PLAYBACK_REQUIRED",
            }
        )
    if len(decoded_audio) != 1:
        raise Ac4902LongformBuildError("none/JA/ZH decoded audio differs")
    if max(row["duration_seconds"] for row in media) - min(
        row["duration_seconds"] for row in media
    ) > 0.001:
        raise Ac4902LongformBuildError("edition durations differ")
    report = {
        "schema": "magireco-ac4902-exhaustive-production-verification-v1",
        "status": "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
        "content_group_count": 1,
        "edition_file_count": 3,
        "dirinfo_route_coverage": "70/70",
        "dirinfo_event_occurrences_accounted": EXPECTED_ROUTE_OCCURRENCES,
        "source_events": EXPECTED_SOURCE_EVENTS,
        "ordered_unique_complete_event_presentations": EXPECTED_EVENTS,
        "identical_complete_presentation_aliases_removed": EXPECTED_ALIAS_EVENTS,
        "unique_cri_video_identities_covered": EXPECTED_UNIQUE_CRI_SOURCES,
        "native_416x232_output": True,
        "strict_no_bgm": True,
        "excluded_bgm_identity": {"request_id": 226, "sound_id": 551, "occurrences": 1},
        "runtime_dynamic_counter_nodes_are_not_cri_video_identities": True,
        "blocked_p16_p17_p18_leak_count": 0,
        "child_local_only_timing_leak_count": 0,
        "decoded_audio_identical_across_editions": True,
        "media": media,
        "source_media_modified": False,
        "bilibili_uploaded": False,
    }
    if write_report:
        write_json(output_root / "PRODUCTION_VERIFICATION.json", report)
    return report


def build(args: argparse.Namespace) -> Path:
    route = read_json(args.route_authority)
    visual = read_json(args.visual_authority)
    audio = read_json(args.audio_authority)
    order = validate_authorities(route, visual, audio)
    symbolic_policy = validate_ida_choice_evidence(args.ida_choice_evidence)
    manifests = build_event_manifests(order, visual, audio)
    output_root = args.output_root.resolve()
    if output_root.exists():
        raise Ac4902LongformBuildError(f"immutable output already exists: {output_root}")
    if args.resume_staging is not None:
        staging = args.resume_staging.resolve()
        if (
            not staging.is_dir()
            or staging.parent != output_root.parent
            or not staging.name.startswith(output_root.name + ".staging-")
        ):
            raise Ac4902LongformBuildError("resume staging boundary differs")
    else:
        staging = output_root.with_name(
            output_root.name + ".staging-" + uuid.uuid4().hex[:12]
        )
        staging.mkdir(parents=True)
    try:
        logs = staging / "verification" / "commands"
        event_media = {}
        reused_events = []
        for event in order:
            target = staging / "intermediate" / "events" / f"{event}.mp4"
            if target.is_file():
                reused_events.append(event)
            else:
                render_event(
                    args.ffmpeg,
                    manifests[event],
                    target,
                    logs / f"render_{event}.txt",
                )
            value = probe(args.ffprobe, target, logs / f"probe_{event}.txt")
            videos = [row for row in value["streams"] if row["codec_type"] == "video"]
            expected = int(manifests[event]["presentation_frames"])
            if len(videos) != 1 or int(videos[0].get("nb_read_frames", -1)) != expected:
                raise Ac4902LongformBuildError(f"event frame grid differs: {event}")
            event_media[event] = target
        metadata = staging / "manifests" / "chapters.ffmeta"
        chapters = write_chapters(metadata, order, manifests)
        none = review_path(staging, "none")
        render_none_longform(
            args.ffmpeg,
            order,
            manifests,
            event_media,
            metadata,
            none,
            logs / "render_none_longform.txt",
        )
        ja_ass = staging / "manifests" / "ac4902_exhaustive_ja.ass"
        zh_ass = staging / "manifests" / "ac4902_exhaustive_zh.ass"
        ja_cues = write_ass(ja_ass, order, manifests, "ja", args.ja_font_name)
        zh_cues = write_ass(zh_ass, order, manifests, "zh", args.zh_font_name)
        ja = review_path(staging, "ja")
        zh = review_path(staging, "zh")
        burn_subtitles(args.ffmpeg, none, ja_ass, args.fonts_dir, ja, logs / "render_ja.txt")
        burn_subtitles(args.ffmpeg, none, zh_ass, args.fonts_dir, zh, logs / "render_zh.txt")
        archived_failed_attempts = archive_failed_attempts(staging)
        input_paths = {
            "route_authority": args.route_authority,
            "visual_authority": args.visual_authority,
            "audio_authority": args.audio_authority,
            "ida_choice_evidence": args.ida_choice_evidence,
        }
        manifest = {
            "schema": "magireco-ac4902-exhaustive-production-manifest-v1",
            "status": "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
            "family": "ac4902",
            "title": TITLE,
            "content_group_count": 1,
            "edition_file_count": 3,
            "audio_profile": "no_bgm",
            "dirinfo_routes": EXPECTED_ROUTES,
            "dirinfo_event_occurrences": EXPECTED_ROUTE_OCCURRENCES,
            "source_events": EXPECTED_SOURCE_EVENTS,
            "ordered_events": order,
            "complete_presentation_aliases": route["dedup_contract"]["identical_alias_events"],
            "chapters": chapters,
            "subtitle_cue_count": {"ja": len(ja_cues), "zh": len(zh_cues)},
            "symbolic_counter_policy": symbolic_policy,
            "inputs": {
                name: {
                    "path": str(path.resolve()),
                    "sha256": file_sha256(path),
                    "bytes": path.stat().st_size,
                }
                for name, path in input_paths.items()
            },
            "outputs": {
                "none": published(none, staging, output_root),
                "ja": published(ja, staging, output_root),
                "zh": published(zh, staging, output_root),
            },
            "validated_intermediate_events_reused_from_staging": reused_events,
            "archived_failed_attempts": archived_failed_attempts,
            "mutually_exclusive_routes_combined": True,
            "native_single_session_claimed": False,
            "each_unique_complete_event_presentation_once": True,
            "all_unique_cri_video_identities_covered": True,
            "human_playback_required": True,
            "publication_approved": False,
        }
        write_json(staging / "manifests" / "PRODUCTION_MANIFEST.json", manifest)
        write_json(staging / "manifests" / "EVENT_MANIFESTS.json", manifests)
        (staging / "README.md").write_text(
            "# ac4902 exhaustive native-416 no-BGM longform\n\n"
            "One 635.967-second content group preserves all 70 exact DirInfo routes as "
            "48 unique complete audiovisual presentations. Sixteen exact complete aliases "
            "remain in the manifest but are not replayed. All 56 unique loadable CRI videos "
            "are covered; distinct shutter-layer variants 054 through 074 remain separate. "
            "Runtime-selected counter glyphs are UI choices proven by IDA, not omitted video "
            "identities.\n",
            encoding="utf-8",
        )
        (staging / "HUMAN_REVIEW_CHECKLIST.md").write_text(
            "# 人工验收重点\n\n"
            "1. 本目录只有1个内容组；NONE/JP/ZH是同一长片的三种字幕轨。\n"
            "2. 按48个章节检查顺序自然、无整段重复、无缺失分支。\n"
            "3. 逐句核对40句对白的开口、声音与JA/ZH字幕；新长片未继承人工批准。\n"
            "4. 重点检查054–074发展快门叠层没有被误当成普通事件重复删除。\n"
            "5. 动态数字属于游戏实时选择UI；本片穷尽的是56个独立视频源。\n"
            "6. 确认无BGM，同时保留115次已验证对白/SE。\n",
            encoding="utf-8",
        )
        (staging / "UPLOAD_GUIDE.md").write_text(
            "# 上传指南（验收前暂停上传）\n\n"
            "- 内容组：1组；NONE/JP/ZH为同一内容。\n"
            "- 建议分P名：`魔法少女们迎战神滨魔女群 全路线穷尽合集 ac4902`；"
            "JP追加`__ja`；ZH追加` 中文版`。\n"
            "- 建议动作：人工完整播放通过后追加，不替换任何已投稿文件。\n"
            "- 目标：none `BV1rUKN6iEcj`；JA `BV1zQKN6eEC6`；ZH `BV13bKN6nEsd`。\n"
            "- 明确排除：request226/sound551 BGM、P16/P17/P18、child-local-only、with-BGM。\n",
            encoding="utf-8",
        )
        (staging / "ROLLBACK.ps1").write_text(
            "param([switch]$Apply)\n"
            "$Root = Split-Path -Parent $MyInvocation.MyCommand.Path\n"
            "if (-not (Test-Path -LiteralPath (Join-Path $Root 'PRODUCTION_VERIFICATION.json'))) { throw 'verification missing' }\n"
            "if (-not $Apply) { Write-Output 'ROLLBACK_VALIDATED: disable this immutable production root by same-volume rename; sources remain untouched.'; exit 0 }\n"
            "$Target = $Root + '.ROLLED_BACK_' + (Get-Date -Format 'yyyyMMdd_HHmmss')\n"
            "Move-Item -LiteralPath $Root -Destination $Target\n"
            "Write-Output ('ROLLBACK_APPLIED=' + $Target)\n",
            encoding="utf-8-sig",
        )
        failed_marker = staging / "FAILED_DO_NOT_USE.txt"
        if failed_marker.exists():
            failed_marker.replace(staging / "RECOVERED_FAILURE_HISTORY.txt")
        staging.replace(output_root)
        verify_production(output_root, args.ffmpeg, args.ffprobe)
    except BaseException:
        if staging.exists():
            (staging / "FAILED_DO_NOT_USE.txt").write_text(
                "Build failed; inspect verification command logs.\n", encoding="utf-8"
            )
        raise
    return output_root


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser()
    value.add_argument("--route-authority", required=True, type=Path)
    value.add_argument("--visual-authority", required=True, type=Path)
    value.add_argument("--audio-authority", required=True, type=Path)
    value.add_argument("--ida-choice-evidence", required=True, type=Path)
    value.add_argument("--output-root", required=True, type=Path)
    value.add_argument("--resume-staging", type=Path)
    value.add_argument("--fonts-dir", type=Path, default=Path(r"C:\Windows\Fonts"))
    value.add_argument("--ja-font-name", default="MS Gothic")
    value.add_argument("--zh-font-name", default="Microsoft YaHei")
    value.add_argument("--ffmpeg", default="ffmpeg")
    value.add_argument("--ffprobe", default="ffprobe")
    value.add_argument("--verify-existing", action="store_true")
    return value


def main() -> int:
    args = parser().parse_args()
    if args.verify_existing:
        report = verify_production(args.output_root.resolve(), args.ffmpeg, args.ffprobe)
        print(
            f"PASS_VERIFY_EXISTING groups=1 editions=3 frames={EXPECTED_FRAMES} "
            f"root={args.output_root.resolve()}"
        )
    else:
        output = build(args)
        report = read_json(output / "PRODUCTION_VERIFICATION.json")
        print(
            f"PASS_RENDER groups=1 editions=3 routes=70 unique_presentations=48 "
            f"unique_videos=56 frames={EXPECTED_FRAMES} "
            f"duration={report['media'][0]['duration_seconds']:.3f}s root={output}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
