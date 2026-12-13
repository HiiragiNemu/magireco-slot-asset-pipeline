"""Trace the held ac7205 longform to native paths; distinguish shared content from exact duplicates."""
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import audit_native416_request_policy as policy
from .audit_final_media_history import check, sha

gates, geo, history = policy.gates, policy.geo, policy.history
OUT = "native416_ac7205_news_paths_v365_20261213"
V364 = "D04F5FE6198A8C1BAD4C49181E4F5EAD04D80F6C38A661DB581AA5BE30054577"
V149 = "B1BC0874A4856A09E49510D2CFBC578BB366FAE685A8755049750E56E06EF8B0"
V150 = "A5C88AC07A10F0F5AAAAE6C73C63BF8CA211825C29BE72647682CC7897A39C80"
FAMILY = "ac7205"
DEFERRED = "ac7205_018"
NULL = "ac7205_news_null"
BLUE = "ac7205_news_waku_blue_lp"
RED = "ac7205_news_waku_red_lp"
SINGLES = {NULL: (86, "4c7b2a999e172c9d", "0b1a7af4713c65a6"),
           BLUE: (88, "35020284354f8d40", "737df34aa753c18c"),
           RED: (89, "34e4c43098941006", "f3363d8e2b31932b")}
COLORS = {BLUE: ("patch:1508", "ac7205_001"), RED: ("patch:1509", "ac7205_002")}


def projection(path, positions, deferred):
    """Strip only the declared final secondary outcome; preserve all source records."""
    check(len(path) > 0 and deferred not in path[:-1], "not a terminal deferral")
    kept = tuple(e for e in path if e != deferred)
    check(kept and all(e in positions for e in kept), "unmapped native event")
    gaps = [positions[b]-positions[a] for a, b in pairwise(kept)]
    return kept, all(n > 0 for n in gaps), all(n == 1 for n in gaps)


def route_audit(routes, events, hosts, order):
    positions = {e: i for i, e in enumerate(order)}
    check(len(positions) == len(order) and set(positions) == set(events)-{DEFERRED}, "wrong chapter set")
    paths, refs = defaultdict(list), defaultdict(set)
    for h in hosts:
        refs[h["event"]].add((h["host"], h["sha256"]))
    for x in routes:
        e = x["scene_name"]
        check(x["base_name"] == FAMILY and x["event_info_index"] == events[e]["info"]
              and x["code_hex"] == events[e]["code"] and x["route_status"] == "ok", "wrong event binding")
        paths[int(x["row_index"])].append((int(x["selector_raw"]), e))
    check(set(paths) == set(range(98)) and len(routes) == 318, "incomplete routes")
    rows, paths416, native, local = [], set(), Counter(), Counter()
    for i in range(98):
        cells = sorted(paths[i])
        check(len({k for k, e in cells}) == len(cells), "duplicate selector")
        path = [e for k, e in cells]
        kept, forward, contiguous = projection(path, positions, DEFERRED)
        native.update(pairwise(path))
        local.update(pairwise(kept))
        paths416.add(kept)
        rows.append(dict(row=i, selectors="|".join(str(k) for k, e in cells), native="|".join(path),
                         retained="|".join(kept), forward=forward, contiguous=contiguous,
                         terminal_deferred=DEFERRED in path))
    check(len({x["native"] for x in rows}) == 98 and len(paths416) == 58
          and all(x["forward"] for x in rows) and sum(x["terminal_deferred"] for x in rows) == 40
          and [x["row"] for x in rows if x["contiguous"]] == [0, 20, 49, 69], "revisit order")
    edit = set(pairwise(order))
    edges, candidates = [], []
    for a, b in sorted(set(native) | edit):
        shared = sorted(h for h, digest in refs[a] & refs[b])
        if native[a, b] and shared:
            film, = [x for x in shared if x != NULL]
            check(film in COLORS and a == COLORS[film][1] and NULL in shared and native[a, b] == 10,
                  "unexpected handoff")
            candidates.append((a, b, film))
        edges.append(dict(earlier=a, later=b, row_visits=native[a, b], projected_visits=local[a, b],
                          adjacent_in_edit=(a, b) in edit, shared_hosts="|".join(shared),
                          link="EDIT_ONLY" if not native[a, b] else
                          "DEFERRED_512" if b == DEFERRED else "NATIVE_SELECTOR_NEIGHBORS"))
    check((len(native), sum(native.values()), len(local), sum(local.values())) == (70, 220, 55, 180)
          and len(candidates) == 8 and len(edit) == 20 and edit & set(local) ==
          {("ac7205_001", "ac7205_003"), ("ac7205_002", "ac7205_019"), ("ac7205_007", "ac7205_011")},
          "edge census")
    for a, b, _ in candidates:
        hits = [sorted(x) for x in paths.values() if b in {e for k, e in x}]
        check(len(hits) == 10 and all(x[:2] == [(1, a), (2, b)] for x in hits), "choice order")
    return rows, edges, candidates


