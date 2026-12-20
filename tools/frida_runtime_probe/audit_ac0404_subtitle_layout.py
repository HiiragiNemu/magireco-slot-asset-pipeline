"""Produce time-bound JP / ZH subtitle drafts and test their pixels on an empty native canvas."""
import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unicodedata

import numpy as np
from fontTools.ttLib import TTFont

from . import audit_ac0404_edit_contract as edit
from . import transcribe_ac0404_voice_gap as gap
from .audit_final_media_history import check, sha

geo, fam, prior = edit.geo, edit.fam, gap.prior
OUT = "ac0404_subtitle_layout_v471_20261216"
V470 = "F111CF86822E54AC9C4B8E09D958AE922F39C12FE51F10F15097EEB367768557"
FONT = Path("C:/Windows/Fonts/NotoSansSC-VF.ttf")
FONT_SHA = "763146584CF0710223441356B4395E279021B0806C196614377A7A0174AE074A"
STYLE = "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943"
LANG = ("ja", "zh")
# All strings are review proposals. Keep the two replies separate, including their different ends.
POSITION = {"bottom": (2, 208, 219), "top": (2, 208, 194), "left": (3, 198, 219), "right": (1, 218, 219)}
PROPOSE = {
    "3947": ("よっしゃ！", "太好了！"),
    "3447": ("いーねいーね！", "好呀好呀！"),
    "3946": ("いぇい！", "耶！"),
    "3446": ("いぇ～い！", "耶！"),
    "3055": ("気合を入れていくわよ！", "打起精神来吧！"),
    "3056": ("調整屋に行くわよ！", "去调整屋吧！"),
    "3048": ("今日はポイントアップデーよ", "今天有额外积分哦。"),
    "3049": ("今日はポイント２倍デーよ", "今天是双倍积分日哦。"),
    "3050": ("今日はポイント３倍デーよ", "今天是三倍积分日哦。"),
    "3051": ("今日はポイント５倍デーよ", "今天是五倍积分日哦。"),
    "3052": ("今日はポイント１０倍デーよ", "今天是十倍积分日哦。"),
}
POINTS = {"3048": "アップ", "3049": "2倍", "3050": "3倍", "3051": "5倍", "3052": "10倍"}


def normalize(t):
    return re.sub(r"[ 。.!！、,]", "", unicodedata.normalize("NFKC", t))


def compare(q, source, readings):
    s = normalize(source)
    heard = {normalize(t) for t in readings}
    if q in POINTS:
        root = "今日はポイント"+POINTS[q]
        check(s in {root+"デー", root+"デーよ"} and heard <= {root+"だよ", root+"デーよ"} and heard,
              "multiplier or phrasing changed")
        return "CHECK_ENDING"
    alternatives = {"3046": "今の神浜は何かがおかしいみんなも気をつけて",
                    "3058": "大当たりに当選したわ", "3447": "いいねいいね"}
    if q in {"3446", "3946"}:
        check(heard and heard <= {"イエーイ", "イェーイ"}, "unexpected response")
        return "SHOUT_VARIANT"
    check(heard and heard <= {s, alternatives.get(q, s)}, "unrecognized discrepancy: "+q)
    return "NORMALIZED" if heard == {s} else "ORTHOGRAPHY"


def compare_records(root, pins, cues):
    pages, voices = gap.inspect_sources(root, pins)
    old, = geo.readback(root, pins, prior.OUT, gap.V469, ["DRAFT.json"])
    extra, = geo.readback(root, pins, gap.OUT, V470, ["DRAFT.json"])
    check(pages == extra["inputs"]["pages"], "different glyph evidence")
    index = {}
    for doc in (old, extra):
        prior.validate(doc, doc["inputs"])
        check(set(doc["words"]) == {"large-v3", "large-v3-turbo"}, "missing recognizer")
        for q, z in doc["inputs"]["sources"].items():
            v = voices[q]
            check(q not in index and z["sha256"] == v["sha256"] and z["host"] == v["host"] and
                  z["path"] == v["path"] and z["samples"] == int(v["samples"]), "recording mismatch")
            geo.history.link(pins, Path(v["path"]), v["sha256"])
            text = "".join(c["ja"] for c in cues if c["request"] == q)
            readings = ["".join(w["word"] for w in doc["words"][m][q]) for m in ("large-v3", "large-v3-turbo")]
            check(all(readings) and set(doc["end_status"][q].values()) == {"WITHIN_SOURCE"}, "unusable result")
            index[q] = dict(event=v["event"], request=q, label=v["label"], legacy=text, large=readings[0],
                            turbo=readings[1], verdict=compare(q, text, readings), sha256=z["sha256"])
    check(set(index) == set(voices), "uncovered request")
    peers = {p["request"]: p for p in pages if p["peer"]}
    check(peers["3446"]["origin"] == "GLYPH_TEXT" and peers["3446"]["catalog"] == PROPOSE["3446"][0] and
          peers["3946"]["origin"] == "EMPTY_LAYER" and peers["3446"]["sha256"] != peers["3946"]["sha256"],
          "reply attribution changed")
    for q, p in peers.items():
        check(p["sha256"] == index[q]["sha256"], "other take")
    return pages, index, voices


