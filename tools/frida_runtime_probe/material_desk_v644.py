"""Single review desk: native secondary display material, separate from scene review."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

from . import material_side_titles_v644 as t

old, base, check, v, index = t.old, t.base, t.check, t.v, t.index
b = t.intervals.b
OUT = old.OUT.parent/"00_统一复看_v644_20261220"
PREVIOUS = "C11FCE79193E6F6AD8A272AEE467CCAB37FBAD828DA27D14089DF4F8A8666507"
GUIDE = """# SLOT 复看台

双击 00_复看台.html。默认「本轮 16」共 22:45.033。已看界面与光效 14 组的，点「新增竖屏 2」，共 03:26.167。

- M175 是传闻和天音姐妹的竖屏待机与标题，M176 是「孤身一人的尽头」的待机和转场。按题材、颜色和层的用途编排，不代表单局路线。M145 仍是横屏标题。
- U173 只用 8 秒的版本：前 6 秒为本轮补回的入场，末 2 秒与旧版相同。界面小件和动作对照不另计分 P。
- 纯素材第二辑 139 组、2,891 段、146:59.500。每组一份，无音轨。已发第一辑 13 组只作历史对照，不混入新版。部分转场、透明叠层在黑底上会很暗，未提亮或补帧。
- 当前 4 组剧情、4 组玩法长片、1 组试审，三版各计一组。连同素材共 148 组、166 个主文件，每组一次为 180:10.867。
- 11 项暂缓、5 项隔离。继续优先原生 416×232 SLOT 原创长片；不收 TV 剪辑、编号 STORY 或 SP 回顾。素材不抵扣正片，自动校验不是人工通过。勿原地编辑硬链接。没有代投。

