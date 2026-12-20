"""Separate identical words, similar waveforms and distinct conditional screen actions (ac5102)."""
import argparse
from collections import Counter
import itertools
from pathlib import Path

import numpy as np

from . import audit_ac5102_caption_layout as layout
from . import measure_native416_overlap_audio as fx
from .audit_final_media_history import check, sha

geo, fam, bounds = layout.geo, layout.fam, layout.bounds
audio, stage = bounds.audio, bounds.stage
sel = stage.sel
V517 = "21E94DA924E0726C5A7716D5DF04AC7115FC21CAE0D04A3B7058B1ADD2F48101"
OUT = "ac5102_prompt_identity_v518_20261216"
RAW = {
    1727: "A82B54C7488E8FEBD6475045ED4669E63932DF9B34D30B32B57CE13CD73BFFC4",
    1732: "35DB6A3289C742447124C19BB50D21BEE31EE284D90CBE0029988711D647BEBE",
    1736: "4370E40AE7CE4445F65BB61A9A2DB9181110697B7F03F4E96CC1FF37F95D34FB",
    1737: "8BACC60C0CB7219F6F5729E4F24964317795657D68FB2A0377AB0F04EC60472F",
    1738: "9F4EA3886C5C578E781D4FA8B87EB9EA4727D0E09B9D3D71D55AD8BAFC73C637",
    1739: "4878BD2ABB53BC84676F7ADEE026A1410DB6D47970EEF0CDBA2A5D407C640C14",
    1744: "0BBB5EF5FE4697E463C1551F685ABD275D4AB5B73FF62A25AF3D9284653FDF7F",
    1747: "415EBCE7715F8FA01E53AA1455D3379621DCEB4022D405D8C4431316601CC031",
}


def energy(x, y):
    u = x.astype("float64").ravel()
    v = y.astype("float64").ravel()
    a, b = np.sum(u*u), np.sum(v*v)
    check(a > 0 and b > 0 and np.isfinite(a+b), "silent or nonfinite")
    c = np.sum(u*v)
    gain = c/a
    return dict(cosine=round(float(c/np.sqrt(a*b)), 9), gain=round(float(gain), 8),
                residual=round(float(np.sum((v-gain*u)**2)/b), 10))


def compare(x, y, radius=1024):
    """Lag locates y vs x, using only the central L channel for the search. Score both channels."""
    n = min(len(x), len(y))
    check(x.ndim == y.ndim == 2 and x.shape[1] == y.shape[1] == 2 and n > 2*radius > 0,
          "invalid stereo pair")
    match = fx.match_position(x[radius:n-radius], y[:n], radius, radius)
    check(match is not None, "no search signal")
    d = match["lag"]
    a, b = max(0, -d), max(0, d)
    count = min(len(x)-a, len(y)-b)
    u, v = x[a:a+count], y[b:b+count]
    diff = np.max(abs(v-u), axis=1)
    hits = np.flatnonzero(diff > 1e-4)
    return dict(left_samples=len(x), right_samples=len(y), zero_lag=energy(x[:n], y[:n])["cosine"],
                lag=d, bound_hit=abs(d) == radius, overlap=count, **energy(u, v),
                largest_delta=float(diff.max()), above_1e_4=len(hits),
                last_over_1e_4=int(hits[-1]) if len(hits) else None,
                full_equal=len(x) == len(y) and x.tobytes() == y.tobytes(), shift_or_merge=False)


def visible(x, a, y, b):
    """Strong intrinsic differences. Not a model of occlusion, viewport or final GPU output."""
    check(x.shape == y.shape and a.shape == b.shape and x.shape[0] == len(a) and
          x.shape[1]*2 == a.shape[1]*3, "plane shape")
    dy = abs(x[:, :a.shape[1]].astype("i2")-y[:, :a.shape[1]].astype("i2"))
    da = abs(a.astype("i2")-b.astype("i2"))
    bright = (dy > 24) & (a > 64) & (b > 64)
    matte = da > 64
    strong = bright | matte
    return dict(ticks=len(a), significant=int(strong.any(axis=1).sum()), peak_pixels=int(strong.sum(1).max()),
                pixels=int(strong.sum()), luma=int(bright.sum()), alpha=int(matte.sum()))


