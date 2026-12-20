"""Reconcile and remux existing silent title plates, never the underlying story edits."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import quote, unquote
import uuid

from . import material_shared_v621 as previous
from . import material_native_v619 as m
from . import material_supplement_v613 as v
from . import slot_caption_review_v618 as captions
from . import slot_evidence_ledger_v620 as ledger
from . import slot_exit_audio_v624 as audio
from .numbered_story_policy import require_schedulable


check = v.require
OUT = previous.OUT.parent / "00_统一复看_v625_20261220"
PINS = {
    308: m.PINS[308], 454: audio.COMMANDS, 493: m.PINS[493], 500: m.PINS[500],
    618: ledger.PINS[618],
    621: (previous.OUT.as_posix(), "B53FB4B46119A4A64A2A33825811D318226A895CC5CB5AEE6DCFC9CF8688F4C4"),
    622: ("slot_caption_tail_v622_20261220", "C5BE773F9A257E7945F55BFEFEF7A8F7B55FE1815B6755097F87024FF41A2010"),
    623: ("material_coverage_v623_20261220", "E9439A3293055621704213ECF8ECABAABE895BE07D8B239A622F3D44D272CEFD"),
    624: (audio.OUT, "C23A44253D10BCD390784FE127FFCDAB731F72C8458924B11ED712325E8DF4EE"),
}
KEY = "M145"
STEM = "M145_六则传闻与天音姐妹【白、红、烟花与万年樱金色标题】_ac1201-1206_ac6002"
TITLE = "六则传闻与天音姐妹【白、红、烟花与万年樱金色标题】"
DESCRIPTION = ("先看绝交阶梯和口寄神社，再到猫头鹰、孤身一人的尽头、记忆博物馆和万年樱，最后是天音姐妹。"
               "看星标、剑标和字面上的光怎么变。只收机台标题画面，不含动画回顾、剧情或音轨。")
# Editorial order only. The keys are witnesses in the user's existing selector and sound tables.
# Numeric suffixes are not used to infer playback order, game event duration, or media indices.
PROGRAM = {
    "ac1201": ("57","绝交阶梯","1117","絶交階段","_c02_taitoru_"),
    "ac1202": ("58","口寄神社","1138","口寄せ神社",""),
    "ac1203": ("59","猫头鹰幸运水","1157","ﾌｸﾛｳ","_title_"),
    "ac1204": ("60","孤身一人的尽头","1178","ひとりぼっち","_c02_taitoru_"),
    "ac1205": ("61","记忆博物馆","1199","記憶M","_c04_taitoru_"),
    "ac1206": ("62","万年樱","1220","万年桜",None),
    "ac6002": ("170","天音月夜与天音月咲","2120","天音","_at_hat_battle_amane_title"),
}
VARIANTS = {
    "1026": ("白","wht"), "1027": ("赤","red"), "1028": ("花火","hnb"),
    "1675": ("白",""), "1676": ("赤","_red"), "1677": ("花火","_hanabi"),
}
COLOURS = {"白":"白色","赤":"红色","花火":"烟花"}
FAMILIES = "+".join(PROGRAM)
CUTS = "记录/全部素材段含第一辑"
SOURCES = "记录/原生416来源"
EVENTS = "记录/事件条件2966项"
FAMS = "记录/系列116项"
TABLE = "记录/标题层逐段来源"
CHAPTERS = "记录/标题定位"
MATERIAL = "分P名与简介"
ROSTER = "复看文件"
HOLDS = "暂缓与隔离"


def variant(cmd, owner):
    check(cmd["operation"] == "PLAY" and cmd["bus"] == "SE" and cmd["delay_ms"] == "0"
          and cmd["nominal_slots_1"] == "4" and cmd["request"] in VARIANTS, "not a title cue")
    label, suffix = VARIANTS[cmd["request"]]
    check(cmd["label"].endswith("タイトル"+label) and
          (owner == "ac6002") == (cmd["request"] in {"1675","1676","1677"}), "mode mismatch")
    return COLOURS[label], suffix


def members(owner, head, branch, names, expected):
    check(owner in PROGRAM and len(expected) == len(set(expected)) == 2, "pair")
    # ac6002 uses a replacement pair rather than the other families' extra overlay pair.
    if owner == "ac6002":
        check(not head.intersection(branch), "replacement vs overlay")
    else:
        check(head and head < branch, "missing common base")
    delta = branch - head
    check(len(delta) == 2 and {names[k]["name"] for k in delta} == set(expected), "unexplained variant member")
    return [next(k for k in delta if names[k]["name"] == name) for name in expected]


def title_sites(src, sources):
    events = m.index(src.rows(493,"EVENTS"),"event")
    rows = src.rows(493,"SELECTORS")
    ledger.selector_links(rows,events)
    calls = defaultdict(list)
    metadata = {x["event"]:x for x in src.rows(454,"EVENTS") if x["family"] in PROGRAM}
    for cmd in src.rows(454,"COMMANDS"):
        if cmd["family"] in PROGRAM:
            check(cmd["event_key"] == metadata[cmd["event"]]["event_key"], "unexpected event")
            calls[cmd["event"]].append(cmd)
    for f, (kind, title, lead, token, template) in PROGRAM.items():
        require_schedulable(f)
        check(f not in ledger.BANNED, f)
        routes = [x for x in rows if x["family"] == f]
        entries = [x for x in calls if x.startswith(f+"_") and any(
            z["request"] == lead and z["operation"] == "PLAY" and z["bus"] == "SE" and token in z["label"]
            for z in calls[x])]
        check(len(entries) == 1, (f,"entry"))
        entry, = entries
        head = set(events[entry]["sources"].split("|"))
        if template is None:
            row = captions.one(routes,row="0")
            check(row["assignments"].split("|")[0] == "0:"+entry and
                  metadata[entry]["selector_visits"] == kind+":0:0", f)
            key, = [k for k in head if sources[k]["name"] == "ac1206_tu_hat_tx_title"]
            marker = captions.one(calls[entry],request=lead)
            check("ﾀｲﾄﾙ" in marker["label"] and len(head) == 5, "isolated gold plate")
            yield f,entry,row,marker,"金色",[key],[103]
            continue
        found = {}
        for row in routes:
            split = row["assignments"].split("|")
            if split[0] != "0:"+entry:
                continue
            check(len(split)==2 and split[1].startswith("4:"), "not an alternate title")
            ev = split[1][2:]
            check(metadata[ev]["selector_visits"] == kind+":"+row["row"]+":4" and
                  len(calls[ev]) == 2 and events[ev]["render_allowed"] == "False", ev)
            cmd = captions.one(calls[ev],operation="PLAY")
            stop = captions.one(calls[ev],operation="STOP_CHANNEL")
            check(stop["request"]=="65" and stop["nominal_slots_1"]=="6", "stop")
            hue, suffix = variant(cmd, f)
            check(hue not in found, "duplicate colour")
            if f == "ac6002":
                name = f+template+suffix
                pair, frames = [name,name+"_lp"], [82,90]
            else:
                name = ev+template+suffix if template else ev
                pair, frames = [name,name+"_LP"], [75,120]
            keys = members(f,head,set(events[ev]["sources"].split("|")),sources,pair)
            found[hue] = (f,ev,row,cmd,hue,keys,frames)
        check(set(found)==set(COLOURS.values()), (f,"colour coverage"))
        yield from (found[c] for c in COLOURS.values())


def sound_guard(row, host, packet):
    check(row["embedded"]=="ABSENT" and packet["sfa_packets"]=="0" and
          packet["use_embedded"]=="False" and host["bgm_excluded"]=="0", "track policy")
    expected = "HAS_VOICE_CONTEXT" if int(host["voice"]) else "HAS_SE_CONTEXT"
    check(int(host["se"]) > 0 and expected==row["context"] and row["events"] == host["event"],
          "source vs event sound")
    check(row["material_state"] == "CHECK_MATERIAL_VS_SCENE" and
          not row["catalogue_id"] and not row["prior_catalogue"] and row["other_source"]=="False"
          and row["story_credit"] == row["render_allowed"] == row["automatic_merge"] == "False",
          "not a new standalone source")


def plan(root):
    src = captions.Sources(root,PINS)
    sources = m.index(src.rows(621,SOURCES),"identity")
    events = m.index(src.rows(621,EVENTS),"event")
    original = m.index(src.rows(308,"ALL_SOURCES"),"identity")
    checks = m.index(src.rows(623,"CHECKS"),"identity")
    tracks = m.index(src.rows(500,"SOURCES"),"identity")
    families = m.index(src.rows(621,FAMS),"family")
    blocked = m.index(src.rows(621,HOLDS),"family")
    check(set(PROGRAM).isdisjoint(blocked) and
          {f for f,x in blocked.items() if x["status"]=="QUARANTINED"} == ledger.QUARANTINE, "hold")
    pieces = []
    for f,ev,row,cmd,hue,keys,frames in title_sites(src,sources):
        kind, label, lead, token, _ = PROGRAM[f]
        host = events[ev]
        check(families[f]["disposition"] in ("CLASSIFICATION_PENDING","AUDIENCE_CODE_AUDIT")
              and not families[f]["material_groups"] and host["family"] == f
              and host["timing_approved"] == host["render_allowed"] == "False",f)
        for i,(k,length) in enumerate(zip(keys,frames,strict=True)):
            x, y, z, t = checks[k], sources[k], original[k], tracks[k]
            sound_guard(x,host,t)
            check(all(x[field]==value for field,value in y.items()) and x["owner"]==f and
                  all(x[field]==z[field]==t[field] for field in
                      ("identity","name","owner","path","mp4_sha256","frames","alpha_sha256")) and
                  z["visual_sha256"]==x["visual_sha256"] and z["color_sha256"]==t["color_sha256"] and
                  json.loads(z["type3"])==[kind+":"+ev] and t["events"]==ev and
                  x["frames"]==str(length) and k in host["sources"].split("|")
                  and Path(x["path"]).stem == x["name"], ("binding",k))
            pieces.append(dict(x, frames=length, product=KEY, audio="absent", heading=label, colour=hue,
                               part="停留" if i else "出现", kind=kind, row=row["row"], cells=row["assignments"],
                               title_request=cmd["request"], sound_marker=cmd["label"], entry_request=lead,
                               voice_in_event=host["voice"], se_in_event=host["se"], event_blocker=host["issue"],
                               primary_timing_claim=False))
    old = src.rows(621,CUTS)
    check(len(pieces)==len(m.index(pieces,"identity"))==37 and len(old)==1990,"title scope")
    scans,_ = m.scan(pieces,old,PROGRAM)
    cursor = 0
    chapters = []
    for x in pieces:
        check(not x["alias"] and x["frame_sequence"]==x["sequence"] and x["payload_sequence"]==x["packets"],
              "unexpected visual repeat")
        x.update(start_frame=cursor,end_exclusive=cursor+x["frames"])
        if x["part"]=="出现":
            chapters.append(dict(family=x["owner"], heading=x["heading"], colour=x["colour"], event=x["events"],
                                 start=cursor, stamp=v.stamp(cursor), stop=x["end_exclusive"]))
        else:
            check(chapters[-1]["event"]==x["events"] and chapters[-1]["stop"]==cursor, "loop mismatch")
            chapters[-1]["stop"] = x["end_exclusive"]
        cursor += x["frames"]
    check(cursor==3544 and len(chapters)==19 and sum(int(x["voice_in_event"])>0 for x in pieces)==7, "titles")
    return src, pieces, scans, chapters


def review_points(src):
    pages = src.rows(618,"记录/双语逐页对照")
    voices = src.rows(622,"VOICES")
    windows = src.rows(622,"WINDOWS")
    results = {}
    for key,req,page,when,where,desc in [
        ("02","5323","8",798,935,"阿莉娜 · 革命（复听至下一句）"),
        ("05","8321","10",1050,1097,"传闻讲述人 · 换页间隙"),
        ("07","2833","1",33,66,"彩羽 · 报幕尾音"),
    ]:
        voice = captions.one(voices,sequence=key,request=req)
        caption = captions.one(pages,序号=key,页=page)
        check((int(caption["起帧"]),int(caption["止帧不含"])) == (when,where) and
              page in voice["pages"].split("|") and int(voice["first_sample"])==when*1600,req)
        if key == "02":
            following = captions.one(pages,序号=key,页="9")
            check(int(voice["current_gap"]) == 0 and int(voice["end_sample"])<=where*1600
                  and following["起帧"]=="994", "Alina text or timing changed")
            note = "第 8 页已覆盖整条 5323 录音；下一句在 33.13 秒。请听两句是否接得上。"
        else:
            window = captions.one(windows,sequence=key,request=req,version="current")
            check(window["first"] == str(where*1600) and int(window["strong"])>0,req)
            if key == "05":
                check(window["zone"]=="GAP" and window["end_exclusive"]==str(1103*1600),"page gap")
                note = "36.57 至 36.77 秒两页间隔 6 帧。请听换页处有无漏字。"
            else:
                check(window["zone"]=="TAIL","tail")
                note = "2.20 秒后仍有声音，需区分报幕尾音和音效。"
        results[key] = (when,desc,note)
    return results


def with_links(groups, chapters, points):
    indexed = m.index(groups,"key")
    check(len(indexed)==116 and len(chapters)==19, "review groups")
    check(chapters[0]["start"]==0 and chapters[-1]["stop"]==3544 and
          all(0 <= z["start"] < z["stop"] for z in chapters)
          and all(a["stop"]==b["start"] for a,b in zip(chapters,chapters[1:])), "chapter map")
    indexed[KEY]["seek"] = [[x["start"], x["heading"]+" · "+x["colour"]] for x in chapters]
    for key, (frame,desc,note) in points.items():
        check(indexed[key]["kind"]!="material","wrong track")
        indexed[key].update(seek=[[frame,desc]],focus=note)
    body = ledger.review_page(groups,total=108,added=1,copy=quote("第二辑投稿文案.txt"))
    # Keep the prior immutable desk's HTML unchanged.
    replacements = [
        ('</style>', '#info, #queue small {overflow-wrap:anywhere} #seek{margin-top:10px} '
         '#seek button{font-size:14px;padding:6px 9px}</style>'),
        ('<button data-lane="material">','<button data-lane="last">上批 25</button><button data-lane="material">'),
        ('<p id="warn"', '<div id="seek" class="line" aria-label="快速定位"></div><p id="warn"'),
        ('$("tracks").replaceChildren();', '''
  const jumps=$("seek");
  jumps.replaceChildren();
  for(const [frame,label] of x.seek||[]){
    const jump=document.createElement("button"), sec=Math.floor(frame/30);
    jump.textContent=Math.floor(sec/60)+":"+String(sec%60).padStart(2,"0")+" "+label;
    jump.onclick=()=>{
      if(n!==token||video.readyState<1||frame/30>=video.duration)return;
      video.currentTime=frame/30;
      video.play().catch(()=>{if(n===token)$("warn").textContent="请点播放继续。";});
    };
    jumps.append(jump);
  }
  $("tracks").replaceChildren();'''),
        ('[x.title,x.key,x.description,x.family]', '[x.title,x.key,x.description,x.family,x.seek||[]]'),
    ]
    for old,new in replacements:
        check(body.count(old)==1,"review template changed")
        body=body.replace(old,new)
    return body


def coverage(src, parts):
    sources = m.index(src.rows(621,SOURCES),"identity")
    cuts = list(src.rows(621,CUTS))
    for x in parts:
        key=x["identity"]
        sources[key]=dict(sources[key], material_state="IN_MATERIAL",catalogue_id=KEY,batch="v625")
        cuts.append(dict(id=KEY,batch="v625",name=x["name"],source_sha256=x["mp4_sha256"],
                         first=str(x["start_frame"]),frames=str(x["frames"]),dims="416x232/yuv420p",
                         frame_sequence=x["frame_sequence"]))
    check(len(m.index(cuts,"source_sha256"))==len({(z["dims"],z["frames"],z["frame_sequence"])
          for z in cuts})==2027, "duplicate cut")
    families=[]
    for f in src.rows(621,FAMS):
        if f["family"] in PROGRAM:
            f=dict(f,material_groups=KEY)
        families.append(f)
    events = []
    for z in src.rows(621,EVENTS):
        if z["sources"]:
            z=dict(z,in_material=sum(sources[k]["material_state"]=="IN_MATERIAL" for k in z["sources"].split("|")))
        events.append(z)
    placed = Counter(z["material_state"] for z in sources.values() if z["events"])
    accounted = {x["mp4_sha256"] for x in sources.values() if x["catalogue_id"]}
    check(accounted=={x["source_sha256"] for x in cuts if x["dims"]=="416x232/yuv420p"} and
          len(accounted)==959 and sum(placed.values())==1697 and placed["CHECK_MATERIAL_VS_SCENE"]==799
          and placed["IN_MATERIAL"]==770 and placed["REFERENCE_ONLY"]==59,"scope")
    next_checks = [x for x in src.rows(623,"CHECKS") if not sources[x["identity"]]["catalogue_id"]]
    pending = Counter(x["context"] for x in next_checks)
    check(pending=={"HAS_VOICE_CONTEXT":633,"HAS_SE_CONTEXT":156,"NO_LOCAL_VOICE_OR_SE":10},"queue")
    return {SOURCES:list(sources.values()),EVENTS:events,FAMS:families,CUTS:cuts,"记录/素材与场景待判":next_checks},placed,pending


def update(src, parts, chapters, digest):
    target = src.root/OUT
    name = STEM+".mp4"
    source_path = target/"MATERIAL"/name
    first = {"分P名":STEM, "分P简介":DESCRIPTION,"文件名":name,"系列":FAMILIES,"批次":"v625 新编",
             "帧数":"3544","时长":v.stamp(3544),"原生画幅":"416x232","来源":TABLE+".csv",
             "方法":"stream_copy","SHA256":digest,"状态":"待复看，未授权上传","上一入口":""}
    rows=[first]
    for old in src.rows(621,MATERIAL):
        label=old["文件名"]
        path=src.folders[621]/"MATERIAL"/label
        check(label==path.name and not path.is_symlink() and path.is_file() and
              old["SHA256"]==src.indices[621]["MATERIAL/"+label], "previous media binding")
        rows.append(dict(old,方法="hardlink",上一入口=str(path),来源=str(path)))
    roster = [dict(group=KEY,family=FAMILIES,category="material",title=STEM,edition="material",
                   frames="3544",dimensions="416x232",description=DESCRIPTION,path=str(source_path),sha256=digest,
                   url=quote("MATERIAL/"+name),technical_qa="PASS",human_record=first["状态"],auto_upload="False")]
    for x in src.rows(621,ROSTER):
        old = Path(x["path"])
        check(old.resolve()==(src.folders[621]/unquote(x["url"])).resolve() and
              x["auto_upload"]=="False" and x["technical_qa"]=="PASS",x["group"])
        if x["category"]=="material":
            check(x["edition"]=="material" and old.parent==src.folders[621]/"MATERIAL",old)
            x=dict(x,path=str(target/"MATERIAL"/old.name))
        else:
            check(old.resolve().is_relative_to(src.folders[618]),old)
            v.check(old,x["sha256"])
        check((target/unquote(x["url"])).resolve()==Path(x["path"]).resolve(), "bad relative link")
        roster.append(x)
    body = src.path(621,"00_复看台.html").read_text("utf-8")
    groups=json.loads(body.split('<script id="data" type="application/json">')[1].split('</script>')[0])
    for g in groups:
        if g["filter"]=="new":
            g["filter"]="last"
    groups.insert(0,dict(key=KEY,family=FAMILIES,title=TITLE,kind="material",description=DESCRIPTION,
                         focus="下面可按标题和颜色定位。每种停留画面只看一轮。",links={"material":roster[0]["url"]},
                         duration=v.stamp(3544),dims="416x232",filter="new",jp_change=False))
    index=m.index(roster,"url")
    for g in groups:
        for edition,link in g["links"].items():
            item=index[link]
            check(item["group"]==g["key"] and item["edition"]==edition and item["family"]==g["family"]
                  and v.stamp(int(item["frames"]))==g["duration"], "review metadata")
    check(len(rows)==108 and len(m.index(roster,"sha256"))==len(index)==132 and
          len({x["url"] for x in roster})==sum(len(g["links"]) for g in groups)
          and sum(g["filter"]=="last" for g in groups)==25,"previous inventory changed")
    blocked=src.rows(621,HOLDS)
    audit=src.doc(624,"SUMMARY")
    check(audit["selectors"]==21 and audit["sites"]==46 and
          not any(audit[k] for k in ("human_approved","render_allowed","media_changed","with_bgm")),
          "unreleased audio edits changed")
    forbidden=ledger.BANNED|{x["family"] for x in blocked}
    check(all(not any(f in x["family"] or f in x["path"] for f in forbidden|{"ac2202","ac4907"})
              for x in roster),
          "blocked content")
    html=with_links(groups,chapters,review_points(src))
    tables,placed,pending=coverage(src,parts)
    tables.update({MATERIAL:rows,ROSTER:roster,HOLDS:blocked,TABLE:parts,CHAPTERS:chapters})
    frames=sum(int(z["帧数"])for z in rows)
    check(frames==165562 and sum(int(z["frames"]) for z in tables[CUTS] if z["batch"]!="old13")==frames,
          "frame totals")
    stats=dict(version=625,inputs=PINS,material_groups=108,material_segments=1898,material_frames=frames,
               added_material_groups=1,new_segments=len(parts),new_frames=3544,chapters=len(chapters),
               families_credited=sorted(PROGRAM),new_scenes=0,previous_hardlinks=107,
               groups=len(groups),files=len(roster),linked_language_files=24,film_groups=8,
               placed_sources=placed,pending_contexts=pending,placed_unclassified=868,all_native416_identities=3040,
               matched_distinct_mp4_416=959,unmatched_distinct_mp4_416=1976,hold=11,quarantine=5,
               no_bgm_exhausted=False,with_bgm=False,timing_approved=False,additional_approvals=0,
               publication=False,entry_claim="isolated silent source video only; neither story nor full session")
    return tables,stats,html


def handout(tables, stats, html):
    rows=tables[MATERIAL]
    chapters=tables[CHAPTERS]
    info = ["魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投","",
            "同一则传闻，白色、红色和烟花版的标题有什么不同？",
            "这次把机台上容易一闪而过的细节拆开来看。从魔法少女变身、武器动作，到七色灯光、按钮提示和战斗标题，都按主题放在了一起。",
            "想看角色动作，可以先看 M142 和 M101。想看画面是怎么叠起来的，可以看看 M127 里的羽翼、背景与光。"
            "新增的 M145 里，万年樱有一张单独的金色标题，最后还能看到天音姐妹的三种剑标。",
            "按原始画幅保留无声素材。部分画面是需要叠加显示的暗层，单独看会很短或很暗。分支并排展示，不是连续的一局游戏。","",
            "【仅发新增一组时】",STEM,DESCRIPTION,"","【置顶评论 · M145 时间表】"]
    for row in chapters:
        info.append(f'{row["stamp"]}　{row["heading"]} · {row["colour"]}')
    info += ["","【标签】魔法纪录、魔法少女小圆、街机、游戏动画、游戏素材、万年樱、天音姐妹","",
             "【全部分P名与简介】"]
    for x in rows:
        info+=["",x["分P名"],x["分P简介"]]
    guide = [
        "# 复看入口", "", "[打开复看台](00_复看台.html) · [本次新增 1 组](01_新增标题1组.m3u8) · "
        "[全部纯素材 108 组](02_纯素材108组.m3u8) · [上批 25 组](03_上批25组.m3u8) · [投稿文案](第二辑投稿文案.txt)","",
        "看完上批 107 组只需看 M145。共 01:58.133；下方按钮按 19 个标题样式定位。"
        "机台字标与星级／剑标是独立图层，不含 ac0931 的 TV 回顾。事件中的对白与音效另计；不是将有声视频静音。","",
        f"纯素材共 108 组、1,898 段、{v.stamp(stats['material_frames'])}，原 107 份同卷硬链接。"
        "长片另列 8 组、24 个版本。按组共 116，不按文件名计为 132 部。勿原地编辑任何硬链接。","",
        "长片 02、05、07 的定位按钮可复听字幕。黑江幻听与麻美回忆只做了音频与分支核查，未作为成片收录。"
        "原 11 暂缓与 5 隔离不变；未上传或新增人工验收。","",
        "播放和投稿：纯素材无语言后缀，按需新建第二辑，分P建议与历史位置见分P名与简介.csv。"
        "如已用上批，只需手工追加 M145。没有把本地新增当成全站未投稿。", "",
        "在 1,697 个直连来源中，770 个已收素材、59 个只在对照、868 个暂未归入。"
        "暂未归入含 799 个场景／素材待判、35 个有内嵌声、33 个原创性待核和 1 个暂缓。"
        "具体见记录目录。素材入列不等于对应事件可出长片。回退可直接打开上版 00_当前复看。",""]
    docs={"00_复看台.html":html, "00_进度.md":"\n".join(guide),"第二辑投稿文案.txt":"\n".join(info)+"\n",
          "记录/SUMMARY.json":json.dumps(stats,ensure_ascii=False,indent=2)+"\n"}
    for stem,items in [("01_新增标题1组",rows[:1]),("02_纯素材108组",rows),("03_上批25组",rows[1:26])]:
        docs[stem+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return docs


def verify_links(stage, rows):
    for x in rows:
        dst=stage/"MATERIAL"/x["文件名"]
        check(dst.is_file() and not dst.is_symlink() and dst.parent==stage/"MATERIAL" and
              dst.name==x["文件名"] and not dst.name.lower().endswith(("__none.mp4","__ja.mp4","__zh.mp4")),dst)
        if x["上一入口"]:
            check(dst.samefile(x["上一入口"]),dst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    build = args.mode=="build"
    if build:
        check(not target.exists(),target)
    src, parts, scans, chapters = plan(root)
    dry, _, _ = update(src,parts,chapters,"PLAN_ONLY")
    print("plan",KEY,len(parts),"sources",len(chapters),"styles",parts[-1]["end_exclusive"],"frames",flush=True)
    if args.mode=="plan":
        return
    stage=target.with_name(".v625-"+uuid.uuid4().hex) if build else target
    dst=stage/"MATERIAL"/(STEM+".mp4")
    if build:
        stage.mkdir()
        (stage/"记录").mkdir()
        (stage/"MATERIAL").mkdir()
        v.remux(dst, parts)
    output=v.probe(dst,3544)
    v.verify_cuts(output,parts,scans)
    tables,stats,html=update(src,parts,chapters,output["sha256"])
    docs=handout(tables,stats,html)
    if build:
        for x in dry[MATERIAL][1:]:
            (stage/"MATERIAL"/x["文件名"]).hardlink_to(x["上一入口"])
        for name, items in tables.items():
            v.save_rows(stage/(name+".csv"),items)
        for name,text in docs.items():
            (stage/name).write_text(text,encoding="utf-8")
        files=sorted(p for p in stage.rglob("*") if p.is_file())
        (stage/"SHA256SUMS.txt").write_text("".join(
            f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files),encoding="utf-8")
        verify_links(stage,tables[MATERIAL])
        previous.check_output(stage,tables,docs)
        check(not target.exists(),target)
        stage.rename(target)
    verify_links(target,tables[MATERIAL])
    previous.check_output(target,tables,docs)
    print(args.mode,"PASS",stats["groups"],"groups",output["sha256"],v.sha(target/"SHA256SUMS.txt"),target)


if __name__ == "__main__":
    main()
