"""Attach silent source catalogues to the existing shelf. No game/session reconstruction."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import uuid

from . import material_current_v617 as shelf
from . import material_supplement_v613 as v
from . import slot_caption_review_v618 as captions
from .numbered_story_policy import require_schedulable


check = v.require
OUT = shelf.OUT.parent / "00_纯素材复看_v619_20261220"
PINS = {n: v.PINS[n] for n in (308, 493, 610)}
PINS.update({
    500: ("native416_pending_mana_audio_v500_20261216", "D4B35492C9E264A7CBD4F663AC04F48AF2C5F77D8DADC6C6CFBA6DF8885B6753"),
    616: (shelf.audit.OUT, shelf.PIN),
    617: (shelf.OUT.as_posix(), "CFB4357714AE408DA4FF5C76B9889903154011C295C30241B23FCF4145D5C8B7"),
})
# A browsing order for alternative layers. Never an event play order.
GROUPS = {
    "ac0505": (17, "彩羽与八千代的提示动作", "对照彩羽与八千代的动作和停留姿势。另有三段带声音，保留原始文件，不混入无声集。"),
    "ac4911": (17, "环彩羽的决意【五档按钮演出】", "从拉杆到按键，对照五档提示和不同结果。这是独立画面，不替代带对白的剧情。"),
    "ac4924": (2, "阿莉娜登场", "登场的一瞬和接下来的停留动作，各收一次。"),
    "ac0502": (6, "调整屋【忧与谣的三段变化】", "两组逐级变化并排编目。先看忧，再看谣，每组三段。"),
    "ac2001": (3, "Magia 挑战【彩羽篇】", "标题和环彩羽的待机动作。通用待机循环已收在 U206，这里不重放。"),
    "ac2002": (2, "黑江挑战【标题与待机】", "黑江挑战的开场画面。与 U206 中的循环对照看。"),
    "ac2103": (9, "祈祷之光【三次停轮】", "光从拉杆开始变化，最后对照第三停的三种失败表现。"),
    "ac2102": (88, "羽翼演出【底图、羽翼与叠加光】", "同一配色先看底图，再看主体和叠加层。只收入有对应事件记录的画面，薄暗的叠加层也保留。"),
    "ac0503": (28, "七色灯光【两种强度】", "每种灯光先看亮起，再看保持。小档六色，大档另有彩虹。"),
    "ac0506": (43, "第一停与第三停【彩色提示】", "同一颜色在第一次停轮和第三次停轮时有什么不同？末段另有大号彩虹提示。"),
    "ac0913": (23, "连续演出【蓝、绿、红、金】", "把入场、停留、升级和发展对应的图层分开看，金色未定位的两段不混入。"),
    "ac0928": (15, "闸门演出【普通与机会】", "对照闸门打开前后的提示和突然告知。第一辑 U076 里的三个片段不再重复。"),
    "ac4905": (30, "场景转换【两档停轮提示】", "看提示如何从初始状态变化到第三停，也可对照单独的覆盖层。"),
    "ac4920": (16, "场景转换【提示与闪光】", "先看两套停轮提示，再看叠上去的四种光效。"),
    "ac4912": (5, "光环【投入、拉杆与第三停】", "同一类光环在三个时机的出现与停留。"),
    "ac5401": (15, "停轮变化【普通、失误与彩羽】", "按第一停、第二停和最后的结果分组。仅收有明确使用位置的图层。"),
    "ac7201": (12, "地面与上空【两档变化】", "拉杆画面之后，对照地面和上空的两组变化。"),
    "ac7203": (30, "色彩变化【两档与特别演出】", "小档和大档依次展示。大档末尾还有彩虹和烟花。"),
    "ac2203": (3, "第二挑战【拉杆背景】", "从背景进入停留状态，再比较普通与机会两种循环。保留完整源时长。"),
    "ac4006": (6, "AT 结束背景", "这里单独展示结束时使用的背景，包含一段循环。"),
    "ac8050": (2, "追加奖励【冲击与停留】", "补看追加奖励的冲击和循环段，已收入 M112、U207 的素材另见原分 P。"),
    "ac9022": (3, "追加数字【前景与背光】", "短促的背光与数字前景分开保留。独立看较暗，原本用于叠加。"),
}
HOLD_AUDIO = {"main:602", "main:604", "main:606"}


def order_keys(f):
    def pairs(roots, end="_LP"):
        return [s + t for s in roots for t in ("", end)]

    seven = "wht blu yel gre red prl rbw".split()
    if f == "ac0505":
        return pairs("rst_c001 1on_c002_iroha_S 1on_c004_iroha_L 1on_c005_yachiyo_S".split()) + [
            "1on_c006_yachiyo_M_LP", "1on_c007_yachiyo_L_LP", "3on_c008_yachiyo_hat_LP"
        ] + pairs(["3on_c009_"+s for s in ("pre", "cz", "win")])
    if f == "ac4911":
        return pairs(["lev_c01"] + [f"btn_push_c0{i}_{z}" for i, z in enumerate(
            ("S", "M", "L", "geki", "spe"), 2)] + ["3off_c07_lose", "3off_c08_uwa"]) + ["3off_c09_uwa"]
    if f == "ac0502":
        return [f"chosei_{role}_SU{i}_nom" for role in ("ui", "uwasa") for i in (1, 2, 3)]
    if f == "ac2103":
        return ["cz1_inorihikari_"+s for s in pairs(["lev_c001", "1on_c001", "2on_c001"], "_lp")
                + ["3on_lose_SU"+str(i) for i in (1, 2, 3)]]
    if f == "ac2102":
        roots = ["donyu"] + [s + "_" + hue for s in "SL" for hue in "wht blu yel gre red pur rbw".split()
                             if (s, hue) not in {("L", "blu"), ("S", "wht")}]
        pieces = pairs([z+t for z in roots for t in ("_bk", "", "_add")], "_lp")
        pieces += ["win"+layer+lp+idx for idx in ("", "_02", "_03")
                   for layer in (("", "_add") if idx != "_03" else ("",)) for lp in ("", "_LP")]
        return ["cz1_hane_"+z for z in pieces]
    if f == "ac0503":
        return ["rst_c002_L_MR", "rst_c002_L_LP_MR"] + pairs(
            ["1on_light_"+s+"_"+z for s in "SL" for z in seven if s == "L" or z != "rbw"])
    if f == "ac0506":
        return (["rst_c001_MR", "rst_c001_LP_MR"] + pairs(["1on_c002_S_"+z for z in seven[:-1]])
                + ["1on_c004_MR", "1on_c005_MR", "1on_c005_LP_MR"] + pairs(["3on_c003_S_"+z for z in seven[:-1]])
                + [p+"_MR" for p in pairs(["3on_c006_L_"+z for z in seven])])
    if f == "ac0913":
        keys = []
        for hue in ("BL", "GR", "RD", "GD"):
            opts = ["NML_IN", "NML_LP"]
            if hue != "BL":
                opts.extend(("SU_NML_IN", "SU_NML_LP", "SU_ADD"))
            if hue != "GD":
                opts.extend(("hatten_NML_IN", "hatten_NML_LP"))
            keys.extend("com_hatten_gijiren_"+hue+"_"+z for z in opts)
        return keys
    if f == "ac0928":
        normal = pairs(["1on", "3on_pre"]) + ["3on_kokuchi", "kokuchi", "totsu_kokuchi"]
        chance = pairs(["lev", "1on"]) + ["3on_kokuchi", "kokuchi", "totsu_kokuchi", "lost"]
        return ["hat_shutter_"+z for z in normal + ["chance_"+s for s in chance]]
    if f == "ac4905":
        return [f"at_stchange_aoriL_{p}_{s}{ext}" for s in "SL"
                for p in ("rst", "rst_1on", "1on", "2on", "2_3on", "3on")
                for ext in (("", "_LP", "_over") if p in ("rst", "1on", "2on") else ("", "_over"))]
    if f == "ac4920":
        return ["at_stc_aori_"+z for z in pairs([p+"_"+s for s in "SL" for p in ("rst", "1on", "2on")])
                + ["EF_L_add", "EF_L_stc_add", "EF_stc_add", "EF_wht_add"]]
    if f == "ac5401":
        return pairs(["1on_nml"])+["1on_miss_nml"]+pairs(["2on_nml"])+["2on_miss_nml"]+pairs(
            ["3on_nml_01", "3on_nml_02"])+["3on_nml_03", "3off_nml_01", "3off_miss_nml"]+pairs(["3off_iroha"])
    if f == "ac7201":
        return pairs(["lev_st1", "lev_st2", "3on_chijyo_S_c007", "3on_chijyo_L_c008",
                      "3on_jyoku_S_c005", "3on_jyoku_L_c006"])
    if f == "ac7203":
        return pairs(["ibu_lev"] + [f"ibu_{col}_{s}" for s in "SL"
                     for col in "wht blu yel gre red per rbw hnb".split() if s == "L" or col not in ("rbw", "hnb")])
    return {
        "ac2001": ["cz1_magia_challenge_tittle"]+pairs(["cz1_magia_challenge_iroha_taiki"]),
        "ac2002": ["cz2_kuroe_challenge_tittle_nml01", "cz2_kuroe_challenge_taiki"],
        "ac2203": ["cz2_shouki_lev_bg", "cz2_shouki_lev_bg_LP", "cz2_shouki_lev_bg_CU_LP"],
        "ac4006": ["AT_end_bg_"+s for s in ("01", "02", "03", "04", "04_lp", "07")],
        "ac4912": ["kyotu_at_ring_bet", "AT_com_ring_lev_NML_001_IN", "AT_com_ring_lev_NML_001_LP",
                   "AT_com_ring_3rd_on_NML_001_IN", "AT_com_ring_3rd_on_NML_001_LP"],
        "ac4924": pairs(["at_arina_toujo_01"], "_lp"),
        "ac8050": pairs(["uwanose_impact_ef"]),
        "ac9022": ["cz_ef_suuji_tuika_ef_back"]+pairs(["cz_ef_suuji_tuika_ef_front_01"], "_lp")
    }[f]


def index(data, key):
    result = {x[key]: x for x in data}
    check(len(result) == len(data), "duplicate " + key)
    return result


def release_gate(f, status):
    require_schedulable(f)
    check(f in GROUPS and f not in v.EXCLUDED and status in {"AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING"},
          f"material scope changed: {f}")


def plan(root):
    s = captions.Sources(root, PINS)
    old = s.rows(617, "分P名与简介")
    old_cuts = s.rows(616, "SEGMENTS")
    check(len(old) == 82 and len(old_cuts) == 1538, "catalogue")
    used = index(old_cuts, "source_sha256")
    status = index(s.rows(610, "FAMILY_SCOPE"), "family")
    placement = index(s.rows(493, "SOURCES"), "identity")
    events = index(s.rows(493, "EVENTS"), "event")
    binding = index(s.rows(500, "SOURCES"), "identity")
    audio = index(s.rows(500, "AUDIO"), "identity")
    selected = defaultdict(dict)
    skipped = []
    for x in s.rows(308, "ALL_SOURCES"):
        f, key = x["owner"], x["identity"]
        if f not in GROUPS:
            continue
        release_gate(f, status[f]["status"])
        p, q = placement[key], binding[key]
        check(all(x[k] == q[k] for k in ("path", "owner", "frames", "mp4_sha256", "alpha_sha256", "color_sha256"))
              and all(x[k] == p[k] for k in ("name", "owner", "mp4_sha256", "visual_sha256"))
              and x["frames"] == p["source_frames"] and p["events"] == q["events"], key)
        h = x["mp4_sha256"]
        sound = audio.get(key)
        check(bool(int(q["sfa_packets"])) == bool(sound), key)
        record = {k: x[k] for k in ("identity", "name", "owner", "path", "mp4_sha256", "visual_sha256", "alpha_sha256")}
        record.update(frames=int(x["frames"]), events=p["events"], audio="absent" if not sound else
                      "nonzero" if int(sound["nonzero"]) else "zero")
        sites = [ev for ev in p["events"].split("|") if ev.startswith(f+"_")]
        if h in used:
            skipped.append(dict(record, reason="CATALOGUED", reference=used[h]["id"]))
        elif not sites:
            skipped.append(dict(record, reason="NO_LOCAL_SITE", reference=x["disposition"]))
        elif record["audio"] == "nonzero":
            v.check(Path(x["path"]), h)
            skipped.append(dict(record, reason="NONZERO_AUDIO", reference=sound["pcm_sha256"]))
        else:
            check(all(events[ev]["selectors"] and key in events[ev]["sources"].split("|") for ev in sites), key)
            check(x["name"].startswith(f+"_") and x["name"] not in selected[f], key)
            selected[f][x["name"]] = record
    clips = []
    for f, (n, _, _) in GROUPS.items():
        labels = [f+"_"+z for z in order_keys(f)]
        check(len(selected[f]) == len(set(labels)) == len(labels) == n and set(labels) == selected[f].keys(), f)
        clips.extend(selected[f][k] for k in labels)
    check(len(clips) == 375 and len(skipped) == 31 and
          {x["identity"] for x in skipped if x["reason"] == "NONZERO_AUDIO"} == HOLD_AUDIO, "evidence boundary")
    return old, old_cuts, clips, skipped


def matched(clips, scans, old_cuts):
    known = {(x["dims"], int(x["frames"]), x["frame_sequence"]): x for x in old_cuts}
    check(len(known) == len(old_cuts), "prior duplicates")
    counts = Counter()
    seen = {}
    for x in clips:
        k, f = x["identity"], x["owner"]
        scan = scans[k]
        check(scan["source_audio"] == x["audio"] and x["audio"] in ("absent", "zero"), k)
        x.update(frame_sequence=scan["frame_sequence"], payload_sequence=scan["payload_sequence"])
        key = ("416x232/yuv420p", x["frames"], x["frame_sequence"])
        if key in known:
            was = known[key]
            start = int(was["first"])
            x.update(canonical=was["id"], alias="prior", start_frame=start, end_exclusive=start+x["frames"])
        elif key in seen:
            first = seen[key]
            x.update(canonical=first["identity"], alias="current", start_frame=first["start_frame"],
                     end_exclusive=first["end_exclusive"])
        else:
            seen[key] = x
            x.update(canonical=k, alias="", start_frame=counts[f], end_exclusive=counts[f]+x["frames"])
            counts[f] += x["frames"]
    return counts


def scan(clips, old_cuts, expected=GROUPS):
    by_digest = {x["mp4_sha256"]: x for x in clips}
    with ThreadPoolExecutor(max_workers=5) as pool:
        reads = dict(zip(by_digest, pool.map(v.inspect, by_digest.values()), strict=True))
    scans = {}
    for x in clips:
        h = x["mp4_sha256"]
        if x is not by_digest[h]:
            v.check(Path(x["path"]), h)
        scans[x["identity"]] = reads[h]
    counts = matched(clips, scans, old_cuts)
    check(set(counts) == set(expected), "empty product")
    return scans, counts


def mkname(f):
    return f"M{120+list(GROUPS).index(f):03}_{GROUPS[f][1]}_{f}.mp4"


def products(stage, clips, scans, write):
    result = []
    for f in GROUPS:
        parts = [x for x in clips if x["owner"] == f and not x["alias"]]
        path = stage / "MATERIAL" / mkname(f)
        if write:
            v.remux(path, parts)
        total = parts[-1]["end_exclusive"]
        out = v.probe(path, total)
        v.verify_cuts(out, parts, scans)
        result.append(dict(family=f, title=GROUPS[f][1], file=path.name, frames=total, cuts=len(parts),
                           sha256=out["sha256"], frame_sequence=out["frame_sequence"],
                           payload_sequence=out["payload_sequence"], width=416, height=232, fps=30,
                           audio="absent", classification="material_only", qa="PASS", human_approved=False,
                           publish=False, audience_event_coverage=False))
        print(path.name[:5], f, total, "PASS", flush=True)
    return result


def entries(root, stage, products, old, write):
    result = []
    for x in products:
        f, name = x["family"], x["file"]
        result.append({"分P名": Path(name).stem, "分P简介": GROUPS[f][2], "文件名": name, "系列": f,
                       "批次": "v619 新编", "帧数": str(x["frames"]), "时长": v.stamp(x["frames"]),
                       "原生画幅": "416x232", "来源": "记录/逐段来源.csv#"+f, "方法": "stream_copy",
                       "SHA256": x["sha256"], "状态": "待复看，未授权上传", "上一入口": ""})
    for item in old:
        name = item["文件名"]
        path = root / shelf.OUT / "MATERIAL" / name
        target = stage / "MATERIAL" / name
        check(path.name == name and not path.is_symlink() and path.is_file(), path)
        if write:
            target.hardlink_to(path)
        check(target.samefile(path) and not target.is_symlink(), target)
        result.append(dict(item, 上一入口=str(path), 方法="hardlink"))
    check(len({x["SHA256"] for x in result}) == len(result) == len({x["文件名"].casefold() for x in result})
          and len(result) == len(GROUPS)+82, "duplicate product")
    check({x.name for x in (stage/"MATERIAL").iterdir()} == {x["文件名"] for x in result}, "media roster")
    return result


def report(old_cuts, clips, skips, products, rows):
    names = {x["identity"]: mkname(x["owner"]) for x in clips}
    for x in clips:
        x["target"] = names.get(x["canonical"], x["canonical"])
    cuts = list(old_cuts)
    for x in clips:
        if not x["alias"]:
            cuts.append(dict(id=x["target"].partition("_")[0], batch="v619", name=x["name"],
                             source_sha256=x["mp4_sha256"], first=str(x["start_frame"]), frames=str(x["frames"]),
                             dims="416x232/yuv420p", frame_sequence=x["frame_sequence"]))
    frames = sum(int(x["帧数"]) for x in rows)
    check(sum(int(x["frames"]) for x in cuts if x["batch"] != "old13") == frames, "frame accounting")
    check(len({(x["dims"], x["frames"], x["frame_sequence"]) for x in cuts}) == len(cuts), "repeated sequence")
    check(len({x["source_sha256"] for x in cuts}) == len(cuts), "repeated source")
    stats = dict(version=619, groups=len(rows), added=len(products), previous=len(rows)-len(products),
                 old13_reference_only=129, total_frames=frames, time=v.stamp(frames),
                 considered=len(clips)+len(skips), selected=len(clips), skip=dict(Counter(x["reason"] for x in skips)),
                 source_audio=dict(Counter(x["audio"] for x in clips)), added_frames=sum(x["frames"] for x in products),
                 added_segments=sum(x["cuts"] for x in products), segments=len(cuts)-129,
                 alias_count=sum(bool(x["alias"]) for x in clips), pins=PINS, products=products,
                 human_approved=False, auto_publish=False, session_timing_claimed=False, story_credit=False)
    return stats, cuts


def notes(info, rows):
    count = info["added"]
    total = info["groups"]
    extra = v.stamp(info["added_frames"])
    blurb = ["魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投", "",
             "街机版里的一个小动作，换个颜色、换次停轮，演出就可能不一样。",
             "这次把彩羽和八千代的提示、阿莉娜的登场、黑江的挑战画面，还有羽翼、光环和七色灯光整理到了一起。"
             "想看角色动作可以从开头看起，想比较机台特效可以直接跳到羽翼和灯光。",
             "", "本辑是无声画面素材，按主题分 P，保留原始画幅，不放大。循环只展示一遍。"
             "有些是单独的底图或叠加光，独立播放会很暗、很短，和游戏中合成后的画面不同。"
             "不同选项放在一起方便对照，并不是一次游玩的连续录像。",
             "", "【分P名与简介】"]
    for row in rows:
        blurb += ["", row["分P名"], row["分P简介"]]
    guide = ["# SLOT · 纯素材", "", f"先看 [新增 {count} 组](01_本次增量.m3u8)（{extra}）。"
             f"全部 [共 {total} 组](04_全部.m3u8)，{info['time']}。旧 82 组无需重看，已沿用校时后的 U202。",
             "", "只选本次新增时，打开 MATERIAL，按名称选 M120–M141。M101–M119 是前批补遗，"
             "其余是上一轮 63 组。第一辑 13 组只参与本地查重。分 P 名和介绍见 [文案](第二辑投稿文案.txt)。",
             "", "这是纯素材，不是完整剧情。全部待复看，没有发布，也未重新认证线上状态。"
             "原片不动；82 个硬链接不要原地编辑。若需回退，打开原 00_纯素材复看。",
             "", f"新增 {info['added_segments']} 段。按原画幅、长度和全部彩色帧排除完全重复，"
             "不以相似画面归并，也不判断局部重合。透明度及原始身份分别记录。逐段位置从第 0 帧起，右端不含。",
             "", "本轮选取的 22 个系列中，7 个来源已有收录，21 个暂缺位置，八千代 3 个有声来源另列，均保留原文件。"
             "收进无声视频不代表独立音效、对白、时序或剧情已完成。各项见记录目录。",
             "", "|新增|时长|段数|", "|---|---:|---:|"]
    guide += [f"|[{Path(x['file']).stem}](MATERIAL/{x['file'].replace(' ', '%20')})|{v.stamp(x['frames'])}|{x['cuts']}|"
              for x in info["products"]]
    docs = {"00_先看这里.md": guide, "第二辑投稿文案.txt": blurb}
    for name, items in (("01_本次增量", rows[:count]), ("02_此前补遗19组", rows[count:count+19]),
                        ("03_上批63组", rows[count+19:]), ("04_全部", rows)):
        docs[name+".m3u8"] = ["#EXTM3U"] + ["MATERIAL/"+x["文件名"] for x in items]
    return {k: "\n".join(lines)+"\n" for k, lines in docs.items()}


def documents(stage, data, info, write):
    docs = notes(info, data["分P名与简介"])
    docs["记录/SUMMARY.json"] = json.dumps(info, ensure_ascii=False, indent=2)+"\n"
    if write:
        for name, rows in data.items():
            v.save_rows(stage/(name+".csv"), rows)
        for name, text in docs.items():
            (stage/name).write_text(text, encoding="utf-8")
        paths = sorted(p for p in stage.rglob("*") if p.is_file())
        (stage/"SHA256SUMS.txt").write_text("".join(
            f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in paths), encoding="utf-8")
    manifest = v.read_manifest(stage/"SHA256SUMS.txt")
    wanted = {"MATERIAL/"+row["文件名"]: row["SHA256"] for row in data["分P名与简介"]}
    check(set(manifest) == set(wanted) | set(docs) | {k+".csv" for k in data}, "manifest inventory")
    check(set(manifest) | {"SHA256SUMS.txt"} ==
          {p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()}, "unexpected file")
    for rel, h in manifest.items():
        check(h == wanted.get(rel, h), rel)
        v.check(stage/rel, h)
    for name, expected in docs.items():
        check((stage/name).read_text("utf-8") == expected, name)
    for name, rows in data.items():
        check(captions.read_csv(stage/(name+".csv")) == [{k: str(y) for k, y in x.items()} for x in rows], name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root / OUT
    write = args.mode == "build"
    if write:
        check(not target.exists(), target)
    old, old_cuts, clips, skips = plan(root)
    print("gate", len(clips), Counter(x["reason"] for x in skips), flush=True)
    scans, counts = scan(clips, old_cuts)
    print("scanned", len(counts), "groups", sum(counts.values()), "frames",
          Counter(x["alias"] for x in clips), flush=True)
    if args.mode == "plan":
        return
    stage = target.with_name(".v619-"+uuid.uuid4().hex) if write else target
    if write:
        (stage/"MATERIAL").mkdir(parents=True)
        (stage/"记录").mkdir()
    result = products(stage, clips, scans, write)
    rows = entries(root, stage, result, old, write)
    info, cuts = report(old_cuts, clips, skips, result, rows)
    tables = {"分P名与简介": rows, "记录/逐段来源": clips, "记录/未重复收录与待核": skips, "记录/片段总表含旧稿": cuts}
    documents(stage, tables, info, write)
    if write:
        check(not target.exists(), target)
        stage.rename(target)
        documents(target, tables, info, False)
    print(args.mode, "PASS", v.sha(target/"SHA256SUMS.txt"), target)


if __name__ == "__main__":
    main()
