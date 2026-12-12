"""Historical v344 replay only. Use audit_native416_archive_index for current bindings."""
from collections import Counter
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_native416_digest_release as review
from . import audit_native416_scene_clocks as sc
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

digest = review.fix.audit
story = digest.alias
OUT = "native416_external_hosts_v344_20261213"
CENSUS = "1CE6BEA658E9B7CAD5FB896070896E035FDB18B3E01ED6FC717CBE29DB7C863D"
CROSS = "8436066BADCA83BBDB96B7C37E877F6B4DEB78A1C10641FE9142B47B3B460BBF"
DIRECT = "D32857F8FCDE7E641EDB912E4D88EFF32687B366C52C5A474A42A47D69D327CE"
SECONDARY = "309CDBDF37B9E25F0749717A16E1F2A4B7616D983038DC39245188BE194B0CF8"
AUDIO = "CECC39588136263CE10D115963C6840FD0735C5CB034F2B5B0DBA12C5DF9AAE5"
UNBOUND = {"ac4914", "ac4914_2", "ac4915", "ac4915_2", "ac6101_2"}


def bindings(routes, table, names, included):
    by_key = story.coverage.keyed(table, "event_key")
    known, locations = {}, set()
    for r in routes:
        f, key = r["base_name"], r["code_ascii_le"]
        if f not in included:
            continue
        slot = (int(r["kind"]), int(r["row_index"]), int(r["selector_raw"]))
        row = by_key[key]
        animations = row["main_animations"].split(";")
        check(slot not in locations and 0 <= slot[0] < len(names) and names[slot[0]] == f == row["root"]
              and r["route_status"] == "ok" and key.encode("ascii") == int(r["code_hex"], 16).to_bytes(8, "little")
              and 1 <= len(animations) == int(row["main_animation_count"]) <= 3
              and len(set(animations)) == len(animations) and all(animations)
              and row["primary_animation"] in animations, "unbound external event")
        locations.add(slot)
        entry = dict(family=f, kind=slot[0], key=key, label=r["scene_name"], main=row["main_animations"],
                     overlays=row["overlays"], different=r["scene_name"] != row["primary_animation"])
        if key not in known:
            known[key] = dict(**entry, slots=[])
        check(known[key] == dict(**entry, slots=known[key]["slots"]), "inconsistent event label")
        known[key]["slots"].append(f"{slot[1]}:{slot[2]}")
    return known, locations


def resolve(scene, cuts):
    ref, = scene["scene_references"]
    cut = cuts[ref["type3_ordinal"]]
    start = ref["instance_offset_frames"]
    check(ref["target_name"] == cut["name"] and cut["scene_start_frame"] == 0 and start >= 0
          and scene["presentation_frame_count"] == start+cut["frame_count"], "unbound cut")
    return cut, start


def candidate_hosts(blob, tables, cache):
    """Only 416-capable hosts. Use all sibling offsets to bound the motion parser."""
    stems, data, index, states, wanted = tables
    sites = list(sc.z2d_sites(blob, motion=True))
    for i, (host, pos, _) in enumerate(sites):
        if host not in wanted:
            continue
        if host not in cache:
            a, b = struct.unpack_from("<II", index, 4*stems[host])
            check(0 <= a < b <= len(data), "bad Z2D slice")
            raw = data[a:b]
            hd = sc.mv.parse_z2d_header(raw)
            check(hd["filename"] == host+".z2d" and hd["frame_rate"] == 30
                  and hd["scene_start_frame"] == 0, "different scene header")
            digest = sha(raw)
            layers, special = sc.movie_layers(raw, states, hd, digest)
            cache[host] = (raw, hd, digest, layers, special)
        raw, hd, digest, layers, special = cache[host]
        end = sites[i+1][1]-5 if i+1 < len(sites) else len(blob)
        _, key, status = sc.motion(blob, pos, end, hd, digest)
        yield host, raw, layers, digest, key, status, special