def pictures(root, pins, layers):
    db = geo.keyed(geo.pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                              "ALL_COMPILED_CRI_MEDIA_PROBES.csv", sel.base.sc.CATALOG), "official_name")
    packs = geo.duo.overlay.containers(pins)
    _, offsets = packs["patch"]
    grouped = sel.grouped(layers, "source")
    films, reports = {}, []
    for idx, digest in RAW.items():
        key = f"patch:{idx}"
        sites = grouped.pop(key)
        name, = {z["name"] for z in sites}
        item = db[name]
        n = int(item["frame_count"])
        check(len(sites) == 30 and n in (36, 48) and all(z["slot"] == "47" and
              int(z["end"])-int(z["first"]) == n for z in sites) and
              (item["width"], item["height"], item["package"], item["package_index"], item["frame_rate"]) ==
              ("512", "288", "patch", str(idx), "30/1"), "layer catalog mismatch")
        start, end = geo.duo.overlay.media.cri.slice_bounds(offsets, idx)
        ref = dict(identity=key, frames=n, width=512, height=288, offset=start, size=end-start)
        color, matte, ids, stats = sel.base.action.effects.planes(packs, ref, digest)
        check(stats["ignored_sfa_packets"] == 0 and len(ids) == n and np.all(matte.max(1) > 0),
              "unexpected stream content")
        films[key] = color, matte, ids
        reports.append(dict(name=name, **stats))
    check(not grouped and sum(len(z[2]) for z in films.values()) == 336, "layer set")
    return films, reports


def paired_views(films):
    out = []
    for left, right in itertools.combinations(audio.prompts.BUTTONS.values(), 2):
        for part, i in [("entry", 2), ("cycle", 3)]:
            x, a, ix = films[f"patch:{left[i]}"]
            y, b, iy = films[f"patch:{right[i]}"]
            out.append(dict(first=left[0], second=right[0], part=part, exact_shared=len(set(ix)&set(iy)),
                            **visible(x, a, y, b)))
    check(len(out) == 12 and all(z["exact_shared"] == 0 and z["significant"] > 0 for z in out),
          "screen differences changed")
    return out


def clock(site, spans, films):
    start, n = int(site["frame"]), int(site["frames"])
    host, = {z["host"] for z in spans if z["role"] == "BUTTON"}
    kind, se, entry, repeat = audio.prompts.BUTTONS[host]
    check((kind, se) == (site["button"], site["se_request"]) and n >= start+84, "button identity")
    ticks = stage.expand(spans, n, "BUTTON", {})
    ids = []
    for k, value in enumerate(ticks):
        if k < start:
            check(value is None, "early button")
            continue
        t = k-start
        key = f"patch:{entry if t < 36 else repeat}"
        frame = t if t < 36 else (t-36) % 48
        check(value == (key, frame), "button clock drift")
        ids.append(films[key][2][frame])
    check(len(ids) == n-start, "short screen")
    return sel.digest((start, ids))


def link_buttons(buttons, spans, films, refs, places, pages):
    bindings = []
    for v in buttons:
        event, speaker = v["event"], v["speaker_code"]
        text = pages.pop(event)
        voice, se = v["voice_request"], v["se_request"]
        check(text["request"] == voice and text["source"] == v["voice_sha256"] and
              text["start"] == v["frame"] and text["speaker"] == speaker and text["render_allowed"] == "False",
              "caption drift")
        for q, slot, bus in ((voice, "29", "VOICE"), (se, "25", "SE")):
            z = places.pop((event, q))
            check(int(z["start"]) == int(v["frame"])*1600 and z["condition"] == "FITS" and
                  z["source_sha256"] == refs[q]["sha256"] and z["pcm_sha256"] == refs[q]["pcm_sha256"] and
                  refs[q]["slot"] == z["slot"] == slot and z["bus"] == bus, "wrong button sound")
        ids = clock(v, spans[event], films)
        bindings.append(dict(event=event, speaker=speaker, kind=v["button"], base=v["base_signature"],
                             body_clock=v["body_clock"], start=v["frame"], sequence=ids,
                             voice=voice, voice_pcm=refs[voice]["pcm_sha256"], se=se, se_pcm=refs[se]["pcm_sha256"],
                             ja=text["ja"], zh=text["zh"], render_allowed=False))
    check(not pages and not places and len(bindings) == 120, "lost sites")
    return bindings


