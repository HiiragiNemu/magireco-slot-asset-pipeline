"""One #38 in the first-watch queue. Preserve v443 in place and link the other thirty groups."""
import argparse
from collections import Counter
from pathlib import Path

from . import build_ac5001_draw_collection as draw
from .audit_final_media_history import check, sha

delivery, history, geo, guide = draw.delivery, draw.history, draw.geo, draw.guide
watch, old = delivery.watch, delivery.old
V444 = "24109E3C034BC31D0E90CC5DC92AA7C668FDB7708201752C561B073DAFFCF196"
V450 = "B6086BA7E846E2240907DC50A4C1C3744C6BA2D4B50B7B33C861A72721DB9C85"
OUT = "native416_draw_inventory_v451_20261215"
NAME = "DELIVERY_v450_31groups_20261215"
FAMILIES = ("ac5001", "ac5101")
NOTICE = (
    "原生 416×232 人工验收｜31 组、67 份，首看 1:11:31.067。双击 00_每组只看一次.m3u8。\n"
    "与 v443 比只换第 38 组（8:38.133）。看过旧版的，建议看 0:00–0:15 和 8:10 到片尾。\n"
    "0:00 抽卡序章：听环彩羽报幕与音效，核对字幕；0:11.033 起原十章，画面未重压。\n"
    "8:13.933 起无声慢放：只展示导入的不同飞牌画面。不是缺音，也不是 36 遍完整游玩。\n"
    "十章和附录没有台词。日中版仅报幕有字幕。未实测所有图层与触发顺序，等待人工确认。\n"
    "如果上次看的是 v438，还请复核 41 小丘比的动作与轮盘。40 仅前景、41 仅主体演出。\n"
    "首看中文 18 组、无字幕 11 组、单份素材 2 组。版本切换见 01_按组查找.csv。\n"
    "10 组暂缓、5 系列隔离。不是上传清单，勿投稿；媒体是原件硬链接，勿原位修改。\n")


def check_report(q):
    check(q["title"] == draw.TITLE and q["source_body"] == draw.OLD and q["strict_no_bgm"]
          and q["automatic_qa"] == "PASSED" and q["families"] == list(FAMILIES)
          and not any(q[k] for k in ("runtime_exact", "human_approved", "publishable", "exhaustive"))
          and (q["intro"], q["body"], q["appendix"], q["frames"]) == (331, 14487, 726, draw.N)
          and len(q["chapters"]) == 12 and q["chapters"][1]["start_frame"] == 331
          and q["chapters"][-1]["start_frame"] == 14818, "not this review")
    z = geo.keyed(q["media"], "edition")
    qa = q["checks"]
    check(set(z) == set(qa) == {"none", "ja", "zh"} and len({x["sha256"] for x in z.values()}) == 3 and
          all(x["automatic_qa"] == "PASSED" and x["human_status"] == guide.HUMAN and x["frame_count"] == draw.N
              and x["audio_profile"] == "no_bgm" and x["publish_status"] == guide.STOP for x in z.values()),
          "invalid edition set")
    check(len({x["aac"] for x in qa.values()}) == len({x["access_units"] for x in qa.values()}) ==
          len({x["pts"]["pts_sha256"] for x in qa.values()}) == 1 and q["mix"]["voice"] == 1 and
          q["mix"]["se"] == 56 and not q["mix"]["bgm"] and all(
              x["pts"]["exact"] and len(x["sound"]["onsets"]) == 2 and
              all(not y["lag_samples"] for y in x["sound"]["onsets"]) and
              len(x["sound"]["body"]["similarity"]) == 45 and min(x["sound"]["body"]["similarity"].values()) > .98
              and x["sound"]["comparison_silence_peak"] < .002 for x in qa.values()), "sound or packet drift")
    for k, x in qa.items():
        text = x["picture"]["captions"]
        ratios = x["picture"]["contrast"]
        check((text is None if k == "none" else text["visible"] == 33 and not text["weak"]) and
              len(ratios) == 4 and all(.5 <= c["min"] <= c["max"] <= 1.5 and c["comparisons"] == 1681
                                       for c in ratios), "caption or comparison mismatch")
    return z


def replace(queue, families, revisions, bridge, edition, manifest, digest):
    prior = geo.keyed(queue, "group")
    original = prior["38"]
    check(original["edition"] == "none" and original["family"] == "ac5101" and original["sha256"] == draw.OLD
          and int(original["frame_count"]) == draw.draw.N and original["human_status"] == guide.HUMAN and
          original["publish_status"] == guide.STOP and edition["edition"] == "zh", "old chapter release")
    scope = geo.keyed(families, "family")
    check(scope["ac5101"]["status"] == "FIRST_WATCH_CARD_COMPOSITE_REVIEW"
          and scope["ac5101"]["sha256"] == original["sha256"] and
          scope["ac5001"]["status"] == "CLASSIFICATION_PENDING" and not scope["ac5001"]["path"]
          and not scope["ac5001"]["sha256"] and
          all(scope[f]["human_approved"] == scope[f]["publish"] == "False" for f in FAMILIES)
          and not set(FAMILIES) & {x["family"] for x in bridge}, "family already linked or blocked")
    path, new = edition["path"], edition["sha256"]
    record = dict(original, review_group_id="magia_draw_v450", title=draw.TITLE, event_container_count=81,
                  unique_complete_presentation_count=46, evidence_path=str(manifest), evidence_sha256=digest,
                  review_file=path, source_file=path, link_mode="index_only", samefile=True, fps=edition["frame_rate"])
    for k in record:
        if k in edition:
            record[k] = edition[k]
    prior["38"] = record
    links = []
    for f, note, status in (("ac5001", "one opening + 18 comparison intervals; 36 mapped rows",
                             "FIRST_WATCH_DRAW_PROLOGUE_REVIEW"),
                            ("ac5101", "ten chapters, 45 events, first cycles only",
                             "FIRST_WATCH_CARD_COMPOSITE_REVIEW")):
        scope[f] = dict(scope[f], status=status, path=path, sha256=new)
        links.append(dict(group=38, family=f, coverage=note, path=path, sha256=new,
                          human_approved=False, publish=False))
    revision = dict(group=38, family="ac5101", old_path=original["review_file"], old_sha256=draw.OLD,
                    replacement=path, sha256=new, frame_delta=draw.N-draw.draw.N,
                    reason="ADD_DRAW_INTRO_AND_SILENT_COMPARISON_RETAIN_BODY", approval=False, publish=False)
    return list(prior.values()), list(scope.values()), [*revisions, revision], [*links, *bridge]


