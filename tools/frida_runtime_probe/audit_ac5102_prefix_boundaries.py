"""Audit pre-button reuse in ac5102, without assuming hard cuts in the underlying audio."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_ac5102_prompt_identity as prev
from .audit_final_media_history import check, sha

sel, stage, geo, fam = prev.sel, prev.stage, prev.geo, prev.fam
S = prev.layout.S
OUT = "ac5102_prefix_boundaries_v519_20261216"
V518 = "55719F2CF4F48E632521A71AED3030A87BAB91EEA9536A61BB74FA5C715DD0F3"


def partition(start, samples, boundary):
    check(samples > 0 and 0 <= start < boundary, "not a prior cue")
    before = min(samples, boundary-start)
    return before, samples-before


def inspect_body(before, q, ref, z, event_end, wave, prompt):
    # Test the *source* spans, without clipping at another PLAY, parent or STOP.
    check(ref["pcm_sha256"] == z["pcm_sha256"] and ref["slot"] == z["slot"] and
          ref["samples"] == z["samples"] and ref["sha256"] == z["source_sha256"] and
          ref["request"] == q and int(z["parent_end"]) == event_end and z["column"] == "4",
          "source binding")
    pos = int(z["start"])
    length = int(z["samples"])
    passed, left = partition(pos, length, before)
    if not left:
        return None
    samples = wave(q)
    tail = samples[passed:]
    metric, _, _ = prev.audio.metrics(tail)
    above = metric["samples_above_floor"] > 0
    check(above == (pos+int(ref["last_above_floor"]) >= before), "tail energy")
    cue = wave(prompt)
    n = min(len(cue), event_end-before, len(tail))
    check(n > 0 and len(samples) == length and n == min(len(cue), left), "prompt outside event")
    overlap = prev.audio.compare(tail[:n], cue[:n])
    return dict(event=z["event"], request=q, slot=z["slot"], bus=z["bus"], source=z["source_sha256"],
                start=pos, split=before, eos=pos+length, condition=z["condition"], skipped_if_restarted=passed,
                left=left, left_peak=metric["peak"], left_ge_minus80=above, left_10ms=metric["blocks_ge_minus48"],
                past_parent=max(0, pos+length-event_end), signal_past_parent=pos+int(ref["last_above_floor"]) >= event_end,
                prompt=prompt, compared=n, shared_samples=overlap["shared_ge_minus80_samples"],
                shared_blocks=overlap["shared_ge_minus48_10ms"], carry_observed=False, apply=False)


def classify(v, event, routes, spans, media, places, pages, sources, wave):
    name = v["event"]
    first, end = int(v["start"]), int(event["frames"])
    check(end-first >= 84 and not event["signal"] and event["column"] == "4" and
          event["base_signature"] == v["base"] and v["render_allowed"] == "False", "unknown action")
    check(routes and all(r["col_4"] == name == r["active_4"] and r["ticks_between"] == "UNKNOWN"
                         for r in routes) and {r["row"]+":4" for r in routes} == set(event["positions"].split("|")),
          "selector position changed")
    body = stage.expand(spans, end, "NATIVE_BODY", media)
    button = stage.expand(spans, end, "BUTTON", {})
    check(not any(button[:first]) and all(button[first:]), "wrong prompt start")
    cuts = geo.keyed(places, "request")
    for slot, key in (("25", "se"), ("29", "voice")):
        site = cuts.pop(v[key])
        check(site["slot"] == slot and int(site["start"]) == first*S and site["condition"] == "FITS"
              and site["pcm_sha256"] == v[key+"_pcm"], "wrong button audio")
    pages = geo.keyed(pages, "request")
    page = pages.pop(v["voice"])
    check(page["role"] == "BUTTON" and int(page["start"]) == first and
          set(pages) == {q for q, x in cuts.items() if x["slot"] == "8"}, "page drift")
    active = []
    for q, z in cuts.items():
        check(z["slot"] in ("3", "4", "5", "8") and (z["bus"] == "VOICE") == (q in pages),
              "unexpected active slot")
        result = inspect_body(first*S, q, sources[q], z, end*S, wave, v["voice"])
        if result:
            active.append(result)
    voice = [z for z in active if z["slot"] == "8"]
    captions = [q for q, z in pages.items() if int(z["start"]) < first < int(z["end"])]
    check(len(voice) <= 1 and len(captions) <= 1 and all(z["request"] in captions for z in voice),
          "overlap population changed")
    prior = sorted((q, z["slot"], z["start"], z["samples"], z["pcm_sha256"]) for q, z in cuts.items())
    draft = sorted((q, z["start"], z["end"], z["lane"], z["ja"], z["zh"]) for q, z in pages.items())
    intro = sel.digest(body[:first])
    key = sel.digest((v["base"], intro, first, prior, draft))
    return dict(event=name, speaker=v["speaker"], kind=v["kind"], rows="|".join(z["row"] for z in routes),
                base=v["base"], before=first, after=end-first, body=sel.digest(body), intro=intro,
                button=v["sequence"], prior_clock=v["body_clock"], prior_and_drafts=key,
                crossing=len(active), voice=voice[0]["request"] if voice else None,
                draft=next(iter(captions), None), has_se=any(z["bus"] == "SE" and z["left_ge_minus80"] for z in active),
                simultaneous_voice=any(z["shared_blocks"] for z in voice),
                tied=any(z["condition"] == "TIE_UNRESOLVED" for z in active),
                prior_cut=any(z["condition"] == "LATER_PLAY" for z in cuts.values()),
                past_end=any(z["signal_past_parent"] for z in active), can_splice=False), active


def groups(sites):
    out = []
    for base, variants in sel.grouped(sites, "base").items():
        check(len(variants) == len({x["button"] for x in variants}) == 4 and
              len({(x["body"], x["intro"], x["before"], x["after"], x["speaker"]) for x in variants}) == 1,
              "base or button drift")
        by_clock = sel.grouped(variants, "prior_clock")
        by_source = sel.grouped(variants, "prior_and_drafts")
        check({frozenset(x["event"] for x in v) for v in by_clock.values()} ==
              {frozenset(x["event"] for x in v) for v in by_source.values()}, "subtitle or clock disagreement")
        first = variants[0]["before"]
        out.append(dict(base=base, speaker=variants[0]["speaker"], frames=first,
                        events="|".join(z["event"] for z in variants), distinct_clocks=len(by_source),
                        prior_classes=";".join("|".join(z["event"] for z in v) for v in by_source.values()),
                        repeated_image_ticks=first*(len(variants)-1),
                        repeated_prior_ticks=first*(len(variants)-len(by_source)), delete_allowed=False))
    return out


def build(root):
    pins = {}
    bindings, = geo.readback(root, pins, prev.OUT, V518, ["SITES.csv"])
    src, events = geo.readback(root, pins, sel.OUT, prev.audio.prompts.V452, ["NATIVE_SOURCES.csv", "EVENTS.csv"])
    layers, = geo.readback(root, pins, stage.film.OUT, stage.V457, ["LAYER_RUNS.csv"])
    pl, = geo.readback(root, pins, stage.prev.OUT, stage.V461, ["PLACEMENTS.csv"])
    captions, = geo.readback(root, pins, prev.layout.OUT, prev.V517, ["PAGES.csv"])
    sources, = geo.readback(root, pins, prev.audio.OUT, prev.bounds.text.gaps.V455, ["SOURCES.csv"])
    grid, = geo.readback(root, pins, stage.stages.OUT, stage.V462, ["GRID.csv"])
    scenes = geo.keyed([z for z in events if int(z["buttons"])], "event")
    selected = sel.grouped([z for z in grid if z["family"] == sel.F], "col_4")
    media, refs = geo.keyed(src, "identity"), geo.keyed(sources, "request")
    pictures, sounds, words = map(sel.grouped, (layers, pl, captions))
    cache = {}

    def wave(q):
        if q not in cache:
            cache[q] = prev.bounds.load_wave(refs[q], pins)
        return cache[q]

    sites, tracks = [], []
    for v in bindings:
        e = v["event"]
        site, active = classify(v, scenes.pop(e), selected[e], pictures[e], media, sounds[e], words[e], refs, wave)
        sites.append(site)
        tracks.extend(active)
    report = groups(sites)
    delta, = [z for z in report if z["distinct_clocks"] > 1]
    check(not scenes and len(sites) == 120 and len(report) == 30 and
          delta["prior_classes"] == "ac5102_038|ac5102_040|ac5102_042;ac5102_044", "lost alternate clock")
    check(all(z["has_se"] for z in sites) and len(tracks) == 268, "prior audio population")
    voice = [z for z in tracks if z["slot"] == "8"]
    check(len(voice) == 80 and all(z["left_ge_minus80"] for z in voice), "voice changed")
    summary = dict(events=len(sites), selector_positions=sum(len(z["rows"].split("|")) for z in sites),
                   groups=len(report), input_ticks=sum(z["before"]+z["after"] for z in sites),
                   prefix_ticks=sum(z["before"] for z in sites), suffix_ticks=sum(z["after"] for z in sites),
                   picture_repeats=sum(z["repeated_image_ticks"] for z in report),
                   prior_repeats=sum(z["repeated_prior_ticks"] for z in report),
                   branch_points_with_se=sum(z["has_se"] for z in sites), prior_requests=len(tracks),
                   crossing_recordings=len({z["request"] for z in tracks}), recordings_tested=len(cache),
                   voice=len(voice), voice_signal_with_prompt=sum(z["simultaneous_voice"] for z in sites),
                   se_signal_with_prompt=sum(z["bus"] == "SE" and bool(z["shared_blocks"]) for z in tracks),
                   caption_only=sum(bool(z["draft"]) and not z["voice"] for z in sites),
                   earlier_replacement=sum(z["prior_cut"] for z in sites), tied=sum(z["tied"] for z in sites),
                   past_end=sum(z["past_end"] for z in sites), human_approved=False, upload=False,
                   render_allowed=False, scope="Conditional action prefixes. No implicit cuts, device observations, "
                   "final playback lengths or automatic mixing. A 10ms window is not a slot decision.")
    return fam.stages.policy.outputs(summary, pins, SITES=sites, CARRY=tracks, PREFIXES=report)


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
