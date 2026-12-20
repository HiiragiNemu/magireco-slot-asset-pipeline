"""Verify the held ranch editions against keyed and unkeyed voice controls, without editing them."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_empty_voice_sources as sources
from . import audit_native416_fifo_review as fifo
from . import repair_ac1102_ranch_recut as recut
from . import repair_native416_presentation_grid as grid
from .audit_final_media_history import check, sha

geo, fam, stages, ranch = sources.geo, sources.fam, sources.stages, recut.ranch
OUT = "native416_ranch_voice_pair_v540_20261216"
V539 = "42D2FD5FABB8C5F76793D8E23BF4D981EA93A60A11691A3A99E183E21CD09729"
V334 = "C4D08F1E6005F4033E05F0601B2DE3E0B2D70836D209112345523592B9B9A429"
A, B = "ac1102_005", "ac1102_008"
EXPECTED = {A: {"1062": 0, "4034": 5, "4035": 25}, B: {"1065": 0, "4031": 1, "4035": 30}}


def scan(samples, voice):
    """Absolute matched gain at every full overlap. No circular wrap or channel folding."""
    n, m = len(samples), len(voice)
    check(0 < m <= n and samples.shape == (n, 2) and voice.shape == (m, 2) and
          np.isfinite(samples).all() and np.isfinite(voice).all(), "invalid comparison arrays")
    x, ref = samples.astype("f8"), voice.astype("f8")
    energy = (ref*ref).sum()
    check(energy > 1e-10, "silent reference")
    fft_len = 1 << (n+m-2).bit_length()
    product = np.fft.rfft(x, fft_len, axis=0) * np.fft.rfft(ref[::-1], fft_len, axis=0)
    gains = np.fft.irfft(product.sum(axis=1), fft_len)[m-1:n]/energy
    pos = int(np.argmax(np.abs(gains)))
    check(abs(gains[pos] - (x[pos:pos+m]*ref).sum()/energy) < 1e-9, "FFT alignment")
    return dict(valid_offsets=len(gains), peak_offset=pos, gain=round(float(gains[pos]), 6))


def chapter(samples, event, stems, target, gain):
    check(set(stems) == set(EXPECTED[event]) and .3 < gain < .4, "chapter identity or gain")
    measured, residual = [], samples.astype("f8")
    for req, (pos, wave) in stems.items():
        check(pos == EXPECTED[event][req]*1600 and pos+len(wave) <= len(samples), "wrong local sample")
        stats = fifo.fit(samples, pos, pos+len(wave), (pos, wave), [s for q, s in stems.items() if q != req])
        check(stats["cosine"] > .98 and abs(stats["gain"]-gain) < .01, "known stem not recovered")
        measured.append(dict(event=event, request=req, sample=pos, samples=len(wave), expected=True, **stats))
        if req != "4034":
            residual[pos:pos+len(wave)] -= wave*gain
    if event == B:
        for pos in (0, 8000):
            stats = fifo.fit(samples, pos, pos+len(target), (pos, target), list(stems.values()))
            check(abs(stats["gain"]) < .005, "possible alternate alignment")
            measured.append(dict(event=event, request="4034", sample=pos, samples=len(target), expected=False, **stats))
    search = scan(residual, target)
    if event == A:
        check(search["peak_offset"] == 8000 and abs(search["gain"]-gain) < .01, "missing positive control")
    else:
        check(abs(search["gain"]) < .01, "possible second occurrence")
    # Negative peaks are not inferred times.
    return measured, dict(event=event, tested="4034", present_as_mixed=event == A,
                          observed_device=False, **search)


def captions(pins, folder, report, bound):
    windows = report["captions"]["page_windows"]
    check(len(windows) == 36 and report["captions"]["pages"] == 36, "ranch caption count")
    for lang in ("ja", "zh"):
        path = folder/f"ac1102__{lang}.srt"
        geo.history.link(pins, path, report["captions"]["sidecars"][path.name])
        clock = sources.keys.review.subtitle_clock(path)
        check([(ranch.dual.duo.first_visible(s), ranch.dual.duo.first_visible(e)) for s, e in clock] ==
              [(p["start"], p["end"]) for p in windows], "sidecar clock drift")
        media, = [v for v in bound if v["edition"] == lang]
        bottom = grid.pix.bottom(Path(media["path"]), 4091)
        check(sha(bottom) == report["signals"][lang]["decoded_sha256"], "subtitle band drift")
        del bottom
    subset = [p for p in windows if p["event"] in EXPECTED]
    check([(p["event"], p["requests"], p["start"], p["end"]) for p in subset] == [
        (A, "4034", 1521, 1536), (A, "4035", 1541, 1673),
        (B, "4031", 2006, 2029), (B, "4035", 2035, 2167)], "wrong page assignment")
    return subset


def held_inputs(root, pins):
    held, = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["HOLDS.csv"])
    folder = root/fifo.V334/"ac1102"
    doc = geo.pinned(pins, folder/"PRODUCTION_VERIFICATION.json", V334)
    ref = doc["source_evidence"]
    source = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    check(source["family"] == doc["family"] == "ac1102" and source["strict_no_bgm"] and
          not source["publication_approved"] and doc["audio_profile"] == "no_bgm" and
          not (doc["human_approved"] or doc["publishable"] or doc["runtime_exact"]), "hold state drift")
    media = geo.keyed(doc["media"], "edition")
    previous = geo.keyed(source["media"], "edition")
    bound = []
    for h in held:
        if h["family"] != "ac1102":
            continue
        lang = h["edition"]
        m, verified = media[lang], doc["checks"][lang]
        path = Path(m["path"])
        check(h["group"] == "3" and h["status"] == "HOLD_REVIEW_AND_UPLOAD" and h["sha256"] == m["sha256"]
              and verified["previous_sha256"] == previous[lang]["sha256"]
              and verified["aac"] == source["checks"][lang]["aac_sha256"] and m["frame_count"] == 4091
              and path.parent == folder and path.samefile(h["path"]), "held binding")
        geo.history.link(pins, path, h["sha256"])
        probe = grid.hub.probe_media(path)
        track, jumps = grid.pts.probe(path, 4091)
        audio = grid.cap.packets(path, 4091)
        check((probe["width"], probe["height"], probe["frame_rate"], probe["frame_count"],
               probe["audio_codec"], probe["audio_sample_rate"], probe["audio_channels"]) ==
              (416, 232, "30/1", 4091, "aac", 48000, 2) and probe["probe_sha256"] == m["probe_sha256"]
              and not jumps and track == verified["pts"] and track["exact"] and grid.cap.clean(audio)
              and audio == verified["audio"] and not audio["end_error_samples"], "picture or AAC clock mismatch")
        bound.append(dict(edition=lang, path=m["path"], delivery=h["path"], sha256=m["sha256"],
                          aac_sha256=verified["aac"], exact_pts=track["exact"], status=h["status"], approved=False))
    files = []
    audio = fifo.shared_aac(pins, bound, files)
    return source["mix"], audio, files, captions(pins, folder, doc, bound)


def build(root):
    pins = {}
    keyed, = geo.readback(root, pins, sources.OUT, V539, ["VISITS.csv"])
    chapters, requests, shared = geo.readback(root, pins, ranch.OUT, recut.V360,
                                             ["CHAPTERS.csv", "REQUESTS.csv", "SHARED.csv"])
    check({s["event"]: s["keyed_first"] for s in keyed if s["request"] == "4034"} == {A: "5", B: ""} and
          [(z["event"], z["local_sample"], z["audio_output_captured"]) for z in requests
           if z["request"] == "4034"] == [(A, "8000", "False")], "different positive control")
    mix, aac, files, pages = held_inputs(root, pins)
    check(mix["pcm_sha256"] == ranch.PCM and len(mix["cues"]) == 54 and
          [s["request"] for s in mix["excluded"]] == ["229", "229"] and 0 <= len(aac)-4091*1600 < 1024 and
          [(x["event"], int(x["start_frame"]), int(x["end_frame_exclusive"])) for x in chapters] ==
          [(x["event"], x["start_frame"], x["end_frame_exclusive"]) for x in mix["chapters"]], "mix or edit")
    pcm, _, _ = fifo.sound_bank(root, pins)
    samples = [s for s in mix["cues"] if s["unit"] in EXPECTED]
    check(len(samples) == 6 and Counter(s["bus"] for s in samples) == {"VOICE": 4, "SE": 2} and
          all(s["policy"] == "full" and s["samples"] == len(pcm(s["sha256"])) for s in samples),
          "unexpected source")
    measures, scans = [], []
    target, = [pcm(s["sha256"]) for s in samples if s["request"] == "4034"]
    check(len(target) == 18518, "target sample length")
    for ch in chapters:
        event = ch["event"]
        if event not in EXPECTED:
            continue
        a, b = 1600*int(ch["start_frame"]), 1600*int(ch["end_frame_exclusive"])
        check(all((z["unit"] == event) == (z["destination_sample"] < b and
                  z["destination_sample"]+z["samples"] > a) for z in mix["cues"]), "foreign audio crosses cut")
        stems = {z["request"]: (z["destination_sample"]-a, pcm(z["sha256"])) for z in samples if z["unit"] == event}
        hits, search = chapter(aac[a:b], event, stems, target, mix["gain"])
        measures.extend(hits)
        scans.append(search)
    check(len(scans) == 2 and len(measures) == 8 and
          [(x["event"], x["other"], x["frames"]) for x in shared if x["event"] == A] == [(A, B, "313")],
          "ranch overlap")
    summary = dict(held_group=3, files=len(files), audio_streams=1, pages_per_language=36, pages_checked=4,
                   keyed_full_overlaps=scans[0]["valid_offsets"], unkeyed_full_overlaps=scans[1]["valid_offsets"],
                   matched_first_sample=scans[0]["peak_offset"], unkeyed_max_abs_gain=abs(scans[1]["gain"]),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="AAC of v334/v23, not live audio. Full-length unaltered aligned waveforms only. "
                         "No transfer of 4034 or its caption to _008. 313 shared tail frames in this pair, "
                         "other entry overlaps, order, effects, and secondary timing remain independent holds.")
    return stages.policy.outputs(summary, pins, FILES=files, PAGES=pages, FIT=measures, SEARCH=scans)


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
