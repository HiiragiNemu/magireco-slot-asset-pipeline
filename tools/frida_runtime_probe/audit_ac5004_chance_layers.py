"""Match all seven Connect Chance choices to the original color/mask planes and independent sound clocks."""
import argparse
from itertools import combinations
from pathlib import Path
import struct

import numpy as np

from . import audit_ac0906_overlay_tails as vorbis
from . import audit_ac0931_six_intros as six
from . import repair_ac0908_entry_premia as entry
from .audit_final_media_history import check, sha

geo, history, proj, sc, cz = six.geo, six.history, six.proj, six.sc, six.cz
OUT = "ac5004_chance_layers_v418_20261213"
OLD = "material_collections_v36_native416_review_20260726/ac5004_chance_color_titles_v1"
FAMILY = "ac5004"
BASE = "ac5004_at_CC_taiki_LP"
CAP = "cap5004_cc_title_iro_001"
LABEL = "15603_iro_UT_タイトルコール_コネクトチャンス"
COLORS = ("wht", "blu", "yel", "gre", "red", "rbw")
TITLE = tuple(f"ac5004_at_CC_title_{k}_alpha" for k in COLORS)
PARENTS = ("2051", "2059", "2059", "2059", "2056", "2057", "")
CUES = {"2051": ("2051",), "2059": ("2051", "2058"), "2056": ("2051", "2054"),
        "2057": ("2051", "2055"), "": ()}
SOUNDS = {"2051": 9032, "2054": 9041, "2055": 9042, "2058": 9045, "2845": 15603}
REQDATA = "B6270A5F65286BEE328672E6B10BE249E474DF0E4786BCE75800C387AC3BC17A"
SPF, LOOP, CUT = 1600, 120, 150
LENGTHS = (150, 150, 150, 150, 211, 276)
N = sum(LENGTHS)


def routes(cells, events):
    order = []
    for i, row in enumerate(sorted(cells, key=lambda x: int(x["row_index"]))):
        e = row["scene_name"]
        x = events[e]
        old = (row["resolved_events"], row["resolved_source_count"])
        check(x["kind"] == row["kind"] == "139" and row["base_name"] == FAMILY and
              (row["row_index"], row["selector_raw"], row["route_status"]) == (str(i), "0", "ok") and
              x["info"] == row["event_info_index"] == str(7080+i) and x["key"] == row["code_ascii_le"] and
              row["code_hex"] == x["code"] and x["routes"] == f"{i}:0" and
              not any(x[k] for k in ("control", "secondary", "overlays")) and
              old == ((e, "1") if i < 6 else ("", "0")), "wrong route, extra control or legacy mapping")
        order.append(e)
    check(len(order) == len(set(order)) == 7 and set(order) == set(events) and
          order[-1] == "ac5004_007", "missing wait or alternate")
    return order


def channels(row, parent, index, leaf, labels):
    # Parent selectors are not media. u32_03 is a millisecond field, not a frame.
    delay = 747 if index else 0
    direct = leaf == parent
    check(row["request_id"] == parent and row["reqdata_index"] == str(index) and
          row["code_name"] == labels[parent]["code_name"] and
          row["request_offset_hex"] == labels[parent]["request_offset_hex"] and
          row["reqdata_ref_id_a"] == leaf and row["reqdata_ref_id_b"] == ("4294967295" if direct else leaf)
          and row["smz_media"] == labels[leaf]["first_smz_media"] and row["marker_count"] == "0" and
          not row["fade_extra_hex"] and not row["ducking_extra_hex"] and
          [int(row[f"u32_{n:02}"]) for n in range(10)] ==
          [7 if leaf == "2845" else 2 if leaf == "2051" else 20, 0, 1, delay, 0,
           5 if leaf == "2845" else 1, *([16777472]*4)], "unverified request mapping or delay")
    return delay*48


