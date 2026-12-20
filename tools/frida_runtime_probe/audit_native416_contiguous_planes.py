"""Audit every v604 source on both decoded planes. Local spans are not stand-alone films."""
import argparse
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_contiguous_plans as grid
from .audit_final_media_history import check, sha

geo, fam, stage = grid.geo, grid.fam, grid.stage
OUT = "native416_contiguous_planes_v606_20261217"
V604 = (grid.OUT, "A1771D3B42D8FBD29D201C56F69F5B5EA54EE1A36C3F96B438644E9DCEA58A05")


def coverage(mask):
    check(mask.dtype == np.uint8 and mask.ndim == 2 and mask.size, "alpha plane")
    low, high = mask.min(axis=1), mask.max(axis=1)
    visible = np.flatnonzero(high)
    return dict(opaque=int((low == 255).sum()), blank=int((high == 0).sum()),
                partial=int(((high > 0) & (low != 255)).sum()), first_visible=int(visible[0]) if visible.size else None,
                end_visible=int(visible[-1]+1) if visible.size else None,
                max_coverage=int(np.count_nonzero(mask, axis=1).max()))


def inspect(packs, row):
    _, alpha, pairs, info = stage.hold.bounds.prior.channels.planes(
        packs, dict(row, width=416, height=232), row["raw_sha256"])
    check(len(pairs) == int(row["frames"]) == len(alpha) and
          info["ignored_sfa_packets"] == int(row["sfa_packets"]), "unexpected track")
    stats = coverage(alpha)
    check(stats["blank"]+stats["partial"]+stats["opaque"] == len(pairs), "coverage")
    return pairs, dict(info, **stats)


def apply_spans(parts, pictures, projected, extra):
    """Expand only references, no video bytes. Repeats must use the final source from frame 0."""
    original, full = [], []
    replaying, last = False, None
    for z in parts:
        name = z["identity"]
        k, n = int(z["first"]), int(z["local_end"])
        keys = pictures[name]
        check(z["retrigger_audio"] == "False" and z["local_first"] == "0" and
              len(full) == k and 0 < n <= len(keys) and int(z["end"]) == k+n, "interval")
        if z["replay"] == "True":
            check(name == last, "changed loop asset")
            replaying = True
        else:
            check(not replaying and z["replay"] == "False" and n == len(keys), "short original")
            original.extend(keys)
            last = name
        full.extend(keys[:n])
    check(original and len(full) == projected == len(original)+extra, "lost frames")
    return original, full


def fingerprint(keys):
    return sha("".join(keys).encode("ascii"))


def shared_pairs(sequences):
    """Compare exact colour+alpha, never infer identical audio or route equivalence."""
    positions = defaultdict(list)
    for name, keys in sequences.items():
        for i, key in enumerate(keys):
            positions[key].append((name, i))
    counts = Counter()
    for spots in positions.values():
        members = sorted({name for name, _ in spots})
        for l, r in combinations(members, 2):
            counts[l, r] += 1
    return positions, counts


