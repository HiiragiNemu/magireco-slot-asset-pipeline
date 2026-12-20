"""Reconcile shared effects and embedded-audio exceptions; no changes to input releases."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import quote, unquote
import uuid

from . import material_native_v619 as m
from . import material_supplement_v613 as v
from . import slot_caption_review_v618 as captions
from . import slot_evidence_ledger_v620 as ledger

check = v.require
OUT = ledger.OUT.parent / "00_当前复看"
PINS = {n: ledger.PINS[n] for n in (493, 500, 618, 619)}
PINS[501] = ("native416_embedded_request_pairs_v501_20261216", "CAFDD585DA945A19CBF037CE137E5E844A2B8E5AFC16290C9CA9612637C16A7E")
PINS[620] = (ledger.OUT.as_posix(), "DA58D39AFAA1A60D538D1F29752FC4C48AD71E656ECF005F8C6541522E35A7FD")
PROGRAM = {
    "M142": ("ac0904", "六位魔法少女的武器演出",
             "彩羽、八千代、鹤乃、纱奈、菲莉希亚和圆。把六人的武器、闪光和切换动作分开看，菲莉希亚的底图也单独保留。"),
    "M143": ("ac0903", "逐级开启【强弱两档与放射光】",
             "同一阶段有强弱两档。普通画面、叠加光和暗层依次展示，最后是两段共用的闪光。"),
    "M144": ("ac8005", "机会、发展与追加奖励【六种提示】",
             "同一张提示会出现在不同的演出里，这里每种只放一次。按机会、强提示、发展、挑战和追加奖励编排。"),
}
EXPECTED = {"ac0903": 25, "ac0904": 47, "ac8005": 6, "EF": 2}


def sequence():
    def first(who, suffix):
        return [f"com_buki_{who}_1st_{z}_NML{suffix}" for z in "SML"]

    def third(who):
        return [f"com_buki_{who}_3rd_{end}" for end in ("NML_001_IN", "NML_001_LP", "wipe_NML_001")]

    weapons = first("iroha", "_001")+third("iroha")
    weapons += ["yachiyo_"+x for x in ("1st_Inflash 1st_spear 2st_Inflash 2st_spear 3st_spear_back_nom "
                                      "kirikae_nom kirikae_nom_LP kokuti_nom").split()]
    weapons += first("turuno", "") + ["tsuruno_3on_"+x for x in ("in_alp", "lp_alp", "wipe_add")]
    weapons += ["sana_3on_wipe_"+x for x in ("kirikae", "kirikae_LP", "kirikae_spakle_nml", "kokuti_Add")]
    for size in "SML":
        if size != "S":
            weapons += ["felicia_to"+size+end for end in ("_back", "")]
        weapons += ["felicia_"+size+end for end in ("_back", "", "_LP_back", "_LP")]
    weapons += ["felicia_L_"+x for x in ("kirikae", "kirikaeLP", "kirikaekokuti")]
    weapons += ["com_buki_madoka_3st_flash"] + third("madoka")
    steps = ["ac0903_cmn_stop_zen_open_"+x for x in ("jaku", "kyo")]
    steps += [f"ac0903_SU{i}_{strength}_{suffix}" for i in (1, 2, 3) for strength in ("jaku", "kyo")
              for suffix in ("nom", "nom_LP", "mlt", "add") if (i,strength,suffix) != (3,"jaku","nom_LP")]
    return {"M142": ["ac0904_"+x for x in weapons],
            "M143": steps+["EF_shine_back_add","EF_shine_housya_add"],
            "M144": ["ac8005_kyo_"+x for x in ("chance", "gekiatu", "choseiya", "hatten", "magichalle", "uwanose")]}


def signal_audit(src, sources):
    audio = m.index(src.rows(500, "AUDIO"), "identity")
    events = m.index(src.rows(500, "EVENTS"), "event")
    comparisons = defaultdict(list)
    for x in src.rows(501, "PAIRS"):
        k, ev = x["identity"], x["event"]
        host = events[ev]
        allowed = {call.partition("@")[0] for call in host["independent"].split("|")}
        check(x["bus"] in ("VOICE", "SE") and x["bus"]+":"+x["request"] in allowed
              and x["embedded_sha256"] == audio[k]["pcm_sha256"] and k in host["nonzero"].split("|")
              and x["mix_embedded"] == x["retime"] == host["render_allowed"] == host["restore_file_audio"] == "False"
              and host["playback_policy"] == "CRIMANA_AUDIO_TRACK_OFF", k)
        comparisons[k, ev].append(x)
    check({(i, ev) for ev, row in events.items() for i in row["nonzero"].split("|") if i} == comparisons.keys(),
          "embedded event link")
    evidence = []
    for (k, ev), items in comparisons.items():
        x = sources[k]
        check(x["material_state"] == "AUDIO_REVIEW" and ev in x["events"].split("|") and
              x["embedded"] == "SIGNAL" and int(audio[k]["nonzero"]) > 0, k)
        host = events[ev]
        evidence.append(dict(identity=k, name=x["name"], event=ev, mp4_sha256=x["mp4_sha256"],
                             pcm_sha256=audio[k]["pcm_sha256"], independent=host["independent"],
                             bgm_excluded=host["excluded_bgm"],
                             matching_windows_only="|".join(z["bus"]+":"+z["request"] for z in items if z["screen_hit"]=="True"),
                             same_pcm="|".join(z["request"] for z in items if z["same_pcm"]=="True"),
                             embedded_audio_mix=False, timing_shift_authorized=False,
                             decision="KEEP_ORIGINAL_WITH_AUDIO_NOT_IN_SILENT_SET"))
    ids = {x["identity"] for x in evidence}
    check(ids == {k for k, x in sources.items() if x["material_state"] == "AUDIO_REVIEW"}
          and len(ids) == 35 and len(evidence) == 40 and len({x["event"] for x in evidence}) == 38, "signal set")
    for k in ids:
        v.check(Path(sources[k]["path"]), sources[k]["mp4_sha256"])
    return evidence


def plan(root):
    src = captions.Sources(root, PINS)
    old = src.rows(619, "分P名与简介")
    old_cuts = src.rows(619, "记录/片段总表含旧稿")
    sources = m.index(src.rows(620, "原生416来源"), "identity")
    placements = m.index(src.rows(493, "EVENTS"), "event")
    signals = signal_audit(src, sources)
    candidates, unplaced = {}, []
    for k, x in sources.items():
        if x["owner"] not in EXPECTED:
            continue
        if x["material_state"] == "NO_EVENT_PLACEMENT" and x["owner"] in ("ac0903", "ac0904"):
            unplaced.append(x)
            continue
        if x["material_state"] not in ("SHARED_CONTEXT", "CHECK_MATERIAL_VS_SCENE"):
            continue
        evs = x["events"].split("|")
        check(x["embedded"] == "ABSENT" and x["name"] not in candidates and not x["catalogue_id"] and
              all(z in placements and placements[z]["family"] not in ledger.BANNED
                  and placements[z]["selectors"] and k in placements[z]["sources"].split("|") for z in evs), k)
        if x["owner"] in ("ac8005","EF"):
            check(len(evs)>1 and x["material_state"] == "SHARED_CONTEXT", k)
        else:
            check(all(ev.startswith(x["owner"]+"_") for ev in evs), k)
        candidates[x["name"]] = dict(x, frames=int(x["frames"]), audio="absent", uses=len(evs))
    check(Counter(x["owner"] for x in candidates.values()) == EXPECTED and len(unplaced) == 4, "coverage")
    seq = sequence()
    clips = [dict(candidates[name], product=tag) for tag, parts in seq.items() for name in parts]
    check(len(m.index(clips,"identity")) == len(candidates), "order")
    return src, old, old_cuts, sources, signals, unplaced, clips


def group_by_product(clips):
    # The two shared flashes belong at the end of M143. Never copy their prior per-owner offsets.
    frames = Counter()
    seen = {}
    for x in clips:
        key = x["product"]
        if x["alias"]:
            check(x["alias"] == "current" and x["canonical"] in seen, "unexpected earlier match")
            first = seen[x["canonical"]]
            x.update(start_frame=first["start_frame"], end_exclusive=first["end_exclusive"],
                     distinct_alpha=x["alpha_sha256"] != first["alpha_sha256"], target=first["target"])
        else:
            x.update(start_frame=frames[key], end_exclusive=frames[key]+x["frames"], distinct_alpha=False, target=key)
            seen[x["identity"]] = x
            frames[key] += x["frames"]
    return frames


def program_files(stage, clips, scans, build):
    result = []
    for tag, (family,title,desc) in PROGRAM.items():
        name = f"{tag}_{title}_{family}.mp4"
        path = stage/"MATERIAL"/name
        pieces = [x for x in clips if x["product"] == tag and not x["alias"]]
        if build:
            v.remux(path, pieces)
        frames = pieces[-1]["end_exclusive"]
        meta = v.probe(path, frames)
        v.verify_cuts(meta, pieces, scans)
        result.append({"分P名": path.stem, "分P简介": desc, "文件名": name, "系列": family, "批次": "v621 新编",
                       "帧数": str(frames), "时长": v.stamp(frames), "原生画幅":"416x232",
                       "来源": "记录/共享层逐段来源.csv#"+tag, "方法":"stream_copy", "SHA256":meta["sha256"],
                       "状态":"待复看，未授权上传", "上一入口":""})
        print(tag, len(pieces), frames, "PASS", flush=True)
    return result


def inherit(root, stage, sources, build):
    rows = []
    for x in sources:
        name = x["文件名"]
        src = root/m.OUT/"MATERIAL"/name
        dst = stage/"MATERIAL"/name
        check(name == src.name and src.is_file() and not src.is_symlink() and x["系列"] not in ledger.BANNED, name)
        if build:
            dst.hardlink_to(src)
        check(dst.samefile(src) and not dst.is_symlink(), name)
        rows.append(dict(x, 方法="hardlink", 上一入口=str(src), 来源=str(src) if x["来源"].startswith("记录/") else x["来源"]))
    return rows


def revise(src, sources, old_cuts, clips, rows, signals, unplaced):
    films = [x for x in src.rows(620, "复看文件") if x["category"] != "material"]
    films_html = src.path(620, "00_复看台.html").read_text("utf-8").split(
        '<script id="data" type="application/json">')[1].split("</script>")[0]
    groups = [x for x in json.loads(films_html) if x["kind"] != "material"]
    base = src.root/OUT
    for row in films:
        current = (base/unquote(row["url"])).resolve()
        check(current == Path(row["path"]) and current.is_relative_to(src.folders[618]), current)
        v.check(current,row["sha256"])
    check(len(films) == 24 and len(groups) == 8 and
          {p for x in groups for p in x["links"].values()} == {x["url"] for x in films}, "edition links")
    roster = list(films)
    extra = list(old_cuts)
    for x in clips:
        ref = sources[x["identity"]]
        ref.update(material_state="IN_MATERIAL", catalogue_id=x["target"], batch="v621")
        if not x["alias"]:
            extra.append(dict(id=x["product"], batch="v621", name=x["name"], source_sha256=x["mp4_sha256"],
                              first=str(x["start_frame"]), frames=str(x["frames"]), dims="416x232/yuv420p",
                              frame_sequence=x["frame_sequence"]))
    check(len(m.index(extra,"source_sha256")) == len({(x["dims"],x["frames"],x["frame_sequence"]) for x in extra})
          == 1990, "combined segment coverage")
    per_id = Counter()
    for x in extra:
        if x["batch"] != "old13":
            per_id[x["id"]] += int(x["frames"])
    for row in rows:
        name, f, digest = row["文件名"], row["系列"], row["SHA256"]
        key = name.split("_")[0]
        check(Path(name).name == name and f not in ledger.BANNED and not name.lower().endswith(
            ("__none.mp4", "__ja.mp4", "__zh.mp4")) and int(row["帧数"]) == per_id[key], key)
        rel = "MATERIAL/"+name
        link = quote(rel)
        groups.append(dict(key=key, family=f, title=row["分P名"].split("_", 1)[1].rsplit("_", 1)[0],
                           kind="material", description=row["分P简介"], focus=row["批次"],
                           links={"material": link}, duration=row["时长"], dims=row["原生画幅"],
                           filter="new" if row["批次"].startswith(("v619 ", "v621 ")) else "prior", jp_change=False))
        roster.append(dict(group=key, family=f, category="material", title=row["分P名"], edition="material",
                           frames=row["帧数"], dimensions=row["原生画幅"], description=row["分P简介"], path=str(base/rel),
                           sha256=digest, url=link, technical_qa="PASS", human_record=row["状态"], auto_upload="False"))
    check(len(m.index(roster,"sha256")) == 131 and len(m.index(groups,"key")) == 115 and
          sum(x["filter"] == "new" for x in groups) == 25 and len(per_id) == 107, "roster drift")
    blocked = src.rows(620,"暂缓与隔离")
    families = update_families(groups, src.rows(620,"系列116项"), blocked)
    events = []
    for x in src.rows(620,"事件条件2966项"):
        if x["sources"]:
            x = dict(x, in_material=sum(sources[k]["material_state"]=="IN_MATERIAL" for k in x["sources"].split("|")))
        events.append(x)
    bins = Counter(x["material_state"] for x in sources.values() if x["events"])
    check(sum(bins.values()) == 1697 and bins["IN_MATERIAL"] == 733 and bins["CHECK_MATERIAL_VS_SCENE"] == 836,
          "pending count")
    named = {x["mp4_sha256"] for x in sources.values() if x["catalogue_id"]}
    check(len(named) == 922 and named == {x["source_sha256"] for x in extra if x["dims"]=="416x232/yuv420p"},
          "source hashes")
    stats = dict(version=621, material=107, short_effect_and_weapon_groups=3, produced_since_617=25,
                 source_identities_new=80, distinct_new=78, distinct_alpha_aliases=sum(x["distinct_alpha"] for x in clips),
                 previous_hardlinks=104, old13_comparison_only=129, distinct_catalogue_segments=sum(
                 x["batch"]!="old13" for x in extra), material_frames=sum(per_id.values()),
                 new_frames=sum(int(x["帧数"]) for x in rows[:25]), films=8, groups=len(groups), files=len(roster),
                 source_hashes_416=len(named), unmatched_source_hashes_416=2935-len(named),
                 placed_sources=bins, source_states=Counter(x["material_state"] for x in sources.values()),
                 audio_track_exceptions=len({x["identity"] for x in signals}), comparisons=len(signals),
                 hold=11, quarantine=5, auto_publish=False, new_approvals=0, no_bgm_exhausted=False,
                 run_order_claimed=False, with_bgm=False, evidence=PINS)
    data = {"分P名与简介":rows, "复看文件":roster, "暂缓与隔离":blocked,
            "记录/共享层逐段来源":clips, "记录/未定位四项":unplaced, "记录/内嵌声独立请求对照":signals,
            "记录/全部素材段含第一辑":extra, "记录/原生416来源":list(sources.values()),
            "记录/系列116项":families, "记录/事件条件2966项":events}
    return data, stats, ledger.review_page(groups, total=107, added=25, copy=quote("第二辑投稿文案.txt"))


def update_families(groups, families, blocked):
    by_owner = defaultdict(list)
    for g in groups:
        if g["kind"] == "material":
            by_owner[g["family"]].append(g["key"])
    check(set(by_owner).isdisjoint(x["family"] for x in blocked), "blocked material")
    return [dict(x, material_groups="|".join(by_owner.get(x["family"], ()))) for x in families]


def handout(data, stats, html):
    rows = data["分P名与简介"]
    docs = {"00_复看台.html":html, "记录/SUMMARY.json":json.dumps(stats, indent=2, ensure_ascii=False)+"\n"}
    guide = [
        "# SLOT · 当前复看", "", "[打开复看台](00_复看台.html) · [本轮新增 25 组](01_新增25组.m3u8) · "
        "[全部纯素材 107 组](02_纯素材107组.m3u8) · [投稿文案](第二辑投稿文案.txt)", "",
        f"本次 M120–M144（{v.stamp(stats['new_frames'])}），已含 M120–141，若刚看完这 22 组只需再看 "
        "[M142–144](03_武器与共用效果3组.m3u8)。M144 是本次的提示合集，不是第一辑 U144。"
        "已看过原 v617 的不必重看旧 82 组。所有纯素材均直接列在 MATERIAL，无语言后缀。",
        "", f"纯素材共 {v.stamp(stats['material_frames'])}。其中 104 条为同盘硬链接，不要原地改写。"
        "另 8 组剧情和玩法长片共 24 个外部链接，不计入素材数。长片先复听阿莉娜尾句；由用户决定投稿。",
        "", "第一辑 13 组只作本地对照。新增素材不表示 B 站首发或所有路线已齐。"
        "M143 末尾 7 帧与 8 帧的光效分别保留。强弱两个暗层各有一对同画面，透明度不同，合成不可混用。"
        "M142 未收三段定位未明的鹤乃画面。没有把 35 个带信号的 MP4 静音充数。",
        "", "范围：416 直接引用的 1,697 个来源身份中，733 个在当前素材、59 个仅历史对照；"
        "余 905 个包括 836 个需区分剧情和素材、35 个有内嵌声音、33 个待核原创、1 个随原片暂缓。"
        "这是来源计数，不是影片数。3,040 个原生 416 身份对应 2,935 个源 MP4 哈希，计入参考稿共匹配 922 个。",
        "", "先核原生 416 场景的选项、语音与字幕；素材和玩法另计。保留所有源，未改动历史验收或上传状态。"
        "复看台仅索引，不写本地收藏。11 暂缓与 5 隔离见 [原因表](暂缓与隔离.csv)。"
        "回退直接打开上版 00_复看与总账_v620_20261220。", ""]
    docs["00_进度.md"] = "\n".join(guide)
    picks = [
        "魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投", "",
        "彩羽举起弩、八千代挥动长枪，这些一闪而过的动作，拆开看会有多少种变化？", "",
        "这一辑收了角色变身、武器演出、按钮提示、七色灯光和各种转场。"
        "想看角色动作，可以先看 M142 的六人武器演出和 M101 的八人变身；"
        "喜欢对比细节的，可以看看 M127 里同一对羽翼的底图、主体和光是怎么分开的。", "",
        "本辑是无声素材，保留原始画幅，不放大。不同选项按主题放在一起，方便逐段对照，"
        "不代表游戏里会连续发生。有些特效只有几帧，有些原本要叠在背景上，单看会很暗。", "",
        "【仅发本轮新增 25 P 时使用的简介】",
        "这一批从六位魔法少女的武器演出看起，接着是逐级开启的光效和六种共用提示。"
        "往后还有彩羽和八千代的动作、阿莉娜登场、黑江挑战，以及从拉杆到停轮的灯光变化。"
        "全部按原始画幅整理为无声素材；短暂的闪光和需要叠加的暗层也保留了。", "",
        "【置顶评论】",
        "M142 是六人武器，M127 是羽翼分层，M128 是七色灯光。M143 的最后半秒有两段很短的光效，"
        "放慢看更容易分辨。编号是素材索引，不是剧情顺序。", "",
        "【建议标签】魔法纪录、魔法少女小圆、环彩羽、七海八千代、街机、游戏动画、游戏素材", "",
        "【分P名与简介】"]
    for row in rows:
        picks += ["",row["分P名"],row["分P简介"]]
    docs["第二辑投稿文案.txt"] = "\n".join(picks)+"\n"
    for title, items in (("01_新增25组",rows[:25]),("02_纯素材107组",rows),("03_武器与共用效果3组",rows[:3])):
        docs[title+".m3u8"] = "#EXTM3U\n" + "".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return docs


def check_output(stage, data, docs):
    expected = {"MATERIAL/"+x["文件名"]:x["SHA256"] for x in data["分P名与简介"]}
    sums = v.read_manifest(stage/"SHA256SUMS.txt")
    check(set(sums) == set(docs) | {k+".csv" for k in data} | set(expected), "manifest drift")
    check(set(sums)|{"SHA256SUMS.txt"} == {f.relative_to(stage).as_posix() for f in stage.rglob("*") if f.is_file()},
          "missing or unexpected file")
    for rel, h in sums.items():
        check(h == expected.get(rel,h), rel)
        v.check(stage/rel,h)
    for k, text in docs.items():
        check((stage/k).read_text("utf-8") == text,k)
    for k, items in data.items():
        check(captions.read_csv(stage/(k+".csv")) == [{k:str(v) for k,v in x.items()} for x in items],k)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("plan","build","verify"), default="plan")
    parser.add_argument("--resume-media-stage", type=uuid.UUID, help="Reuse a media-only stage and recheck all inputs")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    build = args.mode=="build"
    reuse = args.resume_media_stage
    check(not reuse or build, "resume requires build")
    if build:
        check(not target.exists(),target)
    src, old, old_cuts, sources, signals, unplaced, clips = plan(root)
    scans,_ = m.scan(clips,old_cuts,EXPECTED)
    frames = group_by_product(clips)
    check(frames == {"M142":2136,"M143":518,"M144":2880} and sum(x["distinct_alpha"] for x in clips)==2,
          "sequence or alpha drift")
    print("plan",dict(frames),"35 active embedded tracks held / 40 event bindings",flush=True)
    if args.mode=="plan":
        return
    stage = target.with_name(".v621-"+(reuse or uuid.uuid4()).hex) if build else target
    if reuse:
        check(stage.is_dir() and stage.resolve() == stage and not stage.is_junction() and
              {x.name for x in stage.iterdir()} == {"MATERIAL","记录"} and
              all((stage/q).resolve()==stage/q and (stage/q).is_dir() for q in ("记录","MATERIAL")) and
              not any((stage/"记录").iterdir()) and len(list((stage/"MATERIAL").iterdir())) == 107,
              "incomplete or modified stage")
    elif build:
        (stage/"MATERIAL").mkdir(parents=True)
        (stage/"记录").mkdir()
    rows = program_files(stage,clips,scans,build and not reuse) + inherit(root,stage,old,build and not reuse)
    data, stats, html = revise(src,sources,old_cuts,clips,rows,signals,unplaced)
    docs = handout(data,stats,html)
    check({x.name for x in (stage/"MATERIAL").iterdir()} == {x["文件名"] for x in rows}, "media roster")
    for row in rows:
        path = stage/"MATERIAL"/row["文件名"]
        check(path.is_file() and not path.is_symlink(), path)
        if reuse:
            v.check(path,row["SHA256"])
    if build:
        for name, items in data.items():
            v.save_rows(stage/(name+".csv"),items)
        for name, text in docs.items():
            (stage/name).write_text(text,encoding="utf-8")
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        (stage/"SHA256SUMS.txt").write_text("".join(
            f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files),encoding="utf-8")
        check_output(stage,data,docs)
        check(not target.exists(),target)
        stage.rename(target)
    check_output(target,data,docs)
    print(args.mode,"PASS",stats["groups"],"groups",v.sha(target/"SHA256SUMS.txt"),target)


if __name__=="__main__":
    main()
