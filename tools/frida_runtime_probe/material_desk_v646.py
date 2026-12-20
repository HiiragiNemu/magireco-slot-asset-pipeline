"""Publish a single updated local desk. Stream copy one material reel; do not change prior films."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

from . import material_foreground_v646 as t

prior, base, check, v, index = t.desk, t.base, t.check, t.v, t.index
old, here = prior.old, prior.old.d.HERE
OUT = prior.OUT.parent/"00_统一复看_v646_20261220"
PREVIOUS = "350356DCF42FADFB227712A518E4053F42181C21A52ED300B990F68B3D06E1D9"
GUIDE = """# SLOT 复看台

双击同目录的 00_复看台.html。默认「本轮 17」共 23:41.067；看完上一批的只看首组 M177 即可，56.033 秒。共新增 16 组、补全 U173 一组，均为无声素材。

- M177 的魔法阵边框对应 M104 的两套演出。S 组第三种只有文件，保留给素材观众看，不猜触发场合。可另看 M103 的瞄准底片、M138 的拉杆背景和 M176 的传闻副屏。这里只展示独立图层，部分很暗，不代表游戏中的最终效果。
- M175、M176 是竖屏。前批 U173 补回 6 秒入场，末 2 秒与原版一致。第一辑 13 组、界面小件和动作对照不重复计数。
- 纯素材第二辑 140 组，2,912 段，147:55.533。全为原生大小、无声、每组一份，不追加语言后缀。4 组剧情、4 组玩法长片、1 组试审另计。合计 149 组、167 个主文件；每组看一版 181:06.900。
- 原创长片中选择 05《传闻讲述人》→「连读试审」。用现有无字版叠加双语二选一字幕，原有中文、日文按钮仍是旧版。五处同句翻页只延长上一页末尾，不移动下一页，不改字或录音。试审不改变 MP4，不能把它当作已修订的压制版。点击换页按钮可从上一句开头复听。也可在本地播放器打开 05 无字版，手动载入 记录/05_连续换页_zh.srt 或 记录/05_连续换页_ja.srt。
- 不收 TV 剪辑、编号 STORY、SP 回顾。优先推进 416×232 原创长片，玩法与纯素材单列。11 项暂缓、5 项隔离不变；无新增人工批准，未代投。不要原地编辑硬链接。

