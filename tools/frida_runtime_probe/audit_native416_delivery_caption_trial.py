"""Bind held ac1103 captions to the v356 internal comparison; no audio or picture edits."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from . import audit_native416_delivery_branch_audio as base
from . import repair_native416_held_reflow as layout
from .audit_final_media_history import check, sha

geo, fam, stages, audio, cut = base.geo, base.fam, base.stages, base.audio, base.cut
tails = base.held.ledger.tails
OUT = "native416_delivery_caption_trial_v561_20261216"
V560 = "C0169771CBEB8C8D8F1E89F99867561D22D159EE08CFB92B98B262DFAEAD9B64"
V477 = "69089C72BFC66F5898536E0D575E304F3B2E1A27AD05894E656C09D716E5E0CB"
FRAMES = 2781
SPF = base.SPF


def read_text(folder, pins, digest, name):
    marker = folder/"SHA256SUMS.txt"
    geo.history.link(pins, marker, digest)
    hashes = dict(line.split("  ", 1)[::-1] for line in marker.read_text("utf-8-sig").splitlines())
    path = folder/name
    geo.history.link(pins, path, hashes[name])
    return path


def signal(s, pcm):
    region, = s["coverage"]
    check(s["mode"] == "COMPLETE" and region["source_sample"] == 0 and
          region["span"] == s["event"] and region["length"] == s["source_samples"], "short source")
    return region["output_sample"], pcm(s["source_sha256"])[:region["length"]]


def layer_bed(entries, item, pcm):
    # Shared 001/009 and 008/010 beds are each indexed twice. Use this event's portion once.
    for z in entries:
        if z["event"] != item["event"] or z == item:
            continue
        if z["mode"] == "COMPLETE":
            yield signal(z, pcm)
        if z["mode"] == "SHARED_EFFECT_BED":
            piece, = [v for v in z["coverage"] if v["span"] == z["event"]]
            start = piece["source_sample"]
            yield piece["output_sample"], pcm(z["source_sha256"])[start:start+piece["length"]]


def extend(end, boundary, power, recurrence):
    check(0 < end <= boundary, "invalid boundary")
    if recurrence:
        return 0
    check(power["active"] == power["end_active"] > 0 and power["strong"] >= 10, "ambiguous tail")
    frames = (power["end_active"]*480+SPF-1)//SPF
    check(end+frames <= boundary, "would cross cut")
    return frames


def position(page, lang, text):
    check(text and not any(k in text for k in ("{", "}", "\\", "\n", "\r")), "unsupported caption")
    y = 190 if page in (15, 27) else 217
    size = 16 if (lang, page) == ("ja", 26) else layout.repair.STYLES[lang][2]
    return dict(content=text, tag=r"{\an2\pos(208,%d)\fs%d}" % (y, size), baseline=y, line_count=1)


def inspect(entries, spans, selected, scripts, pcm, track):
    voices = {(z["event"], z["request"]): z for z in entries if z["bus"] == "VOICE" and z["mode"] == "COMPLETE"}
    check(len(voices) == 30 and len(selected) == 29, "voice inventory")
    pages, evidence = [], []
    for i, (row, ja, zh) in enumerate(zip(selected, scripts["ja"], scripts["zh"], strict=True), 1):
        event, qs = row["event"], row["requests"]
        check(int(row["output_page"]) == i and all(ja[k] == zh[k] for k in ("start_ms", "end_ms")),
              "two-language page map")
        a, b = [cut.first(ja[k]) for k in ("start_ms", "end_ms")]
        boundary = spans[event]["end_frame_exclusive"]
        check(spans[event]["start_frame"] <= a < b <= boundary, "caption outside its event")
        extra = 0
        for q in qs.split("|"):
            item = voices.pop((event, q))
            first, w = signal(item, pcm)
            stop = first+len(w)
            check(a*SPF <= first < b*SPF and stop <= boundary*SPF, "onset outside cue or cut")
            if stop <= b*SPF:
                continue
            check(first == a*SPF and "|" not in qs, "multi-source extension")
            off = b*SPF-first
            power = tails.audio.window_power(w[off:])
            delay = tails.probe(w, off)
            fit = audio.fifo.fit(track, b*SPF, stop, (first, w), list(layer_bed(entries, item, pcm)))
            check(fit["cosine"] > .97 and abs(fit["negative_gain"]) < .001, "unconfirmed residual")
            extra = extend(b, boundary, power, delay["recurrence"])
            evidence.append(dict(page=i, event=event, request=q, start=first, old_end=b,
                                 trailing_samples=len(w)-off, recording=item["source_sha256"],
                                 active_bins=power["active"], strong_bins=power["strong"],
                                 extra_frames=extra, **fit, **delay))
        pages.append(dict(page=i, event=event, request=qs, first=a, prior_end=b, end=b+extra, extra_frames=extra))
    check(not voices and [(z["page"], z["extra_frames"]) for z in evidence] ==
          [(4, 5), (10, 5), (15, 6), (16, 11), (25, 0)] and
          [z["request"] for z in evidence if z["recurrence"]] == ["3548"], "changed trial scope")
    return pages, evidence


def build(root):
    pins = {}
    _, _, spans, _, _, qa, _, _, _ = base.read_edits(root, pins)
    sound, page_map = geo.readback(root, pins, cut.OUT, base.V356, ["SOUND_MAP.json", "PAGE_MAP.csv"])
    files, = geo.readback(root, pins, base.OUT, V560, ["FILES.csv"])
    source, = [z for z in files if z["version"] == "356" and z["edition"] == "none"]
    path = Path(source["path"])
    check(source["hold"] == "True" and source["upload"] == "False" and path == cut.path_at(root/cut.OUT, "none")
          and source["sha256"] == qa["editions"]["none"]["sha256"] and int(source["frames"]) == FRAMES,
          "held NONE only")
    geo.history.link(pins, path, source["sha256"])
    selected = [z for z in page_map if z["target"] == z["event"]]
    scripts = {lang: cut.dual.cap.parse_srt(read_text(root/cut.OUT, pins, base.V356, f"ac1103__{lang}.srt"))
               for lang in ("ja", "zh")}
    pcm, _, _ = audio.fifo.sound_bank(root, pins)
    pages, evidence = inspect(sound, geo.keyed(spans, "event"), selected, scripts, pcm, base.clock.audio(path))
    for font, digest in layout.repair.FONTS.items():
        geo.history.link(pins, Path("C:/Windows/Fonts")/font, digest)
    bindings, bounds, overlap, sides = [], [], [], {}
    with TemporaryDirectory(dir=root, prefix=".ac1103_captions_") as folder:
        for lang, words in scripts.items():
            template = read_text(root/layout.OUT, pins, V477, f"ac0915_v384_clock_only__{lang}.ass")
            header = template.read_text("utf-8-sig").splitlines()[:13]
            plans = [p | position(p["page"], lang, w["text"]) for p, w in zip(pages, words, strict=True)]
            lines = layout.compose(header, plans)
            areas, hits, coverage = layout.compare(Path(folder), lines, lang, plans, FRAMES)
            check([z["frame"] for z in hits] == [*range(981, 985), 2364, 2365, *range(2419, 2426)] and
                  sum(coverage.values()) == FRAMES, "unexpected overlap")
            bounds.extend(dict(edition=lang, **p, **a) for p, a in zip(plans, areas, strict=True))
            overlap.extend(dict(edition=lang, **h) for h in hits)
            name = f"INTERNAL_ac1103_v356_only__{lang}.ass"
            sides[name] = ("\n".join(lines)+"\n").encode("utf-8-sig")
            bindings.append(dict(edition=lang, ass=name, sha256=sha(sides[name]), use_with_none=str(path),
                                 none_sha256=source["sha256"], frames=FRAMES, visible=FRAMES-coverage[0],
                                 simultaneous=coverage[2], upload=False, human_approved=False, internal_only=True))
    summary = dict(group=2, base_version=356, voices=30, bilingual_pages=len(pages), late=len(evidence),
                   trial_extensions=sum(bool(z["extra_frames"]) for z in pages), held_recurrence="3548",
                   checked_frames=FRAMES*2, simultaneous_per_language=len(overlap)//2, media_changed=False,
                   render_allowed=False, human_approved=False, upload=False, still_held=True,
                   scope="Internal v356 NONE only. Keep all onsets and wording. Delay match is not word evidence. "
                         "No transfer to other cuts. No claim about game timing.")
    docs = stages.policy.outputs(summary, pins, BINDINGS=bindings, TAILS=evidence, PAGES=bounds, OVERLAP=overlap)
    docs.update(sides)
    docs.pop("SHA256SUMS.txt")
    docs["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(docs.items())).encode()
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
