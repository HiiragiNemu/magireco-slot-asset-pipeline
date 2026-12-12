"""Rebuild only ac1102 JA/ZH from the pinned clean master and unchanged AAC.

The supplement is a listening draft, not game-authored text or approval.
Run as a module with --mode preflight, build or verify.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from .build_ac0005_title_audio_revision import load, require, verified
from .build_independent_scene_release import parse_srt, subtitle_filter
from .build_native416_authoritative_longform_review_hub import (
    file_sha256, probe_media, read_plan, write_json,
)
from .build_no_bgm_story_family_editions import assert_srt_round_trip
from .rebuild_native416_sample_clock import clean, packets, stream_sha

TOOL = Path(__file__).resolve().parent
BASE = TOOL / "series_proposals/native416_authoritative_longform_review_hub_v17_20261212.json"
BASE_SHA = "996888E3F471658290D019DD2D74D658A22DE450DE513EE34E9EE5711F96A083"
SUPPLEMENT = TOOL / "translations/ac1102_ranch_listening_supplement_v296.json"
TEXT_SHA = "D46985DCCBD38D672FFBF7A681933E5D3F7317630DE5EAD179E850ACBA3A64EA"
MANIFEST_SHA = "AE31C35235FD20DB000167CD471EE8B3E3C9126A1357BE124477055B1FE05232"
DIRECT_SHA = "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985"
GRID_SHA = "87D1434C8A3196BFA4DA07BC3D7405CC74C63BE9808CDB5BE55804B7B5A11CF2"
ASR_SHA = "317222BBFE890CB9009CFD026A545200076B9867059F20B7774C08320085FD3F"
AAC_SHA = "E304874A0614E7D56ECFBB5F62D74515F1B8980C2A82DE8C8A27B8C254F299F6"
OUT = "no_bgm_editions_v296_ac1102_voice_captions_20261212"
GROUP = "ac1102_exhaustive_native416_v296"
LANGS = ("ja", "zh")
PAGES = (("4036", 0), ("4043", 0), ("4044", 0), ("4046", 0), ("4046", 2300),
         ("4046", 4900), ("4046", 6167))
ONSET = {"4036": 88933, "4043": 111500, "4044": 112534, "4046": 118800}
TRIM_ENDS = {1133: 2300, 8133: 9300, 14833: 16000, 21833: 23000, 110200: 111500}


def bound(path, sha):
    require(file_sha256(path) == sha, f"source drift: {path}")
    return load(path)


def source_windows(root, timeline):
    direct = bound(root / "native416_direct_callbacks_v288_20261212/DIRECT.json", DIRECT_SHA)
    grid = bound(root / "native416_review_voice_grid_v289_20261212/VOICE_GRID.json", GRID_SHA)
    audit = bound(root / "ac1102_caption_check_v295_20261212/ASR.json", ASR_SHA)
    require(audit["source_sha256"] == DIRECT_SHA, "ASR input mismatch")
    items = [q for q in grid["review"] if q["family"] == "ac1102"
             and q.get("caption") == "VOICE_WITHOUT_DISPLAY_TEXT"]
    require(len(items) == 4 and {q["request"] for q in items} == ONSET.keys(), "unexpected gap set")
    windows = {}
    for q in items:
        k = q["request"]
        src = direct["sources"][k]
        verified(src)
        cut, = [v for v in timeline if v["event"] == q["event"]]
        callback, = [v for v in direct["callbacks"] if v["event"] == q["event"]
                     and v["request"] == k and v["host"] == q["host"]]
        frame = callback["predicted_frame"]
        sample = cut["start_sample"] + q["input_ms"] * 48
        require(q["state"] == "PARENT_GRID" and q["predicted_frame"] == frame
                and abs(q["input_ms"]*48-frame*1600) <= 24
                and round(sample/48) == ONSET[k] and abs(q["release_sec"]*48000-sample) < 1
                and q["cosine"] > .5 and abs(q["lag_samples"]) < 256
                and callback["sound_id"] == src["sound_id"] and src["bus"] == "VOICE"
                and src["code"].split("_")[1] == "fer"
                and audit["voices"][k]["sha256"] == src["sha256"]
                and sample+src["samples"] <= cut["end_sample"], f"unbound voice: {k}")
        windows[k] = dict(event=q["event"], host=q["host"], frame=frame, start_sample=sample,
                          source_sha256=src["sha256"], label=src["code"],
                          end_ms=round((sample+src["samples"])/48))
    return windows


def revise(rows, lang, draft, windows):
    pages = draft["pages"]
    require(lang in LANGS and draft["status"] == "DRAFT_HUMAN_PLAYBACK_REQUIRED"
            and tuple((p["request"], p["offset_ms"]) for p in pages) == PAGES, "wrong draft pages")
    require(len(rows) == 29 and rows[-1]["start_ms"] == 127200
            and {r["start_ms"] for r in rows} >= TRIM_ENDS.keys(), "unexpected base cues")
    revised = [dict(row) for row in rows]
    for row in revised:
        old = row["end_ms"]
        row["end_ms"] = TRIM_ENDS.get(row["start_ms"], old)
        require(row["end_ms"] <= old, "would extend a source cue")
    for p in pages:
        key, offset = p["request"], p["offset_ms"]
        text = p[lang].strip()
        require(text and len(text.splitlines()) <= 2, "invalid subtitle")
        if offset == 0:
            text = draft["speaker"][lang] + "：" + text
        revised.append(dict(start_ms=ONSET[key]+offset, end_ms=windows[key]["end_ms"], text=text))
    revised.sort(key=lambda c: c["start_ms"])
    for row, nxt in zip(revised, revised[1:]):
        if 118800 <= row["start_ms"] < 127200:
            row["end_ms"] = min(row["end_ms"], nxt["start_ms"])
        require(row["start_ms"] < row["end_ms"] <= nxt["start_ms"], "overlap or empty cue")
    require(revised[-1] == rows[-1] and revised[-2]["end_ms"] == 127200
            and all(b["end_ms"]-b["start_ms"] >= 500 for b in revised if b["start_ms"] >= 88000),
            "lost final line or page too short")
    return revised


def inputs():
    bound(BASE, BASE_SHA)
    plan = read_plan(BASE)
    root = Path(plan["hub_root"]).parent
    group, = [g for g in plan["groups"] if g["family"] == "ac1102"]
    verified(group["evidence"])
    for m in group["media"]:
        verified(m)
    base = Path(group["media"][0]["path"]).parents[1]
    meta = bound(base / "manifests/family_editions_manifest.json", MANIFEST_SHA)
    artifacts = meta["artifacts"]
    paths = {k: verified({**a, "path": str(base/a["path"])}) for k, a in artifacts.items()
             if k.startswith(("subtitles_", "video_")) or k.endswith("_master")}
    require(all(paths["video_"+m["edition"]].samefile(m["path"]) for m in group["media"]),
            "master does not belong to base release")
    font, = [verified(s) for s in meta["source_snapshots"] if s["label"] == "audited subtitle font"]
    profile, = [s for s in meta["source_snapshots"] if "layout 416x232" in s["label"]]
    layout = bound(TOOL/"subtitle_layout_profiles"/Path(profile["path"]).name, profile["sha256"])
    draft = bound(SUPPLEMENT, TEXT_SHA)
    windows = source_windows(root, meta["timeline"])
    cues = {lang: revise(parse_srt(paths["subtitles_"+lang]), lang, draft, windows) for lang in LANGS}
    require([(r["start_ms"], r["end_ms"]) for r in cues["ja"]] ==
            [(r["start_ms"], r["end_ms"]) for r in cues["zh"]], "JA/ZH clock differs")
    return root/OUT, group, paths, font, layout, windows, cues


def encode(folder, paths, font, layout, cues):
    (folder/"video").mkdir()
    (folder/"subtitles").mkdir()
    for lang in LANGS:
        srt = f"subtitles/ac1102__{lang}.srt"
        assert_srt_round_trip(folder/srt, cues[lang])
        # Use the existing audited font directory; no persistent font copy.
        font_dir = font.parent.as_posix().replace(":", "\\:")
        vf = subtitle_filter(layout, srt_path=srt, fonts_dir=font_dir)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n",
                        "-i", paths["clean_visual_master"], "-i", paths["no_bgm_audio_master"],
                        "-vf", vf, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
                        "-preset", "slow", "-crf", "14", "-pix_fmt", "yuv420p", "-c:a", "copy",
                        "-frames:v", "4091", "-movflags", "+faststart", f"video/ac1102__{lang}.mp4"],
                       cwd=folder, check=True)


def frames(path, points):
    expr = "+".join(f"eq(n\\,{i})" for i in points)
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", path,
        "-vf", f"select={expr},extractplanes=y", "-fps_mode", "passthrough",
        "-pix_fmt", "gray", "-f", "rawvideo", "-"])
    return np.frombuffer(raw, np.uint8).reshape((len(points), 232, 416)).astype(np.int16)


def verify(folder, final, group, paths, windows, cues):
    media, checked = [], {}
    mid = [(row["start_ms"]+row["end_ms"])*30//2000 for row in cues["ja"]]
    require(len(set(mid)) == len(mid) == 36, "cue sample collision")
    reference = frames(paths["clean_visual_master"], mid)
    require(stream_sha(paths["no_bgm_audio_master"], "a:0") == AAC_SHA, "wrong audio master")
    for lang in ("none", *LANGS):
        path = paths["video_none"] if lang == "none" else folder/f"video/ac1102__{lang}.mp4"
        dest = path if lang == "none" else final/path.relative_to(folder)
        probe = probe_media(path)
        clock = packets(path, 4091)
        require(probe["frame_count"] == 4091 and (probe["width"], probe["height"]) == (416, 232)
                and probe["frame_rate"] == "30/1" and probe["audio_sample_rate"] == 48000
                and probe["audio_channels"] == 2 and probe["video_codec"] == "h264"
                and probe["audio_codec"] == "aac" and clean(clock)
                and stream_sha(path, "a:0") == AAC_SHA, f"{lang} media drift")
        media.append(dict(edition=lang, path=str(dest), sha256=file_sha256(path), **probe))
        if lang == "none":
            require(np.array_equal(reference, frames(path, mid)), "base visual drift")
            continue
        sub = folder/f"subtitles/ac1102__{lang}.srt"
        require(parse_srt(sub) == cues[lang], "SRT round-trip")
        delta = np.abs(frames(path, mid)-reference)
        counts = (delta[:, 166:] > 50).sum(axis=(1, 2))
        top = delta[:, :155].mean(axis=(1, 2))
        require(min(counts) >= 45 and max(top) < 5, "missing burn or scene mismatch")
        checked[lang] = dict(srt_sha256=file_sha256(sub), srt_path=str(final/sub.relative_to(folder)),
                             midpoints=mid, changed_pixels=counts.tolist(),
                             max_upper_mae=round(float(max(top)), 6), clock=clock)
    return dict(schema="ac1102-caption-revision-v1", family="ac1102",
                status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", strict_no_bgm=True,
                source_media_modified=False, publication_approved=False, bilibili_uploaded=False,
                blocked_p16_p17_p18_leak_count=0, child_local_only_timing_leak_count=0,
                source_evidence=group["evidence"], manifest_sha256=MANIFEST_SHA,
                supplement_sha256=TEXT_SHA, asr_sha256=ASR_SHA, voice_grid_sha256=GRID_SHA,
                direct_sha256=DIRECT_SHA, windows=windows, aac_sha256=AAC_SHA, checks=checked,
                subtitle_source="listening_draft_not_game_text", media=media)


def check_revision(group, report):
    """Reject spliced base editions, invalid cue clocks and silent caption loss."""
    require(group["family"] == report["family"] == "ac1102"
            and group["review_group_id"] == GROUP and group["content_type"] == "story"
            and group["event_container_count"] == group["unique_complete_presentation_count"] == 15
            and group["media"] == report["media"]
            and report["schema"] == "ac1102-caption-revision-v1"
            and report["source_evidence"]["sha256"] ==
            "0498D542A268E8955A072209B7DEC026336C544F25E86493DB38426164F47143"
            and report["manifest_sha256"] == MANIFEST_SHA
            and report["direct_sha256"] == DIRECT_SHA and report["voice_grid_sha256"] == GRID_SHA
            and report["supplement_sha256"] == TEXT_SHA and report["asr_sha256"] == ASR_SHA
            and report["strict_no_bgm"] is True and report["publication_approved"] is False
            and report["subtitle_source"] == "listening_draft_not_game_text"
            and report["aac_sha256"] == AAC_SHA, "wrong caption evidence")
    require([m["edition"] for m in report["media"]] == ["none", "ja", "zh"]
            and report["media"][0]["sha256"] ==
            "48B63933E639B21148C0DFB8E86A37AFF8C416319D5650F35920C9C824A34C4C"
            and all(m["frame_count"] == 4091 for m in report["media"]), "wrong ranch editions")
    require({k: round(v["start_sample"]/48) for k, v in report["windows"].items()} == ONSET,
            "wrong caption onsets")
    checks = report["checks"]
    require(checks.keys() == set(LANGS) and checks["ja"]["midpoints"] == checks["zh"]["midpoints"],
            "JA/ZH sample grid mismatch")
    for row in checks.values():
        require(len(set(row["midpoints"])) == len(row["midpoints"]) == len(row["changed_pixels"]) == 36
                and min(row["changed_pixels"]) >= 45 and row["max_upper_mae"] < 5
                and clean(row["clock"]), "incomplete caption QA")


def run(mode):
    final, group, paths, font, layout, windows, cues = inputs()
    print(mode, "ac1102", len(cues["ja"]), "cues per language; four voice windows", flush=True)
    name = "PRODUCTION_VERIFICATION.json"
    if mode == "preflight":
        return
    if mode == "build":
        require(not final.exists(), "preserve immutable output")
        with tempfile.TemporaryDirectory(dir=final.parent, prefix=".ac1102-captions-") as temp:
            stage = Path(temp)/"release"
            stage.mkdir()
            encode(stage, paths, font, layout, cues)
            report = verify(stage, final, group, paths, windows, cues)
            write_json(stage/name, report)
            require(load(stage/name) == report, "failed readback")
            stage.rename(final)
    elif mode == "verify":
        require(verify(final, final, group, paths, windows, cues) == load(final/name), "report drift")
    else:
        raise ValueError(mode)
    print("PASS", mode, final, file_sha256(final/name))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mode", choices=["preflight", "build", "verify"], required=True)
    run(cli.parse_args().mode)
