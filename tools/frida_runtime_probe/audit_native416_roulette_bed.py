"""Check the held ac4903 comparison against one continuous roulette bed and competing restarts."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_review_audio_replay as replay
from . import repair_ac4903_editorial_control as ctl
from .audit_final_media_history import check, sha

geo, fam, stages, audio = replay.geo, replay.fam, replay.stages, replay.audio
OUT = "native416_roulette_bed_v553_20261216"
SPF = 1600
EDGES = (869, 922, 978, 1010, 1034)
FRAME = 480


def compare(x, y):
    check(x.shape == y.shape and x.ndim == 2 and x.shape[1] == 2, "short stereo window")
    a, b = x.astype("f8").ravel(), y.astype("f8").ravel()
    product = np.sum(a*a)*np.sum(b*b)
    check(np.isfinite(product) and product > 0, "cannot match silence")
    return round(float(np.sum(a*b)/np.sqrt(product)), 7)


def local_check(mix, actual, intro, frame, frames):
    i, n = frame*SPF, frames*SPF
    check(SPF <= i and i+n+SPF <= len(mix) and len(intro) >= n, "invalid window")
    y = actual[i:i+n]
    early, direct, late = [compare(y, mix[i+d:i+d+n]) for d in (-SPF, 0, SPF)]
    from_top = compare(y, intro[:n])
    check(direct > .95 and max(abs(early), abs(late)) < .12 and
          (from_top > .95 if frame == EDGES[0] else abs(from_top) < .05),
          f"discontinuous, ambiguous or restarted at {frame}")
    return dict(first=frame, frames=frames, direct=direct, minus_one=early,
                plus_one=late, restart=from_top, onset=frame == EDGES[0])


def timing(cuts, timeline, routes):
    check(len(routes) == 22 and len(cuts) == 16 and len(timeline) == ctl.N, "comparison scope")
    starts = {u["event"]: int(u["start_frame"]) for u in cuts}
    wheel = set(ctl.ROULETTE)
    successor = "ac4903_008"
    paths = [u["path"].split("|") for u in routes]
    for path in paths:
        check(len([e for e in path if e in wheel]) <= 1 and
              all(starts[a] < starts[b] for a, b in zip(path, path[1:])), "route reversal or fused options")
    check([path[-2] for path in paths if path[-1] == successor] == [ctl.R1], "unverified 018 to 008")
    check([starts[e] for e in (*ctl.ROULETTE, successor)] == [869, 922, 978, 1034], "cut time")
    for pos, event in enumerate((*ctl.ROULETTE, ctl.R3)):
        for f in range(EDGES[pos], EDGES[pos+1]):
            z = timeline[f]
            check(int(z["frame"]) == f and z["event"] == event and z["hold"] == str(pos == 3)
                  and (pos != 3 or z["rgb"] == timeline[1009]["rgb"]), "wrong image over wheel")


def match_captions(calls, subs):
    matches = []
    voice = [z for z in calls if z["bus"] == "VOICE"]
    check(len(subs) == len(voice) and len({(z["event"], z["request"]) for z in subs}) == len(subs),
          "page identity")
    for z in subs:
        x, = [v for v in voice if v["event"] == z["event"] and v["request"] == z["request"]]
        a, b = int(z["new_start"]), int(z["new_end"])
        margin = b*SPF-int(x["end"])
        check(a*SPF == int(x["start"]) < int(x["end"]) and margin >= 0, "voice out of page")
        matches.append(dict(event=z["event"], request=z["request"], first=a, end=b, margin=margin))
    return matches


def levels(x):
    check(x.shape == (FRAME, 2), "short bin")
    power = np.mean(x.astype("f8")**2)
    return round(float(10*np.log10(max(power, 1.e-20))), 5)


def verify_files(root, pins, playback):
    locks = audio.fifo.locks
    index, = geo.readback(root, pins, locks.WATCH, locks.V483, ["GROUPS_BY_EDITION.csv"])
    old = [z for z in index if z["group"] == "23"]
    check(len(old) == 3 and all(z["family"] == "ac4903" and z["status"] == "HOLD" and
          z["approved"] == z["upload"] == "False" and z["frames"] == "4204" for z in old), "held release")
    files = []
    for z in old:
        geo.history.link(pins, Path(z["path"]), z["sha256"])
    for lang in ctl.LANG:
        path = ctl.path_at(root/ctl.OUT, lang)
        t = playback[lang]
        check(t["sha256"] not in {z["sha256"] for z in index} and
              t["media"]["frame_count"] == ctl.N and t["audio"]["end_error_samples"] == 0,
              "comparison is not isolated")
        files.append(dict(group=23, edition=lang, delivery=str(path), sha256=t["sha256"],
                          aac=t["aac"], review=False, upload=False))
    return files, replay.deliver(pins, files)


def build(root):
    pins = {}
    meta, inputs, cuts, grid, routes, calls, subs, playback = geo.readback(root, pins, ctl.OUT, ctl.SUMS,
        ["SUMMARY.json", "INPUTS.json", "CUTS.csv", "TIMELINE.csv", "ROUTES.csv", "AUDIO.csv",
         "SUBTITLES.csv", "PLAYBACK.json"])
    sources, eos = geo.readback(root, pins, ctl.audit.OUT, ctl.V374, ["ROULETTE.csv", "AUDIO_ENDINGS.csv"])
    files, recorded = verify_files(root, pins, playback)
    timing(cuts, grid, routes)
    pages = match_captions(calls, subs)
    check(not meta["approved"] and not meta["publishable"] and len(pages) == 12 and
          meta["shared_1715_beds"] == 1 and meta["frames"] == ctl.N == 3765, "old comparison")
    orig = root/"no_bgm_editions_v265_native416_sample_clock_20261212"/ctl.F/"PRODUCTION_VERIFICATION.json"
    old = geo.pinned(pins, orig, inputs[str(orig)])["mix"]
    roster = Counter((str(q["request_id"]), q["bus"], q["source"]["sha256"]) for q in old["cues"])
    pcm, bank, _ = audio.fifo.sound_bank(root, pins)
    pieces, data = [], []
    for item in calls:
        code, h = item["request"], item["source"]
        a, b = int(item["start"]), int(item["end"])
        wave = pcm(h)
        n = b-a
        key = code, item["bus"], h
        check(roster[key] > 0 and item["bus"] in ("VOICE", "SE") and
              len(wave) == int(bank[h]["eos"]) == n+int(code == "1715") and not wave[n:].any(),
              "unknown source or nonzero omission")
        roster[key] -= 1
        pieces.append((a, wave[:n]))
        data.append(dict(**item, omitted_zero=len(wave)-n, samples=n))
    wheel, = [v for v in calls if v["request"] == "1715"]
    after, = [v for v in calls if v["request"] == "1716"]
    check((int(wheel["start"]), int(wheel["end"]), int(after["start"])) == (1390400, 1654400, 1654400)
          and len(pieces) == 26 and len({x["source"] for x in calls}) == 22 and
          +roster == {("1715", "SE", wheel["source"]): 2}, "different edit")
    mix = replay.compose(ctl.N*SPF, ctl.N*SPF, old["gain"], pieces)
    check(sha(mix) == meta["pcm_sha256"] == ctl.PCM, "PCM drift")
    intro = mix[EDGES[0]*SPF:EDGES[-1]*SPF]
    check(len(sources) == 3 and {t["event"] for t in sources} == set(ctl.ROULETTE)
          and all(t["source"] == wheel["source"] and t["pcm"] == sha(intro) for t in sources)
          and [z["disposition"] for z in eos if z["group"] == "23"] == ["ZERO_EOS"]*3, "bed mismatch")
    exact = replay.payload(mix, 192)
    check(exact == recorded, "AAC replay mismatch")
    decoded = audio.recut.dual.fx.audio(ctl.path_at(root/ctl.OUT, "none"))
    check(0 <= len(decoded)-len(mix) < 1024, "unexpected AAC duration")
    windows = [local_check(mix, decoded, intro, f, n) for f in EDGES for n in (6, 24)]
    bins = []
    for i in range(EDGES[-2]*SPF, EDGES[-1]*SPF, FRAME):
        src = pcm(wheel["source"])[i-EDGES[0]*SPF:i-EDGES[0]*SPF+FRAME]
        bins.append(dict(first_sample=i, source_db=levels(src), mix_db=levels(mix[i:i+FRAME]),
                         delivered_db=levels(decoded[i:i+FRAME])))
    check(len(bins) == 80 and all(q["source_db"] < -48 and q["delivered_db"] < -48 for q in bins)
          and any(q["source_db"] > -100 for q in bins), "signal in hold")
    summary = dict(group=23, series=ctl.F, internal_editions=3, audio_payload=exact,
                   cues=len(calls), unique_sources=22, min_margin=min(q["margin"] for q in pages),
                   tests=len(windows), hold_bins=len(bins), min_direct=min(z["direct"] for z in windows),
                   max_restart=max(abs(z["restart"]) for z in windows if not z["onset"]),
                   max_hold_db=max(z["delivered_db"] for z in bins), render_allowed=False,
                   human_approved=False, upload=False, still_held=True,
                   scope="Internal editorial continuity only; 018 to 008 is not a native edge. "
                         "Low-level tail is not zero. No trim, layer inference or promotion.")
    return stages.policy.outputs(summary, pins, FILES=files, WINDOWS=windows, HOLD=bins, CUES=data, PAGES=pages)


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
