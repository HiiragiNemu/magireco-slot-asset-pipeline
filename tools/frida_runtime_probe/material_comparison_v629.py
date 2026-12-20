"""Close the 40-source triage list. Copy packets for a single effects supplement."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.parse import quote, unquote
import uuid

import numpy as np

from . import slot_source_overlap_v628 as audit

desk, base, v, m = audit.desk, audit.base, audit.v, audit.m
check = v.require
OUT = desk.OUT.parent / "00_统一复看_v629_20261220"
PINS = {n: audit.PINS[n] for n in (308, 500, 627)}
PINS[628] = (audit.OUT, "B039937676EC7763E45A07AEC9488D132BB4047A16928A846A6E173A5472908B")
PINS[618] = desk.PINS[618]
KEY = "M149"
TITLE = "演出补遗【鹤乃的火焰、金色发展与绿色瞄准条】"
STEM = KEY+"_"+TITLE+"_ac0904等"
DESCRIPTION = ("先看鹤乃的火焰怎样转成一道闪光，再看纸片、金色星光与「発展」。"
               "最后是魔法挑战的待机画面和彩羽的绿色瞄准条，可与 M111 的蓝色版对照。")
TABLE = "记录/补遗40项分类"
JUMPS = "记录/补遗定位"
# Material comparisons, not playback claims. Membership pinned by the label table and v628.
SECTIONS = (
    ("鹤乃 · 火焰与转场", ("main:1209", "main:1210", "main:1211")),
    ("纸片", ("main:1156",)),
    ("金色星光", ("main:579", "main:580")),
    ("金色「発展」", ("main:2214", "main:2215")),
    ("魔法挑战 · 待机", ("main:3037",)),
    ("彩羽 · 绿色瞄准条", ("main:3053", "main:3054")),
)
INCLUDED = {i: heading for heading, ids in SECTIONS for i in ids}
COMPARE = {
    # Two windows are virtually indistinguishable from the previously delivered U071.
    # Do not silently substitute differing masks or assign a new edition.
    4188: 4187, 4191: 4190, 4201: 4200,
    2946: 3027, 2947: 3028, 3053: 3057, 3054: 3058, 1209: 1206, 1210: 1207,
    2214: 2210, 2215: 2211,
}
QUEUES = {
    "SAME_AS_NAMED_EVENT": ("main:1260", "main:1262"),
    "SCENE_CONTEXT": ("main:354", "main:445", "main:1264", "main:2652",
                      "main:2659", "main:2732", "main:2806", "patch:187", "patch:1396", "patch:1397",
                      "patch:1398", "patch:1422"),
    "COMPARE_FIRST_EDITION_U071": ("main:4188", "main:4191", "main:4201"),
    "COMPARE_NEXT_REGION": ("main:2889", "main:2946", "main:2947", "main:3027", "main:3028"),
    "PLACEHOLDER_TOTAL_BG": ("patch:245",),
    "OPACITY_NOT_RGB": ("patch:570", "patch:571"),
}


def classify(key, pair_alias, rgb_alias):
    check(pair_alias == rgb_alias, "different colour/alpha alias")
    if pair_alias:
        check(key != pair_alias and key not in INCLUDED and
              not any(key in ids for ids in QUEUES.values()), "conflicting alias")
        return "EXACT_ALIAS"
    if key in INCLUDED:
        return "MATERIAL_SUPPLEMENT"
    queue = [name for name, ids in QUEUES.items() if key in ids]
    check(len(queue) == 1, "unclassified source")
    return queue[0]


def comparisons(src):
    pins = {}
    packages, db = audit.plane.geo.pictures(src.root, pins)
    links = m.index(src.rows(500, "SOURCES"), "identity")
    outputs = m.index(src.rows(627, base.SOURCES), "identity")

    def read(key):
        x = links[key]
        check(x["raw_sha256"] == db[key]["raw_sha256"] and x["sfa_packets"] == "0", "raw binding")
        return audit.plane.stage.hold.bounds.prior.channels.planes(
            packages, dict(x, width=416, height=232), x["raw_sha256"])[:2]

    result = []
    for a, b in COMPARE.items():
        first, second = f"main:{a}", f"main:{b}"
        x, alpha = read(first)
        y, beta = read(second)
        check(x.shape == y.shape and alpha.shape == beta.shape, "unequal dimensions")
        diff = np.abs(x.astype("i2")-y).mean(axis=1)
        result.append(dict(identity=first, reference=second, catalogue=outputs[second]["catalogue_id"],
                           name=outputs[first]["name"], other=outputs[second]["name"], frames=len(diff),
                           same_colour=int((diff == 0).sum()), same_alpha=int((alpha == beta).all(axis=1).sum()),
                           mean_abs_yuv=round(float(diff.mean()), 6), maximum_frame_mean=round(float(diff.max()), 6),
                           merge_by_threshold=False))
    return result


def source_check(x, raw, linked, originals):
    k = x["identity"]
    if k in INCLUDED:
        desk.guard(x, raw, linked, json.loads(raw["hosts"]))
        return ""
    # Non-rendering evidence rows can have exact aliases and collision-safe source names.
    # They do not inherit their neighbour's placement.
    check(all(raw[f] == x[f] == linked[f] for f in
              ("name", "frames", "identity", "path", "alpha_sha256", "mp4_sha256"))
          and raw["raw_sha256"] == linked["raw_sha256"] and raw["visual_sha256"] == x["visual_sha256"]
          and not json.loads(raw["type3"]) and not x["events"] and not x["catalogue_id"]
          and linked["sfa_packets"] == "0" and not linked["events"]
          and x["story_credit"] == x["render_allowed"] == "False", "held source drift")
    peers = [p for p in originals.values() if p["raw_sha256"] == raw["raw_sha256"] and p["identity"] != k]
    check({p["name"] for p in peers} == set(json.loads(raw["same_usm"])), "raw peer mismatch")
    named = [p for p in peers if json.loads(p["type3"])]
    check(bool(named) == (k in QUEUES["SAME_AS_NAMED_EVENT"]), "named counterpart drift")
    for p in named:
        check(p["mp4_sha256"] == x["mp4_sha256"], "changed named source")
        v.check(Path(p["path"]), p["mp4_sha256"])
    return "|".join(p["identity"] for p in named)


def plan(root):
    src = desk.captions.Sources(root, PINS)
    pending = src.rows(627, "记录/其余未定位")
    prior = src.rows(627, base.CUTS)
    proofs = m.index([x for x in src.rows(628, "PLANES") if x["group"] == "UNPLACED"], "identity")
    keys = m.index(pending, "identity")
    check(len(keys) == 40 and keys.keys() == proofs.keys(), "pending list")
    blocked = {x["family"] for x in src.rows(627, base.HOLDS)} | desk.ledger.BANNED
    known = {(int(x["frames"]), x["frame_sequence"]) for x in prior if x["dims"] == "416x232/yuv420p"}
    packets = m.index(src.rows(500, "SOURCES"), "identity")
    original = m.index(src.rows(308, "ALL_SOURCES"), "identity")
    docs, registry = [], {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        scans = dict(zip(keys, pool.map(lambda x: v.inspect(dict(x, frames=int(x["frames"]))), pending),
                         strict=True))
    for k, x in keys.items():
        z, raw, scan = proofs[k], original[k], scans[k]
        named = source_check(x, raw, packets[k], original)
        check(x["owner"] not in blocked and z["sha256"] == raw["raw_sha256"] and
              z["frames"] == x["frames"] and scan["source_audio"] == "absent", k)
        sig = int(x["frames"]), scan["frame_sequence"]
        check(sig not in known, "already covered")
        alias = registry.get(sig, "")
        decision = classify(k, z["same_pair"], alias)
        check(alias == z["same_colour"], "review and source differ")
        registry.setdefault(sig, k)
        docs.append(dict(x, decision=decision, same_as=alias or named, alpha_min=z["alpha_min"], alpha_max=z["alpha_max"],
                         pairs=z["pairs"], displayed_images=len(set(scan["images"])), sequence=sig[1],
                         chapter=INCLUDED.get(k, ""), new_group=KEY if k in INCLUDED else "",
                         play_order_proven=False))
    check(Counter(x["decision"] for x in docs) ==
          dict(EXACT_ALIAS=4, MATERIAL_SUPPLEMENT=11, **{k:len(ids) for k, ids in QUEUES.items()}), "coverage")
    pieces, jumps, cursor = [], [], 0
    for heading, ids in SECTIONS:
        jumps.append(dict(heading=heading, start=cursor, stamp=v.stamp(cursor)))
        for k in ids:
            x = keys[k]
            base.require_schedulable(x["owner"])
            n = int(x["frames"])
            pieces.append(dict(x, frames=n, start_frame=cursor, end_exclusive=cursor+n,
                               sequence=scans[k]["frame_sequence"], chapter=heading))
            cursor += n
    check(cursor == 766 and len({p["owner"] for p in pieces}) == 6, "wrong segment bounds")
    return src, scans, pieces, {TABLE: docs, JUMPS: jumps, "记录/同类层对照": comparisons(src)}


def content(src, parts, patch, sha):
    tables = {name[:-4]: src.rows(627, name[:-4]) for name in src.indices[627] if name.endswith(".csv")}
    tables.update(patch)
    family = "+".join(dict.fromkeys(x["owner"] for x in parts))
    tables[base.FAMS] = [dict(x, material_groups=x["material_groups"]+"|"+KEY)
                          if x["family"] in family.split("+") else x for x in tables[base.FAMS]]
    tables[base.SOURCES] = [dict(x, material_state="CATALOGUED_UNPLACED", catalogue_id=KEY, batch="v629")
                            if x["identity"] in INCLUDED else x for x in tables[base.SOURCES]]
    tables["记录/其余未定位"] = [x for x in patch[TABLE] if not x["new_group"]]
    cuts = tables[base.CUTS] + [dict(id=KEY, batch="v629", name=x["name"], source_sha256=x["mp4_sha256"],
                                    first=x["start_frame"], frames=x["frames"], dims="416x232/yuv420p",
                                    frame_sequence=x["sequence"]) for x in parts]
    check(len(m.index(cuts, "source_sha256")) == len({(z["dims"], int(z["frames"]), z["frame_sequence"])
          for z in cuts}) == 2087, "duplicate across prior releases")
    tables[base.CUTS] = cuts
    name = STEM+".mp4"
    target = src.root/OUT
    entry = dict(分P名=STEM, 分P简介=DESCRIPTION, 文件名=name, 系列=family, 批次="v629 补遗",
                 帧数=766, 时长=v.stamp(766), 原生画幅="416x232", 来源=TABLE+".csv", 方法="stream_copy",
                 SHA256=sha, 状态="待复看，未授权上传", 上一入口="")
    rows = [entry]
    for x in tables[base.MATERIAL]:
        prev = src.folders[627]/"MATERIAL"/x["文件名"]
        check(prev.name == x["文件名"] and prev.is_file() and not prev.is_symlink() and
              src.indices[627]["MATERIAL/"+prev.name] == x["SHA256"], prev)
        rows.append(dict(x, 方法="hardlink", 上一入口=str(prev)))
    tables[base.MATERIAL] = rows
    url = quote("MATERIAL/"+name)
    roster = [dict(group=KEY, family=family, category="material", title=STEM, edition="material", frames=766,
                   dimensions="416x232", description=DESCRIPTION, path=str(target/"MATERIAL"/name), sha256=sha,
                   url=url, technical_qa="PASS", human_record=entry["状态"], auto_upload="False")]
    for x in tables[base.ROSTER]:
        path = Path(x["path"])
        check((src.folders[627]/unquote(x["url"])).resolve() == path.resolve() and x["auto_upload"] == "False"
              and x["technical_qa"] == "PASS", path)
        if x["category"] == "material":
            check(x["edition"] == "material" and path.parent == src.folders[627]/"MATERIAL", path)
            x = dict(x, path=str(target/"MATERIAL"/path.name))
        else:
            check(path.resolve().is_relative_to(src.folders[618]), path)
            v.check(path, x["sha256"])
        check((target/unquote(x["url"])).resolve() == Path(x["path"]).resolve(), "relative path")
        roster.append(x)
    tables[base.ROSTER] = roster
    html = src.path(627, "00_复看台.html").read_text("utf-8")
    pre, sep, body = html.partition('<script id="data" type="application/json">')
    text, close, post = body.partition("</script>")
    groups = json.loads(text)
    groups.insert(0, dict(key=KEY, family=family, title=TITLE, kind="material", description=DESCRIPTION,
                          focus="六段定位，分层对照，不表示游戏中的连续顺序。", links={"material": url},
                          duration=v.stamp(766), dims="416x232", filter="new", jp_change=False,
                          seek=[[x["start"], x["heading"]] for x in patch[JUMPS]]))
    idx = m.index(roster, "url")
    check(len(rows) == 112 and len(m.index(groups, "key")) == 120 and
          len(m.index(roster, "sha256")) == len(idx) == sum(len(x["links"]) for x in groups) == 136 and
          all(idx[link]["group"] == x["key"] and idx[link]["edition"] == lang
              for x in groups for lang, link in x["links"].items()), "roster")
    html = pre+sep+json.dumps(groups, ensure_ascii=False).replace("<", "\\u003c")+close+post
    for old, new in (("纯素材 111 组", "纯素材 112 组"), ("全部素材 111", "全部素材 112"),
                     ("新增素材 4", "新增素材 5"), ("仅补篇 3", "标题后 4 组")):
        check(html.count(old) == 1, "desk version")
        html = html.replace(old, new)
    guide = ("# 复看与投稿建议\n\n[打开复看台](00_复看台.html)　[只看新增五组](01_新增5组.m3u8)　"
             "[全部纯素材](03_纯素材112组.m3u8)　[第二辑文案](第二辑投稿文案.txt)\n\n"
             "看过 107 组只需看新增五组（05:39.333）。看过标题 M145 可选「标题后 4 组」。"
             "看过 M146–M148 的只看第一项 M149（00:25.533）。旧稿不要重复计算或原地修改。\n\n"
             "本批集中在 416×232 机台素材。M145 是机台标题，不含 TV 回放。M146–149 是独立层展示，"
             "不代表游戏真实触发顺序。素材共 112 组、1,958 段，95:39.933。原有 8 组长片另列 24 个文件。"
             "暂缓 11、隔离 5 不变。八千代七套造型仅在检查表中。未投稿，未追加人工批准。\n\n"
             "建议目标：纯素材第二辑，素材单份，无语言后缀。按需新建或追加，精确名称、简介与旧位置见分P名与简介.csv。"
             "本地新增不等于全站首次。原版仍在，回退可打开上版 00_统一复看_v627_20261220。\n")
    copy = src.path(627, "第二辑投稿文案.txt").read_text("utf-8")
    check(copy.count("【若只发新增四组】") == copy.count("【全部分P名与简介】") == 1, "submission text")
    copy = copy.replace("【若只发新增四组】", "【若只发新增五组】").replace(
        "以及从＋5G到＋300G的加算字样。", "从＋5G到＋300G的加算字样，还有鹤乃的火焰和彩羽的绿色瞄准条。")
    copy = copy.replace("【标签】", STEM+"\n"+"".join(
        z["stamp"]+"　"+z["heading"]+"\n" for z in patch[JUMPS])+"\n【标签】")
    copy = copy.replace("【全部分P名与简介】", "【全部分P名与简介】\n\n"+STEM+"\n"+DESCRIPTION)
    frames = sum(int(x["帧数"]) for x in rows)
    check(frames == 172198 and sum(int(x["frames"]) for x in cuts if x["batch"] != "old13") == frames,
          "frame totals")
    stats = dict(version=629, inputs=PINS, material_groups=len(rows), material_segments=1958, material_frames=frames,
                 previous_hardlinks=111, after_v621_groups=5, after_v621_frames=10180, after_v621_segments=97,
                 pending_placement_identities=29, pending_after_internal_alias=25, also_in_event_queue=2,
                 additional_unique_to_triage=23, no_event_catalogued=60,
                 direct_event_identities=1697, placed_unclassified=868, matched_distinct_mp4_416=1019,
                 unmatched_distinct_mp4_416=1916, all_native416_identities=3040, hold=11, quarantine=5,
                 groups=len(groups), files=len(roster), linked_language_files=24, film_groups=8, new_scenes=0,
                 no_bgm_exhausted=False, with_bgm=False, timing_approved=False, additional_approvals=0,
                 publication=False)
    docs = {"00_复看台.html": html, "00_进度.md": guide, "第二辑投稿文案.txt": copy,
            "记录/SUMMARY.json": json.dumps(stats, ensure_ascii=False, indent=2)+"\n"}
    for label, n in (("01_新增5组", 5), ("02_标题后4组", 4), ("03_纯素材112组", 112)):
        docs[label+".m3u8"] = "#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in rows[:n])
    return tables, docs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    build = args.mode == "build"
    if build:
        check(not target.exists(), target)
    src, scans, parts, patch = plan(root)
    content(src, parts, patch, "PLAN_ONLY")
    print("plan", len(patch[TABLE]), "checked", len(parts), "clips", parts[-1]["end_exclusive"], "frames",
          flush=True)
    if args.mode == "plan":
        return
    stage = target.with_name(".v629-"+uuid.uuid4().hex) if build else target
    dst = stage/"MATERIAL"/(STEM+".mp4")
    if build:
        stage.mkdir()
        (stage/"记录").mkdir()
        (stage/"MATERIAL").mkdir()
        v.remux(dst, parts)
    output = v.probe(dst, 766)
    v.verify_cuts(output, parts, scans)
    tables, docs = content(src, parts, patch, output["sha256"])
    if build:
        for x in tables[base.MATERIAL][1:]:
            (stage/"MATERIAL"/x["文件名"]).hardlink_to(x["上一入口"])
        for name, items in tables.items():
            v.save_rows(stage/(name+".csv"), items)
        for name, text in docs.items():
            (stage/name).write_text(text, encoding="utf-8")
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        (stage/"SHA256SUMS.txt").write_text("".join(
            f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files), encoding="utf-8")
        base.verify_links(stage, tables[base.MATERIAL])
        base.previous.check_output(stage, tables, docs)
        check(not target.exists(), target)
        stage.rename(target)
    base.verify_links(target, tables[base.MATERIAL])
    base.previous.check_output(target, tables, docs)
    print(args.mode, "PASS", KEY, output["sha256"], v.sha(target/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