def resources(group):
    """112 singles precede a separately bound set block. Never read a set as a single."""
    check(group[16:20] == b"GD\x00\x01" and group[28:32] == b"GDB\0"
          and struct.unpack_from("<II", group, 160) == (112, 10)
          and group[200:204] == b"GDB\1", "unexpected ac7205 header")
    end = 208+struct.unpack_from("<I", group, 204)[0]
    check(6820 < end < len(group) and group[end:end+4] == b"GDB\2", "wrong bounds")
    reader = gates.Reader(group[:end], 208)
    items = [(reader.fixed(8).hex(), reader.fixed(8).hex(), reader.u8(),
              reader.string255(), reader.string255()) for _ in range(112)]
    check(reader.offset == 6820 and sha(group[reader.offset:end]) ==
          "A5AFBBB1AE04D49B0A92519A270C1A60BAD7E6A0EC2ACC475D90CA67E1421F43", "unknown resource sets")
    for h, (index, a, b) in SINGLES.items():
        check(items[index] == (a, b, 11, h+".z2d", "2D") and items.count(items[index]) == 1,
              "ambiguous single")
    return items


def path_hashes(runtime, host):
    layer = runtime["layers"][5]
    check((layer["index"], layer["speed"], layer["active"]) == (5, 1, 1), "layer state")
    nodes = runtime["scenes"][0]["cuts"][0]["nodes"]
    hashes = ((38, layer["hash_low"], layer["hash_high"]), (8, 3730981313, 4199595419),
              (20, *struct.unpack("<II", bytes.fromhex(SINGLES[host][1]))))
    for sig, title in zip(hashes, ["通常画面", "2DLayer", host+".z2d"], strict=True):
        item, = [n for n in nodes if (n["type"], n["hash_low"], n["hash_high"]) == sig]
        check(item["name"] == title and item["advance_enabled"] == item["calc_enabled"] == 1
              and item["time_remap_pointer"] is None, "different hierarchy")
        nodes = item["children"]
    check(item["motion_count"] == 1 and item["motions"][0]["is_z2d_motion"], "motion type")
    return hashes