def audio_sources(binary, pins, direct, table, oggs, tag):
    ids = set(SOUNDS) | (set(PARENTS)-{""})
    labels = geo.keyed([x for x in table("requests") if x["request_id"] in ids], "request_id")
    path = Path(direct["inputs"]["requests"]["path"]).with_name("sound_request_struct_reqdata.csv")
    reqdata = geo.pinned(pins, path, REQDATA)
    for k in sorted(ids):
        rows = [x for x in reqdata if x["request_id"] == k]
        wanted = CUES.get(k, (k,))
        check(len(rows) == len(wanted) == int(labels[k]["reqdata_count"]), "unmatched request")
        for i, key in enumerate(wanted):
            channels(rows[i], k, i, key, labels)
    build, raw = six.limit.mix.read_sound_divide_values(binary, set(SOUNDS.values()))
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and labels["2845"]["code_name"] ==
          tag["sound_code_name"] == LABEL and tag["smz_media"] == labels["2845"]["first_smz_media"],
          "wrong Slot or voice")
    waves, rows = {}, []
    for key, sid in SOUNDS.items():
        bus = six.limit.mix.VOLUME_BUS[raw[sid]]
        if key == "2845":
            ref = direct["sources"][key]
            count = ref["samples"]
            check(ref["code"] == LABEL and ref["sound_id"] == sid and ref["bus"] == bus == "VOICE" and
                  tag["ogg_name"] == Path(ref["path"]).name, "different title call")
        else:
            ref = oggs[key]
            count = ref["samples_48000"]
            check(bus == "SE", "non-effect leaf")
        check(labels[key]["code_name"].startswith(f"{sid}_"), "wrong sound id")
        path = Path(ref["path"])
        history.link(pins, path, ref["sha256"])
        wave = six.limit.audio(path)
        check(len(wave) == count == sc.cb.base.ogg_samples(path.read_bytes()) and np.isfinite(wave).all(),
              "different granule or signal")
        info = vorbis.independent_decode(key, path, count, wave)
        check(info["first_pts"] == 0, "shifted source")
        waves[key] = wave
        rows.append(dict(**info, sha256=ref["sha256"], sound_id=sid, bus=bus, label=labels[key]["code_name"]))
    return waves, rows


def node_check(slot, h, node, child):
    _, chunk, items, head, digest, shift, motion, state, special = child
    tr = proj.tr.parent._node_transform(node, instance_offset_frames=0)
    check(digest == h["sha256"] and state == "STRUCTURAL_KEY" and shift == 0 and not special
          and not head["scene_loop_frame"] and head["frame_rate"] == 30 and tr["enabled"] == 1 and
          tr["translation"] == tr["anchor_offset"] == [0, 0] and tr["scale"] == [1, 1] and
          tr["rotation_degrees"] == dict(mode="static", value=0) and
          tr["opacity"] == dict(mode="static", value=1) and slot["stored_opacity"] == 1 and
          slot["render_buffer_target"] == 0, "unsupported transform")
    length, start, flags = {1: (LOOP, 0, [0, 2, 1]), 5: (CUT, 0, [0, 1, 0]),
                            41: (30, 20, [0, 2, 0])}[slot["index"]]
    check(motion["fields"] == [start, start+length-1]*3+[-1] and head["scene_frame_count"] == length
          and motion["flags"] == flags, "wrong host lifetime")
    if slot["index"] == 41:
        check(not items and h["calls"] == "1" and chunk.count(b"\x08reqSound\x00") == 1, "voice layer")
        return motion
    view = [slot["effective_viewport"][k] for k in ("left", "top", "width", "height")]
    _, _, origin = proj.viewport_origin(view, tr["translation"])
    pic, = items
    res = pic["movie_resource"]
    check(proj.rectangle(pic, origin)[1] == [0, 0, 416, 232] and pic["effective_renderer_state"] == 1
          and pic["opacity"] == 1 and res["movie_name"] == h["host"]+".dgm" and
          (res["start_frame"], res["end_frame_inclusive"], res["time_remap_frame"], res["movie_flag"])
          == (0, length-1, 134217727, 0) and h["calls"] == "0", "not a full ordinary plane")
    if slot["index"] == 1:
        seq = cz.br.movie_clock(motion["fields"], flags, LOOP, 0, CUT)
        check(seq == [i % LOOP for i in range(CUT)], "base loop phase")
    return motion


