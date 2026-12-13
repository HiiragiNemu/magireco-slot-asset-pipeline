"""Rebuild the v23 ranch edit in memory from its bounded sources and check all 31 paths.

The reference is the old *edit grid*, not the old burnt-in pixels. Resolve a
layer only under its own scene clock. This audit neither publishes nor retimes.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct

import numpy as np

from . import audit_native416_variant_entries as variants
from . import audit_ac1103_device_comparison as device
from . import repair_ac1103_shared_entries as shared
from .audit_final_media_history import check, sha

dual, geo, history = variants.dual, variants.geo, variants.history
SPF, F = dual.SPF, "ac1102"
OUT = "native416_ranch_replay_v360_20261213"
V358 = "E57088511347F3F0640D543D6604BDC8A49F14AAC2871953E8BFE616DAE62633"
V120 = "EFA41DF7BFB8BA3E1AC808C0230E909D94B277DDF07C894CB1FE91B349C324CC"
V77 = "6B10D339BE273B114E3868E16FEE21D89C04D6421B8C678600D6D69A96AAD8EB"
LOGS = {"event": "E45B5C8848190D59337C2BB1BFAA683C1DEC6FBD1A0A5CA7AE29EFB9D7E76ADD",
        "runtime": "6529709A1B72C1CD800E28F2DFCF47B6CB0E5830A3B3500001FDAC43210C5FC6"}
RGB = "14076763D307A7B525426942EEFFB1897E7D5E699D521C1AA6DC7221186A7924"
PCM = "7DB38B70CA5596FAED9384246ABF99F2F5610A8A8600B9842DDC014AD756A840"
MISSING_OLD = {"ac1102_007", "ac1102_013", "ac1102_014", "ac1102_015"}
PAIR = {"ac1102_001": ("ac1102_010", 80, 80, 130),
        "ac1102_009": ("ac1102_011", 80, 80, 121),
        "ac1102_005": ("ac1102_008", 176, 181, 313)}


def chronological(events, order):
    positions = [order.index(e) for e in events]
    return positions == sorted(set(positions))


def route_table(rows, previous, directory, order):
    check(len(set(order)) == len(order) == 15 and previous["presentation_universe"]["ordered_events"] == order,
          "presentation inventory")
    paths = defaultdict(dict)
    for row in rows:
        if row["family"] != F:
            continue
        check(row["kind"] == str(directory["kind"]) == "54", "wrong direction group")
        for token in row["routes"].split("|"):
            i, slot = map(int, token.split(":"))
            check(slot not in paths[i], "duplicate route slot")
            paths[i][slot] = row["event"]
    resolved, missing = directory["source_resolved_routes"], directory["blocked_routes"]
    old = geo.keyed(previous["route_universe"]["routes"], "row_index")
    check(paths.keys() == old.keys() == set(range(31)) and len(resolved) == 16 and len(missing) == 15,
          "route universe changed")
    output = []
    for i in sorted(paths):
        e = [paths[i][s] for s in sorted(paths[i])]
        check((str(i) in resolved) != (str(i) in missing), "ambiguous legacy status")
        needs = [k for k in e if k in MISSING_OLD]
        legacy = missing[str(i)]["events"] if needs else resolved[str(i)]
        check(e == legacy == old[i]["events"] and needs == old[i]["legacy_zero_source_events"]
              and (not needs or needs == missing[str(i)]["missing_sources"])
              and len(set(e)) == len(e), "route changed")
        output.append(dict(row=i, events="|".join(e), v77_missing="|".join(needs),
                           v23_forward=chronological(e, order)))
    check({k for p in paths.values() for k in p.values()} == set(order)
          and len({q["events"] for q in output}) == 31
          and [q["row"] for q in output if not q["v23_forward"]] == list(range(24, 30)), "order changed")
    return output


def prepare(root):
    pins = {}
    binary, _ = geo.native(root, pins)
    _, groups, prior = geo.prior_edits(root, pins)
    group, report, mix = groups[F]
    order = [q["event"] for q in mix["chapters"]]
    docs = {}
    for e in order:
        file, = [Path(k) for k in mix["sources"] if Path(k).parts[-2:] == ("events", e+".json")]
        docs[e] = dual.pinned(pins, file, mix["sources"][str(file)])
        check(docs[e]["event"] == e, "wrong event manifest")
    old = dual.pinned(pins, root/"ac1102_exhaustive_longform_inputs_v120_20260823"/
                      "AC1102_EXHAUSTIVE_EDITORIAL_AUTHORITY.json", V120)
    directory = dual.pinned(pins, root/"ac1102_event_global_route_inputs_v1_20260818"/
                            "AC1102_EVENT_GLOBAL_ROUTE_AUTHORITY.json", V77)["dirinfo"]
    events, hosts, extra = geo.ao.sec.tables(root, pins, "EVENTS.csv", "HOSTS.csv", "SECONDARY.csv")
    routes = route_table(events, old, directory, order)
    actual, missing, catalog = geo.placements(root, pins, binary, set(order), docs, prior)
    schedule = [dict(x, screen=str(x["screen"]), width=str(x["width"])) for x in actual]
    check(len(actual) == 59 and len(missing) == 10 and len({x["identity"] for x in actual}) == 38
          and sum(x["screen"] for x in actual) == 14 and sum(x["width"] == 416 for x in actual) == 53
          and len({(x["event"], x["host"]) for x in actual}) == 20, "unverified visual scope")
    check(Counter(x["event"] for x in missing) == Counter(ac1102_007=4, ac1102_014=2, ac1102_015=4),
          "add slots changed")
    check([(x["event"], x["identity"]) for x in actual if x["node_flags"] != [0, 1, 0]] ==
          [("ac1102_015", "patch:1811"), ("ac1102_015", "patch:1812")], "effect carry flag")
    unknown, = [h for h in hosts if h["event"] in docs and h["role"] == "primary" and h["status"] != "STRUCTURAL_KEY"]
    check((unknown["event"], unknown["host"], unknown["status"]) ==
          ("ac1102_008", "cap1102_rakuno_fer_015", "NO_KEY") and
          not any(c["unit"] == unknown["event"] and c["request"] == "4034" for c in mix["cues"]),
          "do not create an unkeyed voice")
    second = [x for x in extra if x["event"] in docs]
    check([(x["scene"], x["request"], x["bus"]) for x in second] ==
          [("TUDUKU", "947", "SE"), ("TUDUKU_CU", "947", "SE"), ("ANTEN", "1040", "SE")],
          "secondary scene scope")
    check(Counter(c["bus"] for c in mix["cues"]) == Counter(VOICE=33, SE=21)
          and not any(c["request"] in {"229", "947", "1040"} for c in mix["cues"])
          and [(c["event"], c["request"], c["bus"], c["sound_id"]) for c in mix["excluded"]] ==
          [("ac1102_007", "229", "BGM", "554"), ("ac1102_015", "229", "BGM", "554")], "audio scope")
    proof = {"ROUTES.csv": history.csv_bytes(routes), "SECONDARY_HELD.csv": history.csv_bytes(second),
             "UNBOUND_ADD.csv": history.csv_bytes(missing), "NO_KEY.json": history.json_bytes(unknown),
             "MUSIC_EXCLUDED.json": history.json_bytes(mix["excluded"])}
    return group, report, mix, schedule, catalog, docs, hosts, proof, pins


def pictures(root, pins, schedule, catalog, chapters):
    packs, bound = geo.pictures(root, pins)
    refs = geo.keyed(dual.pinned(pins, root/geo.ao.OUT/"SOURCES.csv", geo.V327), "identity")
    cache, sources, masks, records = {}, {}, [], []
    outstanding = Counter(x["identity"] for x in schedule)

    def fetch(x):
        i = x["identity"]
        if i not in cache:
            meta, rgb, alpha = dual.ao.decode_picture(catalog[x["name"]], packs, bound)
            check(meta["identity"] == i and meta["source"] == x["name"] and len(rgb) == x["frames"],
                  "source binding")
            if x["screen"] == "True":
                check(all(refs[i][k] == meta[k] for k in ("raw_sha256", "raw_y_sha256", "source"))
                      and refs[i]["color_mp4_sha256"] == x["legacy_sha256"], "wrong overlay")
            else:
                check(alpha.min() == 255 and bound[i]["mp4_sha256"] == x["legacy_sha256"], "wrong background")
            cache[i] = dual.duo.canvas(rgb), dual.duo.canvas(alpha)
            sources[i] = meta
        check(sources[i]["source"] == x["name"], "source alias drift")
        value = cache[i]
        outstanding[i] -= 1
        if not outstanding[i]:
            del cache[i]
        return value

    film = np.empty((4091, 232, 416, 3), dtype="u1")
    for c in chapters:
        a, b = c["start_frame"], c["end_frame_exclusive"]
        rows = [x for x in schedule if x["event"] == c["event"]]
        records.extend(dual.draw(film[a:b], c, rows, fetch, masks))
        c.update(frames=b-a, old_first=a)
    check(not cache and not any(outstanding.values()) and len(sources) == 38 and len(masks) == 8
          and len(records) == 59 and sha(film) == RGB, "different ranch source replay")
    return film, masks, records, list(sources.values())


def source_keys(sources):
    data = {}
    for row in sources:
        with Path(row["pack"]).open("rb") as src:
            src.seek(int(row["offset"]))
            raw = src.read(int(row["size"]))
        check(row["identity"] not in data, "duplicate source")
        data[row["identity"]] = variants.layers.plane_keys(raw, row)
    return data


def compare_loops(track):
    short, long = track["main:2517"], track["main:2515"]
    check(len(short) == len(long) == 450 and len(set(short)) == len(set(long)) == 450
          and variants.runs([a != b for a, b in zip(short, long, strict=True)]) == [[1, 65]],
          "unbound cattle loop")
    return dict(short="main:2517", long="main:2515", difference=[1, 65], match=[65, 450],
                shared_tail_frames=385, shared_av_start_in_loop=137)


def verify_pairs(keys, rows):
    by_event = geo.keyed(rows, "event")
    matches = shared.all_runs(keys)
    expected = set()
    report = []
    for e, (other, a, b, n) in PAIR.items():
        left, right = by_event[e]["start_frame"]+a, by_event[other]["start_frame"]+b
        check(keys[left:left+n] == keys[right:right+n] and left+n == by_event[e]["end_frame_exclusive"]
              and keys[left-1] != keys[right-1], "common boundary moved")
        expected.add((left, right, n))
        report.append(dict(event=e, other=other, left_first=left, right_first=right, frames=n))
    check({(v["left"], v["right"], v["frames"]) for v in matches if v["frames"] >= 30} == expected,
          "additional full AV repeat")
    return report, matches


def read_logs(root, pins, name):
    path = root/"runtime_validation_20260613/ac1102_005"/f"ac1102_005__{name}.jsonl"
    history.link(pins, path, LOGS[name])
    return [json.loads(line).get("message", {}).get("payload", {}) for line in path.read_text("utf-8-sig").splitlines()]


def match_sounds(context, runtime, cues, hosts, players):
    start, = [x["unix_ms"] for x in context if x["kind"] == "forced_event_context_started"]
    request, = [x["unix_ms"] for x in context if x["kind"] == "scene_request_executed"]
    calls = [x for x in context if x["kind"] == "forced_sound_play"]
    plays = [x for x in runtime if x.get("kind") == "sound_mng_play_request"]
    requests = [x for x in runtime if x.get("kind") == "request_get"]
    records = []
    check(len(calls) == len(plays) == len(cues) == 3 and request-start == 43
          and [x["arg0_i32"] for x in requests] == [75, 1062, 4034, 4035], "unexpected playback")
    for c, play, call, req in zip(cues, plays, calls, requests[1:], strict=True):
        time, thread = play["unix_ms"], play["thread_id"]
        check(time == call["unix_ms"] and req["thread_id"] == call["thread_id"] == thread
              and 0 <= time-req["unix_ms"] <= 3 and int(c["request"]) == req["arg0_i32"]
              and int(call["code_name"].split("_")[0]) == play["arg0_i32"] == c["sound_id"],
              "unpaired request or sound id")
        host = callback = ""
        if c["bus"] == "VOICE":
            a, = [x for x in context if x["kind"] == "forced_z2d_sound_callback"
                  and x["callback"]["args"][0]["value_string"] == call["code_name"]]
            b, = [x for x in runtime if x.get("kind") == "z2d_sound_callback"
                  and x["callback"]["args"][0]["value_string"] == call["code_name"]]
            host = players[a["player"]]
            check((a["player"], a["element"]) == (b["arg0"], b["arg1"])
                  and a["thread_id"] == b["thread_id"] == thread
                  and a["callback"]["exec_frame"] == b["callback"]["exec_frame"] == 0
                  and a["callback"]["function_name"] == b["callback"]["function_name"] == "reqSound"
                  and int(hosts[host]["start"])*SPF == c["start_sample"]
                  and b["unix_ms"] <= a["unix_ms"] <= time, "mismatched sibling voice")
            callback = a["unix_ms"]-start
        else:
            check(not records and c["bus"] == "SE" and not c["start_sample"], "missing SE reference")
        records.append(dict(event=c["unit"], request=c["request"], sound_id=c["sound_id"], host=host,
                            scene_request_ms=request-start, callback_ms=callback, play_ms=time-start,
                            local_sample=c["start_sample"], delta_relative_to_se=(time-plays[0]["unix_ms"])*48-c["start_sample"],
                            audio_output_captured=False, automatic_retime=False))
    return records


def trace(root, pins, docs, hosts, mix):
    e = "ac1102_005"
    table = geo.keyed([h for h in hosts if h["event"] == e], "host")
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    packed, _, stems = geo.archives(root, pins, binary)
    headers = {}
    for name, row in table.items():
        a, b = struct.unpack_from("<II", packed["z2d_add"], 4*stems[name])
        raw = packed["z2d"][a:b]
        check(sha(raw) == row["sha256"] and len(raw) >= 256, "wrong host data")
        headers[name] = raw[:256]
    context = [x for x in read_logs(root, pins, "event") if x.get("forced_event_label") == e]
    runtime = read_logs(root, pins, "runtime")
    start, = [x["unix_ms"] for x in context if x["kind"] == "forced_event_context_started"]
    check(all(x["forced_event_relative_ms"] == x["unix_ms"]-start and x["forced_event_request_id"] == 1
              and int(x["forced_event_code"], 16) == int(docs[e]["event_code_hex"], 16) for x in context),
          "device clock disagreement")
    _, players = device.bind_hosts(context, table, headers)
    return match_sounds(context, runtime, [c for c in mix["cues"] if c["unit"] == e], table, players)


def replay(root):
    group, report, mix, schedule, catalog, docs, hosts, proof, pins = prepare(root)
    observations = trace(root, pins, docs, hosts, mix)
    chapters = [dict(c) for c in mix["chapters"]]
    film, masks, records, sources = pictures(root, pins, schedule, catalog, chapters)
    loops = compare_loops(source_keys([s for s in sources if s["identity"] in {"main:2517", "main:2515"}]))
    sound, journal = dual.fx.remix(root, dual.fx.base()[F])
    check(sha(sound) == PCM and mix == journal, "different source sound")
    captions = variants.pinned_captions(group, report, F, pins)
    pages = report["captions"]["page_windows"]
    check(len(pages) == 36 and all(len(lines) == len(pages) for lines in captions.values()), "ranch page count")
    for i, page in enumerate(pages):
        for lines in captions.values():
            check([dual.duo.first_visible(lines[i][k+"_ms"]) for k in ("start", "end")] ==
                  [page["start"], page["end"]], "subtitle grid")
    keys = shared.keys_for(film, sound, captions)
    matched, runs = verify_pairs(keys, chapters)
    check(not sound[1692*SPF:2005*SPF].any() and not sound[2186*SPF:2499*SPF].any(),
          "non-silent cattle repeat")
    summary = dict(status="INTERNAL_SOURCE_REPLAY", raw_rgb_sha256=RGB, raw_pcm_sha256=PCM,
                   routes=31, old_backwards_rows=list(range(24, 30)), events=len(chapters),
                   placements=len(records), sources=len(sources), held_add=10, held_secondary=3, shared_frames=564,
                   repeated_tail=loops, observed_calls=len(observations), release_changed=False, approved=False,
                   assumptions=["primary scene only", "default draw order", "unresolved effect carry into _015"])
    proof.update({"SUMMARY.json": history.json_bytes(summary), "SHARED.csv": history.csv_bytes(matched),
                  "RUNS.json": history.json_bytes(runs), "REQUESTS.csv": history.csv_bytes(observations),
                  "SCHEDULE.csv": history.csv_bytes(records), "CHAPTERS.csv": history.csv_bytes(chapters),
                  "SOURCES.csv": history.csv_bytes(sources), "INPUTS.json": history.json_bytes(pins)})
    proof["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(proof.items())).encode()
    return proof, film, masks, sound, captions, report, mix, group, pins


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    result = replay(args.root)[0]
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, result)
    print(result["SUMMARY.json"].decode(), sha(result["SHA256SUMS.txt"]))
