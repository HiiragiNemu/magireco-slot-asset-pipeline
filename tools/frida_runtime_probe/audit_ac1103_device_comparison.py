"""Offline comparison to two preserved Slot recordings. No device or release writes.

Use original frame PTS, not nominal capture rate. The two captures have no
audio stream. Trace times are relative to a forced context, not to screen PTS.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import struct
import subprocess

import numpy as np

from . import audit_native416_movie_lookup as lookup
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

geo, dual, history = lookup.geo, lookup.dual, lookup.history
OUT = "native416_ac1103_device_comparison_v354_20261213"
SUMS = "68C758BDEDDFA9F07AC18B0E84BFD4B53481EF371B66B66C05AB4196C1E50677"
WIN, REVIVE = "ac1103_006", "ac1103_013"
CAP = {
    WIN: (1047, "92269C8F83807F5E1B7BBD258F244C8BEABA886D5AC3425FB86A5958A046AC3F"),
    REVIVE: (2127, "DF3AFDB98860D41198B09E91E81B8C86F057250B6AFAEA934BEB05EE5A454461"),
}
LOG = "52E74AF89083A6BC68F23CC97B35E75E854412999C152B4BD1E52D4D1076FE0F"
SUMMARY = "4835CD24A2FFED10162299A57F696D8EE369E57AEA2D37C16B576D1E200DE7B6"
CROP = "crop=432:240:144:388,"


def decode(path, count, capture):
    # setpts is solely a pipe transport to avoid muxer rounding, never the
    # observation clock. Require one returned plane per original picture.
    vf = (CROP if capture else "")+"scale=104:58:flags=area,settb=1/30,setpts=N"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path, "-map", "0:v:0", "-vf", vf,
           "-enc_time_base", "1:30", "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    process = subprocess.run(cmd, capture_output=True, check=True)
    check(not process.stderr and len(process.stdout) == count*104*58, "capture frame count or muxer error")
    return np.frombuffer(process.stdout, "u1").reshape(count, 58, 104)


def read_pts(path, count):
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height,nb_frames,time_base", "-of", "json", path]))
    streams = probe["streams"]
    check(not any(x["codec_type"] == "audio" for x in streams), "unexpected audio stream")
    video, = [s for s in streams if s["codec_type"] == "video"]
    check((video["width"], video["height"], int(video["nb_frames"]), video["time_base"]) ==
          (720, 1280, count, "1/90000"), "wrong recording")
    frames = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "frame=pts", "-of", "json", path]))["frames"]
    values = np.asarray([x["pts"] for x in frames], "<i8")
    check(len(values) == count and values[0] == 0 and (np.diff(values) > 0).all(), "bad PTS")
    return values


def norm(x):
    # Avoid the bottom UI, reels and notification banner on the device.
    values = x[:, 2:45, 2:102].astype("f").reshape(len(x), -1)
    values -= values.mean(axis=1)[:, None]
    return values / np.maximum(.01, np.linalg.norm(values, axis=1))[:, None]


def anchor(ticks, scores, logo):
    # Fit translation only; matched positions near the victory mark and all
    # later positions are deliberately unavailable for estimation.
    peaks = scores.argmax(axis=1)
    gap = [row[j]-max(row[:max(0, j-4)].max(initial=-1), row[j+5:].max(initial=-1))
           for j, row in zip(peaks, scores)]
    keep = (np.asarray(gap) > .02) & (scores.max(axis=1) > .90) & (peaks < logo-5) & (peaks >= 4)
    check(keep.sum() >= 100 and len(set(peaks[keep])) >= 50 and np.ptp(peaks[keep]) > .7*logo,
          "weak pre-logo anchors")
    origin = ticks[keep]/90000-peaks[keep]/30
    t0 = np.median(origin)
    jitter = np.quantile(abs(origin-t0), .95)
    predicted = np.rint((ticks/90000-t0)*30).astype(int)
    check(jitter < .075 and predicted[keep].max() < logo-5, "ambiguous pre-logo clock")
    return predicted, dict(anchors=int(keep.sum()), unique_frames=len(set(peaks[keep])),
                           median_intercept_ms=round(float(t0)*1000, 3), p95_ms=round(float(jitter)*1000, 3),
                           last_fitted_index=int(np.where(keep)[0][-1]))


def compare(event, ticks, screen, new, old, logo):
    check(len(ticks) == len(screen) and len(old) >= len(new) == logo+150, "inconsistent chapter lengths")
    captured = norm(screen)
    scores = captured @ norm(new).T
    previous = captured @ norm(old).T
    flipped = captured @ norm(new[:, :, ::-1]).T
    pred, stats = anchor(ticks, np.maximum(scores, previous[:, :len(new)]), logo)
    records = []
    for region, a, b in [("mark", logo+5, logo+85), ("loop", logo+95, logo+145),
                         ("beyond_edit", logo+155, logo+205)]:
        ids = np.where((pred >= a) & (pred < b))[0]
        check(len(ids) >= 80 and ids.min() > stats["last_fitted_index"], "held-out range unavailable")
        beyond = region == "beyond_edit"
        # A loop-like match after the end is not proof of the exact loop
        # phase. Never extrapolate the edit by the duration of a forced wait.
        win = np.tile(np.arange(logo+90, logo+150), (len(ids), 1)) if beyond else pred[ids, None]+np.arange(-4, 5)
        current = scores[ids[:, None], win].max(axis=1)
        legacy = previous[ids].max(axis=1)
        mirror = flipped[ids].max(axis=1)
        difference = current-legacy
        check(current.min() > .90 and difference.min() > .05 and (current-mirror).min() > .2,
              "new render not supported: "+event+" "+region)
        records.append(dict(event=event, region=region, from_frame=a, to_exclusive=b, n=len(ids),
                            screen_first=int(ids[0]), screen_last=int(ids[-1]), first_pts=int(ticks[ids[0]]),
                            last_pts=int(ticks[ids[-1]]), score=round(float(np.median(current)), 5),
                            old_best=round(float(np.median(legacy)), 5), mirror=round(float(np.median(mirror)), 5),
                            min_advantage=round(float(difference.min()), 5), phase_claim=False))
    return records, dict(**stats, ticks=sha(ticks), luma=sha(screen), screen_frames=len(screen))


def capture_pair(root, pins, event):
    folder = root/lookup.CAPTURE
    if event == WIN:
        path = folder.parent/"ac1103_006_runtime.mp4"
        log = path.with_suffix(".jsonl")
        history.link(pins, log, LOG)
        entries = [json.loads(s).get("message", {}).get("payload", {}) for s in log.read_text("utf-8-sig").splitlines()]
    else:
        path = folder/(folder.name+"__screen.mp4")
        record = pinned(pins, folder/(folder.name+"__summary.json"), SUMMARY)
        check(record["recording"].endswith("\\"+path.name) and path.stat().st_size == record["recording_bytes"]
              and all(record[k+"_exit_code"] == 0 for k in ("screen", "event", "runtime", "pull")), "capture summary")
        entries = lookup.read_log(pins, root, "event")
    count, digest = CAP[event]
    history.link(pins, path, digest)
    return entries, read_pts(path, count), decode(path, count, True)


def host_bytes(root, pins, hosts):
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, geo.duo.abi.GAME)
    packed, _, stems = geo.archives(root, pins, binary)
    result = {}
    for x in hosts:
        if x["event"] not in CAP:
            continue
        k = x["host"]
        a, b = struct.unpack_from("<II", packed["z2d_add"], 4*stems[k])
        raw = packed["z2d"][a:b]
        check(sha(raw) == x["sha256"] and len(raw) >= 256 and x["status"] == "STRUCTURAL_KEY"
              and geo.sc.mv.parse_z2d_header(raw)["filename"] == k+".z2d", "wrong Z2D chunk")
        result[k] = raw[:256]
    return result


def bind_hosts(context, table, headers):
    names, players = {}, {}
    current = pending = None
    for x in context:
        k = x["kind"]
        if k == "forced_direction_load_resource" and x["filename"].endswith(".z2d"):
            current = x["filename"][:-4]
            check(not pending and current in table and current not in names, "unmatched Z2D")
            expected = "2D" if int(table[current]["layers"]) else "cap"
            check(x["resource_root"] == expected, "wrong Z2D resource root")
            names[current] = dict(load_ms=x["forced_event_relative_ms"], results=[])
        elif k == "forced_z2d_make":
            check(current and not pending and bytes.fromhex(x["data_head"]["hex"]) == headers[current],
                  "Z2D prefix differs from bound archive")
            pending = x["player"]
        elif k == "forced_z2d_make_result":
            check(current and pending == x["player"] and x["return_u32"] == 1
                  and players.setdefault(x["player"], current) == current,
                  "unbound player")
            pending = None
            names[current]["results"].append(x["forced_event_relative_ms"])
    check(not pending and names.keys() == table.keys() and len(players) == len(table)
          and all(len(v["results"]) == 2 and v["load_ms"] <= min(v["results"]) for v in names.values()),
          "host coverage")
    return names, players


def clocks(event, log, code, table, cues, sound, headers):
    context = [x for x in log if x.get("forced_event_label") == event]
    start, = [x for x in context if x["kind"] == "forced_event_context_started"]
    request, = [x for x in context if x["kind"] == "scene_request_executed"]
    check(all(x["forced_event_code"] == code and x["forced_event_request_id"] == start["forced_event_request_id"]
              and x["forced_event_relative_ms"] == x["unix_ms"]-start["unix_ms"] for x in context),
          "event clock mismatch")
    check(len({x["thread_id"] for x in context if x["kind"] in
               ("forced_z2d_make", "forced_z2d_make_result", "forced_direction_load_resource", "forced_z2d_sound_callback",
                "forced_sound_play")}) == 1, "ambiguous thread")
    hosts, players = bind_hosts(context, table, headers)
    calls = [x for x in context if x["kind"] == "forced_z2d_sound_callback"]
    plays = [x for x in context if x["kind"] == "forced_sound_play"]
    check(len(plays) == len(sound) == len(cues)+1 and len(calls) == (4 if event == WIN else 10), "sound count")
    records = []
    for play in plays:
        sid = int(re.match(r"^(\d+)[_ ]", play["code_name"])[1])
        src, = [x for x in sound if int(x["sound_id"]) == sid]
        time = play["forced_event_relative_ms"]
        bus = src["volume_bus"]
        callbacks = [x for x in calls if x["callback"]["args"][0]["value_string"] == play["code_name"]]
        first = local = host = parent = ""
        if bus == "VOICE":
            check(callbacks and all(x["callback"]["exec_frame"] == 0 and
                  x["callback"]["function_name"] == "reqSound" for x in callbacks), "unexpected voice source")
            host, = {players[x["player"]] for x in callbacks}
            parent = int(table[host]["start"])
            local = hosts[host]["load_ms"]
            first = callbacks[0]["forced_event_relative_ms"]
            check(local <= min(hosts[host]["results"]) <= max(hosts[host]["results"]) <= first <= time
                  and time-first <= 25 and all(x["forced_event_relative_ms"] > time for x in callbacks[1:]),
                  "callback and play order")
        else:
            check(not callbacks, "unexpected non-dialogue callback")
        if bus == "BGM":
            check(sid == 554 and not any(c["sound_id"] == sid for c in cues), "music included")
            edit = difference = ""
        else:
            cue, = [c for c in cues if c["sound_id"] == sid]
            check(cue["request"] == src["request_id"] and cue["bus"] == bus
                  and cue["sha256"] == src["ogg_sha256"], "wrong audio binding")
            edit = cue["start_sample"]
            difference = time*48-edit
        records.append(dict(event=event, request=src["request_id"], sound_id=sid, bus=bus, host=host,
                            scene_request_ms=request["forced_event_relative_ms"], parent_frame=parent,
                            host_load_ms=local, callback_count=len(callbacks), first_callback_ms=first,
                            observed_play_ms=time, local_edit_sample=edit, delta_samples=difference,
                            apply_shift=False))
    check(len({x["sound_id"] for x in records}) == len(sound)
          and sum(x["callback_count"] for x in records) == len(calls), "unaccounted audio")
    site_rows = [dict(event=event, host=k, chunk_sha256=table[k]["sha256"], prefix_sha256=sha(headers[k]),
                      start_frame=table[k]["start"], load_ms=v["load_ms"], first_make_ms=v["results"][0],
                      second_make_ms=v["results"][1]) for k, v in hosts.items()]
    return records, site_rows


def audit(root):
    pins = {}
    held, = geo.readback(root, pins, geo.parent.OUT, geo.tails.SUMS, ["HOLD_FILES.csv"])
    sources, = geo.readback(root, pins, lookup.OUT, SUMS, ["REVIVAL.csv"])
    check(len(sources) == 14 and all(s["open_result"] == "NOT_OBSERVED" for s in sources), "unexpected log scope")
    events, hosts = geo.ao.sec.tables(root, pins, "EVENTS.csv", "HOSTS.csv")
    sounds, = geo.readback(root, pins, geo.tails.OUT, dual.TAILS, ["AUDIO.csv"])
    chapters, cues, qa = geo.readback(root, pins, dual.OUT, lookup.V352, ["CHAPTERS.csv", "CUES.json", "QA.json"])
    old, = [v for v in held if v["family"] == dual.F and v["edition"] == "none"]
    before, after = Path(old["path"]), dual.path_at(root/dual.OUT, "none")
    history.link(pins, before, old["sha256"])
    history.link(pins, after, qa["editions"]["none"]["sha256"])
    prev, curr = decode(before, 3114, False), decode(after, 3071, False)
    headers = host_bytes(root, pins, hosts)
    windows, probes, audio, sites = [], {}, [], []
    for event in CAP:
        log, ticks, screen = capture_pair(root, pins, event)
        code, = [v["code"] for v in events if v["event"] == event]
        table = geo.keyed([v for v in hosts if v["event"] == event], "host")
        records, site_rows = clocks(event, log, code, table, [v for v in cues if v["unit"] == event],
                                    [v for v in sounds if v["event"] == event], headers)
        audio.extend(records)
        sites.extend(site_rows)
        chapter, = [c for c in chapters if c["event"] == event]
        a, n, b, extra = (int(chapter[k]) for k in ("start_frame", "frames", "old_first", "removed"))
        logo = int(table["ac1103_3off_win_rogo"]["start"])
        part, probes[event] = compare(event, ticks, screen, curr[a:a+n], prev[b:b+n+extra], logo)
        windows.extend(part)
    check(Counter(x["bus"] for x in audio) == Counter(VOICE=7, SE=5, BGM=2), "bus counts")
    check(len(sites) == 13, "incomplete make coverage")
    summary = dict(anchors=probes, hosts=len(sites), prefix_checks=2*len(sites),
                   scored=sum(x["n"] for x in windows if x["region"] != "beyond_edit"),
                   beyond=sum(x["n"] for x in windows if x["region"] == "beyond_edit"),
                   crop=CROP.rstrip(","), roi="[2:45,2:102] at 104x58, luma",
                   observed_audio_stream=False, input_sent=False, automatic_retime=False, approved=False,
                   exact_phase=False, release_changed=False)
    proof = {"SUMMARY.json": history.json_bytes(summary), "WINDOWS.csv": history.csv_bytes(windows),
             "HOSTS.csv": history.csv_bytes(sites),
             "SOUND_CLOCKS.csv": history.csv_bytes(audio), "INPUTS.json": history.json_bytes(pins)}
    proof["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(proof.items())).encode()
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--save", action="store_true")
    opts = parser.parse_args()
    result = audit(opts.root)
    if opts.save:
        folder = opts.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, result)
    print(result["SUMMARY.json"].decode(), sha(result["SHA256SUMS.txt"]))
