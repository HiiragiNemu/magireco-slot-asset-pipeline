"""Layer collections and timed-reading aids for previously supplied videos. No game triggers."""
from collections import Counter, defaultdict
from pathlib import Path

from . import slot_material_crosscheck_v645 as prev
from . import slot_caption_tail_v622 as timing

desk, check, index = prev.desk, prev.check, prev.index
v, base = desk.v, desk.base
PINS = {n: prev.PINS[n] for n in (472, 633, 642, 644)}
PINS.update({618: timing.PINS[618], 622: (timing.OUT, "C5BE773F9A257E7945F55BFEFEF7A8F7B55FE1815B6755097F87024FF41A2010"),
             645: (prev.OUT, "3D3DEDCA089BCBB3B06FB1FFA2B83972B33257335AC2C9F55EA06A22524AA61C")})
TABLE = "记录/边框与提示来源"
ANCHORS = "记录/边框与提示定位"
QA = "记录/边框与提示验片"
CHECK = "记录/双语连续页对照"
OPEN = "记录/无新语音的字幕位"
SIZE, KEY = "512x416", "M177"
TITLE = "魔法阵边框、瞄准提示与Magia攻击标题"
FAMILY = "ac0905+ac1204+ac2101+ac2203+ac5101"
STEM = KEY+"_"+TITLE+"_ac0905等"
INTRO = ("从魔法阵的两套边框开始，再看传闻的边光、瞄准字样与拉杆前景，最后是 Magia 攻击的标题。"
         "这 21 段是用来叠加的无声素材，不是完整剧情。可以对照 M104、M103 和 M138 看。")
FOCUS = "S 组第 3 种有独立文件，尚未确认出现位置；另两处复用第 4 种。颜色和透明效果以原场景为准。"
SINGLE = "ac0905_SU3_ef_waku_S_2"


def chapters():
    for scale in ("S", "L"):
        for n in ("0", "1", "2", "3"):
            name = "ac0905_SU3_ef_waku_"+scale+"_"+n
            yield ("魔法阵边框 "+scale+" · "+str(int(n)+1)+("（仅文件）" if name == SINGLE else ""), (name,))
    for label, name in (("传闻边光 · S", "ac1204_sub_EF_S"), ("传闻边光 · L", "ac1204_sub_EF_L"),
                        ("瞄准提示 · L", "ac2101_cz1_iroha_nerae_L_moji"),
                        ("瞄准提示 · 确定", "ac2101_cz1_iroha_nerae_kakutei_moji"),
                        ("挑战前景 · 拉杆", "ac2203_cz2_shouki_lev_front"),
                        ("挑战前景 · 按下", "ac2203_cz2_shouki_1on_front")):
        yield label, (name, name+"_LP")
    yield "Magia 攻击 · 标题", ("ac5101_attack_tittle",)


def gate(row, status, sites, held):
    host_names = row["hosts"].split("|")
    check(row["dims"] == SIZE and row["owner"] in FAMILY.split("+") and row["status"] == "CHECK_CONTEXT"
          and row["audio"] == "ABSENT" and row["hash_binding"] == "MEASURED" and int(row["pictures"]) > 1
          and row["approved"] == row["event_credit"] == "False" and row["serifu"] == "no"
          and row["canonical"] == row["identity"] and row["identity"] == status["identity"]
          and not (row["failure"] or row["restriction"]) and row["source_sha256"] == status["source_sha256"]
          and row["path"] == status["source_file"] and row["name"] == status["name"]
          and not prev.storage.restriction(row["owner"], host_names+[x["event"] for x in sites], held),
          "not a silent layer")
    base.require_schedulable(row["owner"])
    if row["name"] == SINGLE:
        check(not sites and status["assessment"] == "SELF_NAME" and host_names == [SINGLE], "not unplaced")
        return
    check(sites and status["assessment"] == "ALONGSIDE_416" and
          status["exception"] == "SCENE_OR_EFFECT_REVIEW" and set(host_names) == {x["host"] for x in sites},
          "mixed, unplaced or timed layer")
    for x in sites:
        check(x["held"] == "False" and x["coexists_416"] == "True" and int(x["concurrent_frames"]) > 0
              and x["role"] == "primary" and x["past_cut"] == x["past_parent"] == "0"
              and int(x["end"])-int(x["first"]) == int(row["frames"]) and x["source"] == row["name"],
              "incorrect event interval")


