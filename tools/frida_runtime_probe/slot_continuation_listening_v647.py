"""Audit event-local continuations. One offline listening item per recording, not one per cue."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from . import material_desk_v646 as desk

prev, base, check, index = desk.t.prev, desk.base, desk.check, desk.index
SPF = prev.audio.SPF
OUT = "slot_continuation_listening_v647_20261220"
PINS = {k: prev.PINS[k] for k in (320, 436, 445, 459, 472)}
PINS.update({
    471: ("ac0404_subtitle_layout_v471_20261216", "B51BE14D4FE29C4DCEF8DA0320B8F2ACE5C5BDFD8650BD7AF87C9D1303CC81D3"),
    605: ("native416_page_continuations_v605_20261217", "A679BD9F969BF6255A0D36AF08E3CCBBE03A8E550A7117B1781DF20F015BC4E4"),
    646: (desk.OUT.as_posix(), "31AC945037DE1342A133B17BED45865D35C04B02568360D8AD9B9A6C9A0EFE76"),
})

# Each pair is bound to the exact authored page, not a request label or a global speaker code.
# The same text can have different change points. Never use these as event-global SRT files.
WORDS = {
    "2959": ("公主的愿望", [
        ("お姫様は愛しい人ともう一度会うために", "公主为了再见心爱的人一面，"),
        ("城下町に暮らす人々の命を神様へ捧げてしまった", "竟把城堡下小镇居民的性命献给了神明。")]),
    "3046": ("神滨的异样", [
        ("今の神浜は何かがおかしい", "现在的神滨有些不对劲。"),
        ("みんなも気を付けて", "大家也都小心点。")]),
    "6379": ("一起做饭的照片", [
        ("あらぁ？ これはみんなでお料理した時の写真ね", "哎呀？这是大家一起做饭时拍的照片呢。"),
        ("また新しいメニューに挑戦してみようかしら", "要不要再试着做道新菜呢？")]),
    "6792": ("被遗弃的造物", [
        ("私は失敗作として破棄され", "我被当作失败品抛弃，"),
        ("この最果ての世界を創り上げた", "创造了这个位于尽头的世界。")]),
    "3560": ("迎战", [("しゃっしゃー！", "好嘞！"), ("倒されちゃいなよ！", "乖乖被我打倒吧！")]),
    "3562": ("最强的道理", [
        ("最強だからこそ私は勝つ！", "正因为我是最强的，所以我一定会赢！"),
        ("単純な話だよ", "就这么简单。")]),
    "2685": ("传闻的中心", [
        ("あれがウワサの中心？", "那就是传闻的核心？"),
        ("あれを壊せばいいの？", "把它破坏掉就行了吗？")]),
    "8631": ("回声里的话", [
        ("強く 強くならないと 何も見つけ出せない", "变强……不变得更强，就什么也找不到。"),
        ("耳を塞げ その目を閉ざせ 沈黙は命運を見定める", "捂住耳朵，闭上双眼。\n在沉默中看清命运。")]),
    "2697": ("独自获胜", [("やった… やったよ！", "成功了……我做到了！"), ("私１人でも倒せた", "我一个人也能打倒它了。")]),
    "3217": ("魔法少女例外", [
        ("普通はそうでしょうね", "一般来说是这样吧。"), ("魔法少女なら別だけど", "不过，魔法少女就另当别论了。")]),
    "6795": ("初次见面", [("はじめまして環いろはさん", "初次见面，环彩羽同学。"), ("私がアイです", "我就是爱。")]),
    "2722": ("绝不轻易放弃", [("くっ… 私…", "唔……我……"), ("簡単に死んだりしません！", "我才不会轻易死掉！")]),
    "9069": ("理想的世界", [
        ("理想の世界がなに？", "理想的世界又怎样？"), ("私達の怒りは 悲しみは", "我们的愤怒，我们的悲伤，"),
        ("都合がいい偽物となんて交換できたりしない！", "怎么能拿去换一个称心如意的假象！")]),
    "9071": ("约定", [("帰ってきていろは！", "回来吧，彩羽！"), ("約束したでしょ", "我们不是约好了吗？")]),
    "9082": ("归来", [("やちよさん", "八千代小姐，"), ("ただいまです", "我回来了。")]),
    "6455": ("还来得及", [
        ("エンブリオ・イブはまだ不完全", "胚胎伊芙还不完整，"), ("今ならまだ間に合うわ！", "现在还来得及！")]),
    "6457": ("总攻", [("攻撃を集中して！", "集中火力！"), ("みんなで総攻撃よ！", "大家一起发动总攻！")]),
}


def covering(voices, start, end):
    """Check all intersecting voices, including those which begin after the page change."""
    check(0 < start < end, "empty page")
    hits = [x for x in voices if int(x["start"]) < end*SPF and start*SPF < int(x["end"])]
    check(len(hits) == 1 and int(hits[0]["start"]) < start*SPF, "ambiguous recording")
    return hits[0]


def page_text(request, number, glyph):
    ja, zh = WORDS[request][1][number]
    check(ja == glyph["text"] and glyph["origin"] == "EXACT" and glyph["glyph_text"] == "True"
          and zh.strip() and glyph["needs_wording_evidence"] == "False", "source wording")
    return ja, zh


def timing(first, stop, start, n):
    check(0 <= start == (start//SPF)*SPF <= first*SPF < start+n and stop > first, "local time")
    return first-start//SPF, min(n, stop*SPF-start)


def unique(items, *cols):
    lookup = {tuple(x[k] for k in cols): x for x in items}
    check(len(lookup) == len(items), "non-unique "+str(cols))
    return lookup


def verified_inputs(src):
    retained = [x for x in src.rows(646, desk.t.OPEN) if x["status"] == "KEEP_TEXT"]
    held = {x["family"] for x in src.rows(646, base.HOLDS)} | desk.prior.b.policy.BANNED
    keys = unique(retained, "event", "host")
    events = {x["event"] for x in retained}
    check(len(keys) == 20 and len(events) == 19 and not {x["family"] for x in retained} & held, "review scope")
    for x in retained:
        check(x["family"] == x["event"].split("_")[0] and x["render"] == x["infer_voice"] == "False", "held")
        base.require_schedulable(x["family"])
    def read(n, table, **where):
        return [x for x in src.rows(n, table) if x["event"] in events and all(x[k] == v for k, v in where.items())]
    later = unique(read(605, "CONTINUATIONS"), "event", "host")
    check(keys.keys() == later.keys(), "missing continuations")
    all_cuts = index(read(320, "CUTS", role="primary"), "event")
    hosts = unique(read(320, "HOSTS", role="primary"), "event", "host")
    sites = unique(read(472, "SITES"), "event", "host")
    glyphs = index(src.rows(472, "PAGES"), "host")
    calls = unique(read(445, "AUDIO_SITES", bus="VOICE"), "event", "host")
    bindings = unique(read(459, "BINDINGS", bus="VOICE"), "event", "host")
    voices = unique(read(605, "VOICES"), "event", "host")
    check(calls.keys() == bindings.keys() == voices.keys() and len(calls) == 41, "incomplete voice context")
    by_event, sets = defaultdict(list), defaultdict(list)
    for k, x in voices.items():
        call, bind = calls[k], bindings[k]
        check(bind["bus"] == call["bus"] == "VOICE" and bind["blocked"] == call["render_allowed"] == "False"
              and bind["request"] == call["request"] == x["request"] and call["origin"] == bind["origin"] == "primary"
              and bind["projected"] == bind["nominal"] == x["start"] == call["start_sample"]
              and int(bind["length"]) == int(call["samples"]) == int(x["end"])-int(x["start"])
              and call["end_sample"] == x["end"] and call["host_sha256"] == x["sha256"]
              and call["sha256"] == bind["source_sha256"] == x["source"]
              and call["cut_sha256"] == all_cuts[k[0]]["sha256"], "voice context")
        by_event[k[0]].append(x)
    for k, row in later.items():
        given = keys[k]
        first, end = int(row["first"]), int(row["key_end"])
        hit = covering(by_event[k[0]], first, end)
        check(row["retrigger"] == row["promote"] == "False" and row["candidate"] in WORDS
              and row["candidate"] == hit["request"] and row["trigger"] == hit["host"]
              and row["trigger_sha256"] == hit["sha256"] and row["source_sha256"] == hit["source"]
              and row["host_sha256"] == given["host_sha256"] and given["first"] == row["first"]
              and row["start"] == hit["start"] and row["end"] == hit["end"]
              and row["cut_sha256"] == all_cuts[k[0]]["sha256"]
              and row["glyph_sha256"] == hashlib.sha256(glyphs[k[1]]["text"].encode()).hexdigest().upper()
              and hit["runtime_motion_match"] == "False", "unbound second page")
        sets[k[0], hit["host"]].append(row)
    clocks = index(src.rows(436, "CLOCKS"), "sha256")
    specs = {}
    for k in sets:
        call = calls[k]
        digest = call["sha256"]
        pair = Path(clocks[digest]["path"]), int(call["samples"])
        check(pair[1] == int(clocks[digest]["eos"]) and specs.setdefault(digest, pair) == pair, "recording key")
    check(len(specs) == 17 and len(sets) == 19 and {calls[k]["request"] for k in sets} == WORDS.keys(), "inputs")
    with ThreadPoolExecutor(max_workers=4) as pool:
        signals = dict(pool.map(prev.audio.decode, specs.items()))
    return sets, specs, signals, by_event, calls, sites, hosts, glyphs, all_cuts


def audit(src):
    sets, specs, signals, voices, calls, sites, hosts, glyphs, cuts = verified_inputs(src)
    sheets, summaries = [], []
    for key, tails in sets.items():
        ev, initial = key
        cut, call = cuts[ev], calls[key]
        start, limit, req = int(call["start_sample"]), int(cut["cut_frames"]), call["request"]
        digest = call["sha256"]
        signal, (path, n) = signals[digest], specs[digest]
        ordered = sorted(tails, key=lambda x: int(x["first"]))
        names = [initial]+[x["host"] for x in ordered]
        check(len(names) == len(WORDS[req][1]) and cut["cut_offset"] == "0", "incomplete sequence")
        previous_end = summed_gap = 0
        for i, host in enumerate(names):
            layer, site = hosts[ev, host], sites[ev, host]
            first, final = json.loads(layer["fields"])[:2]
            end = final+1
            g = glyphs[host]
            ja, zh = page_text(req, i, g)
            check(layer["address"] == cut["address"] and layer["layout_delta"] == "0"
                  and layer["status"] == site["status"] == "STRUCTURAL_KEY" and site["clock"] == "EVENT_LOCAL"
                  and site["source"] == "V320" and site["role"] == "primary"
                  and layer["start"] == site["first"] == str(first) and layer["key_offset"] == site["key_offset"]
                  and layer["sha256"] == site["sha256"] == g["sha256"]
                  and layer["calls"] == site["calls"] == ("0" if i else "1")
                  and g["request"] == site["request"] == ("" if i else req), "page binding")
            if i:
                x = ordered[i-1]
                check(x["host_sha256"] == layer["sha256"] and int(x["first"]) == first >= previous_end
                      and x["key_offset"] == layer["key_offset"] and end == int(x["key_end"])
                      and (end > limit) == (x["beyond_parent"] == "True"), "secondary page")
            else:
                check(first*SPF == start and call["host_sha256"] == layer["sha256"]
                      and call["key_offset"] == layer["key_offset"], "initial page")
            a, b = timing(first, end, start, n)
            gap = first-previous_end if i else 0
            summed_gap += gap
            sheets.append(dict(event=ev, request=req, page=i+1, host=host, first=first, key_end=end,
                               gap_before=gap, local_frame=a, local_end_sample=b, samples=n,
                               ja=ja, zh=zh, translation="v471" if req=="3046" else "draft",
                               source_sha256=digest, cut_sha256=cut["sha256"], host_sha256=layer["sha256"],
                               key_offset=site["key_offset"], original_call=site["request"],
                               beyond_parent=end > limit, voice_ends_early=end*SPF > start+n,
                               retrigger=False, scene_ready=False, human_approved=False))
            previous_end = end
        parent = prev.audio.measure(signal, start, limit*SPF)
        after = prev.audio.measure(signal, start, previous_end*SPF)
        overlap = sum(max(0, min(start+n, int(v["end"]))-int(v["start"]))
                      for v in voices[ev] if int(v["start"]) > start)
        summaries.append(dict(event=ev, request=req, label=WORDS[req][0], first=start//SPF, last_key_end=previous_end,
                              pages=len(names), gap_frames=summed_gap, path=str(path), source_sha256=digest,
                              samples=n, past_last_key=after["past"], nonzero_past_last_key=after["nonzero"],
                              parent_frames=limit, past_parent=parent["past"], nonzero_past_parent=parent["nonzero"],
                              next_voice_overlap_samples=overlap, runtime_confirmed=False, scene_ready=False))
    prior = src.rows(471, "PAGES")
    check([(x["host"], x["source_text"], x["source_zh"]) for x in prior if x["request"] == "3046"] ==
          [(x["host"], x["ja"], x["zh"]) for x in sheets if x["request"] == "3046"], "v471 text changed")
    check(len(sheets) == 39 and sum(x["voice_ends_early"] for x in sheets if x["page"] > 1) == 7
          and [x["event"] for x in sheets if x["beyond_parent"]] == ["ac0504_015"], "wrong time scope")
    return sheets, summaries


def run(root, mode):
    src = prev.captions.Sources(root, PINS)
    pages, items = audit(src)
    stats = dict(version=647, events=len(items), pages=len(pages), retained_continuations=20,
                 voice_files=len(WORDS), expected_playback_count=17, scope="source recording comparison only",
                 gap_frames=sum(x["gap_frames"] for x in items), beyond_parent=sum(x["past_parent"]>0 for x in items),
                 review_zh_drafts=37, existing_zh=2, render=False, approved=False, upload=False, pins=PINS)
    prev.audio.w.z.publish(root, OUT, mode, stats, {"PAGES": pages, "LISTEN": items})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = cli.parse_args()
    run(args.root.resolve(strict=True), args.mode)
