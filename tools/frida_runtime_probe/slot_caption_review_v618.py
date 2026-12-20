"""Reconcile local, previously delivered Slot videos with the Japanese listening sheets.

Use the 416 originals only. Leave pre-existing media and human decisions unchanged.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import tempfile
import uuid

from . import build_zh_longform_delivery as film
from . import material_supplement_v613 as fixed
from .numbered_story_policy import require_schedulable

check = fixed.require
OUT = Path("manual_review_native416_authoritative_longforms/00_SLOT原创长片复看")
PINS = {
    480: ("native416_first_watch_pages_v480_20261216", "B04CD155258C8BFCA87F8852205F2DA257F91BCE168A9DE667E5B8CE4DB54B6B"),
    481: ("native416_first_watch_burns_v481_20261216", "D913DAEE5CB8F1C2C375C6DBE8C586173502D8C2F65570A0B5B499234A52CF15"),
    483: ("native416_review_inventory_v483_20261216", "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52"),
    545: ("native416_review_voice_dwell_v545_20261216", "88262BFFAFE4D923233605F2EBDB5933141F137E4BFF9538BA733283BF7932DD"),
    550: ("native416_review_dialogue_trial_v550_20261216", "B97BFAA89E42934159CD6FB19BD1356EB372710F6F362AB79182CFF577E11E4E"),
    551: ("native416_review_audio_replay_v551_20261216", "2E9A9E810BDA1A46913E68C236EC3D470EE8D7F96741E89E60F3793076A6F451"),
    604: ("native416_contiguous_plans_v604_20261217", "A1771D3B42D8FBD29D201C56F69F5B5EA54EE1A36C3F96B438644E9DCEA58A05"),
    610: fixed.PINS[610],
    611: ("B站_Slot原创中文长片_v611_20261217", "F7A91C8D0C11BA3DCCAD9EA206A50961C09EC7750211B9EEBA4AD4D4E7DAE4A9"),
    612: fixed.PINS[612],
}
# Exact delivery scope, review key, expected JP pages and changed pages. No suffix inference.
SCOPE = {
    4: ("ac0908", 12, 1),
    7: ("ac7206", 14, 7),
    8: ("ac7210", 4, 0),
    22: ("ac0911", 12, 4),
    40: ("ac0914", 42, 19),
    37: ("ac5004", 6, 6),
    38: ("ac5001_ac5101", 1, 0),
    41: ("ac0906_ac0912", 66, 0),
}
EDITIONS = {"zh": "ZH", "ja": "JP", "none": "NONE"}
REVIEW = {4: "01:02.000 报分起点", 7: "00:04.033–00:31.167 共七处句尾",
          8: "00:40.167 两人同时出声，保留两行", 22: "00:27.267、01:47.900、01:52.400、02:03.600",
          40: "00:06.700 起，连读与换页", 37: "六次报幕停留", 38: "仅一句对白，非全程有声",
          41: "轮盘分支，部分灰底"}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as s:
        return list(csv.DictReader(s))


class Sources:
    def __init__(self, root, pins=PINS):
        self.root = root
        self.folders = {k: root / name for k, (name, _) in pins.items()}
        self.indices = {k: fixed.read_manifest(fixed.check(self.folders[k] / "SHA256SUMS.txt", digest))
                        for k, (_, digest) in pins.items()}
        self.tables = {}

    def path(self, version, name):
        return fixed.check(self.folders[version] / name, self.indices[version][name])

    def rows(self, version, table):
        if (version, table) not in self.tables:
            self.tables[version, table] = read_csv(self.path(version, table + ".csv"))
        return self.tables[version, table]

    def doc(self, version, name):
        return json.loads(self.path(version, name + ".json").read_bytes())

    def desk(self):
        meta = self.doc(610, "SUMMARY")
        desk = Path(meta["main"]) / "02_全部40个版本.csv"
        return read_csv(fixed.check(desk, meta["folder_indexes"][str(desk)]))


def one(entries, **filters):
    matches = [row for row in entries if all(str(row[k]) == str(v) for k, v in filters.items())]
    check(len(matches) == 1, (filters, len(matches)))
    return matches[0]


def check_family(key, name, statuses):
    check(key in SCOPE and SCOPE[key][0] == name, f"not in original scope: {name}")
    for f in name.split("_"):
        require_schedulable(f)
        check(statuses[f] == "MAIN_REVIEW" and f not in fixed.EXCLUDED, f"held: {f}")


def pages(src, k, lang):
    rows = [x for x in src.rows(480, "PAGES") if x["group"] == str(k) and x["edition"] == lang]
    check([int(x["page"]) for x in rows] == list(range(1, SCOPE[k][1]+1)), (k, lang))
    return [[int(x["first"]), int(x["end"]), x["text"]] for x in rows]


def check_track(key, prev, trial, zh, frames):
    _, count, expected = SCOPE[key]
    check(len(prev) == len(trial) == len(zh) == count, "page count drift")
    edits = []
    for pos, (before, now, paired) in enumerate(zip(prev, trial, zh, strict=True), 1):
        a, b, text = now
        check(0 <= a < b <= frames and text.strip() and paired[2].strip(), "blank or outside")
        check(now[:2] == paired[:2], "JA/ZH window drift")
        if key == 7:
            check(before[:2] == now[:2], "text-only fix retimed")
        else:
            check(before[2] == text, "unexpected text change")
        if before != now:
            edits.append(pos)
    check(len(edits) == expected, "edit count")
    return edits


def japanese(src, z, old):
    k = z["key"]
    if k == 7:
        info = src.rows(610, "CAPTIONS_07")
        trial = [[int(x["first"]), int(x["end"]), x["ja"]] for x in info]
        for i, (row, voice, line) in enumerate(zip(info, z["source"]["voice"], old, strict=True), 1):
            check(row["voice_sha256"] == voice["digest"] and row["request"] == voice["request"] and
                  row["old_ja"] == line[2] and row["zh"] == z["track"][i-1][2] and
                  int(row["page"]) == i and row["timing_changed"] == "False", "speaker binding")
        # v610 SRT rounds to nearest ms. Use exact frames from the listening sheet.
        check(src.path(610, "07_ac7206.ja.srt").read_bytes() == film.review.srt(trial), "draft drift")
        return trial, "v610 CAPTIONS_07"
    if not SCOPE[k][2]:
        return old, "v480 original"
    link = one(src.rows(550, "BINDINGS"), group=k, edition="ja")
    path = src.path(550, link["srt"])
    check(link["none_sha256"] == z["master_sha256"] and Path(z["master"]).samefile(link["use_with_none"])
          and link["sha256"] == fixed.sha(path) and int(link["checked_frames"]) == z["meta"]["frames"],
          "trial has a different master")
    trial = [[film.frame(x["start_ms"]), film.frame(x["end_ms"]), x["text"]] for x in film.sr.parse_srt(path)]
    delta = [x for x in src.rows(550, "CHANGES") if int(x["group"]) == k]
    revised = [list(row) for row in old]
    for x in delta:
        i = int(x["page"]) - 1
        check(revised[i][:2] == [int(x["previous_first"]), int(x["previous_end"])]
              and x["word_change"] == x["audio_change"] == "False", "timing source")
        revised[i][:2] = int(x["first"]), int(x["end"])
    check(revised == trial and len(delta) == SCOPE[k][2], "dwell mismatch")
    return trial, "v550 " + link["srt"]


def original(src, desk, z, lang):
    k = z["key"]
    v = one(src.rows(483, "GROUPS_BY_EDITION"), group=k, edition=lang)
    ref = one(src.rows(545 if k in (4, 22) else 551, "FILES"), group=k, edition=lang)
    shown = one(desk, 组号=f"{k:02}", 版本=EDITIONS[lang])
    check(v["status"] == "FIRST_WATCH" and v["sha256"] == ref["sha256"] == shown["SHA256"]
          and ref["aac"] == z["audio_sha256"] and int(v["frames"]) == z["meta"]["frames"], "old edition")
    path = fixed.check(Path(v["path"]), v["sha256"])
    check(path.samefile(shown["路径"]) and path.samefile(shown["来源"]), "source changed")
    if lang != "ja":
        option = "master" if lang == "none" else "original"
        check(path.samefile(z[option]) and z[option + "_sha256"] == v["sha256"], option)
    return path, v["sha256"]


def plan(root):
    src = Sources(root)
    desk = src.desk()
    statuses = {x["family"]: x["status"] for x in src.rows(610, "FAMILY_SCOPE")}
    html = src.path(610, "00_打开复看.html").read_text("utf-8")
    index = json.loads(html.split('<script id="index" type="application/json">')[1].split("</script>")[0])
    candidates = src.doc(611, "计划")["programmes"]
    results = []
    for seq, k in enumerate(SCOPE, 1):
        z = one(candidates, key=k)
        f = z["family"]
        check_family(k, f, statuses)
        info = one(index, group=f"{k:02}")
        main = one(src.rows(483, "FIRST_WATCH"), group=k)
        check(main["audio_profile"] == "no_bgm" and main["automatic_qa"] == "PASSED"
              and "_".join(info["families"]) == f and int(info["frames"]) == z["meta"]["frames"]
              and (z["meta"]["width"], z["meta"]["height"]) == (416, 232), "outside no-BGM")
        fixed.check(Path(main["evidence_path"]), main["evidence_sha256"])
        prev = {l: original(src, desk, z, l) for l in EDITIONS}
        zh = one(src.rows(612, "中文10P_新旧对照与简介"), 顺序=f"{seq:02}", 编号=f)
        zh_file = src.path(612, "01_中文重投_10P/" + zh["本次文件名"])
        check(zh_file == Path(zh["本次路径"]) and zh_file.samefile(src.path(611, "MP4/" + z["filename"])),
              "ZH handoff")
        proof = src.doc(611, "记录/帧核验/" + f)
        check(proof["sha256"] == zh["SHA256"] == fixed.sha(zh_file) and proof["audio"] == z["audio_sha256"]
              and proof["frames"] == z["meta"]["frames"], "ZH proof")
        old_ja = pages(src, k, "ja")
        check(pages(src, k, "zh") == z["prev"], "old ZH")
        trial, reference = japanese(src, z, old_ja)
        check(info["tracks"].get("ja", old_ja) == trial and info["tracks"].get("zh", z["prev"]) == z["track"],
              "desk track")
        changes = check_track(k, old_ja, trial, z["track"], z["meta"]["frames"])
        check(changes == z["changes"], "wrong set of changed pages")
        burn = one(src.rows(481, "TRACKS"), group=k, edition="ja")
        check(int(burn["pages"]) == len(old_ja) and int(burn["frames"]) == z["meta"]["frames"]
              and (changes or int(burn["weak"]) == 0), "old JA unverified")
        ja = dict(z, original=str(prev["ja"][0]), original_sha256=prev["ja"][1], prev=old_ja,
                  track=trial, source={"old_burn": burn}, filename=z["filename"].replace("__zh", "__ja"))
        check(ja["mode"] == ("reburn" if changes else "hardlink"), "inconsistent entry")
        for path in [prev["none"][0], prev["ja"][0], zh_file]:
            check(film.probe(path) == z["meta"] and film.audio_hash(path) == z["audio_sha256"], path)
        results.append(dict(seq=seq, ja=ja, zh=z, zh_path=zh_file, zh_hash=zh["SHA256"], title=zh["建议分P名"],
                            intro=zh["分P简介"], owner=zh["用户状态"], kind=main["content_type"],
                            reference=reference, qa=proof, old_ja=prev["ja"][0], group=main["review_group_id"]))
    check(sum(p["ja"]["meta"]["frames"] for p in results) == 58448, "programme drift")
    return results


def name_of(z, lang):
    name = z["filename"].replace("__zh.mp4", "__" + lang + ".mp4")
    check(lang in EDITIONS and name.endswith("__" + lang + ".mp4") and
          Path(name).name == name and not any(c in name for c in "/\\:\r\n"), name)
    return name


def locations(p):
    z = p["zh"]
    return {lang: Path(subdir) / p["kind"] / name_of(z, lang) for lang, subdir in EDITIONS.items()}


def build_movie(p, stage, tmp, styles, fonts, mode):
    ja, zh = p["ja"], p["zh"]
    paths = locations(p)
    for lang in EDITIONS:
        path = stage / paths[lang]
        if mode == "build":
            path.parent.mkdir(parents=True, exist_ok=True)
        if lang == "ja":
            continue
        old, digest = (p["zh_path"], p["zh_hash"]) if lang == "zh" else (Path(zh["master"]), zh["master_sha256"])
        if mode == "build":
            path.hardlink_to(old)
        check(path.samefile(old) and fixed.sha(path) == digest, f"not original {path}")
    path = stage / paths["ja"]
    vf = film.caption_spec(ja, tmp, styles, fonts)
    srt = stage / "记录" / "日字" / (ja["family"] + ".srt")
    if mode == "build":
        srt.write_bytes((tmp / "probe.srt").read_bytes())
        film.render(ja, path, tmp, vf)
    check(srt.read_bytes() == (tmp / "probe.srt").read_bytes(), "SRT drift")
    qa = film.test_video(ja, path, tmp, vf)
    check(qa["audio"] == p["qa"]["audio"] and qa["frames"] == p["qa"]["frames"], "mixed editions")
    check(qa["filename"] == path.name and (ja["mode"] == "hardlink") == path.samefile(ja["original"]), path)
    if ja["mode"] == "reburn":
        check(qa["active"] == p["qa"]["active"] and qa["concurrent"] == p["qa"]["concurrent"],
              "visible JA/ZH clocks differ")
    return qa


def documents(root, products, proof, resources):
    inventory, changes, pairs, content = [], [], [], []
    for p, qa in zip(products, proof, strict=True):
        z, ja = p["zh"], p["ja"]
        k, f = ja["key"], ja["family"]
        paths = locations(p)
        n = z["meta"]["frames"]
        index = f"{p['seq']:02}"
        title = p["title"].removesuffix(" 中文版")
        hashes = {"none": z["master_sha256"], "zh": p["zh_hash"], "ja": qa["sha256"]}
        sources = {"none": z["master"], "zh": str(p["zh_path"]), "ja": ja["original"]}
        for lang, path in paths.items():
            label = {"none": "", "ja": "__ja", "zh": " 中文版"}[lang]
            target = {"none": "BV1rUKN6iEcj", "ja": "BV1zQKN6eEC6", "zh": "BV13bKN6nEsd"}[lang]
            revised = lang == "ja" and ja["mode"] == "reburn"
            inventory.append(dict(序号=index, 复看组=p["group"], 系列=f, 类型=p["kind"], 版本=lang,
                                  标题=title+label, 简介=p["intro"], 目标BV参考=target, 目录=str(root/OUT/path.parent),
                                  文件名=path.name, SHA256=hashes[lang], 帧数=n, 时长=fixed.stamp(n), 尺寸="416x232",
                                  fps=30, 音频="AAC 48kHz stereo", 音频SHA256=z["audio_sha256"], 字幕页数=0 if lang=="none" else len(ja["track"]),
                                  处理="日字从无字版重制，原声直拷" if revised else "硬链接",
                                  上一版本=sources[lang], 旧版本SHA256=ja["original_sha256"] if lang=="ja" else hashes[lang],
                                  无字底片=z["master"], 底片SHA256=z["master_sha256"], 复看重点=REVIEW[k],
                                  自动核验="通过", 人工记录=p["owner"] if lang=="zh" else "待复看，未获新版批准",
                                  建议动作="复看后由本人决定重投或替换，勿按旧P号覆盖", 自动投稿="否"))
        for i, (old, new, cn) in enumerate(zip(ja["prev"], ja["track"], z["track"], strict=True), 1):
            pairs.append(dict(序号=index, 系列=f, 页=i, 起帧=new[0], 止帧不含=new[1], 日文=new[2], 中文=cn[2],
                              修订依据=p["reference"], 日字SHA256=qa["sha256"], 中文SHA256=p["zh_hash"]))
            if old != new:
                changes.append(dict(序号=index, 系列=f, 页=i, 原起帧=old[0], 原止帧不含=old[1],
                                    起帧=new[0], 止帧不含=new[1], 原句=old[2], 修订句=new[2], 修订依据=p["reference"]))
        content.append(dict(key=k, family=f, review_group=p["group"], seq=index, kind=p["kind"], title=title,
                            files={l: path.as_posix() for l, path in paths.items()}, sha256=hashes,
                            technical_qa="PASS", audio_profile="no_bgm", native=z["meta"], aac_sha256=z["audio_sha256"],
                            ja_check=qa, zh_check=p["qa"], ja_source=p["reference"], changed_ja_pages=ja["changes"],
                            audience_exhaustion_claim=False, upload=False, ja_approved=False, zh_receipt=p["owner"]))
    check(len(inventory) == len({row["SHA256"] for row in inventory}) == 24, "not 24 unique files")
    check(len(pairs) == 157 and len(changes) == 37, "unexpected pages")
    summary = dict(schema="slot_no_bgm_caption_reconciliation/v618", groups=len(content),
                   languages=list(EDITIONS), files=len(inventory), hardlinks=sum(x["处理"]=="硬链接" for x in inventory),
                   paired_pages=len(pairs), corrected_pages=len(changes), corrected_text=sum(x["原句"]!=x["修订句"] for x in changes),
                   group_frames=sum(item["native"]["frames"] for item in content),
                   report="Caption corrections only. No added outcome, claim of TV provenance, official timing or new approval.",
                   upstream=PINS, style_inputs=resources, programmes=content)
    return summary, inventory, changes, pairs


def write_docs(stage, docs):
    summary, inventory, changes, pairs = docs
    (stage / "记录/MANIFEST.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8")
    fixed.save_rows(stage / "版本与上传建议.csv", inventory)
    fixed.save_rows(stage / "记录/日字改动.csv", changes)
    fixed.save_rows(stage / "记录/双语逐页对照.csv", pairs)
    guide = ["# SLOT · 416 原创演出长片复看", "",
             "8 组、每组三版，按组约 32:28。只做了 5 份日字修订，没有新增剧情组。"
             "中文与无字版未改；日字 03、07、08 也沿用已核实文件。", "",
             "[只看日字修订 5 组](01_日字修订5组.m3u8) · [中文](02_中文8组.m3u8) · "
             "[日字](03_日字8组.m3u8) · [无字幕](04_无字8组.m3u8) · [纯素材另看](../00_纯素材复看/00_先看这里.md)", "",
             "优先听 02 阿莉娜：26.600–31.167 秒是否保留了较长的最后半句。"
             "日字 01、04、05、06 只校时，不改文本。03 的两声惊呼有 24 帧同时出声，保留两人字幕。"
             "字幕是听校稿，不是官方字幕。所有页面以帧号为准，结束帧不含。", "",
             "|组|内容|时长|修订页|中文|日字|无字幕|复看位置|", "|---|---|---:|---:|---|---|---|---|"]
    for row in summary["programmes"]:
        links = "|".join(f"[打开]({p.replace(' ', '%20')})" for p in row["files"].values())
        guide.append(f"|{row['seq']}|{row['title']}|{fixed.stamp(row['native']['frames'])}|"
                     f"{len(row['changed_ja_pages'])}|{links}|{REVIEW[row['key']]}|")
    guide += ["", "## 上传指南", "",
              "各语言下按 story（01–04）与 gameplay_effect（05–08）平铺。"
              "如重投可按 01–08 排序。不要把日字、无字、中文混投到一条字幕轨。"
              "表内 BV 仅供认轨，不代表建议直接覆盖旧稿；由本人决定重投或替换。核验通过不等于已验收。", "",
              "[每版分P名、简介、路径、旧版、哈希与状态](版本与上传建议.csv) · [日字修订](记录/日字改动.csv) · "
              "[双语对照](记录/双语逐页对照.csv) · [核验记录](记录/MANIFEST.json)", "",
              "no-BGM：有意排除 BGM，保留已验证的对白与音效。内容为既有机型演出合集，不保证每个镜头都是新画面，"
              "也不宣称原生单局或所有分支已穷尽。未放入 TV 剪辑、编号 STORY、SP、ac0931、P16–18、"
              "暂缓项、时序未闭合、新混音试案、无字待分类或 512 版本。", "",
              "本页只指向同一批内容。硬链接勿原地编辑。回退请直接打开原 v610 日字与 v612 中文入口，旧文件未覆盖。"]
    (stage / "00_先看这里.md").write_text("\n".join(guide) + "\n", "utf-8")
    for title, lines in playlists(summary).items():
        (stage / title).write_text("\n".join(lines)+"\n", "utf-8")
    names = sorted(f for f in stage.rglob("*") if f.is_file())
    (stage / "SHA256SUMS.txt").write_text("".join(f"{fixed.sha(p)}  {p.relative_to(stage).as_posix()}\n"
                                                 for p in names), "utf-8")


def playlists(summary):
    out = {}
    for name, lang, revised in (("01_日字修订5组", "ja", True), ("02_中文8组", "zh", False),
                                ("03_日字8组", "ja", False), ("04_无字8组", "none", False)):
        lines = [p["files"][lang] for p in summary["programmes"] if not revised or p["changed_ja_pages"]]
        check(len(lines) == len(set(lines)) == (5 if revised else 8), "playlist")
        out[name+".m3u8"] = ["#EXTM3U"] + lines
    return out


def verify_docs(folder, docs):
    summary, inventory, changes, pairs = docs
    idx = fixed.read_manifest(folder / "SHA256SUMS.txt")
    check(set(idx) | {"SHA256SUMS.txt"} == {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()},
          "unexpected or missing file")
    check({n for n in idx if n.lower().endswith(".mp4")} ==
          {path for item in summary["programmes"] for path in item["files"].values()}, "media inventory")
    for name, h in idx.items():
        fixed.check(folder/name, h)
    for item in summary["programmes"]:
        for lang, path in item["files"].items():
            check(item["sha256"][lang] == idx[path] and not (folder/path).is_symlink(), path)
    for table, rows in (("版本与上传建议", inventory), ("记录/日字改动", changes), ("记录/双语逐页对照", pairs)):
        check(read_csv(folder / (table+".csv")) == [{k: str(v) for k, v in x.items()} for x in rows], table)
    check(json.loads((folder/"记录/MANIFEST.json").read_bytes()) == json.loads(json.dumps(summary)), "receipt mismatch")
    for name, lines in playlists(summary).items():
        check((folder/name).read_text("utf-8").splitlines() == lines, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root / OUT
    build = args.mode == "build"
    if build:
        check(not target.exists() and target.parent.is_dir(), target)
    candidates = plan(root)
    resources = {}
    styles, fonts = film.style_inputs(resources, root)
    scratch = Path("A:/") if Path("A:/").is_dir() else None
    for p in candidates:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            film.mask_frames(p["ja"])
            film.caption_spec(p["ja"], Path(tmp), styles, fonts)
    print("preflight PASS", len(candidates), "groups, 5 JP corrections, 19 unchanged files", flush=True)
    if args.mode == "plan":
        return
    stage = target.with_name(".v618-" + uuid.uuid4().hex) if build else target
    if build:
        (stage / "记录/日字").mkdir(parents=True)
    print("location", stage, flush=True)
    checks = []
    for p in candidates:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            qa = build_movie(p, stage, Path(tmp), styles, fonts, args.mode)
            print(p["seq"], p["ja"]["family"], qa["sha256"], qa["frames"], "PASS", flush=True)
            checks.append(qa)
    docs = documents(root, candidates, checks, resources)
    if build:
        write_docs(stage, docs)
    verify_docs(stage, docs)
    if build:
        check(not target.exists(), target)
        stage.rename(target)
        verify_docs(target, docs)
    print(args.mode, "PASS", fixed.sha(target / "SHA256SUMS.txt"), target)


if __name__ == "__main__":
    main()
