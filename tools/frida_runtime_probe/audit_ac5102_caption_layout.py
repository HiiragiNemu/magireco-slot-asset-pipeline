"""Static ac5102 listening drafts: two lanes on blank 416x232, never a movie timeline."""
import argparse
from collections import Counter
import itertools
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac5102_voice_boundaries as bounds
from . import audit_native416_held_glyphs as gh
from .audit_final_media_history import check, sha

geo, fam, S = bounds.geo, bounds.fam, bounds.S
OUT = "ac5102_caption_layout_v517_20261216"
V516 = "082F1254AA3F1A1E26FF71A5331493C7860FC7ADBD26404DA851DCF8E041208D"
FONTS = {
    "ja": ("msgothic.ttc", "4BDE3E6392B96910FB59094C6C1A4DBFAE18FEE78D0BF13DC30616837C4F95DB"),
    "zh": ("msyhbd.ttc", "4508821B3DFFE01F0EF5E5326A3E60DF705A44633858811F67B6982DCE3F6EE6"),
}
LANES = {"upper": 188, "lower": 217}


def window(site, rec, names, risk):
    first, eos, parent = (int(site[k]) for k in ("first", "eos", "parent"))
    check(first % S == parent % S == 0 and 0 <= first < parent and first < eos and
          site["source_sha256"] == rec["sha256"] and site["request"] == rec["request"] and
          site["speaker"] == rec["speaker"] and site["role"] == rec["role"] and rec["sites"] != "0" and
          site["draft_only"] == "True" and site["render_allowed"] == rec["approved"] == "False",
          "unbound placement")
    a, n = first//S, parent//S
    end = max(a+30, (eos+S-1)//S)
    blank = int(site["template_end_exclusive"] or 0)
    check(blank == (0 if site["role"] == "AIM" else a+30), "template changed")
    if risk:
        check(risk["apply"] == "False" and risk["eos"] == str(eos) and risk["first"] == str(first)
              and risk["parent"] == str(parent), "changed boundary")
    check((eos > parent) == (risk.get("reason") == "PARENT_END"), "unreported tail")
    words = {}
    for lang in gh.LANG:
        speaker = names[site["speaker"]][lang]
        s = rec[lang]
        check(speaker and s and not any(c in speaker+s for c in "{}\\\n\r"), "invalid caption")
        words[lang] = speaker+"："+s
    return dict(event=site["event"], request=site["request"], role=site["role"], slot=site["slot"],
                source=rec["sha256"], speaker=site["speaker"], start=a, end=end, parent=n, eos=eos,
                past_parent=max(0, end-n), outside_template=max(0, end-blank) if blank else None,
                hazard=risk.get("reason"), **words, device_end=None, render_allowed=False)


def lanes(pages):
    """First body in a colliding body pair goes above the later one. Never shorten a cue."""
    order = sorted(pages, key=lambda x: (x["start"], x["end"], x["request"]))
    check(len({x["event"] for x in pages}) == 1, "mixed clocks")
    pairs = []
    for i, p in enumerate(order):
        hits = [q for q in order[:i] if q["end"] > p["start"]]
        check(len(hits) < 2 and 0 <= p["start"] < p["end"], "third simultaneous caption")
        if hits:
            q, = hits
            p["lane"] = "lower" if q["lane"] == "upper" else "upper"
            pairs.append(dict(event=p["event"], a=q["request"], b=p["request"],
                              roles=q["role"]+"+"+p["role"], first=p["start"],
                              end=min(q["end"], p["end"]), same_slot=q["slot"] == p["slot"],
                              audio_overlap=max(0, min(p["eos"], q["eos"])-p["start"]*S)))
        else:
            body_pair = any(x["role"] == "BODY" and x["start"] < p["end"] for x in order[i+1:])
            p["lane"] = "upper" if p["role"] != "BODY" or body_pair else "lower"
        check(p["role"] == "BODY" or p["lane"] == "upper", "prompt conflict")
    return order, pairs


def dialogue(start, end, key, pad=0):
    lane, size, words = key
    style = f"{{\\an2\\q2\\fs{size}\\pos({208+pad},{LANES[lane]})}}"
    return f"Dialogue: 0,{gh.stamp(start)},{gh.stamp(end)},Default,,0,0,0,,{style}{words}"


def glyphs(tmp, head, lang, keys):
    def measure_at(pad, black=False):
        lines = [dialogue(i, i+1, key, pad) for i, key in enumerate(keys)]
        return gh.probe(tmp, head+lines, lang, len(lines), pad, black)
    native = measure_at(0)
    metrics = [gh.measure(*triple) for triple in zip(native, measure_at(gh.PAD),
                                                     measure_at(gh.PAD, True), strict=True)]
    return dict(zip(keys, zip(metrics, native, strict=True), strict=True))


def hashes(tmp, head, lines, lang, count):
    """Return one digest per libass luma frame, with no image sequence or encoded output."""
    (tmp/"grid.ass").write_text("\n".join(head+lines)+"\n", encoding="utf-8-sig")
    vf = gh.grid.STABLE.format(name="grid.ass")+",extractplanes=y"
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-xerror", "-f", "lavfi", "-i",
           "color=color=gray:s=416x232:r=30", "-frames:v", str(count), "-vf", vf,
           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "framehash", "-hash", "sha256", "-"]
    result = subprocess.run(cmd, check=True, cwd=tmp, capture_output=True, timeout=120)
    log = result.stderr.decode("utf-8", "replace")
    check(log.count("fontselect:") == 1 and "-> "+gh.repair.STYLES[lang][1]+"," in log and
          "not found" not in log and "failed to find" not in log, "font substitution")
    output = []
    for line in result.stdout.decode("ascii").splitlines():
        if line.startswith("#"):
            continue
        *fields, digest = (v.strip() for v in line.split(","))
        i = len(output)
        check(list(map(int, fields)) == [0, i, i, 1, 232*416] and len(digest) == 64, "bad timebase")
        output.append(digest.upper())
    check(len(output) == count, "short test")
    return output


