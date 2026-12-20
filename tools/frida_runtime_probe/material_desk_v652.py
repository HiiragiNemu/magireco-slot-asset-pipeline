"""Build, verify and switch a single material shelf; do not mutate any previous release."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote

from . import material_counters_v652 as m
from . import material_counter_ui_v652 as ui
from . import slot_source_tail_check_v651 as tail

old,desk,base,v,index,check = m.old,m.desk,m.base,m.v,m.index,m.check
OUT,REVIEW,BOOK = m.OUT,old.REVIEW,old.BOOK
STAGE = ".v652-counters-20261220"
TOP = "记录/副屏与计数旧文件"
PINS = {**m.PINS,651:(tail.OUT,"B735C92AFA0DCFB7333A0C875614445D83FDB0DE4018A046856ECC10259969C2")}


def tables_for(src,stage,plan,media):
    parts,anchors,decisions,changes=plan
    mapped,products=media
    new=index(products,"group")
    tables={p[:-4]:src.rows(649,p[:-4]) for p in src.indices[649] if p.endswith(".csv")}
    tables.update({m.TABLE:parts,m.POINTS:anchors,m.TREE:decisions,m.QA:products,m.REMAP:mapped,
                   ui.TRACKS:src.rows(651,"TRACKS"),ui.MARKS:src.rows(651,"MARKS")})
    target=src.root/OUT
    for x in decisions:
        if x["action"]=="PANEL_ONLY":
            tables[m.PANEL].append(dict(kind=x["panel"],title=x["label"],name=x["name"],identity=x["identity"],
                size=x["size"],frames=x["frames"],url=old.ui.url(target,x["source_path"]),path=x["source_path"],
                sha256=x["source_sha256"],sequence=x["sequence"],standalone=False))
    delta=index(tables.pop(old.m.DELTA),"identity")
    delta.update(index(changes,"identity"))
    tables[m.DELTA]=list(delta.values())
    panels=index(tables[m.PANEL],"identity")
    check(len(index(tables[m.PANEL],"sequence"))==len(panels)==191,"duplicate panel")
    for x in decisions:
        if x["action"]=="PANEL_ALIAS":
            check(x["peer"] in panels and panels[x["peer"]]["sha256"]==x["source_sha256"] and
                  x["identity"] not in panels,"alias mapping")
    remove=index(decisions,"identity")
    tables[m.PENDING]=[x for x in tables[m.PENDING] if x["identity"] not in remove]
    check(len(tables[m.PENDING])==748 and Counter(x["check"]for x in tables[m.PENDING])==
          {"CHECK_EVENT_LAYER":112,"CHECK_OTHER_PARENT":521,"NO_DIRECT_EDGE":39,"REFERENCE_ONLY":43,
           "NONZERO_AUDIO":33},"unresolved scope")
    roster,materials,groups,prior_rows=[],[],[],[]
    for key,(family,count,size,title,desc) in m.REELS.items():
        info=new[key]
        name=info["file"]
        check(name==m.stem(key)+".mp4" and count==info["frames"] and info["audio"]=="absent"
              and (stage/"MATERIAL"/name).is_file() and size==info["dimensions"],"material file")
        rel="MATERIAL/"+name
        first=dict(group=key,family=family,category="material",title=m.stem(key),edition="material",
                   frames=count,dimensions=size,description=desc,path=str(target/rel),sha256=info["sha256"],
                   url=quote(rel),technical_qa="PASS",human_record=REVIEW,auto_upload="False")
        roster.append(first)
        materials.append(dict(分P名=m.stem(key),分P简介=desc,文件名=name,系列=family,批次="v652 副屏与计数",
                              帧数=count,时长=v.stamp(count),原生画幅=size,来源=m.TABLE+".csv",方法="stream_copy",
                              SHA256=info["sha256"],状态=REVIEW,上一入口=""))
        groups.append(dict(key=key,family=family,title=title,kind="material",description=desc,
                           focus={"U191":"只复看新增：点「伊芙 · 新补开场」，01:39.333 至 01:50.000。",
                                  "M118":"只复看新增：前 40 秒。","M182":"每 50 秒切换一种倍率，光环和数字分别展示。"
                                  }.get(key,"原生无声素材。可点章节对照，不表示单局顺序。"),
                           links={"material":first["url"]},duration=v.stamp(count),dims=size,filter="counters",
                           jp_change=False,seek=[[x["first"],x["heading"]] for x in anchors if x["group"]==key]))
    prior=src.folders[649]
    for x in tables[base.MATERIAL]:
        if x["文件名"].split("_")[0] in m.REPLACE:
            continue
        rel="MATERIAL/"+x["文件名"]
        path=prior/rel
        check(path.parent==prior/"MATERIAL" and not path.is_symlink() and path.is_file()
              and src.indices[649][rel]==x["SHA256"],"previous material")
        materials.append(dict(x,方法="hardlink",上一入口=str(path)))
    for x in tables[base.ROSTER]:
        path,item,key=Path(x["path"]),unquote(x["url"]),x["group"]
        check((prior/item).resolve()==path.resolve() and path.is_file() and not path.is_symlink(),"old reference")
        if x["category"]=="material" or key=="S01":
            check(path.resolve().is_relative_to(prior.resolve()) and src.indices[649][item]==x["sha256"],"scope")
            if key in m.REPLACE:
                prior_rows.append(dict(group=key,path=str(path),sha256=x["sha256"],frames=x["frames"],new_group=key,
                                  updated=new[key]["file"],new_sha256=new[key]["sha256"],original_preserved=True,
                                  segment_map=m.REMAP+".csv",approval_inherited=False))
                continue
            x=dict(x,path=str(target/item))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()),"unexpected film")
            v.check(path,x["sha256"])
        check((target/item).resolve()==Path(x["path"]).resolve(),"broken link")
        roster.append(x)
    tables[TOP]=prior_rows
    tables[base.MATERIAL],tables[base.ROSTER]=materials,roster
    held={x["family"]for x in tables[base.HOLDS]} | desk.prior.b.policy.BANNED
    all_groups=desk.prior.b.catalog(roster,held)
    check(Counter(x["status"]for x in tables[base.HOLDS])=={"HOLD":11,"QUARANTINED":5}
          and len(prior_rows)==2 and len(all_groups)==155 and sum(x["frames"] for x in all_groups)==343117
          and len(materials)==146 and sum(int(x["帧数"])for x in materials)==283376
          and Counter(x["方法"]for x in materials)=={"hardlink":137,"stream_copy":9},"unexpected totals")
    current=index([x for x in roster if x["category"]=="material"],"group")
    for x in materials:
        match=current[x["文件名"].split("_")[0]]
        check((Path(match["path"]).name,match["sha256"],int(match["frames"]),match["human_record"])==
              (x["文件名"],x["SHA256"],int(x["帧数"]),x["状态"]),"summary mismatch")
    tables["记录/新增分组"]=desk.prior.b.catalog(roster[:len(m.REELS)],held)
    tables[base.CUTS]=cuts=[x for x in tables[base.CUTS] if x["id"] not in m.REPLACE]+[
        dict(id=x["group"],batch="v652",name=x["name"],source_sha256=x["sha256"],first=x["start_frame"],
             frames=x["frames"],dims=x["dims"]+"/yuv420p",frame_sequence=x["sequence"]) for x in parts]
    legacy={x["group"]:x for x in src.rows(642,"MATERIAL") if x["collection"]=="FIRST_REFERENCE"}
    check(len(cuts)==3172 and not {x["frame_sequence"] for x in cuts}&{x["sequence"]for x in tables[m.PANEL]},
          "panel overlap")
    items,_=desk.prior.b.partitions(cuts,current,legacy)
    for x in tables[m.DELTA]:
        if x["cut_id"]:
            section=items[x["name"]]
            check(x["cut_id"]==section["id"] and str(x["target_start"])==str(section["first"])
                  and x["source_sha256"]==section["source_sha256"],"delta reference")
    return tables,groups


def documents(src,tables,groups):
    summary=src.doc(649,"记录/SUMMARY")
    decisions=Counter(x["action"] for x in tables[m.TREE])
    summary.update(version=652,prior=649,groups=155,files=173,material_groups=146,material_frames=283376,
                   material_cuts=3043,prior_material_hardlinks=137,prior_trial_hardlinks=3,
                   added_material=[k for k in m.REELS if k not in m.REPLACE],updated_material=sorted(m.REPLACE),
                   consolidated={},added_material_sha256={x["group"]:x["sha256"]for x in tables[m.QA]},
                   other_dimensions_reviewed=1829,other_remaining=748,added_material_frames=14110,
                   batch_frames=20130,batch_parts=124,added_chapters=95,batch_decisions=decisions,
                   other_decisions=Counter(summary["other_decisions"])+decisions,
                   prior_bookmark_sha256=m.PREVIOUS,source_updates=m.DELTA+".csv",pins=PINS,
                   lifetime_current_frames=343117,active_panel_items=191,legacy_timestamp_only=0,
                   replaced_group_count=2,replacements=TOP+".csv",source_audition=17,source_page_count=39,
                   tail_audition=3,tail_distinct_markers=7,tail_source_overlap=1)
    check(sum(summary["other_decisions"].values())==1829,"resolution")
    materials=tables[base.MATERIAL]
    docs={desk.here:ui.page(src,groups,tables[base.ROSTER],tables),"00_进度.md":ui.GUIDE,
          "第二辑投稿文案.txt":ui.copywriting(src,tables[m.POINTS],materials),
          "记录/SUMMARY.json":json.dumps(summary,ensure_ascii=False,indent=2)+"\n"}
    for p in src.indices[649]:
        if p.endswith(".srt"):
            docs[p]=src.path(649,p).read_text("utf-8")
    for title,items,count in [("01_副屏与计数9组",materials[:9],20130),
                              ("02_只看新组7组",[x for x in materials[:9] if x["文件名"].split("_")[0] not in m.REPLACE],12590),
                              ("03_纯素材146组",materials,283376),("04_竖屏5组",materials[9:14],4965),
                              ("05_上批21组",materials[9:30],47357)]:
        check(sum(int(x["帧数"])for x in items)==count,title)
        docs[title+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n"for x in items)
    return docs


def valid(src,stage,tables,docs):
    old.valid(src,stage,tables,docs)
    for rel in desk.old.d.h.s.PATHS.values():
        check((stage/rel).samefile(src.path(649,rel)),"trial drift")
    for item in tables[ui.TRACKS]:
        v.check(Path(item["path"]),item["source_sha256"])


def render(src,stage,plan,build):
    media=m.media(src,stage,plan,build)
    tables,groups=tables_for(src,stage,plan,media)
    return tables,documents(src,tables,groups)


def publish(src,target,plan,use_stage):
    cached = target.parent/STAGE
    check(not target.exists(),"release exists")
    with TemporaryDirectory(prefix=".v652-",dir=target.parent) as tmp:
        stage=Path(tmp)
        (stage/"MATERIAL").mkdir()
        (stage/"记录").mkdir()
        if use_stage:
            expected={m.stem(key)+".mp4" for key in m.REELS}
            check(not cached.is_symlink() and cached.resolve().parent==target.parent.resolve()
                  and (cached/"MATERIAL").resolve().parent==cached.resolve()
                  and {x.name for x in (cached/"MATERIAL").iterdir()}==expected,"staging membership")
            for name in sorted(expected):
                p=cached/"MATERIAL"/name
                check(p.is_file() and not p.is_symlink() and not p.is_junction(),"staging source")
                (stage/"MATERIAL"/name).hardlink_to(p)
        tables,docs=render(src,stage,plan,not use_stage)
        for x in tables[base.MATERIAL]:
            if x["上一入口"]:
                (stage/"MATERIAL"/x["文件名"]).hardlink_to(x["上一入口"])
        for rel in desk.old.d.h.s.PATHS.values():
            (stage/rel).parent.mkdir(parents=True,exist_ok=True)
            (stage/rel).hardlink_to(src.path(649,rel))
        for name,val in tables.items():
            v.save_rows(stage/(name+".csv"),val)
        for name,txt in docs.items():
            with (stage/name).open("x",encoding="utf-8")as f:
                f.write(txt)
        local=sorted(x for x in stage.rglob("*") if x.is_file())
        with (stage/"SHA256SUMS.txt").open("x",encoding="utf-8")as f:
            f.writelines(f"{v.sha(x)}  {x.relative_to(stage).as_posix()}\n" for x in local)
        valid(src,stage,tables,docs)
        check(not target.exists(),target)
        stage.rename(target)


def switch(before,restore):
    a,d=(quote(p.name+"/"+desk.here).encode() for p in (old.OUT,OUT))
    check(before.count(d if restore else a)==2 and before.count(a if restore else d)==0,"pointer mismatch")
    original=before.replace(d,a) if restore else before
    check(hashlib.sha256(original).hexdigest().upper()==m.PREVIOUS,"unexpected pointer")
    return original if restore else original.replace(a,d)


def run(root,mode,expected=None,use_stage=False):
    target=root/OUT
    src=old.m.sub.prev.captions.Sources(root,PINS)
    plan=m.plan(src)
    print("plan",len(plan[0]),sum(x["frames"] for x in plan[0]),len(plan[1]),flush=True)
    check(not use_stage or mode=="build","stage only available during build")
    if mode=="plan":
        return
    if mode=="build":
        publish(src,target,plan,use_stage)
    else:
        if mode in ("bookmark","restore"):
            check(expected==v.sha(target/"SHA256SUMS.txt"),"wrong expected SHA")
        tables,docs=render(src,target,plan,False)
        valid(src,target,tables,docs)
    print(mode,"PASS",v.sha(target/"SHA256SUMS.txt"),flush=True)
    if mode in ("bookmark","restore"):
        for name in src.indices[649]:
            src.path(649,name)
        pointer=root/BOOK
        current=pointer.read_bytes()
        new=switch(current,mode=="restore")
        check(not pointer.is_symlink() and pointer.stat().st_nlink==1,"unexpected link")
        with TemporaryDirectory(dir=pointer.parent,prefix=".change-") as tmp:
            f=Path(tmp)/"bookmark"
            f.write_bytes(new)
            check(f.read_bytes()==new and pointer.read_bytes()==current,"pointer changed")
            f.replace(pointer)
        check(pointer.read_bytes()==new,"post-publish")
        print("bookmark",v.sha(pointer))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--mode",choices=("plan","build","verify","bookmark","restore"),default="plan")
    cli.add_argument("--expected")
    cli.add_argument("--use-existing-stage",action="store_true")
    args=cli.parse_args()
    run(args.root.resolve(strict=True),args.mode,args.expected,args.use_existing_stage)
