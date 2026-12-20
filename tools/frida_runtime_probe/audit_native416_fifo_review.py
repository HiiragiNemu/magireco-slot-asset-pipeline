"""Test the FIFO projection against existing no-BGM AAC, not device playback."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_fifo_dispatch as fifo
from .audit_final_media_history import check, sha

last, clk, geo, fam = fifo.last, fifo.clk, fifo.geo, fifo.fam
watch, locks = last.watch, last.locks
OUT = "native416_fifo_review_v509_20261216"
V508 = "EC25FE8DFDE04847A201AF7C1E00C2A92D32B4772AECE41D37CFFF78E659E9C6"
V334 = "no_bgm_editions_v334_native416_presentation_grid_20261213"
HELD = {"ac1103": "F01C5EC110B780535B4D261242B289728B0554929B7A866EAD16A75C2AC9E15B",
        "ac1104": "9668C2FDE56A3A2999429205CBB9EE73680C751CF2A52A5B62EA55489BB818A8"}
POSITIONS = {"ac1103_009": 412, "ac1103_010": 622, "ac1104_013": 3167}


def fit(mix, start, end, target, others, alternative=None):
    """Residualize at the editorial origin. The alternative is a competing delay of the same stem."""
    check(0 <= start < end <= len(mix) and target[0] <= start and end <= target[0]+len(target[1]),
          "incomplete measurement")

    def layer(t):
        pos, wave = t
        check(pos >= 0 and wave.ndim == 2 and wave.shape[1] == mix.shape[1] == 2, "invalid cue")
        part = np.zeros_like(mix[start:end])
        i, j = max(pos, start), min(pos+len(wave), end)
        if i < j:
            part[i-start:j-start] = wave[i-pos:j-pos]
        return part

    ref = layer(target)
    companions = [layer(t) for t in others]
    control = sum(companions, np.zeros_like(ref))
    signal = mix[start:end]
    alt_gain = None
    if alternative is not None:
        alt = layer((alternative, target[1]))
        alt_gain = clk.dispatch.isolate([alt, ref, *companions, signal])["gain"]
        companions.append(alt)
    direct = clk.dispatch.isolate([ref, *companions, signal])
    negative = clk.dispatch.isolate([ref, *companions, control])
    check(abs(negative["gain"]) < .00001, "constructed negative contains target")
    return dict(cosine=direct["cosine"], gain=direct["gain"], alternative_gain=alt_gain,
                negative_gain=negative["gain"])


def measurements(mix, frame, end, target, others, windows, alt=None):
    base = frame*1600
    check(0 <= base < end <= len(mix), "chapter exceeds AAC")
    data = {}
    for key, start, stop in windows:
        fit_result = fit(mix[base:end], start, stop, target, others, alt)
        data.update({key+"_"+k: v for k, v in fit_result.items()})
        data[key+"_sample"] = base+start
        data[key+"_end_exclusive"] = base+stop
    return data


def sound_bank(root, pins):
    clocks, = geo.readback(root, pins, clk.base.ogg.OUT, fifo.fade.cmd.delivery.guide.story.audit.V436,
                           ["CLOCKS.csv"])
    bank = geo.keyed(clocks, "sha256")
    by_name = {Path(z["path"]).name: z["sha256"] for z in clocks}
    check(len(bank) == len(by_name) == 2406, "source identity collision")
    cache = {}

    def pcm(h):
        if h not in cache:
            path = Path(bank[h]["path"])
            cache[h] = clk.base.ogg.exact(path, h, int(bank[h]["eos"]))
            pins[str(path)] = h
        return cache[h]
    return pcm, bank, by_name


def shared_aac(pins, bound, files):
    check(Counter(z["edition"] for z in bound) == Counter(("none", "ja", "zh"))
          and len({z["aac_sha256"] for z in bound}) == 1, "different editions or AAC")
    for item in bound:
        path = Path(item["path"])
        check(Path(item["delivery"]).samefile(path), "not a hardlink")
        geo.history.link(pins, path, item["sha256"])
        check(watch.rocket.cap.stream_sha(path, "a:0") == item["aac_sha256"], "changed audio")
        files.append(item)
    return watch.rocket.limit.audio(Path(next(z["path"] for z in bound if z["edition"] == "none")))


def shutter_review(root, pins, pcm, by_name, shutters, files):
    windows, audio = geo.readback(root, pins, last.OUT, fifo.V507, ["WINDOWS.csv", "FILES.csv"])
    watched, = geo.readback(root, pins, locks.WATCH, locks.V483, ["FIRST_WATCH.csv"])
    ops, = geo.readback(root, pins, fifo.matrix.CMD, fifo.matrix.V454, ["COMMANDS.csv"])
    selected = geo.keyed([z for z in shutters if z["status"] == "FIRST_WATCH"], "event")
    covered, out = [], []
    for group in ("4", "22"):
        row, = [z for z in watched if z["group"] == group]
        doc = geo.pinned(pins, Path(row["evidence_path"]), row["evidence_sha256"])
        bound = [dict(family=row["family"], status="FIRST_WATCH", edition=z["edition"], path=z["path"],
                      delivery=z["delivery"], sha256=z["sha256"], aac_sha256=z["aac_sha256"], approved=False)
                 for z in audio if z["group"] == group and z["approved"] == "False"]
        mix = shared_aac(pins, bound, files)
        for win in windows:
            if win["group"] != group:
                continue
            name, frame = win["representative"], int(win["frame"])
            events = win["source_events"].split("|")
            chapter, = [c for c in doc["chapters"] if c["start_frame"] == frame]
            check(last.presentation(group, chapter, {}) == (events, frame) and name == events[0],
                  "unbound interval")
            covered.extend(events)
            projection = selected[name]
            parent = int(projection["parent"])
            ids = {}
            for event in events:
                check(all(selected[event][k] == projection[k] for k in ("parent", "result", "ogg",
                          "slot4_if_normal", "slot3_stop_before_439")), "incompatible alternate")
                se = [z for z in ops if z["event"] == event and z["operation"] == "PLAY" and z["bus"] != "BGM"]
                check(len(se) == 3 and all(z["bus"] == "SE" and int(z["request"]) == parent for z in se),
                      "unaccounted sound")
                source = {int(z["ref20"]): (48*int(z["delay_ms"]), by_name[z["ogg"]]) for z in se}
                check(not ids or source == ids, "different sound in alternate")
                ids = source
            req = int(projection["result"])
            check({k: v[0] for k, v in ids.items()} == {438: 0, 439: 34512, req: 34080}
                  and ids[req][1] == by_name[projection["ogg"]], "wrong result stem")
            target = (34080, pcm(ids[req][1]))
            companions = [(off, pcm(h)) for k, (off, h) in ids.items() if k != req]
            stats = measurements(mix, frame, chapter["end_frame_exclusive"]*1600, target, companions,
                                 (("early", 35200, 59200), ("late", 72000, 96000)), alt=43*800)
            present = all(stats[p+"_cosine"] > .95 and stats[p+"_gain"] > .1 and
                          abs(stats[p+"_alternative_gain"]) < .05 for p in ("early", "late"))
            out.append(dict(group=group, representative=name, source_events="|".join(events), frame=frame,
                            parent=parent, result=req, sha256=ids[req][1], seconds=round((frame*1600+34080)/48000, 6),
                            table_offset=34080, alternate_offset=34400, prior_tail=win["retained"],
                            slot4_if_normal=projection["slot4_if_normal"], result_present=present, **stats,
                            device_observed=False, render=False))
    check(Counter(covered) == Counter(selected.keys()) and len(covered) == 11 and len(out) == 8,
          "review shutter coverage")
    check(all(x["result_present"] and x["prior_tail"] == "True" for x in out)
          and Counter(z["parent"] for z in out) == {464: 2, 465: 2, 466: 2, 467: 2}, "review result drift")
    return out


def held_inputs(root, pins, family, held, files):
    doc = geo.pinned(pins, root/V334/family/"PRODUCTION_VERIFICATION.json", HELD[family])
    ref = doc["source_evidence"]
    source = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    check(source["family"] == doc["family"] == family and source["strict_no_bgm"] and
          not source["publication_approved"] and doc["audio_profile"] == "no_bgm" and
          not (doc["human_approved"] or doc["publishable"] or doc["runtime_exact"]), "hold state drift")
    media = geo.keyed(doc["media"], "edition")
    previous = geo.keyed(source["media"], "edition")
    bound = []
    for h in held:
        if h["family"] != family:
            continue
        lang = h["edition"]
        m, verified = media[lang], doc["checks"][lang]
        check(h["status"] == "HOLD_REVIEW_AND_UPLOAD" and h["sha256"] == m["sha256"]
              and verified["previous_sha256"] == previous[lang]["sha256"]
              and verified["aac"] == source["checks"][lang]["aac_sha256"]
              and (m["width"], m["height"], m["frame_rate"], m["audio_codec"], m["audio_sample_rate"],
                   m["audio_channels"]) == (416, 232, "30/1", "aac", 48000, 2), "unbound held edition")
        bound.append(dict(family=family, status=h["status"], edition=lang, path=m["path"], delivery=h["path"],
                          sha256=m["sha256"], aac_sha256=verified["aac"], approved=False))
    return source["mix"], shared_aac(pins, bound, files)


def same_tick(root, pins, pcm, bank, batches, files):
    held, = geo.readback(root, pins, locks.WATCH, locks.V483, ["HOLDS.csv"])
    pairs, = geo.readback(root, pins, last.OUT, fifo.V507, ["PAIRS.csv"])
    info = {(z["event"], z["slot"]): z for z in pairs if z["kind"] == "TIED_PLAY_NO_WINNER"}
    cache, out = {}, []
    for batch in batches:
        if batch["kind"] != "PLAY_THEN_PLAY":
            continue
        family, event, slot = batch["family"], batch["event"], batch["slot"]
        pair = info.pop((event, slot))
        a, b = pair["a_sha256"], pair["b_sha256"]
        first, second = pcm(a), pcm(b)
        check(np.any(second) and batch["pending_if_normal"] == pair["b_request"], "second not supported")
        disposition = "FIRST_SILENT" if not np.any(first) else (
            "SAME_WAVE" if np.array_equal(first, second) else "DIFFERENT_WAVES")
        record = dict(family=family, event=event, slot=slot, status=batch["status"], fifo=batch["fifo"],
                      conditional=batch["pending_if_normal"], a_sha256=a, b_sha256=b, disposition=disposition,
                      device_observed=False, release=False)
        blank = {p+"_"+k: None for p in ("early", "late") for k in
                 ("cosine", "gain", "alternative_gain", "negative_gain", "sample", "end_exclusive")}
        if event not in POSITIONS:
            check(family == "ac5102" and disposition == "DIFFERENT_WAVES" and
                  batch["status"] == "AUDIENCE_CODE_AUDIT", "unexpected unbound mix")
            out.append(dict(**record, frame=None, cues=None, expected_gain=None, **blank, single_mix=None))
            continue
        if family not in cache:
            cache[family] = held_inputs(root, pins, family, held, files)
        doc, mix = cache[family]
        chapter, = [z for z in doc["chapters"] if z["event"] == event]
        frame = POSITIONS[event]
        start, end = frame*1600, chapter["end_frame_exclusive"]*1600
        check(batch["status"] == "HOLD" and frame == chapter["start_frame"], "wrong chapter")
        cues = [z for z in doc["cues"] if z["destination_sample"] < end
                and z["destination_sample"]+z["samples"] > start]
        all_parts = []
        for cue in cues:
            h, src = cue["sha256"], cue["source"]
            check(cue["bus"] in ("VOICE", "SE") and doc["sources"][src] == h and bank[h]["path"] == src
                  and 0 < cue["samples"] <= cue["granule"] == len(pcm(h)), "different audio source")
            all_parts.append((h, cue["destination_sample"]-start, pcm(h)[:cue["samples"]]))
        target, = [(off, wave) for h, off, wave in all_parts if h == b]
        others = [(off, wave) for h, off, wave in all_parts if h != b]
        check(target[0] == 0 and len(cues) == 7 and sum(h == a and off == 0 for h, off, _ in all_parts) == 1
              and ((family == "ac1103" and disposition == "FIRST_SILENT") or
                   (family == "ac1104" and disposition == "SAME_WAVE" and a == b)), "held cue drift")
        stats = measurements(mix, frame, end, target, others, (("early", 0, 48000), ("late", 48000, 96000)))
        check(single_gain(stats, doc["gain"]), "single-gain evidence changed")
        out.append(dict(**record, frame=frame, cues=len(cues), expected_gain=doc["gain"], **stats, single_mix=True))
    check(not info and len(out) == 13 and len(files) == 12, "incomplete verification")
    return out


def single_gain(stats, expected):
    return expected > 0 and all(stats[p+"_cosine"] > .90 and
                                .90*expected < stats[p+"_gain"] < 1.10*expected for p in ("early", "late"))


def build(root):
    pins, files = {}, []
    batches, shutters = geo.readback(root, pins, fifo.OUT, V508, ["BATCHES.csv", "SHUTTERS.csv"])
    pcm, bank, by_name = sound_bank(root, pins)
    results = shutter_review(root, pins, pcm, by_name, shutters, files)
    ties = same_tick(root, pins, pcm, bank, batches, files)
    flagged = [z for z in results if z["slot4_if_normal"] == "CLEARED_BEFORE_SERVICE"]
    check({z["representative"] for z in flagged} == {"ac0908_010", "ac0911_013"}, "flagged cuts changed")
    summary = dict(chapters=len(results), controls=len(results)-len(flagged), flagged=len(flagged),
                   inspections=[z["seconds"] for z in flagged], ties=dict(Counter(z["disposition"] for z in ties)),
                   earliest_gain_min=min(z["early_gain"] for z in results),
                   control_max_abs_gain=max(abs(z[p+"_alternative_gain"]) for z in results for p in ("early", "late")),
                   held_single_mix=sum(z["single_mix"] is True for z in ties), rechecked_files=len(files),
                   distinct_aac=len({z["aac_sha256"] for z in files}), exact_device_samples=None,
                   scope="Two half-second tests of result SE; two one-second held tests. Each film shares one AAC. "
                         "Comparison with isolated conditional FIFO only. No observation of hardware playback.",
                   human_approved=False, upload=False, render_allowed=False)
    return fam.stages.policy.outputs(summary, pins, FILES=files, RESULTS=results, TIES=ties)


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
