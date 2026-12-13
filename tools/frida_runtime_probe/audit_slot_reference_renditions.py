"""Compare only the two local reference editions per clip. Never follow playback URLs."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_slot_hd_cut_coverage as grid
from . import build_ac5101_draw_review as draw
from .audit_final_media_history import check, sha

history = grid.history
OUT = "slot_reference_renditions_v433_20261214"
V432 = "FCA5348302F7C6E9914F5659B1D0FE99F09D59F8917FFAF3B65B7EE13378D420"
PLAY = "059937ED8D0D124FF4C6843D7A2BC6CFB473F7A4B97CA8E2300EDE82646B2C0E"
SPEC = {
    "BV1bfVJ6rEuJ": ("我炒锅都抡冒烟了", 2248, "38742329913",
        "28A3ACB1EF96C4D5B5270A7BC18C891D187084A12CC6DAF6ACCA4E647012278B",
        "028D50846C1F64B427B955C8F9B24F4381A461A409FEE3ADEB55090DCA9EB3FA",
        "D53A636F4BAE759DFC7534AE2C8F401490A9AD39860A4D5F4392F8F7B0D0166C",
        "B5275F156D64692F6DB703FF244DC91A9C6AA46D87359637D098797826384BA9"),
    "BV151VJ6nEDB": ("鹤乃闪送", 3187, "38744689184",
        "420F45419438D7F30CFF8CBBEACBD0093A360DFBC91309772A632D16761D484C",
        "92EBE16F010AB45C054D32E62B61DAB7B369BB3AC11644E85C76BCDB8DEEDB8C",
        "1797856F70966574AF104541B3250F1E629BBDE729D367E797093FB10D18BF09",
        "E1C6C8AF20D66D5FDE1F3E63F4CAF421239FD81317C8C4C0D57D6E956FD4F4A5"),
}
LOCAL = ["-protocol_whitelist", "file", "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2"]


def ladder(rows):
    # Explicitly select non-sensitive columns only. A historical response is not an online catalogue.
    rows = sorted((v["id"], v["width"], v["height"], v["codecs"].split(".")[0]) for v in rows)
    check(len(rows) == 4 and [(i, w, h) for i, w, h, _ in rows] ==
          [(16, 640, 326)]*2 + [(32, 854, 434)]*2 and
          all(a[3] == "avc1" and b[3] in ("hvc1", "hev1") for a, b in (rows[:2], rows[2:])),
          "unexpected rendition; review separately")
    return rows


def output(cmd):
    p = subprocess.run(cmd, capture_output=True, timeout=120, check=True)
    check(not p.stderr, "decoder reported an error")
    return p.stdout


def packets(path):
    q = json.loads(output(["ffprobe", "-v", "error", *LOCAL, "-select_streams", "v", "-show_entries",
        "stream=codec_name,time_base,width,height:packet=pts,data_hash", "-show_data_hash", "sha256",
        "-of", "json", str(path)]))
    stream, = q["streams"]
    return stream, [(x["pts"], x["data_hash"]) for x in q["packets"]]


def same_mux(movie, fragment, size, n):
    stream, data = movie
    check(movie == fragment and len(data) == n and stream["codec_name"] == "h264" and
          stream["time_base"] == "1/16000" and (stream["width"], stream["height"]) == size,
          "video packets, order, clock or raster changed")
    pts = sorted(t for t, _ in data)
    check(len(set(pts)) == n and pts[0] == 0 and all(isinstance(t, int) and v.startswith("SHA256:") and
          len(v) == 71 and len(bytes.fromhex(v[7:])) == 32 for t, v in data), "bad presentation clock or hash")
    return pts


def luma(path, n):
    # Compare in presentation order *after* verifying original timestamps. The raw pipe has no time axis.
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", *LOCAL, "-noautorotate", "-i", str(path),
           "-map", "0:v:0", "-vf", "extractplanes=y,scale=196:100:flags=area,settb=1/30,setpts=N",
           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-frames:v", str(n+1),
           "-enc_time_base", "1:30", "-f", "rawvideo", "-"]
    return np.frombuffer(output(cmd), np.uint8).reshape(n, 19600)


def compare(pts, other, a, b):
    check(pts == other and a.shape == b.shape and len(a) == len(pts) > 2 and a.ndim == 2,
          "different timelines")
    check(a.dtype == b.dtype == np.uint8 and a.shape[1] > 0, "invalid luma")
    dif = np.diff(pts)
    check(np.count_nonzero(dif == 266) == 1 and np.isin(dif, [266, 533, 534]).all(), "timing drift")
    i = int(np.flatnonzero(dif == 266)[0])
    delta = np.concatenate([np.abs(x.astype(np.int16)-y).mean(axis=1)
                            for x, y in zip(np.array_split(a, 24), np.array_split(b, 24), strict=True)])
    return dict(frames=len(a), pts_sha256=sha(np.array(pts, "<i8")), time_base="1/16000",
                short_tick_after_frame=i, short_interval_pts=pts[i:i+2],
                mean_luma_abs=round(float(delta.mean()), 6), worst_luma_abs=round(float(delta.max()), 6),
                worst_frame=int(delta.argmax()), confirmed_hd=False, replacement_approved=False,
                note="Luma reduced to 196x100 only for comparison; no assertion of identical content or detail.")


def bind(pins, path, digest):
    check(not path.is_symlink() and path.is_file() and path.resolve(strict=True) == path, "wrong input path")
    history.link(pins, path, digest)


def reference(root, pins, key, options):
    title, count, cid, *digests = SPEC[key]
    rows = ladder(options)
    inputs = [(root/"references", key+"_reference.mp4", key+"_video.m4s", (854, 434)),
              (root/"reference_bilibili", f"{key}__{title}_reference.mp4", f"{key}__{cid}-1-30016.m4s", (640, 326))]
    times, movies = [], []
    for j, (folder, name, fragment, size) in enumerate(inputs):
        path, raw = folder/name, folder/fragment
        bind(pins, path, digests[2*j])
        bind(pins, raw, digests[2*j+1])
        times.append(same_mux(packets(path), packets(raw), size, count))
        movies.append(path)
    q = compare(*times, *(luma(p, count) for p in movies))
    check(q["worst_luma_abs"] < 3.5, "reference pair requires picture review")
    return dict(**q, title=title, stored_formats=rows, video_packets_verified=count*2)


def draw_check(root, pins):
    proof, marks = grid.anchor.geo.readback(root, pins, draw.OUT, V432,
                                           ["PRODUCTION_VERIFICATION.json", "CHAPTERS.csv"])
    media, = proof["media"]
    path = root/draw.OUT/draw.FILE
    check(str(path) == media["path"] and not proof["approved"], "unexpected source")
    q = grid.analyze(root, path, media["sha256"], pins)
    main, _ = grid.loc.baseline(root, pins)
    check(len(marks) == 10 and not q["native_hd_verified"] and not q["replacement_approved"], "bad review")
    for line, mark, ref in zip(q["results"], marks, main, strict=True):
        x, start = line["check"], int(mark["transformation_start"])
        check(line["event"] == mark["transformation"] == ref["event"] and x and x["status"] == grid.ALIGNED
              and x["first_candidate_frame"] == start and x["candidate_end_exclusive"] ==
              start+int(ref["main_frames"]), "wrong transformation span")
    return q


def build(root):
    pins = {}
    f = root/"references"/"bilibili_playinfo.json"
    bind(pins, f, PLAY)
    stored = json.loads(f.read_text(encoding="utf-8-sig"))
    check(stored.keys() == SPEC.keys(), "changed clip list")
    saved = {k: reference(root, pins, k, stored[k]["video"]) for k in SPEC}
    review = draw_check(root, pins)
    meta = dict(reference_clips=len(saved), reference_files=2*len(saved), reference_hd_or_better=0,
                reference_frames=sum(v["frames"] for v in saved.values()), video_packets_verified=sum(
                    v["video_packets_verified"] for v in saved.values()), transformation_ticks=sum(
                    x["check"]["ticks"] for x in review["results"]), external_hd_verified=0, media_writes=0,
                scope="Only local archived renditions and a known 416 control. No upstream availability claim.")
    check(meta["transformation_ticks"] == 6381 and meta["reference_frames"] == 5435, "incomplete scope")
    out = {k+".json": history.json_bytes(v) for k, v in [
        ("SUMMARY", meta), ("REFERENCES", saved), ("DRAW_CONTROL", review), ("INPUTS", pins)]}
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())).encode()
    return out


def run(root, mode):
    target = root/OUT
    data = build(root)
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="local_ref_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            history.save(stage, data)
            check(not target.exists() and not target.is_symlink(), "report collision")
            stage.rename(target)
    if mode != "preflight":
        check(not target.is_symlink() and target.resolve(strict=True).parent == root and
              set(target.iterdir()) == {target/k for k in data} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == v for k, v in data.items()),
              "output drift")
    print(data["SUMMARY.json"].decode(), sha(data["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
