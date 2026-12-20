"""Negative controls: 20 legacy ac5102 screen plans vs current dual-stream sibling evidence."""
import argparse
from collections import Counter
import json
from pathlib import Path, PureWindowsPath
import subprocess

from . import audit_ac5102_picture_clocks as clocks
from . import composition_contract as contract
from .audit_final_media_history import check, sha
from .render_event_manifest import frame_at_ms

geo, sel, base, audio = clocks.geo, clocks.sel, clocks.base, clocks.audio
cmd = audio.commands
OUT = "ac5102_legacy_screen_review_v460_20261216"
V457 = "FB61F603239A2AF90A15F28D7C4A74C870C49D782084F47D88F3FA9E6FFC18F5"
MANIFESTS = "79DC668ED89E8788FDF68A540F5B4F4EB8D2906613F2FA90769A8767B15B33DA"
RECEIPTS = "B22E403978BEF56BD18346849A195A8B0B70A77304244FB153F760DD358EE392"
PLANS = "E8F4B16E1483D7108903D10C4B643B92F2391B737BC57BCFC6FC8FCE2FFA97FA"
CANDIDATE = "validation_outputs_v18_clean_story_ac5102_003_candidate"
BATCH = "validation_outputs_v18_clean_story_ac5102_safe_shape_batch"
KINDS = ("without_subtitles", "with_subtitles", "subtitles")


def records(paths, pins, expected):
    # Digest of the ordered list of uppercase JSON file digests, never an unordered folder scan.
    hashes = [audio.history.link(pins, z) for z in paths]
    check(sha("".join(hashes).encode("ascii")) == expected, "different v18 inputs")
    return [json.loads(path.read_bytes()) for path in paths]


def old_root(root, event):
    return root/(CANDIDATE if event == "ac5102_003" else BATCH)/event


def count_video(path, receipt):
    video, = [z for z in receipt["streams"] if z["codec_type"] == "video"]
    result = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
         "stream=codec_name,width,height,r_frame_rate,nb_frames,nb_read_frames,duration", "-of", "json", str(path)],
        timeout=45))
    stream, = result["streams"]
    check(all(stream[k] == video[k] for k in ("codec_name", "width", "height", "r_frame_rate", "duration"))
          and stream["nb_frames"] == stream["nb_read_frames"] and
          (stream["width"], stream["height"], stream["r_frame_rate"]) == (416, 232, "30/1"), "v18 probe changed")
    return int(stream["nb_read_frames"])


def verify_old(root, pins, receipt, published):
    event = receipt["event"]
    out = []
    for kind in KINDS:
        # Never follow old absolute A: paths; use only the expected basename under the bound D: event.
        expected = event+{"with_subtitles": "__subtitles.mp4", "without_subtitles": ".mp4",
                          "subtitles": ".srt"}[kind]
        check(PureWindowsPath(receipt[kind]).name == expected, "renamed legacy artifact")
        folder = old_root(root, event)
        path = folder/kind/expected
        check(path.resolve(strict=True).is_relative_to(root.resolve(strict=True)), "unexpected external source")
        digest = audio.history.link(pins, path, receipt["sha256"][kind])
        check(digest not in published, "old screen candidate leaked into first watch")
        n = count_video(path, receipt["probe_"+kind]) if kind != "subtitles" else None
        out.append(dict(event=event, edition=kind, frames=n, sha256=digest, path=str(path),
                        disposition="REFERENCE_ONLY", human_approved=False))
    check(out[0]["frames"] == out[1]["frames"], "different edition lengths")
    return out


def intervals(visual, sibling_start, body_end, actual):
    check(0 <= sibling_start < body_end <= visual and visual-sibling_start == 25 and actual > 0,
          "different attack key")
    return dict(parent_frames=visual, overlap=body_end-sibling_start, background_only=visual-body_end,
                recorded_frames=actual, short_by=max(0, visual-actual), beyond=max(0, actual-visual))


