"""Add chapters and local-only listening points to the immutable v649 interface."""
from collections import Counter
import json
from pathlib import Path

from . import material_counters_v652 as m

old,desk,check=m.old,m.desk,m.check
replace=desk.replace
TRACKS,MARKS="记录/尾音试听","记录/尾音位置"

GUIDE="""# SLOT 复看台 · 副屏与计数

双击「00_复看台.html」。默认九组共 11:11，本次净增 102 段、07:50.333。只想看新增内容，可点「只看新组 7」，另看两处补段：

- U191：点「伊芙 · 新补开场」（01:39.333，至 01:50.000），原二十段都在。
- M118：前 40 秒是新补的 0 至 9，之后是原 G 和加号。
- M182：每个倍率先放光环再放数字；M183 可按颜色对照；M181 只看一套合计数字，近似的亮层可在「界面小件」对照。
- 界面小件中另有本次的 97 条原文件，其中 41 条没有定位到直接调用，只供对照。12 个完全相同的别名不另放。亮层、暗层和闪光本来就不是独立剧情。
- 「句尾对照」听原始录音，跳到每个切点之前约半秒。三条声音对应五个场景，不是五部成片。第二页仍有实词、变声尾音、句后回声分别记录；画面结束不证明游戏停声。没有改动成片或字幕。「续页试听」仍可对照原 17 条、39 页。
- 第二辑素材 146 组共 3,043 段、157:25.867。加上原创长片 8 组、试审 1 组共 155 组。主文件 173 份。保留四组剧情、四组玩法、S01 试审及 05 连读试审。暂缓 11、隔离 5。无新增人工批准，无自动上传。禁止原地修改硬链接。

[本次九组](01_副屏与计数9组.m3u8) · [全部素材](MATERIAL/) · [分P名与简介](分P名与简介.csv) · [第二辑文案](第二辑投稿文案.txt) · [旧段位置](记录/计数与伊芙旧段对应.csv) · [暂缓与隔离](暂缓与隔离.csv)
"""
STYLE="""
#tails{color:inherit;background:#101b28;padding:16px;border:1px solid #425b74;border-radius:16px;
  width:min(660px,94vw);max-height:92vh;overflow:auto;box-sizing:border-box}
#tails::backdrop{background:#020a11de}
#tails h2{margin:0;font-size:1.15rem}
#endTrack{width:100%;margin:12px 0}
#pickTail,#bitType,#bitPick{max-width:100%;min-width:0}
#endNote{white-space:pre-line;line-height:1.6}
#tailJumps{display:flex;flex-wrap:wrap;gap:7px}
#endStatus{color:#fcce91;font-variant-numeric:tabular-nums}
"""
DIALOG="""
<dialog id="tails" aria-labelledby="tailsHead">
<header><h2 id="tailsHead">句尾对照 · 原声</h2><button id="leaveTails">返回</button></header>
<p>选择切点可从前半秒听到录音结束。时间按录音开头计算，不是成片时间。</p>
<select aria-label="选择原声" id="pickTail"></select>
<audio id="endTrack" controls preload="metadata"></audio>
<div id="tailJumps"></div><p id="endStatus" aria-live="polite"></p><p id="endNote"></p>
<small>仅供辨听，不能据此判断机内停声时间。没有修改成片。</small></dialog>
"""
JS="""
{
const tailData=JSON.parse($("tailJson").textContent), tails=$("tails"), endTrack=$("endTrack"), pick=$("pickTail");
let jumpAt=null;
for(const t of tailData)pick.add(new Option(t.request+"　"+t.title,t.request));
function showTail(){
  const item=tailData[pick.selectedIndex];
  endTrack.pause();jumpAt=null;
  $("endNote").textContent=item.note;
  $("endStatus").textContent="请选择切点，或直接播放整条录音。";
  endTrack.onerror=()=>$("endStatus").textContent="请检查原录音路径。";
  endTrack.src=item.url;
  $("tailJumps").replaceChildren();
  for(const [reason,at] of item.jumps){
    const btn=document.createElement("button");
    btn.textContent=reason+" "+at.toFixed(3)+" 秒";
    btn.onclick=()=>{
      jumpAt=at;endTrack.currentTime=Math.max(0,at-.5);
      endTrack.play().catch(()=>{if(tails.open && endTrack.paused)$("endStatus").textContent="请点音频播放按钮。";});
    };
    $("tailJumps").append(btn);
  }
}
function markTail(){
  if(jumpAt!==null)$("endStatus").textContent=endTrack.currentTime>=jumpAt?"已过切点，继续听原声":"切点之前";
}
endTrack.ontimeupdate=endTrack.onseeked=markTail;
$("openTails").onclick=()=>{video.pause();tails.showModal();showTail()};
pick.onchange=showTail;
$("leaveTails").onclick=()=>tails.close();
tails.onclose=()=>{jumpAt=null;endTrack.onerror=null;endTrack.pause();endTrack.removeAttribute("src");endTrack.load()};
}
"""


