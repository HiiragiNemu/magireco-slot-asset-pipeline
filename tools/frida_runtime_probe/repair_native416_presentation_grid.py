"""v334: correct verified MP4 presentation ticks and burns; never edit v21 or shift sound.

A single review generation. Rerun with --mode verify after switching CURRENT.
"""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_caption_exits as exits
from . import audit_native416_picture_pts as pts
from . import audit_native416_subtitle_pixels as pix
from . import build_native416_authoritative_longform_review_hub as hub
from . import repair_ac1101_dual_stream as alpha
from . import report_final_media_history as history
from . import verify_native416_mux_clock as mux
from .audit_final_media_history import check, file_sha256, read, sha
from .audit_native416_shared_endings import pinned

fx, cap = exits.fx, alpha.cap
OUT = "no_bgm_editions_v334_native416_presentation_grid_20261213"
PLAN = fx.PLAN.with_name("native416_authoritative_longform_review_hub_v22_20261213.json")
RELEASE = "authority_v22_35families_20261213"
KIND = "presentation_grid_revision"
BASE_INDEX = exits.cv.v21.INDEX
TRIALS = "97E3DD387E6C403294E5A9D34C845CA76D04DCD8737570209C7C24F6CBC7D027"
PAGES = "FA68EB6F571A9690F724E522D540BE306ABE3BEFB0C4347BA14BDB87589502F5"
EXITS = "08FD9AF1E895AB70C165A9983D645A34B98EA297A80F3DEF88D9142DDF81ECFF"
ALPHA = "3E5712F76930C124F417998055CFD2994AAC06D10EC5EF1B6A0935D203DAD43F"
MUX_ONLY = {"ac0001", "ac0002", "ac0003", "ac7118", "ac4901", "ac0917"}
FAMILIES = set(fx.TARGETS) | MUX_ONLY
PHASE = {"ac1102", "ac1103", "ac7210", "ac7205"}
VERDICT = "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED"
RECORD = "PRODUCTION_VERIFICATION.json"
METRICS = {"ac1101": (31, 4, 4), "ac1102": (36, 2, 0), "ac1103": (33, 5, 2),
           "ac1104": (54, 27, 13), "ac7205": (9, 3, 0), "ac7206": (14, 0, 0), "ac7210": (4, 3, 0)}


def action(family, lang):
    check(family in FAMILIES, "outside correction set")
    if family in MUX_ONLY or (family in PHASE and lang == "none"):
        return "stream_copy"
    if lang in ("ja", "zh"):
        return "caption"
    check(lang == "none", "invalid edition")
    return "alpha_link" if family == alpha.FAMILY else "unchanged"


def base():
    check(file_sha256(fx.PLAN) == alpha.PLAN, "v21 manifest drift")
    return hub.read_plan(fx.PLAN)


def parent(root):
    plan = base()
    check(Path(plan["hub_root"]).parent.samefile(root), "wrong production root")
    index = Path(plan["hub_root"])/"releases"/fx.RELEASE/"HUMAN_REVIEW_INDEX.json"
    check(file_sha256(index) == BASE_INDEX, "v21 index drift")
    return {g["family"]: g for g in plan["groups"] if g["family"] in FAMILIES}


def audio_profile(old):
    # The original v265 ac0917 row used the hub default. Read only that
    # exception from the pinned v21 index. No generic fallback.
    if "audio_profile" in old:
        return old["audio_profile"]
    check(old["family"] == "ac0917" and old["review_group_id"] == "ac0917_exhaustive_native416_v265",
          "missing original audio classification")
    index = Path(base()["hub_root"])/"releases"/fx.RELEASE/"HUMAN_REVIEW_INDEX.json"
    rows = [x for x in pinned({}, index, BASE_INDEX) if x["family"] == "ac0917"]
    check(len(rows) == 3 and {r["audio_profile"] for r in rows} == {"no_bgm"}
          and {r["sha256"] for r in rows} == {m["sha256"] for m in old["media"]}, "lost audio profile")
    return "no_bgm"


def preflight(root, old, pins):
    f = old["family"]
    hub._validate_evidence(old, old["media"])
    ref = old["evidence"]
    report = pinned(pins, Path(ref["path"]), ref["sha256"])
    clocks = pinned(pins, root/pts.OUT/"CLOCKS.csv", mux.CLOCKS)
    trials = pinned(pins, root/mux.OUT/"TRIALS.csv", TRIALS)
    for item in old["media"]:
        lang = item["edition"]
        path = Path(item["path"])
        history.link(pins, path, item["sha256"])
        row, = [x for x in clocks if (x["family"], x["edition"]) == (f, lang)]
        check(path.samefile(row["path"]) and row["sha256"] == item["sha256"]
              and int(row["frames"]) == item["frame_count"]
              and (row["exact"] == "False") == (action(f, lang) == "stream_copy"), "wrong clock")
    return report, clocks, trials