def combine(masks):
    base = np.full((232, 416), 126, dtype="u1")
    check(len(masks) <= 2, "too many lanes")
    for m in masks:
        live = m != 126
        check(not np.any(base[live] != 126), "touching glyphs")
        base[live] = m[live]
    return sha(base)


def verify_grid(tmp, head, lang, groups, keys, glyph):
    # Multiples of 3 frames shift ASS by exact deciseconds. Keep a blank guard either side.
    lines, expected, windows = [], [], []
    cache = {}
    for name, pages in groups.items():
        offset = len(expected)+3
        check(offset % 3 == 0, "timestamp rounding phase changed")
        parent, = {z["parent"] for z in pages}
        limit = max(parent, max(z["end"] for z in pages))
        for z in pages:
            key = keys[z["request"], z["lane"]]
            lines.append(dialogue(offset+z["start"], offset+z["end"], key))
        for k in range(-3, limit+3-limit % 3):
            active = tuple(keys[z["request"], z["lane"]] for z in pages if z["start"] <= k < z["end"])
            if active not in cache:
                cache[active] = combine([glyph[a][1] for a in active])
            expected.append(cache[active])
        windows.append(dict(event=name, lang=lang, parent=parent, test_frames=limit, pages=len(pages),
                            tail=limit-parent, digest=sha("".join(expected[offset:offset+limit]).encode())))
    actual = hashes(tmp, head, lines, lang, len(expected))
    for k, (a, b) in enumerate(zip(expected, actual, strict=True)):
        check(a == b, f"wrong visible text {lang} synthetic test tick {k}")
    return windows


