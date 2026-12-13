"""Match two ac1103 secondary scenes to the original runtime trees and independent layer queues."""
import argparse
import json
from pathlib import Path
import struct

import numpy as np

from . import audit_ac7210_title_clock as title
from . import audit_native416_request_policy as policy
from . import build_ac1103_event_global_route_inputs as original
from .audit_final_media_history import check, sha

geo, history, proj, sc, cz = title.geo, title.history, title.proj, title.sc, title.cz
OUT = "ac1103_secondary_boundaries_v416_20261213"
V415 = "D4EE7A2D1B495EE3D833B6B7DDD8CFCA5C8BD4800894C788799944B0A66BC316"
V364 = "D04F5FE6198A8C1BAD4C49181E4F5EAD04D80F6C38A661DB581AA5BE30054577"
V356 = "EBA315E59B0456BBCA195AF7FA425F383AE037C7334747CE7C6A47CDAAB4D69A"
V352 = "64494FEC9E186C5EBF0E4F681D1715F58DCEF1DBF60FAD48AEB84041F6432109"
V78 = "runtime_ac1103_story_scene_motion_v78_20260818"
SCENES = "1D2C15F0242686438EE2BF2AFCD905B1A021459B1535ACB206AF760FC38FCCD5"
LOCKS = "5C67D7070C1A66540536CD105486D6CDC37FEF448BFBF1A268F1B952DA486728"
EVENTS = {"ac1103_003": ("TUDUKU", 8, "947"), "ac1103_005": ("ANTEN", 7, "1040")}


def native(root, pins, binary):
    proof, decode = geo.readback(root, pins, policy.OUT, V364, ["NATIVE.csv", "DECODED.csv"])
    check((proof, decode) == policy.binding(binary), "different native scene setter")
    # Register the scene count loop and reset/mark/consume of the per-layer selection flag.
    additional = geo.parent.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", {
        0x437FF48: ("1f040071", "test scene count against one"),
        0x437FF4C: ("2b070054", "empty list returns"),
        0x437FF50: ("f5031f2a", "scene index zero"),
        0x437FF54: ("06000014", "first iteration"),
        0x437FF5C: ("b5060011", "advance scene index"),
        0x437FF64: ("bf02006b", "compare with actual scene count"),
        0x437FF68: ("4a060054", "end of scene list"),
        0x437FF70: ("e103152a", "index passed to name lookup"),
        0x437FF84: ("a0feffb4", "skip unavailable scene"),
        0x437FFA0: ("eeffff17", "continue after SetScene"),
        0x42C42FC: ("1f7001b9", "reset selection marker, not the playlists"),
        0x42C430C: ("3b008052", "marker value one"),
        0x42C434C: ("5b7301b9", "mark matched layer after its Clear"),
        0x42C44A8: ("087041b9", "load selection on destination layer"),
        0x42C44B0: ("c8feff34", "untouched playlist skipped"),
        0x42C44F8: ("20feff34", "keep looking for matching root"),
        0x42C451C: ("5f031b6b", "compare node and count"),
        0x42C4524: ("3f040071", "test instance offset before blank"),
    }, {0x437FF44: "zgGBossGetAnimSceneCount", 0x437FF60: "zgGBossGetAnimSceneCount",
        0x437FF8C: "2zg3GFDEv", 0x42C4538: "ResetFailedResourcesLoadState"}, {})
    return proof+additional


def concurrent(primary, secondary):
    check(len(set(primary)) == len(primary) == 2 and len(secondary) == 1 and
          not set(primary).intersection(secondary), "not independent layer queues")
    return {k: "primary" for k in primary} | {secondary[0]: "secondary"}


