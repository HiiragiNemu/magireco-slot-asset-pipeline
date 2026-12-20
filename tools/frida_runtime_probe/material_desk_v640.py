"""One local review entry. Existing media are read-only; U173 is superseded, not erased."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote

from . import material_menu_v640 as t

u,d,w,v,check,base,m=t.u,t.d,t.w,t.v,t.check,t.base,t.m
OUT=d.OUT.parent/"00_统一复看_v640_20261220"
BOOKMARK_SHA="BC4BAE943A92D75389D6EF77F51DD29FABE37F441F9229A4751DE44DD4955A29"
PANEL_INDEX="记录/仅供对照的界面层"
INTRO="""魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投

彩羽举起弩的瞬间，眼前闪过的是哪一幅画？把横幅单独拿出来，能看到同一个人的两种登场：一种只有疾驰的光线，另一种连边框都落满星星。

这次也收录了平时容易错过的副屏画面。从角色卡、灵魂宝石到魔女与传闻，再到选曲按钮、觉醒提示和追加奖励的数字，每一组都能单独翻看。想找暴走彩羽，可以看补回开场的副屏版。

这是街机版的无声画面合集，按用途编排，不是单局录像。各段保留原始画幅和速度，没有另配音乐或对白。部分画面只有暗纹、边光或一道闪光，因为它们原本是叠在其他画面上的。

【只发本批时】
同一张横幅，普通版和星光版差在哪里？从彩羽到眼镜焰，十人依次对照。接下来是暴走彩羽的副屏画面、四首歌和三种告知的选择界面、五色觉醒提示带，最后看追加奖励的数字翻转和反光。选曲部分只有画面，不含歌曲。

【建议标签】魔法纪录、魔法少女小圆、街机、SLOT、游戏素材、动画、环彩羽、七海八千代
【置顶评论】本辑按画面用途分 P。想看人物可以先点十人横幅，再看副屏卡片和灵魂宝石；想找演出细节，从选曲、觉醒或加算数字开始。暗色图层请留意四周。

"""
GUIDE="""# SLOT 复看台

双击同目录 00_复看台.html。已看上批的，只看「本批 14」即可。13 组新素材、U173 一组补全，19:18.867。旧 U173 的 60 帧原样保留在新版末尾；净增 338 段、19:16.867。

