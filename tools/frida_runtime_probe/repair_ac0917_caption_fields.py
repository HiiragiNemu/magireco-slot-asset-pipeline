"""Correct the v373 *sidecars* only; never promote the held ac0917 videos."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_caption_origins as origin
from .audit_final_media_history import check, sha

geo, fam, layout = origin.geo, origin.fam, origin.layout
OUT = "ac0917_caption_repair_v473_20261216"
V472 = "B7B93472FC2976EAB16F4B5BBF6F35D021CA4B99AF8D1ED69BC88C70FA27DA68"
CONTROL = "native416_ac0917_editorial_control_v373_20261213"
V373 = "4DCD22E997DF7C494823AB0E870BD0639BA4573FF5C834A29C49743CEBFB2EDB"
FONTS = {"msgothic.ttc": "4BDE3E6392B96910FB59094C6C1A4DBFAE18FEE78D0BF13DC30616837C4F95DB",
         "msyhbd.ttc": "4508821B3DFFE01F0EF5E5326A3E60DF705A44633858811F67B6982DCE3F6EE6"}
STYLES = {"ja": ("MS Gothic", "MS-Gothic", 19), "zh": ("Microsoft YaHei", "MicrosoftYaHei-Bold", 20)}
N = 2013
PREFIX = "cap0917_enzetu_tou_"


def load_sidecars(root, pins):
    folder = root/CONTROL
    sums = folder/"SHA256SUMS.txt"
    geo.history.link(pins, sums, V373)
    digests = {line[66:]: line[:64] for line in sums.read_text(encoding="utf-8-sig").splitlines()}
    sides = {}
    for lang in STYLES:
        key = "ac0917_exhaustive_"+lang+".ass"
        path = folder/key
        geo.history.link(pins, path, digests[key])
        sides[lang] = path.read_bytes()
    return sides


def fix_line(lang, q, page, old):
    if (q, page) == ("5369", "1"):
        expected = {"ja": "里見灯花：かつて希望をいだきいつか", "zh": "里见灯花：曾经怀抱希望，终有一天"}
        check(old == expected[lang], "unrecognized 5369 wording")
        return {"ja": "里見灯花：かつて希望をいだき", "zh": "里见灯花：曾经怀抱希望，"}[lang]
    if lang == "ja":
        wrap = {("5369", "2"): ("いつか絶望を振りまく", r"いつか絶望を振りまく\N"),
                ("5370", "2"): (r"そう\N魔法少女は", r"そう 魔法少女は\N"),
                ("5371", "1"): ("この地球上", r"この地球上\N"),
                ("5372", "1"): ("人類は魔法少女の犠牲", r"人類は魔法少女の犠牲\N")}
        if (q, page) in wrap:
            target, replacement = wrap[q, page]
            check(old.count(target) == 1, "unexpected wrap")
            return old.replace(target, replacement)
    return old


def plain(text):
    return "".join(text.replace(r"\N", " ").split())


def correct(source, lang, rows):
    lines = source.decode("utf-8-sig").splitlines()
    font, _, size = STYLES[lang]
    style, = [i for i, t in enumerate(lines) if t.startswith("Style: ")]
    check(lines[style].startswith(f"Style: Default,{font},22,") and lines[style].endswith(",2,10,10,10,1"),
          "unexpected style")
    lines[style] = lines[style].replace(",22,&H", f",{size},&H").replace(",10,10,10,1", ",10,10,15,1")
    out = []
    events = [i for i, t in enumerate(lines) if t.startswith("Dialogue: ")]
    for i, z in zip(events, rows, strict=True):
        q, page = z["request"], z["page"]
        old_row = lines[i].split(",", 9)
        old = old_row[-1]
        a, b = int(z["new_start"]), int(z["new_end"])
        check(old_row[1:3] == [layout.stamp(a), layout.stamp(b)] and
              sha(old.replace(r"\N", "\n").encode()) == z[lang+"_sha256"] and 0 <= a < b <= N,
              "old time or text changed")
        text = fix_line(lang, q, page, old)
        check(text.count(r"\N") <= 1 and (plain(old) == plain(text) or (q, page) == ("5369", "1")),
              "unaccounted text edit")
        lines[i] = ",".join(old_row[:-1]+[text])
        out.append(dict(edition=lang, event=z["event"], request=q, page=page, first=a, end=b,
                        prior=old, text=text, changed_words=plain(old) != plain(text)))
    check(sum(z["changed_words"] for z in out) == 1 and
          sum(z["text"].count("いつか" if lang == "ja" else "终有一天")
              for z in out if z["request"] == "5369") == 1, "duplicate continuation")
    return ("\n".join(lines)+"\n").encode(), out


def prove_pages(pages, sites, glyphs, cuts, audio):
    segments = geo.keyed(cuts, "event")
    spoken = [z for z in audio if z["bus"] == "VOICE"]
    check(len(spoken) == len([z for z in pages if z["page"] == "1"]) == 10 and
          [(z["event"], z["request"], int(z["start"])) for z in spoken] ==
          [(z["event"], z["request"], z["first"]*1600) for z in pages if z["page"] == "1"],
          "page vs voice shift")
    src = geo.keyed(glyphs, "host")
    proofs = []
    for z in pages:
        q, e = z["request"], z["event"]
        if q in {"2439", "8209"}:
            continue
        rel = z["first"]-int(segments[e]["start_frame"])
        host, = [t for t in sites if t["event"] == e and t["host"].startswith(PREFIX)
                 and t["clock"] == "EVENT_LOCAL" and int(t["first"]) == rel]
        g = src[host["host"]]
        check(host["sha256"] == g["sha256"] and g["glyph_text"] == "True" and
              g["request"] == host["request"] == (q if z["page"] == "1" else "") and
              plain(z["text"]) == plain("里見灯花："+g["text"]), "native page mismatch")
        if z["page"] != "1":
            check(proofs[-1]["event"] == e and proofs[-1]["request"] == q and proofs[-1]["end"] == z["first"],
                  "unbound second page")
        proofs.append(dict(event=e, request=q, host=host["host"], sha256=g["sha256"], local_frame=rel,
                           first=z["first"], end=z["end"], glyph_text=g["text"], callback=bool(host["request"])))
    check(len(proofs) == len({z["host"] for z in proofs}) == 11, "missing original page")
    return proofs


def render_masks(folder, doc, lang, pad):
    """Expand only grey margins while preserving script scale, centering and usable text width."""
    width = 416+pad*2
    if pad:
        lines = doc.decode("utf-8-sig").splitlines()
        check(lines.count("PlayResX: 416") == 1, "playres")
        lines[lines.index("PlayResX: 416")] = f"PlayResX: {width}"
        i, = [i for i, t in enumerate(lines) if t.startswith("Style: ")]
        check(lines[i].count(",2,10,10,") == 1, "alignment")
        lines[i] = lines[i].replace(",2,10,10,", f",2,{pad+10},{pad+10},")
        doc = ("\n".join(lines)+"\n").encode()
    (folder/"probe.ass").write_bytes(doc)
    vf = ("settb=1/30000,setpts=N*1000+1,ass=filename=probe.ass,settb=1/30,setpts=N,"
          f"extractplanes=y,crop={width}:80:0:152")
    proc = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-xerror", "-f", "lavfi",
                           "-i", f"color=color=gray:s={width}x232:r=30", "-frames:v", str(N), "-vf", vf,
                           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                          cwd=folder, capture_output=True, check=True, timeout=60)
    log = proc.stderr.decode("utf-8", "replace")
    check(log.count("fontselect:") == 1 and "-> "+STYLES[lang][1]+"," in log and "not found" not in log,
          "substituted font")
    return np.frombuffer(proc.stdout, "u1").reshape(N, 80, width)


def measure(native, wide, pad):
    check(native.shape == (80, 416) and wide.shape == (80, 416+pad*2) and
          np.array_equal(native, wide[:, pad:pad+416]), "changed centre")
    y, x = np.where(wide != 126)
    check(len(x) > 400 and x.min() > 0 and x.max() < wide.shape[1]-1 and y.min() > 0, "missing or clipped probe")
    return dict(x0=int(x.min()-pad), x1=int(x.max()-pad+1), y0=int(y.min()+152), y1=int(y.max()+153),
                lost=int(np.count_nonzero((x < pad) | (x >= pad+416))), mask_sha256=sha(native))


def boxes(folder, doc, pages, lang, fixed):
    native = render_masks(folder, doc, lang, 0)
    wide = render_masks(folder, doc, lang, 208)
    check(np.array_equal(native, wide[:, :, 208:624]), "scale or placement changed")
    covered = np.zeros(N, bool)
    rows = []
    for z in pages:
        a, b = z["first"], z["end"]
        check(not covered[a:b].any() and np.all(wide[a:b] == wide[a]), "overlap or unexpected boundary")
        m = measure(native[a], wide[a], 208)
        if fixed:
            check(not m["lost"] and 10 <= m["x0"] < m["x1"] <= 406 and m["y1"] <= 221, "unsafe new bounds")
        rows.append(dict(edition=lang, revised=fixed, event=z["event"], request=z["request"], page=z["page"],
                         first=a, end=b, **m))
        covered[a:b] = True
    check(int(covered.sum()) == 1381 and np.all(wide[~covered] == 126), "unexpected caption on empty frame")
    return rows


def build(root):
    pins = {}
    sites, glyphs = geo.readback(root, pins, origin.OUT, V472, ["SITES.csv", "PAGES.csv"])
    subs, cuts, audio, control = geo.readback(root, pins, CONTROL, V373,
                                               ["SUBTITLES.csv", "CUTS.csv", "AUDIO.csv", "SUMMARY.json"])
    check(control["frames"] == N and not control["approved"] and not control["publishable"] and control["open"],
          "control inventory changed")
    kept = [z for z in subs if z["retained"] == "True"]
    check(len(kept) == 14, "page count")
    for name, digest in FONTS.items():
        geo.history.link(pins, Path("C:/Windows/Fonts")/name, digest)
    notes, area, sides = [], [], {}
    with TemporaryDirectory(dir=root, prefix=".ac0917_sub_") as folder:
        for lang, old in load_sidecars(root, pins).items():
            doc, pages = correct(old, lang, kept)
            sides[f"ac0917_v373_clock_only__{lang}.ass"] = doc
            notes.extend(pages)
            for data, fixed in ((old, False), (doc, True)):
                area.extend(boxes(Path(folder), data, pages, lang, fixed))
    proofs = prove_pages([z for z in notes if z["edition"] == "ja"], sites, glyphs, cuts, audio)
    losses = [z for z in area if z["lost"]]
    check({(z["edition"], z["first"]) for z in losses} == {("ja", i) for i in [242, 466, 609, 1363, 1693]},
          "old clipping proof changed")
    summary = dict(family="ac0917", group=28, frames=N, clock=V373, pages_per_language=len(kept),
                   source_pages=len(proofs), affected_ja_pages=len(losses), affected_frames=sum(
                       z["end"]-z["first"] for z in losses), lost_after=0, wording_changes_per_edition=1,
                   unchanged_audio=True, control_status="HOLD", inherited_open=control["open"],
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Sidecars only. For the v373 editorial clock, NOT the longer v23 movie. "
                         "Do not overlay existing burns. Blank mask analysis, not a new video.")
    docs = fam.stages.policy.outputs(summary, pins, CUES=notes, GLYPHS=proofs, BOUNDS=area)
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
