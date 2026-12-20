"""Audit source tails. Local frame markers are not evidence of runtime stop or carry."""
import argparse
import json
from pathlib import Path

import numpy as np

from . import slot_scene_material_edges_v650 as p
from . import slot_exit_audio_v624 as au
from . import material_desk_v649 as old

OUT = "slot_source_tail_check_v651_20261220"
PINS = {k:p.PINS[k] for k in (320,436,454,459,649)}
PINS[650] = (p.OUT,"FFBAA0FD5C2026EF32446E7C7886E696C151EE1D02D7342D0396C3D129104FDF")
DRAFT = Path(__file__).parent/"translations/ac4907_native416_listening_v608.json"
BOUND = "7327D67E8108436CB1DDAE8835E024892FF0116319F7AA53E24DE229951732F5"
check,index = p.check,p.index
TARGETS = {"ac0504_015":("6379",36,180), "ac2201_005":("9737",180,267),
           "ac2202_005":("9737",180,267),"ac2203_003":("9737",180,250),"ac4907_005":("7269",6,220)}
LABELS = {"6379":"做饭的照片 · 第二页仍有实词","9737":"三条路线共用 · 末尾仍有发声，逐字未定",
          "7269":"想出办法 · 句后回声（只供核听）"}


def measure(wave, sample):
    check(0<=sample<len(wave),"outside signal")
    levels,tail = au.power_windows(wave[sample:])
    return dict(local_sample=sample,remaining=len(wave)-sample,windows=len(levels),
                over36=int((levels>=10**-3.6).sum()),over30=int((levels>=1e-3).sum()),
                partial=len(tail))


def end42(wave):
    peak=np.max(np.abs(wave),axis=1)
    check(np.isfinite(peak).all(),"invalid levels")
    # Match v602: RMS of the louder channel at each sample, not a single peak.
    frames=np.pad(peak.astype(np.float64),(0,-len(peak)%1600)).reshape(-1,1600)
    above=np.flatnonzero(np.mean(frames**2,axis=1)+1e-14>=10**(-42/10))
    return int(above[-1]+1) if len(above) else 0


def route_positions(a,b):
    targets={x["kind"]for x in a if x["event"] in TARGETS}
    direct,other={},{}
    for x in a:
        if x["kind"] in targets:
            for tag in filter(None,x["routes"].split("|")):
                k=tuple(map(int,(x["kind"]+":"+tag).split(":")))
                check(k not in direct,"multiple owners")
                direct[k]=x["event"],x["key"]
    for x in b:
        for tag in filter(None,x["selector_visits"].split("|")):
            if tag.split(":")[0] in targets:
                k=tuple(map(int,tag.split(":")))
                check(k not in other,"ambiguous selector")
                other[k]=x["event"],x["event_key"]
    check(other==direct,"selector mismatch")
    result=[]
    for (kind,row,i),(event,key) in sorted(direct.items()):
        if event not in TARGETS:
            continue
        check(not any(k[:2]==(kind,row) and k[2]>i for k in direct),"listed successor")
        result.append(dict(event=event,key=key,kind=kind,row=row,position=i,boundary="END_OF_SELECTOR",
                           runtime_exit_known=False,render=False))
    return result


def compare(voice,se,start,stop):
    left=voice[start-288000:stop-288000]
    right=se[start:stop]
    check(start>=288000 and stop>start and len(left)==len(right)==stop-start,"unaligned")
    power=lambda x:np.mean(np.square(x.astype(np.float64)))
    return round(float(10*np.log10(power(left)/power(right))),3)


