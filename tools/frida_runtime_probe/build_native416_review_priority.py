"""v610: separate numbered recaps and audition corrected ac7206 text. No media writes."""
import argparse
from collections import Counter
import os
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from . import audit_native416_review_desk as old
from .audit_final_media_history import check, sha
from .numbered_story_policy import DEFERRED, STORIES, classify

history, delivery = old.geo.history, old.fam.cmd.delivery
OUT = "native416_review_priority_v610_20261217"
MAIN = "00_主审_22组_v610"
LOW = "90_STORY编号播片_搁置_v610"
LEGACY = "C46E223762D9A0226D30B1A6056B6803F21AA599279F976CBD8866A5323683B1"
V458 = "9CAC88D252F29D564B9AD67BF40B834FF0E20F047CEDBB5BEDF5107A9D27E600"
V547 = "DBE882D0FC1713CA2D39E884A1A960902F8342DC70E211209821930E8D2F3353"
V436 = "5A858B564396D7EEAE2DEE46958BA4D56EBA7398ECD77F237229F00A8235E84F"
SRT = {"zh": "07_ac7206.zh.srt", "ja": "07_ac7206.ja.srt"}
# Transcriptions by ear, not official scripts. Bind precisely, never replace generic event labels.
HEARD = {
    "5322": dict(digest="6A0F51EC55C9FC3E0CE2EF94B2D3C03B04BC6CA0037B9CA33E39B7252BC07B45",
                 ja="アリナ・グレイ：それこそが本物のアートだよね。",
                 zh="阿莉娜·格雷：那才是真正的艺术，对吧？"),
    "5323": dict(digest="6B2293C1B30AAAE66E33CFCF5781C5289D3872C35315D60F88E8F660FAF8955B",
                 ja="アリナ・グレイ：あなた達とその翼共が\n描こうとしたピュアなレボリューションは、",
                 zh="阿莉娜·格雷：你们和那些羽翼\n想要描绘的那场纯粹的革命，"),
}


def partition(groups, cards, outputs):
    actual = {z["group"]: (z["dispatch"], z["family"]) for z in cards}
    check(len(cards) == 8 and actual == STORIES, "recheck numbered-story ownership")
    expected = {(z["group"], z["owner"], z["edition"]): z["sha256"] for z in outputs}
    low, main = [], []
    for g in groups.values():
        key = g["group"]
        if key in STORIES:
            dispatch, family = STORIES[key]
            check(g["families"] == [family] and classify(dispatch) == classify(family) == DEFERRED
                  and set(g["media"]) == {"ja", "zh", "none"}, "partial or wrong story group")
            for lang, media in g["media"].items():
                check(expected.pop((key, family, lang), None) == media["hash"], "story file mismatch")
            low.append(g)
        else:
            check(not any(classify(f) for f in g["families"]), "unexpected numbered-story admission")
            main.append(g)
    check(not expected and len(outputs) == 24 and len(main) == 22 and len(low) == 8
          and sum(z["frames"] for z in main) == 95422 and sum(z["frames"] for z in low) == 30459,
          "incomplete partition")
    return main, low


