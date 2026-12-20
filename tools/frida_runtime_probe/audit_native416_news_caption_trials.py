"""Two noninterchangeable caption clocks for held ac7205: corrected 21 chapters and a 17-unit plan."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from . import audit_native416_news_mix_conservation as mix
from . import audit_native416_review_dialogue_trial as masks
from .audit_final_media_history import check, sha

geo, fam, stages, clocks = mix.geo, mix.fam, mix.stages, mix.clocks
plan, SPF = mix.plan, mix.SPF
pg = masks.pg
OUT = "native416_news_caption_trials_v572_20261216"
V571 = "7B80774A2DC04E62F148C1879274BE6D3E20E211B58347BE4A927C40A7AC0723"
N = {"ORIGINAL": 3827, "PLAN_ONLY": 3125}


def mapped(z, visual, fit):
    """Map all nine pages, even those with no standalone projected occurrence."""
    start, stop, at, until = [int(visual[k]) for k in ("start", "end", "out", "stop")]
    first, end = int(z["first"]), int(z["trial_end"])
    check(start <= first < end <= stop and int(z["chapter_end"]) == stop and
          stop-start == until-at and z["event"] == visual["original"], "page not inside its original body")
    a, b = first-start+at, end-start+at
    check((fit["unit"], fit["bus"], fit["request"], fit["sha256"]) ==
          (visual["unit"], "VOICE", z["request"], z["voice_sha256"]) and
          int(fit["first"]) == a*SPF and int(fit["end"])-a*SPF == int(z["voice_samples"]) and
          b*SPF-int(fit["end"]) == int(z["trial_slack"]) >= 0, "projected voice mismatch")
    return dict(source=z["event"], source_page=int(z["page"]), request=z["request"], primary=visual["unit"],
                original_first=first, original_end=end, previous_end=int(z["end"]), mapped_first=a, mapped_end=b,
                slack=int(z["trial_slack"]), keep=visual["role"] == "KEEP",
                ja_sha256=z["ja_sha256"], zh_sha256=z["zh_sha256"])


def merge(pages, expected):
    direct = geo.keyed([z for z in pages if z["keep"]], "primary")
    check(direct.keys() == expected.keys(), "missing or extra body")
    for row in pages:
        unit = row["primary"]
        target, ref = direct[unit], expected[unit]
        check(all(row[k] == target[k] for k in ("request", "mapped_first", "mapped_end", "slack",
                                                "ja_sha256", "zh_sha256")), "nonmatching alias")
        check((int(ref["start"]), int(ref["end"]), ref["request"], ref["ja_sha256"], ref["zh_sha256"]) ==
              (row["mapped_first"], row["mapped_end"], row["request"], row["ja_sha256"], row["zh_sha256"]),
              "prior projection mismatch")
    return sorted(direct.values(), key=lambda z: z["mapped_first"])


def script(tmp, records, profile, lang, style, fonts, mode):
    frames = N[mode]
    first, end = ("original_first", "original_end") if mode == "ORIGINAL" else ("mapped_first", "mapped_end")
    track, intervals, cues = [], [], []
    for z in records:
        a, b = z[first], z[end]
        check(0 <= a < b <= frames and (not intervals or intervals[-1][1] <= a), "overlap or end past film")
        intervals.append((a, b))
        item = profile[z["source_page"]-1]
        check(sha(item["text"].encode()) == z[lang+"_sha256"] and
              (item["first"], item["end"]) == (z["original_first"], z["previous_end"]), "wrong text or onset")
        track.append(item)
        cues.append(dict(text=item["text"], start_ms=masks.trial.ms(a), end_ms=masks.trial.ms(b)))
    return masks.check_srt(tmp, track, cues, intervals, frames, style, fonts), sum(b-a for a, b in intervals)


def build(root):
    pins = {}
    files, slots, baseline = plan.sound.binding(root, pins)
    old, windows = geo.readback(root, pins, plan.captions.OUT, plan.V569, ["FILES.csv", "PAGES.csv"])
    pieces, = geo.readback(root, pins, plan.OUT, mix.V570, ["MAP.csv"])
    projected, = geo.readback(root, pins, *clocks.V440, ["PAGES.csv"])
    summary, fits, refs = geo.readback(root, pins, mix.OUT, V571, ["SUMMARY.json", "FITS.csv", "FILES.csv"])
    check(files == old == refs and summary["still_held"] and not summary["render_allowed"] and
          summary["frames"] == N["PLAN_ONLY"] and int(slots["none"]["frames"]) == N["ORIGINAL"], "clock mixup")
    voices = geo.keyed([z for z in fits if z["bus"] == "VOICE"], "unit")
    body = geo.keyed([z for z in pieces if z["role"] != "SHARED_PICTURE_NOT_CLOCK"], "original")
    source = [mapped(z, body[z["event"]], voices[body[z["event"]]["unit"]]) for z in windows]
    shorter = merge(source, geo.keyed(projected, "event"))
    check(len(source) == 9 and len(shorter) == len(voices) == 5 and
          [(z["source_page"], z["previous_end"]-z["original_end"]) for z in source
           if z["previous_end"] != z["original_end"]] == [(3, 1), (5, 1)], "page changes")
    group, doc, master = geo.prior_edits(root, pins)[1]["ac7205"]
    check(baseline == master and all(z["sha256"] == slots[z["edition"]]["sha256"]
                                    for z in group["media"]), "unrelated timeline")
    pages = [dict(z, first=int(z["first"]), end=int(z["end"])) for z in windows]
    tracks = plan.captions.attach(Path(group["evidence"]["path"]), pins, doc, pages)
    style, fonts = pg.resources(root, pins)
    bindings, blobs, bounds = [], {}, []
    with TemporaryDirectory() as td:
        tmp = Path(td)
        for lang in pg.LANG:
            profile = tracks[lang]
            native, wide = [pg.probe(tmp, profile, style, fonts, pad) for pad in (0, pg.PAD)]
            for i, (z, a, b) in enumerate(zip(profile, native, wide, strict=True), 1):
                shape = pg.measure(a, b)
                check(shape["lost"] == 0 and shape["y0"] >= 152, "clipped caption or untested rows")
                z.update(shape)
                bounds.append(dict(edition=lang, page=i, **shape))
            for mode, records in (("ORIGINAL", source), ("PLAN_ONLY", shorter)):
                raw, visible = script(tmp, records, profile, lang, style, fonts, mode)
                attached = mode == "ORIGINAL"
                check(visible == (1173 if attached else 628), "caption frame count")
                name = f"INTERNAL_ac7205_{mode}_{N[mode]}f__{lang}.srt"
                blobs[name] = raw
                bindings.append(dict(clock=mode, edition=lang, frames=N[mode], pages=len(records),
                                     visible=visible, srt=name, sha256=sha(raw),
                                     use_with_none=slots["none"]["path"] if attached else "",
                                     none_sha256=slots["none"]["sha256"] if attached else "",
                                     plan_pcm_sha256="" if attached else summary["pcm"],
                                     plan_edl_sha256="" if attached else pins[str(root/plan.OUT/"MAP.csv")],
                                     legacy_file_allowed=attached, upload=False, human_approved=False))
    result = dict(group=1, old_pages=len(source), projected_pages=len(shorter), verified_frames=sum(N.values())*2,
                  measured_glyphs=len(bounds), corrections_per_language=2, word_changes=0,
                  shortest_slack=min(z["slack"] for z in shorter), still_held=True, render_allowed=False,
                  human_approved=False, upload=False, media_changed=False,
                  scope="ORIGINAL only on the exact held NONE. PLAN_ONLY has no playable target. "
                        "No text change, no subtitle over the next chapter. Do not mix the two clocks.")
    docs = stages.policy.outputs(result, pins, BINDINGS=bindings, WINDOWS=source, GLYPHS=bounds)
    docs.update(blobs)
    docs["SHA256SUMS.txt"] += "".join(f"{sha(v)}  {k}\n" for k, v in sorted(blobs.items())).encode()
    return docs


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