def media_record(path, dest, old):
    n = old["frame_count"]
    probe = hub.probe_media(path)
    hub.validate_media_contract(old, probe, path.name)
    track, jumps = pts.probe(path, n)
    audio = cap.packets(path, n)
    digest = cap.stream_sha(path, "a:0")
    before = Path(old["path"])
    check(not jumps and track["exact"] and track["average_rate"] == "30/1"
          and cap.clean(audio) and audio["end_error_samples"] == 0
          and digest == cap.stream_sha(before, "a:0")
          and audio["packets"] == cap.packets(before, n)["packets"]
          and mux.structure(before) == mux.structure(path), f"media or clock drift {path}")
    return (dict(edition=old["edition"], path=str(dest), sha256=file_sha256(path), **probe),
            dict(pts=track, audio=audio, aac=digest, previous_sha256=old["sha256"]))


def copied(row, trial, before, dest, build):
    if build:
        proof = mux.compare(row, before, dest)
        check({k: str(v) for k, v in proof.items()} == trial, "changed remux result")
    check(cap.stream_sha(dest, "v:0") == trial["h264"] and cap.stream_sha(dest, "a:0") == trial["aac"]
          and trial["source_sha256"] == row["sha256"]
          and trial["chapter_metadata_sha256"] == sha(history.json_bytes(mux.structure(dest)["chapters"])),
          "packet or chapter drift")
    return trial


def revision(f, rows, edits, active):
    """Project verified host starts; trim only v330's disjoint-runtime exits."""
    old, new = [], []
    result = {lang: [] for lang in ("ja", "zh")}
    for i, x in enumerate(rows, 1):
        check(int(x["page"]) == i and x["family"] == f, "page sequence")
        a, b = int(x["start"]), int(x["end"])
        keyed = x["first"] != ""
        check(keyed == (x["stop"] != "") and keyed == (x["basis"] in
              ("PARENT_RUNTIME_KEY", "PARENT_STATIC_KEY", "RUNTIME_NUMBERED_HOST")), "unbound key")
        first, stop = (int(x["first"]), int(x["stop"])) if keyed else (None, None)
        start = first if keyed else a
        end = edits.get(str(i), b)
        check(0 <= start < end and a-start in (0, 1), "invalid onset")
        if end != b:
            check(x["basis"] in ("PARENT_RUNTIME_KEY", "RUNTIME_NUMBERED_HOST")
                  and stop == end < b, "exit not bound to runtime")
        old.append(dict(x, page=i, start=a, end=b, first=first, stop=stop))
        new.append(dict(old[-1], start=start, end=end))
        for lang in result:
            sub = active[lang][i-1]
            check([alpha.first_visible(sub[k]) for k in ("start_ms", "end_ms")] == [a, b], "source drift")
            cue = dict(sub)
            if a != start:
                cue["start_ms"] = start*1000//30
            if b != end:
                cue["end_ms"] = end*1000//30
            check([alpha.first_visible(cue[k]) for k in ("start_ms", "end_ms")] == [start, end], "grid")
            result[lang].append(cue)
    counts = (len(rows), sum(a["start"] != b["start"] for a, b in zip(old, new)),
              sum(a["end"] != b["end"] for a, b in zip(old, new)))
    check(counts == METRICS[f] and counts[2] == len(edits)
          and all(len(rows) == len(active[k]) for k in result), "incorrect correction scope")

    def overlaps(pages):
        return {(c["left"], c["right"]): c["status"] for a, b in combinations(pages, 2)
                if (c := exits.classify(a, b))}
    before, after = overlaps(old), overlaps(new)
    keep = {k: v for k, v in before.items() if v != "EDIT_ONLY_OVERLAP_CHECK"}
    extra = {(9, 10), (13, 14)} if f == "ac1104" else set()
    check(after == {**keep, **dict.fromkeys(extra, "KEYS_OVERLAP_RETAIN")}, "unjustified overlap")
    return result, new, dict(pages=counts[0], earlier=counts[1], exits=counts[2],
                             original_pairs=len(before), final_pairs=len(after),
                             concurrent_onsets=[list(k) for k in sorted(extra)])


