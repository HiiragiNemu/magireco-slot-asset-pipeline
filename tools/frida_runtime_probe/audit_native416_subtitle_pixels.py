"""Compare actual JA/ZH v21 burns with NONE on an ordinal 30 Hz frame grid.

Presence diagnostics, not OCR. A low-contrast short page is not a missing caption.
"""
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_caption_exits as exits
from . import report_final_media_history as history
from .audit_final_media_history import check
from .audit_native416_shared_endings import pinned
from .repair_ac1101_dual_stream import first_visible

OUT = "native416_caption_pixels_v333_20261213"


def bottom(path, frames):
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path,
        "-an", "-vf", "extractplanes=y,crop=416:78:0:154", "-fps_mode", "passthrough",
        "-pix_fmt", "gray", "-f", "rawvideo", "-"])
    return np.frombuffer(raw, "u1").reshape(frames, 78, 416)


def measure(ref, burn, slots, family, lang):
    check(ref.shape == burn.shape and ref.ndim == 3 and ref.dtype == burn.dtype == np.uint8, "frame shape")
    n = len(ref)
    active = np.zeros(n, dtype=np.int32)
    for sub in slots:
        a, b = (first_visible(sub[k]) for k in ("start_ms", "end_ms"))
        check(0 <= a < b <= n, "unbound page")
        active[a:b] += 1
    # Presence vs absence, not the number of concurrent readable lines.
    flags = active > 0
    edges = set(np.flatnonzero(flags[1:] != flags[:-1])+1)
    counts = np.empty(n, dtype=int)
    peaks = np.empty(n, dtype=int)
    for j in range(0, n, 60):
        d = abs(burn[j:j+60].astype(np.int16)-ref[j:j+60])
        counts[j:j+60] = (d > 55).sum((1, 2))
        peaks[j:j+60] = d.max((1, 2))
    anomalies = []
    for t in np.flatnonzero((flags & (counts < 45)) | (~flags & (counts >= 10))):
        status = "LOW_SIGNAL_REVIEW"
        if t in edges and flags[t] and not counts[t] and t+1 < n and counts[t+1] >= 45:
            status = "ONSET_NO_SIGNAL_ONE_FRAME"
        if t in edges and not flags[t] and counts[t] >= 45 and t+1 < n and counts[t+1] < 10:
            status = "EXIT_RESIDUAL_ONE_FRAME"
        anomalies.append(dict(family=family, edition=lang, frame=int(t), active=int(active[t]),
                              seconds=round(t/30, 6), changed_pixels=int(counts[t]),
                              max_difference=int(peaks[t]), status=status))
    return anomalies


def audit(root):
    pins, rows, items = {}, [], []
    fx = exits.fx
    history.link(pins, fx.PLAN, exits.REVISION)
    for g in fx.read_plan(fx.PLAN)["groups"]:
        f = g["family"]
        if f not in fx.TARGETS:
            continue
        binding = g["evidence"]
        report = pinned(pins, Path(binding["path"]), binding["sha256"])
        fx.validate(g, report)
        active, _ = exits.active_srt(pins, report)
        paths = {}
        for v in g["media"]:
            p = Path(v["path"])
            history.link(pins, p, v["sha256"])
            paths[v["edition"]] = p
        frames = g["media"][0]["frame_count"]
        ref = bottom(paths["none"], frames)
        for lang in ("ja", "zh"):
            diff = measure(ref, bottom(paths[lang], frames), active[lang], f, lang)
            items.append(dict(family=f, lang=lang, frames=frames, pages=len(active[lang]), flagged=len(diff)))
            rows.extend(diff)
    check(len(items) == 14 and sum(i["pages"] for i in items) == 362, "coverage drift")
    keys = Counter((x["family"], x["frame"], x["status"]) for x in rows if x["status"] != "LOW_SIGNAL_REVIEW")
    summary = dict(checked_frames=sum(x["frames"] for x in items), track_count=len(items),
                   by_edition_frame=dict(Counter(x["status"] for x in rows)),
                   shared_edge_flags=sum(v == 2 for v in keys.values()),
                   media_changed=False, approved=False,
                   scope="Existing burns vs nominal SRT frame intervals. No OCR, timing correction or approval. "
                         "Bottom-strip signal alone cannot distinguish missing words or infer motion keys.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "TRACKS.csv": history.csv_bytes(items), "FLAGS.json": history.json_bytes(rows)}


if __name__ == "__main__":
    exits.sec.run_cli(__doc__, OUT, audit)
