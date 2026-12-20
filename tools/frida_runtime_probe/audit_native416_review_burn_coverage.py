"""Verify the other 45 current movies and join actual burn intervals to their independent voice windows."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess

from . import audit_native416_review_audio_residuals as audio
from .audit_final_media_history import check, sha

geo, fam, stages, fifo = audio.geo, audio.fam, audio.stages, audio.fifo
links = audio.links
OUT = "native416_review_burn_coverage_v549_20261216"
V548 = "8C1E06B67AD94E0BE4084858D351FBCBF3A18E0D739E92887D8658C3609B5EE4"


def verify_streams(path, frames, band, aac):
    """Send only hashes to stdout. Never write a re-encoded film."""
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
            "-map", "0:v:0", "-map", "0:a:0", "-c:a", "copy", "-vf", links.dwell.burns.CROP,
            "-pix_fmt", "gray", "-fps_mode", "passthrough", "-c:v", "rawvideo",
            "-f", "streamhash", "-hash", "sha256", "-"]
    result = subprocess.check_output(args, timeout=360).decode().upper().splitlines()
    check(result == ["0,V,SHA256="+band, "1,A,SHA256="+aac], "changed subtitle region or AAC")
    cap = audio.recut.dual.cap
    media = cap.probe_media(path)
    pts, jumps = audio.recut.dual.grid.pts.probe(path, frames)
    sound = cap.packets(path, frames)
    check((media["width"], media["height"], media["frame_count"], media["frame_rate"],
           media["video_codec"], media["audio_codec"], media["audio_sample_rate"], media["audio_channels"]) ==
          (416, 232, frames, "30/1", "h264", "aac", 48000, 2) and
          pts["exact"] and not jumps and cap.clean(sound) and sound["end_error_samples"] == 0,
          "presentation or media drift")
    return media["probe_sha256"]


def check_spans(track, spans, frames):
    edges = sorted({0, frames} | {int(z[t]) for z in track for t in ("first", "end")})
    check(len(spans) == len(edges)-1 and edges[0] == 0 and edges[-1] == frames, "edited coverage")
    for a, b, span in zip(edges[:-1], edges[1:], spans, strict=True):
        ids = [z["page"] for z in track if int(z["first"]) <= a < int(z["end"])]
        check((int(span["first"]), int(span["end"]), int(span["frames"]), span["pages"]) ==
              (a, b, b-a, "|".join(ids)), "subtitle page set")
        check(not int(span["max_residual"]) and bool(int(span["min_seen"])) == bool(ids),
              "residual or missing text")


def absent(row, pages):
    """Return whether other captions coexist. Include fractional samples at both boundaries."""
    a, b = int(row["first_sample"]), int(row["stop_sample"])
    check(0 <= a < b, "empty voice window")
    others = []
    for z in pages:
        if int(z["first"])*1600 < b and int(z["end"])*1600 > a:
            check(z["ordinal"] != row["ordinal"], "own caption unexpectedly present")
            others.append(z["page"])
    return "|".join(others)


def build(root):
    pins = {}
    files, pages = audio.binding(root, pins, "FILES.csv", "PAGES.csv")
    windows, = geo.readback(root, pins, audio.OUT, V548, ["WINDOWS.csv"])
    tracks, spans = geo.readback(root, pins, links.dwell.burns.OUT, links.dwell.V481,
                                 ["TRACKS.csv", "SPANS.csv"])
    watch, = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["SUMMARY.json"])
    folder = Path(watch["delivery"])
    name = "02_全部64个版本.csv"
    manifest = geo.pinned(pins, folder/name, watch["index_sha256"][name])
    verified, missing = [], []
    for k in links.GROUPS:
        def group(table):
            return [z for z in table if z["group"] == str(k)]
        current = group(files)
        receipts = geo.keyed(group(tracks), "edition")
        track = group(pages)
        n, = {int(z["frames"]) for z in current}
        check(len({z["aac"] for z in current}) == 1 and len({z["none_y"] for z in receipts.values()}) == 1,
              "mixed editions")
        for lang in links.dwell.LANG:
            proof = [s for s in group(spans) if s["edition"] == lang]
            check_spans(track, proof, n)
            check(sum(int(z["weak"]) for z in proof) == int(receipts[lang]["weak"]), "weak count")
        for m in current:
            lang = m["edition"]
            band = receipts["ja"]["none_y"] if lang == "none" else receipts[lang]["actual_y"]
            title, = [z for z in manifest if int(z["组号"]) == k and z["SHA256"] == m["sha256"]]
            path = Path(title["交付路径"])
            check(path.is_relative_to(folder) and path.samefile(m["path"]) and title["方式"] == "hardlink"
                  and title["版本"] == {"none": "NONE", "ja": "JP", "zh": "ZH"}[lang], "wrong entry")
            geo.history.link(pins, path, m["sha256"])
            meta = verify_streams(path, n, band, m["aac"])
            verified.append(dict(group=k, edition=lang, delivery=str(path), sha256=m["sha256"], aac=m["aac"],
                                 subtitle_band=band, frames=n, probe_sha256=meta, human_approved=False))
        for z in group(windows):
            missing.append(dict(group=k, event=z["event"], request=z["request"], page=z["page"],
                                ordinal=z["ordinal"], region=z["kind"], other_pages=absent(z, track),
                                start=z["first_sample"], stop=z["stop_sample"],
                                active=int(z["active"]), strong=int(z["strong"])))
    check(len(verified) == 45 and sum(z["frames"] for z in verified) == 249771 and len(missing) == 104,
          "movie coverage")
    summary = dict(groups=15, files=len(verified), frames=249771, bilingual_pages=len(pages),
                   distinct_aac=len({z["aac"] for z in verified}),
                   other_caption=dict(Counter(z["region"] for z in missing if z["other_pages"])),
                   active_with_other_page=sum(bool(z["other_pages"]) and z["active"] > 0 for z in missing),
                   weak=sum(int(z["weak"]) for z in tracks if int(z["group"]) in links.GROUPS),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Current 45 hardlinks, file hashes, packets, luma bands and pinned v481 page intervals. "
                         "Another caption is not coverage of an earlier voice. No word-level claim.")
    return stages.policy.outputs(summary, pins, FILES=verified, WINDOWS=missing)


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
