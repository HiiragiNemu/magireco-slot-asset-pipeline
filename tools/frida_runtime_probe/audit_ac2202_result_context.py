"""Separate identical result layers from scene, voice and sound identities across three CZ families."""
import argparse
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

from . import audit_ac2202_caption_trial as caption
from .audit_final_media_history import check, sha

edl = caption.edl
bank, geo, fam, audio = edl.bank, edl.geo, edl.fam, edl.prior.audio
OUT = "ac2202_result_context_v603_20261216"
ASSIGNED = {1271: "ac2201_005", 1290: "ac2202_005", 1293: "ac2203_003"}
UNASSIGNED = {1289, 1294}
RESULT = ("main:3192", "main:3193")


def compare(left, right, packets, waves):
    a, b = packets[left], packets[right]
    check(len(a) == len(b), "different packet counts")
    different = [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]
    stats = audio.comparison(waves[left], waves[right])
    first_common = 0 if stats["exact"] else stats["last"]+1
    check(different in ([], [0], [0, 1]) and (different or stats["exact"]), "novel packet variation")
    return dict(left=left, right=right, packets=len(a), changed_packets="|".join(map(str, different)),
                common_tail=len(waves[left])-first_common, **stats, merge_allowed=False)


def scenes(root, pins):
    stage = edl.stage
    cuts, layers, hosts, events = geo.readback(root, pins, *stage.clocks.V320,
                                              ["CUTS.csv", "LAYERS.csv", "HOSTS.csv", "EVENTS.csv"])
    sites, = geo.readback(root, pins, *edl.prior.V445, ["AUDIO_SITES.csv"])
    bindings, = geo.readback(root, pins, *bank.previous.V459, ["BINDINGS.csv"])
    _, _, ops, full, commands, components, labels, _ = bank.cat.load(root, pins)
    callbacks = geo.pinned(pins, root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv",
                           bank.previous.marker.CHILD)
    check((len(full), len(commands), len(components), len(callbacks)) == (9732, 7996, 8153, 4454),
          "table coverage")
    for d in ("ac2202_004", "ac2203_004"):
        check(not any(d in (v["main_animations"]+"|"+v["overlays"]+"|"+v["primary_animation"])
                      for v in full.values()), "additional animation reference")
    group = {int(k) for k, z in labels.items() if z["duration_ms_u32"] == "14665"}
    check(group == ASSIGNED.keys() | UNASSIGNED, "inspect additional 14665 ms request")
    tokens = set(map(str, group))
    for table, field in [(commands, "request_id"), (components, "leaf_request_id")]:
        found = [(int(z[field]), z["primary_animation"]) for z in table if z[field] in tokens]
        check(found == list(ASSIGNED.items()), "parent or leaf difference")
    check(not any(z["sound_request_id"] in tokens for z in callbacks), "separate child sound")
    shared = [z for z in layers if z["identity"] in RESULT]
    check(len(shared) == 6 and {x["event"] for x in shared} == set(ASSIGNED.values()), "additional owner")
    rows = []
    for req, name in ASSIGNED.items():
        def select(table):
            return edl.select(table, "event", name)
        cut, = select(cuts)
        event, = select(events)
        pictures = select(layers)
        clips = select(shared)
        check(tuple(z["identity"] for z in clips) == RESULT and all(
            z["width"] == "512" and z["height"] == "416" for z in clips)
            and [(z["first"], z["end"]) for z in clips] == [("0", "202"), ("202", "292")],
            "different layer windows")
        bg = [z["identity"] for z in pictures if z["identity"] not in RESULT]
        check(bg == (["main:3186", "main:3188"] if name == "ac2203_003" else []), "additional layer")
        host, = [z for z in select(hosts) if z["host"] == clips[0]["host"] == clips[1]["host"]]
        positions = geo.keyed(select(sites), "bus")
        voice, se = positions["VOICE"], positions["SE"]
        child, = [z for z in select(hosts) if z["host"] == voice["host"]]
        v = geo.keyed(select(bindings), "bus")
        check(set(v) == set(positions) == {"VOICE", "SE"} and se["request"] == str(req)
              and voice["request"] == "9737" and voice["host_sha256"] == child["sha256"]
              and voice["key_offset"] == child["key_offset"] and voice["clock"] == "parent_frame"
              and child["start"] == voice["parent_frame"] == "180" and
              any(z["sound_request_id"] == "9737" and z["z2d_name"] == child["host"] for z in callbacks),
              "voice or sound assignment")
        for a in positions.values():
            z = v[a["bus"]]
            check(z["source_sha256"] == a["sha256"] and a["cut_sha256"] == cut["sha256"]
                  and z["nominal"] == z["projected"] == a["start_sample"]
                  and z["request"] == a["request"], "time or provenance")
        stops = [z["request"] for z in select(ops) if z["operation"].startswith("STOP")]
        check(stops == (["67"] if bg else ["67", "75"]), "different stop")
        rows.append(dict(event=name, visits=event["routes"], key=event["key"], foreground=host["sha256"],
                         foreground_ids="|".join(RESULT), background="|".join(bg),
                         cut_frames=int(cut["cut_frames"]), stops="|".join(stops),
                         se=req, slot=v["SE"]["slot"], source=se["sha256"], voice=voice["request"],
                         child=child["host"], speech=voice["sha256"], voice_start=int(voice["start_sample"]),
                         voice_end=int(voice["end_sample"]), alias_entire_event=False))
    check(len({z["speech"] for z in rows}) == len({z["foreground"] for z in rows}) == 1
          and [z["cut_frames"] for z in rows] == [267, 267, 250]
          and {z["voice_start"] for z in rows} == {288000}, "result clock")
    return labels, rows


