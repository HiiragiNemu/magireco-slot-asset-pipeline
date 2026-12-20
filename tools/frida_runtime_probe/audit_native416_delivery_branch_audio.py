"""Compare ac1103's three held soundtracks at actual branch boundaries, not at synthetic joins."""
import argparse
from pathlib import Path

import numpy as np

from . import audit_native416_held_original_mix as held
from . import audit_native416_ranch_side_layers as ranch
from . import repair_ac1103_shared_entries as cut
from .audit_final_media_history import check, sha

geo, fam, stages, clock, audio = held.geo, held.fam, held.stages, held.clock, held.audio
OUT = "native416_delivery_branch_audio_v560_20261216"
V559 = "165B4931883C43D0A8BE819711E7FF57F063217DAF24371C033423AFA082A857"
V352 = "64494FEC9E186C5EBF0E4F681D1715F58DCEF1DBF60FAD48AEB84041F6432109"
V356 = "EBA315E59B0456BBCA195AF7FA425F383AE037C7334747CE7C6A47CDAAB4D69A"
V416 = "6B0054E32828FFEF0E9AA5A3115929B0B9A03D782271A6BDBF923CE66B567C1B"
BOUNDS = "ac1103_secondary_boundaries_v416_20261213"
SPF = 1600


def read_edits(root, pins):
    columns = ["CHAPTERS.csv", "CUES.json", "ROUTES.csv", "QA.json", "SECONDARY_HELD.csv"]
    chapters, cues, old, baseline, secondary = geo.readback(root, pins, cut.dual.OUT, V352, columns)
    chapters = [{k: int(v) if k not in ("event", "pcm_sha256", "rgb_sha256") else v for k, v in z.items()}
                for z in chapters]
    columns = ["SPANS.csv", "ROUTES.csv", "EDIT.json", "SPLICES.json", "SOUND_MAP.json", "PAGE_MAP.csv", "QA.json"]
    saved, routes, edit, splices, sound, pages, qa = geo.readback(root, pins, cut.OUT, V356, columns)
    spans = cut.spans(chapters)
    check([{k: str(v) for k, v in s.items()} for s in spans] == saved and
          cut.paths(old, spans) == routes and cut.sound_ledger(cues, spans) == sound, "different edit")
    cut.dual.validate_audio(cues, pages)
    check(edit["status"] == baseline["status"] == qa["status"] == "INTERNAL_COMPARISON_HOLD"
          and not any((qa["approved"], qa["replace_current"], baseline["human_approved"],
                       baseline["replace_current"], baseline["music"], qa["music"], edit["automatic_retime"],
                       edit["release_changed"])), "internal comparison only")
    return chapters, cues, spans, routes, baseline, qa, splices, edit, secondary


def rebuild(primary, mix, chapters, cues, spans, splices, pins):
    before = []
    for z, old in zip(chapters, mix["chapters"], strict=True):
        a = z["old_first"]*SPF
        b = a+z["frames"]*SPF
        end = old["end_frame_exclusive"]*SPF
        check(z["event"] == old["event"] and a == old["start_frame"]*SPF and b <= end
              and not primary[b:end].any() and sha(primary[a:b]) == z["pcm_sha256"], "active or unbound trim")
        before.append(primary[a:b])
    positions = geo.keyed(chapters, "event")
    for raw, item in zip(mix["cues"], cues, strict=True):
        expected = dict(raw)
        expected["destination_sample"] = positions[raw["unit"]]["start_frame"]*SPF+raw["start_sample"]
        expected["samples"], expected["policy"] = cut.dual.audio_cut(raw)
        check(item == expected, "changed cue")
    base = np.concatenate(before)
    check(sha(base) == cut.dual.PCM_SHA, "incorrect v352 mix")
    bridges, detail = cut.joins(chapters, base, cues, mix["gain"], pins)
    check(detail == splices, "changed entry join")
    trial = cut.portions(spans, base, SPF)
    for z in spans:
        if z["event"] in bridges:
            b = z["end_frame_exclusive"]*SPF
            trial[b-SPF:b] = bridges[z["event"]]
    check(sha(trial) == cut.PCM_SHA, "incorrect v356 mix")
    return base, trial


