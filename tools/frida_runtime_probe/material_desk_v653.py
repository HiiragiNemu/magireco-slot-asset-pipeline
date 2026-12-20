"""Reproducible additive shelf for native unvoiced cards and effects."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote

from . import material_seasons_v653 as s

base,desk,v,check,index,m=s.base,s.desk,s.v,s.check,s.index,s.m
BOOK,OUT,PINS=s.BOOK,s.OUT,s.PINS
replace=desk.replace


def assemble(src,stage,plan,make):
    parts,points,edits,decisions=plan
    qa=s.media(stage,parts,make)
    tables={p[:-4]:list(src.rows(652,p[:-4])) for p in src.indices[652] if p.endswith(".csv")}
    tables.update({s.QA:qa,s.CHAPTERS:points,s.TABLE:parts,s.DECISIONS:decisions})
    delta=index(tables[m.DELTA],"identity")
    check(not edits.keys()&delta.keys(),"earlier decision")
    delta.update(edits)
    tables[m.DELTA]=list(delta.values())
    tables[m.PENDING]=[x for x in tables[m.PENDING] if x["identity"] not in edits]
    check(len(tables[m.PENDING])==505 and Counter(x["check"]for x in tables[m.PENDING])==
          {"CHECK_EVENT_LAYER":112,"CHECK_OTHER_PARENT":316,"NO_DIRECT_EDGE":39,"REFERENCE_ONLY":5,
           "NONZERO_AUDIO":33},"unresolved scope")
    products,materials,groups=[],[],[]
    target=src.root/OUT
    prior=src.folders[652]
    for info in qa:
        g=info["group"]
        family,n,title,desc=s.REELS[g]
        name=info["file"]
        size=info["dimensions"]
        check(name==s.stem(g)+".mp4" and n==info["frames"] and info["audio"]=="absent","bad reel")
        rel="MATERIAL/"+name
        products.append(dict(group=g,family=family,category="material",title=s.stem(g),edition="material",
                             frames=n,dimensions=size,description=desc,path=str(target/rel),sha256=info["sha256"],
                             url=quote(rel),technical_qa="PASS",human_record=s.before.REVIEW,auto_upload="False"))
        materials.append(dict(分P名=s.stem(g),分P简介=desc,文件名=name,系列=family,批次="v653 四季与挑战",
                              帧数=n,时长=v.stamp(n),原生画幅=size,来源=s.TABLE+".csv",方法="stream_copy",
                              SHA256=info["sha256"],状态=s.before.REVIEW,上一入口=""))
        groups.append(dict(key=g,family=family,title=title,kind="material",description=desc,
                           focus={"M188":"每张四秒，按一年中的节令排列。","M190":"白色底层为同一张静止画面，只放会动的亮层。",
                                  "M193":"原图只有 40 像素宽。左右各一条，不是漏了中间画面。"
                                  }.get(g,"按主题对照，并非单局演出顺序。"),
                           links={"material":quote(rel)},duration=v.stamp(n),dims=size,filter="seasons",
                           jp_change=False,seek=[[x["first"],x["heading"]] for x in points if x["group"]==g]))
    for x in tables[base.MATERIAL]:
        rel="MATERIAL/"+x["文件名"]
        path=prior/rel
        check(path.parent==prior/"MATERIAL" and not path.is_symlink() and path.is_file()
              and src.indices[652][rel]==x["SHA256"],"previous citation")
        materials.append(dict(x,方法="hardlink",上一入口=str(path)))
    for x in tables[base.ROSTER]:
        path,item=Path(x["path"]),unquote(x["url"])
        check((prior/item).resolve()==path.resolve() and path.is_file() and not path.is_symlink(),"old reference")
        if x["category"]=="material" or x["group"]=="S01":
            check(path.resolve().is_relative_to(prior.resolve()) and src.indices[652][item]==x["sha256"],"scope")
            x=dict(x,path=str(target/item))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()),"unexpected film")
            v.check(path,x["sha256"])
        check((target/item).resolve()==Path(x["path"]).resolve(),"broken link")
        products.append(x)
    tables[base.MATERIAL],tables[base.ROSTER]=materials,products
    held={x["family"]for x in tables[base.HOLDS]} | desk.prior.b.policy.BANNED
    all_groups=desk.prior.b.catalog(products,held)
    check(Counter(x["status"]for x in tables[base.HOLDS])=={"HOLD":11,"QUARANTINED":5}
          and len(all_groups)==161 and sum(x["frames"] for x in all_groups)==364724
          and len(materials)==152 and sum(int(x["帧数"])for x in materials)==304983,"unexpected totals")
    current=index([x for x in products if x["category"]=="material"],"group")
    tables["记录/新增分组"]=desk.prior.b.catalog(products[:6],held)
    cuts=tables[base.CUTS]
    cuts.extend(dict(id=x["group"],batch="v653",name=x["name"],source_sha256=x["sha256"],first=x["start_frame"],
                     frames=x["frames"],dims=x["dims"]+"/yuv420p",frame_sequence=x["sequence"]) for x in parts)
    legacy={x["group"]:x for x in src.rows(642,"MATERIAL") if x["collection"]=="FIRST_REFERENCE"}
    check(len(cuts)==3374 and not {x["frame_sequence"] for x in cuts}&{x["sequence"]for x in tables[m.PANEL]},
          "panel overlap")
    items,_=desk.prior.b.partitions(cuts,current,legacy)
    for x in delta.values():
        if x["cut_id"]:
            section=items[x["name"]]
            check(x["cut_id"]==section["id"] and str(x["target_start"])==str(section["first"])
                  and x["source_sha256"]==section["source_sha256"],"delta reference")
    by_slot={(x["id"],int(x["first"])):x for x in cuts}
    for x in decisions:
        if x["group"]:
            match=by_slot[x["group"],int(x["first"])]
            check(match["source_sha256"]==x["source_sha256"],"alias offset")
    return tables,groups


def page(src,groups,roster):
    top,marker,tail=src.path(652,desk.here).read_text("utf-8").partition('<script id="data" type="application/json">')
    raw,end,script=tail.partition("</script>")
    data=groups+json.loads(raw)
    check(len(index(data,"key"))==161 and len(index(roster,"url"))==179,"player count")
    lookup={x["url"]:(x["group"],x["family"],x["edition"],x["category"]) for x in roster}
    for group in data:
        for edition,href in group["links"].items():
            check(lookup.pop(href)==(group["key"],group["family"],edition,group["kind"]),"link drift")
    check(not lookup,"unreferenced media")
    top=replace(top,"纯素材 146 组","纯素材 152 组")
    top=replace(top,"全部素材 146","全部素材 152")
    top=replace(top,"只看新组 7","上批新组 7")
    top=replace(top,'<button data-lane="counters">','<button data-lane="seasons">四季与挑战 6</button>'
                '<button data-lane="recent">两批合看 15</button><button data-lane="counters">')
    script=replace(script,'  if(lane==="material")','  if(lane==="recent")return ["seasons","counters"].includes(x.filter);\n  if(lane==="material")')
    script=replace(script,'["192x320","120x416"','["40x416","192x320","120x416"')
    script=replace(script,'activate("counters");','activate("seasons");')
    return top+marker+desk.old.u.encoded(data)+end+script


def docs_for(src,tables,groups):
    summary=src.doc(652,"记录/SUMMARY")
    decisions=Counter(x["action"] for x in tables[s.DECISIONS])
    summary.update(version=653,prior=652,groups=161,files=179,material_groups=152,material_frames=304983,
                   material_cuts=3245,prior_material_hardlinks=146,added_material=list(s.REELS),updated_material=[],
                   added_material_sha256={x["group"]:x["sha256"]for x in tables[s.QA]},
                   other_dimensions_reviewed=2072,other_remaining=505,added_material_frames=21607,batch_frames=21607,
                   batch_parts=202,added_chapters=78,batch_decisions=decisions,
                   other_decisions=Counter(summary["other_decisions"])+decisions,
                   prior_bookmark_sha256=s.PREVIOUS,pins=PINS,lifetime_current_frames=364724,
                   replaced_group_count=0,replacements="",original_zero_tracks=10)
    check(sum(summary["other_decisions"].values())==2072 and len(tables[s.CHAPTERS])==78,"totals")
    materials=tables[base.MATERIAL]
    guide="""# SLOT 复看台 · 四季与挑战