def srt_stamp(frame):
    seconds, ms = divmod((frame * 1000 + 15) // 30, 1000)
    minutes, s = divmod(seconds, 60)
    return f"{minutes//60:02}:{minutes%60:02}:{s:02},{ms:03}"


def srt(track):
    return "".join(f"{n}\n{srt_stamp(a)} --> {srt_stamp(b)}\n{text}\n\n"
                   for n, (a, b, text) in enumerate(track, 1)).encode("utf-8-sig")


def amend(root, pins, group):
    check(not group["tracks"] and group["families"] == ["ac7206"] and group["media"]["none"]["hash"]
          == "4B0FFF7245B6F3E662EA70137B5A91708444BD1D0A2A0E93A78162F1888CA32D", "wrong subtitle base")
    pages, voices = old.geo.readback(root, pins, "native416_review_page_bindings_v547_20261216",
                                     V547, ["PAGES.csv", "VOICES.csv"])
    source, = old.geo.readback(root, pins, old.trial.pg.OUT, old.trial.burns.V480, ["PAGES.csv"])
    clocks, = old.geo.readback(root, pins, "native416_vorbis_origin_v436_20261214", V436, ["CLOCKS.csv"])
    pages, voices, source = ([x for x in table if x["group"] == "7"] for table in (pages, voices, source))
    texts = {(x["page"], x["edition"]): x for x in source}
    check(len(pages) == len(voices) == 14 and len(texts) == len(source) == 28, "page loss")
    tracks = {"ja": [], "zh": []}
    audit = []
    for i, (p, v) in enumerate(zip(pages, voices, strict=True), 1):
        a, b = int(p["first"]), int(p["end"])
        req = p["request"]
        check(p["page"] == str(i) and all(v[k] == p[k] for k in ("event", "ordinal", "request", "host"))
              and int(v["sample"]) == a*1600 and (int(v["sample"])+int(v["samples"])+1599)//1600 == b
              and (not tracks["zh"] or tracks["zh"][-1][1] <= a) and 0 <= a < b <= group["frames"],
              "voice or clock mismatch")
        correction = HEARD.get(req)
        record = dict(page=i, event=p["event"], request=req, voice_sha256=v["sha256"], first=a, end=b,
                      changed=bool(correction), approval=False, timing_changed=False)
        if correction:
            check(correction["digest"] == v["sha256"], "recording changed")
            clock, = [c for c in clocks if c["sha256"] == v["sha256"]]
            check(clock["eos"] == v["samples"], "recording size changed")
            history.link(pins, Path(clock["path"]), v["sha256"])
            group["points"].append(dict(kind="text", event=p["event"], request=req, page=i,
                                        first=a, end=b, oldStart=a, oldEnd=b, frame=a, correction=True))
        for lang, track in tracks.items():
            z = texts[p["page"], lang]
            check((z["first"], z["end"]) == (p["first"], p["end"])
                  and sha(z["text"].encode()) == p[lang+"_sha256"], "subtitle baseline changed")
            text = correction[lang] if correction else z["text"]
            track.append([a, b, text])
            record["old_"+lang], record[lang] = z["text"], text
        audit.append(record)
    check([z["request"] for z in audit if z["changed"]] == ["5322"]*6 + ["5323"]
          and tracks["zh"][7][:2] == [798, 935], "unexpected caption targets")
    group.update(default="tz", tracks=tracks, supplemental=True)
    return audit


def desk_html(model):
    # Reuse the frozen v581 player, including the frame, seek and hold checks.
    # Require each anchor once so a future template revision cannot silently drop a change.
    template = old.TEMPLATE.read_text("utf-8")
    n_focus = sum(bool(g["points"]) for g in model)
    n_text = sum(bool(g["tracks"]) for g in model)
    changes = {
        "Slot · 长片复看台": "Slot · 主审复看台 v610",
        "<h1>长片复看台</h1>": "<h1>长片复看台 · 主审</h1>",
        "30 组 · 64 份": f"{len(model)} 组 · {sum(len(g['media']) for g in model)} 份",
        "每组一次 · 1:09:56": "每组一次 · 53:01",
        "全部长片与素材": "全部主审长片与素材",
        "有复看点 · 14 组": f"有复看点 · {n_focus} 组",
        "字幕试校 · 12 组": f"字幕试校 · {n_text} 组",
        'rows.length+" / 30"': 'rows.length+" / "+groups.length',
        'g.group==="07"?g.points[1]:g.points[0]': 'g.points.find(p=>p.request==="5323")||g.points[0]',
        'Math.max(point.end,point.oldEnd||0)+45':
            'point.request==="5323"?group.tracks.zh[point.page][1]+10:Math.max(point.end,point.oldEnd||0)+45',
        '点选后定位到变化处。切换原版与试校会保留时间并暂停。点“播放这段”可听前后文。':
            '点选后定位到变化处。切换版本会保留时间并暂停。点“播放这段”可听前后文。',
        'const b=button(host,names[key],': '''const labels=group.supplemental?
        {tz:"补全 · 中",tj:"补全 · 日",zh:"旧中 · 缺句",ja:"旧日 · 缺句"}:{};
      const b=button(host,labels[key]||names[key],''',
        "for(const key of Object.keys(names))": 'for(const key of (group.supplemental?["tz","tj","none","zh","ja"]:Object.keys(names)))',
        "function details(p){": '''function details(p){
  if(p.correction)return "录音 "+p.request+" · "+(p.request==="5323"?"补全后半句":"补全句尾语气")+
    "（听校稿）\\n"+group.tracks.zh[p.page-1][2]+"\\n"+group.tracks.ja[p.page-1][2];''',
        '$("version").textContent=trial?': '''$("version").textContent=group.supplemental && key!=="none"?
    (trial?"下方显示补全听校稿，沿用无字幕原片。单独打开视频不带外挂字幕。":"旧内嵌字幕缺句，仅供对比。请选择上方补全版。"):trial?''',
        "本地复看 · v483 原片": "主审 v610 · 编号 STORY 播片已单列搁置，不进入下一组。<br>v483 原片",
    }
    for key, value in changes.items():
        check(template.count(key) == 1, "review template changed: "+key)
        template = template.replace(key, value)
    return old.data_html(template, model)


def bind_lane(root, groups, files, deferred):
    base = root/old.HUB
    folder = base/(LOW if deferred else MAIN)
    original = base/"DELIVERY_v483_30groups_20261216"
    rows, order, links = [], [], {}
    playlist = ["#EXTM3U"]
    for g in groups:
        key = g["group"]
        title = g["title"]
        number = STORIES[key][0][-1] if deferred else ""
        if deferred:
            title = "STORY"+number+" · "+title
        category = "编号 STORY 播片" if deferred else g["kind"]
        state = "低优先级 · 搁置生产与主审" if deferred else "待人工复看"
        line = dict(组号=key, 标题=title, 类别=category, 时长=g["duration"], 状态=state,
                    首看="", NONE="", ZH="", JP="", MATERIAL="", 字幕说明="")
        for lang, media in g["media"].items():
            f, = [f for f in files if f["group"].zfill(2) == key and f["edition"] == lang]
            src = Path(f["path"])
            rel = src.relative_to(original)
            if deferred:
                rel = Path(old.LANG[lang])/("STORY"+number+"_"+src.name)
            check(f["sha256"] == media["hash"] and rel not in links, "ambiguous media")
            links[rel] = src
            path = folder/rel
            media["src"] = "../"+quote(path.relative_to(root).as_posix(), safe="/")
            line[old.LANG[lang]] = str(path)
            compare = key == "07" and lang in ("ja", "zh")
            first = not deferred and lang == ("none" if key == "07" else g["default"])
            if first:
                line["首看"] = str(path)
                playlist.extend([f"#EXTINF:{g['frames']/30:.3f},{key} · {title}", rel.as_posix()])
            if key == "07" and lang == "none":
                line["字幕说明"] = "复看台默认补全中文，NONE 旁附中日听校稿。旧内嵌中日版缺句，仅对照。"
                for code, name in SRT.items():
                    sub = rel.with_suffix(".srt" if code == "zh" else ".ja.srt")
                    links[sub] = root/OUT/name
            rows.append(dict(组号=key, 标题=title, 类别=category, 版本=old.LANG[lang], 首看=first, 帧数=g["frames"],
                             时长=g["duration"], 分辨率="416x232", 人工状态=state, 投稿="否", 路径=str(path),
                             来源=str(src), SHA256=f["sha256"], 方式="hardlink",
                             字幕="缺句旧版 · 仅供对比" if compare else line["字幕说明"] if key == "07" else ""))
        check(bool(line["首看"]) != deferred, "wrong playback selection")
        order.append(line)
    docs = {"01_按组查找.csv": history.csv_bytes(order),
            f"02_全部{len(rows)}个版本.csv": history.csv_bytes(rows)}
    if deferred:
        note = ("编号 STORY 播片（长篇介绍、框内动画）仅留档。低优先级，暂停生产、不进入主审。"
                "按版式分组，不代表已证实动画来源。第 39 组为双章合辑，仅计一组。")
    else:
        note = ("主审 22 组。按组号跳号是正常的。请用上一级的 00_长片复看台_v581.html（现为 v610）。\n"
                "第 07 组从 NONE 载入日中外挂试校。播放列表的播放器须支持 SRT，旧内嵌版有漏句。\n"
                "编号 STORY 已独立搁置。历史 30 组目录仅作核对。所有版本均待人工验收。")
        check(len(playlist) == 1+2*len(groups), "playlist size")
        docs["00_每组只看一次.m3u8"] = ("\n".join(playlist)+"\n").encode("utf-8-sig")
    docs["00_说明.txt"] = (note+"\n同盘硬链接，勿原地编辑。未获本批投稿许可。\n").encode("utf-8-sig")
    return folder, docs, links, rows


def build(root):
    pins = {}
    history.link(pins, root/old.OUT/old.PAGE, LEGACY)
    groups, files = old.inventory(root, pins)
    old.captions(root, pins, groups, files)
    old.picture_points(root, pins, groups)
    cards, outputs = old.geo.readback(root, pins, "native416_story_exits_v458_20261216", V458,
                                      ["STORIES.csv", "OUTPUTS.csv"])
    main, low = partition(groups, cards, outputs)
    changes = amend(root, pins, groups["7"])
    for g in main:
        g["points"].sort(key=lambda p: p["frame"])
    active = bind_lane(root, main, files, False)
    later = bind_lane(root, low, files, True)
    check(len(active[3]) == 40 and len(later[3]) == 24 and
          len({f["SHA256"] for f in active[3]+later[3]}) == 64, "missing or overlapping edition")
    scope, = old.geo.readback(root, pins, old.hub.hub.OUT, old.hub.V483, ["FAMILY_SCOPE.csv"])
    active_ids = {f for g in main for f in g["families"]}
    for row in scope:
        family = row["family"]
        old_status = row.pop("status")
        lane = ("MAIN_REVIEW" if family in active_ids else DEFERRED) if old_status.startswith("FIRST_WATCH") else old_status
        row.update(previous=old_status, status=lane, priority_rule=classify(family) or "", render_allowed=False)
    counts = Counter(x["status"] for x in scope)
    check(counts == {"MAIN_REVIEW": 24, DEFERRED: 8, "HOLD": 11, "QUARANTINED": 5,
                     "CLASSIFICATION_PENDING": 17, "AUDIENCE_CODE_AUDIT": 51}, "status drift")
    summary = dict(pause=True, main_groups=len(main), main_editions=len(active[3]), main_frames=95422,
                   main_types=Counter(z["kind"] for z in main), deferred_groups=len(low),
                   deferred_editions=len(later[3]), deferred_frames=30459, family_counts=dict(counts),
                   caption_review="07 / 5322 x6 + 5323 x1 / JA+ZH listening drafts; same audio and frames",
                   points=Counter(p["kind"] for z in main for p in z["points"]), prior_entry_sha256=LEGACY,
                   entry=str(root/old.HUB/old.ENTRY), main=str(active[0]), deferred=str(later[0]),
                   render_allowed=False, upload=False, human_approved=False, tv_provenance_verified=False,
                   folder_indexes={str(folder/name): sha(data) for folder, docs, _, _ in (active, later)
                                   for name, data in docs.items()})
    docs = old.fam.stages.policy.outputs(summary, pins, FAMILY_SCOPE=scope, CAPTIONS_07=changes,
                                        NUMBERED_STORY=[dict(group=k, dispatch=d, owner=f,
                                                            title_card="STORY"+d[-1], action=DEFERRED)
                                                        for k, (d, f) in STORIES.items()])
    docs[old.PAGE] = desk_html(main)
    docs.update({name: srt(groups["7"]["tracks"][lang]) for lang, name in SRT.items()})
    del docs["SHA256SUMS.txt"]
    docs["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(docs.items())).encode()
    return docs, (active, later)


def switch(entry, before, after):
    """Replace only the hub link. Never truncate the inode shared by an immutable release."""
    check(not entry.is_symlink() and entry.samefile(before), "entry changed")
    if entry.samefile(after):
        return
    tmp = entry.with_name(".v610-"+uuid4().hex+".tmp")
    tmp.hardlink_to(after)
    try:
        check(entry.samefile(before) and tmp.samefile(after), "entry changed during publication")
        os.replace(tmp, entry)
    finally:
        if tmp.exists() and not tmp.is_symlink() and tmp.samefile(after):
            tmp.unlink()
    check(entry.samefile(after), "review link publication failed")


def run(root, mode):
    check(mode in {"dry-run", "save", "verify", "rollback"}, "unknown action")
    home = root/old.HUB
    entry, prior, latest = home/old.ENTRY, root/old.OUT/old.PAGE, root/OUT/old.PAGE
    check(home.resolve(strict=True) == home and prior.resolve(strict=True) == prior and
          entry.resolve(strict=True) == entry and not entry.is_symlink(), "redirected review entry")
    check(entry.samefile(prior) or (latest.is_file() and entry.samefile(latest)), "unknown review entry")
    docs, lanes = build(root)
    publish_mode = "verify" if mode == "rollback" else mode
    delivery.publish(root/OUT, docs, {}, publish_mode)
    for folder, indexes, links, _ in lanes:
        delivery.publish(folder, indexes, links, publish_mode)
    if mode == "save" and entry.samefile(prior):
        switch(entry, prior, latest)
    if mode == "rollback" and entry.samefile(latest):
        switch(entry, latest, prior)
    if mode != "dry-run":
        check(entry.samefile(prior if mode == "rollback" else latest)
              and sha(prior.read_bytes()) == LEGACY and latest.read_bytes() == docs[old.PAGE], "entry mismatch")
    print(mode, "main=22/40 deferred=8/24 source=64 hold=11 quarantine=5 caption07=14x2",
          "index_sha256="+sha(docs["SHA256SUMS.txt"]), "entry_sha256="+sha(entry.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify", "rollback"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
