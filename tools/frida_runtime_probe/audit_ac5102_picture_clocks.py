"""ac5102: bound *conditional* picture clocks and draw-order sensitivity. Never render or publish a movie."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

import numpy as np

from . import audit_ac5001_flying_coverage as fly
from . import audit_ac5101_card_composition as comp
from . import audit_ac5102_audio_scope as audio
from .audit_final_media_history import check, sha

geo, base, sel = audio.geo, audio.base, audio.sel
branch = comp.card.cz.br
OUT = "ac5102_picture_clocks_v457_20261216"
V349 = "4BC69CB1323F7680D06C5B2B3516A9321A984E2226B693D8DEB27B8D3ED012C9"


def frames(start, length, loop, repeat, duration):
    """Second implementation: emit the intro once, then only the declared suffix."""
    check(0 <= start and 0 <= loop < length and start+length <= duration and repeat in (0, 1), "bad key interval")
    out = [None]*start+list(range(length))
    while repeat and len(out) < duration:
        out.extend(range(loop, min(length, loop+duration-len(out))))
    return out+[None]*(duration-len(out))


def runs(clock, first, end):
    check(0 <= first < end, "empty source")
    spans = []
    for tick, frame in enumerate(clock):
        if frame is None or not first <= frame < end:
            continue
        offset = frame-first
        if spans and spans[-1][1] == tick and spans[-1][2]+tick-spans[-1][0] == offset:
            spans[-1][1] += 1
        else:
            spans.append([tick, tick+1, offset])
    rebuilt = [(tick, offset+tick-left) for left, right, offset in spans for tick in range(left, right)]
    check(rebuilt == [(i, x-first) for i, x in enumerate(clock) if x is not None and first <= x < end],
          "run expansion drift")
    return spans


def conditional(host):
    start, length, loop, duration = (int(host[k]) for k in ("start", "frames", "loop", "cut_frames"))
    flags = json.loads(host["flags"])
    check(flags in ([0, 3, 1], [0, 2, 1], [0, 3, 0]), "unsupported instance")
    result = branch.movie_clock(json.loads(host["fields"]), flags, length, loop, duration)
    check(result == frames(start, length, loop, flags[2], duration), "clock mismatch")
    return result


def geometry(raw, host, group, photos, slots):
    key = int(host["key_offset"])
    slot = int(group[0]["slot"])
    node = geo.node.parse_node(raw, host["host"]+".z2d", allow_keyed_float=True)
    base.proj.dispatch.validate_node(node, raw, host)
    digest = sha(raw[int(node["offset_hex"], 16):key+36])
    check(all(x["node_sha256"] == digest and int(x["slot"]) == slot for x in group), "wrong parent")
    tr = geo.node._node_transform(node, instance_offset_frames=int(host["start"]))
    layer = slots[slot]
    viewport = layer["effective_viewport"]
    rect = [viewport[k] for k in ("left", "top", "width", "height")]
    check(tr["enabled"] == 1 and tr["rotation_degrees"] == dict(mode="static", value=0)
          and tr["scale"] == [1, 1] and layer["render_buffer_target"] == 0 and
          layer["stored_opacity"] == 1 and not layer["initial_enabled"], "node or slot transform changed")
    # Off-display placements require a distinct conversion; do not map these to the body.
    if slot == 5:
        check(rect == [128, 0, 1024, 576] and tr["translation"] == tr["anchor_offset"] == [0, 0] and
              all(base.proj.rectangle(z, rect[:2])[1] == [0, 0, 416, 232] for z in photos), "body transform")
        role = "NATIVE_BODY"
    else:
        check(rect == [0, 0, 1280, 1024], "overlay viewport")
        role, xy, anchor = {("31", "0"): ("AIM", [0, 0], [0, -221]),
                            ("31", "1"): ("REVERSE", [-110, -27], [0, 0]),
                            ("47", "0"): ("BUTTON", [0, 107], [0, 0])}[group[0]["slot"], group[0]["order"]]
        check(tr["translation"] == xy and tr["anchor_offset"] == anchor, "changed overlay")
    opacity = tr["opacity"]
    if role == "REVERSE":
        check(opacity["mode"] == "keyed" and
              [(z["event_global_time_frames"], z["value"], z["curve_type"]) for z in opacity["keys"]] ==
              [(0, 0, 1), (5, 1, 1)], "keyed opacity")
    else:
        check(opacity == dict(mode="static", value=1), "opacity")
    return role, rect, tr


def instance(raw, host, group, site, slots, ops):
    name, src, photos, header, digest, _, motion, status, _ = site
    check(name == host["host"] and status == host["status"] == "STRUCTURAL_KEY" and
          motion["fields"] == json.loads(host["fields"]) and motion["flags"] == json.loads(host["flags"]) and
          len(photos) == int(host["layers"]) == len(group) and digest == host["sha256"], "archive mismatch")
    base.proj.dispatch.resources(src, header, photos)
    role, rect, tr = geometry(raw, host, group, photos, slots)
    clock = conditional(host)
    start = int(host["start"])
    eof = start+int(host["frames"])
    coverage = [0]*len(clock)
    records = []
    for layer, pic in zip(group, photos, strict=True):
        left, right = int(layer["first"])-start, int(layer["end"])-start
        check(layer["host_start"] == host["start"] and layer["host_frames"] == host["frames"] and
              layer["host_loop"] == host["loop"] and layer["host_flags"] == host["flags"] and
              layer["z2d_sha256"] == digest and layer["name"]+".dgm" == pic["movie_media_reference"] and
              left == pic["start_frame"] and right == pic["end_frame_inclusive"]+1 and right <= eof-start and
              int(layer["renderer_state"]) == pic["effective_renderer_state"] and
              int(layer["blend"]) == pic["authored_blend_enum"], "picture key mismatch")
        spans = runs(clock, left, right)
        check(spans[0] == [start+left, start+right, 0], "incomplete first cycle")
        for first, end, _ in spans:
            for tick in range(first, end):
                coverage[tick] += 1
        records.append(dict(event=host["event"], slot=layer["slot"], order=layer["order"], role=role,
                            host=name, source=layer["source"], parent_frames=len(clock), authored=layer["blend"],
                            renderer=layer["renderer_state"], operation=ops[layer["blend"], layer["renderer_state"]],
                            ticks=sum(b-a for a, b, _ in spans), beyond_first=sum(b-a for a, b, _ in spans[1:]),
                            runs=json.dumps(spans)))
    check(coverage == [(2 if role == "AIM" else 1) if f is not None else 0 for f in clock], "layer gap or overlap")
    report = dict(event=host["event"], slot=group[0]["slot"], order=group[0]["order"], host=name, role=role,
                  sha256=digest, parent_frames=len(clock), start=start, end_exclusive=eof,
                  loop=host["loop"], flags=host["flags"], conditional_repeat_ticks=sum(t is not None for t in clock[eof:]),
                  inactive_after_end=clock[eof:].count(None), viewport=json.dumps(rect), transform=json.dumps(tr),
                  slot_activation_observed=False)
    return report, records


def body_paths(event, duration, records):
    by_tick = [[] for _ in range(duration)]
    for row in records:
        if row["role"] != "NATIVE_BODY":
            continue
        for a, b, offset in json.loads(row["runs"]):
            for tick in range(a, b):
                by_tick[tick].append((int(row["order"]), row["source"], offset+tick-a))
    for pair in by_tick:
        pair.sort()
        check(len(pair) == 1 or [p[0] for p in pair] == [0, 1], f"body gap or duplicate {event}")
    return by_tick


def traversal(paths, pictures):
    # Two opaque full-frame candidates. Do not infer the runtime vector from array order.
    out = []
    for event, ticks in paths.items():
        pairs = [(i, a) for i, a in enumerate(ticks) if len(a) == 2]
        if not pairs:
            continue
        left, right = pairs[0][0], pairs[-1][0]+1
        check(len(pairs) == right-left, "discontinuous sibling overlap")
        diff = []
        for tick, pair in pairs:
            a, b = (pictures[k][idx] for _, k, idx in pair)
            if a != b:
                diff.append(tick)
        out.append(dict(event=event, first=left, end=right, ticks=len(pairs), different_yuv_alpha=len(diff),
                        array_last=pairs[0][1][1][1], reversed_last="|".join(sorted({x[0][1] for _, x in pairs})),
                        resolved_order=False))
    return out


def blend_probes():
    ramp = np.repeat(np.arange(256, dtype=np.uint8)[:, None], 3, axis=1)
    black = np.zeros_like(ramp)
    check(np.array_equal(comp.gl.screen(ramp, black), ramp), "screen identity")
    mid = np.full_like(ramp, 128)
    check(not np.array_equal(comp.gl.screen(ramp, mid), comp.gl.glow(ramp, mid)), "add is not screen")


def measure(root, pins, paths, records, sources):
    db = geo.keyed([z for z in geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv",
                                         base.sc.BINDINGS) if z["owner"] == sel.F], "identity")
    packs = geo.duo.overlay.containers(pins)
    keys = {key for ticks in paths.values() for pair in ticks if len(pair) == 2 for _, key, _ in pair}
    overlays = {x["source"]: x["renderer"] for x in records if x["role"] == "AIM"}
    # Six intro sources end before the other sibling starts. Only probe actual shared ticks.
    check(len(keys) == 24 and overlays == {"patch:267": "7", "patch:268": "7", "patch:266": "1",
                                          "patch:269": "1"}, "picture comparison population")
    pictures, rows = {}, []
    blend_probes()
    for key in sorted(keys | set(overlays)):
        color, alpha, ids, stats = base.decode_one(packs, db[key])
        check(stats["sha_pairs"] == sources[key]["decoded_yuv_alpha_sequence_sha256"], "decode drift")
        state = overlays.get(key, "1")
        check(key not in keys or stats["alpha_min"] == 255, "sibling not opaque")
        pictures[key] = ids
        neutral = ""
        if state == "7":
            check(stats["alpha_min"] == 255, "non-opaque screen")
            rgb = fly.edit.rgb(color)
            neutral = sum(not frame.any() for frame in rgb)
        rows.append(dict(source=key, role="AIM" if key in overlays else "OPAQUE_ORDER_PROBE", renderer=state,
                         frames=len(ids), distinct=len(set(ids)), alpha_min=stats["alpha_min"],
                         alpha_max=stats["alpha_max"], visible_pixels=int((alpha > 0).sum()),
                         frames_with_nonzero_alpha=sum(bool(a.any()) for a in alpha),
                         screen_black_reference_frames=neutral, decoded_sha=stats["sha_pairs"]))
    return traversal(paths, pictures), rows


def gather(root, pins, events, layers, hosts):
    clocks, = geo.readback(root, pins, branch.lp.OUT, V349, ["SUMMARY.json"])
    blend, examples = geo.readback(root, pins, comp.gl.OUT, comp.V429, ["SUMMARY.json", "BLENDS.csv"])
    check(clocks["open_loop_default"] is True and clocks["zero_status_fallback_loop"] is False and
          not blend["observed_runtime"] and blend["shader_16"] == "screen_then_source_over", "scope")
    ops = {("0", "1"): "source_over", ("13", "7"): "screen_if_destination_copy_succeeds"}
    for (authored, renderer), rgb in ops.items():
        found = {(x["program_success"], x["rgb"]) for x in examples
                 if (x["authored"], x["renderer"]) == (authored, renderer)}
        check(found == {("16" if renderer == "7" else "0", rgb)}, "renderer contract changed")
    binary, _ = geo.native(root, pins)
    pk, states, names = geo.archives(root, pins, binary)
    viewport = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                          "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = geo.keyed(viewport["project"]["layers"], "index")
    cache, paths, nodes, runs_out = {}, {}, [], []
    pictures = sel.grouped(layers)
    grouped = sel.grouped([h for h in hosts if h["family"] == sel.F and int(h["layers"])])
    check(set(pictures) == set(grouped) == {e for e, row in events.items() if row["column"] != "7"},
          "active scene set drift")
    for event, group in pictures.items():
        info = events[event]
        a = int(info["address"], 16)
        raw = pk["gdb"][a:a+8+struct.unpack_from("<I", pk["gdb"], a+4)[0]]
        check(sha(raw) == info["cut_sha256"], "parent hash mismatch")
        data = list(base.sc.site_rows(raw, names, pk["z2d"], pk["z2d_add"], states, cache))
        sources = {x[0]: x for x in data if x[2]}
        hs = geo.keyed(grouped[event], "host")
        byname = sel.grouped(group, "host")
        check(len(sources) == sum(bool(x[2]) for x in data) and set(sources) == set(hs) == set(byname),
              "missing or duplicate host")
        plan = []
        for name, refs in byname.items():
            node, spans = instance(raw, hs[name], refs, sources[name], slots, ops)
            nodes.append(node)
            plan.extend(spans)
        paths[event] = body_paths(event, int(info["frames"]), plan)
        runs_out.extend(plan)
    return paths, nodes, runs_out


def build(root):
    pins = {}
    rows, layers, native = geo.readback(root, pins, sel.OUT, audio.prompts.V452,
                                        ["EVENTS.csv", "FIRST_CYCLE_LAYERS.csv", "NATIVE_SOURCES.csv"])
    hosts, = geo.readback(root, pins, base.sc.OUT, base.action.cz.V320, ["HOSTS.csv"])
    paths, nodes, spans = gather(root, pins, geo.keyed(rows, "event"), layers, hosts)
    orders, probes = measure(root, pins, paths, spans, geo.keyed(native, "identity"))
    repeated = [n for n in nodes if n["conditional_repeat_ticks"]]
    check(len(paths) == 180 and len(nodes) == 340 and len(spans) == 710 and len(orders) == 20 and
          len(probes) == 28, "different picture scope")
    summary = dict(family=sel.F, events=len(paths), parent_ticks=sum(map(len, paths.values())),
                   nodes=Counter(z["role"] for z in nodes), pictures=len(spans),
                   repeat_instances=Counter(x["role"] for x in repeated),
                   repeat_ticks={k: sum(x["conditional_repeat_ticks"] for x in group)
                                 for k, group in sel.grouped(repeated, "role").items()},
                   sibling_events=len(orders), sibling_overlap=sum(x["ticks"] for x in orders),
                   sibling_different=sum(x["different_yuv_alpha"] for x in orders),
                   state7_ticks=sum(x["ticks"] for x in spans if x["renderer"] == "7"),
                   reference_black={x["source"]: x["screen_black_reference_frames"] for x in probes
                                    if x["renderer"] == "7"},
                   scope="Enabled uninterrupted keys only, no external stop, time transfer, decoder lag or runtime "
                         "draw-order claim. Conditional 8-bit RGB, not an observed GPU result. Runs are [start,end,offset].",
                   render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(summary, pins, NODES=nodes, LAYER_RUNS=spans, ORDER_SENSITIVITY=orders,
                               SOURCE_TESTS=probes)


def run(root, mode):
    docs = build(root)
    audio.commands.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