[本轮连播](01_本轮17组.m3u8) · [全部素材](MATERIAL/) · [分P名与简介](分P名与简介.csv) · [投稿文案](第二辑投稿文案.txt) · [新素材来源](记录/边框与提示来源.csv) · [逐页对照](记录/双语连续页对照.csv) · [隔离](暂缓与隔离.csv)
"""
STYLE = """
#screen.plate{aspect-ratio:512/416;max-height:58vh}
#screen::cue{color:#fff;background-color:rgba(0,0,0,.84)}
#trialMode{border-left:3px solid #80dac2;padding:4px 10px;margin:6px 0;color:#beffef}
#trialMode[hidden]{display:none}
"""
TRIAL = """
const reading=JSON.parse($("continuous").textContent);
let liveTrack=null;
function clearReading(){
  if(liveTrack){
    liveTrack.mode="hidden";
    for(const cue of Array.from(liveTrack.cues||[]))liveTrack.removeCue(cue);
    liveTrack.mode="disabled";liveTrack=null;
  }
  $("trialMode").hidden=true;
}
function installReading(language){
  if(!language)return;
  if(!window.VTTCue){$("warn").textContent="请用播放器打开无字版并载入连续换页 SRT。";return;}
  const track=Array.from(video.textTracks).find(x=>x.language===language)||
              video.addTextTrack("subtitles","连读试审 · "+names[language],language);
  liveTrack=track;
  track.mode="hidden";
  for(const [a,b,zh,ja] of reading){
    const cue=new VTTCue(a/30,b/30,language==="ja"?ja:zh);
    cue.line=-2;track.addCue(cue);
  }
  track.mode="showing";
}
function readingButtons(x,trial){
  if(x.key!=="05")return;
  for(const lc of ["zh","ja"]){
    const b=document.createElement("button");
    b.textContent="连读试审 · "+names[lc];b.dataset.preview=lc;
    b.setAttribute("aria-pressed",lc===trial);
    b.onclick=()=>{if(lc!==trial)play(x,"none",!video.paused,true,lc);};
    $("tracks").append(b);
  }
  if(trial){
    $("trialMode").hidden=false;
    $("trialMode").textContent="试审使用无字底片，切换字幕时原片不变。单独打开仅为无字版。";
  }
}
"""


def replace(text, original, new):
    check(text.count(original) == 1, original)
    return text.replace(original, new)


def page(src, product, rows, anchors, roster):
    html = src.path(644, here).read_text("utf-8")
    top, marker, data = html.partition('<script id="data" type="application/json">')
    raw, end, script = data.partition("</script>")
    groups = [product, *json.loads(raw)]
    urls = index(roster, "url")
    check(len(index(groups, "key")) == 149 and len(urls) == 167, "player scope")
    check(Counter(href for x in groups for href in x["links"].values()) == Counter(urls.keys()), "links")
    for x in groups:
        for edition, href in x["links"].items():
            info = urls[href]
            check((x["key"], edition, x["family"], x["kind"]) ==
                  (info["group"], info["edition"], info["family"], info["category"]), "player media")
        if x["key"] == "05":
            check(x["family"] == "ac0914" and x["kind"] == "gameplay_effect", "overlay scope")
            x["focus"] = "两种连读试审均补齐 5 处同句换页。点下方任一段，对比原版和试审；不替换原稿。"
            x["seek"] = [[s["first"], "换页 · "+s["zh"].rstrip("，、？")] for s in rows if s["extra_frames"]]
    check(groups[0]["seek"] == [[x["first"], x["heading"]] for x in anchors], "chapter order")
    packed = old.u.encoded([[x["first"], x["end"], x["zh"], x["ja"]] for x in rows])
    top = replace(top, "</style>", STYLE+"</style>")
    top = replace(top, "纯素材 139 组", "纯素材 140 组")
    top = replace(top, "全部素材 139", "全部素材 140")
    top = replace(top, '本轮 16（含补全 1）</button>',
                  '本轮 17（含补全 1）</button><button data-lane="overlay">新增边框与提示 1</button>')
    top = replace(top, '<div id="tracks" class="line"></div>', '<div id="tracks" class="line"></div>'
                  '<p id="trialMode" hidden></p><script id="continuous" type="application/json">'+packed+'</script>')
    script = replace(script, '["latest","side"].includes(x.filter)', '["latest","side","overlay"].includes(x.filter)')
    script = replace(script, 'function play(x,edition,resume,keep){', TRIAL+
                     'function play(x,edition,resume,keep,trial=""){\n  clearReading();'
                     '\n  video.classList.toggle("plate",x.key==="M177");')
    script = replace(script, 'if(t>0&&t<video.duration)', 'installReading(trial);\n    if(t>0&&t<video.duration)')
    script = replace(script, 'b.setAttribute("aria-pressed",k===edition);',
                     'b.setAttribute("aria-pressed",!trial&&k===edition);')
    script = replace(script, 'if(k!==edition){lang=k;', 'if(trial||k!==edition){lang=k;')
    script = replace(script, 'for(const button of $("queue").children)',
                     'readingButtons(x,trial);\n  for(const button of $("queue").children)')
    return top+marker+old.u.encoded(groups)+end+script


def audit(src):
    edits, anchors = t.material(src)
    cross = t.continuity(src)
    unused = t.no_calls(src)
    check(Counter(x["status"] for x in unused) == {"EMPTY_NO_CALL": 37, "CHECK_05": 21, "KEEP_TEXT": 20,
          "QUARANTINE": 17, "EXCLUDED": 11, "HOLD": 10, "OMITTED_ELLIPSIS": 3}, "no-call scope")
    return {t.TABLE: edits, t.ANCHORS: anchors, t.CHECK: cross, t.OPEN: unused}


def clip(stage, parts, build):
    with ThreadPoolExecutor(max_workers=4) as pool:
        scans = dict(zip((x["identity"] for x in parts), pool.map(old.w.source_images, parts), strict=True))
    path = stage/"MATERIAL"/(t.STEM+".mp4")
    if build:
        v.remux(path, parts)
    summary = old.w.verify_media(path, parts, scans)
    check(summary["audio"] == "absent" and summary["all_cuts_match"] and summary["frames"] == 1681
          and summary["dimensions"] == t.SIZE and summary["segments"] == 21, "stream copy")
    return summary


def content(src, patch, media):
    tables = {p[:-4]: src.rows(644, p[:-4]) for p in src.indices[644] if p.endswith(".csv")}
    tables.update(patch)
    tables[t.QA] = [media]
    target, old_dir = src.root/OUT, src.folders[644]
    parts, anchors = tables[t.TABLE], tables[t.ANCHORS]
    prior_catalog = t.prev.delivered(src)
    touched = []
    for row in parts:
        key = row["identity"]
        previous = prior_catalog[key]
        check(previous["disposition"] == "CHECK_CONTEXT" and previous["source_sha256"] == row["sha256"]
              and not any(previous[k] for k in ("pair", "panel", "cut_id", "target_cut", "owner_limit")),
              "existing material")
        touched.append(dict(previous, disposition="CURRENT_MATERIAL", prior_state="CHECK_CONTEXT",
                            cut_id=t.KEY, target_cut=t.KEY, target_start=row["start_frame"]))
    tables["记录/来源变更87"] = [*tables.pop("记录/来源变更66"), *touched]
    keys = index(touched, "identity")
    check(len(index(tables["记录/来源变更87"], "identity")) == 87, "update duplicates")
    tables["记录/待查其他画幅"] = remaining = [x for x in src.rows(645, "QUEUE") if x["identity"] not in keys]
    check(len(remaining) == 997 and Counter(x["check"] for x in remaining) == {
        "CHECK_EVENT_LAYER": 112, "CHECK_OTHER_PARENT": 710, "NONZERO_AUDIO": 33,
        "REFERENCE_ONLY": 62, "NO_DIRECT_EDGE": 80}, "outstanding inventory")
    name = media["file"]
    rel = "MATERIAL/"+name
    first = dict(group=t.KEY, family=t.FAMILY, category="material", title=t.STEM, edition="material",
                 frames=1681, dimensions=t.SIZE, description=t.INTRO, path=str(target/rel), sha256=media["sha256"],
                 url=quote(rel), technical_qa="PASS", human_record=old.w.h.desk.REVIEW, auto_upload="False")
    roster = [first]
    materials = [dict(分P名=t.STEM, 分P简介=t.INTRO, 文件名=name, 系列=t.FAMILY, 批次="v646 边框与提示",
                      帧数=1681, 时长=v.stamp(1681), 原生画幅=t.SIZE, 来源=t.TABLE+".csv", 方法="stream_copy",
                      SHA256=media["sha256"], 状态=first["human_record"], 上一入口="")]
    for x in tables[base.MATERIAL]:
        prev = old_dir/"MATERIAL"/x["文件名"]
        check(prev.parent == old_dir/"MATERIAL" and prev.is_file() and not prev.is_symlink() and
              src.indices[644]["MATERIAL/"+prev.name] == x["SHA256"], prev)
        materials.append(dict(x, 方法="hardlink", 上一入口=str(prev)))
    for x in tables[base.ROSTER]:
        path, item = Path(x["path"]), unquote(x["url"])
        check((old_dir/item).resolve() == path.resolve(), "previous url")
        if x["category"] == "material" or x["group"] == "S01":
            check(src.indices[644][item] == x["sha256"] and path.resolve().is_relative_to(old_dir.resolve()),
                  "local media")
            x = dict(x, path=str(target/item))
        else:
            check(path.resolve().is_relative_to(src.folders[618].resolve()), "external film")
            v.check(path, x["sha256"])
        check((target/item).resolve() == Path(x["path"]).resolve(), "relative url")
        roster.append(x)
    held = {x["family"] for x in tables[base.HOLDS]} | prior.b.policy.BANNED
    groups = prior.b.catalog(roster, held)
    check(len(index(materials, "文件名")) == 140 and sum(int(x["帧数"]) for x in materials) == 266266
          and sum(x["frames"] for x in groups) == 326007 and len(groups) == 149, "updated totals")
    tables[base.MATERIAL] = materials
    tables[base.ROSTER] = roster
    tables["记录/新增分组"] = prior.b.catalog([first], held)
    tables[base.CUTS] = [*tables[base.CUTS], *[
        dict(id=x["group"], batch="v646", name=x["name"], source_sha256=x["sha256"], first=str(x["start_frame"]),
             frames=str(x["frames"]), dims=x["dims"]+"/yuv420p", frame_sequence=x["sequence"]) for x in parts]]
    legacy = {x["group"]: x for x in src.rows(642, "MATERIAL") if x["collection"] == "FIRST_REFERENCE"}
    prior.b.partitions(tables[base.CUTS], index([x for x in roster if x["category"] == "material"], "group"), legacy)
    product = dict(key=t.KEY, family=t.FAMILY, title=t.TITLE, kind="material", description=t.INTRO,
                   focus=t.FOCUS, links={"material": first["url"]}, duration=v.stamp(1681), dims=t.SIZE,
                   filter="overlay", jp_change=False, seek=[[x["first"], x["heading"]] for x in anchors])
    html = page(src, product, tables[t.CHECK], anchors, roster)
    copy = src.path(644, "第二辑投稿文案.txt").read_text("utf-8")
    notes = "\n".join(x["stamp"]+" "+x["heading"] for x in anchors)
    key = "【置顶评论 · 以下时间按各自分 P 计算】"
    copy = replace(copy, key, key+"\n\n"+t.STEM+"\n"+notes)
    key = "【全部分P名与简介】"
    copy = replace(copy, key, key+"\n\n"+t.STEM+"\n"+t.INTRO+"\n")
    copy = replace(copy, "【只发界面与光效 14 组时】", "魔法阵是怎么一步步亮起来的？看完 M104 再看 M177，"
                   "可以把图案和边框分开看。彩羽瞄准时出现的文字、拉杆前景与 Magia 攻击的标题也放在这一组。"
                   "\n\n【只发界面与光效 14 组时】")
    check(all(x["分P名"] in copy for x in materials), "missing text")
    meta = src.doc(644, "记录/SUMMARY")
    meta.update(version=646, prior=644, groups=149, files=167, material_groups=140, material_cuts=2912,
                material_frames=266266, prior_material_hardlinks=139, added_material=[t.KEY],
                added_material_sha256={t.KEY: media["sha256"]}, other_dimensions_reviewed=1580,
                other_remaining=len(remaining), added_material_frames=1681, batch_frames=1681, batch_parts=21,
                added_chapters=15, pins=t.PINS, batch_decisions={"SHOWN": 21},
                other_decisions=Counter(meta["other_decisions"])+Counter(SHOWN=21),
                lifetime_current_frames=326007, prior_bookmark_sha256=PREVIOUS,
                source_updates="记录/来源变更87.csv", continuity_trial="05", sidecar_pages=42,
                changed_page_ends=5, covered_gap_frames=18, master_or_burned_video_changed=False)
    check(sum(meta["other_decisions"].values()) == 1580, "decision counts")
    docs = {here: html, "00_进度.md": GUIDE, "第二辑投稿文案.txt": copy,
            "记录/SUMMARY.json": json.dumps(meta, ensure_ascii=False, indent=2)+"\n"}
    for lang in ("zh", "ja"):
        name = f"记录/试审__{lang}.srt"
        docs[name] = src.path(644, name).read_text("utf-8")
        docs[f"记录/05_连续换页_{lang}.srt"] = t.subtitle(tables[t.CHECK], lang)
    for title, items in [("01_本轮17组", materials[:17]), ("02_竖屏2组", materials[1:3]),
                         ("03_纯素材140组", materials), ("04_界面与光效14组", materials[3:17]),
                         ("05_副屏与宝石10组", materials[17:27])]:
        docs[title+".m3u8"] = "#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in items)
    return tables, docs


def valid(stage, src, tables, docs):
    old.d.h.desk.verify(stage, tables, docs)
    for rel in old.d.h.s.PATHS.values():
        check((stage/rel).samefile(src.path(644, rel)), rel)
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
    src = t.prev.captions.Sources(root, t.PINS)
    patch = audit(src)
    parts = patch[t.TABLE]
    print("plan", len(parts), sum(x["frames"] for x in parts), len(patch[t.ANCHORS]), flush=True)
    if mode == "plan":
        return
    if mode == "build":
        check(not target.exists(), target)
        with TemporaryDirectory(prefix=".v646-", dir=target.parent) as tmp:
            stage = Path(tmp)
            (stage/"MATERIAL").mkdir()
            (stage/"记录").mkdir()
            tables, docs = content(src, patch, clip(stage, parts, True))
            for row in tables[base.MATERIAL]:
                if row["上一入口"]:
                    (stage/"MATERIAL"/row["文件名"]).hardlink_to(row["上一入口"])
            for rel in old.d.h.s.PATHS.values():
                (stage/rel).parent.mkdir(parents=True)
                (stage/rel).hardlink_to(src.path(644, rel))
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
        tables, docs = content(src, patch, clip(target, parts, False))
    valid(target, src, tables, docs)
    print(mode, "PASS", target, v.sha(target/"SHA256SUMS.txt"))


def point(root, expected, restore):
    target, link = root/OUT, root/old.u.BOOKMARK
    check(expected == v.sha(target/"SHA256SUMS.txt"), "stale hash")
    build(root, "verify")
    for folder, digest in ((root/prior.OUT, t.PINS[644][1]),):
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
    a, d = (quote(x.name+"/"+old.d.HERE).encode() for x in (prior.OUT, OUT))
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
