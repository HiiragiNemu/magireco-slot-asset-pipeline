"""Audit identical 416 components against their projected sound intervals.

No editing. Per-source and per-frame decisions remain provisional even at
exact zero PCM. A missing clock and an explicit frame zero are different.
"""
import argparse
from collections import Counter
import hashlib
from pathlib import Path

import numpy as np

from . import material_sound_v635 as sound

w, v, check, SPF = sound.w, sound.v, sound.check, sound.SPF
PINS = {i:w.h.desk.PINS[i] for i in (320,436,445,459,472,500)}
PINS.update({538:w.z.prev.PINS[538],
             539:("native416_empty_voice_sources_v539_20261216",
                  "42D2FD5FABB8C5F76793D8E23BF4D981EA93A60A11691A3A99E183E21CD09729"),
             468:("ac0404_edit_contract_v468_20261216",
                  "A9B4462131E8A25C2DC7E3BA6B552FD15C3C68D9F55B0AA8DAFBEBFFB893FC77"),
             632:(w.z.prev.OUT,"3B301A339CCA39C8A9A8EE88FCC7EB3033984163A8CDF54E529030DE3224AD3C"),
             634:sound.PINS[634]})
OUT = "slot_material_shared_audio_v636_20261220"
KITCHEN = "ac0401_021"
FOOD = ("ac0404_002","ac0404_003")
OWL = ("ac1203_006","ac1203_007")
EVENTS = {"ac0401_001","ac0401_018",KITCHEN,"ac0402_015",*FOOD,*OWL}


def one(rows, **attrs):
    result = [x for x in rows if all(x[k]==v for k,v in attrs.items())]
    check(len(result)==1, (attrs,len(result)))
    return result[0]


def check_missing(src,site,cue):
    info = one(src.rows(538,"SITES"),event=KITCHEN,request="4242")
    w.z.prev.missing_key(site,info)
    track = one(src.rows(539,"SOURCES"),request="4242")
    visit = one(src.rows(539,"VISITS"),event=KITCHEN)
    route = one(src.rows(632,"ROUTES"),selector="ac0401:38")
    check(track["voice_sha256"]==cue["source_sha256"] and track["local_callback"]=="0"
          and track["sound_id"]==cue["sound_id"]=="18100" and not cue["projected"] and not cue["nominal"]
          and cue["blocked"]=="True" and not visit["keyed_first"] and visit["other_children"]=="3022:15"
          and visit["infer_silence"]==visit["substitute"]==visit["root_match"]=="False"
          and route["assignments"]=="1:ac0401_001|2:ac0401_018|4:ac0401_021"
          and route["timeline_known"]=="False","unproven kitchen clock")
    check(info["type3_sha256"]==site["cut_sha256"] and info["routes"]=="38:4","unbound route")


def inspect_tracks(src):
    clocks = {x["sha256"]:Path(x["path"]) for x in src.rows(436,"CLOCKS")}
    sites = [x for x in src.rows(445,"AUDIO_SITES") if x["event"] in EVENTS]
    cues = [x for x in src.rows(459,"BINDINGS") if x["event"] in EVENTS]
    check(len(cues)==len(sites)==23 and Counter(x["bus"] for x in cues)=={"VOICE":14,"SE":9}, "cue set")
    tracks = []
    waves = {}
    for cue in cues:
        e, r, h = cue["event"], cue["request"], cue["source_sha256"]
        item = one(sites,event=e,request=r)
        check(all(item[k]==cue[k] for k in ("host","sound_id","bus","origin","parent_frames"))
              and item["sha256"]==h and item["samples"]==cue["length"] and
              item["start_sample"]==cue["projected"]==cue["nominal"],"source and projection")
        n = int(cue["length"])
        data = sound.pairs.overlap.tail.ogg.exact(clocks[h],h,n)
        check(data.shape==(n,2) and np.isfinite(data).all() and
              bool(data.any()) == ((e,r)!=("ac0401_001","589")), "unexpected audio")
        waves[e,r] = data
        start = cue["projected"]
        if start:
            check(cue["blocked"]=="False","held")
            start = int(start)
        else:
            check_missing(src,item,cue)
        page = {}
        if cue["bus"]=="VOICE":
            page = one(src.rows(472,"PAGES"),host=cue["host"],request=r)
            check(page["sha256"]==item["host_sha256"] and page["origin"] in {"EXACT","LABEL_ONLY"},
                  "caption source")
        limit = int(cue["parent_frames"])*SPF
        past = max(0,start+n-limit) if start!="" else ""
        tail_signal = int(np.count_nonzero(data[n-past:].any(axis=1))) if past!="" else ""
        tracks.append(dict(event=e, request=r, bus=cue["bus"], slot=cue["slot"], host=cue["host"],
                         sha256=h, file=str(clocks[h]), parent_sha256=item["cut_sha256"],
                         first=start, length=n, nonzero=int(np.count_nonzero(data.any(axis=1))),
                         end=start+n if start!="" else "", limit=limit,
                         excess=past, nonzero_excess=tail_signal, timing=item["timing"],
                         page_origin=page.get("origin",""), exact_text=page.get("text",""),
                         host_sha256=page.get("sha256",""), retime=False, material=False))
    return tracks, waves


