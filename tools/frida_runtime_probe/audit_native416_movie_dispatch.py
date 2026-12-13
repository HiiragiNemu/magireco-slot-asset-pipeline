"""Audit the authored movie substitution and failed-open draw paths, not live player state."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct

from . import audit_native416_challenge_transition as tr
from . import audit_native416_release_order as order
from . import build_native416_first_watch_revision as watch
from . import extract_gfdirection_z2d_resource_bindings as nodes
from .audit_final_media_history import check, sha

cz, geo = tr.cz, tr.geo
history, sc = cz.history, cz.sc
OUT = "native416_movie_dispatch_v403_20261213"
V376 = "721ADD0A92359FDCB057DAAA663AE3EA7D79E73E0EA83631F350D5E2CA6F754C"
V401 = "64C6045836EE9319003F96064295A3AC1558923C59B7336122DC6B81BB9DDACB"
V402 = "BD2257C3C18069BC86CDFF2AF31B711BD4B6169261BDECBDAD3BBFC7CC2F6BE2"


def native(binary):
    # 147 belongs to the image path. The conditional movie dispatch is 0x94.
    lookup = cz.lookup.native(binary)
    check(len(lookup) == 57, "movie lookup coverage")
    proof = tr.zero.player.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", {
        0x42A7214: ("c01400b4", "skip if no instance"),
        0x42A7220: ("f40300aa", "X20 is the Z2D instance"),
        0x42A73EC: ("160040f9", "parameter at current array index"),
        0x42A73F0: ("c83240b9", "parameter id"),
        0x42A73F4: ("1f510271", "compare id 148"),
        0x42A73F8: ("40010054", "only equal branches to resource handling at 42a7420"),
        0x42A73FC: ("1f4d0071", "otherwise 19 is opacity"),
        0x42A7404: ("1f250071", "otherwise test 9"),
        0x42A7408: ("21feff54", "other ids advance the parameter loop"),
        0x42A741C: ("ecffff17", "id 9 continues without movie dispatch"),
        0x42A742C: ("370200b4", "no resource skips to hash selection"),
        0x42A7470: ("c0a20091", "parameter hash"),
        0x42A7474: ("e1031f2a", "word zero"),
        0x42A7484: ("21008052", "word one"),
        0x42A748C: ("880240f9", "instance vtable"),
        0x42A7490: ("e203002a", "second selector word"),
        0x42A7494: ("e00314aa", "instance receiver"),
        0x42A7498: ("e103182a", "first selector word"),
        0x42A749C: ("e30317aa", "possible replacement"),
        0x42A74A0: ("088140f9", "dispatch at vptr + 0x100"),
        0x42A74A4: ("00013fd6", "indirect ReplaceMovieH"),
        0x4358BB0: ("08410091", "HardPlayer vptr = vtable + 16"),
        0x4358BB4: ("680200f9", "write vptr"),
        0x435F148: ("883740b9", "movie selector word zero"),
        0x435F150: ("41ffff54", "skip on first mismatch"),
        0x435F154: ("883b40b9", "movie selector word one"),
        0x435F15C: ("e1feff54", "skip on second mismatch"),
        0x435F18C: ("88000836", "attribute gates changed-name write"),
        0x4353628: ("b31600f9", "changed string slot at +0x28"),
        0x435E4B0: ("20008052", "failed open may still return one to caller"),
        0x4354364: ("00004039", "GetMovieState reads same byte as ChangeMovieState"),
        0x435EA7C: ("219440b9", "movie element ID, not layer display name"),
        0x435EA98: ("08098052", "per-player movie stride 72"),
        0x435EA9C: ("f702a89b", "element plus player index times stride"),
        0x435EAA0: ("e0420191", "movie state at offset 0x50"),
        0x435EAA8: ("40020034", "state zero skips primitive construction"),
        0x435EAB0: ("1f050071", "additional ready byte must be one"),
        0x435EAB4: ("e1010054", "otherwise skip"),
        0x435EACC: ("200100b4", "no primitive: skip"),
        0x435EAF0: ("20008052", "skip also returns one; not a visible frame"),
    }, {0x42A7210: "GetInstanceObject", 0x42A73E8: "NodeParameterBaseEEix",
        0x42A7424: "SingleParameterIPNS_24CGFDirectionResourceBaseEE8GetValue",
        0x42A7478: "CGFDirectionHash3Get", 0x42A7488: "CGFDirectionHash3Get",
        0x435EA94: "FindElem", 0x435EAA4: "GetMovieState", 0x435EAC8: "GetDrawMoviePrim",
        0x435EAEC: "MakeNormalPrim"},
        {0x4B8FAC8: (0x44BD9B0, "CZ2DHardPlayer"), 0x44BDAC0: (0x435F0BC, "ReplaceMovieH"),
         0x44BDC18: (0x435F0BC, "ReplaceMovieH")})
    return lookup + proof


def validate_node(node, raw, h):
    check(node["node_type"] == 20 and node["resource_index"] == -1 and node["motion_count"] == 1 and
          node["top_level_parameter_ids"] == [9, 11, 14, 16, 19, 21] and
          node["all_parameter_ids_including_compound_children"] == [9, 11, 1, 2, 14, 16, 1, 2, 19, 21, 1, 2]
          and [(p["value_type"], p["reference_flag"]) for p in node["parameters"]] ==
          [(1, 0), (4, 0), (2, 0), (4, 0), (2, 0), (4, 0)], "unreviewed movie node or parameter")
    p, k = int(node["parameter_payload_end_offset_hex"], 16), int(h["key_offset"])
    check(k == p+16 and raw[p:k] == struct.pack("<4I", 6, 0xb0102, 0, 1) and
          struct.unpack_from("<7f4B", raw, k) == (*json.loads(h["fields"]), *json.loads(h["flags"]), 0),
          "motion is not immediately after parameters")


def group_key(row):
    return tuple(row[k] for k in ("family", "event", "role", "address"))


def classify_peers(x, siblings):
    """A separately named resource is never a substitute for a failed open."""
    check(not x["identity"] and x["status"] == "NO_TABLE_NAME", "expected name miss")
    hits = [p for p in siblings if p["identity"]]
    check(hits and all(group_key(p) == group_key(x) and p["host"] == x["host"] and
                       p["element"] != x["element"] and p["source"] != x["source"] for p in hits),
          "no separate bound movie in this host")
    if not x["first"] or not x["end"]:
        return "UNRESOLVED_CLOCK", []
    peers = [p for p in hits if p["first"] == x["first"] and p["end"] == x["end"]]
    return ("SAME_SPAN" if peers else "DIFFERENT_SPAN"), [p["element"]+":"+p["identity"] for p in peers]


def scopes(root, pins):
    first, holds = geo.readback(root, pins, watch.OUT, V401, ["FIRST_WATCH.csv", "HOLDS.csv"])
    routes, = geo.readback(root, pins, order.OUT, V376, ["ROUTES.csv"])
    by_family = geo.keyed(first, "family")
    paused = {q["family"]: int(q["group"]) for q in holds}
    check(len(first) == 25 and len(holds) == 30 and set(paused.values()) == watch.HOLD and
          not set(paused).intersection(by_family) and len(routes) == 880, "playlist boundary changed")
    states = {}
    for row in routes:
        family, number = row["family"], int(row["group"])
        check((family in by_family and number == int(by_family[family]["group"]) and row["held"] == "False")
              or (family in paused and number == paused[family] and row["held"] == "True"), "group mismatch")
        deferred = {p.split(":")[0] for p in row["deferred"].split("|") if p}
        names = row["events"].split(">")
        check(deferred.issubset(names), "foreign deferred event")
        for e in names:
            boundary = ("HELD" if family in paused else "DEFERRED" if e in deferred else "FIRST_WATCH_SCOPE")
            check(states.setdefault((family, e), (number, boundary)) == (number, boundary), "mixed scope")
    for f in ("ac0908", "ac1101", "ac7210", "ac0005"):
        q = by_family[f]
        evidence = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
        entry, = [x for x in evidence["media"] if x["edition"] == q["edition"]]
        check(evidence["family"] == f and entry["sha256"] == q["sha256"] and
              entry["path"] == q["source_file"] and q["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and Path(q["review_file"]).samefile(q["source_file"]), "review evidence mismatch")
        history.link(pins, Path(q["source_file"]), q["sha256"])
    return states


def resources(raw, header, layers):
    table, = sc.mv.parse_pubroot_movie_resource_tables(raw, z2d_version=header["version"])
    refs = geo.keyed(table["resources"], "movie_element_id")
    check(len(layers) == len(refs) and {y["movie_element_id"] for y in layers} == set(refs),
          "movie layer and resource mismatch")
    for z in layers:
        ref = refs[z["movie_element_id"]]
        check(ref["movie_flag"] == 0 and ref["time_remap_frame"] == 0x7ffffff and
              ref["movie_name"] == z["movie_media_reference"] and
              all(ref[field] == z[field] for field in ("start_frame", "end_frame_inclusive")),
              "non-default resource or media name")


def audit(root):
    pins = {}
    cuts, hosts, layers = geo.readback(root, pins, sc.OUT, cz.V320, ["CUTS.csv", "HOSTS.csv", "LAYERS.csv"])
    known, = geo.readback(root, pins, cz.lookup.OUT, cz.V353, ["MISSING_NAMES.csv"])
    limits, = geo.readback(root, pins, tr.OUT, V402, ["MISSES.csv"])
    universe, = geo.readback(root, pins, "native416_review_coverage_v342_20261213", cz.V342, ["FAMILIES.csv"])
    scope = scopes(root, pins)
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, geo.duo.abi.GAME)
    proof = native(binary)
    packed, blend, stems = geo.archives(root, pins, binary)
    catalog = geo.keyed(geo.pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                                    "ALL_COMPILED_CRI_MEDIA_PROBES.csv", sc.CATALOG), "official_name")
    names, _ = cz.sb.media.extract_filename_table(binary)
    check(len(names) == len(catalog) == 7801 and all(int(catalog[n]["global_index"]) == i
          for i, n in enumerate(names)), "compiled media table")
    movie_hosts = {group_key(x)+(x["host"],): x for x in hosts if int(x["layers"])}
    sites = defaultdict(list)
    for x in layers:
        sites[group_key(x)+(x["host"],)].append(x)
    check(len(movie_hosts) == sum(bool(int(h["layers"])) for h in hosts) == 8466 and
          len(cuts) == 4645 and len(layers) == 18272 and sites.keys() == movie_hosts.keys(), "host population")
    rows, rejected, cache, checked, physical = [], [], {}, set(), set()
    gdb = packed["gdb"]
    for cut in cuts:
        a = int(cut["address"], 16)
        raw = gdb[a:a+8+struct.unpack_from("<I", gdb, a+4)[0]]
        check(sha(raw) == cut["sha256"], "cut drift")
        for name, data, children, hd, digest, _, key, status, special in sc.site_rows(
                raw, stems, packed["z2d"], packed["z2d_add"], blend, cache):
            if not children:
                continue
            loc = group_key(cut)+(name,)
            h = movie_hosts.pop(loc)
            siblings = sites.pop(loc)
            check(h["sha256"] == digest and len(children) == len(siblings) == int(h["layers"]) and
                  h["status"] == status and int(h["key_offset"]) == key["offset"] and special == h["non_movie"]
                  and int(h["start"]) == int(cut["cut_offset"])+key["fields"][0], "changed host")
            z = nodes.parse_node(raw, name+".z2d", allow_keyed_float=True)
            validate_node(z, raw, h)
            if name not in checked:
                resources(data, hd, children)
                checked.add(name)
            physical.add((a, z["offset_hex"]))
            found = geo.keyed(siblings, "element")
            for y in children:
                x = found.pop(y["movie_element_id_hex"])
                span = ("", "")
                if status == "STRUCTURAL_KEY":
                    span = tuple(str(int(h["start"])+i) for i in (y["start_frame"], y["end_frame_inclusive"]+1))
                check(x["source"]+".dgm" == y["movie_media_reference"] and
                      x["authored"]+".dgm" == y["authored_layer_reference"] and
                      (x["first"], x["end"]) == span and int(x["blend"]) == y["authored_blend_enum"] and
                      float(x["opacity"]) == y["opacity"], "layer changed")
                if cz.lookup.classify(x, catalog) == "TABLE_HIT_ONLY":
                    continue
                kind, peers = classify_peers(x, siblings)
                number, boundary = scope.get((x["family"], x["event"]), ("", "OTHER_INVENTORY"))
                rejected.append(dict(**x, group=number, scope=boundary, node=z["offset_hex"], peer_scope=kind,
                                     same_span="|".join(peers), default_no_primitive=True,
                                     runtime_remap="UNOBSERVED", substitute=False))
            check(not found, "unaccounted layer")
            rows.append(dict(family=h["family"], event=h["event"], role=h["role"], address=h["address"], host=name,
                             offset=z["offset_hex"], param_ids="|".join(map(str, z["top_level_parameter_ids"])),
                             direct_148=False, layers=len(children), missing=sum(not x["identity"] for x in siblings)))
    check(not movie_hosts and not sites and len(checked) == 2015 and len(physical) == 7991, "incomplete census")
    def site(q):
        return q["event"], q["address"], q["host"], q["element"], q["source"]
    check(len({site(x) for x in rejected}) == len(rejected) == len(known) == 1547 and
          {site(x) for x in rejected} == {site(x) for x in known}, "prior misses disagree")
    check(sorted((x["event"], x["host"], x["element"], x["source"]) for x in cz.narrow(rejected)) ==
          sorted((x["event"], x["host"], x["element"], x["movie"]) for x in limits), "challenge misses disagree")
    review = [x for x in rejected if x["scope"] == "FIRST_WATCH_SCOPE"]
    stat = Counter(x["scope"] for x in rejected)
    check(Counter(x["group"] for x in review) == {4: 2, 6: 10, 33: 5} and
          stat == {"FIRST_WATCH_SCOPE": 17, "DEFERRED": 7, "HELD": 50, "OTHER_INVENTORY": 1473} and
          all(x["group"] == 8 for x in rejected if x["scope"] == "DEFERRED"), "different review exposure")
    summary = dict(native_checks=len(proof), cuts=len(cuts), hosts=len(rows), physical_nodes=len(physical),
                   unique_movie_hosts=len(checked), resources=sum(len(cache[k][3]) for k in checked),
                   observed_families=len({h["family"] for h in rows}),
                   no_movie_host=sorted({x["family"] for x in universe}-{h["family"] for h in rows}),
                   layers=len(layers), substitutions_148=0, default_miss_sites=len(rejected),
                   missing_names=len({x["source"] for x in rejected}), mixed_hosts=sum(bool(h["missing"]) for h in rows),
                   peers=dict(Counter(x["peer_scope"] for x in rejected)), scopes=dict(stat),
                   challenge_misses=len(limits), first_watch_groups=sorted({x["group"] for x in review}),
                   hardplayer_remap_observed=False, runtime_display_verified=False, media_changes=0,
                   review_changes=0, approved=False)
    return cz.br.speech.previous.policy.outputs(summary, pins, NATIVE=proof, HOSTS=rows,
                                              MISSES=rejected, FIRST_WATCH=review)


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
