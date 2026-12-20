"""Unify the audited silent collections. No language variants, approvals or uploads."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import uuid

from . import material_supplement_v613 as v

OUT = v.OUT.parent / "00_纯素材复看_v614_20261220"
PIN = "8B712A8405389867BF8EC73D26411CA7D103E776EF91E370952B75B7C30AF7A8"
# Collection identifiers, not row numbers, select these source plans. Historical
# MP4s stay excluded: only validated original sources can be used again.
SETS = {
    "ac5001_flying_combination_components_416_v1":
        ("飞行、花瓣与合体背景", "把飞行画面拆开看，角色、花瓣和属性图案各自是一层。"),
    "ac4921_character_action_components_v1":
        ("对白时的三组角色动作", "同一套服装的三种反应。先看动作，再看各自停留的表情。"),
    "ac2201_kuroe_nerae_gameplay_layers_v1":
        ("黑江瞄准【普通演出与文字】", "黑江的普通瞄准演出与文字提示。只看普通版，不含强化版。"),
    "ac905x_uwanose_backdrop_impact_416_v1":
        ("追加奖励的底图与冲击", "把追加奖励时的背景和连打时闪过的冲击分别放一遍。"),
    "ac0916_text_in_add_components_416x120_v1":
        ("机会、追加与胜利【文字入场】", "四种提示字刚出现时的闪光，按原图层宽度保留。"),
    "ac0916_text_effect_components_160x120_v1":
        ("机会、追加与胜利【文字停留】", "同样四套提示字，换成停留时反复播放的小画面。"),
    "ac4921_result_frame_components_v1":
        ("五种对话结果框", "默认、红、绿、蓝和烟花纹样，分别展示出现与停留。"),
    "ac7211_portrait_standby_component_192x320_v1":
        ("副屏角色待机【竖屏】", "副屏上独立播放的一小段竖幅待机，保留原始比例。"),
    "ac5102_gyakuosi_indicator_144x56_v1":
        ("逆押方向提示", "平时贴在画面上的小提示。原素材本身几乎不动。"),
    "ac905x_uwanose_g_plus_counter_144_v1":
        ("追加奖励【G 与加号】", "计数旁的 G 和加号是单独的图层，这里各放一遍。"),
    "ac905x_uwanose_total_counter_128_v1":
        ("追加奖励【总计】", "单独看总计字样，和前一组的计数符号配套。"),
}


def eligible(m):
    sig = m["video_signature"]
    v.require(m["collection"] in SETS and m["technical_qa_status"] == "passed"
              and m["visual_only_output"] and m["direct_stream_copy"]
              and not m["embedded_audio_dropped"] and not m["errors"]
              and m["audible_status"] == "not_applicable" and not m["unknown_audio_count"]
              and not m["role_voice_audio_count"] and not m["non_dialogue_audio_count"], "not silent")
    v.require(0 < sig["width"] <= 416 and 0 < sig["height"] <= 320, "size outside recovered sets")
    v.require([s["order"] for s in m["sources"]] == list(range(1, len(m["sources"])+1)), "order")
    return sig["width"], sig["height"]


def direct(p, x):
    dims = tuple(map(int, x["原生画幅"].split("x")))
    v.check(p, x["SHA256"])
    streams = json.loads(v.run("ffprobe", "-v", "error", "-show_entries",
                               "stream=codec_type,codec_name,width,height,nb_frames,r_frame_rate",
                               "-of", "json", p))["streams"]
    track = streams[0]
    types = [s["codec_type"] for s in streams]
    v.require(track["codec_name"] == "h264" and track["r_frame_rate"] == "30/1"
              and (track["width"], track["height"]) == dims, p)
    if x["编号"] in ("M021", "M034"):
        v.require(types in (["video", "audio"], ["video", "audio", "data"]), p)
        # Bound memory for the old 8-minute AAC track: check every sample block.
        result = v.run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", p,
                       "-map", "0:a:0", "-af", "astats=metadata=1:reset=1,"
                       "ametadata=mode=print:key=lavfi.astats.Overall.Peak_level:file=-", "-f", "null", "-")
        values = [line.split(b"=")[1] for line in result.splitlines() if b"Peak_level=" in line]
        v.require(len(values) >= int(track["nb_frames"]) and set(values) == {b"-inf"}, "audible AAC")
    else:
        v.require(types == ["video"], "unexpected streams")
    return int(track["nb_frames"])


def prepare(root):
    folder = root / v.OUT
    v.check(folder / "SHA256SUMS.txt", PIN)
    data = json.loads((folder / "记录/MANIFEST.json").read_bytes())
    prev = v.previous(root)
    v.verify_tree(folder, data, prev)
    read, _, skip = v.tables(root)
    proof = json.loads((root / v.PINS[612][0] / "记录/核对回执.json").read_bytes())["原始证据"]
    present = {x["mp4_sha256"] for x in data["sources"]}
    events = {x["mp4_sha256"]: x["events"] for x in read(493, "SOURCES") if "ac2201_001" in x["events"].split("|")}
    picks, ledger = {}, []
    for old in read(612, "记录/停用包装_31项仅索引"):
        p = Path(old["本地原文件"]).with_name("material_collection_manifest.json")
        m = json.loads(v.check(p, proof[str(p)]).read_bytes())
        key = m["collection"]
        sig = m["video_signature"]
        sources = m["sources"]
        covered = sum(x["source_sha256"] in present for x in sources)
        missing = [x["official_name"] for x in sources if x["source_sha256"] not in present]
        if key in SETS:
            eligible(m)
            v.require(not covered and key not in picks and old["系列"] not in v.EXCLUDED, key)
            v.require(all(x["source_sha256"] not in skip for x in sources), "covered by previous material")
            if key == "ac2201_kuroe_nerae_gameplay_layers_v1":
                v.require(all(x["source_sha256"] in events for x in sources), "not a normal ac2201 cue")
            picks[key] = (old, p, m)
            why = "仅复用逐段复验的来源，旧成片仍停用"
            missing = []
        elif sig["width"] == 512:
            why = "512 低优先，保留索引"
        elif not missing:
            why = "已在 v613 覆盖，不恢复旧版"
        elif covered:
            why = "v613 部分覆盖，跨系列一层需另核"
        elif old["系列"] == "ac7211":
            why = "非机台标题，原创新增范围待核"
        elif old["系列"] == "ac1103":
            why = "外送修行暂缓"
        elif old["系列"] in ("ac0914", "ac2201"):
            why = "音频归属或非零声轨待核"
        else:
            raise ValueError(f"unclassified {key}")
        ledger.append(dict(原题=old["标题"], 旧包装="INDEX_ONLY", 处理=why, 源数=len(sources),
                           v613已对照=covered, 本次恢复=len(sources) if key in SETS else 0,
                           剩余来源="|".join(missing), 证据=str(p), 清单SHA256=proof[str(p)]))
    v.require(set(picks) == set(SETS) and len(ledger) == 31, "coverage")
    return data, prev, picks, ledger


def part_from_manifest(x, size):
    p = Path(x["path"])
    count = round(int(x["duration_ms"]) * 30 / 1000)
    scan = v.probe(p, count, x["source_sha256"], size, None)
    v.require(scan["source_audio"] == "absent", p)
    return scan


def restore(index, entry, stage, mode):
    old, proof, m = entry
    key, family = m["collection"], old["系列"]
    size = eligible(m)
    title, note = SETS[key]
    filename = f"M{109+index}_{title}_{family}.mp4"
    items, scans, cursor = [], {}, 0
    for part in m["sources"]:
        src = part_from_manifest(part, size)
        digest = src["sha256"]
        end = cursor + len(src["images"])
        items.append(dict(file=filename, name=part["official_name"], path=part["path"], identity=digest,
                          frames=end-cursor, start_frame=cursor, end_exclusive=end, frame_sequence=src["frame_sequence"],
                          payload_sequence=src["payload_sequence"], source_manifest=str(proof),
                          collection=key, width=size[0], height=size[1]))
        cursor = end
        scans[digest] = src
    extra = {s["extra"] for s in scans.values()}
    v.require(len(extra) == 1 and len(scans) == len(items), key)
    path = stage / "MATERIAL" / filename
    # Single unmodified source can be served directly, never link a superseded collection.
    single = len(items) == 1
    if mode == "build":
        if single:
            path.hardlink_to(items[0]["path"])
        else:
            v.remux(path, items)
    if mode != "plan":
        if single:
            v.require(path.samefile(items[0]["path"]), path)
        out = v.probe(path, cursor, None, size, extra.pop())
        v.verify_cuts(out, items, scans)
        digest = out["sha256"]
    else:
        digest = ""
    return record(filename, family, note, cursor, digest, "v614 旧来源复核", size,
                  "hardlink" if single else "remux", items[0]["path"] if single else "见逐段复核表"), items


def record(name, family, note, frames, digest, batch, dims, method, source):
    v.require_schedulable(family)
    v.require(not any(s in name.lower() for s in ("__none", "__ja", "__zh", "story"))
              and family not in v.EXCLUDED
              and Path(name).name == name and name.endswith(".mp4"), name)
    return dict(分P名=Path(name).stem, 分P简介=note, 文件名=name, 系列=family, 批次=batch, 帧数=frames,
                时长=v.stamp(frames), 原生画幅=f"{dims[0]}x{dims[1]}", 来源=source, 方法=method,
                SHA256=digest, 状态="待复看，未授权上传")


def links(root, data, prev):
    existing = []
    for x in data["inventory"]:
        name = x["file"]
        existing.append(record(name, x["family"], v.NOTES[x["family"]], x["frames"], x["sha256"],
                               "v613 新编", (416, 232), "hardlink", str(root / v.OUT / "MATERIAL" / name)))
    with ThreadPoolExecutor(4) as pool:
        counts = list(pool.map(lambda x: direct(Path(x["此处路径"]), x), prev))
    for x, count in zip(prev, counts, strict=True):
        existing.append(record(x["子文件名"], x["系列"], x["分P简介"], count, x["SHA256"],
                               "v612 上批", x["原生画幅"].split("x"), "hardlink", x["此处路径"]))
    return existing


def validate(files, restored, stage):
    v.require(len(files) == len({x["文件名"].casefold() for x in files}) == 82, "filename collision")
    v.require(len({x["SHA256"] for x in files}) == 82, "repeated video")
    paths = {p.name for p in (stage / "MATERIAL").iterdir()}
    v.require(paths == {x["文件名"] for x in files}, "missing or extra video")
    for x in files:
        p = stage / "MATERIAL" / x["文件名"]
        if x["方法"] == "hardlink":
            v.require(p.samefile(x["来源"]), p)
        v.check(p, x["SHA256"])
    for x in restored:
        v.check(Path(x["path"]), x["identity"])


def report(files, ledger):
    return dict(schema="pure-material/v614", human_approved=False, auto_publish=False, b_site_uploaded=False,
                prior_receipts=[v.PINS[612][1], PIN], frames=sum(x["帧数"] for x in files),
                supplement_frames=sum(x["帧数"] for x in files[:19]), by_batch=dict(Counter(x["批次"] for x in files)),
                storage=dict(Counter(x["方法"] for x in files)), legacy=dict(Counter(x["处理"] for x in ledger)),
                legacy_rows=len(ledger), recovered_source_count=sum(x["本次恢复"] for x in ledger),
                prior_checks="v612 inventory hashes, ffprobe and AAC silence; v613 package hashes",
                supplement_checks="source file, grid, packet and frame identity; aliases are physical hardlinks",
                records=files)


def output(stage, files, restored, ledger, result):
    meta = stage / "记录"
    meta.mkdir()
    v.save_rows(stage / "分P名与简介.csv", files)
    v.save_rows(meta / "旧包装31项去向.csv", ledger)
    v.save_rows(meta / "逐段复核表.csv", restored)
    (meta / "SUMMARY.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", "utf-8")
    playlists = {"01_本轮19组": files[:19], "02_上批63组": files[19:], "03_全82组": files}
    for name, selected in playlists.items():
        paths = ["MATERIAL/" + x["文件名"] for x in selected]
        (stage / (name + ".m3u8")).write_text("#EXTM3U\n" + "\n".join(paths) + "\n", "utf-8")
    msg = ["【标题】", "魔法纪录 街机版 动画整合 纯素材 补遗｜变身、瞄准与机台演出", "", "【简介】",
           "八位魔法少女变身之后，会摆出什么样的姿势？从彩羽到小圆，这次把变身、定格和停留时的小动作放在了一起。"
           "上次整理时漏掉的菲莉希亚变身，也补回来了。", "",
           "想看角色演出，可以从变身、瞄准、灯花与瀑布看起。喜欢研究机台细节的，可以留意放映机、对话框和逆押提示。"
           "就连追加奖励旁边那个小小的加号，也有自己的一段动画。", "",
           "本辑按主题整理日版 SLOT 的独立画面素材，全程无声，保留原始尺寸。完全相同的循环只收一遍。"
           "有的图层需要叠在其他画面上，单看会很暗或几乎不动；这里保留它们单独播放时的样子。"
           "分 P 方便对照，并非游戏里的连续剧情。", "",
           "纯素材第一辑：BV1Qf3R66EW4", "原声中文字幕演出：BV13bKN6nEsd", "", "【本轮 19 个分P】"]
    for entry in files[:19]:
        msg += ["", entry["分P名"], entry["分P简介"]]
    (stage / "本轮19组投稿文案.txt").write_text("\n".join(msg) + "\n", "utf-8")
    index = ["# SLOT · 纯素材复看", "",
             f"先看 [本轮 19 组](01_本轮19组.m3u8)（{v.stamp(result['supplement_frames'])}），"
             f"再看 [上批 63 组](02_上批63组.m3u8)。[全部 82 组](03_全82组.m3u8) 合计 {v.stamp(result['frames'])}。",
             "", "[全部文件](MATERIAL/) · [分P名和简介](分P名与简介.csv) · [本轮投稿文案](本轮19组投稿文案.txt)", "",
             "先复看再决定投稿。M101–108 为重编的 416 素材；M109–119 按旧来源重新核对，非新增剧情。"
             "上批 M021、M034、U 系列沿用原片，未生成重复副本。编号仅供检索，不是平台分 P。"
             "同盘硬链接别原地编辑，需修改时请另存。无字、日字、中文字的剧情版不在此处。", "",
             "- M101 01:33.967–01:45.300：补回菲莉希亚变身。M102 增补 51 段。"
             "M105、M106 共用的 5 段停留只放一遍。M107 的暗转保留两个透明度来源。",
             "- M111 只含普通瞄准，包含在 ac2201_001 实际有引用的两段跨系列提示。强化版的非零声轨另核。"
             "小画幅的提示和计数仍按原尺寸单独收录。",
             "- 未恢复旧三语包装。旧索引另有 10 组 512 画幅暂缓，未认定来源的演出、音频疑点及外送修行继续搁置。"
             "不以素材证明一条完整剧情或全游戏已收齐。", "",
             "[旧 31 项去向](记录/旧包装31项去向.csv) · [M109–119 来源](记录/逐段复核表.csv) · "
             "[M101–108 来源](../01_纯素材增量_v613_20261220/记录/逐段来源与区间.csv) · "
             "[上批来源](../../B站重投准备_v612_20261217/记录/纯素材来源对照_1220项.csv)", "",
             "回退：重新打开原 v612 或 v613；两处原入口均未覆盖。", "",
             "|本轮分 P|时长|尺寸|", "|---|---:|---|"]
    for e in files[:19]:
        index.append(f"|[{e['分P名']}](MATERIAL/{e['文件名'].replace(' ', '%20')})|{e['时长']}|{e['原生画幅']}|")
    (stage / "00_先看这里.md").write_text("\n".join(index) + "\n", "utf-8")
    sums = [f"{v.sha(p)}  {p.relative_to(stage).as_posix()}" for p in sorted(stage.rglob("*")) if p.is_file()]
    (stage / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", "utf-8")


def readback(folder, data, restored, ledger):
    expected = v.read_manifest(folder / "SHA256SUMS.txt")
    v.require(set(expected) | {"SHA256SUMS.txt"} ==
              {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}, "file list")
    for name, h in expected.items():
        v.check(folder / name, h)
    observed = json.loads((folder / "记录/SUMMARY.json").read_bytes())
    v.require(observed == data, "summary mismatch")
    for name, items in (("分P名与简介", data["records"]), ("记录/旧包装31项去向", ledger), ("记录/逐段复核表", restored)):
        with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as s:
            v.require(list(csv.DictReader(s)) == [{k: str(val) for k, val in row.items()} for row in items], name)
    for name, batch in (("01_本轮19组", data["records"][:19]), ("02_上批63组", data["records"][19:]),
                        ("03_全82组", data["records"])):
        actual = (folder / (name + ".m3u8")).read_text("utf-8").splitlines()
        v.require(actual == ["#EXTM3U"] + ["MATERIAL/" + x["文件名"] for x in batch], name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    end = root / OUT
    build = args.mode == "build"
    stage = end.with_name(".v614-" + uuid.uuid4().hex) if build else end
    if build:
        v.require(not end.exists() and end.parent.is_dir(), end)
    data, prev, picks, ledger = prepare(root)
    existing = links(root, data, prev)
    if build:
        (stage / "MATERIAL").mkdir(parents=True)
        for x in existing:
            (stage / "MATERIAL" / x["文件名"]).hardlink_to(x["来源"])
    revived, sources = [], []
    for i, key in enumerate(SETS):
        item, parts = restore(i, picks[key], stage, args.mode)
        sources.extend(parts)
        revived.append(item)
    keys = [x["frame_sequence"] for x in data["sources"] if not x["alias"]] + [x["frame_sequence"] for x in sources]
    v.require(len(keys) == len(set(keys)) == 318, "extra sequence repeated")
    files = existing[:8] + revived + existing[8:]
    summary = report(files, ledger)
    print(summary["by_batch"], summary["storage"], v.stamp(summary["supplement_frames"]), v.stamp(summary["frames"]))
    if args.mode == "plan":
        return
    validate(files, sources, stage)
    if build:
        output(stage, files, sources, ledger, summary)
    readback(stage, summary, sources, ledger)
    if build:
        v.require(not end.exists(), end)
        stage.rename(end)
        readback(end, summary, sources, ledger)
    print(args.mode, "PASS", v.sha(end / "SHA256SUMS.txt"), end)


if __name__ == "__main__":
    main()
