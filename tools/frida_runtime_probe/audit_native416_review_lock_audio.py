"""Audit existing first-watch audio in groups 08/41. No media output or inferred device mix."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_request_lockframes as locks
from . import audit_native416_pending_slot_clocks as clk
from . import audit_native416_secondary_mix_replay as rocket
from . import build_ac0912_guide_review as guide
from . import audit_native416_effect_overlap as overlap
from .audit_final_media_history import check, sha

geo, fam, matrix = locks.geo, locks.fam, locks.matrix
OUT = "native416_review_lock_audio_v504_20261216"
V503 = "FED2F5D605767B8526438F76CA95635951E642F4284C35712700619AF232330E"
SPF = 1600
LEAVES = {415, 416, 419, 420, 421, 422, 424}


def verify_versions(pins, row, report, editions, links, expected):
    group = row["group"]
    check(not report["human_approved"] and not report["publishable"] and not report["runtime_exact"]
          and report["strict_no_bgm"] and report["audio_profile"] == "no_bgm", "changed review state")
    result = []
    for media in report["media"]:
        path = Path(media["path"])
        lang = media["edition"]
        edit, = [e for e in editions if e["group"] == group and e["edition"] == lang]
        link, = [e for e in links if int(e["组号"]) == int(group) and e["原始路径"] == str(path)]
        dest = Path(link["交付路径"])
        check(edit["status"] == "FIRST_WATCH" and edit["approved"] == edit["upload"] == "False"
              and edit["path"] == str(path) and dest.samefile(path) and link["方式"] == "hardlink"
              and link["人工状态"] == media["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and link["投稿"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
              and link["SHA256"] == edit["sha256"] == media["sha256"]
              and media["audio_codec"] == "aac" and media["audio_sample_rate"] == 48000
              and media["audio_channels"] == 2 and media["frame_count"] == report["frames"], "edition changed")
        digest = geo.history.link(pins, path, media["sha256"])
        aac = rocket.cap.stream_sha(path, "a:0")
        check(aac == report["checks"][lang]["aac"], "encoded audio mismatch")
        result.append(dict(group=group, edition=lang, path=str(path), delivery=str(dest), samefile=True,
                           sha256=digest, aac_sha256=aac, decoded_shared_sha256=expected))
    check(Counter(x["edition"] for x in result) == Counter(("none", "ja", "zh"))
          and len({x["aac_sha256"] for x in result}) == 1
          and any(x["path"] == row["source_file"] and x["sha256"] == row["sha256"] for x in result),
          "no common audio or invalid primary")
    decoded = rocket.limit.audio(Path(row["source_file"]))
    check(sha(decoded) == expected, "decoded hash drift")
    return result, decoded


def long_tail(pins, decoded, report, doc, held):
    pcm, chapters, _, _ = rocket.reconstruct(8, doc["mix"], pins)
    score = rocket.limit.similarity(pcm, decoded, doc["mix"]["chapters"])
    check(abs(score-doc["audio_check"]["min_cosine"]) < 1e-9, "rocket audio drift")
    event = "ac7210_003"
    chapter, = [c for c in report["chapters"] if c["event"] == event]
    cue, = [c for c in doc["mix"]["cues"] if c["unit"] == event]
    start, end = chapter["start_frame"], chapter["end_frame_exclusive"]
    check((start, end) == (918, 1140) == (chapters[event]["start_frame"], chapters[event]["end_frame_exclusive"])
          and cue["destination_sample"] == start*SPF and cue["request"] == "2259"
          and cue["bus"] == "SE" and cue["policy"] == "full" and cue["granule"] == 354001, "rocket tail scope")
    wave = overlap.tail.ogg.exact(Path(cue["source"]), cue["sha256"], cue["granule"])
    energy = float(np.square(wave, dtype="f8").sum())
    limits = held[event]
    out = []
    for field, frame in (("lock_counter", 80), ("primary_frames", 125)):
        check(int(limits[field]) == frame, "control or picture count changed")
        offset = frame*SPF
        # The control value projected 1:1 onto video frames is a counterexample, not a timebase.
        tail = overlap.tail.describe(wave, offset, energy)
        actual = decoded[start*SPF+offset:start*SPF+len(wave)]
        fit = clk.dispatch.isolate([wave[offset:], actual])
        check(fit["cosine"] > .96 and fit["gain"] > 0, "missing or altered rocket tail")
        out.append(dict(group=8, event=event, request=2259, comparison=field, if_cut_at_frame=frame,
                        start_frame=start, end_exclusive=end, **tail, **fit))
    return out


def reconstruct_guide(pins, inp, tracks, captions, report):
    paths = overlap.tail.source_map(inp)
    bank, sizes = {}, {}
    pcm = np.zeros((report["frames"]*SPF, 2), dtype="<f4")
    voices = Counter()
    for t in tracks:
        h, req = t["sha256"], t["request"]
        i, j = int(t["sample"]), int(t["stop"])
        check(0 <= i < j <= len(pcm) and t["bus"] in ("SE", "VOICE")
              and sizes.setdefault(req, (h, j-i)) == (h, j-i), "invalid stem or duplicate request drift")
        if t["bus"] == "VOICE":
            check(t["clock"] == "parent_frame", "unbound voice")
            voices[t["event"], req, i] += 1
        if req not in bank:
            bank[req] = overlap.tail.ogg.exact(paths[h], h, j-i)
            pins[str(paths[h])] = h
        pcm[i:j] += bank[req]
    check(voices == Counter((c["event"], c["request"], int(c["start_frame"])*SPF) for c in captions)
          and all(c["ja"] and c["zh"] and c["approved"] == "False" for c in captions), "caption onset drift")
    gain = np.float32(report["edit"]["gain"])
    pcm *= gain
    check((len(tracks), len(bank), len(captions)) == (202, 26, 66)
          and sha(pcm) == report["edit"]["pcm_sha256"], "guide master mismatch")
    return pcm, bank, gain


def sequence(ops, requests, slots):
    """Only these seven specific result sequences; do not generalize a channel number to all mixes."""
    parent = int(ops[0]["request"])
    raw = requests[parent]
    check(parent in range(798, 805) and len(ops) == len(raw) in (4, 5), "not a result sequence")
    for n, (op, words) in enumerate(zip(ops, raw)):
        slot, delay, leaf = (int(op[k]) for k in ("nominal_slots_1", "delay_ms", "ref20"))
        check((int(op["request"]), int(op["command_index"]), int(op["priority_w4"])) == (parent, n, 0)
              and (words[0]+1, words[1], words[3], words[4], words[20]) == (slot, 0, delay, 0, leaf),
              "command binding")
        if n == 0:
            check(op["operation"] == "STOP_CHANNEL" and (words[2], slot, delay) == (2, 3, 0),
                  "unexpected stop scope")
        else:
            check(op["operation"] == "PLAY" and (words[2], words[5], words[18], words[19]) == (1, 1, 2, 0)
                  and locks.cmd.channels.validate_leaf(requests, slots, parent, leaf, delay, int(op["sound_id"]))
                  == slot, "flagged or misrouted PLAY")
    plays = [(int(x["ref20"]), int(x["nominal_slots_1"]), int(x["delay_ms"])) for x in ops if x["bus"] == "SE"]
    (first, s1, d1), (second, s2, d2), noise = plays
    check((first, s1, d1) == (797, 4, 0) and second in LEAVES and s2 == 4 and d2 in (971, 972, 978, 980)
          and noise == (796, 3, 350) and (len(ops) == 4 or
          (ops[3]["bus"] == "BGM" and ops[3]["nominal_slots_1"] == "50" and int(ops[3]["delay_ms"]) >= 3000)),
          "unexpected companion")
    return parent, second, d2


def fit(first, second, noise, decoded, delay):
    model = dict(delay_ms=delay, play_tick=clk.event_tick(delay), stop_tick=None)
    due = model["play_tick"]*clk.dispatch.SAMPLES_PER_TICK
    check(47200 == due < due+24000 <= 50*SPF and delay*48 <= due, "outside pre-voice diagnostic window")
    extra = [(16800, noise)]
    measured = clk.dispatch.fit_sequence(first, second, decoded, model, extra)
    # Negative control: original table offsets and companions; truncate only the target in memory.
    control = np.zeros_like(decoded)
    for i, x in [(0, first[:due]), (delay*48, second), *extra]:
        control[i:i+len(x)] += x
    negative = clk.dispatch.fit_sequence(first, second, control, model, extra)
    check(not negative["old_tail_supported"] and abs(negative["post"]["gain"]) < .00001,
          "negative control false positive")
    return measured, negative


def route_map(routes, held, chapters, commands):
    def signature(event):
        fields = "operation request command_index ref20 delay_ms nominal_slots_1 priority_w4 bus sound_id".split()
        return [tuple(x[f] for f in fields) for x in commands[event]]

    chosen = {ch["result"]: ch for ch in chapters if ch["result"]}
    check(len(chosen) == 14 == sum(bool(c["result"]) for c in chapters)
          and len(routes) == 244 and {int(x["row"]) for x in routes} == set(range(244))
          and {x["representative"] for x in routes} == chosen.keys(), "result population")
    aliases, refs, mapped = {}, set(), []
    for z in routes:
        e, rep = z["result"], z["representative"]
        counter = held.get(e, {}).get("lock_counter", "")
        check(e == z["slot_4"] and aliases.setdefault(e, rep) == rep and counter == z["lock_frame"]
              and signature(e) == signature(rep) and int(z["body_start"]) == chosen[rep]["transition"]+15,
              "unverified command equivalence")
        if counter:
            check(counter == "40" and held[e]["primary_frames"] == "200" and rep in ("ac0912_132", "ac0912_181"),
                  "changed control")
            refs.add((e, z["row"]+":4"))
        mapped.append(dict(row=z["row"], result=e, representative=rep, body_start=z["body_start"],
                           lock_counter=counter, commands_equal=True, variant_state=z["variant_state"],
                           deferred=z["deferred"], complete_equivalence=False))
    expected = {(e, cell) for e, h in held.items() if h["family"] == "ac0912" for cell in h["refs"].split("|")}
    check(len(aliases) == 98 and refs == expected and len(refs) == 72, "lock row coverage")
    return chosen, mapped


def results(decoded, pcm, bank, gain, report, tracks, chosen, commands, requests, slots, held):
    cuts, cues = [], []
    flash = [c for c in report["chapters"] if not c["result"] and c["panel"]]
    check(len(flash) == 30 and all(c["end_frame_exclusive"] == c["transition"]+15
          and not any(c["transition"]*SPF <= int(t["sample"]) < c["end_frame_exclusive"]*SPF
                      for t in tracks) for c in flash), "unexpected flash onset")
    timing = report["audio"]["timings"]
    check(len(timing) == len(tracks), "timings changed")
    for e, ch in chosen.items():
        parent, leaf, delay = sequence(commands[e], requests, slots)
        frame = ch["transition"]
        start, end = frame*SPF, ch["end_frame_exclusive"]*SPF
        check(end-start == 255*SPF, "result span")
        se, voices = [], []
        for t, prior in zip(tracks, timing):
            i, key, local = int(t["sample"]), t["request"], int(t["local"])
            check((t["event"] == e) == (start <= i < end), "wrong chapter")
            if t["event"] != e:
                continue
            check(start+local == i and int(t["stop"]) <= end, "unbound placement")
            if t["bus"] == "SE":
                check(int(t["parent"]) == parent and t["clock"] == "event_ms", "wrong sequence")
                se.append((int(key), local))
            else:
                check(key in ("8244", "8245") and local == 50*SPF, "unexpected result call")
                voices.append(key)
            score = guide.lag(decoded, pcm, bank[key]*gain, i)
            check(prior == dict(event=e, request=key, start_sample=i, lag_samples=0, similarity=score),
                  "onset changed")
            cues.append(dict(**prior, type=t["bus"], local_sample=local, source=t["sha256"]))
        check(se == [(797, 0), (leaf, delay*48), (796, 16800)] and len(voices) <= 1, "wrong stem set")
        if e in held:
            check(voices == ["8244"] and frame in (9986, 22314), "late voice changed")
        measured, negative = fit(bank["797"], bank[str(leaf)], bank["796"], decoded[start:end], delay)
        post = measured["post"]
        cuts.append(dict(event=e, frame=frame, start_seconds=round(frame/30, 6), parent=parent, first=797,
                         second=leaf, delay_ms=delay, slot=4, separate_stop_slot=3,
                         excluded_bgm=len(commands[e])-4, lock_counter=held.get(e, {}).get("lock_counter", ""),
                         voice="|".join(voices), voice_frame=frame+50 if voices else "",
                         sample_start=start+post["start"], sample_end_exclusive=start+post["finish"],
                         pre_cosine=measured["pre"]["cosine"], post_cosine=post["cosine"],
                         pre_gain=measured["pre"]["gain"], post_gain=post["gain"],
                         retained=measured["old_tail_supported"], control_post_gain=negative["post"]["gain"],
                         device_action="UNKNOWN", auto_trim=False))
    check(Counter(x["parent"] for x in cuts) == Counter({k: 2 for k in range(798, 805)})
          and len(cues) == 54, "result count")
    return cuts, cues


def build(root):
    pins = {}
    watched, edits, info = geo.readback(root, pins, locks.WATCH, locks.V483,
                                        ["FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv", "SUMMARY.json"])
    link_file = "02_全部64个版本.csv"
    links = geo.pinned(pins, Path(info["delivery"])/link_file, info["index_sha256"][link_file])
    q, wheel = [next(x for x in watched if x["group"] == g) for g in ("8", "41")]
    controls, = geo.readback(root, pins, locks.OUT, V503, ["LOCKS.csv"])
    held = {z["event"]: z for z in controls if z["review"].startswith("FIRST_WATCH")}
    check(len(held) == 13, "watch population")
    rocket_report, doc = rocket.prior_mix(q, pins)
    files, audio = verify_versions(pins, q, rocket_report, edits, links, doc["audio_check"]["decoded_sha256"])
    tails = long_tail(pins, audio, rocket_report, doc, held)
    report = geo.pinned(pins, Path(wheel["evidence_path"]), wheel["evidence_sha256"])
    check(Path(report["edit_directory"]) == root/guide.edit.OUT and report["edit_digest"] == guide.V442,
          "unbound edit")
    inp, summary, tracks, routes, captions = geo.readback(root, pins, guide.edit.OUT, guide.V442,
        ["INPUTS.json", "SUMMARY.json", "MIX.csv", "ROUTES.csv", "CUES.csv"])
    check(summary["pcm_sha256"] == report["edit"]["pcm_sha256"] and not summary["device_verified"]
          and not report["exhaustive"], "changed coverage")
    raw, = geo.readback(root, pins, matrix.CMD, matrix.V454, ["COMMANDS.csv"])
    commands = locks.stages.sel.grouped(raw)
    chosen, mapped = route_map(routes, held, report["chapters"], commands)
    proof = geo.pinned(pins, root/"native416_dispatch_clock_v299_20261212/DISPATCH.json", clk.V299)
    check(proof["proof"]["hz"] == 60 and proof["proof"]["increment_ms"] == clk.dispatch.STEP_MS
          and proof["exact_device_samples"] is None, "clock model changed")
    _, slots, requests, _ = locks.cmd.tables(root, pins)
    more, decoded = verify_versions(pins, wheel, report, edits, links, report["audio"]["decoded_sha256"])
    pcm, bank, gain = reconstruct_guide(pins, inp, tracks, captions, report)
    cuts, cues = results(decoded, pcm, bank, gain, report, tracks, chosen, commands, requests, slots, held)
    findings = dict(first_watch_lock_events=len(held), files=len(files+more), shared_aac_streams=2,
        guide_route_rows=len(mapped), distinct_result_events=len({z["result"] for z in mapped}),
        result_chapters=len(cuts), separate_flash_only=30, guide_master_sources=len(bank),
        guide_voice_caption_pairs=len(captions), guide_stems=len(tracks), remeasured_cues=len(cues),
        old_tail_detected=sum(x["retained"] for x in cuts), excluded_result_music=sum(x["excluded_bgm"] for x in cuts),
        min_fit=min(x["post_cosine"] for x in cuts), max_fit=max(x["post_cosine"] for x in cuts),
        minimum_onset_similarity=min(z["similarity"] for z in cues), control_positives=0,
        condition="In the current AAC only: residual of 797 after uninterrupted tick 59, NOT a measured "
                  "device stop. Requires same-slot admission evidence and fade policy. LockFrame is not "
                  "a video clock. No automatic changes to 08 or 41; no inference for deferred variants.",
        render_allowed=False, human_approved=False, upload=False)
    return fam.stages.policy.outputs(findings, pins, FILES=files+more, RESULTS=cuts, ROUTES=mapped,
                                    ROCKET_TAIL=tails, CUES=cues)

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
