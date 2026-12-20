"""M152–M161. Organise supplied silent layers only, with an explicit one-pass viewing order."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

from . import material_sizes_v633 as z

h, m, base, v, check = z.h,z.m,z.base,z.v,z.check
PINS = {631:z.PINS[631],633:(z.OUT,"FA60B4EDD8887C233AD358FB3F38EA574448FB5CD496933C7E8CD81E2A3F72B6"),
        **{k:h.desk.PINS[k] for k in (320,472,618)}}
TABLE = "记录/副屏与角色素材"
CHAPTERS = "记录/副屏与角色定位"
LEDGER = "记录/原生尺寸去向"
VARIANTS = "记录/仅索引的动作变体"
AUDIT = "记录/副屏与角色验片"
NAV = ("ac4914","ac4915","ac4916","ac4917")
SCOPE = ("ac0501","ac9100","ac7301","ac8040","ac0902","ac0909",*NAV)
# These native layers have no resolved direct edge. They are *only* included as
# separate marked comparisons. No appearances in gameplay are implied.
EXTRA = {"ac0902_serifu_mom_cosA_sup1", "ac0909_kyo_sub_cha_act_tx_lev_arina",
         "ac0909_kyo_sub_cha_act_tx_lev_ex_arina"}
META = {
    "M152": ("ac9100","192x320",73,10910,"副屏触摸图鉴【从彩羽到五人合影】",
             "从彩羽的五种常规画面和泳装开始，找找八千代的七夕装、小圆、沙耶香和御魂的晴着。最后是两张合影与独立的星光层。"),
    "M153": ("ac7301","192x320",24,1440,"魔女与传闻【十二张翻转卡面】",
             "六张魔女卡和六张传闻卡。从绝交阶梯、等待之人到万年樱，每张各看一次入场和停留，卡面保留原本的日文。"),
    "M154": ("ac0501","312x176",51,4200,"灵魂宝石的光芒【五人的变化与祈愿】",
             "粉、蓝、橙、绿、紫，五颗灵魂宝石逐渐亮起。把每个人的宝石与双手交握的动作放在一起，末尾另收一段伸手的特写。"),
    "M155": ("ac0501","384x312",5,200,"灵魂宝石的光芒【外框五色闪光】",
             "只看刚才从四周迸出的五组闪光。中间空出的长方形是留给主画面的，不是黑屏。"),
    "M156": ("ac0902","232x232",183,28120,"对话立绘图鉴【服装与表情变化】",
             "把每套服装下的惊讶、微笑、生气和待机动作放在一起，方便逐人对照。只收立绘层，不含对白与对白框。末尾附桃子的另一份惊讶动作。"),
    "M157": ("ac0902","416x120",7,210,"对白框的细节【五种提示与黑金结果框】",
             "先看白、蓝、绿、红与烟花纹样，再看黑色和金色。可同 M115 对照，注意上缘尖角的位置。"),
    "M158": ("ac0909","192x320",108,2160,"副屏对白气泡【烟花、暗色与角色台词】",
             "接着 U202 看副屏的日文气泡。先按角色看白、蓝、红、烟花和暗色的变化，再对照标点。保留气泡出现的原速，想读字可以暂停。"),
    "M159": ("+".join(NAV),"128x128",59,2385,"按键提示【数字淡出与惊叹号】",
             "四套数字提示从不同大小淡出，接着比较惊叹号的亮光、短闪和命中特效。数字退场后会留黑，保留原来的节奏。"),
    "M160": ("ac8040","320x256",4,520,"胜利光环【两种彩色外框】",
             "同样是向外扩开的彩环，比较两版光束和边框的走向。这里只收光效层，没有把它当作一场战斗。"),
    "M161": ("ac8040","256x144",2,260,"胜利光环【银色闪光】",
             "换成较窄的银色光环，看亮光怎样散成星点。保留这个图层单独的画幅，不把它放大贴进前一段。"),
}
# Presentation names denote only these source keys. In particular KBN is not
# global evidence for a speaker and the KUR prefix is limited to this series.
TOUCH = dict(iroha="环彩羽",yachiyo="七海八千代",tsuruno="由比鹤乃",faricia="深月菲莉希亚",
             sana="二叶纱奈",kuroe="黑江",ui="环忧",momoko="十咎桃子",rena="水波玲奈",
             kaede="秋野枫",mitama="八云御魂",mifuyu="梓美冬",touka="里见灯花",nemu="柊音梦",
             arina="阿莉娜",tsukuyo="天音月夜",tsukasa="天音月咲",uwasano_tsuruno="谣鹤乃",
             holy_mami="圣麻美",madoka="鹿目圆",homura="晓美焰",sayaka="美树沙耶香",
             mami="巴麻美",kyoko="佐仓杏子",kyube="合影",EF="星光层")
ROLES = dict(zip("iro yac tur fer san kur ui mom ren kae mit mif tou nem ari tky tks mad hom say mam kyo".split(),
                 list(TOUCH.values())[:17]+list(TOUCH.values())[19:24],strict=True))
ROLES.update(qb="丘比",sqb="小丘比",kbn="兜帽立绘 · KBN")
TX = dict(zip("iroha yatiyo turuno ferisia sana kuroe ui momoko rena kaede mitama mihuyu touka nemu arina tukyo tukasa "
              "uwstrn hlymam madoka homura sayaka mami kyoko".split(),list(TOUCH.values())[:24],strict=True))
CARD = {"iincho_majyo":"委员长的魔女","tatimimi_majyo":"立耳的魔女","sekityugyo_majyo":"石中鱼的魔女",
        "furiko_majyo":"钟摆的魔女","yodaka_majyo":"夜鹰的魔女","butai_majyo":"舞台装置的魔女",
        "zekkou_uwasa":"绝交阶梯","matibito_uwasa":"等待之人","fukurou_uwasa":"猫头鹰幸运水",
        "hitori_uwasa":"孤独的尽头","kioku_uwasa":"记忆博物馆","mannen_uwasa":"万年樱"}
GEMS = ("01_iroha","02_yachiyo","03_tsuruno","04_sana","05_felicia")
EXPRESSIONS = "def taiki glad1 glad2 shy sup1 sup2 ang1 ang2 sad sad1 sad2 grd silent".split()
# + LP is intentional only for effects that animate, not an instruction to play
# all game loops. These are comparisons, not sessions.
def pair(name):
    return [name,name+"_LP"]


def get_specs(sources):
    chapters = defaultdict(list)

    def chapter(key,title,names):
        check(title and len(names)>0,(key,title))
        chapters[key].append((title,names))

    group = defaultdict(list)
    for x in sources:
        name = x["name"]
        if x["owner"]=="ac9100":
            tag = name.removeprefix("ac9100_sub_chara_touch_")
            check(tag=="EF" or re.fullmatch(r"[a-z_]+_S[1-5](_mizugi|_haregi|_tanabata)?",tag),name)
            group[tag.partition("_S")[0]].append(name)
    check(set(group)==set(TOUCH),"portrait sets")
    for tag,title in TOUCH.items():
        chapter("M152",title,sorted(group[tag]))
    for tag,title in CARD.items():
        chapter("M153",title,pair("ac7301_ed_"+tag))
    for role,tag in zip(("彩羽","八千代","鹤乃","纱奈","菲莉希亚"),GEMS,strict=True):
        prefix = "ac0501_"+tag+"_"
        chapter("M154",role+" · 宝石",[name for key in ("lev","1st","2st","3st") for name in pair(prefix+key)])
        chapter("M154",role+" · 祈愿",pair(prefix+"3st_ch"))
        chapter("M155",role,[prefix.replace("tsuruno","turuno")+"3st_flash"])
    chapter("M154","伸手特写",["ac0501_rst_c002_L"])
    expressions, text = defaultdict(list), defaultdict(list)
    navigation = defaultdict(list)
    for x in sources:
        key, name = x["owner"],x["name"]
        if x["status"] not in ("CHECK_CONTEXT","CHECK_PORTRAIT_OR_FRAME"):
            continue
        if key=="ac0902" and x["dims"]=="232x232" and not name.endswith("_LP"):
            _, _, role, costume, pose = name.split("_")
            check(role in ROLES and costume in ("cosA","cosB","cosC") and pose in EXPRESSIONS,name)
            expressions[role].append((costume,EXPRESSIONS.index(pose),name))
        if key=="ac0909" and not name.endswith("_lp"):
            tag,role=name.removeprefix("ac0909_kyo_sub_cha_act_tx_").split("_",1)
            check(role in TX or (tag,role)==("lev","ex_iroha"),name)
            if tag!="lev":
                text[role].append(("w1 w2 w3 w4 b b2 r hanabi kegare".split().index(tag),name))
        if key in NAV and x["dims"]=="128x128":
            item=name.removeprefix(key+"_at_navi_")
            if item.startswith("ex_"):
                number,kind=item[3:].split("_",1)
                rank=("in","in_LP","in_LP_iwakan","hit").index(kind)
                navigation[key,"!"].append((int(number),rank,name))
            else:
                check(item.endswith("_miss"),name)
                navigation[key,"退场"].append((item.startswith("L_"),item.removeprefix("L_"),name))
    check(set(expressions)==set(ROLES) and set(text)==set(TX),"missing cast")
    for tag,title in ROLES.items():
        chapter("M156",title,[k[-1] for k in sorted(expressions[tag])])
    chapter("M156","桃子 · 另存姿势（场次未定）",["ac0902_serifu_mom_cosA_sup1"])
    for k,title in zip(("def","blu","gre","red","hnb"),("白","蓝","绿","红","烟花"),strict=True):
        chapter("M157",title,["ac0902_serifu_3on_waku_"+k])
    for k,title in (("blk","黑"),("gld","金")):
        chapter("M157",title,["ac0902_serifu_rst_waku_"+k])
    for tag,title in TX.items():
        chapter("M158",title,[k[-1] for k in sorted(text[tag])])
    chapter("M158","共用惊叹号",["ac0909_kyo_sub_cha_act_tx_lev_ex_iroha"])
    chapter("M158","标点对照（场次未定）",["ac0909_kyo_sub_cha_act_tx_lev_arina","ac0909_kyo_sub_cha_act_tx_lev_ex_arina"])
    for family in NAV:
        for kind in ("退场","!"):
            if navigation[family,kind]:
                chapter("M159",family[2:]+" · "+("惊叹号" if kind=="!" else kind),
                        [k[-1] for k in sorted(navigation[family,kind])])
    for role in ("ac2103","ac3406"):
        chapter("M160",role+" · 彩环",pair("ac8040_"+role+"_shouri_EF_large"))
    chapter("M161","银色光环",pair("ac8040_ac4910_shouri_EF_small"))
    return chapters


def gate(x, key, callers, held):
    family,size,*_ = META[key]
    check(x["owner"] in family.split("+") and x["dims"]==size and x["identity"]==x["canonical"]
          and not x["prior"] and not x["restriction"] and x["audio"] in ("ABSENT","ZERO")
          and x["hash_binding"]=="MEASURED" and int(x["pictures"])>1 and not x["failure"]
          and x["event_credit"]==x["approved"]=="False", "held, nonmaterial or changed scope")
    base.require_schedulable(x["owner"])
    check(not z.restriction(x["owner"],x["hosts"].split("|")+list(callers),held),"blocked caller")
    if x["name"] in EXTRA:
        check(x["status"]=="NO_DIRECT_EDGE" and not callers and x["named_hits"]=="0","placement changed")
    else:
        check(x["status"] in ("CHECK_CONTEXT","CHECK_PORTRAIT_OR_FRAME") and int(x["named_hits"])>0,
              "not directly bound")
    if key in ("M156","M157","M158"):
        check(not x["name"].lower().endswith("_lp"),"loop reserved for index")


def make_sheet(chapters, items, prior, callers, held):
    check(set(chapters)==set(META),"edition scope")
    seen=set(map(z.key,prior))
    ids, files, parts, anchors = set(), {x["source_sha256"] for x in prior}, [], []
    for k,(family,size,count,total,title,note) in META.items():
        pos = n = 0
        codec=set()
        for heading,names in chapters[k]:
            anchors.append(dict(group=k,first=pos,stamp=v.stamp(pos),heading=heading))
            for name in names:
                x = items[name]
                who = callers[x["identity"]]
                gate(x,k,who,held)
                token=z.key(x)
                check(token not in seen and x["source_sha256"] not in files and x["identity"] not in ids,
                      "prior or repeated")
                seen.add(token)
                files.add(x["source_sha256"])
                ids.add(x["identity"])
                codec.add(x["extra"])
                length=int(x["frames"])
                parts.append(dict(group=k,heading=heading,identity=x["identity"],name=name,frames=length,
                                  start_frame=pos,end_exclusive=pos+length,path=x["path"],sha256=x["source_sha256"],
                                  dims=size,audio=x["audio"],sequence=x["frame_sequence"],payload=x["payload_sequence"],
                                  extra=x["extra"],hosts=x["hosts"],families="|".join(sorted(who)),
                                  placement="INDEX_ONLY_LOCATION_UNKNOWN" if name in EXTRA else "NAMED_LAYER_ONLY",
                                  original_episode=False,human_approved=False))
                pos+=length
                n+=1
        check((pos,n)==(total,count) and len(codec)==1, (k,pos,n,codec))
    check(len(parts)==516 and sum(t["frames"] for t in parts)==50405, "edition total")
    return parts,anchors


def alias_action(x, chosen, table, callers, held):
    if x["identity"] in chosen:
        return "SHOWN",chosen[x["identity"]]["group"]
    if x["status"].startswith("MATCH_"):
        canonical=table[x["canonical"]]
        check(z.key(canonical)==z.key(x),"bad alias")
        return "SAME_PICTURE",chosen.get(x["canonical"],{}).get("group",canonical["prior"])
    if z.restriction(x["owner"],list(callers[x["identity"]]),held):
        return "BLOCKED_CALLER",""
    if int(x["pictures"])==1:
        return "STATIC_PLATE",""
    if x["dims"] in {"240x232","256x232","264x232","272x232","280x232"}:
        return "WIDE_ORIGINAL",""
    if x["owner"] in ("ac0902","ac0909") and x["name"].lower().endswith("_lp"):
        return "LOOP_INDEX",""
    check(x["status"]=="NO_DIRECT_EDGE", x["name"])
    return "UNKNOWN_POSITION",""


def plan(root):
    src=base.captions.Sources(root,PINS)
    selected=[x for x in src.rows(633,"OTHER") if x["owner"] in SCOPE]
    all_items=m.index(src.rows(633,"INDEX"),"identity")
    check(len(selected)==1012 and len(all_items)==7801, "wrong universe")
    callers=defaultdict(set)
    for row in src.rows(320,"LAYERS"):
        callers[row["identity"]].add(row["family"])
    held = m.index(src.rows(631,base.HOLDS),"family")
    # Keep KBN unassigned. KUR is scoped here to the ac0902 caption table.
    for role,code,count in (("kur","kuroe",19),("tky","tukuyo",37),("tks","tukasa",41)):
        records=[x for x in src.rows(472,"PAGES") if x["host"].startswith("cap0902_"+role+"_")]
        check(len(records)==count and all(x["label"].split("_")[1]==code for x in records),"identity drift")
    parts,anchors=make_sheet(get_specs(selected),m.index(selected,"name"),src.rows(631,base.CUTS),callers,held)
    active=m.index(parts,"identity")
    entries=[]
    for x in selected:
        action,dest=alias_action(x,active,all_items,callers,held)
        entries.append(dict(identity=x["identity"],name=x["name"],size=x["dims"],frames=x["frames"],
                     disposition=action,reference=dest,canonical=x["canonical"],named_hits=x["named_hits"],
                     hosts=x["hosts"],callers="|".join(sorted(callers[x["identity"]])),source_sha256=x["source_sha256"],
                     sequence=x["frame_sequence"],audio=x["audio"],path=x["path"],story_credit=False))
    variants=[x for x in entries if x["disposition"] in ("WIDE_ORIGINAL","LOOP_INDEX")]
    check(all(x["audio"] in ("ABSENT","ZERO") for x in variants), "no alternate sound")
    return src,parts,{TABLE:parts,CHAPTERS:anchors,LEDGER:entries,VARIANTS:variants}


def source_images(x):
    scan=v.probe(Path(x["path"]),x["frames"],x["sha256"],tuple(map(int,x["dims"].split("x"))),x["extra"])
    check((scan["frame_sequence"],scan["payload_sequence"],scan["source_audio"].upper())==
          (x["sequence"],x["payload"],x["audio"]),"source drift")
    return scan


def stem(key):
    family,_,_,_,title,_ = META[key]
    return key+"_"+title+"_"+family.split("+")[0]+("等" if "+" in family else "")


def verify_media(path, parts, scans):
    first=parts[0]
    n=parts[-1]["end_exclusive"]
    output=v.probe(path,n,None,tuple(map(int,first["dims"].split("x"))),first["extra"])
    v.verify_cuts(output,parts,scans)
    return dict(group=first["group"],file=path.name,frames=n,fps=30,segments=len(parts),
                dimensions=first["dims"],sha256=output["sha256"],sequence=output["frame_sequence"],
                payload=output["payload_sequence"],audio=output["source_audio"],all_cuts_match=True,
                human_approved=False,upload=False)


def produce(folder, parts, write):
    products=[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for k in META:
            batch = [x for x in parts if x["group"]==k]
            scans=dict(zip((x["identity"] for x in batch),pool.map(source_images,batch),strict=True))
            path=folder/"MATERIAL"/(stem(k)+".mp4")
            if write:
                v.remux(path,batch)
            row=verify_media(path,batch,scans)
            print(k,row["frames"],row["sha256"],flush=True)
            products.append(row)
    return products
