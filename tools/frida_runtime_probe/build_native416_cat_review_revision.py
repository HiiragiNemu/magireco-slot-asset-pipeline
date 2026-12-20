"""Remove only the three ac1101 editions from first watch. Keep v450 immutable."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_ac1101_first_watch_repeats as audit
from . import build_native416_draw_delivery as previous
from .audit_final_media_history import check, sha

geo, history, delivery = previous.geo, previous.history, previous.delivery
old, registry = previous.old, audit.pg.screen.origin
OUT = "native416_review_inventory_v483_20261216"
NAME = "DELIVERY_v483_30groups_20261216"
V482 = "BCD0B54AD066A63CF3922771B33E06729DC682176EF1012979AC0616E110578A"
NOTICE = (
    "原生 416×232 人工验收｜30 组、64 份。打开 00_每组只看一次.m3u8，共 1:09:56.033。\n"
    "与 v450 相比只撤下 06 猫锅挑战的三个版本。已看过其余各组的无需重看；编号不变。\n"
    "第 06 组四个标题画面有差异，但两对后段重复 230 帧，等重新剪辑。旧文件完整保留。\n"
    "若从 v443 继续，请看 38 抽卡导入的 0:00–0:15 和 8:10 到片尾；末段无声为画面对照。\n"
    "从 v438 继续还需看 41 小丘比动作及轮盘。40 仅前景、41 仅主体演出。\n"
    "首看选中文 17 组、无字幕 11 组、独立素材 2 组。切换版本请用 01_按组查找.csv。\n"
    "11 组暂缓、5 个系列隔离。首看供反馈，不是上传许可。文件为硬链接，请勿原位修改。\n"
)


def withdraw(watch, held, families, blockers, products, proof):
    removed, = [z for z in watch if z["group"] == "6"]
    take = [z for z in products if z["group"] == "6"]
    check(removed["family"] == proof["family"] == "ac1101" and proof["group"] == 6 and
          proof["action"] == "WITHDRAW_FIRST_WATCH" and proof["cross_chapter_frames"] == 230 and
          proof["human_approved"] is False and proof["upload"] is False and
          removed["sha256"] == proof["prior_sha256"]["zh"] and len(take) == 3 and
          {z["edition"] for z in take} == {"none", "ja", "zh"} and
          {z["edition"]: z["sha256"] for z in take} == proof["prior_sha256"] and
          all(z["family"] == "ac1101" and z["approved"] == z["upload"] == "False" and
              z["status"] == "FIRST_WATCH" for z in take), "not the disputed group")
    scope = geo.keyed(families, "family")
    item = scope["ac1101"]
    check(item["status"] == "FIRST_WATCH" and item["sha256"] == removed["sha256"] and
          item["human_approved"] == item["publish"] == "False" and
          not any(z["family"] == "ac1101" for z in held+blockers), "prior decision differs")
    update = dict(item, status="HOLD", sha256="", path="")
    issue = dict(family="ac1101", group="06", title="猫锅挑战", status="HOLD",
                 reason="两对白红标题后段重复，共230帧。004另有静默定格34帧。",
                 next_action="保留四个标题差异和两条同词录音，复核音效相位、底图时间、字幕分行。",
                 evidence="docs/research/2026-12-16-native416-first-watch-and-cat.md", review=False, publish=False)
    holds = held+[dict(group="6", family="ac1101", edition=z["edition"], path=z["path"], sha256=z["sha256"],
                       status="HOLD_REVIEW_AND_UPLOAD", reason="EXACT_AV_CAPTION_REPEATS") for z in take]
    return ([z for z in watch if z["group"] != "6"], holds,
            [update if z["family"] == "ac1101" else z for z in families],
            [z for z in blockers if z["status"] == "HOLD"]+[issue]+
            [z for z in blockers if z["status"] == "QUARANTINED"])


def validate_media(media, prior, groups):
    by_sha = geo.keyed(prior, "sha256")
    check(len(media) == len(by_sha) == 97 and set(geo.keyed(media, "sha256")) == set(by_sha), "file set changed")
    for item in media:
        old_item = by_sha[item["sha256"]]
        expected = dict(old_item, primary="False", status="HOLD") if old_item["group"] == "6" else old_item
        check({k: str(v) for k, v in item.items()} == expected, "drift outside withdrawal")
    active = [z for z in media if z["status"] == "FIRST_WATCH"]
    check(len(active) == 64 and Counter(x["edition"] for x in active) ==
          dict(none=28, ja=17, zh=17, material=2) and
          sum(z["frames"] for z in active if z["primary"]) == 125881, "wrong delivery")
    check({x["group"] for x in active} == set(groups) and 6 not in groups and len(groups) == 30, "group scope")
    for n, z in groups.items():
        subset = [s for s in active if s["group"] == n]
        expected = {"none", "ja", "zh"} if z["edition"] == "zh" else {z["edition"]}
        check({s["edition"] for s in subset} == expected and len(subset) == len(expected) and
              z["human_status"] == previous.guide.HUMAN and z["publish_status"] == previous.guide.STOP and
              z["family"] not in old.QUARANTINE and z["automatic_qa"] == "PASSED" and all(
                  s["family"] == z["family"] and s["frames"] == int(z["frame_count"]) and
                  s["primary"] == (s["sha256"] == z["sha256"]) == (s["edition"] == z["edition"])
                  and not s["approved"] and not s["upload"] for s in subset), "invalid edition")
    return active


def build(root):
    pins = {}
    prior, watch, held, scope, blockers, editions, pending, members, revisions = geo.readback(
        root, pins, registry.REGISTRY, registry.V451,
        ["SUMMARY.json", "FIRST_WATCH.csv", "HOLDS.csv", "FAMILY_SCOPE.csv", "BLOCKERS.csv",
         "GROUPS_BY_EDITION.csv", "PENDING_SCOPE.csv", "GROUP_FAMILIES.csv", "REVISIONS.csv"])
    proof, repeats = geo.readback(root, pins, audit.OUT, V482, ["SUMMARY.json", "REPEATS.csv"])
    check(tuple(tuple(int(z[key]) for key in ("left", "right", "frames")) for z in repeats) == audit.EXACT,
          "repeat report drift")
    hub = root/previous.watch.hub.HUB
    before, final = hub/previous.NAME, hub/NAME
    check(before.resolve(strict=True) == before == Path(prior["delivery"]) and hub.resolve(strict=True) == hub,
          "unexpected source directory")
    for filename, digest in prior["index_sha256"].items():
        history.link(pins, before/filename, digest)
    first, holds, families, issues = withdraw(watch, held, scope, blockers, editions, proof)
    check(len(issues) == 16 and {z["family"] for z in issues if z["status"] == "QUARANTINED"} ==
          set(old.QUARANTINE) and {z["family"] for z in issues if z["status"] == "HOLD"} ==
          {z["family"] for z in holds} and len(holds) == 33, "hold coverage")
    counts = Counter(z["status"] for z in families)
    check(len(geo.keyed(families, "family")) == 116 and counts["HOLD"] == 11 and counts["QUARANTINED"] == 5
          and len(pending) == 68 and {z["family"] for z in families if z["status"].startswith("FIRST_WATCH")} ==
          {z["family"] for z in first+members} and len({z["family"] for z in first+members}) == 32, "denominator")
    media = old.products(pins, first, holds, revisions, expected_count=97)
    groups = {int(z["group"]): z for z in first}
    active = validate_media(media, editions, groups)
    docs, links = delivery.render(final, groups, active, message=NOTICE)
    check(len(links) == 64 and not set(links.values()).intersection(
        Path(z["path"]) for z in holds) and all(not rel.name.startswith("06_")
        and (before/rel).samefile(source) for rel, source in links.items()), "new or held path")
    summary = dict(sources=len(families), watch_families=32, watch_groups=len(groups), watch_mp4=len(active),
                   watch_frames=125881, pending=len(pending), counts=counts, editions=Counter(x["edition"] for x in active),
                   first_watch_types=Counter(z["content_type"] for z in first), hold_groups=11,
                   hold_mp4=len(holds), hold_frames=prior["hold_frames"]+proof["frames"],
                   quarantine=sorted(old.QUARANTINE), delivery=str(final), index_sha256={k: sha(v) for k, v in docs.items()},
                   human_approved=False, upload=False, exhaustive=False, render_allowed=False, remaining_film_count=None,
                   withdrawn_group=6, unchanged_groups=30, previous=str(before),
                   scope_note="Review only. 97 source hashes and media headers checked. 64 hardlinks, zero copies.")
    records = audit.fam.stages.policy.outputs(summary, pins, GROUPS_BY_EDITION=media, PENDING_SCOPE=pending,
        BLOCKERS=issues, GROUP_FAMILIES=members, FAMILY_SCOPE=families, FIRST_WATCH=first, REVISIONS=revisions,
        HOLDS=holds, WITHDRAWN=[z for z in watch if z["group"] == "6"])
    return final, docs, links, records


def run(root, mode):
    final, docs, links, records = build(root)
    delivery.publish(root/OUT, records, {}, mode)
    delivery.publish(final, docs, links, mode)
    print(mode, sha(records["SHA256SUMS.txt"]), sha(docs[delivery.PLAYLIST]))
    print(final, len(links), "verified first-watch sources; group 06 withdrawn")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