def layout(cues, raw, names):
    hosts = geo.keyed(raw, "host")
    out = []
    for z in cues:
        q, code, h = z["request"], z["speaker"], z["host"]
        p = hosts[h]
        first, end = int(z["edit_first"]), int(z["edit_end"])
        check(not p["peer"] and q == p["request"] and p["event"] == z["event"] and
              p["starts_voice"] == (z["starts_voice"] == "True") and
              all(z[k+"_name"] == names[code][k] for k in LANG), "speaker or chapter mismatch")
        if p["starts_voice"]:
            check(code == p["label"].split("_")[1], "voice actor attribution")
        else:
            check(q == "3046" and out[-1]["speaker"] == code and out[-1]["end"] == first, "orphan page")
        pos = {"3946": "left", "3446": "right"}.get(q, "bottom")
        if q in {"3040", "3041", "3042"}:
            pos = "top"
        ja, zh = PROPOSE.get(q, (z["ja"], z["zh"]))
        check(first < end and ja and zh and all(c not in ja+zh for c in "\\{}\r\n"), "bad dialogue")
        out.append(dict(event=z["event"], host=h, request=q, speaker=code, origin=p["origin"],
                        source_text=z["ja"], source_zh=z["zh"], first=first, end=end, position=pos,
                        starts_voice=p["starts_voice"], ja=names[code]["ja"]+"："+ja,
                        zh=names[code]["zh"]+"："+zh, check_ending=q in POINTS, human_approved=False))
    return out


def continuation(v, pages):
    """Report acoustic gap against the authored key without changing the source clock."""
    a, b = [z for z in pages if z["request"] == "3046"]
    check(b["first"]-a["first"] == 64 and not b["starts_voice"] and a["end"] == b["first"],
          "voice replay or changed key")
    wave = fam.base.ogg.exact(Path(v["path"]), v["sha256"], int(v["samples"]))
    check(sha(wave) == v["pcm_sha256"], "changed voice PCM")
    origin = int(v["start"])//edit.S
    levels = []
    for f in range(60, 74):
        start = (f-origin)*edit.S
        part = wave[start:start+edit.S].astype(float)
        levels.append(dict(local_frame=f, edit_frame=a["first"]+f-origin,
                           rms_db=round(float(10*np.log10(1e-14+np.mean(part*part))), 4),
                           key_change=f == origin+64))
    check([z["local_frame"] for z in levels if z["rms_db"] < -48] == list(range(63, 68)),
          "unexpected voice interval")
    return levels


