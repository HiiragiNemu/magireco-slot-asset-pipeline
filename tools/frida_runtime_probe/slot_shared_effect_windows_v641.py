"""Project named layer evidence onto 416 pending events without changing release authorization."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path

from . import material_desk_v640 as desk
from . import slot_cut_boundaries_v639 as q

v,w,check,one=desk.v,desk.w,desk.check,q.one
OUT="slot_shared_effect_windows_v641_20261220"
PINS={k:w.h.desk.PINS[k]for k in (320,436,459,472,626)}
PINS.update({406:("native416_entry_effects_v406_20261213","6524322A96D241136389C8ADE7A824A7A89BDCAF5AE315EDB31863EB451A672E"),
             407:("native416_ac0908_entry_premia_v407_20261213","52462FDA201D433D6ED266F59D68945B0C98CE03A7123A1EB7ACBEB2E56B980E"),
             434:("native416_ac0914_rumor_coverage_v434_20261214","E62D60694F41A30F7AC3EF702EB874F141A1204D7BFA5FC524D1E75A2166E3DE"),
             435:("native416_ac0914_rumor_review_v435_20261214","24EB76D332C2601DDEE8A8FDA9A42498970349E28FB273C3FD0B8E8C186CC3A6"),
             632:q.PINS[632],633:desk.t.PINS[633],636:q.PINS[636],
             640:(desk.OUT.as_posix(),"65F4636F1DB2C4153FE5C5A7E3982AA3396929EA6C5E61980681F3229BDFAA29")})
A115="ac0908_016_event_composition_authority_v115_20260823/AC0908_016_EVENT_COMPOSITION_AUTHORITY.json"
H115="F08447CB43C9F6FAA61923A3464ACD256C5579444DC01EE5BC971F80A58E07F0"
H114="F6185C433BB1266315939B2C2AE312A03D94BFA8E1C0DD4167BECE205E2A261B"
PRE="ac8040_premia_EF"
FILES={
    PRE:("7CF31D649A7D92A89CA274E7045565FB42EB517685055E5A47851A30893A39F2",260,"patch:1805","patch:1806"),
    "ac8040_ac4910_shouri_EF_small":("AF50DD84F4FA2933860EB20DBEEDB87461DE19FB8678CD95648D0C8C8ACEFC2D",260,"patch:1801","patch:1802"),
    "ac1204_sub_EF_S":("BBA84032BFB90AFA22AB4F2ADCC0A32AE9C8EE541FAD1E8C160761AE5799BC29",120,"main:2843","main:2844"),
    "ac1204_sub_EF_L":("ADA769F4E0176BD91DA9E45AFB18B64EA8E540A0312DB14C397B982158EA044F",120,"main:2841","main:2842")}
CORE={"ac0101_026","ac0402_015","ac0403_021","ac0910_008"}


def intersect(first,end,limit):
    check(0<=first<end and limit>0,"invalid source interval")
    return max(0,min(end,limit)-first)


def named_evidence(root, by_name):
    authority=json.loads(v.check(root/A115,H115).read_bytes())
    layer_path=Path(authority["inputs"]["movie_layer_authority"])
    check(layer_path.resolve().is_relative_to(root),"foreign metadata")
    resolved=json.loads(v.check(layer_path,H114).read_bytes())
    ref=one(resolved["z2d_chunks"],name=PRE)
    host=Path(ref["path"])
    check(host.resolve().is_relative_to(root) and host.name==PRE+".z2d","wrong shared layer")
    v.check(host,FILES[PRE][0])
    check(resolved["binary"]["inherited_sha256"]==authority["exact_slot_binary"]["inherited_sha256"]
          and ref["movie_layers"]==authority["movie_layer_schedule"]["premia"] and ref["movie_layer_count"]==4
          and authority["assertions"]["premia_add_layers_unloadable_in_exact_binary"] is True,"layer proof")
    for i,layer in enumerate(ref["movie_layers"]):
        name=layer["cri_lookup_base_name"]
        expected=PRE+("_add" if i<2 else "")+("_LP" if i%2 else "")
        check(name==expected and layer["z2d_reference"]==expected+".dgm" and
              layer["start_frame"]==(60 if i%2 else 0) and layer["end_frame_inclusive"]==(259 if i%2 else 59)
              and layer["authored_blend_enum"]==(2 if i<2 else 0),"layer identity")
        if i<2:
            check(layer["compiled_table_present"] is False and layer["compiled_table_index"] is None
                  and name not in by_name and layer["runtime_load_disposition"]=="UNREACHABLE_LOADUSMFILEBYNAME_RETURNS_FALSE",
                  "unbound no longer absent")
        else:
            check(layer["compiled_table_present"] is True and layer["runtime_load_disposition"]=="LOADABLE_BY_EXACT_NAME"
                  and layer["compiled_table_index"]==int(by_name[name]["index"])
                  and by_name[name]["identity"]==FILES[PRE][i],"unexpected loaded name")
    return dict(inherited_binary=resolved["binary"]["inherited_sha256"],authority=A115,sha256=H115,
                layer_path=str(layer_path),layer_sha256=H114,shared_name=str(host),shared_sha256=FILES[PRE][0])


def project(host,layers,by_name):
    key=host["host"]
    digest,n,intro,loop=FILES[key]
    start,limit=int(host["start"]),int(host["cut_frames"])
    check(host["sha256"]==digest and int(host["frames"])==n and int(host["loop"])==60
          and host["role"]=="primary" and host["status"]=="STRUCTURAL_KEY" and
          host["calls"]==host["layout_delta"]==host["cut_offset"]=="0" and host["layers"]=="4"
          and 0<=start<limit and len(layers)==4,"mismatched host")
    add_loop="_LP_add" if key.startswith("ac1204_") else "_add_LP"
    absent=[]
    for i,(x,suffix) in enumerate(zip(sorted(layers,key=lambda y:y["element"]),["_add",add_loop,"","_LP"],strict=True)):
        a,b=((60,n) if i%2 else (0,60))
        check(all(x[k]==host[k]for k in ("host","address","role","event","cut","cut_frames","family"))
              and x["source"]==x["authored"]==key+suffix and x["element"]==hex(0x70000000+i)
              and int(x["first"])==start+a and int(x["end"])==start+b and int(x["layout_frames"])==b-a
              and x["opacity"]=="1.0" and x["blend"]==("2" if i<2 else "0"),"timeline drift")
        if i<2:
            check(not x["identity"] and x["source"] not in by_name and x["status"]=="NO_TABLE_NAME","renamed source")
            absent.append(x["source"])
        else:
            s=by_name[x["source"]]
            check(x["status"]=="STRUCTURAL_KEY" and x["identity"]==s["identity"]==FILES[key][i]
                  and int(s["frames"])==b-a and s["frames"]==x["source_frames"] and
                  s["dims"]==x["width"]+"x"+x["height"],"bad peer")
    return dict(host=key,host_sha256=digest,first=start,first_lp=start+60,first_pass_end=start+n,
                parent_frames=limit,inside_intro=intersect(start,start+60,limit),inside_lp=intersect(start+60,start+n,limit),
                remaining_after_first_pass=max(0,limit-start-n),outside_first_pass=max(0,start+n-limit),
                absent_names="|".join(absent),normal_files=intro+"|"+loop,
                evidence="EXACT_NAME_UNLOADABLE" if key==PRE else "INDEX_ABSENCE_ONLY",
                remap_observed=False,substitute=False,loop_inferred=False,render=False)


def windows(src):
    index=src.rows(633,"INDEX")
    need={x for _,_,i,j in FILES.values()for x in (i,j)}
    by_name=w.m.index(index,"name")
    check(len(index)==7801,"source count")
    authority=named_evidence(src.root,by_name)
    clips=[]
    for x in src.rows(633,"OTHER"):
        if x["identity"] not in need:
            continue
        scan=w.source_images(dict(x,sha256=x["source_sha256"],frames=int(x["frames"]),
                                  sequence=x["frame_sequence"],payload=x["payload_sequence"]))
        check(scan["source_audio"] in ("absent","zero"),"unexpected audio")
        clips.append(dict(identity=x["identity"],name=x["name"],size=x["dims"],frames=x["frames"],path=x["path"],
                     sha256=x["source_sha256"],sequence=x["frame_sequence"],audio=x["audio"],promote=False))
    check(len(clips)==len(need)==8,"base files")
    pending={x["event"]:x for x in src.rows(632,"EVENTS") if "MISSING_LAYER" in x["issue"]}
    check({x["event"]for x in pending.values()if x["issue"]=="MISSING_LAYER"}==CORE,"scope")
    primary=w.m.index([x for x in src.rows(320,"CUTS")if x["role"]=="primary"],"event")
    by_site=defaultdict(list)
    no_id=set()
    for x in src.rows(320,"LAYERS"):
        if x["host"] in FILES:
            by_site[x["event"],x["host"]].append(x)
        if x["event"]in pending and not x["identity"]:
            no_id.add((x["event"],x["host"],x["source"]))
    records=[]
    for h in src.rows(320,"HOSTS"):
        if h["host"] not in FILES:
            continue
        event=h["event"]
        layer=project(h,by_site[event,h["host"]],by_name)
        cut=primary[event]
        check(all(cut[k]==h[k]for k in ("family","cut","address","cut_frames")),"cut key")
        if h["host"]==PRE:
            old=one(src.rows(406,"PREMIA"),event=event)
            check(int(old["first"])==layer["first_lp"] and int(old["within_parent"])==layer["inside_lp"]
                  and old["runtime_display_verified"]=="False","old projected envelope")
        issue=pending[event]["issue"]if event in pending else "OUTSIDE_632"
        records.append(dict(event=event,family=h["family"],cut_sha256=cut["sha256"],issue=issue,**layer))
    check(len(w.m.index(records,"event"))==48 and len(pending)==35 and
          {(x["event"],x["host"],n) for x in records if x["event"] in pending for n in x["absent_names"].split("|")}
          ==no_id and len(no_id)==70,"unexplained missing site")
    return authority,clips,records


def cases(src,records):
    """Check all four events tagged ONLY missing_layer against independent audio and remaining picture constraints."""
    samples=w.m.index(src.rows(436,"CLOCKS"),"sha256")
    by_name=w.m.index(src.rows(633,"INDEX"),"identity")
    sounds,signals,notes=[],{},[]
    for event in sorted(CORE):
        win=one(records,event=event)
        check(win["host"]==PRE,"wrong effect")
        layers=[x for x in src.rows(320,"LAYERS") if x["event"]==event and x["host"]!=PRE]
        pos=0
        for layer in sorted(layers,key=lambda x:int(x["first"])):
            item=by_name[layer["identity"]]
            check(layer["role"]=="primary" and item["dims"]=="416x232" and item["name"]==layer["source"]
                  and pos==int(layer["first"]) and pos+int(item["frames"])==int(layer["end"]),"foreground")
            pos=int(layer["end"])
            v.check(Path(item["path"]),item["source_sha256"])
        for x in src.rows(632,"CALLS"):
            if x["event"]!=event:
                continue
            cue=one(src.rows(459,"BINDINGS"),event=event,request=x["request"])
            digest=x["sha256"]
            check(cue["bus"]==x["bus"]in ("SE","VOICE") and cue["nominal"]==cue["projected"]==x["start_sample"]
                  and cue["source_sha256"]==digest and x["cut_sha256"]==win["cut_sha256"]
                  and cue["length"]==x["samples"] and cue["blocked"]=="False","cue binding")
            first,end=int(x["start_sample"]),int(x["end_sample"])
            if digest not in signals:
                signals[digest]=q.decode((digest,(Path(samples[digest]["path"]),int(x["samples"]))))[1]
            check(first+len(signals[digest])==end<=win["parent_frames"]*q.SPF,"sample length")
            page={}
            if x["bus"]=="VOICE":
                host=one(src.rows(320,"HOSTS"),event=event,host=x["host"])
                page=one(src.rows(472,"PAGES"),host=x["host"],request=x["request"])
                check(host["sha256"]==x["host_sha256"]==page["sha256"]
                      and int(host["start"])*q.SPF==first and host["status"]=="STRUCTURAL_KEY","caption placement")
            sounds.append(dict(event=event,request=x["request"],bus=x["bus"],slot=cue["slot"],sha256=digest,
                           file=samples[digest]["path"],first=first,end=end,nonzero_after_foreground=q.measure(
                           signals[digest],first,pos*q.SPF)["nonzero"],origin=page.get("origin",""),
                           text=page.get("text",""),host_sha256=x["host_sha256"],render=False))
        voices=[s for s in sounds if s["event"]==event and s["bus"]=="VOICE"]
        collisions=[]
        for a,b in combinations(voices,2):
            lo,hi=max(a["first"],b["first"]),min(a["end"],b["end"])
            if lo>=hi:
                continue
            both=int((signals[a["sha256"]][lo-a["first"]:hi-a["first"]]&
                      signals[b["sha256"]][lo-b["first"]:hi-b["first"]]).sum())
            collisions.append((a["request"],b["request"],a["slot"]==b["slot"],hi-lo,both))
        reasons={"ac0101_026":"SHARED_SLOT_AND_LABEL_ONLY","ac0402_015":"DISTINCT_SIMULTANEOUS_VOICES_AND_LABEL_ONLY",
                 "ac0403_021":"PICTURE_END_BEFORE_PARENT","ac0910_008":"TRIAL_ONLY_CLEAN_WITHOUT_PREMIA"}
        notes.append(dict(event=event,foreground_frames=pos,parent_frames=win["parent_frames"],
                          picture_minus_parent=pos-win["parent_frames"],parent_sha256=win["cut_sha256"],
                          foreground_ids="|".join(x["identity"] for x in layers),
                          named_voices="|".join(x["request"] for x in voices),
                          text_gaps="|".join(x["request"]for x in voices if x["origin"]!="EXACT"),
                          overlap_json=json.dumps(collisions),constraint=reasons[event],approved=False,render=False))
    check([x["picture_minus_parent"]for x in notes]==[0,0,-20,4] and
          [x["text_gaps"] for x in notes]==["4501","3946","",""] and
          [json.loads(x["overlap_json"])[0][2:4]for x in notes[:2]]==[[True,3327],[False,43647]]
          and all(x["overlap_json"]=="[]"for x in notes[2:]) and len(sounds)==12,"recheck cut constraints")
    return sounds,notes


def releases(src,records):
    out=[]
    rows=src.rows(640,desk.base.ROSTER)
    for group,event,ver,expected in [("01","ac0908_016",407,(60,120)),("05","ac0914_018",435,(60,91)),
                                      ("S01","ac0910_008",626,(60,85))]:
        win=one(records,event=event)
        check((win["inside_intro"],win["inside_lp"])==expected and win["host"]==PRE,"reference window")
        if ver==626:
            omitted=src.rows(626,"OMITTED_FX")
            chapter=one(src.rows(626,"SHOTS"),event=event)
            start=int(chapter["first"])
            check(len(omitted)==4 and all(z["event"]==event and z["host"]==PRE for z in omitted)
                  and chapter["cut_sha256"]==win["cut_sha256"] and int(chapter["once"])==149,"foreground trial")
        else:
            proof=src.doc(ver,"PRODUCTION_VERIFICATION")
            if ver==407:
                chapter,=[x for x in proof["chapters"]if x["cut"]==event]
                check(proof["premia_layer_frames"]==list(expected) and not proof["runtime_playback_verified"],"cooking")
            else:
                chapter=one(src.rows(435,"CHAPTERS"),event=event)
                layers=[x for x in src.rows(434,"LAYERS") if x["event"]==event and x["host"]==PRE]
                check(len(layers)==4 and [int(x["shown_end"])-int(x["first"]) for x in layers
                      if x["skip"]=="False"]==list(expected) and chapter["cut_sha256"]==win["cut_sha256"],"rumor")
            start=int(chapter["start_frame"])
            check(int(chapter["end_frame_exclusive"])-start==win["parent_frames"],"timeline")
        for edition in ("none","ja","zh"):
            item=one(rows,group=group,edition=edition)
            v.check(Path(item["path"]),item["sha256"])
            if ver!=626 and edition=="none":
                check(one(proof["media"],edition="none")["sha256"]==item["sha256"],"reference changed")
            out.append(dict(group=group,event=event,edition=edition,path=item["path"],sha256=item["sha256"],
                       prior=ver,chapter_start=start,projected_effect_first=start+win["first"],
                       projected_effect_end=start+win["parent_frames"],included_in_reference_edit=ver!=626,
                       verified_edit_sha=ver!=626 and edition=="none",observed_on_device=False,
                       extra_approval=False,upload=False))
    return out


def run(root,mode):
    src=w.base.captions.Sources(root,PINS)
    authority,clips,records=windows(src)
    sounds,notes=cases(src,records)
    current=releases(src,records)
    stats=dict(version=641,pins=PINS,authority=authority,shared_windows=len(records),
               events_632=sum(x["issue"]!="OUTSIDE_632"for x in records),
               exact_name_cases=sum(x["host"]==PRE and x["issue"]!="OUTSIDE_632"for x in records),
               all_hosts=Counter(x["host"]for x in records),unproven_remaps=True,
               primary_recheck=len(notes),review_files=len(current),render=False,uploaded=False,human_approved=False)
    w.z.publish(root,OUT,mode,stats,{"WINDOWS":records,"FILES":clips,"RECHECK":notes,"SOUNDS":sounds,"RELEASES":current})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=p.parse_args()
    run(args.root.resolve(strict=True),args.mode)
