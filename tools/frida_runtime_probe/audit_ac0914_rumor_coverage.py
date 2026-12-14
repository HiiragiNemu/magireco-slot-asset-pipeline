"""Rebuild ac0914's 18 branches, their child keys, and their independent presentation clocks."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from . import audit_ac7108_story_coverage as story
from . import repair_ac0908_entry_premia as food
from .audit_final_media_history import check, sha

geo, sc, proj, card = story.geo, story.sc, story.proj, story.card
history, audit = story.history, story.audit
OUT = "native416_ac0914_rumor_coverage_v434_20261214"
F, CAP, FX = "ac0914", "cap0914_uwasa_uws_", "ac8040_premia_EF"
SPF = 1600
# Order of first use in the actual selector grid. Not a route played straight through.
ENDS = (19, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 17, 18)
ORDER = (1, 2, 3, *ENDS)
PAGE_KEYS = ((), ("003",), ("001", "002"), ("003",), ("004", "005"), ("006", "007", "008"),
             ("009", "010", "011"), ("012", "013"), ("014", "015"), ("016", "017"),
             ("018", "019", "020", "021"), ("022", "023", "024"), ("025", "026", "027"),
             ("028", "029", "030"), ("032",), ("033", "034"), ("035", "036"), ("037", "037_01"),
             ("038", "039"), ("040", "041"))
BED = (918, 919, 920, 919, *([923]*10), 926, 927, 928, 929, 930, 931)
VOICE = ((), (8317,), (8315, 8316), (8317,), *((k,) for k in range(8319, 8329)),
         (8335,), (8330,), (8331,), (8329,), (8332,), (8333, 8334))
CONTROL = {"narration_transition": "1162E1AC822790C751DF60FC1ABE497801D6533D4CEA0C788B8CA6BEBD88A15C",
           "outcome": "1DDA1BF31198798C447DF8F8093A27B516AAD4B7116A2BD493888CB9CCF40A52"}


def event(k):
    return f"{F}_{k:03}"


def local(xs):
    return [x for x in xs if x["family"] == F]


def select(xs, e):
    return [x for x in xs if x["event"] == e]


def routes(rows):
    expected = []
    for i in range(18):
        expected.extend([(i, 1, event(1)), (i, 2, event(2 if i == 0 else 3))])
        if i:
            expected.append((i, 4, event(ENDS[i-1])))
    actual = [(int(q["row_index"]), int(q["selector_raw"]), q["scene_name"]) for q in rows]
    check(actual == expected and all(x["base_name"] == F and x["kind"] == "39" for x in rows),
          "route or selector changed")
    return [dict(row=i, selector=j, event=name) for i, j, name in actual]


def rebuild_cuts(direct, binary, data, events, cuts):
    with ZipFile(direct["apk"]) as apk:
        offsets = apk.read("assets/gdb_add.bin")
    check(sha(offsets) == direct["members"]["gdb_add"], "wrong group archive")
    starts = struct.unpack("<292I", offsets)
    names = sc.cb.gd.read_scene_group_names(binary)
    indices = sc.cb.gd.archive_indices(names, sc.cb.gd.read_gdb_archive_names(binary), starts, data["gdb"])
    index = indices[F]
    group = data["gdb"][starts[index]:starts[index+1]]
    records = sc.cb.gd.parse_group_chunk(group)["records"]
    check(Counter(x["record_type"] for x in records) == {0: 1, 1: 1, 2: 20, 3: 20, 4: 1}, "extra cut")
    # 031 occurs in the group manifest, not a playback node. Both 031 and 037 call 8329.
    table, = [x for x in records if x["record_type"] == 1]
    needle = (CAP+"031.z2d").encode()
    check(group.count(needle) == 1 and data["gdb"].count(needle) == 1 and
          needle in group[table["offset"]:table["offset"]+table["total_size"]], "031 acquired a binding")
    extra, by_event = [], {}
    for info, role, scene, shift, cut, address, raw in sc.cut_groups(
            names, starts, data["gdb"], events, {F}, extra, archive_indices=indices):
        e = info["event"]
        x = cuts[e]
        check(e == scene == cut["name"] == x["cut"] == x["scene"] and x["role"] == role == "primary"
              and x["sha256"] == sha(raw) and x["address"] == hex(address)
              and int(x["cut_frames"]) == cut["frame_count"] and shift == int(x["cut_offset"]) == 0,
              "changed scene, type-2 instance or type-3 clock")
        by_event[e] = raw
    check(not extra and len(by_event) == len(cuts) == 20, "uncovered scene")
    return by_event, sha(group)


def child_check(entry, slot, node, child, *, caption_prefix=CAP, resume_flag=0):
    name, raw, pictures, head, digest, delta, motion, status, special = child
    caption = name.startswith(caption_prefix)
    tr = proj.tr.parent._node_transform(node, instance_offset_frames=0)
    check(slot["index"] == (35 if caption else 5) and slot["stored_opacity"] == 1
          and not slot["initial_enabled"] and slot["render_buffer_target"] == 0
          and tr["translation"] == tr["anchor_offset"] == [0, 0] and tr["scale"] == [1, 1] and tr["enabled"] == 1
          and tr["rotation_degrees"] == dict(mode="static", value=0) and tr["opacity"] == dict(mode="static", value=1)
          and resume_flag in (0, 1) and node["node_flags"] == [0, 1, resume_flag]
          and not special and status == entry["status"] == "STRUCTURAL_KEY"
          and delta == int(entry["layout_delta"]) == 0 and digest == entry["sha256"] and name == entry["host"]
          and motion == dict(offset=int(entry["key_offset"]), fields=json.loads(entry["fields"]),
                             flags=json.loads(entry["flags"])) and int(entry["start"]) == motion["fields"][0]
          and int(entry["calls"]) == raw.count(b"reqSound") and int(entry["layers"]) == len(pictures)
          and (head["canvas_width"], head["canvas_height"]) == ((1280, 1024) if caption else (1024, 576))
          and (head["scene_frame_count"], head["scene_loop_frame"]) == (int(entry["frames"]), int(entry["loop"])),
          "unverified transform, host or parent key")


def window(fields, flags, duration):
    first, end = fields[:2]
    check(0 < first <= end < duration and flags in ([0, 1, 0], [0, 1, 1], [0, 2, 0])
          and fields == [first, end, first, first+29, first, min(end, first+29), -1]
          and (flags[1] == 2) == (end-first < 29 or (end-first == 29 and not flags[2])),
          "unresolved subtitle key")
    return first, end+1, bool(flags[2])


def page(child, n, e, cut, text, cb, predicted, previous):
    host, raw, pictures, head, digest, _, k, _, _ = child
    line = text["display_text_lines"]
    a, b, hold = window(k["fields"], k["flags"], n)
    check(not pictures and head["scene_frame_count"] == 30 and head["scene_loop_frame"] == 0
          and host == text["z2d_name"] and line and line.encode() in raw
          and raw.count(b"reqSound") == int(cb is not None), "unconfirmed caption")
    if cb:
        req = str(sc.cb.base.callback_id(raw, cb))
        x = predicted.pop((e, host))
        check(x["motion"] == k and x["request"] == req and x["bus"] == "VOICE" and
              x["predicted_frame"] == a and x["parent_frames"] == n and x["type3_sha256"] == cut["sha256"]
              and x["type3_address"] == cut["address"] and int(cb["sound_resource_id"]) == x["sound_id"]
              and cb["sound_code_name"].startswith(str(x["sound_id"])+"_uwa_ウワサ語り_"),
              "unbound voice or local-only time")
    else:
        check(previous and not previous["hold"] and previous["event"] == e and previous["local_end"] <= a,
              "orphan continuation")
        req = previous["request"]
    return dict(event=e, key=host.removeprefix(CAP), host=host, host_sha256=digest, text=line,
                local_first=a, local_end=b, hold=hold, request=req, triggers=bool(cb),
                key_offset=k["offset"], cut_sha256=cut["sha256"])


def layer_check(child, slot, n, source, misses, catalog):
    name, raw, pictures, head, _, _, k, _, _ = child
    proj.dispatch.resources(raw, head, pictures)
    view = [slot["effective_viewport"][s] for s in ("left", "top", "width", "height")]
    _, _, origin = proj.viewport_origin(view, [0, 0])
    count, loop = head["scene_frame_count"], head["scene_loop_frame"]
    clock = card.cz.br.movie_clock(k["fields"], k["flags"], count, loop, n)
    offset = 49 if name == FX else 0
    check(origin == [128, 0] and b"reqSound" not in raw and clock == [None]*offset+list(range(n-offset))
          and len(pictures) == len(source) == (4 if name == FX else (2 if loop else 1)), "unexpected film clock")
    layers = []
    for j, (p, x) in enumerate(zip(pictures, source, strict=True)):
        start, end = p["start_frame"], p["end_frame_inclusive"]+1
        skip = card.cz.lookup.classify(x, catalog) == "DEFAULT_EXACT_NAME_MISS"
        check(x["element"] == p["movie_element_id_hex"] and j == p["authored_reference_index"]
              and p["authored_layer_reference"] == p["movie_media_reference"] == x["source"]+".dgm"
              and p["opacity"] == 1 and p["layer_user_value"] == 0 and p["layer_extra_xy"] == [1, 0]
              and proj.rectangle(p, origin)[1] == [0, 0, 416, 232] and p["authored_blend_enum"] == (2 if skip else 0)
              and p["effective_renderer_state"] == (3 if skip else 1)
              and (start+offset, end+offset) == (int(x["first"]), int(x["end"]))
              and (start, end) == ((0, loop or count) if j % 2 == 0 else (loop, count)), "changed layer")
        peer = ""
        if skip:
            check(name == FX and j < 2, "new unbound picture")
            peer = card.missing_peer(x, source, misses.pop(x["element"]))
        else:
            check(int(x["source_frames"]) == end-start and
                  (x["width"], x["height"]) == (("256", "144") if name == FX else ("416", "232")),
                  "wrong original media")
        layers.append(dict(event=x["event"], host=name, film=x["source"], identity=x["identity"],
                           first=offset+start, end=offset+end, shown_end=min(n, offset+end),
                           trimmed_by_parent=max(0, offset+end-n), skip=skip, peer_not_substituted=peer))
    return layers


def schedule(root, pins, binary, direct, labels):
    events, cuts, hosts, layers = [local(q) for q in geo.readback(root, pins, sc.OUT, card.cz.V320,
        ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv"])]
    def bound(k):
        ref = direct["inputs"][k]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    grid = [x for x in bound("routes") if x["base_name"] == F or x["kind"] == "39"]
    cells = routes(grid)
    resolved = sc.routed_events(grid, labels, {F})
    check([{k: str(v) for k, v in row.items()} for row in resolved.values()] ==
          [{k: v for k, v in row.items() if k != "family_state"} for row in events]
          and list(resolved) == list(map(event, ORDER)), "changed route binding")
    cuts = geo.keyed(cuts, "event")
    data, states, names = geo.archives(root, pins, binary)
    raw, group_hash = rebuild_cuts(direct, binary, data, resolved, cuts)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    check(project == proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))[0], "project changed")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    mi, = geo.readback(root, pins, proj.dispatch.OUT, proj.V403, ["MISSES.csv"])
    gaps = geo.keyed(local(mi), "element")
    catalog = geo.keyed(geo.pinned(pins, root/card.hd.CAT, sc.CATALOG), "official_name")
    texts = geo.pinned(pins, root.parent/"magireco_bili_fulltest_20260603/subtitle_z2d_catalog/subtitle_z2d_catalog.csv",
                       story.alias.CAPTIONS)
    pages, calls = [geo.keyed([x for x in q if x["z2d_name"].startswith(CAP)], "z2d_name")
                    for q in (texts, bound("callbacks"))]
    predicted = {(x["event"], x["host"]): x for x in local(direct["callbacks"])}
    check(len(pages) == 42 and set(pages) == {k for k in names if k.startswith(CAP)}
          and len(predicted) == len(local(direct["callbacks"])) == 21
          and calls[CAP+"031"]["sound_request_id"] == calls[CAP+"037"]["sound_request_id"] == "8329"
          and pages[CAP+"031"]["display_text_lines"] == pages[CAP+"037"]["display_text_lines"]
          and all(x["sound_request_id"] != "8318" for x in bound("callbacks")), "unexpected callback roster")
    chapters, cues, draws, tree = [], [], [], []
    for idx, e in enumerate(resolved):
        c, n = cuts[e], int(cuts[e]["cut_frames"])
        parents = geo.keyed(select(hosts, e), "host")
        layout = ((5, 1), (8, 0), (35, 0)) if e == event(1) else (
            (5, 1+int(e == event(18))), (35, len(PAGE_KEYS[idx])))
        nodes = proj.hierarchy(raw[e], e, n, slots, parents, layout=layout)
        sites = {z[0]: z for z in sc.site_rows(raw[e], names, data["z2d"], data["z2d_add"], states, {})}
        check(sites.keys() == parents.keys(), "lost host")
        lines = []
        for slot, order, h, nd, ref in nodes:
            name = h["host"]
            child = sites.pop(name)
            child_check(h, slot, nd, child)
            if name.startswith(CAP):
                lines.append(page(child, n, e, c, pages[name], calls.get(name), predicted, lines[-1] if lines else None))
            else:
                check((name == FX) == bool(order) and (name != FX or e == event(18)), "unexpected overlay")
                draws.extend(layer_check(child, slot, n, [x for x in select(layers, e) if x["host"] == name],
                                          gaps, catalog))
            tree.append(dict(event=e, host=name, sha256=child[4], slot=slot["index"], order=order, ref=ref,
                             cut=c["sha256"], fields=h["fields"], flags=h["flags"], key_offset=h["key_offset"]))
        check([x["key"] for x in lines] == list(PAGE_KEYS[idx]) and
              [int(x["request"]) for x in lines if x["triggers"]] == list(VOICE[idx]),
              "voice or caption order drift")
        for first, second in zip(lines, lines[1:]):
            check(first["local_end"] <= second["local_first"] and not first["hold"], "caption collision")
        cues.extend(lines)
        chapters.append(dict(event=e, event_key=resolved[e]["key"], cut_sha256=c["sha256"], frames=n,
                             selectors=resolved[e]["routes"], parent_request=str(BED[idx])))
    check(not gaps and not predicted and len(draws) == len(layers) == 42 and len(tree) == len(hosts) == 63
          and set(pages)-{x["host"] for x in cues} == set(calls)-{x["host"] for x in cues if x["triggers"]}
          == {CAP+"031"} and len(cues) == 42 and sum(x["frames"] for x in chapters) == 4799,
          "scope mismatch")
    return cells, chapters, cues, draws, tree, group_hash, calls


def verify_leaf(item, leaf, request, code, bus, delay):
    parent = item["request_id"]
    raw = [int(item[f"u32_{i:02}"]) for i in range(10)]
    kind = raw[0]
    check(bus in ("BGM", "VOICE", "SE") and kind in {"BGM": (49,), "VOICE": (7,), "SE": (2, 3)}[bus]
          and raw == [kind, 0, 1, delay, 0, 5 if bus == "VOICE" else 1, *([16777472]*4)]
          and not item["fade_extra_hex"] and (bus == "BGM" or not item["ducking_extra_hex"])
          and item["reqdata_ref_id_a"] == leaf["request_id"] == leaf["reqdata_ref_id_a"] == request
          and item["reqdata_ref_id_b"] == ("4294967295" if request == parent else request)
          and item["smz_media"] == leaf["smz_media"] and leaf["smz_media"] and code == leaf["code_name"]
          and leaf["reqdata_count"] == "1" and leaf["reqdata_type"] == item["reqdata_type"]
          and item["marker_count"] == leaf["marker_count"] == "0", "different request or bus")


def requests(pins, binary, direct, labels, details, components, oggs, chapters, cues, calls):
    inputs = direct["inputs"]["requests"]
    requests = geo.keyed(geo.pinned(pins, Path(inputs["path"]), inputs["sha256"]), "request_id")
    records = defaultdict(list)
    for row in geo.pinned(pins, Path(inputs["path"]).with_name("sound_request_struct_reqdata.csv"),
                          card.base.prior.REQDATA):
        records[row["request_id"]].append(row)
    check(requests["75"]["code_name"] == "257_PP用_Voiceのみ停止_演出用" and
          requests["75"]["reqdata_media_count"] == "0" and not records["75"][0]["smz_media"], "changed stop")
    check({k for k, row in requests.items() if "_uwa_ウワサ語り_" in row["code_name"]} ==
          {x["request"] for x in cues} | {"8318"}, "unclassified narrator voice")
    labels = geo.keyed(labels, "primary_animation")
    check(len(labels) == 20 and len(components) == len(details) == 29, "unclassified components")
    ids = {int(x["sound_id"]) for x in components} | {int(calls[x["host"]]["sound_resource_id"])
                                                      for x in cues if x["triggers"]}
    build, buses = story.bg.read_sound_divide_values(binary, ids)
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and len(buses) == len(ids) == 34, "bus read")
    rows = []
    for ch in chapters:
        e, k = ch["event"], ch["parent_request"]
        label = labels[e]
        stop = e not in (event(1), event(2), event(3))
        cmds = (["75"] if stop else [])+[k]
        check(label["sound_request_ids"].split(";") == cmds and label["marker_count"] == "0" and
              label["sound_labels"].split(";") == [requests[j]["code_name"].split("_", 1)[1] for j in cmds]
              and label["event_key"] == ch["event_key"] and len(records[k]) == int(label["audio_component_count"])
              and len(cmds) == int(label["sound_count"]) and not label["subtitle_texts"], "unbound event command")
        ch["voice_stop"] = stop
        parts = [x for x in details if x["primary_animation"] == e]
        for j, (part, x, item) in enumerate(zip(parts, select(components, e), records[k], strict=True)):
            req, sid = x["request"], int(x["sound_id"])
            bus = story.bg.VOLUME_BUS[buses[sid]]
            delay, ogg = int(x["start_ms"]), oggs[x["ogg_name"]]
            code = requests[req]["code_name"]
            leaf, = records[req]
            verify_leaf(item, leaf, req, code, bus, delay)
            check(bus == x["bus"] and bus in ("BGM", "SE") and str(j) == part["reqdata_index"] == item["reqdata_index"]
                  and int(part["parent_sound_order"]) == int(stop) and part["parent_request_id"] == x["parent_request"]
                  == item["request_id"] == k and part["event_key"] == ch["event_key"] == x["event_key"]
                  and part["parent_code_name"] == item["code_name"] == requests[k]["code_name"]
                  and part["leaf_request_id"] == req and part["leaf_code_name"] == code and
                  (code == {"226": "551", "227": "0552 CZ確定ジングル"}.get(req)
                   if bus == "BGM" else code.startswith(str(sid)+"_")) and int(part["leaf_sound_code"]) == sid
                  and part["smz_matches_leaf_request"] == "yes" and part["smz_media"] == item["smz_media"]
                  and part["start_ms"] == x["start_ms"] and part["ogg_name"] == x["ogg_name"] == Path(ogg["path"]).name
                  and x["ogg_name"].startswith(f"snd_{sid:05d}_") and not part["subtitle_text"], "leaf binding")
            rows.append(dict(event=e, parent=k, request=req, sound_id=sid, bus=bus, code=code, host="",
                             local_sample=delay*48, **ogg))
        for page in select(cues, e):
            if not page["triggers"]:
                continue
            req = page["request"]
            cb, src = calls[page["host"]], direct["sources"][req]
            sid = int(cb["sound_resource_id"])
            leaf, = records[req]
            verify_leaf(leaf, leaf, req, cb["sound_code_name"], "VOICE", 0)
            check(story.bg.VOLUME_BUS[buses[sid]] == src["bus"] == "VOICE" and src["sound_id"] == sid
                  and src["code"] == requests[req]["code_name"] == cb["sound_code_name"]
                  and src["code"].startswith(str(sid)+"_uwa_") and leaf["smz_media"] == cb["smz_media"]
                  and Path(src["path"]).name == cb["ogg_name"], "wrong narrator file")
            rows.append(dict(event=e, parent=req, request=req, sound_id=sid, bus="VOICE", code=src["code"],
                             host=page["host"], local_sample=page["local_first"]*SPF,
                             path=src["path"], sha256=src["sha256"], samples_48000=src["samples"]))
    check(Counter(x["bus"] for x in rows) == dict(SE=27, VOICE=21, BGM=2) and
          {(x["event"], x["request"], x["local_sample"]) for x in rows if x["bus"] == "BGM"} ==
          {(event(16), "226", 216000), (event(17), "227", 240000)}, "bus population drift")
    return rows


def decode(pins, tracks):
    waves, checks, unique = {}, [], {}
    for x in tracks:
        q, path = x["request"], Path(x["path"])
        identity = (x["sha256"], path, x["samples_48000"], x["bus"], x["sound_id"])
        check(path.is_absolute() and not path.is_symlink() and unique.setdefault(q, identity) == identity,
              "ambiguous recording")
        history.link(pins, path, x["sha256"])
        if x["bus"] == "BGM" or q in waves:
            continue
        count = sc.cb.base.ogg_samples(path.read_bytes())
        pcm, delta = story.alias.fx.source_wave(path, count)
        check(count == int(x["samples_48000"]) and not delta and np.isfinite(pcm).all()
              and pcm.shape == (count, 2) and pcm.any(), "wrong source EOS")
        checks.append(card.base.prior.vorbis.independent_decode(q, path, count, pcm))
        waves[q] = pcm
    check(len(waves) == 32 and not {"8318", "226", "227"}.intersection(waves), "unexpected mix roster")
    return waves, checks


def boundary(e, frames, lines):
    # Keep both short exits, with the same SE and voice: the two drawings diverge.
    # Hold the final transparent canvas to EOS, not to an invented game command.
    final = max((x["local_sample"]+int(x["samples_48000"])+SPF-1)//SPF for x in lines)
    extra = max(final-frames, 0)
    check(extra == {event(2): 34, event(19): 34, event(15): 22}.get(e, 0), "unexpected tail")
    return extra


def sound(chapters, rows, waves):
    clips, output, cursor = [], [], 0
    for ch in chapters:
        e, n = ch["event"], ch["frames"]
        lines = [x for x in select(rows, e) if x["bus"] != "BGM"]
        extra = boundary(e, n, lines)
        first, end = cursor, cursor+n+extra
        ch.update(hold=extra, start_frame=first, end_frame_exclusive=end)
        pcm = np.zeros(((n+extra)*SPF, 2), "<f4")
        prior = 0
        for x in lines:
            start = x["local_sample"]
            w = waves[x["request"]]
            stop = start+len(w)
            check(start >= 0 and stop <= len(pcm), "cropped sound")
            pcm[start:stop] += w
            overlap = 0
            if x["bus"] == "VOICE":
                overlap = max(0, prior-start)
                prior = stop
            output.append(dict(**x, sample=first*SPF+start, end_sample=first*SPF+stop, overlap=overlap,
                               wave_sha256=sha(w), last_signal=int(np.flatnonzero(w.any(axis=1))[-1])+1))
        clips.append(pcm)
        cursor = end
    check(cursor == 4889 and [(x["request"], x["overlap"]) for x in output if x["overlap"]] == [("8316", 23982)]
          and len(output) == 48, "mix boundary drift")
    full = np.concatenate(clips)
    gain = .8/float(np.abs(full).max())
    full *= np.float32(gain)
    check(0 < gain < 1 and abs(float(np.abs(full).max())-.8) < 1e-6, "headroom")
    return output, full, gain


def captions(chapters, cues, tracks):
    for ch in chapters:
        e = ch["event"]
        lines = select(cues, e)
        used = set()
        recordings = geo.keyed([x for x in select(tracks, e) if x["bus"] == "VOICE"], "request")
        for pos, x in enumerate(lines):
            r = recordings[x["request"]]
            a = ch["start_frame"] + x["local_first"]
            b = ch["start_frame"] + x["local_end"]
            finish = (r["end_sample"]+SPF-1)//SPF
            if x["triggers"]:
                check(r["sample"] == a*SPF and r["host"] == x["host"] and x["request"] not in used,
                      "child-local or repeated trigger")
                used.add(x["request"])
            else:
                check(pos and x["request"] == lines[pos-1]["request"] and x["request"] in used,
                      "unassigned text continuation")
            check(a < finish and b <= ch["start_frame"]+ch["frames"], "outside track")
            if x["hold"]:
                check(pos == len(lines)-1, "nonterminal hold")
                # Editorial reading interval, not a claim about how long the machine keeps a glyph.
                b = max(b, finish)
            check(a < b <= ch["end_frame_exclusive"], "caption outside chapter")
            x.update(start_frame=a, end_frame_exclusive=b, recording_sha256=r["sha256"])
        check(set(recordings) == used, "missing captions")
    check(all(a["end_frame_exclusive"] <= b["start_frame"] for a, b in zip(cues, cues[1:])),
          "subtitle overlap")


def original_pictures(root, pins, draws):
    all_layers, db, packs = audit.sources(root, pins)
    owned = {k: v for k, v in db.items() if v["owner"] == F}
    master = geo.keyed(geo.pinned(pins, root/card.hd.CAT, sc.CATALOG), "official_name")
    fx, spans = geo.readback(root, pins, food.trace.OUT, food.V406, ["SOURCES.csv", "PREMIA.csv"])
    special = geo.keyed([x for x in fx if x["identity"] in ("patch:1805", "patch:1806")], "identity")
    check(len(owned) == 38 and len(special) == 2 and
          {x["official_name"] for x in master.values() if x["group"] == F} == {x["name"] for x in owned.values()}
          and not any(x["family"] != F and x["identity"] in owned for x in all_layers)
          and [x["within_parent"] for x in select(spans, event(18))] == ["91"], "wrong family or premium scope")
    contract, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut"
          and contract["blend"]["gl_blend_func_separate"] == [770, 771, 1, 771], "alpha drift")
    old = {}
    for key, digest in CONTROL.items():
        p = card.six.TOOL/"material_collection_plans"/f"ac0914_uwasa_{key}_layers_v1.json"
        check(sha(p.read_bytes().replace(b"\r\n", b"\n")) == digest, "historical plan drift")
        history.link(pins, p)
        plan = history.read(p)
        check(plan["expected_audio_state"] == "digital_silence", "unexpected legacy soundtrack")
        for x in plan["clips"]:
            name = x["official_name"]
            check(name not in old, "overlapping material plans")
            old[name] = key
    check(len(old) == 24 and old.keys() <= {x["name"] for x in owned.values()}, "missing legacy input")
    bank, stats = {}, []
    for x in draws:
        if x["skip"]:
            continue
        k, name = x["identity"], x["film"]
        check(k not in bank and master[name]["frame_count"] == str(x["end"]-x["first"]), "unplanned alias")
        if k in special:
            row = special[k]
            video, mask, keys, meta = food.trace.planes(packs, row, row["sha256"])
            check(row["sha_pairs"] == meta["sha_pairs"], "different effect")
        else:
            row = owned[k]
            check(row["name"] == name, "wrong physical binding")
            video, mask, keys, meta = food.trace.planes(packs, dict(row, width=416, height=232), row["raw_sha256"])
        check(len(video) == len(mask) == x["end"]-x["first"], "wrong source extent")
        bank[k] = video, mask, keys
        stats.append(dict(**meta, event=x["event"], film=name, previous_plan=old.get(name, ""),
                          opaque=int((mask.min(1) == 255).sum()), transparent=int((mask.max(1) == 0).sum())))
    check(bank.keys() == owned.keys() | special.keys(), "uncovered input")
    return bank, stats


def premium(rgb, bank):
    front, loop = bank["patch:1805"], bank["patch:1806"]
    check(len(rgb) == 200 and len(front[0]) == 60 and len(loop[0]) == 200, "wrong outcome")
    pixels, plane = (np.concatenate([front[j], loop[j][:91]]) for j in (0, 1))
    data = subprocess.check_output([*food.FF, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "256x144",
        "-i", "pipe:0", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], input=pixels.tobytes(), timeout=30)
    color = np.frombuffer(data, np.uint8).reshape(151, 144, 256, 3)
    return geo.duo.source_over(rgb[49:], geo.duo.canvas(color), geo.duo.canvas(plane.reshape(151, 144, 256)))


def planes(ch, draws, bank):
    e, n = ch["event"], ch["frames"]
    layers = select(draws, e)
    base = [x for x in layers if x["host"] != FX]
    check([x["first"] for x in base] == [0]+[x["end"] for x in base[:-1]] and base[-1]["shown_end"] == n
          and sum(x["trimmed_by_parent"] for x in base) == int(e == event(16)), "incomplete base")
    v, mask = [np.concatenate([bank[x["identity"]][j][:x["shown_end"]-x["first"]] for x in base])
               for j in (0, 1)]
    keys = [k for x in base for k in bank[x["identity"]][2][:x["shown_end"]-x["first"]]]
    check(len(v) == len(mask) == len(keys) == n, "lost clock")
    rgb = food.rev.convert(v, "yuv420p", "rgb24", (232, 416, 3))
    # Neutral presentation card for inspecting transparency, NOT the unknown concurrent stage.
    matte = np.full_like(rgb, 48)
    visible = geo.duo.source_over(matte, rgb, mask.reshape(n, 232, 416))
    fx = [x for x in layers if x["host"] == FX and not x["skip"]]
    if e == event(18):
        check([(x["identity"], x["first"], x["end"], x["shown_end"]) for x in fx] ==
              [("patch:1805", 49, 109, 109), ("patch:1806", 109, 309, 200)], "wrong premium clock")
        visible[49:] = premium(visible, bank)
        for x in fx:
            for j in range(x["first"], x["shown_end"]):
                keys[j] += bank[x["identity"]][2][j-x["first"]]
    else:
        check(not fx, "unassigned premium label")
    film = food.rev.convert(visible, "rgb24", "yuv420p", (416*232*3//2,)).copy()
    # Avoid a color conversion round trip when the original picture is entirely opaque.
    opaque = mask.min(axis=1) == 255
    if fx:
        opaque[49:] = False
    film[opaque] = v[opaque]
    if ch["hold"]:
        check(e == event(15) and mask[-1].min() == 255 or e in (event(2), event(19)) and mask[-1].max() == 0,
              "wrong tail canvas")
        film = np.concatenate([film, np.repeat(film[-1:], ch["hold"], axis=0)])
    return film, keys


# Only suffixes are elided. Preserve a continuous lead-in to each unique action.
# Event 012 owns the longest common idle tail, even for earlier branches.
TRIMS = {5: (12, 233, 233), 6: (12, 210, 210), 8: (4, 179, 180), 9: (7, 147, 147),
         11: (12, 209, 209), 13: (12, 217, 217)}
N = 4184
UNCUT = "83775512A4B632A716ED89E024FCEB59CA20BDA2A2D1783298E39BB327580DBC"
AUDIO = "6882B9C88F90E20D045744CF002B82F28B3E70C6BC3E5279AD786BCAD12452A5"


def suffix(a, b, source, owner, first, other):
    n = len(source)-first
    check(0 < first < len(source) and other >= 0 and other+n == len(owner)
          and a["free"] <= first and b["free"] <= other, "not a free suffix")
    check(source[first:] == owner[other:] and np.array_equal(a["yuv"][first:], b["yuv"][other:])
          and not a["audio"][first*SPF:].any() and not b["audio"][other*SPF:].any(),
          "unequal layer, screen or nonzero PCM")
    return dict(event=a["event"], owner=b["event"], first=first, other=other, length=n,
                layer_signature=sha("".join(source[first:]).encode()), yuv=sha(a["yuv"][first:]),
                silent_pcm=sha(a["audio"][first*SPF:]))


def edit(chapters, tracks, cues, draws, bank, pcm):
    views, keys, signature, proof, coverage = {}, {}, {}, [], []
    for ch in chapters:
        e, a, b = ch["event"], ch["start_frame"], ch["end_frame_exclusive"]
        frames, seq = planes(ch, draws, bank)
        wave = pcm[a*SPF:b*SPF]
        check(len(frames) == b-a == len(seq)+ch["hold"] and len(wave) == (b-a)*SPF, "clock discrepancy")
        free = max([(t["end_sample"]+SPF-1)//SPF for t in select(tracks, e)] +
                   [x["end_frame_exclusive"] for x in select(cues, e)])-a
        views[e] = dict(event=e, yuv=frames, audio=wave, free=free)
        keys[e] = seq
        signature[e] = [k+sha(wave[i*SPF:(i+1)*SPF]) for i, k in enumerate(seq)]
    check(sha(np.concatenate([x["yuv"] for x in views.values()])) == UNCUT and sha(pcm) == AUDIO,
          "untrimmed presentation drift")
    for src, (donor, first, other) in TRIMS.items():
        x, y = event(src), event(donor)
        check(donor not in TRIMS, "trimmed representative")
        proof.append(suffix(views[x], views[y], keys[x], keys[y], first, other))
    check(sum(p["length"] for p in proof) == 705, "suffix count")
    # Check the two divergent 8317 exits and the two same-picture/different-speech paths separately.
    check(np.array_equal(views[event(2)]["audio"], views[event(19)]["audio"]) and
          sum(a != b for a, b in zip(keys[event(2)], keys[event(19)], strict=True)) == 26 and
          keys[event(7)][:119] == keys[event(9)][:119] and
          signature[event(7)][:119] != signature[event(9)][:119], "wrong variant")
    x, y = bank["main:2240"], bank["main:2258"]
    check(np.array_equal(x[0], y[0]) and (x[1] != y[1]).any(axis=1).sum() == 13, "alpha-only variant")
    before, after, joint = [], [], []
    images, audio, cursor = [], [], 0
    for ch in chapters:
        e, start, end = ch["event"], ch["start_frame"], ch["end_frame_exclusive"]
        trim = sum(p["length"] for p in select(proof, e))
        n, view = end-start-trim, views[e]
        stop = cursor+n
        check(view["free"] <= n and not (trim and ch["hold"]), "clip would truncate track")
        ch.update(untrimmed_start=start, untrimmed_end=end, silent_trim=trim, last_required=view["free"],
                  start_frame=cursor, end_frame_exclusive=stop)
        for t in select(tracks, e):
            t["sample"] += (cursor-start)*SPF
            t["end_sample"] += (cursor-start)*SPF
            check(t["sample"] == cursor*SPF+t["local_sample"] and
                  t["sample"]+int(t["samples_48000"]) == t["end_sample"] <= stop*SPF, "recording cropped")
        for page in select(cues, e):
            page["start_frame"] += cursor-start
            page["end_frame_exclusive"] += cursor-start
            check(page["start_frame"] == cursor+page["local_first"] < page["end_frame_exclusive"] <= stop,
                  "text displaced")
        for x in select(draws, e):
            if x["skip"]:
                continue
            limit = min(x["shown_end"], n)
            retained = max(0, limit-x["first"])
            coverage.append(dict(event=e, identity=x["identity"], first=x["first"], retained=retained,
                                 omitted_duplicate=x["shown_end"]-x["first"]-retained,
                                 outside_parent=x["trimmed_by_parent"], first_display=cursor+x["first"] if retained else "",
                                 end_display=cursor+limit if retained else ""))
        before.extend(keys[e])
        after.extend(keys[e][:n])
        # A held matte is not an authored frame. Keep the output clock aligned
        # and break maximal matches at the editorial boundary.
        joint.extend(signature[e][:n])
        joint.extend(f"hold:{e}:{j}" for j in range(ch["hold"]))
        images.append(view["yuv"][:n])
        audio.append(view["audio"][:n*SPF])
        cursor = stop
    check(cursor == N and len(before) == 4799 and len(after) == 4094 and set(before) == set(after)
          and len(coverage) == 40 and sum(x["omitted_duplicate"] for x in coverage) == 705
          and sum(x["outside_parent"] for x in coverage) == 110, "unaccounted layer interval")
    # The last _016 frame is real, not an alias. Never present it as in-bounds.
    check(bank["main:2266"][2][-1] not in set(before), "unexpected out-of-range identity")
    repeats = story.alias.repeated_runs(joint, 12)
    check(len(joint) == N and [(q["first"], q["second"], q["frames"]) for q in repeats] ==
          [(91, 126, 13), (1395, 2101, 35), (2043, 2628, 93), (1395, 2686, 35)],
          "changed interior matches: re-evaluate motion seams")
    for hit in repeats:
        for field in ("first", "second"):
            a = hit[field]
            b = a+hit["frames"]
            ch, = [x for x in chapters if x["start_frame"] <= a and b < x["end_frame_exclusive"]]
            check(a-ch["start_frame"] >= ch["last_required"], "not an interior silent span")
            hit[field+"_event"] = ch["event"]
            hit[field+"_local"] = a-ch["start_frame"]
    return np.concatenate(images), np.concatenate(audio), proof, coverage, repeats


def build(root):
    pins = {}
    binary, _ = geo.native(root, pins)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    components, oggs, report = geo.readback(root, pins, card.six.COVER, card.six.V342,
        ["EVENT_COMPONENTS.csv", "OGG_SOURCES.json", "SUMMARY.json"])

    def table(k):
        ref = report["inputs"][k]
        return [q for q in geo.pinned(pins, Path(ref["path"]), ref["sha256"]) if q["root"] == F]

    labels = table("events")
    cells, chapters, cues, draws, tree, gh, calls = schedule(root, pins, binary, direct, labels)
    rows = requests(pins, binary, direct, labels, table("components"), local(components), oggs, chapters, cues, calls)
    waves, checks = decode(pins, rows)
    tracks, original, gain = sound(chapters, rows, waves)
    captions(chapters, cues, tracks)
    bank, sources = original_pictures(root, pins, draws)
    film, pcm, proof, coverage, repeats = edit(chapters, tracks, cues, draws, bank, original)
    del bank
    scores = story.screen(pcm, story.templates(root, pins, binary))
    summary = dict(family=F, group_sha256=gh, selectors=len(cells), routes=18, chapters=len(chapters),
                   parent_keys=len(tree), captions=len(cues), captions_with_track=21, continued=21,
                   held_captions=sum(x["hold"] for x in cues), main=38, shared_premium=2,
                   excluded_name_misses=[x["film"] for x in draws if x["skip"]],
                   prior_silent_material_sources=24, main_additional=14, source_frames=4799,
                   extra_frames_to_eos=90, trimmed=705, retained_frames=N, seconds=N/30,
                   untrimmed_video=UNCUT, untrimmed_audio=AUDIO, video_sha256=sha(film), pcm_sha256=sha(pcm),
                   retained_matching_runs_12f=repeats, gain=gain, voice=21, unique_voice=20, se=27, bgm=0,
                   template_scores=scores, mix="editorial: keep resolved voice/SE to EOS; no music",
                   caption_clock="parent keys; only flagged terminal pages can extend to voice EOS",
                   artwork="foreground only, neutral RGB 48 backing for review", runtime_exact=False,
                   unresolved="concurrent stage, two missing add names, stops, 031 and 8318 not assigned by guess",
                   approved=False, upload=False)
    out = card.cz.br.speech.previous.policy.outputs(summary, pins, CHAPTERS=chapters, HOSTS=tree,
        DIRINFO=cells, LAYERS=draws, SOURCES=sources, COVERAGE=coverage, CUES=cues, TRACKS=tracks,
        DECODE=checks, TRIMS=proof, EXCLUDED=[q for q in rows if q["bus"] == "BGM"])
    return out, film, pcm, chapters, tracks, cues, summary


def run(root, mode):
    folder, out = root/OUT, build(root)[0]
    if mode == "save" and not folder.exists():
        with TemporaryDirectory(dir=root, prefix="rumor_coverage_") as td:
            staged = Path(td)/OUT
            staged.mkdir()
            history.save(staged, out)
            staged.rename(folder)
    if mode != "preflight":
        check(folder.resolve(strict=True) == folder and {p.name for p in folder.iterdir()} == set(out) and
              all(not (folder/k).is_symlink() and (folder/k).read_bytes() == v for k, v in out.items()),
              "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
