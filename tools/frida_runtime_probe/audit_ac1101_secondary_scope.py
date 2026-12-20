"""Audit two secondary sounds against the existing cat edit and retained positive controls."""
import argparse
import json
from pathlib import Path

import numpy as np

from . import audit_ac1101_picture_clocks as clocks
from .audit_final_media_history import check, sha

fam, geo, prev = clocks.fam, clocks.geo, clocks.prev
cmd, sec, draft = prev.commands, clocks.sec, clocks.draft
OUT = "ac1101_secondary_scope_v487_20261216"
V485 = "6B482677C4B0639030C4B626B17E321DD47A6B7DDAB9B6905E8FD8FE450F60AB"
V410 = "D49ED326F51B0B7588F7CF0745A085FB2B87257753A0E02A036443C76B13A6E6"
CONTROLS = {
    "ac6004_011": "36F96FADB1754BFFCE4DA0E8814A36B6C01F272B1F350885DE9D5069A6E806C3",
    "ac6007_004": "8AF687468652A5333F6648EFFD05C77A21ECEFE79EB5E2AD56ADE21BDA044572",
}
EFFECTS = {"ac1101_003": (947, 3451, 130), "ac1101_005": (1040, 4025, 53)}
SPF = 1600


def chain(log, name, event_code, host, req, label):
    def callback(z):
        cb = z.get("callback", {})
        return (cb.get("function_name") == "reqSound" and cb.get("exec_frame") == 0 and
                cb.get("arg_count") == 1 and len(cb["args"]) == 1 and
                cb["args"][0].get("value_string") == label)

    tests = [("forced_direction_load_resource", lambda z: z["filename"] == host+".z2d"),
             ("forced_z2d_sound_callback", callback),
             ("forced_sound_code_lookup", lambda z: z["code_name"] == label and z["request_id"] == req),
             ("forced_sound_play", lambda z: z["code_name"] == label)]
    points = []
    for kind, fits in tests:
        found = [(i, z) for i, z in enumerate(log, 1) if z.get("kind") == kind and fits(z)]
        check(len(found) == 1, "incomplete or ambiguous sound chain")
        points.extend(found)
    indices = [i for i, _ in points]
    times = [z["forced_event_relative_ms"] for _, z in points]
    check(indices == sorted(indices) and times == sorted(times) and times[0] >= 0 and
          all(z["forced_event_label"] == name and z["forced_event_code"] == event_code for _, z in points)
          and len({(z["thread_id"], z["forced_event_request_id"], z["unix_ms"]-z["forced_event_relative_ms"])
                   for _, z in points}) == 1, "mixed event or order")
    return indices, times


def reference_logs(root, pins, known, events, hosts, cuts, sites, label):
    seen = []
    for event, digest in CONTROLS.items():
        path = root/"runtime_sequence_20260619_next/raw"/(event+"__event.jsonl")
        geo.history.link(pins, path, digest)
        log = [json.loads(v).get("message", {}).get("payload", {}) for v in path.read_text("utf-8-sig").splitlines()]
        site, = [v for v in sites if v["event"] == event and v["request"] == "1040"]
        host, = [v for v in hosts if v["event"] == event and v["host"] == site["host"]]
        cut, = [v for v in cuts if v["event"] == event and v["scene"] == host["scene"]]
        item, = [v for v in events if v["event"] == event]
        indices, times = chain(log, event, item["code"], site["host"], 1040, label)
        check(host["host"] == known["host"] and host["sha256"] == known["host_sha256"]
              and host["start"] == site["frame"] == cut["cut_offset"] and host["calls"] == "1"
              and site["sound_id"] == "4025" and host["cut_frames"] == "30", "unmatched control")
        seen.append(dict(event=event, request=1040, lines=indices, event_relative_ms=times, play_ms=times[-1],
                         static_first=site["frame"], cut_sha256=cut["sha256"], host_sha256=host["sha256"],
                         same_cut=cut["sha256"] == known["cut_sha256"], trace_sha256=digest,
                         play_call_observed=True, audible_output_verified=False, applies_to_cat=False))
    check([z["same_cut"] for z in seen] == [True, False], "wrong control comparison")
    return seen


