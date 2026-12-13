"""Verify actual encoded dimensions in the two local Slot CRI archives, not resized player output."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from . import audit_native416_story_ordinals as audit
from . import audit_native416_scene_clocks as sc
from .audit_final_media_history import check, sha

history, geo = audit.history, audit.geo
OUT = "slot_native_resolution_v421_20261213"
CAT = "native416_static_source_universe_v219r5_20260824/ALL_COMPILED_CRI_MEDIA_PROBES.csv"
PLANES = (b"@SFV", b"@ALP")
SEQUENCE = b"\x00\x00\x01\xb3"


def streams(raw):
    packets, tracks = Counter(), defaultdict(bytearray)
    cursor = 0
    while cursor < len(raw):
        head = raw[cursor:cursor+32]
        tag = head[:4]
        check(len(head) == 32 and (tag == b"CRID" if not cursor else tag in (*PLANES, b"@SFA")),
              "unknown USM channel")
        end = cursor+8+int.from_bytes(head[4:8], "big")
        start = cursor+8+head[9]
        stop = end-int.from_bytes(head[10:12], "big")
        check(cursor+32 <= start <= stop <= end <= len(raw), "invalid extent")
        if tag in PLANES and head[15] == 0:
            check(head[12] == 0 and start < stop, "additional stream or empty packet")
            packets[tag] += 1
            tracks[tag].extend(raw[start:stop])
        cursor = end
    check(set(tracks) == set(PLANES), "missing video or alpha")
    return tracks, packets


def dimensions(data):
    check(data.startswith(SEQUENCE), "non-MPEG header")
    sizes = set()
    total, pos = 0, 0
    while True:
        k = data.find(SEQUENCE, pos)
        if k < 0:
            break
        check(k+8 <= len(data), "short sequence header")
        packed = int.from_bytes(data[k+4:k+7], "big")
        w, h = packed >> 12, packed & 4095
        check(w > 0 and h > 0, "empty picture")
        sizes.add((w, h))
        total += 1
        pos = k+8
    check(len(sizes) == 1 and total > 0, "in-stream resolution switch")
    # MPEG-2 sequence extension can carry two additional high bits per dimension.
    k = data.find(b"\x00\x00\x01\xb5")
    while k >= 0:
        check(k+5 <= len(data) and (data[k+4] >> 4) != 1, "unverified sequence extension")
        k = data.find(b"\x00\x00\x01\xb5", k+4)
    return (*next(iter(sizes)), total)


def entry(row, raw):
    channels, counts = streams(raw)
    w, h, color = dimensions(channels[PLANES[0]])
    aw, ah, alpha = dimensions(channels[PLANES[1]])
    check((w, h) == (aw, ah) == (int(row["width"]), int(row["height"])) and
          row["media_open_status"] == "PASS", "probe disagrees with encoded data")
    return dict(package=row["package"], index=row["package_index"], name=row["official_name"], group=row["group"],
                width=w, height=h, color_headers=color, alpha_headers=alpha, color_packets=counts[PLANES[0]],
                alpha_packets=counts[PLANES[1]], raw_sha256=sha(raw))


def examine(root):
    pins = {}
    cat = geo.pinned(pins, root/CAT, sc.CATALOG)
    packs = geo.duo.overlay.containers(pins)
    check(len(geo.keyed(cat, "official_name")) == 7801 and set(packs) == {"main", "patch"}, "missing pack")
    rows = []
    for k, n in (("main", 5202), ("patch", 2599)):
        path, offsets = packs[k]
        segment = sorted([x for x in cat if x["package"] == k], key=lambda x: int(x["package_index"]))
        check([int(x["package_index"]) for x in segment] == list(range(n)) and len(offsets) == n+1 and
              offsets[0] == 0 and offsets[-1] == path.stat().st_size, "incomplete index")
        digest = sha256()
        with path.open("rb") as stream:
            for i, row in enumerate(segment):
                a, b = offsets[i:i+2]
                check(stream.tell() == a < b, "non-contiguous archive")
                packet = stream.read(b-a)
                check(len(packet) == b-a, "short read")
                digest.update(packet)
                rows.append(entry(row, packet))
            check(not stream.read(1), "unexamined trailing bytes")
        pins[str(path)] = digest.hexdigest().upper()
    counts = Counter((x["width"], x["height"]) for x in rows)
    distribution = [dict(width=w, height=h, count=num) for (w,h), num in counts.most_common()]
    summary = dict(scope="Local main and patch CRI only. No statement on other releases or external masters.",
                   members=len(rows), distinct_files=len({x["raw_sha256"] for x in rows}),
                   color_headers=sum(x["color_headers"] for x in rows), alpha_headers=sum(x["alpha_headers"] for x in rows),
                   resolutions=len(counts), max_width=max(w for w,h in counts), max_height=max(h for w,h in counts),
                   frames_416_assets=counts[416, 232], hd720_or_higher=sum(n for (w,h), n in counts.items()
                       if max(w,h) >= 1280 and min(w,h) >= 720), fhd_or_higher=sum(n for (w,h), n in counts.items()
                       if max(w,h) >= 1920 and min(w,h) >= 1080))
    return audit.legacy.br.speech.previous.policy.outputs(summary, pins, DISTRIBUTION=distribution, MEMBERS=rows)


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
