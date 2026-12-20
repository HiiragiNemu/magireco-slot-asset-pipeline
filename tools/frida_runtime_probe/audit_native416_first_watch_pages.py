"""Recover the source, layout and burn clocks of every first-watch subtitle page."""
import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_held_glyphs as glyph
from . import build_independent_scene_release as sr
from .audit_final_media_history import check, sha

fam, geo, screen = glyph.fam, glyph.geo, glyph.screen
OUT = "native416_first_watch_pages_v480_20261216"
V311 = "046473B2E8A5E3A758A28443741C70A68AC74D8D69E2292140E01E1E4C30FB61"
STYLE = "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943"
NOTO = "D68BAFCB48A2707749396AA12BBBD833CB70401F3A9A689FD2902C7E0D295964"
WIN = "D79C55E68B1131EEA0CC1C47BE4F572D964F28C682E143DB2AD09C1E4CB07A3F"
LANG = ("ja", "zh")
PAD = 104  # Exact half-source-width extension in total; keep subpixel glyph placement.
PAGES = {4: 12, 6: 31, 7: 14, 8: 4, 9: 8, 10: 10, 11: 10, 12: 8, 13: 12, 14: 8, 15: 10,
         22: 12, 36: 35, 37: 6, 38: 1, 39: 10, 40: 42, 41: 66}


def visible(ms, legacy):
    """First 30 fps ordinal evaluated at or after the authored millisecond."""
    check(isinstance(ms, int) and ms >= 0, "millisecond range")
    frame = (ms*30+999)//1000
    # In the old filter, FFmpeg evaluates 414 * (1/30) * 1000 as 13799.999...
    # The later pre-burn PTS bias is removed before encoding.
    return frame + int(legacy and frame*(1/30)*1000 < ms)