def layers_for(event, live, lock, code, cuts, hosts, slots, archives):
    check(live["group_name"] == "ac1103" and live["arch"] == lock["arch"] == "arm64" and
          live["event_code"] == lock["event_code"] == original.EVENT_CODES[event] == code and
          not lock["control_present"] and lock["lock_frame"] == 0 and
          lock["lock_frame_source"] == "fnRegist_default_when_control_object_missing" and
          live["scene_count"] == len(live["scenes"]) == 2 and live["layer_count"] == len(live["layers"]) == 105,
          "wrong observation")
    names = (event, EVENTS[event][0])
    expected = (((5, 1), (35, 2)), ((EVENTS[event][1], 1),))
    data, states, stems = archives
    records = []
    for index, scene in enumerate(live["scenes"]):
        s, = scene["cuts"]
        cut, = [x for x in cuts if x["event"] == event and x["scene"] == names[index]]
        n, off = int(cut["cut_frames"]), int(cut["cut_offset"])
        check(scene["index"] == index and scene["name"] == names[index] and scene["cut_count"] == 1 and
              s["cut_name"] == cut["cut"] and s["instance_offset_frames"] == off and
              s["cut_start_frame"] == 0 and s["cut_end_frame"]+1 == n, "runtime/static cut mismatch")
        a = int(cut["address"], 16)
        raw = data["gdb"][a:a+8+struct.unpack_from("<I", data["gdb"], a+4)[0]]
        check(sha(raw) == cut["sha256"], "cut drift")
        hh = geo.keyed([x for x in hosts if x["event"] == event and x["scene"] == names[index]], "host")
        tree = proj.hierarchy(raw, cut["cut"], n, slots, hh, layout=expected[index])
        kids = {x[0]: x for x in sc.site_rows(raw, stems, data["z2d"], data["z2d_add"], states, {})}
        check(set(kids) == set(hh), "unexpected child")
        groups = []
        for node, (slot, count) in zip(s["nodes"], expected[index], strict=True):
            alias = (node["hash_low"], node["hash_high"])
            layer = live["layers"][slot]
            check(slots[alias]["index"] == layer["index"] == slot and node["type"] == 38 and
                  slots[alias]["name"] == node["name"] and (layer["hash_low"], layer["hash_high"]) == alias
                  and layer["speed"] == 1 and all(x["advance_enabled"] and x["calc_enabled"] and
                  x["time_remap_pointer"] is None for x in original.walk(node)), "changed runtime root")
            container, = node["children"]
            check(container["type"] == 8 and len(container["children"]) == count, "unexpected hierarchy")
            for order, child in enumerate(container["children"]):
                static, = [x for x in tree if x[0]["index"] == slot and x[1] == order]
                h = static[2]
                motion, = child["motions"]
                key, = motion["keys"]
                host = h["host"]
                part = kids[host]
                check(child["name"] == host+".z2d" and child["type"] == 20 and not child["children"]
                      and motion["is_z2d_motion"] and motion["key_count"] == 1 and
                      key["floats"] == part[6]["fields"] == json.loads(h["fields"]) and
                      key["flags"] == part[6]["flags"] == json.loads(h["flags"]) and
                      h["sha256"] == part[4] and part[7] == "STRUCTURAL_KEY", "motion drift")
                records.append(dict(event=event, scene=scene["name"], slot=slot, order=order, host=host,
                                    cut_sha256=cut["sha256"], host_sha256=part[4], captured_active=layer["active"],
                                    blank=off, local_cut=n, nominal_end=off+n, lock=lock["lock_frame"],
                                    observed_playback=False))
            groups.append(slot)
        check(groups == [x[0] for x in expected[index]], "unexpected slot list")
    concurrent([x["slot"] for x in records if x["scene"] == event and not x["order"]],
               [x["slot"] for x in records if x["scene"] != event])
    return records


