"""Read back exact source-plane fingerprints. No exported channels and no playback inference."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import uuid

from . import audit_native416_contiguous_planes as plane
from . import material_plates_v627 as desk

base, v, ledger, m = desk.base, desk.v, desk.ledger, desk.m
check = v.require
OUT = "slot_source_overlap_v628_20261220"
PINS = {n: desk.PINS[n] for n in (308, 500, 626)}
PINS[606] = ledger.PINS[606]
PINS[627] = (desk.OUT.as_posix(), "9A3BC1656CA00C661209B4719ACC332260C961924F6B4D72201F1C1ED65DE99A")


def compare(pairs, first, event, boundary, earlier):
    """Count occurrences, not candidate cuts. Never remove flashes or authored holds."""
    hits = Counter()
    for i, pair in enumerate(pairs, first):
        if pair not in earlier:
            kind = "new"
            earlier[pair] = event, i
        else:
            kind = "local" if earlier[pair][0] == event else "other"
        hits[kind] += 1
        if i >= boundary:
            hits["extra"] += 1
            if kind == "new":
                hits["extra_new"] += 1
    return dict(first_pair=hits["new"], repeat_local=hits["local"], repeat_other=hits["other"],
                beyond=hits["extra"], beyond_first=hits["extra_new"])


def report(src):
    pins = {}
    packs, db = plane.geo.pictures(src.root, pins)
    original = m.index(src.rows(308, "ALL_SOURCES"), "identity")
    sources = m.index(src.rows(500, "SOURCES"), "identity")
    prior = m.index(src.rows(606, "SOURCES"), "identity")
    review = src.rows(627, base.TABLE)+src.rows(627, desk.PARTS)
    film = src.rows(626, "SOURCES")
    remaining = src.rows(627, "记录/其余未定位")
    outputs = m.index(src.rows(627, base.SOURCES), "identity")
    ids = m.index(film+review+remaining, "identity")
    check(len(ids) == 142 and (len(film), len(review), len(remaining)) == (16, 86, 40), "scope drift")
    delivery = m.index(review, "identity")
    scene = m.index(film, "identity")
    previous = {x["identity"]: x for x in outputs.values() if x["catalogue_id"] and x["identity"] not in ids}
    historic = defaultdict(list)
    for k in previous:
        historic[original[k]["color_sha256"]].append(previous[k]["catalogue_id"])
    for k, item in ids.items():
        check(original[k] == db[k] and all(sources[k][f] == original[k][f] for f in (
              "identity", "name", "frames", "offset", "size", "raw_sha256", "alpha_sha256", "color_sha256"))
              and sources[k]["frames"] == item["frames"] and sources[k]["sfa_packets"] == "0"
              and outputs[k]["embedded"] == "ABSENT" and outputs[k]["owner"] not in ledger.BANNED
              and outputs[k]["mp4_sha256"] == sources[k]["mp4_sha256"] == item.get("mp4_sha256", item.get("sha256")),
              k)
        if k not in delivery:
            check(not outputs[k]["catalogue_id"], "duplicate scope")
        else:
            check(outputs[k]["catalogue_id"] == item["product"] and
                  original[k]["color_sha256"] not in historic, "previous colour stream")
    reports, overlaps, seen, by_seq, by_rgb = [], [], {}, {}, {}
    shots = m.index(src.rows(626, "SHOTS"), "event")
    with ThreadPoolExecutor(max_workers=4) as pool:
        for k, (keys, stats) in zip(ids, pool.map(lambda key: plane.inspect(packs, sources[key]), ids), strict=True):
            z = ids[k]
            if k in prior:
                check(prior[k]["sha_pairs"] == stats["sha_pairs"], k)
            check(k == stats["identity"] and stats["ignored_sfa_packets"] == 0 and
                  stats["frames"] == len(keys), "decoded provenance")
            if k in scene:
                event = z["event"]
                start = int(z["global_first"])
                boundary = int(shots[event]["first"])+int(shots[event]["nominal"])
                check(stats["opaque"] == len(keys), "requires background")
                hits = compare(keys, start, event, boundary, seen)
                overlaps.append(dict(event=event, identity=k, first=start, end=start+len(keys), boundary=boundary,
                                     **hits, auto_remove=False))
                group = "EDL_ONLY"
            else:
                group = z.get("product", "UNPLACED")
            rgb = plane.sha("".join(h[:64] for h in keys).encode("ascii"))
            pair = stats["sha_pairs"]
            if k in scene or k in delivery:
                check(pair not in by_seq and rgb not in by_rgb, "duplicate full source")
            reports.append(dict(group=group, name=original[k]["name"], **stats, rgb_sequence=rgb,
                                prior_colour="|".join(sorted(set(historic.get(original[k]["color_sha256"], [])))),
                                same_pair=by_seq.get(pair, ""), same_colour=by_rgb.get(rgb, ""),
                                event_timing_approved=False, auto_add=False))
            by_seq.setdefault(pair, k)
            by_rgb.setdefault(rgb, k)
    sums = {field: sum(q[field] for q in overlaps)
            for field in ("first_pair", "repeat_local", "repeat_other", "beyond", "beyond_first")}
    check(sum(sums[x] for x in ("first_pair", "repeat_local", "repeat_other")) == 1293
          and sums["beyond"] == sums["beyond_first"] == 69 and len(seen) == sums["first_pair"], "frame scope")
    aggregates = []
    for group in dict.fromkeys(z["group"] for z in reports):
        subset = [z for z in reports if z["group"] == group]
        aggregates.append(dict(group=group, sources=len(subset), pairs_repeated=sum(bool(z["same_pair"]) for z in subset),
                               **{k: sum(z[k] for z in subset) for k in ("frames", "opaque", "blank", "partial")}))
    summary = dict(version=628, inputs=PINS, references=pins, sources=len(reports),
                   total_frames=sum(z["frames"] for z in reports), movie_overlap=sums, materials=len(review),
                   previously_unchecked=src.doc(626, "SUMMARY")["unchecked_alpha"],
                   grouping="Decoded colour and alpha per frame; no equality claim based only on video bitrate.",
                   scope="No automated trimming, sound gain, event timing or production authorized.",
                   media_created=0, human_approval=False, publication=False)
    return summary, {"PLANES": reports, "SHOTS": overlaps, "GROUPS": aggregates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    if args.write:
        check(not target.exists(), target)
    meta, tables = report(desk.captions.Sources(root, PINS))
    docs = {}
    docs["SUMMARY.json"] = json.dumps(meta, ensure_ascii=False, indent=2)+"\n"
    if args.write:
        stage = target.with_name(".v628-"+uuid.uuid4().hex)
        stage.mkdir()
        for name, body in docs.items():
            (stage/name).write_text(body, encoding="utf-8")
        for key, items in tables.items():
            v.save_rows(stage/(key+".csv"), items)
        lines = [f"{v.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())]
        (stage/"SHA256SUMS.txt").write_text("".join(lines), encoding="utf-8")
        ledger.verify(stage, tables, docs)
        check(not target.exists(), target)
        stage.rename(target)
    ledger.verify(target, tables, docs)
    print("verified", meta["version"], meta["sources"], meta["total_frames"], v.sha(target/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
