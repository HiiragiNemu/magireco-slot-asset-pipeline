"""One internal editorial comparison. No change to the original events or review hub."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac1103_recording_clock as clock
from .audit_final_media_history import check, file_sha256, sha

dual = clock.device.dual
history, first, SPF = dual.history, dual.duo.first_visible, dual.SPF
OUT = "native416_ac1103_shared_entries_v356_20261213"
V355 = "E3724C955C864A18959E32D7AA1294042390BDF115A453E7DB1F4B0576195E01"
PAIRS = {"ac1103_001": "ac1103_009", "ac1103_008": "ac1103_010"}
HEAD, END, FADE = 30, 91, 480
ALIAS = {(k, "3536"): v for k, v in PAIRS.items()} | {(v, "3533"): k for k, v in PAIRS.items()}
RGB_SHA = "9ED324BFA0549DD577129BB4D49845BE923AB18BA6E4E97A280CA4EA1BD8ACBF"
PCM_SHA = "14184EC5B6266D01ED708F1A5FFEEA2BCF3EA7152CDB2767D02E0DCB6CF3E900"


def spans(chapters):
    table = dual.geo.keyed(chapters, "event")
    order = [k for pair in PAIRS.items() for k in pair]+list(table)[4:]
    check(tuple(table) == dual.original.EDITORIAL_ORDER and set(order) == table.keys()
          and [x["frames"] for x in chapters] == dual.LENGTHS, "wrong event set")
    result, cursor = [], 0
    for event in order:
        old = table[event]
        a = HEAD if event in PAIRS.values() else 0
        b = END if event in PAIRS else old["frames"]
        result.append(dict(event=event, source_first=a, source_end_exclusive=b,
                           start_frame=cursor, end_frame_exclusive=cursor+b-a, frames=b-a,
                           old_first=old["old_first"]+a, v352_first=old["start_frame"]+a))
        cursor += b-a
    check(cursor == 2781, "wrong cut duration")
    return result


def paths(routes, edits):
    order = [x["event"] for x in edits]
    out = []
    for x in routes:
        events = x["events"].split("|")
        retained = [order.index(e)+1 for e in events]
        check(retained == sorted(set(retained)), "broken chronological order")
        needed = set(events)
        for a, b in PAIRS.items():
            if a in events or b in events:
                needed.update([a, b])
        out.append(dict(row=x["row"], source_events=x["events"], primary_spans="|".join(map(str, retained)),
                        spans_including_shared="|".join(str(i+1) for i, e in enumerate(order) if e in needed)))
    check([int(x["row"]) for x in out] == list(range(31)) and len({x["source_events"] for x in out}) == 31
          and {e for x in out for e in x["source_events"].split("|")} == set(order), "route omission")
    return out


def all_runs(keys):
    """All maximal equal diagonals, including disjoint matches of the same pair."""
    offsets = defaultdict(list)
    found = []
    for b, key in enumerate(keys):
        for a in offsets[key]:
            if a and keys[a-1] == keys[b-1]:
                continue
            n = 1
            while b+n < len(keys) and keys[a+n] == keys[b+n]:
                n += 1
            found.append(dict(left=a, right=b, frames=n, overlaps=a+n > b))
        offsets[key].append(b)
    return sorted(found, key=lambda x: (-x["frames"], x["left"], x["right"]))


def keys_for(film, pcm, captions):
    check(len(pcm) == len(film)*SPF and set(captions) == {"ja", "zh"}, "clock mismatch")
    pages = [[] for _ in film]
    for lang in ("ja", "zh"):
        for cue in captions[lang]:
            a, b = first(cue["start_ms"]), first(cue["end_ms"])
            check(0 <= a < b <= len(film), "page outside movie")
            for frame in range(a, b):
                pages[frame].append((lang, cue["text"]))
    return [(sha(x), sha(pcm[i*SPF:(i+1)*SPF]), tuple(pages[i])) for i, x in enumerate(film)]


def frame_pairs(runs):
    # A single run can cross a cut: the white tail and red head touch in v352.
    return {(a+i, b+i) for a, b, n in runs for i in range(n)}


def verify_pairs(keys, chapters):
    table = dual.geo.keyed(chapters, "event")
    expected = set()
    for short, long in PAIRS.items():
        a, b = table[short]["start_frame"], table[long]["start_frame"]
        n = table[short]["frames"]
        check(n == table[long]["frames"], "mismatched variants")
        unique = [i for i in range(n) if keys[a+i] != keys[b+i]]
        check(unique == list(range(HEAD, END)), "noncanonical shared head or tail")
        check(keys[a+END-1][0] != keys[b+END-1][0] and keys[a+HEAD][1] != keys[b+HEAD][1],
              "lost distinction at boundary")
        expected.update([(a, b, HEAD), (a+END, b+END, n-END)])
    runs = all_runs(keys)
    long_runs = [(x["left"], x["right"], x["frames"]) for x in runs if x["frames"] >= HEAD]
    check(frame_pairs(long_runs) == frame_pairs(expected) and len(frame_pairs(expected)) == 290,
          "unaccounted long repeat")
    return runs


def remap(row, delta):
    moved = dict(row)
    for k in ("start_ms", "end_ms"):
        goal = first(row[k])+delta
        ms = (row[k]*30+delta*1000)//30
        if first(ms) != goal:
            ms += 1
        check(ms >= 0 and first(ms) == goal, "page phase")
        moved[k] = ms
    return moved


def pages_for(text, pages, edits):
    lookup = {(p["event"], p["requests"]): i for i, p in enumerate(pages)}
    check(len(pages) == len(lookup) == 33 and all(len(v) == 33 for v in text.values()), "ambiguous subtitles")
    output = {lang: [] for lang in text}
    index, kept = [], {}
    for edit in edits:
        event = edit["event"]
        for i, p in enumerate(pages):
            if p["event"] != event:
                continue
            key = (event, p["requests"])
            target = ALIAS.get(key, event)
            if key in ALIAS:
                j = lookup[target, p["requests"]]
                check(all(lines[i]["text"] == lines[j]["text"] for lines in text.values()), "different alias text")
            else:
                for lang, lines in text.items():
                    cue = lines[i]
                    a, b = first(cue["start_ms"]), first(cue["end_ms"])
                    check(edit["v352_first"] <= a < b <= edit["v352_first"]+edit["frames"], "partial subtitle")
                    output[lang].append(remap(cue, edit["start_frame"]-edit["v352_first"]))
                kept[key] = len(output["ja"])
            index.append(dict(source_page=i+1, event=event, requests=p["requests"], target=target))
    for row in index:
        row["output_page"] = kept[row["target"], row["requests"]]
    check(len(index) == 33 and len(kept) == 29 and {p["output_page"] for p in index} == set(range(1, 30)),
          "subtitle coverage")
    return output, index


def blend(bed, upcoming):
    """End with the last pre-roll sample, never fade the voice at the incoming cut."""
    check(bed.shape == (SPF, 2) and upcoming.shape == (FADE, 2) and np.isfinite(bed).all()
          and np.isfinite(upcoming).all(), "effect alignment")
    joined = bed.copy()
    t = np.linspace(0, 1, FADE, dtype=np.float32)[:, None]
    weight = t*t*(3-2*t)
    joined[-FADE:] = (1-weight)*bed[-FADE:]+weight*upcoming
    check(np.array_equal(joined[-1], upcoming[-1]) and np.array_equal(joined[:-FADE], bed[:-FADE]),
          "effect endpoint")
    return joined


def decode_sources(cues, pins):
    waves = {}
    for c in cues:
        if c["unit"] not in PAIRS and c["unit"] not in PAIRS.values():
            continue
        path = Path(c["source"])
        digest = history.link(pins, path, c["sha256"])
        if digest not in waves:
            waves[digest] = dual.fx.source_wave(path, c["granule"])
        wave, delta = waves[digest]
        check(delta == c["decoder_delta"] and len(wave) == c["granule"] >= c["samples"]
              and not wave[c["samples"]:].any(), "unbound audio tail")
        if c["request"] == "1039":
            check(c["sound_id"] == 4024 and len(wave) == 97635 and not wave.any(), "nonzero extra SE")
    return waves


def effects(cues, waves, length, gain):
    mix = np.zeros((length*SPF, 2), "<f4")
    bed = np.zeros_like(mix)
    for c in cues:
        a, n = c["start_sample"], c["samples"]
        wave = waves[c["sha256"]][0][:n]
        check(0 <= a < a+n <= len(mix), "unbound stem")
        mix[a:a+n] += wave
        if c["bus"] == "SE":
            bed[a:a+n] += wave
        else:
            check(c["bus"] == "VOICE" and (a+n <= HEAD*SPF-FADE or a >= HEAD*SPF)
                  and (a+n <= (END-1)*SPF or a == (END-1)*SPF and c["request"] == "3536"),
                  "voice intersects splice")
    return mix*gain, bed*gain


def joins(chapters, pcm, cues, gain, pins):
    table = dual.geo.keyed(chapters, "event")
    waves = decode_sources(cues, pins)
    beds, result, log = {}, {}, []
    for event in list(PAIRS)+list(PAIRS.values()):
        items = [c for c in cues if c["unit"] == event]
        row = table[event]
        mix, bed = effects(items, waves, row["frames"], gain)
        a = row["start_frame"]*SPF
        check(np.array_equal(mix, pcm[a:a+len(mix)]), "entry remix drift")
        beds[event] = bed
    for short, long in PAIRS.items():
        check(np.array_equal(beds[short], beds[long]), "effect beds differ")
        frame = beds[short][(END-1)*SPF:END*SPF]
        head = beds[long][HEAD*SPF-FADE:HEAD*SPF]
        incoming = pcm[(table[long]["start_frame"]+HEAD)*SPF]
        result[short] = blend(frame, head)
        log.append(dict(short=short, long=long, effect_bed_sha256=sha(beds[short]), fade_samples=FADE,
                        outgoing_local_frame=END-1, incoming_first_frame=HEAD, joined_sha256=sha(result[short]),
                        before_step=float(abs(frame[-1]-incoming).max()),
                        after_step=float(abs(result[short][-1]-incoming).max())))
    return result, log


def sound_ledger(cues, edits):
    """Map each source to one or more output intervals, not a remix recipe."""
    table = dual.geo.keyed(edits, "event")
    inputs = {(x["unit"], x["request"]): x for x in cues}
    check(len(inputs) == len(cues) == 57 and set(ALIAS) <= inputs.keys(), "audio key coverage")
    ledger = []
    reverse = {v: k for k, v in PAIRS.items()}
    for key, x in inputs.items():
        e, req = key
        a, n = x["start_sample"], x["samples"]
        target = ALIAS.get(key, e)
        items = []
        if x["bus"] == "SE" and (e in PAIRS or e in reverse):
            short = reverse.get(e, e)
            long = PAIRS[short]
            if req == "1039":
                check(e == long and a == 0 and n == 97635, "unexpected silent request")
                kind = "SILENT_VERIFIED"
                items = []  # Index only; no invented playback in the short variant.
            else:
                check(a == 0 and n > END*SPF, "unexpected effect length")
                check(all(inputs[t, req]["sha256"] == x["sha256"] and inputs[t, req]["samples"] == n
                          for t in (short, long)), "unpaired effect")
                kind = "SHARED_EFFECT_BED"
                items = [(short, 0, END*SPF), (long, HEAD*SPF, n)]
        else:
            check(x["bus"] in ("SE", "VOICE"), "music in editorial inventory")
            canonical = inputs[target, req]
            check(all(canonical[k] == x[k] for k in ("sha256", "bus", "sound_id", "start_sample", "samples")),
                  "alias source mismatch")
            items = [(target, a, a+n)]
            kind = "EXACT_ALIAS" if e != target else "COMPLETE"
        placements = []
        for span, left, right in items:
            edit = table[span]
            offset = (edit["start_frame"]-edit["source_first"])*SPF
            check(edit["source_first"]*SPF <= left < right <= edit["source_end_exclusive"]*SPF,
                  "truncated sound")
            placements.append(dict(span=span, source_sample=left-a, output_sample=left+offset, length=right-left))
        ledger.append(dict(event=e, request=req, bus=x["bus"], source_sha256=x["sha256"],
                           source_samples=n, mode=kind, coverage=placements))
    check(Counter(x["mode"] for x in ledger) == Counter(COMPLETE=43, EXACT_ALIAS=4, SHARED_EFFECT_BED=8,
                                                       SILENT_VERIFIED=2), "incomplete audio map")
    return ledger


def portions(edits, data, scale):
    return np.concatenate([data[x["v352_first"]*scale:(x["v352_first"]+x["frames"])*scale] for x in edits])


def reshape_masks(masks, edits):
    by_event = dual.geo.keyed(edits, "event")
    adjusted = []
    for event, name, start, mask in masks:
        row = by_event[event]
        a = max(start, row["source_first"])
        b = min(start+len(mask), row["source_end_exclusive"])
        check(a < b, "dropped alpha test")
        adjusted.append((event, name, a-row["source_first"], mask[a-start:b-start]))
    check(len(adjusted) == 8, "alpha count")
    return adjusted


def plan(root):
    film, masks, pcm, chapters, prior, group, report, mix, pins = dual.replay(root)
    check(sha(film) == dual.RGB_SHA and sha(pcm) == dual.PCM_SHA, "source reconstruction drift")
    captions, filters = dual.subtitles(group, report, mix, chapters, pins)
    v352 = root/dual.OUT
    history.link(pins, v352/"SHA256SUMS.txt", clock.device.lookup.V352)
    baseline = {line[66:]: line[:64] for line in (v352/"SHA256SUMS.txt").read_text().splitlines()}
    for name, raw in prior.items():
        check(sha(raw) == baseline[name], "source ledger mismatch: "+name)
        history.link(pins, v352/name, baseline[name])
    for lang, lines in captions.items():
        path = v352/f"ac1103__{lang}.srt"
        history.link(pins, path, baseline[path.name])
        check(dual.cap.parse_srt(path) == lines, "source subtitle mismatch")
    clocks, = dual.geo.readback(root, pins, clock.OUT, V355, ["SUMMARY.json"])
    check(not clocks["automatic_retime"] and not clocks["unix_origin_proven"], "timing decision changed")
    cues = json.loads(prior["CUES.json"])
    edits = spans(chapters)
    routes = paths(history.read(v352/"ROUTES.csv"), edits)
    ledger = sound_ledger(cues, edits)
    text, page_map = pages_for(captions, report["captions"]["page_windows"], edits)
    keys = keys_for(film, pcm, captions)
    before = verify_pairs(keys, chapters)
    bridges, log = joins(chapters, pcm, cues, mix["gain"], pins)
    samples = portions(edits, pcm, SPF)
    for x in edits:
        if x["event"] in PAIRS:
            b = x["end_frame_exclusive"]*SPF
            samples[b-SPF:b] = bridges[x["event"]]
    output = portions(edits, film, 1)
    check(len(output) == 2781 and abs(samples).max() < 1., "cut duration or gain")
    check(sha(output) == RGB_SHA and sha(samples) == PCM_SHA, "editorial master changed")
    post = keys_for(output, samples, text)
    for x in edits:
        i, j, n = x["v352_first"], x["start_frame"], x["frames"]
        limit = n-int(x["event"] in PAIRS)
        check(post[j:j+limit] == keys[i:i+limit] and post[j+n-1][0] == keys[i+n-1][0], "altered retained frame")
        if limit != n:
            check(not post[j+n-1][2], "duplicated boundary subtitle")
    after = all_runs(post)
    check(not any(m["frames"] >= HEAD for m in after), "remaining exact repeat")
    raw = dict(source_frames=len(film), output_frames=len(output), removed_frames=len(film)-len(output),
               removed_pages=4, voice_aliases=4, complete_voice=30, rgb=sha(output), pcm=sha(samples),
               overlap_samples=FADE, rate=30, audio_rate=48000, routes=len(routes), event_spans=len(edits),
               sample_gain=mix["gain"], before_runs=before, after_runs=after,
               status="INTERNAL_COMPARISON_HOLD", automatic_retime=False, release_changed=False)
    proof = {"INPUTS.json": history.json_bytes(pins), "SPLICES.json": history.json_bytes(log),
             "ROUTES.csv": history.csv_bytes(routes), "SPANS.csv": history.csv_bytes(edits),
             "SOUND_MAP.json": history.json_bytes(ledger), "PAGE_MAP.csv": history.csv_bytes(page_map),
             "EDIT.json": history.json_bytes(raw)}
    print("preflight", len(output), len(samples), raw["rgb"], raw["pcm"], log, "post", after[:3], flush=True)
    return output, reshape_masks(masks, edits), samples, edits, proof, group, text, filters


def path_at(folder, lang):
    return folder/f"ac1103_v356_comparison__{lang}.mp4"


def verify(folder, group, film, pcm, masks, edits, text, filters):
    none = path_at(folder, "none")
    files = {lang: dual.probe(path_at(folder, lang), len(film)) for lang in dual.LANG}
    check(len({x["aac"] for x in files.values()}) == 1 and len({x["sha256"] for x in files.values()}) == 3,
          "edition mismatch")
    old, = [Path(x["path"]) for x in group["media"] if x["edition"] == "none"]
    alpha = dual.controls(old, none, film, masks, edits)
    decoded = dual.fx.audio(none)
    score = dual.fx.similarity(pcm, decoded, edits)
    peak = float(abs(decoded).max())
    check(peak < 1., "AAC clipping")
    joins = [dict(start_frame=x["end_frame_exclusive"]-1, end_frame_exclusive=x["end_frame_exclusive"]+1)
             for x in edits if x["event"] in PAIRS]
    transition = dual.fx.similarity(pcm, decoded, joins)
    ref = dual.grid.pix.bottom(none, len(film))
    burned = {k: dual.grid.burn_check(none, ref, path_at(folder, k), filters[k], v, dual.F, k)
              for k, v in text.items()}
    return dict(status="INTERNAL_COMPARISON_HOLD", approved=False, replace_current=False, frames=len(film),
                minimum_cosine=score, splice_minimum_cosine=transition, peak=peak, editions=files, alpha=alpha,
                subtitle_qa=burned, music=0,
                blockers=["editorial splice and repeated phrase require listening", "unbound layer starts and opens",
                          "secondary scenes not established", "audible clock not established",
                          "victory exit point not established"])


def finish(folder, build, data):
    film, masks, pcm, edits, proof, group, text, filters = data
    digests = {}
    for k, v in text.items():
        path = folder/f"ac1103__{k}.srt"
        if build:
            dual.cap.assert_srt_round_trip(path, v)
        check(dual.cap.parse_srt(path) == v, "subtitle readback")
        digests[path.name] = file_sha256(path)
    if build:
        dual.encode(folder, film, pcm, filters, path_for=path_at)
    qa = verify(folder, group, film, pcm, masks, edits, text, filters)
    proof["QA.json"] = history.json_bytes(qa)
    digests.update({path_at(folder, k).name: v["sha256"] for k, v in qa["editions"].items()})
    digests.update({k: sha(v) for k, v in proof.items()})
    proof["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(digests.items())).encode()
    if build:
        history.save(folder, proof)
    check({p.name for p in folder.iterdir()} == set(proof) | set(digests) and
          all((folder/k).read_bytes() == v for k, v in proof.items()), "readback difference")
    print("QA", qa["minimum_cosine"], qa["splice_minimum_cosine"], sha(proof["SHA256SUMS.txt"]))


def run(root, mode):
    folder = root/OUT
    check(mode in ("preflight", "build", "verify"), "invalid mode")
    check(mode != "build" or not folder.exists(), "refuse overwrite")
    check(mode != "verify" or folder.is_dir(), "missing output")
    data = plan(root)
    if mode == "build":
        with TemporaryDirectory(dir=root, prefix=".ac1103_shared_") as tmp:
            stage = Path(tmp)/"checked"
            stage.mkdir()
            finish(stage, True, data)
            check(not folder.exists(), "concurrent build")
            stage.rename(folder)
    if mode == "verify":
        finish(folder, False, data)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", required=True, choices=("preflight", "build", "verify"))
    args = cli.parse_args()
    run(args.root.resolve(strict=True), args.mode)