def picture_pairs(src):
    table = w.m.index(src.rows(500,"SOURCES"),"identity")
    prior = w.m.index(src.rows(632,"FILES"),"identity")
    roster = w.m.index(src.rows(632,"EVENTS"),"event")
    shelf = {x["source_sha256"] for x in src.rows(634,sound.desk.base.CUTS)}
    layers = [x for x in src.rows(320,"LAYERS") if x["event"] in EVENTS]
    used = w.m.index([x for x in layers if x["width"]=="416" and x["height"]=="232"],"identity")
    check(len(used)==21 and {i for e in EVENTS for i in roster[e]["ids"].split("|")}==set(used),"source list")
    for i,layer in used.items():
        x = table[i]
        check(layer["source"]==x["name"] and layer["event"]==prior[i]["events"] and
              layer["source_frames"]==x["frames"] and layer["status"]=="STRUCTURAL_KEY" and
              int(layer["end"])-int(layer["first"])==int(x["frames"]) and layer["cut_offset"]=="0"
              and x["mp4_sha256"]==prior[i]["sha256"] and prior[i]["material_admitted"]=="False"
              and x["mp4_sha256"] not in shelf and x["sfa_packets"]=="0", i)
        v.check(Path(x["path"]),x["mp4_sha256"])
    matches=[]
    for row in src.rows(632,"ALIASES"):
        a,b = row["first"],row["identity"]
        check(table[a]["mp4_sha256"]==row["sha256"] and row["automatic_merge"]=="False"
              and all(table[a][k] and table[a][k]==table[b][k]
                      for k in ("mp4_sha256","raw_sha256","color_sha256","alpha_sha256","frames")),
              "identity mismatch")
        check(used[a]["event"]==row["other"] and used[b]["event"]==row["event"],"owner")
        matches.append((used[a],used[b],row["sha256"]))
    check(len(matches)==4,"duplicate set")
    return matches, layers


def slice_at(track,wave,first,count):
    check(track["first"]!="" and len(wave)==track["length"] and count>0,"invalid request")
    start = track["first"]
    left = max(first,start)
    right = min(first+count,start+len(wave))
    if left>=right:
        return None
    return left-first,wave[left-start:right-start]


def signature(tracks,waves,event,frame):
    result=[]
    for x in tracks:
        if x["event"]!=event:
            continue
        part = slice_at(x,waves[event,x["request"]],frame*SPF,SPF)
        if part is not None:
            offset,pcm = part
            result.append((x["bus"],x["request"],offset,hashlib.sha256(pcm.tobytes()).hexdigest(),
                           int(np.count_nonzero(pcm.any(axis=1)))))
    return sorted(result)


def compare(matches,tracks,waves):
    details=[]
    for a,b,digest in matches:
        e, f = a["event"],b["event"]
        for n in range(int(a["source_frames"])):
            i, j = int(a["first"])+n,int(b["first"])+n
            x,y = signature(tracks,waves,e,i),signature(tracks,waves,f,j)
            details.append(dict(source_a=a["identity"],source_b=b["identity"],sha256=digest,
                        event_a=e,event_b=f,frame_a=i,frame_b=j,
                        requests_a="|".join(z[1] for z in x),requests_b="|".join(z[1] for z in y),
                        voice_a="|".join(z[1] for z in x if z[0]=="VOICE"),
                        voice_b="|".join(z[1] for z in y if z[0]=="VOICE"),
                        active_a=any(z[4] for z in x),active_b=any(z[4] for z in y),
                        same_request_intervals=x==y, both_clear=not x and not y,
                        render=False, delete_frame=False))
    return details


