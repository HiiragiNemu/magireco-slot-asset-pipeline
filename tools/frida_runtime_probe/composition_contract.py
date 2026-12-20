#!/usr/bin/env python3
"""Canonical, non-cyclic contract for an event's visual composition.

The clean-visual render is an input to later audio and subtitle stages.  Those
later stages add their own fields to a bound event-manifest copy, so hashing the
whole manifest would either create a cycle or make unrelated audio changes look
like visual changes.  This module deliberately projects only the fields which
can change the pixels or the native presentation timeline.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from fractions import Fraction
from typing import Any


COMPOSITION_CONTRACT_SCHEMA = "magireco-composition-contract-projection-v1"

# v349: the historical ac1104 builder padded a five-frame movie at frame
# 126. The player instead enables a decoder loop inside a separate 23-frame
# scene loop. Neither a single hold nor a guessed modulo is an exact fix.
REVIVAL_EVENT = "ac1104_016"
REVIVAL_CLIP = "ac1104_lev_c020_fukkatu_win_LP"
REVIVAL_SHA256 = "5125D83A67C93BEA2F466094DB36455E059848B998F78E54A707D739B724F856"
REVIVAL_HOLD = ("ac1104_016: HOLD_DECODER_LOOP_PHASE (v349); 5 source frames, "
                "23 scene ticks. Do not hold the last frame or infer decoder phase.")
EXCLUDED_MUSIC_TAILS = {"ac1103_006": 12908, "ac1103_013": 17987}
TAIL_HOLD = "HOLD_EXCLUDED_BGM_ENDPOINT"

# v574–576: hold only event renders/reuse with a demonstrated conflict
# inside a base key. Not a general ban on stills, aliases or raw materials.
PHASE_HOLD = "HOLD_SKIPPED_BASE_PHASE"
PHASE_EVENTS = frozenset({
    "ac7205_001", "ac7205_002", "ac7205_008", "ac7205_009", "ac7205_010",
    "ac7205_011", "ac7205_012", "ac7205_013", "ac7205_014",
    "ac7206_001", "ac7206_007", "ac7206_013", "ac7210_002",
})

# v351: these colour-only encodes are not the dual-stream originals.
# Two are opaque, so the defect there is the screen blend, NOT lost opacity.
# Only disallow using the exact payload in a legacy screen role. Never
# disallow its use as a material, as a base or as an audit input.
LEGACY_SCREEN_INPUTS = {
    "74334890032955F7E0B320D22CBB56704F515544B1773224D327D142FDE3095B": "ac1102_lev_title_wht",
    "7537EC0252A211076EE3F0633E202C092234EC05E4B15ABC903D7F635C5043DF": "ac1102_lev_title_red",
    "F89BADCFF247C3BA8296EF861712AF5C8BBF153006C446521058FE0F8826B9D1": "ac1102_3off_c015_win_rogo",
    "9165AF8244361DDA42A4F8EB422BFF92309965700529E65C518758970DDCA6DA": "ac1102_3off_c015_win_rogo_LP",
    "DE9FD5503294B107DD5FCBB2D85A41B6E571FFD0FF53D3D7890D1A6B858E966F": "ac1103_lev_title_wht",
    "4B3FC5148D2AE58220E1C7FDFA19E730A433EDAD00E7104E743B498F581DA6F7": "ac1103_lev_title_red",
    "03270D6F81FB737A1F2B018765DA882B3E0ECA6F7986377A3ADBB5742EC54572": "ac8040_shouri_EF_small",
    "C1205CCE1B432BE1AD575C8DF4ED74D3C2BC84979240D91254B3A3C13560C7AA": "ac8040_shouri_EF_small_LP",
    "B20115E1ECECD03331C0DEC111C3517AF4B3413E1529A5A506FC06334CC36D25": "ac1103_3off_c012_win_rogo",
    "884797720190B1F43AB49BA62F39A227156A8A7010C812C4EAA5577BF96C3CC3": "ac1103_3off_c012_win_rogo_LP",
    "9C842F605E3A5CC06ADCABE02854D7BF629C1A1522993C646F065C294D880E4C": "ac1104_lev_title_wht",
    "AF7255D4E0F6D3CB5B8F0E471DFB4AE4DC067793B63C2F8026ACA9AEFACEA922": "ac1104_lev_title_red",
    "4454B9C4A2CB679116DEF811930490CD250EC484E49C425E5FF77081B4D1B55B": "ac1104_lev_c009",
    "23F44D314FC41D82BBC8A7B0DF6EA5442AFD02E0E433EE875B80A92CACE89F78": "ac1104_lev_c009_LP",
    "8D53CE47947357812F27948D8CAD687DEEA1A79F724AC28BC239D3C4249408F4": "ac1104_3off_c015_win_rogo",
    "17430056C71B2992D493F58CE7BBFC23451617388CF1F5E7BFD34C380BBF083F": "ac1104_3off_c015_win_rogo_LP",
    "32F6A050BE425C5586C80538679C812853FFEA6472A4B84EA5DCD5F30616AF4F": "ac7205_news_waku_blue_lp",
    "3F9C5E7EBD9C991A828A0EAF76BE4FA77DF0F94D44AB4F8BAD0FAAD4F3140FAD": "ac7205_news_waku_red_lp",
}


# v457/v460: both siblings are opaque, neither uses SCREEN. The old
# loop_background plan also keeps the character past its finite key. A
# blend-only edit cannot resolve the actual draw order or the scene exit.
ATTACK_HOLD = "HOLD_AC5102_SIBLING_ORDER"
ATTACK_EVENTS = frozenset(
    "ac5102_"+suffix for suffix in
    "003 026 029 052 055 078 081 104 107 130 133 156 159 182 185 208 211 234 237 260".split()
)
ATTACK_BACKGROUNDS = {
    "20778FDCF3316076A92D55BDDDE0547158564CD1F5FC12CB43A5600D304E1A69": "ac5102_3on_01_uwa_ef_bg_lp",
    "49501AB04C563787F9A3C1111613FA61BC46A0667280C46D58972D6D5005DB77": "ac5102_3on_02_uwa_ef_bg_lp",
    "BB088F51729DDA4B26F861249595616B18AFBCCFD39A28D91516D12B88B05B9E": "ac5102_3on_03_uwa_ef_bg_lp",
    "0BB9587F80FA5A877EC6BB4F13552083675CDF65A9113EA41CDC048D4F9804E4": "ac5102_3on_04_uwa_ef_bg_lp",
    "30BCE4B17F380D41EEA9503C3528EA836364950FA88FF0A3104225229AC735FA": "ac5102_3on_05_uwa_ef_bg_lp",
    "3963A630031190CB4F38C2F955B76F599DD60DBFDA085E42ACF295CA41D05093": "ac5102_3on_06_uwa_ef_bg_lp",
    "665FF47DBFD4FAC133058F4189DDFED739B935DB4F5BBE3318B22B7B3CA3E8AD": "ac5102_3on_07_uwa_ef_bg_lp",
    "6302A6542324BCF37059CB50E134D6EE1907C3A92D696AEFD9F45D980DF0A3A7": "ac5102_3on_08_uwa_ef_bg_lp",
    "312A6A9363E37082D89A7795B8B2925BED3518A0FAE538C930765112AD4FFBBF": "ac5102_3on_09_uwa_ef_bg_lp",
    "3E8D51001DB004E36FAC111122659E36847C1E296C8BEAED6FB31441D5520278": "ac5102_3on_10_uwa_ef_bg_lp",
}


def unresolved_attack_layers(event: str, plan: dict | None, clips: list) -> bool:
    """Reject affected event renders, not raw source inventory or independent material use."""
    plan = plan if isinstance(plan, dict) else {}
    if any(str(k).strip().lower() in ATTACK_EVENTS for k in (event, plan.get("event"))):
        return True

    def stem(row):
        return str(row.get("dgm_name", "")).strip().lower().removesuffix(".dgm")

    overlays = {stem(row) for row in plan.get("clips") or [] if isinstance(row, dict)
                and row.get("role") in ("screen_overlay", "loop_screen_overlay")}
    return bool(overlays.intersection(ATTACK_BACKGROUNDS.values())) or any(
        isinstance(row, dict) and stem(row) in overlays and
        str(row.get("source_sha256", "")).strip().upper() in ATTACK_BACKGROUNDS
        for row in clips
    )


def reject_legacy_screen_inputs(manifest: dict[str, Any]) -> None:
    plan = manifest.get("composition_plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("clips"), list):
        return
    overlays = {row.get("dgm_name") for row in plan["clips"] if isinstance(row, dict)
                and row.get("role") in ("screen_overlay", "loop_screen_overlay")}
    for clip in manifest.get("clips") or []:
        if not isinstance(clip, dict) or clip.get("dgm_name") not in overlays:
            continue
        source = LEGACY_SCREEN_INPUTS.get(str(clip.get("source_sha256", "")).strip().upper())
        if source:
            raise RuntimeError(f"{source}: HOLD_LEGACY_SCREEN (v351); state 1 requires "
                               "the original source and alpha, not a screen overlay")


def require_resolved_movie_clock(manifest: dict[str, Any]) -> None:
    """Production only. Old metadata stays readable for negative controls."""
    event = str(manifest.get("event", "")).strip().lower()
    if unresolved_attack_layers(event, manifest.get("composition_plan"), manifest.get("clips") or []):
        raise RuntimeError(f"{event}: {ATTACK_HOLD} (v460); require sibling order, finite keys and exit evidence")
    if event == REVIVAL_EVENT:
        raise RuntimeError(REVIVAL_HOLD)
    # v350: former request 229 was stripped from the mix, not from
    # the chapter clock. Neither a shorter endpoint nor padding is implied.
    if event in EXCLUDED_MUSIC_TAILS:
        ms = EXCLUDED_MUSIC_TAILS[event]
        evidence = manifest.get("timing_repair_provenance", {})
        if (not isinstance(evidence, dict)
                or evidence.get("render_frame_count_preserved_after_bgm_exclusion") or (
                str(manifest.get("timeline_content_end_ms")) == str(ms)
                and str(manifest.get("render_frame_count")) == str((ms*30+999)//1000))):
            raise RuntimeError(f"{event}: {TAIL_HOLD} (v350), req229 ended at {ms}ms")
    for row in manifest.get("clips") or []:
        if not isinstance(row, dict):
            continue
        if (str(row.get("dgm_name", "")).lower().removesuffix(".dgm") == REVIVAL_CLIP.lower()
                or str(row.get("source_sha256", "")).strip().upper() == REVIVAL_SHA256):
            raise RuntimeError(REVIVAL_HOLD)
    reject_legacy_screen_inputs(manifest)
    plan = manifest.get("composition_plan")
    for identity in (event, plan.get("event") if isinstance(plan, dict) else ""):
        code = str(identity).strip().lower()
        if code in PHASE_EVENTS:
            raise RuntimeError(f"{code}: {PHASE_HOLD} (v574-v576); resolve base phase and cut exit first")


def composition_contract_projection(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return the exact visual-composition projection bound by production QA."""

    if not isinstance(manifest, dict):
        raise RuntimeError("event manifest must be a JSON object")
    projection = {
        "schema": COMPOSITION_CONTRACT_SCHEMA,
        "event": copy.deepcopy(manifest.get("event")),
        "native_dimensions": copy.deepcopy(manifest.get("native_dimensions")),
        "native_frame_rate": copy.deepcopy(manifest.get("native_frame_rate")),
        "video_duration_ms": copy.deepcopy(manifest.get("video_duration_ms")),
        "timeline_content_end_ms": copy.deepcopy(
            manifest.get("timeline_content_end_ms")
        ),
        "raw_render_duration_ms": copy.deepcopy(
            manifest.get("raw_render_duration_ms")
        ),
        "render_frame_count": copy.deepcopy(manifest.get("render_frame_count")),
        "render_duration_ms": copy.deepcopy(manifest.get("render_duration_ms")),
        "render_duration_quantization": copy.deepcopy(
            manifest.get("render_duration_quantization")
        ),
        "video_extension_policy": copy.deepcopy(
            manifest.get("video_extension_policy")
        ),
        "video_composition_model": copy.deepcopy(
            manifest.get("video_composition_model")
        ),
        "composition_plan": copy.deepcopy(manifest.get("composition_plan")),
        "clips": copy.deepcopy(manifest.get("clips")),
    }
    # Do not reuse pre-fix framesync renders under the same composition hash.
    plan = projection["composition_plan"]
    if (projection["video_composition_model"] == "timed_full_frame_layers"
            and isinstance(plan, dict) and isinstance(plan.get("clips"), list)
            and any(isinstance(c, dict) and c.get("role") in {"screen_overlay", "loop_screen_overlay"}
                    for c in plan["clips"])):
        projection["layer_clock"] = "native_cfr_integer_pts_half_open_v1"
    return projection