def hit_counts(a, wave, b, other):
    first, end = max(a, b), min(a+len(wave), b+len(other))
    check(first < end and wave.shape[1:] == other.shape[1:] == (2,), "empty or nonstereo overlap")
    mask = np.any(wave[first-a:end-a] != 0, axis=1) & np.any(other[first-b:end-b] != 0, axis=1)
    return end-first, int(mask.sum())


def leaf(q, sid, slots, reqs):
    word, = reqs[q]
    lane = cmd.channels.validate_leaf(reqs, slots, q, q, 0, sid)
    check(word[21] == 0xffffffff and word[0]+1 == lane, "not a direct sound")
    return lane


def root_ops(ops, requests, event, lane):
    checked = []
    for z in ops:
        if z["event"] != event:
            continue
        q = int(z["request"])
        word = requests[q][int(z["command_index"])]
        op = cmd.decode_operation(word, q)
        check(all(str(v) == z[k] for k, v in op.items()) and
              op["operation"] in ("STOP_MASK", "STOP_CHANNEL", "PLAY") and
              str(lane) not in op["nominal_slots_1"].split("|"), "revisit root policy")
        checked.append(str(q)+":"+op["operation"])
    return checked


def build(root):
    pins = {}
    events, cuts, hosts, sites = sec.tables(root, pins, "EVENTS.csv", "CUTS.csv", "HOSTS.csv", "SECONDARY.csv")
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", clocks.sc.DIRECT)
    ref = direct["inputs"]["callbacks"]
    callbacks = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    ops, = geo.readback(root, pins, cmd.OUT, prev.V454, ["COMMANDS.csv"])
    nodes, chapters = geo.readback(root, pins, clocks.OUT, V485, ["HOSTS.csv", "CHAPTERS.csv"])
    parts, edits, paths = geo.readback(root, pins, draft.OUT, clocks.V484, ["PARTS.csv", "CALLS.csv", "ROUTES.csv"])
    base, calls = geo.readback(root, pins, prev.OUT, draft.hub.V482, ["INPUTS.json", "CALLS.csv"])
    inputs, candidates, overlaps = geo.readback(root, pins, "native416_secondary_mix_replay_v410_20261213",
                                              V410, ["INPUTS.json", "PENDING.csv", "OVERLAPS.csv"])
    origin, = [Path(k) for k in base if "v316_" in k and k.endswith("PRODUCTION_VERIFICATION.json")]
    mix = geo.pinned(pins, origin, base[str(origin)])["mix"]
    _, slots, reqs, labels = cmd.tables(root, pins)
    target = clocks.local(candidates)
    old = {(z["event"], z["with_request"]): int(z["samples"]) for z in clocks.local(overlaps)}
    check(len(target) == 2 and len(old) == 5 and len(ops) and len(paths) == 31, "input scope")
    risks, comparisons, checks = [], [], []
    for e, (q, sid, local) in EFFECTS.items():
        h, = [z for z in nodes if z["event"] == e and z["scene"] != e]
        cut, = [z for z in chapters if z["event"] == e]
        site, = [z for z in sites if z["event"] == e]
        part, = [z for z in parts if z["event"] == e]
        prior, = [z for z in target if z["event"] == e]
        z2d = root/"ac1101_z2d_layer_authority_v128r1_20260824"/(h["host"]+".z2d")
        geo.history.link(pins, z2d, h["host_sha256"])
        cb, = [z for z in callbacks if z["z2d_name"] == h["host"]]
        lane = leaf(q, sid, slots, reqs)
        check(clocks.sc.cb.base.callback_id(z2d.read_bytes(), cb) == q and lane == 5 and
              labels[q] == cb["sound_code_name"] and h["host"] == site["host"] == prior["host"] and
              h["scene"] == site["scene"] == prior["scene"] and site["request"] == prior["request"] == str(q)
              and site["sound_id"] == prior["sound_id"] == str(sid) and site["bus"] == "SE" and
              int(h["first"]) == int(site["frame"]) == int(prior["relative_frame"]) == local and
              int(site["sample"]) == local*SPF and prior["in_base_as_separate_cue"] ==
              prior["actual_playback_known"] == prior["auto_add"] == "False", "secondary identity")
        roots = root_ops(ops, reqs, e, lane)
        path, = [Path(k) for k, digest in inputs.items() if digest == prior["sha256"]]
        _, chunk, bank = slots[sid]
        check(path.name == cb["ogg_name"] == f"snd_{sid:05d}_bank{bank:02d}_ogg_{chunk:05d}.ogg"
              and len(roots) == (2 if q == 947 else 3), "physical sound")
        n = int(prior["end"])-int(prior["start"])
        wave = prev.ogg.exact(path, prior["sha256"], n)
        pins[str(path)] = prior["sha256"]
        first = int(part["out"])+local
        check((int(part["first"])+local)*SPF == int(prior["start"]) and
              not any(c["request"] == str(q) or c["pcm_sha256"] == sha(wave) for c in calls),
              "not a new sound candidate")
        for c in [z for z in calls if z["event"] == e]:
            rq = int(c["request"])
            v, = [z for z in edits if z["event"] == e and z["request"] == str(rq)]
            item, = [z for z in mix["cues"] if z["unit"] == e and z["request"] == str(rq)]
            dest = int(v["mapped_start"])
            p = Path(item["source"])
            audio = prev.ogg.exact(p, c["source_sha256"], item["granule"])
            pins[str(p)] = c["source_sha256"]
            check(sha(audio) == c["pcm_sha256"] and v["action"] == "KEEP" and
                  dest == int(part["out"])*SPF+int(c["local"]) and int(v["samples_kept"]) == int(c["samples"])
                  and not audio[int(c["samples"]):].any(), "audio drift")
            other = leaf(rq, int(c["sound"]), slots, reqs)
            span, both = hit_counts(first*SPF, wave, dest, audio[:int(c["samples"])])
            check(span == old.pop((e, str(rq))) and lane != other, "overlap drift")
            comparisons.append(dict(event=e, request=q, lane=lane, other_request=rq, bus=c["bus"],
                                    other_lane=other, file_overlap=span, both_nonzero=both,
                                    other_nonzero_end=int(v["nonzero_end"]), candidate_start=first*SPF))
        route = [z["route"] for z in paths if e in z["events"].split("|")]
        check(len(route) == 10 and all(z["events"].split("|")[-1] == e for z in paths if z["route"] in route),
              "nonterminal effect")
        nz = int(np.flatnonzero(wave.any(axis=1))[-1])+1
        tail = (int(h["end"])-local)*SPF
        parent = (int(cut["parent"])-local)*SPF
        room = (int(part["out_end"])-first)*SPF
        check(min(parent, room) >= n and room-n == int(prior["remaining"]), "not inside cut")
        risks.append(dict(event=e, request=q, sound=sid, slot=lane, label=labels[q], routes="|".join(route),
            local=local, old=int(prior["start_frame"]), draft=first, draft_sample=first*SPF, samples=n,
            nonzero_end=nz, beyond_picture=max(0, n-tail), signal_extent_after=max(0, nz-tail),
            peak_after=float(np.abs(wave[tail:]).max(initial=0)), margin_main=parent-n, margin_edit=room-n,
            commands="|".join(roots), ogg_sha256=prior["sha256"], pcm_sha256=sha(wave),
            callback_in_child=True, start_observed_in_cat=False, stop_known=False, gain_known=False, add=False))
        if q == 1040:
            checks = reference_logs(root, pins, h, events, hosts, cuts, sites, labels[q])
    check(not old and not set(risks[0]["routes"].split("|")) & set(risks[1]["routes"].split("|")) and
          [z["draft"] for z in risks] == [1016, 1348] and [z["signal_extent_after"] for z in risks] == [0, 52672]
          and not any(z["both_nonzero"] for z in comparisons if z["bus"] == "SE"), "different branch or tail")
    summary = dict(events=2, positive_controls=len(checks), routes=20, nominal_slot=5,
                   affected_voices=sum(bool(z["both_nonzero"]) and z["bus"] == "VOICE" for z in comparisons),
                   affected_primary_se=0, conditional_only=True, render_allowed=False, human_approved=False,
                   upload=False, scope="Different events prove calls only. No cat playback, stop or gain inferred.")
    return fam.stages.policy.outputs(summary, pins, EFFECTS=risks, OVERLAPS=comparisons, CONTROLS=checks)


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
