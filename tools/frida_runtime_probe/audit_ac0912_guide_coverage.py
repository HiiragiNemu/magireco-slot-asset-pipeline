"""Reconcile the six action overlays and all 244 small Kyubey guide selectors before editing."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from . import audit_ac0914_rumor_coverage as rumor
from . import audit_native416_release_backlog as backlog
from . import audit_native416_request_policy as policy
from . import audit_native416_vorbis_origin as ogg
from .audit_final_media_history import check, sha

action = ogg.prior
geo, history, proj, sc = action.geo, action.history, action.proj, action.sc
story = backlog.release
F, ACT = "ac0912", "ac0906"
ROOT, CAP = "ac0912_cmn_sQB_guide_", "cap0912_sqbguide_sqb_"
OUT = "native416_guide_coverage_v441_20261214"
PLANS = {
    F: ("ac0912_small_kyubey_3on_guides_v1", "B2FE0D33134B71026D2DFF5FDFB5AC63A2CA12B3B3E942B794ABF3B2EA11CEC1"),
    ACT: ("ac0906_small_kyubey_actions_v1", "C0168A905F7482190B751132458F5402160FB5D7BAD372DA0B220B956C63AB0D"),
}
# Each leaf is checked separately against the event request and the sound bus table.
RESULTS = {"chance": ("799", "416", "8244"), "hat": ("800", "419", "8244"),
           "geki": ("801", "420", "8244"), "cz": ("802", "422", "8245"),
           "win": ("803", "424", "8245"), "haz": ("798", "415", ""), "uwa": ("804", "421", "8244")}
AUX = {"CB_under": "BUTTON_512", "Uwanose": "DYNAMIC_COUNTER", "CB_deka": "BUTTON_512",
       "CB_mokyu": "BUTTON_512", "CB_LEV": "BUTTON_512"}
SPF = 1600


def local(rows):
    return [x for x in rows if x["family"] == F]


def where(rows, e):
    return [x for x in rows if x["event"] == e]


def bound(pins, doc, name):
    ref = doc["inputs"][name]
    return geo.pinned(pins, Path(ref["path"]), ref["sha256"])


def pair(before, after, button):
    """Selector 8 is another reference to the entry, not an ending after the result."""
    check(set(before) in ({1, 2, 4}, {1, 2, 4, 5, 7}), "unsupported selectors")
    check(after == {0: button, 8: before[1], **{k: v for k, v in before.items() if k != 1}},
          "unmatched alternate selector row")


def selectors(binary, routes, events):
    matrix = policy.grid(binary, 37, routes)
    grid = defaultdict(dict)
    for x in routes:
        i, j, e = int(x["row_index"]), int(x["selector_raw"]), x["scene_name"]
        check(x["base_name"] == F and x["kind"] == "37" and j not in grid[i] and
              matrix[i][j] == int(events[e]["code"], 16), "wrong nonempty slot")
        grid[i][j] = e
    check(len(matrix) == len(grid) == 244 and len(routes) == 998, "guide scope")
    other = {x["secondary"]: name for name, x in events.items() if x["secondary"]}
    check(other.keys() == AUX.keys() and len(events) == 191, "auxiliary set")
    for i in range(122):
        pair(grid[i], grid[i+122], other["CB_LEV"])
    out, used = [], defaultdict(set)
    for i in range(244):
        row = grid[i]
        if 5 in row:
            check(row[5] in {other[k] for k in ("CB_under", "CB_deka", "CB_mokyu")} and
                  row[7] == other["Uwanose"], "unbound extra outcome")
        for k, v in row.items():
            used[{1: "entry", 8: "entry", 2: "wheel", 4: "result"}.get(k, "aux")].add(v)
        out.append(dict(row=i, **{f"slot_{j}": row.get(j, "") for j in range(9)},
                        entry=row.get(1, row.get(8)), wheel=row[2], result=row[4],
                        deferred="|".join(row[j] for j in (0, 5, 7) if j in row)))
    check({k: len(v) for k, v in used.items()} == dict(entry=44, wheel=44, result=98, aux=5) and
          set.union(*used.values()) == set(events) and sum(5 in a for a in grid.values()) == 72,
          "role or auxiliary drift")
    return out, {v: k for k in used for v in used[k]}


def parents(direct, binary, data, events, cuts, other):
    with ZipFile(direct["apk"]) as apk:
        offsets = apk.read("assets/gdb_add.bin")
    check(sha(offsets) == direct["members"]["gdb_add"], "archive index")
    starts = struct.unpack("<292I", offsets)
    names = sc.cb.gd.read_scene_group_names(binary)
    idx = sc.cb.gd.archive_indices(names, sc.cb.gd.read_gdb_archive_names(binary), starts, data["gdb"])
    refs = {(x["event"], x["role"]): x for x in cuts}
    extra, raw = [], {}
    for info, role, scene, shift, cut, pos, blob in sc.cut_groups(
            names, starts, data["gdb"], events, {F}, extra, archive_indices=idx):
        e = info["event"]
        old = refs.pop((e, role))
        check(old["cut"] == cut["name"] and old["scene"] == scene and old["address"] == hex(pos)
              and int(old["cut_offset"]) == shift == 0 and old["sha256"] == sha(blob)
              and int(old["cut_frames"]) == cut["frame_count"], "cut reference drift")
        if role == "primary":
            check(cut["frame_count"] == 200 and e == scene == cut["name"], "primary cut")
            raw[e] = blob
    check(not refs and len(cuts) == 196 and len(raw) == len(events) and extra == other and
          Counter(x["status"] for x in extra) == {"SECONDARY": 5, "OTHER_REFERENCE": 1, "NO_TYPE2_LINK": 25},
          "unresolved cut accounting")
    return raw


def guide_site(kind, child, slot, order, inputs, catalog):
    name, raw, pictures, header, _, _, key, _, _ = child
    count, loop = header["scene_frame_count"], header["scene_loop_frame"]
    first = key["fields"][0]
    clock = action.cz.br.movie_clock(key["fields"], key["flags"], count, loop, 200)
    check(clock[first] == 0 and not any(x is not None for x in clock[:first]), "wrong movie start")
    check(slot["index"] == 5 and b"reqSound" not in raw and name.startswith(ROOT), "movie callback")
    view = [slot["effective_viewport"][s] for s in ("left", "top", "width", "height")]
    _, _, origin = proj.viewport_origin(view, [0, 0])
    check(origin == [128, 0], "wrong viewport")
    proj.dispatch.resources(raw, header, pictures)
    if order == 0 and kind == "entry":
        check(name.startswith(ROOT+"rst_") and (first, loop, count) == (0, 60, 300), "entry shape")
        expected = [(name, 0, loop, 0), (name+"_LP", loop, count, 0)]
    elif order == 0:
        check(name.startswith(ROOT+"1on_") and first == 0 and loop in (96, 144) and count == 2*loop, "wheel")
        expected = [(ROOT+"1on_EF", 0, 20, 2), (name+"_LP", 0, loop, 0), (name+"_LP", loop, count, 0)]
    elif order in (1, 2):
        check(name.startswith(ROOT+"3on_") and first == 15 and loop == (120 if order == 1 else 79)
              and count == 2*loop and (name == ROOT+"3on_QB") == (order == 2), "result or actor")
        expected = [(name, 0, loop, 0), (name+"_LP", loop, count, 0)]
    else:
        check(order == 3 and (first, loop, count) == (0, 0, 90) and clock[90:] == [None]*110, "flash lifetime")
        expected = [(name, 0, 90, 2)]
    entries = []
    for j, (layer, x, (media, a, b, blend)) in enumerate(zip(pictures, inputs, expected, strict=True)):
        opacity = 0.800000011920929 if media == ROOT+"1on_EF" else 1.0
        check(x["source"] == x["authored"] == media and layer["authored_layer_reference"] ==
              layer["movie_media_reference"] == media+".dgm" and j == layer["authored_reference_index"]
              and layer["movie_element_id_hex"] == x["element"] and layer["layer_user_value"] == 0
              and layer["layer_extra_xy"] == [1, 0] and proj.rectangle(layer, origin)[1] == [0, 0, 416, 232]
              and layer["opacity"] == float(x["opacity"]) == opacity
              and layer["authored_blend_enum"] == int(x["blend"]) == blend
              and layer["effective_renderer_state"] == (3 if blend else 1)
              and (layer["start_frame"], layer["end_frame_inclusive"]+1) == (a, b)
              and (int(x["first"]), int(x["end"])) == (a+first, b+first)
              and int(x["layout_frames"]) == int(x["source_frames"]) == b-a
              and (x["width"], x["height"]) == ("416", "232")
              and rumor.card.cz.lookup.classify(x, catalog) == "TABLE_HIT_ONLY", "unbound movie layer")
        entries.append(dict(event=x["event"], role=kind, child=order, authored=j, host=name, film=media,
                            identity=x["identity"], first=first+a, end=first+b, opacity=opacity,
                            blend=blend, active_in_200=sum(t is not None and a <= t < b for t in clock)))
    return entries


def trees(root, pins, binary, direct, events, kinds, tabs):
    _, cuts, hosts, layers, secondary, other = tabs
    data, states, stems = geo.archives(root, pins, binary)
    raw = parents(direct, binary, data, events, cuts, other)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    check(project == proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))[0], "project changed")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    catalog = geo.keyed(geo.pinned(pins, root/rumor.card.hd.CAT, sc.CATALOG), "official_name")
    parents_by_event = geo.keyed([x for x in cuts if x["role"] == "primary"], "event")
    predicted = geo.keyed(local(direct["callbacks"]), "event")
    callbacks = geo.keyed([x for x in bound(pins, direct, "callbacks") if x["z2d_name"].startswith(CAP)], "z2d_name")
    cache, info, drawings, tree, deferred = {}, {}, [], [], []
    for e, event in events.items():
        kind = kinds[e]
        parent = parents_by_event[e]
        if kind == "aux":
            second, = [x for x in where(cuts, e) if x["role"] == "secondary"]
            q = predicted.get(e)
            deferred.append(dict(event=e, reason=AUX[event["secondary"]], selectors=event["routes"],
                                 primary_sha256=parent["sha256"], primary_request=q["request"] if q else "",
                                 secondary=second["scene"], secondary_sha256=second["sha256"],
                                 frames=second["cut_frames"], overlays=event["overlays"],
                                 secondary_requests="|".join(x["request"] for x in where(secondary, e)),
                                 layers="|".join(x["identity"] for x in where(layers, e))))
            continue
        check(not event["secondary"] and not event["overlays"] and event["primary_index"] == 0, "extra context")
        base = geo.keyed(where(hosts, e), "host")
        movies = 4 if kind == "result" else 1
        layout = ((5, movies), (35, int(e in predicted)), (47, 0))
        records = proj.hierarchy(raw[e], e, 200, slots, base, layout=layout, guide=movies == 4)
        children = sc.site_rows(raw[e], stems, data["z2d"], data["z2d_add"], states, cache)
        names, voice, call_frame = [], "", None
        for (slot, order, ref, node, resource), child in zip(records, children, strict=True):
            flag = int(kind == "entry" or (kind == "result" and slot["index"] == 5 and order == 0))
            rumor.child_check(ref, slot, node, child, caption_prefix=CAP, resume_flag=flag)
            name, blob, items, head, digest, _, key, _, _ = child
            tree.append(dict(event=e, cut_sha256=parent["sha256"], slot=slot["index"], order=order,
                             host=name, host_sha256=digest, resource=resource, key_offset=key["offset"],
                             fields=ref["fields"], flags=ref["flags"], node_tail_flag=flag))
            if slot["index"] == 35:
                cb, q = callbacks[name], predicted[e]
                voice = str(sc.cb.base.callback_id(blob, cb))
                call_frame = 1 if kind == "entry" else 50
                check(not items and head["scene_frame_count"] == 30 and head["scene_loop_frame"] == 0 and
                      key["fields"] == [call_frame, call_frame+29]*3+[0 if e == "ac0912_006" else -1] and
                      key["flags"] == ([0, 1, 1] if kind == "entry" else [0, 2, 0]) and
                      q["host"] == name and key == q["motion"] and q["predicted_frame"] == call_frame and
                      voice == q["request"] and q["bus"] == "VOICE" and int(cb["sound_resource_id"]) == q["sound_id"]
                      and q["parent_frames"] == 200 and q["type3_address"] == parent["address"] and
                      q["type3_sha256"] == parent["sha256"], "voice is not on parent clock")
            else:
                names.append(name)
                draws = [x for x in where(layers, e) if x["host"] == name]
                drawings.extend(guide_site(kind, child, slot, order, draws, catalog))
        size = names[0].removeprefix(ROOT).split("_")[1]
        title = names[1].removeprefix(ROOT+"3on_") if movies == 4 else ""
        result = title[2:]
        check(size in ("S", "L") and (not title or (title.startswith(size+"_") and result in RESULTS and
              names[3] == ROOT+"3on_"+size+"_ef_flash")) and event["control"] == ("40" if result == "uwa" else ""),
              "title, flash or control drift")
        target = RESULTS[result][2] if title else ("8243" if kind == "entry" else "")
        check(voice == target, "different speaker/voice")
        info[e] = dict(event=e, kind=kind, panel=names[0][len(ROOT)+4:], wheel_host=names[0], title=title,
                       voice=voice, voice_frame=call_frame, cut_sha256=parent["sha256"], control=event["control"])
    check(len(info) == 186 and len(drawings) == 1004 and len(tree) == 608 and len(predicted) == 131
          and Counter(x["request"] for x in secondary) == {"451": 2, "453": 1, "450": 1, "8209": 1}
          and Counter(x["reason"] for x in deferred) == {"BUTTON_512": 4, "DYNAMIC_COUNTER": 1}
          and Counter(x["primary_request"] for x in deferred) == {"": 2, "8208": 2, "2439": 1},
          "wrong coverage")
    return info, tree, drawings, callbacks, deferred


def attach(routes, info):
    for x in routes:
        a, b, c = [info[x[k]] for k in ("entry", "wheel", "result")]
        check(a["panel"] == b["panel"] == c["panel"] and b["wheel_host"] == c["wheel_host"],
              "unmatched result predecessor")
        x.update(panel=a["panel"], title=c["title"], lock_frame=c["control"])
    check(len({(x["panel"], x["title"]) for x in routes}) == 98 and
          len({x["panel"] for x in routes}) == 44 and len({x["title"] for x in routes}) == 14 and
          sum(bool(x["lock_frame"]) for x in routes) == 72 and
          all(bool(x["lock_frame"]) == bool(x["slot_5"]) for x in routes), "different panel assignment")


def context(root, pins):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    binary, _ = geo.native(root, pins)
    components, oggs, inventory = geo.readback(root, pins, action.six.COVER, action.six.V342,
        ["EVENT_COMPONENTS.csv", "OGG_SOURCES.json", "SUMMARY.json"])
    labels, details = [[x for x in bound(pins, inventory, key) if x["root"] == F]
                       for key in ("events", "components")]
    tabs = [local(rows) for rows in geo.readback(root, pins, sc.OUT, action.cz.V320,
            ["EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv", "SECONDARY.csv", "OTHER_CUTS.csv"])]
    grid = [x for x in bound(pins, direct, "routes") if x["kind"] == "37" or x["base_name"] == F]
    events = sc.routed_events(grid, labels, {F})
    check([{k: str(v) for k, v in row.items()} for row in events.values()] ==
          [{k: v for k, v in row.items() if k != "family_state"} for row in tabs[0]], "route binding")
    routes, kinds = selectors(binary, grid, events)
    info, tree, layers, cb, deferred = trees(root, pins, binary, direct, events, kinds, tabs)
    attach(routes, info)
    return (info, tree, layers, deferred, routes), (binary, direct, events, labels, details, local(components),
                                                   oggs, cb, tabs[4])


def cue(e, parent, request, sid, bus, code, start, src, host=""):
    rejected = bus == "BGM"
    check(bus in ("VOICE", "SE", "BGM") and rejected == (request in ("226", "227", "228"))
          and ((bus == "VOICE") == bool(host)) and start >= 0 and (not host or start % SPF == 0),
          "unclassified request or clock")
    return dict(event=e, request=request, parent=parent, sound_id=sid, bus=bus, code=code, host=host,
                start_sample=start, path=src["path"], sha256=src["sha256"], samples=src["samples_48000"],
                action="EXCLUDE_BGM" if rejected else "INCLUDE", clock="parent_frame" if host else "event_ms")


def control(item, key, count, stop):
    header = [int(item[f"u32_{i:02}"]) for i in range(10)]
    prefix = [285212672, 0, 1073741826] if stop else [2, 0, 2]
    check(header == prefix+[0, 0, 0]+[16777472]*4 and item["reqdata_index"] == "0" and
          item["reqdata_ref_id_a"] == item["request_id"] == key and item["reqdata_ref_id_b"] == "4294967295"
          and int(item["reqdata_count"]) == count and not item["smz_media"] and item["marker_count"] == "0"
          and not item["fade_extra_hex"] and not item["ducking_extra_hex"], "unknown control")


def audio(pins, info, binary, direct, events, labels, details, components, oggs, calls, secondary):
    requests = geo.keyed(bound(pins, direct, "requests"), "request_id")
    records = defaultdict(list)
    path = Path(direct["inputs"]["requests"]["path"]).with_name("sound_request_struct_reqdata.csv")
    for rec in geo.pinned(pins, path, rumor.card.base.prior.REQDATA):
        records[rec["request_id"]].append(rec)
    check(requests["77"]["code_name"] == "259_ボタン音ボイス消音" and len(records["77"]) == 1, "button voice stop")
    control(records["77"][0], "77", 1, True)
    predicted = geo.keyed(local(direct["callbacks"]), "event")
    ids = {int(x["sound_id"]) for x in [*components, *predicted.values(), *secondary]}
    build, values = rumor.story.bg.read_sound_divide_values(binary, ids)
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and set(values) == ids, "bus table")
    buses = {k: rumor.story.bg.VOLUME_BUS[v] for k, v in values.items()}
    for x in [*secondary, *predicted.values()]:
        check(buses[int(x["sound_id"])] == x["bus"], "wrong auxiliary bus")
    table = geo.keyed(labels, "primary_animation")
    check(table.keys() == events.keys() and len(details) == len(components) == 420, "request coverage")
    tracks = []
    for e in events:
        label = table[e]
        parts = [x for x in details if x["primary_animation"] == e]
        calls_here = where(components, e)
        check(label["event_key"] == events[e]["key"] and label["marker_count"] == "0" and
              int(label["audio_component_count"]) == len(parts) == len(calls_here), "missing record")
        if e not in info:
            check(not parts and not label["sound_request_ids"], "auxiliary sound changed")
            continue
        t = info[e]
        body = t["kind"] == "result"
        parent = RESULTS[t["title"][2:]][0] if body else "795" if t["kind"] == "wheel" else (
            "793" if t["panel"].startswith("S_") else "794")
        commands = [parent] if body else ["77", parent]
        check(label["sound_request_ids"].split(";") == commands and int(label["sound_count"]) == len(commands)
              and int(requests[parent]["reqdata_media_count"]) == len(parts), "unexpected command")
        t["commands"] = label["sound_request_ids"]
        if body:
            control(records[parent][0], parent, len(records[parent]), False)
        for part, x, item in zip(parts, calls_here, records[parent][int(body):], strict=True):
            req, sid, delay = x["request"], int(x["sound_id"]), int(x["start_ms"])
            bus, code, src = buses[sid], requests[req]["code_name"], oggs[x["ogg_name"]]
            leaf, = records[req]
            rumor.verify_leaf(item, leaf, req, code, bus, delay)
            check(bus == x["bus"] and bus in ("BGM", "SE") and
                  (bus == "BGM") == (x["disposition"] == "EXCLUDE_BGM") and
                  int(part["parent_sound_order"]) == int(not body) and part["reqdata_index"] == item["reqdata_index"]
                  and part["parent_request_id"] == x["parent_request"] == item["request_id"] == parent
                  and part["parent_code_name"] == requests[parent]["code_name"] == item["code_name"]
                  and part["event_key"] == x["event_key"] == label["event_key"] and part["leaf_request_id"] == req
                  and part["leaf_code_name"] == code and int(part["leaf_sound_code"]) == sid
                  and part["smz_matches_leaf_request"] == "yes" and part["smz_media"] == item["smz_media"]
                  and part["start_ms"] == x["start_ms"] and not part["subtitle_text"]
                  and part["ogg_name"] == x["ogg_name"] == Path(src["path"]).name
                  and x["ogg_name"].startswith(f"snd_{sid:05d}_"), "event sound or schedule mismatch")
            tracks.append(cue(e, parent, req, sid, bus, code, delay*48, src))
        if body:
            check({x["request"] for x in calls_here if x["bus"] == "SE"} ==
                  {"796", "797", RESULTS[t["title"][2:]][1]}, "missing outcome effect")
        if t["voice"]:
            q, req = predicted[e], t["voice"]
            cb, ref = calls[q["host"]], direct["sources"][req]
            leaf, = records[req]
            sid, code = q["sound_id"], requests[req]["code_name"]
            rumor.verify_leaf(leaf, leaf, req, code, "VOICE", 0)
            check(buses[sid] == ref["bus"] == "VOICE" and ref["sound_id"] == sid and
                  ref["code"] == code == cb["sound_code_name"] and leaf["smz_media"] == cb["smz_media"]
                  and Path(ref["path"]).name == cb["ogg_name"], "voice file mismatch")
            tracks.append(cue(e, req, req, sid, "VOICE", code, t["voice_frame"]*SPF,
                              dict(ref, samples_48000=ref["samples"]), q["host"]))
    check(Counter(x["bus"] for x in tracks) == {"VOICE": 128, "SE": 382, "BGM": 38} and
          Counter(x["request"] for x in tracks if x["action"] == "EXCLUDE_BGM") ==
          {"226": 14, "227": 4, "228": 20}, "unexpected sound universe")
    return tracks


def sound_check(pins, tracks):
    seen, rows = {}, []
    for x in tracks:
        path, key = Path(x["path"]), x["request"]
        digest = history.link(pins, path, x["sha256"])
        sig = digest, x["samples"], x["bus"], x["start_sample"]
        if key in seen:
            check(seen[key] == sig, "multiple timings for one guide cue")
            continue
        seen[key] = sig
        if x["action"] != "INCLUDE":
            continue
        wave = ogg.exact(path, digest, x["samples"])
        check(wave.shape == (x["samples"], 2) and np.isfinite(wave).all(), "unexpected PCM")
        start = x["start_sample"]
        end = start+len(wave)
        nz = np.flatnonzero(np.abs(wave).max(1) > .001)
        check(len(nz), "silent guide cue")
        rows.append(dict(request=key, sha256=digest, bus=x["bus"], pcm_sha256=sha(wave), samples=len(wave),
                         onset=start, end=end, last_above_minus60db=int(nz[-1])+start,
                         overrun=max(0, end-200*SPF), peak_after_cut=float(abs(wave[200*SPF-start:]).max(initial=0))))
    check(len(rows) == 15 and [(x["request"], x["overrun"]) for x in rows if x["overrun"]] ==
          [("796", 50801)], "sound lifetime changed")
    return rows


def old_plans(root, pins, db):
    archive, = geo.readback(root, pins, "final_media_history_audit_v309_20261212", backlog.V309, ["MEDIA.csv"])
    plans = {}
    for family, (label, digest) in PLANS.items():
        p = story.prev.TOOL/"material_collection_plans"/(label+".json")
        history.link(pins, p)
        check(sha(p.read_bytes().replace(b"\r\n", b"\n")) == digest, "historical plan changed")
        plan = history.read(p)
        old, = [x for x in archive if x["family"] == family]
        history.link(pins, Path(old["canonical_for_audit"]), old["sha256"])
        names = [x["official_name"] for x in plan["clips"]]
        mpath = Path(old["canonical_for_audit"]).with_name("material_collection_manifest.json")
        receipt = geo.pinned(pins, mpath, "B5CE4707A08DABA5415325F0137ECE7F8B3357184745F69B4DEA50EF9E23C0AF"
                             if family == F else "E24C0A07F88C8AFDE5B59632227BE8CB1245B38320C38C548D1F232D8A6570F4")
        stored = [x["official_name"] for x in receipt["sources"]]
        check(receipt["output_sha256"] == old["sha256"] and receipt["visual_only_output"] and
              stored == [x for x in names if x != ROOT+"3on_L_ef_flash"] and
              len(stored) == receipt["clip_count"], "historical edit differs from expected aliases")
        nn, count, frames = (24, 42, 2648) if family == F else (6, 6, 460)
        catalog = {x["name"]: x for x in db.values() if x["owner"] == family}
        check(plan["expected_audio_state"] == "digital_silence" and old["screen"] == "no_audio" and
              len(names) == len(set(names)) == nn and len(set(plan["covered_events"])) == count and
              sum(int(catalog[n]["frames"]) for n in stored) == int(old["frames"]) == frames,
              "wrong old selection or duration")
        plans[family] = names
    return plans


def action_tracks(root, pins, direct):
    shots, tracks = geo.readback(root, pins, action.OUT, ogg.V417, ["SOURCES.csv", "AUDIO.csv"])
    corrections, = geo.readback(root, pins, ogg.OUT, story.audit.V436, ["CORRECTIONS.csv"])
    fix = geo.keyed(corrections, "sha256")
    predicted = {(x["event"], x["host"]): x for x in direct["callbacks"] if x["family"] == ACT}
    cache, rows = {}, []
    for shot in shots:
        e, cut = shot["event"], int(shot["cut"])
        for x in where(tracks, e):
            req, host = x["request"], x["host"]
            if x["bus"] == "VOICE":
                key = predicted.pop((e, host))
                check(key["type3_sha256"] == shot["cut_sha256"] and key["predicted_frame"] == int(x["frame"])
                      and key["parent_frames"] == cut and key["request"] == req, "action onset")
                code = direct["sources"][req]["code"]
            else:
                check(x["bus"] == "SE" and host == "event" and int(x["frame"]) == 0, "unknown action sound")
                code, host = "", ""
            start = int(x["start_sample"])
            length, path, digest = int(x["ogg_samples"]), Path(x["path"]), x["sha256"]
            history.link(pins, path, digest)
            if req not in cache:
                cache[req] = ogg.exact(path, digest, length)
            wave = cache[req]
            check(len(wave) == length and start == int(x["frame"])*SPF and
                  sha(wave[:int(x["decoded_samples"])]) == x["pcm_sha256"] and
                  ((req == "8227" and length == 14529 and sha(wave) == fix[digest]["corrected_pcm"]) or
                   (req != "8227" and digest not in fix and length == int(x["decoded_samples"]))), "action PCM")
            row = cue(e, req, req, int(x["sound_id"]), x["bus"], code, start, dict(x, samples_48000=length), host)
            rows.append(dict(row, pcm_sha256=sha(wave), overrun=max(0, start+length-cut*SPF)))
    check(not predicted and len(rows) == 16 and len(cache) == 11 and
          [(x["event"], x["request"], x["overrun"]) for x in rows if x["bus"] == "VOICE" and x["overrun"]] ==
          [("ac0906_005", "8219", 25429)], "action coverage")
    return shots, rows


def render_inputs(root, pins):
    contract, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut", "alpha path")
    authority = geo.pinned(pins, root/"ac4903_z2d_renderer_order_authority_v160r2_20260824"/
                           "IDA_Z2D_RENDERER_ORDER.json", "9E80D72C5DF49D13D6045BDD6DED5B0002ECAD9E6A617492090B1FF4F793F704")
    renderer = geo.duo.abi.validate_renderer_authority(authority, root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so")
    for i, factors in ((1, [770, 771, 1, 771]), (3, [770, 1, 1, 1])):
        state = renderer[f"renderer_state_{i}"]
        check(state["equation"] == 32774 and state["gl_blend_func_separate"] == factors, "blend state")
    return action.six.audit.sources(root, pins)


def decode_one(packs, ref):
    return action.effects.planes(packs, dict(ref, width=416, height=232), ref["raw_sha256"])


def sources(root, pins, drawings, shots):
    all_layers, db, packs = render_inputs(root, pins)
    plans = old_plans(root, pins, db)
    guide = {x["identity"]: x["film"] for x in drawings}
    ids = {**guide, **{x["identity"]: x["host"] for x in shots}}
    owned = {k: v for k, v in db.items() if v["owner"] in PLANS}
    master = geo.keyed(geo.pinned(pins, root/rumor.card.hd.CAT, sc.CATALOG), "official_name")
    check(len(guide) == 165 and len(ids) == 171 and ids == {k: v["name"] for k, v in owned.items()} and
          {v["official_name"] for v in master.values() if v["group"] in PLANS} == set(ids.values()) and
          not any(x["identity"] in ids and x["family"] != owned[x["identity"]]["owner"] for x in all_layers),
          "uncovered or cross-series guide asset")
    actions = geo.keyed(shots, "identity")

    def decode(key):
        x = owned[key]
        _, mask, keys, meta = decode_one(packs, x)
        name, owner = x["name"], x["owner"]
        if key in actions:
            check(all(str(v) == actions[key][k] for k, v in meta.items()), "action frames changed")
        check(len(keys) == int(master[name]["frame_count"]) and meta["ignored_sfa_packets"] == 0,
              "unexpected file length or audio")
        expected_alpha = key in actions or name in (ROOT+"3on_QB", ROOT+"3on_QB_LP", ROOT+"1on_EF")
        check(meta["alpha_max"] == 255 and meta["alpha_min"] == (0 if expected_alpha else 255), "layer opacity")
        return dict(family=owner, film=name, legacy=name in plans[owner], **meta,
                    invisible=int((mask.max(1) == 0).sum())), keys

    pool, entries, pairs = {}, [], set()
    with ThreadPoolExecutor(max_workers=4) as workers:
        for x, keys in workers.map(decode, ids):
            if x["family"] == F:
                pairs.update(keys)
            canonical = pool.setdefault(x["sha_pairs"], x["identity"])
            entries.append(dict(x, canonical=canonical))
    duplicates = [x for x in entries if x["identity"] != x["canonical"]]
    check(len(duplicates) == 1 and {duplicates[0]["identity"], duplicates[0]["canonical"]} ==
          {"main:2111", "main:2094"} and len({x["sha256"] for x in entries}) == len(pool) == 170 and
          sum(x["frames"] for x in local(entries)) == 22966 and len(pairs) == 21664, "guide alias drift")
    check(sum(x["legacy"] for x in entries) == 30 and sum(x["frames"] for x in entries if x["legacy"]) == 3198,
          "old material coverage")
    return entries


def build(root):
    pins = {}
    (info, tree, layers, deferred, routes), context_data = context(root, pins)
    tracks = audio(pins, info, *context_data)
    audio_proof = sound_check(pins, tracks)
    shots, action_cues = action_tracks(root, pins, context_data[1])
    entries = sources(root, pins, layers, shots)
    counts = dict(status="PARENT_STATIC_COMPONENT_EVIDENCE_ONLY", human_approved=False, upload=False,
                  media_modified=False, device_verified=False, family=F, selector_rows=len(routes),
                  selector_cells=244*9, nonempty=998, events=len(info)+len(deferred), guide_events=len(info),
                  panel_variants=44, distinct_results=14, panel_result_pairs=98,
                  static_keys=len(tree), movie_layers=len(layers), source_ids=165, source_sequences=164,
                  source_positions=22966, unique_frame_pairs=21664, v39_names=24, v39_missing_names=141,
                  v39_missing_results=["L_cz", "L_haz", "S_cz", "S_haz"], v39_flash_aliases=1,
                  v39_retained=23, prior_silent_frames=2648, deferred_events=len(deferred), separate_unrouted_cuts=26,
                  action_events=len(shots), action_cues=len(action_cues), guide_audio=Counter(x["bus"] for x in tracks),
                  control77=88, lock40=12, unresolved=[
                      "conditional 1on predecessor phase and node order; no same-run guarantee",
                      "LockFrame 40 not a duration; 187-191 secondary buttons and dynamic counters separate",
                      "unknown actual stop of 796 and action 8219; do not discard their tails"])
    return policy.outputs(counts, pins, ROUTES=routes, GUIDES=list(info.values()), HOSTS=tree, LAYERS=layers,
                          DEFERRED=deferred, AUDIO=tracks, RECORDINGS=audio_proof, SOURCES=entries,
                          ACTIONS=shots, ACTION_AUDIO=action_cues)


def run(root, mode):
    out, target = build(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="guide_check_") as td:
            stage = Path(td)/OUT
            stage.mkdir()
            history.save(stage, out)
            stage.rename(target)
    if mode != "preflight":
        check(target.resolve(strict=True) == target and set(target.iterdir()) == {target/k for k in out} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == b for k, b in out.items()),
              "audit differs")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
