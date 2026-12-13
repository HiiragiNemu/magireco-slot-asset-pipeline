"""Reconcile ac4903 and ac6007 branch order, parent lifetime and audio with the legacy edits."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import audit_native416_button_background as bg
from . import audit_native416_player_loops as lp
from . import repair_native416_mix_headroom as head
from .audit_final_media_history import check, sha

old, geo, history, sc = bg.old, bg.geo, bg.history, lp.sc
ass, speech = old.ass, old.speech
clock, SPF = speech.clock, speech.SPF
OUT = "native416_branch_edits_v374_20261213"
SNAPSHOT = "A723D0806AEF116ECFBC18F88C939648B503AE65C748791B9FCC46CFBDB287DB"
SPECS = {23: ("ac4903", 114, 22, 4204), 24: ("ac6007", 174, 5, 3016)}
E7, E8, E10 = ("ac6007_%03d" % n for n in (7, 8, 10))
ROULETTE = ["ac4903_%03d" % i for i in (7, 16, 18)]


def order_by_route(old_order, paths):
    """Stable topological order. No ID sort; ambiguous ties retain the previous edition's order."""
    pending = {e: set() for e in old_order}
    check(len(old_order) == len(pending) and set(old_order) == {e for p in paths for e in p}, "coverage")
    for p in paths:
        check(p and len(set(p)) == len(p), "re-entry needs a distinct context")
        for left, right in zip(p, p[1:]):
            pending[right].add(left)
    new = []
    while pending:
        choices = [e for e, deps in pending.items() if not deps]
        check(choices, "cyclic routes: do not flatten")
        first = choices[0]
        new.append(first)
        del pending[first]
        for deps in pending.values():
            deps.discard(first)
    return new


def routes(n, table, captures, manifest, chapters):
    family, kind, count, _ = SPECS[n]
    rows = defaultdict(list)
    for x in table:
        if int(x["kind"]) == kind:
            e = x["scene_name"]
            check(x["base_name"] == family and x["route_status"] == "ok"
                  and int(captures[e]["event_code"], 16) == int(x["code_hex"], 16), "native event")
            rows[int(x["row_index"])].append((int(x["selector_raw"]), e))
    expected = geo.keyed(manifest, "row_index")
    check(set(expected) == set(rows) == set(range(count)), "route set drift")
    prior = [x["event"] for x in chapters]
    order = order_by_route(prior, [x["events"] for x in manifest])
    out = []
    for j, row in rows.items():
        selectors, path = zip(*row)
        check(list(path) == expected[j]["events"] and sorted(set(selectors)) == list(selectors), "native order")
        before = [prior.index(e)+1 for e in path]
        after = [order.index(e)+1 for e in path]
        check(sorted(after) == after, "reversed chapter")
        out.append(dict(group=n, route=j, selectors=list(selectors), path="|".join(path),
                        old_chapters=before, new_chapters=after, old_reversed=sorted(before) != before,
                        exact_native_session=False))
    return order, out


def game(root, pins, binary, *, selection=None):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    chain = lp.native_chain(pins, direct, binary)
    check(len(chain) == 72, "unexpected player")
    _, blend, _ = sc.mv.validate_exact_binary(binary)
    names = sc.cb.z2.read_native_relative_name_table(binary, sc.cb.z2.NAME_TABLE_OFFSET, sc.cb.z2.NAME_COUNT)
    stems = {name: i for i, name in enumerate(names)}
    check(len(stems) == len(names) == 12083, "Z2D name table")
    with ZipFile(direct["apk"]) as z:
        data = {k: z.read(f"assets/{k}.bin") for k in direct["members"]}
    check({k: sha(v) for k, v in data.items()} == direct["members"], "changed game resources")
    hosts = geo.pinned(pins, root/sc.OUT/"HOSTS.csv", lp.spans.HOSTS)
    layers = geo.pinned(pins, root/sc.OUT/"LAYERS.csv", lp.index.hosts.digest.LAYERS)
    target, expected = selection if selection is not None else ({f for f, *_ in SPECS.values()}, (43, 103))
    hosts = [h for h in hosts if h["family"] in target and int(h["layers"])]
    layers = [q for q in layers if q["family"] in target]
    check((len(hosts), len(layers)) == expected and {x["family"] for x in hosts} == target, "census mismatch")
    parsed, cache = {}, {}
    for h in hosts:
        address = int(h["address"], 16)
        if address not in parsed:
            size, = struct.unpack_from("<I", data["gdb"], address+4)
            cut = data["gdb"][address:address+8+size]
            check(len(cut) == size+8, "truncated cut")
            found = list(sc.site_rows(cut, stems, data["z2d"], data["z2d_add"], blend, cache))
            active = {z[0]: z for z in found if z[2]}
            check(len(active) == sum(bool(z[2]) for z in found), "non-unique key")
            parsed[address] = sha(cut), active
    return chain, hosts, layers, parsed