def listening(src,tables):
    result=[]
    for track in tables[TRACKS]:
        path,req=Path(track["path"]),track["request"]
        check(path.is_file() and not path.is_symlink() and path.suffix==".ogg" and track["render"]=="False",
              "material-only audio reference")
        m.v.check(path,track["source_sha256"])
        jumps={}
        for x in tables[MARKS]:
            if x["request"]==req:
                at=int(x["local_sample"])
                check(x["source_sha256"]==track["source_sha256"] and 0<at<int(track["samples"]),"cut")
                jumps[at]=x["reason"]+" "+x["frame"]+"f"
        note={"6379":"第二页 · 父画面和文字都已结束，原声还在说后半句。","9737":"三个场景共用这一段。两个画面切点和前景首遍结束后仍有发声，不按声音强弱猜台词。",
              "7269":"试稿 · 末尾主要是回声，暂未辨出新的词。"}[req]
        result.append(dict(request=req,title=track["title"],url=old.ui.url(src.root/m.OUT,path),
                           note="\n".join(filter(None,[note,track["ja_draft"],track["zh_draft"]])),
                           jumps=[[jumps[k],k/48000] for k in sorted(jumps)]))
    check([len(t["jumps"])for t in result]==[2,3,2],"tail scope")
    return result


def page(src,groups,roster,tables):
    page=src.path(649,desk.here).read_text("utf-8")
    top,marker,tail=page.partition('<script id="data" type="application/json">')
    raw,end,script=tail.partition("</script>")
    all_groups=groups+[x for x in json.loads(raw) if x["key"] not in m.REPLACE]
    check(len(m.index(all_groups,"key"))==155 and len(m.index(roster,"url"))==173,"player scope")
    files={x["url"]:(x["group"],x["family"],x["edition"],x["category"]) for x in roster}
    for group in all_groups:
        for edition,href in group["links"].items():
            check(files.pop(href)==(group["key"],group["family"],edition,group["kind"]),"link drift")
    check(not files,"unreferenced media")
    top=replace(top,"纯素材 139 组","纯素材 146 组")
    top=replace(top,"全部素材 139","全部素材 146")
    top=replace(top,"本轮合计 21","上批合计 21")
    top=replace(top,'<button data-lane="vertical">','<button data-lane="counters">副屏与计数 9</button>'
                '<button data-lane="additions">只看新组 7</button><button id="openTails">句尾对照 · 3 条</button>'
                '<button data-lane="vertical">')
    top=replace(top,"</style>",STYLE+"</style>")
    top=replace(top,"</nav>","</nav>"+DIALOG)
    counts=Counter(x["kind"]for x in tables[m.PANEL])
    options="".join(f'<option value="{k}">{title} · {counts[k]}</option>' for k,title in m.PANELS.items())
    top=replace(top,'<option value="named">',options+'<option value="named">')
    script=replace(script,'  if(lane==="material")','  if(lane==="additions")return x.filter==="counters"&&!["M118","U191"].includes(x.key);\n  if(lane==="material")')
    script=replace(script,'activate("vertical");',JS+'activate("counters");')
    pieces=[dict(kind=x["kind"],title=x["title"],name=x["name"],size=x["size"],frames=int(x["frames"]),
                 url=x["url"])for x in tables[m.PANEL]]
    before,chunk,after=top.partition('<script id="parts" type="application/json">')
    previous,sep,rest=after.partition('</script>')
    check(len(pieces)==191 and pieces[:94]==json.loads(previous),"interface context")
    packed=desk.old.u.encoded
    voices='<script id="tailJson" type="application/json">'+packed(listening(src,tables))+'</script>'
    return before+chunk+packed(pieces)+sep+rest+voices+marker+packed(all_groups)+end+script


def copywriting(src,anchors,materials):
    previous=src.path(649,"第二辑投稿文案.txt").read_text("utf-8")
    marker="【置顶评论 · 以下时间按各自分 P 计算】"
    header,body=previous.split(marker)
    times,tail=body.split("【全部分P名与简介】")
    check(all(tail.count(x["分P名"])==1 for x in src.rows(649,m.base.MATERIAL)),"prior copy")
    header=replace(header,"【只发这次的五组竖屏时】",
                  "【只发这次九组时】\n机台跳出十倍奖励时，你会先看到数字，还是包在外面的光环？这次把它们分开看。"
                  "从两倍到十倍，光环和数字各自都有一套动作。还补回了伊芙在副屏上的开场，"
                  "把前兆边框从白光排到彩虹，最后收录连打与结算时一闪而过的数字。全辑无声，保留原始画幅和速度。\n\n【只发五组竖屏时】")
    points="".join("\n"+m.stem(g)+"\n"+"".join(x["stamp"]+" "+x["heading"]+"\n" for x in anchors if x["group"]==g)
                   for g in m.REELS)
    intro="".join("\n"+x["分P名"]+"\n"+x["分P简介"]+"\n" for x in materials)
    return header+marker+"\n"+points+times+"【全部分P名与简介】\n"+intro