def cut_check(cut, e, color, db, host_rows, layer_rows, assets, slots, tag, callback):
    data, states, names = assets
    a = int(cut["address"], 16)
    raw = data["gdb"][a:a+8+struct.unpack_from("<I", data["gdb"], a+4)[0]]
    n = CUT if color else LOOP
    check(cut["role"] == "primary" and cut["cut_offset"] == "0" and cut["scene"] == cut["cut"] == e
          and int(cut["cut_frames"]) == n and sha(raw) == cut["sha256"], "different parent")
    sites = sc.site_rows(raw, names, data["z2d"], data["z2d_add"], states, {})
    children = {x[0]: x for x in sites}
    hh = geo.keyed([x for x in host_rows if x["event"] == e], "host")
    ll = geo.keyed([x for x in layer_rows if x["event"] == e], "host")
    tree = proj.hierarchy(raw, e, n, slots, hh)
    expected = [(1, BASE)] + ([(5, color), (41, CAP)] if color else [])
    check([(slot["index"], h["host"]) for slot, _, h, _, _ in tree] == expected and
          set(hh) == set(children) and set(ll) == set(hh)-{CAP} and bool(color) == bool(callback),
          "wrong layer order or missing sibling")
    for slot, _, h, node, _ in tree:
        name = h["host"]
        motion = node_check(slot, h, node, children[name])
        if name == CAP:
            check(callback["type3_sha256"] == cut["sha256"] and callback["type3_address"] == cut["address"] and
                  callback["host"] == CAP and callback["parent_frames"] == CUT and callback["motion"] == motion
                  and callback["predicted_frame"] == 20 and callback["bus"] == "VOICE" and
                  callback["sound_id"] == 15603 and callback["request"] == "2845" and
                  sc.cb.base.callback_id(children[name][1], tag) == 2845, "child-only evidence")
        else:
            x = ll[name]
            check(x["source"] == x["authored"] == name and x["identity"] == db[name]["identity"] and
                  x["blend"] == x["first"] == "0" and x["width"] == "416" and x["height"] == "232" and
                  x["end"] == x["source_frames"] == db[name]["frames"], "layer/source mismatch")
    return dict(event=e, parent_sha256=sha(raw), parent_address=cut["address"], cut_frames=n,
                base=hh[BASE]["sha256"], title=hh[color]["sha256"] if color else "",
                callback=hh[CAP]["sha256"] if color else "", title_name=color)


def old_material(root, pins, events, db):
    path = root/OLD/"material_collection_manifest.json"
    old = geo.pinned(pins, path, "67E056E270E733500239E8232D079BE4F5B19F14E0B42E51BEB017541324378E")
    plan = geo.pinned(pins, six.TOOL/"material_collection_plans/ac5004_chance_color_titles_v1.json",
                      "E82CBCFBCB3A18FDE16352D3AA1FDAA6AC8DE3E203973B6AE335370E994058D7")
    ex = geo.pinned(pins, six.TOOL/"audience_exclusions.json",
                    "A501D62D0BCC8991F8BC88F5B651F3571A24E88BB2A7FF7F391688550FCB9658")
    history.link(pins, Path(old["output"]), old["output_sha256"])
    check(old["covered_events"] == plan["covered_events"] == events[:6] and old["duration_ms"] == 34000
          and old["expected_audio_state"] == "digital_silence" and not old["publishable"] and
          old["visual_only_output"] and old["clip_count"] == 7 and
          all("gameplay/material" in ex["events"][x] for x in events[:6]), "old scope changed")
    for name, x in zip((BASE, *TITLE), old["sources"], strict=True):
        check(x["official_name"] == name and x["source_sha256"] == db[name]["mp4_sha256"], "old identity")


