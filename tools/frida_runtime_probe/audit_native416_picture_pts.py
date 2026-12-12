"""Audit every v21 review file's H.264 presentation timestamps, not just nominal frame rate."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess

from . import audit_native416_continuation_coverage as cv
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_picture_pts_v331_20261213"


def measure(track, packets, frames):
    clock = Fraction(track["time_base"])
    check(clock > 0 and frames == len(packets) == int(track["nb_frames"]) and frames > 0, "scope mismatch")
    check(track["codec_name"] == "h264" and [track["width"], track["height"]] == [416, 232]
          and track["r_frame_rate"] == "30/1", "not the native 416 selection")
    # MP4 packets arrive in DTS order, not display order when B-frames are present.
    dts = [int(x["dts"]) for x in packets]
    check(all(a < b for a, b in zip(dts, dts[1:])), "nonmonotone DTS")
    pts = sorted(int(x["pts"]) for x in packets)
    check(pts[0] == 0 and len(set(pts)) == frames, "ambiguous display grid")
    step = 1/(30*clock)
    check(step.denominator == 1, "non-integral tick grid")
    step = int(step)
    diff = [p-i*step for i, p in enumerate(pts)]
    end = int(track["duration_ts"])-frames*step
    jumps = [dict(frame=i, from_ticks=a, to_ticks=b) for i, (a, b) in enumerate(zip(diff, diff[1:]), 1)
             if a != b]
    maximum = max(abs(min(diff)), abs(max(diff)), abs(end))
    return dict(frames=frames, time_base=str(clock), nominal_rate=track["r_frame_rate"],
                average_rate=track["avg_frame_rate"], ticks_per_frame=step, min_ticks=min(diff),
                max_ticks=max(diff), end_ticks=end, peak_abs_ms=round(float(1000*clock*maximum), 7),
                shifted_frames=sum(bool(x) for x in diff), phase_changes=len(jumps),
                exact=not maximum, pts_sha256=sha(history.json_bytes(pts))), jumps


def probe(path, frames):
    blob = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=codec_name,width,height,avg_frame_rate,r_frame_rate,time_base,nb_frames,duration_ts:"
        "packet=pts,dts", "-of", "json", path])
    content = json.loads(blob)
    track, = content["streams"]
    return measure(track, content["packets"], frames)


def audit(root):
    base = root/"manual_review_native416_authoritative_longforms"
    release = base/"releases"/cv.fx.RELEASE
    check((base/"CURRENT_REVIEW").samefile(release), "wrong baseline")
    pins, rows, changes = {}, [], []
    index = pinned(pins, release/"HUMAN_REVIEW_INDEX.json", cv.v21.INDEX)
    groups = defaultdict(list)
    for item in index:
        f = item["family"]
        src, current = Path(item["source_file"]), Path(item["review_file"])
        check(f not in history.HOLD and f not in ("ac0921", "ac7204") and current.is_relative_to(release)
              and current.samefile(src) and not re.search("superseded|with_bgm|quarantine", str(src), re.I)
              and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and item["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
              and item["audio_profile"] in ("no_bgm", "silent"), "unexpected entry")
        digest = history.link(pins, src, item["sha256"])
        track, jumps = probe(current, item["frame_count"])
        fields = dict(family=f, edition=item["edition"], group=item["review_group_id"])
        rows.append(dict(**fields, **track, path=str(current), sha256=digest))
        changes.extend(dict(**fields, **j) for j in jumps)
        groups[fields["group"]].append(rows[-1])
    check(len(rows) == len({x["sha256"] for x in rows}) == 79 and len(groups) == 35, "population drift")
    summary = dict(groups=len(groups), media=len(rows), frames=sum(x["frames"] for x in rows),
        off_grid_media=sum(not x["exact"] for x in rows),
        shifted_frames=sum(x["shifted_frames"] for x in rows), phase_changes=len(changes),
        peak_abs_ms=max(x["peak_abs_ms"] for x in rows),
        off_grid_families=dict(Counter(x["family"] for x in rows if not x["exact"])),
        mixed_clocks=[k for k, v in groups.items() if len({(x["time_base"], x["pts_sha256"]) for x in v}) > 1],
        human_approval=False, media_replaced=False,
        scope="PTS vs frame n/30 and stream duration only. Not a lip-sync test or a recommendation to retime audio.")
    return {"SUMMARY.json": history.json_bytes(summary), "CLOCKS.csv": history.csv_bytes(rows),
            "INPUTS.json": history.json_bytes(pins), "JUMPS.json": history.json_bytes(changes)}


if __name__ == "__main__":
    cv.secondary.run_cli(__doc__, OUT, audit)