def movie_clock(fields, flags, frames, loop, duration):
    """Independent per cut, assuming no external stop, frame transfer or decoder lag."""
    first = fields[0]
    end = first+frames-1
    check(0 <= first < duration and frames > 0 and 0 <= loop < frames and
          fields == [first, end, first, end, first, end, -1] and
          flags in ([0, 1, 1], [0, 2, 1], [0, 2, 0], [0, 3, 1], [0, 3, 0]) and
          (flags[1] == 3) == bool(loop), "unbound motion clock")
    return [None if i < first or (i > end and not flags[2]) else lp.loops.scene_frame_at(
        event_frame=i, key_start_frame=first, scene_start_frame=0, scene_end_frame_inclusive=frames-1,
        scene_loop_frame=loop, motion_mode=flags[1]) for i in range(duration)]


def bind_host(h, shot, parsed, chunk, mapping):
    e, name = h["event"], h["host"]
    digest, sites = parsed[int(h["address"], 16)]
    _, _, layers, header, hashed, delta, key, status, _ = sites[name]
    check(status == h["status"] == "STRUCTURAL_KEY" and hashed == h["sha256"] and
          delta == int(h["layout_delta"]) and key["offset"] == int(h["key_offset"]) and
          key["fields"] == json.loads(h["fields"]) and key["flags"] == json.loads(h["flags"]) and
          header == chunk["header"] and len(layers) == int(h["layers"]) and
          (header["scene_frame_count"], header["scene_loop_frame"]) == (int(h["frames"]), int(h["loop"])),
          "GDB/Z2D mismatch")
    scene, = [x for x in shot["scenes"] if x["name"] == h["scene"]]
    cut, = scene["cuts"]
    shift, duration = int(h["cut_offset"]), int(h["cut_frames"])
    check(shot["arch"] == "arm64" and cut["cut_name"] == h["cut"] and cut["instance_offset_frames"] == shift
          and cut["cut_start_frame"] == 0 and cut["cut_end_frame"]+1 == duration and
          shift+key["fields"][0] == int(h["start"]), "runtime cut")
    (root, node), = [(root, node) for root in cut["nodes"] for parent in root["children"]
                     for node in parent["children"] if node["name"] == name+".z2d"]
    layer = mapping[root["hash_low"], root["hash_high"]]
    motion, = node["motions"]
    live, = motion["keys"]
    check(node["type"] == 20 and root["type"] == 38 and motion["is_z2d_motion"]
          and live["floats"] == key["fields"] and live["flags"] == key["flags"], "runtime key")
    ticks = movie_clock(key["fields"], key["flags"], int(h["frames"]), int(h["loop"]), duration)
    return ticks, layers, dict(event=e, host=name, cut=h["cut"], cut_sha256=digest, z2d_sha256=hashed,
                              layer=layer, offset=shift, end_exclusive=shift+duration, flags=key["flags"],
                              first_pass_end=int(h["start"])+int(h["frames"]), scene_loop=int(h["loop"]),
                              active=sum(t is not None for t in ticks), actual_display_verified=False)


