"""Reconcile the title and challenge scene trees with the player viewport and matrix inputs."""

import argparse
from collections import Counter
from pathlib import Path
import struct

from . import audit_native416_movie_dispatch as dispatch
from . import extract_gfdirection_project_viewport_authority as gdp
from .audit_final_media_history import check, sha

cz, geo, sc = dispatch.cz, dispatch.geo, dispatch.sc
tr, nodes, history = dispatch.tr, dispatch.nodes, dispatch.history
OUT = "native416_challenge_projection_v404_20261213"
V403 = "649CEAF3CE5575D44B1C19AE31F8F5E591FA2A7667465B099CE689DB847748DA"
TARGETS = {"ac0005", "ac2001", "ac2002"}
CROP = (128, 0, 1152, 576)


def native(binary):
    return tr.zero.player.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", {
        0x429CC9C: ("0803154b", "width from right - left"),
        0x429CCA4: ("6b000054", "width below 1 selects fallback"),
        0x429CCA8: ("e902166b", "height from bottom - top"),
        0x429CCAC: ("8c000054", "positive height keeps viewport"),
        0x429CCB0: ("48255729", "fallback render buffer width and height"),
        0x429CCB4: ("f5031f2a", "fallback X zero"),
        0x429CCB8: ("f6031f2a", "fallback Y zero"),
        0x429CCC0: ("755a0029", "output left and top"),
        0x429CCC4: ("68260129", "output width and height"),
        0x42AE938: ("1f2d0071", "2D location parameter 11"),
        0x42AE93C: ("80070054", "read 2D translation"),
        0x42AEA2C: ("082c40f9", "packed XY"),
        0x42AEA40: ("e003803d", "save XY"),
        0x42AEB2C: ("884e40f9", "check parent offset"),
        0x42AEB30: ("680000b4", "no offset parent: viewport compensation"),
        0x42AEB38: ("c8030035", "explicit offset parent outside model"),
        0x42AEB80: ("e103416d", "load origin and extent"),
        0x42AEB84: ("e267050f", "float minus one half"),
        0x42AEB88: ("0014212f", "signed half correction"),
        0x42AEB8C: ("01143f0f", "origin plus integer half viewport"),
        0x42AEB90: ("005c40fd", "render buffer size"),
        0x42AEB98: ("00dc222e", "minus half buffer"),
        0x42AEBA0: ("20d4200e", "viewport center minus render buffer center"),
        0x42AEBA4: ("e103c03d", "restore authored XY"),
        0x42AEBA8: ("20d4200e", "add authored translation"),
        0x42AEBAC: ("a0831dfc", "store corrected XY"),
        0x42AEBB8: ("a2a300d1", "pass corrected XY as CTAS translation"),
        0x42A4A7C: ("f40302aa", "translation is second vector"),
        0x42A4B34: ("8006402d", "load CTAS translation"),
        0x42DB22C: ("0004462d", "matrix XY result"),
        0x42A7244: ("005c40fd", "buffer size again at root"),
        0x42A7250: ("e867010f", "float plus one half"),
        0x42A72A4: ("2add282e", "buffer center"),
        0x42A72D0: ("e007803d", "store matrix translate X"),
        0x42A732C: ("02040c6e", "combine matrix XY"),
        0x42A7330: ("e01340fd", "viewport origin"),
        0x42A7334: ("297d0153", "anchor half height"),
        0x42A7338: ("087d0153", "anchor half width"),
        0x42A7348: ("42d5220e", "add buffer center to matrix translation"),
        0x42A7354: ("42d4a40e", "subtract viewport origin"),
        0x435CD50: ("0a24082d", "write layer root anchor"),
        0x435CB7C: ("0aa4032d", "write layer root position"),
    }, {0x42AEB40: "GetLayerFromParentHierarchy", 0x42AEB74: "GetViewport", 0x42AEB7C: "GetRenderBuffer",
        0x42AEBC4: "MakeMatrixCTAS", 0x42A4A8C: "SetIdentiyMatrix", 0x42A4A9C: "SetTransMatrix",
        0x42A4AC8: "SetScaleMatrix", 0x42A4B10: "SetZRotMatrix", 0x42A4B3C: "SetTransMatrix",
        0x42A4B4C: "Matrixml", 0x42A7228: "GetDisplaySize", 0x42A7238: "GetViewport",
        0x42A7240: "GetRenderBuffer", 0x42A72A8: "GetLocalMatrix", 0x42A72B8: "Matrixml",
        0x42A72CC: "GetTranslate", 0x42A7360: "SetLayerRootAnchor", 0x42A7374: "SetLayerRootPos"}, {})


