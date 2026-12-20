"""Local-only review UI; recording text is a listening aid, not a released subtitle track."""
import json
import os
from pathlib import Path
from urllib.parse import quote

from . import material_portraits_v649 as m

desk, check, index, replace = m.desk, m.check, m.index, m.desk.replace
GUIDE = """# SLOT 复看台 · 竖屏补全

从原入口或同目录 00_复看台.html 打开。先看「竖屏新编 5」，共 02:45.500。新版比 v646 净增 29 段、01:40.000，其余 11 段均为原画面。这里的先后次序只用于对照。

- M178 七张加算卡。M179 把原 U162、U163、U164、U173 合在一起，前三人各补两秒入场。00:12 是原来八秒的暴走彩羽。暗场在源里，不用跳过。
- M116 先放待机，再看白、红、烟花三种竖屏标题。可对照横版 M108。U197 在原来电画面里补上接听、拒绝与结束三种按钮高亮。胜利画面和 U190 的 00:02 是同一文件，不再放一次。M180 对照剪影与两版标题。
- 「界面小件」最下方可看 ac7210 的两张灰底字卡，仅供查证。第一张写着“仮BG”，第二张是捕获提示。不作为原创片、分 P 或游戏中出现的证据。
- 「续页试听」按 17 份源录音查 19 个场景、39 页正文，可切换两条复用录音的不同换页点。字稿供核对，非成片。日文按原页面、中文待审。试听只切换高亮，不裁切声音、不新增说话人。原声在原始位置，需保留研究目录结构。05《传闻讲述人》原有的连读试审仍在。
- 纯素材第二辑 139 组、2,941 段，149:35.533。旧 6 组整合到 5 组新编里，才会从 140 组变成 139 组。全部原生大小、原速无声。22 个旧文件仅修正时间戳，不需要因内容重看。原文件没有删除。
- 总计 148 组、166 个主文件，按组 182:46.900。4 组剧情、4 组玩法和 S01 试审各保留三个版本。11 项暂缓、5 项隔离不变。TV 动画剪辑、编号 STORY、SP 回顾不收。未代投，未自动批准。不要原地编辑硬链接。

[本次五组](01_竖屏新编5组.m3u8) · [全部素材](MATERIAL/) · [分P名与简介](分P名与简介.csv) · [投稿文案](第二辑投稿文案.txt) · [旧组对应](记录/旧组逐段去向.csv) · [字幕逐页](记录/续页试听正文.csv) · [暂缓与隔离](暂缓与隔离.csv)
"""
STYLE = """
#listen{color:inherit;background:#101b28;padding:16px;border:1px solid #425b74;border-radius:16px;
  width:min(740px,94vw);max-height:92vh;overflow:auto;box-sizing:border-box}
#listen::backdrop{background:#020a11de}
#listen .line{margin:8px 0}
#listen select{min-width:0;max-width:100%;flex:1}
#listen h2{margin:0;font-size:1.15rem}
#voice{width:100%;display:block;margin:10px 0}
#listenCue{display:grid;gap:8px}
#listenCue button{text-align:left;white-space:normal;line-height:1.55;border-left:4px solid transparent;padding:8px 12px}
#listenCue button[aria-current=true]{border-left-color:#87ead3;background:#173c3f}
#listenCue span{display:block;white-space:pre-line}
#listenCue span[lang=ja]{font-size:.92em;color:#c5d5e6}
#listenCue small{display:block}
#voiceNote{font-size:.9em;color:#fcce91}
#voiceWarn{color:#ffcbcb}
#listening{border-color:#6bcdbd}
"""
BOX = """
<dialog id="listen" aria-labelledby="voiceHead">
<header><h2 id="voiceHead">续页试听 · 17 条原声</h2><button id="leaveVoice">返回</button></header>
<p class="hint">声音只播一次，点击某页可从换页点复听。正文按原页保留；中文是待审稿。高亮用于连读，不代表机内字幕结束时间。</p>
<div class="line"><select id="voicePick" aria-label="选录音"></select></div>
<div class="line"><button id="prevVoice">上一条</button><button id="nextVoice">下一条</button>
<label><input type="checkbox" id="voiceAuto"> 连听</label><small id="voicePos"></small></div>
<div class="line"><select id="voiceEvent" aria-label="换页时点"></select></div>
<audio id="voice" controls preload="metadata"></audio>
<p id="voiceWarn" role="alert"></p><div id="listenCue"></div><p id="voiceNote"></p>
</dialog>
"""
JS = """
const listeningTracks=JSON.parse($("voiceJson").textContent);
const box=$("listen"),audio=$("voice"),titles=$("voicePick"),versions=$("voiceEvent");
let listeningIndex=0,displayed=null;
for(const [i,t] of listeningTracks.entries())titles.add(new Option(String(i+1).padStart(2,"0")+"　"+t.title,String(i)));
function soundPosition(){
  if(!displayed)return;
  const n=audio.currentTime*30;
  for(const [i,b] of Array.from($("listenCue").children).entries()){
    const active=n>=displayed.pages[i][0]&&(i===displayed.pages.length-1||n<displayed.pages[i+1][0]);
    b.setAttribute("aria-current",String(active));
  }
}
function playLine(){
  audio.play().catch(()=>{if(box.open&&audio.paused)$("voiceWarn").textContent="请点音频播放按钮。";});
}
function showVariant(){
  displayed=listeningTracks[listeningIndex].variants[versions.selectedIndex];
  $("voiceNote").textContent=displayed.note;
  const list=$("listenCue");list.replaceChildren();
  displayed.pages.forEach(([frame,ja,zh],i)=>{
    const b=document.createElement("button"), time=document.createElement("small");
    time.textContent=(frame/30).toFixed(3)+" 秒　"+(i?"续页 "+i:"开头");
    b.append(time);
    for(const [language,message] of [["ja",ja],["zh",zh]]){
      const line=document.createElement("span");line.lang=language;line.textContent=message;b.append(line);
    }
    b.onclick=()=>{audio.currentTime=frame/30;soundPosition();playLine();};list.append(b);
  });
  soundPosition();
}
function loadVoice(i,resume=false){
  if(i<0||i>=listeningTracks.length)return;
  audio.pause();audio.onerror=null;listeningIndex=i;titles.selectedIndex=i;
  const item=listeningTracks[i];
  versions.replaceChildren();
  for(const [j,x] of item.variants.entries())versions.add(new Option(x.label,String(j)));
  versions.disabled=item.variants.length===1;
  $("voicePos").textContent=(i+1)+" / "+listeningTracks.length;
  $("prevVoice").disabled=!i;$("nextVoice").disabled=i===listeningTracks.length-1;
  $("voiceWarn").textContent="";
  audio.onerror=()=>{if(box.open)$("voiceWarn").textContent="未能打开原声。可在记录／续页试听场景表中查看原位置。";};
  audio.src=item.url;showVariant();if(resume)playLine();
}
audio.ontimeupdate=audio.onseeked=soundPosition;
audio.onended=()=>{if(box.open&&$("voiceAuto").checked)loadVoice(listeningIndex+1,true);};
$("listening").onclick=()=>{video.pause();box.showModal();loadVoice(listeningIndex);};
$("leaveVoice").onclick=()=>box.close();
box.onclose=()=>{audio.onerror=null;audio.pause();audio.removeAttribute("src");audio.load();displayed=null;};
versions.onchange=showVariant;
titles.onchange=()=>loadVoice(titles.selectedIndex);
$("prevVoice").onclick=()=>loadVoice(listeningIndex-1);
$("nextVoice").onclick=()=>loadVoice(listeningIndex+1);
"""


