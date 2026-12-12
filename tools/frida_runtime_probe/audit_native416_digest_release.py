"""Verify v23 at the published review entry; no edits to the immutable release."""
from collections import Counter
from pathlib import Path

from . import repair_native416_story_digest as fix
from . import report_final_media_history as history
from .audit_final_media_history import check
from .audit_native416_shared_endings import pinned

OUT = "native416_digest_readback_v343_20261213"
INDEX = "828BDD58E3726F276BE1EF4BF0D08BE7F15917875D82EDC54E48C1D738B4385D"
PLAN = "D7F2AC3E5218065D72DD32407E3501732D429DE7CBE78F9E9CBEA8C055F2F8E5"
CENSUS = "native416_review_coverage_v342_20261213"
FAMILIES = "1AB76FDF8F0E2EF46CE9ACCB2ED7E6D63E9A3014E879213638FCBADE25F13D32"


def compare(a, b, pins, checked):
    f = b["family"]
    changed = f in fix.FAMILIES
    for name in ("family", "title", "edition", "primary_review", "audio_profile", "event_container_count",
                 "unique_complete_presentation_count", "content_type"):
        check(a[name] == b[name], "semantic mismatch: "+name)
    check((b["width"], b["height"], b["fps"], b["audio_sample_rate"], b["audio_channels"],
           b["video_codec"], b["audio_codec"]) == (416, 232, "30/1", 48000, 2, "h264", "aac"), "format")
    path = Path(b["review_file"])
    old = Path(a["review_file"])
    for item, current in ((a, old), (b, path)):
        check(current.samefile(item["source_file"]) and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and not fix.hub.excluded(str(current)), "status, physical or quarantine drift")
    check((a["sha256"] == b["sha256"]) == old.samefile(path) == (not changed), "unexpected substitution")
    history.link(pins, path, b["sha256"])
    n = b["frame_count"]
    timing, jumps = fix.grid.pts.probe(path, n)
    packets = fix.grid.cap.packets(path, n)
    aac = fix.grid.cap.stream_sha(path, "a:0")
    check(not jumps and timing["exact"] and timing["average_rate"] == "30/1"
          and fix.grid.cap.clean(packets) and packets["end_error_samples"] == 0, "off-grid stream")
    if changed:
        history.link(pins, old, a["sha256"])
        q = checked[f]["checks"][b["edition"]]
        check(q["before"] == a["sha256"] and q["aac"] == aac and q["pts"] == timing and q["packets"] == packets
              and a["frame_count"] == 5130 and n == fix.SIZES[f], "wrong digest revision")
    else:
        check(a["review_group_id"] == b["review_group_id"] and a["frame_count"] == n, "unexpected retitle")
    return dict(family=f, edition=b["edition"], action="digest" if changed else "unchanged", frames=n,
                previous=a["sha256"], current=b["sha256"], aac=aac, pts_sha256=timing["pts_sha256"],
                end_error_samples=packets["end_error_samples"], path=str(path))


def audit(root):
    pins = {}
    base = root/"manual_review_native416_authoritative_longforms"
    active = base/"releases"/fix.RELEASE
    prior = base/"releases"/fix.grid.RELEASE
    check((base/"CURRENT_REVIEW").samefile(active)
          and (base/"current_links"/("CURRENT_REVIEW_before_"+fix.RELEASE)).samefile(prior),
          "not the bound v23/v22 pair")
    previous = pinned(pins, prior/"HUMAN_REVIEW_INDEX.json", fix.previous.INDEX)
    current = pinned(pins, active/"HUMAN_REVIEW_INDEX.json", INDEX)
    history.link(pins, fix.PLAN, PLAN)
    plan = fix.hub.read_plan(fix.PLAN)
    fix.hub._check_bus_screen(plan, PLAN)
    reviewed = fix.previous.coverage.review_index(active, fix.PLAN)
    families = pinned(pins, root/CENSUS/"FAMILIES.csv", FAMILIES)
    states = Counter(x["state"] for x in families)
    check(len(families) == len({x["family"] for x in families}) == 116
          and {x["family"] for x in families if x["state"] == "QUARANTINED"} == history.HOLD
          and {x["family"] for x in families if int(x["review_files"])} == reviewed.keys()
          and states == dict(HUMAN_PLAYBACK_REQUIRED=35, AUDIENCE_CODE_AUDIT=57,
                             CLASSIFICATION_PENDING=19, QUARANTINED=5), "scope drift")
    checked, joins = {}, []
    guide = (active/"00_START_HERE.md").read_text(encoding="utf-8-sig")
    for number, group in enumerate(plan["groups"], 1):
        f = group["family"]
        if f not in fix.FAMILIES:
            continue
        evidence = group["evidence"]
        report = pinned(pins, Path(evidence["path"]), evidence["sha256"])
        fix.validate(group, report)
        checked[f] = report
        join, card = [c["start_frame"]/30 for c in report["edit"][1:]]
        check(f"{join:.3f} 秒的第二章起点、{card:.3f} 秒的尾卡" in guide, "guide time mismatch")
        joins.append(dict(number=number, family=f, second_s=round(join, 3), card_s=round(card, 3),
                          removed_frames=5130-fix.SIZES[f], retained_frames=fix.SIZES[f],
                          acoustic_cosine=report["min_audible_cosine"],
                          max_frame_y_error=max(q["picture"]["max_frame_y_error"] for q in report["checks"].values())))
    check(len(joins) == 7 and set(checked) == fix.FAMILIES, "missing edits")
    rows = [compare(a, b, pins, checked) for a, b in zip(previous, current, strict=True)]
    for f in reviewed:
        check(len({(x["aac"], x["pts_sha256"]) for x in rows if x["family"] == f}) == 1,
              "language edition timebase or audio drift")
    modes = Counter(x["action"] for x in rows)
    frames = sum(x["frames"] for x in rows)
    total = sum(x["frame_count"] for x in current if x["primary_review"])
    check(modes == dict(digest=21, unchanged=58) and frames == 409438 and total == 158288, "replacement drift")
    summary = dict(groups=len(reviewed), files=len(current), actions=modes, all_frames=frames,
                   primary_frames=total, primary_seconds=round(total/30, 6),
                   removed_per_group_total_frames=167751-total, samefile=len(rows), states=states,
                   by_edition=Counter(x["edition"] for x in rows), human_approved=False,
                   limits="Only exact source suffixes omitted. Not a guarantee of semantic uniqueness or runtime sync.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "MEDIA.csv": history.csv_bytes(rows), "JOINS.csv": history.csv_bytes(joins)}


if __name__ == "__main__":
    fix.audit.alias.cli.run_cli(__doc__, OUT, audit)