def old_cuts(src,tracks,waves):
    kept = {x["frame"]:x for x in src.rows(468,"TIMELINE")}
    pages = src.rows(468,"CUES")
    aliases = src.rows(468,"ALIASES")
    check(len(aliases)==79,"prior aliases")
    for x in aliases:
        y = kept[x["kept_edit_frame"]]
        check((y["event"],y["source_frame"],y["picture"],y["lanes"])==
              (x["kept_event"],x["kept_frame"],x["planes"],"0"), "retained picture")
        for e,n in ((x["event"],int(x["frame"])),(x["kept_event"],int(x["kept_frame"]))):
            check(e in FOOD and not signature(tracks,waves,e,n)
                  and not any(p["event"]==e and int(p["first"])<=n<int(p["end"]) for p in pages),
                  "alias overlaps a request or subtitle")
    return aliases


def kitchen(src,tracks,waves):
    ctl = [x for x in src.rows(539,"ROOTS") if x["event"]==KITCHEN]
    check([(x["request"],x["operation"]) for x in ctl]==[("72","STOP_MASK"),("597","PLAY")],"control order")
    prev = one(tracks,event="ac0401_018",request="594")
    now = one(tracks,event=KITCHEN,request="597")
    check(prev["slot"]==now["slot"]=="3" and "3" in ctl[0]["nominal_slots_1"].split("|")
          and prev["excess"]==77486 and now["first"]==0 and ctl[0]["delay_ms"]=="0","kitchen SE")
    clip = one(tracks,event=KITCHEN,request="4242")
    other = [(t["request"],t["sha256"]) for t in tracks if t["event"].startswith("ac0401_")
             and t["first"]!=""]
    check(len(other)==4 and clip["sha256"] not in {h for _,h in other},"kitchen identity")
    # Compare against full independent sources, never against a guessed playback order.
    checks = []
    for req,digest in other:
        n = one(tracks,request=req)
        data = waves[n["event"],req]
        candidate = waves[KITCHEN,"4242"]
        score = abs(sound.pairs.overlap.fit(data,candidate,0)["best_score"]) if data.any() else ""
        checks.append(dict(request=req,sha256=digest,exact=bool(np.array_equal(data,candidate)),
                      max_abs_whole_track_score=score, schedule_inferred=False))
    return checks,ctl


def audit(root):
    src = sound.desk.base.captions.Sources(root,PINS)
    tracks,waves = inspect_tracks(src)
    matches,layers = picture_pairs(src)
    details = compare(matches,tracks,waves)
    edits = old_cuts(src,tracks,waves)
    comparisons,controls = kitchen(src,tracks,waves)
    spans = []
    for a,b,digest in matches:
        group = [x for x in details if x["source_a"]==a["identity"]]
        spans.append(dict(a=a["event"],b=b["event"],first_a=a["first"],first_b=b["first"],
                          frames=len(group),sha256=digest, different=sum(not x["same_request_intervals"] for x in group),
                          both_clear=sum(x["both_clear"] for x in group),
                          any_voice=sum(bool(x["voice_a"] or x["voice_b"]) for x in group),
                          either_active=sum(x["active_a"] or x["active_b"] for x in group),auto_merge=False))
    check(sum(x["frames"] for x in spans)==330 and len(details)==330,"frame counts")
    summary = dict(version=636,pins=PINS,events=sorted(EVENTS),references=21,requests=len(tracks),
                   captions=Counter(x["page_origin"] for x in tracks if x["bus"]=="VOICE"),
                   past_primary={x["request"]:[x["excess"],x["nonzero_excess"]] for x in tracks if x["excess"]},
                   frames=len(details), both_clear=sum(x["both_clear"] for x in details),
                   different=sum(not x["same_request_intervals"] for x in details),shared=spans,
                   old_aliases_rechecked=len(edits),missing_clock="ac0401_021 req4242",
                   claim="Equal pictures and nominal request windows only. No layer order, trim, mix, carry or runtime inference.",
                   render=False, auto_merge=False, approval=False, upload=False)
    return summary, {"INTERVALS":tracks,"SPANS":spans,"FRAMES":details,"KITCHEN":comparisons,
                     "ROOTS":controls,"LAYERS":layers,"PRIOR_EDITS":edits}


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
