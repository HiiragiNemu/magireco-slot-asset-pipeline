"""Separate the rocket title alpha clock, the main picture and recurring darkening callbacks."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

import numpy as np

from . import audit_native416_branch_media_units as units
from . import audit_native416_challenge_projection as proj
from . import audit_native416_entry_effects as effects
from . import build_ac0931_six_intros as review
from .audit_final_media_history import check, sha

geo, history, sc, cz, audit = proj.geo, proj.history, proj.sc, proj.cz, units.audit
OUT = "ac7210_title_clock_v415_20261213"
V414 = "EA6C835DA1A65DA193875FD8A4D64B6DB58F46010C0B2E87DF7C5F1CC40BC377"
V411 = "42034A182CA83CD6232F5A99AA78CA049ED19987EFFB75743D4A45125C75EDE0"
SHARED = "9B05B7E473196317E96781D151C442003D00288150112C3FC8DD93E23E2FB6C9"
TITLE = "ac7210_AT_ibu_cap_title"
DARK = "ac8040_kyo_anten"
LAYOUT = ((5, 2), (7, 0), (13, 0), (22, 0), (25, 0), (35, 1))


def walk(cut, hosts, layers, archives, slots, cache):
    data, states, stems = archives
    a = int(cut["address"], 16)
    src = data["gdb"]
    raw = src[a:a+8+struct.unpack_from("<I", src, a+4)[0]]
    check(sha(raw) == cut["sha256"], "cut drift")
    e, role = cut["event"], cut["role"]
    sparse = cut["cut"] == "ac7210_001"
    title = TITLE if sparse else DARK
    hh = geo.keyed([h for h in hosts if h["event"] == e and h["role"] == role], "host")
    children = {x[0]: x for x in sc.site_rows(raw, stems, data["z2d"], data["z2d_add"], states, cache)}
    check(hh.keys() == children.keys(), "unknown host")
    tree = proj.hierarchy(raw, cut["cut"], int(cut["cut_frames"]), slots, hh,
                          layout=LAYOUT if sparse else ((7, 1),))
    check([v[2]["host"] for v in tree] == ([e, TITLE, "cap7210_hobaku_yac_001"] if sparse else [DARK]),
          "layer order")
    for _, _, h, _, _ in tree:
        _, _, items, header, digest, delta, key, status, special = children[h["host"]]
        check(h["sha256"] == digest and status == h["status"] == "STRUCTURAL_KEY" and not special and
              int(h["layers"]) == len(items) and int(h["layout_delta"]) == delta and
              int(h["key_offset"]) == key["offset"] and int(h["frames"]) == header["scene_frame_count"] and
              json.loads(h["fields"]) == key["fields"] and json.loads(h["flags"]) == key["flags"],
              "unexpected motion key")
    slot, order, h, node, resource = next(v for v in tree if v[2]["host"] == title)
    _, _, items, header, digest, _, key, _, _ = children[title]
    t = proj.tr.parent._node_transform(node, instance_offset_frames=0)
    check(t["enabled"] and t["translation"] == t["anchor_offset"] == [0, 0] and
          t["rotation_degrees"] == {"mode": "static", "value": 0} and t["scale"] == [1, 1] and
          slot["render_buffer_target"] == 0 and slot["stored_opacity"] == 1 and
          slot["stored_viewport_ltrb"] == [128, 0, 1152, 576], "unexpected projection")
    origin = proj.viewport_origin([128, 0, 1024, 576], t["translation"])[2]
    op, = [p for p in node["parameters"] if p["parameter_id"] == 19]
    payload = raw[int(op["offset_hex"], 16):int(op["end_offset_hex"], 16)]
    keys = struct.pack("<fiffif", 80, 1, 1, 90, 1, 0) if sparse else struct.pack("<f", 1)
    check(payload == struct.pack("<5I", 5, 19+(2<<16), 0, 0, 2 if sparse else 0)+keys, "changed opacity")
    check((header["scene_frame_count"], header["scene_loop_frame"], key["fields"][0]) ==
          ((165, 75, 10) if sparse else (30, 0, 0)), "title or transition changed")
    selected = geo.keyed([x for x in layers if x["event"] == e and x["host"] == title], "element")
    names = ["patch:1547", "patch:1548", "patch:1546", "patch:1549"] if sparse else ["patch:1803"]
    check(len(items) == len(selected) == len(names), "unexpected source count")
    parts = []
    for item, identity in zip(items, names, strict=True):
        x = selected[item["movie_element_id_hex"]]
        mov = item["movie_resource"]
        i, j = item["start_frame"], item["end_frame_inclusive"]+1
        check(x["identity"] == identity and x["source"]+".dgm" == item["z2d_reference"] == mov["movie_name"]
              and item["opacity"] == 1 and mov["movie_flag"] == 0 and mov["time_remap_frame"] == 134217727 and
              (i, j-1) == (mov["start_frame"], mov["end_frame_inclusive"]) and
              int(x["first"]) == int(h["start"])+i and int(x["end"]) == int(h["start"])+j and
              int(x["source_frames"]) == j-i and int(x["blend"]) == item["authored_blend_enum"] and
              proj.rectangle(item, origin)[1] == [0, 0, 416, 232], "element drift")
        state = item["effective_renderer_state"]
        check(state == (3 if identity in ("patch:1547", "patch:1548") else 1), "blend changed")
        parts.append((x, i, j, state))
    seq = cz.br.movie_clock(key["fields"], key["flags"], header["scene_frame_count"], header["scene_loop_frame"],
                            int(cut["cut_frames"]))
    context = dict(event=e, cut=cut["cut"], offset=int(cut["cut_offset"]), host=title,
                   cut_sha256=cut["sha256"], host_sha256=digest, slot=slot["index"], order=order, resource=resource)
    return context, seq, op, parts


def inspect_source(db, packs, row):
    x = db[row["identity"]]
    check(x.get("source", x.get("name")) == row["source"], "source name")
    ref = dict(x, width=row["width"], height=row["height"])
    color, alpha, ids, stats = effects.planes(packs, ref, x["raw_sha256"])
    pixels = alpha.shape[1]
    check(not stats["ignored_sfa_packets"] and len(color) == len(ids) == int(row["source_frames"]),
          "sound or length changed")
    black = (color[:, :pixels] == 16).all(1) & (color[:, pixels:] == 128).all(1)
    return ids, black, alpha.max(1), stats


def title_clock(seq, op):
    # Parameter time follows the parent node, not the start or the loop of its child movie.
    check(len(seq) == 255 and seq[:10] == [None]*10 and seq[10:175] == list(range(165))
          and seq[175:] == list(range(75, 155)), "different title scene playback")
    weights = [round(float(proj.tr.opacity(op, i)), 7) for i in range(len(seq))]
    check(weights == [1.0]*81 + [j/10 for j in range(9, 0, -1)] + [0.0]*165, "wrong key time")
    return weights


def title_rows(meta, seq, op, parts, db, packs):
    weights = title_clock(seq, op)
    rows, streams = [], []
    for src, i, j, state in parts:
        ids, black, mask, info = inspect_source(db, packs, src)
        eligible = set()
        for f, k in enumerate(seq):
            if k is None or not i <= k < j:
                continue
            p = k-i
            if weights[f] > 0:
                eligible.add(ids[p])
            rows.append(dict(event=meta["event"], frame=f, scene=k, identity=src["identity"], source_frame=p,
                             state=state, weight=weights[f], alpha_peak=int(mask[p]), neutral_black=bool(black[p]),
                             signal=bool(weights[f] and mask[p] and not black[p]), pair=ids[p]))
        streams.append(dict(**info, state=state, eligible_pairs=len(eligible), only_at_zero=len(set(ids)-eligible)))
    check(Counter(v["frame"] for v in rows) == Counter({n: 2 for n in range(10, 255)}) and
          all({v["state"] for v in rows if v["frame"] == n} == {1, 3} for n in range(10, 255)), "unpaired title")
    for state, start in ((1, 11), (3, 16)):
        check(sorted(v["frame"] for v in rows if v["state"] == state and v["signal"]) == list(range(start, 90)),
              "title signal changed")
    return sorted(rows, key=lambda x: (x["frame"], x["state"])), streams


def tail(gate, wave, visual_frames=30):
    check(gate >= 0 and wave.ndim == 2 and wave.shape[1] == 2 and np.isfinite(wave).all(), "bad audio")
    live = np.flatnonzero((wave != 0).any(1))
    check(len(live), "silent transition")
    end = int(live[-1])+1
    return dict(primary_remaining=gate, picture_past_primary=max(0, visual_frames-gate),
                signal_end_exclusive=end, signal_beyond_primary=max(0, end-1600*gate),
                peak_beyond_primary=float(np.abs(wave[1600*gate:]).max(initial=0)),
                signal_beyond_visual=max(0, end-visual_frames*1600))


def shared(root, pins, rows, assets, host_data, db, packs, pending, queue, binary):
    sample = assets["1040"]
    path = Path(sample["path"])
    history.link(pins, path, sample["sha256"])
    limit = review.six.limit
    _, buses = limit.mix.read_sound_divide_values(binary, {4025})
    check(sample["sound_id"] == 4025 and limit.mix.VOLUME_BUS[buses[4025]] == sample["bus"] == "SE", "bus")
    wave = limit.audio(path)
    check(len(wave) == sample["samples"] == sc.cb.base.ogg_samples(path.read_bytes()) == 102197, "samples")
    db["patch:1803"], = [v for v in geo.pinned(pins, root/geo.duo.OUT/"SOURCES.csv", SHARED)
                         if v["identity"] == "patch:1803"]
    sites = [x for x in rows if x["request"] == "1040"]
    check(Counter(x["host"] for x in sites) == {DARK: 18, DARK+"_L": 2}, "alternate scene missing")
    sites = geo.keyed([x for x in sites if x["host"] == DARK], "event")
    known = geo.keyed([x for x in pending if x["request"] == "1040"], "event")
    cuts, hosts, layers, archives, slots, cache = host_data
    current = {x["family"] for x in queue}
    check(set(sites) == {x["event"] for x in layers if x["identity"] == "patch:1803"} and
          set(known) == {e for e, x in sites.items() if x["family"] in current} ==
          {"ac1101_005", "ac7210_004"}, "dark layer mismatch")
    events, source = [], None
    for event, site in sites.items():
        primary, = [x for x in cuts if x["event"] == event and x["role"] == "primary"]
        cut, = [x for x in cuts if x["event"] == event and x["cut"] == "ac8040_001"]
        meta, seq, op, parts = walk(cut, hosts, layers, archives, slots, cache)
        offset = meta["offset"]
        check(seq == list(range(30)) and all(proj.tr.opacity(op, t) == 1 for t in seq) and
              int(site["frame"]) == offset == int(site["cut_offset"]) and int(site["sample"]) == offset*1600
              and site["sound_id"] == "4025" and site["bus"] == "SE" and parts[0][3] == 1, "different site")
        if source is None:
            _, black, mask, info = inspect_source(db, packs, parts[0][0])
            check(black.all() and mask[0] == 0 and np.all(mask[1:] > 0) and max(mask) == 153, "not just darkness")
            source = dict(**info, state=1, eligible_pairs=info["pairs"], only_at_zero=0)
        if event in known:
            q = known[event]
            check(q["sha256"] == sample["sha256"] and int(q["relative_frame"]) == offset and
                  q["actual_playback_known"] == q["auto_add"] == "False", "no permission to add this cue")
        events.append(dict(**meta, **tail(int(primary["cut_frames"])-offset, wave),
                           sound_sha256=sample["sha256"], request=1040, sound_id=4025,
                           in_first_watch=event in known, tested_in_session=False, auto_add=False))
    check(len({x["host_sha256"] for x in events}) == 1 and len(events) == 18, "not one shared transition")
    return events, source


def examine(root):
    pins = {}
    queue, summary = audit.signed(root, pins, review.OUT, V414, "FIRST_WATCH.csv", "SUMMARY.json")
    history.link(pins, Path(summary["playlist"]), summary["sha256"])
    primary, = [x for x in queue if x["group"] == "8" and x["family"] == "ac7210"]
    media = geo.pinned(pins, Path(primary["evidence_path"]), primary["evidence_sha256"])
    plan = geo.pinned(pins, review.six.TOOL/"composition_plans/ac7210_001.json",
                      "43542120F0CBF50DA1C655F223CF68B23551B0D39AF1409E74B53815D3F4D0B5")
    check([x["dgm_name"] for x in plan["clips"]] == ["ac7210_001_MR", "ac7210_001_LP_MR"] and
          media["scope"] == "same five selected cuts; no extra effects" and not media["runtime_exact"]
          and not media["publishable"], "different scope")
    for x in media["media"]:
        history.link(pins, Path(x["path"]), x["sha256"])
    units_seen, base, routes = geo.readback(root, pins, units.OUT, V411,
                                            ["UNITS.csv", "BASE_CLOCKS.csv", "ROUTES.csv"])
    check([x["row"] for x in routes if x["path"].startswith("ac7210_001>")] == list("0123")
          and [x["raw_layers"] for x in base if x["event"] == "ac7210_001"] == ["patch:1523|patch:1522"]
          and [(x["event"], int(x["first"])) for x in units_seen if x["group"] == "8"] ==
          [(x["event"], x["start_frame"]) for x in media["chapters"]], "other base edition")
    pending, = geo.readback(root, pins, units.audio.OUT, units.V410, ["PENDING.csv"])
    cuts, hosts, layers, assets, sites = geo.readback(root, pins, sc.OUT, cz.V320,
        ["CUTS.csv", "HOSTS.csv", "LAYERS.csv", "SOURCES.json", "SECONDARY.csv"])
    binary, traversal = geo.native(root, pins)
    native = traversal+proj.native(binary)+proj.tr.float_clock(binary)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    fresh, _ = proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))
    check(project == fresh and len(native) == 139, "different title clock or project")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    host_data = cuts, hosts, layers, geo.archives(root, pins, binary), slots, {}
    _, db, packs = audit.sources(root, pins)
    cut, = [x for x in cuts if x["event"] == "ac7210_001"]
    meta, seq, op, parts = walk(cut, *host_data[1:])
    check(meta["offset"] == 0 and meta["order"] == 1, "different title order")
    rows, sources = title_rows(meta, seq, op, parts, db, packs)
    transitions, dark_source = shared(root, pins, sites, assets, host_data, db, packs, pending, queue, binary)
    bounds = [x["event"] for x in transitions if x["signal_beyond_primary"]]
    past = [x["event"] for x in transitions if x["picture_past_primary"]]
    check(len(bounds) == 6 and past == ["ac1103_005"], "new unresolved release boundaries")
    result = dict(playlist=summary["playlist"], title=meta, native_checks=len(native), sparse_slots=LAYOUT,
                  title_source_frames=sum(x["frames"] for x in sources),
                  source_pairs_only_at_zero=sum(x["only_at_zero"] for x in sources),
                  title_clock_nonzero=[10, 90], normal_signal=[11, 90], additive_signal=[16, 90],
                  dark_occurrences=len(transitions), different_anten_L_excluded=2, audio_past_primary=bounds,
                  picture_past_primary=past, signal_past_dark=transitions[0]["signal_beyond_visual"],
                  disposition="SEPARATE_EFFECTS_ONLY_NO_NEW_STORY", video_changed=False,
                  runtime_confirmed=False, blend_order_confirmed=False, audio_stop_confirmed=False,
                  approved=False, upload=False)
    return audit.legacy.br.speech.previous.policy.outputs(result, pins, TITLE_CLOCK=rows, TRANSITIONS=transitions,
                                                          SOURCES=[*sources, dark_source], NATIVE=native)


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