def evidence(root, pins):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    fam, components, oggs, cover = geo.readback(root, pins, six.COVER, six.V342,
        ["FAMILIES.csv", "EVENT_COMPONENTS.csv", "OGG_SOURCES.json", "SUMMARY.json"])

    def table(name, inputs=direct["inputs"]):
        ref = inputs[name]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    def local(rows):
        return [x for x in rows if x["family"] == FAMILY]

    cuts, hosts, events, extra = geo.readback(root, pins, sc.OUT, cz.V320,
                                             ["CUTS.csv", "HOSTS.csv", "EVENTS.csv", "SECONDARY.csv"])
    f, = local(fam)
    check((f["route_rows"], f["event_codes"], f["static_native_sources"], f["event_SE"], f["event_BGM"],
           f["event_VOICE"]) == ("7", "7", "7", "11", "0", "0") and not local(extra), "incomplete scope")
    events, cuts, calls = [geo.keyed(local(rows), "event") for rows in (events, cuts, direct["callbacks"])]
    order = routes([x for x in table("routes") if x["kind"] == "139" or x["base_name"] == FAMILY], events)
    tag, = [x for x in table("callbacks") if x["z2d_name"] == CAP]
    main = geo.keyed([x for x in table("events", cover["inputs"]) if x["root"] == FAMILY], "primary_animation")
    entries = [x for x in table("components", cover["inputs"]) if x["root"] == FAMILY]
    layers, catalog, packs = six.audit.sources(root, pins)
    db = geo.keyed([x for x in catalog.values() if x["owner"] == FAMILY], "name")
    check(set(cuts) == set(main) == set(order) and set(calls) == set(order[:-1]) and
          set(db) == {BASE, *TITLE} and len(local(layers)) == 13 and len(local(hosts)) == 19 and
          len(entries) == len(local(components)) == 11, "unknown cut or resource")
    old_material(root, pins, order, db)
    binary, _ = geo.native(root, pins)
    assets = geo.archives(root, pins, binary)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    fresh, _ = proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))
    check(project == fresh, "different project")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    roster, sources = [], {}
    for i, e in enumerate(order):
        key, parent = events[e]["key"], PARENTS[i]
        obj = main[e]
        check(obj["event_key"] == key and obj["main_animations"] == e and obj["control_commands"] == "[]"
              and not obj["overlays"] and obj["sound_request_ids"] == parent and
              int(obj["audio_component_count"]) == len(CUES[parent]), "unexpected event program")
        info = cut_check(cuts[e], e, (*TITLE, "")[i], db, local(hosts), local(layers), assets, slots,
                         tag, calls.get(e))
        roster.append(dict(**info, row=i, key=key, event_info=events[e]["info"], parent_request=parent))
        for j, req in enumerate(CUES[parent]):
            a, = [x for x in entries if x["event_key"] == key and x["reqdata_index"] == str(j)]
            b, = [x for x in local(components) if x["event"] == e and x["request"] == req]
            check(a["primary_animation"] == e and b["event_key"] == key and a["leaf_request_id"] == req and
                  a["parent_request_id"] == b["parent_request"] == parent and a["smz_matches_leaf_request"] == "yes"
                  and a["ogg_name"] == b["ogg_name"] and b["bus"] == "SE" and
                  a["leaf_sound_code"] == b["sound_id"] == str(SOUNDS[req]) and
                  a["start_ms"] == b["start_ms"] == ("747" if j else "0"), "wrong sound table")
            ref = oggs[b["ogg_name"]]
            check(sources.setdefault(req, ref) == ref and Path(ref["path"]).name == a["ogg_name"],
                  "different source for request")
    waves, sounds = audio_sources(binary, pins, direct, table, sources, tag)
    return roster, db, packs, waves, sounds