def contrasts(bindings, waves):
    out = []
    for speaker, group in sorted(sel.grouped(bindings, "speaker").items()):
        parts = {}
        for kind, members in sel.grouped(group, "kind").items():
            check(len(members) == 3 and len({(z["voice"], z["se"], z["ja"], z["zh"]) for z in members}) == 1,
                  "changed voice")
            parts[kind] = geo.keyed(members, "base")
        check(len(parts) == 4, "incomplete comparison")
        for a, b in itertools.combinations(sorted(parts), 2):
            left, right = parts[a], parts[b]
            check(left.keys() == right.keys() and all(left[t]["start"] == right[t]["start"] and
                  left[t]["sequence"] != right[t]["sequence"] for t in left), "unaligned events")
            x, y = next(iter(left.values())), next(iter(right.values()))
            u, v = x["voice"], y["voice"]
            same = x["ja"] == y["ja"] and x["zh"] == y["zh"]
            check(same == (a == "oshite_001" and b == "rengeki_002"), "script changed")
            out.append(dict(speaker=speaker, a=a, b=b, first=u, second=v, same_text=same,
                            same_body_clocks=sum(left[t]["body_clock"] == right[t]["body_clock"] for t in left),
                            **compare(waves[u], waves[v])))
    return out


def build(root):
    pins = {}
    first, = geo.readback(root, pins, sel.OUT, audio.prompts.V452, ["FIRST_CYCLE_LAYERS.csv"])
    buttons, = geo.readback(root, pins, audio.prompts.OUT, audio.V453, ["BUTTONS.csv"])
    sources, = geo.readback(root, pins, audio.OUT, bounds.text.gaps.V455, ["SOURCES.csv"])
    layers, = geo.readback(root, pins, stage.film.OUT, stage.V457, ["LAYER_RUNS.csv"])
    pl, = geo.readback(root, pins, stage.prev.OUT, stage.V461, ["PLACEMENTS.csv"])
    captions, = geo.readback(root, pins, layout.OUT, V517, ["PAGES.csv"])
    places = bounds.text.gaps.index([z for z in pl if z["slot"] in ("25", "29")], "event", "request")
    pages = geo.keyed([z for z in captions if z["role"] == "BUTTON"], "event")
    refs = geo.keyed(sources, "request")
    films, reports = pictures(root, pins, [z for z in first if z["slot"] == "47"])
    comparisons = paired_views(films)
    data = link_buttons(buttons, sel.grouped(layers), films, refs, places, pages)
    sounds = sorted({z[k] for z in data for k in ("voice", "se")}, key=int)
    check(len(sounds) == len({refs[q]["pcm_sha256"] for q in sounds}) == 44, "new PCM equivalence")
    waves = {q: bounds.load_wave(refs[q], pins) for q in sounds}
    pairs = contrasts(data, waves)
    se = [dict(first=a, second=b, **compare(waves[a], waves[b])) for a, b in
          itertools.combinations([q for q in sounds if refs[q]["slot"] == "25"], 2)]
    same = [z for z in pairs if z["same_text"]]
    other = [z for z in pairs if not z["same_text"]]
    check(len(pairs) == 60 and len(same) == 10 and len(se) == 6 and
          all(not z["full_equal"] for z in pairs+se), "pair population")
    summary = dict(events=len(data), body_groups=len({z["base"] for z in data}),
                   complete_signatures=len({(z["base"], z["body_clock"], z["sequence"],
                                             z["voice_pcm"], z["se_pcm"]) for z in data}),
                   views=len(reports), decoded=sum(z["frames"] for z in reports), intrinsic_pairs=len(comparisons),
                   voice_pairs=len(pairs), same_words=len(same), different_words=len(other),
                   same_words_lags=Counter(z["lag"] for z in same),
                   same_words_min=min(z["cosine"] for z in same), same_words_max=max(z["cosine"] for z in same),
                   controls_max=max(z["cosine"] for z in other), se_pairs=len(se),
                   se_min=min(z["cosine"] for z in se), se_last_difference=max(z["last_over_1e_4"] for z in se),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Conditional action identity, not proof of layer activation. No retiming, "
                   "removal, new language versions or inferred chapter count.")
    check(summary["complete_signatures"] == 120 and summary["body_groups"] == 30, "changed identity count")
    return fam.stages.policy.outputs(summary, pins, SITES=data, MEDIA=reports, INTRINSIC=comparisons,
                                     VOICE=pairs, SE=se)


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
