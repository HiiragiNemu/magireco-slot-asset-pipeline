"""Audit existing, silent user videos. Separate MP4 edit-list rounding from a shifted picture."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json

from . import slot_continuation_listening_v647 as sub

desk, check, index, base = sub.desk, sub.check, sub.index, sub.base
v = desk.v
OUT = "slot_material_clock_v648_20261220"
PINS = {646: sub.PINS[646]}
SCALE = 15360
STEP = SCALE//30
FIX = frozenset("U152 U165 U169 U175 U176 U177 U181 U182 U183 U186 U187 U188 U189 U191 U192 "
                "U195 U196 U197 U198 U199 U200 U203 U206".split())


def ticks(packets, n):
    check(len(packets) == n > 0, "frame count")
    pts = sorted(int(p["pts"]) for p in packets)
    dts = [int(p["dts"]) for p in packets]
    check(pts[0] == 0 and "K" in packets[0]["flags"] and len(set(pts)) == n
          and all(a < b for a,b in zip(dts, dts[1:])), "bad keyframe or timestamps")
    shifts = [p-i*STEP for i,p in enumerate(pts)]
    decode = [p-dts[0]-i*STEP for i,p in enumerate(dts)]
    durations = [int(p["duration"])-STEP for p in packets]
    check(-3*STEP <= dts[0] <= 0 and dts[0]%STEP == 0 and
          max(map(abs, shifts+decode+durations)) < STEP//2, "not a subframe rounding error")
    return dict(affected_pts=sum(x != 0 for x in shifts), low=min(shifts), high=max(shifts),
                peak_pts_ms=round(max(map(abs,shifts))*1000/SCALE,6),
                peak_decode=max(map(abs,decode)), peak_duration=max(map(abs,durations)))


def scan(path, n, size, legacy=""):
    info = json.loads(v.run("ffprobe","-v","error","-show_entries",
                            "stream=index,codec_type,codec_name,width,height,nb_frames,pix_fmt,r_frame_rate,"
                            "time_base,extradata_hash,start_pts,duration_ts:packet=stream_index,pts,dts,duration,flags,pos,size",
                            "-show_data_hash","SHA256","-of","json",path))
    stream, *more = info["streams"]
    expected = {"M021":[("audio","aac")], "M034":[("audio","aac"),("data","bin_data")]}
    check([(x["codec_type"],x["codec_name"]) for x in more] == expected.get(legacy,[]), "unexpected extra stream")
    if more:
        v.audio_silent(path)
    check(stream["codec_type"] == "video" and stream["codec_name"] == "h264"
          and stream["pix_fmt"] == "yuv420p" and stream["time_base"] == "1/15360"
          and stream["r_frame_rate"] == "30/1" and stream["start_pts"] == 0 and int(stream["nb_frames"]) == n
          and str(stream["width"])+"x"+str(stream["height"]) == size, "not native silent 30 fps")
    pk = [x for x in info["packets"] if x["stream_index"] == stream["index"]]
    report = ticks(pk,n)
    delta = int(stream["duration_ts"])-n*STEP
    check(abs(delta)<STEP//2, "duration discrepancy")
    result = "RETIME" if report["affected_pts"] or report["peak_decode"] or report["peak_duration"] else (
        "END_ROUNDING_ONLY" if delta else "EXACT")
    return dict(**report, duration_ticks_delta=delta, decision=result, extra=stream["extradata_hash"],
                audio="ZERO" if more else "ABSENT"), pk


def audit(src):
    materials = [x for x in src.rows(646,base.ROSTER) if x["category"] == "material"]
    def read(x):
        path = src.path(646, "MATERIAL/"+Path(x["path"]).name)
        check(path.samefile(x["path"]) and not path.is_symlink() and x["edition"]=="material"
              and src.indices[646]["MATERIAL/"+path.name]==x["sha256"]
              and x["technical_qa"]=="PASS" and x["auto_upload"]=="False", "unknown master")
        result,_ = scan(path,int(x["frames"]),x["dimensions"],x["group"])
        return dict(group=x["group"],frames=x["frames"],dimensions=x["dimensions"],**result,
                    path=str(path),sha256=x["sha256"],modify_original=False,new_approval=False)

    with ThreadPoolExecutor(max_workers=4) as pool:
        report = list(pool.map(read,materials))
    check(len(index(report,"group"))==140 and sum(int(x["frames"]) for x in report)==266266
          and {x["group"] for x in report if x["decision"]=="RETIME"} == FIX, "clock inventory changed")
    return report


def run(root,mode):
    report = audit(sub.prev.captions.Sources(root,PINS))
    stats = dict(version=648,pins=PINS,materials=len(report),results=Counter(x["decision"] for x in report),
                 max_pts_ms=max(x["peak_pts_ms"] for x in report),timebase="1/15360",frames=266266,
                 original_write=False,approval=False)
    sub.prev.storage.publish(root,OUT,mode,stats,{"CLOCKS":report})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args = cli.parse_args()
    run(args.root.resolve(strict=True),args.mode)
