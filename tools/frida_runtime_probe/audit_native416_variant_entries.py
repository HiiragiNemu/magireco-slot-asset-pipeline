"""Compare like-colour S/L branches before editorial deduplication, without re-encoding."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_ac1103_layer_coverage as layers
from .audit_final_media_history import check, sha


dual, geo, history, SPF = layers.dual, layers.geo, layers.history, layers.SPF
OUT = "native416_variant_entries_v358_20261213"
# Explicit v23 chapter identities. Never infer a route from its numeric suffix.
SCOPE = {"ac1102": ("001", "009", "010", "011"), "ac1103": ("001", "008", "009", "010"),
         "ac1104": ("001", "005", "006", "007")}
V357 = "09FE5B54B91E5A41D47AFD0BE832107557009DF39BB0790DEF873E109D32E7A2"


def runs(mask):
    transitions = np.diff(np.asarray([False, *mask, False], dtype=bool))
    return np.flatnonzero(transitions).reshape(-1, 2).tolist()


def pinned_captions(group, report, f, pins):
    out = {}
    for lang in ("ja", "zh"):
        path = Path(group["evidence"]["path"]).parent/f"{f}__{lang}.srt"
        history.link(pins, path, report["captions"]["sidecars"][path.name])
        out[lang] = dual.cap.parse_srt(path)
    return out


def chapter_tracks(x, placements, keys, mix, captions, windows, pins, cache):
    e, a = x["event"], x["start_frame"]
    n = x["end_frame_exclusive"]-a
    rows = [r for r in placements if r["event"] == e]
    check(len(rows) == 4 and len({r["host"] for r in rows}) == 1 and
          all(r["renderer_state"] == "1" and r["width"] == "416" and r["height"] == "232"
              and r["slot"] == "5" and r["child_order"] == "1" for r in rows), "unexpected layer tree")
    ordered = sorted(rows, key=lambda row: -int(row["tag"]))
    planes = [[] for _ in range(n)]
    for row in ordered:
        frames, source = dual.indices(row, n)
        for local, i in zip(frames, source, strict=True):
            planes[local].append((row["screen"], row["rectangle"], row["tag"], keys[row["identity"]][i]))
    check(all([t[0] for t in frame] in (["False"], ["False", "True"]) for frame in planes), "layer order")
    sound = np.zeros((n*SPF, 2), "<f4")
    voices, text, pages = {}, [[] for _ in range(n)], {}
    for cue in [c for c in mix["cues"] if c["unit"] == e]:
        digest = history.link(pins, Path(cue["source"]), cue["sha256"])
        if digest not in cache:
            cache[digest] = dual.fx.source_wave(Path(cue["source"]), cue["granule"])
        wave, d = cache[digest]
        left, length, req = cue["start_sample"], cue["samples"], cue["request"]
        check(len(wave) == cue["granule"] and d == cue["decoder_delta"] and
              a*SPF+left == cue["destination_sample"] and 0 <= left < left+length <= n*SPF, "wave drift")
        end = layers.last_signal(wave, length)
        if cue["bus"] == "VOICE":
            check(cue["basis"] == "parent_frame" and req not in voices and end, "unbound voice")
            voices[req] = dict(start=left, end=left+length, active_end=left+end, sha256=digest)
        else:
            check(cue["bus"] == "SE" and (req != "1039" or end == 0), "bus or silent effect changed")
        sound[left:left+length] += wave[:length]
    sound *= mix["gain"]
    for page in [p for p in windows if p["event"] == e]:
        req = page["requests"]
        left, right = page["start"]-a, page["end"]-a
        check(req not in pages and 0 <= left < right <= n and page["basis"] == "PARENT_RUNTIME_KEY"
              and voices[req]["start"] == left*SPF, "unbound caption")
        pages[req] = (left, right)
        for lang in ("ja", "zh"):
            sub = captions[lang][page["page"]-1]
            check((dual.duo.first_visible(sub["start_ms"]), dual.duo.first_visible(sub["end_ms"])) ==
                  (page["start"], page["end"]), "page drift")
            for j in range(left, right):
                text[j].append((lang, sub["text"]))
    check(voices.keys() == pages.keys(), "unaccounted dialogue")
    frames = list(zip(planes, [sha(sound[i*SPF:(i+1)*SPF]) for i in range(n)], text, strict=True))
    return frames, voices, pages, sound


def boundary(voices, pages, frame):
    return (sorted(k for k, v in voices.items() if v["start"] < frame*SPF < v["end"]),
            sorted(k for k, (a, b) in pages.items() if a < frame < b))


def compare(left, right):
    a, va, pa, _ = left
    b, vb, pb, _ = right
    check(len(a) == len(b) and va.keys() == pa.keys() and vb.keys() == pb.keys(), "mismatched entries")
    diffs = [runs([u[i] != v[i] for u, v in zip(a, b, strict=True)]) for i in range(3)]
    exact = runs([u == v for u, v in zip(a, b, strict=True)])
    check(exact and exact[-1][1] == len(a) and exact[-1][0] > 0, "no distinct pair with a common ending")
    cut = exact[-1][0]
    voices, pages = boundary(va, pa, cut)
    check((voices, pages) == boundary(vb, pb, cut) and all(va[k] == vb[k] for k in voices)
          and all(pa[k] == pb[k] for k in pages), "unpaired boundary")
    return dict(layer_difference=diffs[0], pcm_difference=diffs[1], text_difference=diffs[2],
                common_intervals=exact, repeated_frames=sum(j-i for i, j in exact),
                tail_first=cut, voices_in_progress=voices, subtitles_in_progress=pages, automatic_cut=False)


def audit(root):
    pins = {}
    reference, = geo.readback(root, pins, layers.OUT, V357, ["SUMMARY.json"])
    check(reference["old_layer_samples"] == 4877 and not reference["release_changed"], "wrong control")
    docs, master, _ = geo.prior_edits(root, pins)
    placements, missing = geo.readback(root, pins, geo.OUT, dual.GEOMETRY, ["PLACEMENTS.csv", "ABSENT.csv"])
    required = {f+"_"+k for f, ids in SCOPE.items() for k in ids}
    selected = [x for x in placements if x["event"] in required]
    check(len(selected) == 48 and required <= docs.keys() and
          not any(x["event"] in required for x in missing), "incomplete placement set")
    keys = layers.source_table(root, pins, selected)
    cache, rows, hits = {}, [], []
    for f, ids in SCOPE.items():
        group, report, mix = master[f]
        chapters = mix["chapters"][:4]
        labels = [c["event"] for c in chapters]
        check(labels == [f+"_"+i for i in ids], "entry order")
        text = pinned_captions(group, report, f, pins)
        tracks = [chapter_tracks(c, selected, keys, mix, text, report["captions"]["page_windows"], pins, cache)
                  for c in chapters]
        pcm, trace = dual.fx.remix(root, dual.fx.base()[f])
        check(trace == mix and sha(pcm) == mix["pcm_sha256"] and
              np.array_equal(np.concatenate([t[-1] for t in tracks]), pcm[:chapters[-1]["end_frame_exclusive"]*SPF]),
              "opening PCM disagreement")
        for i, color in enumerate(("wht", "red")):
            short, long = labels[i], labels[i+2]
            title, = {r["name"] for r in selected if r["event"] in (short, long) and r["screen"] == "True"}
            check(title == f+"_lev_title_"+color and tracks[i][1].keys() != tracks[i+2][1].keys(),
                  "title or variant identity")
            rec = compare(tracks[i], tracks[i+2])
            check(rec["voices_in_progress"] and rec["subtitles_in_progress"], "splice evidence changed")
            rows.append(dict(family=f, short=short, long=long, title=title, **rec))
            for req in rec["voices_in_progress"]:
                v = tracks[i][1][req]
                a, b = tracks[i][2][req]
                hits.append(dict(short=short, long=long, request=req, first_common_frame=rec["tail_first"],
                                 voice_start_sample=v["start"], end_sample=v["end"],
                                 remaining_samples=v["end"]-rec["tail_first"]*SPF,
                                 subtitle_first=a, subtitle_end=b, voice_sha256=v["sha256"], automatic_cut=False))
    totals = Counter()
    for row in rows:
        totals[row["family"]] += row["repeated_frames"]
    check(totals == Counter(ac1102=251, ac1103=290, ac1104=236), "variant scope")
    summary = dict(shared_frames_by_family=dict(totals), tested_entries=12, tested_pairs=len(rows),
                   layers=len(selected), sources=len(keys), boundaries_with_live_cues=len(hits),
                   is_runtime_duration=False, automatic_cut=False, changed_media=False, human_approved=False)
    data = {"SUMMARY.json": history.json_bytes(summary), "PAIRS.json": history.json_bytes(rows),
            "BOUNDARIES.csv": history.csv_bytes(hits), "INPUTS.json": history.json_bytes(pins)}
    data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    proof = audit(args.root)
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, proof)
    print(proof["SUMMARY.json"].decode(), sha(proof["SHA256SUMS.txt"]))
