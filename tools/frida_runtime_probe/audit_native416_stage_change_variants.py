"""Audit stage-change variants, loop identity, and projected sound edges. No new media."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_pending_contexts as contexts
from . import audit_native416_pending_mana_audio as mana
from . import audit_native416_news_hold_scope as hold
from . import audit_native416_news_slot_edges as slot
from .audit_final_media_history import check, sha

geo, fam, clocks = slot.geo, slot.fam, slot.clocks
OUT = "native416_stage_change_variants_v590_20261216"
FAMILY = "ac4920"
V494 = ("native416_pending_tail_energy_v494_20261216",
        "935EBCB8CC4D362CE91A93BD24D453762144EB373C3B3243696313B0CA55FE2A")
V497 = "F3518215952B5104432A0C8C698F6D848BC670986AFAEF604FD5F0D39CA06AA4"
V500 = "D4B35492C9E264A7CBD4F663AC04F48AF2C5F77D8DADC6C6CFBA6DF8885B6753"
V520 = ("native416_controller_categories_v520_20261216",
        "FB9704446B9BC436CD827A956223B0E8AA81C7E8A1A242B9B44BA0ED12345D72")


def select(records, field="family"):
    return [z for z in records if z[field] == FAMILY]


def phase(a, b):
    """Minimum YUV+alpha L1 over every circular offset. Group sums give rigorous lower bounds."""
    check(a.ndim == 2 and a.shape == b.shape and a.dtype == b.dtype == np.uint8 and a.size > 0,
          "incompatible byte planes")
    n, size = a.shape
    step = 32 if size % 32 == 0 else 1

    def reduce(x):
        return x.reshape(n, -1, step).sum(axis=2, dtype=np.int32)

    left, right = reduce(a), reduce(b)
    doubled = np.concatenate((right, right))
    lower = [int(np.abs(left-doubled[i:i+n]).sum(dtype=np.int64)) for i in range(n)]
    exact = {}
    best = None
    for i in sorted(range(n), key=lower.__getitem__):
        if best is not None and lower[i] > best:
            break
        delta = np.subtract(a, np.roll(b, -i, axis=0), dtype=np.int16)
        np.abs(delta, out=delta)
        exact[i] = int(delta.sum(dtype=np.int64))
        best = exact[i] if best is None else min(exact[i], best)
    return dict(period=n, l1_min=best, offsets="|".join(str(i) for i in sorted(exact) if exact[i] == best),
                full_comparisons=len(exact), bounded=n-len(exact))


def measure(root, pins, layers, paired):
    sources, embedded = geo.readback(root, pins, mana.OUT, V500, ["SOURCES.csv", "AUDIO.csv"])
    src = geo.keyed(select(sources, "owner"), "identity")
    audio = geo.keyed(select(embedded, "owner"), "identity")
    check(set(audio) == {k for k, s in src.items() if s["frames"] == "120"} and len(audio) == 12
          and all((z["samples"], z["nonzero"], z["use_embedded"]) == ("192000", "0", "False")
                  for z in audio.values()), "embedded sound changed")
    used = Counter(z["identity"] for z in layers)
    check(used == {k: int(v["refs"]) for k, v in src.items()} and len(used) == 16,
          "source references differ")
    packs, db = geo.pictures(root, pins)
    results, details, unique = [], [], set()
    for role, a, b in sorted(paired):
        frames, keys = [], []
        for k in (a, b):
            s = src[k]
            check(all(s[field] == db[k][field] for field in
                      ("owner", "name", "frames", "offset", "size", "raw_sha256", "color_sha256", "alpha_sha256"))
                  and s["name"] == next(z["source"] for z in layers if z["identity"] == k),
                  "source mismatch")
            yuv, alpha, ids, info = hold.bounds.prior.channels.planes(
                packs, dict(s, width=416, height=232), s["raw_sha256"])
            keys.append(ids)
            unique.update(ids)
            frames.append(np.concatenate([yuv, alpha], axis=1))
            details.append(dict(info, name=s["name"], refs=used[k], embedded_silent=k in audio,
                                inside_parent=any(z["identity"] == k and int(z["first"]) < 120 for z in layers)))
        test = phase(*frames)
        equal = [i for i, (x, y) in enumerate(zip(*keys, strict=True)) if x == y]
        results.append(dict(role=role, left=a, right=b, **test, equal_at_zero=len(equal),
                            equal_indices="|".join(map(str, equal)), common_keys=len(set(keys[0]) & set(keys[1])),
                            merge_allowed=False))
    check(set(geo.keyed(details, "identity")) == set(src), "unclassified source")
    return results, details, len(unique)


def layout(hosts, layers):
    check(len(hosts) in (1, 2) and len(layers) == 5+2*(len(hosts)-1), "missing layer")
    for h, shape, group in zip(hosts, [(240, 120, "[0, 3, 1]"), (30, 0, "[0, 2, 0]")][:len(hosts)],
                               [layers[:5], layers[5:]][:len(hosts)], strict=True):
        check((int(h["frames"]), int(h["loop"]), h["flags"]) == shape
              and h["start"] == h["calls"] == "0" and not h["non_movie"]
              and int(h["layout_delta"]) == (20 if len(hosts) == 2 and len(group) == 5 else 0)
              and int(h["layers"]) == len(group) and all(z["host"] == h["host"] for z in group), "host order")
    shape = [(int(z["first"]), int(z["end"]), int(z["blend"]), float(z["opacity"])) for z in layers]
    check(shape == [(0, 15, 2, 1.), (0, 120, 2, 0.30000001192092896), (0, 120, 0, 1.),
                    (120, 240, 2, 0.30000001192092896), (120, 240, 0, 1.),
                    (0, 30, 2, 1.), (0, 30, 0, 0.)][:len(layers)], "layer interval or blend")
    ids = [z["identity"] for z in layers]
    check(all(ids[i] == ids[i+1] for i in range(1, len(ids), 2)) and ids[1] != ids[3], "paired use")
    return ids[0], ids[1], ids[3], ids[5] if len(ids) == 7 else ""


def commands(seq, success):
    expected = [("STOP_CHANNEL", "3", ""), ("PLAY", "32", "SE")] if success else [("PLAY", "3", "SE")]
    check([(z["operation"], z["nominal_slots_1"], z["bus"]) for z in seq] == expected
          and all(z["delay_ms"] == "0" and int(z["command_index"]) == i for i, z in enumerate(seq)),
          "command order")
    play = seq[-1]
    if success:
        check(all(z["request"] == "2010" for z in seq) and play["ref20"] == "2009"
              and play["sound_id"] == "8806" and play["ogg"] == "snd_08806_bank32_ogg_09726.ogg",
              "wrong stage effect")
    return play


def build(root):
    pins = {}
    cats, patterns = geo.readback(root, pins, *V520, ["CATEGORIES.csv", "PATTERNS.csv"])
    cat, = select(cats)
    grid = geo.keyed(select(patterns), "row")
    check((cat["category"], cat["kind"], cat["rows"]) == ("103", "131", "34")
          and set(grid) == set(map(str, range(34))), "wrong category")
    rows, = geo.readback(root, pins, contexts.OUT, V497, ["ROWS.csv"])
    records, = geo.readback(root, pins, contexts.prior.OUT, contexts.V496, ["EVENTS.csv"])
    records = geo.keyed(select(records), "event")
    cells = geo.keyed(select(rows), "row")
    tails, = geo.readback(root, pins, *V494, ["TAILS.csv"])
    tails = geo.keyed(select(tails), "event")
    events, ops, refs = geo.readback(root, pins, slot.pairs.matrix.CMD, slot.pairs.matrix.V454,
                                     ["EVENTS.csv", "COMMANDS.csv", "INPUTS.json"])
    entries = geo.keyed(select(events), "event")
    k, = [name for name in refs if Path(name).name == "event_timeline_events.csv"]
    legacy = geo.keyed(select(geo.pinned(pins, Path(k), refs[k]), "root"), "primary_animation")
    layers, hosts, cuts = [select(data) for data in geo.readback(
        root, pins, *clocks.V320, ["LAYERS.csv", "HOSTS.csv", "CUTS.csv"])]
    cut = geo.keyed(cuts, "event")
    check(len(entries) == 16 and set(entries) == set(cut) == set(legacy) == set(records) == set(tails)
          and set(cells) == set(grid), "source inventory")
    check((len(layers), len(hosts), len(select(ops))) == (100, 26, 26)
          and all(z["cut"] == z["scene"] == z["event"] and z["role"] == "primary"
                  and z["cut_frames"] == "120" and z["cut_offset"] == "0"
                  and z["address"] == cut[z["event"]]["address"] for z in cuts+hosts+layers)
          and all(z["width"] == "416" and z["height"] == "232" and z["source_frames"] == z["layout_frames"]
                  and int(z["end"])-int(z["first"]) == int(z["source_frames"]) for z in layers), "bad cut")
    pcm, _, names = clocks.audio.fifo.sound_bank(root, pins)
    paired, flashes, effects = set(), set(), set()
    ledger = {}
    for e, event in entries.items():
        old, prior = legacy[e], tails[e]
        hh = [z for z in hosts if z["event"] == e]
        flash, base, loop, effect = layout(hh, [z for z in layers if z["event"] == e])
        paired.add(("base_vs_loop", base, loop))
        flashes.add(flash)
        if effect:
            effects.add(effect)
        seq = [z for z in select(ops) if z["event"] == e]
        play = commands(seq, bool(effect))
        check(event["event_key"] == old["event_key"] == play["event_key"]
              and event["requests"] == play["request"] == old["sound_request_ids"]
              and play["ref20"] == prior["request"]
              and old["markers"] == ("280:ac4920_stc" if effect else "")
              and old["all_ogg_duration_match"] == ("no" if effect else "yes")
              and old["ogg_names"] == ("snd_08830_bank15_ogg_09750.ogg" if effect else play["ogg"]),
              "timeline crosswalk")
        digest = names[play["ogg"]]
        wave = pcm(digest)
        tail = clocks.extent(wave, 120*1600)
        check(prior["source_sha256"] == digest and prior["sound_id"] == play["sound_id"]
              and (prior["cut_sample"], int(prior["tail_samples"]), int(prior["blocks_ge_minus48"])) ==
              ("192000", tail["outside"], tail["active"]), "sample extent mismatch")
        ledger[e] = dict(event=e, raw_cut=cut[e]["sha256"], body=records[e]["signature"],
                         hosts="|".join(z["sha256"] for z in hh), flash=flash, base=base, loop=loop,
                         layout_bytes="|".join(z["layout_delta"] for z in hh),
                         start_frames="|".join(z["start"] for z in hh),
                         effect=effect, marker=old["markers"], request=play["request"], leaf=play["ref20"],
                         legacy_ogg=old["ogg_names"],
                         command_ogg=play["ogg"], rejected_mapping=bool(effect), source_sha256=digest,
                         samples=len(wave), **tail, allow_trim=False)
    check(len(paired) == 6 and len(flashes) == len(effects) == 2, "variant partition")
    paired.update([("flash", *sorted(flashes)), ("effect", *sorted(effects))])
    comparisons, sources, unique = measure(root, pins, layers, paired)
    routes, variants = [], defaultdict(set)
    for row, record in cells.items():
        p = grid[row]
        assignments = [(int(k), v) for k, v in (a.split(":") for a in record["assignments"].split("|"))]
        check((p["category"], p["kind"], p["row"]) == ("103", "131", str(int(p["dir_no"])-1))
              and record["ordered"] == contexts.row_key(assignments, records), "row placement")
        keys = dict(assignments)
        terminal = keys.get(4, "")
        check(all(bool(ledger[e]["effect"]) == (k == 4) for k, e in assignments), "unexpected outcome")
        prev = keys.get(3, keys[2]) if terminal else ""
        if terminal:
            variants[record["ordered"]].add(terminal)
        routes.append(dict(row=row, pattern=p["pattern"], master=p["master_commands"],
                           selectors="|".join(str(k) for k in keys), native="|".join(keys.values()),
                           projection=record["ordered"], selector_3=3 in keys, success=terminal,
                           preceding_if_contiguous=prev, samples_at_stop_if_contiguous=ledger[prev]["outside"]
                           if prev else "", schedule_proven=False, merge_allowed=False))
    visits = slot.validate_visits(list(entries.values()), routes, 131)
    check(visits == 110 and len(variants) == 6 and all(len(v) == 5 for v in variants.values())
          and len({z["projection"] for z in routes}) == 10, "variant grid changed")
    by_body = defaultdict(set)
    for z in ledger.values():
        by_body[z["body"]].add((z["hosts"], z["source_sha256"], z["marker"]))
    check(len(by_body) == 8 and all(len(v) == 1 for v in by_body.values()), "signature conflict")
    summary = dict(family=FAMILY, selector_cells=visits, rows=len(routes), projected_patterns=10,
                   distinct_master_refs=len({z["master"] for z in routes}), cuts=len(cuts),
                   host_sound_projections=len(by_body), successes=sum(bool(z["success"]) for z in routes),
                   no_selector_3=sum(bool(z["success"]) and not z["selector_3"] for z in routes),
                   old_mapping_rejected=sum(z["rejected_mapping"] for z in ledger.values()),
                   layers=len(layers), sources=len(sources), outside_cut=sum(not z["inside_parent"] for z in sources),
                   total_frames=sum(z["frames"] for z in sources), unique_plane_pairs=unique,
                   full_period_aliases=sum(not z["l1_min"] for z in comparisons),
                   render_allowed=False, human_approved=False, upload=False, media_changed=False,
                   merge_allowed=False, scope="10 positional signatures are not a count of complete scenes. "
                   "Confirm external stage/marker content, parent holds and stop policy. "
                   "Slot 3 predecessor assumes continuous cuts; slot 32 tail is measured, not scheduled.")
    return fam.stages.policy.outputs(summary, pins, ROUTES=routes, EVENTS=list(ledger.values()),
                                     SOURCES=sources, PHASES=comparisons)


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
