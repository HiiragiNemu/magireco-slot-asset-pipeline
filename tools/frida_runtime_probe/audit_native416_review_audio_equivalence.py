"""Prove packet and PCM equality separately for reused SMZ names and current review sources."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import audit_native416_bank_clock_comparison as bank
from .audit_final_media_history import check, sha

geo, fam, vor, review = bank.geo, bank.fam, bank.vor, bank.previous.review
OUT = "native416_review_audio_equivalence_v597_20261216"
V592 = "E866D504AE5E1325E467031215B847777C2D7E7D579123FC99B1435423337012"
V596 = "09749CBBDEB1D7537EB7CB5698DE0C8BEB2B1438D07204A4CD492BE694DA4940"


def packet_key(pages, eos):
    # Ignore OGG serial, comments and pagination; keep headers, packet boundaries and trim.
    def encode(b):
        return struct.pack("<I", len(b))+b
    return sha(struct.pack("<Q", eos)+encode(pages[0][2][0])+encode(pages[1][2][1])+
               b"".join(encode(b) for _, _, packets in pages[2:] for b in packets))


def demux_delta(packets, trim):
    # The final packet may have a short window even when earlier packets were long.
    overlap = sum(2048 if p[0] & 2 else 256 for p in packets[-2:]) // 4
    check(0 <= trim < overlap, "invalid final overlap")
    return -128 if trim + 128 <= overlap else trim


def short_wave(raw, timing, serial, pages):
    alt = vor.repage(raw, serial, pages, timing)
    n = timing["eos"]
    default = vor.decode(raw)
    untrimmed = vor.decode(raw, "-flags2", "+skip_manual")
    wave = vor.decode(alt)
    second = vor.decode(alt, "-c:a", "libvorbis")
    check(len(default)-n == demux_delta(pages[-1][2], timing["trim"])
          and len(untrimmed) == 128+timing["available"] and len(wave) == len(second) == n
          and np.array_equal(wave, untrimmed[128:128+n])
          and np.array_equal(default[:n], wave[:len(default)])
          and np.max(np.abs(wave-second)) < 1e-5, "short source alignment or EOS")
    return wave


def decode(raw, rec):
    check(sha(raw) == rec["digest"], "packed bytes differ")
    serial, pages = vor.unwrap(raw)
    channels, sizes = vor.modes(pages[0][2]+pages[1][2])
    timing = vor.clock(pages, sizes)
    check(timing["eos"] == rec["samples"] and channels == rec["ogg_channels"], "source clock")
    wave = vor.decode(raw) if len(pages) > 3 else short_wave(raw, timing, serial, pages)
    check(len(wave) == timing["eos"], "demux shortened source")
    nz = np.flatnonzero(wave.any(axis=1))
    return dict(serial=serial, pages=len(pages), packets=timing["packets"],
                packet_key=packet_key(pages, timing["eos"]), pcm=sha(wave),
                last_nonzero=int(nz[-1]) if nz.size else -1, crc_checked=True), wave


def comparison(a, b):
    check(a.shape == b.shape and len(a) and a.shape[1:] == (2,), "non-comparable clocks")
    different = np.flatnonzero((a != b).any(axis=1))
    left = a.astype(np.float64)
    right = b.astype(np.float64)
    error = left-right
    scale = np.sqrt(np.mean(left*left)*np.mean(right*right))
    return dict(changed_samples=len(different), first=int(different[0]) if len(different) else "",
                last=int(different[-1]) if len(different) else "", peak=float(np.abs(error).max()),
                cosine=float(np.mean(left*right)/scale) if scale else "", exact=not different.size)


def review_rows(root, pins, records):
    ready, = geo.readback(root, pins, *bank.cat.V483, ["FIRST_WATCH.csv"])
    watch = geo.keyed(ready, "group")
    routes, = geo.readback(root, pins, review.ledger.OUT, review.imports.V556, ["ROUTE_INPUTS.csv"])
    refs, = geo.readback(root, pins, review.OUT, V592, ["EDIT_REFS.csv"])
    reg = iter(refs)
    index = geo.keyed(list(records.values()), "digest")
    calls = []
    for group, events, req, digest, role, origin in review.edit_sources(root, pins, watch, routes):
        leaf = index[digest]
        check(leaf["join"] == "ALIGNED", "ambiguous or short review source")
        rid = leaf["request"]
        if role == "SE":
            row = next(reg)
            check((row["group"], row["mix_ref"], row["evidence"], int(row["leaf"]), row["sha256"]) ==
                  (group, req, origin, rid, digest), "review sound mismatch")
            if not events and origin.startswith("countdown-"):
                events = row["events"].split("|")
            check(row["events"] == "|".join(events) and req in (row["parent"], row["leaf"]),
                  "wrong review event")
        else:
            check(role == "VOICE" and req == str(rid), "voice request mismatch")
        calls.append(dict(group=group, events="|".join(events), role=role, origin=origin, mix_ref=req,
                          request=rid, sound=leaf["sound"], digest=digest, smz=leaf["smz"]))
    check(next(reg, None) is None and Counter(z["role"] for z in calls) == {"SE": 326, "VOICE": 207},
          "review references")
    return calls


def build(root):
    pins = {}
    diagnostics, = geo.readback(root, pins, bank.OUT, V596, ["DIAGNOSTICS.csv"])
    table, _, _, prior = bank.compare(root, pins)
    check(all(table[int(z["request"])]["digest"] == z["digest"] for z in diagnostics), "bank drift")
    records = {k: z for k, z in table.items() if z["physical"] == z["slot"]}
    calls = review_rows(root, pins, records)
    edit = Counter(z["request"] for z in calls)
    grouped = defaultdict(list)
    for k, z in records.items():
        grouped[z["smz"]].append(k)
    shared = {k: v for k, v in grouped.items() if len(v) > 1}
    probe = {2132, 285, 3248, 2786, 946}
    chosen = set(edit) | probe | {k for ids in shared.values() for k in ids}
    clusters = {records[k]["smz"] for k in chosen}
    check(len(edit) == 230 and len(shared) == 101 and len(chosen) == 487, "probe membership")
    sources, pairs = [], []
    with ZipFile(prior["apk"]) as archive, archive.open("assets/ogg.bin") as packed:
        for name in sorted(clusters):
            waves, meta = {}, {}
            for rid in grouped[name]:
                row = records[rid]
                packed.seek(row["ogg_offset"])
                info, wave = decode(packed.read(row["size"]), row)
                waves[rid], meta[rid] = wave, info
                sources.append(dict(request=rid, sound=row["sound"], smz=name,
                                    smz_uses=len(grouped[name]), edits=edit[rid],
                                    ogg=row["ogg"], digest=row["digest"], samples=row["samples"], **info))
            for a, b in combinations(waves, 2):
                cmp = comparison(waves[a], waves[b])
                same = meta[a]["packet_key"] == meta[b]["packet_key"]
                check(not same or cmp["exact"], "same packets but different PCM")
                pairs.append(dict(smz=name, left=a, right=b, frames=len(waves[a]),
                                  same_packets=same, **cmp, merge_allowed=False))
    used = [z for z in sources if z["edits"]]
    check(len({z["pcm"] for z in used}) == len(used) == len(edit) and
          sum(z["edits"] for z in sources) == len(calls), "review PCM alias")
    stage, = [z for z in pairs if (z["left"], z["right"]) == (2003, 2004)]
    check(not stage["exact"] and not stage["same_packets"], "recheck stage aliases")
    summary = dict(review_references=len(calls), review_distinct=len(used), distinct_pcm=len(used),
                   parent_mix_refs=sum(z["mix_ref"] != str(z["request"]) for z in calls),
                   repeated_smz_names=len(shared), compared_pairs=len(pairs), verified_ogg=len(sources),
                   equal_packet_pairs=sum(z["same_packets"] for z in pairs),
                   equal_pcm_pairs=sum(z["exact"] for z in pairs), stage_2003_2004=stage,
                   groups_with_audio=len({z["group"] for z in calls}), media_changed=False,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Equality of full decoded stereo f32 sources, not mix placements, cut windows, "
                         "subtitle identity or user approval. Identical audio alone cannot delete an event.")
    return fam.stages.policy.outputs(summary, pins, SOURCES=sources, REFS=calls, PAIRS=pairs)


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
