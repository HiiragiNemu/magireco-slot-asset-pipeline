"""A single, immutable review shelf for all languages and native-size material.

Plan never writes. Build checks a same-volume candidate before publishing.
The human-facing bookmark remains on the previous validated desk until QA.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote

from . import material_native_shelf_v634 as w

h, m, base, v, check = w.h, w.m, w.base, w.v, w.check
OUT = h.OUT.parent/"00_统一复看_v634_20261220"
PREV = 631
HERE = "00_复看台.html"
BANNER = """魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投

拉下拉杆，彩羽的灵魂宝石会一点点亮起来。这次把宝石、人物和画面四周的闪光分开放，刚好可以看清每一道光从哪里来。

这一辑也收了平时容易错过的副屏画面。彩羽从第一张到第五张卡换了哪些动作？八千代的七夕装、小圆的晴着藏在哪一页？想看魔女与传闻，可以直接跳到十二张卡面，从钟摆的魔女一直翻到万年樱。

其余分 P 还有角色表情、武器动作、机会提示、胜利光环和加算数字。按用途整理，不是一次游戏实录。全部保留各自的原始画幅，不另配音、不加音乐。黑底、留白和很短的闪光是单独图层的样子，方便和剧情版对照。

【只发这次十组时】
从触摸副屏的角色卡，到彩羽、八千代、鹤乃、纱奈和菲莉希亚的灵魂宝石，再到十二张魔女与传闻卡，这次收了十组街机版无声素材。后半还有对话立绘、日文气泡、按键提示和胜利光效。保留原始比例和速度，气泡很快，可以暂停读字。部分独立素材未确认在游戏里的出现场合，不按剧情顺序播放。

"""
NOTES = {
    "M152":"72 张卡面，最后一段是独立星光。点名字跳到对应的第一张卡。",
    "M153":"前六张魔女，后六张传闻。点下方标题直接跳转。",
    "M154":"同一人的宝石和角色层分开对照。五色外框另见 M155，不模拟单局演出。",
    "M155":"对照 M154。原生画幅不同，不放大、不把光框直接套在宝石上。",
    "M156":"每个入场动作只放一遍。仅展示 232×232 这一档，不叠加剧情对白。最后一项只确认了素材，未找到出现场次。",
    "M157":"看尖角朝向和纹样。另一套五种结果框在 M115。",
    "M158":"每段原速仅 20 帧。可切到「逐条读气泡」，自动停在每条的第 17 帧。末尾两种标点仅作素材对照。",
    "M159":"数字淡出后有黑场。仅收不同的 128×128 画面，同画面换名不再重放。",
    "M160":"两对光效都保留各自的入场和循环，单独复看，不是任何隔离剧情的修复。",
    "M161":"与 M160 对照，画幅和配色都不同。仅收银色版。"}
GUIDE = """# 双击 00_复看台.html

- 看过 v631：只看 M152–M161。10 组、516 段，28:00.167。可从副屏卡片、灵魂宝石或对话立绘中的任一组开始。M158 的「逐条读气泡」只控制本地播放器，不改变视频。
- 过往 114 组纯素材继续保留。纯素材合计 124 组，2,489 段，124:16.467。首辑 13 组只用来核对，未混进此批。第二辑的标题、正文、置顶定位和各分 P 名见文案。
- 另有原创长片 8 组、编辑试审 S01 一组。合计 133 组、151 个文件。三种语言只算一组。11 项暂缓与 5 项隔离不变；不会自动记录通过或代为投稿。
- M156 末尾桃子、M158 最后两种标点，仅供查看独立画面，未证明出现场次。其余也不表示还原单次运行或允许把有声场景按静音处理。所有来源保留。M156 的其他宽度版本与循环另见下方原文件索引。
- 现有素材与 S01 沿用同盘硬链接，旧长片从原位置打开，勿原位修改。旧页仍可用同级 00_统一复看_v631_20261220 回看。

