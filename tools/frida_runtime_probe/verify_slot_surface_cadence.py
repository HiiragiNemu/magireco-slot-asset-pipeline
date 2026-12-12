"""Observe only the focused Slot SurfaceView on MuMu 3. No input, resets or timing edits."""
import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
import re
from statistics import median

from . import report_final_media_history as history
from . import verify_slot_adb_display as device
from .audit_final_media_history import check, sha

PKG = device.PKG


def surface(lines):
    candidates = re.findall(r"(?m)^RequestedLayerState\{([a-f0-9]+ SurfaceView\[" +
        re.escape(PKG+"/"+PKG+".SlotMainActivity") + r"\]\(BLAST\)#\d+) parentId=\d+\}\s*$", lines)
    check(len(candidates) == 1, "not one Slot surface")
    return candidates[0]


def cadence(data):
    head, *body = data.strip().splitlines()
    period = int(head)
    check(0 < period < 100000000 and 1 < len(body) <= 128, "unexpected compositor sample")
    rows = [tuple(map(int, s.split())) for s in body]
    check(all(len(r) == 3 for r in rows), "bad latency row")
    presented = [r[1] for r in rows if 0 < r[1] < 2**63-1]
    delta = [b-a for a, b in zip(presented, presented[1:])]
    check(len(delta) >= 30 and min(delta) > 0, "missing or reordered presentation")
    return dict(vsync_period_ns=period, present_ns=presented, ignored=len(rows)-len(presented),
                median_interval_ms=round(median(delta)/1e6, 4),
                mean_surface_hz=round(1e9*len(delta)/sum(delta), 3),
                intervals_by_nearest_vsync=dict(sorted(Counter(round(x/period) for x in delta).items())))


def observe():
    def name():
        return surface(device.adb("shell", "dumpsys", "SurfaceFlinger", "--list").decode(errors="replace"))
    before = device.state()
    layer = name()
    data = device.adb("shell", "dumpsys SurfaceFlinger --latency '"+layer+"'")
    check(layer == name() and device.state() == before, "Slot binding changed")
    return dict(observed=datetime.now().astimezone().isoformat(timespec="seconds"),
                device=before, surface=layer, raw_sha256=sha(data), **cadence(data.decode("ascii")),
                inputs_sent=0, clock_replacement_allowed=False,
                scope="SurfaceFlinger presentation events, not distinct movie frames or evidence of audio start.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    dest = parser.parse_args().receipt
    check(not dest.exists() and dest.suffix == ".json", "new receipt required")
    sample = observe()
    dest.parent.mkdir(parents=True, exist_ok=True)
    blob = history.json_bytes(sample)
    history.save(dest.parent, {dest.name: blob})
    print(sha(blob), len(sample.pop("present_ns")), sample)
