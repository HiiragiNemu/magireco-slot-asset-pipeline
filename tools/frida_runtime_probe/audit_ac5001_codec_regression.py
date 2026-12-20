"""Internal codec regression for the ac5001 catalog. No standalone film or review links."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac5001_flying_edit as edit
from .audit_final_media_history import check, file_sha256, sha

geo, base, history = edit.geo, edit.base, edit.history
guide = edit.delivery.guide
story = guide.story
V448 = "F2874FDBB0262FF2DB036D7AA92FB7872B5702B3FEF2B56C996EC10C44CCAF9B"
OUT = "ac5001_codec_regression_v449_20261215"
N = 609
EDGE = 331
BASE_OPTIONS = [*guide.OPTIONS, "-x264-params", "fast-pskip=0:zones=154,330,q=1"]


def protective_zones(indices):
    # Protect every occurrence of the low-amplitude tails, not just the main presentation.
    frames = set(range(154, EDGE))
    for start, end in ((85, 89), (115, 121), (129, 134)):
        frames.update(map(int, indices[:, start:end].ravel()))
    check(min(frames) >= 0 and max(frames) < N, "bad protective frame")
    spans = []
    for k in sorted(frames):
        if spans and k == spans[-1][1]+1:
            spans[-1][1] = k
        else:
            spans.append([k, k])
    return [*BASE_OPTIONS[:-1], "fast-pskip=0:zones="+"/".join(f"{a},{b},q=1" for a, b in spans)]


def testclock(indices):
    """Exercise even the shortest variants across codec boundaries; not a suggested viewing order."""
    check(indices.shape == (36, 430) and set(indices.ravel()) == set(range(N)) and
          np.array_equal(indices[0, :EDGE], np.arange(EDGE)) and
          np.array_equal(indices[:, EDGE:], indices[:, 211:310]), "unmapped sample")
    check(all(np.all(indices[:, t] == t) for t in [*range(71), *range(134, EDGE)]),
          "variant outside window")
    seen = set()
    for tick in range(EDGE):
        keys = set(indices[:, tick])
        check(not seen & keys, "cross-clock substitution")
        seen.update(keys)
    return [dict(title="AV sync reference", start_frame=0, end_frame_exclusive=EDGE),
            dict(title="Codec stress samples", start_frame=EDGE, end_frame_exclusive=N)]


def subtitle(voice):
    # The code name supplies the title, not an official page of in-game text.
    # A 50 ms window beyond the last voiced bin is an editorial display allowance, not a stop cue.
    level = [np.mean(np.square(voice[i:i+2400], dtype=np.float64)) for i in range(0, len(voice), 2400)]
    live = np.flatnonzero(np.asarray(level) >= 10**(-26/10))
    check(len(live) > 0 and (live[0], live[-1]) == (0, 20), "review voice tail")
    return {lang: [dict(start_ms=1100, end_ms=1100+(int(live[-1])+2)*50, text=text)]
            for lang, text in (("ja", "環いろは：マギアアタック！"), ("zh", "环彩羽：Magia攻击！"))}


def source_clock(pins, root, audio, info, pcm):
    direct, _, oggs = base.ogg.scope(root, pins)
    sources = {"2833": direct["sources"]["2833"], "1512": oggs["snd_06970_bank03_ogg_09383.ogg"]}
    mix, tracks, bank = np.zeros_like(pcm), [], {}
    for row in audio:
        k = row["request"]
        path = Path(sources[k]["path"])
        history.link(pins, path, row["sha256"])
        raw = base.ogg.exact(path, row["sha256"], int(row["samples"]))
        check(sha(raw) == row["pcm_sha256"], "unexpected PCM")
        pos = int(row["start"])
        mix[pos:pos+len(raw)] += raw
        bank[k] = raw
        tracks.append(dict(request=k, sample=pos, event="ac5001_001"))
    gain = np.float32(info["sound"]["gain"])
    check(set(bank) == set(sources) and np.array_equal(pcm, mix*gain) and gain <= 1 and
          np.max(np.abs(pcm)) < .79 and len(pcm) == EDGE*edit.SPF, "different or clipped mix")
    cues = subtitle(bank["2833"])
    check(cues["ja"][0]["end_ms"] == cues["zh"][0]["end_ms"] == 2200, "caption clock")
    return tracks, {k: v*gain for k, v in bank.items()}, cues, np.pad(pcm, ((0, (N-EDGE)*edit.SPF), (0, 0)))


def distinguish(ref, decoded, idx):
    """A full-frame hash can differ on compression noise alone. Test actual contrast on changed pixels."""
    check(ref.shape == decoded.shape and ref.dtype == decoded.dtype == np.uint8, "invalid comparison")
    rows = []
    for t in range(71, 134):
        keys = sorted(set(map(int, idx[:, t])))
        for i, a in enumerate(keys):
            for b in keys[i+1:]:
                expected = ref[a].astype(np.int16)-ref[b]
                observed = decoded[a].astype(np.int16)-decoded[b]
                threshold = min(16, int(np.max(np.abs(expected))))
                check(threshold > 0, "duplicate alternative")
                mask = np.abs(expected) >= threshold
                x = expected[mask].astype(np.float64)
                y = observed[mask].astype(np.float64)
                # Compare only signed differences at the source-determined pixels.
                ratio = float((x*y).sum()/(x*x).sum())
                rows.append(dict(frame=t, first=a, second=b, threshold=threshold, measured=int(mask.sum()),
                                 signed_contrast=round(ratio, 6), retained=bool(.5 <= ratio <= 1.5)))
    return rows


def picture(path, folder, film, lang, vf, cues, idx):
    expected = story.rocket.render(film, vf, folder)
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                                   "-map", "0:v:0", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
                                   "-f", "rawvideo", "-"], timeout=75)
    decoded = np.frombuffer(raw, np.uint8).reshape(film.shape)
    quality = story.prev.audit.fidelity.compare(expected, decoded)
    check(not quality["collapsed"] and not quality["ambiguous"] and quality["mean"] < .6 and
          quality["peak"] < 1.3 and quality["yuv_mean"] < 1.6, f"picture: {quality}")
    changed = np.flatnonzero(np.any(expected != film, axis=1))
    check(changed.tolist() == (list(range(33, 66)) if vf else []), "caption edges")
    signals = {}
    if vf:
        band = story.rocket.band
        signals = story.grid.compare_pixels(band(film), band(expected), band(decoded), cues[lang], "ac5001", lang)
        check(not signals["weak"] and signals["visible"] == 33, "caption contrast")
    pairs = distinguish(film, decoded, idx)
    core = {sha(decoded[indices[75:130]]) for indices in idx}
    check(len(core) == len(idx), "codec merged whole variants")
    return dict(source=sha(expected), decoded=sha(decoded), signals=signals, core_distinct=len(core),
                fidelity=quality, pair_count=len(pairs), weakest=min(x["signed_contrast"] for x in pairs),
                strongest=max(x["signed_contrast"] for x in pairs),
                contrast_misses=sum(not x["retained"] for x in pairs)), pairs


def exercise(root, pins, info, film, pcm, indices, audio, alt, opts):
    cuts = testclock(indices)
    tracks, bank, cues, padded = source_clock(pins, root, audio, info, pcm)
    refs = edit.sound.templates(root, pins)
    keys = sorted({0, 33, 66, 71, 75, 95, 108, 130, 154, 181, 211, *(int(x["offset"]) for x in alt)})
    options = ",".join(f"{i/30:.9f}" for i in keys)
    results, comparisons = {}, []
    with TemporaryDirectory(dir=root, prefix=".ac5001-codec-") as scratch:
        folder = Path(scratch)
        filters, sidecars = story.prepare(pins, folder, True, "ac5001", cues)
        padded.tofile(folder/"mix.pcm")
        (folder/"markers.txt").write_bytes(guide.markers(cuts))
        for lang in story.LANG:
            path = folder/(lang+".mp4")
            vf = filters.get(lang)
            guide.encode(path, folder, folder, film, vf, options, opts)
            check(path.is_file() and not path.is_symlink(), "unexpected test media")
            qa = story.legacy.dual.probe(path, N)
            bookmarks = story.bookmarks(path, cuts)
            visual, pairs = picture(path, folder, film, lang, vf, cues, indices)
            sound = guide.sound_qa(path, padded, bank, refs, tracks, cuts)
            check(qa["sha256"] == file_sha256(path) and len(bookmarks) == len(cuts) and
                  len(sound["timings"]) == 2 and all(x["lag_samples"] == 0 for x in sound["timings"]),
                  "missing chapter, changed media or shifted sound")
            results[lang] = dict(bytes=path.stat().st_size, test_sha256=qa["sha256"],
                                 pts_sha256=qa["pts"]["pts_sha256"], aac=qa["aac"], sound=sound,
                                 picture=visual, media={k: qa["media"][k] for k in
                                 ("width", "height", "frame_rate", "frame_count", "video_codec",
                                  "audio_codec", "audio_sample_rate", "audio_channels")})
            comparisons.extend(dict(edition=lang, **p) for p in pairs)
            print(lang, "pairs", len(pairs), "contrast misses", visual["contrast_misses"], flush=True)
    check(len({q["aac"] for q in results.values()}) == len({q["pts_sha256"] for q in results.values()}) == 1
          and len({q["picture"]["source"] for q in results.values()}) == 3 and
          len({q["picture"]["decoded"] for q in results.values()}) == 3, "edition drift")
    return results, comparisons, sidecars, cues, keys


def build(root):
    pins = {}
    docs, reel, pcm = edit.build(root)
    check(sha(docs["SHA256SUMS.txt"]) == V448 and len(reel) == N, "changed edit")
    edit.delivery.verify(root/edit.OUT, docs, {})
    info, table, audio, alt = geo.readback(root, pins, edit.OUT, V448,
                                          ["SUMMARY.json", "SELECTOR_MAP.csv", "SOUND.csv", "ALTERNATES.csv"])
    check(not info["render_allowed"] and sha(reel) == info["yuv_sha256"] and sha(pcm) == info["sound"]["pcm_sha256"],
          "missing or changed inputs")
    idx = np.array([json.loads(x["catalog_index"]) for x in table], np.int32)
    args = (root, pins, info, reel, pcm, idx, audio, alt)
    baseline, first, *old = exercise(*args, BASE_OPTIONS)
    opts = protective_zones(idx)
    results, pairs, sides, cues, keys = exercise(*args, opts)
    check(old == [sides, cues, keys] and len(pairs) == 1681*3 and
          all(all(a[key] == b[key] for key in ("edition", "frame", "first", "second", "threshold", "measured"))
              for a, b in zip(first, pairs, strict=True)), "changed contrast references")
    for lang, item in results.items():
        prev = baseline[lang]
        check(item["picture"]["source"] == prev["picture"]["source"] and item["aac"] == prev["aac"] and
              item["pts_sha256"] == prev["pts_sha256"], "different input during comparison")
    misses = sum(not x["retained"] for x in pairs)
    check(not misses, "lost source contrast in protected encode")
    regressions = [x for x in first if not x["retained"]]
    summary = dict(family="ac5001", role="INTERNAL_CODEC_TEST_ONLY", review_additions=0, media_saved=0,
                   release_allowed=False, human_approved=False, upload=False, input=V448, options=opts,
                   baseline_options=BASE_OPTIONS, baseline=baseline, baseline_misses=len(regressions),
                   keyframes=keys, reference_frames=EDGE, alternative_test_frames=N-EDGE, results=results,
                   subtitle_hashes=sides, editorial_captions=cues, audio_delta_samples=0,
                   contrast_pairs=len(pairs), contrast_misses=misses, contrast_passed=not misses,
                   note="Only the reference is continuous. Caption text and end are editorial. No route ordering claim.")
    return base.policy.outputs(summary, pins, CONTRAST=pairs, BASELINE_CONTRAST=first)


def run(root, mode):
    docs = build(root)
    edit.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), "codec test only; no persistent media")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
