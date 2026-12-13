"""Slot-to-edition comparison anchors only, not evidence of a higher resolution master."""
import argparse
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac5101_card_dispatch as card
from . import build_ac5101_transformation_collection as collection
from .audit_final_media_history import check, sha

geo, history, audit = card.geo, card.history, card.audit
V421 = "A8AFEC40110680E452944BF562A403355D86B7D7085EFFAFD32903EB6CFD53C5"
V422 = "C00F81CCC96D4AFA6FC8334E5AC42ACDFF7DEDD1E04381E4D2584B38C0EA8E4F"
OUT = "slot_hd_comparison_v425_20261213"
W, H = 416, 232


def bind_movie(x, member):
    check((x["name"], x["identity"], x["raw_sha256"], x["frames"], x["frames"], "416", "232") ==
          (member["name"], member["package"]+":"+member["index"], member["raw_sha256"],
           member["color_packets"], member["alpha_packets"], member["width"], member["height"])
          and x["opaque"] == x["frames"], "edition differs from surveyed stream")


def timing(x, mark, lead, loop, start):
    """Do not count the Slot-only editorial repeats as part of the comparison clip."""
    main, period = int(lead["frames"]), int(loop["frames"])
    extra = int(mark["editorial_tail"])
    check(x["name"] == lead["name"] and loop["name"] == lead["name"]+"_lp" and
          mark["event"] == x["event"] and mark["request"] == x["request"] and
          main > 0 and period in (30, 90) and extra >= 0 and
          (main, period, main+period, extra) == tuple(int(x[k]) for k in ("loop", "period", "cut_frames", "editorial_tail"))
          and (start, start+main, start+main+period, start+main+period+extra) ==
          tuple(int(mark[k]) for k in ("start_frame", "loop_start", "first_pass_end", "end_frame_exclusive")),
          "chapter mismatch")
    return dict(event=x["event"], title=mark["title"], ja=mark["ja"], main=lead["identity"],
                native="416x232", fps="30/1", main_frames=main, main_seconds=round(main/30, 6),
                review_start=start, review_end_exclusive=start+main, lp=loop["identity"], lp_frames=period,
                editorial_frames=extra, raw_sha256=lead["raw_sha256"], decoded_sha256=lead["yuv_sha256"],
                same_cut_verified=False, native_hd_verified=False)


def gradient(y):
    """Unsigned, relative brightness code on the inner 384x208, not an image quality metric."""
    check(y.shape == (H, W) and y.dtype == np.uint8, "unexpected luma grid")
    mean = y[12:-12, 16:-16].reshape(13, 16, 24, 16).sum(axis=(1, 3), dtype=np.int32)
    edges = np.concatenate((np.diff(mean, axis=1).ravel(), np.diff(mean, axis=0).ravel()))
    # Only robust slopes: two bits per edge for increasing/decreasing; flat is 00.
    return np.packbits(np.column_stack((edges >= 4*256, edges <= -4*256)).ravel())