def extract(scenes, cuts, scene, ordinal, entry, chunk, offset, tables, cache, selected):
    cut, shift = resolve(scenes[scene], cuts)
    blob = chunk[cut["offset"]:cut["offset"]+cut["total_size"]]
    check(sha(blob) == cut["sha256"], "different cut")
    target = dict(family=entry["family"], event_key=entry["key"], label=entry["label"], scene=scene,
                  main_position=ordinal, cut=cut["name"], shift=shift, frames=cut["frame_count"],
                  byte_position=hex(offset+cut["offset"]), cut_sha256=cut["sha256"])
    result = []
    for host, raw, layers, host_sha, key, status, special in candidate_hosts(blob, tables, cache):
        for layer in layers:
            name = layer["movie_media_reference"].removesuffix(".dgm")
            if name not in selected:
                continue
            src = selected[name]
            anchored = status == "STRUCTURAL_KEY"
            start = shift+key["fields"][0] if anchored else None
            result.append(dict(**target, host=host, host_sha256=host_sha, status=status,
                               first=start+layer["start_frame"] if anchored else "",
                               end=start+layer["end_frame_inclusive"]+1 if anchored else "",
                               source=name, identity=src["identity"], owner=src["owner"],
                               frames_source=int(src["frames"]), layout=layer["frame_count"],
                               blend=layer["authored_blend_enum"], opacity=layer["opacity"],
                               special=special, callbacks=raw.count(b"\x08reqSound\0")))
    return target, result


def _replay_v344(root, pins, refs, families, sources):
    """Intentionally retain the old positional lookup for reproducing the pinned negative control."""
    def bound(k):
        return pinned(pins, Path(refs[k]["path"]), refs[k]["sha256"])
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    _, states, _ = sc.mv.validate_exact_binary(binary)
    names = sc.cb.gd.read_scene_group_names(binary)
    z = sc.cb.z2
    stems = {x: i for i, x in enumerate(z.read_native_relative_name_table(binary, z.NAME_TABLE_OFFSET, z.NAME_COUNT))}
    d = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(d["apk"]) as apk:
        data = {m: apk.read("assets/"+m+".bin") for m in d["members"]}
    check({m: sha(b) for m, b in data.items()} == d["members"], "data pack changed")
    starts = struct.unpack("<292I", data["gdb_add"])
    selected = story.coverage.keyed(sources, "name")
    declared = {(actor, s["identity"]) for s in sources for actor in json.loads(s["declared_by"])
                if actor not in families}
    outside = {f for f, _ in declared}
    entries, cells = bindings(bound("routes"), bound("events"), names, outside)
    check(len(entries) == 4146 and len(cells) == 18116 and len(outside) == 42
          and len(declared) == 212 and len({s for _, s in declared}) == 30, "changed denominator")
    cuts_found, sites, missing, cache = [], [], [], {}
    wanted = {host for x in sources for host in json.loads(x["hosts"])}
    tables = (stems, data["z2d"], data["z2d_add"], states, wanted)
    for i, f in enumerate(names):
        if f not in outside:
            continue
        chunk = data["gdb"][starts[i]:starts[i+1]]
        records = sc.cb.gd.parse_group_chunk(chunk)["records"]
        cuts = story.coverage.keyed([x for x in records if x["record_type"] == 3], "type3_ordinal")
        scenes = story.coverage.keyed([x for x in records if x["record_type"] == 2], "name")
        for entry in entries.values():
            if entry["family"] != f:
                continue
            for position, scene in enumerate(entry["main"].split(";")):
                if scene not in scenes:
                    missing.append(dict(family=f, kind=i, event_key=entry["key"], scene=scene,
                                        status="NO_LOCAL_TYPE2_DO_NOT_SWAP_BY_NAME"))
                    continue
                target, rows = extract(scenes, cuts, scene, position, entry, chunk, starts[i], tables, cache, selected)
                cuts_found.append(target)
                sites.extend(rows)
    check(len(cuts_found) == 3909 and len(missing) == 626 and {x["family"] for x in missing} == UNBOUND,
          "unexpected orphan or changed slot binding")
    locations = Counter((x["family"], x["identity"]) for x in sites)
    report = [dict(family=f, identity=k, declared=(f, k) in declared, routed_occurrences=locations[f, k])
              for f, k in sorted(declared | set(locations))]
    for item in entries.values():
        item["slots"] = "|".join(item["slots"])
    return list(entries.values()), cuts_found, sites, missing, report