def reject(plan, old, clips, event):
    check(old["event"] == plan["event"] == event and old["composition_plan"] == plan and
          old["quality_gates"]["ready"] and old["quality_gates"]["composition_resolved"] and
          old["video_composition_model"] == plan["model"] == "timed_full_frame_layers", "plan changed")
    check([x["role"] for x in plan["clips"]] == ["background", "loop_background", "screen_overlay"] and
          plan["clips"][2]["blend_mode"] == "screen", "different hypothesis")
    for actual, item, ref in zip(old["clips"], plan["clips"], clips, strict=True):
        check(actual["dgm_name"] == item["dgm_name"] == ref["name"] and
              frame_at_ms(actual["event_start_ms"], "30/1") == frame_at_ms(item["start_ms"], "30/1") == int(ref["first"])
              and frame_at_ms(actual["event_end_ms"], "30/1") == int(ref["end"]) and
              ref["slot"] == "5" and ref["renderer_state"] == "1" and ref["blend"] == "0", "wrong source or key")
    try:
        contract.require_resolved_movie_clock(old)
    except RuntimeError as exc:
        check(contract.ATTACK_HOLD in str(exc), "unrelated gate")
    else:
        raise ValueError("stale READY allowed")


def proof(inputs, event, clips, info, overlap, route, outputs):
    plan, old, receipt = inputs
    reject(plan, old, clips, event)
    first, tail, background = clips
    n = int(info["frames"])
    start, finish = int(background["first"]), int(tail["end"])
    audit = intervals(n, start, finish, outputs[0]["frames"])
    check(info["event"] == route["col_4"] == receipt["event"] == event and not route["col_7"] and
          info["positions"] == route["row"]+":4" and info["signal"] == "@MCB" and int(info["signal_at"])+1 == start and
          [x["order"] for x in clips] == ["0", "0", "1"] and int(first["first"]) == 0 and
          first["end"] == tail["first"] and int(background["end"]) == n and
          first["host_flags"] == tail["host_flags"] == "[0, 3, 0]" and
          background["host_flags"] == "[0, 2, 1]" and
          int(overlap["first"]) == start and int(overlap["end"]) == finish and
          overlap["resolved_order"] == "False" and int(overlap["different_yuv_alpha"]) == finish-start and
          frame_at_ms(plan["duration_ms"], "30/1") == n and
          old["render_duration_ms"] == receipt["render_duration_ms"], "clock or order scope changed")
    return dict(event=event, row=route["row"], preparation=route["col_2"], signal_at=info["signal_at"],
                character_start=first["source"], character_tail=tail["source"], background=background["source"],
                sibling_start=start, finite_character_end=finish, **audit,
                legacy_target_ms=old["render_duration_ms"], legacy_extension=old["video_extension_policy"],
                status=contract.ATTACK_HOLD, render_allowed=False)


def match_pairs(matches, review, files):
    index = geo.keyed(review, "event")
    groups = sel.grouped(files)
    result = []
    for item in matches:
        a, b = item["members"].split("|")
        x, y = index.pop(a), index.pop(b)
        check(bool(x["preparation"]) != bool(y["preparation"]) and
              item["same_empty_slot_layout"] == item["remove_allowed"] == "False" and
              {k: v for k, v in x.items() if k not in ("event", "row", "preparation")} ==
              {k: v for k, v in y.items() if k not in ("event", "row", "preparation")} and
              [(z["edition"], z["sha256"]) for z in groups[a]] == [(z["edition"], z["sha256"]) for z in groups[b]],
              "legacy pair differs")
        result.append(dict(events=a+"|"+b, rows=x["row"]+"|"+y["row"], background=x["background"],
                           parent_frames=x["parent_frames"], finite_character_frames=x["finite_character_end"],
                           background_frames=25, order_sensitive=x["overlap"],
                           unique_background_if_drawn_last=25, unique_background_if_drawn_first=x["background_only"],
                           legacy_mp4_pair_identical=True, drop_context=False))
    check(not index, "unpaired events")
    return result