def composition_contract_sha256(manifest: dict[str, Any]) -> str:
    projection = composition_contract_projection(manifest)
    encoded = json.dumps(
        projection,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest().upper()


def presentation_sample_count(
    manifest: dict[str, Any], *, sample_rate: int = 48000
) -> int:
    """Return the audio samples needed to cover the exact CFR video tail."""

    if sample_rate <= 0:
        raise RuntimeError("sample_rate must be positive")
    quantization = manifest.get("render_duration_quantization")
    if not isinstance(quantization, dict) or not quantization:
        try:
            duration_ms = int(manifest["render_duration_ms"])
        except (KeyError, TypeError, ValueError) as error:
            raise RuntimeError("event manifest lacks render_duration_ms") from error
        if duration_ms <= 0 or (duration_ms * sample_rate) % 1000:
            raise RuntimeError(
                "legacy render_duration_ms is not exactly representable at the "
                "audio sample rate"
            )
        return duration_ms * sample_rate // 1000

    try:
        rate = Fraction(str(quantization["frame_rate"]))
        manifest_rate = Fraction(str(manifest["native_frame_rate"]))
        frame_count = int(quantization["frame_count"])
        declared_frame_count = int(manifest["render_frame_count"])
        content_end_ms = int(quantization["content_end_ms"])
        duration_ms = int(quantization["duration_ms"])
        declared_duration_ms = int(manifest["render_duration_ms"])
        exact_numerator = int(quantization["exact_duration_ms_numerator"])
        exact_denominator = int(quantization["exact_duration_ms_denominator"])
        declared_sample_rate = int(quantization["audio_sample_rate"])
        declared_sample_count = int(quantization["audio_sample_count"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        raise RuntimeError("render duration quantization is incomplete") from error
    if rate <= 0 or rate != manifest_rate:
        raise RuntimeError("render duration quantization frame rate mismatch")
    if frame_count <= 0 or frame_count != declared_frame_count:
        raise RuntimeError("render duration quantization frame count mismatch")
    exact_duration_ms = Fraction(frame_count * 1000, 1) / rate
    if exact_duration_ms != Fraction(exact_numerator, exact_denominator):
        raise RuntimeError("render duration quantization exact duration mismatch")
    if duration_ms != int(round(exact_duration_ms)) or duration_ms != declared_duration_ms:
        raise RuntimeError("render duration quantization rounded duration mismatch")
    if Fraction(content_end_ms, 1) > exact_duration_ms:
        raise RuntimeError("render duration quantization trims the content tail")
    expected_samples = math.ceil(Fraction(frame_count * sample_rate, 1) / rate)
    if declared_sample_rate != sample_rate or declared_sample_count != expected_samples:
        raise RuntimeError("render duration quantization audio sample count mismatch")
    return expected_samples
