"""Measure ac0404 frame identities, picture deltas and reuse against the two earlier PREMIA edits."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac0404_parent_intervals as parent
from .audit_final_media_history import check, sha

fam, geo = parent.fam, parent.geo
food = parent.rumor.food
OUT = "ac0404_picture_evidence_v467_20261216"
V466 = "BAC1CE38BA3BE56BCABE5AB980E6172502A55CD202D6FFDC907EEC6B5AF4E2DF"
V434 = "E62D60694F41A30F7AC3EF702EB874F141A1204D7BFA5FC524D1E75A2166E3DE"
PRIOR = {
    "ac0908": (food.OUT, "D55EA54B001FF62BF238CD59FC307BFC9F933E41FBAE83CFF4563F74437645BD"),
    "ac0914": ("native416_ac0914_rumor_review_v435_20261214",
               "2AAA26842150FD0443E678F1B1898B3F961567D76A64AB1AC6DDD893506016C4"),
}
EFFECT = ("patch:1805", "patch:1806")
LAST = "ac0404_015"


def earlier(root, pins, spans):
    scope, editions = geo.readback(root, pins, "native416_draw_inventory_v451_20261215", parent.prior.V451,
                                   ["FAMILY_SCOPE.csv", "GROUPS_BY_EDITION.csv"])
    ready = {x["family"] for x in scope if x["status"].startswith("FIRST_WATCH")}
    selected = {x["event"]: int(x["within_parent"]) for x in spans if x["event"].split("_")[0] in ready}
    check(len(ready) == 33 and selected == {"ac0908_016": 120, "ac0914_018": 91}, "new coverage")
    refs = {}
    for family, (d, digest) in PRIOR.items():
        doc = geo.pinned(pins, root/d/"PRODUCTION_VERIFICATION.json", digest)
        published = [x for x in editions if x["family"] == family]
        check(len(published) == 3 and all(x["status"] == "FIRST_WATCH" for x in published) and
              {(x["edition"], x["sha256"]) for x in published} == {(x["edition"], x["sha256"]) for x in doc["media"]},
              "revised prior editions")
        refs[family] = doc
    a = refs["ac0908"]
    b = refs["ac0914"]
    check(a["premia_layer_frames"] == [60, 120] and a["chapters"][12]["source_events"] == ["ac0908_016"] and
          a["chapters"][12]["frames"] == 180 and b["source_evidence"]["sha256"] == V434 and
          b["chapters"][-1]["event"] == "ac0914_018" and b["chapters"][-1]["frames"] == 200 and
          b["chapters"][-1]["silent_trim"] == 0, "legacy limit drift")
    layers, = geo.readback(root, pins, parent.rumor.OUT, V434, ["LAYERS.csv"])
    fx, = [z for z in layers if z["identity"] == EFFECT[1]]
    check(int(fx["shown_end"])-int(fx["first"]) == 91 and fx["skip"] == "False", "rumor effect drift")
    last, = [x for x in spans if x["event"] == LAST]
    check(last["within_parent"] == "200" and last["runtime_display_verified"] == "False", "last outcome drift")
    return max(selected.values())


def active(entries, role, n):
    """Expand ordered source ranges into one and only one sample per tick."""
    out = [None]*n
    for z in entries:
        if z["role"] != role:
            continue
        key = z["identity"]
        runs = json.loads(z["runs"])
        check(bool(key) == bool(runs) == (z["default_skip"] == "False")
              and sum(b-a for a, b, j in runs) == int(z["positions"]), "unexpected placeholder")
        for a, b, j in runs:
            check(0 <= a < b <= n and 0 <= j and j+b-a <= int(z["end"])-int(z["first"]), "source overrun")
            for t in range(a, b):
                check(out[t] is None, "two active plates")
                out[t] = key, j+t-a
    check(all(out), "gap in parent")
    return out


def check_silence(ref):
    n = int(ref["frames"])
    with Path(ref["pack"]).open("rb") as fp:
        fp.seek(int(ref["offset"]))
        data = fp.read(int(ref["size"]))
    check(sha(data) == ref["sha256"], "raw effect drift")
    packets, offset = [], 0
    while offset < len(data):
        h = data[offset:offset+32]
        end, pad = offset+8+int.from_bytes(h[4:8], "big"), int.from_bytes(h[10:12], "big")
        check(len(h) == 32 and h[9] == 24 and offset+32+pad <= end <= len(data), "packet bounds")
        if h[:4] == b"@SFA" and h[15] == 0:
            packets.append(data[offset+32:end-pad])
        offset = end
    raw = b"".join(packets)
    check(len(packets) == n+2 and raw[:12] == bytes.fromhex("8000011c031204020000bb80") and
          int.from_bytes(raw[12:16], "big") == n*1600, "embedded guide header")
    pcm = parent.prior.transcode(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "adx",
                                  "-i", "pipe:0", "-f", "s16le", "-"], raw)
    check(len(pcm) == n*1600*4 and not any(pcm), "nonzero embedded guide")
    return sha(raw)


def differences(rgb, front, alpha):
    """Compare default source-over and the exact reverse order (opaque body)."""
    check(rgb.shape == front.shape == (*alpha.shape, 3) and rgb.ndim == 3, "plane mismatch")
    normal = geo.duo.source_over(rgb, front, alpha)
    delta = np.abs(normal.astype(np.int16)-rgb)
    check(not delta[alpha == 0].any() and np.array_equal(normal[alpha == 255], front[alpha == 255]),
          "incorrect mask extremes")
    return dict(rgb_sha256=sha(normal), active=int((alpha > 0).sum()),
                changed=int(delta.any(axis=2).sum()), delta_sum=int(delta.sum()), max_delta=int(delta.max()))


def effect(packs, refs, body, overlay, bank, ceiling):
    check(len(body) == len(overlay) == 260 and ceiling == 120, "wrong final span")
    check(body == [("main:472", i) for i in range(103)]+[("main:473", i % 39) for i in range(157)] and
          overlay == [(EFFECT[0], i) for i in range(60)]+[(EFFECT[1], i) for i in range(200)], "wrong seam")
    screen, sounds, index = [], [], 0
    for key in EFFECT:
        ref = refs[key]
        pixels, mask, ids, info = food.trace.planes(packs, ref, ref["sha256"])
        check(info["sha_pairs"] == ref["sha_pairs"] and (info["width"], info["height"]) == (256, 144)
              and len(ids) == len(set(ids)) == int(ref["frames"]), "wrong effect source")
        sounds.append(dict(identity=key, sfa_sha256=check_silence(ref), samples=int(ref["frames"])*1600,
                           digital_zero=True, mix=False))
        raw = subprocess.check_output([*food.FF, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "256x144",
                                       "-i", "pipe:0", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                                      input=pixels.tobytes(), timeout=30)
        front = np.frombuffer(raw, np.uint8).reshape(len(ids), 144, 256, 3)
        mask = mask.reshape(len(ids), 144, 256)
        for i, identity in enumerate(ids):
            b, j = body[index]
            delta = differences(bank[b][j], geo.duo.canvas(front[i:i+1])[0], geo.duo.canvas(mask[i:i+1])[0])
            screen.append(dict(frame=index, body=b, body_frame=j, overlay=key, overlay_frame=i,
                               beyond_previous=key == EFFECT[1] and i >= ceiling, pair_sha256=sha(identity.encode()),
                               **delta))
            index += 1
    return screen, sounds


def repeated(left, right, a, b):
    """List maximal contiguous two-plane identities, allowing unequal local starts."""
    hits = []
    for shift in range(1-len(a), len(b)):
        start = None
        for i in range(max(0, -shift), min(len(a), len(b)-shift)+1):
            if i < len(a) and i+shift < len(b) and a[i] == b[i+shift]:
                if start is None:
                    start = i
            elif start is not None:
                if i-start >= 12:
                    hits.append(dict(left=left, right=right, first=start, other=start+shift, frames=i-start,
                                     pairs_sha256=sha("".join(a[start:i]).encode())))
                start = None
    return hits


def build(root):
    pins = {}
    cuts, layers, unplaced = geo.readback(root, pins, parent.OUT, V466, ["CUTS.csv", "LAYERS.csv", "UNPLACED.csv"])
    src, = geo.readback(root, pins, fam.OUT, parent.prior.V464, ["SOURCES.csv"])
    refs, spans = geo.readback(root, pins, food.trace.OUT, food.V406, ["SOURCES.csv", "PREMIA.csv"])
    ceiling = earlier(root, pins, spans)
    contract, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut" and
          contract["blend"]["gl_blend_func_separate"] == [770, 771, 1, 771], "mixing convention")
    packs = geo.duo.overlay.containers(pins)
    db = geo.pinned(pins, root/"native416_source_bindings_v308_20261212"/"ALL_SOURCES.csv", parent.sc.BINDINGS)
    db = geo.keyed([z for z in db if z["owner"] == fam.F], "identity")
    seq, bank, sources = {}, {}, []
    for z in src:
        key = z["identity"]
        if not z["event"] and key != unplaced[0]["canonical_identity"]:
            continue
        color, mask, ids, info = fam.base.decode_one(packs, db[key])
        check(int(mask.min()) == 255 and info["sha_pairs"] == z["frame_pairs"] and
              info["ignored_sfa_packets"] == int(z["sfa_packets"]), "body opacity or hash")
        seq[key] = ids
        sources.append(dict(identity=key, event=z["event"], frames=len(ids), opaque=True,
                            frame_pairs=info["sha_pairs"], used_in_parent=bool(z["event"])))
        if z["event"] == LAST:
            bank[key] = food.rev.convert(color, "yuv420p", "rgb24", (232, 416, 3))
    events, paths, duplicates = [], {}, []
    by = fam.sel.grouped(layers)
    for ch in cuts:
        e, n = ch["event"], int(ch["frames"])
        body = active(by[e], "BODY", n)
        ids = [seq[key][offset] for key, offset in body]
        paths[e] = ids
        events.append(dict(event=e, frames=n, body_sequence=sha("".join(ids).encode()),
                           distinct_body_frames=len(set(ids)), sources="|".join(dict.fromkeys(k for k, _ in body))))
    for i, a in enumerate(paths):
        for b in list(paths)[i+1:]:
            if set(paths[a]).intersection(paths[b]):
                duplicates.extend(repeated(a, b, paths[a], paths[b]))
    check(len(paths) == 16 and len(seq) == 31 and not set(seq[min(parent.LOOSE)]).intersection(
          set().union(*paths.values())), "uncovered source")
    frames, sounds = effect(packs, geo.keyed(refs, "identity"), active(by[LAST], "BODY", 260),
                            active(by[LAST], "OVERLAY", 260), bank, ceiling)
    last = [z for z in frames if z["beyond_previous"]]
    check(len(last) == 80 and min(z["changed"] for z in last) > 0 and
          len({z["rgb_sha256"] for z in frames}) == 260, "uncertain coverage")
    summary = dict(events=len(paths), opaque_sources=len(sources), body_sources=sum(z["used_in_parent"] for z in sources),
                   body_overlap_runs=len(duplicates), effect_frames=len(frames), extra_effect_frames=len(last),
                   different_composites=len({z["rgb_sha256"] for z in frames}),
                   extra_min_changed_pixels=min(z["changed"] for z in last),
                   extra_max_changed_pixels=max(z["changed"] for z in last), silent_effect_tracks=len(sounds),
                   scope="In-memory comparisons, default draw order, not observed GPU playback. Earlier coverage "
                         "is for two bound first-watch editions of this specific layer, not a universal absence.",
                   render_allowed=False, human_approved=False, upload=False)
    return fam.stages.policy.outputs(summary, pins, SOURCES=sources, EVENTS=events, SHARED_BODY=duplicates,
                                     EFFECT=frames, EXCLUDED_AUDIO=sounds)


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
