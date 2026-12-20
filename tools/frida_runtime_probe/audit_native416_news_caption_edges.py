"""Verify ac7205 caption spills in held burns and construct a non-publishing boundary comparison."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import audit_native416_first_watch_burns as burns
from . import audit_native416_news_effect_witnesses as sound
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = sound.geo, sound.fam, sound.stages, sound.clocks
SPF = clocks.SPF
OUT = "native416_news_caption_edges_v569_20261216"
V568 = "343D87C371C4FA4A6303AB89C27947C551F1B4F0AA89285C86EAAC52A30FF8F3"


def window(first, key_end, samples, boundary):
    check(0 <= first < key_end <= boundary and samples > 0, "missing or outside parent")
    latest = first+(samples+SPF-1)//SPF
    check(latest <= boundary, "voice cannot fit; never truncate")
    return max(key_end, latest)


def compare(doc, chapters, cue, host, timing):
    e, q = doc["event"], doc["requests"]
    base, boundary = chapters[e]["start_frame"], chapters[e]["end_frame_exclusive"]
    first, key_end = json.loads(host["fields"])[:2]
    first += base
    key_end += base+1
    old_end = doc["end"]
    check(host["status"] == "STRUCTURAL_KEY" and doc["basis"] == "PARENT_STATIC_KEY" and
          (doc["start"], doc["stop"], doc["host"]) == (first, key_end, host["host"]) and
          (e, q, first*SPF) == (cue["unit"], cue["request"], cue["destination_sample"]) and
          cue["granule"] == cue["samples"] and cue["bus"] == "VOICE", "different clock or source")
    end = window(first, key_end, cue["samples"], boundary)
    check(old_end >= end and end == base+int(timing["page_end"]), "conflicting projected page")
    return dict(event=e, request=q, page=doc["page"], first=first, key_end=key_end,
                voice_sha256=cue["sha256"], voice_samples=cue["samples"], end=old_end,
                chapter_end=boundary, beyond=max(0, old_end-boundary), trial_end=end,
                trial_slack=end*SPF-first*SPF-cue["samples"], cut_frames=old_end-end, apply=False)


def attach(paths, pins, report, rows):
    lang_tracks = {}
    for lang in burns.LANG:
        subtitles = burns.pg.sidecars(1, lang, report, paths, 3827, pins)
        lang_tracks[lang] = []
        for page, z in zip(rows, subtitles, strict=True):
            check((z["first"], z["end"]) == (page["first"], page["end"]), "different subtitle clock")
            page[lang+"_sha256"] = sha(z["text"].encode())
            lang_tracks[lang].append(dict(size=15, font_dir="win", lost=0, **z))
    return lang_tracks


def align(rows, projected, kept, pairs):
    by_event = geo.keyed(rows, "event")
    matched = []
    for z in projected:
        e, q = z["event"], z["request"]
        page = by_event[e]
        offset = page["chapter_end"]-int(kept[e]["end_frame_exclusive"])
        check(page["request"] == q and page["first"]-offset == int(z["start"]) and
              page["trial_end"]-offset == int(z["end"]) and page["key_end"]-offset == int(z["parent_key_end"])
              and all(page[l+"_sha256"] == z[l+"_sha256"] for l in burns.LANG), "direct projected window")
    for item in pairs:
        a, b = [by_event[item[k]] for k in ("prefixed", "direct")]
        check(all(a[k] == b[k] for k in ("request", "voice_sha256", "voice_samples", "ja_sha256", "zh_sha256")),
              "caption or voice differs after entry")
        duration = a["trial_end"]-a["first"]
        check(duration == b["trial_end"]-b["first"] and a["request"] == item["voice"], "unequal trial")
        matched.append(dict(prefixed=a["event"], direct=b["event"], request=a["request"],
                            old_delta=(a["end"]-a["first"])-(b["end"]-b["first"]),
                            trial_duration=duration, same_text=True, same_voice=True, drop_allowed=False))
    return matched


def build(root):
    pins = {}
    files, slots, mix = sound.binding(root, pins)
    old, pairs = geo.readback(root, pins, sound.OUT, V568, ["FILES.csv", "PAIRS.csv"])
    check(files == old, "different witness input")
    sites, = geo.readback(root, pins, clocks.OUT, sound.terminal.V562, ["SITES.csv"])
    projected, kept = geo.readback(root, pins, *clocks.V440, ["PAGES.csv", "CHAPTERS.csv"])
    hosts, = geo.readback(root, pins, *clocks.V320, ["HOSTS.csv"])
    pg = burns.pg
    ledger, = geo.readback(root, pins, pg.screen.OUT, pg.glyph.V474, ["EDITIONS.csv"])
    original = geo.keyed([z for z in ledger if z["group"] == "1"], "edition")
    group, report, master = geo.prior_edits(root, pins)[1]["ac7205"]
    check(master == mix and all(z["sha256"] == slots[z["edition"]]["sha256"] for z in group["media"])
          and all(z["status"] == "HOLD" and z["edition_sha256"] == slots[l]["sha256"] and
                  z["none_sha256"] == slots["none"]["sha256"] for l, z in original.items()), "mixed sources")
    style, fonts = pg.resources(root, pins)
    manifest, = [Path(p) for p in mix["sources"] if p.endswith("family_editions_manifest.json")]
    snapshot = geo.pinned(pins, manifest, mix["sources"][str(manifest)])["source_snapshots"]
    font, = [z for z in snapshot if z["label"] == "audited subtitle font"]
    layout, = [z for z in snapshot if "layout 416x232" in z["label"]]
    check((font["sha256"], layout["sha256"], style["font_size"]) == (pg.WIN, pg.STYLE, 15), "font change")
    chapters = geo.keyed(mix["chapters"], "event")
    calls = geo.keyed([z for z in mix["cues"] if z["bus"] == "VOICE"], "unit")
    timing = clocks.entries(sites)
    rows = []
    for doc in report["captions"]["page_windows"]:
        e = doc["event"]
        host, = [z for z in hosts if z["event"] == e and z["host"] == doc["host"]]
        rows.append(compare(doc, chapters, calls.pop(e), host, timing[e, doc["requests"]]))
    check(not calls and len(rows) == 9 and all(a["end"] <= b["first"] for a, b in zip(rows, rows[1:])),
          "caption inventory")
    tracks = attach(Path(group["evidence"]["path"]), pins, report, rows)
    matches = align(rows, projected, geo.keyed(kept, "event"), pairs)
    with TemporaryDirectory() as tmp:
        metrics, digests = burns.evaluate(Path(tmp), slots, tracks, style, fonts, 3827, original)
    audit, changes = [], []
    for l in burns.LANG:
        z = metrics[l]
        active = burns.assert_metrics(z)
        check(int(active.sum()) == int(original[l]["active"]) == 1175, "old active frames")
        audit.append(dict(edition=l, file_sha256=slots[l]["sha256"], expected_band=digests["ref_"+l],
                          actual_band=digests[l], none_band=digests["none"], active=int(active.sum()),
                          residual=int(z["residual"].max()), max_mae=round(float(z["mae"].max()), 6)))
        for item in rows:
            for i in range(item["trial_end"], item["end"]):
                next_event, = [k for k, v in chapters.items() if v["start_frame"] <= i < v["end_frame_exclusive"]]
                check(active[i] and not active[i+1] and int(z["seen"][i]) > 0, "one-frame control")
                changes.append(dict(edition=l, event=item["event"], request=item["request"], frame=i,
                                    picture=next_event, seen=int(z["seen"][i]), seen_next=int(z["seen"][i+1]),
                                    mae=round(float(z["mae"][i]), 6), trial_remove=True, apply=False))
    check(len(changes) == 4 and [u["frame"] for u in changes] == [2681, 3062]*2 and
          [u["picture"] for u in changes] == ["ac7205_013", "ac7205_009"]*2, "changed outcome")
    summary = dict(group=1, frames_verified=2*3827, pages=len(rows), projected=len(projected), pairs=len(matches),
                   media_changed=False, beyond=sum(z["beyond"] for z in rows), trial_frames_per_language=2,
                   min_trial_slack=min(z["trial_slack"] for z in rows),
                   still_held=True, render_allowed=False, human_approved=False, upload=False,
                   scope="Old hard-subbed frames, not a game timing change. Trial is a table only: "
                         "no new subtitles or movie. Matching text and voice does not cancel unique effects.")
    return stages.policy.outputs(summary, pins, FILES=files, TRACKS=audit, PAGES=rows, PAIRS=matches, CHANGES=changes)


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