def compare_files(root, pins, version, path_at, info, track, files):
    folder = root/(cut.OUT if version == 356 else cut.dual.OUT)
    digest = held.ledger.replay.payload(track, 192)
    check(info["frames"]*SPF == len(track) and set(info["editions"]) == {"none", "ja", "zh"}, "edition scope")
    for lang, q in info["editions"].items():
        path = path_at(folder, lang)
        geo.history.link(pins, path, q["sha256"])
        check(q["pts"]["exact"] and not q["audio"]["end_error_samples"] and
              clock.stream_sha(path, "a:0") == q["aac"] == digest, "trial AAC mismatch")
        files.append(dict(version=version, edition=lang, path=str(path), sha256=q["sha256"], frames=info["frames"],
                          aac=digest, hold=True, upload=False))
    return clock.audio(path_at(folder, "none"))


def branch(routes, event, next_edit):
    terminal, next_rows = [], []
    for r in routes:
        seq = r["source_events"].split("|")
        check(len(seq) == len(set(seq)), "ambiguous source sequence")
        if event in seq:
            check(seq[-1] == event, "actual successor needs its own analysis")
            terminal.append(r["row"])
        if next_edit in seq:
            next_rows.append(r["row"])
    check(terminal and next_rows and not set(terminal) & set(next_rows), "unproven alternative")
    return "|".join(terminal), "|".join(next_rows)


def regions(sample, effect, boundary, last):
    check(0 <= sample < boundary and 0 < last <= len(effect)
          and not effect[last:].any() and effect[last-1].any(), "unverified signal extent")
    stop = sample+last
    yield "INSIDE", sample, min(stop, boundary)
    if stop > boundary:
        yield "OTHER_OUTCOME", boundary, stop


def measure(version, decoded, offset, event, event_end, nxt, spans, cues, pcm, wave, bound):
    first = offset+int(bound["secondary_start"])*SPF
    last = int(bound["signal_end_exclusive"])-int(bound["secondary_start"])*SPF
    check(event_end == offset+spans[event]["frames"]*SPF, "edited span changed")
    placed = [(base+z["start_sample"], pcm(z["sha256"])[:z["samples"]], z)
              for name, base in ((event, offset), (nxt, event_end)) for z in cues if z["unit"] == name]
    result, overlaps = [], []
    for label, a, b in regions(first, wave, event_end, last):
        layers = [(p, x) for p, x, _ in placed if p < b and p+len(x) > a]
        test = audio.fifo.fit(decoded, a, b, (first, wave), layers)
        # A weak residual in the unrelated outcome is not evidence that the effect was played there.
        check(abs(test["cosine"]) < .04 and (label != "INSIDE" or abs(test["gain"]) < .002),
              "unexpected secondary match")
        result.append(dict(version=version, event=event, request=bound["request"], region=label,
                           start=a, end=b, samples=b-a, **test, measured_device=False, apply=False))
        for p, x, z in placed:
            left, right = max(a, p), min(b, p+len(x))
            if left >= right:
                continue
            _, nonzero = ranch.sec.hit_counts(0, wave[left-first:right-first], 0, x[left-p:right-p])
            positive = None
            if nonzero:
                others = [(q, y) for q, y in layers if y is not x]+[(first, wave)]
                positive = audio.fifo.fit(decoded, left, right, (p, x), others)["cosine"]
                check(positive > .95, "missing primary signal")
            overlaps.append(dict(version=version, event=event, request=bound["request"], region=label,
                                 other_event=z["unit"], with_request=z["request"], bus=z["bus"],
                                 samples=right-left, both_nonzero=nonzero, primary_cosine=positive,
                                 add=False))
    return result, overlaps


