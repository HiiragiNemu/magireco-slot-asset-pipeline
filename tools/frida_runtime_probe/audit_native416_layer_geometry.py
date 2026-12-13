"""Bind the 32 held overlay edits to GDB, captured scene nodes, Z2D and CRI.

Also bind the other six ac1103 chapters and the opaque base control ac1104_008.
No capture is presumed to show a drawn frame. Keep secondary scenes separate.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import audit_native416_retained_tails as tails
from . import build_ac0915_gfdirection_presentation_authority as node
from . import build_ac0915_output_projection_authority as projection
from . import composition_contract as contract
from . import extract_crivideo_filename_table_authority as cri
from . import repair_ac1101_dual_stream as duo
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

parent = tails.parent
sc, cd, ao = parent.sc, parent.cadence, duo.overlay
keyed = parent.index.keyed
OUT = "native416_layer_geometry_v351_20261213"
V23 = "D7F2AC3E5218065D72DD32407E3501732D429DE7CBE78F9E9CBEA8C055F2F8E5"
V327 = "1E04803DFA9C6E48AA49D76F1C1B0B22315AF9F1416FB59F6CC239E18BCB67DD"
CAPTURES = [ao.sec.CAPTURES[f] for f in ("ac1102", "ac1103", "ac1104")] + [
    ("runtime_ac1102_missing_scene_motion_v83_20260819/AC1102_MISSING_RUNTIME_SCENE_MOTION.json",
     "D32B8B716952B776DEAAF2302168D62EEED496594DE08480D2A44B76E55985BA"),
    ("runtime_remaining_native416_scene_motion_v88_20260819/adapters/ac7205/RUNTIME_SCENE_MOTION.json",
     "21CA2892B8DB68A3A3CC5C13EA0327AA09C64F90D9EEA7506B5A9C35AB686086"),
]


def readback(root, pins, folder, total, files):
    path = root/folder/"SHA256SUMS.txt"
    history.link(pins, path, total)
    # Edition manifests also list the MP4 by its original UTF-8 title.
    refs = {}
    for line in path.read_text("utf-8-sig").splitlines():
        digest, sep, name = line.partition("  ")
        check(sep and name and name not in refs and len(digest) == 64 and
              all(c in "0123456789abcdefABCDEF" for c in digest), "invalid or duplicate hash row")
        refs[name] = digest
    return [pinned(pins, path.parent/name, refs[name]) for name in files]


def native(root, pins):
    # Check both the original alpha conversion and traversal. An optional
    # reordered list makes sibling precedence CONDITIONAL, not observed.
    folder = root/duo.abi.OUT
    history.link(pins, folder/"SHA256SUMS.txt", duo.ABI_SUMS)
    for line in (folder/"SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split()
        history.link(pins, folder/name, digest)
    for name, blob in duo.abi.local(root).items():
        check(blob == (folder/name).read_bytes(), "alpha conversion evidence drift")
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, duo.abi.GAME)
    words = {
        0x42C3008: ("f4031f2a", "start project layer index 0"),
        0x42C3010: ("94060011", "next layer index"),
        0x42C3034: ("e8feff34", "skip inactive layer"),
        0x42C3060: ("ecffff17", "back to increment"),
        0x42A99AC: ("162447a9", "optional draw vector begin/end"),
        0x42A99C0: ("43020054", "fallback to node array for short vector"),
        0x42A99E8: ("00013fd6", "invoke draw visitor on vector entry"),
        0x42A99F0: ("d6220091", "advance vector pointer"),
        0x42A9A60: ("f4031f2a", "fallback index 0"),
        0x42A9A8C: ("00013fd6", "invoke draw visitor on array entry"),
        0x42A9A98: ("94060011", "advance child index"),
        0x42A9AA0: ("2bfeff54", "next child"),
        0x42AAB70: ("73000034", "draw gate"),
    }
    calls = {0x42C3058: "CGFDirectionLayerEEix", 0x42C305C: "CGFDirectionLayer4Draw",
             0x42A9A6C: "CGFDirectionNodeLayerEEix", 0x42A971C: "ForEachDrawNodeLayer",
             0x42A973C: "DrawZ2D", 0x42AAB64: "Exec_Calc", 0x42AAB6C: "Exec_Sort", 0x42AAB78: "Exec_Draw"}
    return binary, parent.native(binary.read_bytes(), duo.abi.GAME, "libGameProc", words, calls, {})


def archives(root, pins, binary):
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        packed = {k: apk.read("assets/"+k+".bin") for k in ("gdb", "z2d", "z2d_add")}
    check(all(sha(raw) == direct["members"][k] for k, raw in packed.items()), "archive drift")
    _, states, _ = sc.mv.validate_exact_binary(binary)
    z = sc.cb.z2
    stems = z.read_native_relative_name_table(binary, z.NAME_TABLE_OFFSET, z.NAME_COUNT)
    check(len(set(stems)) == len(stems) == 12083, "ambiguous host table")
    return packed, states, {k: i for i, k in enumerate(stems)}


def runtime_nodes(root, pins):
    by_event = {}
    for name, digest in CAPTURES:
        for k, data in pinned(pins, root/name, digest)["events"].items():
            if "value" in data:
                check(data["status"] == "captured", "incomplete capture")
                data = data["value"]
            check(k not in by_event, "repeated capture")
            by_event[k] = data
    return by_event


HOLDS = {"ac1103_005": ("ac1103_3off_c013_c014_lose", 96),
         "ac1102_006": ("ac1102_3off_c016_lose", 143)}


def require_hold(h, start, cut):
    # A single type-1 motion key clamps to its last sample. This binds only
    # the named primary host, not the separate ANTEN effect in the same event.
    name, n = HOLDS[h["event"]]
    q = int(h["key_offset"])
    fields = [0, n-1, 0, n-1, 0, n-1, -1]
    check(h["host"] == name and h["role"] == "primary" and h["status"] == "STRUCTURAL_KEY"
          and start == 0 and h["frames"] == str(n) and h["loop"] == "0"
          and json.loads(h["fields"]) == fields and json.loads(h["flags"]) == [0, 1, 1]
          and 4 <= q <= len(cut)-32 and struct.unpack_from("<I7f4B", cut, q-4) == (1, *fields, 0, 1, 1, 0),
          "hold key")


def check_host(h, event, runtime, cut, views):
    e, name = h["event"], h["host"]+".z2d"
    start = ao.sec.verify_host(event, h, runtime)
    slot, order = duo.host_slot(runtime, h, views)
    scene, = [s for s in runtime["scenes"] if s["name"] == e]
    layer, _ = duo.next_slot(scene["cuts"][0], name)
    container, = [u for u in layer["children"] if any(n["name"] == name for n in u["children"])]
    child = container["children"][order-1]
    check(runtime["arch"] == "arm64" and slot in (5, 8) and runtime["layers"][slot]["speed"] == 1
          and child["name"] == name and layer["type"] == 38 and container["type"] == 8
          and child["type"] == 20 and child["motion_count"] == 1
          and not layer["motion_count"] and not container["motion_count"]
          and all(n["advance_enabled"] == n["calc_enabled"] == 1 and n["time_remap_pointer"] is None
                  for n in (layer, container, child)), "unexpected runtime hierarchy")
    d = node.parse_node(cut, name, allow_keyed_float=True)
    projection._identity_transform(dict(z2d_node=name, transform=node._node_transform(d, instance_offset_frames=0)))
    p, q = int(d["parameter_payload_end_offset_hex"], 16), int(h["key_offset"])
    check(not d["resource_override_parameter_147_present"] and
          struct.unpack("<II", bytes.fromhex(d["name_hash"])) == (child["hash_low"], child["hash_high"])
          and cut[p:q] == struct.pack("<4I", 6, 0xb0102, 0, 1), "parameter or key mismatch")
    is_news = event["family"] == "ac7205"
    external = (3, "null_in", [2388947139, 1697619001]) if is_news else (-1, "", [0, 0])
    check((d["secondary_index"], d["secondary_name"], d["node_hash"]) == external
          and d["node_flags"][:2] == [int(is_news), 1], "secondary binding")
    if e in HOLDS:
        require_hold(h, start, cut)
    else:
        parent.parent_frames(h, cut)
    return dict(slot=slot, child_order=order, parameter_sha256=sha(cut[int(d["offset_hex"], 16):p]),
                external=d["secondary_name"], node_flags=d["node_flags"], mode=json.loads(h["flags"])[1],
                host_first=start, host_frames=int(h["frames"]), loop=int(h["loop"]), cut=int(h["cut_frames"]))


def rectangle(z):
    check(z["position"] == z["pivot"] == [512, 288] and z["scale"] == [1, 1]
          and [z["layer_width"], z["layer_height"]] == [1024, 576] and z["final_scale"] == 1
          and z["rotation"] == z["position_z"] == z["pivot_z"] == 0 and z["opacity"] == 1
          and z["layer_flags_hex"] in ("0x077e", "0x037e"), "nonidentity rectangle")
    return [0, 0, 1024, 576]


def placements(root, pins, binary, wanted, docs, prior):
    fields = ("EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv")
    events, cuts, hosts, layers = ao.sec.tables(root, pins, *fields)
    rows = keyed([v for v in events if v["event"] in wanted], "event")
    primary = keyed([v for v in cuts if v["event"] in wanted and v["role"] == "primary"], "event")
    check(set(rows) == set(primary) == wanted, "partial event or cut inventory")
    runtime = runtime_nodes(root, pins)
    views = pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                   "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", duo.GDP)["project"]["layers"]
    packed, blend, stems = archives(root, pins, binary)
    catalog = keyed(pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                    "ALL_COMPILED_CRI_MEDIA_PROBES.csv", sc.CATALOG), "official_name")
    names, _ = cri.extract_filename_table(binary)
    check(len(names) == len(catalog) and all(int(catalog[n]["global_index"]) == i
          for i, n in enumerate(names)), "CRI lookup drift")
    result, absent, cache = [], [], {}
    for k in sorted(wanted):
        event, c, doc = rows[k], primary[k], docs[k]
        start = int(c["address"], 16)
        gdb = packed["gdb"]
        cut = gdb[start:start+8+struct.unpack_from("<I", gdb, start+4)[0]]
        check(c["scene"] == c["cut"] == k and c["cut_offset"] == "0" and sha(cut) == c["sha256"]
              and int(doc["event_code_hex"], 16) == int(event["code"], 16), "different cut")
        clips = keyed(doc["clips"], "dgm_name")
        plan = keyed((doc.get("composition_plan") or {}).get("clips", []), "dgm_name")
        hs = keyed([h for h in hosts if h["event"] == k and h["role"] == "primary" and int(h["layers"])], "host")
        selected = keyed([x for x in layers if x["event"] == k and x["role"] == "primary"], "source")
        sites = sc.site_rows(cut, stems, packed["z2d"], packed["z2d_add"], blend, cache)
        seen = set()
        for host, raw, ls, header, digest, delta, motion, status, special in sites:
            if not ls:
                continue
            h = hs[host]
            check(host not in seen and h["address"] == c["address"] and h["sha256"] == digest
                  and status == "STRUCTURAL_KEY" and int(h["key_offset"]) == motion["offset"]
                  and int(h["layers"]) == len(ls) and header["scene_loop_frame"] == int(h["loop"])
                  and (header["canvas_width"], header["canvas_height"]) == (1024, 576)
                  and header["scene_frame_count"] == int(h["frames"]) and not special, "host drift")
            seen.add(host)
            binding = check_host(h, event, runtime[k], cut, views)
            tables = sc.mv.parse_pubroot_movie_resource_tables(raw, z2d_version=header["version"])
            resources = keyed([r for t in tables for r in t["resources"]], "movie_element_id")
            check(len(resources) == len(ls), "unexpected PubRoot resource count")
            for z in ls:
                name = z["movie_media_reference"][:-4]
                x = selected.pop(name)
                pub = resources[z["movie_element_id"]]
                i, j = z["start_frame"], z["end_frame_inclusive"]+1
                tag = int(z["movie_layer_tag_value_hex"], 16) & 0x07ffffff
                check(x["host"] == host and x["authored"] == name and pub["movie_name"] == name+".dgm"
                      and pub["movie_flag"] == 0 and pub["time_remap_frame"] == 0x7ffffff
                      and pub["start_frame"] == i and pub["end_frame_inclusive"]+1 == j
                      and tag + 0x70000000 == int(x["element"], 16) == z["movie_element_id"], "PubRoot mismatch")
                item = dict(event=k, host=host, name=name, tag=tag, identity=x["identity"],
                            local_first=i, local_end=j, rectangle=rectangle(z), **binding,
                            renderer_state=z["effective_renderer_state"])
                if name not in catalog:
                    check("_add" in name and x["status"] == "NO_TABLE_NAME" and not x["identity"]
                          and z["authored_blend_enum"] == 2 and item["renderer_state"] == 3,
                          "unresolved non-add resource")
                    absent.append(item)
                    continue
                layer = clips.pop(name)
                src = catalog[name]
                small = (int(src["width"]), int(src["height"])) == (256, 144)
                color_hash = history.link(pins, Path(layer["path"]), layer["source_sha256"])
                check(x["status"] == "STRUCTURAL_KEY" and x["identity"] == src["package"]+":"+src["package_index"]
                      and x["source_frames"] == src["frame_count"] and x["first"] == str(i+int(h["start"]))
                      and x["end"] == str(j+int(h["start"])) and z["authored_blend_enum"] == 0
                      and item["renderer_state"] == 1 and src["frame_rate"] == "30/1"
                      and plan.get(name, {}).get("scale_to_native", False) is small, "source mismatch")
                if (k, name) in prior:
                    ref = prior[k, name]
                    check((ref["identity"], ref["color_sha256"]) == (x["identity"], color_hash)
                          and contract.LEGACY_SCREEN_INPUTS.get(color_hash) == name, "legacy overlay not guarded")
                result.append(dict(**item, width=int(src["width"]), height=int(src["height"]),
                                   frames=int(src["frame_count"]), legacy_sha256=color_hash,
                                   legacy_role=layer["dgm_role"], screen=(k, name) in prior))
        check(seen == set(hs) and not selected and not clips, "incomplete scene graph: "+k)
    for a in absent:
        twin, = [z for z in result if all(z[k] == a[k] for k in ("event", "host", "local_first", "local_end"))]
        check(a["name"].replace("_add", "") == twin["name"], "unexpected same-span name")
        a["bound_same_span"] = twin["name"]
    return result, absent, catalog


def prior_edits(root, pins):
    held, chapters = readback(root, pins, parent.OUT, tails.SUMS, ["HOLD_FILES.csv", "CHAPTERS.csv"])
    history.link(pins, parent.index.release.fix.PLAN, V23)
    plan = ao.fx.read_plan(parent.index.release.fix.PLAN)
    groups = {g["family"]: g for g in plan["groups"] if g["family"] in cd.OLD}
    check(len(held) == 12 and len(groups) == 4 and plan["release_id"] == parent.index.release.fix.RELEASE,
          "wrong base release")
    cases = {c["event"] for c in chapters}
    needed = cases | {"ac1104_008"}
    docs, master = {}, {}
    for f, g in groups.items():
        for v in g["media"]:
            h, = [x for x in held if x["family"] == f and x["edition"] == v["edition"]]
            check(h["sha256"] == history.link(pins, Path(v["path"]), v["sha256"])
                  and Path(h["path"]).samefile(v["path"]), "old release changed")
        ref = g["evidence"]
        report = pinned(pins, Path(ref["path"]), ref["sha256"])
        original = report["source_evidence"]
        mix = pinned(pins, Path(original["path"]), original["sha256"])["mix"]
        check(sha(history.json_bytes(mix)) == ao.fx.TRACES[f], "different chapter ledger")
        for item in mix["chapters"]:
            k = item["event"]
            if k in needed or f == "ac1103":
                file, = [Path(s) for s in mix["sources"] if Path(s).parts[-2:] == ("events", k+".json")]
                doc = pinned(pins, file, mix["sources"][str(file)])
                check(doc["event"] == k and k not in docs, "ambiguous event")
                docs[k] = doc
        master[f] = (g, report, mix)
    check(len(docs) == 39 and needed <= set(docs), "chapter set changed")
    overlays = pinned(pins, root/ao.OUT/"OVERLAYS.csv", cd.OVERLAYS)
    prior = {(o["event"], o["source"]): o for o in overlays if o["family"] in groups}
    check(len(prior) == 54 and {e for e, _ in prior} == cases, "overlay edit mismatch")
    for e in cases:
        try:
            contract.reject_legacy_screen_inputs(docs[e])
        except RuntimeError as err:
            check("HOLD_LEGACY_SCREEN" in str(err), "unexpected gate")
        else:
            raise ValueError("unguarded screen plan "+e)
    return docs, master, prior


def verify_base(previous, sources, raw, alpha):
    """Compare c007 and its LP *before* any interpolation or endpoint hold."""
    check(len(previous) == len(raw) == len(alpha) and np.all(alpha == 255), "opaque control")
    y = raw @ np.array([.299, .587, .114], dtype=np.float32)
    delta = np.abs(y-previous).mean((1, 2))
    check(float(delta.max()) < 6, "base mismatch "+sources)
    return dict(name=sources, matched=len(y), max_mae=round(float(delta.max()), 5))


def pictures(root, pins):
    table = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", sc.BINDINGS)
    packages = ao.containers(pins)
    return packages, keyed(table, "identity")


def check_layers(root, pins, rows, master, catalog, overlays):
    source_table = keyed(pinned(pins, root/ao.OUT/"SOURCES.csv", V327), "identity")
    packages, bound = pictures(root, pins)
    by_id = defaultdict(list)
    for x in rows:
        by_id[x["identity"]].append(x)
    group, _, mix = master["ac1104"]
    src, = [Path(m["path"]) for m in group["media"] if m["edition"] == "none"]
    film = np.frombuffer(ao.media.decode(src), "u1").reshape(4221, 232, 416)
    chapters = keyed(mix["chapters"], "event")
    control, suspect = (chapters["ac1104_"+i]["start_frame"] for i in ("008", "014"))
    check((control, suspect) == (1753, 2085), "different comparison chapters")
    result, comp = [], []
    for identity, visits in sorted(by_id.items()):
        first = visits[0]
        name = first["name"]
        info, rgb, a = ao.decode_picture(catalog[name], packages, bound)
        check(all(v["name"] == name and v["identity"] == info["identity"] and
                  v["frames"] == len(a) and v["legacy_sha256"] == first["legacy_sha256"]
                  and v["screen"] == first["screen"] for v in visits), "different source")
        if first["screen"]:
            prev = source_table[identity]
            check(prev["color_mp4_sha256"] == first["legacy_sha256"] and prev["source"] == name
                  and prev["raw_y_sha256"] == info["raw_y_sha256"] and prev["raw_sha256"] == info["raw_sha256"]
                  and int(a.max()) > 0, "alpha drift")
        else:
            check(int(a.min()) == 255 and bound[identity]["mp4_sha256"] == first["legacy_sha256"],
                  "unexpected non-opaque base")
        opaque = int(a.min()) == 255
        if identity in ("main:2598", "main:2599"):
            check({v["event"] for v in visits} == {"ac1104_008", "ac1104_014"} and len(visits) == 2
                  and len({v["local_first"] for v in visits}) == 1, "different branch")
            start = control+first["local_first"]
            m = verify_base(film[start:start+len(a)], name, rgb, a)
            comp.append(dict(**m, global_first=start, global_end=start+len(a), identity=identity))
        bright = ""
        if identity in ("main:2600", "main:2601"):
            check(opaque and len(visits) == 1 and first["child_order"] == 2, "opaque override changed")
            start = suspect+first["local_first"]
            m = ao.compare_dark_pixels(film[start:start+len(a)], ao.picture_mask(rgb, a))
            check(m["bright_samples"] == int(overlays["ac1104_014", name]["bright_samples"]),
                  "contrast readback drift")
            bright = m["bright_samples"]
        result.append(dict(**info, uses=len(visits), overlay=first["screen"], opaque=opaque,
                           color_sha256=first["legacy_sha256"], old_bright=bright))
    check({x["identity"] for x in result if x["opaque"] and x["overlay"]} == {"main:2600", "main:2601"}
          and {x["color_sha256"]: x["source"] for x in result if x["overlay"]} == contract.LEGACY_SCREEN_INPUTS
          and sum(x["matched"] for x in comp) == 90, "incorrect channel set")
    return result, comp


def audit(root):
    pins = {}
    binary, native_checks = native(root, pins)
    docs, master, prior = prior_edits(root, pins)
    rows, absent, catalog = placements(root, pins, binary, set(docs), docs, prior)
    sources, control = check_layers(root, pins, rows, master, catalog, prior)
    check(len(rows) == 166 and len(absent) == 30 and len(sources) == 92 and sum(x["screen"] for x in rows) == 54
          and len({x["name"] for x in absent}) == 8 and len({x["host"] for x in rows}) == 40
          and len({(x["event"], x["host"]) for x in rows}) == 65, "incomplete readback")
    overlay_counts = Counter((x["width"], x["height"]) for x in rows if x["screen"])
    check(overlay_counts == Counter({(256, 144): 18, (416, 232): 36}), "placement counts changed")
    summary = dict(held_groups=[1, 2, 3, 5], held_files=12, affected_chapters=32, extra_control_chapters=7,
                   guarded_sources=len(contract.LEGACY_SCREEN_INPUTS), decoded=len(sources), total_layers=len(rows),
                   native_checks=len(native_checks), geometry_checked=65, parent_hosts=40, small_overlays=18,
                   full_overlays=36, screen_uses=54, opaque_screen_uses=2, unbound_add=len(absent),
                   dark_to_bright=sum(s["old_bright"] or 0 for s in sources), release_changed=False,
                   opaque_base_also_in="ac1104_008", control_frames=sum(x["matched"] for x in control),
                   scope="Primary edits only. Screen loses alpha or brightens opaque sources. Static rectangles, "
                         "captured node order and native traversal, not live visibility. A draw vector can override "
                         "array order. null_in attachment and sampler not resolved. No substitution for _add.",
                   human_approved=False, publishable=False, runtime_exact=False)
    return {"SUMMARY.json": history.json_bytes(summary), "NATIVE.csv": history.csv_bytes(native_checks),
            "PLACEMENTS.csv": history.csv_bytes(rows), "ABSENT.csv": history.csv_bytes(absent),
            "SOURCES.csv": history.csv_bytes(sources), "CONTROL.csv": history.csv_bytes(control),
            "INPUTS.json": history.json_bytes(pins)}


if __name__ == "__main__":
    ao.sec.run_cli(__doc__, OUT, audit)
