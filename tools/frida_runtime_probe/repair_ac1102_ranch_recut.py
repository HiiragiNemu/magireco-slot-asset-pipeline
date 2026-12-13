"""An internal, reversible edit of the existing ranch longform. Never writes CURRENT."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac1102_ranch_replay as ranch
from .audit_final_media_history import check, file_sha256, read, sha

dual, history, shared, SPF = ranch.dual, ranch.history, ranch.shared, ranch.SPF
OUT = "native416_ranch_recut_v361_20261213"
V360 = "73F5C746C47A4276C954F40C88391C51AB05304951253669D53491E4070B6253"
ORDER = [f"ac1102_{i:03}" for i in (1, 10, 9, 11, 2, 12, 13, 3, 4, 5, 8, 6, 7, 14, 15)]
TITLES = {"ac1102_001": "ac1102_010", "ac1102_009": "ac1102_011"}
BEDS = {"ac1102_001": "1035", "ac1102_009": "1036"}
FADE = 480
RGB = "5E6310F06827847E86E7B11D37139DEC48319097FFD3BB5E2EC00D9FDCE0EA57"
PCM = "F2F34AF5A6497C4E64469C012446AB2ACF6D174A262E647A043FDF9B0F512E25"


def edits_for(old):
    table = dual.geo.keyed(old, "event")
    end, cut = 0, []
    check(set(table) == set(ORDER), "event inventory")
    for event in ORDER:
        c = table[event]
        n = c["end_frame_exclusive"]-c["start_frame"]
        k = n
        if event in ranch.PAIR:
            other, k, first, count = ranch.PAIR[event]
            check(k+count == n and ORDER.index(other) == ORDER.index(event)+1
                  and first+count <= table[other]["end_frame_exclusive"]-table[other]["start_frame"], "alias span")
        cut.append(dict(event=event, old_first=c["start_frame"], old_frames=n, frames=k,
                        source_first=0, source_end_exclusive=k, start_frame=end, end_frame_exclusive=end+k))
        end += k
    check(end == 3527 and sum(x["old_frames"] for x in cut) == 4091, "edit length")
    return cut


def forward(routes, cut):
    order = [c["event"] for c in cut]
    out = []
    for row in routes:
        events = row["events"].split("|")
        check(ranch.chronological(events, order), f"backwards route {row['row']}")
        out.append(dict(row=row["row"], events=row["events"], v23_forward=row["v23_forward"],
                        chapters="|".join(str(order.index(e)+1) for e in events), forward=True))
    check([int(x["row"]) for x in out] == list(range(31)), "incomplete rows")
    return out


def address_map(cut):
    """For every v23 frame name the one retained frame holding its picture."""
    table = dual.geo.keyed(cut, "event")
    mapping = [None]*4091
    for e, c in table.items():
        for i in range(c["old_frames"]):
            target, local = e, i
            if i >= c["frames"]:
                target, a, b, n = ranch.PAIR[e]
                check(0 <= i-a < n, "outside shared tail")
                local = b+i-a
            row = table[target]
            old = c["old_first"]+i
            check(0 <= old < len(mapping) and mapping[old] is None and 0 <= local < row["frames"], "bad mapping")
            mapping[old] = dict(event=e, frame=i, target=target, local=local, old=old,
                                picture_from=row["old_first"]+local, new=row["start_frame"]+local)
    check(None not in mapping and {m["new"] for m in mapping} == set(range(3527))
          and sum(m["old"] != m["picture_from"] for m in mapping) == 564, "picture coverage")
    return mapping


def underlying(schedule, keys, cut, mapping):
    by_event = dual.geo.keyed(cut, "event")
    stacked = [[] for _ in mapping]
    expected = {(i, j) for i, seq in keys.items() for j in range(len(seq))}
    seen, net = set(), set()
    for x in schedule:
        c = by_event[x["event"]]
        frames, samples = dual.indices(x, c["old_frames"])
        check(sha(np.column_stack((frames, samples)).astype("<i4")) == x["frame_map_sha256"], "clock drift")
        layer = tuple(x[k] for k in ("slot", "child_order", "tag", "screen", "renderer_state", "rectangle",
                                     "width", "height", "node_flags"))
        for dest, source in zip(frames.tolist(), samples.tolist(), strict=True):
            i = x["identity"]
            stack = stacked[c["old_first"]+dest]
            stack.append((layer, source, keys[i][source]))
            seen.add((i, source))
            if dest < c["frames"]:
                net.add((i, source))
    check(expected == seen and expected-net == {("main:2517", j) for j in range(137, 450)}, "lost source")
    for row in mapping:
        a, b = row["old"], row["picture_from"]
        check(stacked[a] and stacked[a] == stacked[b], f"hidden layer differs at {a}")
        row.update(layers=len(stacked[a]))
    return dict(placements=len(schedule), sources=len(keys), original_positions=len(expected),
                direct_positions=len(net), equivalent_positions=len(expected-net),
                layer_samples=sum(map(len, stacked)), retained_samples=sum(x["layers"] for x in mapping
                if x["event"] == x["target"]), alias="main:2517[137:450] -> main:2515[137:450]")


def fade_effect(bed):
    check(len(bed) > FADE and np.isfinite(bed).all(), "short or invalid bed")
    t = np.linspace(1, 0, FADE, dtype=np.float32)
    bed[-FADE:] *= (t*t*(3-2*t))[:, None]


def remaster(mix, old_pcm, cut, pins):
    """Reproduce the pinned old PCM, then move whole calls rather than cutting the mix."""
    table = dual.geo.keyed(cut, "event")
    calls = {(x["unit"], x["request"]): x for x in mix["cues"]}
    check(len(calls) == 54, "duplicate cue")
    pcm = np.zeros((3527*SPF, 2), dtype="<f4")
    prior = np.zeros_like(old_pcm)
    ledger, cache = [], {}
    for (e, request), c in calls.items():
        row, pos, count = table[e], c["start_sample"], c["samples"]
        path = Path(c["source"])
        digest = history.link(pins, path, c["sha256"])
        if digest not in cache:
            cache[digest] = dual.fx.source_wave(path, c["granule"])
        wave, delta = cache[digest]
        check(delta == c["decoder_delta"] and len(wave) == c["granule"] >= count and not wave[count:].any(),
              "unverified decoder tail")
        if request == "1039":
            check(not wave.any() and c["sound_id"] == 4024 and count == 97635, "nonzero optional effect")
        orig = row["old_first"]*SPF+pos
        check(c["destination_sample"] == orig and 0 <= pos < pos+count <= row["old_frames"]*SPF, "old clock")
        prior[orig:orig+count] += wave[:count]
        target, used, status = e, count, "whole"
        if e in TITLES and request in (BEDS[e], "4024"):
            target = TITLES[e]
            ref = calls[target, request]
            check(all(c[k] == ref[k] for k in ("start_sample", "bus", "sha256", "samples", "sound_id")),
                  "different alias source")
            if request == "4024":
                check(c["bus"] == "VOICE" and (pos, count) == (69*SPF, 79851), "wrong shared line")
                used, status = 0, "whole_line_at_partner"
            else:
                check(c["bus"] == "SE" and pos == 0, "not a title effect")
                used, status = row["frames"]*SPF, "short_fade_full_at_partner"
        elif e == "ac1102_005" and request == "1062":
            check(c["bus"] == "SE" and pos == 0 and count == 315260 and wave[280511].any()
                  and not wave[280512:].any(), "nonzero cattle tail")
            used, status = row["frames"]*SPF, "trailing_zeros_only"
        if used:
            check(0 < used <= count and pos+used <= row["frames"]*SPF, "cut through cue")
            if e in TITLES and c["bus"] == "VOICE":
                check(pos+used <= row["frames"]*SPF-FADE, "speech during fade")
            start = row["start_frame"]*SPF+pos
            part = wave[:used].copy()
            if status == "short_fade_full_at_partner":
                fade_effect(part)
            pcm[start:start+used] += part
        ledger.append(dict(**c, action=status, assigned_samples=used, assigned_start=start if used else None,
                           full_source_event=target, full_source_start=table[target]["start_frame"]*SPF+pos,
                           fade_samples=FADE if status == "short_fade_full_at_partner" else 0))
    prior *= mix["gain"]
    pcm *= mix["gain"]
    check(np.array_equal(prior, old_pcm) and np.isfinite(pcm).all() and abs(pcm).max() < 1, "mix drift")
    check(Counter(x["bus"] for x in ledger if x["assigned_samples"]) == Counter(VOICE=31, SE=21)
          and Counter(x["action"] for x in ledger) == Counter(whole=49, whole_line_at_partner=2,
          short_fade_full_at_partner=2, trailing_zeros_only=1), "unaccounted sound")
    return pcm, ledger


def move_pages(pages, original, cut):
    text = {k: [] for k in ("ja", "zh")}
    table = dual.geo.keyed(cut, "event")
    ledger = []
    for row in cut:
        e = row["event"]
        for i, p in enumerate(pages):
            if p["event"] != e:
                continue
            a, b = p["start"]-row["old_first"], p["end"]-row["old_first"]
            target = TITLES[e] if e in TITLES and p["requests"] == "4024" else e
            new = table[target]
            check(0 <= a < b <= new["frames"], "page outside edit")
            if e != target:
                j, = [k for k, q in enumerate(pages) if q["event"] == target and q["requests"] == "4024"]
                check((a, b) == (69, 129) == (pages[j]["start"]-new["old_first"], pages[j]["end"]-new["old_first"])
                      and all(original[l][i]["text"] == original[l][j]["text"] for l in text), "caption alias drift")
            else:
                for lang, dest in text.items():
                    cue = shared.remap(original[lang][i], row["start_frame"]-row["old_first"])
                    check((not dest or dest[-1]["end_ms"] <= cue["start_ms"])
                          and shared.first(cue["start_ms"]) == row["start_frame"]+a
                          and shared.first(cue["end_ms"]) == row["start_frame"]+b, "page drift")
                    dest.append(cue)
            ledger.append(dict(**p, target=target, alias=e != target, new_first=new["start_frame"]+a,
                               new_stop=new["start_frame"]+b))
    check(len(ledger) == 36 and all(len(cues) == 34 for cues in text.values())
          and sum(p["requests"] == "4046" for p in ledger) == 4, "page inventory")
    return text, ledger


def compare_keys(mapping, before, after):
    for m in mapping:
        oi, anchor, new = m["old"], m["picture_from"], m["new"]
        check(before[oi] == before[anchor] and before[oi][0] == after[new][0], f"incorrect picture alias {oi}")
        shifted = m["event"] in TITLES and 69 <= m["frame"] < 80
        if shifted:
            check(before[oi][2] and not after[new][2], "shared page not removed")
        else:
            check(before[oi] == after[new], f"unplanned sound or text change at {oi}")
        m["title_phrase_reassigned"] = shifted
    check(sum(m["title_phrase_reassigned"] for m in mapping) == 22, "title scope")


def plan(root):
    evidence, old, masks, sound, captions, report, mix, group, pins = ranch.replay(root)
    folder = root/ranch.OUT
    check(sha(evidence["SHA256SUMS.txt"]) == V360
          and all((folder/k).read_bytes() == v for k, v in evidence.items()), "v360 drift")
    history.link(pins, folder/"SHA256SUMS.txt", V360)
    chapters = [dict(c, frames=c["end_frame_exclusive"]-c["start_frame"], old_first=c["start_frame"])
                for c in mix["chapters"]]
    cut = edits_for(chapters)
    routes = forward(read(folder/"ROUTES.csv"), cut)
    frames = address_map(cut)
    coverage = underlying(read(folder/"SCHEDULE.csv"), ranch.source_keys(read(folder/"SOURCES.csv")), cut, frames)
    source_text, filters = dual.subtitles(group, report, mix, chapters, pins, family=ranch.F)
    check(captions == source_text, "source captions")
    text, pages = move_pages(report["captions"]["page_windows"], captions, cut)
    pcm, ledger = remaster(mix, sound, cut, pins)
    before = shared.keys_for(old, sound, captions)
    film = np.empty((3527, 232, 416, 3), dtype="u1")
    for row in cut:
        a = row["old_first"]
        film[row["start_frame"]:row["end_frame_exclusive"]] = old[a:a+row["frames"]]
    del old
    after = shared.keys_for(film, pcm, text)
    compare_keys(frames, before, after)
    runs = shared.all_runs(after)
    longest = max((x["frames"] for x in runs), default=0)
    check(longest == 5 and sha(film) == RGB and sha(pcm) == PCM, "preflight drift")
    summary = dict(status="INTERNAL_COMPARISON_HOLD", approved=False, current_changed=False, family=ranch.F,
                   routes=len(routes), events=len(cut), original_frames=len(before), frames=len(after),
                   merged_frames=564, maximum_shared_frames=longest, coverage=coverage, voices=31, effects=21,
                   pages_per_language=34, gain=mix["gain"], raw_pcm_sha256=PCM, raw_rgb_sha256=RGB,
                   not_a_single_session=True, unverified_listening=["4036", "4043", "4044", "4046"])
    print("PLAN", summary, flush=True)
    proof = {"INPUTS.json": history.json_bytes(pins), "EDIT.json": history.json_bytes(summary),
             "SPANS.csv": history.csv_bytes(cut), "FRAME_MAP.csv": history.csv_bytes(frames),
             "ROUTES.csv": history.csv_bytes(routes), "CUES.json": history.json_bytes(ledger),
             "PAGES.csv": history.csv_bytes(pages), "RUNS.json": history.json_bytes(runs),
             "MUSIC_EXCLUDED.json": evidence["MUSIC_EXCLUDED.json"]}
    return film, shared.reshape_masks(masks, cut), pcm, cut, proof, group, text, filters


def path_at(folder, lang):
    return folder/f"ac1102_v361_comparison__{lang}.mp4"


def verify(folder, group, film, pcm, masks, edits, text, filters):
    none = path_at(folder, "none")
    files = {lang: dual.probe(path_at(folder, lang), len(film)) for lang in dual.LANG}
    check(len({x["aac"] for x in files.values()}) == 1 and len({x["sha256"] for x in files.values()}) == 3,
          "edition mismatch")
    old, = [Path(x["path"]) for x in group["media"] if x["edition"] == "none"]
    alpha = dual.controls(old, none, film, masks, edits, prior_frames=4091, prior_bright_min=1000)
    decoded = dual.fx.audio(none)
    score = dual.fx.similarity(pcm, decoded, edits)
    peak = float(abs(decoded).max())
    check(peak < 1., "AAC clipping")
    joins = [dict(start_frame=x["end_frame_exclusive"]-1, end_frame_exclusive=x["end_frame_exclusive"]+1)
             for x in edits if x["event"] in ranch.PAIR]
    transition = dual.fx.similarity(pcm, decoded, joins)
    ref = dual.grid.pix.bottom(none, len(film))
    burned = {k: dual.grid.burn_check(none, ref, path_at(folder, k), filters[k], v, ranch.F, k)
              for k, v in text.items()}
    return dict(status="INTERNAL_COMPARISON_HOLD", approved=False, replace_current=False, frames=len(film),
                minimum_cosine=score, splice_minimum_cosine=transition, peak=peak, editions=files, alpha=alpha,
                subtitle_qa=burned, music=0,
                blockers=["two title cuts and four draft voice transcriptions require listening",
                          "ten unresolved add references; draw order and secondary scenes unconfirmed",
                          "unkeyed 008 voice and device sound onset not confirmed",
                          "014 to 015 effect carry and victory exit not established"])


def finish(folder, build, data):
    film, masks, pcm, edits, proof, group, text, filters = data
    digests = {}
    for k, v in text.items():
        path = folder/f"ac1102__{k}.srt"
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
        with TemporaryDirectory(dir=root, prefix=".ac1102_recut_") as tmp:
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