def timelines(n, hosts, census, parsed, captures, chunks, mapping, parts, refs, pins):
    records, layers, schedule = [], [], {}
    for e, part in parts.items():
        matches = [h for h in hosts if h["event"] == e]
        size = max(int(h["cut_frames"])+int(h["cut_offset"]) for h in matches)
        track = [[] for _ in range(size)]
        legacy = [[] for _ in range(part["visual_frames"])]
        if n == 24:
            check(size == part["code_presentation_frames"], "cut clock mismatch")
        lookup = {(l.get("parent_z2d", l.get("z2d_name")), l["source"]["official_name"]): (i, l)
                  for i, l in enumerate(old.layers(part))}
        check(len(lookup) == len(old.layers(part)), "duplicate placement")
        for h in matches:
            name = h["host"]
            chunk = chunks[name]
            history.link(pins, Path(chunk["path"]), h["sha256"])
            ticks, raw, row = bind_host(h, captures[e], parsed, chunk, mapping)
            records.append(row)
            entries = geo.keyed([q for q in census if q["event"] == e and q["host"] == name], "source")
            check(len(entries) == len(raw) == len(chunk["movie_layers"]), "MovieLayer count")
            for item, bound in zip(raw, chunk["movie_layers"], strict=True):
                source = item["movie_media_reference"].removesuffix(".dgm")
                cell = entries[source]
                first, last = item["start_frame"], item["end_frame_inclusive"]+1
                a, b = int(h["start"])+first, int(h["start"])+last
                check(int(cell["first"]) == a and int(cell["end"]) == b and
                      item["effective_renderer_state"] == bound["effective_renderer_state"] and
                      bound["compiled_table_present"] == bool(cell["identity"]) and
                      source == bound.get("source_identity", bound.get("cri_lookup_base_name")), "layer remap")
                placement = dict(event=e, host=name, source=source, start=a, end=b, sha256="", index="",
                                 requests=0, outside_parent=0, after_first_pass=0, repeated_final_key=0)
                layers.append(placement)
                if not cell["identity"]:
                    check((name, source) not in lookup and bound["compiled_table_index"] is None, "unbound file")
                    continue
                order, movie = lookup.pop((name, source))
                src = movie["source"]
                digest = history.link(pins, Path(src["path"]), refs[src["path"]])
                check(src.get("sha256", digest) == digest and src["global_index"] == bound["compiled_table_index"]
                      and src["frame_count"] == last-first == int(cell["source_frames"]) and
                      f'{src["package"]}:{src["package_index"]}' == cell["identity"]
                      and movie["event_start_frame"] == a and
                      (movie["event_end_frame_exclusive"] if n == 23 else movie["event_end_frame_inclusive"]+1) == b,
                      "source address drift")
                placement.update(sha256=digest, index=src["global_index"])
                for i in range(a, b):
                    legacy[i].append((order, digest, i-a))
                for i, local in enumerate(ticks, row["offset"]):
                    if local is None or not first <= local < last:
                        continue
                    track[i].append((order, digest, local-first))
                    placement["requests"] += 1
                    if i >= row["first_pass_end"]:
                        placement["after_first_pass"] += 1
                        placement["repeated_final_key"] += int(row["flags"][1] == 1)
                placement["outside_parent"] = max(0, b-max(a, row["end_exclusive"]))
        check(not lookup, "unmatched legacy layer")
        def tokens(seq):
            return [tuple((d, j) for _, d, j in sorted(f)) for f in seq]
        schedule[e] = tokens(track), tokens(legacy)
    return records, layers, schedule


def suffix(seq1, seq2):
    return next((i for i, (x, y) in enumerate(zip(reversed(seq1), reversed(seq2))) if x != y),
                min(len(seq1), len(seq2)))


