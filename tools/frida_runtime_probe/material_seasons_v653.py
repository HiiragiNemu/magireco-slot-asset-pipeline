"""Seasonal, shutter, challenge and reel layers. Local review only, no scene inference."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote,unquote

from . import material_desk_v652 as before

base,desk,v,check,index=before.base,before.desk,before.v,before.check,before.index
m=before.m
OUT=m.OUT.parent/"00_统一复看_v653_20261220"
BOOK=before.BOOK
PINS={**before.PINS,652:(m.OUT.as_posix(),"0E7DED525A8E4273A8E3A753C1CE9069524EDCB1346AF223AB8C071D5ACA0FC6")}
PREVIOUS="242B3B5239CF7A4420050B425EECA2CC4A341108FCFF827B8258E8BCB157C0BA"
TABLE,CHAPTERS,DECISIONS,QA="记录/季节与挑战来源","记录/季节与挑战定位","记录/季节与挑战去向","记录/季节与挑战验片"
REELS={
    "M188":("ac3406",1440,"神滨岁时记【从正月到圣诞】",
            "从正月的和服到圣诞的雪景，十二张季节画面排成一年。留意雨中的两把伞、盛夏的水枪，还有秋天围着锅的三个人。"),
    "M189":("ac3402",1100,"两种幕布【爱心与红绒】",
            "同样是拉开帷幕，粉色爱心和红色幕布的动作各有变化。先看普通版，再看机会版。"),
    "M190":("ac0901",6227,"转轴亮起时【七色边框】",
            "白、蓝、黄、绿、紫、红、彩虹。每种颜色分别看小框和大框，再把平时叠上去的亮光单独拿出来。"),
    "M191":("ac4922",5460,"连接挑战【从入场到揭晓】",
            "光线先从屏幕一侧散开，再聚向中央。按颜色对照入场、按键、决定与收尾，完全一样的画面只留一遍。"),
    "M192":("ac4923",5580,"魔女化身挑战【从入场到揭晓】",
            "与上一组对照看：同一种颜色，光束、标志和最后亮起的动作也有区别。彩虹的决定和收尾放在最后。"),
    "M193":("ac9035",1800,"奖励画面两侧的饰带",
            "这六条窄画面本来贴在屏幕两边，单看能看到它们如何亮起、淡下。按左右分开，保留原来的狭长比例。"),
}
MONTHS=("正月","巧克力","雏祭","赏樱","游园","雨伞","水枪","泳圈","赏月","万圣节","红叶与火锅","圣诞节")
COLORS=(("wht","白"),("blu","蓝"),("yel","黄"),("gre","绿"),("prl","紫"),("red","红"),("rbw","彩虹"))


def stem(key):
    family,_,title,_=REELS[key]
    return f"{key}_{title}_{family}"


def order():
    # Editorial ordering only. An absent/duplicate state is not a request for a synthetic replacement.
    for i,month in enumerate(MONTHS,1):
        yield "M188",month,[f"ac3406_bb_iwakan_shutter_c{i:03d}"]
    for style,title in (("nml","普通"),("chance","机会")):
        for part,label,suffixes in [
            ("lev","拉杆",["close","open"]), ("1on","第一停",["close","open"]),
            ("2on","第二停",["close","open"]), ("3on","第三停",["close","close_LP","open"]),
            ("1to3on","连续合幕",["close"])]:
            yield "M189",title+" · "+label,["ac3402_BB_"+style+"_"+part+"_"+s for s in suffixes]
    for color,title in COLORS:
        for size,label in (("S","小框"),("L","大框")):
            prefix="ac0901_kyoutuu_reel_"+color+"_"+size
            yield "M190",title+" · "+label,[prefix+s for s in ("","_LP","_add","_add_LP")]
    for key,kind in (("M191","cc"),("M192","dc")):
        for color,title in (("df","起始"),("w","白"),("b","蓝"),("y","黄"),("g","绿"),("r","红"),("rain","彩虹")):
            prefix=REELS[key][0]+"_AT_"+kind+"_"+color+"_"
            if color!="rain":
                for size,label in (("S","窄幅"),("L","宽幅")):
                    yield key,title+" · "+label,[prefix+stage+"_"+size+postfix+"_alp"
                                               for stage in ("in","1on") for postfix in ("","_LP")]
            if color!="df":
                actions=["kettei","kettei_LP"]+(["kakutoku"] if color=="w" else [])+["end","end_LP"]
                yield key,title+" · 决定与收尾",[prefix+s+"_alp"for s in actions]
    for phase,label in (("","常态"),("kie_01_","渐隐一"),("kie_02_","渐隐二")):
        for side,where in (("L","左"),("R","右")):
            yield "M193",label+" · "+where,["ac9035_bonus_obi_02_"+phase+"lp_"+side]


def guard(x,raw,card,held):
    owners={r[0]for r in REELS.values()}
    name=x["name"]
    check(x["owner"] in owners and name.startswith(x["owner"]+"_") and x["name"]==card["name"]==raw["name"]
          and raw["owner"]==card["owner"]==x["owner"] and raw["frames"]==x["frames"]==card["frames"]
          and raw["dims"]==card["size"]==x["size"]==("40x416" if x["owner"]=="ac9035"else "512x416")
          and raw["source_sha256"]==card["source_sha256"]==x["source_sha256"]
          and raw["path"]==card["path"]==x["source_file"] and raw["serifu"]=="no"
          and raw["audio"]==("ZERO" if name.startswith("ac3402_BB_nml_") else "ABSENT")
          and raw["hash_binding"]=="MEASURED" and raw["hosts"]==x["named_hosts"]!=""
          and raw["event_credit"]==raw["approved"]==x["approved"]==x["render"]=="False"
          and not any((raw["restriction"],raw["failure"],x["events"],card["panel"],card["cut_id"],
                       card["owner_limit"],card["pair"],card["target_cut"]))
          and not m.old.m.sub.prev.storage.restriction(x["owner"],x["named_hosts"].split("|"),held),"invalid "+name)
    base.require_schedulable(x["owner"])
    still=x["identity"] in {"main:699","main:702","main:703","main:706"}
    check((int(raw["pictures"])==1 if still else int(raw["pictures"])>1),"unexpected static base")
    status={"CHECK_OTHER_PARENT":"CHECK_CONTEXT","REFERENCE_ONLY":"MATCH_OTHER_PICTURE"}[x["check"]]
    check(card["disposition"]==raw["status"]==status and raw["identity"]==card["identity"]==x["identity"],
          "source decision")


def alias(x,card,raw,peer,sequence):
    check(x["check"]=="REFERENCE_ONLY" and x["peer"]==raw["canonical"]==card["preview_target"]==peer["identity"]
          and x["assessment"]==card["relation"]=="IDENTICAL_MP4"
          and x["source_sha256"]==peer["source_sha256"]==raw["source_sha256"]==card["source_sha256"]
          and raw["frame_sequence"]==sequence and x["frames"]==peer["frames"] and x["size"]==peer["size"]
          and card["name"]==x["name"]==raw["name"] and raw["path"]==card["path"]==x["source_file"],
          "bad alias")
    v.check(Path(card["path"]),x["source_sha256"])


def plan(src):
    queue=src.rows(652,m.PENDING)
    rows=index([x for x in queue if x["owner"] in {z[0]for z in REELS.values()}
                and x["size"] in ("512x416","40x416")],"name")
    extras=[x for x in queue if x["peer"]=="main:4237"]
    check(len(rows)==240 and {x["identity"] for x in extras}=={"main:4238","patch:568","patch:569"},"scope")
    table=index(src.rows(642,"SOURCES"),"identity").copy()
    table.update(index(src.rows(652,m.DELTA),"identity"))
    check(len(table)==7801,"source inventory")
    raw=index(src.rows(633,"OTHER"),"identity")
    held={x["family"]for x in src.rows(652,base.HOLDS)}
    prior=src.rows(652,base.CUTS)
    seen={x["frame_sequence"] for x in prior}|{x["sequence"] for x in src.rows(652,m.PANEL)}
    parts,points,edits,decisions=[],[],{},[]
    plates=set()
    cursor=Counter()
    for group,heading,cuts in order():
        start=cursor[group]
        for name in cuts:
            x=rows.pop(name)
            k=x["identity"]
            rec,card=raw[k],table[k]
            guard(x,rec,card,held)
            check(x["owner"]==REELS[group][0],"wrong group")
            if x["check"]=="REFERENCE_ONLY":
                alias(x,card,rec,table[x["peer"]],raw[x["peer"]]["frame_sequence"])
            if rec["pictures"]=="1":
                check(rec["first_frame"]==rec["last_frame"]==raw["main:699"]["first_frame"],"plate changed")
                v.check(Path(card["path"]),x["source_sha256"])
                plates.add(k)
                edits[k]=dict(card,disposition="STATIC_PLATE_INDEX")
                continue
            if x["check"]=="REFERENCE_ONLY":
                continue
            check(rec["canonical"]==k and rec["frame_sequence"] not in seen and not x["peer"],"duplicate")
            seen.add(rec["frame_sequence"])
            n,first=int(x["frames"]),cursor[group]
            parts.append(dict(group=group,identity=k,frames=n,start_frame=first,end_exclusive=first+n,
                              name=name,path=card["path"],sha256=x["source_sha256"],dims=x["size"],
                              extra=rec["extra"],sequence=rec["frame_sequence"],payload=rec["payload_sequence"],
                              heading=heading,source_audio=rec["audio"],prior_group="",event_credit=False,approved=False))
            edits[k]=dict(card,disposition="CURRENT_MATERIAL",target_cut=group,target_start=first,cut_id=group)
            cursor[group]+=n
        if start<cursor[group]:
            points.append(dict(group=group,first=start,heading=heading,stamp=v.stamp(start)))
    check(not rows and len(parts)==202 and cursor=={g:x[1]for g,x in REELS.items()} and sum(cursor.values())==21607,
          ("layout",cursor))
    u145,=[x for x in prior if x["id"]=="U145"]
    old=table["main:4237"]
    check(u145["source_sha256"]==old["source_sha256"] and old["cut_id"]=="U145" and
          old["disposition"]=="FIRST_REFERENCE","archived material")
    v.check(Path(old["path"]),old["source_sha256"])
    for x in queue:
        key=x["identity"]
        if x in extras:
            alias(x,table[key],raw[key],old,u145["frame_sequence"])
            check(table[key]["target_cut"]=="U145","legacy")
            action="OLD_FILE_ALIAS"
            edits[key]=dict(table[key],disposition="FIRST_REFERENCE_ALIAS")
        elif key in plates:
            action="PLATE_ALIAS" if x["peer"] else "STATIC_PLATE"
        elif key in edits:
            action="SHOWN"
        elif x["peer"] in edits:
            dst=edits[x["peer"]]
            check(dst["cut_id"] and table[key]["relation"]=="IDENTICAL_MP4","alias scope")
            action="SAME_FILE"
            edits[key]=dict(table[key],disposition="CURRENT_ALIAS",target_cut=dst["cut_id"],
                            target_start=dst["target_start"])
        else:
            continue
        decisions.append(dict(identity=key,name=x["name"],action=action,source_path=x["source_file"],
                              source_sha256=x["source_sha256"],peer=x["peer"],host=x["named_hosts"],
                              group=edits[key]["target_cut"],first=edits[key]["target_start"],
                              event_credit=False,human_approved=False,upload=False))
    check(Counter(x["action"] for x in decisions)=={"SHOWN":202,"SAME_FILE":34,"OLD_FILE_ALIAS":3,
                                                     "PLATE_ALIAS":1,"STATIC_PLATE":3},"mapping")
    return parts,points,edits,decisions


def scan(part):
    s=v.probe(Path(part["path"]),part["frames"],part["sha256"],
              tuple(map(int,part["dims"].split("x"))),part["extra"])
    check(s["source_audio"].upper()==part["source_audio"] in {"ABSENT","ZERO"} and
          s["frame_sequence"]==part["sequence"] and s["payload_sequence"]==part["payload"],"source scan")
    return s


def media(stage,parts,make):
    with m.ThreadPoolExecutor(max_workers=4) as pool:
        scans=dict(zip((x["identity"]for x in parts),pool.map(scan,parts),strict=True))
    products=[]
    for group in REELS:
        cuts=[x for x in parts if x["group"]==group]
        check(len({x["extra"]for x in cuts})==1,"codec mismatch")
        path=stage/"MATERIAL"/(stem(group)+".mp4")
        if make:
            v.remux(path,cuts)
        products.append(desk.old.w.verify_media(path,cuts,scans))
    check(all(x["all_cuts_match"] and x["audio"]=="absent"for x in products),"media")
    return products