def material(src):
    queue = index(src.rows(645, "QUEUE"), "identity")
    selected = index([x for x in src.rows(633, "OTHER") if x["identity"] in queue
                      and (queue[x["identity"]]["assessment"] == "ALONGSIDE_416" or x["name"] == SINGLE)], "name")
    cuts = src.rows(644, base.CUTS)
    seen = {prev.storage.key(x) for x in cuts}
    hashes = {x["source_sha256"] for x in cuts}
    panels = {x["sequence"] for x in src.rows(644, desk.old.PANEL_INDEX)}
    held = {x["family"] for x in src.rows(644, base.HOLDS)}
    contexts, edits, anchors = defaultdict(list), [], []
    for x in src.rows(645, "CONTEXTS"):
        contexts[x["identity"]].append(x)
    pos = 0
    for heading, names in chapters():
        anchors.append(dict(group=KEY, first=pos, heading=heading, stamp=v.stamp(pos)))
        for name in names:
            row = selected.pop(name)
            key = row["identity"]
            uses = contexts[key]
            gate(row, queue[key], uses, held)
            signature = prev.storage.key(row)
            check(signature not in seen and row["source_sha256"] not in hashes
                  and row["frame_sequence"] not in panels, "duplicate")
            hashes.add(row["source_sha256"])
            seen.add(signature)
            n = int(row["frames"])
            edits.append(dict(group=KEY, heading=heading, name=name, identity=key, frames=n, start_frame=pos,
                              end_exclusive=pos+n, path=row["path"], sha256=row["source_sha256"], dims=SIZE,
                              audio=row["audio"], sequence=row["frame_sequence"], payload=row["payload_sequence"],
                              extra=row["extra"], hosts=row["hosts"], sites=len(uses),
                              event_keys="|".join(y["event"] for y in uses),
                              evidence="WITH_416" if uses else "NAME_ONLY", event_credit=False, approved=False))
            pos += n
    check(not selected and len(edits) == 21 and len(anchors) == 15 and len(seen) == len(hashes) == 3041
          and pos == 1681 and sum(x["sites"] for x in edits) == 86 and len({x["extra"] for x in edits}) == 1,
          "layer inventory")
    return edits, anchors


def assess(x, held):
    if x["origin"] != "EXACT":
        check(x["origin"] in {"EMPTY_NO_CALL", "OMITTED_ELLIPSIS"}, "unknown header")
        return x["origin"]
    f = x["family"]
    if f in desk.b.policy.QUARANTINE:
        return "QUARANTINE"
    if f in desk.b.policy.BANNED:
        return "EXCLUDED"
    if f in held:
        return "HOLD"
    return "CHECK_05" if f == "ac0914" else "KEEP_TEXT"


def no_calls(src):
    original = src.rows(472, "SITES")
    sheets = index(src.rows(472, "PAGES"), "host")
    held = {x["family"] for x in src.rows(644, base.HOLDS)}
    records = []
    for x in original:
        if x["request"]:
            continue
        page = sheets[x["host"]]
        check(x["calls"] == "0" and x["timing_permission"] == x["render_allowed"] == "False"
              and x["origin"] == page["origin"] and x["sha256"] == page["sha256"]
              and bool(page["text"]) == (x["origin"] != "EMPTY_NO_CALL"), "unpaired caption")
        records.append(dict(event=x["event"], family=x["family"], host=x["host"], first=x["first"],
                            status=assess(x, held), source=x["origin"], host_sha256=x["sha256"],
                            has_text=bool(page["text"]), infer_voice=False, render=False))
    check(len(original) == 2994 and len(records) == 119
          and Counter(x["source"] for x in records) == {"EMPTY_NO_CALL": 37, "EXACT": 79, "OMITTED_ELLIPSIS": 3},
          "caption inventory")
    return records


def extend(first, end, next_start, shared_recording):
    check(0 <= first < end and (next_start is None or next_start >= end), "overlap")
    if shared_recording:
        check(next_start is not None and next_start-end <= 6, "unverified gap")
        return next_start
    return end


def normalize(s):
    return "".join(s.split())