def subtitles(root, f, report, folder, pins, build):
    active, _ = exits.active_srt(pins, report)
    table = pinned(pins, root/exits.OUT/"PAGES.csv", PAGES)
    ends = pinned(pins, root/exits.OUT/"SUMMARY.json", EXITS)["proposed_ends"]
    cues, pages, edits = revision(f, [x for x in table if x["family"] == f], ends.get(f, {}), active)
    sources = report["mix"]["sources"]
    manifest, = [Path(p) for p in sources if p.endswith("family_editions_manifest.json")]
    items = pinned(pins, manifest, sources[str(manifest)])["source_snapshots"]
    font, = [x for x in items if x["label"] == "audited subtitle font"]
    layout, = [x for x in items if "layout 416x232" in x["label"]]
    history.link(pins, Path(font["path"]), font["sha256"])
    style = pinned(pins, cap.TOOL/"subtitle_layout_profiles"/Path(layout["path"]).name, layout["sha256"])
    font_dir = Path(font["path"]).parent.as_posix().replace(":", "\\:")
    filters, sidecars = {}, {}
    for lang, text in cues.items():
        name = f"{f}__{lang}.srt"
        path = folder/name
        if build:
            cap.assert_srt_round_trip(path, text)
        check(exits.parse_srt(path) == text, "sidecar mismatch")
        sidecars[name] = file_sha256(path)
        vf = cap.subtitle_filter(style, srt_path=name, fonts_dir=font_dir)
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return cues, filters, dict(**edits, sidecars=sidecars, page_windows=pages)


def encode(clean, vf, dest):
    # Never read a burned-in picture to render a correction. Remove the
    # sub-millisecond libass evaluation bias before handing frames to x264.
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-i", clean,
                    "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                    "-vf", vf, "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "14", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movie_timescale", "48000",
                    "-video_track_timescale", "15360", "-movflags", "+faststart", dest],
                   check=True, cwd=dest.parent)


def compare_pixels(ref, expected, decoded, slots, f, lang):
    flags = pix.measure(ref, decoded, slots, f, lang)
    check(all(x["status"] == "LOW_SIGNAL_REVIEW" and x["active"] and x["changed_pixels"] > 0
              for x in flags), f"burn edge mismatch {flags[:2]}")
    required = np.zeros(len(ref), bool)
    for sub in slots:
        start, end = [alpha.first_visible(sub[k]) for k in ("start_ms", "end_ms")]
        required[start:end] = True
    errors = []
    for j in range(0, len(ref), 40):
        span = slice(j, j+40)
        goal = expected[span].astype(np.int16)
        mask = np.abs(goal-ref[span]) > 32
        counts = mask.sum((1, 2))
        check(np.array_equal(counts > 0, required[span]), f"reference visibility drift from {j}")
        error = np.abs(goal-decoded[span])
        errors.extend(((error*mask).sum((1, 2))/np.maximum(counts, 1)).tolist())
    check(max(errors) < 12, f"glyph reconstruction error {max(errors)}")
    return dict(frames=len(ref), visible=int(required.sum()), weak=flags,
                max_glyph_mae=round(max(errors), 6), reference_sha256=sha(expected), decoded_sha256=sha(decoded))


def burn_check(none, ref, dest, vf, cues, f, lang):
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", none,
        "-an", "-vf", vf+",extractplanes=y,crop=416:78:0:154", "-fps_mode", "passthrough",
        "-pix_fmt", "gray", "-f", "rawvideo", "-"], cwd=dest.parent)
    return compare_pixels(ref, np.frombuffer(raw, "u1").reshape(ref.shape),
                          pix.bottom(dest, len(ref)), cues, f, lang)


def replay_control(root, path, pins, build):
    # Do not promote a comparison by name. Reconstruct all inputs, retain the
    # existing immutable NONE bytes only if they pass both the replay and controls.
    film, masks, proof, ctx = alpha.replay(root)
    check(sha(film) == alpha.REPLAY_SHA, "altered dual-stream replay")
    for name, blob in proof.items():
        history.link(pins, root/alpha.OUT/name, sha(blob))
    none = alpha.path_at(root/alpha.OUT, "none")
    history.link(pins, none, ALPHA)
    if build:
        os.link(none, path)
    check(none.samefile(path), "duplicate alpha master")
    return dict(replay=alpha.REPLAY_SHA, **alpha.controls(film, masks, ctx["old"], path),
                unresolved_sound_requests=[947, 1040], editorial_hold_frames=482,
                overlapping_base_frames=108, runtime_exact=False)