def check_hosts(root, pins, binary, events, cuts, hosts, candidates):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", geo.sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        index = apk.read("assets/gdb_add.bin")
    check(sha(index) == direct["members"]["gdb_add"] and
          geo.sc.cb.gd.read_scene_group_names(binary)[199] == FAMILY, "archive name or group offset")
    begin, end = struct.unpack_from("<II", index, 4*199)
    packed, _, stems = geo.archives(root, pins, binary)
    group = packed["gdb"][begin:end]
    singles = resources(group)
    runtime = geo.runtime_nodes(root, pins)
    views = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                       "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)["project"]["layers"]
    placements, sources = geo.readback(root, pins, geo.OUT, gates.ranch.dual.GEOMETRY,
                                       ["PLACEMENTS.csv", "SOURCES.csv"])
    for h in hosts:
        a, b = struct.unpack_from("<II", packed["z2d_add"], 4*stems[h["host"]])
        check(a < b <= len(packed["z2d"]) and sha(packed["z2d"][a:b]) == h["sha256"], "host bytes")
    audit = []
    for e, film in sorted({(e, h) for a, b, h in candidates for e in (a, b)}):
        c, = [x for x in cuts if x["event"] == e]
        policy.single_cut(events[e], c, runtime[e])
        off = int(c["address"], 16)-begin
        check(0 <= off < len(group)-8 and group[off:off+4] == b"GDB\3", "invalid cut")
        data = group[off:off+8+struct.unpack_from("<I", group, off+4)[0]]
        check(sha(data) == c["sha256"] and struct.unpack_from("<III", data, 16) == (100, 0, 99),
              "unexpected cut")
        for name in (NULL, film):
            h, = [x for x in hosts if x["event"] == e and x["host"] == name]
            path = path_hashes(runtime[e], name)
            idx, = struct.unpack_from("<i", data, int(h["key_offset"])+32)
            node = geo.node.parse_node(data, name+".z2d", allow_keyed_float=True)
            first = int(e == COLORS[film][1])
            check(idx == SINGLES[name][0] and node["resource_index"] == -1
                  and node["name_hash"] == singles[idx][0] and h["address"] == c["address"]
                  and not node["resource_override_parameter_147_present"] and int(h["start"]) == first
                  and node["node_flags"] == [int(name != NULL), 1, 1], "wrong key or node")
            frames = geo.parent.parent_frames(h, data)
            if name == NULL:
                check(h["layers"] == "0" and node["secondary_index"] == -1, "unexpected null")
            else:
                info = geo.check_host(h, events[e], runtime[e], data, views)
                v, = [z for z in placements if z["event"] == e and z["host"] == film]
                check(info["slot"] == 5 and info["child_order"] == 3 and info["mode"] == 2
                      and info["external"] == "null_in" and info["host_frames"] == 625 and info["loop"] == 0
                      and info["cut"] == 100 and v["identity"] == COLORS[film][0]
                      and v["parameter_sha256"] == info["parameter_sha256"] and frames[-1] == 99-first,
                      "unproven news border")
            audit.append(dict(event=e, host=name, host_sha=h["sha256"], cut_sha=c["sha256"], slot=5,
                              path=path, single=idx, start=first, last_if_100_frames=frames[-1],
                              layers=h["layers"], resume_enabled=1, observed_handoff=False))
    for a, b, film in candidates:
        for name in (NULL, film):
            pair = [x for x in audit if x["event"] in (a, b) and x["host"] == name]
            check(len(pair) == 2 and pair[0]["path"] == pair[1]["path"], "unmatched layer")
    check(len(audit) == 20, "host coverage")
    return audit, sources


def phase_difference(rgb, alpha, shift, length):
    """Compare only samples fully opaque under both hypotheses, not screen pixels."""
    check(0 < shift and length > 0 and len(rgb) == len(alpha) >= shift+length
          and rgb.shape[:-1] == alpha.shape and rgb.shape[-1] == 3, "phase interval")
    out = []
    for i in range(length):
        a, b = i, i+shift
        d = np.abs(rgb[a].astype(np.int16)-rgb[b]).max(axis=-1)
        common = (alpha[a] == 255) & (alpha[b] == 255)
        out.append(dict(local=i, reset=a, continued=b, joint_opaque=int(common.sum()),
                        delta_gt32=int((common & (d > 32)).sum()),
                        alpha_peak=int(np.abs(alpha[a].astype(np.int16)-alpha[b]).max())))
    return out


def phases(root, pins, sources, lengths):
    packages, bound = geo.pictures(root, pins)
    rows = []
    for film, (identity, head) in COLORS.items():
        s, = [v for v in sources if v["identity"] == identity]
        b = bound[identity]
        ref = dict(frame_count=625, width=416, height=232, package="patch", package_index=identity.split(":")[1],
                   official_name=film)
        info, rgb, alpha = geo.ao.decode_picture(ref, packages, bound)
        check(s["source"] == b["name"] == film and s["frames"] == b["frames"] == "625"
              and info["raw_sha256"] == s["raw_sha256"] and info["raw_y_sha256"] == s["raw_y_sha256"],
              "different native movie")
        for label, n in [("STRUCTURAL_100", 100), ("OLD_EDIT_LENGTH_ONLY", lengths[head])]:
            for d in phase_difference(rgb, alpha, n-1, 100):
                rows.append(dict(host=film, source=identity, raw_sha256=s["raw_sha256"], head=head,
                                 hypothesis=label, **d))
    check(len(rows) == 400 and min(x["delta_gt32"] for x in rows) > 1000, "no robust color discriminator")
    return rows


