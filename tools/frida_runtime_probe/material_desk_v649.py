"""Build, verify and switch a single material shelf; do not mutate any previous release."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote

from . import material_portraits_v649 as m
from . import material_reading_ui_v649 as ui

desk,base,v,index,check = m.desk,m.base,m.v,m.index,m.check
OUT = m.OUT
REVIEW = desk.old.w.h.desk.REVIEW
BOOK = desk.old.u.BOOKMARK
STAGE = ".v649-portraits-20261220"
TOP = "记录/副屏变动旧文件"


def tables_for(src,stage,plan,media):
    parts,anchors,decisions,changes = plan
    mapped,products,repairs = media
    new,fix = index(products,"group"),index(repairs,"group")
    tables = {p[:-4]:src.rows(646,p[:-4]) for p in src.indices[646] if p.endswith(".csv")}
    tables.update({m.TABLE:parts,m.POINTS:anchors,m.TREE:decisions,m.QA:products,m.REMAP:mapped,
                   m.CLOCKS:repairs,m.WORDS:src.rows(647,"PAGES"),m.VISITS:src.rows(647,"LISTEN")})
    target = src.root/OUT
    labels = index([x for x in src.rows(633,"OTHER") if x["identity"] in m.REF],"identity")
    extra = []
    for key, title in m.REF.items():
        x = labels[key]
        extra.append(dict(kind="sideLabels",title=title,name=x["name"],identity=key,size=x["dims"],frames=x["frames"],
                          url=ui.url(target,x["path"]),path=x["path"],sha256=x["source_sha256"],
                          sequence=x["frame_sequence"],standalone=False))
    panel = desk.old.PANEL_INDEX
    tables[panel]=[*tables[panel],*extra]
    tables[m.DELTA]=[*tables.pop("记录/来源变更87"),*changes]
    check(len(index(tables[m.DELTA],"identity"))==129, "delta count")
    remove = index(decisions,"identity")
    tables[m.PENDING] = [x for x in tables[m.PENDING] if x["identity"] not in remove]
    check(len(tables[m.PENDING])==959 and Counter(x["check"]for x in tables[m.PENDING])=={
        "CHECK_EVENT_LAYER":112,"CHECK_OTHER_PARENT":679,"NO_DIRECT_EDGE":80,"REFERENCE_ONLY":55,"NONZERO_AUDIO":33},
        "other dimensions")
    roster,materials,groups,old = [],[],[],[]
    for key,(family,count,title,desc) in m.REELS.items():
        info = new[key]
        name = info["file"]
        check(name==m.stem(key)+".mp4" and count==info["frames"] and info["audio"]=="absent"
              and (stage/"MATERIAL"/name).is_file(),"material file")
        rel = "MATERIAL/"+name
        first = dict(group=key,family=family,category="material",title=m.stem(key),edition="material",
                     frames=count,dimensions=m.SIZE,description=desc,path=str(target/rel),sha256=info["sha256"],
                     url=quote(rel),technical_qa="PASS",human_record=REVIEW,auto_upload="False")
        roster.append(first)
        materials.append(dict(分P名=m.stem(key),分P简介=desc,文件名=name,系列=family,批次="v649 副屏新编",
                              帧数=count,时长=v.stamp(count),原生画幅=m.SIZE,来源=m.TABLE+".csv",方法="stream_copy",
                              SHA256=info["sha256"],状态=REVIEW,上一入口=""))
        groups.append(dict(key=key,family=family,title=title,kind="material",description=desc,
                           focus={"M179":"U162、U163、U164 和 U173 已合并。前三张卡片的短黑场是原始入场。",
                                  "U197":"注意接听、拒绝与结束按钮。共用的胜利画面在 U190 的 00:02。",
                                  "M116":"横屏请看 M108，竖屏保留原比例。"}.get(key,"分组对照，不表示单局顺序。"),
                           links={"material":first["url"]},duration=v.stamp(count),dims=m.SIZE,filter="vertical",
                           jp_change=False,seek=[[x["first"],x["heading"]] for x in anchors if x["group"]==key]))
    prior = src.folders[646]
    for x in tables[base.MATERIAL]:
        key = x["文件名"].split("_")[0]
        if key in m.REPLACE:
            continue
        rel = "MATERIAL/"+x["文件名"]
        path = prior/rel
        check(path.parent==prior/"MATERIAL" and not path.is_symlink() and path.is_file()
              and src.indices[646][rel]==x["SHA256"],"previous material")
        if key in fix:
            item = fix[key]
            check(x["SHA256"]==item["old_sha256"] and name_ok(x["文件名"],item["file"]),"repair file")
            x = dict(x,方法="stream_copy_retime",批次="v649 仅校正时钟",来源=m.CLOCKS+".csv",
                     SHA256=item["sha256"],状态=REVIEW,上一入口="")
        else:
            x = dict(x,方法="hardlink",上一入口=str(path))
        materials.append(x)
    for x in tables[base.ROSTER]:
        path, item, key = Path(x["path"]),unquote(x["url"]),x["group"]
        check((prior/item).resolve()==path.resolve() and path.is_file() and not path.is_symlink(),"old reference")
        if x["category"]=="material" or key=="S01":
            check(path.resolve().is_relative_to(prior.resolve()) and src.indices[646][item]==x["sha256"],"material scope")
            if key in m.REPLACE:
                update = "M179" if key in m.SPLIT else key
                old.append(dict(group=key,path=str(path),sha256=x["sha256"],frames=x["frames"],new_group=update,
                                updated=new[update]["file"],new_sha256=new[update]["sha256"],original_preserved=True,
                                segment_map=m.REMAP+".csv",approval_inherited=False))
                continue
            if key in fix:
                x = dict(x,sha256=fix[key]["sha256"],human_record=REVIEW)
            x = dict(x,path=str(target/item))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()),"unexpected film")
            v.check(path,x["sha256"])
        check((target/item).resolve()==Path(x["path"]).resolve(),"broken link")
        roster.append(x)
    tables[TOP]=old
    tables[base.MATERIAL], tables[base.ROSTER] = materials,roster
    held = {x["family"] for x in tables[base.HOLDS]} | desk.prior.b.policy.BANNED
    all_groups = desk.prior.b.catalog(roster,held)
    check(Counter(x["status"] for x in tables[base.HOLDS])=={"HOLD":11,"QUARANTINED":5}
          and len(old)==6 and len(all_groups)==148 and sum(x["frames"]for x in all_groups)==329007
          and len(materials)==139 and sum(int(x["帧数"])for x in materials)==269266
          and Counter(x["方法"] for x in materials)=={"hardlink":112,"stream_copy_retime":22,"stream_copy":5},
          "unexpected totals")
    current = index([x for x in roster if x["category"]=="material"],"group")
    for x in materials:
        match=current[x["文件名"].split("_")[0]]
        check((Path(match["path"]).name,match["sha256"],int(match["frames"]),match["human_record"])==
              (x["文件名"],x["SHA256"],int(x["帧数"]),x["状态"]),"summary mismatch")
    tables["记录/新增分组"]=desk.prior.b.catalog(roster[:5],held)
    tables[base.CUTS]=cuts=[x for x in tables[base.CUTS] if x["id"] not in m.REPLACE]+[
        dict(id=x["group"],batch="v649",name=x["name"],source_sha256=x["sha256"],first=x["start_frame"],
             frames=x["frames"],dims=m.SIZE+"/yuv420p",frame_sequence=x["sequence"]) for x in parts]
    legacy = {x["group"]:x for x in src.rows(642,"MATERIAL") if x["collection"]=="FIRST_REFERENCE"}
    check(len(cuts)==3070 and not {x["frame_sequence"] for x in cuts}&{x["sequence"]for x in tables[panel]},
          "panel overlap")
    items,_ = desk.prior.b.partitions(cuts,current,legacy)
    for x in tables[m.DELTA]:
        if x["cut_id"]:
            section=items[x["name"]]
            check(x["cut_id"]==section["id"] and str(x["target_start"])==str(section["first"])
                  and x["source_sha256"]==section["source_sha256"],"delta reference")
    return tables,groups


def name_ok(name,actual):
    return name==actual and Path(name).name==name and name.endswith(".mp4")


def documents(src,tables,groups):
    summary = src.doc(646,"记录/SUMMARY")
    decisions = Counter(x["action"] for x in tables[m.TREE])
    summary.update(version=649,prior=646,groups=148,files=166,material_groups=139,material_frames=269266,
                   material_cuts=2941,prior_material_hardlinks=112,prior_trial_hardlinks=3,
                   added_material=["M178","M180"],updated_material=["M116","U197"],consolidated={"M179":list(m.SPLIT)},
                   added_material_sha256={x["group"]:x["sha256"]for x in tables[m.QA]},
                   other_dimensions_reviewed=1618,other_remaining=959,added_material_frames=3000,
                   batch_frames=4965,batch_parts=40,added_chapters=26,batch_decisions=decisions,
                   other_decisions=Counter(summary["other_decisions"])+decisions,
                   prior_bookmark_sha256=m.PREVIOUS,source_updates=m.DELTA+".csv",pins=m.PINS,
                   lifetime_current_frames=329007,active_panel_items=94,legacy_timestamp_only=22,
                   replaced_group_count=6,replacements=TOP+".csv",source_audition=17,source_page_count=39)
    check(sum(summary["other_decisions"].values())==1618,"resolution")
    materials=tables[base.MATERIAL]
    docs = {desk.here:ui.page(src,groups,tables[base.ROSTER],tables),"00_进度.md":ui.GUIDE,
            "第二辑投稿文案.txt":ui.copywriting(src,tables[m.POINTS],materials),
            "记录/SUMMARY.json":json.dumps(summary,ensure_ascii=False,indent=2)+"\n"}
    for p in src.indices[646]:
        if p.endswith(".srt"):
            docs[p]=src.path(646,p).read_text("utf-8")
    for title,items,count in [("01_竖屏新编5组",materials[:5],4965),("02_本轮21组",materials[:21],47357),
                              ("03_纯素材139组",materials,269266),("04_传闻竖屏2组",materials[6:8],6185),
                              ("05_界面与光效13组",materials[8:21],34526),
                              ("06_副屏与宝石10组",materials[21:31],50405)]:
        check(sum(int(x["帧数"])for x in items)==count,title)
        docs[title+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n"for x in items)
    return docs


def valid(src,stage,tables,docs):
    desk.old.d.h.desk.verify(stage,tables,docs)
    for rel in desk.old.d.h.s.PATHS.values():
        check((stage/rel).samefile(src.path(646,rel)),rel)
    for x in tables[base.ROSTER]:
        path=stage/unquote(x["url"])
        check(path.is_file() and not path.is_symlink(),path)
        if x["category"]!="material" and x["group"]!="S01":
            check(path.samefile(x["path"]),"film")
    for x in tables[desk.old.PANEL_INDEX]:
        check((stage/unquote(x["url"])).samefile(x["path"]),"panel")
    for link in desk.re.findall('href="([^"]+)"',docs[desk.here]):
        check((stage/unquote(link)).is_file(),link)


def render(src,stage,plan,build):
    media=m.media(src,stage,plan[0],build)
    tables,groups=tables_for(src,stage,plan,media)
    return tables,documents(src,tables,groups)


def publish(src,target,plan,use_stage):
    cached = target.parent/STAGE
    check(not target.exists(),"release exists")
    with TemporaryDirectory(prefix=".v649-",dir=target.parent) as tmp:
        stage=Path(tmp)
        (stage/"MATERIAL").mkdir()
        (stage/"记录").mkdir()
        if use_stage:
            expected={m.stem(key)+".mp4" for key in m.REELS}|{
                Path(x["path"]).name for x in src.rows(648,"CLOCKS") if x["group"] in m.clock.FIX-{"U197"}}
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
            (stage/rel).hardlink_to(src.path(646,rel))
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
    a,d=(quote(p.name+"/"+desk.here).encode() for p in (desk.OUT,OUT))
    check(before.count(d if restore else a)==2 and before.count(a if restore else d)==0,"pointer mismatch")
    original=before.replace(d,a) if restore else before
    check(hashlib.sha256(original).hexdigest().upper()==m.PREVIOUS,"unexpected pointer")
    return original if restore else original.replace(a,d)


def run(root,mode,expected=None,use_stage=False):
    target=root/OUT
    src=m.sub.prev.captions.Sources(root,m.PINS)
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
        for name in src.indices[646]:
            src.path(646,name)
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