def path_at(folder, f, lang):
    suffix = "" if lang == "material" else "__"+lang
    return folder/(f+"_v334"+suffix+".mp4")


def group_report(root, old, stage, build):
    f, pins = old["family"], {}
    dest = root/OUT/f
    report, clocks, trials = preflight(root, old, pins)
    media, checks, extra = [], {}, {}
    if f in fx.TARGETS:
        cues, filters, extra["captions"] = subtitles(root, f, report, stage, pins, build)
    for item in old["media"]:
        lang = item["edition"]
        mode = action(f, lang)
        prior = Path(item["path"])
        path, final = path_at(stage, f, lang), path_at(dest, f, lang)
        if mode == "unchanged":
            path = final = prior
        elif mode == "stream_copy":
            key = (f, lang)
            row, trial = [next(x for x in table if (x["family"], x["edition"]) == key)
                          for table in (clocks, trials)]
            extra.setdefault("trials", {})[lang] = copied(row, trial, prior, path, build)
        elif mode == "alpha_link":
            extra["alpha"] = replay_control(root, path, pins, build)
        elif mode == "caption":
            if build:
                encode(none, filters[lang], path)
            extra.setdefault("signals", {})[lang] = burn_check(none, ref, path, filters[lang], cues[lang], f, lang)
        else:
            raise ValueError("unsupported change")
        if lang == "none" and f in fx.TARGETS:
            none = path
            ref = pix.bottom(none, item["frame_count"])
        actual, metrics = media_record(path, final, item)
        if mode == "unchanged":
            check(item["sha256"] == actual["sha256"], "old NONE drift")
            actual = item
        if mode == "stream_copy":
            check(metrics["pts"]["pts_sha256"] == trial["corrected_grid_sha256"], "trial grid drift")
        media.append(actual)
        checks[lang] = dict(action=mode, **metrics)
    check(len({x["aac"] for x in checks.values()}) == 1, "unpaired audio")
    return dict(schema="native416_v334", family=f, source_evidence=old["evidence"], source_inputs=pins,
                status=VERDICT, media=media, checks=checks, human_approved=False, publishable=False,
                audio_profile=audio_profile(old), source_media_modified=False, runtime_exact=False, **extra)


def revised(old, payload, dest):
    f = old["family"]
    evidence = dict(kind=KIND, path=str(dest/RECORD), sha256=sha(history.json_bytes(payload)))
    return dict(old, media=payload["media"], evidence=evidence, audio_profile=audio_profile(old),
                review_group_id=f+"_exhaustive_native416_v334")


def run_one(root, group, build):
    f = group["family"]
    folder = root/OUT/f
    if build and not folder.exists():
        with TemporaryDirectory(prefix=".v334_", dir=folder.parent) as tmp:
            stage = Path(tmp)/"verified"
            stage.mkdir()
            payload = group_report(root, group, stage, True)
            history.save(stage, {RECORD: history.json_bytes(payload)})
            check(not folder.exists(), "destination race")
            stage.rename(folder)
    else:
        payload = group_report(root, group, folder, False)
    revised_group = revised(group, payload, folder)
    check(file_sha256(folder/RECORD) == revised_group["evidence"]["sha256"], "receipt drift")
    expected = {RECORD} | set(payload.get("captions", {}).get("sidecars", {}))
    for m in payload["media"]:
        path = Path(m["path"])
        if path.parent == folder:
            expected.add(path.name)
    check(expected == {p.name for p in folder.iterdir()}, "unlisted output")
    print(f, revised_group["evidence"]["sha256"], Counter(v["action"] for v in payload["checks"].values()),
          flush=True)
    return revised_group