def audit(root):
    pins = {}
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, geo.duo.abi.GAME)
    previous, = geo.readback(root, pins, policy.OUT, V364, ["SUMMARY.json"])
    check(previous["anchors"] == 139 and len(gates.binding(binary)) == 118, "unrecognized handoff proof")
    geo.parent.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", {
        0x42B36E4: ("ff0a0071", "test mode 2"),
        0x42B36E8: ("c0010054", "enter periodic clock"),
    }, {0x42B3738: "fmod"}, {})
    routes = [x for x in policy.directory(root, pins) if x["kind"] == "199"]
    matrix = policy.grid(binary, 199, routes)
    check(len(matrix) == 98, "different route count")
    events, cuts, hosts, layers = [[x for x in rows if x["family"] == FAMILY] for rows in
        geo.ao.sec.tables(root, pins, "EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv")]
    events = geo.keyed(events, "event")
    check(len(events) == 22 and len(hosts) == 56 and
          {x["scene_name"] for x in routes} == set(events), "not exhaustive")
    deferred = [x for x in layers if x["event"] == DEFERRED]
    check(len(deferred) == 3 and all((x["scene"], x["role"], x["width"], x["height"]) ==
          ("uwa", "secondary", "512", "416") for x in deferred) and len(layers) == 58
          and all((x["width"], x["height"]) == ("416", "232") for x in layers if x["event"] != DEFERRED),
          "not a sole 512 secondary group")

    g, _, mix = geo.prior_edits(root, pins)[1][FAMILY]
    check(g["review_group_id"] == "ac7205_exhaustive_native416_v334" and g["audio_profile"] == "no_bgm"
          and len(g["media"]) == 3 and {x["edition"] for x in g["media"]} == {"none", "ja", "zh"}
          and all(x["frame_count"] == 3827 for x in g["media"]), "wrong current film")
    authority = geo.pinned(pins, root/"ac7205_exhaustive_native416_longform_inputs_v149r3_20260824"/
                           "AC7205_EXHAUSTIVE_NATIVE416_EDITORIAL_AUTHORITY.json", V149)
    manifest, = [Path(k) for k, h in mix["sources"].items() if h == V150]
    old = geo.pinned(pins, manifest, V150)
    chapters = mix["chapters"]
    order = [x["event"] for x in chapters]
    lengths = {x["event"]: x["end_frame_exclusive"]-x["start_frame"] for x in chapters}
    check(order == authority["presentation_universe"]["ordered_events"] == old["ordered_events"]
          and authority["route_universe"]["deferred_native512_events"] == [DEFERRED]
          and old["natural_session_claimed"] is False and sum(lengths.values()) == 3827
          and all((x["event"], x["start_frame"], x["end_frame_exclusive"]) ==
                  (y["event"], y["start_frame"], y["end_frame"])
                  for x, y in zip(chapters, old["timeline"], strict=True)), "edition timeline drift")
    rows, edges, candidates = route_audit(routes, events, hosts, order)
    nodes, sources = check_hosts(root, pins, binary, events, cuts, hosts, candidates)
    differences = phases(root, pins, sources, lengths)
    summary = dict(group=g["review_group_id"], grid_cells=sum(map(len, matrix)), rows=len(rows),
                   selectors=len(routes), events=len(events), native_416=len(order), total_frames=sum(lengths.values()),
                   deferred_512=DEFERRED, deferred_visits=40, projected_sequences=58, forward_rows=98,
                   contiguous_rows=4, edit_links=20, native_edit_links=3, editorial_only_links=17,
                   shared_nearest_pairs=len(candidates), shared_row_visits=80, bound_nodes=len(nodes),
                   min_opaque_color_delta_gt32=min(d["delta_gt32"] for d in differences),
                   max_alpha_difference=max(d["alpha_peak"] for d in differences),
                   observed_handoffs=0, phase=None, approved=False, changed_media=False,
                   status="HOLD_REVIEW_AND_UPLOAD", requires="actual prefix clock and null_in / frame-plane handoff")
    return policy.outputs(summary, pins, ROUTES=rows, EDGES=edges, NODES=nodes, BORDER_PHASES=differences)


if __name__ == "__main__":
    policy.run(audit, OUT, __doc__)
