"""Separate shared Magia attack shots from prompt, request and onset differences. No audio edits."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

from . import audit_ac5102_selection as prior
from .audit_final_media_history import check, sha

OUT = "ac5102_prompt_variants_v453_20261216"
V452 = "9D2F2779A6B13DFFEF3417B852C2B9A82B357FD363EC555A2AF0D004B1B78777"
BUTTONS = {
    "ac8002_chance_btn_osite": ("oshite_001", "451", 1736, 1737),
    "ac8002_chance_btn_rengeki_01": ("rengeki_002", "1475", 1744, 1747),
    "ac8002_chance_btn_nagaosi": ("nagaoshi_003", "1476", 1727, 1732),
    "ac8002_chance_btn_renda": ("renda_004", "1477", 1738, 1739),
}


def intersections(event, sounds, prompt):
    voices = sorted((x for x in sounds if x["bus"] == "VOICE"), key=lambda x: int(x["start_sample"]))
    results = []
    for a, b in combinations(voices, 2):
        lo = max(int(x["start_sample"]) for x in (a, b))
        hi = min(int(x["end_sample"]) for x in (a, b))
        if hi > lo:
            pair = "WITH_PROMPT" if any(x is prompt for x in (a, b)) else "NON_PROMPT"
            results.append(dict(event=event, scope=pair, first_request=a["request"], second_request=b["request"],
                                first_origin=a["origin"], second_origin=b["origin"], begin_sample=lo, end_sample=hi,
                                intersection_samples=hi-lo, mix_policy="UNRESOLVED_NO_AUTOMATIC_TRIM_OR_OVERLAY"))
    return results


def identify(row, pictures, sounds):
    event = row["event"]
    first, second = [x for x in pictures if x["width"] == "512"]
    start = int(first["host_start"])
    name = first["host"]
    kind, req, a, b = BUTTONS[name]
    check(all(x["slot"] == "47" and x["host"] == name and x["host_start"] == str(start)
              and x["host_frames"] == "84" and x["host_loop"] == "36" and x["event"] == event
              for x in (first, second)) and
          [(x["source"], int(x["first"])-start, int(x["end"])-start) for x in (first, second)] ==
          [(f"patch:{a}", 0, 36), (f"patch:{b}", 36, 84)], "not the expected button layers")
    se, = [x for x in sounds if x["origin"] == "primary" and x["bus"] == "SE"]
    voice, = [x for x in sounds if x["bus"] == "VOICE" and x["host"].endswith("_"+kind)]
    speaker = voice["host"].split("_")[1]
    check(voice["host"] == f"cap5102_{speaker}_{kind}" and se["host"] == name and se["request"] == req and
          all(x["event"] == event and x["origin"] == "primary" and int(x["parent_frame"]) == start and
              int(x["start_sample"]) == start*1600 for x in (se, voice)), "unmatched button audio")
    body = [x for x in sounds if x is not voice and x is not se]
    check(all(x["origin"] == "event" or x["host"].startswith("cap5102_magiatc_") for x in body),
          "unclassified prompt")
    return dict(event=event, speaker_code=speaker, button=kind, frame=start,
                se_request=req, voice_request=voice["request"], voice_sha256=voice["sha256"],
                base_signature=row["base_signature"], body_clock=body_clock(body), frames=row["frames"],
                first_cycle_excess=int(row["frames"])-start-84, render_allowed=False), voice


def body_clock(rows):
    return prior.digest(sorted((s["bus"], s["origin"], s["host_sha256"], s["request"], s["sha256"],
                                int(s["start_sample"]), int(s["end_sample"])) for s in rows))


def classify(events, pictures, sounds):
    placements = prior.grouped(pictures)
    audio = prior.grouped(sounds)
    prompts, collisions, families = [], [], []
    for row in events:
        name = row["event"]
        prompt = None
        if int(row["buttons"]):
            item, prompt = identify(row, placements[name], audio[name])
            prompts.append(item)
        collisions.extend(intersections(name, audio[name], prompt))
    for signature, batch in prior.grouped(prompts, "base_signature").items():
        check(len(batch) == 4 and {v["button"] for v in batch} == {z[0] for z in BUTTONS.values()} and
              len({v["voice_request"] for v in batch}) == 4 and
              len({(v["speaker_code"], v["frame"], v["frames"]) for v in batch}) == 1, "variant grid")
        families.append(dict(base_signature=signature, speaker_code=batch[0]["speaker_code"],
                             events="|".join(x["event"] for x in batch), frames=batch[0]["frames"],
                             button_frame=batch[0]["frame"], distinct_body_clocks=len({x["body_clock"] for x in batch}),
                             action="PRESERVE_PROMPTS_SEPARATELY_NO_APPROVAL"))
    return prompts, collisions, families


def build(root):
    pins = {}
    events, pictures, sounds = prior.geo.readback(root, pins, prior.OUT, V452,
                                                 ["EVENTS.csv", "FIRST_CYCLE_LAYERS.csv", "SOUNDS.csv"])
    prompts, overlaps, groups = classify(events, pictures, sounds)
    variants = [g for g in groups if g["distinct_body_clocks"] != 1]
    check(len(groups) == 30 and Counter(Counter(v["speaker_code"] for v in groups).values()) == {3: 10}
          and len({x["voice_sha256"] for x in prompts}) == 40 and
          Counter(Counter(x["voice_request"] for x in prompts).values()) == {3: 40}, "incomplete voice matrix")
    check(len(variants) == 1 and variants[0]["events"] == "ac5102_038|ac5102_040|ac5102_042|ac5102_044",
          "different residual body clocks")
    names = variants[0]["events"].split("|")
    diff = [x for x in sounds if x["event"] in names and x["request"] == "6857"]
    check([int(x["parent_frame"]) for x in diff] == [15, 15, 15, 20] and len({x["sha256"] for x in diff}) == 1,
          "onset difference not explained")
    adjusted = [dict(x, start_sample="24000", end_sample=str(24000+int(x["samples"])))
                if x["event"] in names and x["request"] == "6857" else x for x in sounds]
    # Counterfactual comparison only. Never overwrite a real cue to manufacture an alias.
    _, _, check_groups = classify(events, pictures, adjusted)
    check(all(x["distinct_body_clocks"] == 1 for x in check_groups), "unexplained differences beyond request 6857")
    stats = Counter(x["scope"] for x in overlaps)
    check(stats == {"WITH_PROMPT": 80, "NON_PROMPT": 22}, "unexpected overlap population")
    summary = dict(family=prior.F, groups=len(groups), button_events=len(prompts), cue_hashes=40,
                   differing_non_prompt_clocks=len(variants), body_clock_classes=sum(x["distinct_body_clocks"] for x in groups),
                   events_with_voice_intersection=len({x["event"] for x in overlaps}), pairs=stats,
                   shared_intro_action_frames=sum(int(x["frames"]) for x in groups),
                   all_action_frames=sum(int(x["frames"]) for x in prompts),
                   scope="Clip-level intersections of natural sound lengths, not observed playback or collision policy.",
                   next_action="Resolve simultaneous voice handling, button holds and signal gates. Keep the 5-frame delta.",
                   render_allowed=False, human_approved=False, upload=False)
    return prior.base.policy.outputs(summary, pins, BUTTONS=prompts, BASE_GROUPS=groups,
                                     VOICE_INTERSECTIONS=overlaps, TIMING_EXCEPTION=diff)


def run(root, mode):
    docs = build(root)
    prior.binding.prior.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