默认播放「四季与挑战 6」，共 12:00.233。首组为十二张节令画面，每张四秒。六组是素材分 P，不是剧情或机内单局。全部无声，无语言后缀。M193 为 40×416 的左右饰带。
「两批合看 15」包含上述六组、上一批七个新组和两个补段组，共 23:11.233。只看新增画面可跳至 U191 的 01:39.333–01:50.000，以及 M118 开头 40 秒。原始媒体和旧入口都保留，切勿原地编辑。

第二辑 152 组、3,245 段，169:26.100。另有原创剧情 4 组、玩法 4 组、试审 S01 一组，每组按一个内容计，共 161 组、179 个主文件。首辑不重收。
界面小件中直接查看 191 个辅助文件，不当作剧情。句尾对照与续页试听不改字幕；05 连读试审维持。暂缓 11、隔离 5。TV 剪辑、编号 STORY、SP 回顾不收。未代投，未自动批准。

[本次六组](01_四季与挑战6组.m3u8) · [两批合看](02_两批合看15组.m3u8) · [全部素材](MATERIAL/) · [分P名与简介](分P名与简介.csv) · [第二辑文案](第二辑投稿文案.txt) · [来源与别名](记录/季节与挑战去向.csv) · [暂缓与隔离](暂缓与隔离.csv)
"""
    marker="【置顶评论 · 以下时间按各自分 P 计算】"
    header,body=src.path(652,"第二辑投稿文案.txt").read_text("utf-8").split(marker)
    times,tail=body.split("【全部分P名与简介】")
    header=replace(header,"【只发这次九组时】",
                  "【只发四季与挑战六组时】\n穿和服去初诣、在樱花树下野餐、雨天共撑一把伞……"
                  "把机台幕布里藏着的十二张画面放到一起，正好是神滨的一年。"
                  "后面还有两种幕布、七色转轴边框、两套挑战特效和奖励画面两边细细的饰带。"
                  "这次只看画面，原尺寸、原速度，不另配音乐。\n\n【只发副屏与计数九组时】")
    points="".join("\n"+s.stem(g)+"\n"+"".join(x["stamp"]+" "+x["heading"]+"\n"
                   for x in tables[s.CHAPTERS] if x["group"]==g) for g in s.REELS)
    intro="".join("\n"+x["分P名"]+"\n"+x["分P简介"]+"\n" for x in materials)
    docs={desk.here:page(src,groups,tables[base.ROSTER]),"00_进度.md":guide,
          "第二辑投稿文案.txt":header+marker+"\n"+points+times+"【全部分P名与简介】\n"+intro,
          "记录/SUMMARY.json":json.dumps(summary,ensure_ascii=False,indent=2)+"\n"}
    for p in src.indices[652]:
        if p.endswith(".srt"):
            docs[p]=src.path(652,p).read_text("utf-8")
    for title,items,count in [("01_四季与挑战6组",materials[:6],21607),("02_两批合看15组",materials[:15],41737),
                              ("03_纯素材152组",materials,304983),("04_副屏与计数9组",materials[6:15],20130),
                              ("05_竖屏5组",materials[15:20],4965)]:
        check(sum(int(x["帧数"])for x in items)==count,title)
        docs[title+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n"for x in items)
    return docs


def valid(src,stage,tables,docs):
    s.before.valid(src,stage,tables,docs)
    for rel in desk.old.d.h.s.PATHS.values():
        check((stage/rel).samefile(src.path(652,rel)),"trial drift")
    for x in tables[m.PANEL]:
        v.check(Path(x["path"]),x["sha256"])
    m.old.ui.listening(src.root/OUT,tables)


def render(src,stage,plan,make):
    tables,groups=assemble(src,stage,plan,make)
    return tables,docs_for(src,tables,groups)


def publish(src,target,plan):
    check(not target.exists(),"release exists")
    with TemporaryDirectory(prefix=".v653-",dir=target.parent) as tmp:
        stage=Path(tmp)
        (stage/"MATERIAL").mkdir()
        (stage/"记录").mkdir()
        tables,docs=render(src,stage,plan,True)
        for x in tables[base.MATERIAL]:
            if x["上一入口"]:
                (stage/"MATERIAL"/x["文件名"]).hardlink_to(x["上一入口"])
        for rel in desk.old.d.h.s.PATHS.values():
            (stage/rel).parent.mkdir(parents=True,exist_ok=True)
            (stage/rel).hardlink_to(src.path(652,rel))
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
    a,d=(quote(p.name+"/"+desk.here).encode() for p in (m.OUT,OUT))
    check(before.count(d if restore else a)==2 and before.count(a if restore else d)==0,"pointer mismatch")
    original=before.replace(d,a) if restore else before
    check(hashlib.sha256(original).hexdigest().upper()==s.PREVIOUS,"unexpected pointer")
    return original if restore else original.replace(a,d)


def run(root,mode,expected=None):
    target=root/OUT
    src=m.old.m.sub.prev.captions.Sources(root,PINS)
    plan=s.plan(src)
    print("plan",len(plan[0]),sum(x["frames"] for x in plan[0]),len(plan[1]),flush=True)
    if mode=="plan":
        return
    if mode=="build":
        publish(src,target,plan)
    else:
        if mode in ("bookmark","restore"):
            check(expected==v.sha(target/"SHA256SUMS.txt"),"wrong expected SHA")
        tables,docs=render(src,target,plan,False)
        valid(src,target,tables,docs)
    print(mode,"PASS",v.sha(target/"SHA256SUMS.txt"),flush=True)
    if mode in ("bookmark","restore"):
        for name in src.indices[652]:
            src.path(652,name)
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
    args=cli.parse_args()
    run(args.root.resolve(strict=True),args.mode,args.expected)
