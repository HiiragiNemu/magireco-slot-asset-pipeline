"""v640: combine complete silent source videos at their native sizes; no scene credit."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import material_compare_v638 as u

d,w,v,check = u.desk,u.w,u.v,u.check
base,m = w.base,w.m
PINS = {**u.PINS,**{n:w.PINS[n] for n in (320,618,633)}}
PINS[639]=("slot_cut_boundaries_v639_20261220","0445A7BFDB166274A66DCD0449036855EE0E1B4E92957E18A9706DEBD918F251")
TABLE = "记录/界面与光效来源"
CHAPTERS = "记录/界面与光效定位"
LEDGER = "记录/界面与光效去向"
AUDIT = "记录/界面与光效验片"
HISTORY = "记录/旧版保留"
FAMILIES = {"ac3003","ac5505","ac8050","ac8051","ac8052","ac8053","ac7225","ac9061"}
SIDE = "ac5505_at_dc_bousouiroha_sub"
FIX = "U173"
META = {
 "M162":("ac9061","512x416",40,4640,"一闪而过的目光【十人横幅】",
         "彩羽举起弩，八千代握住长枪。先看十人的横幅从黑场里展开，再看同一个人身边多出星光和细框的样子。"),
 FIX:("ac5505","192x320",2,240,"暴走彩羽【副屏入场与停留】",
      "画面先闪出彩羽的名字和 Doppel 字样，再停在副屏上。这次补回开头六秒，接上原来的两秒。"),
 "M163":("ac3003","216x184",21,1050,"选曲与告知方式【七个菜单选项】",
         "从「ごまかし」到「Lapis」，逐个看四首歌被选中，再看三种告知方式。这里是选曲画面，没有歌曲音频。"),
 "M164":("ac3003","384x312",7,210,"按下确定的瞬间【七次星光】",
         "同一组选项按下确定时，光点从按钮边沿溅出。每项一秒，按选曲、告知的顺序看。"),
 "M165":("ac3003","144x48",28,1680,"副屏按钮【选中前后】",
         "四个曲名、三种告知。每个按钮依次对照普通、暗色、选中和另一种亮起状态。"),
 "M166":("ac3003","144x64",17,810,"副屏按钮【确认时的光晕】",
         "选定后，光晕怎样沿着字框散开？三种告知按钮还各有一层发光画面，和按钮本体分开放。"),
 "M167":("ac7225","240x416",11,216,"夏娃觉醒准备中【提示带入场】",
         "白、蓝、黄、绿、红，左右两侧逐色进场。两边共用的碎光画面只看一次。"),
 "M168":("ac7225","120x416",20,6000,"夏娃觉醒准备中【五色纵向提示带】",
         "逐色看「エンブリオ・イブ覚醒準備中」的滚动字带。左侧文字和发光层之后，换到右侧对照。"),
 "M169":("ac7225","512x416",5,1500,"夏娃觉醒准备中【留在两侧的微光】",
         "只看提示带背后的微光。中间大面积留黑，颜色要看画面左右两边。"),
 "M170":("ac8050+ac8051+ac8052+ac8053","288x320",92,11040,"追加奖励【四色数字翻转】",
         "从 0 到 9，对照蓝紫、粉、绿和深紫四种配色。每个数字各放一次入场和停留，末尾另看三套加号与 G。"),
 "M171":("ac8050","320x320",24,1800,"红色计数【从加号到 G】",
         "透亮的红色数字从画面中心亮起。把加号放在开头，按 0 到 9 依次排开，最后看 G。"),
 "M172":("ac5505","288x320",20,1200,"加算数字【紫纹和彩虹】",
         "每个数字先看紫色花纹，再看彩虹反光。画幅相同，注意转角处的饰纹。"),
 "M173":("ac5505","160x160",12,1380,"加算数字【紫色切换】",
         "加号、十个数字和 G 在黑底上逐个切换。与上一组对照，这组是方形画面。"),
 "M174":("ac5505","144x160",40,3000,"加算数字【亮面与暗纹】",
         "每个字形后面还有一道很暗的反光，单独看才容易分辨。加号和 G 另有两种点亮过程。")}
SMALL = {"ac3003_ef_touch":"触摸箭头","ac3003_ef_haguruma_l":"左齿轮","ac3003_ef_haguruma_r":"右齿轮",
         "ac3003_time_bar_01":"时间条","ac8050_tx_count_koukakuritu":"高確率 · 入场",
         "ac8050_tx_count_koukakuritu_lp":"高確率 · 停留"}
MVS = {f"ac3003_mv_{i:02}" for i in range(1,5)}
ROLES = ("环彩羽","七海八千代","由比鹤乃","二叶纱奈","深月菲莉希亚",
         "鹿目圆","美树沙耶香","佐仓杏子","巴麻美","晓美焰")
LABELS = ("ごまかし","アリシア","ケアレス","Lapis","チャンス告知","完全告知","違和感告知")
DIGITS = tuple(f"{i:02}" for i in range(10))
SYMBOLS = ("Plus",*DIGITS,"G")


def stem(k):
    family,_,_,_,title,_=META[k]
    return k+"_"+title+"_"+family.split("+")[0]+("等" if "+" in family else "")


def chapters():
    groups=defaultdict(list)
    def add(k,title,*names):
        groups[k].append((title,names))
    for j,title in enumerate(ROLES,1):
        for style,label in (("","横幅"),("L_","星光")):
            name=f"ac9061_{style}{j:03}"
            add("M162",title+" · "+label,name,name+"_LP")
    add(FIX,"补回的入场",SIDE)
    add(FIX,"旧版停留",SIDE+"_LP")
    for j,title in enumerate(LABELS):
        i=j+1 if j<4 else j-3
        long="ac3003_"+("music" if j<4 else "kokuti")
        s=f"{long}_sentaku_{i:02}"
        fixed=f"{long}_kettei_{i:02}"
        sub="ac3003_sub_"+("bgm" if j<4 else "kok")+f"_{i:02}"
        add("M163",title,s,s+"_lp",fixed+"_lp")
        add("M164",title,fixed)
        add("M165",title,*(sub+t for t in ("","_off","_on","_on_nor")))
        add("M166",title,sub+"_kettei",sub+"_kettei_lp",*([sub+"_kettei_add_lp"] if j>=4 else []))
    obi="ac7225_ibu_kakusei_junbi_obi_"
    for shade,title in zip("wbygr","白蓝黄绿红",strict=True):
        layer=obi+shade
        add("M167",title+" · 左右",layer+"_in_L",layer+"_in_R")
        for side,caption in (("_L","左"),("_R","右")):
            add("M168",title+" · "+caption,layer+side,layer+side+"_add")
        add("M169",title+" · 边光","ac7225_ibu_obi_bg_"+shade)
    add("M167","共用碎光",obi+"impact_L_add")
    for num in (*DIGITS,"Plus","G"):
        tag=str(int(num)) if num.isdigit() else ("+" if num=="Plus" else "G")
        for k,tint in enumerate(("蓝紫","粉","绿","深紫")):
            if k==1 and num not in DIGITS:
                continue
            name=f"ac805{k}_tx_count_uwa_{num}"
            add("M170",tag+" · "+tint,name,name+"_LP")
    for num in SYMBOLS:
        tag=str(int(num)) if num.isdigit() else ("+" if num=="Plus" else "G")
        name="ac8050_tx_count_bb_kou_"+num
        add("M171",tag,name,name+"_LP")
        small="ac5505_at_dpl_"+num
        if num in DIGITS:
            add("M172",tag+" · 紫纹 / 彩虹",small+"_uwanose_big",small+"_rbw_big")
        add("M173",tag,small+"_torn")
        extras=[] if num in DIGITS else [small+"_uwanose",small+"_rbw"]
        add("M174",tag,small,*extras,small+"_rbw_LP",small+"_uwanose_ef")
    check(set(groups)==set(META),"groups")
    return groups


def gate(x,k,callers,held):
    owner=x["owner"]
    check(owner in FAMILIES and owner in META[k][0].split("+") and x["name"].startswith(owner+"_")
          and x["dims"]==META[k][1] and x["serifu"]=="no" and x["status"]=="CHECK_CONTEXT"
          and x["identity"]==x["canonical"] and not x["prior"] and not x["restriction"]
          and x["hash_binding"]=="MEASURED" and int(x["pictures"])>1 and not x["failure"]
          and x["event_credit"]==x["approved"]=="False" and x["audio"] in ("ZERO","ABSENT")
          and int(x["named_hits"])>0 and x["hosts"] and not callers
          and x["name"] not in MVS and not w.z.restriction(owner,x["hosts"].split("|")+list(callers),held),
          "unverified or blocked material: "+x["name"])
    base.require_schedulable(owner)


def old_loop(src,idx,prior):
    old,=[x for x in prior if x["id"]==FIX]
    x=idx["patch:707"]
    check(x["name"]==old["name"]==SIDE+"_LP" and x["prior"]==FIX and x["owner"]=="ac5505"
          and x["source_sha256"]==old["source_sha256"] and old["first"]=="0" and x["frames"]==old["frames"]=="60"
          and x["frame_sequence"]==old["frame_sequence"] and x["status"]=="ON_SHELF" and not x["restriction"]
          and x["dims"]=="192x320" and x["hash_binding"]=="PRIOR_REHASHED" and x["serifu"]=="no"
          and not w.z.restriction(x["owner"],x["hosts"].split("|"),{t["family"]for t in src.rows(634,base.HOLDS)}),
          "legacy source changed")
    path=Path(x["path"])
    scan=v.probe(path,60,x["source_sha256"],(192,320),None)
    before,=[t for t in src.rows(634,base.ROSTER) if t["group"]==FIX]
    file=Path(before["path"])
    check(file.parent==src.folders[634]/"MATERIAL" and before["category"]==before["edition"]=="material"
          and before["human_record"]==w.h.desk.REVIEW and before["technical_qa"]=="PASS","retirement scope")
    archived=v.probe(file,60,before["sha256"],(192,320),scan["extra"])
    check(scan["source_audio"]==archived["source_audio"]=="absent" and
          scan["images"]==archived["images"] and scan["frame_sequence"]==x["frame_sequence"],"old loop drift")
    return dict(x,audio="ABSENT",payload_sequence=scan["payload_sequence"],extra=scan["extra"])


def plan(root):
    src=base.captions.Sources(root,PINS)
    check(src.doc(639,"SUMMARY")["render"] is False,"no scene promotion")
    rows=[x for x in src.rows(633,"OTHER") if x["owner"] in FAMILIES]
    idx=m.index(src.rows(633,"INDEX"),"identity")
    prior=src.rows(634,base.CUTS)
    held=m.index(src.rows(634,base.HOLDS),"family")
    callers=defaultdict(set)
    for x in src.rows(320,"LAYERS"):
        callers[x["identity"]].add(x["family"])
    check(len(rows)==481 and len(idx)==7801 and len(prior)==2618 and
          not {x["identity"] for x in rows}&{x["identity"] for x in src.rows(634,w.LEDGER)},"scope overlap")
    items=m.index(rows,"name")
    loop=old_loop(src,idx,prior)
    items[loop["name"]]=loop
    seen={w.z.key(x) for x in prior if x["id"]!=FIX}
    hashes={x["source_sha256"] for x in prior if x["id"]!=FIX}
    parts,anchors=[],[]
    order=chapters()
    for k,(_,dims,count,total,*_) in META.items():
        pos=0
        codec=set()
        clips=0
        for title,names in order[k]:
            anchors.append(dict(group=k,first=pos,stamp=v.stamp(pos),heading=title))
            for name in names:
                x=items[name]
                if x is not loop:
                    gate(x,k,callers[x["identity"]],held)
                else:
                    check(k==FIX and pos==180,"legacy LP")
                check(w.z.key(x) not in seen and x["source_sha256"] not in hashes,"duplicate source")
                seen.add(w.z.key(x))
                hashes.add(x["source_sha256"])
                codec.add(x["extra"])
                length=int(x["frames"])
                parts.append(dict(group=k,heading=title,identity=x["identity"],name=name,frames=length,
                                  start_frame=pos,end_exclusive=pos+length,path=x["path"],sha256=x["source_sha256"],
                                  dims=dims,audio=x["audio"],sequence=x["frame_sequence"],payload=x["payload_sequence"],
                                  extra=x["extra"],hosts=x["hosts"],prior=x["prior"],story_credit=False,human_approved=False))
                pos+=length
                clips+=1
        check((clips,pos)==(count,total) and len(codec)==1,(k,clips,pos,codec))
    active=m.index(parts,"identity")
    ledger=[]
    for x in rows:
        key=x["identity"]
        dest=active.get(key,{}).get("group","")
        if dest:
            action="SHOWN"
        elif x["status"]=="MATCH_OTHER_PICTURE":
            check(w.z.key(x)==w.z.key(idx[x["canonical"]]),"false alias")
            action="SAME_PICTURE"
            dest=active.get(x["canonical"],{}).get("group","")
        elif x["name"] in MVS:
            action="MV_SCOPE_UNCONFIRMED"
        elif x["name"] in SMALL:
            action="PANEL_ONLY"
        else:
            check(x["status"]=="NO_DIRECT_EDGE" and x["named_hits"]=="0","unknown scope")
            action="UNPLACED_INDEX"
        ledger.append(dict(identity=key,name=x["name"],owner=x["owner"],disposition=action,reference=dest,
                           canonical=x["canonical"],frames=x["frames"],size=x["dims"],path=x["path"],audio=x["audio"],
                           source_sha256=x["source_sha256"],sequence=x["frame_sequence"],hosts=x["hosts"],
                           story_credit=False,human_approved=False))
    check(Counter(x["disposition"] for x in ledger)==dict(SHOWN=338,SAME_PICTURE=47,MV_SCOPE_UNCONFIRMED=4,
          PANEL_ONLY=6,UNPLACED_INDEX=86) and len(parts)==339 and sum(x["frames"]for x in parts)==34766,"ledger")
    return src,parts,{TABLE:parts,CHAPTERS:anchors,LEDGER:ledger}


def produce(stage,parts,write):
    result=[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for k in META:
            batch=[x for x in parts if x["group"]==k]
            scans=dict(zip((x["identity"] for x in batch),pool.map(w.source_images,batch),strict=True))
            if k==FIX:
                check(not set(scans["patch:706"]["images"])&set(scans["patch:707"]["images"]),"overlapping loop")
            path=stage/"MATERIAL"/(stem(k)+".mp4")
            if write:
                v.remux(path,batch)
            item=w.verify_media(path,batch,scans)
            print(k,item["frames"],item["sha256"],flush=True)
            result.append(item)
    return result
