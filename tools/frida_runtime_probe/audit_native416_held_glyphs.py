"""Measure held release and recut captions separately. Never write a media file."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_ass_grid as grid
from . import audit_native416_subtitle_edges as screen
from . import repair_ac0917_caption_fields as repair
from .audit_final_media_history import check, sha

geo, fam, stamp = repair.geo, repair.fam, repair.layout.stamp
OUT = "native416_held_glyphs_v476_20261216"
V474 = "69BF258D63AD685453FAD3B2D441739135B14EBA7C1DB73F9AA1A0991759A6F2"
V369 = "D091DFEDE904145A5ED6088B9612390A884242841EDD12281A8D43949404B945"
V368 = "7A23D0AEB633802A5E644327ABDAC79AEB472BA5F8B0AD5F3AAC6F72BBD80035"
# family, control version, control digest, number of retained caption occurrences
CONTROLS = {
    24: ("ac6007", 377, "834F122B3775E269560071A679B8869DDAB4A2F05A927C984A8B22CCD1D364AD", 20),
    25: ("ac0915", 384, "89706D663585661B10DC7C3300A15F344B893F749EC142DB10B124AB9506A40D", 15),
    26: ("ac4902", 387, "9D2E74BC43A10CBF19684AB154457709D3D53B4EB9B7D2376D43543129173ABE", 38),
    28: ("ac0917", 373, repair.V373, 14),
}
LANG = ("ja", "zh")
PAD = 208


def control_folder(number):
    f, v, _, _ = CONTROLS[number]
    return f"native416_{f}_editorial_control_v{v}_20261213"


def script(path):
    lines = path.read_text("utf-8-sig").splitlines()
    check(lines[2:5] == ["PlayResX: 416", "PlayResY: 232", "WrapStyle: 0"] and
          lines[9].endswith(",2,10,10,10,1") and ",22,&H00FFFFFF," in lines[9], "unknown layout")
    items = [s.split(",", 9) for s in lines[13:]]
    check(items and all(z[0] == "Dialogue: 0" and z[3:9] == ["Default", "", "0", "0", "0", ""]
                        and z[9] and "{" not in z[9] and "}" not in z[9] for z in items),
          "unexpected placement")
    return lines[:13], items


def isolate(header, items):
    return header+[",".join([z[0], stamp(i), stamp(i+1)]+z[3:]) for i, z in enumerate(items)]


def probe(folder, lines, lang, n, pad=0, black=False):
    """Expand only the horizontal gutters. Keep the 396px line region and script pixel scale."""
    width = 416+pad*2
    doc = lines[:]
    check(doc[2] == "PlayResX: 416" and doc[9].count(",2,10,10,") == 1, "wrong centre")
    doc[2] = f"PlayResX: {width}"
    doc[9] = doc[9].replace(",2,10,10,", f",2,{pad+10},{pad+10},")
    if black:
        check(doc[9].count("&H00FFFFFF") == 1, "missing white fill")
        doc[9] = doc[9].replace("&H00FFFFFF", "&H00000000")
    (folder/"probe.ass").write_text("\n".join(doc)+"\n", encoding="utf-8-sig")
    vf = grid.STABLE.format(name="probe.ass")+",extractplanes=y"
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-xerror", "-f", "lavfi", "-i",
           f"color=color=gray:s={width}x232:r=30", "-frames:v", str(n), "-vf", vf,
           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    result = subprocess.run(cmd, check=True, capture_output=True, cwd=folder, timeout=60)
    log = result.stderr.decode("utf-8", "replace")
    check(log.count("fontselect:") == 1 and "-> "+repair.STYLES[lang][1]+"," in log and
          "not found" not in log and "failed to find" not in log, "font substitution")
    return np.frombuffer(result.stdout, "u1").reshape(n, 232, width)


def measure(native, wide, dark):
    check(native.shape == (232, 416) and wide.shape == dark.shape == (232, 416+PAD*2) and
          np.array_equal(native, wide[:, PAD:PAD+416]), "changed scale or placement")
    y, x = np.where(wide != 126)
    check(len(x) > 400 and x.min() > 0 and x.max() < wide.shape[1]-1 and y.min() > 0 and y.max() < 231
          and (wide > 170).any(), "probe bound or blank")
    outside = (x < PAD) | (x >= PAD+416)
    off = wide[y[outside], x[outside]]
    changed = off != dark[y[outside], x[outside]]
    kind = ("CORE" if (off > 170).any() else "FILL_EDGE" if changed.any() else
            "OUTLINE" if len(off) else "INSIDE")
    return dict(x0=int(x.min()-PAD), x1=int(x.max()-PAD+1), y0=int(y.min()), y1=int(y.max()+1),
                lost=len(off), fill_sensitive=int(changed.sum()), bright=int((off > 170).sum()),
                clip=kind, mask_sha256=sha(native))


def boxes(tmp, header, items, lang):
    doc, n = isolate(header, items), len(items)
    native = probe(tmp, doc, lang, n)
    wide = probe(tmp, doc, lang, n, PAD)
    dark = probe(tmp, doc, lang, n, PAD, black=True)
    return [measure(*triple) for triple in zip(native, wide, dark, strict=True)]


def mapped_pages(number, src, dest, voices):
    """Join by occurrence, not by text or request alone. Never infer v23 times from a recut."""
    pages, kept = [], []
    source = geo.keyed([dict(z, index=i) for i, z in enumerate(src, 1)], "index")
    for i, z in source.items():
        key = "observed" if number == 28 else "rendered"
        pages.append(dict(page=i, original=i, event=z["event"], request=z["request"],
                          first=int(z[key+"_start"]), end=int(z[key+"_end"])))
    for i, z in enumerate(dest, 1):
        if z.get("retained") == "False":
            continue
        key = i if number == 28 else int(z.get("original_page") or z.get("old_page") or z["page"])
        q = source[key]
        check((q["event"], q["request"]) == (z["event"], z["request"]) and
              all(q[col] == z[col] for col in (["ja_sha256", "zh_sha256"] if number == 28 else LANG)),
              "wrong source occurrence")
        a, b = (int(z["new_"+edge] if "new_"+edge in z else z[edge]) for edge in ("start", "end"))
        if number == 28 and z["page"] == "2":
            check(kept and kept[-1]["event"] == z["event"] and kept[-1]["request"] == z["request"]
                  and kept[-1]["end"] == a, "unbound second page")
        else:
            voice, = [v for v in voices if v["event"] == q["event"] and v["request"] == q["request"]
                      and int(v["start"]) == a*1600]
            check(int(voice["end"]) <= b*1600 or number == 28, "voice outlasts caption")
            if number != 28:
                check((voice.get("source") or voice.get("sha256")) == q["recording"], "wrong audio identity")
        kept.append(dict(page=len(kept)+1, original=key, event=q["event"], request=q["request"], first=a, end=b))
    retained = {z["original"] for z in kept}
    check(len(retained) == len(kept) == CONTROLS[number][3] and
          set(source)-retained == {26: {17, 22}, 28: {5, 6, 11, 12}}.get(number, set()) and
          len(voices) == (10 if number == 28 else len(kept)), "missing or repeated occurrence")
    if number == 26:
        check(all((source[i]["request"], source[i]["recording"], source[i]["ja"], source[i]["zh"]) ==
                  ("8209", source[7]["recording"], "押して！", "按下去！") for i in [7, 17, 22]), "button alias")
        check([(z["event"], z["zh"], z["ja"]) for z in src if z["request"] == "8340"] ==
              [(e, "黑羽：可恶！", "黒羽：くそっ！") for e in ("ac4902_003", "ac4902_059")], "speaker drift")
    return pages, kept


def check_script(lang, path, pages, sources, recut):
    header, items = script(path)
    for row, item in zip(pages, items, strict=True):
        ref = sources[row["original"]-1]
        text = item[-1].replace(r"\N", "\n")
        if lang in ref:
            check(text == ref[lang], "caption field drift")
        else:
            check(sha(text.encode()) == ref[lang+"_sha256"], "caption digest drift")
        if recut:
            check(item[1:3] == [stamp(row["first"]), stamp(row["end"])], "recut time drift")
    return header, items


def reference(none, points, caption, recut):
    # v369 covers groups 23-27 only. Keep the v368 filename contract separate.
    if caption.name in {"ac0917_exhaustive_ja.ass", "ac0917_exhaustive_zh.ass"}:
        renderer = (grid.STABLE if recut else "ass=filename={name}").format(name=caption.name)
        vf = renderer+",select='"+grid.expression(points)+"',extractplanes=y,crop=416:148:0:84"
        data = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", str(none),
                                        "-an", "-vf", vf, "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                                       cwd=caption.parent, timeout=90)
        return np.frombuffer(data, "u1").reshape(len(points), 148, 416)
    return grid.sample(none, points, caption, stable=recut)


def sample_burn(paths, caption, pages, n, recut):
    """Compare native in-memory luma at transitions and interiors, including overlapping calls."""
    edges = sorted({0, n} | {z[k] for z in pages for k in ("first", "end")})
    check(all(0 <= z["first"] < z["end"] <= n for z in pages), "caption outside picture")
    points = sorted({f+d for f in edges for d in (-1, 0) if 0 <= f+d < n} |
                    {(a+b)//2 for a, b in zip(edges, edges[1:])})
    raw = grid.sample(paths["none"], points)
    result = []
    for lang in LANG:
        target = reference(paths["none"], points, caption[lang], recut)
        actual = grid.sample(paths[lang], points)
        for t, frame, expected, seen in zip(points, raw, target, actual, strict=True):
            on = [str(x["page"]) for x in pages if x["first"] <= t < x["end"]]
            signal = np.abs(expected.astype("i2")-frame) > 48
            err = np.abs(seen.astype("i2")-expected)
            mae = float(err[signal].mean()) if signal.any() else 0.
            check((signal.sum() > 80) == bool(on) and mae < 10 and (err > 70).sum() < 60,
                  f"unexpected burn {caption[lang]} frame {t} pages {on} error {mae}")
            result.append(dict(edition=lang, frame=t, pages="|".join(on), glyph_mae=round(mae, 6),
                               signal=int(signal.sum()), high_delta=int((err > 70).sum())))
    return result



def inputs(root, pins):
    index, = geo.readback(root, pins, screen.origin.REGISTRY, screen.origin.V451, ["GROUPS_BY_EDITION.csv"])
    contacts, = geo.readback(root, pins, screen.OUT, V474, ["CONTACT.csv"])
    legacy, media = geo.readback(root, pins, grid.OUT, V369, ["PAGES.csv", "MEDIA.csv"])
    speech, playback = geo.readback(root, pins, grid.speech.OUT, V368, ["SUBTITLES.csv", "PLAYBACK.csv"])
    for name, digest in repair.FONTS.items():
        geo.history.link(pins, Path("C:/Windows/Fonts")/name, digest)
    for k, (f, version, digest, _) in CONTROLS.items():
        folder = control_folder(k)
        control = root/folder
        meta, reports, refs, rows, effects = geo.readback(
            root, pins, folder, digest,
            ["SUMMARY.json", "PLAYBACK.json", "INPUTS.json",
             "SUBTITLES.csv" if k in (24, 28) else "CAPTIONS.csv", "CUES.csv" if k == 26 else "AUDIO.csv"])
        check(meta["status"] == "INTERNAL_EDITORIAL_CONTROL_ONLY" and meta["approved"] is False
              and meta["publishable"] is False, "unexpected promotion")
        source = speech if k == 28 else [s for s in legacy if s["family"] == f]
        release = geo.keyed(playback if k == 28 else [z for z in media if z["family"] == f], "edition")
        records = geo.keyed([z for z in index if z["family"] == f and int(z["group"]) == k], "edition")
        pages, recut = mapped_pages(k, source, rows, [z for z in effects if z["bus"] == "VOICE"])
        sums = {t[66:]: t[:64] for t in (control/"SHA256SUMS.txt").read_text("utf-8-sig").splitlines()}
        check(set(records) == {"none", *LANG} and len({z["frames"] for z in records.values()}) == 1
              and len({z["aac"] for z in reports.values()}) == 1, "edition mismatch")
        for changed in (False, True):
            paths, scripts = {}, {}
            n = meta["frames"] if changed else int(records["none"]["frames"])
            for lang, z in records.items():
                check(z["status"] == "HOLD" and z["approved"] == z["upload"] == "False" and
                      z["sha256"] == release[lang]["sha256"], "release status or digest")
                file = f"INTERNAL_ONLY_{f}_editorial__{lang}.mp4"
                path = control/file if changed else Path(z["path"])
                if changed:
                    check(reports[lang]["sha256"] == sums[file] and reports[lang]["media"]["frame_count"] == n,
                          "missing control")
                geo.history.link(pins, path, sums[file] if changed else z["sha256"])
                paths[lang] = path
            for lang in LANG:
                name = f+"_exhaustive_"+lang+".ass"
                prior, = [Path(p) for p in refs if Path(p).name == name and
                          Path(p).parent.name == "manifests" and Path(p).parent.parent.name.startswith("no_bgm_")]
                check(prior.resolve().is_relative_to(root), "nonlocal caption")
                scripts[lang] = control/name if changed else prior
                geo.history.link(pins, scripts[lang], sums[name] if changed else refs[str(prior)])
            label = dict(group=k, family=f, clock="v"+str(version) if changed else "v23", frames=n)
            yield label, paths, scripts, recut if changed else pages, source, contacts


def build(root):
    pins, catalog, totals, samples = {}, [], [], []
    with TemporaryDirectory(dir=root, prefix=".held_caption_") as folder:
        for label, paths, scripts, pages, sources, contacts in inputs(root, pins):
            recut = label["clock"] != "v23"
            for lang in LANG:
                header, items = check_script(lang, scripts[lang], pages, sources, recut)
                areas = boxes(Path(folder), header, items, lang)
                hit_frames = {i for z in contacts if not recut and z["edition"] == lang and
                              z["family"] == label["family"] for i in range(int(z["first"]), int(z["end"]))}
                lost, core = set(), set()
                for z, item, area in zip(pages, items, areas, strict=True):
                    span = set(range(z["first"], z["end"]))
                    if area["lost"]:
                        lost.update(span)
                    if area["bright"]:
                        core.update(span)
                    catalog.append(dict(**label, edition=lang, **z, **area, text=item[9],
                                        screened="" if recut else len(hit_frames & span)))
                counts = Counter(z["clip"] for z in areas)
                totals.append(dict(**label, edition=lang, pages=len(pages), clipped=len(pages)-counts["INSIDE"],
                                   core=counts["CORE"], edge=counts["FILL_EDGE"], outline=counts["OUTLINE"],
                                   affected=len(lost), strong_frames=len(core),
                                   screen="" if recut else len(hit_frames),
                                   missed="" if recut else len(lost-hit_frames),
                                   outside="" if recut else len(hit_frames-lost)))
            samples.extend(dict(**label, **s) for s in sample_burn(paths, scripts, pages, label["frames"], recut))
    check(len(catalog) == 360 and len(totals) == 16 and
          all(not z["clipped"] for z in totals if z["edition"] == "zh"), "scope drift")
    summary = dict(groups=list(CONTROLS), files=24, sampled=len(samples),
                   worst_glyph_mae=max(z["glyph_mae"] for z in samples),
                   versions={v: {field: sum(z[field] for z in totals if (z["clock"] == "v23") == old
                             and z["edition"] == "ja") for field in ("pages", "clipped", "core", "edge",
                                                                   "outline", "affected", "strong_frames")}
                             for v, old in [("held", True), ("internal", False)]},
                   scope="Padded libass probes with an identical centre. CORE: luma >170 outside frame. "
                         "FILL_EDGE: changes with primary colour but no bright pixels. OUTLINE: border only. "
                         "Matching sampled burns on both clocks is not a full translation or timing approval.",
                   human_approved=False, upload=False, render_allowed=False)
    return fam.stages.policy.outputs(summary, pins, BOUNDS=catalog, TOTALS=totals, SAMPLES=samples)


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
