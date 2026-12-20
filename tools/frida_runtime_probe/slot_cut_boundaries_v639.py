"""Verify tails at layer and parent cuts separately; never infer a device stop or an edit."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import material_shared_audio_v636 as shared

w, check, SPF, one = shared.w, shared.check, shared.SPF, shared.one
OUT = "slot_cut_boundaries_v639_20261220"
PINS = {k:w.h.desk.PINS[k] for k in (436,445,454,459,604)}
PINS.update({466:("ac0404_parent_intervals_v466_20261216",
                  "BAC1CE38BA3BE56BCABE5AB980E6172502A55CD202D6FFDC907EEC6B5AF4E2DF"),
             506:("native416_fade_dispatch_v506_20261216",
                  "17468D84D459F79E9B281C24703A97545A9E96E8D11675B191B77BAEE07C0938"),
             508:("native416_fifo_dispatch_v508_20261216",
                  "EC25FE8DFDE04847A201AF7C1E00C2A92D32B4772AECE41D37CFFF78E659E9C6"),
             632:shared.PINS[632],
             636:(shared.OUT,"B5EF826F8F7DA0A762EE2879C4323E56172C62F925C982458FFC284092BAD54E")})


def mask_slots(low, high):
    lo, hi = int(low,0), int(high,0)
    check(0<=lo<2**32 and 0<=hi<2**32, "invalid mask")
    bits = lo | (hi<<32)
    return [i+1 for i in range(64) if bits & 1<<i]


def frame_end(n):
    return (n+SPF-1)//SPF


def measure(signal, start, limit):
    """Samples outside [0,limit); use exact zeros, not an audibility threshold."""
    check(start>=0 and limit>=0 and signal.ndim==1 and signal.dtype==bool,"clock")
    end = start+len(signal)
    first = max(0,limit-start)
    residual = signal[first:]
    positions = np.flatnonzero(signal)
    last = start+int(positions[-1])+1 if len(positions) else 0
    return dict(past=max(0,end-limit),outside=len(residual),nonzero=int(residual.sum()),
                last_signal_exclusive=last,keep_signal_until_frame=frame_end(last),
                keep_file_until_frame=frame_end(end),
                verdict="INSIDE" if end<=limit else ("SIGNAL" if residual.any() else "ZERO_ONLY"))


def decode(spec):
    digest, (path, n) = spec
    pcm = shared.sound.pairs.overlap.tail.ogg.exact(path,digest,n)
    check(pcm.shape==(n,2) and np.isfinite(pcm).all(),"PCM")
    return digest,pcm.any(axis=1)


def collect(src):
    calls=src.rows(632,"CALLS")
    check(Counter(x["bus"] for x in calls)=={"BGM":32,"VOICE":471,"SE":524},"call universe")
    bound=defaultdict(list)
    for x in src.rows(459,"BINDINGS"):
        bound[x["event"],x["request"],x["source_sha256"]].append(x)
    sources={x["sha256"]:Path(x["path"]) for t in (src.rows(436,"CLOCKS"),src.rows(445,"SECONDARY_RECORDINGS"))
             for x in t}
    selections,tracks=[],{}
    missing=[]
    for x in calls:
        if x["bus"]=="BGM":
            continue
        e,r,d=x["event"],x["request"],x["sha256"]
        cue,=bound[e,r,d]
        check(all(x[k]==cue[k] for k in ("event","family","origin","host","bus","sound_id","parent_frames","timing"))
              and x["samples"]==cue["length"] and x["start_sample"]==cue["nominal"]
              and x["render_allowed"]=="False","unmatched cue")
        if not x["start_sample"]:
            check((e,r)==(shared.KITCHEN,"4242") and not cue["projected"] and cue["blocked"]=="True"
                  and x["timing"]=="MISSING_PARENT","unplaced")
            missing.append(x)
            continue
        a,b=int(x["start_sample"]),int(cue["projected"])
        n=int(x["samples"])
        layer,parent=SPF*int(x["local_end_frame"]),SPF*int(x["parent_frames"])
        check(cue["blocked"]=="False" and x["end_sample"]==str(a+n)
              and int(x["past_primary"])==max(0,a+n-parent) and int(x["past_own_cut"])==max(0,a+n-layer),
              "nominal clock")
        if max(a,b)+n<=min(layer,parent):
            check(x["timing"]=="INSIDE_BOUNDS_ONLY","unexpected call")
            continue
        check(x["timing"]=="REVIEW_STOP_OR_CARRY" and d in sources,"changed overrun")
        check(tracks.setdefault(d,(sources[d],n))==(sources[d],n),"source length")
        selections.append((x, cue, layer, parent))
    check((len(selections),len(tracks),len(missing))==(266,142,1),"cut scope")
    with ThreadPoolExecutor(max_workers=5) as pool:
        signals=dict(pool.map(decode,tracks.items()))
    rows=[]
    plans=w.m.index(src.rows(604,"EVENTS"),"event")
    for x,cue,layer,parent in selections:
        e,d=x["event"],x["sha256"]
        plan=plans[e]
        check(plan["render_allowed"]=="False","event changed")
        for model in (["nominal","projected"] if cue["nominal"]!=cue["projected"] else ["same"]):
            first=int(cue["nominal" if model=="same" else model])
            row=dict(family=x["family"],event=e,request=x["request"],bus=x["bus"],slot=cue["slot"],origin=x["origin"],
                     model=model,first=first,end=first+len(signals[d]),source_sha256=d,path=str(sources[d]),
                     parent_sha256=x["cut_sha256"],host_sha256=x["host_sha256"],old_condition=plan["condition"],
                     plan_frames=plan["frame_count"],render=False,observed=False)
            for name,limit in (("parent",parent),("layer",layer)):
                row[name+"_limit"]=limit
                row.update({name+"_"+k:v for k,v in measure(signals[d],first,limit).items()})
            if int(plan["frame_count"]):
                row["past_plan"]=measure(signals[d],first,int(plan["frame_count"])*SPF)["nonzero"]
            else:
                row["past_plan"]=""
            rows.append(row)
    return rows,signals,missing[0]


def transitions(src,signals,missing):
    links,dialogue=[],[]
    commands=src.rows(454,"COMMANDS")
    cues=src.rows(459,"BINDINGS")
    cases=[("ac0401:38","ac0401_018",shared.KITCHEN,"594","597")]
    for row in (0,1,14,15):
        cases.append(("ac0404:"+str(row),"ac0404_001" if row<14 else "ac0404_011",
                      shared.FOOD[row%2],"620" if row<14 else "630",str(621+row%2)))
    for selector,prior,entry,old,new in cases:
        route=one(src.rows(632,"ROUTES"),selector=selector)
        check([c.split(":")[1] for c in route["assignments"].split("|")][-2:]==[prior,entry]
              and route["render_allowed"]==route["timeline_known"]=="False","unproved order")
        stop,play=sorted((x for x in commands if x["event"]==entry),key=lambda x:int(x["sound_order"]))
        check(stop["operation"]=="STOP_MASK" and play["operation"]=="PLAY" and play["request"]==new
              and (stop["sound_order"],play["sound_order"])==("0","1") and stop["delay_ms"]==play["delay_ms"]=="0"
              and play["nominal_slots_1"]=="3","order")
        mask=mask_slots(stop["raw_w0"],stop["raw_w1"])
        text="|".join(map(str,mask))
        if entry==shared.KITCHEN:
            high=one(src.rows(506,"STOP_HIGH"),event=entry,parent="72")
            fifo=one(src.rows(508,"BATCHES"),event=entry,slot="3",tick="0")
            check(high["slots"]==text=="3|4|5|6|7|8|9|10|33" and stop["request"]=="72"
                  and fifo["kind"]=="STOP_BEFORE_PLAY" and fifo["pending_if_normal"]==new
                  and fifo["pending_sid"]==play["sound_id"]=="1809"
                  and fifo["device_observed"]==fifo["render"]=="False","stop and queued play")
        else:
            check(text=="8|9|10|22|23|24" and stop["request"]=="75","voice-only mask")
        before=one(cues,event=prior,request=old)
        after=one(cues,event=entry,request=new)
        check(before["slot"]==after["slot"]=="3" and before["projected"]==after["projected"]=="0","SE onset")
        advance=int(before["parent_frames"])*SPF
        s=signals[before["source_sha256"]]
        sig=measure(s,0,advance)
        links.append(dict(selector=selector,prior=prior,entry=entry,from_se=old,prior_sha256=before["source_sha256"],
                     prior_first_pass=advance//SPF,if_handoff_there=sig["outside"],nonzero=sig["nonzero"],
                     all_samples_frame=frame_end(len(s)),frame_before_missing=len(s)-(frame_end(len(s))-1)*SPF,
                     at_safe_frame_slack=frame_end(len(s))*SPF-len(s),entry_stop=stop["request"],slots=text,
                     affects_old_se=3 in mask,next_se=new,next_sha256=after["source_sha256"],
                     status="STOP_THEN_QUEUE_MISSING_PARENT" if entry==shared.KITCHEN else "SAME_SLOT_TAKEOVER_UNKNOWN",
                     actual_transition_known=False,render=False))
    spans=[x for x in src.rows(604,"SPANS") if x["event"]=="ac0401_018"]
    check([(x["identity"],int(x["first"]),int(x["end"]))for x in spans]==[
          ("main:389",0,45),("main:390",45,75),("main:390",75,105),("main:390",105,124)]
          and all(x["retrigger_audio"]=="False" for x in spans) and links[0]["all_samples_frame"]==124
          and missing["request"]=="4242" and not missing["start_sample"],"do not repeat or replace")
    for entry in shared.FOOD:
        a,b=sorted((x for x in src.rows(636,"INTERVALS") if x["event"]==entry and x["bus"]=="VOICE"),
                   key=lambda x:int(x["first"]))
        overlap=min(int(a["end"]),int(b["end"]))-int(b["first"])
        check((a["slot"],b["slot"])==("8","9") and int(a["first"])>0 and overlap>0,"cross-slot")
        for x in (a,b):
            c=one(src.rows(466,"CAPTION_CLOCKS"),event=entry,request=x["request"])
            cue=one(cues,event=entry,request=x["request"])
            check(cue["source_sha256"]==x["sha256"] and cue["projected"]==x["first"] and
                  int(c["first"])*SPF==int(x["first"]) and int(c["voice_end_exclusive"])==frame_end(int(x["end"])),
                  "subtitle binding")
            signal=decode((x["sha256"],(Path(x["file"]),int(x["length"]))))[1]
            end=int(x["end"])
            edge=frame_end(end)
            cut=measure(signal,int(x["first"]),int(c["authored_end"])*SPF)
            dialogue.append(dict(event=entry,request=x["request"],slot=x["slot"],source_sha256=x["sha256"],
                           first_sample=x["first"],last_exclusive=end,shared_span=overlap,
                           caption_end=c["authored_end"],past_caption=cut["past"],nonzero_past_caption=cut["nonzero"],
                           file_end_frame=edge,nonzero_after_previous_frame=measure(signal,int(x["first"]),(edge-1)*SPF)["nonzero"],
                           frame_before_missing=end-(edge-1)*SPF,slack=edge*SPF-end,
                           page_origin=x["page_origin"],render=False))
    return links,dialogue


def run(root,mode):
    src=w.base.captions.Sources(root,PINS)
    tails,signals,missing=collect(src)
    links,dialogue=transitions(src,signals,missing)
    primary=[x for x in tails if x["model"]!="projected"]
    check(len(tails)==279 and len(set((x["event"],x["request"])for x in primary))==266,"models")
    stats=dict(version=639,pins=PINS,events=len(set(x["event"] for x in primary)),calls=1027,no_bgm_calls=995,
               excluded_bgm=32,missing="ac0401_021:4242",layer_or_parent_overrun=len(primary),sources=len(signals),
               projected_alternates=len(tails)-len(primary),primary=Counter(x["parent_verdict"] for x in primary),
               local=Counter(x["layer_verdict"] for x in primary),
               dialogue=Counter(x["parent_verdict"] for x in primary if x["bus"]=="VOICE"),
               nonzero_after_plan=sum(bool(x["past_plan"]) for x in tails),render=False,approved=False,upload=False)
    w.z.publish(root,OUT,mode,stats,{"TAILS":tails,"TRANSITIONS":links,"DIALOGUE":dialogue})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=parser.parse_args()
    run(args.root.resolve(strict=True),args.mode)
