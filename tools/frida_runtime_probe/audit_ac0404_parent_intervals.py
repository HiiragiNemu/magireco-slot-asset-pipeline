"""ac0404: check exact parent trees, conditional layer runs and non-selected picture names."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_ac0404_history_screen as prior
from . import audit_ac0914_rumor_coverage as rumor
from .audit_final_media_history import check, sha

fam = prior.scope
sc, sel, geo, proj = fam.sc, fam.sel, fam.geo, fam.base.proj
F, FX, C = fam.F, rumor.FX, fam.PREFIX
film = fam.siblings.film
OUT = "ac0404_parent_intervals_v466_20261216"
LOOSE = {"main:445", "main:447", "main:449"}


def local(items):
    return [x for x in items if x["family"] == F]


def unplaced(root, pins, packed, sources, native, missing, sites, layers):
    folder = root.parent/"magireco_bili_fulltest_20260603"
    deps = geo.pinned(pins, folder/"z2d_dgm_event_map_v4/z2d_dgm_dependencies.csv", fam.caps.DEPS)
    chunks = geo.pinned(pins, folder/"subtitle_z2d_audit/z2d_name_chunk_map.csv", fam.caps.CHUNKS)
    bound = geo.keyed([x for x in sources if x["owner"] == F], "identity")
    absent = geo.keyed([x for x in missing if x["owner"] == F], "identity")
    check(absent.keys() == LOOSE == {k for k, v in native.items() if not v["event"]}, "missing keys drift")
    mapped = {(k, v["event"]) for k, v in native.items() if v["event"]}
    for rows, label in ((sites, "label"), (layers, "event")):
        hits = [(x["identity"], x[label]) for x in rows if x["identity"] in bound]
        check(len(hits) == 30 and set(hits) == mapped, "changed external reference")
    streams = [packed[k].lower() for k in ("z2d", "gdb")]
    check(all((z["name"]+".dgm").lower().encode() in streams[0] for k, z in bound.items() if k not in LOOSE),
          "no positive controls")
    out = []
    for identity in sorted(LOOSE):
        item, z = bound[identity], native[identity]
        name = z["source"]
        fam.caps.no_edge(z, chunks, deps, [])
        check(name == item["name"] == absent[identity]["name"] and
              absent[identity]["reason"] == "NO_DIRECT_Z2D_MOVIE" and
              not any(name.lower().encode() in data for data in streams) and
              not any(name in (v["host"], v["source"]) for v in layers+sites) and
              item["raw_sha256"] == z["raw_sha256"] and z["frames"] == z["new_frame_positions"] == "30",
              "revisit formerly unbound source")
        for field in ("raw_sha256", "visual_sha256", "color_sha256"):
            check({s["identity"] for s in sources if s[field] == item[field]} == LOOSE, "new picture alias")
        geo.history.link(pins, Path(item["path"]), item["mp4_sha256"])
        out.append(dict(identity=identity, name=name, frames=z["frames"], source_sha256=z["raw_sha256"],
                        frame_pairs=z["frame_pairs"], file=item["path"], sha256=item["mp4_sha256"],
                        canonical_identity=min(LOOSE), name_map=len(chunks), dependencies=len(deps),
                        movie_sites=len(sites), layer_rows=len(layers), positive_controls=len(mapped),
                        status="NO_STATIC_PARENT_KEEP_ONE_UNPLACED", attach_to_story=False))
    check(len({(v["frame_pairs"], v["sha256"]) for v in out}) == 1, "not one identical tail")
    return out


def key_windows(fields, flags, n):
    """Report only the nominal traversal; revisiting local zero is not another sound request."""
    a, b = fields[:2]
    check(0 < a < n and b >= a+29 and fields == [a, b, a, a+29, a, a+29, -1]
          and flags in ([0, 2, 0], [0, 2, 1]), "unsupported caption clock")
    bounded = min(n, b+1)
    conditional = n if flags[2] else bounded
    return dict(first=a, authored_end=b+1, clipped_end=bounded, past_parent=b+1-bounded,
                bypass_end=bool(flags[2]), conditional_end=conditional,
                phase_zero_if_continuous="|".join(map(str, range(a, conditional, 30))))


def page_check(child, info, n, cut, calls, expected):
    name, raw, _, header, digest, _, key, _, _ = child
    limits = key_windows(key["fields"], key["flags"], n)
    check(header["scene_frame_count"] == 30 and header["scene_loop_frame"] == 0 and
          digest == info["host_sha256"] and int(info["start_frame"]) == limits["first"] and
          int(info["key_end_exclusive"]) == limits["authored_end"] and
          int(info["past_cut_frames"]) == limits["past_parent"] and info["ja_candidate"].encode() in raw,
          "text source or key mismatch")
    req = info["request"]
    if req:
        ref, call = expected.pop(name), calls.pop(name)
        check(str(sc.cb.base.callback_id(raw, call)) == req == ref["request"] and
              ref["event"] == info["event"] and ref["bus"] == "VOICE" and
              ref["sound_id"] == int(call["sound_resource_id"]) and ref["predicted_frame"] == limits["first"] and
              ref["motion"] == key and ref["parent_frames"] == n and ref["type3_sha256"] == cut["sha256"] and
              ref["type3_address"] == cut["address"], "voice not bound to this cut")
    else:
        check(name not in expected and name not in calls and b"reqSound" not in raw and
              name in (C+"yac_008", C+"yac_010"), "new nonlocal voice")
    return dict(event=info["event"], host=name, frames=n, request=req, **limits,
                voice_end_exclusive=(int(info["end_sample"])+1599)//1600 if req else "",
                calls_per_local_pass=int(bool(req)), replay_audio="NOT_INFERRED")


def runs_for(child, slot, n, entries, absent, catalog):
    name, blob, pictures, head, _, _, key, _, _ = child
    proj.dispatch.resources(blob, head, pictures)
    duration, loop = head["scene_frame_count"], head["scene_loop_frame"]
    flags, fields = key["flags"], key["fields"]
    check(fields[0] == 0 and flags == [0, 3 if loop else 1, 1] and duration <= n and b"reqSound" not in blob,
          "unexpected film motion")
    clock = film.branch.movie_clock(fields, flags, duration, loop, n)
    check((loop or n == duration) and clock == film.frames(0, duration, loop, int(bool(loop)), n),
          "inconsistent first pass")
    view = [slot["effective_viewport"][k] for k in ("left", "top", "width", "height")]
    _, _, origin = proj.viewport_origin(view, [0, 0])
    check(origin == [128, 0] and len(entries) == len(pictures) > 0, "not a full frame")
    out = []
    for order, (p, z) in enumerate(zip(pictures, entries, strict=True)):
        start, end = p["start_frame"], p["end_frame_inclusive"]+1
        skip = rumor.card.cz.lookup.classify(z, catalog) == "DEFAULT_EXACT_NAME_MISS"
        check(p["authored_reference_index"] == order and z["element"] == p["movie_element_id_hex"] and
              z["source"] == z["authored"] and p["authored_layer_reference"] ==
              p["movie_media_reference"] == z["source"]+".dgm" and p["opacity"] == 1 and
              p["layer_user_value"] == 0 and p["layer_extra_xy"] == [1, 0] and
              proj.rectangle(p, origin)[1] == [0, 0, 416, 232] and
              p["authored_blend_enum"] == int(z["blend"]) == (2 if skip else 0) and
              p["effective_renderer_state"] == (3 if skip else 1) and
              (int(z["first"]), int(z["end"])) == (start, end) and int(z["layout_frames"]) == end-start,
              "placement drift")
        spans, peer = [], ""
        if skip:
            check(name == FX and order < 2, "unexpected unbound layer")
            peer = rumor.card.missing_peer(z, entries, absent.pop(z["element"]))
        else:
            check((z["width"], z["height"]) == (("256", "144") if name == FX else ("416", "232"))
                  and end-start == int(z["source_frames"]), "source size")
            spans = film.runs(clock, start, end)
            check(spans and spans[0] == [start, end, 0], "not a complete first cycle")
        out.append(dict(event=z["event"], host=name, source=z["source"], identity=z["identity"], parent_frames=n,
                        child_frames=duration, loop=loop, first=start, end=end, role="OVERLAY" if name == FX else "BODY",
                        runs=json.dumps(spans), positions=sum(b-a for a, b, _ in spans),
                        default_skip=skip, peer_not_used=peer))
    check(sum(v["positions"] for v in out) == n, "incomplete layer")
    return out


def build(root):
    pins = {}
    grid, cues, native = geo.readback(root, pins, fam.OUT, prior.V464, ["RESULTS.csv", "CAPTIONS.csv", "SOURCES.csv"])
    binary, _ = geo.native(root, pins)
    packed, states, names = geo.archives(root, pins, binary)
    clock, = geo.readback(root, pins, film.branch.lp.OUT, film.V349, ["SUMMARY.json"])
    check(clock["open_loop_default"] and not clock["zero_status_fallback_loop"], "player contract")
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212"/"DIRECT.json", sc.DIRECT)
    call_ref = direct["inputs"]["callbacks"]
    callbacks = geo.pinned(pins, Path(call_ref["path"]), call_ref["sha256"])
    calls = geo.keyed([z for z in callbacks if z["z2d_name"].startswith(C)], "z2d_name")
    expected = geo.keyed(local(direct["callbacks"]), "host")
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    catalog = geo.keyed(geo.pinned(pins, root/rumor.card.hd.CAT, sc.CATALOG), "official_name")
    sources = geo.pinned(pins, root/"native416_source_bindings_v308_20261212"/"ALL_SOURCES.csv", sc.BINDINGS)
    groups, missing, sites = geo.readback(root, pins, "native416_archive_index_v345_20261213", sel.binding.prior.V345,
                                          ["GROUPS.csv", "NO_DIRECT_MAIN.csv", "SITES.csv"])
    cuts, hosts, layers = geo.readback(root, pins, sc.OUT, fam.base.action.cz.V320,
                                       ["CUTS.csv", "HOSTS.csv", "LAYERS.csv"])
    loose = unplaced(root, pins, packed, sources, geo.keyed(native, "identity"), missing, sites, layers)
    misses, = geo.readback(root, pins, proj.dispatch.OUT, proj.V403, ["MISSES.csv"])
    absent = geo.keyed(local(misses), "element")
    c, h, parts = geo.keyed(local(cuts), "event"), sel.grouped(local(hosts)), sel.grouped(local(layers), "host")
    pages = geo.keyed(cues, "host")
    group, = local(groups)
    first = int(group["first"])
    data = packed["gdb"][first:int(group["end"])]
    check(sha(data) == group["sha256"] and group["dir_kind"] == "19", "archive group")
    records = sel.binding.index.gd.parse_group_chunk(data)["records"]
    check(Counter(x["record_type"] for x in records) == {0: 1, 1: 1, 2: 16, 3: 16, 4: 1}, "record counts")
    declaration, = [x for x in records if x["record_type"] == 1]
    table, extra = sel.binding.declared(data, declaration)
    scenes, types = (geo.keyed([x for x in records if x["record_type"] == k], "name") for k in (2, 3))
    order = [fam.ENTRY, fam.INSERT]+[x["result"] for x in grid]
    check(not extra and len(set(table)) == len(table) == len(local(hosts)) == 39 and
          set(order) == c.keys() == scenes.keys() == types.keys() == h.keys() and len(order) == 16,
          "unmapped scene or declaration")
    cache, tree, pictures, windows, cuts_out = {}, [], [], [], []
    for index, event in enumerate(order):
        cut = c[event]
        n = int(cut["cut_frames"])
        raw = sel.parent(data, first, cut, scenes[event], types[event])
        entries = geo.keyed(h[event], "host")
        layer_count = 1+int(event == "ac0404_015")
        layout = ((5, layer_count), (35, len(entries)-layer_count))
        children = proj.hierarchy(raw, event, n, slots, entries, layout=layout)
        parsed = list(sc.site_rows(raw, names, packed["z2d"], packed["z2d_add"], states, cache))
        for (slot, rank, host, node, ref), child in zip(children, parsed, strict=True):
            name = child[0]
            check(0 <= ref < len(table) and table[ref] == name == host["host"], "declaration mismatch")
            rumor.child_check(host, slot, node, child, caption_prefix=C)
            if name.startswith(C):
                windows.append(page_check(child, pages.pop(name), n, cut, calls, expected))
            else:
                check((rank == 1) == (name == FX), "unresolved sibling order")
                pictures.extend(runs_for(child, slot, n, parts.pop(name), absent, catalog))
            tree.append(dict(event=event, host=name, parent=cut["sha256"], sha256=child[4], slot=slot["index"],
                             order=rank, ref=ref, fields=host["fields"], flags=host["flags"], offset=host["key_offset"]))
        cuts_out.append(dict(index=index, event=event, frames=n, body_count=layer_count,
                             caption_count=len(entries)-layer_count, scene_sha256=scenes[event]["sha256"],
                             cut_sha256=cut["sha256"], observed_exit=False))
    check(not (expected or calls or parts or pages or absent) and set(cache) == set(table)
          and {x["ref"] for x in tree} == set(range(39)), "unconsumed resource")
    check({x["host"]: x["past_parent"] for x in windows if x["past_parent"]} == {C+"yac_002": 30}
          and len(windows) == 22 and len(pictures) == 34 and sum(x["default_skip"] for x in pictures) == 2,
          "coverage drift")
    summary = dict(family=F, families=1, parents=len(cuts_out), hosts=len(tree), captions=len(windows),
                   requests=sum(bool(z["request"]) for z in windows), unplaced_entries=len(loose),
                   unplaced_distinct=len({x["sha256"] for x in loose}), parent_frames=sum(z["frames"] for z in cuts_out),
                   positions_by_role={k: sum(z["positions"] for z in pictures if z["role"] == k)
                                      for k in ("BODY", "OVERLAY")}, skipped=sum(z["default_skip"] for z in pictures),
                   scope="One traversal per parent, uninterrupted local clocks. No selector dwell, player advance, "
                         "repeat sound dispatch, GPU output or live title visibility asserted.",
                   human_approved=False, upload=False, render_allowed=False)
    return fam.stages.policy.outputs(summary, pins, CUTS=cuts_out, HOSTS=tree, LAYERS=pictures,
                                     CAPTION_CLOCKS=windows, UNPLACED=loose)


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
