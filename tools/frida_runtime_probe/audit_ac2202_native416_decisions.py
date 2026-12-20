"""Source-bound, no-BGM edit decision list for the 416 Kuroe hallucination variants.

The editorial policy preserves full audio and repeats only the declared picture loop.
It is not proof of how long a player stays or where the result cuts off the voice.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_revival_clocks as prior
from . import audit_native416_stage_change_variants as stage
from . import audit_native416_buffer_observations as buffers
from .audit_final_media_history import check, sha

geo, fam, bank = prior.geo, prior.fam, prior.bank
OUT = "ac2202_native416_decisions_v601_20261216"
FAMILY = "ac2202"
V493 = ("native416_pending_source_matrix_v493_20261216",
        "894E75CF810599414CB086D1957C591E4658BEE282F8729108C84A509F0C9E6A")
SPF = 1600
# Explicitly ordered by the named tiers, never the numerical suffix of a source.
TIERS = {"5800_黒江幻聴_弱_001": ("S", "1286", "8056"),
         "5801_黒江幻聴_弱→強_002": ("M", "1287", "8057"),
         "5802_黒江幻聴_弱→強→確_003": ("L", "1288", "8058")}
RESULT = "ac2202_005"


def select(rows, field="family", value=FAMILY):
    return [z for z in rows if z[field] == value]


def plan(first, cut, samples, loop):
    check(0 < first == loop < cut and samples > 0, "no author loop")
    stop = max(cut, (samples+SPF-1)//SPF)
    length = cut-first
    full, last = divmod(stop-first, length)
    check(full >= 1 and (stop == cut or 0 <= stop*SPF-samples < SPF), "invalid rounding")
    # Half-open source intervals. The intro is never repeated.
    return stop, [(0, first)] + [(first, cut)]*full + ([(first, first+last)] if last else [])


def source_spans(layers, host, stop):
    intro, lp = sorted(layers, key=lambda a: int(a["first"]))
    cut, seam = int(host["frames"]), int(host["loop"])
    check(host["status"] == "STRUCTURAL_KEY" and host["start"] == host["layout_delta"] == "0"
          and host["flags"] == "[0, 3, 1]" and host["calls"] == "0"
          and json.loads(host["fields"]) == [0, cut-1]*3+[-1]
          and intro["identity"] != lp["identity"] and lp["source"] == intro["source"]+"_LP",
          "picture controller")
    for row, a, b in ((intro, 0, seam), (lp, seam, cut)):
        check(row["host"] == host["host"] and row["event"] == host["event"] and
              row["role"] == "primary" and row["status"] == "STRUCTURAL_KEY" and
              (int(row["first"]), int(row["end"])) == (a, b) and
              int(row["source_frames"]) == int(row["layout_frames"]) == b-a and
              (row["width"], row["height"], row["blend"], row["opacity"]) == ("416", "232", "0", "1.0")
              and json.loads(row["xy"]) == [512, 288] and row["cut_frames"] == host["frames"]
              and row["cut_offset"] == "0" and row["source"] == row["authored"], "layer intervals")
    frames, spans = plan(int(intro["end"]), cut, stop, seam)
    return frames, [(intro if a == 0 else lp, b-a) for a, b in spans]


def coverage(root, pins):
    pending, = geo.readback(root, pins, *bank.cat.V483, ["PENDING_SCOPE.csv"])
    state, = select(pending)
    check(state["state"] == "AUDIENCE_CODE_AUDIT" and state["native_source_entries"] == "6", "scope")
    cats, grid = geo.readback(root, pins, *bank.previous.V520R, ["CATEGORIES.csv", "PATTERNS.csv"])
    paths, = geo.readback(root, pins, stage.contexts.OUT, stage.V497, ["ROWS.csv"])
    cat, = select(cats)
    patterns = geo.keyed(select(grid), "row")
    check((cat["category"], cat["kind"], cat["rows"]) == ("55", "69", "5"), "category")
    ev, cmds = geo.readback(root, pins, stage.slot.pairs.matrix.CMD, stage.slot.pairs.matrix.V454,
                           ["EVENTS.csv", "COMMANDS.csv"])
    events = geo.keyed(select(ev), "event")
    selected = geo.keyed(select(paths), "row")
    states, seq = geo.readback(root, pins, *V493, ["EVENTS.csv", "SELECTORS.csv"])
    current = geo.keyed(select(seq), "row")
    record = geo.keyed(select(states), "event")
    check(set(record) == set(events) and len(events) == 4 and len(select(cmds)) == 6 and
          set(selected) == set(patterns) == set(current) == set("01234"), "lost selector or command")
    commands = geo.keyed([z for z in select(cmds) if z["event"] != RESULT], "label")
    check(set(commands) == set(TIERS), "missing intensity")
    mapping = {}
    for label, (tier, se, voice) in TIERS.items():
        cmd = commands[label]
        name = cmd["event"]
        check(cmd["operation"] == "PLAY" and cmd["bus"] == "SE" and cmd["request"] == se and
              cmd["delay_ms"] == "0" and cmd["nominal_slots_1"] == "3" and
              cmd["event_key"] == events[name]["event_key"] and record[name]["issues"] == "TAIL_POLICY"
              and record[name]["missing"] == "0" and events[name]["sound_count"] == "1", "direct SE")
        mapping[name] = tier, se, voice, label
    exits = select(cmds, "event", RESULT)
    check([(z["operation"], z["request"], z["nominal_slots_1"], z["delay_ms"]) for z in exits] ==
          [("STOP_CHANNEL", "67", "1", "0"), ("STOP_MASK", "75", "8|9|10|22|23|24", "0"),
           ("PLAY", "1290", "3", "0")] and record[RESULT]["other_size"] == "2"
          and record[RESULT]["references"] == "0", "result or stop policy changed")
    visits, table = Counter(), []
    for row, z in sorted(selected.items()):
        check(current[row]["assignments"] == z["assignments"] and z["merge_allowed"] == "False"
              and patterns[row]["kind"] == "69" and patterns[row]["category"] == "55", "route change")
        cells = [s.split(":") for s in z["assignments"].split("|")]
        col, head = cells[0]
        check(col == "0" and head in mapping and cells[1:] in ([], [["4", RESULT]]), "unknown role")
        for key, event in cells:
            check(f"69:{row}:{key}" in events[event]["selector_visits"].split("|"),
                  "missing EventInfo binding")
            visits[event] += 1
        table.append(dict(row=row, pattern=patterns[row]["label"], cells=z["assignments"],
                          tier=mapping[head][0], event=head, has_result=len(cells) == 2,
                          possible_voice_stop=len(cells) == 2, actual_transition_frame=None,
                          full_route_covered=False))
    check(len(mapping) == 3 and visits[RESULT] == 3 and visits.total() == 8 and
          [z["tier"] for z in table] == list("SMLSM"), "route aliases")
    return mapping, events, table


def read_planes(root, pins):
    src, = geo.readback(root, pins, stage.mana.OUT, stage.V500, ["SOURCES.csv"])
    packs, db = geo.pictures(root, pins)
    frame_keys, details, index = {}, [], {}
    for z in select(src, "owner"):
        k = z["identity"]
        check(all(z[field] == db[k][field] for field in
                  ("owner", "name", "frames", "offset", "size", "raw_sha256", "color_sha256", "alpha_sha256"))
              and z["sfa_packets"] == "0" and z["refs"] == "1" and k not in frame_keys, "raw identity")
        yuv, alpha, keys, info = stage.hold.bounds.prior.channels.planes(
            packs, dict(z, width=416, height=232), z["raw_sha256"])
        check(info["ignored_sfa_packets"] == 0 and alpha.min() == 255 and len(keys) == len(yuv),
              "unaccounted sound or transparency")
        frame_keys[k] = keys
        index[k] = z["name"]
        details.append(dict(info, name=z["name"], color=z["color_sha256"], alpha=z["alpha_sha256"]))
    check(len(details) == 6 and len(set(k for keys in frame_keys.values() for k in keys)) ==
          sum(map(len, frame_keys.values())) == 762, "unresolved picture duplication")
    return frame_keys, details, index


def bind_sound(pins, site, binding, cut, entry, speaker):
    name = site["event"]
    role, slot = ("VOICE", "8") if speaker else ("SE", "3")
    start = int(site["start_sample"])
    frames = int(site["samples"])
    digest = site["sha256"]
    check(site["clock"] == ("parent_frame" if speaker else "event_ms")
          and binding["request"] == site["request"] and binding["event"] == cut["event"] == name
          and site["cut_sha256"] == cut["sha256"] and site["address"] == cut["address"]
          and site["parent_frames"] == cut["cut_frames"] and binding["blocked"] == "False"
          and binding["source_sha256"] == entry["sha256"] == digest and site["bus"] == binding["bus"] == role
          and binding["slot"] == slot and binding["delay"] == "0"
          and int(binding["nominal"]) == int(binding["projected"]) == start
          and int(binding["length"]) == int(entry["eos"]) == frames
          and int(site["end_sample"]) == start+frames and entry["channels"] == "2", "audio binding")
    if speaker:
        check(speaker["status"] == "STRUCTURAL_KEY" and speaker["calls"] == "1" and
              site["host_sha256"] == speaker["sha256"] and site["host"] == speaker["host"]
              and site["key_offset"] == speaker["key_offset"] and speaker["layout_delta"] == "0"
              and site["parent_frame"] == speaker["start"] and
              start == int(speaker["start"])*SPF, "child without parent")
    else:
        check(start == 0 and site["origin"] == "event" and not site["host"], "SE timing")
    wave = buffers.source(pins, entry)
    return dict(event=name, request=site["request"], role=role, slot=slot, start=start,
                samples=frames, end=start+frames, path=entry["path"], sha256=digest, pcm=sha(wave),
                host_sha256=site["host_sha256"], cut_sha256=cut["sha256"], plays=1, retrigger=False)


def build(root):
    pins = {}
    mapping, events, paths = coverage(root, pins)
    keys, sources, names = read_planes(root, pins)
    scenes, cuts, hosts, layers = [select(z) for z in geo.readback(
        root, pins, *stage.clocks.V320, ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv"])]
    check(set(geo.keyed(scenes, "event")) == set(events) == set(geo.keyed(cuts, "event")) and
          all(not (q["control"] or q["secondary"] or q["overlays"]) and
              q["key"] == events[q["event"]]["event_key"] for q in scenes), "additional plane or control")
    check([(z["width"], z["height"], z["identity"]) for z in select(layers, "event", RESULT)] ==
          [("512", "416", "main:3192"), ("512", "416", "main:3193")], "deferred result changed")
    sites, = geo.readback(root, pins, *prior.V445, ["AUDIO_SITES.csv"])
    bindings, = geo.readback(root, pins, *bank.previous.V459, ["BINDINGS.csv"])
    src = {z["sha256"]: z for z in buffers.clocks(root, pins).values()}
    first, blocks, sounds, frames, edits = 0, [], [], [], []
    for event, (tier, se, voice, label) in mapping.items():
        cut, = select(cuts, "event", event)
        local_hosts = select(hosts, "event", event)
        visual, = [v for v in local_hosts if v["layers"] == "2"]
        speaker, = [v for v in local_hosts if v["calls"] == "1"]
        check(len(local_hosts) == 2 and visual["host"].endswith("_"+tier)
              and visual["frames"] == cut["cut_frames"], "host coverage")
        at = geo.keyed(select(sites, "event", event), "request")
        stamps = geo.keyed(select(bindings, "event", event), "request")
        check(set(at) == set(stamps) == {voice, se}, "missing or extra sound")
        cues = [bind_sound(pins, at[k], stamps[k], cut, src[at[k]["sha256"]], speaker if k == voice else None)
                for k in (se, voice)]
        length, spans = source_spans(select(layers, "event", event), visual, max(z["end"] for z in cues))
        for cue in cues:
            sounds.append(dict(cue, global_start=first*SPF+cue["start"], global_end=first*SPF+cue["end"]))
        blocks.append(dict(event=event, key=events[event]["event_key"], tier=tier, label=label,
                           rows="|".join(z["row"] for z in paths if z["event"] == event),
                           first=first, end=first+length, frames=length, start_sample=first*SPF,
                           end_sample=(first+length)*SPF, parent_frames=int(visual["frames"]),
                           additional_loop_frames=length-int(visual["frames"]),
                           se=se, voice=voice, primary_sha256=cut["sha256"], host_sha256=visual["sha256"],
                           actual_exit_known=False, transition_to_result=False))
        for i, (layer, count) in enumerate(spans):
            ident = layer["identity"]
            check(layer["source"] == names[ident] and 0 < count <= len(keys[ident]), "source limit")
            pos = len(frames)
            edits.append(dict(event=event, tier=tier, plane=ident, source=names[ident], iteration=max(0, i-1),
                              start=pos, end=pos+count, local_first=0, local_end=count, replay=i >= 2))
            for j in range(count):
                frames.append(dict(frame=pos+j, event=event, plane=ident, local=j, replay=i >= 2,
                                   yuv=keys[ident][j][:64], alpha=keys[ident][j][64:]))
        first += length
        check(len(frames) == first, "edit gap")
    check([z["frames"] for z in blocks] == [312, 312, 415] and [z["tier"] for z in blocks] == list("SML")
          and len({z["pcm"] for z in sounds}) == 6 and len({z["yuv"] for z in frames}) == 762
          and {z["plane"] for z in edits} == set(keys)
          and sum(z["replay"] for z in frames) == 277, "coverage gap")
    summary = dict(events=len(events), native_chapters=len(blocks), planned_groups=1, first_watch_delta=0,
                   picture_sources=len(sources), unique_before_loop=762, declared_replay=277,
                   frames=first, samples=first*SPF, speaker_sites=3, se_sites=3, bgm_sites=0,
                   result_512=RESULT, result_visits=3, rows=len(paths), full_routes=False,
                   render_allowed=False, media_changed=False, human_approved=False, upload=False,
                   scope="Editorial no-BGM full-source EDL. No live cut time, transition to 005, "
                         "result coverage, player session, loudness, human approval or publication claim.")
    return fam.stages.policy.outputs(summary, pins, DECISIONS=blocks, SELECTORS=paths, SOURCES=sources,
                                     SPANS=edits, FRAME_MAP=frames, AUDIO=sounds)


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