def url(target, path):
    return quote(Path(os.path.relpath(path,target)).as_posix())


def listening(target,tables):
    tracks = {}
    seen = set()
    for x in tables[m.VISITS]:
        name, digest = x["request"],x["source_sha256"]
        path = Path(x["path"])
        check(x["scene_ready"]==x["runtime_confirmed"]=="False" and path.suffix==".ogg"
              and path.is_file() and not path.is_symlink() and x["event"] not in seen, "eligibility")
        seen.add(x["event"])
        if digest not in tracks:
            m.v.check(path,digest)
            tracks[digest] = dict(title=x["label"],request=name,url=url(target,path),variants=[])
        entry = tracks[digest]
        check(entry["request"]==name and entry["url"]==url(target,path), "recording collision")
        pages = [p for p in tables[m.WORDS] if p["event"]==x["event"]]
        check(len(pages)==int(x["pages"]) and all(p["source_sha256"]==digest and p["request"]==name
              and p["retrigger"]==p["scene_ready"]==p["human_approved"]=="False" for p in pages), "caption scope")
        cues = [[int(p["local_frame"]),p["ja"],p["zh"]] for p in pages]
        ticks = [p[0] for p in cues]
        check(ticks==sorted(set(ticks)) and ticks[0]==0 and ticks[-1]*1600<int(x["samples"]),"local clocks")
        note = {"6379":"录音比已知父画面长约 2.45 秒。此处保留整条录音，未推定下一幕。",
                "8631":"末页后还有回声，保留原声，不另编台词。",
                "9071":"下一句的起点落在这条录音尾部。此处只听本条。",
                "9069":"同一条录音有三页，后两页不另起语音。",
                "3046":"沿用《家族会议》原有双语稿，仍待人工确认。"}.get(name,"原声对照，不是实机混音。")
        if name in {"3562","6457"}:
            note = "同一条录音在两条路线上的换页时间不同。可在上方切换，无需重播。"
        label=x["event"]+"　续页："+ "、".join(f"{n/30:.3f}" for n in ticks[1:])+" 秒"
        entry["variants"].append(dict(label=label,pages=cues,note=note))
    check(len(tracks)==17 and len(seen)==19 and sum(len(x["variants"]) for x in tracks.values())==19,"audition count")
    return list(tracks.values())


