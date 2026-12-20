"""Lossless editorial map for the withdrawn ac1101 source. Does not publish video."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import build_native416_cat_review_revision as hub
from .audit_final_media_history import check, sha

audit, geo, fam = hub.audit, hub.geo, hub.audit.fam
OUT = "ac1101_compact_edit_v484_20261216"
V483 = "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52"
V472 = "B7B93472FC2976EAB16F4B5BBF6F35D021CA4B99AF8D1ED69BC88C70FA27DA68"
pg = audit.pg
SPF = 1600
ORDER = audit.INTRO[::2]+audit.INTRO[1::2]
TAIL = {"ac1101_001": "ac1101_009", "ac1101_008": "ac1101_010"}


def mapping(chapters, frames):
    table = geo.keyed(chapters, "event")
    order = ORDER+tuple(table)[4:]
    check(len(order) == len(set(order)) == len(table) == 13 and tuple(table)[:4] == audit.INTRO, "entry order")
    pieces, kept, omitted = [], [], []
    for event in order:
        z = table[event]
        a, b = z["start_frame"], z["end_frame_exclusive"]
        # Preserve one frame of silence, including its exact source signature.
        stop = a+77 if event in TAIL else 1525 if event == "ac1101_004" else b
        check(a < stop <= b, "bad chop")
        pieces.append(dict(event=event, first=a, end=b, keep_end=stop, out=len(kept),
                           out_end=len(kept)+stop-a, phase=len(kept)-a, omitted=b-stop))
        kept.extend(range(a, stop))
        omitted.extend(range(stop, b))
    check(sorted(kept+omitted) == list(range(len(frames))) and len(kept) == 2588, "coverage")
    index = {x: i for i, x in enumerate(kept)}
    aliases = []
    for t in omitted:
        if t < 768:
            target, label = t+384, "MATCH_SAME_COLOUR_TAIL"
        else:
            check(1525 <= t < 1558 and frames[t]["pages"] == "0", "not a silent hold")
            target, label = 1524, "MATCH_SILENT_HOLD"
        check(target in index and all(frames[t][k] == frames[target][k] for k in ("rgb", "pcm", "text", "pages")),
              "alias requires exact picture, sound and both pages")
        aliases.append(dict(frame=t, reason=label, retained_frame=target, output=index[target]))
    return geo.keyed(pieces, "event"), kept, aliases


def retime(pieces, pages, sources):
    """Use one alias for a complete occurrence. No shortening, stitching or re-timing within a page."""
    ref, = [z for z in sources if z["host"] == "cap1101_neko_san_024"]
    linked, output = [], []
    for z in pages:
        a, b, q, event = int(z["first"]), int(z["end"]), z["request"], z["event"]
        part = pieces[event]
        check(part["first"] <= a < b <= part["end"], "page outside chapter")
        alias = b > part["keep_end"]
        if alias:
            check(event in TAIL and a >= part["keep_end"] and q == "4313", "split caption")
            dest = TAIL[event]
            target, = [w for w in pages if w["event"] == dest and w["request"] == q]
            check(all(target[k] == z[k] for k in ("ja", "zh")) and
                  (a+384, b+384) == (int(target["first"]), int(target["end"])), "wrong alias")
        else:
            target = z
        m = pieces[target["event"]]
        start, end = int(target["first"])+m["phase"], int(target["end"])+m["phase"]
        check(m["out"] <= start < end <= m["out_end"], "target page")
        linked.append(dict(page=z["page"], event=event, request=q, alias=alias, via_page=target["page"],
                           first=start, end=end))
        if not alias:
            zh, ja = z["zh"], z["ja"]
            if q == "4328":
                check(ref["origin"] == "EXACT" and ref["request"] == q and
                      " ".join(ja.split("：")[1].splitlines()) == ref["text"], "wording not bound")
                ja, zh = [s.rsplit("\n", 1)[0]+s.rsplit("\n", 1)[1] for s in (ja, zh)]
            check(all(edited.replace("\n", "") == z[k].replace("\n", "") and
                      len(edited.splitlines()) <= 2 for k, edited in (("ja", ja), ("zh", zh))), "changed words")
            output.append(dict(source_page=z["page"], event=event, request=q, first=start, end=end, ja=ja, zh=zh))
    output.sort(key=lambda z: z["first"])
    check(len(linked) == 31 and len(output) == 29 and {z["via_page"] for z in linked} ==
          {z["source_page"] for z in output}, "page coverage")
    return output, linked


def map_cues(pieces, calls):
    records = []
    for z in calls:
        part, event = pieces[z["event"]], z["event"]
        a, b, end = int(z["start"]), int(z["end"]), int(z["nonzero_end"])
        cap = part["keep_end"]*SPF
        check(part["first"]*SPF <= a <= end <= b <= part["end"]*SPF, "call outside source")
        # Carry a complete second instance of SE 1035/1036, not a second bridge or cross-faded voice.
        dest, flag, size = event, "KEEP", b-a
        if b > cap:
            if event in TAIL:
                dest = TAIL[event]
                target, = [w for w in calls if w["event"] == dest and w["request"] == z["request"]]
                check(all(z[k] == target[k] for k in ("request", "sound", "bus", "pcm_sha256", "source_sha256",
                                                      "local", "samples")) and int(target["start"]) == a+384*SPF,
                      "inexact cue alias")
                if a < cap:
                    check(z["bus"] == "SE" and z["request"] in ("1035", "1036"), "split voice")
                    flag, size = "KEEP_SE_PREFIX_AND_MAP_REST", cap-a
                else:
                    check(z["bus"] == "VOICE" and z["request"] == "4313", "expected duplicate line")
                    flag, size = "ALIAS_FULL_VOICE", 0
            else:
                check(event == "ac1101_004" and z["request"] == "1044" and end <= cap and a < cap,
                      "sound lost at chapter edge")
                flag, size = "REMOVE_ZERO_SUFFIX_ONLY", cap-a
        offset = pieces[dest]["out"]*SPF+int(z["local"])
        records.append(dict(event=event, request=z["request"], bus=z["bus"], action=flag,
                            kept_start=a+part["phase"]*SPF if size else None, samples_kept=size,
                            mapped_event=dest, mapped_start=offset, nonzero_end=offset+end-a,
                            pcm_sha256=z["pcm_sha256"]))
    check(len(records) == 49 and Counter(z["action"] for z in records) == dict(
        KEEP=44, ALIAS_FULL_VOICE=2, KEEP_SE_PREFIX_AND_MAP_REST=2, REMOVE_ZERO_SUFFIX_ONLY=1), "cue coverage")
    return records


def compact_mix(pieces, pcm, calls):
    joins, result = [], []
    for z in pieces.values():
        a, b = z["first"]*SPF, z["keep_end"]*SPF
        chunk = pcm[a:b]
        if result:
            before = result[-1]
            joins.append(dict(event=z["event"], frame=z["out"], jump=float(abs(chunk[0]-before[-1]).max()),
                              previous_peak=float(abs(before[-480:]).max()),
                              current_peak=float(abs(chunk[:480]).max())))
        result.append(chunk)
        for t in calls:
            if t["event"] == z["event"] and t["bus"] == "VOICE":
                check(not int(t["start"]) < b < int(t["end"]), "voice cut")
    for z in joins:
        if z["event"] in TAIL.values():
            check(z["jump"] < .002 and z["previous_peak"] < .004, "unresolved title join")
    return np.concatenate(result), joins


def check_order(routes, pieces):
    result = []
    for z in routes:
        timeline = [pieces[e]["out"] for e in z["events"].split("|")]
        check(timeline == sorted(set(timeline)), "reversed route")
        result.append(dict(route=z["route"], events=z["events"], frames="|".join(map(str, timeline))))
    check(len(result) == len(geo.keyed(result, "route")) == 31, "branch count")
    return result


def page_checks(pins, root, output):
    import tempfile
    style, fonts = pg.resources(root, pins)
    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        for l in pg.LANG:
            batch = [dict(font_dir="noto", size=15, text=z[l]) for z in output]
            native, wide = [pg.probe(Path(tmp), batch, style, fonts, pad) for pad in (0, pg.PAD)]
            for z, x, y in zip(output, native, wide, strict=True):
                box = pg.measure(x, y)
                check(not box["lost"] and 10 <= box["x0"] < box["x1"] <= 406, "draft crop")
                checks.append(dict(edition=l, page=z["source_page"], **box))
    return checks

def build(root):
    pins = {}
    held, prior = geo.readback(root, pins, hub.OUT, V483, ["HOLDS.csv", "WITHDRAWN.csv"])
    item, = prior
    proof, calls, pages, frames, routes = geo.readback(root, pins, audit.OUT, hub.V482,
        ["SUMMARY.json", "CALLS.csv", "PAGES.csv", "FRAMES.csv", "ROUTES.csv"])
    check(proof["prior_sha256"] == {z["edition"]: z["sha256"] for z in held if z["group"] == "6"} and
          proof["action"] == "WITHDRAW_FIRST_WATCH" and not proof["human_approved"], "hold drift")
    report = geo.pinned(pins, Path(item["evidence_path"]), item["evidence_sha256"])
    origin = report["source_evidence"]
    mix = geo.pinned(pins, Path(origin["path"]), origin["sha256"])["mix"]
    ops, = geo.readback(root, pins, audit.commands.OUT, audit.V454, ["COMMANDS.csv"])
    pcm, replay = audit.samples(mix, pins, ops)
    check(geo.history.csv_bytes(replay) == geo.history.csv_bytes(calls) and len(frames) == len(pcm)//SPF
          and all(int(z["frame"]) == i and z["pcm"] == sha(pcm[i*SPF:(i+1)*SPF])
                  for i, z in enumerate(frames)), "prior audio drift")
    glyphs, = geo.readback(root, pins, audit.pg.screen.origin.OUT, V472, ["PAGES.csv"])
    pieces, kept, omitted = mapping(mix["chapters"], frames)
    order = check_order(routes, pieces)
    output, references = retime(pieces, pages, glyphs)
    layout = page_checks(pins, root, output)
    placed = map_cues(pieces, calls)
    compact, joins = compact_mix(pieces, pcm, calls)
    check(not pcm[1525*SPF:1558*SPF].any() and len(compact) == len(kept)*SPF, "not a silent offset")
    captions = [[] for _ in kept]
    for z in output:
        for i in range(z["first"], z["end"]):
            captions[i].append((z["ja"], z["zh"]))
    draft, keys = [], []
    for i, f in enumerate(kept):
        original = frames[f]
        digest = sha(compact[i*SPF:(i+1)*SPF])
        check(digest == original["pcm"] and len(captions[i]) == int(original["pages"]), "kept frame drift")
        text = sha(repr(tuple(captions[i])).encode())
        check((original["text"] != text) == (2412 <= f < 2524), "unexpected caption change")
        draft.append(dict(out=i, frame=f, rgb=original["rgb"], pcm=digest, text=text))
        keys.append((original["rgb"], digest, text))
    longest = {k: max(x["frames"] for x in audit.pairs.all_runs([t[:n] for t in keys]))
               for k, n in (("none", 2), ("captioned", 3))}
    check(max(longest.values()) < 12 and len(set(keys)) == proof["distinct_frame_tuples"] and
          {(z["rgb"], z["pcm"]) for z in frames} == {x[:2] for x in keys}, "coverage or repeated window")
    summary = dict(group=6, family="ac1101", frames=len(kept), samples=len(compact), pcm_sha256=sha(compact),
                   route_count=len(order), source_frames=len(frames), omitted=len(omitted),
                   removed_interval_frames=230, removed_silent_frames=33, page_count=len(output),
                   full_voice_placements=sum(z["bus"] == "VOICE" and z["samples_kept"] > 0 for z in placed),
                   max_exact_window=longest, worst_new_join=max(z["jump"] for z in joins
                   if z["event"] in ("ac1101_009", "ac1101_008", "ac1101_010", "ac1101_005")),
                   human_approved=False, upload=False, render_allowed=False, status="INTERNAL_EDIT_MAP_ONLY",
                   scope="No media output. Preserve one silent still, full alternate voices, both title colours. "
                         "Short self-repeats remain. Not a complete runtime, loop, SE, drawing or readability proof.")
    return fam.stages.policy.outputs(summary, pins, PARTS=list(pieces.values()), ROUTES=order, ALIASES=omitted,
        CALLS=placed, PAGES=output, PAGE_MAP=references, LAYOUT=layout, JOINS=joins, FRAMES=draft)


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
