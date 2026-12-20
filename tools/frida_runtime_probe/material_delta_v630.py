"""Independent material lane: three sightlines, a zoom variation and the white NEXT."""
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import slot_shoot_review_v630 as s

v, base, check, m, prior = s.v, s.base, s.check, s.m, s.prior
KEY = 'M150'
TITLE = "街口的彩色光束【左、中、右视角与宝石特写、白色 NEXT】"
STEM = KEY+"_"+TITLE+"_ac7201等"
DESCRIPTION = ("同一个路口，换个方向看光束从哪儿落下。接着对照 M137，看宝石特写拉远时的构图变化。"
               "最后是白字 NEXT，与第一辑的紫色花体不同。五段独立无声素材，非实机连播。")
# Editorial order only. LP holds and sub-pixel alternates stay in the comparison register.
ORDER = (("patch:1397", "街口 · 左", "ac7201_1on_2on_L_c002", 68),
         ("patch:1396", "街口 · 中", "ac7201_1on_2on_C_c003", 80),
         ("patch:1398", "街口 · 右", "ac7201_1on_2on_R_c004", 68),
         ("patch:1422", "宝石 · 特写拉远", "ac7203_ibu_lev_1", 50),
         ("main:2946", "白色 NEXT · 淡入", "ac1205_tx_next_30f", 60))
INCLUDED = {i for i, *_ in ORDER}
WINDOWS = {"main:4188": "main:4187", "main:4191": "main:4190", "main:4201": "main:4200"}
ALT = {"main:2889", "main:2947", "main:3027", "main:3028"}
NEXT = ALT | {"main:2946", "main:3029", "main:3030", "patch:1711", "patch:1712"}
JUMPS = "记录/街口定位"
REVIEW = "记录/素材补判29项"


def gray(x):
    p = v.check(Path(x["path"]), x["mp4_sha256"])
    data = v.run('ffmpeg', '-v', 'error', '-nostdin', '-i', p, '-map', '0:v:0', '-pix_fmt', 'gray',
                 '-f', 'rawvideo', '-')
    return np.frombuffer(data, np.uint8).reshape(int(x["frames"]), 232, 416)


def measure(frames):
    y, x = np.where(frames.max(0) > 100)
    check(x.size, "nothing visible")
    lit = (frames > 100).sum(axis=(1, 2))
    return dict(left=int(x.min()), right=int(x.max()), top=int(y.min()), bottom=int(y.max()),
                bright_area=int(x.size), first_lit=int(np.argmax(lit > 0)),
                first_mean=float(frames[0].mean()), last_mean=float(frames[-1].mean()))


def compare(catalog, proofs):
    index = {x["identity"] for x in catalog.values() if 'tx_next' in x["name"].lower()}
    check(index == NEXT, "unexpected NEXT variant")
    readings, info = {}, []
    for k in sorted(NEXT):
        x = catalog[k]
        ys = gray(x)
        row = measure(ys)
        if k.startswith("patch:"):
            check(x["catalogue_id"] == "U075" and row["top"] < 160 and row["right"] > 400, k)
            style = "U075_PURPLE"
        else:
            left = 274 if k in {"main:2946", "main:2947"} else 275
            check([row[t] for t in ("left", "right", "top", "bottom")] == [left, left+114, 183, 212], k)
            style = "WHITE_HOLD" if "_LP" in x["name"] else "WHITE_FADE"
            check((style == "WHITE_FADE") == (row["first_mean"] == 0), "mislabeled transition")
            check(row["last_mean"] > 2 and row["bright_area"] < 1100, k)
            readings[k] = ys[:, 178:216, 270:395].astype('i2')
        info.append(dict(identity=k, name=x["name"], frames=x["frames"], style=style,
                         alpha=x["alpha_sha256"], video=x["mp4_sha256"], **row))
    for k, other in (("main:3029", "main:3027"), ("main:3030", "main:3028")):
        check(proofs[k]["same_pair"] == proofs[k]["same_colour"] == other and
              catalog[k]["mp4_sha256"] == catalog[other]["mp4_sha256"], "expected exact alias")
    for k in ("main:2946", "main:2947", "main:2889"):
        check(not proofs[k]["same_pair"], "do not collapse distinct masks")
    check(proofs["main:2889"]["alpha_min"] == "255" and proofs["main:2946"]["alpha_min"] == "0",
          "unexpected alpha")
    offsets = []
    for k, other, dx in (("main:2946", "main:3027", 1), ("main:2947", "main:3028", 1),
                         ("main:2889", "main:3027", 0)):
        a, b = readings[k], readings[other][:len(readings[k])]
        plain = float(np.abs(a-b).mean())
        shifted = float(np.abs(a[:, :, :125-dx]-b[:, :, dx:]).mean())
        check((plain > 12 and shifted < 6) if dx else 0 < plain < .1, "unexpected NEXT comparison")
        offsets.append(dict(identity=k, other=other, comparison_frames=len(a), dx=dx,
                            original_mae=plain, aligned_mae=shifted, exact_alias=False))
    return info, offsets


