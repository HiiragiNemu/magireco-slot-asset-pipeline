"""Read-only integrity checks for superseded v150/v137r1/v143r1 inputs.

The archived verdict is part of the evidence, not a current release decision.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .composition_contract import PHASE_EVENTS, PHASE_HOLD

# Production receipt, edition manifest, then automated QA; the first binds
# all three media digests. Never substitute a later file of the same length.
ARCHIVES = {
    "ac7205": (
        "1D208B927773FC4390E2F246DD5DBC4E668BDE296FCE585441F19E3DC0BA6F98",
        "A5C88AC07A10F0F5AAAAE6C73C63BF8CA211825C29BE72647682CC7897A39C80",
        "A6C919093BE9AE031C5469A7CE5A616F120C32618024D8346613F7EE3FEF0701",
    ),
    "ac7206": (
        "80BF50DAF15F33E90C8EC8B26676D5A82CC6B4503835B939E5EE6DA8D2A18D9E",
        "ABDCA6C40F4BD828AE9AC8AC026564AEEDD165FBEEA99B0169C366DE21972614",
        "C1B95CC2028E3AE5F3DA7F85B66A937D47B51F1105F16C70505117FDDC31A3E8",
    ),
    "ac7210": (
        "B657012DEF5D0BA57A1D2C5AFD8C4D2FE238775B9BE965FB55AC1CD2C1AF59EC",
        "8C0B24D04EFF4428D6E44871FA542DABE899A020A99E11EF6C2223B3AC579604",
        "21ADCC3D28969862F04EA435DF88B78F8A6FA35D29517FE87BAF9AF81CC124C2",
    ),
}
STATUS = "TECHNICAL_CHECK_ONLY_" + PHASE_HOLD


def reject_legacy_build(order, error):
    conflicts = sorted(PHASE_EVENTS.intersection(order))
    if conflicts:
        raise error(f"{PHASE_HOLD}: {', '.join(conflicts)}; archive verification only")


def archive_receipt(folder: Path, code: str, media: list[dict]) -> dict:
    paths = (folder.parent / "PRODUCTION_VERIFICATION.json",
             folder / "manifests" / "family_editions_manifest.json",
             folder / "qa" / "automated_qa.json")
    blobs = [p.read_bytes() for p in paths]
    actual = tuple(hashlib.sha256(data).hexdigest().upper() for data in blobs)
    if actual != ARCHIVES[code]:
        raise ValueError(f"{code}: historical evidence changed")
    old = json.loads(blobs[0])["media"]
    fields = ("edition", "sha256", "frame_count", "width", "height", "frame_rate",
              "video_codec", "audio_codec", "audio_sample_rate", "audio_channels")
    if ([row["edition"] for row in media] != ["none", "ja", "zh"]
            or len(old) != len(media)
            or any(row[k] != prev[k] for row, prev in zip(media, old) for k in fields)):
        raise ValueError(f"{code}: media not bound to archived receipt")
    return {
        "status": STATUS, "family": code, "archive_sha256": actual[0], "media": media,
        "render_allowed": False, "human_approved": False, "upload": False,
    }