[本轮连播](01_本轮16组.m3u8) · [仅竖屏增量](02_竖屏2组.m3u8) · [纯素材目录](MATERIAL/) · [分P名与简介](分P名与简介.csv) · [第二辑文案](第二辑投稿文案.txt) · [来源](记录/传闻副屏来源.csv) · [去向](记录/传闻副屏去向.csv) · [暂缓与隔离](暂缓与隔离.csv)
"""


def page(src, add, roster):
    html = src.path(640, old.d.HERE).read_text("utf-8")
    top, marker, data = html.partition('<script id="data" type="application/json">')
    raw, end, script = data.partition("</script>")
    prior = json.loads(raw)
    old.validate(prior, src.rows(640, base.ROSTER), src.rows(640, base.HOLDS))
    groups = add + prior
    urls = index(roster, "url")
    check(len(index(groups, "key")) == 148 and len(urls) == 166 and sum(len(g["links"]) for g in groups) == 166,
          "total")
    for group in groups:
        for edition, link in group["links"].items():
            row = urls[link]
            check((row["group"], row["edition"], row["category"], row["family"]) ==
                  (group["key"], edition, group["kind"], group["family"]), "url")
            if group["key"] in t.META:
                points = [x[0] for x in group["seek"]]
                check(points == sorted(set(points)) and points[0] == 0 and points[-1] < int(row["frames"])
                      and group["duration"] == v.stamp(int(row["frames"])) and group["dims"] == t.SIZE,
                      "chapter index")
    changes = [
        ("纯素材 137 组", "纯素材 139 组"), ("全部素材 137", "全部素材 139"),
        ('<button data-lane="latest">本批 14（含补全 1）</button>',
         '<button data-lane="round">本轮 16（含补全 1）</button><button data-lane="side">新增竖屏 2</button>'
         '<button data-lane="latest">界面与光效 14</button>')]
    for before, after in changes:
        check(top.count(before) == 1, before)
        top = top.replace(before, after)
    check(script.count('activate("latest");') == script.count('return x.filter===lane;') == 1, "filters")
    script = script.replace('activate("latest");', 'activate("round");').replace(
        'return x.filter===lane;', 'if(lane==="round")return ["latest","side"].includes(x.filter);\n  return x.filter===lane;')
    return top+marker+old.u.encoded(groups)+end+script


def copywriting(src, anchors):
    text = src.path(640, "第二辑投稿文案.txt").read_text("utf-8")
    title = "【只发本批时】"
    main = "【置顶评论 · 以下时间按各自分 P 计算】"
    parts = "【全部分P名与简介】"
    check(all(text.count(k) == 1 for k in (title, main, parts)), "copy markers")
    extra = "\n".join("\n"+t.stem(k)+"\n"+"\n".join(a["stamp"]+" "+a["heading"]
                      for a in anchors if a["group"] == k) for k in t.META)
    notes = "".join("\n"+t.stem(k)+"\n"+t.META[k][-1]+"\n" for k in t.META)
    text = text.replace(title, "这次还把机台的竖屏单独留了下来。可以对着 M145 的横屏标题看 M175，"
                        "比较白、红、烟花三种样式。M176 里，同一个传闻又有十多种待机变化。\n\n"
                        "【只发界面与光效 14 组时】")
    return text.replace(main, main+"\n"+extra+"\n").replace(parts, parts+"\n"+notes)


def delta(src, ledger, add):
    # The v642 material index is immutable. Update only the 66 explicitly selected identities.
    touched = index(ledger, "identity")
    rest = []
    for x in src.rows(642, "OTHER_QUEUE"):
        if x["identity"] not in touched:
            rest.append(x)
            continue
        y = touched[x["identity"]]
        check(x["name"] == y["name"] and x["check"] == y["before"], "stale queue")
    counts = Counter(x["check"] for x in rest)
    check(len(touched) == 66 and counts == dict(CHECK_OTHER_PARENT=711, CHECK_EVENT_LAYER=132,
          REFERENCE_ONLY=62, NO_DIRECT_EDGE=80, NONZERO_AUDIO=33), "remaining")
    old_items = index(src.rows(642, "SOURCES"), "identity")
    patches = []
    for k, item in touched.items():
        prev = old_items[k]
        check(prev["source_sha256"] == item["source_sha256"] and not prev["cut_id"]
              and not prev["owner_limit"] and not prev["pair"] and not prev["panel"], "previous placement")
        direct = item["canonical"] == k
        patches.append(dict(prev, prior_state=prev["disposition"], cut_id=item["group"] if direct else "",
                            target_cut=item["group"], target_start=item["first"],
                            disposition="CURRENT_MATERIAL" if direct else "PREVIEW_LINK_ONLY"))
    return {"记录/来源变更66": patches, "记录/待查其他画幅": rest,
            "记录/新增分组": b.catalog(add, b.policy.BANNED)}


def content(src, patch, products):
    tables = {p[:-4]: src.rows(640, p[:-4]) for p in src.indices[640] if p.endswith(".csv")}
    tables.update(patch)
    tables[t.QA] = products
    edits, anchors = tables[t.TABLE], tables[t.ANCHORS]
    old_dir, target = src.folders[640], src.root/OUT
    materials, roster, extra = [], [], []
    for k, (family, count, frames, title, description) in t.META.items():
        media = index(products, "group")[k]
        name = t.stem(k) + ".mp4"
        rel = "MATERIAL/"+name
        check((media["file"], media["frames"], media["segments"], media["dimensions"]) ==
              (name, frames, count, t.SIZE) and media["audio"] == "absent" and media["all_cuts_match"] and
              not media["human_approved"], "new file")
        materials.append(dict(分P名=t.stem(k), 分P简介=description, 文件名=name, 系列=family, 批次="v644 传闻副屏",
                              帧数=frames, 时长=v.stamp(frames), 原生画幅=t.SIZE, 来源=t.TABLE+".csv", 方法="stream_copy",
                              SHA256=media["sha256"], 状态=t.w.h.desk.REVIEW, 上一入口=""))
        roster.append(dict(group=k, family=family, category="material", title=t.stem(k), edition="material",
                           frames=frames, dimensions=t.SIZE, description=description, path=str(target/rel),
                           sha256=media["sha256"], url=quote(rel), technical_qa="PASS",
                           human_record=t.w.h.desk.REVIEW, auto_upload="False"))
        extra.append(dict(key=k, family=family, title=title, kind="material", description=description,
                          focus="副屏单层，按用途编排，不代表单局。"+("横屏标题另见 M145。" if k == "M175" else
                          "最后两个半秒分别是暗转、白色转场。"), links={"material": quote(rel)},
                          duration=v.stamp(frames), dims=t.SIZE, filter="side", jp_change=False,
                          seek=[[x["first"], x["heading"]] for x in anchors if x["group"] == k]))
    tables.update(delta(src, tables[t.LEDGER], roster))
    for x in tables[base.MATERIAL]:
        prev = old_dir/"MATERIAL"/x["文件名"]
        check(prev.parent == old_dir/"MATERIAL" and prev.is_file() and not prev.is_symlink() and
              src.indices[640]["MATERIAL/"+prev.name] == x["SHA256"], prev)
        materials.append(dict(x, 方法="hardlink", 上一入口=str(prev)))
    for x in tables[base.ROSTER]:
        path, rel = Path(x["path"]), unquote(x["url"])
        check((old_dir/rel).resolve() == path.resolve(), "previous link")
        if x["category"] == "material" or x["group"] == "S01":
            check(src.indices[640][rel] == x["sha256"] and path.resolve().is_relative_to(old_dir.resolve()),
                  "local media")
            x = dict(x, path=str(target/rel))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()), "external film")
            v.check(path, x["sha256"])
        check((target/rel).resolve() == Path(x["path"]).resolve(), "relative url")
        roster.append(x)
    groups = b.catalog(roster, b.policy.BANNED | {x["family"] for x in tables[base.HOLDS]})
    check(len(index(materials, "文件名")) == 139 and sum(int(x["帧数"]) for x in materials) == 264585
          and sum(x["frames"] for x in groups) == 324326, "updated totals")
    tables[base.MATERIAL] = materials
    tables[base.ROSTER] = roster
    tables[base.CUTS] = [*tables[base.CUTS], *[
        dict(id=x["group"], batch="v644", name=x["name"], source_sha256=x["sha256"], first=str(x["start_frame"]),
             frames=str(x["frames"]), dims=x["dims"]+"/yuv420p", frame_sequence=x["sequence"]) for x in edits]]
    legacy = {x["group"]: x for x in src.rows(642, "MATERIAL") if x["collection"] == "FIRST_REFERENCE"}
    b.partitions(tables[base.CUTS], index([x for x in roster if x["category"] == "material"], "group"), legacy)
    html = page(src, extra, roster)
    copy = copywriting(src, anchors)
    check(all(x["分P名"] in copy for x in materials), "missing text")
    meta = src.doc(640, "记录/SUMMARY")
    decisions = Counter(x["action"] for x in tables[t.LEDGER])
    meta.update(version=644, prior=640, groups=148, files=166, material_groups=139, material_cuts=2891,
                material_frames=264585, prior_material_hardlinks=137, added_material=list(t.META),
                updated_material=[], added_material_sha256={x["group"]: x["sha256"] for x in products},
                other_dimensions_reviewed=1559, other_remaining=1018, added_material_frames=6185,
                batch_frames=6185, batch_parts=64, added_chapters=len(anchors), pins=t.PINS,
                batch_decisions=decisions, other_decisions=Counter(meta["other_decisions"])+decisions,
                lifetime_current_frames=324326, prior_bookmark_sha256=PREVIOUS,
                baseline_source_index="v642/SOURCES.csv", source_updates="记录/来源变更66.csv",
                original_story=4, original_gameplay=4, no_bgm_exhausted=False)
    docs = {old.d.HERE: html, "00_进度.md": GUIDE, "第二辑投稿文案.txt": copy,
            "记录/SUMMARY.json": json.dumps(meta, ensure_ascii=False, indent=2)+"\n"}
    for lang in ("zh", "ja"):
        name = f"记录/试审__{lang}.srt"
        docs[name] = src.path(640, name).read_text("utf-8")
    for title, items in [("01_本轮16组", materials[:16]), ("02_竖屏2组", materials[:2]),
                         ("03_纯素材139组", materials), ("04_界面与光效14组", materials[2:16]),
                         ("05_副屏与宝石10组", materials[16:26])]:
        docs[title+".m3u8"] = "#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return tables, docs


def valid(stage, src, tables, docs):
    old.d.h.desk.verify(stage, tables, docs)
    for rel in old.d.h.s.PATHS.values():
        check((stage/rel).samefile(src.path(640, rel)), rel)
    for row in tables[base.ROSTER]:
        p = stage/unquote(row["url"])
        check(p.is_file() and not p.is_symlink(), p)
        if row["category"] != "material" and row["group"] != "S01":
            check(p.samefile(row["path"]), "film link")
    for row in tables[old.PANEL_INDEX]:
        check((stage/unquote(row["url"])).samefile(row["path"]), "panel")
    for href in re.findall('href="([^"]+)"', docs[old.d.HERE]):
        check((stage/unquote(href)).is_file(), href)


def build(root, mode):
    target = root/OUT
    src, parts, patch = t.plan(root)
    print("plan", len(parts), sum(x["frames"] for x in parts), len(patch[t.ANCHORS]), flush=True)
    if mode == "plan":
        return
    if mode == "build":
        check(not target.exists(), target)
        with TemporaryDirectory(prefix=".v644-", dir=target.parent) as tmp:
            stage = Path(tmp)
            (stage/"MATERIAL").mkdir()
            (stage/"记录").mkdir()
            tables, docs = content(src, patch, t.produce(stage, parts, True))
            for row in tables[base.MATERIAL]:
                if row["上一入口"]:
                    (stage/"MATERIAL"/row["文件名"]).hardlink_to(row["上一入口"])
            for rel in old.d.h.s.PATHS.values():
                (stage/rel).parent.mkdir(parents=True)
                (stage/rel).hardlink_to(src.path(640, rel))
            for key, rows in tables.items():
                v.save_rows(stage/(key+".csv"), rows)
            for key, text in docs.items():
                with (stage/key).open("x", encoding="utf-8") as f:
                    f.write(text)
            files = sorted(p for p in stage.rglob("*") if p.is_file())
            with (stage/"SHA256SUMS.txt").open("x", encoding="utf-8") as f:
                f.writelines(f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files)
            valid(stage, src, tables, docs)
            check(not target.exists(), target)
            stage.rename(target)
    else:
        tables, docs = content(src, patch, t.produce(target, parts, False))
    valid(target, src, tables, docs)
    print(mode, "PASS", target, v.sha(target/"SHA256SUMS.txt"))


def point(root, expected, restore):
    target, link = root/OUT, root/old.u.BOOKMARK
    for folder, digest in ((target, expected), (root/old.OUT, t.PINS[640][1])):
        for name, file_hash in v.read_manifest(v.check(folder/"SHA256SUMS.txt", digest)).items():
            check((folder/name).resolve().is_relative_to(folder.resolve()), name)
            v.check(folder/name, file_hash)
    before = link.read_bytes()
    after = switch(before, restore)
    check(not link.is_symlink() and link.stat().st_nlink == 1, "unexpected link")
    with TemporaryDirectory(prefix=".change-", dir=link.parent) as tmp:
        f = Path(tmp)/"bookmark"
        f.write_bytes(after)
        check(f.read_bytes() == after and link.read_bytes() == before, "pointer changed")
        f.replace(link)
    check(link.read_bytes() == after, "bookmark")
    print("bookmark", v.sha(link))


def switch(before, restore):
    a, d = (quote(x.name+"/"+old.d.HERE).encode() for x in (old.OUT, OUT))
    check(before.count(d if restore else a) == 2 and before.count(a if restore else d) == 0, "pointer mismatch")
    original = before.replace(d, a) if restore else before
    check(hashlib.sha256(original).hexdigest().upper() == PREVIOUS, "unexpected pointer content")
    return original if restore else original.replace(a, d)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("plan", "build", "verify", "bookmark", "restore"), default="plan")
    cli.add_argument("--expected")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode in ("bookmark", "restore"):
        check(bool(args.expected) and re.fullmatch("[0-9A-F]{64}", args.expected), "expected manifest SHA")
        point(root, args.expected, args.mode == "restore")
    else:
        build(root, args.mode)
