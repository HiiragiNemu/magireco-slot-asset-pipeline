"""Cross-check DirInfo, startup and GDB slots by name, then audit every main scene.

Output is an evidence index, not a playlist, duration estimate or approval.
The old v308 and v344 outputs remain immutable negative controls.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from elftools.elf.elffile import ELFFile

from . import audit_native416_external_hosts as hosts
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

sc, release = hosts.sc, hosts.review
gd = sc.cb.gd
OUT = "native416_archive_index_v345_20261213"
MEDIA = "EA3FEB9B33CE7F16B58DD0688E7AC0417A03BF99E12F38AE8D33F3871BEC81C6"
CONTROL = {
    "MISSING_TYPE2.csv": "6E10C2212DFBF5EA1C21AD5A0AECA6C2EF404E8E686C4446F6E751ECDB2E11F1",
    "SITES.csv": "C121FACF39C7DBEDF8D48089CD5F8300BA94DE612AC733ED3FADAD69174D0B05",
    "CUTS.csv": "7B8A8D6CA397EAFB961280D169B9B8BF35D05A8AC1DA554D2DE3F1DA3F807650",
}
CODE = {
    (0x437EE84, 0x437EED4): "33CA0912FEBFADB0FEE31FAB1F9114320EF3EF89810140992A339326B005C37D",
    (0x4310B38, 0x4310B4C): "FB7A4858CAD2DA351F4442DB5C97A876AEEFF8D7D6B91398D36F89B34AE94FED",
    (0x4310C60, 0x4310CB8): "39EDFAE68F745C259EC2E7506EAC0CB792809C7B6223C4F6D7CE942C9B334487",
    (0x4310D68, 0x4310E94): "4F0AE6EA6136A812D7BC6096B0F18EB2DF91B9D764777A472131852B4CF29CFC",
    (0x14554A8, 0x1455934): "03841BC34F8C29A78D3BFD7A2EDD65C859A01FCCA4738F74B815A1D67A1E35A7",
}
DIR, INFO = 0x44C0210, 0x44C1430
keyed = hosts.story.coverage.keyed


def check_cells(routes, records, grids):
    """Re-read each uint16 selector; an EventInfo ordinal is NOT a timeline CSV index."""
    groups, cells, ids = {}, set(), set()
    for r in routes:
        kind, row, selector = (int(r[k]) for k in ("kind", "row_index", "selector_raw"))
        nr, ns, raw = grids[kind]
        check(0 <= row < nr and 0 <= selector < ns and (kind, row, selector) not in cells, "bad grid location")
        cells.add((kind, row, selector))
        idx, = struct.unpack_from("<H", raw, 2 * (row * ns + selector))
        check(0 < idx < len(records) and idx == int(r["event_info_index"]), "EventInfo index mismatch")
        ids.add(idx)
        code, group, label = records[idx]
        check((code, group, label) == (r["code_ascii_le"], r["base_name"], r["scene_name"])
              and groups.setdefault(kind, group) == group, "different EventInfo record")
    # v255 omits the empty sentinel, but no other index is optional.
    expected = set()
    for kind, (nr, ns, raw) in grids.items():
        check(nr > 0 and ns > 0 and len(raw) == nr * ns * 2, "bad grid size")
        for offset, (value,) in enumerate(struct.iter_unpack("<H", raw)):
            if value:
                expected.add((kind, offset // ns, offset % ns))
    check(cells == expected
          and ids == set(range(1, len(records))) and set(groups) == set(range(len(grids)))
          and len(set(groups.values())) == len(grids), "incomplete grid or ambiguous kind")
    return [groups[i] for i in range(len(grids))]


def native_tables(binary, routes):
    with binary.open("rb") as f:
        elf = ELFFile(f)
        def block(va, size):
            f.seek(next(elf.address_offsets(va, size)))
            b = f.read(size)
            check(len(b) == size, "truncated native block")
            return b
        for (a, b), digest in CODE.items():
            check(sha(block(a, b-a)) == digest, "GDB loader proof changed")
        reloc = {}
        for rel in elf.get_section_by_name(".rela.dyn").iter_relocations():
            pos = rel["r_offset"]
            if DIR <= pos < INFO + 9732 * 24:
                check(rel["r_info_type"] == 1027 and rel["r_info_sym"] == 0 and pos not in reloc,
                      "unexpected DirInfo/EventInfo relocation")
                reloc[pos] = rel["r_addend"]
        ptrs = {DIR + i*16 for i in range(290)} | {INFO + i*24 + k for i in range(9732) for k in (8, 16)}
        check(reloc.keys() == ptrs, "incomplete native pointers")
        def string(pos):
            return gd._read_c_string(f, next(elf.address_offsets(reloc[pos])))
        grids, records = {}, []
        for kind in range(290):
            addr = DIR + kind * 16
            nr, ns = struct.unpack("<HH", block(addr+8, 4))
            grids[kind] = (nr, ns, block(reloc[addr], 2*nr*ns))
        raw = block(INFO, 9732 * 24)
        for i in range(9732):
            pos = INFO + i*24
            records.append((raw[i*24:i*24+8].decode("ascii"), string(pos+8), string(pos+16)))
    check(records[0] == ("\0"*8, "", "") and len({x[0] for x in records}) == 9732, "EventInfo sentinel or key")
    return check_cells(routes, records, grids), sum(nr * ns for nr, ns, _ in grids.values())


def source_rows(sources, declared, used, startup, packed):
    """Retain physical cut IDs. Only the historical Type-1 group labels are remapped."""
    rows = []
    for x in sources:
        names = json.loads(x["hosts"])
        cuts = {c for h in names for c in used[h]}
        slots = {i for h in names for i in declared[h]}
        before = sorted(startup[i] for i in slots)
        after = sorted(packed[i] for i in slots)
        check(sorted(cuts) == json.loads(x["type3"]) and before == json.loads(x["declared_by"]),
              "v308 provenance differs")
        rows.append(dict(identity=x["identity"], name=x["name"], owner=x["owner"],
                         previous=x["declared_by"], declared_by=json.dumps(after),
                         changed=before != after, physical_slots=json.dumps(sorted(slots))))
    return rows


def trace(binary, data, startup, packed, indices, kinds, table, entries, sources, states):
    stems = sc.cb.z2.read_native_relative_name_table(binary, sc.cb.z2.NAME_TABLE_OFFSET, sc.cb.z2.NAME_COUNT)
    selected = keyed(sources, "name")
    wanted = {host for x in sources for host in json.loads(x["hosts"])}
    tables = ({n: i for i, n in enumerate(stems)}, data["z2d"], data["z2d_add"], states, wanted)
    starts = struct.unpack("<292I", data["gdb_add"])
    by_group, declared, used = defaultdict(list), defaultdict(set), defaultdict(set)
    for x in table:
        by_group[x["root"]].append(x)
    check(set(by_group) == set(kinds) == set(indices), "group census changed")
    groups, cuts, sites, cache, counts = [], [], [], {}, Counter()
    for i, family in enumerate(startup):
        j = indices[family]
        chunk = data["gdb"][starts[j]:starts[j+1]]
        records = gd.parse_group_chunk(chunk)["records"]
        scenes = keyed([x for x in records if x["record_type"] == 2], "name")
        children = keyed([x for x in records if x["record_type"] == 3], "type3_ordinal")
        for rec in records:
            typ = rec["record_type"]
            if typ not in (1, 3):
                continue
            blob = chunk[rec["offset"]:rec["offset"]+rec["total_size"]]
            for host, _, _ in sc.z2d_sites(blob, motion=typ == 3):
                counts[typ] += 1
                if typ == 1:
                    declared[host].add(j)
                else:
                    used[host].add(f"{j}:{rec['name']}")
        kind = kinds.index(family)
        groups.append(dict(family=family, dir_kind=kind, startup=i, archive=j, old_archive_name=packed[i],
                           first=starts[j], end=starts[j+1], sha256=sha(chunk), type2=len(scenes),
                           type3=len(children), keys=len(by_group[family])))
        for x in by_group[family]:
            key = x["event_key"]
            entry = entries.get(key)
            if entry is None:
                check((key, family, x["main_animations"]) == ("eKpYjW#e", "MM", "MM3_CUSTOM"),
                      "unrouted event needs separate classification")
                entry = dict(family=family, key=key, label=x["primary_animation"], slots=[])
            for pos, scene in enumerate(x["main_animations"].split(";")):
                target, movies = hosts.extract(scenes, children, scene, pos, entry, chunk, starts[j],
                                               tables, cache, selected)
                target.update(kind=kind, startup=i, archive=j, route_cells=len(entry["slots"]),
                              movie_sites=len(movies), type2_sha256=scenes[scene]["sha256"])
                cuts.append(target)
                sites.extend(movies)
    check(counts == {1: 19817, 3: 32193} and sum(counts.values()) == data["gdb"].count(b".z2d\0"),
          "Z2D site coverage changed")
    return groups, cuts, sites, source_rows(sources, declared, used, startup, packed)


def recover(missing, previous, cuts):
    def index(rows):
        result = {(x["family"], x["event_key"], x["scene"]): x for x in rows}
        check(len(result) == len(rows), "duplicate event scene")
        return result
    now, lost, old = map(index, (cuts, missing, previous))
    check(not (lost.keys() & old.keys()) and (lost.keys() | old.keys()) <= now.keys(),
          "unresolved historical main reference")
    found, changed = [], []
    for k, x in lost.items():
        row = now[k]
        check(row["kind"] == int(x["kind"]) and row["archive"] != row["startup"],
              "unexpected historical missing site")
        found.append(row)
    for k, x in old.items():
        row = now[k]
        check(all(str(row[a]) == str(x[a]) for a in x if a not in ("byte_position", "cut_sha256")),
              "old scene content changed")
        if row["byte_position"] != x["byte_position"] or row["cut_sha256"] != x["cut_sha256"]:
            check(row["archive"] != row["startup"], "non-archive difference")
            changed.append(dict(**row, prior_offset=x["byte_position"], prior_sha256=x["cut_sha256"]))
    return found, changed


def compare_external(old, sites):
    # Occurrences must be counted, not folded into a set (two layers can be identical).
    keys = set(old[0]) - {"byte_position", "cut_sha256", "incomplete_event"}
    def keys_for(rows):
        return Counter(tuple(str(x[k]) for k in sorted(keys)) for x in rows)
    check(keys_for(old) == keys_for(sites), "external movie identity or timeline changed")
    by_scene = {(x["event_key"], x["scene"]): x for x in sites}
    moved = []
    for row in old:
        new = by_scene[row["event_key"], row["scene"]]
        if row["byte_position"] != new["byte_position"] or row["cut_sha256"] != new["cut_sha256"]:
            check(row["incomplete_event"] == "True", "unexpected external parent change")
            moved.append(dict(**row, new_parent=new["byte_position"], new_parent_sha256=new["cut_sha256"]))
    return moved


def compare_local(previous, local):
    """Conserve every physical movie occurrence, including repeated placements."""
    common = ("family", "scene", "cut", "host", "identity", "first", "end", "blend", "opacity", "status")
    def counts(rows, names):
        return Counter(tuple(str(x[k]) for k in common + names) for x in rows)
    check(counts(previous, ("address", "source_frames", "layout_frames")) ==
          counts(local, ("byte_position", "frames_source", "layout")), "local movie placement changed")


def current_media(root, pins, families, changed):
    base = root/"manual_review_native416_authoritative_longforms"
    active = base/"releases"/release.fix.RELEASE
    check((base/"CURRENT_REVIEW").samefile(active), "new release needs recheck")
    current = pinned(pins, active/"HUMAN_REVIEW_INDEX.json", release.INDEX)
    old = keyed(pinned(pins, root/release.OUT/"MEDIA.csv", MEDIA), "path")
    check(len(current) == len(old) == 79 and set(old) == {x["review_file"] for x in current},
          "missing current media")
    rows = []
    for x in current:
        path = Path(x["review_file"])
        prior = old[str(path)]
        family = x["family"]
        check(path.resolve(strict=True).is_relative_to(active.resolve()) and path.samefile(x["source_file"])
              and prior["current"] == x["sha256"] and prior["family"] == family
              and prior["edition"] == x["edition"] and int(prior["frames"]) == int(x["frame_count"])
              and families[family]["state"] == x["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm")
              and family not in changed, "review scope changed")
        history.link(pins, path, x["sha256"])
        rows.append(dict(family=family, edition=x["edition"], frames=x["frame_count"], path=str(path),
                         sha256=x["sha256"], status=x["human_status"], archive_group_moved=False))
    check(len({x["family"] for x in rows}) == 35, "missing review group")
    return rows


def audit(root):
    pins = {}
    refs = pinned(pins, root/release.CENSUS/"SUMMARY.json", hosts.CENSUS)["inputs"]
    families = keyed(pinned(pins, root/release.CENSUS/"FAMILIES.csv", release.FAMILIES), "family")
    def source(k):
        return pinned(pins, Path(refs[k]["path"]), refs[k]["sha256"])
    routes, timeline = source("routes"), source("events")
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    _, states, _ = sc.mv.validate_exact_binary(binary)
    d = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(d["apk"]) as apk:
        data = {m: apk.read("assets/"+m+".bin") for m in d["members"]}
    check({m: sha(b) for m, b in data.items()} == d["members"], "data pack changed")
    startup, packed = gd.read_scene_group_names(binary), gd.read_gdb_archive_names(binary)
    indices = gd.archive_indices(startup, packed, struct.unpack("<292I", data["gdb_add"]), data["gdb"])
    kinds, total = native_tables(binary, routes)
    check(total == 122028, "DirInfo shape changed")
    entries, cells = hosts.bindings(routes, timeline, kinds, set(startup))
    check((len(timeline), len(entries), len(routes), len(cells)) == (9732, 9731, 37266, 37266), "event census")
    sources = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", sc.BINDINGS)
    groups, cuts, sites, mapping = trace(binary, data, startup, packed, indices, kinds, timeline,
                                         entries, sources, states)
    moved = {g["family"] for g in groups if g["startup"] != g["archive"]}
    kind_diff = {g["family"] for g in groups if g["startup"] != g["dir_kind"]}
    check(len(moved) == 32 and len(kind_diff) == 9 and not moved.intersection(families)
          and set(families)-indices.keys() == {"ac7109", "ac7111"}, "family scope changed")
    declared = {(n, x["identity"]) for x in mapping for n in json.loads(x["declared_by"]) if n not in families}
    outside = {n for n, _ in declared}
    revised = [x for x in mapping if x["changed"]]
    check(len(revised) == 8 and {x["owner"] for x in revised} == {"ac8005"}
          and len(outside) == 42 and len(declared) == 212, "declaration audit changed")
    external = [x for x in sites if x["family"] not in families]
    local = [x for x in sites if x["family"] in families]
    previous = pinned(pins, root/sc.OUT/"LAYERS.csv", hosts.digest.LAYERS)
    compare_local([x for x in previous if (x["width"], x["height"]) == ("416", "232")], local)
    linked = Counter((x["family"], x["identity"]) for x in external)
    check(linked.keys() <= declared and len(linked) == 48 and len(external) == 192, "outside main coverage")
    old = {k: pinned(pins, root/hosts.OUT/k, v) for k, v in CONTROL.items()}
    found, changed = recover(old["MISSING_TYPE2.csv"], old["CUTS.csv"], cuts)
    reparented = compare_external(old["SITES.csv"], external)
    check(len(found) == 626 and len(changed) == 20 and len(reparented) == 12, "historical scope changed")
    referenced = Counter(x["identity"] for x in sites)
    check({x["identity"] for x in sources if json.loads(x["type3"])} == referenced.keys(),
          "direct cut references not conserved")
    unseen = [dict(identity=x["identity"], name=x["name"], owner=x["owner"], hosts=x["hosts"],
                   reason="HOST_NO_DIRECT_TYPE3" if json.loads(x["hosts"]) else "NO_DIRECT_Z2D_MOVIE",
                   action="HOLD_CHECK_NESTING_AND_ALIASES") for x in sources if x["identity"] not in referenced]
    media = current_media(root, pins, families, moved)
    holds = [x for x in sites if x["status"] != "STRUCTURAL_KEY"]
    ranges = [x for x in sites if x["layout"] != x["frames_source"]]
    check((len(cuts), len(sites), len(referenced), len(unseen), len(holds), len(ranges)) ==
          (10886, 9274, 2915, 125, 14, 263), "review main scope before publication")
    ext = dict(groups=len(outside), cells=sum(x["base_name"] in outside for x in routes),
               keys=sum(x["root"] in outside for x in timeline), main=sum(x["family"] in outside for x in cuts),
               sites=len(external), corrected_parent_sites=len(reparented), pairs=len(linked))
    summary = dict(schema="native416_archive_index_v1", startup=len(startup), archive_entries=len(packed),
                   archive_project=packed.index("project"), native_kind_vs_startup=len(kind_diff),
                   startup_vs_archive=len(moved), vs_archive_ac=sorted(f for f in moved if f.startswith("ac")),
                   grid_cells=total, empty_sentinel=total-len(cells), slots=len(cells),
                   routed_codes=len(entries), timeline=len(timeline),
                   timeline_only=[x["event_key"] for x in timeline if x["event_key"] not in entries],
                   main_appearances=len(cuts), unique_group_scene=len({(x["family"], x["scene"]) for x in cuts}),
                   recovered=len(found), prior_parent_changed=len(changed), external=ext,
                   source_count=len(sources), updated_declarations=len(revised), movie_sites=len(sites),
                   local_416_sites_identical=len(local), local_source_groups_moved=len(moved.intersection(families)),
                   direct_movie_ids=len(referenced), no_direct_main=Counter(x["reason"] for x in unseen),
                   key_holds=Counter(x["family"] for x in holds), unequal_spans=Counter(x["family"] for x in ranges),
                   states=Counter(x["state"] for x in families.values()), media_readback=len(media),
                   scope="Main scene slots, not nested selection, overlays, audio timing, runtime or editorial order. "
                         "A held span is not a missing movie. A scene is not a distinct film.",
                   renders=0, changed_hub=False, owner_approval=False)
    outputs = {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(
        dict(files=pins, apk=d["apk"], members=d["members"],
             native_blocks={f"{a:#x}:{b:#x}": v for (a, b), v in CODE.items()}))}
    for name, rows in (("GROUPS", groups), ("MAIN", cuts), ("SITES", sites), ("SOURCE_GROUPS", mapping),
                       ("RECOVERED", found), ("CORRECTED_PARENTS", changed), ("EXTERNAL_DELTA", reparented),
                       ("NO_DIRECT_MAIN", unseen), ("HOLD_KEYS", holds), ("UNEQUAL_SPANS", ranges),
                       ("MEDIA", media)):
        outputs[name+".csv"] = history.csv_bytes(rows)
    return outputs


if __name__ == "__main__":
    hosts.story.cli.run_cli(__doc__, OUT, audit)