def language(tmp, head, lang, groups):
    _, _, size = gh.repair.STYLES[lang]
    head[9] = head[9].replace(",22,&H", f",{size},&H")
    pages = list(itertools.chain.from_iterable(groups.values()))
    keys = {(z["request"], z["lane"]): (z["lane"], size, z[lang]) for z in pages}
    glyph = glyphs(tmp, head, lang, sorted(set(keys.values())))
    adjust = {k for k, (m, _) in glyph.items() if m["x0"] < 10 or m["x1"] > 406}
    if adjust:
        fix = {k: (k[0], k[1]-1, k[2]) for k in adjust}
        keys = {k: fix.get(v, v) for k, v in keys.items()}
        glyph.update(glyphs(tmp, head, lang, sorted(fix.values())))
    metrics = []
    for (q, lane), k in sorted(keys.items()):
        m, _ = glyph[k]
        check(m["clip"] == "INSIDE" and m["x0"] >= 10 and m["x1"] <= 406 and
              LANES[lane]-24 <= m["y0"] < m["y1"] <= LANES[lane]+3, f"outside lane {k}: {m}")
        metrics.append(dict(request=q, lane=lane, lang=lang, size=k[1], reduced=k[1] < size, **m))
    windows = verify_grid(tmp, head, lang, groups, keys, glyph)
    local = {ev: [dialogue(z["start"], z["end"], keys[z["request"], z["lane"]]) for z in group]
             for ev, group in groups.items()}
    return metrics, windows, dict(header=head, local_events=local)


def build(root):
    pins = {}
    sites, docs = geo.readback(root, pins, bounds.text.OUT, bounds.V515, ["SITES.csv", "RECORDINGS.csv"])
    cuts, = geo.readback(root, pins, bounds.OUT, V516, ["CUTS.csv"])
    risks = bounds.text.gaps.index(cuts, "event", "request")
    rec = geo.keyed(docs, "request")
    edit = bounds.text.origins.layout.edit
    names = edit.text_source(pins, "speaker_display_registry_v1.json", edit.REGISTRY)["speakers"]
    raw = [window(z, rec[z["request"]], names, risks.pop((z["event"], z["request"]), {})) for z in sites]
    check(not risks and Counter(z["request"] for z in raw) ==
          {q: int(x["sites"]) for q, x in rec.items() if int(x["sites"])} and
          set(rec)-{z["request"] for z in raw} == {"4346"}, "coverage drift")
    groups, pairs = {}, []
    for name, group in sorted(bounds.stage.sel.grouped(raw).items()):
        groups[name], linked = lanes(group)
        pairs.extend(linked)
    pages = list(itertools.chain.from_iterable(groups.values()))
    check(len(groups) == 170 and len(pages) == 312 and len(pairs) == 122, "wrong local sample")
    sides = gh.repair.load_sidecars(root, pins)
    metrics, windows = [], []
    bundle = dict(scope="Independent event-local listening drafts; not ordered, not approved for playback.",
                  render_allowed=False, fps=30, grid=gh.grid.STABLE, languages={})
    with TemporaryDirectory(dir=root, prefix=".ac5102-text-") as tmp:
        for lang, (filename, digest) in FONTS.items():
            geo.history.link(pins, Path("C:/Windows/Fonts")/filename, digest)
            head = sides[lang].decode("utf-8-sig").splitlines()[:13]
            boxes, rows, scripts = language(Path(tmp), head, lang, groups)
            bundle["languages"][lang] = scripts
            metrics.extend(boxes)
            windows.extend(rows)
    summary = dict(events=len(groups), requests=len(rec)-1, sites=len(pages), comparisons=len(windows),
                   frames=sum(z["test_frames"] for z in windows), glyphs=len(metrics),
                   reduced=sorted({(z["lang"], z["request"]) for z in metrics if z["reduced"]}),
                   pairs=len(pairs), by_role=Counter(z["roles"] for z in pairs),
                   concurrent_events=len({z["event"] for z in pairs}),
                   same_slot_audio=sum(z["same_slot"] and z["audio_overlap"] > 0 for z in pairs),
                   past_template=Counter(z["role"] for z in pages if z["outside_template"]),
                   past_parent={z["event"]: z["past_parent"] for z in pages if z["past_parent"]},
                   render_allowed=False, human_approved=False, upload=False,
                   rule="Local 30-frame minimum through full recording incl echo. Never cap to parent or "
                   "later PLAY. Not native display times, translated script approval or in-scene clearance.")
    out = fam.stages.policy.outputs(summary, pins, PAGES=pages, PAIRS=pairs, GEOMETRY=metrics, WINDOWS=windows)
    out.pop("SHA256SUMS.txt")
    out["EVENT_DRAFTS.json"] = geo.history.json_bytes(bundle)
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())).encode()
    return out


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
