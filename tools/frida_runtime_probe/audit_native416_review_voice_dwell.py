"""Audit first-watch frame rounding, then check the two affected groups against voice and actual burns."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path

import numpy as np

from . import audit_native416_first_watch_burns as burns
from . import audit_native416_ranch_voice_windows as prior
from .audit_final_media_history import check, sha

geo, fam, stages, recut, fifo = prior.geo, prior.fam, prior.stages, prior.recut, prior.fifo
OUT = "native416_review_voice_dwell_v545_20261216"
V481 = "D913DAEE5CB8F1C2C375C6DBE8C586173502D8C2F65570A0B5B499234A52CF15"
V291 = "BBDFAB89F819C9AC1BD090CD2EAB11E37E7C5D7CACBAD49864A0B53940531CC2"
V288 = "F271BD7617893DB2E43A1216631C1DEC8ACD38A6A5950A1337CF42262F04FAAB"
LANG = ("ja", "zh")
CASES = {"4": ("ac0908", "3512", 9), "22": ("ac0911", "9963", 12)}


def rounding(row):
    ms = int(row["start_ms"])
    f = int(row["source_frame"])
    legacy = row["legacy"] == "True"
    shift = int(row["shift"])
    check(f == burns.pg.visible(ms, legacy) and f+shift == int(row["first"]), "page clock mismatch")
    delta = ms*48-(f-1)*1600
    check(0 <= delta <= 1600, "millisecond domain")
    if delta == 0:
        check(legacy and prior.first(ms) == f-1, "unexpected filter behavior")
        return "LEGACY_FILTER"
    return "MS_CEILING" if delta <= 24 else "NO_NEAR_PREVIOUS_EDGE"


def screen(rows, index):
    live = [z for z in index if z["status"] == "FIRST_WATCH"]
    groups = {z["group"] for z in live if z["edition"] in LANG}
    check(len(live) == 64 and len(groups) == 17 and
          Counter(z["edition"] for z in live) == {"none": 28, "ja": 17, "zh": 17, "material": 2},
          "delivery changed")
    pages = [z for z in rows if z["group"] in groups]
    check(len(pages) == 536 and {z["group"] for z in rows if z not in pages} == {"6"}, "current page count")
    entries = []
    for group in sorted(groups, key=int):
        tracks = [[z for z in pages if z["group"] == group and z["edition"] == lang] for lang in LANG]
        for i, (a, b) in enumerate(zip(*tracks, strict=True), 1):
            check(all(a[key] == b[key] for key in ("page", "family", "start_ms", "end_ms", "shift",
                  "legacy", "first", "end", "source_frame", "source_end")) and int(a["page"]) == i,
                  "language clocks disagree")
            status = rounding(a)
            if status != "NO_NEAR_PREVIOUS_EDGE":
                check(group in CASES and i == CASES[group][2], "unexpected edge")
            entries.append(dict(group=group, family=a["family"], page=i, start_ms=a["start_ms"],
                                shift=a["shift"], legacy=a["legacy"], first=a["first"], end=a["end"],
                                previous_edge_distance_samples=int(a["start_ms"])*48-(int(a["source_frame"])-1)*1600,
                                status=status, voice_check=group in CASES))
    check(Counter(z["status"] for z in entries) ==
          {"NO_NEAR_PREVIOUS_EDGE": 266, "LEGACY_FILTER": 1, "MS_CEILING": 1}, "edge count changed")
    return entries


def bands(path, n):
    digest = hashlib.sha256()
    with burns.pipe(burns.screen.open_video(str(path))) as video:
        for i in range(0, n, 80):
            chunk = burns.read(video, min(80, n-i), 1)[:, 0]
            digest.update(chunk)
            yield chunk
    yield digest.hexdigest().upper()


def check_media(pins, group, doc, index, tracks, counts, old):
    from contextlib import closing
    files, shared, blank = [], set(), None
    outputs = geo.keyed(doc["media"], "edition")
    receipts = geo.keyed([z for z in tracks if z["group"] == group], "edition")
    n = outputs["none"]["frame_count"]
    for lang in ("none", *LANG):
        row, = [z for z in index if z["group"] == group and z["edition"] == lang]
        path = Path(row["path"])
        probe = recut.dual.probe(path, n)
        check(row["status"] == "FIRST_WATCH" and row["approved"] == row["upload"] == "False"
              and outputs[lang]["sha256"] == probe["sha256"] == row["sha256"] and
              path.samefile(outputs[lang]["path"]) and int(row["frames"]) == n, "media identity")
        pins[str(path)] = row["sha256"]
        shared.add(probe["aac"])
        check(probe["aac"] == old["checks"][lang]["aac_sha256"], "AAC changed")
        if group == "4":
            check(doc["imported_v291_audio"] and doc["checks"][lang]["aac"] == probe["aac"], "v291 carry")
        blocks = []
        with closing(bands(path, n)) as stream:
            for i in range(0, n, 80):
                block = next(stream)
                if lang == "none":
                    blocks.append(block)
                else:
                    diff = abs(block.astype(np.int16)-blank[i:i+len(block)])
                    blocks.append((diff > 32).sum((1, 2)))
            digest = next(stream)
        if lang == "none":
            check(all(z["none_y"] == digest for z in receipts.values()), "reference luminance")
            blank = np.concatenate(blocks)
        else:
            check(receipts[lang]["actual_y"] == digest, "burn changed")
            counts[lang] = np.concatenate(blocks)
        files.append(dict(group=group, edition=lang, path=str(path), sha256=row["sha256"],
                          frames=n, band_sha256=digest, aac=probe["aac"], human_approved=False))
    check(len(shared) == 1, "audio stream mismatch")
    return files, recut.dual.fx.audio(Path(outputs["none"]["path"]))


def strong_tail(wave):
    """Complete 10 ms source blocks only. Strength is not speech transcription."""
    n = len(wave)//480
    if n == 0:
        return 0, 0
    blocks = wave[:480*n].astype("f8").reshape(n, -1)
    ids = np.flatnonzero(np.mean(blocks**2, axis=1) >= 10**(-48/10))
    return len(ids), int(ids[-1]+1) if len(ids) else 0


def measure(group, row, cue, chapter, src, wave, audio, planes):
    q = cue["request"]
    frame = chapter["start_frame"]+cue["predicted_frame"]
    a, b = int(row["first"]), int(row["end"])
    check((a-frame) == int(q == CASES[group][1]) and (row["status"] != "NO_NEAR_PREVIOUS_EDGE") ==
          (q == CASES[group][1]) and b <= chapter["end_frame_exclusive"], "unexpected caption phase")
    pos = frame*1600
    slab = audio[pos-3200:pos+len(wave)+3200]
    peak = prior.voice.scan(slab, wave)
    lag = peak["peak_offset"]-3200
    check(peak["valid_offsets"] == 6401 and .60 < peak["gain"] < .70 and
          (lag == 0 if group == "22" or q == "3511" else lag in (223, 239, 255)), "source not aligned")
    at = pos+lag
    check(at+len(wave) <= chapter["end_frame_exclusive"]*1600, "voice leaves chapter")
    tail = wave[max(b*1600-at, 0):]
    active, last = strong_tail(tail)
    head = [int(planes[l][frame]) for l in LANG]
    shown = [int(planes[l][a]) for l in LANG]
    if a > frame:
        check(max(head) < 10 and min(shown) > 100, "burn edge not reproduced")
    item = dict(group=group, event=cue["event"], request=q, page=row["page"], sound_sha256=src["sha256"],
                frame=frame, first=a, end=b, motion_end=chapter["start_frame"]+cue["motion"]["fields"][1]+1,
                ja_at_key=head[0], zh_at_key=head[1], ja_first=shown[0], zh_first=shown[1],
                sample=at, lag=lag, gain=peak["gain"], audio_samples=len(wave), past_end=len(tail),
                strong_blocks=active, final_strong_block=last, chapter_end=chapter["end_frame_exclusive"],
                actual_device_observed=False)
    if active:
        fit = fifo.fit(audio, b*1600, at+len(wave), (at, wave), [])
        check(group == "22" and fit["cosine"] > .89 and .62 < fit["gain"] < .65 and
              cue["motion"]["fields"][1]-cue["predicted_frame"]+1 == 30, "unexpected tail")
        item.update(tail_cosine=fit["cosine"], tail_gain=fit["gain"])
    else:
        item.update(tail_cosine=None, tail_gain=None)
    return item

def build(root):
    pins = {}
    index, watch = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483,
                                ["GROUPS_BY_EDITION.csv", "FIRST_WATCH.csv"])
    source, = geo.readback(root, pins, burns.pg.OUT, burns.V480, ["PAGES.csv"])
    tracks, = geo.readback(root, pins, burns.OUT, V481, ["TRACKS.csv"])
    direct, = geo.readback(root, pins, "native416_direct_callbacks_v288_20261212", V288, ["DIRECT.json"])
    cuts, = geo.readback(root, pins, prior.voice.sources.keys.sc.OUT, prior.voice.sources.keys.link.V320,
                         ["CUTS.csv"])
    sites, = geo.readback(root, pins, *prior.ORIGIN, ["SITES.csv"])
    old = geo.pinned(pins, root/"no_bgm_editions_v291_ac0908_premia_voice_20261212"/"ac0908"/
                     "PRODUCTION_VERIFICATION.json", V291)
    pages = screen(source, index)
    pcm, _, _ = fifo.sound_bank(root, pins)
    results, media = [], []
    for group, (family, _, _) in CASES.items():
        current, = [s for s in watch if s["group"] == group]
        doc = geo.pinned(pins, Path(current["evidence_path"]), current["evidence_sha256"])
        check(current["family"] == doc["family"] == family and doc["strict_no_bgm"] and
              current["human_status"] == "HUMAN_PLAYBACK_REQUIRED", "changed watch entry")
        planes = {}
        files, audio = check_media(pins, group, doc, index, tracks, planes, old if group == "4" else doc)
        media.extend(files)
        keys = []
        for cue in direct["callbacks"]:
            if cue["family"] != family:
                continue
            event, q = cue["event"], cue["request"]
            cut, = [x for x in cuts if x["event"] == event and x["role"] == "primary"]
            site, = [x for x in sites if x["event"] == event and x["request"] == q]
            chapter, = [x for x in doc["chapters"] if event in x.get("source_events", [x.get("event")])]
            check(cue["type3_sha256"] == cut["sha256"] and cue["host"] == site["host"] and
                  site["status"] == "STRUCTURAL_KEY" and cue["bus"] == "VOICE" and
                  cue["predicted_frame"] == int(site["first"]) == cue["motion"]["fields"][0],
                  "unbound parent clock")
            keys.append((chapter["start_frame"]+cue["predicted_frame"], cue, chapter))
        check(len({z[0] for z in keys}) == len(keys) == 12, "ambiguous page assignment")
        for (_, cue, chapter), row in zip(sorted(keys), [z for z in pages if z["group"] == group], strict=True):
            src = direct["sources"][cue["request"]]
            wave = pcm(src["sha256"])
            check(src["sound_id"] == cue["sound_id"] and len(wave) == src["samples"], "voice source")
            item = measure(group, row, cue, chapter, src, wave, audio, planes)
            if group == "22":
                stem, = [s for s in doc["mix"]["cues"] if s.get("bus") == "VOICE" and
                         str(s["request_id"]) == cue["request"]]
                check(stem["chapter"] == chapter["timeline_order"] and stem["source"]["sha256"] == src["sha256"]
                      and item["sample"] == stem["destination_sample"] and stem["samples"] == len(wave)
                      and stem["basis"] == "event_global_exact_parent_scene_and_motion_key", "v280 stem")
            results.append(item)
    late = [z for z in results if z["strong_blocks"]]
    check([z["request"] for z in late] == ["8033", "8038", "8454", "9963"], "tail membership")
    summary = dict(groups=17, pages_per_language=len(pages), near_previous=2, voice_groups=[4, 22],
                   source_fits=len(results), active_tails=len(late), media_checked=len(media),
                   human_approved=False, upload=False, render_allowed=False,
                   scope="All v483 bilingual first-watch starts screened for near-edge rounding. "
                         "Only groups 04/22 checked for voice versus caption dwell. 10 ms source blocks "
                         "at or above -48 dBFS indicate energy, not extra words. No inferred device stop.")
    return stages.policy.outputs(summary, pins, STARTS=pages, VOICES=results, FILES=media, TAILS=late)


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
