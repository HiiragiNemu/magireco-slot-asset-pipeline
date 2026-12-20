"""Source-clock audit of v361. Propose only the minimal bilingual onset change; never render."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_ranch_conservation as edit
from .audit_final_media_history import check, sha

geo, fam, stages, recut, fifo = edit.geo, edit.fam, edit.stages, edit.recut, edit.fifo
voice, grid = edit.voice, edit.grid
OUT = "native416_ranch_voice_windows_v543_20261216"
ORIGIN = ["native416_caption_origins_v472_20261216","B7B93472FC2976EAB16F4B5BBF6F35D021CA4B99AF8D1ED69BC88C70FA27DA68"]
DRAFT = {"4036", "4043", "4044", "4046"}
FRAMES = 3527
first = grid.pix.first_visible


def nearest_start(clock, page, frame):
    """Clamp to the integral milliseconds which begin showing on the keyed 30 Hz frame."""
    a, b = clock[page]
    lo, hi = (frame-1)*1000//30+1, frame*1000//30
    start = min(hi, max(lo, a))
    check(0 <= start < b and first(start) == frame < first(b)
          and (page == 0 or first(clock[page-1][1]) <= frame), "invalid or overlapping correction")
    return start


def keyed(sites, labels, cues):
    expected = {(z["unit"], z["request"]): z for z in cues if z["bus"] == "VOICE"}
    origins = {(z["host"], z["request"]): z for z in labels if z["families"] == "ac1102"}
    keys, missing = {}, []
    for z in sites:
        if z["family"] != "ac1102":
            continue
        key = z["event"], z["request"]
        cat = origins[z["host"], z["request"]]
        check(z["sha256"] == cat["sha256"] and z["origin"] == cat["origin"]
              and cat["use_catalog_as_verbatim"] == str(z["origin"] == "EXACT") and z["clock"] == "EVENT_LOCAL"
              and z["role"] == "primary" and z["render_allowed"] == "False", "host or scope")
        if z["status"] == "NO_KEY":
            check(not z["first"] and key not in expected, "unkeyed voice")
            missing.append(key)
            continue
        cue = expected[key]
        check(z["status"] == "STRUCTURAL_KEY" and key not in keys and cue["basis"] == "parent_frame"
              and int(z["first"])*1600 == cue["start_sample"], "different parent clock")
        keys[key] = z
    check(keys.keys() == expected.keys() and len(keys) == 33 and len(origins) == 22
          and missing == [("ac1102_008", "4034")], "host coverage")
    return keys


def sounds(root, pins, spans, cues, gain, keys):
    pcm, _, _ = fifo.sound_bank(root, pins)
    audio = recut.dual.fx.audio(recut.path_at(root/recut.OUT, "none"))
    check(0 <= len(audio)-FRAMES*1600 < 1024, "unexpected AAC length")
    measurements, overlaps = [], []
    for span in spans:
        event = span["event"]
        offset = span["start_frame"]*1600
        segment = audio[offset:span["end_frame_exclusive"]*1600]
        stems, assigned = {}, {}
        for cue in cues:
            if cue["unit"] != event or not cue["assigned_samples"]:
                continue
            q, pos = cue["request"], cue["start_sample"]
            wave = pcm(cue["sha256"])[:cue["assigned_samples"]].copy()
            check(q not in stems and len(wave) == cue["assigned_samples"] and pos+len(wave) <= len(segment)
                  and pos+offset == cue["assigned_start"], "stem overflow")
            if cue["fade_samples"]:
                recut.fade_effect(wave)
            stems[q] = pos, wave
            if cue["bus"] == "VOICE":
                check(cue["action"] == "whole" and cue["samples"] == len(wave) and not cue["fade_samples"],
                      "altered voice")
                assigned[q] = cue
        for q, cue in assigned.items():
            pos, wave = stems[q]
            others = [v for k, v in stems.items() if k != q]
            fit = fifo.fit(segment, pos, pos+len(wave), stems[q], others, alternative=pos+1600)
            check(fit["cosine"] > .93 and abs(fit["gain"]-gain) < .01 and abs(fit["alternative_gain"]) < .002,
                  "unclear AAC placement")
            record = dict(event=event, request=q, audio_sha256=cue["sha256"],
                          local_frame=keys[event, q]["first"], sample=offset+pos, samples=len(wave),
                          first_sample=int(np.flatnonzero(wave.any(axis=1))[0]),
                          first_frame_rms=rms(wave[:1600]), first_frame_cosine=None, peak_offset=None, **fit)
            if q == "4044":
                start = fifo.fit(segment, pos, pos+1600, stems[q], others)
                peak = voice.scan(segment, wave)
                check(record["first_frame_rms"] > .03 and start["cosine"] > .99 and
                      peak["peak_offset"] == pos == 128000, "first frame unconfirmed")
                record.update(first_frame_cosine=start["cosine"], peak_offset=peak["peak_offset"])
            measurements.append(record)
            for k in assigned:
                second, later = stems[k]
                n = min(len(later), pos+len(wave)-second)
                if second > pos and n > 0:
                    overlaps.append(dict(event=event, earlier=q, later=k, samples=n,
                                         earlier_rms=rms(wave[second-pos:second-pos+n]),
                                         later_rms=rms(later[:n]), playback_inferred=False))
    check(len(measurements) == 31, "voice coverage")
    return measurements, overlaps


def rms(wave):
    return round(float(np.sqrt(np.mean(wave.astype("f8")**2))), 6)


def measure_bands(root, pins, qa, ledger):
    base = None
    clocks, pixels, weak = {}, {}, []
    check(len({z["aac"] for z in qa["editions"].values()}) == 1, "AAC split")
    for lang in ("none", "ja", "zh"):
        path = recut.path_at(root/recut.OUT, lang)
        current = recut.dual.probe(path, FRAMES)
        check(current == qa["editions"][lang], "media changed")
        pins[str(path)] = current["sha256"]
        band = grid.pix.bottom(path, FRAMES)
        if lang == "none":
            base = band
            continue
        info = qa["subtitle_qa"][lang]
        check(sha(band) == info["decoded_sha256"], "subtitle band drift")
        clock = voice.sources.keys.review.subtitle_clock(root/recut.OUT/f"ac1102__{lang}.srt")
        check([(first(a), first(b)) for a, b in clock] ==
              [(int(z["new_first"]), int(z["new_stop"])) for z in ledger], "page assignment")
        slots = [dict(start_ms=a, end_ms=b) for a, b in clock]
        flags = grid.pix.measure(base, band, slots, "ac1102", lang)
        check(flags == info["weak"], "new subtitle anomaly")
        for z in flags:
            i, = [i for i, (a, b) in enumerate(clock) if first(a) <= z["frame"] < first(b)]
            check(lang == "zh" and i == 31 and ledger[i]["requests"] == "4046"
                  and z["status"] == "LOW_SIGNAL_REVIEW", "unexpected weak frame")
            weak.append(dict(page=i+1, request=ledger[i]["requests"], **z))
        clocks[lang] = clock
        pixels[lang] = [int((np.abs(band[f].astype(np.int16)-base[f]) > 55).sum()) for f in (2812, 2813)]
        check(pixels[lang][0] < 10 and pixels[lang][1] > 45, "different burn onset")
    check(clocks["ja"] == clocks["zh"] and len(weak) == 6, "edition timing")
    return clocks, pixels, weak

def build(root):
    pins = {}
    sites, labels = geo.readback(root, pins, *ORIGIN, ["SITES.csv", "PAGES.csv"])
    spans, cues, pages, qa, cut = edit.read_edit(root, pins, "SPANS.csv", "CUES.json", "PAGES.csv",
                                                 "QA.json", "EDIT.json")
    check(not cut["approved"] and not cut["current_changed"] and set(cut["unverified_listening"]) == DRAFT,
          "cut scope")
    spans = edit.typed(spans)
    original = root/fifo.V334/"ac1102"
    doc = geo.pinned(pins, original/"PRODUCTION_VERIFICATION.json", voice.V334)
    edit.subtitles(root, pins, doc, pages)
    ledger = [s for s in pages if s["alias"] == "False"]
    clocks, pixels, weak = measure_bands(root, pins, qa, ledger)
    keys = keyed(sites, labels, cues)
    measured, overlaps = sounds(root, pins, spans, cues, cut["gain"], keys)
    index = defaultdict(list)
    for i, z in enumerate(ledger):
        index[z["event"], z["requests"]].append(i)
    check(set(index) == {(m["event"], m["request"]) for m in measured},
          "unexpected page")
    windows, changes = [], []
    for m in measured:
        q, event = m["request"], m["event"]
        key = keys[event, q]
        pages_in_line = index[event, q]
        frame = m["sample"]//1600
        check(len(pages_in_line) == (4 if q == "4046" else 1), "multiple first pages")
        for j, i in enumerate(pages_in_line):
            z = ledger[i]
            a, b = clocks["ja"][i]
            check(key["host"] == z["host"] and (z["basis"] == "LISTENING_DRAFT_RETAIN") == (q in DRAFT),
                  "wrong page host or wording origin")
            windows.append(dict(page=i+1, previous_page=z["page"], event=event, request=q, host=z["host"],
                                host_sha256=key["sha256"], origin=key["origin"], listening_draft=q in DRAFT,
                                source_key=int(key["first"]), audio_frame=frame, start_ms=a, end_ms=b,
                                visible=first(a), end=first(b), internal_break=bool(j),
                                onset_delta=None if j else first(a)-frame, wording_verified=False))
            if j or frame == first(a):
                continue
            check(q == "4044" and event == "ac1102_014" and i == 28 and frame == 2812 and a == 93734,
                  "unexplained onset delta")
            for lang, clock in clocks.items():
                old = voice.sources.keys.review.subtitle_clock(original/f"ac1102__{lang}.srt")
                old_frame = geo.keyed(spans, "event")[event]["old_first"]+int(key["first"])
                check(old[30][0] == 112534 and old_frame == 3376, "old rounding")
                changes.append(dict(event=event, request=q, edition=lang, page=i+1, previous_page=31,
                                    previous_ms=old[30][0], previous_aligned_ms=nearest_start(old, 30, old_frame),
                                    current_ms=a, proposed_ms=nearest_start(clock, i, frame), keep_end_ms=b,
                                    current_frame=first(a), proposed_frame=frame, audio_sample=m["sample"],
                                    before_pixels=pixels[lang][0], onset_pixels=pixels[lang][1], applied=False))
    check(len(changes) == 2 and len(windows) == 34 and sum(w["listening_draft"] for w in windows) == 7,
          "proposal count")
    summary = dict(held_group=3, audio_placements=len(measured), keyed=33, audio_aliases=2, unkeyed=1,
                   pages_per_language=len(windows), onset_aligned=30, onset_proposals=1, zh_weak=len(weak),
                   origins=dict(Counter(w["origin"] for w in windows)), overlap_pairs=len(overlaps),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Only the v361 editorial mix and declared pages. Source key, not audible mouth timing. "
                         "Do not move audio, internal page breaks or endpoints. No verbatim or device inference.")
    return stages.policy.outputs(summary, pins, VOICES=measured, OVERLAPS=overlaps, PAGES=windows,
                                 PROPOSAL=changes, WEAK=weak)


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
