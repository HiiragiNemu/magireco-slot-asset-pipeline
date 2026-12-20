"""Two-line sidecar corrections for three internal clocks. No video, audio or hub writes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_held_glyphs as prev
from .audit_final_media_history import check, sha

geo, fam, repair = prev.geo, prev.fam, prev.repair
OUT = "native416_held_reflow_v477_20261216"
V476 = "C8FD7DA0A4C89A92D292F3031A8FF36249AE2B65B82435225C5E042B42B4D492"
IDENTITY_LF = "585F1663ABE0815B4A913B05FE1FD318E194D55B5DB76BF499070722A788BBD7"
TARGET = (24, 25, 26)
WRAPS = {
    "ja": {
        "4091": "オレ達もいろはのところに",
        "5367": "里見灯花：南の島で",
        "5136": "アリナ・グレイ：トロピカルな",
        "2746": "環いろは：私の願いは",
        "4341": "二葉さな：魔女を育ててるとは",
        "4342": "二葉さな：もうこれ以上…家族が危ない目に",
        "4070": "深月フェリシア：魔女が全部",
        "4071": "深月フェリシア：魔女にならなくて",
        "3230": "七海やちよ：マギウスは",
        "3576": "由比鶴乃：魔法少女は",
        "3577": "由比鶴乃：魔法少女は",
    },
    "zh": {
        "5367": "里见灯花：现在正在南方小岛上",
        "2746": "环彩羽：我的愿望",
        "4071": "深月菲莉希亚：在找到",
        "3576": "由比鹤乃：魔法少女",
    },
}
# When the two shouts are still visible, the next speaker enters below them.
# Keep both positions stable for their full duration instead of jumping on overlap.
UPPER = {"4356", "4359", "4358"}
SIDE = {"4098": (1, 14), "4360": (3, 402)}


def style(header, lang):
    lines = header[:]
    size = repair.STYLES[lang][2]
    lines[4] = "WrapStyle: 2"
    lines[9] = lines[9].replace(",22,&H", f",{size},&H").replace(",10,10,10,1", ",10,10,15,1")
    return lines


def reflow(z):
    lang, q, old = z["edition"], z["request"], z["text"]
    text = old
    prefix = WRAPS[lang].get(q)
    if prefix:
        single = old.replace(r"\N", "")
        check(single.startswith(prefix) and len(single) > len(prefix), "unknown wording for "+q)
        text = prefix+r"\N"+single[len(prefix):]
    check(old.replace(r"\N", "") == text.replace(r"\N", "") and not any(c in text for c in "{}\n\r")
          and text.count(r"\N") <= 1 and all(text.split(r"\N")), "wording or line count")
    align, x, y = 2, 208, 217
    size = repair.STYLES[lang][2]
    if int(z["group"]) == 24:
        if q in SIDE:
            align, x = SIDE[q]
            size, y = 16, 191
        elif q in UPPER:
            y = 191
    if lang == "ja":
        # Keep the borrowed katakana words and the final verb intact.
        size = {"5135": 16, "4343": 18}.get(q, size)
    tag = r"{\an%d\pos(%d,%d)\fs%d}" % (align, x, y, size)
    return dict(content=text, tag=tag, size=size, baseline=y, line_count=1+text.count(r"\N"),
                changed_breaks=text != old)


def compose(header, plans):
    return header+[f'Dialogue: 0,{prev.stamp(z["first"])},{prev.stamp(z["end"])},Default,,0,0,0,,'
                   +z["tag"]+z["content"] for z in plans]


def isolated(tmp, lines, lang):
    items = [s.split(",", 9) for s in lines[13:]]
    doc = prev.isolate(lines[:13], items)
    n = len(items)
    actual = prev.probe(tmp, doc, lang, n)
    # Position tags use absolute coordinates; shift by the same pad as the canvas.
    padded = doc[:13]
    for line in doc[13:]:
        before, sep, after = line.partition(r"\pos(")
        x, rest = after.split(",", 1)
        check(sep and 0 <= int(x) <= 416, "bad position")
        padded.append(before+sep+str(int(x)+prev.PAD)+","+rest)
    wide = prev.probe(tmp, padded, lang, n, prev.PAD)
    areas = []
    for i, (native, reference) in enumerate(zip(actual, wide, strict=True), 1):
        m = prev.measure(native, reference, reference)
        check(m["lost"] == 0 and 10 <= m["x0"] < m["x1"] <= 406 and 152 < m["y0"] < m["y1"] <= 221,
              f'unsafe {lang} p{i}: {m["x0"]}..{m["x1"]}, {m["y0"]}..{m["y1"]}')
        areas.append({k: m[k] for k in ("x0", "x1", "y0", "y1", "mask_sha256")})
    return actual, areas


def states(pages, n):
    check(all(0 <= z["first"] < z["end"] <= n for z in pages), "caption outside control clock")
    for t in range(n):
        yield tuple(i for i, z in enumerate(pages) if z["first"] <= t < z["end"])


def joint(indexes, pages, masks, areas):
    result = np.full((232, 416), 126, "u1")
    levels = set()
    for i in indexes:
        a = areas[i]
        for j in indexes:
            if j >= i:
                continue
            b = areas[j]
            check(max(a["x0"], b["x0"]) >= min(a["x1"], b["x1"])+2 or
                  max(a["y0"], b["y0"]) >= min(a["y1"], b["y1"])+2, "overlapping caption boxes")
        for line in range(pages[i]["line_count"]):
            levels.add((pages[i]["baseline"], line))
        repair.layout.compose(result, masks[i])
    check(len(levels) <= 2, "excessive simultaneous rows")
    return result


def compare(tmp, lines, lang, pages, n):
    """Check all rows of every grey frame, not only contact with the final column."""
    masks, areas = isolated(tmp, lines, lang)
    (tmp/"layout.ass").write_text("\n".join(lines)+"\n", encoding="utf-8-sig")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "lavfi", "-i", "color=gray:s=416x232:r=30",
           "-frames:v", str(n), "-vf", prev.grid.STABLE.format(name="layout.ass")+",extractplanes=y",
           "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    cache, hits, coverage = {}, [], Counter()
    with subprocess.Popen(cmd, cwd=tmp, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as proc:
        try:
            for t, key in enumerate(states(pages, n)):
                if key not in cache:
                    cache[key] = joint(key, pages, masks, areas).tobytes()
                check(proc.stdout.read(232*416) == cache[key], f"changed mask {lang} {t}")
                coverage[len(key)] += 1
                if len(key) > 1:
                    hits.append(dict(frame=t, simultaneous=len(key),
                                     requests="|".join(pages[i]["request"] for i in key)))
            check(not proc.stdout.read(1) and proc.wait(timeout=45) == 0, "wrong caption output length")
        finally:
            if proc.poll() is None:
                proc.kill()
    return areas, hits, coverage


def bind_text(jp, zh, original, sites, glyphs, overrides):
    """Check verbatim glyphs without conflating blank captions, speaker tags and overrides."""
    q, event = jp["request"], jp["event"]
    check((q, event) == (original["request"], original["event"]) and
          all(z["text"].replace(r"\N", "\n") == original[z["edition"]] for z in (jp, zh))
          and all(jp[k] == zh[k] for k in ("page", "original", "first", "end", "event", "request")),
          "subtitle alias or timing drift")
    matches = [z for z in sites if z["event"] == event and z["request"] == q]
    host, label, digest = "", "", ""
    if q == "8209":
        check(not matches and original["sound"] == "26401" and jp["text"] == "押して！"
              and zh["text"] == "按下去！", "non-cap button drift")
        kind = "BUTTON_NOT_CAP"
    else:
        site, = matches
        host = site["host"]
        src = glyphs[host]
        label, digest = src["label"], src["sha256"]
        check(site["clock"] == "EVENT_LOCAL" and int(site["first"])+int(original["base"]) ==
              int(original["new_start"]) and site["sha256"] == digest and src["request"] == q,
              "unbound host")
        if src["glyph_text"] == "True":
            text = repair.plain(jp["text"].split("：", 1)[-1])
            target = repair.plain(src["text"])
            kind = "GLYPH"
            if text != target:
                check((event, q, text, target) == ("ac6007_009", "4099", "やるぞ、さな！", "やるぞさな！"),
                      "unexpected Japanese difference")
                kind = "GLYPH_COMMA"
        else:
            check(src["origin"] == "LABEL_ONLY", "unknown text origin")
            kind = "NO_GLYPHS"
    speaker = ""
    if "_kuro_" in label or q == "8340":
        auth, = [v for v in overrides if v["event"] == event and v["request_id"] == q]
        speaker = auth["canonical_speaker_code"]
        check(auth["code_name"] == label and auth["audio_sha256"] == original["recording"] and
              speaker == "kuro_black_feather" and auth["raw_speaker_code"] == "kuro" and
              jp["text"] == "黒羽：くそっ！" and zh["text"] == "黑羽：可恶！", "wrong kuro override")
    return dict(group=jp["group"], page=jp["page"], original=jp["original"], event=event, request=q,
                recording=original["recording"], host=host, sha256=digest, origin=kind, speaker_override=speaker)


def build(root):
    pins = {}
    catalog, = geo.readback(root, pins, prev.OUT, V476, ["BOUNDS.csv"])
    sites, glyphs = geo.readback(root, pins, repair.origin.OUT, repair.V472, ["SITES.csv", "PAGES.csv"])
    original, = geo.readback(root, pins, prev.grid.OUT, prev.V369, ["PAGES.csv"])
    glyphs = geo.keyed(glyphs, "host")
    identity = Path(__file__).with_name("speaker_identity_overrides_v1.json")
    data = identity.read_bytes()
    check(sha(data.replace(b"\r\n", b"\n")) == IDENTITY_LF, "identity contract")
    pins[str(identity)] = sha(data)
    overrides = json.loads(data)["overrides"]
    for name, digest in repair.FONTS.items():
        geo.history.link(pins, Path("C:/Windows/Fonts")/name, digest)
    notes, proof, spans, totals, sides = [], [], [], [], {}
    with TemporaryDirectory(dir=root, prefix=".held_reflow_") as folder:
        for k in TARGET:
            f, v, digest, count = prev.CONTROLS[k]
            control = root/prev.control_folder(k)
            marks = control/"SHA256SUMS.txt"
            geo.history.link(pins, marks, digest)
            files = {z[66:]: z[:64] for z in marks.read_text("utf-8-sig").splitlines()}
            clock = "v"+str(v)
            sources = geo.keyed([z for z in original if z["family"] == f], "page")
            selected = {lang: [z for z in catalog if z["family"] == f and z["clock"] == clock and
                               z["edition"] == lang] for lang in prev.LANG}
            for jp, zh in zip(selected["ja"], selected["zh"], strict=True):
                proof.append(bind_text(jp, zh, sources[jp["original"]], sites, glyphs, overrides))
            for lang, pages in selected.items():
                filename = f+"_exhaustive_"+lang+".ass"
                path = control/filename
                geo.history.link(pins, path, files[filename])
                header, items = prev.script(path)
                check(len(items) == len(pages) == count, "page count")
                n = int(pages[0]["frames"])
                plans = []
                for i, (z, item) in enumerate(zip(pages, items, strict=True), 1):
                    a, b = int(z["first"]), int(z["end"])
                    check(int(z["page"]) == i and item[1:3] == [prev.stamp(a), prev.stamp(b)] and
                          z["text"] == item[-1] and int(z["frames"]) == n, "control mismatch")
                    plans.append(dict(page=i, original=z["original"], event=z["event"], request=z["request"],
                                      prior=z["text"], first=a, end=b, old_lost=z["lost"], **reflow(z)))
                lines = compose(style(header, lang), plans)
                areas, hits, coverage = compare(Path(folder), lines, lang, plans, n)
                current = dict(group=k, family=f, clock=clock, edition=lang)
                notes.extend(dict(**current, **plan, **area) for plan, area in zip(plans, areas, strict=True))
                spans.extend(dict(**current, **x) for x in hits)
                check(sum(coverage.values()) == n and coverage[3] == (25 if k == 24 else 0)
                      and max(coverage) <= (3 if k == 24 else 1), "changed overlap")
                name = f+"_"+clock+"_clock_only__"+lang+".ass"
                sides[name] = ("\n".join(lines)+"\n").encode("utf-8-sig")
                totals.append(dict(**current, pages=len(plans), frames=n, active=n-coverage[0],
                                   two=coverage[2], triple=coverage[3], prior_clipped=sum(int(z["lost"]) > 0
                                   for z in pages), lost_after=0, script=name, sha256=sha(sides[name])))
    origins = Counter(z["origin"] for z in proof)
    check(origins == {"GLYPH": 53, "GLYPH_COMMA": 1, "NO_GLYPHS": 17, "BUTTON_NOT_CAP": 2} and
          sum(bool(z["speaker_override"]) for z in proof) == 2, "text identity coverage")
    summary = dict(groups=list(TARGET), origins=dict(origins), frames_per_language=sum(
                   z["frames"] for z in totals if z["edition"] == "ja"), pages_per_language=len(proof),
                   before=sum(z["prior_clipped"] for z in totals), after=0, changed_wording=0, retimed=0,
                   human_approved=False, render_allowed=False, upload=False,
                   scope="Only for NONE control clocks v377, v384, v387. Never stack on burned editions or "
                         "use v23. Source voice overlap and inherited visual/audio questions remain on hold.")
    docs = fam.stages.policy.outputs(summary, pins, PAGES=notes, SOURCES=proof, OVERLAP=spans, TOTALS=totals)
    docs.update(sides)
    docs.pop("SHA256SUMS.txt")
    docs["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(docs.items())).encode()
    return docs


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
