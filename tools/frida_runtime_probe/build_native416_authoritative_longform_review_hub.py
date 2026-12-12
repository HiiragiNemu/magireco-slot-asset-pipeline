#!/usr/bin/env python3
"""Publish an immutable flat review hub for authoritative native-416 longforms."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Mapping, Sequence

try:
    from .final_media_reuse_gate import reason as history_hold
    from .build_manual_review_hub import (
        file_sha256,
        probe_media as probe_base_media,
        read_edges,
    )
except ImportError:  # pragma: no cover - direct script execution
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tools.frida_runtime_probe.final_media_reuse_gate import reason as history_hold
    from tools.frida_runtime_probe.build_manual_review_hub import (
        file_sha256,
        probe_media as probe_base_media,
        read_edges,
    )


SCHEMA = "magireco-native416-authoritative-longform-review-hub-plan-v1"
EDITIONS = ("none", "ja", "zh")
ALLOWED_EDITION_SETS = {
    frozenset(EDITIONS),
    frozenset({"none"}),
    frozenset({"material"}),
}
LANES = {"none": "NONE", "ja": "JP", "zh": "ZH", "material": "MATERIAL"}
CONTENT_TYPES = {"story", "routes", "gameplay_effect", "material"}
FORBIDDEN_TOKENS = {
    "ac6003", "ac6004", "ac6005", "ac0921", "ac7204",
    "superseded", "withdrawn", "quarantine", ".staging-", "with_bgm",
    "child_local_only", "v216_ac0917", "v252_ac0005",
}
WINDOWS_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ReviewHubError(ValueError):
    """Fail-closed plan, media, or publication error."""


def excluded(value: str) -> bool:
    value = value.casefold()
    return bool(re.search(r"(?<![a-z0-9])p1[678](?![0-9])", value)) or any(
        token in value for token in FORBIDDEN_TOKENS
    )


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def safe_filename(title: str, edition: str) -> str:
    if edition not in LANES:
        raise ReviewHubError(f"unsupported edition: {edition}")
    if not title or title in {".", ".."} or WINDOWS_FORBIDDEN.search(title):
        raise ReviewHubError(f"unsafe review title: {title!r}")
    if title[-1] in {" ", "."}:
        raise ReviewHubError(f"unsafe trailing review title character: {title!r}")
    filename = f"{title}.mp4" if edition == "material" else f"{title}__{edition}.mp4"
    if len(filename) > 180:
        raise ReviewHubError(f"review filename is too long: {filename}")
    return filename


def probe_media(path: Path, ffprobe: str = "ffprobe", *, prior=None) -> dict[str, Any]:
    base = probe_base_media(path, ffprobe)
    if prior and base["probe_sha256"] == prior.get("probe_sha256"):
        # Caller has checked samefile and a fresh SHA against a pinned count.
        return {**base, "duration_seconds": base["duration_sec"], "frame_count": prior["frame_count"]}
    command = [
        ffprobe,
        "-v",
        "error",
        "-count_frames",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=nb_read_frames,nb_frames",
        "-of",
        "json",
        str(path),
    ]
    completed = subprocess.run(command, capture_output=True, check=False)
    if completed.returncode != 0:
        error = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ReviewHubError(f"frame probe failed for {path}: {error}")
    payload = json.loads(completed.stdout.decode("utf-8"))
    stream = next(iter(payload.get("streams", [])), None)
    if stream is None:
        raise ReviewHubError(f"frame probe has no video stream: {path}")
    frame_count = stream.get("nb_read_frames") or stream.get("nb_frames")
    if frame_count in (None, "N/A"):
        raise ReviewHubError(f"frame probe did not expose frame count: {path}")
    return {
        "duration_seconds": float(base["duration_sec"]),
        "frame_count": int(frame_count),
        "width": int(base["width"]),
        "height": int(base["height"]),
        "frame_rate": str(base["frame_rate"]),
        "video_codec": str(base["video_codec"]),
        "audio_codec": str(base["audio_codec"]),
        "audio_sample_rate": int(base["audio_sample_rate"]),
        "audio_channels": int(base["audio_channels"]),
        "probe_sha256": str(base["probe_sha256"]),
    }


def validate_media_contract(
    expected: Mapping[str, Any], actual: Mapping[str, Any], label: str
) -> None:
    for field in (
        "frame_count",
        "width",
        "height",
        "frame_rate",
        "video_codec",
        "audio_codec",
        "audio_sample_rate",
        "audio_channels",
    ):
        if actual.get(field) != expected.get(field):
            raise ReviewHubError(
                f"{label} media mismatch for {field}: "
                f"{actual.get(field)!r} != {expected.get(field)!r}"
            )
    seconds = float(actual["duration_seconds"])
    if (not math.isfinite(seconds) or not math.isfinite(float(expected["duration_seconds"]))
            or seconds <= 0 or abs(seconds - float(expected["duration_seconds"])) > 0.06
            or abs(seconds - int(actual["frame_count"]) / 30) > 0.06):
        raise ReviewHubError(f"{label} media mismatch for duration_seconds")
    native_contract = (
        int(actual["width"]),
        int(actual["height"]),
        actual["frame_rate"],
        actual["video_codec"],
        actual["audio_codec"],
        int(actual["audio_sample_rate"]),
        int(actual["audio_channels"]),
    )
    if native_contract != (416, 232, "30/1", "h264", "aac", 48000, 2):
        raise ReviewHubError(f"{label} is outside the native-416 no-BGM media contract")


def _resolved_norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path.resolve())))


def _bound_path(binding: Mapping[str, Any]) -> Path:
    path = Path(str(binding.get("path", "")))
    if not path.is_file() or file_sha256(path) != str(binding.get("sha256", "")).upper():
        raise ReviewHubError(f"supplemental evidence digest mismatch: {path}")
    return path


def _check_singletons(plan: Mapping[str, Any], groups: list) -> None:
    """A silent scene snapshot does not exclude event-level sounds."""
    audit = plan.get("singleton_component_audit")
    if not audit:
        if any(isinstance(g, Mapping) and (g.get("supplemental_evidence") or g.get("family") == "ac4913")
               for g in groups):
            raise ReviewHubError("missing singleton component audit")
        return  # historical plans
    with _bound_path(audit).open(encoding="utf-8-sig", newline="") as stream:
        components = list(csv.DictReader(stream))
    if not components or "root" not in components[0]:
        raise ReviewHubError("empty or malformed component table")
    for group in groups:
        if not isinstance(group, Mapping) or len(group.get("media", [])) != 1:
            continue
        rows = [r for r in components if r["root"] == group["family"]]
        if group["family"] == "ac0005":
            if (group["evidence"]["kind"] != "title_se_revision" or len(rows) != 1
                    or rows[0]["leaf_request_id"] != "679" or rows[0]["start_ms"] != "0"
                    or rows[0]["leaf_sound_code"] != "2300" or rows[0]["event_key"] != "*LcFELU7"):
                raise ReviewHubError("missing or incorrect ac0005 title SE")
        elif group["family"] == "ac4913":
            from tools.frida_runtime_probe.build_ac4913_countdown import check_components
            try:
                check_components(rows)
            except (ValueError, KeyError, TypeError) as exc:
                raise ReviewHubError("missing or incorrect countdown audio") from exc
        elif rows:
            raise ReviewHubError(f"unaccounted singleton event audio: {group['family']}")


REPAIRED_CHAPTERS = {"ac0908": 14, "ac0911": 17, "ac4903": 16,
                     "ac0915": 18, "ac4902": 48, "ac0917": 12}
PRIMING_FAMILIES = {f"ac710{i}" for i in range(1, 8)}


def _check_padding_revision(group, payload, media):
    family = group["family"]
    checks = payload.get("checks", {})
    if not (family in PRIMING_FAMILIES and payload.get("family") == family
            and payload.get("schema") == "native416_priming_v1"
            and payload.get("sample_boundaries") == [0, 4080000, 8160000, 8208000]
            and payload.get("trimmed_decoder_padding") == [640, 640, 128]
            and payload.get("strict_no_bgm") is True
            and payload.get("bilibili_uploaded") is payload.get("publication_approved") is False
            and payload.get("source_media_modified") is False
            and payload.get("blocked_p16_p17_p18_leak_count") == 0
            and payload.get("child_local_only_timing_leak_count") == 0
            and payload.get("chapter_two_after_zero", 0) > .98
            and payload.get("chapter_two_before_plus640", 0) > .98
            and payload.get("minimum_audible_chapter_cosine", 0) >= .96
            and group["unique_complete_presentation_count"] == group["event_container_count"] == 3
            and set(checks) == {m["edition"] for m in media} == set(EDITIONS)
            and len({row.get("aac_sha256") for row in checks.values()}) == 1
            and all(len(row.get("aac_sha256", "")) == 64 and len(row.get("h264_sha256", "")) == 64
                    and row["after"]["max_pts_error_samples"] == row["after"]["internal_duration_errors"]
                    == row["after"]["single_tick_packets"] == 0
                    and abs(row["after"]["end_error_samples"]) <= 48 for row in checks.values())):
        raise ReviewHubError(f"incomplete priming repair: {family}")
    prior = json.loads(_bound_path(payload["source_evidence"]).read_text(encoding="utf-8-sig"))
    plan = _bound_path(payload["plan"])
    if (prior["plan_file_sha256"] != payload["plan"]["sha256"]
            or json.loads(plan.read_text(encoding="utf-8-sig"))["family"] != family):
        raise ReviewHubError("priming repair plan mismatch")


def _check_clock_revision(group, payload, media):
    family = group["family"]
    n = REPAIRED_CHAPTERS.get(family)
    checks = payload.get("checks", {})
    schema = "native416_sample_clock_v1"
    if group.get("evidence", {}).get("kind") == "premia_voice_revision":
        from tools.frida_runtime_probe import repair_ac0908_premia_voice as premia
        schema = premia.SCHEMA
        if family != "ac0908" or group["review_group_id"] != "ac0908_exhaustive_native416_v291":
            raise ReviewHubError("wrong PREMIA replacement")
        try:
            prior = json.loads(_bound_path(payload["source_evidence"]).read_text(encoding="utf-8-sig"))
            premia.contract(prior, payload)
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
            raise ReviewHubError("PREMIA voice validation failed") from exc
    if group.get("evidence", {}).get("kind") == "bus_leak_revision":
        from tools.frida_runtime_probe import ac0911_bus_contract
        grid = group["review_group_id"] == "ac0911_exhaustive_native416_v280"
        schema = ac0911_bus_contract.GRID_SCHEMA if grid else ac0911_bus_contract.SCHEMA
        if family != "ac0911" or not (grid or group["review_group_id"] == "ac0911_exhaustive_native416_v276"):
            raise ReviewHubError("wrong ac0911 bus replacement")
        try:
            prior = json.loads(_bound_path(payload["source_evidence"]).read_text(encoding="utf-8-sig"))
            _bound_path(payload["mix"]["route_screen"])
            if grid:
                clocks = json.loads(_bound_path(payload["mix"]["clock_report"]).read_text(encoding="utf-8-sig"))
                ac0911_bus_contract.validate_grid(prior, payload, clocks)
            else:
                ac0911_bus_contract.validate(prior, payload)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ReviewHubError("ac0911 bus exclusion failed") from exc
    elif group.get("evidence", {}).get("kind") == "exact_slot_alias_revision":
        from tools.frida_runtime_probe import ac4902_slot_contract
        schema = ac4902_slot_contract.SCHEMA
        if family != "ac4902" or group["review_group_id"] != "ac4902_exhaustive_native416_v272":
            raise ReviewHubError("wrong P12 replacement group")
        try:
            prior = json.loads(_bound_path(payload["source_evidence"]).read_text(encoding="utf-8-sig"))
            ac4902_slot_contract.check_revision(prior, payload)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ReviewHubError("P12 slot evidence mismatch") from exc
    if not (n and payload.get("schema") == schema
            and payload.get("family") == family and payload.get("samples_per_frame") == 1600
            and payload.get("strict_no_bgm") is True and payload.get("source_media_modified") is False
            and payload.get("publication_approved") is False and payload.get("bilibili_uploaded") is False
            and payload.get("blocked_p16_p17_p18_leak_count") == 0
            and payload.get("child_local_only_timing_leak_count") == 0
            and payload.get("minimum_audible_chapter_cosine", 0) >= .96
            and payload.get("event_container_count") == group["event_container_count"]
            and payload.get("unique_complete_presentation_count") == group["unique_complete_presentation_count"]
            and n == len(payload.get("chapters", [])) and payload.get("mix", {}).get("cues")
            and set(checks) == {m["edition"] for m in media} == set(EDITIONS)
            and len({row.get("aac_sha256") for row in checks.values()}) == 1
            and all(len(row.get("aac_sha256", "")) == 64 and row.get("chapter_count") == n
                    and row["after"]["max_pts_error_samples"] == row["after"]["internal_duration_errors"]
                    == row["after"]["single_tick_packets"] == 0
                    and abs(row["after"]["end_error_samples"]) <= 48 for row in checks.values())):
        raise ReviewHubError(f"incomplete clock repair: {family}")
    _bound_path(payload["source_evidence"])
    if payload["plan_sha256"] != file_sha256(_bound_path(group["clock_plan"])):
        raise ReviewHubError("clock repair plan digest mismatch")


def _check_supplements(group, payload, media):
    family = group["family"]
    bindings = group.get("supplemental_evidence", [])
    supplements = {item["kind"]: json.loads(_bound_path(item).read_text(encoding="utf-8-sig"))
                   for item in bindings}
    if len(supplements) != len(bindings):
        raise ReviewHubError("duplicate supplemental evidence")
    if family in {"ac0915", "ac4901", "ac4902", "ac0917"}:
        manifest = supplements.get("route_manifest", {})
        routes = manifest.get("dirinfo_routes")
        count = payload.get("ordered_unique_complete_event_presentations",
                            payload.get("canonical_complete_event_presentations"))
        if not (
            manifest.get("family") == family and manifest.get("audio_profile") == "no_bgm"
            and manifest.get("publication_approved") is False
            and manifest.get("human_playback_required") is True
            and manifest.get("native_single_session_claimed") is False
            and manifest.get("outputs") == {row["edition"]: row["path"] for row in media}
            and routes and payload.get("dirinfo_route_coverage") == f"{routes}/{routes}"
            and manifest.get("source_events") == group["event_container_count"] == payload.get("source_events")
            and count == group["unique_complete_presentation_count"]
            and payload.get("child_local_only_timing_leak_count") == 0
            and payload.get("decoded_audio_identical_across_editions") is True
            and payload.get("strict_no_bgm") is True and payload.get("source_media_modified") is False
            and payload.get("blocked_p16_p17_p18_leak_count") == 0
            and payload.get("bilibili_uploaded") is False
        ):
            raise ReviewHubError(f"route manifest or audio contract differs: {family}")
        _bound_path(manifest["inputs"]["route_authority"])
        end = 0
        for chapter in manifest["chapters"]:
            if chapter["start_frame"] != end or chapter["end_frame_exclusive"] <= end:
                raise ReviewHubError("non-contiguous chapter sequence")
            end = chapter["end_frame_exclusive"]
        rows = payload["media"]
        if (len(manifest["chapters"]) != group["editorial_unit_count"]
                or len(rows) != 3 or len({r["decoded_audio_sha256"] for r in rows}) != 1
                or not all(r["frame_count"] == end and r.get("automatic_qa")
                           and all(v is True for v in r["automatic_qa"].values())
                           and r["human_status"] == "HUMAN_PLAYBACK_REQUIRED" for r in rows)):
            raise ReviewHubError(f"chapter or edition verification differs: {family}")
    elif family in {"ac0001", "ac0002", "ac0003", "ac0004"}:
        manifest, qa = supplements.get("single_release", {}), supplements.get("single_qa", {})
        checks = qa.get("checks", {})
        crc = [v for k, v in checks.items() if k.startswith("decoded_frame_crc")]
        if not (
            manifest.get("family") == family and manifest.get("audio_profile") == "no_bgm"
            and manifest.get("source_media_modified") is False and manifest.get("authority")
            and manifest.get("expected_chapter_count") == group["editorial_unit_count"]
            and qa.get("status") == "PASS_HUMAN_PLAYBACK_REQUIRED" and crc == [True]
            and len(media) == 1 and media[0]["edition"] == "none"
            and Path(qa["output"]).samefile(media[0]["path"])
            and checks.get("decoded_audio_nonzero_bytes") == 0
            and checks.get("decoded_video_frames") == media[0]["frame_count"]
            and manifest["outputs"][0]["sha256"].upper() == media[0]["sha256"]
        ):
            raise ReviewHubError(f"single-edition release or independent QA differs: {family}")
        for binding in manifest["authority"]:
            _bound_path(binding)
    elif family == "ac0005":
        checks = payload.get("checks", {})
        cue = payload.get("event_audio", {})
        if not (
            group["evidence"]["kind"] == "title_se_revision" and payload.get("family") == family
            and payload.get("plan") == {k: bindings[0][k] for k in ("path", "sha256")}
            and supplements["title_se_plan"]["inputs"]["video"]["sha256"] == payload["source_video_sha256"]
            and cue.get("request_id") == 679 and cue.get("sound_id") == 2300
            and cue.get("bus") == "SE" and cue.get("start_ms") == 0
            and cue.get("event_key") == "*LcFELU7" and cue.get("source_samples") == 236471
            and checks.get("unchanged_frames") == 1300 and checks.get("unchanged_chapters") == 2
            and checks.get("zero_delay_similarity", 0) > 0.98 and checks.get("decay_similarity", 0) > 0.90
            and checks.get("trailing_peak", 1) < 0.0001 and payload.get("strict_no_bgm") is True
            and len(media) == 1 and media[0]["edition"] == "none" and media[0]["frame_count"] == 1300
        ):
            raise ReviewHubError("ac0005 title SE evidence differs")
    elif supplements:
        raise ReviewHubError(f"unsupported supplemental evidence: {family}")


def _check_standby(group, payload, media):
    evidence = payload.get("evidence", {})
    cuts = evidence.get("half_open_intervals", [])
    if not (group.get("family") == payload.get("family") == "ac4001"
            and group.get("content_type") == "material"
            and group.get("audio_profile") == payload.get("audio_profile") == "silent"
            and group.get("event_container_count") == 1
            and group.get("unique_complete_presentation_count") == 5
            and payload.get("schema") == "ac4001_material_v1"
            and payload.get("native_presentation_approved") is False
            and payload.get("publication_approved") is False
            and payload.get("human_playback_required") is True
            and payload.get("strict_no_bgm") is True
            and payload.get("silent_samples") == 1950400
            and len(media) == 1 and media[0]["edition"] == "material"
            and media[0]["frame_count"] == payload.get("unique_frames") == 1219
            and evidence.get("parent_default_frames") == 100
            and evidence.get("child_first_pass_frames") == 1199
            and [c["source_only_tail_frames"] for c in cuts] == [0, 10, 0, 0, 10]
            and [c["material"] for c in cuts] == [[0, 240], [240, 490], [490, 730], [730, 969], [969, 1219]]):
        raise ReviewHubError("standby material must not be presented as native continuous playback")


def _validate_evidence(
    group: Mapping[str, Any], media: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    binding = group.get("evidence")
    if not isinstance(binding, Mapping):
        raise ReviewHubError(f"{group.get('review_group_id')} evidence is absent")
    path = Path(str(binding.get("path", "")))
    expected_digest = str(binding.get("sha256", "")).upper()
    kind = str(binding.get("kind", ""))
    if not path.is_file() or len(expected_digest) != 64:
        raise ReviewHubError(f"invalid evidence binding: {path}")
    actual_digest = file_sha256(path)
    if actual_digest != expected_digest:
        raise ReviewHubError(f"evidence digest mismatch: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if excluded(str(path)):
        raise ReviewHubError(f"excluded evidence: {path}")
    if (payload.get("child_local_only_timing_leak_count", 0) != 0
            or payload.get("blocked_p16_p17_p18_leak_count", 0) != 0
            or payload.get("strict_no_bgm") is False or payload.get("audio_profile") == "with_bgm"
            or payload.get("source_media_modified", False) is not False):
        raise ReviewHubError(f"unsafe timing or audio evidence: {path}")
    if group["family"] == "ac4001" or kind == "standby_source_collection":
        if kind != "standby_source_collection":
            raise ReviewHubError("missing standby material evidence")
        _check_standby(group, payload, media)
    elif group["family"] == "ac4913" or kind == "countdown_all_results":
        from tools.frida_runtime_probe.build_ac4913_countdown import validate_group
        try:
            validate_group(group, payload)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ReviewHubError("countdown evidence drift") from exc
    elif kind == "digest_suffix_revision":
        from tools.frida_runtime_probe import repair_native416_story_digest as digest
        try:
            digest.validate(group, payload)
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError, OSError) as exc:
            raise ReviewHubError(f"story digest evidence drift: {path}") from exc
    elif kind == "presentation_grid_revision":
        from tools.frida_runtime_probe import repair_native416_presentation_grid as grid
        try:
            grid.validate(group, payload)
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError, OSError) as exc:
            raise ReviewHubError(f"presentation evidence drift: {path}") from exc
    elif kind == "ranch_voice_captions":
        from tools.frida_runtime_probe import repair_ac1102_voice_captions as ranch
        try:
            ranch.check_revision(group, payload)
            _bound_path(payload["source_evidence"])
            for entry in payload["checks"].values():
                _bound_path({"path": entry["srt_path"], "sha256": entry["srt_sha256"]})
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
            raise ReviewHubError("ranch caption evidence drift") from exc
    elif kind == "limiter_clock_revision":
        from tools.frida_runtime_probe.repair_native416_limiter_clock import validate
        try:
            validate(group, payload)
            _bound_path(payload["source_evidence"])
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
            raise ReviewHubError("limiter clock or caption binding changed") from exc
    elif kind == "float_headroom_revision":
        from tools.frida_runtime_probe.repair_native416_mix_headroom import check_revision
        try:
            check_revision(group, payload)
        except (ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
            raise ReviewHubError("headroom or clock evidence drift") from exc
    elif kind == "chapter_padding_revision":
        _check_padding_revision(group, payload, media)
    elif kind in {"sample_clock_revision", "exact_slot_alias_revision", "bus_leak_revision", "premia_voice_revision"}:
        _check_clock_revision(group, payload, media)
    else:
        if group["family"] in REPAIRED_CHAPTERS or group["family"] in PRIMING_FAMILIES:
            raise ReviewHubError("retired longform with invalid AAC timeline")
        _check_supplements(group, payload, media)
    if kind in {"production_verification_media", "presentation_grid_revision", "digest_suffix_revision",
                "title_se_revision", "sample_clock_revision", "standby_source_collection",
                "ranch_voice_captions", "countdown_all_results", "float_headroom_revision", "limiter_clock_revision",
                "chapter_padding_revision", "exact_slot_alias_revision", "bus_leak_revision", "premia_voice_revision"}:
        if payload.get("status") != "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED":
            raise ReviewHubError(f"evidence status is not review-ready: {path}")
        by_edition = {
            str(row.get("edition")): row for row in payload.get("media", [])
        }
        if len(by_edition) != len(payload.get("media", [])) or len(by_edition) != len(media):
            raise ReviewHubError("duplicate or unaccounted evidence edition")
        for expected in media:
            row = by_edition.get(str(expected["edition"]))
            if row is None:
                raise ReviewHubError(f"evidence lacks edition: {expected['edition']}")
            for field in (
                "path",
                "sha256",
                "frame_count",
                "width",
                "height",
                "frame_rate",
                "video_codec",
                "audio_codec",
                "audio_sample_rate",
                "audio_channels",
            ):
                if str(row.get(field)) != str(expected.get(field)):
                    raise ReviewHubError(
                        f"evidence/media disagreement for {expected['edition']}/{field}"
                    )
    elif kind == "editorial_exhaustive_authority_with_media":
        if payload.get("status") != "PRODUCTION_READY_HUMAN_PLAYBACK_REQUIRED_AFTER_RENDER":
            raise ReviewHubError(f"editorial authority is not production ready: {path}")
        expected_group_contract = (
            int(group.get("event_container_count", -1)),
            int(group.get("unique_complete_presentation_count", -1)),
        )
        authority_contract = (
            int(payload.get("event_container_count", -1)),
            int(payload.get("canonical_presentation_count", -1)),
        )
        if authority_contract != expected_group_contract:
            raise ReviewHubError("editorial authority event/presentation contract differs")
        if (
            payload.get("canvas") != [416, 232]
            or int(payload.get("frame_rate", 0)) != 30
            or int(payload.get("total_frames", -1)) != int(media[0]["frame_count"])
            or int(payload.get("exact_duplicate_surplus_count", -1)) != 0
            or payload.get("strict_no_bgm", {}).get("excluded_sound_ids") != [551, 552, 553]
        ):
            raise ReviewHubError("editorial authority media/no-BGM contract differs")
        if {str(row.get("edition")) for row in media} != set(EDITIONS):
            raise ReviewHubError("editorial authority review group requires none/JA/ZH")
    elif kind == "exhaustive_unique_longform_verification":
        if payload.get("result") != "PASS_HUMAN_PLAYBACK_REQUIRED":
            raise ReviewHubError(f"longform evidence status is not review-ready: {path}")
        production_plan = Path(str(payload.get("plan_path", "")))
        production_plan_digest = str(payload.get("plan_file_sha256", "")).upper()
        if (
            not production_plan.is_file()
            or len(production_plan_digest) != 64
            or file_sha256(production_plan) != production_plan_digest
        ):
            raise ReviewHubError(f"longform production plan binding differs: {path}")
        by_edition = {
            str(row.get("edition")): row for row in payload.get("outputs", [])
        }
        product_root = path.parent.parent
        for expected in media:
            row = by_edition.get(str(expected["edition"]))
            if row is None:
                raise ReviewHubError(
                    f"longform evidence lacks edition: {expected['edition']}"
                )
            evidence_output = product_root / Path(str(row.get("relative_path", "")))
            if _resolved_norm(evidence_output) != _resolved_norm(
                Path(str(expected["path"]))
            ):
                raise ReviewHubError(
                    f"longform evidence output differs: {expected['edition']}"
                )
            if str(row.get("sha256", "")).upper() != str(
                expected.get("sha256", "")
            ).upper():
                raise ReviewHubError(
                    f"longform evidence digest differs: {expected['edition']}"
                )
            streams = row.get("media_qa", {}).get("probe", {}).get("streams", [])
            video = next(
                (stream for stream in streams if stream.get("codec_type") == "video"),
                None,
            )
            audio = next(
                (stream for stream in streams if stream.get("codec_type") == "audio"),
                None,
            )
            if video is None or audio is None:
                raise ReviewHubError(
                    f"longform evidence stream contract differs: {expected['edition']}"
                )
            evidence_contract = (
                int(video["nb_read_frames"]),
                int(video["width"]),
                int(video["height"]),
                str(video["r_frame_rate"]),
                str(video["codec_name"]),
                str(audio["codec_name"]),
                int(audio["sample_rate"]),
                int(audio["channels"]),
            )
            expected_contract = (
                int(expected["frame_count"]),
                int(expected["width"]),
                int(expected["height"]),
                str(expected["frame_rate"]),
                str(expected["video_codec"]),
                str(expected["audio_codec"]),
                int(expected["audio_sample_rate"]),
                int(expected["audio_channels"]),
            )
            if evidence_contract != expected_contract:
                raise ReviewHubError(
                    f"longform evidence media contract differs: {expected['edition']}"
                )
    elif kind == "batch_review_ready_single_canonical":
        if (
            payload.get("status") != "AUTOMATED_QA_PASSED"
            or payload.get("publishable") is not False
            or payload.get("readiness", {}).get("HUMAN_PLAYBACK_APPROVED") is not False
        ):
            raise ReviewHubError(f"batch evidence status differs: {path}")
        if len(media) != 1 or str(media[0].get("edition")) != "none":
            raise ReviewHubError("batch canonical evidence requires one none edition")
        artifacts = payload.get("artifacts", {})
        expected = media[0]
        product_root = path.parent
        canonical = artifacts.get("video_none", {})
        canonical_path = product_root / Path(str(canonical.get("path", "")))
        if (
            _resolved_norm(canonical_path) != _resolved_norm(Path(str(expected["path"])))
            or str(canonical.get("sha256", "")).upper()
            != str(expected.get("sha256", "")).upper()
        ):
            raise ReviewHubError("batch canonical media binding differs")
        for label in ("video_none", "video_ja", "video_zh", "qa", "manifest"):
            artifact = artifacts.get(label, {})
            artifact_path = product_root / Path(str(artifact.get("path", "")))
            artifact_digest = str(artifact.get("sha256", "")).upper()
            if (
                not artifact_path.is_file()
                or len(artifact_digest) != 64
                or file_sha256(artifact_path) != artifact_digest
            ):
                raise ReviewHubError(f"batch artifact binding differs: {label}")
        aliases = [
            product_root / Path(str(artifacts[label]["path"]))
            for label in ("video_ja", "video_zh")
        ]
        if any(
            str(artifacts[label]["sha256"]).upper()
            != str(expected["sha256"]).upper()
            for label in ("video_ja", "video_zh")
        ) or any(not os.path.samefile(canonical_path, alias) for alias in aliases):
            raise ReviewHubError("batch language aliases are not exact hardlink aliases")
    else:
        raise ReviewHubError(f"unsupported evidence kind: {kind}")
    return {"path": str(path.resolve()), "sha256": actual_digest, "kind": kind}


def validate_plan(plan: Mapping[str, Any]) -> list[dict[str, Any]]:
    if plan.get("schema") != SCHEMA:
        raise ReviewHubError("unexpected plan schema")
    release_id = str(plan.get("release_id", ""))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{4,100}", release_id):
        raise ReviewHubError(f"unsafe release id: {release_id!r}")
    groups = plan.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ReviewHubError("plan has no review groups")
    if int(plan.get("expected_group_count", -1)) != len(groups):
        raise ReviewHubError("review group count differs")
    prior = {}
    if plan.get("base_index_sha256"):
        index = Path(plan["expected_previous_current_target"]) / "HUMAN_REVIEW_INDEX.json"
        if file_sha256(index) != plan["base_index_sha256"]:
            raise ReviewHubError("previous release index drift")
        prior = {r["sha256"]: r for r in json.loads(index.read_text(encoding="utf-8-sig"))}
    seen_group_ids: set[str] = set()
    seen_families: set[str] = set()
    seen_digests: set[str] = set()
    _check_singletons(plan, groups)
    seen_destinations: set[str] = set()
    validated: list[dict[str, Any]] = []
    for raw_group in groups:
        if not isinstance(raw_group, Mapping):
            raise ReviewHubError("review group is malformed")
        group = dict(raw_group)
        group_id = str(group.get("review_group_id", ""))
        family = str(group.get("family", ""))
        title = str(group.get("title", ""))
        content_type = str(group.get("content_type", ""))
        combined = " ".join((group_id, family, title)).casefold()
        if excluded(combined):
            raise ReviewHubError(f"quarantined family leaked into plan: {group_id}")
        if group_id in seen_group_ids or not group_id:
            raise ReviewHubError(f"duplicate or empty review group id: {group_id!r}")
        seen_group_ids.add(group_id)
        if not re.fullmatch(r"ac\d{4}", family):
            raise ReviewHubError(f"invalid family id: {family}")
        if family in seen_families:
            raise ReviewHubError(f"duplicate family: {family}")
        seen_families.add(family)
        if group.get("audio_profile", "no_bgm") not in {"silent", "no_bgm"}:
            raise ReviewHubError(f"unsupported audio profile: {family}")
        if family not in title:
            raise ReviewHubError(f"title lacks family id: {title}")
        if content_type not in CONTENT_TYPES:
            raise ReviewHubError(f"invalid content type: {content_type}")
        media = group.get("media")
        if not isinstance(media, list) or not media:
            raise ReviewHubError(f"{group_id} has no media editions")
        edition_set = frozenset(str(row.get("edition")) for row in media)
        if len(media) != len(edition_set) or edition_set not in ALLOWED_EDITION_SETS:
            raise ReviewHubError(f"{group_id} edition set differs")
        if (edition_set == frozenset({"material"})) != (content_type == "material"):
            raise ReviewHubError(f"{group_id} material classification differs")
        evidence = _validate_evidence(group, media)
        checked_media: list[dict[str, Any]] = []
        for raw_media in media:
            expected = dict(raw_media)
            edition = str(expected["edition"])
            source = Path(str(expected.get("path", "")))
            expected_digest = str(expected.get("sha256", "")).upper()
            if not source.is_file() or len(expected_digest) != 64:
                raise ReviewHubError(f"invalid source binding: {source}")
            if expected_digest in seen_digests:
                raise ReviewHubError(f"duplicate review media: {source}")
            seen_digests.add(expected_digest)
            if excluded(str(source)):
                raise ReviewHubError(f"quarantined source leaked into plan: {source}")
            filename = safe_filename(title, edition)
            relative = (
                Path("MATERIAL", filename)
                if edition == "material"
                else Path(LANES[edition], content_type, filename)
            )
            destination_key = str(relative).casefold()
            if destination_key in seen_destinations:
                raise ReviewHubError(f"duplicate review destination: {relative}")
            seen_destinations.add(destination_key)
            actual_digest = file_sha256(source)
            if actual_digest != expected_digest:
                raise ReviewHubError(f"source digest mismatch: {source}")
            read_edges(source)
            known = prior.get(actual_digest)
            if known and not source.samefile(known["review_file"]):
                raise ReviewHubError("previous digest no longer refers to same file")
            probe = probe_media(source, str(plan.get("ffprobe", "ffprobe")), prior=known)
            validate_media_contract(expected, probe, f"{group_id}/{edition}")
            checked_media.append(
                {
                    **expected,
                    "path": str(source.resolve()),
                    "sha256": actual_digest,
                    "relative_path": relative.as_posix(),
                    "probe": probe,
                }
            )
        validated.append({**group, "evidence": evidence, "media": checked_media})
    expected_files = int(plan.get("expected_edition_file_count", -1))
    if expected_files != sum(len(group["media"]) for group in validated):
        raise ReviewHubError("edition file count differs")
    return validated


def _csv_rows(
    groups: Sequence[Mapping[str, Any]], release_root: Path
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for group in groups:
        primary = "zh" if len(group["media"]) == 3 else group["media"][0]["edition"]
        for media in group["media"]:
            destination = release_root / Path(media["relative_path"])
            rows.append(
                {
                    "review_group_id": group["review_group_id"],
                    "family": group["family"],
                    "title": group["title"],
                    "content_type": group["content_type"],
                    "event_container_count": group["event_container_count"],
                    "unique_complete_presentation_count": group[
                        "unique_complete_presentation_count"
                    ],
                    "edition": media["edition"],
                    "primary_review": media["edition"] == primary,
                    "evidence_path": group["evidence"]["path"],
                    "evidence_sha256": group["evidence"]["sha256"],
                    "review_file": str(destination),
                    "source_file": media["path"],
                    "link_mode": "same_volume_hardlink",
                    "samefile": os.path.samefile(media["path"], destination),
                    "sha256": media["sha256"],
                    "duration_seconds": media["probe"]["duration_seconds"],
                    "width": media["probe"]["width"],
                    "height": media["probe"]["height"],
                    "fps": media["probe"]["frame_rate"],
                    "frame_count": media["probe"]["frame_count"],
                    "video_codec": media["probe"]["video_codec"],
                    "audio_codec": media["probe"]["audio_codec"],
                    "audio_sample_rate": media["probe"]["audio_sample_rate"],
                    "audio_channels": media["probe"]["audio_channels"],
                    "audio_profile": group.get("audio_profile", "no_bgm"),
                    "automatic_qa": "PASSED",
                    "human_status": "HUMAN_PLAYBACK_REQUIRED",
                    "publish_status": "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES",
                    "probe_sha256": media["probe"]["probe_sha256"],
                }
            )
    return rows


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    if not rows:
        raise ReviewHubError("cannot write an empty review index")
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _powershell_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _write_release_metadata(
    stage: Path,
    plan_path: Path,
    plan_digest: str,
    groups: Sequence[Mapping[str, Any]],
    release_root: Path,
    previous_current_target: str,
) -> None:
    rows = _csv_rows(groups, stage)
    for row in rows:
        relative = Path(row["review_file"]).relative_to(stage)
        row["review_file"] = str(release_root / relative)
    _write_csv(stage / "HUMAN_REVIEW_INDEX.csv", rows)
    primary_rows = [row for row in rows if row["primary_review"]]
    _write_csv(stage / "ONE_PER_GROUP.csv", primary_rows)
    write_json(stage / "HUMAN_REVIEW_INDEX.json", rows)
    guide_lines = [
        "# 原生 416×232 长片与素材 · 人工验收",
        "",
        f"- 内容组：{len(groups)} 组；语言长片按 NONE / JP / ZH 归类，纯素材只保留 MATERIAL canonical。",
        f"- 文件入口：{len(rows)} 个同盘硬链接；同哈希只需人工看一次，没有转码或媒体复制。",
        "- 状态：自动 QA 已通过，全部仍需项目所有者完整播放确认。",
        "- 先看 ONE_PER_GROUP.csv：每组只选一份，优先中文。其余字幕版本仍须单独确认。",
        "- 语义：同组可含互斥分支，不代表原生单局。完整度仍须接受后续代码与播放复核。",
        "- 使用播放器只读查看：硬链接与生产源共用数据，勿原地编辑。若发现错误，请报文件名和时间点。",
        "- 音频：有意排除 BGM，保留已验证对白与 SE。",
        "- 排除：P16 / P17 / P18、child-local-only、512 组件、未闭合 with-BGM。",
        "",
        "## 建议顺序（先看 ZH）",
        "",
    ]
    for index, (group, primary) in enumerate(zip(groups, primary_rows), start=1):
        relative = Path(primary["review_file"]).relative_to(release_root).as_posix()
        minutes, seconds = divmod(round(primary["duration_seconds"]), 60)
        guide_lines.append(
            f"{index}. [{group['title']}](<{relative}>) · {minutes}:{seconds:02d} · "
            f"{LANES[primary['edition']]} · {group['event_container_count']} 个事件容器"
        )
        if group["family"] == "ac4001":
            guide_lines.append("    - 素材：按子动画顺序完整保留五段源片，第 2、5 段各含额外 10 帧。请看 16 秒与 40 秒附近。父场景默认 100 帧，非单局时长。")
        if group["family"] == "ac4913":
            guide_lines.append("    - 公共倒计时只放一次。4.000、8.667、14.800 秒切到发展、WIN、麻美告知。请核对音效和尾部循环。无对白，不分语种；为合集剪辑，不是单局时长。")
        if group["family"] == "ac0908" and group["evidence"]["kind"] == "premia_voice_revision":
            guide_lines.append("    - v291：1:47.900–1:53.900，注意 1:48.100 鹤乃开口。三版复用原游戏字层，未新增译文。此前版本漏掉 req3511。")
        if group["family"] in {"ac0908", "ac0911", "ac0915", "ac4901", "ac4902"}:
            guide_lines.append("    - 有快门音尾叠加风险，仍在查停止时钟；请勿投稿。")
        revised_grid = group["evidence"]["kind"] == "presentation_grid_revision"
        if revised_grid:
            note = {
                "ac1101": "41.533–45.533 秒看 NEXT 暗部，53.700–54.700 秒看暗转。修了透明度和字幕。尾帧、循环和 947/1040 音效待证，不定稿。",
                "ac1103": "修订第 10、14 页出点。检查复活段合句和图层，暂不定稿。",
                "ac1104": "修订 13 处出点。14.667 和 21.667 秒各有一帧双人并发；另核叠层和尾帧，暂不定稿。",
                "ac1102": "修订字幕入点，牧场效果层与听写仍待复查。",
                "ac7205": "请核对字幕出入、片头叠层和同通道音效停止位置。",
                "ac7206": "检查字幕边界；片头和 0:43.824 两对同画异声有意保留。",
                "ac7210": "检查三个字幕入点及同通道音效的停止位置。",
                "ac4901": "保留 v312 重混、220 段及全部底图。只修封装时长，不改变音量。",
            }.get(group["family"], "只校正封装时长，未修改 H.264 或 AAC 码流。")
            guide_lines.append("    - v334：音轨不变。"+note)
        if group["evidence"]["kind"] == "limiter_clock_revision":
            guide_lines.append("    - v316：已修正旧限幅器延时，从原声重混，保留画面与字幕。请听转场、效果音和对白相对音量。")
            if group["family"] == "ac7206":
                guide_lines.append("    - 重点听片头和 0:43.824；两对同画异声为有意保留。")
            if group["family"] in {"ac7205", "ac7210"}:
                guide_lines.append("    - 同通道音效的停止位置有待实机对照，暂不投稿。")
        if group["family"] == "ac1102" and (revised_grid or group["evidence"]["kind"] == "limiter_clock_revision"):
            guide_lines.append("    - 已保留 v296 听写字幕，复核 1:28.933、1:51.500、1:52.534 和 1:58.800–2:10.087 的语气及分页。")
        elif group["family"] == "ac1102" and group["evidence"]["kind"] == "ranch_voice_captions":
            guide_lines.append("    - v296：日中补听写字幕，重点看 1:28.933、1:51.500、1:52.534 和 1:58.800–2:10.087。最后一段淡出与下一句重叠，请核对语气及分页。音轨及 NONE 未改。")
        elif group["family"] == "ac1102":
            guide_lines.append("    - 1:28.933、1:51.500、1:52.534、1:58.800 有语音而无独立游戏字幕，待补核文本。")
        if group["family"] == "ac0005":
            guide_lines.append("    - 首看 0–5 秒：标题音效从片头起，跨第 100 帧保留原始衰减，后段静音。")
        if group["review_group_id"] == "ac0911_exhaustive_native416_v280":
            guide_lines.append("    - v280：重点重听 1:30.57–1:34.68 黑江开口及音效；0:39.57–0:56.57、1:13.57–1:30.57 检查去除 551、552 后的对白。")
        elif group["evidence"]["kind"] == "bus_leak_revision":
            guide_lines.append("    - v276：重听 0:39.57–0:56.57、1:13.57–1:30.57；保留黑江对白和结果音效，去除旧轨的 551、552。")
        elif group["evidence"]["kind"] == "exact_slot_alias_revision":
            guide_lines.append("    - v272 只去除三处重复快门音效。重点复听 1:08.53、1:13.97、9:38.83 各约两秒。")
        elif group["family"] in REPAIRED_CHAPTERS:
            guide_lines.append("    - v265 音轨已重建。请重新打开文件，重点看章节切换和最后一句对白或音效。")
        if group["evidence"]["kind"] == "digest_suffix_revision":
            cuts = json.loads(Path(group["evidence"]["path"]).read_text(encoding="utf-8"))["edit"]
            t, u = [item["start_frame"]/30 for item in cuts[1:]]
            guide_lines.append(f"    - v340：仅去掉两段逐帧相同且原事件无声的循环尾部。"
                               f"请看 {t:.3f} 秒的第二章起点、{u:.3f} 秒的尾卡，以及保留的两段循环开头。")
        elif group["family"] in PRIMING_FAMILIES:
            guide_lines.append("    - v267 保留画面，移除逐段 AAC 填充；复看 1:25 转场和 2:50 尾卡。")
        if group["family"] in {"ac0915", "ac4901", "ac4902"}:
            guide_lines.append("    - 公共无声尾段待复剪比较，本轮只复听，不定稿。")
        if group["evidence"]["kind"] == "float_headroom_revision":
            guide_lines.append({
                "ac4901": "    - v312：原音浮点重混，消除分段写入时的削波，整片音量降低。保留 220 段与全部底图；公共尾段和快门停声仍待核。",
                "ac6007": "    - v312：从原声重混并重建采样时钟。留意 7.567 秒转场，未认定游戏真实停声时刻。",
                "ac7002": "    - v312：修复静音轨分包。保留原 5 段画面；无新增配音或字幕。",
            }[group["family"]])
        elif not revised_grid and group["family"] in {"ac6007", "ac4901", "ac7002"}:
            guide_lines.append("    - 旧版 AAC 分包间隔不均，片尾与画面相差不超过 1 毫秒，留意章节切换处。")
        if group["family"] == "ac0911":
            guide_lines.append("    - 复看 2:09、2:26、2:42、2:59 附近的四次开门和结果画面。")
        if group["family"] == "ac0908":
            guide_lines.append("    - 复看 1:10、1:27、1:43、1:54 附近的开门叠层。CZ、ZENCHOU 已按源表纠正；层序仍待独立复核。")
    guide_lines.extend(
        [
            "",
            "人工批准必须绑定具体文件与 SHA-256；AUTO QA 不自动等于人工批准。",
            "",
        ]
    )
    (stage / "00_START_HERE.md").write_text("\n".join(guide_lines), encoding="utf-8")
    record = {
        "schema": "magireco-native416-authoritative-longform-review-hub-verification-v1",
        "status": "PASS_HUMAN_PLAYBACK_REQUIRED",
        "release_root": str(release_root),
        "plan": {"path": str(plan_path.resolve()), "sha256": plan_digest},
        "content_group_count": len(groups),
        "unique_file_digest_count": len({row["sha256"] for row in rows}),
        "primary_review_seconds": round(sum(r["duration_seconds"] for r in primary_rows), 3),
        "edition_file_count": len(rows),
        "same_volume_hardlink_count": len(rows),
        "source_target_samefile_count": sum(bool(row["samefile"]) for row in rows),
        "native_416x232_count": sum(
            row["width"] == 416 and row["height"] == 232 for row in rows
        ),
        "strict_no_bgm_count": sum(row["audio_profile"] == "no_bgm" for row in rows),
        "silent_material_count": sum(row["audio_profile"] == "silent" for row in rows),
        "human_playback_required_count": len(rows),
        "p16_p17_p18_leak_count": 0,
        "with_bgm_leak_count": 0,
        "previous_current_target": previous_current_target,
        "groups": [
            {
                "review_group_id": group["review_group_id"],
                "family": group["family"],
                "title": group["title"],
                "event_container_count": group["event_container_count"],
                "unique_complete_presentation_count": group[
                    "unique_complete_presentation_count"
                ],
                "evidence": group["evidence"],
            }
            for group in groups
        ],
        "literal_result": (
            f"PASS groups={len(groups)} editions={len(rows)} hardlinks={len(rows)} "
            "canvas=416x232 fps=30/1 audio=h264+aac_48000_stereo "
            "p16_p17_p18_leaks=0 with_bgm_leaks=0 "
            "human_status=HUMAN_PLAYBACK_REQUIRED"
        ),
    }
    write_json(stage / "VERIFICATION_RECORD.json", record)
    backup = release_root.parent.parent / "current_links" / (
        "CURRENT_REVIEW_before_" + release_root.name
    )
    rollback = [
        "$ErrorActionPreference = 'Stop'",
        f"$hub = {_powershell_quote(str(release_root.parent.parent))}",
        "$current = Join-Path $hub 'CURRENT_REVIEW'",
        f"$release = {_powershell_quote(str(release_root))}",
        f"$backup = {_powershell_quote(str(backup))}",
        f"$previous = {_powershell_quote(previous_current_target)}",
        "$link = Get-Item -LiteralPath $current -Force",
        "$old = Get-Item -LiteralPath $backup -Force",
        "if ($link.LinkType -ne 'Junction' -or $link.Target -ne $release -or "
        "$old.LinkType -ne 'Junction' -or $old.Target -ne $previous) { throw 'Unexpected junction' }",
        "$retired = $backup + '.retired'",
        "if (Test-Path -LiteralPath $retired) { throw 'Rollback already attempted' }",
        "Move-Item -LiteralPath $current -Destination $retired",
        "try { Move-Item -LiteralPath $backup -Destination $current }",
        "catch { Move-Item -LiteralPath $retired -Destination $current; throw }",
        "Write-Output 'ROLLBACK_CURRENT_LINK_COMPLETE'",
        "",
    ]
    (stage / "ROLLBACK.ps1").write_text("\n".join(rollback), encoding="utf-8")
    (stage / "READY").write_text("PASS_HUMAN_PLAYBACK_REQUIRED\n", encoding="ascii")


def _create_junction(path: Path, target: Path) -> None:
    command = (
        "$ErrorActionPreference='Stop'; "
        f"New-Item -ItemType Junction -Path {_powershell_quote(str(path))} "
        f"-Target {_powershell_quote(str(target))} | Out-Null"
    )
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        error = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ReviewHubError(f"junction creation failed: {error}")


def publish_current(
    hub_root: Path, release_root: Path, expected_previous_target: Path
) -> Path:
    current = hub_root / "CURRENT_REVIEW"
    if not current.exists():
        raise ReviewHubError(f"CURRENT_REVIEW is absent: {current}")
    if (not os.path.isjunction(current) or not (release_root / "READY").is_file()
            or _resolved_norm(current) != _resolved_norm(expected_previous_target)):
        raise ReviewHubError(
            f"CURRENT_REVIEW target changed: {current.resolve()} != {expected_previous_target}"
        )
    backups = hub_root / "current_links"
    backups.mkdir(exist_ok=True)
    backup = backups / f"CURRENT_REVIEW_before_{release_root.name}"
    if backup.exists():
        raise ReviewHubError(f"CURRENT_REVIEW backup already exists: {backup}")
    candidate = backups / f"CURRENT_REVIEW_pending_{release_root.name}"
    if os.path.lexists(candidate):
        raise ReviewHubError(f"pending junction already exists: {candidate}")
    _create_junction(candidate, release_root)
    if (not os.path.isjunction(candidate) or _resolved_norm(candidate) != _resolved_norm(release_root)
            or _resolved_norm(current) != _resolved_norm(expected_previous_target)):
        raise ReviewHubError("junction targets changed before publication")
    current.rename(backup)
    try:
        candidate.rename(current)
        if _resolved_norm(current) != _resolved_norm(release_root):
            raise ReviewHubError("new CURRENT_REVIEW junction resolved to another target")
    except Exception:
        if not os.path.lexists(current):
            backup.rename(current)
        raise
    return backup


def read_plan(plan_path: Path, _parents=()) -> dict[str, Any]:
    """Pin the prior manifest; append new families or revise existing groups, never both."""
    if plan_path.resolve() in _parents or len(_parents) > 16:
        raise ReviewHubError("cyclic or excessive revision chain")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if "base_plan" not in plan:
        return plan
    binding = plan["base_plan"]
    path = plan_path.parent / binding["filename"]
    if path.resolve().parent != plan_path.resolve().parent or file_sha256(path) != binding["sha256"]:
        raise ReviewHubError("base plan mismatch")
    base = read_plan(path, (*_parents, plan_path.resolve()))
    if base["schema"] != SCHEMA or plan["schema"] != SCHEMA:
        raise ReviewHubError("expected one complete base plan")
    previous = Path(base["hub_root"]) / "releases" / base["release_id"]
    if plan["release_id"] == "authority_v23_35families_20261213":
        from tools.frida_runtime_probe import repair_native416_story_digest as digest
        try:
            digest.guard(plan, base)
        except (KeyError, ValueError, TypeError) as exc:
            raise ReviewHubError("invalid v340 correction set") from exc
    grid_revision = plan["release_id"] == "authority_v22_35families_20261213"
    if grid_revision:
        from tools.frida_runtime_probe import repair_native416_presentation_grid as grid
        try:
            grid.guard(plan, base)
        except (KeyError, ValueError, TypeError) as exc:
            raise ReviewHubError("invalid v334 correction set") from exc
    if "append_groups" in plan:
        extra = plan["append_groups"]
        names = {g["family"] for g in base["groups"]}
        added = {g["family"] for g in extra}
        if (not extra or "replace_groups" in plan or names & added or len(added) != len(extra)
                or not re.fullmatch(r"[A-F0-9]{64}", str(plan.get("base_index_sha256", "")))
                or any(not g.get("media") for g in extra)):
            raise ReviewHubError("invalid additive revision")
        return {**base, "groups": base["groups"] + extra, "release_id": plan["release_id"],
                "expected_group_count": base["expected_group_count"] + len(extra),
                "expected_edition_file_count": base["expected_edition_file_count"] + sum(len(g["media"]) for g in extra),
                "base_index_sha256": plan["base_index_sha256"],
                "expected_previous_current_target": str(previous)}
    replacements = {g["family"]: g for g in plan["replace_groups"]}
    if not replacements or len(replacements) != len(plan["replace_groups"]):
        raise ReviewHubError("empty or duplicate replacement")
    groups = [replacements.pop(g["family"], g) for g in base["groups"]]
    for old_group, group in zip(base["groups"], groups, strict=True):
        if (old_group["review_group_id"] == "ac0911_exhaustive_native416_v280"
                and group != old_group):
            raise ReviewHubError("new ac0911 revision must verify the parent clock")
        if (old_group["family"] == "ac1102" and old_group["evidence"]["kind"] == "ranch_voice_captions"
                and group["evidence"]["kind"] == "limiter_clock_revision"
                and group["review_group_id"] == "ac1102_exhaustive_native416_v316"):
            # The new evidence must still bind the v296 subtitle revision, not the old v120 picture.
            continue
        if grid_revision and group["evidence"]["kind"] == "presentation_grid_revision":
            continue  # guard fixes the parent and group set; validate() replays its original audio gates.
        if old_group["evidence"]["kind"] in {"bus_leak_revision", "exact_slot_alias_revision", "premia_voice_revision",
                                             "presentation_grid_revision", "digest_suffix_revision",
                                             "ranch_voice_captions", "float_headroom_revision",
                                             "limiter_clock_revision"} and (
                group["evidence"]["kind"] != old_group["evidence"]["kind"]):
            raise ReviewHubError("revision would reinstate a withdrawn audio track")
    if replacements:
        raise ReviewHubError("unknown replacement family")
    return {**base, "groups": groups, "release_id": plan["release_id"],
            "base_index_sha256": plan.get("base_index_sha256"),
            "expected_previous_current_target": str(previous)}


def _check_bus_screen(plan, plan_digest):
    """Publishing this repair requires an edition-complete decoded audio screen."""
    for group in plan["groups"]:
        for media in group.get("media", []):
            if held := history_hold(media.get("sha256", "")):
                raise ReviewHubError(f"v309 final MP4 audit: {held}")
        if group["family"] == "ac0911" and group["evidence"]["kind"] != "bus_leak_revision":
            raise ReviewHubError("withdrawn ac0911 candidates: verify BGM 551/552 before publication")
        if group["family"] == "ac4902" and group["evidence"]["kind"] != "exact_slot_alias_revision":
            raise ReviewHubError("withdrawn ac4902 duplicate shutter mix")
    screens = {
        "authority_v14_33families_20261212": ("v277", "F2A04E13254580D589934762303B7684ED51BFA1D146BC454893B3AA4A736713"),
        "authority_v15_33families_20261212": ("v281", "914B1FB263050E8817692BBC5D1FA32B87A3BDF4E5028EBDB8ADC75A33CE73D3"),
        "authority_v16_34families_20261212": ("v285", "B70364D8442AFD86387D6C762845B39FBE175561FBDB8C0C86DD60E10A02B880"),
        "authority_v17_34families_20261212": ("v292", "C080D199EC3C10FFEB594B0CDB28B0686BDFC380DD1B8961DD7625753BD7A850"),
        "authority_v18_34families_20261212": ("v297", "FDB5923209A8150EC7C074508D9DEF895163127032B0415DA1947522FD90B60C"),
        "authority_v19_35families_20261212": ("v304", "29BF2FF78A3EC6391803BB13689F8611D2B79A40DE814DE9C2F13983FEDFDD04"),
        "authority_v20_35families_20261212": ("v313", "5A33648F3A8C96C809D2345BDEA24FB7106E55A53D394B76A1B0C4488D5E6EF3"),
        "authority_v21_35families_20261213": ("v317", "E06A13C3DAD7F1569192D492BCD5BB846BBE7D835104CB85E725777968354BEE"),
        "authority_v22_35families_20261213": ("v335", "22AD925F484CBB0208BDD08E488296039C499E5F53BF4B7DB389E7F601C38BF3"),
        "authority_v23_35families_20261213": ("v341", "CE5D3D3B125F61958854F27131416A668C6F85ABD203707B24A32524D57CB67B"),
    }
    if plan["release_id"] == "authority_v23_35families_20261213":
        from tools.frida_runtime_probe import repair_native416_story_digest as digest
        revised = {g["family"] for g in plan["groups"] if g["evidence"]["kind"] == digest.KIND}
        if (plan_digest != "D7F2AC3E5218065D72DD32407E3501732D429DE7CBE78F9E9CBEA8C055F2F8E5"
                or revised != digest.FAMILIES or plan != read_plan(digest.PLAN)):
            raise ReviewHubError("unbound v340 content revision")
    if plan["release_id"] == "authority_v22_35families_20261213":
        from tools.frida_runtime_probe import repair_native416_presentation_grid as grid
        revised = {g["family"] for g in plan["groups"] if g["evidence"]["kind"] == grid.KIND}
        if (plan_digest != "C3F8F4A6F85BFA011E239414FBC5063D313B7802166BE2E492A1E66DC5B66AB0"
                or revised != grid.FAMILIES or plan != read_plan(grid.PLAN)):
            raise ReviewHubError("v334 review set or bound parent changed")
    if plan["release_id"] == "authority_v21_35families_20261213":
        from tools.frida_runtime_probe.repair_native416_limiter_clock import TARGETS
        revised = {g["family"] for g in plan["groups"] if g["evidence"]["kind"] == "limiter_clock_revision"}
        if revised != set(TARGETS):
            raise ReviewHubError("missing v316 audio repairs")
    if plan["release_id"] in {"authority_v20_35families_20261212", "authority_v21_35families_20261213"}:
        expected = {"ac4901", "ac6007", "ac7002"}
        if {g["family"] for g in plan["groups"] if g["evidence"]["kind"] == "float_headroom_revision"} != expected:
            raise ReviewHubError("missing v312 audio repairs")
    if plan["release_id"] not in screens and any(g["family"] == "ac0911" for g in plan["groups"]):
        raise ReviewHubError("missing release-specific BGM screen")
    if any(g["family"] == "ac0908" and g["evidence"]["kind"] != "premia_voice_revision"
           for g in plan["groups"]):
        raise ReviewHubError("retired ac0908 mix omits req3511")
    if any(g["family"] == "ac1102" and g["evidence"]["kind"] not in {
            "ranch_voice_captions", "limiter_clock_revision", "presentation_grid_revision"}
           for g in plan["groups"]):
        raise ReviewHubError("retired ac1102 subtitles omit four voice requests")
    if plan["release_id"] not in screens:
        return
    version, digest = screens[plan["release_id"]]
    stamp = plan["release_id"].rsplit("_", 1)[-1]
    screen_path = Path(plan["hub_root"]).parent / f"native416_bgm_screen_{version}_{stamp}/BGM_SCREEN.json"
    if file_sha256(screen_path) != digest:
        raise ReviewHubError("BGM screen not verified")
    screen = json.loads(screen_path.read_text(encoding="utf-8-sig"))
    expected = [(g["family"], m["edition"], m["sha256"]) for g in plan["groups"] for m in g["media"]]
    seen = [(g["family"], m["edition"], m["sha256"]) for g in screen["groups"] for m in g["files"]]
    if (screen["plan_sha256"] != plan_digest or screen["flagged"] or seen != expected
            or screen["status"] != "NO_MATCH_IN_TESTED_TEMPLATES"):
        raise ReviewHubError("BGM screen does not cover this release")


def build(
    plan_path: Path, *, dry_run: bool, publish_current_link: bool
) -> dict[str, Any]:
    plan = read_plan(plan_path)
    plan_digest = file_sha256(plan_path)
    if not dry_run:
        _check_bus_screen(plan, plan_digest)
    groups = validate_plan(plan)
    hub_root = Path(str(plan["hub_root"]))
    release_root = hub_root / "releases" / str(plan["release_id"])
    previous_target = Path(str(plan["expected_previous_current_target"]))
    result = {
        "status": "PASS_DRY_RUN" if dry_run else "PASS_PUBLISHED",
        "release_root": str(release_root),
        "group_count": len(groups),
        "edition_file_count": sum(len(group["media"]) for group in groups),
        "plan_sha256": plan_digest,
    }
    if dry_run:
        print(
            f"PASS_DRY_RUN groups={result['group_count']} "
            f"editions={result['edition_file_count']} release={release_root}"
        )
        return result
    if release_root.exists():
        raise ReviewHubError(f"immutable release already exists: {release_root}")
    hub_root.mkdir(parents=True, exist_ok=True)
    stage_root = hub_root / ".staging"
    stage_root.mkdir(exist_ok=True)
    stage = stage_root / f"{plan['release_id']}.{os.getpid()}"
    if stage.exists():
        raise ReviewHubError(f"staging path already exists: {stage}")
    stage.mkdir()
    try:
        for group in groups:
            for media in group["media"]:
                source = Path(media["path"])
                destination = stage / Path(media["relative_path"])
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.drive.casefold() != destination.drive.casefold():
                    raise ReviewHubError(f"cross-volume hardlink is forbidden: {source}")
                os.link(source, destination)
                if not os.path.samefile(source, destination):
                    raise ReviewHubError(
                        f"source and destination are not samefile: {destination}"
                    )
                if file_sha256(destination) != media["sha256"]:
                    raise ReviewHubError(f"published hardlink digest mismatch: {destination}")
                read_edges(destination)
                target_probe = probe_media(
                    destination, str(plan.get("ffprobe", "ffprobe")), prior=media["probe"]
                )
                validate_media_contract(media, target_probe, str(destination))
                if target_probe["probe_sha256"] != media["probe"]["probe_sha256"]:
                    raise ReviewHubError(f"published hardlink probe differs: {destination}")
        _write_release_metadata(
            stage,
            plan_path,
            plan_digest,
            groups,
            release_root,
            str(previous_target),
        )
        release_root.parent.mkdir(parents=True, exist_ok=True)
        stage.rename(release_root)
    except Exception:
        if stage.exists():
            shutil.rmtree(stage)
        raise
    backup = None
    if publish_current_link:
        backup = publish_current(hub_root, release_root, previous_target)
    result["current_review"] = str(hub_root / "CURRENT_REVIEW")
    result["previous_current_backup"] = str(backup) if backup else None
    print(
        f"PASS_PUBLISHED groups={result['group_count']} "
        f"editions={result['edition_file_count']} release={release_root} "
        f"current_updated={bool(publish_current_link)}"
    )
    return result


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--publish-current", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    build(args.plan, dry_run=args.dry_run, publish_current_link=args.publish_current)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