def schedule(leaf, wave, event, first):
    local = {"2051": 0, "2054": 747*48, "2055": 747*48, "2058": 747*48, "2845": 20*SPF}[leaf]
    nz = np.flatnonzero((wave != 0).any(axis=1))
    check(wave.shape == (len(wave), 2) and np.isfinite(wave).all() and len(nz), "invalid audio")
    end = local + int(nz[-1])+1
    return dict(event=event, request=leaf, sound_id=SOUNDS[leaf], bus="VOICE" if leaf == "2845" else "SE",
                local_sample=local, destination_sample=first*SPF+local, samples=len(wave),
                local_signal_end=end, minimum_frames=(end+SPF-1)//SPF)


def mix(roster, waves):
    check(len(roster) == 7 and tuple(x["parent_request"] for x in roster) == PARENTS and
          set(waves) == set(SOUNDS), "wrong request set")
    pcm = np.zeros((N*SPF, 2), "<f4")
    records, tracks = [], []
    cursor = 0
    for event, span in zip(roster[:-1], LENGTHS, strict=True):
        keys = [*CUES[event["parent_request"]], "2845"]
        items = [schedule(k, waves[k], event["event"], cursor) for k in keys]
        check(max(CUT, *(x["minimum_frames"] for x in items)) == span, "different tail envelope")
        for x in items:
            pos = x["destination_sample"]
            wave = waves[x["request"]]
            used = min(len(wave), span*SPF-x["local_sample"])
            check(used > 0 and not np.any(wave[used:]), "lost signal")
            pcm[pos:pos+used] += wave[:used]
            tracks.append(dict(**x, used=used, omitted_exact_zero=len(wave)-used))
        records.append(dict(event=event["event"], title_name=event["title_name"], start_frame=cursor,
                            cut_end=cursor+CUT, end_frame_exclusive=cursor+span))
        cursor += span
    peak = float(np.abs(pcm).max())
    check(cursor == N and 0 < peak < 4 and len(tracks) == 17, "mix size")
    gain = min(1., .8/peak)
    pcm *= gain
    return pcm, records, tracks, dict(raw_peak=peak, gain=gain, pcm_sha256=sha(pcm))


def loop_coverage(start, end):
    # A circular permutation of all 120 native frames, with no phase reset after the title.
    check(start == CUT and end >= start+LOOP, "incomplete bare loop")
    indices = [i % LOOP for i in range(start, end)]
    check(len(set(indices[:LOOP])) == LOOP, "lost wait frames")
    return indices


def compose(root, pins, records, db, packs):
    contract, = geo.readback(root, pins, geo.duo.abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut" and
          contract["blend"]["gl_blend_func_separate"] == [770, 771, 1, 771], "unknown blend")
    sources = []

    def plane(name, n):
        x = db[name]
        v, alpha, ids, stats = vorbis.effects.planes(packs, dict(x, width=416, height=232), x["raw_sha256"])
        check(len(set(ids)) == len(v) == n and not stats["ignored_sfa_packets"] and
              stats["alpha_max"] == 255 and stats["alpha_min"] == (255 if name == BASE else 0),
              "different source planes")
        sources.append(dict(name=name, **stats))
        return v, alpha.reshape(n, 232, 416)

    convert = entry.rev.convert
    base, _ = plane(BASE, LOOP)
    rgb = convert(base, "yuv420p", "rgb24", (232, 416, 3))
    film = np.empty((N, 416*232*3//2), np.uint8)
    keys = {}
    for c in records:
        title, mask = plane(c["title_name"], CUT)
        a, b = c["start_frame"], c["end_frame_exclusive"]
        top = convert(title, "yuv420p", "rgb24", (232, 416, 3))
        comp = geo.duo.source_over(rgb[np.arange(CUT) % LOOP], top, mask)
        film[a:a+CUT] = convert(comp, "rgb24", "yuv420p", (416*232*3//2,))
        film[a+CUT:b] = base[np.arange(CUT, b-a) % LOOP]
        keys[c["event"]] = [sha(x) for x in film[a:a+CUT]]
    last = records[-1]["start_frame"]
    indices = loop_coverage(CUT, N-last)
    check(np.array_equal(film[last+CUT:], base[indices]) and len(sources) == 7, "unverified wait frames")
    pairs = [dict(a=a, b=b, shared=len(set(keys[a]) & set(keys[b])),
                  equal_slots=sum(x == y for x, y in zip(keys[a], keys[b], strict=True)))
             for a, b in combinations(keys, 2)]
    check(len(pairs) == 15 and max(x["shared"] for x in pairs) < CUT and
          len({sha(film[q["start_frame"]:q["cut_end"]]) for q in records}) == 6, "duplicate chapter")
    return film, sources, pairs


def build(root, pins):
    roster, db, packs, waves, sounds = evidence(root, pins)
    pcm, chapters, tracks, levels = mix(roster, waves)
    film, sources, pairs = compose(root, pins, chapters, db, packs)
    stats = dict(family=FAMILY, frames=N, duration=N/30, gameplay_effect=True, variants=6,
                 route_rows=7, channels=2, audio_samples=len(pcm), sources=len(sources), voice_calls=6, effects=11,
                 native_title_frames=CUT, wait_phase=CUT % LOOP, wait_coverage=LOOP,
                 bare_start=chapters[-1]["cut_end"], bare_end=N, zero_dropped=sum(x["omitted_exact_zero"] for x in tracks),
                 max_shared_frames=max(x["shared"] for x in pairs), film_sha256=sha(film), **levels,
                 tail_policy="editorial continuation of wait loop to final nonzero SE sample; no native stop claim",
                 standalone_wait_audio=False, area="gameplay_effect_not_clean_story",
                 original_unchanged=True, exact_session=False, approved=False, publish=False)
    out = six.audit.legacy.br.speech.previous.policy.outputs(stats, pins, ROUTES=roster, CHAPTERS=chapters,
        SOURCES=sources, PAIRS=pairs, TRACKS=tracks, DECODE=sounds)
    return out, film, pcm, chapters, tracks, stats


def examine(root):
    return build(root, {})[0]


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
