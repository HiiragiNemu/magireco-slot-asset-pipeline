"""ac5102: verify request slots, nominal stops and the underlying PCM. No runtime mixing inference."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_event_commands as commands
from .audit_final_media_history import check, sha

geo, base, history = commands.geo, commands.base, commands.history
prompts = commands.prior
sel = prompts.prior
OUT = "ac5102_audio_scope_v455_20261216"
V454 = "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286"
V453 = "F180F0BF7A0B129DC6E60BF481AE47B0D6B82BCFF30539E84536A378929D7064"
N = 480  # complete 10 ms blocks from each interval's left edge, not video frames
PEAK = 1e-4
RMS = 10**(-48/20)


def metrics(pcm):
    check(pcm.ndim == 2 and pcm.shape[1] == 2 and len(pcm) and np.isfinite(pcm).all(), "bad PCM interval")
    peak = np.max(np.abs(pcm), axis=1)
    hits = np.flatnonzero(peak >= PEAK)
    n = len(pcm)//N
    power = np.square(pcm[:n*N].astype(np.float64)).reshape(n, N, 2).mean(axis=(1, 2))
    blocks = power >= RMS*RMS
    return dict(peak=float(peak.max()), samples_above_floor=len(hits), complete_10ms=n,
                first_above_floor=int(hits[0]) if len(hits) else "",
                last_above_floor=int(hits[-1]) if len(hits) else "",
                blocks_ge_minus48=int(blocks.sum())), peak, blocks


def compare(a, b):
    check(len(a) == len(b), "unaligned interval")
    xa, pa, ba = metrics(a)
    xb, pb, bb = metrics(b)
    joint = int(np.count_nonzero((pa >= PEAK) & (pb >= PEAK)))
    together = int((ba & bb).sum())
    if not min(xa["peak"], xb["peak"]):
        screen = "AT_LEAST_ONE_ZERO"
    elif min(xa["peak"], xb["peak"]) < PEAK:
        screen = "AT_LEAST_ONE_BELOW_FLOOR"
    elif together:
        screen = "BOTH_IN_10MS_WINDOW"
    else:
        screen = "OTHER_NONZERO"
    return dict(a_peak=xa["peak"], b_peak=xb["peak"], a_blocks=xa["blocks_ge_minus48"],
                b_blocks=xb["blocks_ge_minus48"], shared_ge_minus80_samples=joint,
                shared_ge_minus48_10ms=together, screen=screen, both_pcm_equal=bool(np.array_equal(a, b)))


def sources(root, pins, sounds, slots, requests, labels):
    clocks, corrections = geo.readback(root, pins, base.ogg.OUT, commands.delivery.guide.story.audit.V436,
                                        ["CLOCKS.csv", "CORRECTIONS.csv"])
    clocks, corrections = (geo.keyed(rows, "sha256") for rows in (clocks, corrections))
    wave, records = {}, {}
    for req, entries in sorted(sel.grouped(sounds, "request").items(), key=lambda pair: int(pair[0])):
        (digest, sid, n, bus, origin, delta), = {(z["sha256"], int(z["sound_id"]), int(z["samples"]),
                                                z["bus"], z["origin"], z["demux_delta"]) for z in entries}
        clock = clocks[digest]
        path = Path(clock["path"])
        q = int(req)
        words, = requests[q]
        slot = commands.channels.validate_leaf(requests, slots, q, q, 0, sid)
        check(words[1:5] == (0, 1, 0, 0) and words[18:22] == (2, 0, q, 0xffffffff) and
              bus in ("VOICE", "SE") and slot in (3, 4, 5, 8, 25, 28, 29, 30)
              and (bus == "VOICE") == (slot in (8, 29, 30)) and
              path.name == f"snd_{sid:05d}_bank{slot:02d}_ogg_{slots[sid][1]:05d}.ogg" and
              n == int(clock["eos"]), "request/source disagreement")
        pcm = base.ogg.exact(path, digest, n)
        pins[str(path)] = digest
        pcm_hash = sha(pcm)
        if digest in corrections:
            check(delta == corrections[digest]["demux_delta"] and pcm_hash == corrections[digest]["corrected_pcm"],
                  "unexpected short recording correction")
        else:
            check(not delta, "no evidence for correction")
        wave[req] = pcm
        records[req] = dict(request=req, sound_id=sid, bus=bus, origin=origin, slot=slot,
                            channel=slot-1, label=labels[q], path=str(path), sha256=digest,
                            samples=n, demux_delta=delta, pcm_sha256=pcm_hash, sites=len(entries), **metrics(pcm)[0])
    return wave, records


def binding(events, nodes, event_rows, sounds, refs):
    check(events.keys() == event_rows.keys() and len(events) == 260, "incomplete event population")
    controls, ordered = {}, {}
    for event, row in events.items():
        target = event_rows[event]
        check(target["dispatcher"] == target["family"] == sel.F and
              int(target["event_info"]) == int(target["cn_index"])+1, "different ac5102 dispatch")
        local = nodes.get(event, [])
        if row["column"] == "7":
            command, = local
            q = command["request"]
            slots = list(map(int, command["nominal_slots_1"].split("|")))
            check(q in ("72", "73") and command["operation"] == "STOP_MASK" and command["raw_w1"] == "1" and
                  command["delay_ms"] == "0" and slots == list(range(3 if q == "72" else 4, 11)) and
                  not sounds.get(event) and not int(row["native"]) and target["stop_without_play"] == "True",
                  "stop-only boundary")
            controls[event] = command
            continue
        expected = {z["request"]: z for z in sounds[event] if z["origin"] == "event"}
        check(len(expected) == len(local) == int(target["plays"]) and not int(target["stops"]), "event count")
        for x in local:
            k = x["request"]
            z = expected.pop(k)
            check(x["operation"] == "PLAY" and x["ref20"] == k and x["bus"] == z["bus"] and
                  x["sound_id"] == z["sound_id"] and x["nominal_slots_1"] == str(refs[k]["slot"]) and
                  x["delay_ms"] == z["start_sample"] == "0", "event audio identity")
            ordered[event, k] = int(x["sound_order"])
    check(Counter(z["request"] for z in controls.values()) == {"72": 79, "73": 1} and
          len(ordered) == 310, "sound command population")
    return controls, ordered


def overlaps(sounds, wave, refs, order, intersections):
    pairs = []
    recorded = Counter()
    for event, entries in sounds.items():
        for a, b in combinations(sorted(entries, key=lambda z: int(z["start_sample"])), 2):
            i, j = a["request"], b["request"]
            s, t = int(a["start_sample"]), int(b["start_sample"])
            size = min(int(a["end_sample"]), int(b["end_sample"]))-t
            if size <= 0:
                continue
            sl, sr = refs[i]["slot"], refs[j]["slot"]
            both = a["bus"] == b["bus"] == "VOICE"
            if not both and sl != sr:
                continue
            if both:
                recorded[event, i, j, t, size] += 1
            left, right = wave[i][t-s:t-s+size], wave[j][:size]
            check(len(left) == len(right) == size, "truncated pair")
            pairs.append(dict(event=event, a_request=i, b_request=j, a_slot=sl, b_slot=sr,
                              a_order=order.get((event, i), ""), b_order=order.get((event, j), ""),
                              bus=a["bus"], same_slot=sl == sr, same_start=s == t,
                              begin=t, end=t+size, overlap_samples=size,
                              **compare(left, right), dispatch_proven=False))
    check(recorded == Counter((x["event"], x["first_request"], x["second_request"],
                               int(x["begin_sample"]), int(x["intersection_samples"])) for x in intersections),
          "v453 pair projection")
    return pairs


def tail_report(events, sounds, wave, refs):
    tails = []
    for event, entries in sounds.items():
        for z in entries:
            cut = int(events[event]["frames"])*1600
            start = int(z["start_sample"])
            q = z["request"]
            pcm = wave[q]
            check(0 <= start < cut and int(z["end_sample"]) == start+len(pcm) and
                  max(0, start+len(pcm)-cut) == int(z["past_primary"]), "tail boundary")
            if start+len(pcm) <= cut:
                continue
            after = pcm[cut-start:]
            stats, _, _ = metrics(after)
            energy = float(np.square(pcm.astype(np.float64)).sum())
            share = float(np.square(after.astype(np.float64)).sum())/energy if energy else 0.
            tails.append(dict(event=event, column=events[event]["column"], request=q, slot=refs[q]["slot"],
                              bus=z["bus"], cut_sample=cut, tail_samples=len(after), tail_energy_fraction=share,
                              **stats, decision="KEEP_UNTIL_EXIT_EVIDENCE"))
    return tails


def stop_context(rows, controls, tails):
    out = []
    by_event = sel.grouped(tails)
    for row in rows:
        action = row["col_4"]
        event = row["col_7"]
        if not event:
            continue
        cmd = controls[event]
        targets = set(cmd["nominal_slots_1"].split("|"))
        included, excluded = [], []
        for tail in by_event.get(action, []):
            (included if str(tail["slot"]) in targets else excluded).append(tail["request"])
        out.append(dict(row=row["row"], action=action, stop_event=event, stop_request=cmd["request"],
                        raw_w0=cmd["raw_w0"], raw_w1=cmd["raw_w1"], nominal_slots=cmd["nominal_slots_1"],
                        tail_requests_in_mask="|".join(included), tail_requests_outside_mask="|".join(excluded),
                        interpretation="SAME_SELECTOR_ROW_ONLY_NOT_A_PROVEN_TRANSITION"))
    check({x["stop_event"] for x in out} == set(controls), "missing control context")
    return out


def build(root):
    pins = {}
    es, sites, rows = geo.readback(root, pins, sel.OUT, prompts.V452, ["EVENTS.csv", "SOUNDS.csv", "ROWS.csv"])
    previous, = geo.readback(root, pins, prompts.OUT, V453, ["VOICE_INTERSECTIONS.csv"])
    event_rows, nodes = geo.readback(root, pins, commands.OUT, V454, ["EVENTS.csv", "COMMANDS.csv"])
    _, slots, requests, labels = commands.tables(root, pins)
    wave, refs = sources(root, pins, sites, slots, requests, labels)
    events, sounds = geo.keyed(es, "event"), sel.grouped(sites)
    controls, ordered = binding(events, sel.grouped([x for x in nodes if x["family"] == sel.F]),
                                geo.keyed([x for x in event_rows if x["family"] == sel.F], "event"), sounds, refs)
    matches = overlaps(sounds, wave, refs, ordered, previous)
    tails = tail_report(events, sounds, wave, refs)
    context = stop_context(rows, controls, tails)
    same = [x for x in matches if x["same_slot"]]
    voice = [x for x in matches if x["bus"] == "VOICE"]
    check(len(refs) == 163 and len(matches) == 112 and len(voice) == 102 and len(same) == 22 and
          len(context) == 160 and len(tails) == 168, "different audio coverage")
    summary = dict(family=sel.F, unique_recordings=len(refs), unique_pcm=len({x["pcm_sha256"] for x in refs.values()}),
                   short_sources=sum(bool(x["demux_delta"]) for x in refs.values()), sites=len(sites),
                   nominal_voice=Counter(x["screen"] for x in voice),
                   same_slot=Counter(x["bus"]+":"+x["screen"] for x in same),
                   voice_slot_pairs=Counter(f'{x["a_slot"]}:{x["b_slot"]}' for x in voice),
                   exact_pcm_matches=sum(x["both_pcm_equal"] for x in matches),
                   tails=Counter(x["bus"] for x in tails), tails_with_10ms=Counter(
                       x["bus"] for x in tails if x["blocks_ge_minus48"]),
                   tails_below_floor=Counter(x["bus"] for x in tails if x["peak"] < PEAK),
                   stops_by_position=Counter(z["stop_request"] for z in context),
                   control_rows_with_outside_tail=sum(bool(x["tail_requests_outside_mask"]) for x in context),
                   method="Stereo f32le at 48 kHz. Peak per frame >=1e-4; whole 480-sample blocks RMS >= -48 dBFS. "
                          "Report partial-block peaks too. No silence trimming or event retiming.",
                   scope="Clip energy and same-row control operands only. Not simultaneous game playback or stop samples.",
                   render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(summary, pins, SOURCES=list(refs.values()), INTERSECTIONS=matches,
                               TAILS=tails, SELECTOR_STOPS=context)


def run(root, mode):
    docs = build(root)
    commands.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