def build(root):
    pins = {}
    labels, results = scenes(root, pins)
    selected, = geo.readback(root, pins, edl.OUT, caption.V601, ["SELECTORS.csv"])
    check(sum(z["has_result"] == "True" for z in selected) == 3, "missing result edge")
    records, _, _, prior = bank.compare(root, pins)
    _, _, commands, _ = bank.cmd.tables(root, pins)
    group = sorted(ASSIGNED.keys() | UNASSIGNED)
    refs = [(r, w[20], w[21]) for r, rows in commands.items() for w in rows
            if w[2] == 1 and (w[20] in group or w[21] in group)]
    check(sorted(refs) == [(k, k, 0xffffffff) for k in group], "additional compound reference")
    records_out, waves, packets = [], {}, {}
    with ZipFile(prior["apk"]) as package, package.open("assets/ogg.bin") as f:
        for req in group:
            z = records[req]
            f.seek(z["ogg_offset"])
            raw = f.read(z["size"])
            evidence, waves[req] = audio.decode(raw, z)
            _, pages = audio.vor.unwrap(raw)
            packets[req] = [p for _, _, page in pages[2:] for p in page]
            check(len(waves[req]) == 703953 and len(packets[req]) == 690 and z["physical"] == z["slot"],
                  "unbound stereo clock")
            if req in ASSIGNED:
                match, = [s for s in results if s["se"] == req]
                check(match["source"] == z["digest"] and int(match["slot"]) == z["slot"], "record mismatch")
            records_out.append(dict(request=req, assigned=ASSIGNED.get(req, ""), label=labels[str(req)]["code_name"],
                                    resource=z["sound"], slot=z["slot"], digest=z["digest"], smz=z["smz"],
                                    samples=z["samples"], pcm=evidence["pcm"], packet_key=evidence["packet_key"],
                                    status="DEFER_RESULT" if req in ASSIGNED else "SOUND_ONLY_NO_EVENT_BINDING"))
    pairs = [compare(a, b, packets, waves) for a, b in combinations(group, 2)]
    check([(z["left"], z["right"]) for z in pairs if z["exact"]] == [(1271, 1294)]
          and min(z["common_tail"] for z in pairs) == 703697, "changed shared tail")
    summary = dict(presentations=len(results), foreground_layers=2,
                   selector_positions=sum(len(z["visits"].split("|")) for z in results),
                   voice_sources=1, assigned_se=3, se_compared=len(group),
                   unbound_requests=sorted(UNASSIGNED), distinct_pcm=len({z["pcm"] for z in records_out}),
                   exact_pairs=sum(s["exact"] for s in pairs), common_suffix=703697,
                   media_changed=False, human_approved=False, upload=False, render_allowed=False,
                   scope="No assigned fourth outcome in these event tables. Shared foreground and late audio "
                         "are not equivalent contexts. Preserve every reference. Do not invent 004 or append 512.")
    return fam.stages.policy.outputs(summary, pins, RESULTS=results, AUDIO=records_out, PAIRS=pairs)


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
