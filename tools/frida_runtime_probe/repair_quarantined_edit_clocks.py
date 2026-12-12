"""Rehearse P16-18 audio and caption repairs, never publish from here.

Only P16 has missing caption windows. Keep a private comparison against its
existing edit. For P17/18 test audio in disposable storage; no new movies.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_quarantined_edits as old
from . import audit_native416_secondary_audio as secondary
from . import repair_ac1102_voice_captions as cap
from . import repair_native416_limiter_clock as fx
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_limiter_release import measure
from .audit_native416_shared_endings import pinned


OUT = "native416_quarantined_diagnostics_v326_20261213"
BASE = "1E8F073E7AAF9E57AED5AA0FCEE48066A7D4567F03BDDC9B42E04993EA5F0612"
COMPARISON = "C9805790DDB9A6A3137CA5B5EA46B9D0D5C434D8AC95174BD8B62DC7CE65D941"
P16 = "ac6003"
LANGS = ("ja", "zh")
DRAFT = {
    ("ac6003_006", "cap6003_mb_mif_006_01"): ("魔法少女が死なずに済むようになるんです！", "魔法少女们就不用死了！"),
    ("ac6003_007", "cap6003_mb_yac_005_01"): ("マギウスも", "无论是Magius，"),
    ("ac6003_007", "cap6003_mb_yac_005_02"): ("あなたも！", "还是你！"),
}
LIMITS = {"ac6003": (2222, 9, 10, 12), "ac6004": (1407, 8, 8, 10), "ac6005": (941, 6, 4, 8)}


def edit_inputs(root):
    folder = root/old.OUT
    pins = {}
    history.link(pins, folder/"SHA256SUMS.txt", BASE)
    sums = {name: digest for digest, name in
            (line.split() for line in (folder/"SHA256SUMS.txt").read_text().splitlines())}
    c = old.census
    refs = pinned(pins, root/c.COVER/"SUMMARY.json", c.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    events, hosts = secondary.tables(root, pins, "EVENTS.csv", "HOSTS.csv")
    audio, captions = (old.by_event(pinned(pins, folder/k, sums[k])) for k in ("AUDIO.csv", "CAPTIONS.csv"))
    return dict(pins=pins, refs=refs, binary=binary, hosts=old.by_event(hosts),
                events={x["event"]: x for x in events}, audio=audio, captions=captions)


def parent_window(x, host, key):
    """Use both ends of the parent window, not the 30-frame child duration."""
    a, b = x["event_global_start_frame"], x["event_global_end_frame_exclusive"]
    first, last = json.loads(host["fields"])[:2]
    check(host["role"] == "primary" and x["event_global_start_resolved"] is True
          and x["timing_scope"] == "event_global_exact_parent_scene_and_motion_key"
          and host["host"] == x["z2d_name"] == key["z2d_name"]
          and key["request_id"] == x["voice_request_id"]
          and (bool(key.get("subtitle_only")) == (not x["voice_request_id"]))
          and a == int(host["start"]) == first+int(host["cut_offset"]) == key["event_global_start_frame"]
          and b == last+int(host["cut_offset"])+1 == key["event_global_end_frame_exclusive"]
          and 0 <= a < b, "parent caption mismatch")
    return a, b


def confirm_capture(d, capture):
    check(capture["event"] == d["event"] and int(capture["code_hex"], 16) == int(d["event_code_hex"], 16),
          "capture event mismatch")
    sounds = Counter((x["request_id"], x["relative_ms"], x["ogg_name"]) for x in capture["sound_assets"])
    check(sounds == Counter((x["request_id"], x["start_ms"], x["ogg_name"]) for x in d["audio"]),
          "capture sound mismatch")
    # Old logs contain volatile absolute paths. Match only the logical OGG
    # name here; the current D: media and its digest are bound separately.
    actual = Counter((x["start_ms"], x["end_ms"], x["text"], x["voice_start_ms"],
                      Path(x["ogg_path"]).name, x["mapping_basis"]) for x in capture["subtitles"])
    voice = {x["request_id"]: x["ogg_name"] for x in d["audio"]}
    check(actual == Counter((x["start_ms"], x["end_ms"], x["text"], x["voice_start_ms"],
                             voice[x["voice_request_id"]], x["evidence"]) for x in d["subtitles"]),
          "capture caption mismatch")


def window(x, t, d, ctx, scenes):
    req, k = x["voice_request_id"], t["event"]
    if d["runtime_event_manifest_sources"]:
        check(x["subtitle_source"] == "official_runtime_capture" and req, "missing runtime text")
        # Compare each window against the exact event edit, not the audio onset.
        a, b = [t["start_frame"]*1000//30+x[tag] for tag in ("start_ms", "end_ms")]
        return a, b, "RUNTIME_TEXT"
    check(req or old.is_exact_graphical_continuation(x), "unbound silent text")
    overrides = pinned(ctx["pins"], Path(x["timing_override_source"]), x["timing_override_sha256"])
    check(overrides["event"] == k and int(overrides["event_code_hex"], 16) == int(d["event_code_hex"], 16)
          and overrides["frame_rate"] == "30/1", "timing evidence from a different event")
    for s in overrides["source_bindings"]:
        history.link(ctx["pins"], Path(s["path"]), s["sha256"])
    key, = [y for y in overrides["cues"] if y["z2d_name"] == x["z2d_name"]]
    host, = [h for h in ctx["hosts"][k] if h["host"] == x["z2d_name"]]
    secondary.verify_host(ctx["events"][k], host, scenes[k])
    a, b = parent_window(x, host, key)
    check(b <= t["end_frame"]-t["start_frame"], "outside edit")
    # Floor once after adding the chapter; at 30 fps the target frame is the
    # first frame at or after this millisecond. Verify against decoded output.
    return (t["start_frame"]+a)*1000//30, (t["start_frame"]+b)*1000//30, "PARENT_KEY"


def recover_text(row, originals):
    texts = {}
    if row["in_both_srt"] == "False":
        check(row["kind"] == "GRAPHICAL_CONTINUATION" and not row["request"]
              and (row["event"], row["host"]) in DRAFT, "unexpected missing text")
        ja, zh = DRAFT[row["event"], row["host"]]
        check(row["text"] == ja, "continuation text changed")
        return {"ja": ja, "zh": zh}
    check(row["in_both_srt"] == "True", "unknown subtitle status")
    for lang in LANGS:
        hits = [x for x in originals[lang] if all(abs(int(row[k])-x[k]) <= 1 for k in ("start_ms", "end_ms"))]
        check(len(hits) == 1 and hits[0]["text"], "ambiguous subtitle")
        originals[lang].remove(hits[0])
        texts[lang] = hits[0]["text"]
    check(texts["ja"].endswith(row["text"]), "Japanese text mismatch")
    return texts


def caption_rows(ctx, t, d, scenes, originals):
    k = t["event"]
    expected = list(ctx["captions"][k])
    for x in d["subtitles"]:
        row, = [y for y in expected if (y["host"], y["request"], y["text"]) ==
                (x.get("z2d_name", ""), x["voice_request_id"], x["text"])]
        expected.remove(row)
        a, b, basis = window(x, t, d, ctx, scenes)
        check(0 <= a < b and abs(a-int(row["start_ms"])) <= 2 and abs(b-int(row["end_ms"])) <= 2,
              "unexpected text displacement")
        texts = recover_text(row, originals)
        if k == "ac6003_010" and row["request"] == "3251":
            check(texts["ja"] == "あなた達は\n誰を犠牲にして\n誰を救うの！", "unexpected line wrap")
            texts["ja"] = "あなた達は誰を犠牲にして\n誰を救うの！"
        yield dict(event=k, request=row["request"], host=row["host"], basis=basis,
                   start_ms=a, end_ms=b, first=(a*30+999)//1000, end_exclusive=(b*30+999)//1000,
                   added_draft=row["in_both_srt"] == "False", **texts)
    check(not expected, "unmatched caption rows")


def sound_window(t, row, wave):
    check(t["event"] == row["event"] and row["role"] in ("VOICE", "SE"), "wrong event or audio bus")
    check(row["sound_clock"] in ("STRUCTURAL", "RUNTIME"), "unknown clock")
    measured = int(row["source_start_ms"])*48
    offset = measured if row["sound_clock"] == "RUNTIME" else int(row["static_frame"])*fx.SPF
    check(offset >= 0 and abs(offset-measured) <= 16
          and t["start_sample"]+measured == int(row["edited_sample"]), "uncertain cue offset")
    start = t["start_sample"]+offset
    n = min(len(wave), t["end_sample"]-start)
    check(n > 0 and (n == len(wave) or (
        (row["event"], row["request"], row["role"], len(wave)-n) == ("ac6003_010", "2144", "SE", 2)
        and not wave[n:].any())), "unproven tail truncation")
    return start, n


def inputs(root, ctx, family):
    pins = ctx["pins"]
    ref = ctx["refs"][family]
    meta = pinned(pins, Path(ref["path"]), ref["sha256"])
    key = "runtime_scene_motion" if family == "ac6005" else "runtime_family_scene_motion"
    ref = meta["source_bindings"][key]
    scenes = pinned(pins, Path(ref["path"]), ref["sha256"])["events"]
    m, _, media, _, before = old.package(root, family, pins)
    snaps = {Path(s["path"]): s["sha256"] for s in m["source_snapshots"]}
    frames, voice, se, subtitles = LIMITS[family]
    check(frames == m["timeline"][-1]["end_frame"], "different edit")

    def artifact(name):
        s = m["artifacts"][name]
        paths = [Path(p) for p in pins if Path(p).name == Path(s.get("path", s.get("relative_path"))).name
                 and pins[p] == s["sha256"]]
        check(len(paths) == 1, "ambiguous original")
        return paths[0]

    originals = {lang: cap.parse_srt(artifact("subtitles_"+lang)) for lang in LANGS}
    captions, stems, journal, buses = [], [], [], {}
    out = np.zeros((frames*fx.SPF, 2), "<f4")
    for t in m["timeline"]:
        k = t["event"]
        path, = [p for p in snaps if p.parts[-2:] == ("events", k+".json")]
        d = pinned(pins, path, snaps[path])
        check(d["event"] == k and t["start_sample"] == t["start_frame"]*fx.SPF
              and t["end_sample"] == t["end_frame"]*fx.SPF and not t["inserted_gap_frames"],
              "edit grid drift")
        if d["runtime_event_manifest_sources"]:
            log, = d["runtime_event_manifest_sources"]
            confirm_capture(d, pinned({}, Path(log["path"]), log["sha256"]))
        captions.extend(caption_rows(ctx, t, d, scenes, originals))
        expected = list(ctx["audio"][k])
        for cue in d["audio"]:
            row, = [y for y in expected if y["request"] == cue["request_id"]]
            expected.remove(row)
            p = Path(cue["path"])
            check(row["source_sha256"] == snaps[p] and cue["start_ms"] == int(row["source_start_ms"])
                  and p.name == cue["ogg_name"] and p.name.startswith("snd_")
                  and bool(d["runtime_event_manifest_sources"]) == (row["sound_clock"] == "RUNTIME"),
                  "sound changed")
            history.link(pins, p, snaps[p])
            sid = int(p.name.split("_")[1])
            check(buses.setdefault(sid, row["role"]) == row["role"], "conflicting buses")
            wave, delta = fx.source_wave(p, fx.ogg_samples(p.read_bytes()))
            start, used = sound_window(t, row, wave)
            out[start:start+used] += wave[:used]
            stems.append(wave[:used])
            journal.append(dict(event=k, request=row["request"], sound_id=sid, role=row["role"],
                                basis=row["sound_clock"], start_sample=start, old_sample=int(row["edited_sample"]),
                                samples=used, zero_tail=len(wave)-used, decoder_delta=delta, source=str(p),
                                sha256=snaps[p]))
        check(not expected, "missing sound request")
    build, roles = fx.mix.read_sound_divide_values(ctx["binary"], set(buses))
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b"
          and all(fx.mix.VOLUME_BUS[roles[s]] == role for s, role in buses.items()), "bus mismatch")
    captions.sort(key=lambda x: x["start_ms"])
    check(len(captions) == subtitles and not any(originals.values())
          and all(a["end_exclusive"] <= b["first"] for a, b in zip(captions, captions[1:]))
          and all(x["first"] < x["end_exclusive"] <= frames for x in captions), "text overlap or coverage")
    check(Counter(x["role"] for x in journal) == Counter(VOICE=voice, SE=se)
          and Counter((x["event"], x["request"]) for x in captions if x["request"]) ==
          Counter((x["event"], x["request"]) for x in journal if x["role"] == "VOICE"), "request coverage")
    peak = float(abs(out).max())
    check(np.isfinite(peak) and peak > 0, "empty or nonfinite PCM")
    gain = min(1., .8/peak)
    out *= gain
    info = dict(family=family, frames=frames, audio_sources=len(stems), voices=voice, se=se,
                pcm_sha256=sha(out), gain=gain, raw_peak=peak, prior_overrange=int((abs(before)>1).sum()),
                caption_count=subtitles, added=sum(x["added_draft"] for x in captions),
                status="QUARANTINED", human_approved=False, publishable=False, old_files=media)
    visual = {}
    if family == P16:
        s = m["artifacts"]["clean_visual_master"]
        master = artifact("video_none").parents[1]/s["path"]
        history.link(pins, master, s["sha256"])
        check(fx.stream_sha(master, "v:0") == fx.stream_sha(artifact("video_none"), "v:0"),
              "master does not match the prior clean picture")
        layout, = [s for s in m["source_snapshots"] if "layout 416x232" in s["label"]]
        font, = [s for s in m["source_snapshots"] if s["label"] == "audited subtitle font"]
        visual = dict(master=master, font=Path(font["path"]),
                      layout=pinned(pins, Path(layout["path"]), layout["sha256"]))
        history.link(pins, visual["font"], font["sha256"])
    return info, captions, journal, stems, out, visual


def check_audio(path, info, journal, stems, pcm):
    clock = cap.packets(path, info["frames"])
    decoded = fx.audio(path)
    peak = float(abs(decoded).max())
    check(0 <= len(decoded)-len(pcm) < 1024 and 0 < peak < 1 and cap.clean(clock),
          "unexpected AAC grid, peak or length")
    for row, stem in zip(journal, stems, strict=True):
        observed = measure(stem, pcm, decoded, row["start_sample"], info["gain"])
        row.update(observed)
        check(observed["lag"] == 0 and observed["cosine"] > .95, f"weak source match: {row}")
    info.update(aac_sha256=fx.stream_sha(path, "a:0"), decoded_sha256=sha(decoded), peak=peak, clock=clock,
                min_cosine=min(c["cosine"] for c in journal), aligned=len(journal))


def srt_rows(rows, lang):
    check(lang in LANGS and all(1 <= len(x[lang].splitlines()) <= 2 for x in rows), "invalid caption")
    return [dict(start_ms=x["start_ms"], end_ms=x["end_ms"], text=x[lang]) for x in rows]


def render(folder, visual, captions, aac):
    for lang in ("none", *LANGS):
        if lang == "none":
            options = ["-c:v", "copy"]
        else:
            srt = f"ac6003__{lang}.srt"
            cap.assert_srt_round_trip(folder/srt, srt_rows(captions, lang))
            font_dir = visual["font"].parent.as_posix().replace(":", "\\:")
            vf = cap.subtitle_filter(visual["layout"], srt_path=srt, fonts_dir=font_dir)
            options = ["-vf", vf, "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-pix_fmt", "yuv420p"]
        subprocess.run(["ffmpeg", "-nostdin", "-xerror", "-v", "error", "-n",
                        "-i", visual["master"], "-i", aac, "-map", "0:v:0", "-map", "1:a:0",
                        *options, "-c:a", "copy", "-movflags", "+faststart", f"ac6003__{lang}.mp4"],
                       check=True, cwd=folder)


def check_picture(folder, visual, captions, info):
    samples = sorted({n for row in captions for n in (
        row["first"]-1, row["first"], (row["first"]+row["end_exclusive"])//2,
        row["end_exclusive"]-1, row["end_exclusive"])})
    ref = cap.frames(visual["master"], samples)
    controls = []
    media = []
    for lang in ("none", *LANGS):
        path = folder/f"ac6003__{lang}.mp4"
        probe = cap.probe_media(path)
        check(probe["frame_count"] == info["frames"] and (probe["width"], probe["height"]) == (416, 232)
              and probe["frame_rate"] == "30/1" and probe["audio_sample_rate"] == 48000
              and probe["audio_channels"] == 2 and probe["video_codec"] == "h264"
              and probe["audio_codec"] == "aac" and cap.clean(cap.packets(path, info["frames"]))
              and fx.stream_sha(path, "a:0") == info["aac_sha256"], "mux changed: "+lang)
        media.append(dict(name=path.name, sha256=file_sha256(path), **probe))
        if lang == "none":
            check(fx.stream_sha(path, "v:0") == fx.stream_sha(visual["master"], "v:0"), "picture drift")
            continue
        check(cap.parse_srt(folder/f"ac6003__{lang}.srt") == srt_rows(captions, lang), "sidecar mismatch")
        delta = abs(ref-cap.frames(path, samples))
        for n, d in zip(samples, delta, strict=True):
            active = any(x["first"] <= n < x["end_exclusive"] for x in captions)
            changed = int(np.count_nonzero(d[166:] > 55))
            check((changed > 45 if active else changed < 10) and d[:145].mean() < 5,
                  f"wrong burn {lang} frame {n}: {active=} {changed=}")
            controls.append(dict(edition=lang, frame=n, active=active, changed_pixels=changed))
    info.update(private_comparison=media, burn_probes=len(controls))
    return controls


def report(root, scratch, folder=None, *, writing=False):
    ctx = edit_inputs(root)
    groups, captions, cues, controls = [], [], [], []
    for family in LIMITS:
        info, text, journal, stems, pcm, visual = inputs(root, ctx, family)
        tmp = scratch/(family+".m4a")
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-n", "-f", "f32le", "-ar", "48000",
                        "-ac", "2", "-i", "pipe:0", "-af", "asettb=1/48000,asetpts=N",
                        "-c:a", "aac", "-b:a", "192k", tmp], input=memoryview(pcm).cast("B"), check=True)
        check_audio(tmp, info, journal, stems, pcm)
        if family == P16 and folder:
            if writing:
                render(folder, visual, text, tmp)
            controls = check_picture(folder, visual, text, info)
        groups.append(info)
        captions.extend(text)
        cues.extend(journal)
    summary = dict(groups=groups, status="QUARANTINED", coverage_complete=False, publishable=False,
                   human_approved=False, review_additions=0, with_bgm=False,
                   scope="Same edits only. P16 draft; P17/18 audio rehearsal only. Does not prove lip sync, "
                         "layer coverage, editorial boundaries, actual sound stops or all native outcomes.")
    data = {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(ctx["pins"]),
            "CAPTIONS.csv": history.csv_bytes(captions), "AUDIO.csv": history.csv_bytes(cues)}
    if folder:
        data["P16_BURN_IN.csv"] = history.csv_bytes(controls)
        sums = {k: sha(v) for k, v in data.items()}
        for lang in ("none", *LANGS):
            for ext in (("mp4",) if lang == "none" else ("mp4", "srt")):
                p = folder/f"ac6003__{lang}.{ext}"
                sums[p.name] = file_sha256(p)
        data["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(sums.items())).encode()
    return data


def run(root, mode):
    dest = root/OUT
    check(mode in ("preflight", "build", "verify"), "bad mode")
    if mode == "build":
        check(not dest.exists(), "immutable comparison already exists")
    if mode == "verify":
        check(dest.is_dir() and not dest.is_symlink() and dest.resolve().parent == root, "wrong folder")
        check(file_sha256(dest/"SHA256SUMS.txt") == COMPARISON, "comparison digest mismatch")
    with TemporaryDirectory(prefix="clock-check-", dir=root) as work:
        scratch = Path(work)
        folder = None
        if mode == "build":
            folder = scratch/"quarantine"
            folder.mkdir()
        elif mode == "verify":
            folder = dest
        data = report(root, scratch, folder, writing=mode == "build")
        for g in json.loads(data["SUMMARY.json"])["groups"]:
            print(g["family"], g["status"], g["aligned"], g["min_cosine"], g["peak"], g["added"])
        if mode == "build":
            history.save(folder, data)
            folder.rename(dest)
        if folder:
            for name, payload in data.items():
                check((dest/name).read_bytes() == payload, "verification mismatch: "+name)
            expected = {line.split()[1] for line in data["SHA256SUMS.txt"].decode().splitlines()}
            check({p.name for p in dest.iterdir()} == expected | {"SHA256SUMS.txt"}, "folder drift")
            print(dest, sha(data["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("preflight", "build", "verify"), default="preflight")
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
