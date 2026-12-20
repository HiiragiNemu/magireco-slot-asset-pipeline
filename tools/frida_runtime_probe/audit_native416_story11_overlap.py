"""Prove packet and picture overlap of the two unassigned AT story11 sources; never infer a route."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_collection_layers as linked
from . import audit_native416_pending_mana_audio as mana
from .audit_final_media_history import check, sha

geo, fam, audit = linked.geo, linked.fam, linked.audit
OUT = "native416_story11_overlap_v585_20261216"
BINDINGS = "native416_source_bindings_v308_20261212"
V308 = "A600596FF06D9633FDBC2C2D378A69D32864233DDD159AF6F80A5B622A47BF72"
CATALOG = "BAE8822BA3B4E9D3B7214FAF1C21E2403CB9FAE32F3644B26FC3DB251084C37E"
V500 = "D4B35492C9E264A7CBD4F663AC04F48AF2C5F77D8DADC6C6CFBA6DF8885B6753"
FAMILY = "ac7111"
KEYS = ("patch:1267", "patch:1268")
SEQ, GOP, PIC, END = (b"\x00\x00\x01"+bytes([v]) for v in (179, 184, 0, 183))


def presentation(stream, frames):
    """Only these closed, single-GOP sequences. Reorder B pictures by temporal_reference."""
    check(stream.startswith(SEQ) and stream.endswith(END) and stream.count(END) == 1, "sequence extent")
    pictures = []
    for group, block in enumerate(stream[:-4].split(SEQ)[1:]):
        check(block.count(GOP) == 1 and PIC not in block.split(GOP)[0], "GOP structure")
        payload = block.split(GOP)[1]
        check(len(payload) >= 4 and payload[3] & 96 == 64 and payload[4:].startswith(PIC),
              "open or broken GOP")
        group_rows = {}
        for coded, part in enumerate(payload[4:].split(PIC)[1:]):
            check(len(part) >= 4, "truncated picture")
            ref = int.from_bytes(part[:2], "big") >> 6
            kind = (part[1] >> 3) & 7
            check(ref not in group_rows and (kind in (2, 3) if coded else (kind, ref) == (1, 0)),
                  "picture order")
            group_rows[ref] = (group, coded, ref, " IPB"[kind], sha(PIC+part))
        check(group_rows and set(group_rows) == set(range(len(group_rows))), "temporal reference gap")
        pictures.extend(group_rows[i] for i in range(len(group_rows)))
    check(len(pictures) == frames, "coded frame count")
    return pictures


def closest_two(short, long, block=96):
    """Exact YUV sum of absolute differences. Blockwise triangle bounds never prune ties."""
    check(short.dtype == long.dtype == np.uint8 and short.ndim == long.ndim == 2 and
          0 < len(short) < len(long) and 0 < short.shape[1] == long.shape[1] and
          0 < block <= 8192 and short.shape[1] % block == 0, "window shape")
    def sums(x):
        return x.reshape(len(x), -1, block).sum(2, dtype=np.int32)
    a, b = sums(short), sums(long)
    n = len(short)
    bounds = [(int(np.abs(a-b[i:i+n]).sum(dtype=np.int64)), i) for i in range(len(b)-n+1)]
    best, evaluated = [], 0
    ref = short.astype(np.int16)
    for lower, i in sorted(bounds):
        if len(best) == 2 and lower > best[1][0]:
            break
        exact = int(np.abs(ref-long[i:i+n]).sum(dtype=np.int64))
        check(exact >= lower, "bad lower bound")
        evaluated += 1
        best = sorted(best+[(exact, i)])[:2]
    return best, evaluated


def read_source(row, file, sound, packs, pins):
    n = int(row["frames"])
    package = row["identity"].split(":")[0]
    archive, idx = packs[package]
    check(str(archive) == file["container"] and file["refs"] == "0" and not file["events"] and
          all(row[k] == file[k] for k in row.keys() & file.keys()), "source manifest mismatch")
    with archive.open("rb") as f:
        blob = audit.src.silent.raw(f, idx, package, row)
    yuv, pairs, opaque, sfa = audit.src.fidelity.patch.decode_pair(blob, n)
    streams, count = audit.src.fidelity.patch.cz.old.elementary(blob, n)
    check(opaque == n and mana.packets(blob, n) == sfa == count == int(file["sfa_packets"]),
          "unexpected alpha or audio")
    pictures = presentation(bytes(streams[b"@SFV"]), n)
    path = Path(row["path"])
    geo.history.link(pins, path, row["mp4_sha256"])
    extra = mana.mp4(path.read_bytes(), n, True)
    audio = mana.measure((dict(row, frames=n), blob))
    check(extra == int(file["mdhd_excess_ticks_30fps"]) and audio["nonzero"] == 0 and
          {k: "" if v is None else str(v) for k, v in audio.items()} == sound, "embedded audio changed")
    old = audit.src.legacy.decode(path, n)
    losses = audit.src.lost(yuv, old, 0)
    quality = audit.src.fidelity.compare(yuv, old)
    check(quality["collapsed"] == len(losses) and not quality["ambiguous"], "proxy alignment changed")
    record = dict(file, distinct_pairs=len(set(pairs)), closed_gops=1+pictures[-1][0], opaque=opaque,
                  embedded_samples=audio["samples"], nonzero=audio["nonzero"], pcm_sha256=audio["pcm_sha256"],
                  converted_adjacent_equal_at=",".join(map(str, losses)), **quality)
    return yuv, pairs, pictures, record


def one(rows, key, value):
    hits = [z for z in rows if z[key] == value]
    check(len(hits) == 1, "missing or repeated "+value)
    return hits[0]


def build(root):
    pins = {}
    meta, orphan = geo.readback(root, pins, BINDINGS, V308, ["SUMMARY.json", "NO_DIRECT_EDGE.csv"])
    catalog = geo.pinned(pins, Path(meta["catalog"]), CATALOG)
    state, = geo.readback(root, pins, mana.matrix.OUT, mana.overlap.tail.V493, ["FAMILIES.csv"])
    files, audio = geo.readback(root, pins, mana.OUT, V500, ["SOURCES.csv", "AUDIO.csv"])
    scope, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FAMILY_SCOPE.csv"])
    events, = geo.readback(root, pins, linked.secondary.cmd.OUT, linked.secondary.prev.V454, ["EVENTS.csv"])
    layers, db, packs = audit.src.sources(root, pins)
    family = one(state, "family", FAMILY)
    review = one(scope, "family", FAMILY)
    check(review["status"] == family["state"] == "CLASSIFICATION_PENDING" and not review["path"] and
          family["owned"] == "2" and all(family[k] == "0" for k in ("events", "rows", "references")) and
          not any(z["family"] == FAMILY for z in events) and len(events) == 3969, "scope changed")
    raw = [z for z in catalog if z["group"] == FAMILY or "story11" in z["official_name"].lower()]
    check(len(catalog) == 7801 and len(raw) == 2 and len(orphan) == 79 and
          set(k for k, z in db.items() if z["owner"] == FAMILY) == set(KEYS), "source population changed")
    sources = []
    for key in KEYS:
        row = one(orphan, "identity", key)
        z = one(raw, "global_index", row["global_index"])
        check(db[key] == row and z["package"]+":"+z["package_index"] == key and
              z["official_name"] == row["name"] and z["durable_media_path"] == row["path"] and
              (z["width"], z["height"], z["frame_rate"], z["frame_count"]) == ("416", "232", "30/1", row["frames"])
              and row["hosts"] == "[]" and row["declared_by"] == "[]" and not row["selected_event"],
              "unexpected owner or mapping")
        sources.append(read_source(row, one(files, "identity", key), one(audio, "identity", key), packs, pins))
    (loop, a, p, left), (shot, b, q, right) = sources
    ((error, offset), (second, other)), count = closest_two(loop, shot)
    check((len(loop), len(shot), offset) == (60, 1390, 1330) and error < second, "non-unique placement")
    comparisons = []
    for i, x in enumerate(loop):
        j = i+offset
        diff = np.abs(x.astype(np.int16)-shot[j])
        check((p[i][-1] == q[j][-1]) == (a[i] == b[j]) == (not diff.any()), "picture evidence disagrees")
        comparisons.append(dict(loop=i, shot=j, loop_gop=p[i][0], shot_gop=q[j][0],
                                loop_coded=p[i][1], shot_coded=q[j][1], loop_ref=p[i][2], shot_ref=q[j][2],
                                loop_type=p[i][3], shot_type=q[j][3], loop_coded_sha256=p[i][-1],
                                shot_coded_sha256=q[j][-1], loop_pair=a[i], shot_pair=b[j], exact=a[i] == b[j],
                                appears_elsewhere_in_shot=a[i] in b[:j] or a[i] in b[j+1:],
                                sum_abs=int(diff.sum()), peak=int(diff.max())))
    differing = [z["loop"] for z in comparisons if not z["exact"]]
    check(differing == [*range(13), 15, 30] and sum(z["sum_abs"] for z in comparisons) == error and
          (len(set(a)), len(set(b)), len(set(a) & set(b))) == (57, 1384, 43), "tail identity changed")
    summary = dict(family=FAMILY, status=review["status"], source_frames=[len(a), len(b)],
                   windows=len(b)-len(a)+1, exhaustive_evaluations=count, offset=offset, runner_up=other,
                   yuv_samples=loop.size, sum_abs=error, second_sum_abs=second, mae=round(error/loop.size, 9),
                   second_mae=round(second/loop.size, 9), identical_coded_and_decoded=len(a)-len(differing),
                   differing=differing, shared_distinct=len(set(a) & set(b)), union_distinct=len(set(a+b)),
                   distinct_loop_only=len(set(a)-set(b)), native_schedule_known=False, append_loop=False,
                   discard_loop=False, render_allowed=False, human_approved=False, upload=False, media_changed=False,
                   scope="Unique closest placement is not a play order. Retain both sources, no implied route or sound.")
    return fam.stages.policy.outputs(summary, pins, SOURCES=[left, right], PICTURES=comparisons)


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
