"""Check four single-sample boundaries against complete OGG and whole-program AAC. No file edits."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_collection_layers as layers
from . import audit_native416_held_original_mix as held
from . import audit_native416_held_aac_replay as aac
from .audit_final_media_history import check, sha

geo, fam, trim, SPF = layers.geo, layers.fam, layers.trim, layers.SPF
edl, sound, ogg = layers.edl, layers.audio, layers.audit.prev.ogg
OUT = "native416_boundary_samples_v584_20261216"
V583 = "3AAFA58E8BA929A45534EB9CDB6457CBF37F3C1B48C22023FA96160661777C86"
V559 = "165B4931883C43D0A8BE819711E7FF57F063217DAF24371C033423AFA082A857"
PAIRS = {"ac7205_001": ("10385", "ac7205_003", "10387"), "ac1104_002": ("1095", "ac1104_003", "1096"),
         "ac1104_008": ("1098", "ac1104_009", "1099"), "ac7206_001": ("10404", "ac7206_003", "10406")}


def final_sample(recording, bank):
    h = recording["sha256"]
    x = bank[h]
    path = Path(x["path"])
    raw = path.read_bytes()
    check(sha(raw) == h and path == Path(recording["source"]), "not original OGG")
    _, pages = ogg.unwrap(raw)
    channels, sizes = ogg.modes(pages[0][2]+pages[1][2])
    law = ogg.clock(pages, sizes)
    n = law["eos"]
    check(channels == 2 and n == recording["granule"] == recording["samples"]+1 and
          all(str(v) == x[k] for k, v in law.items()), "EOS mismatch")
    primary = ogg.decode(raw)
    full = ogg.decode(raw, "-flags2", "+skip_manual")
    control = ogg.decode(raw, "-c:a", "libvorbis")
    err = float(np.max(np.abs(primary-control)))
    check(len(primary) == len(control) == n and len(full) == 128+law["available"] and
          np.array_equal(primary, full[128:n+128]) and err < 1e-5 and
          abs(float(primary[-1].max())) < 1e-4 and float(np.abs(primary[-1]).max()) == recording["outside_peak"]
          and primary[-1].any() and control[-1].any(), "unexpected terminal sample")
    return dict(**law, raw_sha256=h, pcm=sha(primary), skip_manual=sha(full), libvorbis=sha(control),
                max_delta=err, tail_l=float(primary[-1, 0]), tail_r=float(primary[-1, 1]))


def bridge(event, a, b, where, n):
    check(event in PAIRS and (a["request"], b["unit"], b["request"]) == PAIRS[event] and
          a["unit"] == event and a["bus"] == b["bus"] == "SE" and
          a["destination_sample"]+a["samples"] == where == b["destination_sample"] < n and
          b["start_sample"] == 0 and a["granule"] == a["samples"]+1 and
          a["policy"] == "single_sub_minus80_sample_outside_editorial_boundary", "ambiguous splice")


def changed_indices(before, after):
    check(before.shape == after.shape and before.ndim == 2 and before.shape[1] == 2 and
          np.isfinite(before).all() and np.isfinite(after).all(), "bad stereo grid")
    return np.flatnonzero((before != after).any(axis=1))


def patch_trial(mix, old, waves, bank, ops, k):
    gain = mix["gain"]
    n = len(old)
    revised = np.zeros_like(old)
    spans, changes = mix["chapters"], []
    for c in mix["cues"]:
        t, size, e = c["destination_sample"], c["samples"], c["unit"]
        wave = waves[c["sha256"]]
        check(len(wave) == c["granule"] and float(np.abs(wave[size:]).max(initial=0)) == c["outside_peak"],
              "unexpected EOS or tail")
        if c["outside_peak"]:
            i, = [j for j, part in enumerate(spans[:-1]) if part["event"] == e]
            boundary = spans[i]["end_frame_exclusive"]*SPF
            other, = [z for z in mix["cues"] if z["destination_sample"] <= boundary <
                      z["destination_sample"]+z["samples"]]
            bridge(e, c, other, boundary, n)
            check(spans[i+1]["event"] == other["unit"] and spans[i+1]["start_frame"]*SPF == boundary,
                  "not next in edit")
            for item in (c, other):
                op, = [z for z in ops if z["event"] == item["unit"] and z["ref20"] == item["request"]]
                check(op["operation"] == "PLAY" and op["nominal_slots_1"] == "3" and
                      op["delay_ms"] == "0" and op["sound_id"] == str(item["sound_id"]), "wrong handoff")
            proof = final_sample(c, bank)
            check(sha(wave) == proof["pcm"], "wrong granule-aligned source")
            changes.append(dict(group=k, event=e, request=c["request"], next_event=other["unit"],
                                next_request=other["request"], sample=boundary, video_frame=boundary//SPF,
                                next_sha256=other["sha256"], nominal_slot=3, auto_extend=False, **proof))
            size += 1
        revised[t:t+size] += wave[:size]
    check(float(np.max(np.abs(revised))) == mix["raw_peak"] and min(1., .8/mix["raw_peak"]) == gain,
          "changed limiter")
    revised *= gain
    check(changed_indices(old, revised).tolist() == [z["sample"] for z in changes] and changes,
          "unrelated master change")
    return revised, changes


def ranges(values):
    if not values:
        return []
    check(values[0] >= 0 and all(a < b for a, b in zip(values, values[1:])), "bad ordinals")
    return [(v[0], v[-1]+1) for v in np.split(np.array(values, dtype=int), np.where(np.diff(values) != 1)[0]+1)]


def compare(k, clock, old, revised, expected_pcm, expected_payload, decoded_hash, cuts):
    n = len(old)
    check(n % SPF == 0 and sha(old) == expected_pcm, "failed to recreate PCM")
    positions = changed_indices(old, revised).tolist()
    check(positions and positions == [q["sample"] for q in cuts], "other sample position")
    buf, payload, prior = aac.transcode(old)
    check(payload == expected_payload, "changed AAC basis")
    padded = ((n+1023)//1024)*1024
    x = aac.decode(buf, padded)
    if decoded_hash:
        check(sha(x) == decoded_hash, "cannot reproduce final delivery decoder output")
    buf, candidate, trial = aac.transcode(revised)
    y = aac.decode(buf, padded)
    diff = changed_indices(x[:n], y[:n])
    changed = [i for i, (a, b) in enumerate(zip(prior, trial, strict=True)) if a != b]
    check(len(prior) == padded//1024+1 and np.max(np.abs(y)) < 1 and
          (bool(changed) == (payload != candidate)), "packet check")
    windows = []
    for j in positions:
        a, b = j-24000, j+24000
        check(0 <= a < j < b <= n, "short test window")
        for mode, pcm, result in (("PRIOR", old, x), ("INCLUDE_EOS", revised, y)):
            h, z = pcm[a:b].astype(float).ravel(), result[a:b].astype(float).ravel()
            coef = float(np.sum(h*z)/np.sqrt(np.sum(h*h)*np.sum(z*z)))
            check(coef > .95, "low correlation around the splice")
            windows.append(dict(group=k, timeline=clock, mode=mode, sample=j, first=a, end=b,
                                cosine=coef, error_rms=aac.rms(z-h), test_only=True))
    summary = dict(group=k, timeline=clock, frames=n//SPF, samples=n, pad=padded-n, changes=len(positions),
                   original_pcm=expected_pcm, included_pcm=sha(revised), original_aac=payload,
                   included_aac=candidate, packets=len(prior), changed_packets=len(changed),
                   first_changed_packet=changed[0] if changed else None, changed_decode_samples=len(diff),
                   first_decode_change=int(diff[0]) if len(diff) else None,
                   last_decode_change=int(diff[-1]) if len(diff) else None,
                   changed_positions_hash=sha(np.asarray(diff, dtype="<i8")), decoded_original=sha(x[:n]),
                   decoded_trial=sha(y[:n]), before_peak=float(np.abs(x).max()), after_peak=float(np.abs(y).max()),
                   max_pcm_difference=float(np.abs(old-revised).max()), apply=False)
    return summary, windows, [dict(group=k, timeline=clock, first=int(a), end=int(b)) for a, b in ranges(changed)]


def build(root):
    pins = {}
    mixes, held_cues, held_files = geo.readback(root, pins, held.OUT, V559, ["MIXES.csv", "CUES.csv", "FILES.csv"])
    ready, = geo.readback(root, pins, layers.audit.draft.hub.OUT, layers.audit.draft.V483, ["FIRST_WATCH.csv"])
    ledger, = geo.readback(root, pins, layers.secondary.cmd.OUT, layers.secondary.prev.V454, ["COMMANDS.csv"])
    parts, = geo.readback(root, pins, layers.mapping.tails.OUT, layers.mapping.V490, ["CHAPTERS.csv"])
    groups, = geo.readback(root, pins, edl.OUT, layers.V582, ["GROUPS.csv"])
    cmds, = geo.readback(root, pins, layers.OUT, V583, ["COMMANDS.csv"])
    check(all(any(x["event"] == e and x["request"] == rq and x["action"] == "IN_EDIT" for x in cmds)
              for e, rq in [("ac7206_001", "10404"), ("ac7206_003", "10406")]), "missing 07 controls")
    pcm, bank, _ = held.audio.fifo.sound_bank(root, pins)
    notes, proof, checks, packets = [], [], [], []
    for k in ("1", "5", "7"):
        if k != "7":
            doc = held.reference(root, pins, k)
            old, journal = held.replay(doc["mix"], pins, pcm, bank, k)
            ref, = [z for z in mixes if z["group"] == k]
            files = [x for x in held_files if x["group"] == k]
            check(ref["hold"] == "True" and len(files) == 3 and
                  all(x["upload"] == "False" and x["hold"] == "True" for x in files) and
                  [q["pcm"] for q in held_cues if q["group"] == k] == [z["pcm"] for z in journal], "changed hold")
            for f in files:
                p = Path(f["delivery"])
                geo.history.link(pins, p, f["sha256"])
                check(held.clock.stream_sha(p, "a:0") == ref["aac"] == f["aac"], "held AAC changed")
            expected_pcm, expected_aac = ref["pcm"], ref["aac"]
        else:
            q, = [z for z in ready if z["group"] == k]
            report, doc = sound.prior_mix(q, pins)
            old, _, _, _ = sound.reconstruct(7, doc["mix"], pins)
            files, _, _ = sound.verify_tracks(7, report, doc, q, pins, old)
            expected_pcm, expected_aac = doc["mix"]["pcm_sha256"], files[0]["aac"]
        mix = doc["mix"]
        waves = {}
        for cue in mix["cues"]:
            if cue["sha256"] not in waves:
                waves[cue["sha256"]] = held.recording(cue, pins, pcm, bank)
        revised, changes = patch_trial(mix, old, waves, bank, ledger, k)
        notes.extend(changes)
        plans = [("ORIGINAL", old, revised, expected_pcm, expected_aac, doc["audio_check"]["decoded_sha256"])]
        if k == "7":
            def compact(data):
                return np.concatenate([data[int(z["first"])*SPF:(int(z["end"])-int(z["removed"]))*SPF]
                                       for z in parts if z["group"] == k])
            plan, = [z for z in groups if z["group"] == k]
            plans.append(("V582", compact(old), compact(revised), plan["pcm"], plan["aac_trial"], None))
        for timeline, left, right, master, payload, decoded in plans:
            row, metrics, modified = compare(k, timeline, left, right, master, payload, decoded, changes)
            proof.append(row)
            checks.extend(metrics)
            packets.extend(modified)
    check(len(notes) == 4 and {z["event"] for z in notes} == set(PAIRS) and len(checks) == 10 and
          [q["changes"] for q in proof] == [1, 2, 1, 1], "partial coverage")
    summary = dict(events=len(notes), distinct_groups=3, test_clocks=len(proof), nominal_slot=3,
                   earlier_ends_in_next_chapter=True, changed_aac_clocks=sum(bool(z["changed_packets"]) for z in proof),
                   render_allowed=False, upload=False, human_approved=False, media_changed=False,
                   scope="In-memory sample-preserving control, not a physical overlap or a playback claim. "
                         "Keep original masters and chapter boundaries until handoff is established.")
    return fam.stages.policy.outputs(summary, pins, ORIGINS=notes, TRIALS=proof, WINDOWS=checks, PACKETS=packets)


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