def locate(yuv):
    """One well-contrasted frame per fifth; use source ordinals, no frame-rate conversion."""
    n = len(yuv)
    check(n >= 5 and yuv.shape == (n, H*W*3//2), "wrong source dimensions")
    y = yuv[:, :H*W].reshape(n, H, W)
    out = []
    for i in range(5):
        a, b = n*i//5, n*(i+1)//5
        # Sparse contrast estimates select potential anchors only; no visual acceptance by hash.
        contrast = y[a:b, 12:-12:8, 16:-16:8].var(axis=(1, 2))
        j = a+int(contrast.argmax())
        check(contrast.max() > 0, "blank comparison interval")
        out.append((j, gradient(y[j])))
    return out


def bind_edition(path, pins, edition, marks):
    check(Path(edition["path"]) == path and edition["audio_profile"] == "no_bgm" and
          edition["human_status"] == collection.HUMAN and edition["publish_status"] == collection.STOP
          and not path.is_symlink() and path.stat().st_size == int(edition["bytes"]), "incorrect edition")
    history.link(pins, path, edition["sha256"])
    chapters = [dict(x, start_frame=int(x["start_frame"]), end_frame_exclusive=int(x["end_frame_exclusive"]))
                for x in marks]
    collection.bookmarks(path, chapters)


def review_anchors(path, anchors):
    # One decode. Output only the selected Y planes to the pipe. No snapshots or media files.
    selection = "+".join(f"eq(n\\,{a['review_frame']})" for a in anchors)
    cmd = [*card.cz.old.FF, "-xerror", "-i", str(path), "-map", "0:v:0", "-vf", "select="+selection+",extractplanes=y",
           "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    data = subprocess.check_output(cmd, timeout=90)
    check(len(data) == len(anchors)*H*W, "dropped comparison frame")
    for row, y in zip(anchors, np.frombuffer(data, np.uint8).reshape(-1, H, W), strict=True):
        row["control_code"] = gradient(y).tobytes().hex()
    distances = []
    for a in anchors:
        code = int(a["control_code"], 16)
        d = (code ^ int(a["source_code"], 16)).bit_count()
        other = min((code ^ int(b["source_code"], 16)).bit_count()
                    for b in anchors if b["event"] != a["event"])
        a.update(control_bits_changed=d, nearest_other_event_bits=other)
        check(d < other, "ambiguous among source anchors")
        distances.append(d)
    return distances


def examine(root):
    pins = {}
    movies, rows = geo.readback(root, pins, card.base.OUT, card.V420, ["MOVIES.csv", "CHAPTERS.csv"])
    manifest, members = geo.readback(root, pins, card.hd.OUT, V421, ["SUMMARY.json", "MEMBERS.csv"])
    marks, editions = geo.readback(root, pins, collection.OUT, V422, ["CHAPTERS.csv", "EDITIONS.csv"])
    check(len(members) == manifest["members"] == 7801 and manifest["hd720_or_higher"] == 0
          and len(movies) == 21 and len(marks) == len(rows) == 10, "incorrect local scope")
    index = {x["package"]+":"+x["index"]: x for x in members}
    check(len(index) == len(members), "duplicate archive index")
    for x in movies:
        bind_movie(x, index[x["identity"]])
    edition, = editions
    path = root/collection.OUT/collection.FILE
    bind_edition(path, pins, edition, marks)
    _, db, packs = audit.sources(root, pins)
    source = geo.keyed(movies, "name")
    source.pop(card.base.BG)
    table, anchors = [], []
    cursor = 0
    for x, mark in zip(rows, marks, strict=True):
        main, loop = source.pop(x["name"]), source.pop(x["name"]+"_lp")
        q = timing(x, mark, main, loop, cursor)
        profile = db[q["main"]]
        check(profile["raw_sha256"] == q["raw_sha256"], "wrong main source")
        yuv, _, opaque, _ = audit.original(profile, packs)
        check(sha(yuv) == q["decoded_sha256"] and len(yuv) == opaque == q["main_frames"], "source decode changed")
        for i, (j, signature) in enumerate(locate(yuv), 1):
            anchors.append(dict(event=x["event"], title=mark["title"], source=q["main"], fifth=i,
                                local_frame=j, review_frame=cursor+j, yuv_sha256=sha(yuv[j]),
                                source_code=signature.tobytes().hex()))
        del yuv
        table.append(q)
        cursor = int(mark["end_frame_exclusive"])
    check(not source and cursor == card.base.N and len(anchors) == 50 and
          [sum(x[k] for x in table) for k in ("main_frames", "lp_frames", "editorial_frames")]
          == [6381, 360, 193], "lost or double-counted source")
    distances = review_anchors(path, anchors)
    summary = dict(scope="ac5101 transformations only; references for other versions, NOT replacements",
                   inventory_members=len(members), inventory_hd720=0, main_frames=6381, lp_frames=360,
                   editorial_frames=193, review_frames=cursor, chapters=len(table), anchors=len(anchors),
                   v422_control_max_bit_changes=max(distances),
                   v422_control_min_margin=min(x["nearest_other_event_bits"]-x["control_bits_changed"] for x in anchors),
                   external_candidates_checked=0, native_hd_verified=0, media_changes=0, approved=False)
    return card.cz.br.speech.previous.policy.outputs(summary, pins, MAIN=table, ANCHORS=anchors)


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