def overlaps(catalog, scans, parts):
    references = {
        "patch:1422": ("patch:1421", "patch:1423"),
        "patch:1397": ("patch:1398",), "patch:1398": ("patch:1396",),
        "patch:1396": ("patch:1397",)}
    details = []
    for k, others in references.items():
        first = gray(catalog[k]).astype("i2")
        for other in others:
            x = catalog[other]
            ref = scans.get(other) or v.inspect(dict(x, frames=int(x["frames"])))
            check(not set(ref["images"]).intersection(scans[k]["images"]), "shared frame")
            second = gray(x).astype("i2")
            n = min(len(first), len(second))
            delta = np.abs(first[:n]-second[:n]).mean(axis=(1, 2))
            flipped = float(np.abs(first[:n]-second[:n, :, ::-1]).mean())
            check(float(delta.mean()) > 10 and flipped > 10, "alternate or mirror requires review")
            details.append(dict(identity=k, other=other, group=x["catalogue_id"] or KEY, n=n,
                                reference_sha=x["mp4_sha256"], shared_frames=0, mean_abs_luma=float(delta.mean()),
                                min_abs_luma=float(delta.min()), horizontal_flip_mean=flipped))
    check(parts[-1]["end_exclusive"] == 326, "material length")
    return details


def plan(src):
    held = {x["family"] for x in src.rows(629, base.HOLDS)} | prior.desk.ledger.BANNED
    pending = m.index(src.rows(629, "记录/其余未定位"), "identity")
    catalog = m.index(src.rows(629, base.SOURCES), "identity")
    proofs = m.index([x for x in src.rows(628, "PLANES") if x["group"] == "UNPLACED"], "identity")
    links = m.index(src.rows(500, "SOURCES"), "identity")
    originals = m.index(src.rows(308, "ALL_SOURCES"), "identity")
    check(len(catalog) == 3040 and len(pending) == 29 and not INCLUDED & (ALT | set(WINDOWS)), "inventory")
    earlier = src.rows(629, base.CUTS)
    known = {(int(x["frames"]), x["frame_sequence"]) for x in earlier if x["dims"] == "416x232/yuv420p"}
    seen = {x["source_sha256"] for x in earlier}
    check(len(seen) == 2087, "unexpected old catalog")
    cuts, scans, jumps, cursor = [], {}, [], 0
    for k, label, name, n in ORDER:
        x = pending[k]
        base.require_schedulable(x["owner"])
        h = originals[k]
        a = proofs[k]
        expected = [name] if k.startswith("patch:139") else []
        prior.desk.guard(x, h, links[k], expected)
        check(x["name"] == name and x["name"].split('_')[0] == x["owner"] and
              x["owner"] not in held and x["identity"] == k and int(x["frames"]) == n
              and x["mp4_sha256"] == catalog[k]["mp4_sha256"] and a["sha256"] == h["raw_sha256"]
              and not a["same_pair"] and not a["same_colour"] and x["mp4_sha256"] not in seen
              and not x["same_as"] and (n == int(a["opaque"]) or k == 'main:2946'), "material gate")
        scans[k] = v.inspect(dict(x, frames=n))
        scan = scans[k]
        check(scan["source_audio"] == "absent" and scan["frame_sequence"] == x["sequence"]
              and (n, x["sequence"]) not in known, "already covered or has sound")
        known.add((n, x["sequence"]))
        seen.add(x["mp4_sha256"])
        jumps.append(dict(heading=label, start=cursor, stamp=v.stamp(cursor)))
        cuts.append(dict(x, frames=n, start_frame=cursor, end_exclusive=cursor+n, chapter=label))
        cursor += n
    info, offsets = compare(catalog, proofs)
    old = m.index(src.rows(629, "记录/同类层对照"), "identity")
    review = []
    for k, x in pending.items():
        action, link = x["decision"], x["same_as"]
        if k in INCLUDED:
            action, link = "MATERIAL_ONLY", KEY
        elif k in ALT:
            action, link = "NEXT_LAYOUT_OR_HOLD_INDEX_ONLY", "main:2946"
        elif k in WINDOWS:
            check(old[k]["reference"] == WINDOWS[k] and old[k]["catalogue"] == "U071"
                  and catalog[WINDOWS[k]]["catalogue_id"] == "U071", "U071")
            action, link = "U071_NEAR_VARIANT_RETAIN_SOURCE", WINDOWS[k]
        review.append(dict(x, v630_action=action, compare_with=link,
                           added_once=k in INCLUDED, exact_alias=action == "EXACT_ALIAS"))
    check(Counter(x["v630_action"] for x in review) == dict(MATERIAL_ONLY=5, EXACT_ALIAS=4,
          NEXT_LAYOUT_OR_HOLD_INDEX_ONLY=4, SAME_AS_NAMED_EVENT=2, U071_NEAR_VARIANT_RETAIN_SOURCE=3,
          PLACEHOLDER_TOTAL_BG=1, OPACITY_NOT_RGB=2, SCENE_CONTEXT=8), "triage")
    return cuts, scans, {REVIEW: review, JUMPS: jumps, "记录/NEXT": info,
                         "记录/NEXT位置差": offsets, "记录/街口与宝石对照": overlaps(catalog, scans, cuts)}