def inspect_gameplay(root, pins, sources, layers):
    """Check #20 coverage without appending an unrelated 16-second source by name."""
    hub = root/"manual_review_native416_authoritative_longforms/releases"/review.fix.RELEASE
    index = pinned(pins, hub/"HUMAN_REVIEW_INDEX.json", review.INDEX)
    item, = [x for x in index if x["family"] == "ac8005"]
    history.link(pins, Path(item["review_file"]), item["sha256"])
    evidence = pinned(pins, Path(item["evidence_path"]), item["evidence_sha256"])
    plan = pinned(pins, Path(evidence["plan_path"]), evidence["plan_file_sha256"])
    auth, = plan["authority"]
    proof = pinned(pins, Path(auth["path"]), auth["sha256"])
    lane, = plan["editions"]
    raw = story.coverage.keyed([x for x in sources if x["owner"] == "ac8005"], "identity")
    local = [x for x in layers if x["family"] == "ac8005" and x["width"] == "416"]
    ids = {x["identity"] for x in local}
    kept = set()
    for src in lane["sources"]:
        identity, = src["source_identities"]
        check(src["video_frames"] == int(raw[identity]["frames"])
              and any(x["identity"] == identity and x["event"] == src["event"] and x["role"] == "primary"
                      for x in local), "unexpected local chapter")
        kept.add(identity)
    dup, = proof["binary_aliases"]
    check((dup["alias"], dup["canonical"]) == ("patch:1763", "patch:1768")
          and all(raw[dup["canonical"]][k] == raw[dup["alias"]][k]
                  for k in ("frames", "raw_sha256", "alpha_sha256", "visual_sha256", "mp4_sha256"))
          and len(local) == len(ids) == 8 and len(kept) == 7 and ids-kept == {dup["alias"]}
          and dup["canonical"] in kept and sum(int(raw[k]["frames"]) for k in kept) == item["frame_count"] == 2594,
          "same USM or runtime coverage drift")
    unresolved = set(raw)-ids-{"patch:1774"}
    check(len(unresolved) == 18 and all(not json.loads(raw[k]["hosts"]) for k in unresolved), "new direct edge")
    components = pinned(pins, root/review.CENSUS/"EVENT_COMPONENTS.csv", AUDIO)
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.csv", DIRECT)
    secondary = pinned(pins, root/sc.OUT/"SECONDARY.csv", SECONDARY)
    rows = []
    for x in layers:
        if x["identity"] != "patch:1774":
            continue
        name = x["event"]
        stack = [l for l in layers if l["event"] == name]
        missing, = [l for l in stack if not l["identity"]]
        child, = {l["scene"] for l in stack if l["role"] == "secondary"}
        sounds = sorted((a["request"], int(a["start_ms"]), a["bus"]) for a in components if a["event"] == name)
        a = [(m["request"], m["bus"], int(m["predicted_frame"])) for m in direct if m["event"] == name]
        b = [(m["request"], m["bus"], int(m["frame"])) for m in secondary if m["event"] == name]
        check(x["family"] == "ac4906" and x["role"] == "primary" and x["status"] == "STRUCTURAL_KEY"
              and [int(x[k]) for k in ("first", "end", "source_frames")] == [5, 485, 480]
              and missing["status"] == "NO_TABLE_NAME" and missing["blend"] == "2"
              and (missing["first"], missing["end"]) == ("5", "95")
              and sounds == [("1777", 0, "SE"), ("421", 380, "SE")]
              and [p[2] for p in a+b] == [20, 20], "unexpected gameplay host")
        rows.append(dict(event=name, source=x["identity"], first=5, end=485, child=child,
                         unresolved=missing["source"], unresolved_start=5, unresolved_end=95,
                         event_audio_ms=sounds, main_frame_callbacks=a, secondary_frame_callbacks=b,
                         status="MIXED_LAYER_HOLD_NO_STANDALONE_APPEND"))
    check(len(rows) == 6 and Counter(x["child"] for x in rows) == {"CB_under": 2, "CB_deka": 2, "CB_mokyu": 2},
          "lost button branch")
    return dict(family="ac8005", direct_chapters=sorted(kept), exact_alias=dup, without_named_host=sorted(unresolved),
                direct_frames=item["frame_count"], direct_release=item["sha256"], extra_host=rows,
                full_asset_coverage_claimed=False)