def victory_pairs(schedule, ledger, pcm, cues, pages):
    """Do not delete an apparent common tail if it cuts one of the three different SE beds."""
    rows = []
    for a, b in combinations((E7, E8, E10), 2):
        left, right = (ledger[e]["end_frame_exclusive"] for e in (a, b))
        sa, sb = (x*SPF for x in (left, right))
        size = 265*SPF
        x, y = pcm[sa-size:sa], pcm[sb-size:sb]
        diff = np.flatnonzero((x != y).any(axis=1))
        equal_samples = size-int(diff[-1])-1 if len(diff) else size
        count = min(equal_samples//SPF, *(suffix(schedule[a][j], schedule[b][j])+5 for j in (0, 1)))
        check(0 < count < 265, "unexpected common span")
        zero_tails = []
        for e, end in ((a, left), (b, right)):
            native, prior = schedule[e]
            check(len(native) == len(prior) == end-ledger[e]["start_frame"]-5 and
                  not any(p["event"] == e and p["new_end"] > end-count for p in pages), "tail layout")
            active = [q for q in cues if q["unit"] == e and q["destination_sample"]+q["samples"] > (end-count)*SPF]
            win, = [q for q in active if q["request"] == 946]
            check(win["bus"] == "SE" and win["destination_sample"] == (end-265)*SPF and
                  win["samples"] == size-27, "different ending voice or SE")
            # A still scheduled preceding effect can have a long all-zero tail. Prove it separately;
            # never infer its absence just because the two final mixes compare equal.
            for q in active:
                if q is win:
                    continue
                start = (end-count)*SPF-q["destination_sample"]
                wave = clock.audio(Path(q["source"]))
                check(q["bus"] == "SE" and 0 <= start < q["samples"] == len(wave)
                      and not wave[start:].any(), "secondary effect still audible")
                zero_tails.append(f'{q["request"]}:{len(wave)-start}')
        rows.append(dict(left=a, right=b, predicted_shared=suffix(schedule[a][0], schedule[b][0]),
                         first_pass_shared=suffix(schedule[a][1], schedule[b][1]), editorial_hold=5,
                         equal_pcm_samples=equal_samples, matching_whole_frames_bound=count,
                         scheduled_zero_tail_samples="|".join(zero_tails),
                         decision="HOLD_946_CROSSES_JOIN_AND_LAYER_LIFETIME_OPEN"))
    return rows


def relocate(order, chapters, pcm, cues, pages):
    """Move intact chapters on the sample grid; no change of content, length or local offsets."""
    by_event = geo.keyed(chapters, "event")
    check(set(order) == set(by_event) and len(order) == len(chapters), "not a permutation")
    clock.grid(chapters, len(pcm)//SPF)
    out, clips, text = [], [], []
    cursor = 0
    for e in order:
        row = by_event[e]
        i = chapters.index(row)+1
        start, stop = row["start_frame"], row["end_frame_exclusive"]
        base = cursor
        cursor += stop-start
        out.append(dict(event=e, old_start=start, old_end=stop, start_frame=base, end_frame_exclusive=cursor,
                        pcm_sha256=sha(pcm[start*SPF:stop*SPF])))
        delta = base-start
        for q in cues:
            if q["chapter"] == i:
                a = q["destination_sample"]+delta*SPF
                b = a+q["samples"]
                check(base*SPF <= a < b <= cursor*SPF, "clipped cue")
                clips.append(dict(event=e, request=q.get("request", q.get("request_id")), sound=q["sound_id"],
                                  bus=q["bus"], start=a, end=b, source=q["source"]["sha256"]
                                  if isinstance(q["source"], dict) else q["sha256"]))
        for q in pages:
            if q["event"] == e:
                a, b = q["new_start"]+delta, q["new_end"]+delta
                check(base <= a < b <= cursor, "clipped caption")
                v, = [c for c in clips if c["event"] == e and c["request"] == q["request"] and c["bus"] == "VOICE"]
                check(v["source"] == q["recording"] and q["start_sample"]+delta*SPF == v["start"],
                      "caption lost voice")
                text.append(dict(event=e, original_page=q["page"], request=v["request"], start=a, end=b,
                                 start_cs=speech.cs_for_frame(a), end_cs=speech.cs_for_frame(b)))
    check(len(clips) == len(cues) and len(pages) == len(text), "lost cue or caption")
    clock.grid(out, len(pcm)//SPF)
    return out, clips, text


def same_image_tests(parts, clocks, refs, pins):
    """Compare entire YUV frames for both channels, not a selected crop or screenshot."""
    out = []
    for name in ("ac4903_007", "ac4903_016", "ac4903_018", "ac4903_013"):
        ordered = sorted((x for x in old.layers(parts[name]) if x["effective_renderer_state"] == 1),
                         key=lambda x: x["event_start_frame"])
        first, second = ordered
        seen = []
        for layer in ordered:
            proof = {}
            src = layer["source"]
            _, alpha = bg.unpack(dict(src, sha256=refs[src["path"]]), clocks, pins,
                                 alpha_only=False, frame_ids=proof)
            check(alpha.min() == 255, "unexpected underlay")
            seen.append(list(zip(proof["color_frames"], proof["alpha_frames"], strict=True)))
        out.append(dict(event=name, first=first["source"]["global_index"], second=second["source"]["global_index"],
                        first_frames=len(seen[0]), second_frames=len(seen[1]),
                        same_file_bytes=refs[first["source"]["path"]] == refs[second["source"]["path"]],
                        common_tail=suffix(*seen), shared_frame_ids=len(set(seen[0]) & set(seen[1]))))
    check([q["common_tail"] for q in out] == [53, 0, 0, 162] and
          [q["same_file_bytes"] for q in out] == [True, False, False, False], "different video")
    return out


def audio_review(root, binary, authority, n, mix, parts, pins):
    if n == 23:
        plan = dict(binary=dict(path=str(binary), sha256=geo.duo.abi.GAME),
                    families={"ac4903": {"events": dict(path=str(authority), sha256=pins[str(authority)])}})
        pcm, trace = clock.mix(plan, "ac4903", mix, {}, 4204)
    else:
        pcm, trace = head.mix(head.base_groups(root)["ac6007"], root)
        head.validate_trace("ac6007", trace)
    check(trace == mix["mix"] and len(pcm) == SPECS[n][3]*SPF, "current audio not reproduced")
    excluded = [q for e in parts.values() for q in e["excluded_bgm"]]
    _, spec = clock.read_sound_divide_values(binary, {q["sound_id"] for q in excluded})
    check(len(excluded) == (7 if n == 23 else 3) and all(
        clock.VOLUME_BUS[spec[q["sound_id"]]] == q["volume_bus"] == "BGM" for q in excluded), "music bus")
    log = []
    for q in trace["cues"]:
        src = q["source"]
        path, digest = (src["path"], src["sha256"]) if isinstance(src, dict) else (src, q["sha256"])
        history.link(pins, Path(path), digest)
        wave = clock.audio(Path(path))
        check(q["bus"] in ("SE", "VOICE") and 0 < q["samples"] <= len(wave), "cue length")
        tail = wave[q["samples"]:]
        if len(tail):
            nonzero = bool(tail.any())
            check((not nonzero and len(tail) == 1) or (nonzero and n == 24 and q["request"] == 1034
                  and q["unit"] == "ac6007_001" and q["policy"] == "preserve_v172_common_se_edit_not_runtime_stop"),
                  "unclassified tail")
            log.append(dict(group=n, chapter=q["chapter"], request=q.get("request_id", q.get("request")),
                            retained=q["samples"], omitted=len(tail), omitted_peak=float(np.abs(tail).max()),
                            disposition="HOLD_NOT_NATIVE_STOP" if nonzero else "ZERO_EOS"))
    return pcm, log


def audit(root):
    pins = {}
    primary, idx = ass.indexes(root, pins)
    evidence, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["INPUTS.json", "SOURCE_CLOCKS.csv"])
    bindings, = geo.readback(root, pins, ass.OUT, old.V369, ["MEDIA.csv"])
    table = geo.pinned(pins, root/"native_dirinfo_event_tables_v255_20260824"/"dirinfo_event_routes.csv", bg.TABLE)
    binary = geo.pinned(pins, root/lp.index.release.CENSUS/"SUMMARY.json", lp.index.hosts.CENSUS)["inputs"]["binary"]
    check(binary["sha256"] == geo.duo.abi.GAME, "wrong game")
    path = Path(binary["path"])
    chain, hosts, census, parsed = game(root, pins, path)
    rows, decisions, layers, tracks, clips, captions, endings, roll = [], [], [], [], [], [], [], []
    summaries, recordings = [], {}
    mapping = bg.layer_map(geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                           "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)["project"]["layers"])
    for n, (family, kind, count, frames) in SPECS.items():
        files, stats, pages, media, current, mix, original, scripts = ass.prepare(root, n, primary, idx, pins, recordings)
        for name, blob in files.items():
            history.link(pins, root/ass.OUT/name, sha(blob))
        _, checked = ass.check_media(media, current, mix, original, pins)
        check({x["sha256"] for x in checked} == {x["sha256"] for x in bindings if x["family"] == family},
              "unindexed media")
        plan_path = next(iter(scripts.values())).parent/"PRODUCTION_MANIFEST.json"
        plan = geo.pinned(pins, plan_path, pins[str(plan_path)])
        src = Path(plan["authority"] if n == 23 else plan["authority"]["path"])
        doc = geo.pinned(pins, src, pins[str(src)])
        parts, chapters = doc["event_manifests"], plan["chapters"]
        if n == 23:
            captures = geo.pinned(pins, Path(doc["input_bindings"][2]["path"]), SNAPSHOT)["events"]
            chunks = doc["movie_layer_authority"]["z2d_chunks"]
        else:
            proj = ass.ref(pins, doc["inputs"]["projection_authority"])
            pres = ass.ref(pins, proj["inputs"][0])
            movie = ass.ref(pins, proj["inputs"][1])
            lookup = geo.pinned(pins, Path(movie["inputs"]["compiled_crivideo_filename_table"]),
                                "B7A1A3779D79D45F8403D9A30D48FBFD93E5A52C269E66563CE126E36431F14C")
            check(pres["exact_slot_binary"]["inherited_sha256"] == geo.duo.abi.GAME and
                  proj["inputs"][3]["sha256"] == geo.duo.GDP, "different build")
            captures = geo.pinned(pins, Path(pres["inputs"]["runtime_scene_motion"]),
                                  pres["inputs"]["runtime_scene_motion_sha256"])["events"]
            chunks = geo.keyed(movie["z2d_chunks"], "name")
        order, group_rows = routes(n, table, captures, doc["routes" if n == 23 else "dirinfo_routes"], chapters)
        rows.extend(group_rows)
        rec, cells, timeline = timelines(n, hosts, census, parsed, captures, chunks, mapping, parts, evidence, pins)
        layers.extend(cells)
        tracks.extend(rec)
        pcm, log = audio_review(root, path, src, n, mix, parts, pins)
        endings.extend(log)
        sheet, cues, text = relocate(order, chapters, pcm, mix["mix"]["cues"], pages)
        decisions.extend(sheet)
        clips.extend(cues)
        captions.extend(text)
        if n == 23:
            pairs = same_image_tests(parts, geo.keyed(clocks, "sha256"), evidence, pins)
            for e in ROULETTE:
                clip, = [x for x in cues if x["event"] == e]
                cut, = [x for x in sheet if x["event"] == e]
                check(clip["request"] == 1715 and clip["start"] == cut["start_frame"]*SPF and
                      clip["end"] == cut["end_frame_exclusive"]*SPF and not parts[e]["subtitles"], "roulette")
                roll.append(dict(event=e, source=clip["source"], pcm=cut["pcm_sha256"], audio_frames=165,
                                 visual_frames=len(timeline[e][0]), old_freeze=165-len(timeline[e][0])))
            check(len({x["pcm"] for x in roll}) == len({x["source"] for x in roll}) == 1, "different beds")
        else:
            wins = victory_pairs(timeline, geo.keyed(chapters, "event"), pcm, mix["mix"]["cues"], pages)
        summaries.append(dict(group=n, family=family, frames=frames, routes=count,
                              reversed_before=[x["route"] for x in group_rows if x["old_reversed"]], reversed_after=0,
                              after_first_pass=sum(x["after_first_pass"] for x in cells),
                              authored_outside_cut=sum(x["outside_parent"] for x in cells), clips=len(cues),
                              pages=len(text), changed_page_clocks=stats["changed_pages"],
                              unresolved_names=sum(not x["sha256"] for x in cells), distinct_files=len(
                                  {x["sha256"] for x in cells if x["sha256"]})))
    by_name = geo.keyed(lookup, "name")
    check(all(int(by_name[x["source"]]["table_index"]) == x["index"] if x["sha256"] else
              x["source"] not in by_name for x in layers), "compiled reference disagreement")
    check([g["reversed_before"] for g in summaries] == [[6, 7, 15, 16, 17, 19, 20], []] and
          [g["after_first_pass"] for g in summaries] == [140, 751] and
          [g["authored_outside_cut"] for g in summaries] == [0, 53] and
          [q["matching_whole_frames_bound"] for q in wins] == [160, 120, 120] and
          (len(rows), len(layers), len(tracks), len(clips), len(captions)) == (27, 103, 43, 67, 32),
          "scope changed")
    summary = dict(status="HOLD_BOTH_LEGACY_LONGFORMS", changed_media=0, review_changes=0, approved=False,
                   release=False, native_checks=len(chain), families=summaries, player_cut_only=True,
                   scope="independent cut, no external transfer, stop or pause; not a measured draw",
                   blocked=["unlisted add layer names", "ac6007 common SE 1034 tail", "946 overlapping endings",
                            "ac4903 roulette bed presentation", "uncertain drawn intervals beyond cut"])
    return speech.previous.policy.outputs(summary, pins, ROUTES=rows, CHAPTERS=decisions, REQUESTS=clips,
                                          PAGES=captions, HOSTS=tracks, LAYERS=layers, NATIVE=chain, WIN=wins,
                                          ROULETTE=roll, PICTURE_PAIRS=pairs, AUDIO_ENDINGS=endings)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