- M162 十人横幅 → U173 暴走彩羽 → M163–166 选曲、告知与副屏 → M167–169 五色提示带 → M170–174 数字与反光。每组一份、原速无声。U173 只用新版。M167 共用的碎光只播一遍。M169 中间留黑。可用时间点直接跳到人物或颜色。
- 另有「界面小件」：6 个零散界面层和 86 个尚未查明出现场次的数字层，只引用原文件，不当成新分 P。另 47 条整段同画仅作索引。4 条 MV 性质待判，未收进来。
- 纯素材共 137 组、2827 段、143:33.333。8 组原创长片和试审 S01 三版各计一组。合计 146 组、164 个文件，每组一次为 176:44.700。11 项暂缓、5 项隔离不变。不要原地编辑同盘硬链接。
- 素材独立交付，不作为剧情、单局呈现或人工批准。无 BGM 剧情优先 416×232 原创长片，不续做 TV 切片、编号 STORY 或 SP 回顾。没有向 B 站上传。
- [本批连播](01_本批14组.m3u8) · [全部素材](MATERIAL/) · [分 P 名与简介](分P名与简介.csv) · [投稿文案](第二辑投稿文案.txt) · [来源](记录/界面与光效来源.csv) · [各条去向](记录/界面与光效去向.csv) · [旧版保留](记录/旧版保留.csv)
"""
PANEL="""<button id="bitsOpen" aria-haspopup="dialog">界面小件 · 仅供对照</button>"""
BOX="""
<dialog id="bits" aria-labelledby="bitsHeading">
<header><h2 id="bitsHeading">界面小件 · 只看原文件</h2><button id="bitsClose">返回复看台</button></header>
<p>这里不占投稿分 P。数字变体只确认了素材，未证明在哪个场合出现。</p>
<div class="line"><select id="bitType" aria-label="小件类型"><option value="named">提示与边框 · 6</option>
<option value="ac5505">加算变体 · 48</option><option value="ac8050">计数字形 · 38</option></select>
<select id="bitPick" aria-label="选择原文件"></select></div>
<p id="bitName" class="hint"></p>
<video id="bitVideo" controls playsinline muted preload="metadata"></video>
<div class="line"><button id="bitPrev">上一个</button><button id="bitNext">下一个</button><span id="bitPos"></span></div>
<p role="alert" id="bitWarn"></p></dialog>
"""
CSS="""
#bits{color:inherit;background:#101b28;padding:16px;border:1px solid #425b74;border-radius:16px;width:min(760px,94vw);max-height:92vh}
#bits::backdrop{background:#020a11de}
#bits .line{margin:10px 0}
#bitPick{min-width:0;flex:1}
#bitVideo{height:min(48vh,400px);aspect-ratio:auto}
#bitName{overflow-wrap:anywhere}
#bitWarn{color:#ffd58b}
#compare [hidden]{display:none}
@media(max-width:600px){#bitPick{flex-basis:100%}}
"""
JS="""
const bits=$("bits"), bitVideo=$("bitVideo"), bitPick=$("bitPick");
const pieces=JSON.parse($("parts").textContent);
let collection=[];
function stopBit(){
  bitVideo.onerror=null;bitVideo.pause();bitVideo.removeAttribute("src");bitVideo.load();
}
function chooseBit(i){
  if(i<0||i>=collection.length)return;
  stopBit();$("bitWarn").textContent="";
  bitPick.selectedIndex=i;
  const x=collection[i];
  $("bitName").textContent=x.name+"　"+x.size+"　"+x.frames+" 帧";
  $("bitPrev").disabled=i===0;$("bitNext").disabled=i===collection.length-1;
  $("bitPos").textContent=(i+1)+" / "+collection.length;
  bitVideo.onerror=()=>$("bitWarn").textContent="请检查原文件位置。";
  bitVideo.src=x.url;
}
function showBits(){
  collection=pieces.filter(p=>p.kind===$("bitType").value);bitPick.replaceChildren();
  for(const [i,p] of collection.entries())bitPick.add(new Option(p.title,String(i)));
  chooseBit(0);
}
$("bitsOpen").onclick=()=>{video.pause();bits.showModal();showBits();};
$("bitType").onchange=showBits;
bitPick.onchange=()=>chooseBit(bitPick.selectedIndex);
$("bitPrev").onclick=()=>chooseBit(bitPick.selectedIndex-1);
$("bitNext").onclick=()=>chooseBit(bitPick.selectedIndex+1);
$("bitsClose").onclick=()=>bits.close();bits.onclose=()=>{if(!bits.open)stopBit();};
"""


def small_title(x):
    name=x["name"]
    if name in t.SMALL:
        return t.SMALL[name]
    if x["owner"]=="ac5505":
        what,rule=name.removeprefix("ac5505_at_dpl_").split("_",1)
        title={"hanten":"反转","hanten_LP":"反转 LP","LP":"基础 LP","uwanose_LP":"加算 LP",
               "rbw_big_LP":"大号彩虹 LP","rbw_big":"大号彩虹","uwanose_big":"大号加算"}[rule]
    elif "_uwa_" in name:
        what=name.split("_")[-2]
        title="大号字形"
    else:
        pos,what,*extra=name.removeprefix("ac8050_tx_count_bb_kou_").split("_")
        title={"0001":"个位","0010":"十位","0100":"百位"}[pos]+(" LP" if extra else "")
    return what.replace("Plus","+").replace("plus","+")+" · "+title+" · "+x["dims"]


def panel_sources(src,ledger):
    other=m.index(src.rows(633,"OTHER"),"identity")
    selected=[other[x["identity"]] for x in ledger if x["disposition"] in ("PANEL_ONLY","UNPLACED_INDEX")]
    called={x["identity"] for x in src.rows(320,"LAYERS")}
    held={x["family"] for x in src.rows(634,base.HOLDS)}
    def inspect(x):
        name=x["name"]
        direct=name in t.SMALL
        family=x["owner"]
        check(family in ("ac3003","ac5505","ac8050") and name.startswith(family+"_") and name not in t.MVS
              and x["status"]==("CHECK_CONTEXT" if direct else "NO_DIRECT_EDGE")
              and bool(x["hosts"])==direct==(int(x["named_hits"])>0)
              and x["identity"]==x["canonical"] and x["identity"] not in called and not x["prior"]
              and not x["restriction"] and not w.z.restriction(family,x["hosts"].split("|"),held)
              and x["event_credit"]==x["approved"]=="False" and x["audio"]=="ABSENT" and x["serifu"]=="no"
              and int(x["pictures"])>1 and x["hash_binding"]=="MEASURED","invalid small item")
        base.require_schedulable(family)
        w.source_images(dict(x,sha256=x["source_sha256"],frames=int(x["frames"]),
                             sequence=x["frame_sequence"],payload=x["payload_sequence"]))
        return dict(kind="named" if direct else family,title=small_title(x),name=name,identity=x["identity"],
                    size=x["dims"],frames=int(x["frames"]),url=u.path_to(src.root/OUT,Path(x["path"])),
                    path=x["path"],sha256=x["source_sha256"],sequence=x["frame_sequence"],standalone=False)
    with ThreadPoolExecutor(max_workers=5) as pool:
        out=list(pool.map(inspect,selected))
    check(Counter(x["kind"]for x in out)==dict(named=6,ac5505=48,ac8050=38) and
          len(m.index(out,"url"))==len(m.index(out,"sequence"))==92,"panel count")
    return sorted(out,key=lambda x:(x["kind"]!="named",x["kind"],x["name"]))


def validate(groups,roster,held):
    block={x["family"] for x in held}|d.h.s.prior.desk.ledger.BANNED
    check(Counter(x["status"] for x in held)==dict(HOLD=11,QUARANTINED=5),"gates")
    urls=m.index(roster,"url")
    check(len(m.index(roster,"sha256"))==len(urls)==sum(len(x["links"])for x in groups)==164 and
          len(m.index(groups,"key"))==146 and sum(x["kind"]=="material" for x in groups)==137,"duplicate")
    for x in groups:
        keys=set(re.findall(r"ac\d{4}",x["family"]))
        check(keys and not keys&block,"family")
        for family in keys:
            base.require_schedulable(family)
        editions={"material"} if x["kind"]=="material" else {"zh","ja","none"}
        check(set(x["links"])==editions,"editions")
        for edition,url in x["links"].items():
            row=urls[url]
            check((row["group"],row["family"],row["category"],row["edition"])==
                  (x["key"],x["family"],x["kind"],edition) and row["technical_qa"]=="PASS" and
                  row["auto_upload"]=="False","record")
            if x["key"] in t.META:
                check(row["human_record"]==w.h.desk.REVIEW and x["filter"]=="latest"
                      and row["dimensions"]==x["dims"] and x["duration"]==v.stamp(int(row["frames"]))
                      and not any(k in url for k in ("__none","__ja","__zh")),url)
                points=[i for i,_ in x["seek"]]
                check(points and points==sorted(set(points)) and points[0]==0 and points[-1]<int(row["frames"]),"seek")


def page(src,groups,roster,small):
    old=src.path(634,d.HERE).read_text("utf-8")
    top,tag,data=old.partition('<script id="data" type="application/json">')
    raw,end,js=data.partition("</script>")
    held=src.rows(634,base.HOLDS)
    prior=json.loads(raw)
    d.validate(prior,src.rows(634,base.ROSTER),held)
    groups=groups+[x for x in prior if x["key"]!=t.FIX]
    validate(groups,roster,held)
    previous=m.index(src.rows(634,w.TABLE),"name")
    pairs=[u.record(x,previous,src.root/OUT) for x in src.rows(637,"PAIRS")]
    pairs.sort(key=lambda x:(x["group"],x["frame"],x["name"]))
    check(len({ref for p in pairs for ref in p["urls"]})==618 and len(pairs)==309,"pairs")
    for before,after in [("纯素材 124 组","纯素材 137 组"),("全部素材 124","全部素材 137"),
                         ('<button data-lane="fresh">本次素材 10</button>',
                          '<button data-lane="latest">本批 14（含补全 1）</button><button data-lane="fresh">副屏与宝石 10</button>'),
                         ("上次 7","标题与尾卡 7"),("上次除标题 6","除标题 6"),
                         ("</nav>",u.CHOOSE+PANEL+"</nav>"+u.PANEL+BOX),
                         ("</style>",u.STYLE+CSS+"</style>")]:
        check(top.count(before)==1,before)
        top=top.replace(before,after)
    check(js.count('activate("fresh");')==1 and js.count('x.dims==="192x320"')==1,"main script")
    js=js.replace('x.dims==="192x320"','["192x320","120x416","240x416","288x320"].includes(x.dims)')
    js=js.replace('activate("fresh");',u.SCRIPT+JS+'\nactivate("latest");')
    top+='<script id="pairs" type="application/json">'+u.encoded(pairs)+'</script>\n'
    top+='<script id="parts" type="application/json">'+u.encoded([
        {k:x[k] for k in ("kind","name","title","frames","size","url")} for x in small])+'</script>\n'
    return top+tag+u.encoded(groups)+end+js


def copywriting(src,anchors):
    text=src.path(634,"第二辑投稿文案.txt").read_text("utf-8")
    _,marker,timeline=text.partition("【置顶评论 · 以下时间按各自分 P 计算】")
    stamps,tag,descr=timeline.partition("【全部分P名与简介】")
    outdated,=[x for x in src.rows(634,base.MATERIAL) if x["分P名"].startswith(t.FIX+"_")]
    remove=outdated["分P名"]+"\n"+outdated["分P简介"]+"\n"
    check(marker and tag and descr.count(remove)==1 and outdated["分P名"] not in stamps,"copy layout")
    heads = "".join("\n"+t.stem(k)+"\n"+"".join(x["stamp"]+" "+x["heading"]+"\n"
                    for x in anchors if x["group"]==k) for k in t.META)
    notes = "".join("\n"+t.stem(k)+"\n"+t.META[k][-1]+"\n" for k in t.META)
    return INTRO+marker+"\n"+heads+stamps+tag+"\n"+notes+descr.replace(remove,"")


def content(src,patch,products,small):
    tables={p[:-4]:src.rows(634,p[:-4]) for p in src.indices[634] if p.endswith(".csv")}
    tables.update(patch)
    parts=tables[t.TABLE]
    anchors=tables[t.CHAPTERS]
    tables[t.AUDIT]=products
    tables[PANEL_INDEX]=small
    delivered=m.index(products,"group")
    old=src.folders[634]
    target=src.root/OUT
    roster,materials,groups=[],[],[]
    for k,(family,size,count,n,title,desc) in t.META.items():
        name=t.stem(k)+".mp4"
        item=delivered[k]
        check((item["file"],item["frames"],item["segments"],item["dimensions"])==(name,n,count,size)
              and item["audio"]=="absent" and item["all_cuts_match"] and not item["human_approved"],name)
        sha=item["sha256"]
        rel="MATERIAL/"+name
        materials.append(dict(分P名=t.stem(k),分P简介=desc,文件名=name,系列=family,批次="v640 界面与光效",
                              帧数=n,时长=v.stamp(n),原生画幅=size,来源=t.TABLE+".csv",方法="stream_copy",
                              SHA256=sha,状态=w.h.desk.REVIEW,上一入口=""))
        roster.append(dict(group=k,family=family,category="material",title=t.stem(k),edition="material",frames=n,
                           dimensions=size,description=desc,path=str(target/rel),sha256=sha,url=quote(rel),
                           technical_qa="PASS",human_record=w.h.desk.REVIEW,auto_upload="False"))
        focus={"M162":"点人物名可分别看两种样式。黑色区域为原画幅留白。",t.FIX:"前六秒为新补回的入场，末两秒保留上版原画面。",
               "M169":"只看两侧微光，中央留空是这一层的原样。","M170":"点数字和颜色直接跳转，粉色组没有单列加号和 G。",
               "M174":"部分反光很暗，原速保留，没有提亮或补帧。"}
        groups.append(dict(key=k,family=family,title=title,kind="material",description=desc,
                   focus=focus.get(k,"无声原画面 · 仅按选项或用途排列，不代表单局触发顺序。"),
                   links={"material":quote(rel)},duration=v.stamp(n),dims=size,filter="latest",jp_change=False,
                   seek=[[x["first"],x["heading"]]for x in anchors if x["group"]==k]))
    for x in src.rows(634,base.MATERIAL):
        prev=old/"MATERIAL"/x["文件名"]
        check(prev.name==x["文件名"] and prev.is_file() and not prev.is_symlink() and
              src.indices[634]["MATERIAL/"+prev.name]==x["SHA256"],prev)
        if x["分P名"].startswith(t.FIX+"_"):
            tables[t.HISTORY]=[dict(group=t.FIX,path=str(prev),sha256=x["SHA256"],frames=60,retain=True,
                                    updated=t.stem(t.FIX)+".mp4",new_sha256=delivered[t.FIX]["sha256"],
                                    start_in_new=180,end_exclusive=240,approval_inherited=False)]
        else:
            materials.append(dict(x,方法="hardlink",上一入口=str(prev)))
    for x in src.rows(634,base.ROSTER):
        if x["group"]==t.FIX:
            continue
        path=Path(x["path"])
        rel=unquote(x["url"])
        check((old/rel).resolve()==path.resolve(),"prior URL")
        if x["category"]=="material" or x["group"]=="S01":
            check(src.indices[634][rel]==x["sha256"] and not path.is_symlink()
                  and path.resolve().is_relative_to(old.resolve()),"foreign item")
            x=dict(x,path=str(target/rel))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()),"unexpected film")
            v.check(path,x["sha256"])
        check((target/rel).resolve()==Path(x["path"]).resolve(),"broken link")
        roster.append(x)
    check(len(m.index(materials,"文件名"))==137 and sum(int(x["帧数"])for x in materials)==258400,"material totals")
    tables[base.MATERIAL]=materials
    tables[base.ROSTER]=roster
    tables[base.CUTS]=[x for x in tables[base.CUTS]if x["id"]!=t.FIX]+[
        dict(id=x["group"],batch="v640",name=x["name"],source_sha256=x["sha256"],first=x["start_frame"],
             frames=x["frames"],dims=x["dims"]+"/yuv420p",frame_sequence=x["sequence"]) for x in parts]
    cuts=tables[base.CUTS]
    check(len(m.index(cuts,"source_sha256"))==len({w.z.key(k)for k in cuts})==2956 and
          not {x["frame_sequence"] for x in cuts}&{x["sequence"]for x in small},"source overlap")
    html=page(src,groups,roster,small)
    copy=copywriting(src,anchors)
    check(all(copy.count(x["分P名"])>=1 for x in materials),"missing text")
    meta=src.doc(634,"记录/SUMMARY")
    decisions=Counter(x["disposition"]for x in tables[t.LEDGER])
    meta.update(version=640,prior=634,groups=146,files=164,material_groups=137,material_frames=258400,
                material_cuts=2827,prior_material_hardlinks=123,prior_trial_hardlinks=3,
                added_material=[k for k in t.META if k!=t.FIX],updated_material=[t.FIX],
                added_material_sha256={k:x["sha256"] for k,x in delivered.items()},
                other_dimensions_reviewed=1493,other_remaining=1084,active_panel_items=len(small),
                added_material_frames=34706,batch_frames=34766,batch_parts=339,added_chapters=len(anchors),pins=t.PINS,
                batch_decisions=decisions,other_decisions=Counter(meta["other_decisions"])+decisions)
    docs={d.HERE:html,"00_进度.md":GUIDE,"第二辑投稿文案.txt":copy,
          "记录/SUMMARY.json":json.dumps(meta,ensure_ascii=False,indent=2)+"\n"}
    for lang in ("zh","ja"):
        name=f"记录/试审__{lang}.srt"
        docs[name]=src.path(634,name).read_text("utf-8")
    for title,items in [("01_本批14组",materials[:14]),("02_上批10组",materials[14:24]),
                        ("03_纯素材137组",materials),("04_横幅与选项6组",materials[:6])]:
        docs[title+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return tables,docs


def validate_release(stage,src,tables,docs):
    check(stage.parent==(src.root/OUT).parent,"relative targets")
    d.h.desk.verify(stage,tables,docs)
    for rel in d.h.s.PATHS.values():
        check((stage/rel).samefile(src.path(634,rel)),"trial")
    for entry in tables[base.ROSTER]:
        path=stage/unquote(entry["url"])
        check(path.is_file() and not path.is_symlink(),path)
        if entry["category"]!="material" and entry["group"]!="S01":
            check(path.samefile(entry["path"]),"old film")
    for row in tables[PANEL_INDEX]:
        check((stage/unquote(row["url"])).samefile(row["path"]),"small source")
    for href in re.findall('href="([^"]+)"',docs[d.HERE]):
        check((stage/unquote(href)).is_file(),href)


def build(root,mode):
    target=root/OUT
    src,parts,patch=t.plan(root)
    small=panel_sources(src,patch[t.LEDGER])
    print("plan",len(parts),sum(x["frames"]for x in parts),len(patch[t.CHAPTERS]),"panel",len(small),flush=True)
    if mode=="plan":
        return
    if mode=="build":
        check(not target.exists(),target)
        with TemporaryDirectory(prefix=".v640-",dir=target.parent) as tmp:
            stage=Path(tmp)
            (stage/"MATERIAL").mkdir(parents=True)
            products=t.produce(stage,parts,True)
            tables,docs=content(src,patch,products,small)
            (stage/"记录").mkdir()
            for row in tables[base.MATERIAL]:
                if row["上一入口"]:
                    (stage/"MATERIAL"/row["文件名"]).hardlink_to(row["上一入口"])
            for rel in d.h.s.PATHS.values():
                (stage/rel).parent.mkdir(parents=True)
                (stage/rel).hardlink_to(src.path(634,rel))
            for name,rows in tables.items():
                v.save_rows(stage/(name+".csv"),rows)
            for name,text in docs.items():
                with (stage/name).open("x",encoding="utf-8") as f:
                    f.write(text)
            files=sorted(p for p in stage.rglob("*") if p.is_file())
            with (stage/"SHA256SUMS.txt").open("x",encoding="utf-8") as f:
                f.writelines(f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files)
            validate_release(stage,src,tables,docs)
            check(not target.exists(),target)
            stage.rename(target)
    else:
        products=t.produce(target,parts,False)
        tables,docs=content(src,patch,products,small)
    validate_release(target,src,tables,docs)
    print(mode,"PASS",target,v.sha(target/"SHA256SUMS.txt"))


def point(root,expected,restore=False):
    """Update the single bookmark only after external browser checks. Preserve all earlier desks."""
    shortcut=root/u.BOOKMARK
    target=root/OUT
    sums=v.check(target/"SHA256SUMS.txt",expected)
    for rel,digest in v.read_manifest(sums).items():
        check((target/rel).resolve().is_relative_to(target.resolve()),rel)
        v.check(target/rel,digest)
    a=quote(u.FILE.name).encode()
    b=quote(OUT.name+"/"+d.HERE).encode()
    before=shortcut.read_bytes()
    check(not shortcut.is_symlink() and shortcut.stat().st_nlink==1 and
          before.count(b if restore else a)==2 and before.count(a if restore else b)==0,"stale pointer")
    import hashlib
    old=before.replace(b,a) if restore else before
    check(hashlib.sha256(old).hexdigest().upper()==BOOKMARK_SHA and
          v.sha(root/u.FILE)=="4160FAEBE1281C0EEC61FC391B9C6105ADD2308D17D63156D2CDE1D67415097E","previous desk")
    after=old if restore else before.replace(a,b)
    with TemporaryDirectory(prefix=".bookmark-",dir=shortcut.parent) as tmp:
        name=Path(tmp)/"shortcut"
        name.write_bytes(after)
        check(name.read_bytes()==after and shortcut.read_bytes()==before,"pointer race")
        name.replace(shortcut)
    check(shortcut.read_bytes()==after,"publication")
    print("bookmark",v.sha(shortcut))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify","bookmark","restore"),default="plan")
    parser.add_argument("--expected")
    args=parser.parse_args()
    root=args.root.resolve(strict=True)
    if args.mode in ("bookmark","restore"):
        check(bool(args.expected) and re.fullmatch("[0-9A-F]{64}",args.expected),"verified release SHA required")
        point(root,args.expected,args.mode=="restore")
    else:
        build(root,args.mode)