def stamp(frame):
    # The first libass millisecond probe at frame f is floor((f*1000+1)/30).
    cs = frame*100//30
    check(0 <= frame and (frame*1000+1)//30 >= cs*10 > ((frame-1)*1000+1)//30, "timing drift")
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"


HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 416
PlayResY: 232
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.601

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Native,Noto Sans SC,20,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,10,10,11,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass(pages, lang):
    text = HEADER
    for z in pages:
        align, x, y = POSITION[z["position"]]
        tag = r"{\an%d\pos(%d,%d)}" % (align, x, y)
        a, b = stamp(z["first"]), stamp(z["end"])
        text += f'Dialogue: 0,{a},{b},Native,{z["speaker"]},0,0,0,,{tag}{z[lang]}\n'
    return text.encode()


def probe(folder, filename, n):
    """Generate only diagnostic luma planes. No game pictures enter this measurement."""
    vf = ("settb=1/30000,setpts=N*1000+1,ass=filename='"+filename+
          "',settb=1/30,setpts=N,extractplanes=y,crop=416:80:0:152")
    proc = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-xerror",
                           "-f", "lavfi", "-i", "color=color=gray:s=416x232:r=30", "-frames:v", str(n),
                           "-vf", vf, "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                          cwd=folder, capture_output=True, check=True, timeout=60)
    log = proc.stderr.decode("utf-8", "replace")
    check(log.count("fontselect:") == 1 and "-> NotoSansSC-Thin, 0, NotoSansSC-Thin" in log and
          "not found" not in log and "failed to find" not in log, "font substitution")
    return np.frombuffer(proc.stdout, "u1").reshape(n, 80, 416)

def compose(expected, frame):
    mask = frame != 126
    check(not (mask & (expected != 126)).any(), "overlapping glyphs")
    expected[mask] = frame[mask]


def audit(folder, name, lang, pages, n, timeline, area):
    single = [dict(z, first=i, end=i+1) for i, z in enumerate(pages)]
    (folder/"isolated.ass").write_bytes(ass(single, lang))
    alone = probe(folder, "isolated.ass", len(pages))
    full = probe(folder, name, n)
    hits, spans = [], []
    pictures = {}
    for z, img in zip(pages, alone, strict=True):
        yy, xx = np.where(img != 126)
        check(len(yy) > 400 and img.max() > 200 and img.min() < 45, "weak subtitle signal")
        x0, x1 = int(xx.min()), int(xx.max()+1)
        y0, y1 = int(yy.min()+152), int(yy.max()+153)
        check(area["left_px"] <= x0 < x1 <= 416-area["right_px"] and
              152 < y0 < y1 <= 232-area["bottom_px"] and y1-y0 <= 22, "unsafe rectangle")
        hits.append(dict(edition=lang, host=z["host"], first=z["first"], end=z["end"],
                         x0=x0, x1=x1, y0=y0, y1=y1, pixels=len(xx), sha256=sha(img)))
    for i, t in enumerate(timeline):
        group = tuple(k for k, z in enumerate(pages) if z["first"] <= i < z["end"])
        check(len(group) == int(t["lanes"]) and int(t["frame"]) == i, "page count drift")
        if group not in pictures:
            expected = np.full((80, 416), 126, np.uint8)
            for k in group:
                compose(expected, alone[k])
            pictures[group] = expected
        check(np.array_equal(full[i], pictures[group]), f"wrong glyphs or off-grid {lang} {i}")
        if len(group) > 1:
            spans.append(dict(edition=lang, frame=i, event=t["event"], source_frame=t["source_frame"],
                              requests="|".join(pages[k]["request"] for k in group), sha256=sha(full[i])))
    check([(z["frame"], z["event"], z["source_frame"], z["requests"])
           for z in spans if z["requests"].count("|") == 2] ==
          [(508, "ac0404_004", "66", "3042|3946|3446")], "wrong triple overlap")
    return hits, spans, sha(full)


def build(root):
    pins = {}
    cues, timeline = geo.readback(root, pins, prior.EDIT, prior.V468, ["CUES.csv", "TIMELINE.csv"])
    raw, records, voices = compare_records(root, pins, cues)
    registry = edit.text_source(pins, "speaker_display_registry_v1.json", edit.REGISTRY)
    pages = layout(cues, raw, registry["speakers"])
    levels = continuation(voices["3046"], pages)
    base = Path(__file__).resolve().parent
    style = geo.pinned(pins, base/"subtitle_layout_profiles/project_approved_zh_video_subtitle_layout_416x232_v1.json",
                       STYLE)
    geo.history.link(pins, FONT, FONT_SHA)
    with TTFont(FONT) as font:
        coverage = font.getBestCmap()
        check(font["name"].getDebugName(6) == "NotoSansSC-Thin" and
              all(ord(c) in coverage for z in pages for lang in LANG for c in z[lang]), "missing character")
    check(style["font_family"] == "Noto Sans SC" and style["max_lines"] == 2 and
          (style["target_width"], style["target_height"]) == (416, 232), "layout contract drift")
    hits, overlaps, signals, sides = [], [], {}, {}
    with TemporaryDirectory(dir=root, prefix=".ac0404_layout_") as folder:
        folder = Path(folder)
        for lang in LANG:
            name = "ac0404__"+lang+".ass"
            sides[name] = ass(pages, lang)
            (folder/name).write_bytes(sides[name])
            boxes, joint, signals[lang] = audit(folder, name, lang, pages, len(timeline), timeline, style["safe_area"])
            hits.extend(boxes)
            overlaps.extend(joint)
    summary = dict(pages=len(pages), voices=len(records), origin=dict(Counter(z["origin"] for z in pages)),
                   audible_review=dict(Counter(z["verdict"] for z in records.values())),
                   covered_frames=len(timeline), cue_frames=sum(z["end"]-z["first"] for z in pages),
                   active_frames=sum(int(z["lanes"]) > 0 for z in timeline),
                   simultaneous_frames=len(overlaps)//2, triple_frame=508, level_gap=[63, 68], page_key=70,
                   layout_sha256=signals, human_approved=False, upload=False, render_allowed=False,
                   scope="Review drafts against the v468 editorial clock. Native grey-field pixel check only. "
                         "Five Japanese point-day endings require listening. Not game glyphs, mix or approval.")
    docs = fam.stages.policy.outputs(summary, pins, PAGES=pages, READINGS=list(records.values()),
                                     HOSTS=raw, BOXES=hits, SIMULTANEOUS=overlaps, CONTINUATION=levels)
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
