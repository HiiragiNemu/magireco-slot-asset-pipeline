"""Separate a silent file from a silent program; preserve every selector slot and request."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import material_desk_v631 as prior
from . import audit_native416_pending_mana_audio as mana

s, v, m, base, check = prior.s, prior.v, prior.m, prior.base, prior.check
PINS = {**prior.mat.PINS,445:prior.desk.PINS[445],
        400:("native416_patch_fidelity_v400_20261213","3165A50379956563277C503275A4DB9A7CE4A3EF9B104140BF11F4DF73E3C45F"),
        405:("native416_ac0005_full_source_v405_20261213","8936106E5CB1FF9B1F1BA19D06779BA3943084EEA2F2B040D02D54B8959CE6EF"),
        537:("native416_counter_reentry_v537_20261216","5F582D15E5C687211224F4A3E00F6117623239F25E696BEEA07048FF45C61F71"),
        538:("native416_empty_voice_keys_v538_20261216","019C91494C5A3D2B2B36627F28AE26B99815C0461503FA92744BE8D6F71F5425"),
        612:("B站重投准备_v612_20261217","38A7AAADB44666A1F45A3EF53CF71EFBB2601F56E6D42586F5FF66D496A95169"),
        631:(prior.OUT.as_posix(),"705F14E2B9511F5D123C3FFD516CFF150043ECC5EE41EAE8131C58A8496AC6C8")}
OUT = "slot_material_context_v632_20261220"


def missing_key(x, evidence):
    check(x["event"]==evidence["event"]=="ac0401_021" and x["request"]==evidence["request"]=="4242"
          and x["host"]==evidence["host"] and x["host_sha256"]==evidence["host_sha256"]
          and x["timing"]=="MISSING_PARENT" and x["clock"]=="missing" and x["bus"]=="VOICE"
          and not x["start_sample"] and not x["parent_frame"] and evidence["key_count"]=="0"
          and evidence["state"]=="NO_SELECTION_ON_FRESH_LOAD" and not evidence["local_first"]
          and evidence["may_transfer"]==evidence["playback_proven"]=="False", "empty key != frame zero")


def validate_reentry(x, cells, receipt):
    label="ac4908_011"
    check(x["family"]==receipt["family"]=="ac4908" and x["row"]==receipt["row"]
          and x["assignments"]==receipt["registered"] and [p for p,e in cells if e==label]==["6","7"]
          and len(set(e for _,e in cells))==len(cells)-1 and receipt["event"]==receipt["final_event"]==label
          and receipt["col"]=="6" and receipt["effective"]=="7" and receipt["role"]=="SAME_EVENT_REENTRY"
          and receipt["observed"]==receipt["playback_proven"]=="False","unverified reentry")


def classify(voice, se, route_count, voiced):
    check(0 <= voiced <= route_count and route_count>0, "missing route")
    if voice:
        check(voiced==route_count,"missing dialogue")
        return "DIALOGUE_CONTEXT"
    if not se:
        check(voiced==route_count,"new silent scene requires independent inspection")
        return "OTHER_EVENT_SPEAKS"
    if voiced==route_count:
        return "EFFECT_WITH_VOICED_NEIGHBOUR"
    return "ALTERNATE_WITH_OR_WITHOUT_VOICE" if voiced else "EFFECT_ONLY_ROUTES_NOT_SILENT"


def scope(src):
    media=src.rows(631,"记录/素材与场景待判")
    trials=m.index(src.rows(631,"记录/试审_SOURCES"),"identity")
    events=m.index(src.rows(631,"记录/事件条件2966项"),"event")
    named=m.index(src.rows(493,"EVENTS"),"event")
    ledger=m.index(src.rows(631,base.SOURCES),"identity")
    clips={x["source_sha256"] for x in src.rows(631,base.CUTS)}
    packets=m.index(src.rows(500,"SOURCES"),"identity")
    embedded=m.index(src.rows(500,"AUDIO"),"identity")
    held={x["family"]for x in src.rows(631,base.HOLDS)}
    signed=m.index(media,"identity")
    check(len(signed)==799 and len(events)==2966 and len(trials)==16,"scope changed")
    by_event=defaultdict(list)
    for x in media:
        key=x["identity"]
        base.require_schedulable(x["owner"])
        z, raw = ledger[key], packets[key]
        check(x["owner"] not in held and not x["catalogue_id"] and
              x["mp4_sha256"] not in clips and x["material_state"]=="CHECK_MATERIAL_VS_SCENE"
              and all(z[k]==x[k]==raw[k] for k in ("name","owner","events","frames","path","mp4_sha256"))
              and x["render_allowed"]==x["story_credit"]==x["automatic_merge"]=="False",key)
        if int(raw["sfa_packets"]):
            check(embedded[key]["nonzero"]=="0" and embedded[key]["use_embedded"]=="False"
                  and int(embedded[key]["samples"])==int(x["frames"])*1600 and x["embedded"]=="ZERO",key)
        else:
            check(key not in embedded and x["embedded"]=="ABSENT",key)
        if key in trials:
            check(x["owner"]=="ac0910" and trials[key]["sha256"]==x["mp4_sha256"],"wrong trial")
        for e in x["events"].split("|"):
            event=events[e]
            check(event["family"]==x["owner"] and key in event["sources"].split("|")
                  and event["render_allowed"]==event["timing_approved"]=="False",e)
            by_event[e].append(key)
    check(len(by_event)==448 and sum(map(len,by_event.values()))==999, "source associations")
    # Verify existing MP4s using their pinned SHA and the previous per-frame ledger. No transcoding.
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda x:v.check(Path(x["path"]),x["mp4_sha256"]),media))
    reentry=m.index([x for x in src.rows(537,"VISITS") if x["role"]=="SAME_EVENT_REENTRY"
                     and x["event"]=="ac4908_011"],"row")
    programs, hits, repeated = {},defaultdict(list),[]
    for x in src.rows(493,"SELECTORS"):
        cells=[i.split(":") for i in x["assignments"].split("|")]
        selected={e for p,e in cells}
        if selected.isdisjoint(by_event):
            continue
        key=x["family"]+":"+x["row"]
        check(key not in programs and len(cells)==len({p for p,_ in cells})==int(x["cells"])
              and x["render_allowed"]==x["timeline_known"]=="False",key)
        if len(selected)!=len(cells):
            validate_reentry(x,cells,reentry[x["row"]])
            repeated.append(dict(x, interpretation="SAME_EVENT_REENTRY_NOT_TWO_FILMS",playback_proven=False))
        for p,e in cells:
            check(e in events and events[e]["family"]==x["family"],"orphan")
            if e in by_event:
                hits[e].append((key,x["row"]+":"+p))
        voices="|".join(dict.fromkeys(e for _,e in cells if int(events[e]["voice"])))
        programs[key]=dict(x,selector=key,voice_events=voices,repeat_counter=len(selected)!=len(cells))
    check(len(programs)==895 and len(repeated)==len(reentry)==76 and
          sum(map(len,hits.values()))==2343,"route associations")
    calls=defaultdict(list)
    for x in src.rows(445,"AUDIO_SITES"):
        if x["event"] in by_event:
            calls[x["event"]].append(x)
    audit,rows,aliases=[],[],[]
    for e,keys in by_event.items():
        event=events[e]
        check(set(event["selectors"].split("|"))=={p for _,p in hits[e]} and
              named[e]["selectors"]==event["selectors"],e)
        counts=Counter(x["bus"] for x in calls[e])
        check(counts==Counter(VOICE=int(event["voice"]),SE=int(event["se"]),BGM=int(event["bgm_excluded"])),e)
        def requests(bus):
            return "|".join(x["request"] for x in calls[e] if x["bus"]==bus)
        audit.append(dict(event=e,ids="|".join(keys),selector_positions=event["selectors"],
                          voice=requests("VOICE"),effects=requests("SE"),excluded_bgm=requests("BGM"),
                          condition=event["condition"],issue=event["issue"],render_allowed=False))
    for x in media:
        es=x["events"].split("|")
        possible={k for e in es for k,p in hits[e]}
        voiced=sum(bool(programs[k]["voice_events"]) for k in possible)
        action=classify(int(x["voice"]),int(x["se"]),len(possible),voiced)
        ref=signed[x["first_id"]]
        if x["identity"]!=x["first_id"]:
            check(all(ref[k]==x[k] for k in ("sequence","alpha_sha256","mp4_sha256","frames"))
                  and x["same_alpha_as_first"]=="True", "alias mismatch")
            def voices(y):
                return "|".join(z["request"] for e in y["events"].split("|") for z in calls[e] if z["bus"]=="VOICE")
            aliases.append(dict(identity=x["identity"],first=ref["identity"],sha256=x["mp4_sha256"],
                                event=x["events"],other=ref["events"],voice=voices(x),other_voice=voices(ref),
                                different_voice=voices(x)!=voices(ref),automatic_merge=False))
        rows.append(dict(identity=x["identity"],family=x["owner"],name=x["name"],events=x["events"],
                         sha256=x["mp4_sha256"],embedded=x["embedded"],context=x["context"],
                         options=len(possible),with_voice=voiced,action=action,
                         separate_review="S01" if x["identity"] in trials else "",material_admitted=False))
    sites=[q for e in by_event for q in calls[e]]
    check(Counter(x["bus"] for x in sites)==dict(VOICE=471,SE=524,BGM=32) and
          Counter(x["timing"] for x in sites)==dict(INSIDE_BOUNDS_ONLY=729,REVIEW_STOP_OR_CARRY=297,MISSING_PARENT=1),
          "changed cues")
    missing_key(s.one(sites,timing="MISSING_PARENT"),s.one(src.rows(538,"SITES"),event="ac0401_021",request="4242"))
    check(len(aliases)==4 and sum(q["different_voice"] for q in aliases)==3,"identity is not dialogue")
    check(Counter(q["action"] for q in rows)==dict(DIALOGUE_CONTEXT=633,OTHER_EVENT_SPEAKS=10,
          EFFECT_WITH_VOICED_NEIGHBOUR=69,ALTERNATE_WITH_OR_WITHOUT_VOICE=67,EFFECT_ONLY_ROUTES_NOT_SILENT=20),
          "unmapped review")
    return {"FILES":rows,"EVENTS":audit,"ROUTES":list(programs.values()),"CALLS":sites,
            "ALIASES":aliases,"REENTRY":repeated}


def older(src):
    origin={z["family"] for z in src.rows(631,base.FAMS) if z["disposition"]=="NONE_ORIGIN_CHECK"}
    old=m.index([z for z in src.rows(405,"FIRST_WATCH") if z["edition"]=="none"],"family")
    existing=m.index(src.rows(612,"另外11组无字幕_仅索引"),"编号")
    check(len(origin)==11 and origin==set(old)==set(existing),"historical scope")
    ledger=m.index(src.rows(631,base.SOURCES),"identity")
    raw=m.index(src.rows(308,"ALL_SOURCES"),"identity")
    cuts=m.index(src.rows(631,base.CUTS),"source_sha256")
    old_ids={z["identity"] for z in src.rows(400,"CHECKS") if z["group"]=="20"}
    check(len(old_ids)==7 and all(raw[k]["mp4_sha256"] in cuts for k in old_ids) and
          {cuts[raw[k]["mp4_sha256"]]["id"] for k in old_ids}=={"M144","U207"}, "older edition overlap")
    extra=src.rows(631,"记录/提示与尾卡")
    check(old_ids.isdisjoint(x["identity"] for x in extra) and
          all(raw[k]["mp4_sha256"]!=x["mp4_sha256"] for k in old_ids for x in extra), "M151 overlap")
    programs=[]
    for fam,x in old.items():
        ref=existing[fam]
        path=v.check(Path(ref["当前入口"]),ref["原清单SHA256"])
        check(ref["原清单SHA256"]==x["sha256"] and path.samefile(x["source_file"])
              and path.samefile(x["review_file"]),fam)
        meta=s.film.probe(path)
        n=int(x["frame_count"])
        check((meta["width"],meta["height"],meta["frames"])==(416,232,n) and
              meta["audio"][2]=="1/48000",fam)
        pcm=np.frombuffer(v.run(*s.film.FF,"-i",path,"-map","0:a:0","-f","s32le","-"),"<i4").reshape(-1,2)
        nonzero=int(pcm.any(axis=1).sum())
        delta=meta["audio"][1]-n*1600
        check(delta==(-32 if fam=="ac4003" else 0) and bool(nonzero)==(fam in ("ac0005","ac4913")),fam)
        programs.append(dict(group=x["group"],family=fam,title=x["title"],path=str(path),sha256=x["sha256"],
                             frames=n,audio_samples=meta["audio"][1],nonzero_samples=nonzero,difference=delta,
                             counts_in_review=False,origin="not inferred from audio",auto_publish=False))
    items=[x for x in ledger.values() if x["owner"] in origin and x["material_state"]=="OUTSIDE_PENDING_MATRIX"]
    packs={z["identity"].split(":")[0]:z["container"] for z in src.rows(500,"SOURCES")}
    def probe(x):
        k=x["identity"]
        z=raw[k]
        path=v.check(Path(x["path"]),x["mp4_sha256"])
        check(z["mp4_sha256"]==x["mp4_sha256"] and z["path"]==str(path) and
              z["disposition"]=="NAMED_EDGE_ONLY_NOT_A_TIMELINE",k)
        with Path(packs[k.split(":")[0]]).open("rb") as f:
            f.seek(int(z["offset"]))
            buf=f.read(int(z["size"]))
        check(s.shoot.ogg.sha(buf)==z["raw_sha256"],k)
        n=int(x["frames"])
        count=mana.packets(buf,n)
        ticks=mana.mp4(path.read_bytes(),n,bool(count))
        sound=mana.measure((dict(z,frames=n),buf)) if count else {}
        check(not count or (x["owner"]=="ac4913" and count==n+2 and sound["nonzero"]==0),k)
        return dict(identity=k,source=x["name"],family=x["owner"],events=z["type3"],frames=n,
                    path=str(path),sha256=x["mp4_sha256"],raw_sha256=z["raw_sha256"],extra_ticks=ticks,
                    embedded_packets=count,pcm=sound.get("pcm_sha256",""),nonzero=sound.get("nonzero",""),
                    auto_material=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        sources=list(pool.map(probe,items))
    check(len(sources)==35 and sum(bool(x["embedded_packets"]) for x in sources)==4,"outside count")
    return {"NONE_CHECK":programs,"OUTSIDE_NAMED":sources}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=parser.parse_args()
    root=args.root.resolve(strict=True)
    target=root/OUT
    if args.mode=="build":
        check(not target.exists(),target)
    src=base.captions.Sources(root,PINS)
    tables={**scope(src),**older(src)}
    stats=dict(version=632,pins=PINS,counts={name:len(rows)for name,rows in tables.items()},
               contexts=Counter(z["action"] for z in tables["FILES"]),repeated_ids=4,distinct_sequences=795,
               decision="No mute conversion. Keep trial and prior approvals separate.",
               new_media=0,uploaded=False,review=src.doc(631,"记录/SUMMARY")["groups"])
    docs={"SUMMARY.json":json.dumps(stats,ensure_ascii=False,indent=2)+"\n"}
    print(stats["counts"],flush=True)
    if args.mode=="plan":
        return

    def verify(path):
        sums=v.read_manifest(path/"SHA256SUMS.txt")
        check(set(sums)=={name+".csv" for name in tables}|set(docs) and
              {p.name for p in path.iterdir()}==set(sums)|{"SHA256SUMS.txt"}, "scope")
        for name,value in sums.items():
            v.check(path/name,value)
        for name,rows in tables.items():
            check(base.captions.read_csv(path/(name+".csv"))==[{k:str(val)for k,val in x.items()}for x in rows],name)
        check((path/"SUMMARY.json").read_text("utf-8")==docs["SUMMARY.json"],"summary")
    if args.mode=="build":
        with TemporaryDirectory(prefix=".v632-", dir=root) as tmp:
            stage=Path(tmp)/"evidence"
            stage.mkdir()
            for name,rows in tables.items():
                v.save_rows(stage/(name+".csv"),rows)
            (stage/"SUMMARY.json").write_text(docs["SUMMARY.json"],encoding="utf-8")
            files=sorted(stage.iterdir())
            with (stage/"SHA256SUMS.txt").open("x",encoding="utf-8") as f:
                f.writelines(f"{v.sha(p)}  {p.name}\n"for p in files)
            verify(stage)
            check(not target.exists(),target)
            stage.rename(target)
    verify(target)
    print(args.mode,"PASS",v.sha(target/"SHA256SUMS.txt"))


if __name__=="__main__":
    main()