[打开复看台](00_复看台.html)　[十组连播](01_本次10组.m3u8)　[素材](MATERIAL/)　[分 P 文案](第二辑投稿文案.txt)
[其余宽度和循环的原位置](记录/仅索引的动作变体.csv)　[各来源去向](记录/原生尺寸去向.csv)
"""
READER = """
const reader=$("reader"), lines=$("phrases");
let phrase=0;
function readBubble(i) {
    if(!current||current.key!=="M158"||video.readyState<1)return;
    phrase=Math.max(0,Math.min(current.bubbles.length-1,i));
    video.pause();
    video.currentTime=(current.bubbles[phrase][0]+16)/30;
    lines.value=String(phrase);
    $("bubblePrev").disabled=phrase===0;
    $("bubbleNext").disabled=phrase===current.bubbles.length-1;
}
$("bubblePrev").onclick=()=>readBubble(phrase-1);
$("bubbleNext").onclick=()=>readBubble(phrase+1);
$("bubbleHere").onclick=()=>readBubble(Math.floor(video.currentTime*30/20));
lines.onchange=()=>readBubble(Number(lines.value));
function setupReader(x){
    reader.hidden=!x.bubbles; lines.replaceChildren();
    if(reader.hidden)return;
    phrase=0; $("bubblePrev").disabled=true;$("bubbleNext").disabled=false;
    for(const [i,[at,name]] of x.bubbles.entries()){
        lines.add(new Option(String(i+1)+" / "+x.bubbles.length+"　"+name,String(i)));
    }
}
"""
READCONTROLS = """<div id="reader" hidden><div class="line">
<button id="bubbleHere">逐条读气泡</button><button id="bubblePrev">前一条</button>
<select aria-label="按人物选气泡" id="phrases"></select><button id="bubbleNext">后一条</button>
</div></div>"""
BADGES = """<button data-lane="fresh">本次素材 10</button><button data-lane="new">上次 7</button>"""


def inject(html, add, roster, held):
    top,start,page=html.partition('<script id="data" type="application/json">')
    raw,end,script=page.partition("</script>")
    check(start and end, "missing data")
    groups=add+json.loads(raw)
    validate(groups,roster,held)
    for before,after in [("纯素材 114 组","纯素材 124 组"),("全部素材 114","全部素材 124"),
                         ('<button data-lane="new">新增素材 7</button>',BADGES),
                         ("标题后 6 组","上次除标题 6"),("上批 25","较早 25"),
                         ('<div id="tracks"',READCONTROLS+'<div id="tracks"'),
                         ("</style>","select{max-width:100%;padding:8px;font:inherit;color:#eef3f8;"
                          "background:#1a2939;border:1px solid #3c5267;border-radius:8px}"
                          "#reader .line{margin:8px 0}video.upright{aspect-ratio:auto;height:min(60vh,570px)}"
                          "#seek{max-height:210px;overflow:auto}#seek button{text-align:left}</style>")]:
        check(top.count(before)==1, before)
        top=top.replace(before,after)
    for before,after in [('activate("new");','activate("fresh");'),("function play(",READER+"\nfunction play("),
                         ("current=x;",'current=x;setupReader(x);video.classList.toggle("upright",x.dims==="192x320");'),
                         ("jumps.replaceChildren();","jumps.replaceChildren();jumps.scrollTop=0;")]:
        check(script.count(before)==1,before)
        script=script.replace(before,after)
    return top+start+json.dumps(groups,ensure_ascii=False).replace("<","\\u003c")+end+script


def validate(groups,roster,held):
    block={x["family"] for x in held}|h.s.prior.desk.ledger.BANNED
    check(Counter(x["status"] for x in held)=={"HOLD":11,"QUARANTINED":5},"blocked count")
    urls=m.index(roster,"url")
    check(len(m.index(roster,"sha256"))==len(urls)==sum(len(x["links"]) for x in groups)==151
          and len(m.index(groups,"key"))==133, "repeated link")
    for x in groups:
        keys=set(re.findall(r"ac\d{4}",x["family"]))
        check(keys and not keys&block,"forbidden family")
        for family in keys:
            base.require_schedulable(family)
        editions={"material"} if x["kind"]=="material" else {"zh","ja","none"}
        check(set(x["links"])==editions,"languages")
        for edition,url in x["links"].items():
            row=urls[url]
            check((row["group"],row["family"],row["category"],row["edition"])==
                  (x["key"],x["family"],x["kind"],edition) and row["technical_qa"]=="PASS"
                  and row["auto_upload"]=="False", "group mismatch")
            if x["key"] in w.META:
                check(row["human_record"]==h.desk.REVIEW and x["filter"]=="fresh"
                      and row["dimensions"]==x["dims"] and x["duration"]==v.stamp(int(row["frames"]))
                      and not any(k in url for k in ("__none","__ja","__zh")),url)
                points=[frame for frame,title in x["seek"]]
                check(points and points==sorted(set(points)) and points[0]==0 and points[-1]<int(row["frames"]),"seek")


def bubbles(parts):
    labels={"lev":"标点","w1":"白 1","w2":"白 2","w3":"白 3","w4":"白 4","b":"蓝","b2":"蓝 2",
            "r":"红","hanabi":"烟花","kegare":"暗色"}
    out=[]
    for x in parts:
        if x["group"]=="M158":
            check(x["frames"]==20 and x["start_frame"]==20*len(out),"bubble clock")
            key=x["name"].split("_tx_")[1].split("_")[0]
            out.append([x["start_frame"],x["heading"]+" · "+labels[key]])
    check(len(out)==108,"count")
    return out


def copywriting(src,anchors):
    text=src.path(PREV,"第二辑投稿文案.txt").read_text("utf-8")
    _,marker,timeline=text.partition("【置顶评论 · 以下时间按各自分 P 计算】")
    stamps,tag,descr=timeline.partition("【全部分P名与简介】")
    check(marker and tag,"copy layout")
    heads = "".join("\n"+w.stem(k)+"\n"+"".join(x["stamp"]+" "+x["heading"]+"\n"
                    for x in anchors if x["group"]==k) for k in w.META)
    notes = "".join("\n"+w.stem(k)+"\n"+w.META[k][-1]+"\n" for k in w.META)
    return BANNER+marker+"\n"+heads+stamps+tag+"\n"+notes+descr


def content(src,patch,products):
    tables={p[:-4]:src.rows(PREV,p[:-4]) for p in src.indices[PREV] if p.endswith(".csv")}
    tables.update(patch)
    parts=tables[w.TABLE]
    anchors=tables[w.CHAPTERS]
    tables[w.AUDIT]=products
    delivered=m.index(products,"group")
    old=src.folders[PREV]
    target=src.root/OUT
    roster,materials,groups=[],[],[]
    for k,(family,size,count,n,title,desc) in w.META.items():
        name=w.stem(k)+".mp4"
        item=delivered[k]
        check((item["file"],item["frames"],item["segments"],item["dimensions"])==(name,n,count,size)
              and item["audio"]=="absent" and item["all_cuts_match"] and not item["human_approved"],name)
        sha=item["sha256"]
        rel="MATERIAL/"+name
        materials.append(dict(分P名=w.stem(k),分P简介=desc,文件名=name,系列=family,批次="v634 原生素材",
                              帧数=n,时长=v.stamp(n),原生画幅=size,来源=w.TABLE+".csv",方法="stream_copy",
                              SHA256=sha,状态=h.desk.REVIEW,上一入口=""))
        roster.append(dict(group=k,family=family,category="material",title=w.stem(k),edition="material",frames=n,
                           dimensions=size,description=desc,path=str(target/rel),sha256=sha,url=quote(rel),
                           technical_qa="PASS",human_record=h.desk.REVIEW,auto_upload="False"))
        entry=dict(key=k,family=family,title=title,kind="material",description=desc,focus=NOTES[k],
                   links={"material":quote(rel)},duration=v.stamp(n),dims=size,filter="fresh",jp_change=False,
                   seek=[[x["first"],x["heading"]] for x in anchors if x["group"]==k])
        if k=="M158":
            entry["bubbles"]=bubbles(parts)
        groups.append(entry)
    for x in tables[base.MATERIAL]:
        prev=old/"MATERIAL"/x["文件名"]
        check(prev.name==x["文件名"] and prev.is_file() and not prev.is_symlink() and
              src.indices[PREV]["MATERIAL/"+prev.name]==x["SHA256"],prev)
        materials.append(dict(x,方法="hardlink",上一入口=str(prev)))
    for x in tables[base.ROSTER]:
        path=Path(x["path"])
        rel=unquote(x["url"])
        check((old/rel).resolve()==path.resolve(),"prior URL")
        if x["category"]=="material" or x["group"]=="S01":
            check(src.indices[PREV][rel]==x["sha256"] and not path.is_symlink()
                  and path.resolve().is_relative_to(old.resolve()),"foreign item")
            x=dict(x,path=str(target/rel))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()),"unexpected film")
            v.check(path,x["sha256"])
        check((target/rel).resolve()==Path(x["path"]).resolve(),"broken link")
        roster.append(x)
    check(len(m.index(materials,"文件名"))==124 and sum(int(x["帧数"]) for x in materials)==223694,"material totals")
    tables[base.MATERIAL]=materials
    tables[base.ROSTER]=roster
    tables[base.CUTS]=tables[base.CUTS]+[
        dict(id=x["group"],batch="v634",name=x["name"],source_sha256=x["sha256"],first=x["start_frame"],
             frames=x["frames"],dims=x["dims"]+"/yuv420p",frame_sequence=x["sequence"]) for x in parts]
    check(len(m.index(tables[base.CUTS],"source_sha256"))==len({w.z.key(k)for k in tables[base.CUTS]})==2618,
          "source overlap")
    html=inject(src.path(PREV,HERE).read_text("utf-8"),groups,roster,tables[base.HOLDS])
    copy=copywriting(src,anchors)
    check(all(copy.count(x["分P名"])>=1 for x in materials),"missing text")
    meta=src.doc(PREV,"记录/SUMMARY")
    meta.update(version=634,prior=PREV,groups=133,files=151,material_groups=124,material_frames=223694,
                material_cuts=2489,prior_material_hardlinks=114,prior_trial_hardlinks=3,
                added_material=list(w.META),added_material_sha256={k:x["sha256"]for k,x in delivered.items()},
                native_sizes_total=74,other_dimensions_reviewed=1012,
                added_material_frames=50405,added_chapters=len(anchors),pins=w.PINS,
                other_decisions=Counter(x["disposition"]for x in tables[w.LEDGER]))
    docs={HERE:html,"00_进度.md":GUIDE,"第二辑投稿文案.txt":copy,
          "记录/SUMMARY.json":json.dumps(meta,ensure_ascii=False,indent=2)+"\n"}
    for lang in ("zh","ja"):
        name=f"记录/试审__{lang}.srt"
        docs[name]=src.path(PREV,name).read_text("utf-8")
    for title,items in [("01_本次10组",materials[:10]),("02_上次7组",materials[10:17]),("03_纯素材124组",materials),
                        ("04_副屏与宝石4组",materials[:4])]:
        docs[title+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return tables,docs


def verify(stage,src,tables,docs):
    check(stage.parent == (src.root/OUT).parent, "stage must be a sibling for film links")
    h.desk.verify(stage,tables,docs)
    for rel in h.s.PATHS.values():
        check((stage/rel).samefile(src.path(PREV,rel)), "trial changed")
    for entry in tables[base.ROSTER]:
        path=stage/unquote(entry["url"])
        check(path.is_file() and not path.is_symlink(),path)
        if entry["category"]!="material" and entry["group"]!="S01":
            check(path.samefile(entry["path"]),"old film")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=parser.parse_args()
    root=args.root.resolve(strict=True)
    target=root/OUT
    src,parts,patch=w.plan(root)
    print("plan",len(parts),sum(x["frames"] for x in parts),len(patch[w.CHAPTERS]),
          Counter(x["disposition"]for x in patch[w.LEDGER]),flush=True)
    if args.mode=="plan":
        return
    if args.mode=="build":
        check(not target.exists(),target)
        with TemporaryDirectory(prefix=".v634-",dir=target.parent) as tmp:
            # Longforms are relative links to a sibling of the published desk.
            stage=Path(tmp)
            (stage/"MATERIAL").mkdir(parents=True)
            products=w.produce(stage,parts,True)
            tables,docs=content(src,patch,products)
            (stage/"记录").mkdir()
            for row in tables[base.MATERIAL]:
                if row["上一入口"]:
                    (stage/"MATERIAL"/row["文件名"]).hardlink_to(row["上一入口"])
            for rel in h.s.PATHS.values():
                (stage/rel).parent.mkdir(parents=True)
                (stage/rel).hardlink_to(src.path(PREV,rel))
            for name,rows in tables.items():
                v.save_rows(stage/(name+".csv"),rows)
            for name,text in docs.items():
                with (stage/name).open("x",encoding="utf-8") as f:
                    f.write(text)
            files=sorted(p for p in stage.rglob("*") if p.is_file())
            with (stage/"SHA256SUMS.txt").open("x",encoding="utf-8") as f:
                f.writelines(f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files)
            verify(stage,src,tables,docs)
            check(not target.exists(),target)
            stage.rename(target)
    else:
        products=w.produce(target,parts,False)
        tables,docs=content(src,patch,products)
    verify(target,src,tables,docs)
    print(args.mode,"PASS",target,v.sha(target/"SHA256SUMS.txt"))


if __name__=="__main__":
    main()
