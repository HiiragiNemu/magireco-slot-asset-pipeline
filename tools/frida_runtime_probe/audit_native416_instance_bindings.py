"""Audit named Type20 instances that literal '.z2d\\0' scans miss. Never strip arbitrary suffixes."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import struct

from . import audit_native416_pending_sound_clocks as prior
from . import audit_native416_archive_index as index
from . import audit_slot_native_resolution as hd
from .audit_final_media_history import check, sha

geo, base, history = prior.geo, prior.base, prior.history
OUT = "native416_instance_bindings_v446_20261215"
V445 = "B0562C20429E07EBEE1E5232A5F167D3747352621FB0214CE201939D9F03E1BE"
V125 = "9A20FB1398A3700F097D1B42115429726CA8E4BE5DE4B916FA8DE36A8D4C0177"
COUNTS = dict(ac0904=35, ac1104=1, ac1201=1, ac2102=2, ac5001=1, ac5401=2, ac7211=20)
PATTERN = re.compile(rb"\.z2d([^\0]+)\0")


def instances(data):
    for match in PATTERN.finditer(data):
        end = match.end()
        found = [k for k in range(max(end-256, 4), match.start()) if
                 data[k] == end-k-1 and data[k-4:k] == struct.pack("<I", 20)]
        check(len(found) == 1 and match[1] in (b"_copy", b"1", b"Set"), "not a typed instance")
        k, = found
        check(b"\0" not in data[k+1:end-1], "embedded NUL in label")
        yield k-4, data[k+1:end-1].decode("ascii"), match[1].decode("ascii")


def declared(group, record):
    start = record["offset"]
    buf = group[start:start+record["total_size"]]
    check(sha(buf) == record["sha256"] and buf[:4] == b"GDB\x01", "different Type1")
    # Only accept a contiguous typed prefix. Arbitrary Set/dynamic records are not table members.
    names, pos = [], 8
    for name, k, _ in base.sc.z2d_sites(buf, motion=False):
        check(k == pos+18 and buf[k-2] == 11 and buf[k-1] == len(name)+5, "discontinuous Type1")
        stop = (k+len(name)+8) & ~3
        n = buf[stop]
        check(buf[stop+1:stop+1+n] in (b"2D\0", b"cap\0"), "unexpected Type1 resource")
        pos = (stop+n+4) & ~3
        names.append(name)
    return names, buf[pos:]


def resolve(name, suffix, slot, refs, resources, table, extra):
    check(slot in refs and name.endswith(".z2d"+suffix), "undeclared instance slot")
    if suffix == "Set":
        check(name == "ac7211_sub_taiki_wht.z2dSet" and slot == len(table) == 44 and
              slot not in resources and extra[16] == len(name)+1 and extra[17:18+len(name)] == name.encode()+b"\0",
              "different dynamic binding")
        return None
    check(slot in resources and 0 <= slot < len(table) and suffix in {"1", "_copy"} and
          name == table[slot]+".z2d"+suffix, "suffix alone is not a resource")
    return table[slot]


def indices(data, cut):
    r = base.proj.nodes.Reader(data, 16)
    n = int(cut["cut_frames"])
    check((r.i32(), r.i32(), r.i32(), r.string255()) == (n, 0, n-1, cut["event"]), "parent frame mismatch")
    def vector():
        count = r.i32()
        check(0 < count <= 32, "bad ID array")
        values = [r.i32() for _ in range(count)]
        check(len(set(values)) == count, "ambiguous slot")
        return set(values)
    refs, resources = vector(), vector()
    check(resources <= refs, "unlisted resource")
    return refs, resources


def binding(data, cut, item, table, extra):
    offset, name, suffix = item
    node = base.proj.nodes.parse_node(data, name, allow_keyed_float=True)
    k = int(node["parameter_payload_end_offset_hex"], 16)+16
    fields = struct.unpack_from("<7f", data, k)
    flags = list(data[k+28:k+31])
    slot, = struct.unpack_from("<i", data, k+32)
    check(int(node["offset_hex"], 16) == offset and node["secondary_index"] == -1 and
          node["node_hash"] == [0, 0] and not node["secondary_name"] and node["node_flags"][:2] == [0, 1] and
          all(z.is_integer() for z in fields) and fields[-1] == -1 and fields[:2] == fields[4:6] and
          0 <= fields[0] <= fields[1] and flags in ([0, 2, 0], [0, 3, 1]), "unknown instance transform")
    base.proj.dispatch.validate_node(node, data, dict(key_offset=k, fields=json.dumps(fields), flags=json.dumps(flags)))
    host = resolve(name, suffix, slot, *indices(data, cut), table, extra)
    return dict(family=cut["family"], event=cut["event"], address=cut["address"], cut_sha256=cut["sha256"],
                cut_frames=cut["cut_frames"], instance=name, node_offset=offset, slot=slot, host=host or "",
                binding="RESOURCE_SLOT" if host else "HOLD_DYNAMIC_SET", node_flags=json.dumps(node["node_flags"]),
                key_offset=k, fields=json.dumps(list(map(int, fields))), flags=json.dumps(flags),
                start=int(fields[0]), end_exclusive=int(fields[1])+1, render_allowed=False)


def expand(site, packed, states, name_to_id, catalog, callbacks):
    host = site["host"]
    site.update(z2d_id="", z2d_sha256="", source_frames="", loop="", request="", movie_layers="")
    if not host:
        return []
    i = name_to_id[host]
    a, b = struct.unpack_from("<II", packed["z2d_add"], 4*i)
    check(0 <= a < b <= len(packed["z2d"]), "Z2D bounds")
    raw = packed["z2d"][a:b]
    header = base.sc.mv.parse_z2d_header(raw)
    check(header["filename"] == host+".z2d" and header["frame_rate"] == 30 and header["scene_start_frame"] == 0,
          "different child")
    layers, special = base.sc.movie_layers(raw, states, header, sha(raw))
    check(not special, "unreviewed non-movie layer")
    calls = callbacks.get(host, [])
    if calls:
        cb, = calls
        check((site["event"], site["start"], site["end_exclusive"]) == ("ac1104_017", 302, 319) and
              (cb["function_name"], cb["sound_request_id"], cb["exec_frame"]) == ("reqSound", "2677", "0")
              and (i, a, b-a) == tuple(int(cb[k]) for k in ("z2d_index", "z2d_offset", "z2d_size")),
              "unexpected additional audio")
        site.update(request=cb["sound_request_id"])
    site.update(z2d_id=i, z2d_sha256=sha(raw), source_frames=header["scene_frame_count"],
                loop=header["scene_loop_frame"], movie_layers=len(layers))
    out = []
    for pic in layers:
        movie = pic["movie_media_reference"].removesuffix(".dgm")
        src = catalog.get(movie)
        out.append(dict(family=site["family"], event=site["event"], host=host, slot=site["slot"],
                        element=pic["movie_element_id_hex"], authored=pic["authored_layer_reference"],
                        name=movie, start_local=pic["start_frame"], end_local_exclusive=pic["end_frame_inclusive"]+1,
                        identity=src["package"]+":"+src["package_index"] if src else "",
                        width=src["width"] if src else "", height=src["height"] if src else "",
                        renderer=pic["effective_renderer_state"], render_allowed=False))
    return out


def build(root):
    pins = {}
    roster, = geo.readback(root, pins, prior.delivery.OUT, prior.V444, ["FAMILY_SCOPE.csv"])
    scope = geo.keyed(roster, "family")
    direct, = geo.readback(root, pins, prior.OUT, V445, ["PRIMARY_EXCEPTIONS.csv"])
    check(any(x["event"] == "ac7211_018" and x["request"] == "3284" and x["timing"] == "MISSING_PARENT"
              for x in direct), "changed blocker")
    cuts, hosts, layers = geo.readback(root, pins, base.sc.OUT, base.action.cz.V320,
                                       ["CUTS.csv", "HOSTS.csv", "LAYERS.csv"])
    groups, main = geo.readback(root, pins, "native416_archive_index_v345_20261213", prior.V345,
                                ["GROUPS.csv", "MAIN.csv"])
    group_map = geo.keyed(groups, "family")
    archive = prior.unique([x for x in main if x["family"] in scope], "family", "label", "byte_position")
    db = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", base.sc.DIRECT)
    cb = db["inputs"]["callbacks"]
    callbacks = defaultdict(list)
    for x in geo.pinned(pins, Path(cb["path"]), cb["sha256"]):
        callbacks[x["z2d_name"]].append(x)
    known = geo.pinned(pins, root/"ac1104_event_audio_authority_v125_20260824/AC1104_EVENT_AUDIO_ROWS.csv", V125)
    control, = [x for x in known if x["event"] == "ac1104_017" and x["request_id"] == "2677"]
    check(control["start_frame"] == "302" and control["timing_evidence"].startswith("runtime_parent_scene"),
          "missing runtime control")
    binary, _ = geo.native(root, pins)
    packed, states, names = geo.archives(root, pins, binary)
    catalog = geo.keyed(geo.pinned(pins, root/hd.CAT, base.sc.CATALOG), "official_name")
    prior_hosts = {(x["event"], x["address"], x["host"]) for x in hosts}
    records, pics, cache = [], [], {}
    n = Counter()
    for cut in cuts:
        f = cut["family"]
        p = int(cut["address"], 16)
        data = packed["gdb"][p:p+8+struct.unpack_from("<I", packed["gdb"], p+4)[0]]
        check(data[:4] == b"GDB\x03" and sha(data) == cut["sha256"] ==
              archive[f, cut["event"], cut["address"]]["cut_sha256"], "parent record drift")
        n[f] += 1
        for item in instances(data):
            check(cut["role"] == "primary" and cut["cut_offset"] == "0" and cut["scene"] == cut["event"] and
                  not scope[f]["status"].startswith("FIRST_WATCH"), "additional impact on review files")
            if f not in cache:
                g = group_map[f]
                group = packed["gdb"][int(g["first"]):int(g["end"])]
                check(sha(group) == g["sha256"], "archive drift")
                t, = [x for x in index.gd.parse_group_chunk(group)["records"] if x["record_type"] == 1]
                cache[f] = declared(group, t)
            site = binding(data, cut, item, *cache[f])
            check((site["event"], site["address"], site["host"]) not in prior_hosts, "duplicate prior host")
            pics.extend(expand(site, packed, states, names, catalog, callbacks))
            records.append(site)
    check(len(cuts) == 4645 and set(scope)-set(n) == {"ac7109", "ac7111"} and
          Counter(x["family"] for x in records) == COUNTS and len(pics) == 200 and
          [x["request"] for x in records if x["request"]] == ["2677"], "inventory drift")
    lp, = [x for x in pics if x["family"] == "ac5001"]
    check(lp["event"] == "ac5001_007" and lp["identity"] == "patch:53" and
          len({x["event"] for x in layers+pics if x["family"] == "ac5001" and x["identity"] == "patch:53"}) == 36,
          "missing shared loop")
    by_type = Counter(x["binding"] for x in records)
    check(by_type == dict(RESOURCE_SLOT=42, HOLD_DYNAMIC_SET=20), "unexpected resource count")
    summary = dict(examined_cuts=len(cuts), examined_families=len(n), by_family=COUNTS, binding=by_type,
                   review_cuts=sum(k for f, k in n.items() if scope[f]["status"].startswith("FIRST_WATCH")),
                   review_with_no_direct_cut=["ac7109"], unclassified_with_no_direct_cut=["ac7111"],
                   review_label_hits=0, matched_event_count=len({x["event"] for x in records}),
                   layers=len(pics), missing_name=sum(not x["identity"] for x in pics),
                   renderer=Counter(str(x["renderer"]) for x in pics), existing_runtime_control="ac1104_017:2677@302",
                   note="Only typed suffix occurrences inside the native416 cut roster. Not an all-alias or playback proof.",
                   new_audio_starts=0, render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(summary, pins, INSTANCES=records, ADDITIONAL_LAYER_REFERENCES=pics,
                               COVERAGE=[dict(family=f, status=row["status"], examined=n[f],
                                              typed_suffix_hits=COUNTS.get(f, 0)) for f, row in scope.items()])


def run(root, mode):
    docs = build(root)
    prior.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