def bounds(primary, start, span, frames, pairs, wave):
    check(0 <= start < min(primary, frames) and span == len(pairs) and span > 0 and
          frames >= primary and wave.shape[1:] == (2,) and np.isfinite(wave).all(), "bad spans")
    n = min(frames-start, span)
    tail = title.tail(frames-start, wave, span)
    # Not a runtime truncation claim: these are independent cut, edit and effective-signal endpoints.
    end = start*1600+tail["signal_end_exclusive"]
    return dict(primary=primary, edit=frames, secondary_start=start, secondary_end=start+span,
                primary_overrun=max(0, start+span-primary), beyond_edit_frames=span-n,
                unique_outside_edit_window=len(set(pairs[n:])-set(pairs[:n])),
                raw_audio_over_edit=max(0, start*1600+len(wave)-frames*1600),
                signal_end_exclusive=end, signal_frame_end=(end+1599)//1600,
                signal_over_edit=tail["signal_beyond_primary"], residual_peak=tail["peak_beyond_primary"],
                next_event_overlap_if_unstopped=max(0, (end+1599)//1600-frames),
                auto_add=False, stop_observed=False)


def examine(root):
    pins = {}
    binary, _ = geo.native(root, pins)
    proof = native(root, pins, binary)
    archives = geo.archives(root, pins, binary)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    runtime = geo.pinned(pins, root/V78/"AC1103_RUNTIME_SCENE_MOTION.json", SCENES)
    locks = geo.pinned(pins, root/V78/"AC1103_RUNTIME_LOCKFRAME.json", LOCKS)
    original.validate_runtime(runtime, locks)
    check(runtime["target_pid"] == locks["target_pid"], "capture mismatch")
    cuts, hosts, layers, sites, assets, events = geo.readback(root, pins, sc.OUT, cz.V320,
        ["CUTS.csv", "HOSTS.csv", "LAYERS.csv", "SECONDARY.csv", "SOURCES.json", "EVENTS.csv"])
    older, held = geo.readback(root, pins, "native416_ac1103_dual_stream_comparison_v352_20261213", V352,
                               ["CHAPTERS.csv", "SECONDARY_HELD.csv"])
    version = "native416_ac1103_shared_entries_v356_20261213"
    spans, qa = geo.readback(root, pins, version, V356, ["SPANS.csv", "QA.json"])
    check(not qa["approved"] and not qa["replace_current"] and len(qa["editions"]) == 3, "review status")
    for lang, x in qa["editions"].items():
        history.link(pins, root/version/f"ac1103_v356_comparison__{lang}.mp4", x["sha256"])
    transitions, = geo.readback(root, pins, title.OUT, V415, ["TRANSITIONS.csv"])
    exclusions, = title.audit.signed(root, pins, title.review.OUT, title.V414, "HOLDS.csv")
    check(len([u for u in exclusions if u["family"] == "ac1103" and u["status"] == "HOLD_REVIEW_AND_UPLOAD"]) == 3,
          "released unexpectedly")
    _, db, packs = title.audit.sources(root, pins)
    db["patch:1803"], = [x for x in geo.pinned(pins, root/geo.duo.OUT/"SOURCES.csv", title.SHARED)
                         if x["identity"] == "patch:1803"]
    limit = title.review.six.limit
    _, buses = limit.mix.read_sound_divide_values(binary, {3451, 4025})
    findings, paths, sources = [], [], []
    for event, (scene, slot, request) in EVENTS.items():
        e, = [x for x in events if x["event"] == event]
        records = layers_for(event, runtime["events"][event], locks["events"][event], e["code"],
                             cuts, hosts, slots, archives)
        paths.extend(records)
        effect, = [x for x in records if x["scene"] == scene]
        source = assets[request]
        hit, = [x for x in sites if x["event"] == event]
        check(hit["host"] == effect["host"] and hit["request"] == request and
              int(hit["sound_id"]) == source["sound_id"] and
              int(hit["frame"]) == int(hit["cut_offset"]) == effect["blank"] and
              hit["bus"] == source["bus"] == limit.mix.VOLUME_BUS[buses[source["sound_id"]]] == "SE", "request")
        parts = sorted([x for x in layers if x["event"] == event and x["role"] == "secondary"],
                       key=lambda x: int(x["first"]))
        ids = []
        for x in parts:
            keys, _, _, stats = title.inspect_source(db, packs, x)
            check(x["host"] == effect["host"] and int(x["first"]) == effect["blank"]+len(ids) and
                  int(x["end"])-int(x["first"]) == len(keys), "gapped movie reference")
            ids.extend(keys)
            sources.append(dict(event=event, **stats))
        path = Path(source["path"])
        history.link(pins, path, source["sha256"])
        wave = limit.audio(path)
        check(len(wave) == source["samples"] == sc.cb.base.ogg_samples(path.read_bytes()), "audio samples")
        now, = [x for x in spans if x["event"] == event]
        before, = [x for x in older if x["event"] == event]
        old, = [x for x in held if x["event"] == event]
        offset, frames = int(now["start_frame"]), int(now["frames"])
        check(before["frames"] == now["frames"] and not int(now["source_first"]) and
              int(now["end_frame_exclusive"]) == offset+frames and old["request"] == request and
              int(old["sample"]) == (int(before["start_frame"])+effect["blank"])*1600 and
              old["observed_start"] == old["observed_stop"] == old["auto_add"] == "False", "comparison drift")
        item = bounds(records[0]["local_cut"], effect["blank"], effect["local_cut"], frames, ids, wave)
        check(int(old["beyond_edit"]) == item["raw_audio_over_edit"], "different sound endpoint")
        if request == "1040":
            baseline, = [x for x in transitions if x["event"] == event]
            check(int(baseline["picture_past_primary"]) == item["primary_overrun"] and
                  source["sha256"] == baseline["sound_sha256"], "wrong darkening result")
        findings.append(dict(event=event, scene=scene, routes=e["routes"], request=request,
                             reference_offset=offset, effect_slot=slot, **item))
    check([(x["beyond_edit_frames"], x["unique_outside_edit_window"], x["signal_over_edit"]) for x in findings]
          == [(50, 45, 0), (0, 0, 44672)], "different reference tails")
    report = dict(checked_native=len(proof), session_metadata_pid=runtime["target_pid"],
                  scene_capture_utc=runtime["captured_utc"], lock_capture_utc=locks["captured_utc"],
                  primary_slots=[5, 35], scene_pairings=len(findings), motion_keys=len(paths),
                  secondary_policy="CONCURRENT_LAYER_IF_ACCEPTED_NOT_APPENDED", hold_group=2,
                  status="STATIC_AND_RUNTIME_DEFINITIONS_ONLY", observed_playback=False,
                  actual_stop_known=False, media_changed=False, upload=False, approved=False)
    return title.audit.legacy.br.speech.previous.policy.outputs(report, pins, BOUNDS=findings, PROJECT=paths,
                                                               SOURCES=sources, NATIVE=proof)


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
