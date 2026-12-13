"""Prove only silence-for-silence substitutions in the ac0915 editorial timeline. No video output."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_ac0915_layer_coverage as coverage
from .audit_final_media_history import check, sha

ass, br, mix, geo, history = coverage.ass, coverage.br, coverage.mix, coverage.geo, coverage.history
speech, SPF = br.speech, mix.SPF
OUT = "ac0915_editorial_splices_v383_20261213"
V381 = "633EF4F6C2B938490260CE700B45091BEA2CCBCFB14D517CC5692F0842F79FD7"
# Only whole suffixes. Keep the full ending of each later win variant and the first full island plate.
# Positions are event-relative, not estimates from the old encode.
CUTS = {"ac0915_003": (195, "ac0915_013", 195), "ac0915_004": (167, "ac0915_004", 109),
        "ac0915_007": (200, "ac0915_016", 200), "ac0915_018": (148, "ac0915_014", 148),
        "ac0915_020": (148, "ac0915_014", 148)}


def guard(start, stop, pcm, cues, pages):
    a, b = start*SPF, stop*SPF
    check(0 <= a < b <= len(pcm) and not pcm[a:b].any(), "non-silent samples")
    check(not any(x["destination_sample"] < b and x["destination_sample"]+x["samples"] > a
                  for x in cues), "scheduled but silent request")
    check(not any(x["new_start"] < stop and x["new_end"] > start for x in pages), "caption boundary")


def authorize(cuts, source, table, pcm, cues, pages):
    """For each drop require an equal frame/layer sequence on a surviving, silent destination."""
    keep = {k: cuts[k][0] if k in cuts else len(seq) for k, seq in source.items()}
    check(set(keep) == set(table) and set(cuts) <= set(source), "different chapters")
    for name, seq in source.items():
        c = table[name]
        check(len(seq) == c["end_frame_exclusive"]-c["start_frame"] and
              0 < keep[name] <= len(seq), "inconsistent chapter clock")
    for e, (at, peer, offset) in cuts.items():
        size = len(source[e])-at
        check(size and peer in keep and 0 <= offset < offset+size <= keep[peer], "alias was also removed")
        suffix = source[e][at:]
        check(all(suffix) and suffix == source[peer][offset:offset+size], "missing or different layer recipe")
        for k, first in ((e, at), (peer, offset)):
            base = table[k]["start_frame"]+first
            guard(base, base+size, pcm, cues, pages)
    return keep


def rebind(chapters, keep, pcm, cues, pages):
    """Change only whole-frame origins. Never round a voice or SE duration to a frame."""
    br.clock.grid(chapters, len(pcm)//SPF)
    check(len(pcm) % SPF == 0 and len(keep) == len(chapters), "PCM length")
    sheet, blocks, shifted, captions = [], [], [], []
    cursor = 0
    for j, row in enumerate(chapters, 1):
        e, start, stop = row["event"], row["start_frame"], row["end_frame_exclusive"]
        span, delta = keep[e], cursor-start
        check(0 < span <= stop-start, "empty cut or extension")
        guard_start = start+span
        if guard_start < stop:
            guard(guard_start, stop, pcm, cues, pages)
        body = pcm[start*SPF:guard_start*SPF]
        check(len(body) == span*SPF, "truncated PCM")
        blocks.append(body)
        sheet.append(dict(event=e, title=row["title"], old_start=start, old_end=stop, start_frame=cursor,
                          end_frame_exclusive=cursor+span, removed=stop-start-span, pcm_sha256=sha(body)))
        for q in cues:
            if q["chapter"] != j:
                continue
            pos = q["destination_sample"]+delta*SPF
            check(cursor*SPF <= pos < pos+q["samples"] <= (cursor+span)*SPF and
                  q["bus"] in ("SE", "VOICE"), "escaped or forbidden request")
            shifted.append(dict(event=e, bus=q["bus"], request=q["request_id"], sound=q["sound_id"],
                                old_start=q["destination_sample"], start=pos, end=pos+q["samples"],
                                samples=q["samples"], source=q["source"]["sha256"]))
        for page in pages:
            if page["event"] != e:
                continue
            a, b = page["new_start"]+delta, page["new_end"]+delta
            v, = [x for x in shifted if x["event"] == e and
                  x["request"] == page["request"] and x["bus"] == "VOICE"]
            check(cursor <= a < b <= cursor+span and v["start"] == page["start_sample"]+delta*SPF and
                  v["start"] == a*SPF and
                  v["source"] == page["recording"] and page["samples"] == v["samples"] and
                  page["retained"], "unbound voice page")
            captions.append(dict(page, base=cursor, new_start=a, new_end=b, start_sample=v["start"],
                                 start_cs=speech.cs_for_frame(a), end_cs=speech.cs_for_frame(b)))
        cursor += span
    check(len(cues) == len(shifted) and len(captions) == len(pages) and
          Counter((q["event"], q["request"]) for q in shifted if q["bus"] == "VOICE") ==
          Counter((p["event"], p["request"]) for p in captions) and
          all(a["new_end"] <= b["new_start"] for a, b in zip(captions, captions[1:])),
          "unmapped request or subtitle")
    br.clock.grid(sheet, cursor)
    audio = np.concatenate(blocks)
    for q in shifted:
        check(np.array_equal(audio[q["start"]:q["end"]], pcm[q["old_start"]:q["old_start"]+q["samples"]]),
              "sample changed")
    return sheet, shifted, captions, audio


def witnesses(table, source, keep):
    """Reverse mapping includes every original local frame, not only the chapters retained in the cut."""
    aliases = []
    for e, seq in source.items():
        for j in range(keep[e], len(seq)):
            at, peer, offset = CUTS[e]
            t = offset+(j-at)
            check(t < keep[peer] and seq[j] == source[peer][t], "lost replacement")
            aliases.append(dict(event=e, local=j, old_frame=table[e]["old_start"]+j, retained_in=peer,
                                retained_local=t, new_frame=table[peer]["start_frame"]+t,
                                plane_recipe_sha=coverage.bc.fingerprint(seq[j])))
    return aliases


def routes_after(rows, sheet):
    order = {q["event"]: n for n, q in enumerate(sheet, 1)}
    result = []
    for row in rows:
        seq = [order[e] for e in row["bound_units"].split(">")]
        wrap = row["wrap_to_first"] == "True"
        steps = seq[:-1] if wrap else seq
        check(steps and (not wrap or (seq[-1] == 1 and row["result"] == "RETURN_TO_HEAD")) and
              all(a < b for a, b in zip(steps, steps[1:])), "new route inversion")
        result.append(dict(row=row["row"], source=row["events"], retained_chapters=steps,
                           terminal_reference=1 if wrap else "", native_session=False))
    return result


def audit(root):
    pins = {}
    refs, measurements, receipt = geo.readback(root, pins, coverage.OUT, V381,
                                               ["SOURCES.csv", "MEASURED.csv", "EVENTS.csv"])
    scenes, parts, events, hosts, media, chapters = coverage.load(root, pins)
    for q in measurements:
        e = media[q["edition"]]
        check(e["review_file"] == q["file"] and e["sha256"] == q["sha256"], "unbound predecessor")
        history.link(pins, Path(q["file"]), q["sha256"])
    clock, = geo.readback(root, pins, coverage.old.OUT, coverage.bg.states.V370, ["SOURCE_CLOCKS.csv"])
    raw, assets, _, _ = coverage.raw_sources(scenes, geo.keyed(clock, "sha256"), root, pins)
    census, models, _ = coverage.picture_ledger(scenes, events, hosts, raw)
    check(history.csv_bytes(census) == history.csv_bytes(receipt) and
          len(assets) == len(refs) and all(a["paired_frame_digest"] == b["paired_frame_digest"] and
          a["global_index"] == int(b["global_index"]) for a, b in zip(assets, refs)), "source replay drift")
    old = geo.keyed(chapters, "event")
    source = {e: models[e] for e in old}
    primary, index = ass.indexes(root, pins)
    _, _, evidence, _, scripts, _, _, nodes = ass.evidence(primary, index, 25, pins)
    plan = geo.pinned(pins, mix.PLAN, mix.slots.V265)
    pcm, trace = mix.reproduce(25, root, plan, chapters, evidence, pins)
    cues = trace["cues"]
    pages = ass.layout(25, evidence, chapters, parts, nodes, pins, {})
    for lang, path in scripts.items():
        history.link(pins, path)
        ass.script_bytes(path, lang, pages)
    keep = authorize(CUTS, source, old, pcm, cues, pages)
    sheet, shifted, captions, audio = rebind(chapters, keep, pcm, cues, pages)
    table = geo.keyed(sheet, "event")
    aliases = witnesses(table, source, keep)
    records, = geo.readback(root, pins, coverage.bc.rel.OUT, coverage.bc.V376, ["ROUTES.csv"])
    routes = routes_after([x for x in records if x["group"] == "25"], sheet)
    check(len(routes) == 42 and sum(x["terminal_reference"] == 1 for x in routes) == 21 and
          len(aliases) == 381 and len(audio) == 3552*SPF and len(sheet) == 18 and
          [x["page"] for x in captions] == list(range(1, 16)) and
          Counter(q["bus"] for q in shifted) == {"SE": 19, "VOICE": 15}, "splice totals")
    check(all(keep[e] == length for e, length in zip(coverage.PREMIUM, (260, 148, 148))) and
          [x["request"] for x in captions if x["event"] in coverage.PREMIUM] == [5595, 5367, 5136],
          "lost island variant")
    entry = [x for x in shifted if x["event"] == "ac0915_001"]
    check(len(entry) == 1 and entry[0]["request"] == 805 and entry[0]["end"] > 116*SPF and
          keep["ac0915_001"] == 232, "rolled over intro SE")
    controls = {lang: sha(speech.project_ass(path, captions)) for lang, path in scripts.items()}
    check(len(set(controls.values())) == 2, "caption track collision")
    summary = dict(status="INTERNAL_SPLICE_PLAN_ONLY", original_frames=3933, modeled_frames=len(audio)//SPF,
                   removed=len(aliases), seconds_removed=len(aliases)/30, chapters=len(sheet), routes=len(routes),
                   cue_count=len(shifted), retained_samples=sum(x["samples"] for x in shifted),
                   original_pcm=sha(pcm), modeled_pcm=sha(audio), script_hashes=controls, pages=len(captions),
                   risks="Underlay handoffs, button crop, counter and actual display phase remain unresolved.",
                   media_changes=0, review_changes=0, approved=False, publishable=False)
    return br.speech.previous.policy.outputs(summary, pins, CUTS=sheet, ROUTES=routes, MAPPING=aliases,
                                             CUES=shifted, PAGES=captions)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
