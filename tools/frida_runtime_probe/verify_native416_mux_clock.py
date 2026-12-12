"""Prove lossless timestamp correction in disposable scratch, with no replacement of reviewed files."""
import json
from fractions import Fraction
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import audit_native416_picture_pts as pts
from . import repair_ac1102_voice_captions as cap
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_mux_clock_trial_v332_20261213"
CLOCKS = "5B20965380F18199849462A148B42174ABA326DBDE63F66928502FD13FF910D3"


def options(row):
    check(row["time_base"] == "1/15360" and row["ticks_per_frame"] == "512"
          and 0 < float(row["peak_abs_ms"]) < 1 and row["exact"] == "False", "out of trial scope")
    filter_args = []
    if int(row["shifted_frames"]):
        check(row["edition"] == "none" and row["family"] in ("ac7205", "ac1103", "ac1102", "ac7210"),
              "not a verified chapter phase jump")
        # Preserve decode / presentation order differences; never assign PTS by packet number.
        filter_args = ["-bsf:v", "setts=pts=round(PTS/512)*512:dts=round(DTS/512)*512:duration=512"]
    return [*filter_args, "-video_track_timescale", "15360", "-movie_timescale", "48000", "-movflags", "+faststart"]


def semantic_structure(meta):
    # QuickTime chapter track uses the movie timescale. Retain exact rational
    # start/end instants and title order, not the raw tick counts.
    streams = []
    for s in meta["streams"]:
        if s["codec_type"] != "data":
            streams.append(s)
        else:
            streams.append(dict(codec=s["codec_name"], start=str(s["start_pts"]*Fraction(s["time_base"]))))
    chapters = [dict(tags=c["tags"], start=str(c["start"]*Fraction(c["time_base"])),
                     end=str(c["end"]*Fraction(c["time_base"]))) for c in meta["chapters"]]
    return dict(streams=streams, chapters=chapters)


def structure(path):
    meta = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "stream=codec_name,codec_type,start_pts,time_base:chapter=start,end,time_base:chapter_tags=title",
        "-of", "json", path]))
    v, a, *rest = meta["streams"]
    check(v["codec_name"] == "h264" and a["codec_name"] == "aac" and v["start_pts"] == a["start_pts"] == 0
          and a["time_base"] == "1/48000" and all(t["codec_type"] == "data" for t in rest), "stream mismatch")
    return semantic_structure(meta)


def compare(row, before, tmp):
    frames = int(row["frames"])
    meta = structure(before)
    args = options(row)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-i", before, "-map", "0:v:0",
                    "-map", "0:a:0", "-map_chapters", "0", "-c", "copy", *args, tmp], check=True)
    check(structure(tmp) == meta, "changed chapter or track structure")
    digests = {}
    for name, kind in [("h264", "v:0"), ("aac", "a:0")]:
        digests[name] = cap.stream_sha(before, kind)
        check(digests[name] == cap.stream_sha(tmp, kind), "payload changed")
    fixed, jumps = pts.probe(tmp, frames)
    old_audio, audio = cap.packets(before, frames), cap.packets(tmp, frames)
    check(fixed["exact"] and not jumps and fixed["average_rate"] == "30/1"
          and cap.clean(old_audio) and cap.clean(audio) and audio["end_error_samples"] == 0
          and audio["packets"] == old_audio["packets"], "clock trial failed")
    return dict(family=row["family"], edition=row["edition"], source_sha256=row["sha256"],
                corrected_grid_sha256=fixed["pts_sha256"], frames=frames, chapters=len(meta["chapters"]),
                chapter_metadata_sha256=sha(history.json_bytes(meta["chapters"])), **digests,
                initial_audio_end_samples=old_audio["end_error_samples"], audio_end_samples=0,
                video_end_ticks=fixed["end_ticks"], args=" ".join(args))


def audit(root):
    pins, trials = {}, []
    rows = pinned(pins, root/pts.OUT/"CLOCKS.csv", CLOCKS)
    for x in rows:
        if x["exact"] == "True":
            continue
        path = Path(x["path"])
        history.link(pins, path, x["sha256"])
        # One file at a time, no duplicate library or long-lived intermediates.
        with TemporaryDirectory(prefix=".mux_trial_", dir=root) as scratch:
            trials.append(compare(x, path, Path(scratch)/"trial.mp4"))
    check(len(trials) == 14 and sum("-bsf:v" in t["args"] for t in trials) == 4, "trial coverage")
    summary = dict(media=len(trials), corrected_pts=4, duration_only=10,
                   frames=sum(t["frames"] for t in trials), chapters=sum(t["chapters"] for t in trials),
                   equal_h264_and_aac=len(trials), replacement_count=0, retained_mp4=0, human_approval=False,
                   scope="Temporary mux trial. No presentation or baked caption changes claimed.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "TRIALS.csv": history.csv_bytes(trials)}


if __name__ == "__main__":
    pts.cv.secondary.run_cli(__doc__, OUT, audit)