def build(root):
    pins = {}
    chapters, cues, spans, routes, baseline, qa, splices, edit, secondary = read_edits(root, pins)
    bound_rows, conditions = geo.readback(root, pins, BOUNDS, V416, ["BOUNDS.csv", "SUMMARY.json"])
    sources, proof = ranch.read(root, pins, 487, "EFFECTS.csv", "INPUTS.json")
    commands, = ranch.read(root, pins, 454, "COMMANDS.csv")
    waves, requests = ranch.load_effects(root, pins, sources, proof)
    check(not conditions["observed_playback"] and not set(waves) & {z["request"] for z in cues}, "playback changed")
    files, = geo.readback(root, pins, held.OUT, V559, ["FILES.csv"])
    files = [dict(version=316, **{k: row[k] for k in ("edition", "path", "sha256", "frames", "aac", "hold", "upload")})
             for row in files if row["group"] == "2"]
    for row in files:
        path = Path(row["path"])
        geo.history.link(pins, path, row["sha256"])
        check(clock.stream_sha(path, "a:0") == row["aac"], "old audio changed")
    pcm, bank, _ = audio.fifo.sound_bank(root, pins)
    mix = held.reference(root, pins, "2")["mix"]
    original, _ = held.replay(mix, pins, pcm, bank, "2")
    base, trial = rebuild(original, mix, chapters, cues, spans, splices, pins)
    check(edit["pcm"] == sha(trial) and baseline["pcm"] == sha(base) and edit["sample_gain"] == mix["gain"],
          "gain or ledger drift")
    tracks = {316: clock.audio(Path(next(z["path"] for z in files if z["edition"] == "none"))),
              352: compare_files(root, pins, 352, cut.dual.path_at, baseline, base, files),
              356: compare_files(root, pins, 356, cut.path_at, qa, trial, files)}
    table = geo.keyed(spans, "event")
    cuts = geo.keyed(chapters, "event")
    edges, windows, overlap = [], [], []
    for z in bound_rows:
        e, q = z["event"], z["request"]
        wave, source = waves[q]
        old, = [v for v in secondary if v["event"] == e]
        t = table[e]
        nxt = next(v["event"] for v in spans if v["start_frame"] == t["end_frame_exclusive"])
        rows, other = branch(routes, e, nxt)
        check(z["reference_offset"] == str(t["start_frame"]) and old["sample"] ==
              str((t["old_first"]+int(z["secondary_start"]))*SPF) and z["stop_observed"] == z["auto_add"] ==
              old["observed_start"] == old["observed_stop"] == "False" and old["request"] == q
              and int(z["edit"]) == t["frames"] and
              [i.split(":")[0] for i in z["routes"].split("|")] == rows.split("|"), "wrong source clock")
        ops = ranch.sec.root_ops(commands, requests, e, int(source["slot"]))
        end = int(z["secondary_start"])*SPF+int(source["nonzero_end"])
        excess = max(0, end-t["frames"]*SPF)
        check(end == int(z["signal_end_exclusive"]) and excess == int(z["signal_over_edit"]), "unknown tail")
        edges.append(dict(event=e, effect=q, slot=source["slot"], root_ops="|".join(ops), terminal_rows=rows,
                          next_in_edit=nxt, next_rows=other, excess=excess, frames_needed=(excess+SPF-1)//SPF,
                          native_edge=False, stop_known=False, hold=True))
        for version, key in ((316, "old_first"), (352, "start_frame"), (356, "start_frame")):
            grid = table if version == 356 else cuts
            a, b = grid[e][key]*SPF, grid[nxt][key]*SPF
            log, fits = measure(version, tracks[version], a, e, b, nxt, table, cues, pcm, wave, z)
            windows.extend(log)
            overlap.extend(fits)
    conflict = [x for x in overlap if x["region"] == "OTHER_OUTCOME" and x["bus"] == "VOICE"]
    check(len(files) == len(windows) == 9 and len(conflict) == 3 and
          all(z["with_request"] == "3542" and z["samples"] == 22272 for z in conflict), "unresolved join")
    summary = dict(group=2, files=len(files), retained_voice=edit["complete_voice"], versions=list(tracks),
                   joins=len(edges), windows=len(windows), possible_effect_overrun=44672, potential_voice_overlap=22272,
                   max_abs_residual_cosine=max(abs(z["cosine"]) for z in windows),
                   min_primary_cosine=min(z["primary_cosine"] for z in overlap if z["primary_cosine"] is not None),
                   still_held=True, human_approved=False, upload=False, render_allowed=False, media_changed=False,
                   scope="No 947/1040 in these edits. 005 ends the route, 006 is another outcome. Hypothetical "
                         "uninterrupted SE only; playback and stop unknown. 012 to 013 not proven by this test.")
    return stages.policy.outputs(summary, pins, FILES=files, EDGES=edges, WINDOWS=windows, OVERLAP=overlap)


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
