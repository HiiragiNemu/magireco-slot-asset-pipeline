"""Count review groups once and explain all 15 holds without changing media eligibility."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import build_native416_story_clock_review as release
from .audit_final_media_history import check, file_sha256, sha

geo, history = release.geo, release.history
OUT = "native416_release_backlog_v439_20261214"
V438 = "1F78C771E9B167E13354DDE7EE70A918E90E7BCAA9C727129125511D696A8F7B"
V309 = "036F007A413BFA343569237D41689FB69E48028506AA5DD28196E0183A753F53"
UNKNOWN = {"AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING"}
HOLD = {
    "ac7205": (1, "丘比新闻", "9次对白只有5份录音；相同正文的引入和音效并不完全相同。",
               "核对007引入、画框和音效相位，正文只保留一次。", "ac7205-shared-dialogue"),
    "ac1103": (2, "外送修行", "现有录屏是011→013，不是待核的012→013；005音效有效尾部超出对照约0.93秒。",
               "核对复活前景、次层替换和停声，不能截音或叠入另一个结局。", "ac1103-secondary-boundaries"),
    "ac1102": (3, "菲莉希亚牧场", "旧片含重复入口且次序有误；31条路线修订对照已保序，仍有7页听写。",
               "核对听写、014→015胜利叠层、入口底图和真实出声。", "ac1102-ranch-recut"),
    "ac1104": (5, "香蕉船对决", "014旧滤色使不透明暗部透底，016短层在显示窗口内播完。",
               "按遮罩复合，验证016结束后保持、循环还是隐藏。", "native416-layer-geometry"),
    "ac4903": (23, "Magius作战会议", "旧片7条路线倒序；新对照22条保序，开场底图、胜利效果未定。",
               "查两处加色效果及共用轮盘声1715。", "ac4903-editorial-control"),
    "ac6007": (24, "女王熊袭击", "三种胜利有共用画面和音效，重混对照仍依赖停声假设。",
               "查227帧是否停声、画面延续及5个缺名效果。", "ac6007-editorial-control"),
    "ac0915": (25, "Magius三人告知", "010/011按钮与012快门下方底图不明；对照仍有5个暗帧。",
               "核对第5层是否延续、动态数字和未加载定义。", "ac0915-editorial-control"),
    "ac4902": (26, "迎战神滨魔女群", "023/025按钮前景与024快门最初5帧的底图未证实。",
               "核对按钮前驱和动态数字，不用相邻章节当作底图。", "ac4902-editorial-control"),
    "ac4901": (27, "全路线演出", "旧片循环存在重复首帧、少取末帧；修订对照仍有54个按钮及18个快门前驱待核。",
               "核对前景是否继续播放，再决定哪些重复段可合并。", "ac4901-editorial-control"),
    "ac0917": (28, "里见灯花演说", "短版复用长版开头；对照第006段有34帧黑画面仍带声音。",
               "核对006/010底图、007补充段和声尾衔接。", "ac0917-editorial-control"),
}
QUARANTINE = {
    "ac0921": ("次回预告", "001旧样片末尾约9.99秒实质静音，后段画面在旧解析窗口之外。",
               "核实后段画面、预期对白和停声；no-BGM不因刻意去音乐而判失败。"),
    "ac6003": ("P16 八千代与美冬", "旧009把5843放在局部0；父时间已证为第29帧，后续对照补3页续句。",
               "对照009口型与进入010的边界，检查全路线覆盖及修订版人工验收。"),
    "ac6004": ("P17 拯救谣鹤乃", "旧片提前出声且漏3260；006第124帧起的7.899秒对白已经找回。",
               "复核整段对白、换页与口型，再对修订成片验收。"),
    "ac6005": ("P18 CU成功线", "旧片声字早于张嘴；后续父级证据只覆盖010→013→014。",
               "复核014画面层、口型和其他路线；不能外推全系列。"),
    "ac7204": ("结果卡与角色演出", "已有两部无声结果卡，不能代表带人物语音的完整演出。",
               "分开结果、故事和效果；复核017等7个事件的父时序与语音归属。"),
}


def verify_timing(pins, inputs):
    docs = {f: geo.pinned(pins, Path(inputs[f]["path"]), inputs[f]["sha256"])
            for f in ("ac6003", "ac6004", "ac6005")}
    p16, p17, p18 = docs.values()
    first, = [z for z in p16["events"]["ac6003_009"]["audio_cues"] if z["request_id"] == "5843"]
    missing, = [z for z in p17["events"]["ac6004_006"]["audio_cues"] if z["request_id"] == "3260"]
    check(first["old_child_local_start_ms"] == 0 and first["event_global_start_frame"] == 29 and
          first["event_global_start_ms"] == 967 and missing["old_manifest_row"] == "MISSING" and
          missing["event_global_start_frame"] == 124 and missing["official_ogg_duration_ms"] == 7899 and
          p17["recovered_missing_request"] == "3260", "P16/P17 correction drift")
    check(all(t["old_media_status"].startswith("QUARANTINED") and
              t["replacement_media_status"] == "HUMAN_PLAYBACK_REQUIRED" for t in (p16, p17))
          and p18["route"]["events"] == ["ac6005_010", "ac6005_013", "ac6005_014"]
          and p18["status"] == "PASS" and p18["route"]["meaning"] == "CU success", "do not promote")


def reasons(scope, held):
    check({f for f, t in scope.items() if t["status"] == "HOLD"} == set(HOLD) and
          {f for f, t in scope.items() if t["status"] == "QUARANTINED"} == set(QUARANTINE) and
          not set(HOLD) & set(QUARANTINE), "hold or quarantine drift")
    result = []
    for f, (n, title, issue, action, doc) in HOLD.items():
        rows = [z for z in held if z["family"] == f]
        check(len(rows) == 3 and {x["edition"] for x in rows} == set(release.LANG) and
              all(int(x["group"]) == n and x["status"] == "HOLD_REVIEW_AND_UPLOAD" for x in rows),
              "hold membership")
        result.append(dict(family=f, group=f"{n:02}", title=title, status="HOLD", reason=issue, next_action=action,
                           evidence=f"docs/research/2026-12-13-{doc}.md", review=False, publish=False))
    for f, (title, issue, action) in QUARANTINE.items():
        result.append(dict(family=f, group="", title=title, status="QUARANTINED", reason=issue, next_action=action,
                           evidence="docs/PROJECT_STATUS.md" if f in ("ac0921", "ac7204") else
                           "docs/research/2026-12-13-native416-adb-and-overlay-recheck.md", review=False, publish=False))
    return result


def probe(item):
    path = Path(item["path"])
    check(file_sha256(path) == item["sha256"], "product hash drift")
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,avg_frame_rate,nb_frames,sample_rate,channels",
        "-of", "json", str(path)]))["streams"]
    v, = [z for z in info if z["codec_type"] == "video"]
    audio = [z for z in info if z["codec_type"] == "audio"]
    check((v["width"], v["height"], v["avg_frame_rate"], v["codec_name"]) == (416, 232, "30/1", "h264")
          and (item["edition"] == "material" or len(audio) == 1) and len(audio) <= 1 and
          all((z["codec_name"], z["sample_rate"], z["channels"]) == ("aac", "48000", 2) for z in audio),
          "different encoding")
    n = int(v["nb_frames"])
    check(n > 0 and (not item["frames"] or n == item["frames"]), "wrong duration")
    return dict(item, frames=n, header_sha256=sha(history.json_bytes(info)))


def products(pins, first, held, rev, *, expected_count=92):
    items = []
    for q in first:
        f = q["family"]
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
        if q["edition"] == "zh":
            rows = history.read(Path(q["evidence_path"]))["media"]
            check(set(geo.keyed(rows, "edition")) == set(release.LANG), "missing edition")
        else:
            rows = [dict(edition=q["edition"], path=q["review_file"], sha256=q["sha256"])]
        for z in rows:
            primary = q["edition"] == z["edition"]
            check(not primary or (q["sha256"] == z["sha256"] and Path(q["review_file"]).samefile(z["path"])),
                  "primary drift")
            items.append(dict(group=int(q["group"]), family=f, edition=z["edition"], primary=primary,
                              status="FIRST_WATCH", frames=int(q["frame_count"]), sha256=z["sha256"],
                              path=z["path"], upload=False, approved=False))
    check({z["sha256"] for z in items}.isdisjoint({z["old_sha256"] for z in rev}), "superseded product")
    items.extend(dict(group=int(z["group"]), family=z["family"], edition=z["edition"], primary=False,
                      status="HOLD", frames=0, sha256=z["sha256"], path=z["path"], upload=False, approved=False)
                 for z in held)
    check(len(items) == len(geo.keyed(items, "sha256")) == expected_count and
          not any(z["family"] in QUARANTINE for z in items), "product scope")
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(probe, items))


def summarize(media):
    groups = {}
    for x in media:
        groups.setdefault(x["group"], []).append(x)
    check(set(groups) == set(range(1, 41)), "group missing")
    n = Counter()
    for key, rows in groups.items():
        held = key in release.watch.HOLD
        check(len({(x["family"], x["status"], x["frames"]) for x in rows}) == 1 and
              (rows[0]["status"] == "HOLD") == held and sum(x["primary"] for x in rows) == int(not held)
              and len(geo.keyed(rows, "edition")) == len(rows), "inconsistent group")
        n["hold_frames" if held else "watch_frames"] += rows[0]["frames"]
        n["hold_groups" if held else "watch_groups"] += 1
        n["hold_mp4" if held else "watch_mp4"] += len(rows)
    check(n["watch_frames"] == 102446 and n["watch_groups"] == 30 and n["watch_mp4"] == 62 and
          n["hold_mp4"] == 30 and n["hold_groups"] == 10, "old and current scopes mixed")
    return dict(n)


def build(root):
    pins = {}
    first, held, families, rev, prior = geo.readback(root, pins, release.OUT, V438,
        ["FIRST_WATCH.csv", "HOLDS.csv", "FAMILY_SCOPE.csv", "REVISIONS.csv", "SUMMARY.json"])
    prev = release.audit.vorbis.prior.six
    counts, baseline = geo.readback(root, pins, prev.COVER, prev.V342, ["FAMILIES.csv", "SUMMARY.json"])
    verify_timing(pins, baseline["inputs"])
    scope = geo.keyed(families, "family")
    check(len(scope) == 116 and set(scope) == set(geo.keyed(counts, "family")) and
          {x["family"] for x in first} == {k for k, x in scope.items() if x["status"].startswith("FIRST_WATCH")},
          "family roster")
    history.link(pins, root/release.watch.hub.HUB/release.NAME, prior["sha256"])
    issues = reasons(scope, held)
    media = products(pins, first, held, rev)
    summary = summarize(media)
    historical, = geo.readback(root, pins, "final_media_history_audit_v309_20261212", V309, ["MEDIA.csv"])
    pending = {k for k, x in scope.items() if x["status"] in UNKNOWN}
    matches = [x for x in historical if x["family"].split("_")[0] in pending and
               (x["width"], x["height"]) == ("416", "232")]
    hits = Counter(x["family"].split("_")[0] for x in matches)
    check(len(pending) == 71 and len(matches) == 19 and len(hits) == 15 and
          all(x["screen"] == "no_audio" for x in matches), "historical scope")
    for x in matches:
        history.link(pins, Path(x["canonical_for_audit"]), x["sha256"])
    check(not {x["sha256"] for x in historical if x["original_owner_receipt"] == "True"}.intersection(
          z["sha256"] for z in media if z["primary"]), "historical receipt intersects first watch")
    rows = []
    for z in counts:
        f = z["family"]
        if f in pending:
            rows.append(dict(family=f, state=scope[f]["status"], route_rows=z["route_rows"],
                             events=z["event_codes"], native_source_entries=z["static_native_sources"],
                             old_silent_material_files=hits[f], new_group_count="UNDETERMINED"))
    summary.update(sources=len(scope), counts=Counter(z["status"] for z in families), pending=len(rows),
                   pending_with_historical_silent_assets=len(hits), pending_with_no_v309_416_match=len(rows)-len(hits),
                   historical_silent_files=len(matches), groups_outside_first_watch=len(scope)-len(first),
                   first_watch_types=Counter(x["content_type"] for x in first), source_media_modified=False,
                   approved=False, upload=False, old_asset_is_not_a_finished_family=True,
                   scope="v438 native416 review and held releases only; not all formats or an estimate of film count")
    return release.legacy.br.speech.previous.policy.outputs(summary, pins, BLOCKERS=issues, GROUPS_BY_EDITION=media,
                                                          PENDING_SCOPE=rows)


def run(root, mode):
    out, target = build(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="ogg_origin_") as td:
            stage = Path(td)/OUT
            stage.mkdir()
            history.save(stage, out)
            stage.rename(target)
    if mode != "preflight":
        check(target.resolve(strict=True) == target and set(target.iterdir()) == {target/k for k in out} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == b for k, b in out.items()),
              "audit differs")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
