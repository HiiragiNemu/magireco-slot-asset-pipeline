"""Read local evidence, check semantic coverage, publish only a navigable index (no media)."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import quote, unquote
import uuid

from . import material_native_v619 as m
from . import numbered_story_policy as tv
from . import slot_caption_review_v618 as c
from . import material_supplement_v613 as v

check = v.require
OUT = m.OUT.parent / "00_复看与总账_v620_20261220"
PINS = {**m.PINS, **{k: c.PINS[k] for k in (483, 604, 612)},
        606: ("native416_contiguous_planes_v606_20261217", "31D590160FF139A42D29D9117455110B0164226E422B70A6973CEAB153774032"),
        615: ("native416_edl_mix_audit_v615_20261220", "0115A37BA4A183B6ED19E6A4746AC65DC2524995463649F1A764477EB8ADD971"),
        618: (c.OUT.as_posix(), "47AB7F9477E7A0CDA7B71020158783701F94F3A7EFB4ABD5E464B9C1C32820E5"),
        619: (m.OUT.as_posix(), "C0B6D8B233AA613793B68A1E5FFEC7A59BC78F6F4B7306F42159D811CDFC5301")}
BANNED = tv.TV_ONLY | tv.HELD | v.EXCLUDED | {"ac7111"}
DEFER = {"ac5208", "ac5303"}
QUARANTINE = {"ac0921", "ac6003", "ac6004", "ac6005", "ac7204"}


def selector_links(rows, events):
    sites = defaultdict(list)
    visited = set()
    for x in rows:
        key = x["family"], x["row"]
        check(key not in visited and x["timeline_known"] == x["render_allowed"] == "False", key)
        visited.add(key)
        slots = {}
        for pair in x["assignments"].split("|"):
            slot, _, ev = pair.partition(":")
            check(slot.isdecimal() and slot not in slots and ev in events and
                  events[ev]["family"] == x["family"], key)
            slots[slot] = ev
            sites[ev].append(x["row"]+":"+slot)
        check(len(slots) == int(x["cells"]) and len(set(slots.values())) == int(x["distinct_events"]), key)
    check(sites.keys() == events.keys(), "orphan or missing event")
    for ev, x in events.items():
        check(sorted(sites[ev]) == sorted(x["selectors"].split("|")), ev)
    return sum(len(vs) for vs in sites.values())


def safety(source, indexed, blockers):
    owner = source["owner"]
    if indexed and indexed["batch"] == "old13":
        return "REFERENCE_ONLY"
    if owner in BANNED | blockers or source["disposition"] == "QUARANTINE":
        check(not indexed, "held media in review: " + owner)
        return "BLOCKED_OR_EXCLUDED"
    if indexed:
        check(indexed["dims"] == "416x232/yuv420p" and indexed["frames"] == source["frames"], owner)
        return "IN_MATERIAL"
    return ""


def audit_sources(src, blockers, segments):
    shown = m.index(segments, "source_sha256")
    linked = m.index(src.rows(493, "SOURCES"), "identity")
    aud = m.index(src.rows(500, "AUDIO"), "identity")
    binding = m.index(src.rows(500, "SOURCES"), "identity")
    all_sources = m.index(src.rows(308, "ALL_SOURCES"), "identity")
    check(len(all_sources) == 3040 and binding.keys() == linked.keys() and len(linked) == 1794
          and aud.keys() <= linked.keys() <= all_sources.keys(), "source groups")
    out = {}
    seen = set()
    for k, x in all_sources.items():
        mark = shown.get(x["mp4_sha256"])
        state = safety(x, mark, blockers)
        if mark:
            seen.add(x["mp4_sha256"])
        hit = linked.get(k, {})
        if hit:
            check(hit["mp4_sha256"] == binding[k]["mp4_sha256"] == x["mp4_sha256"] and
                  hit["events"] == binding[k]["events"] and hit["visual_sha256"] == x["visual_sha256"], k)
        signal = ("NOT_AUDITED" if not hit else "ABSENT" if k not in aud else
                  "SIGNAL" if int(aud[k]["nonzero"]) else "ZERO")
        if not state:
            if not hit:
                state = "OUTSIDE_PENDING_MATRIX"
            elif not hit["events"]:
                state = "NO_EVENT_PLACEMENT"
            elif signal == "SIGNAL":
                state = "AUDIO_REVIEW"
            elif x["owner"] == "ac7211":
                state = "ORIGIN_REVIEW"
            elif hit["owner_in_scope"] == "False":
                state = "SHARED_CONTEXT"
            else:
                state = "CHECK_MATERIAL_VS_SCENE"
        out[k] = dict(identity=k, owner=x["owner"], name=x["name"], frames=x["frames"], material_state=state,
                      catalogue_id=mark["id"] if mark else "", batch=mark["batch"] if mark else "",
                      source_decision=x["disposition"], events=hit.get("events", ""), embedded=signal,
                      mp4_sha256=x["mp4_sha256"], visual_sha256=x["visual_sha256"], alpha_sha256=x["alpha_sha256"],
                      path=x["path"], story_credit=False, render_allowed=False)
    check(seen == {s["source_sha256"] for s in segments if s["dims"] == "416x232/yuv420p"}, "416 segment join")
    return out


def audit_events(src, sources):
    events = m.index(src.rows(493, "EVENTS"), "event")
    selectors = src.rows(493, "SELECTORS")
    candidate = m.index(src.rows(604, "EVENTS"), "event")
    planes = m.index(src.rows(606, "EVENTS"), "event")
    linked = selector_links(selectors, events)
    check((len(events), len(selectors), linked) == (2966, 3940, 10825) and candidate.keys() == events.keys(),
          "selector coverage")
    check({ev for ev, x in candidate.items() if x["condition"] == "PLANNED"} == planes.keys(), "projection scope")
    relations = defaultdict(set)
    result = []
    for ev, x in events.items():
        ids = x["sources"].split("|") if x["sources"] else []
        info, mask = candidate[ev], planes.get(ev, {})
        check(x["family"] == info["family"] and x["render_allowed"] == info["render_allowed"] == "False"
              and (not ids) == ("NO_DIRECT_416" in info["prior"]) and len(set(ids)) == len(ids), ev)
        if mask:
            check(mask["render_allowed"] == "False" and mask["family"] == x["family"], ev)
        for k in ids:
            relations[k].add(ev)
        buckets = Counter(sources[k]["material_state"] for k in ids)
        result.append(dict(family=x["family"], event=ev, selectors=x["selectors"], sources=x["sources"],
                           source_count=len(ids), in_material=buckets["IN_MATERIAL"], reference_only=buckets["REFERENCE_ONLY"],
                           voice=x["voice"], se=x["se"], bgm_excluded=x["bgm_excluded"], issue=info["prior"],
                           condition=info["condition"], planned_frames=info["frame_count"],
                           extra=info["extra_frames"], unresolved_overlap=info["unresolved_overlap"],
                           text_without_call=info["text_without_call"], needs_backdrop=mask.get("needs_backdrop", ""),
                           pixel_projection=mask.get("projection_sha256", ""), timing_approved=False, render_allowed=False))
    check(relations == {k: set(x["events"].split("|")) for k, x in sources.items() if x["events"]},
          "source to event disagreement")
    return result, selectors, linked


def safe_path(root, version, rel):
    p = Path(rel)
    check(version in (618, 619) and not p.drive and not p.root and ".." not in p.parts
          and len(p.parts) == (2 if version == 619 else 3) and p.suffix.lower() == ".mp4"
          and ":" not in rel, rel)
    if version == 619:
        check(p.parts[0] == "MATERIAL" and not p.stem.lower().endswith(("__none", "__ja", "__zh")), rel)
    else:
        check(p.parts[0] in c.EDITIONS.values() and p.parts[1] in ("story", "gameplay_effect"), rel)
    base = root / PINS[version][0]
    dest = base / rel
    check(dest.resolve().is_relative_to(base.resolve()) and not dest.is_symlink(), rel)
    return dest


def files(src, blockers):
    main, new = src.doc(618, "记录/MANIFEST"), src.doc(619, "记录/SUMMARY")
    films = main["programmes"]
    materials = src.rows(619, "分P名与简介")
    versions = src.rows(618, "版本与上传建议")
    files = []
    groups = []
    def add(version, rel, digest, family, group, title, caption, language, review, frames, size, category):
        p = safe_path(src.root, version, rel)
        check(src.indices[version][rel] == digest and set(family.split("_")).isdisjoint(BANNED | blockers | DEFER),
              (rel, family))
        v.check(p, digest)
        uri = "../"+quote(PINS[version][0].split("/")[-1]+"/"+rel)
        check((src.root / OUT / unquote(uri)).resolve() == p.resolve(), p)
        files.append(dict(group=group, family=family, category=category, title=title, edition=language, frames=frames,
                          dimensions=size, description=caption, path=str(p), sha256=digest, url=uri,
                          technical_qa="PASS", human_record=review, auto_upload=False))
        return uri

    for p in films:
        seq, f = p["seq"], p["family"]
        check(p["audio_profile"] == "no_bgm" and p["technical_qa"] == "PASS" and
              not p["upload"] and not p["audience_exhaustion_claim"] and set(p["files"]) == set(c.EDITIONS), f)
        links = {}
        for lang, rel in p["files"].items():
            item = c.one(versions, 序号=seq, 版本=lang)
            check(item["系列"] == f and item["SHA256"] == p["sha256"][lang] and
                  rel.startswith(c.EDITIONS[lang]+"/"+p["kind"]+"/"), seq)
            links[lang] = add(618, rel, item["SHA256"], f, seq, p["title"], item["简介"], lang, item["人工记录"],
                              p["native"]["frames"], "416×232", p["kind"])
        zh = c.one(versions, 序号=seq, 版本="zh")
        groups.append(dict(key=seq, family=f, title=p["title"], kind=p["kind"], description=zh["简介"],
                           focus=zh["复看重点"], links=links, duration=zh["时长"], dims="416×232",
                           filter="films", jp_change=bool(p["changed_ja_pages"])))
    for x in materials:
        name, f = x["文件名"], x["系列"]
        key = name.partition("_")[0]
        link = add(619, "MATERIAL/"+name, x["SHA256"], f, key, x["分P名"], x["分P简介"], "material", x["状态"],
                   int(x["帧数"]), x["原生画幅"], "material")
        groups.append(dict(key=key, family=f, title=x["分P名"].split("_", 1)[1].rsplit("_", 1)[0],
                           kind="material", description=x["分P简介"], focus=x["批次"],
                           links={"material": link}, duration=x["时长"], dims=x["原生画幅"],
                           filter="new" if x["批次"].startswith("v619 ") else "prior", jp_change=False))
    check(len(files) == len({x["sha256"] for x in files}) == 128 and len(versions) == 24 and len(films) == 8
          and len(materials) == 104 and len(m.index(groups, "key")) == 112, "roster")
    for version in (618, 619):
        base = src.folders[version]
        expected = {str(base/p) for p in src.indices[version] if p.lower().endswith(".mp4")}
        check(expected == {str(p) for p in base.rglob("*.mp4")} ==
              {x["path"] for x in files if Path(x["path"]).is_relative_to(base)}, "unexpected video")
    check(Counter(x["filter"] for x in groups) == {"new": 22, "prior": 82, "films": 8}, "filters")
    return groups, files, main, new


def classify(f, status, films, pending, blockers):
    if f in blockers:
        check(status == blockers[f]["status"], f)
        return status, blockers[f]["next_action"]
    if f in tv.TV_ONLY or f in tv.HELD:
        return "NO_PRODUCTION_TV", "仅历史，排除复刻及编号 STORY"
    if f in films:
        check(status == "MAIN_REVIEW", f)
        return "SCENE_IN_REVIEW", "按复看组检查语言，不外推全路线穷尽"
    if f in pending:
        check(status == "MAIN_REVIEW", f)
        return "NONE_ORIGIN_CHECK", "核实原创性和完整性；无字幕不代表无声"
    if f in {"ac4001", "ac7118"}:
        check(status == "MAIN_REVIEW", f)
        return "MATERIAL_ONLY", "仅纯素材，不重复作为剧情"
    check(status in ("AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING"), f)
    focus = {"ac2202": "核 8056–58 的音效相对强度、1287 尾段与三档出口；不猜增益",
             "ac4907": "核 7268 的录音尾部与切换点，避免按画尾切断",
             "ac8000": "NEXT 与待续是转场，非完整剧情",
             "ac7111": "先核 STORY 版式，不生产",
             "ac0902": "无直连 416，核尺寸与跨系列引用"}
    return status, focus.get(f, "按事件条件核图层、时钟、选项覆盖与声音，不按选择表顺序拼片")


def families(src, groups, blockers, events):
    metadata = m.index(src.rows(604, "FAMILIES"), "family")
    films, material = {}, defaultdict(list)
    for item in groups:
        if item["kind"] == "material":
            material[item["family"]].append(item["key"])
        else:
            for f in item["family"].split("_"):
                check(f not in films, f)
                films[f] = item["key"]
    waiting = m.index(src.rows(612, "另外11组无字幕_仅索引"), "编号")
    desk = src.desk()
    for f, x in waiting.items():
        row = c.one(desk, 组号=x["复看组"], 版本="NONE")
        check(row["路径"] == x["当前入口"] and row["SHA256"] == x["原清单SHA256"], f)
        v.check(Path(row["路径"]), row["SHA256"])
    check(len(films) == 10 and len(waiting) == 11 and not (films.keys() & waiting.keys()), "groups not families")
    result = []
    base = m.index(src.rows(610, "FAMILY_SCOPE"), "family")
    by_fam = defaultdict(list)
    for e in events:
        by_fam[e["family"]].append(e)
    check(metadata.keys() == {f for f, x in base.items() if x["status"] in
                              ("AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING")}, "pending families")
    for f, row in base.items():
        label, todo = classify(f, row["status"], films, waiting, blockers)
        data = metadata.get(f, {})
        ee = by_fam[f]
        if data:
            check(len(ee) == int(data["all_events"]) and sum(bool(x["sources"]) for x in ee) == int(data["with_416"])
                  and sum(x["condition"] == "PLANNED" for x in ee) == int(data["planned"]), f)
        result.append(dict(family=f, baseline=row["status"], disposition=label, scene_group=films.get(f, ""),
                           material_groups="|".join(material[f]), audit_events=data.get("all_events", ""),
                           with_416=data.get("with_416", ""), provisional=data.get("planned", ""),
                           next_action=todo, auto_publish=False, exhausted=False))
    other = [x for x in src.rows(612, "中文10P_新旧对照与简介") if x["分辨率"] == "512×288"]
    check(len(result) == 116 and len(metadata) == 68 and {x["编号"] for x in other} == DEFER, "scope")
    return result, list(waiting.values()), other


def review_page(groups, *, total=104, added=22, copy=None):
    body = Path(__file__).with_suffix(".html").read_text("utf-8")
    def link(folder, name):
        return "../"+quote(folder.name+"/"+name)
    check(body.count("__GROUPS__") == 1, "template drift")
    return (body.replace("__COPY__", copy or link(m.OUT, "第二辑投稿文案.txt"))
            .replace("__TOTAL__", str(total)).replace("__NEW__", str(added))
            .replace("__MOVIE__", link(c.OUT, "版本与上传建议.csv"))
            .replace("__GROUPS__", json.dumps(groups, ensure_ascii=False).replace("<", "\\u003c")))


def desk(root):
    src = c.Sources(root, PINS)
    blockers = m.index(src.rows(483, "BLOCKERS"), "family")
    check(len(blockers) == 16 and {f for f, x in blockers.items() if x["status"] == "QUARANTINED"} == QUARANTINE
          and all(x["review"] == x["publish"] == "False" for x in blockers.values()), "blockers changed")
    groups, roster, main, new = files(src, set(blockers))
    segments = src.rows(619, "记录/片段总表含旧稿")
    sources = audit_sources(src, blockers.keys(), segments)
    events, selectors, linked = audit_events(src, sources)
    scope, waiting, other = families(src, groups, blockers, events)
    callouts = src.rows(615, "PAGES")
    cues = src.rows(615, "CUES")
    check(len(callouts) == 8 and len(cues) == 10 and {x["event"].split("_")[0] for x in cues} == {"ac2202","ac4907"},
          "trial scope drift")
    present = {x["mp4_sha256"] for x in sources.values() if x["catalogue_id"]}
    missing = {x["mp4_sha256"] for x in sources.values() if not x["catalogue_id"]}
    check(len(present) == 844 and len(missing) == 2091 and present.isdisjoint(missing), "source counts")
    conditions = Counter(x["condition"] for x in events)
    check(conditions["PLANNED"] == 169 and sum(bool(x["sources"]) for x in events) == 1641, "event coverage")
    counts = Counter(x["material_state"] for x in sources.values())
    pending = Counter(x["material_state"] for x in sources.values() if x["events"])
    check(sum(pending.values()) == 1697 and pending["IN_MATERIAL"] == 653 and pending["REFERENCE_ONLY"] == 59,
          "pending scope changed")
    totals = Counter(x["disposition"] for x in scope)
    check(totals["NO_PRODUCTION_TV"] == 9 and totals["HOLD"] == 11 and totals["QUARANTINED"] == 5, "boundary")
    stats = dict(version=620, families=totals, event_conditions=conditions, events=len(events), selector_rows=len(selectors),
                 selector_cells=linked, all_source_states=counts, placed_source_states=pending, source_identities=len(sources),
                 distinct_source_files=len(present)+len(missing), catalogued_mp4=len(present), unmatched_mp4=len(missing),
                 review_groups=len(groups), mp4=len(roster), material_groups=new["groups"], material_segments=new["segments"],
                 material_frames=new["total_frames"], new_material=new["added"], story_and_gameplay=main["groups"],
                 jp_changed_pages=main["corrected_pages"], human_approval_granted=False, published=False,
                 tv_excluded=sorted(tv.TV_ONLY | tv.HELD), deferred_512=sorted(DEFER), with_bgm_gated=True,
                 evidence=PINS, goal="active", no_bgm_complete=False, generated_media=0)
    by_owner = defaultdict(Counter)
    for x in sources.values():
        by_owner[x["owner"]][x["material_state"]] += 1
    coverage = [dict(owner=f, identities=sum(cc.values()), **{k: cc[k] for k in sorted(counts)})
                for f, cc in sorted(by_owner.items())]
    tables = {"复看文件": roster, "系列116项": scope, "事件条件2966项": events, "选择表3940项": selectors,
              "暂缓与隔离": list(blockers.values()), "无字幕11组待定": waiting, "512次序后置": other,
              "原生416来源": list(sources.values()), "素材按来源系列计数": coverage,
              "声音待核35项": [x for x in sources.values() if x["material_state"] == "AUDIO_REVIEW"]}
    guide = [
        "# SLOT · 原创与素材分开验收", "",
        "[打开复看台](00_复看台.html) · [逐文件清单](复看文件.csv) · [暂缓与隔离原因](暂缓与隔离.csv)", "",
        "默认先看 M120–141，22 组纯素材，16:40.433。第二个标签为全部 104 组（86:56.133），"
        "已含之前的 82 组。单份原生无声视频，无语言后缀。第一辑 13 组只参与对照。",
        "长片另列 8 组（剧情与玩法演出各 4），每组中文、日文、无字幕共 3 份，单版 32:28.267。"
        "先核阿莉娜 26.600–31.167 秒。日文修改 5 份，其余 19 份沿用。技术通过不是人工通过。",
        "104 + 8 = 112 个复看组，128 份 MP4；没有将素材、编辑试案、候选分段当成长片产量。"
        "无自动上传。文件、版本、旧位置与哈希详见各自目录，硬链接勿原地编辑。", "",
        "## 统计边界", "",
        "- 仅 v610 的 416 系列范围共 116 项。10 个系列组成 8 组；另 2 项已并入纯素材、11 项无字幕待查、"
        "9 项电视剪辑或编号 STORY 排除、11 暂缓、5 隔离、68 待核。不是游戏全部系列总数。"
        "SP 等 ac7112–17 也排除。ac7111 的版式待证。ac5208、ac5303 只列 512 次序后置索引。",
        "- 68 个待核系列涉及 2,966 个事件，其中 1,641 有直接 416 来源，169 有初步合成方案，"
        "其余 1,325 没有直连 416，不能据此判定没有动画。3,940 行选择表含 10,825 个位置，非播放表。",
        "- 3,040 个原生 416 来源身份对应 2,935 个源 MP4 哈希。844 个哈希命中在看或历史素材表，"
        "其余 2,091 个未匹配，不是待产片数。对照稿 U068 的 TV 片段、U073/U074 的 ac7204 仅作历史索引。",
        "- 其中 1,697 个身份在待核事件内实际有位置；653 个已在当前素材、59 个只在历史对照。"
        "另 985 个：908 待区分机台效果与剧情、35 带非零内嵌声、33 待确认原创、8 需核共享层、1 随原片暂缓。"
        "素材收录不改变场景的时序或对白验收结果。其他画幅不按此表估算。", "",
        "## 接续", "",
        "先核 416 原创信号和入口，独立整理未收的机台提示、玩法层与短素材。ac2202 对照 8056–58 的音效与换场；"
        "ac4907 核 7268 的录音尾段。P16–18 以及仅有局部时序的候选保持隔离。no-BGM 未穷尽；不启动有 BGM 生产。",
        "本地断点仅更新本项目。集成者负责提交；未修改远端、交接桥、模拟器或投稿状态。"
        "退回各自原入口即可；这里没有媒体副本。", ""]
    docs = {"00_复看台.html": review_page(groups), "00_进度.md": "\n".join(guide),
            "SUMMARY.json": json.dumps(stats, ensure_ascii=False, indent=2)+"\n"}
    return tables, docs


def verify(stage, tables, docs):
    expected = set(docs) | {k+".csv" for k in tables}
    sums = v.read_manifest(stage/"SHA256SUMS.txt")
    check(set(sums) == expected and expected | {"SHA256SUMS.txt"} == {f.name for f in stage.iterdir()}, "file drift")
    for rel, digest in sums.items():
        v.check(stage/rel, digest)
    for name, items in tables.items():
        check(c.read_csv(stage/(name+".csv")) == [{k: str(y) for k, y in x.items()} for x in items], name)
    for name, text in docs.items():
        check((stage/name).read_text("utf-8") == text, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root / OUT
    tables, docs = desk(root)
    if args.write:
        check(not target.exists(), target)
        stage = target.with_name(".v620-"+uuid.uuid4().hex)
        stage.mkdir()
        for name, items in tables.items():
            v.save_rows(stage/(name+".csv"), items)
        for name, text in docs.items():
            (stage/name).write_text(text, encoding="utf-8")
        lines = [f"{v.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())]
        (stage/"SHA256SUMS.txt").write_text("".join(lines), "utf-8")
        verify(stage, tables, docs)
        check(not target.exists(), target)
        stage.rename(target)
    verify(target, tables, docs)
    print("verified 112 review groups / 128 files, 116 families, 3040 native source IDs, 2966 events, 3940 selectors")
    print("PASS", v.sha(target/"SHA256SUMS.txt"), target)


if __name__ == "__main__":
    main()
