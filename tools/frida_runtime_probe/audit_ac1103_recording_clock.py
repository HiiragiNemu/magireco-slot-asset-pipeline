"""Check the Android metadata timebase, not an inferred loudspeaker clock."""
import argparse
from pathlib import Path
import struct
import subprocess

import numpy as np

from . import audit_ac1103_device_comparison as device
from .audit_final_media_history import check, sha

history = device.history
OUT = "native416_ac1103_recording_clock_v355_20261213"
V354 = "A72C747EE24E3DD44249FCF0D8DFCEBAD2036055A8EAE1C39671FF2DBB2844C8"
META = {
    device.WIN: "3D9AB3FF4C44BD107B99379BD6DBE2AF1FCB4629FCE903D8C7F0FC052D1B2A4C",
    device.REVIVE: "0BCD5393D8474140F5551383751E0D56F2D6C1AC2214265ACD781F8A825CBC95",
}
MAGIC = b"#VV1NSC0PET1ME!#"


def correlate(raw, ticks):
    check(len(ticks) > 1 and len(raw) == 20+len(ticks)*8 and raw[:16] == MAGIC
          and struct.unpack_from("<I", raw, 16)[0] == len(ticks), "metadata header/count")
    times = np.frombuffer(raw, "<i8", offset=20)
    check(0 < times[0] < 10**15 and ticks[0] == 0 and (times > 0).all() and (ticks >= 0).all()
          and (np.diff(times) > 0).all() and (np.diff(ticks) > 0).all()
          and times[-1]-times[0] < 10**9 and ticks[-1] < 90_000_000, "clock discontinuity")
    # (1 us) x 9 = (1/90000 s) x 100. Keep integer precision throughout.
    errors = (times-times[0])*9-ticks*100
    check(max(abs(errors)) < 9*400, "metadata/PTS disagreement")
    return times, errors


def relative_calls(rows, names):
    """Within-run differences cancel the unknown origin; no audio shift follows."""
    check(all(x["bus"] in ("VOICE", "SE") and x["apply_shift"] == "False" and
              int(x["delta_samples"]) == 48*int(x["observed_play_ms"])-int(x["local_edit_sample"])
              for x in rows), "invalid edit clock")
    items = {x["request"]: x for x in rows}
    check(len(items) == len(rows) and len(names) == len(set(names)) and set(names) <= items.keys()
          and all(items[k]["bus"] == "SE" for k in names), "missing or ambiguous reference")
    result = []
    for name in names:
        base = items[name]
        for x in rows:
            if x["bus"] != "VOICE":
                continue
            start, first, play = [int(x[k]) for k in ("host_load_ms", "first_callback_ms", "observed_play_ms")]
            check(start <= first <= play and x["event"] == base["event"], "inconsistent host reference")
            measured = (play-int(base["observed_play_ms"]))*48
            plan = int(x["local_edit_sample"])-int(base["local_edit_sample"])
            result.append(dict(event=x["event"], reference=name, voice=x["request"],
                               load_to_callback_ms=first-start, callback_to_call_ms=play-first,
                               observed_interval_samples=measured, edit_interval_samples=plan,
                               difference_samples=measured-plan, apply_shift=False))
    return result


def audit(root):
    pins = {}
    summary, calls, hosts = device.geo.readback(root, pins, device.OUT, V354,
                                               ["SUMMARY.json", "SOUND_CLOCKS.csv", "HOSTS.csv"])
    check(not summary["observed_audio_stream"] and not summary["automatic_retime"], "wrong trace baseline")
    folder = root/device.lookup.CAPTURE
    paths = {device.WIN: folder.parent/"ac1103_006_runtime.mp4",
             device.REVIVE: folder/(folder.name+"__screen.mp4")}
    samples, deltas, records = [], [], []
    for event, path in paths.items():
        log, ticks, screen = device.capture_pair(root, pins, event)
        anchor = summary["anchors"][event]
        check(sha(ticks) == anchor["ticks"] and sha(screen) == anchor["luma"], "anchor replay")
        raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path,
                                       "-map", "0:1", "-c", "copy", "-f", "data", "-"])
        check(sha(raw) == META[event], "changed metadata")
        times, errors = correlate(raw, ticks)
        context = [x for x in log if x.get("forced_event_label") == event]
        start, = [x["unix_ms"] for x in context if x["kind"] == "forced_event_context_started"]
        check(all(x["unix_ms"]-start == x["forced_event_relative_ms"] for x in context), "log time drift")
        offset = start*1000-int(times[0])-round(anchor["median_intercept_ms"]*1000)
        records.append(dict(event=event, frame_count=len(times), first_timestamp_us=int(times[0]),
                            metadata_sha256=sha(raw), worst_error_us=round(int(max(abs(errors)))/9, 3),
                            visual_anchor_p95_ms=anchor["p95_ms"], conditional_offset_us=offset,
                            context_unix_ms=start, measured_clock_pair=False))
        samples.extend(dict(event=event, frame=i, pts90k=int(t), timestamp_us=int(u), error_ninth_us=int(d))
                       for i, (t, u, d) in enumerate(zip(ticks, times, errors, strict=True)))
        local = [x for x in calls if x["event"] == event and x["bus"] != "BGM"]
        for x in local:
            if x["bus"] == "VOICE":
                host, = [h for h in hosts if h["event"] == event and h["host"] == x["host"]]
                check(host["load_ms"] == x["host_load_ms"] and int(host["second_make_ms"]) <=
                      int(x["first_callback_ms"]), "unbound voice")
        deltas.extend(relative_calls(local, ["1082", "1037"] if event == device.WIN else ["1086"]))
    gap, = {int(b["difference_samples"])-int(a["difference_samples"])
            for a, b in (deltas[:2], deltas[2:4])}
    check(len(deltas) == 9 and all(x["difference_samples"] == 0 for x in deltas[4:]) and
          [(x["reference"], x["voice"]) for x in deltas[:4]] ==
          [(k, v) for k in ("1082", "1037") for v in ("3542", "3543")], "wrong dialogue coverage")
    report = dict(captures=records, total_frames=len(samples), win_voice_interval_difference_samples=gap,
                  conditional_offset_difference_us=records[1]["conditional_offset_us"]-records[0]["conditional_offset_us"],
                  audio_recorded=False, unix_origin_proven=False, automatic_retime=False, release_changed=False)
    data = {"SUMMARY.json": history.json_bytes(report), "FRAMES.csv": history.csv_bytes(samples),
            "RELATIVE_CALLS.csv": history.csv_bytes(deltas), "INPUTS.json": history.json_bytes(pins)}
    data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    proof = audit(args.root)
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, proof)
        check(all((folder/name).read_bytes() == data for name, data in proof.items()), "receipt mismatch")
    print(proof["SUMMARY.json"].decode(), sha(proof["SHA256SUMS.txt"]))
