"""Reconcile the current first-watch editions with the counter-bearing event inventory."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_ac0912_counter_registration as reg
from . import build_ac0912_guide_review as review
from .audit_final_media_history import check, sha

geo, fam, stages, link, scope = reg.geo, reg.fam, reg.stages, reg.link, reg.scope
edit = review.edit
OUT = "ac0912_counter_delivery_v534_20261216"
V533 = "9049451EE27F54D70A3BB348B587166D1B1967E63B8697AF4D83F35E9243F5B5"
V443 = "02503DC62B5B322C219068C36DA632D5EF85FD5BC7E926DF2900C2F5676D2133"
V334 = "3F836E037C721344C3EAFB4D8942D957C1E4316936609F130C292BCD53A23FAE"
INDEX = "native416_review_inventory_v483_20261216"
V483 = "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52"
DELIVERY = "manual_review_native416_authoritative_longforms/DELIVERY_v483_30groups_20261216"
DELIVERED = "38FD11E84846A067E198C350EFDFB339AF77B0C478631D8E74DDAAED3890BE6E"


def stamp(ms):
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, k = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02},{k:03}"


def sidecar(data, pages):
    blocks = data.strip().split("\n\n")
    check(len(blocks) == len(pages) == 66, "guide page count")
    for i, (block, page) in enumerate(zip(blocks, pages, strict=True), 1):
        times = stamp(page["start_ms"])+" --> "+stamp(page["end_ms"])
        check(block.splitlines() == [str(i), times, page["text"]], "different subtitle text or timing")


def coverage(row, prefix, body, totals):
    check(row["panel"] == prefix["panel"] and row["wheel"] == prefix["wheel"] and
          row["entry"] == prefix["event"] and row["title"] == body["title_key"] and
          row["representative"] == body["result"], "different guide pairing")
    a, b = int(row["prefix_start"]), int(row["body_start"])
    same = row["result"] == row["representative"]
    check(a == prefix["transition"] and b == body["transition"]+15 and
          b+240 == body["end_frame_exclusive"] <= totals and same == (b == a+15) and
          row["contiguous"] == str(same), "different chapter boundary")
    return dict(row=row["row"], result=row["result"], title=row["title"], representative=row["representative"],
                prefix_first=a, prefix_end=a+15, body_first=b, body_end=b+240, contiguous=same,
                pair_key=row["pair_key"], pending=row["deferred"], includes_counter=False)


def guide(root, pins):
    t = edit.inputs(root, pins)
    edit.validate_pairs(t)
    panels, selected, _ = edit.partition(t["routes"])
    chapters, tracks = edit.timing(t, panels, selected)
    pages, cues = edit.subtitles(tracks, chapters)
    cues = review.caption_revision(cues, tracks)
    audit, phases, routes, mix, captions, pending = geo.readback(
        root, pins, edit.OUT, review.V442, ["SUMMARY.json", "PHASES.csv", "ROUTES.csv", "MIX.csv", "CUES.csv",
                                          "DEFERRED.csv"])
    report, = geo.readback(root, pins, review.OUT, V443, ["PRODUCTION_VERIFICATION.json"])
    check(report["edit_digest"] == review.V442 and report["frames"] == audit["frames"] == 25229 and
          report["strict_no_bgm"] and not any(report[k] for k in ("human_approved", "runtime_exact",
                                                                   "publishable", "exhaustive")), "review status")
    for key in ("ja", "zh"):
        name = f"ac0912__{key}.srt"
        path = root/review.OUT/name
        geo.history.link(pins, path, report["sidecars"][name])
        sidecar(path.read_text(encoding="utf-8-sig"), cues[key])
    saved = report["chapters"]
    check(all(all(z[k] == v for k, v in ch.items()) for z, ch in zip(saved, chapters, strict=True)),
          "chapter manifest drift")
    projected = edit.route_index(t, saved, phases, audit["distinct_bodies"])
    for actual, expected in ((projected, routes), (tracks, mix), (pages, captions), (t["deferred"], pending)):
        check(geo.history.csv_bytes(actual) == geo.history.csv_bytes(expected), "reconstructed edit mismatch")
    cells, = geo.readback(root, pins, reg.OUT, V533, ["CELLS.csv"])
    omitted = {z["event"] for z in pending}
    check({z["event"] for z in cells if z["deferred"] == "True"} == omitted and
          not omitted.intersection(z["event"] for z in tracks) and
          not {"8295", "8208", "451", "453", "8209", "450", "2439"}.intersection(z["request"] for z in tracks),
          "unexpected auxiliary in edit")
    heads = {z["panel"]: z for z in chapters if z["panel"]}
    bodies = {z["title_key"]: z for z in chapters if z["title_key"]}
    grid = [coverage(z, heads[z["panel"]], bodies[z["title"]], 25229) for z in routes]
    unique = {z["pair_key"]: z for z in grid}
    check(len(unique) == 98 and sum(z["contiguous"] for z in unique.values()) == 14 and
          sum(bool(z["pending"]) for z in grid) == 158, "pair count drift")
    details = []
    for title in ("S_uwa", "L_uwa"):
        body = bodies[title]
        event = body["result"]
        matching = [z for z in grid if z["title"] == title]
        calls = [z for z in tracks if z["event"] == event]
        page, = [z for z in pages if z["event"] == event]
        start = body["transition"]
        check(len(matching) == 36 and all(reg.counter.COUNTER in z["pending"].split("|") for z in matching)
              and len({z["pair_key"] for z in matching}) == 6 and
              Counter(z["request"] for z in calls) == {"8244": 1, "797": 1, "421": 1, "796": 1}
              and page["start_frame"] == start+50 and page["request"] == "8244", "title confused with counter")
        details.append(dict(title=title, representative=event, transition=start, exclusive_end=start+255,
                            call="8244", call_first=page["start_frame"], call_end=page["end_frame_exclusive"],
                            dependent_rows=len(matching), counter_included=False))
    return report["media"], grid, details


def painting(root, pins, keys):
    revision = geo.pinned(pins, root/"no_bgm_editions_v334_native416_presentation_grid_20261213"/
                          "ac7206"/"PRODUCTION_VERIFICATION.json", V334)
    def prior(receipt):
        ref = receipt["source_evidence"]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    source = prior(prior(revision))
    selected = [z["event"] for z in revision["captions"]["page_windows"]]
    all_events = {z["event"] for z in keys if z["family"] == "ac7206"}
    check(len(selected) == len(set(selected)) == source["ordered_complete_event_presentations"] == 14 and
          all_events == set(selected) | {"ac7206_015"} and len(all_events) == 15 and
          source["gameplay_015_story_leak_count"] == 0 and
          source["gameplay_015_status"] == "SEPARATE_BLOCKED_GAMEPLAY_COMPOSITION" and
          not revision["human_approved"] and not revision["publishable"], "paint story boundary")
    return revision["media"]


def media_rows(group, records, inventory, delivery, pins):
    original = {z["edition"]: z for z in inventory if int(z["group"]) == group}
    targets = {z["版本"]: z for z in delivery if int(z["组号"]) == group}
    check(len(original) == len(targets) == len(records) == 3 and
          {z["edition"] for z in records} == {"none", "ja", "zh"}, "edition count")
    out = []
    for record in records:
        lang = record["edition"]
        entry, item = original[lang], targets["JP" if lang == "ja" else lang.upper()]
        path, target = Path(record["path"]), Path(item["交付路径"])
        n = {7: 1620, 41: 25229}[group]
        check(item["方式"] == "hardlink" and not path.is_symlink() and not target.is_symlink()
              and path == Path(item["原始路径"]) == Path(entry["path"]) and path.samefile(target)
              and item["人工状态"] == review.HUMAN and item["投稿"] == review.STOP and
              int(item["帧数"]) == n == int(entry["frames"]) == record["frame_count"]
              and entry["approved"] == entry["upload"] == "False", "review alias drift")
        qa = review.story.legacy.dual.probe(path, n)
        digest = qa["sha256"]
        check(digest == item["SHA256"] == entry["sha256"] == record["sha256"], "movie identity")
        pins[str(path)] = digest
        out.append(dict(group=group, edition=lang, path=str(path), delivery=str(target), frames=n, sha256=digest,
                        aac=qa["aac"], exact_pts=qa["pts"]["exact"], end_error_samples=qa["audio"]["end_error_samples"],
                        human_approved=False, upload=False))
    check(len({z["aac"] for z in out}) == 1, "different edition audio")
    return out


def first_watch(editions):
    return {z["family"]: int(z["group"]) for z in editions if z["status"] == "FIRST_WATCH"}


def build(root):
    pins = {}
    events, = geo.readback(root, pins, scope.OUT, reg.V532, ["EVENTS.csv"])
    keys, = geo.readback(root, pins, scope.sc.OUT, link.V320, ["EVENTS.csv"])
    editions, families = geo.readback(root, pins, INDEX, V483, ["GROUPS_BY_EDITION.csv", "FAMILY_SCOPE.csv"])
    delivery = geo.pinned(pins, root/DELIVERY/"02_全部64个版本.csv", DELIVERED)
    current = {z["family"]: z["status"] for z in families}
    on_screen = first_watch(editions)
    check(len(editions) == 97 and len(delivery) == 64 == sum(z["status"] == "FIRST_WATCH" for z in editions)
          and {z["sha256"] for z in editions if z["status"] == "FIRST_WATCH"} ==
          {z["SHA256"] for z in delivery}, "included a held group")
    uses = {z["key"]: z["routes"] for z in keys}
    impact = []
    for z in events:
        if z["v320"] == "True":
            family = z["family"]
            impact.append(dict(family=family, event=z["event"], status=current[family],
                               group=on_screen.get(family, ""), cut=z["counter_cut"], routes=uses[z["key"]],
                               counter_in_first_watch=False))
    check(len(impact) == 28 and len({z["family"] for z in impact}) == 21 and
          {z["event"]: (z["group"], len(z["routes"].split("|"))) for z in impact if z["group"]} ==
          {"ac7206_015": (7, 16), "ac0912_188": (41, 72)}, "first-watch intersection")
    records, pairs, titles = guide(root, pins)
    files = media_rows(41, records, editions, delivery, pins)
    files += media_rows(7, painting(root, pins, keys), editions, delivery, pins)
    summary = dict(tracks=len(files), first_watch_groups=[7, 41], native_scope=len(impact), families=21,
                   guide_rows=len(pairs), held_variants=158, guide_pairs=98, contiguous_pairs=14, factored_pairs=84,
                   guide_cues=66, guide_mixes=202, excluded_counter_rows={"7": 16, "41": 72},
                   scope="Two current primary edits exclude gameplay counters. A shared result title does not cover "
                         "the dynamic counter, and a factored pair is not an uninterrupted route.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, FILES=files, IMPACT=impact, PAIRS=pairs, TITLES=titles)

def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
