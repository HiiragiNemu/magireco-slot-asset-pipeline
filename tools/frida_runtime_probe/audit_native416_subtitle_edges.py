"""Screen existing matching native416 editions for subtitle edge contact. No video or screenshot output."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_caption_origins as origin
from .audit_final_media_history import check, sha

fam, geo = origin.fam, origin.geo
OUT = "native416_subtitle_edges_v474_20261216"
HEIGHT, WIDTH = 80, 416
BAND = 10
CHUNK = 120
LIMIT = 64
LANGS = ("ja", "zh")


def analyze(ref, pic):
    check(ref.shape == pic.shape and pic.ndim == 3 and pic.shape[1:] == (HEIGHT, WIDTH)
          and pic.dtype == ref.dtype == np.uint8, "wrong comparison")
    # Unsigned subtraction would mistake small negative codec residuals for new glyphs.
    delta = np.abs(pic.astype(np.int16)-ref)
    strong = delta >= LIMIT
    total = np.count_nonzero(strong, axis=(1, 2))
    changes = np.count_nonzero(strong, axis=1)
    guard = np.count_nonzero(strong[:, :6], axis=(1, 2))
    return dict(signal=total, left=changes[:, 0], right=changes[:, -1],
                margin_left=changes[:, :BAND].sum(axis=1), margin_right=changes[:, -BAND:].sum(axis=1),
                top_guard=guard, floor=np.count_nonzero(strong[:, -1], axis=1))


def bands(v):
    mask = v["signal"] >= 45
    touch = (v["left"] >= 2) | (v["right"] >= 2)
    edge = (v["margin_left"] >= 5) | (v["margin_right"] >= 5)
    return dict(active=mask, side=mask & touch, near=mask & edge, floor=mask & (v["floor"] >= 2),
                guard=mask & (v["top_guard"] >= 30))


def intervals(hits):
    edges = np.flatnonzero(np.diff(hits.astype(np.int8), prepend=0, append=0))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


def summarize(group, lang, values):
    masks = bands(values)
    candidates = []
    for side in ("left", "right", "floor"):
        for a, b in intervals(masks["active"] & (values[side] >= 2)):
            sample = a+(b-a)//2
            candidates.append(dict(**group, edition=lang, side=side, first=a, end=b, run_frames=b-a, sample=sample,
                                   seconds=round(sample/30, 3), peak=int(values[side][a:b].max()),
                                   quiet_guard_frames=int((~masks["guard"][a:b]).sum()),
                                   disposition="SCREEN_ONLY_NEEDS_CONFIRMATION"))
    counts = {k: int(v.sum()) for k, v in masks.items()}
    row = dict(**group, edition=lang, runs=len(candidates), **counts,
               metrics_sha256=sha(np.stack([v for v in values.values()], axis=1).astype("<u4")))
    return row, candidates


def open_video(path):
    return subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                             "-map", "0:v:0", "-an", "-vf", "extractplanes=y,crop=416:80:0:152",
                             "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)


def compare(group, index):
    count = group["frames"]
    bank = {k: [] for k in LANGS}
    procs, hashes = {}, {}
    try:
        for lang in ("none", *LANGS):
            procs[lang] = open_video(index[lang]["path"])
            hashes[lang] = hashlib.sha256()
        for start in range(0, count, CHUNK):
            n = min(count-start, CHUNK)
            batch = {}
            for lang, proc in procs.items():
                data = proc.stdout.read(n*WIDTH*HEIGHT)
                check(len(data) == n*WIDTH*HEIGHT, f"short decode {group} {lang} {start}")
                hashes[lang].update(data)
                batch[lang] = np.frombuffer(data, np.uint8).reshape(n, HEIGHT, WIDTH)
            for lang in LANGS:
                bank[lang].append(analyze(batch["none"], batch[lang]))
        for proc in procs.values():
            check(not proc.stdout.read(1) and proc.wait(timeout=60) == 0, "unexpected decoder extent")
    finally:
        for proc in procs.values():
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.wait(timeout=10)
    outputs, risks = [], []
    for lang in LANGS:
        values = {k: np.concatenate([b[k] for b in bank[lang]]) for k in bank[lang][0]}
        info, hits = summarize(group, lang, values)
        info.update(none_sha256=index["none"]["sha256"], edition_sha256=index[lang]["sha256"],
                    none_luma=hashes["none"].hexdigest().upper(), edition_luma=hashes[lang].hexdigest().upper())
        outputs.append(info)
        risks.extend(hits)
    return outputs, risks


def build(root):
    pins = {}
    groups, = geo.readback(root, pins, origin.REGISTRY, origin.V451, ["GROUPS_BY_EDITION.csv"])
    entries = fam.sel.grouped(groups, "group")
    outputs, candidates, singles = [], [], []
    check(len(entries) == 41 and len(groups) == 97, "inventory changed")
    for number, rows in entries.items():
        z = rows[0]
        if len(rows) == 1:
            check(z["status"] == "FIRST_WATCH" and z["edition"] in {"none", "material"}, "missing peer")
            singles.append(dict(group=number, family=z["family"], edition=z["edition"],
                                reason="NO_PAIRED_CAPTION_FILE"))
            continue
        index = geo.keyed(rows, "edition")
        check(set(index) == {"none", "ja", "zh"} and
              len({(r["family"], r["frames"], r["status"]) for r in rows}) == 1, "edition drift")
        for record in rows:
            geo.history.link(pins, Path(record["path"]), record["sha256"])
        group = dict(group=number, family=z["family"], status=z["status"], frames=int(z["frames"]))
        pair, hits = compare(group, index)
        outputs.extend(pair)
        candidates.extend(hits)
    check(Counter(z["status"] for z in outputs) == {"FIRST_WATCH": 36, "HOLD": 20} and
          sum(z["frames"] for z in outputs) == 2*179411 and len(singles) == 13, "coverage")
    check(any(z["group"] == "28" and z["edition"] == "ja" and z["first"] <= 255 < z["end"]
              for z in candidates), "missing positive control")
    summary = dict(paired_groups=len(outputs)//2, paired_files=3*len(outputs)//2, per_edition_frames=179411,
                   signal_threshold=LIMIT, hits=len(candidates), no_pair=len(singles),
                   affected_by_status={k: sorted({int(z["group"]) for z in candidates if z["status"] == k})
                                       for k in ("FIRST_WATCH", "HOLD")},
                   human_approved=False, render_allowed=False, upload=False,
                   scope="Decode lower 80 luma rows from exact edition triples. At least 45 pixels with delta >=64 "
                         "including two or more at a side or the bottom. Not OCR, absence of missing text, "
                         "or proof of clipping. Picture mismatch and codec changes can produce false positives.")
    return fam.stages.policy.outputs(summary, pins, EDITIONS=outputs, CONTACT=candidates, NO_PAIR=singles)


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
