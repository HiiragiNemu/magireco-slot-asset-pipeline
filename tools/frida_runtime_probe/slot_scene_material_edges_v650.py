"""Join visible layer placements to scene context. Never grant a render or new audio trigger."""
import argparse
from collections import Counter
from pathlib import Path
import json

from . import audit_native416_vorbis_origin as voice
from . import material_desk_v649 as desk
from . import slot_material_crosscheck_v645 as prev
from . import slot_plate_event_bounds_v643 as bounds

check, index = prev.check, prev.index
OUT = "slot_scene_material_edges_v650_20261220"
PINS = {n:prev.PINS[n] for n in (320,436,445,454,459,472,633,635,642)}
PINS.update({591:("native416_parent_audio_catalog_v591_20261216",
                  "64147F440D2826FAAE0AB016F6302B8B260375836893149D2A20CA288C50EF21"),
             645:(prev.OUT,"3D3DEDCA089BCBB3B06FB1FFA2B83972B33257335AC2C9F55EA06A22524AA61C"),
             649:(desk.OUT.as_posix(),"43FE44107797427745BC72A1CA376E204D216A5C1EEC7853AD19D4975523F189")})
LATER = {"ac7210_006","ac7210_007","ac7210_008"}
SPF = 1600


def key(row):
    return row["event"],row["host"]


def unique(rows, get):
    table = {get(x): x for x in rows}
    check(len(table)==len(rows),"ambiguous key")
    return table


def window(layers, limit):
    spans = [prev.frames(x) for x in layers]
    check(bool(spans), "no visual basis")
    absent, overlap = bounds.spans(spans,limit)
    last = max(end for _,end in spans)
    return dict(first_pass_end=last,missing_in_parent=absent,overlap_in_parent=overlap,
                beyond_parent=max(0,last-limit),no_loop_inference=True)


def timed(start, length, parent):
    check(length>0 and parent>0,"duration")
    if start=="":
        return dict(sample="",end_sample="",past_parent="",clock="MISSING")
    check(start>=0,"start")
    return dict(sample=start,end_sample=start+length,past_parent=max(0,start+length-parent*SPF),
                clock="STATIC_ONLY")


def callback(row, host, cut):
    check(key(row)==key(host) and host["event"]==cut["event"] and host["calls"]=="1"
          and host["role"]==cut["role"]=="primary" and row["bus"]=="VOICE"
          and row["type3_sha256"]==cut["sha256"] and row["type3_address"]==host["address"]==cut["address"]
          and str(row["parent_frames"])==host["cut_frames"]==cut["cut_frames"]
          and cut["cut_offset"]==host["cut_offset"]==host["layout_delta"]=="0"
          and row["runtime_motion_match"] is False and row["approve"] is False, "parent mismatch")
    if row["motion"] is None:
        check(host["status"]=="NO_KEY" and row["comparison"]=="NO_INLINE_KEY"
              and row["predicted_frame"]==host["start"]==host["key_offset"]=="", "borrowed a start")
        return ""
    m = row["motion"]
    check(host["status"]=="STRUCTURAL_KEY" and json.loads(host["fields"])==m["fields"]
          and json.loads(host["flags"])==m["flags"] and str(m["offset"])==host["key_offset"]
          and int(host["start"])==row["predicted_frame"]==m["fields"][0], "wrong start")
    return row["predicted_frame"]*SPF


def caption_scope(site, line):
    if site["calls"]=="1":
        check(site["request"] and not line, "duplicate call")
        return "REQUEST"
    check(site["calls"]=="0" and not site["request"], "invalid call count")
    if site["origin"]=="EMPTY_NO_CALL":
        check(not line, "blank is not a continuation")
        return "EMPTY"
    check(site["origin"]=="EXACT" and line and line["page"]!="1"
          and line["first"]==site["first"] and line["host_sha256"]==site["sha256"]
          and line["retrigger"]=="False", "unknown continuation")
    return "CONTINUATION"


def verify_file(clock, digest, length, checked):
    path = Path(clock["path"])
    check(clock["sha256"]==digest and int(clock["eos"])==length and path.is_absolute(), "audio sample binding")
    if digest not in checked:
        desk.v.check(path,digest)
        checked.add(digest)


def page_order(entry):
    (event, name), row = entry
    return event, row["first"]=="", int(row["first"] or 0), name


