"""Audit supplied non-416 sound-bearing MP4s, never mix or silently strip them."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_embedded_request_pairs as pairs
from . import material_desk_v634 as desk

w, v, check = desk.w, desk.v, desk.check
OUT = "slot_material_sound_v635_20261220"
PINS = {i:w.h.desk.PINS[i] for i in (320,436,445,459,500)}
PINS.update({633:w.PINS[633],634:(desk.OUT.as_posix(),"A676A528649F4F5DC8F6B257A197703087F41C1F9472728D403DDF70E281AEF6")})
SPF = 1600


def signal(raw, frames):
    check(len(raw) == int(frames)*8*SPF and len(raw), "sample count")
    sound = np.frombuffer(raw, "<i4").reshape(-1, 2)
    where = np.flatnonzero(sound.any(axis=1))
    return dict(samples=len(sound), nonzero=len(where), first=int(where[0]) if len(where) else "",
                end=int(where[-1]+1) if len(where) else "",
                peak=int(np.max(np.abs(sound.astype("i8")))), mono=bool(np.array_equal(sound[:,0],sound[:,1])),
                pcm_sha256=hashlib.sha256(raw).hexdigest().upper())


def read(x):
    path = v.check(Path(x["path"]),x["source_sha256"])
    check(x["dims"]=="512x416" and x["audio"]=="PRESENT_OR_EMPTY" and not path.is_symlink()
          and not x["prior"] and not x["restriction"] and x["named_hits"]=="1", x["identity"])
    streams = json.loads(subprocess.check_output(
        ["ffprobe","-v","error","-show_entries","stream=codec_type,codec_name,start_pts,duration_ts,"
         "sample_rate,channels,time_base,nb_frames,width,height,r_frame_rate","-of","json",path],
        timeout=30))["streams"]
    check([s["codec_type"] for s in streams]==["video","audio"], "streams")
    vi, au = streams
    check((vi["width"],vi["height"],vi["r_frame_rate"],vi["nb_frames"]) ==
          (512,416,"30/1",x["frames"]), "picture clock")
    check((au["codec_name"], au["start_pts"], au["sample_rate"], au["channels"], au["time_base"],
           au["duration_ts"]) == ("alac", 0, "48000", 2, "1/48000", int(x["frames"])*SPF), "sound clock")
    data = subprocess.check_output(["ffmpeg","-v","error","-nostdin","-xerror","-i",path,
                                    "-map","0:a:0","-c:a","pcm_s32le","-f","s32le","-"], timeout=60)
    details = signal(data, x["frames"])
    check(details["nonzero"] > 0, "recheck silence")
    return details, data


def bind(layer,x):
    check(layer["source"]==x["name"] and layer["identity"]==x["identity"] and
          layer["host"]==x["hosts"] and layer["family"]==x["owner"] and
          layer["status"]=="STRUCTURAL_KEY" and layer["cut_offset"]=="0" and
          int(layer["end"])-int(layer["first"])==int(x["frames"]) and layer["source_frames"]==x["frames"]
          and 0 <= int(layer["first"]) < int(layer["end"]) <= int(layer["cut_frames"]), "layer binding")


def context(sites, bindings):
    def signature(x, group):
        return tuple(x[k] for k in ("event","origin","request","bus","sound_id","host")) + (
            (x["sha256"],x["start_sample"],x["samples"]) if group=="site" else
            (x["source_sha256"],x["nominal"],x["length"]))
    check(Counter(signature(x,"site") for x in sites) == Counter(signature(x,"cue") for x in bindings),
          "changed request binding")
    for x in bindings:
        check(x["bus"] in ("VOICE","SE","BGM") and int(x["length"])>0 and
              x["blocked"]==str(x["bus"]=="BGM"), "unclassified or blocked cue")
    return [x for x in bindings if x["bus"]!="BGM"]


def comparison_cells(result):
    # Missing correlations (e.g. all-zero request) are not zero-valued measurements.
    return {name: "" if value is None else value for name,value in result.items()}


def audit(root):
    src = desk.base.captions.Sources(root,PINS)
    pending = [x for x in src.rows(633,"OTHER") if x["status"]=="CHECK_AUDIO"]
    sources = w.m.index(pending, "identity")
    check(Counter(x["owner"] for x in pending)==
          {"ac1202":1,"ac1203":1,"ac1204":5,"ac3004":1,"ac7004":25},"scope")
    visible = {x["source_sha256"] for x in src.rows(634,desk.base.CUTS)}
    check(visible.isdisjoint(x["source_sha256"] for x in pending), "delivered under a different name")
    old = src.rows(500,"AUDIO")
    check(len(old)==84 and not set(sources).intersection(x["identity"] for x in old), "416 scope")
    layers = [x for x in src.rows(320,"LAYERS") if x["identity"] in sources]
    attached = w.m.index(layers,"identity")
    check(len(attached)==7 and set(attached)=={i for i,x in sources.items() if x["owner"].startswith("ac12")},
          "layer scope")
    for row in layers:
        bind(row,sources[row["identity"]])
    events = {x["event"] for x in layers}
    sites = [x for x in src.rows(445,"AUDIO_SITES") if x["event"] in events]
    bindings = [x for x in src.rows(459,"BINDINGS") if x["event"] in events]
    allowed = context(sites,bindings)
    check(Counter(x["bus"] for x in bindings)=={"VOICE":10,"SE":10,"BGM":3}, "sound scope")
    paths = {x["sha256"]:Path(x["path"]) for t in (src.rows(436,"CLOCKS"),src.rows(445,"SECONDARY_RECORDINGS"))
             for x in t}
    sounds = {}
    for cue in allowed:
        digest, n = cue["source_sha256"], int(cue["length"])
        if digest not in sounds:
            sounds[digest] = pairs.overlap.tail.ogg.exact(paths[digest],digest,n)
        check(len(sounds[digest])==n,"length")
    tracks = []
    pcm = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for x,(stats,raw) in zip(pending,pool.map(read,pending),strict=True):
            i = x["identity"]
            layer = attached.get(i,{})
            if layer:
                pcm[i] = np.frombuffer(raw,"<i4").reshape(-1,2).astype("f8")/2**31
            tracks.append(dict(identity=i, name=x["name"], owner=x["owner"], host=x["hosts"], path=x["path"],
                           sha256=x["source_sha256"], frames=x["frames"], codec="alac", channels=2, rate=48000,
                           **stats, event=layer.get("event",""), first_frame=layer.get("first",""),
                           end_frame=layer.get("end",""), matching_416_pcm="|".join(y["identity"] for y in old
                           if y["pcm_sha256"]==stats["pcm_sha256"]),
                           disposition="SEPARATE_REQUEST_REVIEW" if layer else "NO_LAYER_IN_V320",
                           use_embedded=False, silent_material=False, render_allowed=False))
    comparisons = []
    for layer in layers:
        i = layer["identity"]
        for cue in allowed:
            if cue["event"] != layer["event"]:
                continue
            nominal, projected = pairs.clocks(layer,cue)
            digest = cue["source_sha256"]
            result = pairs.contrast(pcm[i],sounds[digest],projected)
            comparisons.append(dict(identity=i, event=layer["event"], request=cue["request"], bus=cue["bus"],
                                    slot=cue["slot"], audio_sha256=digest, path=str(paths[digest]),
                                    layer_start=int(layer["first"])*SPF, pre_projection=nominal,
                                    projected_event_sample=cue["projected"], **comparison_cells(result)))
    check(len(comparisons)==36, "pair count")
    summary = dict(version=635,pins=PINS,files=len(tracks),unique_pcm=len({x["pcm_sha256"] for x in tracks}),
                   samples=sum(x["samples"] for x in tracks), nonzero=sum(x["nonzero"] for x in tracks),
                   matches_416=sum(bool(x["matching_416_pcm"]) for x in tracks),
                   layer_refs=len(layers), events=sorted(events),requests=Counter(x["bus"] for x in bindings),
                   separate_recordings=len(sounds), pairs=len(comparisons),
                   overlaps=sum(x["overlap"]>0 for x in comparisons),
                   silent_pairs=sum(x["silent_request"] for x in comparisons),
                   exact=sum(x["same_pcm"] for x in comparisons),
                   near=Counter(x["bus"] for x in comparisons if x["screen_hit"]),
                   pending=Counter(x["disposition"] for x in tracks),
                   claim="Signal and nominal-bound comparisons only. No playback, provenance, mix or retime inference.",
                   render_allowed=False, new_media=0, approval=False, upload=False)
    return summary, {"TRACKS":tracks, "REQUESTS":bindings, "PAIRS":comparisons, "LAYERS":layers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode=="build":
        check(not (root/OUT).exists(),root/OUT)
    stats,tables = audit(root)
    w.z.publish(root,OUT,args.mode,stats,tables)


if __name__=="__main__":
    main()