def build(root):
    pins = {}
    events, layers, native, matches, routes = geo.readback(
        root, pins, sel.OUT, audio.prompts.V452,
        ["EVENTS.csv", "FIRST_CYCLE_LAYERS.csv", "NATIVE_SOURCES.csv", "MATCH_CANDIDATES.csv", "ROWS.csv"])
    controls, tests = geo.readback(root, pins, clocks.OUT, V457, ["ORDER_SENSITIVITY.csv", "SOURCE_TESTS.csv"])
    names = sorted(x["event"] for x in controls)
    check(len(names) == 20 and set(names) == contract.ATTACK_EVENTS, "different legacy event gate")
    meta, scope = geo.readback(root, pins, "native416_draw_inventory_v451_20261215", cmd.V451,
                               ["SUMMARY.json", "FAMILY_SCOPE.csv"])
    fn = "02_全部67个版本.csv"
    published = geo.pinned(pins, Path(meta["delivery"])/fn, meta["index_sha256"][fn])
    check(geo.keyed(scope, "family")[sel.F]["status"] == "AUDIENCE_CODE_AUDIT" and len(published) == 67,
          "current scope changed")
    first_watch = {x["SHA256"] for x in published}
    plans = records([Path(__file__).with_name("composition_plans")/(z+".json") for z in names], pins, PLANS)
    old = records([root/"production_manifests_v18/events"/(z+".json") for z in names], pins, MANIFESTS)
    receipts = records([old_root(root, z)/"render_manifest.json" for z in names], pins, RECEIPTS)
    selected = geo.keyed([x for x in routes if x["col_4"] in names], "col_4")
    scenes, siblings = geo.keyed(events, "event"), geo.keyed(controls, "event")
    per_event, sources = sel.grouped(layers), geo.keyed(native, "identity")
    bound = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", base.sc.BINDINGS)
    known = {x["mp4_sha256"]: x["name"] for x in bound if x["name"] in contract.ATTACK_BACKGROUNDS.values()}
    check(known == contract.ATTACK_BACKGROUNDS and len(known) == 10, "source bindings changed")
    opaque = {x["source"] for x in tests if x["role"] == "OPAQUE_ORDER_PROBE" and x["alpha_min"] == "255"}
    review, files, bg, body = [], [], set(), set()
    for event, plan, manifest, receipt in zip(names, plans, old, receipts, strict=True):
        check(receipt["event"] == event, "receipt event mismatch")
        loaded = verify_old(root, pins, receipt, first_watch)
        files.extend(loaded)
        clips = per_event[event]
        row = proof((plan, manifest, receipt), event, clips, scenes[event], siblings[event], selected[event], loaded)
        review.append(row)
        for part in clips:
            ident = part["source"]
            src = sources[ident]
            check(src["frames"] == src["distinct_frames"] and src["shared_frames"] == "0" and
                  int(src["frames"]) == int(part["end"])-int(part["first"]), "different source coverage")
            uses = set(src["events"].split("|"))
            if part["order"] == "1":
                check(not src["legacy"] and ident in opaque and part["name"] in known.values() and
                      len(uses) == 2 and uses <= contract.ATTACK_EVENTS, "unexpected background reuse")
                bg.add(ident)
            else:
                check(src["legacy"] == "v46" and len(uses & contract.ATTACK_EVENTS) == 2 and
                      len(uses) == 6 and all(int(scenes[e]["buttons"]) for e in uses-contract.ATTACK_EVENTS),
                      "different character coverage")
                body.add(ident)
    pairs = match_pairs(matches, review, files)
    media = [z for z in files if z["edition"] != "subtitles"]
    check(len(pairs) == 10 and len(body) == 20 and len(bg) == 10 and len(media) == 40 and
          len({x["sha256"] for x in media}) == 20, "source or delivery population changed")
    report = dict(events=len(review), old_mp4=len(media), distinct_old_mp4=len({x["sha256"] for x in media}),
                  identical_pairs=len(pairs), screen_plans_rejected=len(review), leaked_exact_hashes=0,
                  totals_per_edition={k: sum(x[k] for x in review)
                                      for k in ("parent_frames", "recorded_frames", "short_by", "beyond",
                                                "overlap", "background_only")},
                  unique_character_source_frames=sum(int(sources[x]["frames"]) for x in body),
                  unique_background_source_frames=sum(int(sources[x]["frames"]) for x in bg),
                  unique_background_hidden_if_first=sum(x["order_sensitive"] for x in pairs),
                  human_approved=False, render_allowed=False, upload=False, draw_order_proven=False,
                  scope="Old MP4 hashes and decoded frame counts; not a visual acceptance or game exit claim.")
    return base.policy.outputs(report, pins, REVIEW=review, FILES=files, PAIRS=pairs)


def run(root, mode):
    docs = build(root)
    cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
