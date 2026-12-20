"""Source and timing checks for a native, silent vertical catalogue. Each clip is an existing MP4."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib

from . import slot_material_clock_v648 as clock

sub, desk, v, base = clock.sub, clock.desk, clock.v, clock.base
check, index = clock.check, clock.index
PINS = {646: sub.PINS[646], 647: (sub.OUT, "D25DB7D249EE80D2FE27D1C04790A35E7C502AE1C0F27439DFF671C3D9E27649"),
        648: (clock.OUT, "493ED97A0D143E852368CFAC81A10EDCE40C95C25BCC59C6D84A5E725B98AD9A")}
PINS.update({n: desk.t.PINS[n] for n in (618,633,642)})
SIZE = "192x320"
PREVIOUS = "9A4376DCD76EB42A5C09A1798826B78614B6CF5C6679D3A8132C5AEE326B47A7"
OUT = desk.OUT.parent/"00_统一复看_v649_20261220"
SPLIT = ("U162","U163","U164","U173")
REPLACE = frozenset(SPLIT+("U197","M116"))
# The titles describe a reference comparison; none of these imply an in-game order.
REELS = {
    "M178": ("ac5402+ac5403+ac5404+ac5405+ac5406+ac5407+ac5408", 1680, "七人的加算卡【按键、破坏与时间停止】",
             "从八千代的单按、鹤乃的连击和纱奈的长按开始，再看菲利希亚击碎数字、黑江的转轴连击、"
             "眼镜焰的时间停止和小圆的连打。每张卡都保留入场和停留。"),
    "M179": ("ac5502+ac5503+ac5504+ac5505", 600, "Doppel副屏【彩羽、八千代、黑江与暴走彩羽】",
             "同样的紫色边框，四次不同的登场。彩羽、八千代和黑江各补回两秒开场，最后是暴走彩羽。"
             "开头短暂的黑屏也在原片里。"),
    "M116": ("ac7211", 605, "迎战伊芙【待机与三种竖屏标题】",
             "先看待机中的伊芙，再看白、红、烟花三种战斗标题。与横屏 M108 对照，能看到竖屏标题如何从画面中央展开。"),
    "U197": ("ac0927",1540, "副屏来电【接听、拒绝与结束】",
             "来电时两个按钮分别亮起，接通后还可以看到结束通话的提示。后半收录机会、激热和 Magia Challenge。"),
    "M180": ("ac0922+ac4005",540,"副屏光效【白影、星芒与紫色光圈】",
             "先看黑底上的发光剪影，再比较两版 Magia Rush 标题：一版星光向四周迸开，另一版泛起紫色光圈。"),
}
EXTRA = "SHA256:dd34fe860215a914b6f3ab59e1d233c401353531beb190e3f8c3bdf8ca700174"
REF = {"patch:1550":"副屏 · 仮BG（临时背景）", "patch:1551":"副屏 · 捕获伊芙的提示字（灰底）"}
TABLE = "记录/副屏新编来源"
POINTS = "记录/副屏新编定位"
TREE = "记录/竖屏38项去向"
QA = "记录/副屏新编验片"
REMAP = "记录/旧组逐段去向"
DELTA = "记录/来源变更129"
CLOCKS = "记录/旧组时间戳修订"
VISITS = "记录/续页试听场景"
WORDS = "记录/续页试听正文"
PENDING = "记录/待查其他画幅"
HIST = "记录/旧版保留"


def stem(group):
    family, _, title, _ = REELS[group]
    return group+"_"+title+"_"+family.split("+")[0]+("等" if "+" in family else "")


def layout():
    for label, name in (
        ("七海八千代 · 按键", "ac5402_CC_chara_sub_yachiyo"),
        ("由比鹤乃 · 连击", "ac5403_CC_chara_sub_turuno"),
        ("二叶纱奈 · 长按", "ac5404_CC_chara_sub_sana"),
        ("深月菲利希亚 · 数字破坏", "ac5405_CC_chara_sub_ferisia"),
        ("黑江 · 转轴连击", "ac5406_CC_chara_sub_kuroe"),
        ("晓美焰 · 时间停止", "ac5407_CC_chara_sub_homura"),
        ("鹿目圆 · 连打", "ac5408_CC_chara_sub_madoka")):
        yield "M178", label, (name,name+"_LP")
    for label,name in (
        ("环彩羽","ac5502_at_dc_iroha_sub"), ("七海八千代","ac5503_at_dc_yachiyo_sub"),
        ("黑江","ac5504_at_dc_kuroe_sub"), ("暴走彩羽","ac5505_at_dc_bousouiroha_sub")):
        yield "M179", label, (name,name+"_LP")
    yield "M116","伊芙 · 待机",("ac7211_sub_taiki",)
    for label,kind in (("白色","wht"),("红色","red"),("烟花","hnb")):
        name = "ac7211_sub_taiki_"+kind
        yield "M116",label+" · 入场与停留",(name,name+"_LP")
    for label,suffix in (("来电","bg_01"),("接听亮起","bg_01_on"),("拒绝亮起","bg_01_on_2"),
                         ("通话中","bg_02"),("结束亮起","bg_02_on"),("机会","chance"),
                         ("激热","gekiatsu"),("Magia Challenge","cz")):
        yield "U197",label,("ac0927_kyoutuu_sub_call_"+suffix,)
    yield "M180","发光剪影",("ac0922_freeze_sub",)
    yield "M180","Magia Rush · 星芒",("ac4005_AT_totunyu_sub_magiata",)
    yield "M180","Magia Rush · 紫色光圈",("ac4005_AT_totunyu_sub_magiata_dpl",)


def gate(row, pending, held):
    edges = list(filter(None,row["hosts"].split("|")))
    check(row["dims"]==pending["size"]==SIZE and pending["check"]=="CHECK_OTHER_PARENT"
          and pending["assessment"] in {"SELF_NAME","ONE_OTHER_NAME"}
          and row["status"]=="CHECK_CONTEXT" and row["canonical"]==row["identity"]==pending["identity"]
          and row["owner"]==pending["owner"] and row["name"]==pending["name"]
          and row["source_sha256"]==pending["source_sha256"] and row["path"]==pending["source_file"]
          and row["audio"]=="ABSENT" and row["extra"]==EXTRA and row["serifu"]=="no"
          and row["hash_binding"]=="MEASURED" and int(row["pictures"])>1
          and row["event_credit"]==row["approved"]==pending["approved"]==pending["render"]=="False"
          and not (row["failure"] or row["restriction"] or pending["events"]) and len(edges)==1
          and pending["named_hosts"]==row["hosts"] and not sub.prev.storage.restriction(row["owner"],edges,held),
          "unexpected provenance")
    base.require_schedulable(row["owner"])


def ledger(src):
    table = index(src.rows(642,"SOURCES"),"identity").copy()
    old = src.rows(646,"记录/来源变更87")
    check(len(index(old,"identity"))==87 and len(table)==7801,"source baseline")
    for row in old:
        original = table[row["identity"]]
        check(all(row[k]==original[k] for k in ("name","owner","source_sha256","path","size","frames")),
              "broken delta")
        table[row["identity"]]=row
    return table


def plan(src):
    pending = index([x for x in src.rows(646,PENDING) if x["size"]==SIZE],"identity")
    check(Counter(x["check"] for x in pending.values())=={"CHECK_OTHER_PARENT":31,"REFERENCE_ONLY":7},
          "portrait subset")
    sources = ledger(src)
    raw = index(src.rows(633,"OTHER"),"identity")
    held = {x["family"] for x in src.rows(646,base.HOLDS)}
    prior = index(src.rows(646,base.CUTS),"name")
    same = {x["frame_sequence"] for x in src.rows(646,base.CUTS)}
    same.update(x["sequence"] for x in src.rows(646,desk.old.PANEL_INDEX))
    hashes = {x["source_sha256"] for x in prior.values()}
    names = {x["name"]:x for x in sources.values() if x["cut_id"] in REPLACE}
    check(len(names)==11 and all(x["target_cut"]==x["cut_id"] for x in sources.values()
                                if x["target_cut"] in REPLACE),"old cut references")
    decisions = {}
    for key, x in pending.items():
        row, card = raw[key], sources[key]
        check(x["name"]==row["name"]==card["name"] and x["source_sha256"]==row["source_sha256"]==card["source_sha256"]
              and row["path"]==card["path"]==x["source_file"] and row["frames"]==x["frames"]==card["frames"]
              and not any(card[k] for k in ("owner_limit","panel","pair","cut_id")), "catalog mismatch")
        if x["check"]=="REFERENCE_ONLY":
            peer = sources[x["peer"]]
            ref = prior[peer["name"]]
            check(card["preview_target"]==peer["identity"] and card["target_cut"]==peer["cut_id"]==ref["id"]=="U190"
                  and card["target_start"]==ref["first"] and card["relation"]==x["assessment"]=="IDENTICAL_MP4"
                  and x["source_sha256"]==peer["source_sha256"]==ref["source_sha256"]
                  and row["frame_sequence"]==ref["frame_sequence"], "not a prior file")
            v.check(Path(card["path"]),x["source_sha256"])
            action = "U190_ALIAS"
        else:
            gate(row,x,held)
            check(row["frame_sequence"] not in same and row["source_sha256"] not in hashes
                  and row["name"] not in names and card["disposition"]=="CHECK_CONTEXT","duplicate")
            same.add(row["frame_sequence"])
            hashes.add(row["source_sha256"])
            if key in REF:
                check(row["owner"]=="ac7210" and row["frames"]=="149","gray card scope")
                v.check(Path(card["path"]),row["source_sha256"])
                action = "LABEL_ONLY"
            else:
                names[row["name"]]=card
                action = "SHOWN"
        decisions[key] = dict(identity=key,name=row["name"],action=action,source_path=card["path"],
                              source_sha256=x["source_sha256"],host=row["hosts"],peer=x["peer"],
                              group=card["target_cut"],first=card["target_start"],event_credit=False,
                              human_approved=False,upload=False)
    parts, anchors, edits = [], [], []
    cursor = Counter()
    for group,heading,cuts in layout():
        anchors.append(dict(group=group,first=cursor[group],heading=heading,stamp=v.stamp(cursor[group])))
        for name in cuts:
            card = names.pop(name)
            key, n, first = card["identity"], int(card["frames"]), cursor[group]
            check(card["owner"] in REELS[group][0].split("+") and card["size"]==SIZE and
                  not sub.prev.storage.restriction(card["owner"],[],held),"wrong family")
            base.require_schedulable(card["owner"])
            if key in decisions:
                org = raw[key]
                check(decisions[key]["action"]=="SHOWN","only admitted clips")
                decisions[key].update(group=group,first=first)
                sequence, payload = org["frame_sequence"],org["payload_sequence"]
            else:
                cut = prior[name]
                check(card["source_sha256"]==cut["source_sha256"] and card["frames"]==cut["frames"]
                      and card["target_start"]==cut["first"] and card["cut_id"]==cut["id"]
                      and (group=="M179" and cut["id"] in SPLIT or group==cut["id"]),"wrong old cut")
                sequence,payload = cut["frame_sequence"],""
            part = dict(group=group,name=name,identity=key,frames=n,start_frame=first,end_exclusive=first+n,
                        path=card["path"],sha256=card["source_sha256"],dims=SIZE,extra=EXTRA,
                        audio="ABSENT",sequence=sequence,payload=payload,heading=heading,
                        prior_group=card["cut_id"],prior_first=card["target_start"],event_credit=False,approved=False)
            edits.append(dict(card,disposition="CURRENT_MATERIAL",target_cut=group,target_start=first,cut_id=group))
            parts.append(part)
            cursor[group]+=n
    for key in REF:
        edits.append(dict(sources[key],disposition="INTERFACE_ONLY",panel="sideLabels"))
    check(not names and len(parts)==40 and len(anchors)==26 and len(index(parts,"identity"))==40
          and cursor=={g:x[1] for g,x in REELS.items()} and sum(cursor.values())==4965
          and sum(x["frames"]for x in parts if not x["prior_group"])==3000
          and Counter(x["action"] for x in decisions.values())=={"SHOWN":29,"LABEL_ONLY":2,"U190_ALIAS":7},
          "layout coverage")
    return parts,anchors,list(decisions.values()),edits


def scan_part(x):
    scan = v.probe(Path(x["path"]),x["frames"],x["sha256"],(192,320),EXTRA)
    check(x["sequence"]==scan["frame_sequence"] and scan["source_audio"]=="absent"
          and (x["payload"]==scan["payload_sequence"] or (not x["payload"] and x["prior_group"] in REPLACE)),
          "cut validation")
    return scan


def decode(path):
    lines = v.run("ffmpeg","-v","error","-nostdin","-xerror","-i",path,"-map","0:v:0",
                  "-fps_mode","passthrough","-f","framehash","-hash","sha256","-")
    return [bytes.fromhex(line.rsplit(b",",1)[1].strip().decode()) for line in lines.splitlines()
            if line and not line.startswith(b"#")]


def compare_old(path, n, inherited, scans):
    old = decode(path)
    check(len(old)==n,"old frame count")
    result = []
    end = 0
    for x in sorted(inherited,key=lambda z:int(z["prior_first"])):
        lo,hi = int(x["prior_first"]), int(x["prior_first"])+x["frames"]
        check(lo==end and scans[x["identity"]]["images"]==old[lo:hi],"lost old segment")
        result.append(dict(old_group=x["prior_group"],old_first=lo,old_end=hi,old_path=str(path),
                           group=x["group"],first=x["start_frame"],end=x["end_exclusive"],
                           sequence=x["sequence"],name=x["name"],same_pictures=True))
        end = hi
    check(end==n,"unmapped old frames")
    return result


def retime(path, old, target, make):
    n, size = int(old["frames"]),old["dimensions"]
    check(old["group"] in clock.FIX-{"U197"} and old["decision"]=="RETIME" and old["audio"]=="ABSENT"
          and target.name==path.name and target!=path and not target.is_symlink(),"not a rounding fix")
    if make:
        check(not target.exists(),target)
        v.run("ffmpeg","-v","error","-xerror","-nostdin","-i",path,"-map","0:v:0","-c:v","copy","-bsf:v",
              "setts=pts=round(PTS/512)*512:dts=round(DTS/512)*512:duration=512",
              "-video_track_timescale","15360","-movie_timescale","15360","-movflags","+faststart","-n",target)
    info, packets = clock.scan(target,n,size)
    check(info["decision"]=="EXACT" and info["extra"]==old["extra"], "repaired timing")
    before, pk = clock.scan(path,n,size)
    check(all(str(value)==old[k] for k,value in before.items()),"prior timing drift")
    def fingerprint(p, items):
        buf = p.read_bytes()
        hashes = []
        for x in items:
            off, length = int(x["pos"]),int(x["size"])
            check(0<=off<off+length<=len(buf), "packet bounds")
            hashes.append(hashlib.sha256(buf[off:off+length]).digest())
        return hashes
    source = fingerprint(path,pk)
    check(source==fingerprint(target,packets) and
          all(round(x["pts"]/512)*512==y["pts"] and round(x["dts"]/512)*512==y["dts"]
              for x,y in zip(pk,packets,strict=True)), "packet mismatch")
    images = decode(path)
    check(len(images)==n and images==decode(target),"changed image")
    return dict(group=old["group"],old_path=str(path),old_sha256=old["sha256"],file=target.name,frames=n,
                sha256=v.sha(target),peak_before_ms=old["peak_pts_ms"],peak_after_ms=0,packets=v.chain(source),
                sequence=v.chain(images),audio=info["audio"],unchanged_pictures=True,new_approval=False)


def media(src, stage, parts, make):
    films = index(src.rows(648,"CLOCKS"),"group")
    folder = stage/"MATERIAL"
    def fix(key):
        x = films[key]
        path = src.path(646,"MATERIAL/"+Path(x["path"]).name)
        check(x["sha256"]==src.indices[646]["MATERIAL/"+path.name] and path.samefile(x["path"]),"old file")
        return retime(path,x,folder/path.name,make)
    with ThreadPoolExecutor(max_workers=4) as pool:
        scans = dict(zip((x["identity"] for x in parts),pool.map(scan_part,parts),strict=True))
    mapped, products = [], []
    for group in sorted(REPLACE):
        old = films[group]
        path = src.path(646,"MATERIAL/"+Path(old["path"]).name)
        mapped.extend(compare_old(path,int(old["frames"]),[x for x in parts if x["prior_group"]==group],scans))
    for group in REELS:
        selected = [x for x in parts if x["group"]==group]
        path = folder/(stem(group)+".mp4")
        if make:
            v.remux(path,selected)
        products.append(desk.old.w.verify_media(path,selected,scans))
    with ThreadPoolExecutor(max_workers=3) as pool:
        repairs = list(pool.map(fix, sorted(clock.FIX-{"U197"})))
    check(len(mapped)==11 and len(repairs)==22 and all(x["all_cuts_match"] and x["audio"]=="absent"
          for x in products), "media verification")
    return mapped, products, repairs