def page(src,groups,roster,tables):
    prior = src.path(646,desk.here).read_text("utf-8")
    top,marker,tail = prior.partition('<script id="data" type="application/json">')
    raw,end,script = tail.partition("</script>")
    all_groups = groups+[x for x in json.loads(raw) if x["key"] not in m.REPLACE]
    check(len(index(all_groups,"key"))==148 and len(index(roster,"url"))==166,"player scope")
    xml = {x["url"]:(x["group"],x["family"],x["edition"],x["category"]) for x in roster}
    for group in all_groups:
        for edition,href in group["links"].items():
            check(xml.pop(href)==(group["key"],group["family"],edition,group["kind"]),"link drift")
    check(not xml,"unreferenced media")
    top=replace(top,"纯素材 140 组","纯素材 139 组")
    top=replace(top,"全部素材 140","全部素材 139")
    top=replace(top,'<button data-lane="round">本轮 17（含补全 1）</button>',
                '<button data-lane="vertical">竖屏新编 5</button><button id="listening">续页试听 · 17 条</button>'
                '<button data-lane="round">本轮合计 21</button>')
    top=replace(top,"界面与光效 14","界面与光效 13")
    top=replace(top,"新增竖屏 2","传闻竖屏 2")
    top=replace(top,"</style>",STYLE+"</style>")
    top=replace(top,'</nav>', '</nav>'+BOX)
    top=replace(top,'计数字形 · 38</option>', '计数字形 · 38</option><option value="sideLabels">副屏字卡 · 2（仅对照）</option>')
    script=replace(script,'["latest","side","overlay"].includes(x.filter)',
                   '["latest","side","overlay","vertical"].includes(x.filter)')
    script=replace(script,'activate("round");',JS+'activate("vertical");')
    pieces=[]
    for p in tables[desk.old.PANEL_INDEX]:
        pieces.append(dict(kind=p["kind"],title=p["title"],name=p["name"],size=p["size"],frames=int(p["frames"]),url=p["url"]))
    before,chunk,after=top.partition('<script id="parts" type="application/json">')
    old,sep,rest=after.partition('</script>')
    check(len(pieces)==94 and pieces[:92]==json.loads(old), "interface context")
    packed=desk.old.u.encoded
    voices='<script id="voiceJson" type="application/json">'+packed(listening(src.root/m.OUT,tables))+'</script>'
    return before+chunk+packed(pieces)+sep+rest+voices+marker+packed(all_groups)+end+script


def copywriting(src,anchors,materials):
    previous=src.path(646,"第二辑投稿文案.txt").read_text("utf-8")
    marker="【置顶评论 · 以下时间按各自分 P 计算】"
    header,body=previous.split(marker)
    times,tail=body.split("【全部分P名与简介】")
    check(all(tail.count(x["分P名"])==1 for x in src.rows(646,m.base.MATERIAL)), "old part titles")
    header=replace(header,"想找暴走彩羽，可以看补回开场的副屏版。",
                   "四张 Doppel 卡放在同一段里，暴走彩羽从第 12 秒登场。")
    header=replace(header,"【只发界面与光效 14 组时】",
                   "【只发这次的五组竖屏时】\n七位魔法少女的加算卡有什么不同？"
                   "先看蓝框和红框里的七种提示，再看四张 Doppel 卡。"
                   "另外收录迎战伊芙的三种标题、副屏来电时亮起的接听与拒绝按钮，以及两个颜色的 Magia Rush。"
                   "本辑为无声画面，按主题编排。\n\n【只发界面与光效 13 组时】")
    header=replace(header,"接下来是暴走彩羽的副屏画面、四首歌","接下来是四首歌")
    times=replace(times,"U173_暴走彩羽【副屏入场与停留】_ac5505\n00:00.000 补回的入场\n00:06.000 旧版停留\n","")
    points="".join("\n"+m.stem(g)+"\n"+"".join(x["stamp"]+" "+x["heading"]+"\n" for x in anchors if x["group"]==g)
                   for g in m.REELS)
    intro="".join("\n"+x["分P名"]+"\n"+x["分P简介"]+"\n" for x in materials)
    return header+marker+"\n"+points+times+"【全部分P名与简介】\n"+intro
