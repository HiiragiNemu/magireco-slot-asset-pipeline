"""An offline, metadata-only comparison panel. Existing MP4s stay where they are."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote,urlsplit

from . import material_positions_v637 as positions

desk = positions.sound.desk
v,w,check = desk.v,desk.w,desk.check
PINS = {634:positions.PINS[634],637:(positions.OUT,
        "79662A3CBC26B8001C71841111A38D61D1B5025C6CE8F2E543ABD8E315E45B70")}
FILE = desk.OUT.parent/"00_统一复看_含动作对照_v638_20261220.html"
BOOKMARK = FILE.with_name("00_打开最新复看台.html")
PRIOR = "401BD184546ADBF8221824B2FD2185D403D2B761EFF1A0ED5EA443BAD9482817"
POSE = dict(def_="常态", taiki="待机", glad1="高兴 1", glad2="高兴 2", ang1="生气 1", ang2="生气 2",
            sad1="难过 1",sad2="难过 2",sad="难过",shy="害羞",sup1="惊讶 1",sup2="惊讶 2",
            silent="无言",grd="GRD")
POSE["def"] = POSE.pop("def_")
CHOOSE = """<button id="compareOpen" aria-haspopup="dialog">动作对照 · 不计分 P</button>"""
PANEL = """
<dialog id="compare" aria-labelledby="compareTitle">
<header><h2 id="compareTitle">素材对照</h2><button id="back">返回复看台</button></header>
<p class="hint">直接查看原文件，不新增投稿分 P。LP 并不总是片尾。两段均按原速播放一次，可单独重播。</p>
<div class="line" id="facets">
<button data-show="left">可直接出场 88</button><button data-show="wide">宽版立绘 11</button>
<button data-show="M156">方形立绘 183</button><button data-show="M157">对白框 7</button>
<button data-show="M158">气泡 108</button><button data-show="all">全部 309</button>
</div>
<div class="line"><input type="search" id="actor" placeholder="查人物、表情或文件名" aria-label="查对照素材">
<small id="hits" aria-live="polite"></small></div>
<div class="line">
<button id="pairPrev" aria-label="上一对">上一对</button>
<select aria-label="选择素材对" id="take"></select>
<button id="pairNext" aria-label="下一对">下一对</button>
<button id="playBoth">一起重播</button>
</div>
<p id="sourceState" role="status"></p>
<div class="visuals">
<section><h3 id="leftLabel">常规段</h3><video id="firstClip" muted controls playsinline preload="auto"></video></section>
<section><h3 id="rightLabel">LP 段</h3><video id="lpClip" muted controls playsinline preload="auto"></video></section>
</div>
<p id="pairWarn" role="alert"></p>
</dialog>"""
STYLE = """
#compare{color:inherit;background:#101b28;border:1px solid #425b74;border-radius:16px;width:min(1040px,94vw);
box-sizing:border-box;padding:16px;max-height:92vh;overflow:auto}
#compare::backdrop{background:#020a11de}
#compare h3{margin:4px 0;font-size:15px}
#compare .line{margin:8px 0}
#compare .visuals{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
#compare video{height:min(40vh,385px);aspect-ratio:auto}
#actor{width:min(360px,100%)}#take{max-width:100%;min-width:0;flex:1}
#sourceState{font-size:15px;padding:8px 12px;border-left:3px solid #65cbb2;background:#192934}
#pairWarn{color:#ffd58b}
@media(max-width:650px){#compare{padding:10px}#take{flex-basis:100%;order:-1}
#compare .visuals{grid-template-columns:minmax(0,1fr)}#compare video{height:min(34vh,260px)}}
"""
SCRIPT = """
const pairs=JSON.parse($("pairs").textContent), dialog=$("compare"), take=$("take");
const views=[$("firstClip"),$("lpClip")], facets=Array.from(dialog.querySelectorAll("[data-show]"));
let activePairs=[],mode="left",position=0,nonce=0;
function pairStop(){
    nonce++;
    for(const clip of views){
        clip.onerror=null;clip.pause();clip.removeAttribute("src");clip.load();
    }
}
function selectPair(n){
    pairStop();
    $("pairWarn").textContent="";
    position=Math.max(0,Math.min(activePairs.length-1,n));
    $("pairPrev").disabled=!position;
    $("pairNext").disabled=position>=activePairs.length-1;
    take.disabled=$("playBoth").disabled=activePairs.length===0;
    dialog.querySelector(".visuals").hidden=!activePairs.length;
    $("hits").textContent=activePairs.length?(position+1)+" / "+activePairs.length+" 对":"无匹配";
    if(!activePairs.length){
        $("sourceState").textContent="试试清空搜索，或在「全部」里找。";
        return;
    }
    const p=activePairs[position];
    take.value=String(position);
    $("sourceState").textContent=p.note;
    $("leftLabel").textContent="常规段 · "+p.frames[0]+" 帧";
    $("rightLabel").textContent="LP 段 · "+p.frames[1]+" 帧";
    for(const [i,clip] of views.entries()){
        const token=nonce;
        clip.onerror=()=>{if(token===nonce)$("pairWarn").textContent="请检查原始素材路径是否仍可访问。";};
        clip.src=p.urls[i];
    }
}
function updatePairs(n=0){
    const query=$("actor").value.toLowerCase().trim();
    for(const b of facets)b.setAttribute("aria-pressed",b.dataset.show===mode);
    activePairs=pairs.filter(p=>(mode==="all"||mode===p.group||(mode==="left"&&p.first>0))
        &&(p.title+" "+p.name).toLowerCase().includes(query));
    take.replaceChildren();
    for(const [i,p] of activePairs.entries())take.add(new Option(p.title,String(i)));
    selectPair(n);
}
for(const button of facets)button.onclick=()=>{
    $("actor").value="";mode=button.dataset.show;updatePairs();
};
$("compareOpen").onclick=()=>{
    video.pause();dialog.showModal();$("actor").value="";
    mode=current&&["M156","M157","M158"].includes(current.key)?current.key:"left";
    const i=mode==="left"?0:pairs.filter(p=>p.group===mode).findLastIndex(p=>p.frame<=video.currentTime*30+.01);
    updatePairs(Math.max(i,0));
};
$("actor").oninput=()=>updatePairs();
take.onchange=()=>selectPair(Number(take.value));
$("pairPrev").onclick=()=>selectPair(position-1);
$("pairNext").onclick=()=>selectPair(position+1);
$("playBoth").onclick=()=>{
    const token=nonce;
    for(const clip of views){
        clip.currentTime=0;
        clip.play().catch(()=>{if(token===nonce)$("pairWarn").textContent="可用画面下方播放键单独查看。";});
    }
};
$("back").onclick=()=>dialog.close();
dialog.onclose=()=>{if(!dialog.open)pairStop();};
"""


def path_to(base,path):
    check(not path.is_symlink() and path.is_file() and path.resolve()==path, "invalid target")
    ref = quote(Path(os.path.relpath(path,base)).as_posix())
    check(not urlsplit(ref).scheme and (base/unquote(ref)).resolve()==path,"relative path")
    return ref


def record(x, old, base):
    group = x["group"] if x["group"]!="WIDE" else "wide"
    name = x["name"]
    l, f = int(x["independent_left"]), int(x["following"])
    if group=="wide" or group=="M156":
        prefix, role, costume, pose = name.removeprefix("ac0902_").split("_")
        check(prefix=="serifu" and costume in ("cosA","cosB","cosC"), name)
        title = w.ROLES[role]+" · "+costume[-1]+" · "+POSE[pose]
    elif group=="M157":
        title = old[name]["heading"]+" · 对白框"
    else:
        check(group=="M158", "unexpected desk group")
        code = name.split("_tx_")[1].split("_")[0]
        title = old[name]["heading"]+" · "+dict(w1="白 1",w2="白 2",w3="白 3",w4="白 4",
                    b="蓝",b2="蓝 2",r="红",hanabi="烟花",kegare="暗色",lev="标点")[code]
        if code=="lev":
            title+=" · "+name.split("_tx_")[1]
    title+="　"+x["dims"].replace("x","×")
    if l:
        note=f"有 {l} 处左侧人物直接从 LP 开始，另有 {f} 处先放常规段再接 LP。"
    elif f:
        note=f"已核对的 {f} 处均先放常规段，再接 LP。"
    else:
        check(x["state"] in ("NAMED_NOT_TIMED","UNPLACED"),"placement")
        note="有来源关联，尚未确定在场景里怎样衔接。" if x["state"]=="NAMED_NOT_TIMED" else "只有素材，尚未确定出现位置。"
    if group=="wide":
        check(name not in old,"duplicate width")
        at = -1
    else:
        y = old[name]
        check((y["group"],y["identity"],y["path"],y["sha256"])==
              (group,x["base"],x["intro_path"],x["intro_sha256"]),"prior clip")
        at = int(y["start_frame"])
    paths = [Path(x[k+"_path"]) for k in ("intro","loop")]
    check(paths[0].stem==name and paths[1].stem in (name+"_LP",name+"_lp")
          and all(p.suffix==".mp4" for p in paths),"unexpected source")
    return dict(name=name,title=title,group=group,frame=at,note=note,first=l,dims=x["dims"],
                frames=[int(x["first_frames"]),int(x["loop_frames"])],urls=[path_to(base,p) for p in paths])


def panel(root):
    src = desk.base.captions.Sources(root,PINS)
    base = root/FILE.parent
    previous = src.folders[634]
    old = w.m.index(src.rows(634,w.TABLE),"name")
    items = [record(x,old,base) for x in src.rows(637,"PAIRS")]
    items.sort(key=lambda x:(x["group"],x["frame"],x["name"]))
    check(len({ref for p in items for ref in p["urls"]})==618 and
          Counter(p["group"] for p in items)=={"M156":183,"M157":7,"M158":108,"wide":11} and
          sum(p["first"]>0 for p in items)==88 and len({p["title"] for p in items})==309,"selector count")
    source = src.path(634,desk.HERE).read_text("utf-8")
    top,tag,data = source.partition('<script id="data" type="application/json">')
    raw,end,js = data.partition("</script>")
    check(tag and end and top.count("</nav>")==top.count("</style>")==1,"template")
    original = json.loads(raw)
    roster = src.rows(634,desk.base.ROSTER)
    desk.validate(original,roster,src.rows(634,desk.base.HOLDS))
    links = w.m.index(roster,"url")
    for x in original:
        for edition,rel in x["links"].items():
            p = (previous/unquote(rel)).resolve(strict=True)
            check(p==Path(links[rel]["path"]) and p.is_relative_to(base),"unexpected shelf location")
            x["links"][edition] = path_to(base,p)
    def rebase(match):
        p = (previous/unquote(match[1])).resolve(strict=True)
        check(p.is_relative_to(base),"foreign footer")
        return 'href="'+path_to(base,p)+'"'
    top,n = re.subn('href="([^"]+)"',rebase,top)
    check(n==5 and js.count('activate("fresh");')==1,"old template changed")
    top = top.replace("</nav>",CHOOSE+"</nav>"+PANEL).replace("</style>",STYLE+"#compare [hidden]{display:none}</style>")
    top += '<script id="pairs" type="application/json">'+encoded(items)+'</script>\n'
    js = js.replace('activate("fresh");',SCRIPT+'\nactivate("fresh");')
    return (top+tag+encoded(original)+end+js).encode("utf-8")


def encoded(data):
    return json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")


def bookmark(root, expected):
    target = root/FILE
    check(v.sha(target)==expected and target.read_bytes()==panel(root),"unverified desk")
    shortcut = root/BOOKMARK
    check(not shortcut.is_symlink() and shortcut.stat().st_nlink==1 and v.sha(shortcut)==PRIOR,"stale pointer")
    old = quote((desk.OUT/desk.HERE).relative_to(FILE.parent).as_posix()).encode()
    new = quote(FILE.name).encode()
    data = shortcut.read_bytes()
    check(data.count(old)==2 and new not in data, "old URL")
    with TemporaryDirectory(prefix=".v638-",dir=target.parent) as tmp:
        name = Path(tmp)/"bookmark"
        name.write_bytes(data.replace(old,new))
        check(name.read_bytes().replace(new,old)==data and v.sha(shortcut)==PRIOR,"pointer race")
        name.replace(shortcut)
    check(shortcut.read_bytes()==data.replace(old,new),"pointer changed")
    print("bookmark",v.sha(shortcut))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify","bookmark"),default="plan")
    parser.add_argument("--verified-html")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode=="bookmark":
        bookmark(root,args.verified_html)
        return
    target = root/FILE
    content = panel(root)
    if args.mode=="build":
        check(not target.exists(),target)
        with TemporaryDirectory(prefix=".v638-",dir=target.parent) as tmp:
            candidate=Path(tmp)/"desk"
            candidate.write_bytes(content)
            check(candidate.read_bytes()==content and not target.exists(),"stage")
            candidate.rename(target)
    if args.mode!="plan":
        check(not target.is_symlink() and target.read_bytes()==content,"readback")
    print(args.mode,"PASS",target,hashlib.sha256(content).hexdigest().upper())


if __name__=="__main__":
    main()
