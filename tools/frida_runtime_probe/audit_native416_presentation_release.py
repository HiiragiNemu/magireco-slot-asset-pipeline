"""Post-publish comparison of every v22 hardlink against v21 and the 116-family census."""
from collections import Counter
from pathlib import Path

from . import build_native416_review_coverage as coverage
from . import repair_native416_presentation_grid as fix
from . import report_final_media_history as history
from .audit_final_media_history import check
from .audit_native416_shared_endings import pinned

OUT = "native416_presentation_audit_v337_20261213"
INDEX = "2B22D4BE53B0FD89D6A16A0084E36B08F86B29D946C2ABEDA2317B2BECEF545F"
PLAN = "C3F8F4A6F85BFA011E239414FBC5063D313B7802166BE2E492A1E66DC5B66AB0"
CENSUS = "native416_review_coverage_v336_20261213"
FAMILIES = "98480731BAB29E3C54E1A1B5FDCDF996B10D3D65704F1BD2E3DD16CB5FF16218"
PREVIOUS_FLAGS = "9CBA71082E91FAE5692A27A3767A35552306D3E23F065371408BD7506C747DAA"


def compare(a, b, pins):
    f, lang = b["family"], b["edition"]
    mode = fix.action(f, lang) if f in fix.FAMILIES else "unchanged"
    for field in ("family", "edition", "frame_count", "audio_profile", "primary_review", "title", "content_type"):
        check(a[field] == b[field], "changed editorial contract: "+field)
    before, after = Path(a["review_file"]), Path(b["review_file"])
    n = b["frame_count"]
    for item, path in [(a, before), (b, after)]:
        check(path.samefile(item["source_file"]) and not fix.hub.excluded(str(path))
              and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and item["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "bad review lane")
        history.link(pins, Path(item["source_file"]), item["sha256"])
    check((a["sha256"] == b["sha256"]) == before.samefile(after) == (mode == "unchanged"),
          "unexpected replacement or physical duplicate")
    if mode == "alpha_link":
        check(b["sha256"] == fix.ALPHA, "unbound alpha")
    clock, shifts = fix.pts.probe(after, n)
    audio = fix.cap.packets(after, n)
    check(clock["exact"] and not shifts and clock["average_rate"] == "30/1"
          and fix.cap.clean(audio) and not audio["end_error_samples"], "off-grid stream")
    aac = fix.cap.stream_sha(after, "a:0")
    if mode != "unchanged":
        check(fix.cap.stream_sha(before, "a:0") == aac and fix.mux.structure(before) == fix.mux.structure(after),
              "altered audio, order or chapter markers")
        changed_picture = fix.cap.stream_sha(before, "v:0") != fix.cap.stream_sha(after, "v:0")
        check(changed_picture == (mode != "stream_copy"), "unplanned H264 edit")
    return dict(family=f, edition=lang, action=mode, frames=n, previous=a["sha256"], current=b["sha256"],
                aac=aac, pts_sha256=clock["pts_sha256"], end_error_samples=audio["end_error_samples"],
                path=str(after))


def audit(root):
    pins = {}
    folder = root/"manual_review_native416_authoritative_longforms"
    active = folder/"releases"/fix.RELEASE
    old = folder/"releases"/fix.fx.RELEASE
    check((folder/"CURRENT_REVIEW").samefile(active)
          and (folder/"current_links"/("CURRENT_REVIEW_before_"+fix.RELEASE)).samefile(old),
          "not the expected current and previous links")
    previous = pinned(pins, old/"HUMAN_REVIEW_INDEX.json", fix.BASE_INDEX)
    current = pinned(pins, active/"HUMAN_REVIEW_INDEX.json", INDEX)
    history.link(pins, fix.PLAN, PLAN)
    plan = fix.hub.read_plan(fix.PLAN)
    fix.hub._check_bus_screen(plan, PLAN)
    reviewed = coverage.review_index(active, fix.PLAN)
    families = pinned(pins, root/CENSUS/"FAMILIES.csv", FAMILIES)
    check(len(families) == len({x["family"] for x in families}) == 116
          and {x["family"] for x in families if x["state"] == "QUARANTINED"} == history.HOLD
          and {x["family"] for x in families if int(x["review_files"])} == reviewed.keys()
          and len(reviewed) == 35 and len(current) == 79, "census drift")
    rows = [compare(a, b, pins) for a, b in zip(previous, current, strict=True)]
    modes = Counter(x["action"] for x in rows)
    check(modes == Counter(stream_copy=14, caption=14, alpha_link=1, unchanged=50)
          and sum(x["frames"] for x in rows) == 437827, "replacement totals")
    for f in reviewed:
        check(len({(x["aac"], x["pts_sha256"]) for x in rows if x["family"] == f}) == 1,
              "language edition timebase or AAC drift")
    flags = pinned(pins, root/fix.pix.OUT/"FLAGS.json", PREVIOUS_FLAGS)
    edge, weak, edits = [], [], []
    for g in plan["groups"]:
        f = g["family"]
        if f not in fix.METRICS:
            continue
        evidence = g["evidence"]
        report = pinned(pins, Path(evidence["path"]), evidence["sha256"])
        captions = report["captions"]
        edits.append({k: captions[k] for k in ("pages", "earlier", "exits", "original_pairs", "final_pairs")}
                     | {"family": f})
        media = {x["edition"]: Path(x["review_file"]) for x in reviewed[f]}
        n = g["media"][0]["frame_count"]
        ref = fix.pix.bottom(media["none"], n)
        for lang in ("ja", "zh"):
            path = Path(evidence["path"]).parent/f"{f}__{lang}.srt"
            history.link(pins, path, captions["sidecars"][path.name])
            cues = fix.exits.parse_srt(path)
            burn = fix.pix.bottom(media[lang], n)
            found = fix.pix.measure(ref, burn, cues, f, lang)
            check(found == report["signals"][lang]["weak"] and
                  all(x["status"] == "LOW_SIGNAL_REVIEW" and x["changed_pixels"] > 0 for x in found),
                  "new burn regression")
            weak.extend(found)
            for x in flags:
                if x["family"] != f or x["edition"] != lang or x["status"] == "LOW_SIGNAL_REVIEW":
                    continue
                t = x["frame"]
                on = any(fix.alpha.first_visible(c["start_ms"]) <= t < fix.alpha.first_visible(c["end_ms"])
                         for c in cues)
                count = int((abs(ref[t].astype("int16")-burn[t]) > 55).sum())
                check(count >= 45 if on else count < 10, "historical burn edge still differs")
                edge.append(dict(**x, current_active=on, current_changed_pixels=count))
    check(len(edge) == 24 and len({(x["family"], x["frame"]) for x in edge}) == 12, "missing controls")
    result = dict(groups=len(reviewed), files=len(rows), frames=sum(x["frames"] for x in rows),
                  primary_frames=sum(x["frame_count"] for x in current if x["primary_review"]),
                  action=dict(modes), by_edition=dict(Counter(x["edition"] for x in rows)),
                  strict_grid_files=len(rows), unchanged_audio_files=len(rows), previously_flagged_edges=len(edge),
                  weak_glyph_frame_editions=len(weak), revised_families=len(fix.FAMILIES),
                  states=dict(Counter(x["state"] for x in families)), edits=edits, human_approved=False,
                  scope="Output on the editorial grid only. Not exact in-game stops, lip sync or completeness.")
    return {"SUMMARY.json": history.json_bytes(result), "MEDIA.csv": history.csv_bytes(rows),
            "PREVIOUS_EDGES.csv": history.csv_bytes(edge), "VISUAL_CHECKS.json": history.json_bytes(weak),
            "INPUTS.json": history.json_bytes(pins)}


if __name__ == "__main__":
    fix.exits.sec.run_cli(__doc__, OUT, audit)
