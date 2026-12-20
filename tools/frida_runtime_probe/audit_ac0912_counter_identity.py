"""Count distinct Uwanose source streams; decode in memory for quality checks only."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import shutil

import numpy as np

from . import audit_ac0912_counter_layers as layers
from . import audit_native416_source_bindings as src
from .audit_final_media_history import check, sha

geo, fam, stages, link = layers.geo, layers.fam, layers.stages, layers.link
OUT = "ac0912_counter_identity_v529_20261216"
V528 = "0E83E5C2964451F5A070E8D9884D623C772BB62DEADB2E612EB810E5EA4D4858"
PACKAGE_SET = "3FA2BABA64AA55BA0CCC73A5A22B4D76E99E71DEA0A3AB6DC64F24017B8B0A36"
AREA = 288*320


def validate_header(data):
    check(len(data) > 8 and data[:4] == b"\0\0\x01\xb3", "no video header")
    size = int.from_bytes(data[4:7], "big")
    check((size >> 12, size & 4095, data[7] & 15) == (288, 320, 5), "wrong coded dimensions or rate")


def audit_decode(streams):
    for track in (b"@SFV", b"@ALP"):
        validate_header(streams[track])
    color = src.decode(bytes(streams[b"@SFV"]), "yuv420p")
    alpha = src.decode(bytes(streams[b"@ALP"]), "gray")
    check(len(color) == AREA*180 and len(alpha) == AREA*120, "unexpected decoded length")
    mask = np.frombuffer(alpha, np.uint8).reshape((120, AREA))
    picture = np.frombuffer(color, np.uint8).reshape((120, AREA*3//2))
    check((mask.min(axis=1) < mask.max(axis=1)).all(), "flat alpha plane")
    keys = [sha(c)+sha(a) for c, a in zip(picture, mask, strict=True)]
    return dict(yuv420p_sha256=sha(color), alpha_y_sha256=sha(alpha),
                pair_sha256=sha(bytes.fromhex(sha(color)+sha(alpha))),
                frame_pairs=len(set(keys)), first=keys[0], last=keys[-1]), set(keys)


def catalog_names(movies, names, catalog):
    refs = defaultdict(list)
    for z in movies:
        refs[z["movie"]].append(z)
    check(len(catalog) == len(names) == 7801 and len(refs) == 24, "catalog size")
    result = {}
    for i, symbol in enumerate(layers.SYMBOLS):
        for j, suffix in enumerate(("", "_big", "_LP")):
            key = 1912+3*i+j
            name = layers.PREFIX+symbol+suffix
            check(name == names[5202+key], "native name mismatch")
            if j == 1:
                check(name not in refs, "alternate movie included")
                continue
            row = catalog[name]
            check((row["package"], int(row["package_index"]), int(row["global_index"])) ==
                  ("patch", key, 5202+key) and
                  (row["media_open_status"], row["width"], row["height"], row["frame_count"], row["frame_rate"])
                  == ("PASS", "288", "320", "120", "30/1"), "wrong source probe")
            uses = refs[name]
            check(len(uses) == len({z["host"] for z in uses}) == 4 and
                  {(z["symbol"], z["phase"]) for z in uses} == {(symbol, "LP" if j else "intro")},
                  "wrong phase or host reuse")
            result[key] = dict(movie=name, phase=uses[0]["phase"], symbol=symbol,
                               hosts="|".join(z["host"] for z in uses))
    return result


def build(root):
    pins = {}
    movies, = geo.readback(root, pins, layers.OUT, V528, ["MOVIES.csv"])
    binary = link.resources(root, pins)
    names, _ = src.media.extract_filename_table(binary)
    table = geo.pinned(pins, root/link.guide.rumor.card.hd.CAT, link.sc.CATALOG)
    work = catalog_names(movies, names, {z["official_name"]: z for z in table})
    plan = geo.pinned(pins, src.PLAN, src.PLAN_SHA)
    package = Path(plan["cri"]).parent.parent/"Unpacked_patch"/"cri2.bin"
    index = package.with_name("cri2_add.bin")
    geo.history.link(pins, index, src.PATCH_INDEX)
    offsets = src.media.cri.read_offsets(package, index)
    check(len(offsets) == 2600 and package.drive.upper() == "D:", "package bounds")
    geo.history.link(pins, Path(shutil.which("ffmpeg")).resolve(strict=True))
    # Bind the ordered list of actual slice digests, not an unrelated hash of the full multi-GB package.
    buffers = {}
    with package.open("rb") as f:
        for key in work:
            a, b = src.media.cri.slice_bounds(offsets, key)
            f.seek(a)
            data = f.read(b-a)
            check(len(data) == b-a, "truncated patch movie")
            buffers[key] = data
    check(sha(b"".join(bytes.fromhex(sha(data)) for data in buffers.values())) == PACKAGE_SET,
          "source set drift")
    records, unique, within = [], set(), {}
    for k, row in work.items():
        data = buffers[k]
        identity = src.fingerprint(data)
        decoded, pairs = audit_decode(src.elementary(data))
        unique.update(pairs)
        within[row["symbol"], row["phase"]] = pairs
        records.append(dict(package=str(package), package_index=k, offset=offsets[k], size=len(data),
                            **row, **identity, **decoded))
    for field in ("raw_sha256", "color_sha256", "alpha_sha256", "visual_sha256", "pair_sha256"):
        check(len({z[field] for z in records}) == 24, "duplicate "+field)
    pairs = []
    for symbol in layers.SYMBOLS:
        left, right = [z for z in records if z["symbol"] == symbol]
        pairs.append(dict(symbol=symbol, intro=left["movie"], loop=right["movie"],
                          same_pair=left["pair_sha256"] == right["pair_sha256"],
                          shared_frames=len(within[symbol, "intro"] & within[symbol, "LP"]),
                          same_seam_frame=left["last"] == right["first"],
                          same_loop_endpoints=right["first"] == right["last"]))
    summary = dict(source_set=PACKAGE_SET, references=len(movies), source_movies=len(records),
                   width=288, height=320, fps=30, frames_per_movie=120, decoded_frame_pairs=len(records)*120,
                   distinct_frame_pairs=len(unique), phases=dict(Counter(z["phase"] for z in records)),
                   scope="Exact paired color and alpha samples, not visual similarity. These are components, "
                         "not 24 independent scenes. No clipping, observed display, audio or loop count inferred.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, SOURCES=records, PHASES=pairs)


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
