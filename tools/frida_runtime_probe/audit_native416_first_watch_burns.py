"""Cross-check every caption interval against decoded first-watch video. Read-only media."""
import argparse
from contextlib import contextmanager, ExitStack
import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_first_watch_pages as pg
from .audit_final_media_history import check, sha

geo, fam, screen, LANG = pg.geo, pg.fam, pg.screen, pg.LANG
OUT = "native416_first_watch_burns_v481_20261216"
V480 = "B04CD155258C8BFCA87F8852205F2DA257F91BCE168A9DE667E5B8CE4DB54B6B"
H, W = screen.HEIGHT, screen.WIDTH
CROP = "extractplanes=y,crop=416:80:0:152"
FF = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]


def cues(track, n):
    """Project source clocks to ordinal frames. Never add PTS bias to a delivery."""
    counts = np.zeros(n, np.int32)
    result = []
    for z in track:
        first, end = int(z["first"]), int(z["end"])
        check(0 <= first < end <= n and not int(z["lost"]), "page outside picture")
        counts[first:end] += 1
        result.append(dict(text=z["text"], start_ms=first*1000//30, end_ms=end*1000//30))
    return counts, result


def composite(folder, source, tracks, style, fonts, n):
    root, counts = ["[0:v]split=3[u][a][b]", f"[u]{CROP}[ref]"], {}
    for lang, tag in zip(LANG, "ab", strict=True):
        pages = tracks[lang]
        counts[lang], srt = cues(pages, n)
        pg.sr.write_srt(folder/(lang+".srt"), srt)
        spec, = {(int(z["size"]), z["font_dir"]) for z in pages}
        vf = pg.filter_spec(style, spec[0], fonts[spec[1]], 0).replace("probe.srt", lang+".srt")
        root.append(f"[{tag}]{vf},{CROP}[{lang}]")
    root.append("[ref][ja][zh]vstack=inputs=3[out]")
    check(np.array_equal(counts["ja"], counts["zh"]), "language counts")
    return [*FF, "-i", str(source), "-filter_complex", ";".join(root), "-map", "[out]", "-an",
            "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"], counts


@contextmanager
def pipe(proc):
    try:
        yield proc.stdout
        check(not proc.stdout.read(1) and proc.wait(timeout=45) == 0, "extra frame or failed decoder")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait(timeout=15)


def read(stream, n, layers):
    raw = stream.read(n*layers*H*W)
    check(len(raw) == n*layers*H*W, "short read")
    return np.frombuffer(raw, "u1").reshape(n, layers, H, W)


def analyze(ref, expected, actual, counts):
    check(ref.shape == expected.shape == actual.shape and ref.shape == (len(counts), H, W),
          "unexpected Y dimensions")
    delta = np.abs(expected.astype("i2")-ref)
    seen = np.abs(actual.astype("i2")-ref)
    error = np.abs(actual.astype("i2")-expected)
    ink = delta > 32
    area = ink.sum((1, 2))
    check(np.array_equal(area > 0, counts > 0) and not ink[:, :6].any() and not ink[:, -1].any(),
          "predicted caption boundary drift")
    return dict(pages=counts, ink=area, seen=(seen > 32).sum((1, 2)), strong=(seen >= 64).sum((1, 2)),
                missed=((seen <= 16) & ink).sum((1, 2)),
                residual=(error >= 64).sum((1, 2)), max_error=error.max((1, 2)),
                mae=(error*ink).sum((1, 2))/np.maximum(area, 1),
                cost=(delta*ink).sum((1, 2))/np.maximum(area, 1))


def evaluate(folder, slots, tracks, style, fonts, n, original):
    cmd, counts = composite(folder, slots["none"]["path"], tracks, style, fonts, n)
    bank = {l: [] for l in LANG}
    digests = {k: hashlib.sha256() for k in ("none", *LANG, "ref_ja", "ref_zh")}
    with ExitStack() as stack:
        src = stack.enter_context(pipe(subprocess.Popen(cmd, cwd=folder, stdout=subprocess.PIPE,
                                                       stdin=subprocess.DEVNULL)))
        actual = {l: stack.enter_context(pipe(screen.open_video(slots[l]["path"]))) for l in LANG}
        for a in range(0, n, 80):
            b = min(a+80, n)
            frames = read(src, b-a, 3)
            ref = np.ascontiguousarray(frames[:, 0])
            digests["none"].update(ref)
            for i, l in enumerate(LANG, 1):
                expected = np.ascontiguousarray(frames[:, i])
                burn = read(actual[l], b-a, 1)[:, 0]
                digests[l].update(burn)
                digests["ref_"+l].update(expected)
                bank[l].append(analyze(ref, expected, burn, counts[l][a:b]))
    digest = {k: h.hexdigest().upper() for k, h in digests.items()}
    for l in LANG:
        check(original[l]["none_luma"] == digest["none"] and
              original[l]["edition_luma"] == digest[l], "changed v474 Y plane")
    return {l: {k: np.concatenate([z[k] for z in bank[l]]) for k in bank[l][0]} for l in LANG}, digest


def inputs(root, pins):
    pages, totals = geo.readback(root, pins, pg.OUT, V480, ["PAGES.csv", "TOTALS.csv"])
    style, fonts = pg.resources(root, pins)
    for k, _, _, slots, burns in pg.inputs(root, pins):
        tracks = {l: [z for z in pages if z["group"] == str(k) and z["edition"] == l] for l in LANG}
        origin = geo.keyed([z for z in totals if z["group"] == str(k)], "edition")
        yield k, slots, tracks, style, fonts, int(slots["none"]["frames"]), burns, origin

def assert_metrics(metrics):
    active = metrics["pages"] > 0
    check(active.any() and (~active).any(), "missing positive or negative control")
    check((metrics["seen"][active] > 0).all() and (metrics["mae"][active] < 12).all() and
          (metrics["mae"][active]*4 < metrics["cost"][active]).all(), "missing or mismatched burn")
    check((metrics["residual"] < 10).all(), "strong residuals from unobscured caption or wrong image")
    return active


def report_frames(k, l, metrics, digest, track, before, totals):
    active = assert_metrics(metrics)
    n = len(active)
    weak = active & (metrics["strong"] < 45)
    double = metrics["pages"] > 1
    check(active.sum() == int(totals["active"]) and double.sum() == int(totals["overlap"]) and
          int(before["active"]) == int((active & ~weak).sum()), "v474 threshold reconciliation")
    edges = sorted({0, n} | {int(z[t]) for z in track for t in ("first", "end")})
    data = []
    for a, b in zip(edges, edges[1:]):
        ids = [z["page"] for z in track if int(z["first"]) <= a < int(z["end"])]
        span = slice(a, b)
        check((metrics["pages"][span] == len(ids)).all(), "page interval mismatch")
        t = a+int(metrics["mae"][span].argmax())
        data.append(dict(group=k, edition=l, first=a, end=b, pages="|".join(ids),
                         frames=b-a, weak=int(weak[span].sum()), min_ink=int(metrics["ink"][span].min()),
                         min_seen=int(metrics["seen"][span].min()), max_residual=int(metrics["residual"][span].max()),
                         peak=int(metrics["max_error"][span].max()), worst=t, mae=round(float(metrics["mae"][t]), 6)))
    summary = dict(group=k, family=track[0]["family"], edition=l, frames=n, active=int(active.sum()),
                   double=int(double.sum()), pages=len(track), weak=int(weak.sum()),
                   max_mae=round(float(metrics["mae"].max()), 6),
                   max_ratio=round(float((metrics["mae"]/np.maximum(1, metrics["cost"])).max()), 6),
                   max_residual=int(metrics["residual"].max()), peak=int(metrics["max_error"].max()),
                   expected_y=digest["ref_"+l], actual_y=digest[l], none_y=digest["none"],
                   metrics_sha256=sha(np.stack(list(metrics.values()), axis=1).astype("<f8")))
    windows = []
    for a, b in screen.intervals(weak):
        ids = [z["page"] for z in track if int(z["first"]) < b and int(z["end"]) > a]
        windows.append(dict(group=k, edition=l, first=a, end=b, frames=b-a, pages="|".join(ids),
                            min_seen=int(metrics["seen"][a:b].min()),
                            max_mae=round(float(metrics["mae"][a:b].max()), 6)))
    return summary, data, windows


def build(root):
    pins, totals, spans, flagged = {}, [], [], []
    with TemporaryDirectory() as tmp:
        for k, slots, tracks, style, fonts, n, burns, origin in inputs(root, pins):
            results, digest = evaluate(Path(tmp), slots, tracks, style, fonts, n, burns)
            for l in LANG:
                total, parts, windows = report_frames(k, l, results[l], digest, tracks[l], burns[l], origin[l])
                totals.append(total)
                spans.extend(parts)
                flagged.extend(windows)
    counts = {key: sum(z[key] for z in totals) for key in ("frames", "active", "double", "weak", "pages")}
    check(len(totals) == 36 and counts["frames"] == 2*95538 and counts["pages"] == 598 and
          counts["active"] == 34972 and counts["double"] == 228 and
          sum(z["frames"] for z in spans) == counts["frames"] and
          sum(z["frames"] for z in flagged) == counts["weak"], "audit denominator")
    summary = dict(groups=18, videos=54, **counts, worst_mae=max(z["max_mae"] for z in totals),
                   worst_ratio=max(z["max_ratio"] for z in totals),
                   max_strong_residual=max(z["max_residual"] for z in totals),
                   scope="All lower 80 luma rows from first-watch subtitle triples and re-rendered NONE "
                         "references. Weak means missed by v474, not missing words. No source-language, "
                         "audio alignment, readability or editorial approval.",
                   human_approved=False, upload=False, render_allowed=False)
    return fam.stages.policy.outputs(summary, pins, TRACKS=totals, SPANS=spans, WEAK=flagged)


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
