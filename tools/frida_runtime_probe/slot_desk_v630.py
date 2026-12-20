"""Versioned offline review. Previous material = hardlinks. Previous films = relative URLs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

from . import material_delta_v630 as md
from . import slot_shoot_review_v630 as s

base, v, m, check = s.base, s.v, s.m, s.check
OUT = s.prior.OUT.parent / "00_统一复看_v630_20261220"
MFILE = md.STEM+".mp4"
MREL = "MATERIAL/"+MFILE
MFAM = "ac7201+ac7203+ac1205"
PINS = {**s.PINS, 618: s.prior.PINS[618]}
REVIEW = "待复看，未授权上传"
GUIDE = f"""# SLOT 复看 · v630

[打开复看台](00_复看台.html)　[纯素材全部](MATERIAL/)　[只看新增六组](01_新增6组.m3u8)　[分 P 文案](第二辑投稿文案.txt)

- 看过 v629，只看 M150 与新片试审 S01。两组共 53.967 秒。浏览器中切换中文、日文或无字幕，无须看三遍。
- 纯素材 113 组，第二辑独立投稿建议，原生画幅、不分语言。看过 v621 只看新增 6 组；看过 M145 只看后续 5 组。M150 左、中、右是视角对照，不证明一次游戏中的顺序。宝石对照 M137，白色 NEXT 对照第一辑 U075。近似版不重复展映，原件保留。
- 原创长片原有 8 组。另列 1 组编辑试审：S01 七海八千代的模特拍摄，{s.FOCUS}
- S01 只合并已有的拍摄镜头，不把互斥选择说成一局。开场及最后造型各保留完整片尾，比名义剪切点多 65 帧、4 帧；没有为音效补播相同画面。保留素材中原有停留与闪光，按同一比例限峰，未推定原机音量。无 BGM 指有意排除 BGM，保留核实的对白与音效。
- 11 组暂缓、5 个系列隔离。全局未穷尽。没有新增人工批准、没有上传。片名、原件与 SHA 见 [复看文件](复看文件.csv)。回看上版请直接打开同级 00_统一复看_v629_20261220。
"""


def validate_catalog(groups, roster, held):
    urls = m.index(roster, "url")
    check(Counter(x["status"] for x in held) == {"HOLD": 11, "QUARANTINED": 5}, "holds")
    block = {x["family"] for x in held} | s.prior.desk.ledger.BANNED
    check(len(m.index(roster, "sha256")) == len(urls) == 140 and len(m.index(groups, "key")) == 122,
          "catalog counts")
    check(sum(len(x["links"]) for x in groups) == 140, "alias")
    for x in groups:
        keys = set(re.findall(r"ac\d{4}", x["family"]))
        check(bool(keys) and not keys & block, x["family"])
        for fam in keys:
            base.require_schedulable(fam)
        editions = {"material"} if x["kind"] == "material" else {"zh", "ja", "none"}
        check(set(x["links"]) == editions, "incorrect languages")
        for edition, url in x["links"].items():
            old = urls[url]
            check(old["group"] == x["key"] and old["edition"] == edition
                  and old["category"] == x["kind"] and old["family"] == x["family"]
                  and old["technical_qa"] == "PASS" and old["auto_upload"] == "False", "group mismatch")
            if x["key"] in ("S01", md.KEY):
                check(old["human_record"] == REVIEW, "unreviewed")


def page(src, tables):
    text = src.path(629, "00_复看台.html").read_text("utf-8")
    top, sep, body = text.partition('<script id="data" type="application/json">')
    raw, end, tail = body.partition("</script>")
    groups = json.loads(raw)
    groups.insert(0, dict(key=md.KEY, family=MFAM, title=md.TITLE, kind="material",
                          description=md.DESCRIPTION, focus="新增五段，单份无声。可与 M136、M137 和第一辑 U075 比较。",
                          links={"material": quote(MREL)}, duration=v.stamp(326), dims="416x232",
                          filter="new", jp_change=False, seek=[[x["start"], x["heading"]] for x in tables[md.JUMPS]]))
    seeks = [[x["first"], x["heading"]] for x in tables["记录/试审_SHOTS"]]
    groups.insert(1, dict(key="S01", family=s.FAMILY, title=s.TITLE, kind="story", description=s.INTRO,
                          focus=s.FOCUS, links={lang:quote(rel) for lang, rel in s.PATHS.items()},
                          duration=v.stamp(s.TOTAL), dims="416x232", filter="trial", jp_change=False,
                          seek=seeks+[[1167, "听校 · 契约"]]))
    validate_catalog(groups, tables[base.ROSTER], tables[base.HOLDS])
    for old, new in (("纯素材 112 组", "纯素材 113 组"), ("全部素材 112", "全部素材 113"),
                     ("新增素材 5", "新增素材 6"), ("标题后 4 组", "标题后 5 组"),
                     ("原创长片 8 组", "原创长片 8 组 ＋ 试审 1 组"),
                     ('<button data-lane="films">', '<button data-lane="trial">新片试审 1</button>'
                      '<button data-lane="films">')):
        check(top.count(old) == 1, old)
        top = top.replace(old, new)
    # Keep ac0910, a non-approved editing comparison, out of the historical films lane.
    check(tail.count('activate("new");') == 1 and tail.count('return x.filter===lane;') == 1, "lane")
    return top+sep+json.dumps(groups, ensure_ascii=False).replace("<", "\\u003c")+end+tail


def writeup(src, jumps):
    old = src.path(629, "第二辑投稿文案.txt").read_text("utf-8")
    def add_after(text, anchor, extra):
        check(text.count(anchor) == 1, anchor)
        return text.replace(anchor, anchor+extra)
    old = old.replace("【若只发新增五组】", "【若只发新增六组】")
    old = add_after(old, "这次收了", "街口三种视角的光束、宝石特写和白色 NEXT，还有")
    old = add_after(old, "【置顶评论 · 以下时间按各自分 P 计算】\n", "\n"+md.STEM+"\n"+
                    "".join(x["stamp"]+" "+x["heading"]+"\n" for x in jumps))
    return add_after(old, "【全部分P名与简介】\n", "\n"+md.STEM+"\n"+md.DESCRIPTION+"\n")


def catalog(src, cuts, patch, sha, qa, trial, docs):
    target = src.root/OUT
    tables = {name[:-4]: src.rows(629, name[:-4]) for name in src.indices[629] if name.endswith(".csv")}
    tables.update(patch)
    tables.update(trial)
    tables["记录/其余未定位"] = [x for x in patch[md.REVIEW] if not x["added_once"]]
    tables[base.SOURCES] = [dict(x, material_state="CATALOGUED_UNPLACED", catalogue_id=md.KEY, batch="v630")
                            if x["identity"] in md.INCLUDED else x for x in tables[base.SOURCES]]
    tables[base.FAMS] = [dict(x, material_groups=x["material_groups"]+"|"+md.KEY)
                         if x["family"] in MFAM.split("+") else x for x in tables[base.FAMS]]
    tables[base.CUTS] = tables[base.CUTS]+[
        dict(id=md.KEY, batch="v630", name=x["name"], source_sha256=x["mp4_sha256"], first=x["start_frame"],
             frames=x["frames"], dims="416x232/yuv420p", frame_sequence=x["sequence"]) for x in cuts]
    check(len(m.index(tables[base.CUTS], "source_sha256")) ==
          len({(x["dims"], int(x["frames"]), x["frame_sequence"]) for x in tables[base.CUTS]}) == 2092,
          "duplicate cut")
    materials = [dict(分P名=md.STEM, 分P简介=md.DESCRIPTION, 文件名=MFILE, 系列=MFAM, 批次="v630 补遗",
                      帧数=326, 时长=v.stamp(326), 原生画幅="416x232", 来源=md.REVIEW+".csv",
                      方法="stream_copy", SHA256=sha, 状态=REVIEW, 上一入口="")]
    for x in tables[base.MATERIAL]:
        prev = src.folders[629]/"MATERIAL"/x["文件名"]
        check(prev.name == x["文件名"] and prev.is_file() and not prev.is_symlink() and
              src.indices[629]["MATERIAL/"+prev.name] == x["SHA256"], prev)
        materials.append(dict(x, 方法="hardlink", 上一入口=str(prev)))
    check(len(materials) == 113 and sum(int(x["帧数"]) for x in materials) == 172524, "material totals")
    tables[base.MATERIAL] = materials
    roster = []
    def add(key, family, category, title, edition, frames, desc, path, digest):
        roster.append(dict(group=key, family=family, category=category, title=title, edition=edition, frames=frames,
                           dimensions="416x232", description=desc, path=str(target/path), sha256=digest, url=quote(path),
                           technical_qa="PASS", human_record=REVIEW, auto_upload="False"))
    add(md.KEY, MFAM, "material", md.STEM, "material", 326, md.DESCRIPTION, MREL, sha)
    for lang, rel in s.PATHS.items():
        add("S01", s.FAMILY, "story", s.TITLE, lang, s.TOTAL, s.INTRO, rel, qa["hashes"][lang])
    for x in tables[base.ROSTER]:
        path = Path(x["path"])
        check((src.folders[629]/unquote(x["url"])).resolve() == path.resolve(), "previous route")
        if x["category"] == "material":
            check(path.parent == src.folders[629]/"MATERIAL", "unexpected material")
            x = dict(x, path=str(target/"MATERIAL"/path.name))
        else:
            check(path.resolve().is_relative_to(src.folders[618]), "unexpected prior film")
            v.check(path, x["sha256"])
        check((target/unquote(x["url"])).resolve() == Path(x["path"]).resolve(), "relative path")
        roster.append(x)
    tables[base.ROSTER] = roster
    tables["记录/试审状态"] = [dict(group="S01", family=s.FAMILY, named_sources=16, selector_rows=37,
                                  delivered="review only", approved=False, production_gate_unchanged=True,
                                  check=s.FOCUS)]
    stats = dict(version=630, prior=629, groups=122, files=140, material_groups=113, material_frames=172524,
                 material_cuts=1963, prior_material_hardlinks=112, film_groups=8, trial_groups=1,
                 added_material=md.KEY, added_material_sha256=sha, previous_longforms_linked=24,
                 unplaced_material_sources=65, unplaced_not_shown=24, placed_unclassified=868, hold=11,
                 quarantine=5, native_session=False, story_credit=False, additional_approvals=0,
                 no_bgm_exhausted=False, with_bgm=False, publication=False, trial_qa=qa, pins=PINS)
    docs = dict(docs)
    docs.update({"00_复看台.html": page(src, tables), "00_进度.md": GUIDE,
                 "第二辑投稿文案.txt": writeup(src, tables[md.JUMPS]),
                 "记录/SUMMARY.json": json.dumps(stats, ensure_ascii=False, indent=2)+"\n"})
    for label, n in (("01_新增6组", 6), ("02_标题后5组", 5), ("03_纯素材113组", 113)):
        docs[label+".m3u8"] = "#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in materials[:n])
    return tables, docs


def verify(stage, tables, docs):
    base.verify_links(stage, tables[base.MATERIAL])
    expected = {"MATERIAL/"+x["文件名"]: x["SHA256"] for x in tables[base.MATERIAL]}
    expected.update({unquote(x["url"]):x["sha256"] for x in tables[base.ROSTER] if x["group"] == "S01"})
    manifest = v.read_manifest(stage/"SHA256SUMS.txt")
    check(set(manifest) == set(docs) | {k+".csv" for k in tables} | set(expected), "missing output")
    check(set(manifest)|{"SHA256SUMS.txt"} == {f.relative_to(stage).as_posix()
          for f in stage.rglob("*") if f.is_file()}, "unexpected output")
    for rel, digest in manifest.items():
        path = stage/rel
        check(not path.is_symlink() and digest == expected.get(rel, digest), rel)
        v.check(path, digest)
    for name, text in docs.items():
        check((stage/name).read_text("utf-8") == text, name)
    for name, rows in tables.items():
        check(base.captions.read_csv(stage/(name+".csv")) == [{k:str(x) for k,x in row.items()} for row in rows],
              name)


def process(src, stage, plan, mat, build):
    cuts, scans, patch = mat
    path = stage/MREL
    if build:
        path.parent.mkdir()
        v.remux(path, cuts)
    video = v.probe(path, 326)
    v.verify_cuts(video, cuts, scans)
    qa, trial, texts = s.run_trial(src, stage, plan, build)
    tables, docs = catalog(src, cuts, patch, video["sha256"], qa, trial, texts)
    if build:
        (stage/"记录").mkdir()
        for row in tables[base.MATERIAL][1:]:
            (stage/"MATERIAL"/row["文件名"]).hardlink_to(row["上一入口"])
        for name, rows in tables.items():
            v.save_rows(stage/(name+".csv"), rows)
        for name, text in docs.items():
            with (stage/name).open("x", encoding="utf-8") as f:
                f.write(text)
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        with (stage/"SHA256SUMS.txt").open("x", encoding="utf-8") as f:
            f.writelines(f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files)
    verify(stage, tables, docs)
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
    src = base.captions.Sources(root, PINS)
    mat = md.plan(src)
    plan = s.prepare(src)
    print("plan", len(mat[0]), "material clips", len(plan[1]), "film clips", "separate queues", flush=True)
    if args.mode == "plan":
        s.mix(plan[0])
        placeholders = {"hashes": {k:"PLAN_"+k for k in s.PATHS}}
        catalog(src, mat[0], mat[2], "PLAN_ONLY", placeholders, {"记录/试审_SHOTS":plan[0]["SHOTS"]}, {})
        print("PASS dry run, no writes")
        return
    if build:
        with TemporaryDirectory(prefix=".v630-", dir=target.parent) as tmp:
            stage = Path(tmp)/"candidate"
            stage.mkdir()
            tables, docs = process(src, stage, plan, mat, True)
            check(not target.exists(), target)
            stage.rename(target)
        verify(target, tables, docs)
    else:
        process(src, target, plan, mat, False)
    print(args.mode, "PASS", target, v.sha(target/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