def validate(group, report):
    """An added proof layer never replaces the family-specific validators."""
    f = group["family"]
    check(f in FAMILIES and report["family"] == f and report["schema"] == "native416_v334"
          and report["human_approved"] is False and report["publishable"] is False
          and report["runtime_exact"] is False and report["status"] == VERDICT, "unexpected claim")
    plan = base()
    root = Path(plan["hub_root"]).parent
    old, = [x for x in plan["groups"] if x["family"] == f]
    hub._validate_evidence(old, old["media"])
    folder = root/OUT/f
    check(group == revised(old, report, folder) and old["evidence"] == report["source_evidence"]
          and audio_profile(old) == report["audio_profile"], "changed editorial or audio lineage")
    for source, digest in report["source_inputs"].items():
        history.link({}, Path(source), digest)
    check(set(report["checks"]) == {v["edition"] for v in old["media"]}, "edition mismatch")
    for before, after in zip(old["media"], group["media"], strict=True):
        lang = before["edition"]
        mode = action(f, lang)
        info = report["checks"][lang]
        path = Path(after["path"])
        check(before["sha256"] == info["previous_sha256"] and lang == after["edition"]
              and mode == info["action"] and info["pts"]["exact"] is True
              and info["pts"]["frames"] == before["frame_count"] == after["frame_count"]
              and info["pts"]["average_rate"] == "30/1" and cap.clean(info["audio"])
              and info["audio"]["end_error_samples"] == 0
              and info["aac"] == cap.stream_sha(Path(before["path"]), "a:0") == cap.stream_sha(path, "a:0"),
              "lost clock or AAC invariant")
        if mode == "unchanged":
            check(before == after, "unexpected NONE replacement")
        else:
            check(path == path_at(folder, f, lang) and before["sha256"] != after["sha256"], "wrong replacement")
        if mode == "stream_copy":
            trial = report["trials"][lang]
            check(trial["h264"] == cap.stream_sha(path, "v:0") == cap.stream_sha(Path(before["path"]), "v:0")
                  and trial["source_sha256"] == before["sha256"]
                  and info["pts"]["pts_sha256"] == trial["corrected_grid_sha256"], "wrong trial")
        if mode == "caption":
            signal = report["signals"][lang]
            check(signal["frames"] == before["frame_count"] and signal["visible"] > 0
                  and 0 <= signal["max_glyph_mae"] < 12 and all(
                      x["status"] == "LOW_SIGNAL_REVIEW" and x["active"] and x["changed_pixels"] > 0
                      for x in signal["weak"]), "missing or unverified burn")
        if mode == "alpha_link":
            check(report["alpha"]["replay"] == alpha.REPLAY_SHA and after["sha256"] == ALPHA
                  and path.samefile(alpha.path_at(root/alpha.OUT, "none"))
                  and report["alpha"]["unresolved_sound_requests"] == [947, 1040], "wrong alpha lineage")
    if f in fx.TARGETS:
        _, _, evidence = subtitles(root, f, read(Path(old["evidence"]["path"])), folder, {}, False)
        check(report["captions"] == evidence, "caption evidence changed")


def guard(plan, previous):
    check(plan["release_id"] == RELEASE and previous["release_id"] == fx.RELEASE
          and plan["base_plan"] == dict(filename=fx.PLAN.name, sha256=alpha.PLAN)
          and plan["base_index_sha256"] == BASE_INDEX and "append_groups" not in plan
          and len(plan["replace_groups"]) == len(FAMILIES)
          and {g["family"] for g in plan["replace_groups"]} == FAMILIES
          and all(g["evidence"]["kind"] == KIND and g["review_group_id"] == g["family"]+"_exhaustive_native416_v334"
                  for g in plan["replace_groups"]), "v334 must revise exactly the pinned v21 groups")


def run(root, mode, only=None):
    old = parent(root)
    check(set(old) == FAMILIES and (not only or only in old), "scope drift")
    if mode == "build":
        (root/OUT).mkdir(exist_ok=True)
    groups = []
    for f, g in old.items():
        if only and f != only:
            continue
        folder = root/OUT/f
        if mode == "build" and folder.is_dir():
            payload = read(folder/RECORD)
            group = revised(g, payload, folder)
            hub._validate_evidence(group, group["media"])
            for m in group["media"]:
                history.link({}, Path(m["path"]), m["sha256"])
            print("Resuming verified", f, flush=True)
        else:
            group = run_one(root, g, mode == "build")
        groups.append(group)
    if only:
        return
    plan = dict(schema=hub.SCHEMA, release_id=RELEASE, base_plan=dict(filename=fx.PLAN.name, sha256=alpha.PLAN),
                base_index_sha256=BASE_INDEX, replace_groups=groups)
    blob = history.json_bytes(plan)
    if mode == "build":
        history.save(PLAN.parent, {PLAN.name: blob})
    check(file_sha256(PLAN) == sha(blob), "plan mismatch")
    print(mode, len(groups), sha(blob))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("build", "verify"), default="verify")
    parser.add_argument("--family", choices=sorted(FAMILIES))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode, args.family)
