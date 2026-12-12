"""Read-only Slot display check on the assigned MuMu 3 ADB transport.

Android input uses the logical display. Capture needs its physical DisplayDevice
id, *not* the virtual screen label or the logical number. No desktop control,
auto-start, foreground changes, persistent device files or user input.
"""
import argparse
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess

from PIL import Image

from .audit_final_media_history import check, sha


SERIAL = "127.0.0.1:16480"
PKG = "com.universal777.magireco"


def binding(windows, displays, surface, pid):
    check(pid.isdigit() and int(pid) > 0, "expected one known game PID")
    blocks = re.split(r"(?m)^\s*Display: mDisplayId=(\d+)\b", windows)
    ids = [int(i) for i, b in zip(blocks[1::2], blocks[2::2], strict=True)
           if re.search(r"mCurrentFocus=Window\{[^\n]* u0 "+re.escape(PKG)+r"/(?:"
                        +re.escape(PKG)+r")?\.SlotMainActivity\}", b)]
    focused = re.findall(r"(?m)^[ \t]*mCurrentFocus=Window\{[^\n]+", windows)
    check(len(ids) == len(focused) == 1, "expected one focused Slot activity")
    logical, = ids
    # Match the adjacent pair, not the next device in a different display block.
    matches = re.findall(r"(?m)^[ \t]*mDisplayId="+str(logical)+r"[ \t]*\r?\n[ \t]*"
                         r"mPrimaryDisplayDevice=(mumuscreen\d+)\(local:(\d+)\)", displays)
    check(len(matches) == 1, "no unique MuMu display pair")
    name, physical = matches[0]
    check(not re.search(r"mPrimaryDisplayDevice="+name+r"\(local:(?!"+physical+r"\))", displays),
          "screen name is ambiguous")
    check(len(re.findall(r'(?m)^Display '+physical+r' \(HWC display \d+\): [^\n]*displayName="'
                         +name+'"', surface)) == 1, "SurfaceFlinger disagrees")
    return dict(serial=SERIAL, package=PKG, logical=logical, screen=name, physical=physical, pid=int(pid))


def adb(*args):
    return subprocess.check_output(["adb", "-s", SERIAL, *args], timeout=15)


def state():
    def shell(*args):
        return adb("shell", *args).decode("utf-8", errors="replace")
    activity = shell("dumpsys", "activity", "activities")
    check(re.search(r"(?m)^[ \t]*ResumedActivity: ActivityRecord\{[^\n]* u0 "
                    +re.escape(PKG)+r"/\.SlotMainActivity\b", activity), "another app is active")
    return binding(shell("dumpsys", "window", "displays"), shell("dumpsys", "display"),
                   shell("dumpsys", "SurfaceFlinger", "--display-id"), shell("pidof", PKG).strip())


def observe():
    before = state()
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    image = adb("exec-out", "screencap", "-p", "-d", before["physical"])
    check(state() == before, "display changed during screencap")
    with Image.open(BytesIO(image)) as frame:
        extrema = frame.convert("RGB").getextrema()
        check(any(a != b for a, b in extrema), "uniform screenshot; no input allowed")
        resolution = list(frame.size)
    video = adb("exec-out", "screenrecord", "--display-id", before["physical"], "--size", "540x960",
                "--time-limit", "2", "--output-format=h264", "-")
    check(state() == before, "display changed during stream")
    raw = subprocess.run(["ffprobe", "-v", "error", "-f", "h264", "-count_frames", "-show_entries",
                          "stream=width,height,codec_name,nb_read_frames", "-of", "json", "-i", "pipe:"],
                         input=video, capture_output=True, timeout=15, check=True)
    stream, = json.loads(raw.stdout)["streams"]
    check(not raw.stderr and stream["codec_name"] == "h264" and
          (stream["width"], stream["height"]) == (540, 960) and int(stream["nb_read_frames"]) > 1,
          "undecodable diagnostic stream")
    return dict(**before, start=now, screen_size=resolution, rgb_range=extrema, png_sha256=sha(image),
                h264_sha256=sha(video), h264_bytes=len(video), stream=stream, duration_requested_s=2,
                raw_capture_retained=False, inputs_sent=0, production_allowed=False,
                scope="Transport only. Not a game timeline, audio observation, native video or human approval.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    if args.receipt:
        check(args.receipt.suffix == ".json" and not args.receipt.exists(), "use a new receipt")
    data = (json.dumps(observe(), sort_keys=True, indent=2)+"\n").encode()
    if args.receipt:
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        with args.receipt.open("xb") as f:
            f.write(data)
        check(args.receipt.read_bytes() == data, "receipt changed")
    print(data.decode(), sha(data))


if __name__ == "__main__":
    main()
