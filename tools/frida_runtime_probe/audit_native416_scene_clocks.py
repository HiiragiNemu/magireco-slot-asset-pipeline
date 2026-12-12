"""Join DirInfo to *both* named scenes. This is a source audit, not a play list.

Times in LAYERS are the authored first pass before any runtime stop, control,
loop, draw, remapping or alpha decision. An instance reference is not playback.
Never use this census as a command to concatenate clips or sum extra effects.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

from . import audit_native416_parent_callbacks as cb
from . import extract_z2d_movie_layer_blend_authority as mv
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_shared_endings import pinned
from .native416_resource_names import z2d_sites

OUT = "native416_scene_clocks_v320_20261213"
COVER = "native416_review_coverage_v318_20261213"
BASE = "2F80353574424CB283FC1D1D40128FAC6CE5FF55F971DC4BA97EC9BEC9C0871E"
DIRECT = "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985"
CATALOG = "BAE8822BA3B4E9D3B7214FAF1C21E2403CB9FAE32F3644B26FC3DB251084C37E"
BINDINGS = "C37FEE7A9A5A0C4ED227CC1283BAAD194DF4F42BCAA66119D848426707E2A4A9"
# The displacement depends on earlier animation channels. Match the complete
# aligned channel footer, never a plausible time or a zero typed as a key.
DELTA = (0, 4, 8, 12, 16, 20, 24, 28, 32, 44)
FOOTER = (4, 0x40015, 0, 2, 5, 0x20001, 0, 0, 0, 0, 5, 0x20002, 0, 0, 0)
BLANK_SITE = "AD16DC459EF7D68B1623578DA30568005CDAA1778A3CB21AC5159C885168E2CF"
SHORT_KEY = "33123C43A7E0C9499CBE2B85AC81F40DF816480AFD2B79FA80A23257893CD19D"


def motion(blob, start, boundary, header, digest):
    name = header["filename"].encode("ascii")+b"\0"
    check(5 <= start < start+len(name) <= boundary <= len(blob)
          and blob[start-5:start] == struct.pack("<IB", 20, len(name))
          and blob[start:start+len(name)] == name, "not a Type20 site")
    base = ((start+len(name)+3) & ~3)+320
    hits = []
    for delta in DELTA:
        p = base + delta
        if p+4 > boundary:
            continue
        tags = struct.unpack_from("<19I", blob, p-76)
        if tags[:15] == FOOTER and tags[15] in (0, 0xc35d0000, 0xc28e0000) and tags[16:] == (6, 0xb0102, 0):
            hits.append(p)
    check(len(hits) == 1, "unknown or ambiguous animation channel layout")
    p, = hits
    n, = struct.unpack_from("<I", blob, p)
    if not n:
        return p-base, None, "NO_KEY"
    check(n == 1 and p+36 <= boundary and blob[p+35] == 0, "multiple or truncated animation keys")
    fields = struct.unpack_from("<7f", blob, p+4)
    check(all(x.is_integer() for x in fields), "non-integral motion")
    a, b, c, d, e, f, mode = values = list(map(int, fields))
    check(a == c == e and 0 <= a <= f <= min(b, d) and mode in (-1, 0), "inconsistent motion channels")
    key = dict(offset=p+4, fields=values, flags=list(blob[p+32:p+35]))
    if d-c+1 != header["scene_frame_count"]:
        check(digest == SHORT_KEY and (d-c+1, header["scene_frame_count"]) == (60, 64), "new span mismatch")
        return p-base, key, "HOLD_SPAN_MISMATCH"
    return p-base, key, "STRUCTURAL_KEY"


def movie_layers(data, states, header, digest):
    if b".dgm" not in data:
        return [], ""
    if digest != BLANK_SITE:
        layers, tables = mv.resolve_movie_layer_resources(data, blend_state_table=states)
    else:
        # This exact 0x30... record is not a MovieLayer (0x50...). Preserve
        # the reference for audit without fabricating a missing fifth movie.
        sites = [(m[1].decode("ascii"), m.start()) for m in re.finditer(rb"\[([^\]\x00]+\.dgm)\]\x00", data)]
        check(len(sites) == 5 and sites[-1] == ("ac0904_blank.dgm", 500)
              and struct.unpack_from("<I", data, 492)[0] == 0x30000000, "unrecognized non-movie tag")
        tables = mv.parse_pubroot_movie_resource_tables(data, z2d_version=header["version"])
        layers = [mv.parse_movie_layer(data, name, states, string_offset=pos) for name, pos in sites[:-1]]
        for (name, _), layer in zip(sites[:-1], layers, strict=True):
            layer["authored_layer_reference"] = name
    resources = [z for table in tables for z in table["resources"]]
    by_id = {z["movie_element_id"]: z["movie_name"] for z in resources}
    check(len(by_id) == len(resources) and layers, "ambiguous PubRoot resource")
    for layer in layers:
        check(layer["movie_element_id"] in by_id and 0 <= layer["start_frame"] <= layer["end_frame_inclusive"]
              < header["scene_frame_count"], "invalid layer binding")
        name = by_id[layer["movie_element_id"]]
        check(name.endswith(".dgm") and name == layer.get("movie_media_reference", name), "media ID mismatch")
        layer["movie_media_reference"] = name
    return layers, "ac0904_blank.dgm:NON_MOVIE_TAG_6" if digest == BLANK_SITE else ""


def routed_events(routes, table, families):
    by_key = cb.base.keyed(table, "event_key")
    events, locations, codes = {}, set(), {}
    for r in routes:
        f, name, key = r["base_name"], r["scene_name"], r["code_ascii_le"]
        if f not in families:
            continue
        row = by_key[key]
        site = (int(r["kind"]), int(r["row_index"]), int(r["selector_raw"]))
        check(site not in locations and r["route_status"] == "ok"
              and int(r["code_hex"], 16).to_bytes(8, "little") == key.encode("ascii")
              and row["root"] == f and row["primary_animation"] == name, "event binding")
        locations.add(site)
        check(codes.setdefault(key, name) == name, "event reused under another name")
        scenes = row["main_animations"].split(";")
        check(name in scenes and 1 <= len(scenes) == int(row["main_animation_count"]) <= 2
              and all(scenes) and len(scenes) == len(set(scenes)), "unsupported scene assignment")
        control = json.loads(row["control_commands"])
        check(len(control) <= 1 and all(t["strings"][1] == "LockFrame" for t in control), "unexpected control")
        # Index in this CSV is not a universal offset from EventInfo. Bind by code.
        item = dict(family=f, event=name, key=key, info=int(r["event_info_index"]), kind=site[0],
                    code=r["code_hex"], primary_index=scenes.index(name),
                    secondary=next((s for s in scenes if s != name), ""),
                    control=control[0]["strings"][2] if control else "", overlays=row["overlays"],
                    routes=[])
        prior = events.setdefault(name, item)
        check({**prior, "routes": []} == item, "event identity changed between rows")
        prior["routes"].append(f"{site[1]}:{site[2]}")
    for item in events.values():
        item["routes"] = "|".join(item["routes"])
    return events


def site_rows(blob, stems, zd, zi, states, cache):
    sites = list(z2d_sites(blob, motion=True))
    for j, (host, pos, _) in enumerate(sites):
        if host not in cache:
            idx = stems[host]
            a, b = struct.unpack_from("<II", zi, 4*idx)
            check(0 <= a < b <= len(zd), "Z2D bounds")
            raw = zd[a:b]
            header = mv.parse_z2d_header(raw)
            check(header["filename"] == host+".z2d" and header["scene_start_frame"] == 0
                  and header["frame_rate"] == 30, "host or frame rate differs")
            digest = sha(raw)
            layers, special = movie_layers(raw, states, header, digest)
            cache[host] = (header, digest, raw, layers, special)
        header, digest, raw, layers, special = cache[host]
        end = sites[j+1][1]-5 if j+1 < len(sites) else len(blob)
        delta, key, status = motion(blob, pos, end, header, digest)
        yield host, raw, layers, header, digest, delta, key, status, special


def cut_groups(names, starts, gb, events, families, aux, *, archive_indices):
    pending = set(events)
    for i, family in enumerate(names):
        if family not in families:
            continue
        physical = archive_indices[family]
        start, end = starts[physical:physical+2]
        chunk = gb[start:end]
        records = cb.gd.parse_group_chunk(chunk)["records"]
        cuts = {r["type3_ordinal"]: r for r in records if r["record_type"] == 3}
        scenes = {r["name"]: r for r in records if r["record_type"] == 2}
        refs = defaultdict(list)
        for sn, row in scenes.items():
            for link in row["scene_references"]:
                refs[link["type3_ordinal"]].append(sn)
        roles = defaultdict(set)
        for name in sorted(set(scenes) & pending):
            event = events[name]
            check(event["family"] == family and i == event["kind"], "group drift")
            pending.remove(name)
            for role, scene in (("primary", name), ("secondary", event["secondary"])):
                if not scene:
                    continue
                presentation = scenes[scene]
                link, = presentation["scene_references"]
                ordinal = link["type3_ordinal"]
                cut = cuts[ordinal]
                shift = link["instance_offset_frames"]
                check(cut["scene_start_frame"] == 0 and link["target_name"] == cut["name"]
                      and presentation["presentation_frame_count"] == shift + cut["frame_count"]
                      and (role != "primary" or (cut["name"] == name and shift == 0)), "complex cut")
                offset = cut["offset"]
                blob = chunk[offset:offset+cut["total_size"]]
                check(sha(blob) == cut["sha256"], "cut digest")
                roles[ordinal].add(role)
                yield event, role, scene, shift, cut, start+offset, blob
        for n, c in cuts.items():
            if "primary" not in roles[n]:
                aux.append(dict(family=family, cut=c["name"], scenes="|".join(refs[n]), sha256=c["sha256"],
                                address=hex(start+c["offset"]),
                                status="SECONDARY" if roles[n] else "OTHER_REFERENCE" if refs[n] else "NO_TYPE2_LINK"))
    check(not pending, "missing Type2 scenes")


def audit(root):
    pins, cache, aux = {}, {}, []
    coverage = root/COVER
    refs = pinned(pins, coverage/"SUMMARY.json", BASE)["inputs"]
    states = {x["family"]: x["state"] for x in pinned(pins, coverage/"FAMILIES.csv",
              "D68DC280A8F5B63505905B1DF11DDEF1A31691C5727B872FA41807D8EB71779F")}
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", DIRECT)
    def bound(ref):
        return pinned(pins, Path(ref["path"]), ref["sha256"])
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    build, blend, _ = mv.validate_exact_binary(binary)
    names = cb.gd.read_scene_group_names(binary)
    zn = cb.z2.read_native_relative_name_table(binary, cb.z2.NAME_TABLE_OFFSET, cb.z2.NAME_COUNT)
    stems = {v: i for i, v in enumerate(zn)}
    check(len(zn) == len(stems) == 12083 and len(names) == 290, "wrong tables")
    with ZipFile(direct["apk"]) as p:
        data = {n: p.read("assets/"+n+".bin") for n in direct["members"]}
    check({n: sha(b) for n, b in data.items()} == direct["members"], "pack mismatch")
    starts = struct.unpack("<292I", data["gdb_add"])
    events = routed_events(bound(refs["routes"]), bound(refs["events"]), states)
    catalog = cb.base.keyed(pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                                  "ALL_COMPILED_CRI_MEDIA_PROBES.csv", CATALOG), "official_name")
    raw416 = cb.base.keyed(pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv",
                                 BINDINGS), "name")
    check(len(events) == 3966 and len(states) == 116 and len(catalog) == 7801 and len(raw416) == 3040, "scope")
    known = {(x["event"], x["host"]): x for x in direct["callbacks"]}
    check(len(known) == len(direct["callbacks"]), "duplicate primary callback binding")
    calls = defaultdict(list)
    for x in bound(direct["inputs"]["callbacks"]):
        calls[x["z2d_name"]].append(x)
    requests = cb.base.keyed(bound(refs["requests"]), "request_id")
    all_hosts, pictures, extra, cuts, sources = [], [], [], [], {}
    indices = cb.gd.archive_indices(names, cb.gd.read_gdb_archive_names(binary), starts, data["gdb"])
    for event, role, scene, shift, cut, address, blob in cut_groups(
            names, starts, data["gdb"], events, states, aux, archive_indices=indices):
        k = event["event"]
        loc = dict(family=event["family"], event=k, role=role, scene=scene, cut=cut["name"],
                   cut_offset=shift, cut_frames=cut["frame_count"], address=hex(address))
        cuts.append(dict(**loc, sha256=cut["sha256"]))
        for host, raw, layers, hd, digest, delta, key, status, special in site_rows(
                blob, stems, data["z2d"], data["z2d_add"], blend, cache):
            t = shift+key["fields"][0] if key else None
            n = raw.count(b"\x08reqSound\0")
            site = dict(**loc, host=host)
            all_hosts.append(dict(**site, sha256=digest, status=status, start=t, layout_delta=delta,
                                  key_offset=key["offset"] if key else "", fields=key["fields"] if key else "",
                                  flags=key["flags"] if key else "", frames=hd["scene_frame_count"],
                                  loop=hd["scene_loop_frame"], layers=len(layers), calls=n, non_movie=special))
            for y in layers:
                name = y["movie_media_reference"][:-4]
                record = catalog.get(name)
                w = int(record["width"]) if record else 0
                h = int(record["height"]) if record else 0
                if (w, h) == (416, 232):
                    check(raw416[name]["global_index"] == record["global_index"], "wrong CRI identity")
                pictures.append(dict(**site, source=name, authored=y["authored_layer_reference"][:-4],
                                     element=y["movie_element_id_hex"], width=w, height=h,
                                     identity=(record["package"]+":"+record["package_index"]) if record else "",
                                     source_frames=int(record["frame_count"]) if record else "",
                                     layout_frames=y["frame_count"], status=status if record else "NO_TABLE_NAME",
                                     first=t+y["start_frame"] if status == "STRUCTURAL_KEY" else "",
                                     end=t+y["end_frame_inclusive"]+1 if status == "STRUCTURAL_KEY" else "",
                                     blend=y["authored_blend_enum"], opacity=y["opacity"], xy=y["position"]))
            if not n:
                continue
            check(n == len(calls[host]) and sorted(int(q["callback_index"]) for q in calls[host]) == list(range(n)),
                  "callback count")
            for q in calls[host]:
                req = str(cb.base.callback_id(raw, q))
                if role == "primary":
                    item = known.pop((k, host))
                    check(item["motion"] == key and item["request"] == req and item["type3_address"] == hex(address)
                          and item["type3_sha256"] == cut["sha256"], "primary v288 drift")
                    continue
                check(status == "STRUCTURAL_KEY" and q["ogg_name"] == Path(q["ogg_name"]).name
                      and int(q["z2d_index"]) == stems[host], "secondary clock")
                request = requests[req]
                sid = int(q["sound_resource_id"])
                check(q["sound_code_name"] == request["code_name"] and q["smz_media"] == request["first_smz_media"]
                      and q["sound_duration_ms"] == request["duration_ms_u32"]
                      and int(request["code_name"].split("_")[0]) == sid
                      and q["ogg_name"].startswith(f"snd_{sid:05d}_"), "secondary sound ID")
                if req not in sources:
                    path = root.parent/"magireco_bili_fulltest_20260603/audio_assets/audio/ogg_raw"/q["ogg_name"]
                    samples = cb.base.ogg_samples(path.read_bytes())
                    check(abs(samples-int(q["sound_duration_ms"])*48) <= 48, "secondary sample count")
                    sources[req] = dict(path=str(path), sha256=history.link(pins, path), sound_id=sid,
                                        samples=samples, code=q["sound_code_name"])
                check(sources[req]["sound_id"] == sid and Path(sources[req]["path"]).name == q["ogg_name"],
                      "conflicting request")
                extra.append(dict(**site, slot=q["callback_index"], request=req, sound_id=sid, frame=t,
                                  sample=t*1600, family_state=states[event["family"]]))
    check(not known and len(cuts) == 4645 and len(aux) == 1096, "incomplete joins")
    _, buses = cb.read_sound_divide_values(binary, {x["sound_id"] for x in sources.values()})
    for x in [*sources.values(), *extra]:
        x["bus"] = cb.VOLUME_BUS[buses[x["sound_id"]]]
    old_sites = {(x["event"], x["address"], x["host"]) for x in direct["non_direct"]}
    for x in extra:
        x["in_v288_non_direct"] = (x["cut"], x["address"], x["host"]) in old_sites
    for row in events.values():
        row["family_state"] = states[row["family"]]
    used = defaultdict(set)
    for x in pictures:
        if x["identity"]:
            used[x["source"]].add(x["role"])
    owners = Counter(x["owner"] for x in raw416.values())
    coverage_rows = [dict(name=k, owner=v["owner"], identity=v["identity"], raw_sha256=v["raw_sha256"],
                          bound_in="|".join(sorted(used[k])) or "NO_ROUTED_LAYER",
                          prior_disposition=v["disposition"]) for k, v in raw416.items()]
    by_family = []
    for f, state in sorted(states.items()):
        hosts = [x for x in all_hosts if x["family"] == f]
        titles = [x for x in events.values() if x["family"] == f]
        movies = [x for x in pictures if x["family"] == f]
        by_family.append(dict(family=f, review=state, event_count=len(titles), named_secondary=sum(bool(x["secondary"])
                              for x in titles), lockframe=sum(bool(x["control"]) for x in titles),
                              static_416_sources=owners[f], primary_host_sites=sum(x["role"]=="primary" for x in hosts),
                              held_sites=sum(x["status"]!="STRUCTURAL_KEY" for x in hosts),
                              movie_layers=len(movies), no_table=sum(not x["identity"] for x in movies),
                              primary_calls=sum(x["calls"] for x in hosts if x["role"]=="primary"),
                              secondary_calls=sum(x["calls"] for x in hosts if x["role"]=="secondary"),
                              render_permission=False))
    stats = dict(build=build, families=len(by_family), events=len(events), secondary=len(cuts)-len(events),
                 aux_cut_states=dict(Counter(x["status"] for x in aux)), sites=len(all_hosts), distinct_z2d=len(cache),
                 layouts=dict(Counter(x["layout_delta"] for x in all_hosts)),
                 status=dict(Counter(x["status"] for x in all_hosts)), movies=len(pictures),
                 no_table=sum(not x["identity"] for x in pictures), sources416=dict(Counter(x["bound_in"]
                 for x in coverage_rows)), primary_calls=len(direct["callbacks"]), secondary_calls=len(extra),
                 secondary_buses=dict(Counter(x["bus"] for x in extra)), secondary_requests=len(sources),
                 secondary_families=len(set(x["family"] for x in extra)),
                 primary_second=sum(x["primary_index"] for x in events.values()),
                 current_sites=sum(x["family_state"]=="HUMAN_PLAYBACK_REQUIRED" for x in extra),
                 locks=sum(bool(x["control"]) for x in events.values()), overlays=sum(bool(x["overlays"])
                 for x in events.values()), render_permission=False, approval=False,
                 scope="First structural pass only. Overlay controls, slot collisions, actual stops, remaps, "
                       "alpha, parent holds and scene cuts are not inferred from durations or names.")
    check(stats["sites"] == 14244 and stats["status"] == dict(STRUCTURAL_KEY=14226,
          HOLD_SPAN_MISMATCH=14, NO_KEY=4) and stats["primary_calls"] == 2992, "scene census changed")
    check(stats["primary_second"] == 5 and len(extra) == 369 and len(sources) == 9
          and stats["secondary_buses"] == {"SE": 343, "VOICE": 26}
          and stats["movies"] == 18272 and stats["no_table"] == 1547
          and stats["sources416"] == {"primary": 2881, "primary|secondary": 21, "NO_ROUTED_LAYER": 138},
          "secondary or media coverage changed")
    result = {name+".csv": history.csv_bytes(rows) for name, rows in (
        ("FAMILIES", by_family), ("EVENTS", list(events.values())), ("CUTS", cuts), ("OTHER_CUTS", aux),
        ("HOSTS", all_hosts), ("LAYERS", pictures), ("SOURCE_SCOPE", coverage_rows), ("SECONDARY", extra))}
    result.update({"SOURCES.json": history.json_bytes(sources), "INPUTS.json": history.json_bytes(pins),
                   "SUMMARY.json": history.json_bytes(dict(stats, apk=direct["apk"], members=direct["members"]))})
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    data = audit(root)
    print(data["SUMMARY.json"].decode())
    if args.save:
        out = root/OUT
        out.mkdir(exist_ok=True)
        data["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(data.items())).encode()
        history.save(out, data)
        print(out, file_sha256(out/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
