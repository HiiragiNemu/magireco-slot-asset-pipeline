"""Lossless material edition: retain native pictures, separate effects from voices and games."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import material_desk_v649 as old
from . import slot_scene_material_edges_v650 as edges

check, index, v, base, desk = old.check, old.index, old.v, old.base, old.desk
OUT = old.OUT.parent/"00_统一复看_v652_20261220"
PREVIOUS = "639B810BD8CDF78F239268C55E9AE587383F6A804E61D2BDAF5B7F4C559DA890"
PINS = {k:old.m.PINS[k] for k in (618,633,642,646)}
PINS[649] = edges.PINS[649]
PENDING, PANEL = old.m.PENDING, desk.old.PANEL_INDEX
TABLE, POINTS, TREE = "记录/副屏与计数来源", "记录/副屏与计数定位", "记录/计数211项去向"
QA, REMAP, DELTA = "记录/副屏与计数验片", "记录/计数与伊芙旧段对应", "记录/累计来源变更"
OWNERS = {"ac9053","ac9072","ac9408","ac9902","ac9065","ac9027","ac3004","ac9910","ac9050"}
REPLACE = {"M118","U191"}
REELS = {
    "U191":("ac9902",6100,"384x312","副屏上的角色与状态【补入伊芙开场】",
            "从平时的副屏到 Magia Rush、魔女化身和时间停止。这次在伊芙的中段与待机前补入开场，原来的二十段都在。"),
    "M182":("ac9072",6000,"160x160","倍率光环【二、三、五与十倍】",
            "同一个倍率，光环和数字其实是两层。每档先看光环，再看对应数字的出现与停留。"),
    "M183":("ac9902",1540,"384x216","前兆边框【从白光到彩虹】",
            "依次看白、蓝、橙、绿、紫、彩虹六种边框。底框和加亮层分开看，后五色还收了短促的闪光。"),
    "M184":("ac9902",600,"120x64","前兆的五色光效",
            "同一处小光效的五种变化，按等级逐一对照。独立闪光层留在复看台，不混进底图。"),
    "M118":("ac9053",1440,"144x160","追加奖励【数字、G 与加号】",
            "这次补齐从零到九的整套数字。原有的 G 和加号接在最后，三类图层各看一遍。"),
    "M181":("ac9408",1440,"144x160","连打结算【合计数字】",
            "连打结束后显示的十个数字和两个符号。每个只放一次，亮度相近的效果层单列对照。"),
    "M185":("ac9065",1200,"80x96","阿莉娜的结算数字",
            "把结算画面里的数字单独抽出来，按零到九看清字形和光泽。"),
    "M186":("ac9027",660,"64x64","计数窗【十个数字与加号】",
            "这一组是方形计数窗用的小字。每个数字两秒，最后是加号。"),
    "M187":("ac3004",1150,"56x56","奖励结算【数字入场与停留】",
            "从零到九逐个看，先是数字出现的动作，再接同一数字的停留画面。另有闪光和滚动层可单独对照。"),
}
PANELS = {"glints":"副屏 · 闪光与亮层", "tallies":"结算 · 符号与滚动",
          "unbound":"字形与状态 · 未定位调用"}
LEVELS = ["白","蓝","橙","绿","紫","彩虹"]


def stem(key):
    family, _, _, title, _ = REELS[key]
    return f"{key}_{title}_{family}"


def layout(earlier):
    names = ["平时","高确","CZ · 1","CZ · 2","RB","Magia Rush · 入场","Magia Rush · 中段",
             "魔女化身 · 入场","魔女化身 · 中段","阿莉娜","前兆 · 0","伊芙 · 中段","伊芙 · 待机一",
             "伊芙 · 待机二","伊芙 · 待机三","AT4","AT4 · 魔女化身","圣女","Magia Rush · 时间停止","伊芙 · 时间停止"]
    for title, row in zip(names,earlier,strict=True):
        if row["name"]=="ac9902_025_UI_AT_ibu_middle":
            yield "U191","伊芙 · 新补开场",["ac9902_024_UI_AT_ibu"]
        yield "U191",title,[row["name"]]
    for n in (2,3,5,10):
        prefix=f"ac9072_cmn_pt_{n}times_obi"
        for label,suffix in (("光环",""),("数字","_suji")):
            yield "M182",f"{n} 倍 · {label}",[prefix+suffix,prefix+suffix+"_LP"]
    for i, color in enumerate(LEVELS):
        prefix=f"ac9902_004_UI_zen_lv{i}_ef_waku"
        yield "M183",color+" · 边框与亮层",[prefix,prefix+"_add"]+([prefix+"_shot"] if i else [])
    for i in range(1,6):
        yield "M184",f"等级 {i}",[f"ac9902_003_UI_zen_lv{i}_ef"]
    digits=[f"{i:02}" for i in range(10)]
    for key,prefix in (("M118","ac9053_tx_count_uwa_"),("M181","ac9408_tx_count_uwa_renda_total_")):
        for i,k in enumerate(digits+["G","Plus"]):
            yield key,str(i) if i<10 else ("G" if k=="G" else "+"),[prefix+k+"_LP"]
    for i in range(10):
        yield "M185",str(i),[f"ac9065_at_arina_result_num_{i}"]
    for i,k in enumerate(digits+["plus"]):
        yield "M186",str(i) if i<10 else "+",["ac9027_count_suuji_"+k]
    for i,k in enumerate(digits):
        prefix="ac3004_BB_end_tx_suji_"+k
        yield "M187",str(i),[prefix,prefix+"_lp"]


def panel_for(x):
    name, owner, size = x["name"],x["owner"],x["size"]
    if x["check"]=="NO_DIRECT_EDGE":
        if owner=="ac9050":
            key=name.split("_uwa_")[1]
            desc="扫光" if "_ef_" in key else "另一版本" if "_lp" in key else "字形"
            title="追加 · "+key.split("_")[0].upper()+" · "+desc
        elif owner=="ac3004":
            title="结算 · "+name.split("_tx_")[1].upper().replace("_LP"," · 停留")
        elif owner=="ac9902":
            title="白框 · 瞬光" if size=="384x216" else "前兆 · 状态底板 "+name[-1]
        else:
            check(owner=="ac9053","unexpected unbound")
            title="连打 · "+name[-2:]
        return "unbound",title
    if owner=="ac9408":
        check(not name.endswith("_LP") and x["named_hosts"]==name+"_ef","intensity layer")
        return "glints","连打合计 · 亮层 "+name.rsplit("_",1)[1]
    if owner=="ac9902":
        return "glints",("圣女 · 横条" if size=="384x24" else "前兆 · 瞬光 "+name.split("_lv")[1][0])
    if owner=="ac9072":
        return "glints","倍率 · 瞬光 "+name.split("_pt_")[1].split("times")[0]+" 倍"
    if owner=="ac9065":
        return "tallies","阿莉娜 · "+name.split("_result_")[1]
    if owner=="ac9910":
        return "tallies","CZ · 彩色字 "+name.split("_suji_")[1].split("_")[0].upper()
    check(owner=="ac3004","unknown panel")
    return "tallies",("结算 · 闪光 "+name.split("_suji_")[1][:2] if size=="64x64" else
                      "滚动 "+("B" if "shuffle02" in name else "A")+" · "+name.rsplit("_",1)[1])


def gate(row, card, x, held):
    edges_here = list(filter(None,row["hosts"].split("|")))
    check(row["owner"]==x["owner"]==card["owner"] in OWNERS and x["name"].startswith(x["owner"]+"_")
          and row["dims"]==x["size"]==card["size"] and not x["size"].startswith("512x")
          and row["identity"]==card["identity"]==x["identity"] and row["name"]==card["name"]==x["name"]
          and row["source_sha256"]==card["source_sha256"]==x["source_sha256"]
          and row["path"]==card["path"]==x["source_file"] and row["frames"]==x["frames"]==card["frames"]
          and row["audio"]=="ABSENT" and row["serifu"]=="no" and row["hash_binding"]=="MEASURED"
          and int(row["pictures"])>1 and row["event_credit"]==row["approved"]==x["approved"]==x["render"]=="False"
          and not (row["failure"] or row["restriction"] or x["events"] or card["owner_limit"] or card["cut_id"]
                   or card["panel"] or card["pair"]) and x["named_hosts"]==row["hosts"]
          and not old.m.sub.prev.storage.restriction(row["owner"],edges_here,held),"source evidence")
    base.require_schedulable(row["owner"])
    status = {"REFERENCE_ONLY":"MATCH_OTHER_PICTURE","NO_DIRECT_EDGE":"NO_DIRECT_EDGE",
              "CHECK_OTHER_PARENT":"CHECK_CONTEXT"}[x["check"]]
    check(card["disposition"]==row["status"]==status and
          (status=="MATCH_OTHER_PICTURE" or bool(edges_here)==(status=="CHECK_CONTEXT")),"classification")


def plan(src):
    pending=index([x for x in src.rows(649,PENDING) if x["owner"] in OWNERS and x["size"]!="512x416"],"identity")
    check(Counter(x["check"]for x in pending.values())=={"CHECK_OTHER_PARENT":158,"NO_DIRECT_EDGE":41,
                                                          "REFERENCE_ONLY":12},"scope")
    table=index(src.rows(642,"SOURCES"),"identity").copy()
    check(len(table)==7801,"source baseline")
    table.update(index(src.rows(649,old.m.DELTA),"identity"))
    check(len(table)==7801,"unexpected source")
    raw=index(src.rows(633,"OTHER"),"identity")
    held={x["family"] for x in src.rows(649,base.HOLDS)}
    prior=index(src.rows(649,base.CUTS),"name")
    earlier=sorted([x for x in prior.values() if x["id"]=="U191"],key=lambda x:int(x["first"]))
    order=list(layout(earlier))
    chosen={n for _,_,lst in order for n in lst}
    items={x["name"]:x for x in table.values() if x["cut_id"] in REPLACE}
    check(len(items)==22 and all(x["target_cut"]==x["cut_id"] for x in table.values()
                                if x["target_cut"] in REPLACE),"old references")
    seen={x["frame_sequence"] for x in prior.values()}|{x["sequence"] for x in src.rows(649,PANEL)}
    decisions,edits,config={},{},{}
    for key,x in pending.items():
        row, card=raw[key],table[key]
        gate(row,card,x,held)
        panel=title=""
        if x["check"]=="REFERENCE_ONLY":
            peer=pending[x["peer"]]
            check(peer["check"]=="NO_DIRECT_EDGE" and x["peer"]==card["preview_target"]==row["canonical"]
                  and card["relation"]==x["assessment"]=="IDENTICAL_MP4"
                  and peer["source_sha256"]==row["source_sha256"]
                  and raw[x["peer"]]["frame_sequence"]==row["frame_sequence"],"not identical")
            v.check(Path(card["path"]),x["source_sha256"])
            action="PANEL_ALIAS"
            edits[key]=dict(card,disposition="INTERFACE_ALIAS")
        else:
            check(row["canonical"]==key and row["frame_sequence"] not in seen,"repeated sequence")
            seen.add(row["frame_sequence"])
            if x["name"] in chosen:
                check(x["check"]=="CHECK_OTHER_PARENT","no named host")
                items[x["name"]]=card
                check(config.setdefault(card["size"],row["extra"])==row["extra"],"codec")
                action="SHOWN"
            else:
                panel,title=panel_for(x)
                edits[key]=dict(card,disposition="INTERFACE_ONLY",panel=panel)
                action="PANEL_ONLY"
        decisions[key]=dict(identity=key,name=x["name"],action=action,source_path=card["path"],
                            source_sha256=x["source_sha256"],size=x["size"],frames=int(x["frames"]),
                            sequence=row["frame_sequence"],payload=row["payload_sequence"],extra=row["extra"],
                            host=row["hosts"],status=x["check"],peer=x["peer"],group="",first="",
                            panel=panel,label=title,event_credit=False,human_approved=False,upload=False)
    parts,anchors,cursor=[],[],Counter()
    for group,heading,cuts in order:
        owner,total,size,_,_=REELS[group]
        anchors.append(dict(group=group,first=cursor[group],heading=heading,stamp=v.stamp(cursor[group])))
        for name in cuts:
            card=items.pop(name)
            key,n,start=card["identity"],int(card["frames"]),cursor[group]
            check(card["owner"]==owner and card["size"]==size and not card["owner_limit"],"layout binding")
            if key in decisions:
                decisions[key].update(group=group,first=start)
                seq,payload=decisions[key]["sequence"],decisions[key]["payload"]
            else:
                c=prior[name]
                check(c["id"]==card["cut_id"]==group and group in REPLACE and card["target_start"]==c["first"]
                      and c["frames"]==card["frames"] and c["source_sha256"]==card["source_sha256"],"old cut")
                seq,payload=c["frame_sequence"],""
            parts.append(dict(group=group,name=name,identity=key,frames=n,start_frame=start,end_exclusive=start+n,
                              path=card["path"],sha256=card["source_sha256"],dims=size,extra=config[size],
                              audio="ABSENT",sequence=seq,payload=payload,heading=heading,prior_group=card["cut_id"],
                              prior_first=card["target_start"],event_credit=False,approved=False))
            edits[key]=dict(card,disposition="CURRENT_MATERIAL",target_cut=group,target_start=start,cut_id=group)
            cursor[group]+=n
    check(not items and len(index(parts,"identity"))==124 and len(edits)==233 and
          cursor=={k:x[1] for k,x in REELS.items()} and sum(cursor.values())==20130 and
          Counter(x["action"] for x in decisions.values())=={"SHOWN":102,"PANEL_ONLY":97,"PANEL_ALIAS":12},
          ("coverage",cursor))
    return parts,anchors,list(decisions.values()),list(edits.values())


def scan(x):
    s=v.probe(Path(x["path"]),x["frames"],x["sha256"],tuple(map(int,x["dims"].split("x"))),x["extra"])
    check(s["frame_sequence"]==x["sequence"] and s["source_audio"]=="absent"
          and (s["payload_sequence"]==x["payload"] or (not x["payload"] and x["prior_group"] in REPLACE)),
          "cut verification")
    return s


def media(src,stage,plan,make):
    parts,_,decisions,_=plan
    singles=[dict(x,path=x["source_path"],sha256=x["source_sha256"],dims=x["size"],prior_group="")
             for x in decisions if x["action"]=="PANEL_ONLY"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        scans=dict(zip((x["identity"] for x in parts+singles),pool.map(scan,parts+singles),strict=True))
    mapped,products=[],[]
    for key in sorted(REPLACE):
        film=next(x for x in src.rows(649,base.ROSTER) if x["group"]==key)
        path=src.path(649,"MATERIAL/"+Path(film["path"]).name)
        mapped.extend(old.m.compare_old(path,int(film["frames"]),[x for x in parts if x["prior_group"]==key],scans))
    for group in REELS:
        cuts=[x for x in parts if x["group"]==group]
        path=stage/"MATERIAL"/(stem(group)+".mp4")
        if make:
            v.remux(path,cuts)
        products.append(desk.old.w.verify_media(path,cuts,scans))
    check(len(mapped)==22 and len(scans)==221 and all(x["all_cuts_match"] and x["audio"]=="absent"
          for x in products),"incomplete verification")
    return mapped,products
