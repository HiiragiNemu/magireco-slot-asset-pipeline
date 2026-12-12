"""Join current review groups to the native-416 universe and screen event audio.

The event table is not the Z2D callback table. No event/leaf total here is a
count of independent films, renderable units, or proven simultaneous sounds.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
from pathlib import Path
import tempfile

from .audit_ac0101_native416_evidence import check, keyed, load, ogg_samples, rows
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan, write_json
from .extract_selected_cri_usm_argb_authority import SLOT_BINARY_SHA256
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values


QUARANTINE = {"ac6003", "ac6004", "ac6005", "ac0921", "ac7204"}
PROPOSALS = Path(__file__).resolve().parent / "series_proposals"


def screen(routes, events, components, requests, binary, audio_root):
    by_key = keyed(events, "event_key")
    keys = {}
    locations = set()
    for r in routes:
        key = r["code_ascii_le"]
        coordinate = (r["kind"], r["row_index"], r["selector_raw"])
        check(coordinate not in locations and r["route_status"] == "ok" and
              int(r["code_hex"], 16).to_bytes(8, "little").decode("ascii") == key
              and by_key[key]["primary_animation"] == r["scene_name"]
              and by_key[key]["root"] == r["base_name"], f"event/code mismatch: {coordinate}")
        locations.add(coordinate)
        keys[key] = r["base_name"]
    selected = [x for x in components if x["event_key"] in keys]
    counts = Counter(x["event_key"] for x in selected)
    check(all(counts[k] == int(by_key[k]["audio_component_count"]) for k in keys),
          "missing or extra event component")
    _, buses = read_sound_divide_values(binary, {int(x["leaf_sound_code"]) for x in selected})
    sound_rows, assets = [], {}
    for c in selected:
        key, req, sid = c["event_key"], c["leaf_request_id"], int(c["leaf_sound_code"])
        request = requests[req]
        check(keys[key] == c["root"] and by_key[key]["primary_animation"] == c["primary_animation"]
              and c["smz_matches_leaf_request"] == "yes" and request["first_smz_media"] == c["smz_media"]
              and request["duration_ms_u32"] == c["duration_ms"]
              and request["code_name"] == c["leaf_code_name"], f"request/SMZ mismatch: {req}")
        name = c["ogg_name"]
        path = audio_root / name
        check(path.parent == audio_root and name.startswith(f"snd_{sid:05d}_"), f"unexpected OGG: {name}")
        if name not in assets:
            raw = path.read_bytes()
            assets[name] = dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest().upper(),
                                samples_48000=ogg_samples(raw))
        asset = assets[name]
        diff = abs(asset["samples_48000"] / 48 - int(c["duration_ms"]))
        bus = VOLUME_BUS[buses[sid]]
        disposition = ("BLOCK_DURATION" if diff > 2 or c["ogg_duration_match"] != "yes"
                       else "EXCLUDE_BGM" if bus == "BGM" else "REQUIRES_SCHEDULE")
        sound_rows.append(dict(family=c["root"], event=c["primary_animation"], event_key=key,
                               parent_request=c["parent_request_id"], request=req, sound_id=sid,
                               start_ms=c["start_ms"], duration_ms=c["duration_ms"], bus=bus,
                               ogg_name=name, duration_difference_ms=round(diff, 6), disposition=disposition))
    return sound_rows, assets


def review_index(release, plan_path):
    record = load(release / "VERIFICATION_RECORD.json")
    plan = read_plan(plan_path)
    check(record["status"] == "PASS_HUMAN_PLAYBACK_REQUIRED"
          and (release / "READY").read_text(encoding="ascii").strip() == record["status"]
          and file_sha256(plan_path) == record["plan"]["sha256"]
          and release.resolve() == Path(plan["hub_root"]) / "releases" / plan["release_id"],
          "wrong or stale review release")
    index = load(release / "HUMAN_REVIEW_INDEX.json")
    expected = {(g["family"], x["edition"]): x for g in plan["groups"] for x in g["media"]}
    reviewed, seen = defaultdict(list), set()
    for item in index:
        family, digest = item["family"], item["sha256"]
        source = expected.pop((family, item["edition"]))
        link = Path(item["review_file"])
        check(link.is_relative_to(release.resolve()) and link.samefile(item["source_file"])
              and link.samefile(source["path"]) and source["sha256"].upper() == digest
              and item["frame_count"] == source["frame_count"] and item["samefile"]
              and digest not in seen and family not in QUARANTINE and item["automatic_qa"] == "PASSED"
              and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and item["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
              and item["audio_profile"] in {"no_bgm", "silent"}, f"unsafe review row: {link}")
        seen.add(digest)
        reviewed[family].append(item)
    check(not expected and len(seen) == len(list(release.rglob("*.mp4"))) == record["edition_file_count"]
          and len(reviewed) == record["content_group_count"]
          and all(sum(x["primary_review"] for x in group) == 1 for group in reviewed.values())
          and [x["sha256"] for x in rows(release / "ONE_PER_GROUP.csv")]
          == [x["sha256"] for x in index if x["primary_review"]], "review coverage drift")
    return reviewed


def classify(family, baseline_lane, current, candidates):
    if family in QUARANTINE or current.get("state") == "FAIL_CLOSED":
        check(not candidates, f"quarantine leak: {family}")
        return "QUARANTINED"
    if candidates:
        check(current.get("state", "").startswith(("PRODUCED_", "MATERIAL_PRODUCED_")),
              f"candidate without production record: {family}")
        return "HUMAN_PLAYBACK_REQUIRED"
    check(not current, f"missing review or blocked entry: {family}")
    if baseline_lane.startswith("P1_"):
        return "AUDIENCE_CODE_AUDIT"
    check(baseline_lane.startswith("P3_"), f"unclassified priority: {family}")
    return "CLASSIFICATION_PENDING"


def owner_dispatch(routes, known):
    """One asset owner per family; no new product for an orphan pattern."""
    extra = [x for x in routes if x["base_name"] == "ac7108"]
    check("ac7108" not in known and "ac7109" in known and not any(x["base_name"] == "ac7109" for x in routes)
          and len(extra) == 21 and {x["kind"] for x in extra} == {"187"}
          and Counter(x["scene_name"] for x in extra) == {"ac7108_001": 10, "ac7108_002": 10, "ac7108_003": 1}
          and len({x["code_hex"] for x in extra}) == 3, "owner dispatch changed; review new tables")
    return {"ac7108": "ac7109"}


def build(root, plan_path, output):
    base = root / "native416_static_source_universe_v219r5_20260824"
    full = root.parent / "magireco_bili_fulltest_20260603"
    timeline = full / "event_timeline_official"
    release = (root / "manual_review_native416_authoritative_longforms/CURRENT_REVIEW").resolve()
    apk = Path(load(root / "ac0101_parent_z2d_authority_v253_20260824/NAMED_Z2D_CHUNKS.json")["apk"]["path"])
    paths = dict(
        families=base / "NATIVE416_FAMILY_UNIVERSE.csv",
        overlay=PROPOSALS / "native416_family_status_v219_20260824.json",
        plan=plan_path.resolve(), index=release / "HUMAN_REVIEW_INDEX.json",
        verification=release / "VERIFICATION_RECORD.json", primary=release / "ONE_PER_GROUP.csv",
        routes=root / "native_dirinfo_event_tables_v255_20260824/dirinfo_event_routes.csv",
        events=timeline / "event_timeline_events.csv", components=timeline / "event_audio_components.csv",
        requests=apk.parent / "asset_manifests/sound_hashreq_records.csv",
        binary=root / "ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so",
        ac0101=root / "ac0101_native416_evidence_v262_20261212/AC0101_EVIDENCE.json",
        ac6003=root / "p16_ac6003_family_event_global_timing_authority_v1r1_20260817/P16_AC6003_FAMILY_EVENT_GLOBAL_TIMING_AUTHORITY.json",
        ac6004=root / "p17_ac6004_family_event_global_timing_authority_v1_20260817/P17_AC6004_FAMILY_EVENT_GLOBAL_TIMING_AUTHORITY.json",
        ac6005=root / "p18_ac6005_cu_success_event_global_timing_authority_v1_20260817/P18_AC6005_CU_SUCCESS_EVENT_GLOBAL_TIMING_AUTHORITY.json",
    )
    bindings = {k: {"path": str(v), "sha256": file_sha256(v)} for k, v in paths.items()}
    check(bindings["binary"]["sha256"] == SLOT_BINARY_SHA256, "Slot binary mismatch")
    baseline = keyed(rows(paths["families"]), "family_root")
    current = keyed(load(paths["overlay"])["families"], "family")
    reviewed = review_index(release, plan_path)
    if "ac4001" in reviewed:
        group, = (g for g in read_plan(plan_path)["groups"] if g["family"] == "ac4001")
        evidence = group["evidence"]
        check("ac4001" not in current and group["review_group_id"] == "ac4001_standby_material_v284"
              and evidence["kind"] == "standby_source_collection" and group["audio_profile"] == "silent"
              and [x["edition"] for x in reviewed["ac4001"]] == ["material"]
              and file_sha256(Path(evidence["path"])) == evidence["sha256"]
              and load(Path(evidence["path"]))["media"] == group["media"], "standby release drift")
        current["ac4001"] = {"state": "MATERIAL_PRODUCED_REVIEW_CANDIDATE"}
        bindings["ac4001"] = evidence
    if "ac4913" in reviewed:
        from .build_ac4913_countdown import validate_group
        group, = (g for g in read_plan(plan_path)["groups"] if g["family"] == "ac4913")
        evidence = group["evidence"]
        check("ac4913" not in current and [x["edition"] for x in reviewed["ac4913"]] == ["none"]
              and file_sha256(Path(evidence["path"])) == evidence["sha256"]
              and reviewed["ac4913"][0]["sha256"] == group["media"][0]["sha256"], "countdown release drift")
        validate_group(group, load(Path(evidence["path"])))
        current["ac4913"] = {"state": "PRODUCED_REVIEW_CANDIDATE"}
        bindings["ac4913"] = evidence
    check(len(baseline) == 116 and set(reviewed) | set(current) <= set(baseline),
          "universe coverage drift")
    all_routes = rows(paths["routes"])
    aliases = {}
    if release.name == "authority_v23_35families_20261213":
        from . import audit_ac7108_story_alias as story
        from . import audit_native416_story_digest as digests
        for name, path, expected in (
            ("ac7108", root/story.OUT/"SUMMARY.json", "BB01B807C1DE0054BF865415EAE9BBBDDABA7D93063E72774B2E941207E0F3A2"),
            ("scenes7108", root/story.OUT/"SCENES.csv", "80A636A634E8F2D266334D9B11EBFF376E1ED7F183FBE63BB6B7F6084AF2995A"),
            ("dispatch7108", root/story.OUT/"INPUTS.json", "8FD35CAC4326B18FDEE2B16D66DB3135A2C9E8EFD18D5FF8739D631E0323D2F0"),
            ("story_runs", root/digests.OUT/"SUMMARY.json", "21F7888FB41FC45F6E82CE8784BB3108F7B2E1E6ED8458AFF822BFF93C2A21FF"),
        ):
            check(file_sha256(path) == expected, "missing alias evidence")
            bindings[name] = dict(path=str(path), sha256=expected)
        inputs = load(root/story.OUT/"INPUTS.json")
        check(all(inputs[str(paths[name])] == bindings[name]["sha256"] for name in ("routes", "events", "binary")),
              "different dispatcher inputs")
        aliases = owner_dispatch(all_routes, baseline)
    routes = [x for x in all_routes if x["base_name"] in baseline or x["base_name"] in aliases]
    leaves, assets = screen(routes, rows(paths["events"]), rows(paths["components"]),
                            keyed(rows(paths["requests"]), "request_id"), paths["binary"],
                            full / "audio_assets/audio/ogg_raw")
    per_family, audio = defaultdict(list), defaultdict(list)
    for route in routes:
        per_family[aliases.get(route["base_name"], route["base_name"])].append(route)
    for leaf in leaves:
        audio[aliases.get(leaf["family"], leaf["family"])].append(leaf)
    families = []
    for family, old in baseline.items():
        overlay, group = current.get(family, {}), reviewed.get(family, [])
        state = classify(family, old["priority_lane"], overlay, group)
        sel = per_family[family]
        counts = Counter(x["bus"] for x in audio[family])
        errors = sorted({x["event"] for x in audio[family] if x["disposition"] == "BLOCK_DURATION"})
        note = overlay.get("blocker", old["next_action"])
        if group:
            note = "playback and semantic re-audit, no upload"
        if group and group[0]["review_group_id"].endswith("_v265"):
            note = "v265: recheck chapter audio and endings; old edition retired"
            if family in {"ac0908", "ac0911"}:
                note += "; check shutter overlaps, CZ/ZENCHOU and layer order"
        if group and group[0]["review_group_id"].endswith("_v267"):
            note = "v267: per-chapter padding removed, check 85s change and 170s tail"
        if group and group[0]["review_group_id"].endswith("_v340"):
            record = load(Path(group[0]["evidence_path"]))
            second, card = [cut["start_frame"]/30 for cut in record["edit"][1:]]
            note = (f"v340: only exact opaque repeat suffixes with silent archive PCM omitted. "
                    f"Check variant intros and joins at {second:.3f}/{card:.3f}s. No upload.")
        if group and group[0]["review_group_id"].endswith("_v272"):
            note = "v272: listen for single shutter at 68.533, 73.967, 578.833 s; v265 P12 superseded"
        if group and group[0]["review_group_id"].endswith("_v276"):
            note = "v276: v265 BGM traces 551/552 removed; check 39.567s and 73.567s; verify 001 and 005 offsets"
        if group and group[0]["review_group_id"].endswith("_v280"):
            note = "v280: check 90.567-94.68s voice and SE; v276 BGM exclusions retained at 39.567s and 73.567s"
        if family == "ac0908" and group and group[0]["review_group_id"].endswith("_v291"):
            note = "v291: check restored PREMIA req3511 at 108.100; original game caption only; shutter order unresolved"
        if family in {"ac0908", "ac0911", "ac0915", "ac4901", "ac4902"} and group:
            note += "; check v283 shutter stop/replacement overlap before promotion"
        grid = group and group[0]["review_group_id"] == f"{family}_exhaustive_native416_v334"
        if grid:
            from .repair_native416_presentation_grid import METRICS, MUX_ONLY
            if family in MUX_ONLY:
                note += "; v334 exact track duration only, packet content unchanged"
                if family == "ac0917":
                    note += "; retain v265 chapter clock checks"
            else:
                pages, starts, exits = METRICS[family]
                note += f"; v334 {pages} pages per language, {starts} start and {exits} exit changes; recheck burns"
                if family == "ac1101":
                    note += "; verify NEXT and fade, 482 held base frames, 947/1040 unresolved"
                if family in {"ac7205", "ac1102", "ac1103", "ac1104"}:
                    note += "; legacy overlays need alpha, placement and stop evidence"
        if group and (group[0]["review_group_id"] == f"{family}_exhaustive_native416_v312"
                      or (grid and family == "ac4901")):
            note += {"ac4901": "; v312 float mix, verify headroom and shutter overlaps",
                     "ac6007": "; v312 source remix, verify existing 227f intro SE cut",
                     "ac7002": "; v312 silent AAC repacketized, no new cues"}[family]
        if family in {"ac0915", "ac4901", "ac4902"} and group:
            note += "; compare shared tails before approval"
        if group and (group[0]["review_group_id"] == f"{family}_exhaustive_native416_v316"
                      or (grid and family in METRICS)):
            note += "; v316 original OGG remix; recheck transient level, dialogue, and transitions"
            if family in {"ac7205", "ac7210"}:
                note += "; hold pending same-slot stop evidence"
        if family == "ac1102" and group:
            if grid or group[0]["review_group_id"] in {"ac1102_exhaustive_native416_v296", "ac1102_exhaustive_native416_v316"}:
                note += "; v296 listening draft 4036/4043/4044/4046; not game text, check fading 4046 against 4047"
            else:
                note += "; voice without individual text 4036/4043/4044/4046; check v289"
        if family == "ac0911" and group and group[0]["review_group_id"].endswith("_v265"):
            raise ValueError("withdrawn ac0911 BGM leakage; require v276 replacement")
        if family == "ac0005":
            note = "v261: listen to title SE across 100f edit; v252 silent retired"
        if family == "ac4001" and group:
            check(not audio[family], "standby event audio requires re-audit")
            note = ("v284: material only, 1219 source frames including 20 outside the 1199f first pass; "
                    "100f parent default, hold unresolved; check c02 and c05 endings")
        if family == "ac4913" and group:
            check(counts == {"SE": 6, "BGM": 3} and not errors, "countdown event audio classification")
            note = ("v303: review result cuts at 4/8.667/14.800s; selector 4 aliases; authored LP for "
                    "untrimmed SE, editorial timing not a native hold; no upload")
        if family in {"ac6003", "ac6004", "ac6005"}:
            note = load(paths[family])["status"] + "; retain old quarantine; recheck replacement coverage and human playback"
        if family == "ac0101":
            note = ("v270-v273: resolve 025/026 slot 8 transitions, 8343 tail, stops, shutter order, "
                    "premia clip and uncertain 4501/4705/4903 lines; ASR not approval")
        if aliases and family == "ac7109":
            check(state == "CLASSIFICATION_PENDING" and len(sel) == 21 and counts == {"SE": 2}
                  and int(old["source_group_native416_count"]) == 7, "changed alias scope")
            state = "AUDIENCE_CODE_AUDIT"
            note = ("v338: dispatch ac7108 -> ac7109 assets, not a second family; 10 separate voice keys; "
                    "verify stops, selector exit, translations, loop variants; no render approval")
        if errors:
            note = "resolve event component length: " + ",".join(errors)
        primary = next((i for i in group if i["primary_review"]), {})
        families.append(dict(family=family, state=state, prior_state=overlay.get("state", old["status_state"]),
                             static_native_sources=old["source_group_native416_count"],
                             route_rows=len({(x["kind"], x["row_index"]) for x in sel}),
                             selector_cells=len(sel), event_codes=len({x["code_hex"] for x in sel}),
                             event_SE=counts["SE"], event_VOICE=counts["VOICE"], event_BGM=counts["BGM"],
                             duration_risks="|".join(errors), review_files=len(group),
                             primary_file=primary.get("review_file", ""), primary_sha256=primary.get("sha256", ""),
                             next_action=note))
    summary = dict(schema="magireco-native416-review-coverage-v1", inputs=bindings,
                   scope="native416 only; event components exclude Z2D callbacks; not a render permit",
                   families=len(families), states=dict(Counter(x["state"] for x in families)),
                   edition_files=sum(x["review_files"] for x in families),
                   route_rows=sum(x["route_rows"] for x in families), selector_cells=len(routes),
                   event_codes=len({x["code_hex"] for x in routes}), event_components=len(leaves),
                   bus_counts=dict(Counter(x["bus"] for x in leaves)), distinct_oggs=len(assets),
                   duration_exceptions=[x for x in leaves if x["disposition"] == "BLOCK_DURATION"])
    if aliases:
        summary["dispatcher_to_asset_owner"] = aliases
    if output:
        check(not output.exists(), "immutable coverage already exists")
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".coverage-") as tmp:
            stage = Path(tmp)
            for name, items in (("FAMILIES", families), ("EVENT_COMPONENTS", leaves)):
                with (stage / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(items[0]))
                    writer.writeheader()
                    writer.writerows(items)
                check(len(rows(stage / f"{name}.csv")) == len(items), "CSV reopen failed")
            write_json(stage / "OGG_SOURCES.json", assets)
            write_json(stage / "SUMMARY.json", summary)
            check(load(stage / "SUMMARY.json") == summary, "summary reopen failed")
            sums = "".join(f"{file_sha256(x)}  {x.name}\n" for x in sorted(stage.iterdir()))
            (stage / "SHA256SUMS.txt").write_text(sums, encoding="ascii")
            stage.rename(output)
    print({k: v for k, v in summary.items() if k != "inputs"})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--plan", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    build(args.root, args.plan, args.out)