def build(root):
    pins = {}
    earlier, pending, prior, issues, families, pairs = geo.readback(root, pins, delivery.OUT, V444, [
        "SUMMARY.json", "PENDING_SCOPE.csv", "GROUPS_BY_EDITION.csv", "BLOCKERS.csv", "FAMILY_SCOPE.csv",
        "GROUP_FAMILIES.csv"])
    previous, held, revisions = geo.readback(root, pins, guide.OUT, delivery.V443,
                                             ["FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv"])
    report, = geo.readback(root, pins, draw.OUT, V450, [draw.META])
    z = check_report(report)
    for lang, item in z.items():
        check(Path(item["path"]) == root/draw.OUT/draw.FILES[lang], "unexpected source")
    check(set(report["sidecars"]) == {"ac5001__ja.srt", "ac5001__zh.srt"}, "sidecars")
    for name, digest in report["sidecars"].items():
        history.link(pins, root/draw.OUT/name, digest)
    hub = root/watch.hub.HUB
    previous_root = hub/delivery.NAME
    check(hub.resolve(strict=True) == hub and previous_root.resolve(strict=True) == previous_root
          and str(previous_root) == earlier["delivery"], "wrong previous review")
    for key, digest in earlier["index_sha256"].items():
        history.link(pins, previous_root/key, digest)
    path = root/draw.OUT/draw.META
    first, scope, rev, members = replace(previous, families, revisions, pairs, z["zh"], path, pins[str(path)])
    todo = [x for x in pending if x["family"] != "ac5001"]
    check(len(todo) == 68 and Counter(x["state"] for x in todo) == dict(AUDIENCE_CODE_AUDIT=51,
          CLASSIFICATION_PENDING=17) and {x["family"]: x["state"] for x in todo} ==
          {x["family"]: x["status"] for x in scope if x["status"] in old.UNKNOWN}, "wrong pending")
    by_family = geo.keyed(scope, "family")
    blockers = old.reasons(by_family, held)
    check(history.csv_bytes(blockers) == history.csv_bytes(issues) and len(by_family) == 116
          and len(members) == 4 and all(x["path"] == by_family[x["family"]]["path"] and
          x["sha256"] == by_family[x["family"]]["sha256"] for x in members)
          and {x["family"] for x in scope if x["status"].startswith("FIRST_WATCH")} ==
          {x["family"] for x in first} | {x["family"] for x in members}, "unexpected family coverage")
    media = old.products(pins, first, held, rev, expected_count=97)
    before = [x for x in prior if x["group"] != "38"]
    untouched = [x for x in media if x["group"] != 38]
    check(len(before) == 94 and history.csv_bytes(untouched) == history.csv_bytes(before) and
          not any(x["sha256"] == draw.OLD for x in media), "unrelated file or previous release changed")
    groups, active = delivery.select(first, media, sizes=(18, 18, 29, 2), total_frames=128732)
    final = hub/NAME
    docs, links = delivery.render(final, groups, active, message=NOTICE)
    for rel, src in links.items():
        if not rel.name.startswith("38_"):
            previous_path = previous_root/rel
            check(not previous_path.is_symlink() and previous_path.samefile(src), "prior link changed")
    summary = dict(sources=len(scope), watch_families=33, watch_groups=len(groups), watch_mp4=len(active),
                   watch_frames=sum(x["frames"] for x in active if x["primary"]), pending=len(todo),
                   counts=Counter(s["status"] for s in scope), editions=Counter(x["edition"] for x in active),
                   first_watch_types=Counter(x["content_type"] for x in first), hold_groups=10,
                   hold_mp4=len(held), hold_frames=earlier["hold_frames"], quarantine=sorted(old.QUARANTINE),
                   delivery=str(final), index_sha256={k: sha(v) for k, v in docs.items()},
                   human_approved=False, upload=False, exhaustive=False, remaining_film_count=None,
                   revised_group=38, unchanged_groups=30, previous=str(previous_root), scope_note=
                   "46 units in #38: one intro, 45 old edits. Comparisons are not separate presentations.")
    records = draw.base.policy.outputs(summary, pins, GROUPS_BY_EDITION=media, PENDING_SCOPE=todo,
        BLOCKERS=blockers, GROUP_FAMILIES=members, FAMILY_SCOPE=scope, FIRST_WATCH=first, REVISIONS=rev, HOLDS=held)
    return final, docs, links, records


def run(root, mode):
    final, docs, links, records = build(root)
    delivery.publish(root/OUT, records, {}, mode)
    delivery.publish(final, docs, links, mode)
    print(mode, "97 checked; 31 groups, 67 files, 68 pending; #38 only")
    print(final, sha(docs[delivery.PLAYLIST]), sha(records["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