def captions(src, events, hosts, cuts, direct, bindings, clocks, checked):
    sites = unique([x for x in src.rows(472,"SITES") if x["event"] in events],key)
    refs = index(src.rows(472,"PAGES"),"host")
    starts = unique([x for x in direct["callbacks"] if x["event"] in events],key)
    mapped = unique([x for x in bindings if x["origin"]=="primary"],key)
    continued = unique([x for x in src.rows(649,desk.m.WORDS) if x["event"] in events and x["page"]!="1"],key)
    check(sites.keys()=={k for k,x in hosts.items() if k[0] in events and x["host"].startswith("cap")},"page coverage")
    result = []
    for key_id,site in sorted(sites.items(), key=page_order):
        ev, name = key_id
        h, cut, ref = hosts[key_id],cuts[ev,"primary"],refs[name]
        check(site["source"]=="V320" and site["role"]==h["role"]=="primary"
              and site["clock"]=="EVENT_LOCAL" and h["sha256"]==site["sha256"]==ref["sha256"]
              and site["origin"]==ref["origin"] and site["calls"]==h["calls"]
              and site["first"]==h["start"] and site["key_offset"]==h["key_offset"]
              and site["status"]==h["status"] and site["request"]==ref["request"]
              and site["timing_permission"]==site["render_allowed"]=="False","uncertain page identity")
        line = continued.pop(key_id,None)
        mode = caption_scope(site,line)
        fields = dict(sample="",end_sample="",past_parent="",clock="NO_CALL")
        req = digest = comparison = ""
        if mode=="REQUEST":
            x=starts.pop(key_id)
            req=site["request"]
            source=direct["sources"][req]
            start=callback(x,h,cut)
            digest=source["sha256"]
            check(req==x["request"] and source["bus"]=="VOICE" and source["sound_id"]==x["sound_id"]
                  and source["path"]==clocks[digest]["path"], "source binding")
            verify_file(clocks[digest],digest,source["samples"],checked)
            fields=timed(start,source["samples"],int(cut["cut_frames"]))
            comparison=x["comparison"]
            if ev not in LATER:
                old=mapped.pop(key_id)
                check((old["request"],old["bus"],old["source_sha256"],old["projected"],old["length"])==
                      (req,"VOICE",digest,str(start),str(source["samples"])),"callback disagreement")
        elif line:
            req,digest=line["request"],line["source_sha256"]
            check(line["ja"]==ref["text"] and line["cut_sha256"]==cut["sha256"]
                  and any(x["event"]==ev and x["request"]==req and x["mode"]=="REQUEST"
                          and x["source_sha256"]==digest and int(site["first"])-int(x["first"])==int(line["local_frame"])
                          for x in result),"unbound page")
        result.append(dict(event=ev,host=name,first=site["first"],mode=mode,origin=site["origin"],
                           exact_ja=ref["text"] if ref["origin"]=="EXACT" else "",request=req,
                           source_sha256=digest,host_sha256=h["sha256"],cut_sha256=cut["sha256"],
                           comparison=comparison,**fields,retrigger=False,render=False))
    check(not (continued or starts or mapped), "unconsumed page")
    return result


def direct_plays(src,events,meta,bindings,clocks,checked):
    cmds=unique([x for x in src.rows(454,"COMMANDS") if x["event"] in events and x["operation"]=="PLAY"],
                lambda x:(x["event"],x["sound_order"],x["command_index"]))
    pos=lambda x:(x["event"],x["order"],x["command"])
    old=unique([x for x in bindings if x["origin"]=="event"],pos)
    result=[]
    for item in src.rows(591,"PLAY"):
        ev=item["event"]
        if ev not in events:
            continue
        xs=cmds.pop(pos(item))
        bus=item["bus"]
        check(item["key"]==meta[ev]["key"]==xs["event_key"] and item["parent"]==xs["request"]
              and item["leaf"]==xs["ref20"] and item["ogg"]==xs["ogg"] and item["delay_ms"]==xs["delay_ms"]
              and bus==xs["bus"] and bus in {"SE","BGM"},"command mismatch")
        sha=item["sha256"]
        verify_file(clocks[sha],sha,int(item["samples"]),checked)
        projected=""
        if ev not in LATER:
            b=old.pop(pos(item))
            check((b["request"],b["bus"],b["source_sha256"],b["length"])==
                  (item["leaf"],bus,sha,item["samples"]),"leaf drift")
            projected=b["projected"]
        result.append(dict(event=ev,parent=item["parent"],command=item["command"],order=item["order"],
                           request=item["leaf"],bus=bus,source_sha256=sha,slot=xs["nominal_slots_1"],
                           delay_ms=item["delay_ms"],samples=item["samples"],prior_projection=projected,
                           duration_block=item["duration_block"],excluded_bgm=bus=="BGM",render=False))
    check(not cmds and not old,"missing direct play")
    return result