def build(root):
    pins = {}
    records, spans, audio = geo.readback(root, pins, *V604, ["EVENTS.csv", "SPANS.csv", "AUDIO.csv"])
    inventory, embedded = geo.readback(root, pins, stage.mana.OUT, stage.V500, ["SOURCES.csv", "AUDIO.csv"])
    table, tracks = geo.keyed(inventory, "identity"), geo.keyed(embedded, "identity")
    packs, db = geo.pictures(root, pins)
    parts, sites = grid.group(spans), grid.group(audio)
    selected = geo.keyed([z for z in records if z["condition"] == "PLANNED"], "event")
    check(set(parts) == set(sites) == set(selected) and len(parts) == 169, "event population")
    needed = sorted({z["identity"] for z in spans})
    for z in spans:
        name = z["identity"]
        ref = table[name]
        check(ref["name"] == z["name"] and ref["raw_sha256"] == z["raw_sha256"] and
              ref["use_embedded"] == "False" and z["event"] in ref["events"].split("|")
              and all(db[name][k] == ref[k] for k in ("owner", "name", "frames", "offset", "size",
                  "raw_sha256", "color_sha256", "alpha_sha256")), "media reference")
    # Open a separate slice reader per source. Only fingerprints leave the workers.
    with ThreadPoolExecutor(max_workers=4) as pool:
        report = list(pool.map(lambda name: inspect(packs, table[name]), needed))
    pictures, media = {}, []
    for name, (keys, stats) in zip(needed, report, strict=True):
        check(stats["identity"] == name and ((name in tracks) == bool(stats["ignored_sfa_packets"])), "track")
        track = tracks.get(name)
        if track:
            check(track["use_embedded"] == "False" and int(track["samples"]) == len(keys)*grid.SPF, "embedded")
        pictures[name] = keys
        media.append(dict(stats, name=table[name]["name"], refs=table[name]["refs"],
                          embedded_nonzero=int(track["nonzero"]) if track else 0, mix_embedded=False))
    by_key = geo.keyed(media, "identity")
    _, sources_shared = shared_pairs(pictures)
    events, sequences = [], {}
    for e, item in selected.items():
        extra, projected = int(item["extra_frames"]), int(item["frame_count"])
        orig, plan = apply_spans(parts[e], pictures, projected, extra)
        src = [by_key[z["identity"]] for z in parts[e] if z["replay"] == "False"]
        check(all(int(z["end"]) <= projected*grid.SPF and z["bus"] in ("SE", "VOICE")
                  and z["play_count"] == "1" for z in sites[e]), "uncovered audio")
        sequences[e] = orig
        blank, partial = sum(q["blank"] for q in src), sum(q["partial"] for q in src)
        events.append(dict(event=e, family=item["family"], original=len(orig), distinct=len(set(orig)),
                           blank=blank, partial=partial, needs_backdrop=bool(blank+partial),
                           projected=projected, extra=extra, original_sha256=fingerprint(orig),
                           projection_sha256=fingerprint(plan), embedded_nonzero=any(q["embedded_nonzero"] for q in src),
                           same_slot=int(item["unresolved_overlap"]), sites=len(sites[e]), render_allowed=False))
    positions, common = shared_pairs(sequences)
    shared = []
    for (a, b), count in sorted(common.items()):
        def requests(event):
            return sorted((z["start"], z["end"], z["bus"], z["slot"], z["request"], z["source"]) for z in sites[event])
        same = sequences[a] == sequences[b]
        shared.append(dict(a=a, b=b, distinct_pairs=count, same_original=same,
                           same_local_requests=requests(a) == requests(b), merge_allowed=False))
    check(len(pictures) == 315 and sum(map(len, pictures.values())) == 20503 and
          sum(z["projected"] for z in events) == 25227 and
          {z["event"] for z in events if z["embedded_nonzero"]} == {"ac0505_006", "ac4908_042"} and
          all(by_key[k]["opaque"] == len(pictures[k]) for k in ("main:4265", "main:4266", "main:4267", "main:4268"))
          and all(by_key[k]["opaque"] == 0 for k in ("patch:1711", "patch:1712", "patch:1717", "patch:1718")),
          "source coverage changed")
    result = dict(identities=len(media), source_frames=sum(map(len, pictures.values())),
                  source_pairs_shared=len(sources_shared), distinct_frames=len(positions),
                  original_occurrences=sum(z["original"] for z in events),
                  projected_occurrences=sum(z["projected"] for z in events), events=len(events),
                  with_alpha=sum(z["needs_backdrop"] for z in events), opaque=sum(not z["needs_backdrop"] for z in events),
                  embedded=sum(bool(z["ignored_sfa_packets"]) for z in media),
                  nonzero=sum(bool(z["embedded_nonzero"]) for z in media),
                  event_pairs_with_common_frames=len(shared), same_picture=sum(z["same_original"] for z in shared),
                  same_local_av=sum(z["same_original"] and z["same_local_requests"] for z in shared),
                  media_changed=False, human_approved=False, upload=False, render_allowed=False,
                  scope="Exact paired decoded samples in v604 only. Duration or frame identity does not authorize "
                        "a merge, background, soundtrack, cut point or presentation.")
    return fam.stages.policy.outputs(result, pins, SOURCES=media, EVENTS=events, SHARED=shared)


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
