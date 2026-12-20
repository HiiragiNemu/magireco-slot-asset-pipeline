"""Index and package already supplied, unplaced silent media as a catalogue only.

No gameplay placement is added. Only existing H.264 packets are copied.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import quote, unquote
import uuid

from . import material_titles_v625 as base
from . import slot_photoshoot_v626 as shoot

v, m, ledger, captions = base.v, base.m, base.ledger, base.captions
check = v.require
OUT = base.OUT.parent / "00_统一复看_v627_20261220"
PINS = {n: shoot.PINS[n] for n in (308, 500, 625)}
PINS[618] = base.PINS[618]
PINS[626] = (shoot.OUT, "85B1F0C8E0CDB98CD3ADD6D880DC5E3F25680CC59BD6E3746F87EEC74FDD8290")
PARTS = "记录/独立层逐段来源"
CHAPTERS = "记录/独立层定位"
PROGRAM = {
    "M146": ("ac8004", "门扉演出【发展、调整屋、魔法挑战、激热与胜利】",
             "从绿色的「発展」到金色的 WIN。每款先看字标怎样出现，再看背景上的光如何循环。", 700),
    "M147": ("ac2102", "羽翼与光束补篇【白色与蓝色】",
             "补上 M127 没收的白色小羽和蓝色大羽。各看一遍底图、主体和叠加光，不是三段不同的剧情。", 1080),
    "M148": ("ac9052", "长按加算【从＋5G到＋300G】",
             "先看粉金色的大字，再比较六档数字的跳动与停止，最后是九档独立的加算字样。", 4090),
}
AMOUNTS = (30, 50, 100, 150, 200, 300)
SHUTTERS = {"HATTEN": "发展", "ZENCHOU": "调整屋", "CZ": "魔法挑战", "GEKIATU": "激热", "WIN": "胜利"}


def sequence():
    # Order is for comparing separately stored variants, not inferred outcome probabilities.
    for stem, label in SHUTTERS.items():
        name = "ac8004_hat_shutter_"+stem
        for suffix, role in (("", "出现"), ("_LP", "停留")):
            yield "M146", name+suffix, label, role, []
    for family, label in (("S_wht", "白色小羽"), ("L_blu", "蓝色大羽")):
        name = "ac2102_cz1_hane_"+family
        for layer, caption in (("_bk", "底图"), ("", "主体"), ("_add", "叠加光")):
            host = name+("_01" if layer == "_add" else "_02")
            for suffix, role in (("", "出现"), ("_lp", "停留")):
                yield "M147", name+layer+suffix, label+" · "+caption, role, [host]
    for i, count in enumerate(AMOUNTS, 1):
        yield "M148", f"ac9052_nagaosi_{i:02}", "粉金大字", f"＋{count}G", []
    for i, count in enumerate(AMOUNTS, 1):
        for suffix, role in (("", "加算"), ("_stop", "停止版")):
            yield ("M148", f"ac9052_nagaosi_uwa_count_up_{count}"+suffix, f"加算与停止 · ＋{count}G",
                   role, [f"ac9052_nagaosi_all_{i:02}"+suffix])
    for count in (5, 10, 20, *AMOUNTS):
        hosts = [f"ac9050_uwa_suji_{count:03}"]
        if count in AMOUNTS:
            hosts.append(f"ac9052_nagaosi_uwa_suji_{count:03}")
        yield "M148", f"ac9052_nagaosi_uwa_suji_{count}", "独立字样", f"＋{count}G", hosts


def guard(row, raw, link, hosts):
    key = row["identity"]
    check(not row["events"] and not row["catalogue_id"] and row["material_state"] == "NO_EVENT_PLACEMENT"
          and row["story_credit"] == row["render_allowed"] == "False", "not an unplaced component")
    check(row["embedded"] == "ABSENT" and link["use_embedded"] == "False" and not link["events"]
          and link["refs"] == link["sfa_packets"] == "0", "track or references")
    expected = ("HOST_WITHOUT_DIRECT_TYPE3_CHECK_NESTING_OR_SELECTION" if hosts
                else "NO_NAMED_EDGE_CHECK_DYNAMIC_OR_UNUSED")
    check(raw["disposition"] == row["source_decision"] == expected and not json.loads(raw["type3"])
          and sorted(json.loads(raw["hosts"])) == sorted(hosts) and not json.loads(raw["same_usm"]),
          "unexpected placement")
    check(all(raw[k] == link[k] == row[k] for k in
              ("identity", "path", "owner", "mp4_sha256", "alpha_sha256", "frames", "name"))
          and raw["visual_sha256"] == row["visual_sha256"] and raw["color_sha256"] == link["color_sha256"]
          and Path(row["path"]).stem == row["name"] and raw["raw_sha256"] == link["raw_sha256"], key)


def plan(root):
    src = captions.Sources(root, PINS)
    linked = m.index(src.rows(500, "SOURCES"), "identity")
    sources = src.rows(625, base.SOURCES)
    originals = m.index(src.rows(308, "ALL_SOURCES"), "identity")
    owners = {item[0] for item in PROGRAM.values()}
    held = {x["family"] for x in src.rows(625, base.HOLDS)}
    check(owners.isdisjoint(held | ledger.BANNED), "hold")
    subset = m.index([x for x in sources if x["owner"] in owners and not x["catalogue_id"]], "name")
    check(len(subset) == 49 and set(subset) == {x[1] for x in sequence()}, "independent source set")
    uses = Counter(x["mp4_sha256"] for x in sources)
    clips = []
    for key, name, chapter, role, hosts in sequence():
        product = PROGRAM[key]
        base.require_schedulable(product[0])
        x = subset[name]
        ref = originals[x["identity"]]
        check(x["owner"] == product[0] and uses[x["mp4_sha256"]] == 1, name)
        guard(x, ref, linked[x["identity"]], hosts)
        clips.append(dict(x, frames=int(x["frames"]), audio="absent", product=key, chapter=chapter,
                          role=role, hosts=ref["hosts"], raw_sha256=ref["raw_sha256"],
                          gameplay_position="NOT_ESTABLISHED", placement_credit=False))
    scans, counts = m.scan(clips, src.rows(625, base.CUTS), owners)
    check(counts == {z[0]: z[3] for z in PROGRAM.values()} and not any(x["alias"] for x in clips),
          "duplicate or missing cut")
    chapters = []
    for x in clips:
        key = x["product"]
        if not chapters or chapters[-1]["key"] != key or chapters[-1]["heading"] != x["chapter"]:
            chapters.append(dict(key=key, start=x["start_frame"], stamp=v.stamp(x["start_frame"]),
                                 heading=x["chapter"], end=x["start_frame"]))
        check(chapters[-1]["end"] == x["start_frame"], "discontinuous chapter")
        chapters[-1]["end"] = x["end_exclusive"]
    check(len(chapters) == 19 and Counter(bool(json.loads(x["hosts"])) for x in clips) ==
          {True: 33, False: 16}, "host stats")
    return src, clips, scans, chapters


def coverage(src, parts):
    selected = m.index(parts, "identity")
    sources, cuts = [], list(src.rows(625, base.CUTS))
    for x in src.rows(625, base.SOURCES):
        if x["identity"] in selected:
            z = selected[x["identity"]]
            check(not x["events"] and not x["catalogue_id"], "duplicate or placed")
            x = dict(x, material_state="CATALOGUED_UNPLACED", catalogue_id=z["product"], batch="v627")
        sources.append(x)
    for z in parts:
        cuts.append(dict(id=z["product"], batch="v627", name=z["name"], source_sha256=z["mp4_sha256"],
                         first=z["start_frame"], frames=z["frames"], dims="416x232/yuv420p",
                         frame_sequence=z["frame_sequence"]))
    check(len(m.index(cuts, "source_sha256")) == len({(z["dims"], int(z["frames"]), z["frame_sequence"])
          for z in cuts}) == 2076, "duplicate across prior releases")
    matched = {x["mp4_sha256"] for x in sources if x["catalogue_id"]}
    check({x["source_sha256"] for x in cuts if x["dims"] == "416x232/yuv420p"} == matched
          and len(matched) == 1008 and len(sources) == 3040, "source coverage")
    families = []
    by_owner = {x[0]: key for key, x in PROGRAM.items()}
    for x in src.rows(625, base.FAMS):
        if x["family"] in by_owner:
            ids = [k for k in x["material_groups"].split("|") if k]
            x = dict(x, material_groups="|".join(ids+[by_owner[x["family"]]]))
        families.append(x)
    unchanged = [base.HOLDS, base.EVENTS, base.TABLE, base.CHAPTERS, "记录/素材与场景待判"]
    tables = {k: src.rows(625, k) for k in unchanged}
    pending = [row for row in sources if row["material_state"] == "NO_EVENT_PLACEMENT"]
    check(len(pending) == 40 and len(selected) == 49 and len(families) == 116
          and sum(bool(x["events"]) for x in sources) == 1697, "population")
    tables.update({base.CUTS: cuts, base.SOURCES: sources, base.FAMS: families, "记录/其余未定位": pending})
    return tables


def page(src, groups):
    prior = src.path(625, "00_复看台.html").read_text("utf-8")
    pre, sep, body = prior.partition('<script id="data" type="application/json">')
    text, close, post = body.partition("</script>")
    check(sep and close, "desk template")
    old = json.loads(text)
    check(len(old) == 116 and [g["key"] for g in old if g["filter"] == "new"] == ["M145"], "release order")
    joined = groups + old
    check(len(m.index(joined, "key")) == 119, "group key")
    data = json.dumps(joined, ensure_ascii=False).replace("<", "\\u003c")
    html = pre+sep+data+close+post
    for a, b in [("纯素材 108 组", "纯素材 111 组"), ("全部素材 108", "全部素材 111"),
                 ('新增素材 1</button>', '新增素材 4</button><button data-lane="extra">仅补篇 3</button>'),
                 ('return x.filter===lane;', 'if(lane==="extra")return x.filter==="new"&&x.key!=="M145";\n'
                  '  return x.filter===lane;')]:
        check(html.count(a) == 1, "template drift")
        html = html.replace(a, b)
    return html, joined


def stem(key):
    owner, title, _, _ = PROGRAM[key]
    return f"{key}_{title}_{owner}"


def update(src, parts, chapters, digests):
    target = src.root/OUT
    tables = coverage(src, parts)
    rows, roster, groups = [], [], []
    for key, (family, title, desc, frames) in PROGRAM.items():
        label = stem(key)
        name = label+".mp4"
        item = {"分P名": label, "分P简介": desc, "文件名": name, "系列": family, "批次": "v627 补篇",
                "帧数": frames, "时长": v.stamp(frames), "原生画幅": "416x232", "来源": PARTS+".csv",
                "方法": "stream_copy", "SHA256": digests[key], "状态": "待复看，未授权上传", "上一入口": ""}
        rows.append(item)
        url = quote("MATERIAL/"+name)
        roster.append(dict(group=key, family=family, category="material", title=label, edition="material",
                           frames=frames, dimensions="416x232", description=desc, path=str(target/"MATERIAL"/name),
                           sha256=digests[key], url=url, technical_qa="PASS", human_record=item["状态"],
                           auto_upload="False"))
        groups.append(dict(key=key, family=family, title=title, kind="material", description=desc,
                           focus="按图层分别收录。点击下方按钮直接比较；未确定这些层在游戏中的触发位置。",
                           links={"material": url}, duration=v.stamp(frames), dims="416x232", filter="new",
                           jp_change=False, seek=[[z["start"], z["heading"]] for z in chapters if z["key"] == key]))
    for x in src.rows(625, base.MATERIAL):
        name = x["文件名"]
        path = src.folders[625]/"MATERIAL"/name
        check(path.name == name and path.is_file() and not path.is_symlink() and
              src.indices[625]["MATERIAL/"+name] == x["SHA256"], name)
        rows.append(dict(x, 方法="hardlink", 上一入口=str(path)))
    for x in src.rows(625, base.ROSTER):
        old = Path(x["path"])
        check(old.resolve() == (src.folders[625]/unquote(x["url"])).resolve() and
              x["auto_upload"] == "False" and x["technical_qa"] == "PASS", "old inventory")
        if x["category"] == "material":
            check(x["edition"] == "material" and old.parent == src.folders[625]/"MATERIAL", old)
            x = dict(x, path=str(target/"MATERIAL"/old.name))
        else:
            check(old.resolve().is_relative_to(src.folders[618]), old)
            v.check(old, x["sha256"])
        check((target/unquote(x["url"])).resolve() == Path(x["path"]).resolve(), "relative path")
        roster.append(x)
    html, groups = page(src, groups)
    index = m.index(roster, "url")
    for g in groups:
        for edition, url in g["links"].items():
            x = index[url]
            check(x["group"] == g["key"] and x["family"] == g["family"] and x["edition"] == edition
                  and v.stamp(int(x["frames"])) == g["duration"], "unbound link")
    blocked = ledger.BANNED | {q["family"] for q in tables[base.HOLDS]} | {"ac0910", "ac2202", "ac4907"}
    check(len(rows) == 111 and len(index) == len(m.index(roster, "sha256")) == 135 and
          sum(len(x["links"]) for x in groups) == 135 and
          all(not any(b in x["family"] or b in x["path"] for b in blocked) for x in roster), "release scope")
    tables.update({base.MATERIAL: rows, base.ROSTER: roster, PARTS: parts, CHAPTERS: chapters})
    total = sum(int(x["帧数"]) for x in rows)
    check(total == 171432 and total == sum(int(x["frames"]) for x in tables[base.CUTS] if x["batch"] != "old13"),
          "frames")
    shoot_record = src.doc(626, "SUMMARY")
    check(not shoot_record["render_allowed"] and shoot_record["new_media"] == 0, "not a new story")
    stats = dict(version=627, inputs=PINS, material_groups=len(rows), material_segments=1947, material_frames=total,
                 after_v625_groups=3, after_v625_frames=5870, after_v621_groups=4, after_v621_frames=9414,
                 previous_hardlinks=108, added_unplaced_sources=len(parts), unplaced_scope=89,
                 unplaced_review_remaining=40, unplaced_hosts=33, unplaced_no_named_edge=16,
                 new_scenes=0, groups=len(groups), files=len(roster), linked_language_files=24, film_groups=8,
                 hold=11, quarantine=5, all_native416_identities=3040, matched_distinct_mp4_416=1008,
                 unmatched_distinct_mp4_416=1927, direct_event_identities=1697, placed_unclassified=868,
                 no_bgm_exhausted=False, with_bgm=False, timing_approved=False, additional_approvals=0,
                 publication=False, entry_claim="independent catalogue only; no event or gameplay credit")
    return tables, stats, html


def handout(tables, stats, html):
    rows = tables[base.MATERIAL]
    guide = [
        "# 魔法纪录 · 当前复看", "",
        "[打开复看台](00_复看台.html)　[新增四组](01_新增4组.m3u8)　[看过标题后只看三组](02_补篇3组.m3u8)"
        "　[全部纯素材](03_纯素材111组.m3u8)　[投稿文案](第二辑投稿文案.txt)", "",
        "看过 107 组的，默认看这次的 4 组（05:13.800）。看过标题 M145 的，选「仅补篇 3」（03:15.667）。"
        "全部纯素材 111 组，含新组，不含第一辑的 13 组。长片另列 8 组、24 个版本。", "",
        "三组补篇是机台画面源文件的展示，不是按一局游戏的顺序播放，也没有补入假想音效。"
        "来源表能定位到 33 段所属的上层组件，另 16 段目前只有文件。它们都没有确定的事件位置。"
        "「独立层逐段来源」保留原始位置、哈希、帧数与图层关系。原 108 个素材只链接，不要原地改文件。", "",
        "投稿建议：第二辑若未发，可参考分P名与简介.csv；已用上批则只追加未用部分。"
        "这是与本地上版的差异，不是平台查重结论。文案、视频供所有者复看，未上传，未增加人工批准。", "",
        "暂缓 11、隔离 5。八千代模特拍摄另有纸面剪辑表，未放入片单。图层目录不替代剧情审查。"
        "如需回看上一版，打开同级 00_统一复看_v625_20261220 中的复看台。", ""]
    copy = ["魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投", "",
            "门扉打开的一瞬间，跳出来的是「発展」、调整屋，还是金色的 WIN？",
            "这一辑收的是《魔法纪录》街机版里平时一闪而过的画面。除了变身和武器演出，"
            "也能单独看到羽毛背后的光、同一则传闻的不同标题，还有长按时一路跳到＋300G的数字。",
            "想看角色动作可以从 M101 和 M142 开始。想看画面是怎么叠起来的，可以把 M127 和 M147 连着看。",
            "保留原始画幅，不加音乐或配音。有些层单独看很暗，叠回背景才会显出完整效果。"
            "各分 P 按用途整理，不是一次游戏实录。", "",
            "【若只发新增四组】",
            "这次收了六则传闻和天音姐妹的标题、五种门扉提示、白色与蓝色的羽翼，以及从＋5G到＋300G的加算字样。"
            "把同一种演出的不同样式放在一起，方便停下来慢慢看。无声，原始画幅。", "",
            "【置顶评论 · 以下时间按各自分 P 计算】"]
    for key in ["M145", *PROGRAM]:
        copy += ["", next(x["分P名"] for x in rows if x["分P名"].startswith(key+"_"))]
        if key == "M145":
            copy += [f'{z["stamp"]}　{z["heading"]} · {z["colour"]}' for z in tables[base.CHAPTERS]]
        else:
            copy += [f'{z["stamp"]}　{z["heading"]}' for z in tables[CHAPTERS] if z["key"] == key]
    copy += ["", "【标签】魔法纪录、魔法少女小圆、街机、游戏动画、游戏素材、万年樱、天音姐妹",
             "", "【全部分P名与简介】"]
    for x in rows:
        copy += ["", x["分P名"], x["分P简介"]]
    docs = {"00_复看台.html": html, "00_进度.md": "\n".join(guide), "第二辑投稿文案.txt": "\n".join(copy)+"\n",
            "记录/SUMMARY.json": json.dumps(stats, ensure_ascii=False, indent=2)+"\n"}
    for name, items in [("01_新增4组", rows[:4]), ("02_补篇3组", rows[:3]), ("03_纯素材111组", rows)]:
        docs[name+".m3u8"] = "#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return docs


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
    src, parts, scans, chapters = plan(root)
    dry, _, _ = update(src, parts, chapters, {k: "preview-"+k for k in PROGRAM})
    print("plan", len(parts), "plates", len(chapters), "chapters", sum(z["frames"] for z in parts), "frames",
          flush=True)
    if args.mode == "plan":
        return
    stage = target.with_name(".v627-"+uuid.uuid4().hex) if build else target
    if build:
        stage.mkdir()
        (stage/"记录").mkdir()
        (stage/"MATERIAL").mkdir()
    digests = {}
    for key, (_, _, _, length) in PROGRAM.items():
        dest = stage/"MATERIAL"/(stem(key)+".mp4")
        items = [x for x in parts if x["product"] == key]
        if build:
            v.remux(dest, items)
        out = v.probe(dest, length)
        v.verify_cuts(out, items, scans)
        digests[key] = out["sha256"]
    tables, stats, html = update(src, parts, chapters, digests)
    docs = handout(tables, stats, html)
    if build:
        for x in dry[base.MATERIAL][len(PROGRAM):]:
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
    print(args.mode, "PASS", stats["groups"], "groups", stats["files"], "files", v.sha(target/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