def audit(root):
    pins = {}
    refs = pinned(pins, root/review.CENSUS/"SUMMARY.json", CENSUS)["inputs"]
    baseline = pinned(pins, root/review.CENSUS/"FAMILIES.csv", review.FAMILIES)
    families = {x["family"] for x in baseline}
    sources = pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", sc.BINDINGS)
    cross = pinned(pins, root/story.OUT/"CROSS_FAMILY.csv", CROSS)
    layers = pinned(pins, root/sc.OUT/"LAYERS.csv", digest.LAYERS)
    entries, cuts, sites, missing, report = _replay_v344(root, pins, refs, families, sources)
    held = {x["event_key"] for x in missing}
    for item in sites:
        item["incomplete_event"] = item["event_key"] in held
    check(len(families) == 116 and len(sites) == 192 and len(report) == 212
          and all(x["declared"] for x in report) and sum(x["routed_occurrences"] > 0 for x in report) == 48
          and all(x["status"] == "STRUCTURAL_KEY" and x["frames_source"] == x["layout"] for x in sites)
          and sum(x["incomplete_event"] for x in sites) == 12, "review changed layer bindings")
    alias = pinned(pins, root/story.OUT/"MOVIES.csv", digest.ALIAS)
    check({(x["identity"], int(x["start"]), int(x["end"])) for x in alias}
          == {(x["identity"], x["first"], x["end"]) for x in sites if x["family"] == "ac7108"},
          "v338 coverage mismatch")
    rollup = []
    for src in cross:
        k = src["identity"]
        local = [x for x in layers if x["identity"] == k]
        ext = [x for x in sites if x["identity"] == k]
        check(not (local and ext) and all(x["status"] == "STRUCTURAL_KEY" for x in local), "mixed domains")
        status = "EXTERNAL_PARENT" if ext else "LOCAL_PARENT" if local else "NO_DIRECT_PARENT_HOLD"
        rollup.append(dict(identity=k, name=src["name"], owner=src["owner"], host_groups=src["declared_by"],
                           status=status, sites=len(local)+len(ext), first_end=sorted(
                               {(int(x["first"]), int(x["end"])) for x in local+ext})))
    states = Counter(x["status"] for x in rollup)
    check(states == dict(EXTERNAL_PARENT=13, LOCAL_PARENT=5, NO_DIRECT_PARENT_HOLD=3),
          "exclusive asset routing changed")
    game = inspect_gameplay(root, pins, sources, layers)
    summary = dict(source_families=len(families), external_dispatchers=len({x["family"] for x in entries}),
                   declarations=len(report), routed_pairs=sum(x["routed_occurrences"] > 0 for x in report),
                   source_ids=len({x["identity"] for x in report}), input_cells=sum(len(x["slots"].split("|")) for x in entries),
                   event_keys=len(entries), main_refs=len(cuts)+len(missing), resolved_type2=len(cuts),
                   missing_type2=Counter(x["family"] for x in missing), external_movie_sites=len(sites),
                   events_with_external_sites=len({x["event_key"] for x in sites}),
                   partial_event_sites=sum(x["incomplete_event"] for x in sites),
                   matched_source_ids=len({x["identity"] for x in sites}), exclusive_sources=states,
                   scope="Main scene slots, v308 416 host allowlist only. Not nested overlays, runtime playback, "
                         "complete events, route order, or more unique films. No matching on event suffix.",
                   renders=0, changed_hub=False)
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "EVENTS.csv": history.csv_bytes(entries), "CUTS.csv": history.csv_bytes(cuts),
            "MISSING_TYPE2.csv": history.csv_bytes(missing), "SITES.csv": history.csv_bytes(sites),
            "DECLARATIONS.csv": history.csv_bytes(report), "CROSS_FAMILY.csv": history.csv_bytes(rollup),
            "AC8005.json": history.json_bytes(game)}


if __name__ == "__main__":
    story.cli.run_cli(__doc__, OUT, audit)