def audit(src):
    old.v.check(DRAFT,BOUND)
    trial=next(x for x in json.loads(DRAFT.read_bytes())["cues"] if x["request"]=="7269")
    pages=[x for x in src.rows(649,old.m.WORDS) if x["request"]=="6379"]
    check([x["first"]for x in pages]==["36","155"] and pages[1]["key_end"]=="185"
          and trial["pages"][-1]["end"]==243 and trial["scope"]=="DEFERRED_512_TEXT_ONLY","page sources")
    controls=[x for x in src.rows(454,"COMMANDS") if x["event"] in TARGETS and
              x["operation"].startswith("STOP") and "8" in x["nominal_slots_1"].split("|")]
    check(sorted((x["event"],x["request"],x["delay_ms"])for x in controls)==
          [(key,"75","0")for key in ("ac2201_005","ac2202_005","ac4907_005")],"slot 8 stop")
    positions=route_positions(src.rows(320,"EVENTS"),src.rows(454,"EVENTS"))
    check(len(positions)==21 and {x["event"]for x in positions}==TARGETS.keys(),"missing position")
    plays=[x for x in src.rows(459,"BINDINGS") if x["event"] in TARGETS]
    voices=index([x for x in plays if x["bus"]=="VOICE"],"event")
    clocks=index(src.rows(436,"CLOCKS"),"sha256")
    scenes=index(src.rows(650,"PRIMARY_SCENES"),"event")
    captions=index([x for x in src.rows(650,"PAGES") if x["event"] in TARGETS and x["request"]],"event")
    cache={}
    def wave(row):
        sha=row["source_sha256"]
        loc=clocks[sha]
        check(loc["eos"]==row["length"],"trim")
        if sha not in cache:
            cache[sha]=p.voice.exact(Path(loc["path"]),sha,int(row["length"]))
        return cache[sha]
    unique,marks,ratios,observations={ },[],[],[]
    for event,(request,first,parent) in TARGETS.items():
        x=voices[event]
        check(x["request"]==request and x["nominal"]==x["projected"]==str(first*1600) and
              x["parent_frames"]==str(parent) and x["slot"]=="8" and x["origin"]=="primary","voice timing")
        sound=wave(x)
        sha=x["source_sha256"]
        row=pages[0] if request=="6379" else captions[event]
        check(row["source_sha256"]==sha and x["host"]==row["host"] and row["first"]==str(first),"voice label")
        if event in scenes:
            check(scenes[event]["parent"]==str(parent) and scenes[event]["scene_ready"]=="False","scope")
        if request=="7269":
            check(trial["source_sha256"]==sha and trial["host_sha256"]==row["host_sha256"],"draft source")
        if request=="9737":
            check(row["origin"]=="LABEL_ONLY" and not row["exact_ja"],"revisit subtitle coverage")
        observations.append(dict(event=event,request=request,first=first,parent=parent,host_sha256=row["host_sha256"],
                                 source_sha256=sha,slot8_stop_at_zero=any(y["event"]==event for y in controls),
                                 post_start_stop_proven=False,render=False,approved=False))
        if request not in unique:
            ja,zh="",""
            if request=="6379":
                check(pages[1]["source_sha256"]==sha,"page continuation")
                ja,zh=pages[1]["ja"],pages[1]["zh"]
            elif request=="7269":
                ja,zh=trial["ja"],trial["zh"]
            unique[request]=dict(request=request,title=LABELS[request],path=clocks[sha]["path"],source_sha256=sha,
                                 samples=len(sound),first=first,last_42_exclusive=first+end42(sound),
                                 ja_draft=ja,zh_draft=zh,transcript_complete=False,render=False)
        check(unique[request]["source_sha256"]==sha,"different audio")
        bounds=[("父画面末",parent)]
        if request=="6379":
            bounds.append(("第二页末",int(pages[1]["key_end"])))
        elif request=="9737":
            bounds.append(("前景首遍末",int(scenes[event]["first_pass_end"])))
        else:
            bounds.append(("试稿末",first+trial["pages"][-1]["end"]))
        for reason,bound in bounds:
            marks.append(dict(event=event,request=request,source_sha256=sha,frame=bound,reason=reason,
                              **measure(sound,(bound-first)*1600)))
        if request=="9737":
            se,=[y for y in plays if y["event"]==event and y["bus"]=="SE"]
            check(se["nominal"]==se["projected"]=="0","SE origin")
            for lo,hi in [(180*1600,250*1600),(250*1600,267*1600),(267*1600,292*1600),
                          (292*1600,first*1600+len(sound))]:
                ratios.append(dict(event=event,se=se["request"],se_sha256=se["source_sha256"],voice_sha256=sha,
                                   first_sample=lo,stop_exclusive=hi,voice_minus_se_db=compare(sound,wave(se),lo,hi),
                                   runtime_mix=False))
    effect,=[x for x in plays if x["request"]=="1799" and x["bus"]=="SE"]
    se_end=[dict(clock=key,source_sha256=effect["source_sha256"],request="1799",
                 **measure(wave(effect),220*1600-int(effect[key])))for key in ("nominal","projected")]
    check([(x["remaining"],x["over36"]) for x in se_end]==[(77073,0),(77601,0)],"SE tail")
    check([x["last_42_exclusive"] for x in unique.values()]==[252,319,249] and
          [x["over36"] for x in marks]==[222,205,165,80,165,80,220,80,29,0] and
          [x["voice_minus_se_db"] for x in ratios]==[-7.872,4.194,16.494,25.211]*3,"different measurements")
    summary=dict(version=651,pins=PINS,draft=BOUND,voices=3,events=5,source_files=len(cache),routes=len(positions),
                 slot8_entry_stops=len(controls),included_bgm=0,runtime_confirmed=False,rendered=0,new_approvals=0)
    return summary,dict(TRACKS=list(unique.values()),ROUTES=positions,EVENTS=observations,MARKS=marks,
                        COMPARISON=ratios,SE_TAIL=se_end)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=cli.parse_args()
    root=args.root.resolve(strict=True)
    p.prev.storage.publish(root,OUT,args.mode,*audit(p.prev.captions.Sources(root,PINS)))