def victory(src, events, hosts, cuts, direct, bindings, clocks, checked):
    # The secondary cut bytes may differ. The exact compiled host and local key must match.
    name="ac8000_cmn_tx_WIN"
    original=hosts["ac8000_001",name]
    single,=[x for x in direct["callbacks"] if x["host"]==name]
    check(single["request"]=="946" and single["predicted_frame"]==0 and single["bus"]=="SE"
          and single["event"]=="ac8000_001" and single["type3_sha256"]==cuts["ac8000_001","primary"]["sha256"]
          and single["motion"]["fields"]==json.loads(original["fields"])
          and single["motion"]["flags"]==json.loads(original["flags"])
          and str(single["motion"]["offset"])==original["key_offset"],"shared effect")
    snd=direct["sources"]["946"]
    verify_file(clocks[snd["sha256"]],snd["sha256"],snd["samples"],checked)
    old=index([x for x in bindings if x["origin"]=="secondary"],"event")
    history=index([x for x in src.rows(445,"AUDIO_SITES") if x["event"] in events
                   and x["origin"]=="secondary"],"event")
    old_material={x["name"]:x for x in src.rows(649,desk.base.CUTS) if x["id"]=="U151"}
    frames=src.rows(320,"LAYERS")
    result=[]
    for (ev,role), cut in cuts.items():
        if ev not in events or role!="secondary":
            continue
        h=hosts[ev,name]
        check(cut["cut"]==h["cut"]=="ac8000_001" and h["role"]==role and h["address"]==cut["address"]
              and h["start"]==cut["cut_offset"]==h["cut_offset"] and h["layout_delta"]=="0"
              and all(h[k]==original[k] for k in ("host","sha256","key_offset","fields","flags","loop","calls","frames"))
              and h["calls"]=="1" and h["frames"]==cut["cut_frames"]=="260","different WIN host")
        sample=int(h["start"])*SPF
        xys=[z for z in frames if z["event"]==ev and z["role"]=="secondary"]
        check(len(xys)==2 and all(z["host"]==name and z["source"] in old_material and
              int(z["first"])==int(h["start"])+int(old_material[z["source"]]["first"]) and
              int(z["end"])-int(z["first"])==int(old_material[z["source"]]["frames"]) for z in xys)
              and len({z["source"] for z in xys})==2,"WIN footage")
        if ev not in LATER:
            prev_row=old.pop(ev)
            source=history.pop(ev)
            check(source["cut_sha256"]==cut["sha256"] and source["host_sha256"]==h["sha256"]
                  and source["parent_frame"]==h["start"] and source["request"]=="946"
                  and source["key_offset"]==h["key_offset"], "old WIN")
            check(prev_row["request"]=="946" and prev_row["source_sha256"]==snd["sha256"]
                  and prev_row["projected"]==str(sample) and prev_row["bus"]=="SE","WIN timing")
        result.append(dict(event=ev,host=name,cut_sha256=cut["sha256"],host_sha256=h["sha256"],request="946",
                           source_sha256=snd["sha256"],first=h["start"],origin_459=ev not in LATER,
                           picture_already_in="U151",audio_confirmed=False,
                           past_win=snd["samples"]-int(h["frames"])*SPF,
                           **timed(sample,snd["samples"],int(cuts[ev,"primary"]["cut_frames"])),
                           runtime_verified=False,render=False))
    check(not old and not history,"missing WIN")
    return result