def continuity(src):
    """Report source-vs-current text and offer optional external reading on the clean master."""
    native = src.doc(618, "记录/MANIFEST")["programmes"]
    chapter, = [v for v in native if v["seq"] == "05"]
    check(chapter["family"] == "ac0914" and chapter["native"]["frames"] == 4184
          and chapter["audio_profile"] == "no_bgm" and chapter["technical_qa"] == "PASS", "wrong master")
    target = index([x for x in src.rows(644, base.ROSTER) if x["group"] == "05"], "edition")
    for lang in ("zh", "ja", "none"):
        product = target[lang]
        path = src.path(618, chapter["files"][lang])
        check(chapter["sha256"][lang] == product["sha256"] and path.samefile(product["path"])
              and chapter["aac_sha256"] == prev.captions.film.audio_hash(path), "wrong master, hash or audio")
        if lang != "none":
            qa = chapter[lang+"_check"]
            check(qa["sha256"] == product["sha256"] and qa["peak_pixels_gt_64"] == 0
                  and qa["frames"] == 4184 and qa["concurrent"] == 0, "burn evidence")
    pages = index([x for x in src.rows(618, "记录/双语逐页对照") if x["序号"] == "05"], "页")
    references = index(src.rows(472, "PAGES"), "host")
    sites = [x for x in src.rows(472, "SITES") if x["family"] == "ac0914"]
    voices = [x for x in src.rows(622, "VOICES") if x["sequence"] == "05"]
    windows = Counter((x["event"], x["request"], int(x["first"]), int(x["end_exclusive"]))
                      for x in src.rows(622, "WINDOWS") if x["version"] == "current"
                      and x["sequence"] == "05" and x["zone"] == "GAP")
    emitted, out, gaps = set(), [], Counter()
    for voice in voices:
        ev, req = voice["event"], voice["request"]
        candidates = sorted([s for s in sites if s["event"] == ev and s["request"] in ("", req)],
                            key=lambda x: int(x["first"]))
        check(voice["aac_sha256"] == chapter["aac_sha256"] and candidates[0]["request"] == req
              and int(voice["first_sample"]) % 1600 == 0, "voice alignment")
        event_start = int(voice["first_sample"])//1600-int(candidates[0]["first"])
        ids = voice["pages"].split("|")
        check(len(ids) == len(candidates), "missing page")
        for i, (num, site) in enumerate(zip(ids, candidates, strict=True)):
            text, original = pages[num], references[site["host"]]
            first, end = int(text["起帧"]), int(text["止帧不含"])
            token = ev, site["host"]
            check(token not in emitted and site["origin"] == "EXACT" and site["sha256"] == original["sha256"]
                  and int(num) == len(out)+1 and normalize(original["text"]) == normalize(text["日文"])
                  and text["中文"].strip() and text["日字SHA256"] == target["ja"]["sha256"]
                  and text["中文SHA256"] == target["zh"]["sha256"]
                  and first == event_start+int(site["first"]) and end <= 4184, "page provenance")
            emitted.add(token)
            same = i+1 < len(ids)
            following = int(pages[ids[i+1]]["起帧"]) if same else None
            after = extend(first, end, following, same)
            if after > end:
                check(int(voice["first_sample"]) <= first*1600 < after*1600 < int(voice["end_sample"]),
                      "outside recording")
                gaps[ev, req, end*1600, after*1600] += 1
            out.append(dict(page=int(num), event=ev, host=site["host"], recording=req,
                            no_new_call=not site["request"], first=first, prior_end=end, end=after,
                            extra_frames=after-end, ja=text["日文"], zh=text["中文"],
                            host_sha256=site["sha256"], ogg_sha256=voice["ogg_sha256"],
                            clean_sha256=target["none"]["sha256"], human_approved=False))
    check(len(out) == len(emitted) == len(sites) == len(pages) == 42 and len(voices) == 21
          and sum(x["no_new_call"] for x in out) == 21 and gaps == windows and sum(gaps.values()) == 5
          and sum(t["extra_frames"] for t in out) == 18 and all(x["end"] <= y["first"] for x, y in zip(out, out[1:])),
          "page loss or changed timing")
    return out


def subtitle(rows, lang):
    check(lang in {"ja", "zh"}, "language")
    track = [(x["first"], x["end"], x[lang]) for x in rows]
    return prev.captions.film.review.srt(track).decode("utf-8")
