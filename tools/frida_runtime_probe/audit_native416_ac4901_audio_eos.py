"""Fill the missing ac4901 entry in the held control EOS review. No media or subtitle writes."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_review_audio_replay as replay
from . import repair_ac4901_editorial_control as control
from . import repair_native416_held_audio_eos as held
from .audit_final_media_history import check, sha

geo, fam, stages, audio = replay.geo, replay.fam, replay.stages, replay.audio
OUT = "native416_ac4901_audio_eos_v554_20261216"
SPF = 1600


def real_calls(sources, cues):
    def identity(unit, code, bus, sound, digest, length):
        return unit, str(code), bus, str(sound), digest, int(length)
    old = Counter(identity(z["unit"], z["request"], z["bus"], z["sound_id"], z["sha256"],
                           z["samples"]) for z in sources)
    surviving = Counter(identity(q["unit"], q["request"], q["bus"], q["sound"], q["source"],
                                 int(q["end"])-int(q["start"])) for q in cues)
    check(not surviving-old and len(surviving) == len(cues), "unbound placement")
    removed = old-surviving
    retained = [k for k in surviving if k[0].startswith("ac4901_091@")]
    check(len(retained) == 2 and {k[0] for k in retained} == {"ac4901_091@ac4901_090"} and
          {k[1] for k in retained} == {"451", "2439"}, "wrong button representative")
    aliases = []
    for key, count in sorted(removed.items()):
        u, q, bus, sound, h, length = key
        check(u.startswith("ac4901_091@") and count == 1 and
              (retained[0][0], *key[1:]) in retained, "not an exact audio alias")
        aliases.append(dict(unit=u, request=q, bus=bus, sound=sound, sha256=h, samples=length,
                            representative=retained[0][0], replay=False))
    check(len(aliases) == 34 and len({t["unit"] for t in aliases}) == 17, "missing button alias")
    return aliases


def margin(z, page, end, stop):
    check(all(page[k] == z[k] for k in ("event", "unit", "request")) and
          z["source"] == page["recording"] and int(page["start"])*SPF == int(z["start"])
          and int(z["start"]) < end <= int(page["end"])*SPF <= stop, "caption identity or boundary")
    return int(page["end"])*SPF-end


def recalculate(root, pins):
    inputs, report, cues, pages, chapters = geo.readback(root, pins, control.OUT, control.SUMS,
        ["INPUTS.json", "SUMMARY.json", "CUES.csv", "CAPTIONS.csv", "CHAPTERS.csv"])
    check(report["group"] == 27 and report["frames"] == 17797 and not report["approved"] and
          not report["publishable"] and not report["release"], "not the internal control")
    path = root/"no_bgm_editions_v312_native416_audio_headroom_20261212"/"ac4901"/"PRODUCTION_VERIFICATION.json"
    old = geo.pinned(pins, path, inputs[str(path)])["mix"]
    aliases = real_calls(old["cues"], cues)
    paths = {}
    for q in old["cues"]:
        source = Path(q["source"])
        check(paths.setdefault(q["sha256"], source) == source, "source path drift")
    ledger, short = geo.readback(root, pins, held.ogg.OUT, held.V436, ["CLOCKS.csv", "CORRECTIONS.csv"])
    ledger, short = geo.keyed(ledger, "sha256"), geo.keyed(short, "sha256")
    tracks, sources = {}, {}
    for h, p in sorted(paths.items()):
        tracks[h], sources[h] = held.source_clock(p, h, ledger.get(h), short.get(h))
        pins[str(p)] = h
    cuts = geo.keyed(chapters, "unit")
    labels = geo.keyed(pages, "unit")
    check(len(cuts) == 203 and len(labels) == 39 and len(sources) == 15 and
          len(cues) == 387 and Counter(z["bus"] for z in cues) == {"SE": 348, "VOICE": 39},
          "different control")
    check(set(labels) == {z["unit"] for z in cues if z["bus"] == "VOICE"}, "unmatched page")
    baseline = np.zeros((report["frames"]*SPF, 2), "<f4")
    corrected = np.zeros_like(baseline)
    calls, changes = [], []
    for z in cues:
        h, bus, unit = z["source"], z["bus"], z["unit"]
        cut = cuts[unit]
        first, stop = int(cut["start_frame"])*SPF, int(cut["end_frame_exclusive"])*SPF
        start, end = int(z["start"]), int(z["end"])
        wave = tracks[h]
        check(z["event"] == cut["event"] and first <= start < end <= stop, "chapter identity")
        action, updated = held.extent(wave, start, end, stop, sources[h]["decoder_delta"], bus)
        slack = margin(z, labels[unit], updated, stop) if bus == "VOICE" else ""
        baseline[start:end] += wave[:end-start]
        corrected[start:updated] += wave[:updated-start]
        calls.append(dict(group=27, event=z["event"], unit=unit, bus=bus, request=z["request"],
                          start=start, old_end=end, end=updated, source_samples=len(wave), sha256=h,
                          action=action, page_slack=slack, chapter_slack=stop-updated,
                          local_sample=start-first))
        if updated != end:
            tail = wave[end-start:updated-start]
            check(bus == "VOICE" and len(tail) == 128 and tail.any(), "not a verified decoder tail")
            changes.append(dict(**calls[-1], added=len(tail), peak=float(np.abs(tail).max()),
                                tail_pcm_sha256=sha(tail)))
    baseline *= old["gain"]
    corrected *= old["gain"]
    check(sha(baseline) == report["pcm_sha256"] and np.max(np.abs(corrected)) < 1, "wrong gain or mix")
    last = 0
    for z in chapters:
        a, b = int(z["start_frame"])*SPF, int(z["end_frame_exclusive"])*SPF
        check(a == last and b > a and sha(baseline[a:b]) == z["pcm_sha256"], "old chapter drift")
        last = b
    check(last == len(baseline) and {q["unit"] for q in chapters}-{t["unit"] for t in calls} ==
          {"ac4901_092"}, "missing chapter")
    count, delta = held.diff_regions(baseline, corrected, changes)
    offsets = {q["event"]: q["local_sample"] for q in changes if q["request"] == "2740"}
    check(len(offsets) == 36 and offsets.get("ac4901_226") == 29*SPF and
          list(offsets.values()).count(30*SPF) == 35 and
          {q["event"] for q in changes if q["request"] == "2439"} == {"ac4901_091", "ac4901_093"}
          and count == 4864, "wrong voice changes")
    summary = dict(group=27, calls=len(calls), recordings=len(sources), gain=old["gain"], pages=len(pages),
                   actions=dict(Counter(t["action"] for t in calls)), alias_calls=len(aliases),
                   voice_tails=len(changes), min_page_slack=min(t["page_slack"] for t in changes),
                   legacy_pcm=sha(baseline), corrected_pcm=sha(corrected), changed=count, max_delta=delta,
                   upload=False, human_approved=False, render_allowed=False, still_held=True,
                   scope="Internal v394 only. Full decoded tails at original placements, no chapter,"
                         " page or gain change. Seventeen paired button aliases are not new voices.")
    tables = dict(CALLS=calls, RECORDINGS=list(sources.values()), ALIASES=aliases, TAILS=changes)
    return summary, tables, baseline, corrected


def build(root):
    pins = {}
    summary, tables, _, _ = recalculate(root, pins)
    return stages.policy.outputs(summary, pins, **tables)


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