def pictures(src,queue,sites,cuts):
    inputs=index(src.rows(642,"SOURCES"),"identity").copy()
    inputs.update(index(src.rows(649,desk.m.DELTA),"identity"))
    tracks=index(src.rows(635,"TRACKS"),"identity")
    selected={x["event"]for x in sites if x["role"]=="primary"}
    layers=[]
    origin=unique(sites,lambda x:(x["event"],x["identity"]))
    actors=unique(src.rows(320,"HOSTS"),bounds.host_key)
    checked=set()
    for x in src.rows(320,"LAYERS"):
        ev,i=x["event"],x["identity"]
        if not (i in queue or (ev in selected and x["role"]=="primary" and (x["width"],x["height"])==("512","416"))):
            continue
        row=inputs[i]
        h=actors[bounds.host_key(x)]
        cut=cuts[ev,x["role"]]
        a,b=prev.frames(x)
        check(x["source"]==row["name"] and x["source_frames"]==row["frames"] and row["size"]=="512x416"
              and (x["width"],x["height"])==("512","416") and x["status"]==h["status"]=="STRUCTURAL_KEY"
              and cut["address"]==h["address"] and cut["cut_offset"]==x["cut_offset"]
              and b-a==int(x["layout_frames"]) and int(h["start"])<=a<b<=int(h["start"])+int(h["frames"]),
              "parent bounds")
        if i not in checked:
            desk.v.check(Path(row["path"]),row["source_sha256"])
            checked.add(i)
        if i in queue:
            s=origin.pop((ev,i))
            check(prev.frames(s)==(a,b) and s["cut_sha256"]==cut["sha256"] and s["host_sha256"]==h["sha256"]
                  and s["host"]==x["host"] and x["role"]==s["role"] and row["source_sha256"]==queue[i]["source_sha256"]
                  and row["disposition"]=="CHECK_CONTEXT" and s["render"]=="False"
                  and s["source"]==row["name"] and row["path"]==queue[i]["source_file"],"old context changed")
            action="SHARED_BUTTON" if x["role"]=="secondary" else "SCENE_CONTEXT"
            held,under=s["held"],s["native_416"]
        elif i in tracks:
            z=tracks[i]
            check(z["event"]==ev and z["sha256"]==row["source_sha256"] and int(z["nonzero"])>0
                  and z["first_frame"]==x["first"] and z["end_frame"]==x["end"]
                  and z["use_embedded"]=="False" and row["disposition"]=="CHECK_AUDIO","embedded track")
            action,held,under="NONZERO_AUDIO","False",""
        else:
            check(row["cut_id"]=="U186" and row["disposition"]=="CURRENT_MATERIAL","unmapped piece")
            action,held,under="ALREADY_U186","False",""
        layers.append(dict(event=ev,identity=i,name=x["source"],role=x["role"],context=action,
                           host=x["host"],xy=x["xy"],blend=x["blend"],first=a,end=b,frames=int(row["frames"]),
                           source_minus_span=int(row["frames"])-(b-a),coexists_416=under,
                           source_sha256=row["source_sha256"],host_sha256=h["sha256"],cut_sha256=cut["sha256"],
                           held=held,sequence_claim=False,render=False))
    check(not origin and len(checked)==121 and len(layers)==179,"coverage")
    return layers,selected


def contexts(queue,layers):
    result=[]
    for i,r in sorted(queue.items()):
        uses=[x for x in layers if x["identity"]==i]
        check(uses and len(uses)==len({x["event"] for x in uses})
              and set(r["events"].split("|"))=={x["event"] for x in uses}, "incomplete use")
        role={x["role"] for x in uses}
        held=[x["event"] for x in uses if x["held"]=="True"]
        concurrent=[x["event"] for x in uses if x["coexists_416"]]
        if role=={"secondary"}:
            check(held and r["owner"]=="ac8002" and r["assessment"]=="HELD_CALLER","shared prompt")
            reason="SHARED_BUTTON_HELD_USE"
        else:
            check(role=={"primary"} and not held and
                  r["assessment"]==("BOTH_CONTEXTS" if concurrent else "NO_416_BASE"),"primary scope")
            reason="MIXED_WITH_416" if concurrent else "REVIEW_WITH_SCENE"
        result.append(dict(identity=i,name=r["name"],sha256=r["source_sha256"],reason=reason,
                           events=r["events"],held="|".join(held),concurrent_416="|".join(concurrent),
                           standalone=False,render=False,approved=False))
    return result