def viewport_origin(view, translation, target=(1280, 1024), size=(1024, 576)):
    """Unparented XY model only. Reproduce both transforms in buffer, not decoded pixel, units."""
    left, top, w, h = view
    check(len(translation) == len(size) == len(target) == 2 and min(left, top) >= 0 and
          left+w <= target[0] and top+h <= target[1] and min(w, h, *size) > 0 and
          all(float(x).is_integer() for x in (*translation, *view, *target, *size)), "invalid viewport")
    center = [left+w//2, top+h//2]
    matrix = [center[i]-target[i]/2+translation[i] for i in (0, 1)]
    local = [target[i]/2+matrix[i]-view[i] for i in (0, 1)]
    origin = [int(view[i]+local[i]-size[i]//2) for i in (0, 1)]
    return matrix, local, origin


def container(reader, kind, *, empty_2d=False, story_captions=None):
    check(reader.i32() == kind, "changed tree type")
    name = reader.string255()
    hashes = (reader.u32(), reader.u32())
    check(struct.unpack("<6i", reader.fixed(24)) == (-1, -1, 0, 0, 0, 256), "parent transform not trivial")
    count = reader.i32()
    valid = (empty_2d and kind == 8 and count == 0) or (not empty_2d and 0 < count <= 3)
    if story_captions is not None:
        valid = kind == 8 and name == "2DLayer" and 0 <= count == story_captions <= 6
    check(valid and reader.fixed(8) == bytes(8), "changed parent scope")
    return name, hashes, count


def call_sign(reader, expected, frames, *, story=False):
    """Single Type40 / parameter 82 key. Do not interpret the receiver or its effect."""
    label, frame = expected
    start = reader.offset
    check(reader.i32() == 40 and reader.fixed(12) == b"\x09Callback\0\0\0" and
          reader.fixed(8) == bytes.fromhex("3b083a39855a27a8") and
          struct.unpack("<9i", reader.fixed(36)) == (-1, -1, 0, 0, 0, 256, 0, 1, 0),
          "unexpected callback header")
    allowed = (label, frame, frames) == ("@MSR", 449, 2550) if story else label in ("@TG1", "@TG2")
    check(struct.unpack("<5I", reader.fixed(20)) == (5, 0x90052, 0, 0, 1) and
          0 <= frame < frames and reader.f32() == frame and reader.i32() == 0 and
          reader.fixed(12) == b"\x09callSign\0\0\0" and reader.fixed(8) == bytes.fromhex("253af8c01d7ca478") and
          (reader.i32(), reader.i32()) == (1, 2) and allowed and
          reader.fixed(8) == b"\x05"+label.encode("ascii")+bytes(3) and
          reader.offset-start == 124, "unexpected callSign argument or time")


def hierarchy(raw, event, frames, slots, hosts, *, layout=None, signal=None, story=False, guide=False):
    """Walk each complete small tree, including the trailing resource slot of each leaf."""
    if guide:
        check(not story and signal is None and frames == 200 and event.startswith("ac0912_")
              and layout in (((5, 4), (35, 0), (47, 0)), ((5, 4), (35, 1), (47, 0))),
              "unbound guide layout")
    reader = nodes.Reader(raw, 0)
    check(reader.fixed(4) == b"GDB\x03" and reader.u32()+8 == len(raw), "wrong cut")
    reader.fixed(8)
    check((reader.i32(), reader.i32(), reader.i32()) == (frames, 0, frames-1) and
          reader.string255() == event, "cut range")
    n = reader.i32()
    if story:
        check(layout is None and signal is None and
              ((frames == 2550 and 4 <= n <= 7) or (frames == 30 and n == 1)), "story scope")
        layout = ((1, 1), (39, n-1))
        if frames == 2550:
            signal = (1, "@MSR", 449)
    check(0 < n == len(hosts) <= (7 if story else 5), "wrong node references")
    ids = [reader.i32() for _ in range(n)]
    check(reader.i32() == n and ids == [reader.i32() for _ in range(n)] and len(set(ids)) == n, "cut lists")
    total = reader.i32()
    check(reader.fixed(4) == bytes(4) and struct.unpack("<8i", reader.fixed(32)) ==
          (2, 0, -1, -1, 0, 0, 0, 256), "not the supported root")
    count = reader.i32()
    # Optional sparse layouts bind every slot, including positions of empty 2D containers.
    valid = 1 <= count <= 3 if layout is None else 1 <= count == len(layout) <= 6
    # Card callbacks follow the last layer. An opt-in digest signal follows its film, before captions.
    sign_at = 0 if story else count-1
    check(signal is None or (layout and len(signal) == 3 and signal[0] == layout[sign_at][0]),
          "callback layer not bound")
    check(valid and total == n+2*count+1+int(signal is not None) and reader.fixed(8) == bytes(8), "tree size")
    used, result, starts = [], [], set()
    for pos in range(count):
        label, hash_pair, blocks = container(reader, 38)
        slot = slots[hash_pair]
        extra = signal is not None and pos == sign_at
        check(label == slot["name"] and blocks == 1+int(extra) and slot["index"] not in starts,
              "duplicate or wrong layer")
        starts.add(slot["index"])
        captions = n-1 if story and pos == 1 else None
        # The four caption leaves belong to slot 35, not to the playback layer.
        # Keep the default cap for any other tree (including unspecified layouts).
        if layout == ((5, 1), (35, 4)) and pos == 1 and slot["index"] == 35:
            captions = 4
        # The guide's slot 5 alone holds four siblings (panel, result, actor, flash).
        exact_leaves = 4 if guide and pos == 0 else captions
        title, pair, nn = container(reader, 8, empty_2d=layout is not None and layout[pos][1] == 0,
                                    story_captions=exact_leaves)
        check(layout is None or layout[pos] == (slot["index"], nn), "unexpected project layer order or count")
        check((title, pair) == ("2DLayer", (3730981313, 4199595419)), "not a flat 2D container")
        for order in range(nn):
            k = reader.offset
            reader.fixed(4)
            filename = reader.string255()
            h = hosts[filename.removesuffix(".z2d")]
            node = nodes.parse_node(raw, filename, allow_keyed_float=True)
            dispatch.validate_node(node, raw, h)
            check(node["secondary_index"] == -1 and node["secondary_name"] == "" and node["node_hash"] == [0, 0]
                  and node["node_flags"][:2] == [0, 1] and int(node["offset_hex"], 16) == k, "offset parent")
            reader.offset = int(h["key_offset"])+32
            resource = reader.i32()
            used.append(resource)
            result.append((slot, order, h, node, resource))
        if extra:
            call_sign(reader, signal[1:], frames, story=story)
    check(reader.offset == len(raw) and sorted(used) == sorted(ids) and
          {h["host"] for _, _, h, _, _ in result} == set(hosts), "cut not fully consumed")
    return result


def rectangle(z, origin):
    check(z["position"] == z["pivot"] == [512, 288] and z["position_z"] == z["pivot_z"] == 0 and
          z["rotation"] == 0 and z["final_scale"] == z["scale_z"] == 1 and
          (z["layer_width"], z["layer_height"]) == (1024, 576) and z["scale"] in
          ([1, 1], [0.800000011920929, 0.800000011920929]), "unexpected layer transform")
    center = [x+y for x, y in zip(origin, z["position"], strict=True)]
    size = [n*k for n, k in zip((1024, 576), z["scale"], strict=True)]
    lt = [x-s/2 for x, s in zip(center, size, strict=True)]
    rect = [*lt, lt[0]+size[0], lt[1]+size[1]]
    check(all(CROP[i] <= rect[i] < rect[i+2] <= CROP[i+2] for i in (0, 1)), "crop required")
    ratio = [416/1024, 232/576]
    # Retain the already delivered title's integer sampling rectangle.
    native_xywh = [round((lt[i]-CROP[i])*ratio[i]) for i in (0, 1)]+[round(size[i]*ratio[i]) for i in (0, 1)]
    return rect, native_xywh


def audit(root):
    pins = {}
    cuts, hosts, layers = geo.readback(root, pins, sc.OUT, cz.V320, ["CUTS.csv", "HOSTS.csv", "LAYERS.csv"])
    misses, = geo.readback(root, pins, dispatch.OUT, V403, ["MISSES.csv"])
    absent = {(x["event"], x["host"], x["element"]) for x in misses if x["family"] in TARGETS}
    binary, traversal = geo.native(root, pins)
    proof = native(binary)
    g = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                   "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    fresh, _ = gdp.build_report(binary=binary, apk=Path(direct["apk"]))
    check(fresh == g and g["project"]["render_buffer_sets"][0]["width"] == 1280 and
          g["project"]["render_buffer_sets"][0]["height"] == 1024, "changed project")
    slots = {tuple(x["hash_words"]): x for x in g["project"]["layers"]}
    check(len(slots) == len(g["project"]["layers"]) == 105, "ambiguous layer hash")
    data, states, stems = geo.archives(root, pins, binary)
    projections, site_rows, cache = [], [], {}
    for cut in cuts:
        if cut["family"] not in TARGETS:
            continue
        e, a = cut["event"], int(cut["address"], 16)
        raw = data["gdb"][a:a+8+struct.unpack_from("<I", data["gdb"], a+4)[0]]
        check(cut["role"] == "primary" and cut["cut_offset"] == "0" and sha(raw) == cut["sha256"], "cut binding")
        group = geo.keyed([x for x in hosts if x["event"] == e], "host")
        children = {q[0]: q for q in sc.site_rows(raw, stems, data["z2d"], data["z2d_add"], states, cache)}
        check(group.keys() == children.keys(), "host mismatch")
        tree = hierarchy(raw, e, int(cut["cut_frames"]), slots, group)
        for slot, order, h, node, index in tree:
            name = h["host"]
            _, _, items, header, digest, _, _, status, special = children[name]
            check(digest == h["sha256"] and len(items) == int(h["layers"]) and status == "STRUCTURAL_KEY"
                  and not special and slot["render_buffer_target"] == 0 and slot["stored_opacity"] == 1 and
                  not slot["initial_enabled"], "different slot or timing")
            vp = [slot["effective_viewport"][s] for s in ("left", "top", "width", "height")]
            trans = tr.parent._node_transform(node, instance_offset_frames=0)
            check(trans["enabled"] == 1 and trans["scale"] == [1, 1] and trans["anchor_offset"] == [0, 0] and
                  trans["rotation_degrees"] == dict(mode="static", value=0), "different host transform")
            sid = slot["index"]
            xy = trans["translation"]
            check((sid, xy) in ((1, [0, 0]), (3, [0, -224]), (39, [0, 0])) and
                  (sid == 39) == (not items) == name.startswith("cap"), "unexpected movie or caption layer")
            meta = dict(event=e, host=name, z2d_index=stems[name], cut_reference=index, slot=sid,
                        order=order, viewport=vp, translation=xy, initial_enabled=slot["initial_enabled"])
            site_rows.append(dict(**meta, motion=h["fields"], layers=len(items), observed=False))
            if not items:
                continue
            check((header["canvas_width"], header["canvas_height"]) == (1024, 576), "changed canvas")
            matrix, local, origin = viewport_origin(vp, xy)
            check(origin == [128, 0] and matrix == [0, -224], "unexpected placement")
            expected = geo.keyed([x for x in layers if x["event"] == e and x["host"] == name], "element")
            for z in items:
                element = z["movie_element_id_hex"]
                x = expected.pop(element)
                if not x["identity"]:
                    absent.remove((e, name, element))
                    continue
                check(z["movie_media_reference"] == x["source"]+".dgm", "movie resource mismatch")
                rect, box = rectangle(z, origin)
                check(box == ([42, 23, 333, 186] if x["identity"] == "main:13" else [0, 0, 416, 232]),
                      "native XYWH")
                projections.append(dict(**meta, element=element, identity=x["identity"],
                                        renderer_state=z["effective_renderer_state"], opacity=z["opacity"],
                                        local_center=local, matrix=matrix, buffer_rect=rect, native_xywh=box,
                                        rendered=False))
            check(not expected, "unprocessed layer")
    check(not absent and len(site_rows) == 15 and len(projections) == 14 and
          Counter(x["slot"] for x in site_rows) == {1: 9, 3: 4, 39: 2}, "projection population")
    summary = dict(cuts=6, nodes=len(site_rows), projected=len(projections), caption_hosts=2,
                   unbound=12, crop_ltrb=CROP, native_checks=len(proof), traversal_checks=len(traversal),
                   subtitle_projection=False, viewport_enabled_at_runtime=None,
                   source_changes=0, display_verified=False, review_changes=0, approved=False)
    return cz.br.speech.previous.policy.outputs(summary, pins, NATIVE=proof, TRAVERSAL=traversal,
                                              TREE=site_rows, PROJECTIONS=projections)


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
