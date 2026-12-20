"""Join the ranch's ten default misses and three held secondary scenes to the existing cut."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import audit_native416_ranch_conservation as edit
from . import audit_ac1101_secondary_scope as sec
from .audit_final_media_history import check, sha

geo, fam, stages, recut, fifo = edit.geo, edit.fam, edit.stages, edit.recut, edit.fifo
voice, cmd = edit.voice, sec.cmd
OUT = "native416_ranch_side_layers_v542_20261216"
V541 = "2B28510A2273703E2D0D98F1ED4ABFC37F1B59798F24DB1BA910EF9AFEF3E488"
DATA = {
    320: ("native416_scene_clocks_v320_20261213",
          "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"),
    327: ("native416_overlay_channels_v327_20261213",
          "DEA4303F8EAB174ABC28B1DDBF69D66273B2A03D3843819CEC2916903F44A3F4"),
    353: ("native416_movie_lookup_v353_20261213",
          "68C758BDEDDFA9F07AC18B0E84BFD4B53481EF371B66B66C05AB4196C1E50677"),
    403: ("native416_movie_dispatch_v403_20261213",
          "649CEAF3CE5575D44B1C19AE31F8F5E591FA2A7667465B099CE689DB847748DA"),
    454: ("native416_event_commands_v454_20261216",
          "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286"),
    487: ("ac1101_secondary_scope_v487_20261216",
          "32C9BCA7BC8EBB5335C34B34D78A82ADD295F999FAB75C656550EF145CB2F92E"),
}


def read(root, pins, number, *files):
    return geo.readback(root, pins, *DATA[number], files)


def local(rows):
    return [z for z in rows if z["event"].startswith("ac1102_")]


def same_span(unbound, peer, declaration):
    a = int(unbound["host_first"])+int(unbound["local_first"])
    b = int(unbound["host_first"])+int(unbound["local_end"])
    check(a < b and (a, b) == (int(declaration["first"]), int(declaration["end"])) and
          all(unbound[k] == peer[k] for k in ("event", "host", "host_first", "local_first", "local_end",
              "cut", "host_frames", "loop", "mode", "node_flags", "child_order", "slot", "parameter_sha256")),
          "missing layer has no distinct bound sibling at this time")
    check(unbound["tag"] != peer["tag"] and unbound["renderer_state"] == "3" and peer["renderer_state"] == "1"
          and not unbound["identity"] and peer["identity"] and unbound["bound_same_span"] == peer["name"]
          and declaration["same_span"] == f'0x{0x70000000+int(peer["tag"]):08x}:'+peer["identity"],
          "substitution or selector drift")
    return a, b


def peers(root, pins, layers, spans):
    missing, schedule = edit.read_old(root, pins, "UNBOUND_ADD.csv", "SCHEDULE.csv")
    siblings, = read(root, pins, 353, "HELD_SIBLINGS.csv")
    failed, = read(root, pins, 403, "MISSES.csv")
    siblings, failed = local(siblings), local(failed)
    check(len(missing) == len(siblings) == len(failed) == 10 and len(schedule) == 59 and
          sum(z["status"] == "NO_TABLE_NAME" for z in layers) == 10, "missing layer set")
    result = []
    for z in missing:
        event, host, name = z["event"], z["host"], z["name"]
        def lookup(rows, k, v):
            row, = [x for x in rows if x["event"] == event and x["host"] == host and x[k] == v]
            return row
        sibling = lookup(siblings, "absent", name)
        absent = lookup(failed, "source", name)
        direct = lookup(layers, "source", name)
        peer = lookup(schedule, "name", sibling["separate_name"])
        normal = lookup(layers, "source", peer["name"])
        check(sibling["status"] == "DEFAULT_MISS_NOT_A_SUBSTITUTE" and sibling["tag"] == z["tag"] and
              sibling["separate_tag"] == peer["tag"] and sibling["separate_id"] == normal["identity"] ==
              peer["identity"] and normal["status"] == "STRUCTURAL_KEY" and
              all(absent[k] == v for k, v in direct.items()) and absent["status"] == "NO_TABLE_NAME" and
              absent["default_no_primitive"] == "True" and absent["substitute"] == "False" and
              absent["runtime_remap"] == sibling["runtime_override"] == "UNOBSERVED", "remap status")
        a, b = same_span(z, peer, absent)
        chapter = spans[event]
        offset = chapter["start_frame"]
        frames, samples = recut.dual.indices(peer, chapter["frames"])
        check((int(normal["first"]), int(normal["end"])) == (a, b) and
              (int(frames[0]), int(frames[-1])+1) == (a, a+len(frames)) and
              len(frames) == int(peer["destinations"]) and
              sha(np.column_stack((frames, samples)).astype("<i4")) == peer["frame_map_sha256"],
              "sibling frame coverage")
        result.append(dict(event=event, host=host, missing=name, tag=z["tag"], sibling=peer["name"],
                           separate_tag=peer["tag"], identity=peer["identity"], local_first=a, local_end=b,
                           start=offset+a, first_pass_end=offset+b, scheduled_end=offset+a+len(frames),
                           ordinary_samples=len(frames), replayed=int(peer["replayed"]), default_draw=False,
                           runtime_override="UNOBSERVED", substitute=False))
    check(len({(v["event"], v["host"], v["missing"]) for v in result}) == 10 and
          len({v["missing"] for v in result}) == 4 and len({v["identity"] for v in result}) == 4 and
          sum(v["ordinary_samples"] for v in result) == 1575 and sum(v["replayed"] for v in result) == 495,
          "ordinary layer census")
    return result


def continuous(start, end, layers):
    check(0 <= start < end and layers, "invalid scene")
    cursor = start
    for z in layers:
        n = int(z["source_frames"])
        check(int(z["first"]) == cursor and n == int(z["layout_frames"]) > 0 and
              int(z["end"]) == cursor+n and z["status"] == "STRUCTURAL_KEY" and
              z["identity"], "gap or overlap")
        cursor += n
    check(cursor == end, "incomplete first traversal")


def load_effects(root, pins, ref, proof):
    # Reuse only source bytes, never the other family's occurrence or playback verdict.
    _, slots, reqs, _ = cmd.tables(root, pins)
    info, = read(root, pins, 327, "INPUTS.json")
    waves = {}
    for z in ref:
        q, sid = int(z["request"]), int(z["sound"])
        lane = sec.leaf(q, sid, slots, reqs)
        _, chunk, bank = slots[sid]
        path, = [Path(f) for f, h in info.items() if h == z["ogg_sha256"]]
        check(lane == bank == int(z["slot"]) == 5 and proof[str(path)] == info[str(path)] and
              path.name == f"snd_{sid:05d}_bank{bank:02d}_ogg_{chunk:05d}.ogg", "wrong sound reference")
        wave = sec.prev.ogg.exact(path, z["ogg_sha256"], int(z["samples"]))
        pins[str(path)] = z["ogg_sha256"]
        check(sha(wave) == z["pcm_sha256"] and np.flatnonzero(wave.any(axis=1))[-1]+1 ==
              int(z["nonzero_end"]), "wrong sound tail")
        waves[z["request"]] = (wave, z)
    check(len(waves) == len(ref) == 2, "wrong effects")
    return waves, reqs


def margins(start, main_end, edit_end, samples, last):
    check(0 < last <= samples and 0 <= start < main_end <= edit_end and
          (edit_end-start)*1600 >= samples, "effect timing outside edit")
    return dict(raw_room=(edit_end-start)*1600-samples, nonzero_room=(edit_end-start)*1600-last,
                after_main=max(0, last-(main_end-start)*1600))


def secondary(root, pins, layers, spans, comparison, cues, audio):
    events, cuts, hosts, sites = read(root, pins, 320, "EVENTS.csv", "CUTS.csv", "HOSTS.csv", "SECONDARY.csv")
    original, = edit.read_old(root, pins, "SECONDARY_HELD.csv")
    old, = read(root, pins, 327, "EFFECTS.csv")
    sources, proof = read(root, pins, 487, "EFFECTS.csv", "INPUTS.json")
    ops, = read(root, pins, 454, "COMMANDS.csv")
    waves, requests = load_effects(root, pins, sources, proof)
    check(local(sites) == original and len(original) == len(local(old)) == 3 and
          all(z["request"] not in waves for z in cues), "secondary inclusion changed")
    result, overlaps = [], []
    pcm, _, _ = fifo.sound_bank(root, pins)
    for site in original:
        e, q, scene = site["event"], site["request"], site["scene"]
        chapter, track = spans[e], comparison[e]
        parent, = [z for z in events if z["event"] == e]
        main, = [z for z in cuts if z["event"] == e and z["role"] == "primary"]
        cut, = [z for z in cuts if z["event"] == e and z["role"] == "secondary"]
        host, = [z for z in hosts if z["event"] == e and z["role"] == "secondary"]
        earlier, = [z for z in old if z["event"] == e]
        media = [z for z in layers if z["event"] == e and z["role"] == "secondary"]
        wave, source = waves[q]
        check(earlier["request"] == q and earlier["scene"] == parent["secondary"] == scene and
              parent["primary_index"] == "0" and source["sound"] == site["sound_id"] and site["bus"] == "SE"
              and earlier["visual_scope"] == "EXPLICIT_VISUAL_EXCLUSION" and
              earlier["observed_start"] == earlier["observed_stop"] == earlier["auto_add"] == "False" and
              all(all(z[k] == site[k] for k in ("scene", "cut", "cut_offset", "cut_frames", "address"))
                  for z in [cut, host, *media]), "unbound second scene")
        start = int(site["frame"])
        end = start+int(site["cut_frames"])
        primary = int(main["cut_frames"])
        check(start == int(host["start"]) == int(site["cut_offset"]) and
              int(host["frames"]) == end-start and host["host"] == site["host"] and
              int(site["sample"]) == start*1600 and int(earlier["sample"]) ==
              (chapter["old_first"]+start)*1600 and end <= chapter["frames"], "scene origin")
        continuous(start, end, media)
        check({z["host"] for z in media} == {host["host"]} and
              all(z["identity"] not in {x["identity"] for x in layers if x["role"] == "primary"}
                  for z in media), "ambiguous overlay")
        room = margins(start, primary, chapter["frames"], len(wave), int(source["nonzero_end"]))
        check(room["raw_room"] == int(earlier["near_end_sample_margin"]) and
              max(0, len(wave)-(end-start)*1600) == int(earlier["beyond_picture"]), "margins disagree")
        operations = sec.root_ops(ops, requests, e, 5)
        bound = []
        for cue in [v for v in cues if v["unit"] == e]:
            pos, stem = cue["start_sample"], pcm(cue["sha256"])[:cue["assigned_samples"]]
            check(pos+track["first"]*1600 == cue["assigned_start"] and len(stem) == cue["samples"],
                  "unbound primary mix")
            bound.append((pos, stem))
            if pos < start*1600+len(wave) and pos+len(stem) > start*1600:
                n, nz = sec.hit_counts(start*1600, wave, pos, stem)
                overlaps.append(dict(event=e, effect=q, with_request=cue["request"], bus=cue["bus"],
                                     samples=n, both_nonzero=nz, scheduled_together=False))
        window = audio[1600*track["first"]:1600*track["end"]]
        fit = fifo.fit(window, start*1600, start*1600+len(wave), (start*1600, wave), bound)
        check(abs(fit["gain"]) < .005, "possible secondary sound in primary edit")
        controls = [fifo.fit(window, start*1600, min(start*1600+len(wave), pos+len(s)), (pos, s),
                             [other for other in bound if other[0] != pos]+[(start*1600, wave)])
                    for pos, s in bound if pos <= start*1600 < pos+len(s)]
        check(len(controls) == 2 and min(x["cosine"] for x in controls) > .98, "primary controls")
        result.append(dict(event=e, scene=scene, host=site["host"], request=q, sound=source["sound"],
                           route_count=len(parent["routes"].split("|")), cut_sha256=cut["sha256"],
                           host_sha256=host["sha256"], ogg_sha256=source["ogg_sha256"],
                           old_first=chapter["old_first"]+start, new_first=track["first"]+start,
                           new_end=track["first"]+end, first=start, end=end, main_end=primary,
                           frames_past_main=max(0, end-primary), slack=chapter["frames"]-end,
                           ids="|".join(z["identity"] for z in media), size=media[0]["width"]+"x"+media[0]["height"],
                           mode=json.loads(host["flags"])[1], loop=host["loop"], **room,
                           root_ops="|".join(operations), fit_gain=fit["gain"],
                           controls_min_cosine=min(x["cosine"] for x in controls),
                           observed_start=False, observed_stop=False, add=False))
    check([v["frames_past_main"] for v in result] == [86, 81, 0] and
          [v["slack"] for v in result] == [4, 10, 38] and
          [v["after_main"] for v in result] == [0, 0, 15872] and
          result[0]["cut_sha256"] == result[1]["cut_sha256"] and result[0]["ids"] == result[1]["ids"] and
          Counter(x["bus"] for x in overlaps) == {"SE": 3, "VOICE": 3}, "secondary windows")
    return result, overlaps


def build(root):
    pins = {}
    proof, = geo.readback(root, pins, edit.OUT, V541, ["SUMMARY.json"])
    cuts, cues, qa = edit.read_edit(root, pins, "SPANS.csv", "CUES.json", "QA.json")
    check(proof["new_frames"] == qa["frames"] == 3527 and not (qa["approved"] or qa["replace_current"])
          and qa["status"] == "INTERNAL_COMPARISON_HOLD", "not the held recut")
    spans = geo.keyed(edit.typed(cuts), "event")
    comparison = {e: dict(first=z["start_frame"], end=z["end_frame_exclusive"]) for e, z in spans.items()}
    path = recut.path_at(root/recut.OUT, "none")
    geo.history.link(pins, path, qa["editions"]["none"]["sha256"])
    check(voice.grid.cap.stream_sha(path, "a:0") == qa["editions"]["none"]["aac"], "changed comparison audio")
    audio = recut.dual.fx.audio(path)
    layers, = read(root, pins, 320, "LAYERS.csv")
    add = peers(root, pins, local(layers), spans)
    effects, overlap = secondary(root, pins, local(layers), spans, comparison, cues, audio)
    summary = dict(unbound_add=len(add), distinct_names=len({z["missing"] for z in add}),
                   default_primitives=0, ordinary_layer_samples=sum(z["ordinary_samples"] for z in add),
                   scenes=len(effects), secondary_uses=sum(z["route_count"] for z in effects),
                   voices_overlapped=sum(z["bus"] == "VOICE" for z in overlap), observed=0, upload=False,
                   render_allowed=False, human_approved=False,
                   scope="Default name misses do not create an extra movie. No substitution, override or "
                         "actual stop inferred. Test the first pass only; do not extend effects by the slack "
                         "or borrow the other family's device calls. Measured on existing v361 AAC only.")
    return stages.policy.outputs(summary, pins, DEFAULTS=add, SECONDARY=effects, CONDITIONAL=overlap)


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