def audit(src):
    queue=index([x for x in src.rows(649,desk.m.PENDING) if x["check"]=="CHECK_EVENT_LAYER"],"identity")
    sites=[x for x in src.rows(645,"CONTEXTS") if x["identity"]in queue]
    meta=index(src.rows(320,"EVENTS"),"event")
    cuts=unique(src.rows(320,"CUTS"),lambda x:(x["event"],x["role"]))
    layers,events=pictures(src,queue,sites,cuts)
    usage=contexts(queue,layers)
    hosts=unique([x for x in src.rows(320,"HOSTS") if x["event"] in events|{"ac8000_001"}],key)
    direct=voice.geo.pinned({},src.root/"native416_direct_callbacks_v288_20261212/DIRECT.json",voice.sc.DIRECT)
    bindings=[x for x in src.rows(459,"BINDINGS") if x["event"]in events]
    clocks=index(src.rows(436,"CLOCKS"),"sha256")
    checked=set()
    pages=captions(src,events,hosts,cuts,direct,bindings,clocks,checked)
    plays=direct_plays(src,events,meta,bindings,clocks,checked)
    wins=victory(src,events,hosts,cuts,direct,bindings,clocks,checked)
    controls=[dict(x,apply_as_stop=False,render=False) for x in src.rows(454,"COMMANDS")
              if x["event"] in events and x["operation"]!="PLAY"]
    chains=[]
    for ev in sorted(events):
        picture=sorted([x for x in layers if x["event"]==ev],key=lambda x:(x["first"],x["end"],x["identity"]))
        pages_in=[x for x in pages if x["event"]==ev]
        se=[x for x in plays if x["event"]==ev]
        limit=int(cuts[ev,"primary"]["cut_frames"])
        chains.append(dict(event=ev,routes=meta[ev]["routes"],parent=limit,
                           first_pass="|".join(x["identity"] for x in picture),**window(picture,limit),
                           embedded=sum(x["context"]=="NONZERO_AUDIO" for x in picture),
                           mismatch=sum(bool(x["source_minus_span"]) for x in picture),
                           coexists_416=any(x["coexists_416"]for x in picture),
                           voice_requests="|".join(x["request"]for x in pages_in if x["mode"]=="REQUEST"),
                           missing_position=sum(x["clock"]=="MISSING" for x in pages_in),
                           continuations=sum(x["mode"]=="CONTINUATION"for x in pages_in),
                           overlong_voice=sum(bool(x["past_parent"]) for x in pages_in),
                           se="|".join(x["request"]for x in se if x["bus"]=="SE"),
                           ignore_bgm="|".join(x["request"]for x in se if x["bus"]=="BGM"),
                           win_request="946" if any(x["event"]==ev for x in wins) else "",
                           separate_material=False,scene_ready=False))
    stats=dict(version=650,pins=PINS,direct_sha256=voice.sc.DIRECT,source_ids=len(queue),placements=len(sites),
               callers=len({x["event"]for x in sites}),primary_events=len(events),
               types=Counter(x["context"]for x in layers),roles=Counter(x["assessment"] for x in queue.values()),
               caption_modes=Counter(x["mode"]for x in pages),origins=Counter(x["origin"]for x in pages),
               starts=Counter(x["comparison"]for x in pages if x["mode"]=="REQUEST"),
               command_buses=Counter(x["bus"]for x in plays),separate_win=len(wins),checked_audio=len(checked),
               control_types=Counter(x["operation"]for x in controls),
               embedded_sources=sum(x["context"]=="NONZERO_AUDIO" for x in layers),
               short_first_pass=sum(x["missing_in_parent"]>0 for x in chains),
               overlap=sum(x["overlap_in_parent"]>0 for x in chains),past_parent=sum(x["beyond_parent"]>0 for x in chains),
               new_approvals=0,render=False,complete=False,upload=False)
    check(stats["types"]=={"SCENE_CONTEXT":118,"SHARED_BUTTON":52,"NONZERO_AUDIO":7,"ALREADY_U186":2}
          and stats["roles"]=={"NO_416_BASE":108,"BOTH_CONTEXTS":2,"HELD_CALLER":2}
          and stats["caption_modes"]=={"REQUEST":68,"CONTINUATION":8,"EMPTY":6}
          and stats["command_buses"]=={"SE":59,"BGM":17}
          and stats["control_types"]=={"STOP_MASK":26,"STOP_CHANNEL":11,"OP4":8}
          and len(events)==33 and len(wins)==18 and {x["past_win"] for x in wins}=={7973}
          and {x["event"] for x in pages if x["clock"]=="MISSING"}=={"ac7211_018"}
          and {x["event"] for x in layers if x["source_minus_span"]}=={"ac7210_006","ac7210_007"}
          and {x["request"] for x in plays if x["duration_block"]=="True"}=={"2132"},"scope")
    return stats,{"SOURCE_DECISIONS":usage,"LAYER_CONTEXT":layers,"PRIMARY_SCENES":chains,
                  "PAGES":pages,"PLAY":plays,"WIN":wins,"CONTROLS":controls}


def run(root,mode):
    summary,tables=audit(prev.captions.Sources(root,PINS))
    prev.storage.publish(root,OUT,mode,summary,tables)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=cli.parse_args()
    run(args.root.resolve(strict=True),args.mode)