def inputs(root, pins):
    watch, idx = geo.readback(root, pins, screen.origin.REGISTRY, screen.origin.V451,
                              ["FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv"])
    prior, = geo.readback(root, pins, screen.OUT, glyph.V474, ["EDITIONS.csv"])
    lang_ids = {int(z["group"]) for z in idx if z["status"] == "FIRST_WATCH" and z["edition"] in LANG}
    check(lang_ids == set(PAGES) and len(watch) == 31, "first-watch coverage")
    for item in watch:
        k = int(item["group"])
        if k not in lang_ids:
            continue
        evidence = Path(item["evidence_path"])
        report = geo.pinned(pins, evidence, item["evidence_sha256"])
        slots = geo.keyed([z for z in idx if int(z["group"]) == k], "edition")
        burns = geo.keyed([z for z in prior if int(z["group"]) == k], "edition")
        files = geo.keyed(report["media"], "edition")
        n = int(item["frame_count"])
        check(set(files) == set(slots) == {"none", *LANG} and set(burns) == set(LANG) and
              item["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and item["family"] == report["family"] and
              slots[item["edition"]]["sha256"] == item["sha256"], "watch scope")
        for l, row in slots.items():
            media = files[l]
            path = Path(row["path"])
            check(path.resolve().is_relative_to(root) and str(path) == media["path"] and
                  row["status"] == "FIRST_WATCH" and row["approved"] == row["upload"] == "False" and
                  row["sha256"] == media["sha256"] and n == media["frame_count"] == int(row["frames"]) and
                  (media["width"], media["height"], media["frame_rate"], media["audio_channels"],
                   media["audio_sample_rate"]) == (416, 232, "30/1", 2, 48000), "changed source")
            if l in LANG:
                check(burns[l]["none_sha256"] == slots["none"]["sha256"] and
                      burns[l]["edition_sha256"] == row["sha256"], "old screen identity")
            geo.history.link(pins, path, row["sha256"])
        yield k, report, evidence, slots, burns


def load_srt(path, digest, pins):
    geo.history.link(pins, path, digest)
    cues = sr.parse_srt(path)
    blocks = re.split(r"\n[ \t]*\n", path.read_text("utf-8-sig").strip())
    check(len(cues) == len(blocks) > 0 and all(
        b.splitlines()[0] == str(i) and "\n".join(b.splitlines()[2:]) == z["text"]
        and not set(z["text"]) & set("<>{}\\") and 0 <= z["start_ms"] < z["end_ms"]
        for i, (z, b) in enumerate(zip(cues, blocks), 1)), "SRT round trip or markup")
    return cues


def project(cues, path, digest, first, end, offset, legacy):
    out = []
    for i, z in enumerate(cues, 1):
        a, b = [visible(z[field], legacy) for field in ("start_ms", "end_ms")]
        if b <= first or a >= end:
            continue
        check(first <= a < b <= end, "cue clipped across source edit")
        out.append(dict(first=a+offset-first, end=b+offset-first, source_frame=a, source_end=b,
                        shift=offset-first, legacy=legacy, source_page=i, source_path=str(path),
                        source_sha256=digest, **z))
    return out


def legacy_pages(k, lang, report, evidence, refs, ledger, pins):
    name = "v102_ac0908_" if k == 4 else "v157_ac0911_"
    manifest, = [Path(s) for s in refs if name in s and s.endswith("PRODUCTION_MANIFEST.json")]
    plan = geo.pinned(pins, manifest, refs[str(manifest)])
    check(plan["chapters"] == report["chapters"], "legacy cut drift")
    for z in report["media"]:
        digest = report["checks"][z["edition"]]["old_sha256"] if k == 4 else z["sha256"]
        check(digest in refs.values(), "prior release link")
    paths = [Path(s) for s in refs if report["family"] in s and s.endswith("__"+lang+".srt")]
    pending = {}
    if k == 4:
        check(len(paths) == 6, "food routes")
        # v102 keeps a single entry and exit, not six repeated copies of them.
        for chapter, row, a, b in [(1, 52, 0, 139), *[(i-50, i, 139, 340 if i == 57 else 409)
                                                        for i in range(52, 58)], (8, 52, 409, 650)]:
            p, = [s for s in paths if f"route_{row}" in s.parts]
            pending[chapter] = p, a, b
    else:
        check(len(paths) == 9, "challenge routes")
        for i, z in enumerate(plan["edition_source_inputs"][lang]):
            check(z["event"] == plan["chapters"][i]["event"], "mistaken route")
            part = Path(z["path"])
            if part.parent.name == "video":
                p, = [s for s in paths if s.parents[1] == part.parents[1]]
                pending[i] = p, z["start_frame"], z["end_frame_exclusive"]
            else:
                check(z["event"][-3:] in {"007", "013", "014", "015", "016"}, "unknown uncaptioned cut")
    out = []
    for i, (p, a, b) in pending.items():
        chapter = plan["chapters"][i]
        check(chapter["frames"] == b-a, "cut duration")
        digest = refs[str(p)]
        out.extend(project(load_srt(p, digest, pins), p, digest, a, b, chapter["start_frame"], True))
    old = [z for z in ledger if z["family"] == report["family"]]
    for i, (c, ref) in enumerate(zip(out, old, strict=True), 1):
        check(i == int(ref["cue"]) and sha(c["text"].encode()) == ref[lang+"_text_sha256"] and
              round(c["start_ms"]*.03)+c["shift"] == int(ref["first_frame"]) and
              round(c["end_ms"]*.03)+c["shift"] == int(ref["end_exclusive"]), "legacy ledger mismatch")
    if k == 4:
        sub = report["subtitle"]
        check((sub["request"], sub["first_frame"], sub["end_frame_exclusive"]) == (3511, 3243, 3302)
              and sub["start_sample"] == 3243*1600 and (sub["end_sample"]+1599)//1600 == 3302,
              "v407 dialogue clock")
        out.extend(project([dict(start_ms=200, end_ms=2156, text=sub[lang])], evidence,
                           pins[str(evidence)], 0, 180, plan["chapters"][12]["start_frame"], False))
    return out


def sidecars(k, lang, report, evidence, n, pins):
    if k == 8:
        ref = report["source_evidence"]
        evidence = Path(ref["path"])
        parent = geo.pinned(pins, evidence, ref["sha256"])
        check(parent["captions"] == report["captions"], "v409 inherited page mismatch")
    if k == 41:
        check(report["caption_revision"] == "sqb_speaker_r3", "wrong guide revision")
    stem = {38: "ac5001", 39: "ac7108"}.get(k, report["family"])
    name = f"{stem}__{lang}.srt"
    digest = report.get("captions", report)["sidecars"][name]
    path = evidence.parent/name
    cues = load_srt(path, digest, pins)
    return project(cues, path, digest, 0, n, 0, False)


def resources(root, pins):
    layout = geo.pinned(pins, Path(__file__).parent/"subtitle_layout_profiles"/
                        "project_approved_zh_video_subtitle_layout_416x232_v1.json", STYLE)
    fonts = {"noto": root.parent/"magireco_tool_dependencies/fonts/noto-sans-cjk-sc-2.004/NotoSansSC-VF.ttf",
             "win": Path("C:/Windows/Fonts/msyh.ttc")}
    for label, digest in (("noto", NOTO), ("win", WIN)):
        geo.history.link(pins, fonts[label], digest)
    return layout, {k: p.parent.as_posix().replace(":", "\\:") for k, p in fonts.items()}


def schedule(root, pins):
    refs, old = geo.readback(root, pins, "final_subtitle_windows_v311_20261212", V311, ["INPUTS.json", "CUES.csv"])
    pages = []
    for k, report, evidence, slots, _ in inputs(root, pins):
        n = int(slots["none"]["frames"])
        both = []
        for lang in LANG:
            cues = (legacy_pages(k, lang, report, evidence, refs, old, pins) if k in (4, 22)
                    else sidecars(k, lang, report, evidence, n, pins))
            check(len(cues) == PAGES[k] and all(0 <= z["first"] < z["end"] <= n for z in cues), "page count")
            both.append([(z["first"], z["end"], z["start_ms"], z["end_ms"]) for z in cues])
            for i, z in enumerate(cues, 1):
                pages.append(dict(group=k, family=report["family"], edition=lang, page=i,
                                  size=15 if k in (4, 6, 7, 8, 22) else 18,
                                  font_dir="noto" if k in (4, 6, 7, 22) else "win",
                                  lines=len(z["text"].splitlines()), **z))
        check(both[0] == both[1], "edition clocks differ")
    check(len(pages) == 598 and len({z["source_path"] for z in pages
          if z["source_path"].endswith(".srt")}) == 62, "inventory changed")
    return pages

def filter_spec(style, size, font, pad):
    # SRT's ASS header uses 384 x 288. Preserve the line width and the pixel centre.
    check(pad in (0, PAD) and style["font_family"] == "Noto Sans SC" and size in (15, 18), "layout")
    layout = dict(style, font_size=size, margin_lr=style["margin_lr"]+pad*12//13)
    vf = sr.subtitle_filter(layout, srt_path="probe.srt", fonts_dir=font)
    if pad:
        vf = vf[:-1]+f",PlayResX={384+pad*24//13},PlayResY=288'"
    return "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"


def probe(tmp, batch, style, fonts, pad):
    name, size = batch[0]["font_dir"], batch[0]["size"]
    check(all((z["font_dir"], z["size"]) == (name, size) for z in batch), "mixed font profile")
    path = tmp/"probe.srt"
    sr.write_srt(path, [dict(start_ms=i*1000//30, end_ms=(i+1)*1000//30, text=z["text"])
                        for i, z in enumerate(batch)])
    vf = filter_spec(style, size, fonts[name], pad)+",extractplanes=y"
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-xerror", "-f", "lavfi", "-i",
           f"color=color=gray:s={416+2*pad}x232:r=30", "-frames:v", str(len(batch)), "-vf", vf,
           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    result = subprocess.run(cmd, check=True, capture_output=True, cwd=tmp, timeout=100)
    log = result.stderr.decode("utf-8", "replace")
    check(log.count("fontselect:") == 1 and "-> NotoSansSC-Thin, 0, NotoSansSC-Thin" in log and
          "not found" not in log and "failed to find" not in log, "font substitution")
    return np.frombuffer(result.stdout, "u1").reshape(len(batch), 232, 416+2*pad)


def measure(native, wide):
    check(native.shape == (232, 416) and wide.shape == (232, 416+PAD*2) and
          np.array_equal(native, wide[:, PAD:PAD+416]), "scale or line wrapping changed")
    y, x = np.where(wide != 126)
    # A thin, antialiased white glyph can peak below 170; demand both fill and border.
    check(x.size > 0 and x.min() > 0 and x.max() < wide.shape[1]-1 and y.min() > 0 and y.max() < 231
          and wide.max() > 126 and wide.min() < 64, "empty or unbounded probe")
    return dict(x0=int(x.min()-PAD), x1=int(x.max()-PAD+1), y0=int(y.min()), y1=int(y.max()+1),
                lost=int(np.count_nonzero((x < PAD) | (x >= PAD+416))), pixels=int(x.size),
                bright=int((native > 170).sum()), mask_sha256=sha(np.ascontiguousarray(native)))


def build(root):
    pins = {}
    pages, (style, fonts) = schedule(root, pins), resources(root, pins)
    with TemporaryDirectory() as tmp:
        for key in sorted({(z["font_dir"], z["size"]) for z in pages}):
            batch = [z for z in pages if (z["font_dir"], z["size"]) == key]
            native, wide = [probe(Path(tmp), batch, style, fonts, pad) for pad in (0, PAD)]
            for z, a, b in zip(batch, native, wide, strict=True):
                z.update(measure(a, b))
            del native, wide
    totals = []
    for k in PAGES:
        for lang in LANG:
            group = [z for z in pages if (z["group"], z["edition"]) == (k, lang)]
            counts = Counter(i for z in group for i in range(z["first"], z["end"]))
            totals.append(dict(group=k, family=group[0]["family"], edition=lang, pages=len(group),
                               clipped=sum(z["lost"] > 0 for z in group), active=len(counts),
                               overlap=sum(v > 1 for v in counts.values()), max_simultaneous=max(counts.values()),
                               max_lines=max(z["lines"] for z in group), min_pixels=min(z["pixels"] for z in group),
                               min_side=min(min(z["x0"], 416-z["x1"]) for z in group),
                               bottom=min(232-z["y1"] for z in group)))
    summary = dict(groups=len(PAGES), pages=len(pages), retained_srt=62, inherited_v311_per_language=23,
                   extra_premia_per_language=1, clipped=sum(z["clipped"] for z in totals),
                   min_side=min(z["min_side"] for z in totals), bottom=min(z["bottom"] for z in totals),
                   long_pages=sum(z["lines"] > 2 for z in pages),
                   active=sum(z["active"] for z in totals), overlapping=sum(z["overlap"] for z in totals),
                   scope="Isolated page metrics before collision handling. Source clocks are not measured "
                         "burns; older cuts include the original route-local filter clock.",
                   human_approved=False, upload=False, render_allowed=False)
    return fam.stages.policy.outputs(summary, pins, PAGES=pages, TOTALS=totals)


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
