"""Recheck projected button clips and repeated predecessor states. Index only."""
import argparse
from collections import Counter
from fractions import Fraction
from importlib import import_module
from pathlib import Path

from . import audit_native416_legacy_layer_pts as old
from . import extract_gfdirection_project_viewport_authority as viewport
from .audit_final_media_history import check, sha
from .resolve_ac4903_exhaustive_authority import validate_renderer_authority

geo, history, ass = old.geo, old.history, old.ass
V370 = "C2684581F1703B5C3BC1B32599DB4237279FAC6F1A1C17EE877728C48E078ACB"
OUT = "native416_button_states_v371_20261213"
B = "ac4901_091"
H = ("event", "source_name", "parent_z2d", "event_start_frame", "event_end_frame_inclusive",
     "effective_renderer_state", "source", "owning_gdp_layer_index", "virtual_layer_rect_ltrb",
     "physical_viewport_crop_ltrb", "output_rect_xywh", "projection_recipe")


def intersect(rect, crop, dimensions):
    """Source and output EDGE coordinates, not rounded pixels or a resampling formula."""
    x0, y0, x1, y1 = rect
    left, top, right, bottom = crop
    w, h = dimensions
    a, b, c, d = max(x0, left), max(y0, top), min(x1, right), min(y1, bottom)
    check(c > a and d > b and min(w, h) > 0, "disjoint or invalid rectangle")
    source = (Fraction((a-x0)*w, x1-x0), Fraction((b-y0)*h, y1-y0),
              Fraction((c-x0)*w, x1-x0), Fraction((d-y0)*h, y1-y0))
    target = (Fraction((a-left)*416, right-left), Fraction((b-top)*232, bottom-top),
              Fraction((c-left)*416, right-left), Fraction((d-top)*232, bottom-top))
    return [a, b, c, d], [str(x) for x in source], [str(x) for x in target]


def resolved(doc, n, pins):
    paths = [Path(x["path"]) for x in doc["inputs"]]
    for path, item in zip(paths, doc["inputs"], strict=True):
        history.link(pins, path, item["sha256"])
    check(len(paths) == 6 and pins[str(paths[-1])] == geo.duo.abi.GAME, "unexpected renderer input")
    presentation, movie, cri, project, draw = [ass.ref(pins, item) for item in doc["inputs"][:-1]]
    report, raw = viewport.build_report(binary=paths[-1], apk=Path(project["source"]["apk_path"]))
    check(report == project and sha(raw) == project["source"]["asset_sha256"], "GDP drift")
    button = project["project"]["layers"][47]
    view = button["effective_viewport"]
    check(button["index"] == 47 and button["name"] == "ボタン"
          and [view[k] for k in ("left", "top", "width", "height")] == [0, 0, 1280, 1024],
          "wrong target buffer")
    family = old.GROUPS[n]
    module = import_module(".build_"+family+"_output_projection_authority", __package__)
    method = module.resolve if n == 25 else getattr(module, "resolve_"+family)
    fresh = method(presentation, movie, cri, project, validate_renderer_authority(draw, paths[-1]))
    fields = "layers_in_render_pass_order_under_to_top"
    legacy = geo.keyed(doc["events"], "event")
    check(len(fresh["events"]) == len(legacy) == len(doc["events"]), "event count drift")
    result = {}
    for event in fresh["events"]:
        key = event["event"]
        prior = legacy[key]
        check(key not in result and event["projection"] == prior["projection"]
              and event["projection"]["mode"] == "COMPOSE_VIRTUAL_THEN_EXACT_NORMAL_VIEWPORT_CROP_TO_NATIVE_416",
              "projection mode drift")
        selected = []
        for a, b in zip(event[fields], prior[fields], strict=True):
            if a["virtual_layer_rect_ltrb"] == a["physical_viewport_crop_ltrb"]:
                check(b["virtual_layer_rect_ltrb"] == b["physical_viewport_crop_ltrb"], "lost projected layer")
                continue
            check(all(a[k] == b[k] for k in H) and a["effective_renderer_state"] == 1
                  and a["owning_gdp_layer_index"] == 47 and a["physical_viewport_crop_ltrb"] == [128, 0, 1152, 576]
                  and a["output_rect_xywh"] == [0, 0, 416, 232], "unexpected button")
            selected.append(a)
        if selected:
            check(len(selected) == len(event[fields]) == 2, "partial event")
            result[key] = selected
    return result


def route_positions(routes, states, selected):
    alias = {x["event"]: x["canonical_event"] for x in routes["canonicalization"]}
    check(len(alias) == len(routes["canonicalization"]), "repeated event")
    positions = []
    seen, used = set(), set()
    for row in routes["routes"]:
        seq = row["event_sequence"]
        targets = row.get("canonical_route_state_sequence", row.get("canonical_presentation_sequence"))
        for j, (e, unit) in enumerate(zip(seq, targets, strict=True)):
            check(alias[e] == unit.split("@")[0] and unit in states, "unmapped route")
            used.add(unit)
            if e not in selected:
                continue
            prev = states[unit].get("underlay_unit_id", "")
            if e == B:
                check(j > 0 and prev and targets[j-1] == prev and unit == B+"@"+prev,
                      "lost route predecessor")
            else:
                check(not prev and "@" not in unit, "unexpected inherited picture")
            seen.add(e)
            positions.append(dict(route=row["route_index"], position=j, original=e, unit=unit,
                                  underlay=prev, route_alias=e != alias[e]))
    check(seen == set(selected) and used == set(states), "missing route or unknown unit")
    return positions


def projection_rows(n, parts, selected, positions, units):
    rows = []
    usage = Counter(x["unit"] for x in positions)
    for key, count in sorted(usage.items()):
        p = parts[key]
        base = selected[p["event"]]
        log = Path(units[key]["command"]).read_text(encoding="utf-8-sig")
        graph = log.split(" -filter_complex ", 1)[1].split("[v]", 1)[0]+"[v]"
        check(sha(graph.encode()) == units[key]["old_graph_sha"] and "crop=" not in graph
              and graph.count("scale=416:232:flags=lanczos") == 2 and graph.count("overlay=0:0:") == 2,
              "not the legacy full-surface scaling graph")
        for layer in p["layers"]:
            fresh, = [x for x in base if x["source_name"] == layer["source_name"]]
            check(all(fresh[k] == layer[k] for k in H), "edit projection drift")
            src = fresh["source"]
            rect, crop = fresh["virtual_layer_rect_ltrb"], fresh["physical_viewport_crop_ltrb"]
            clipped, src_box, dest_box = intersect(rect, crop, (src["width"], src["height"]))
            check(clipped == fresh["clipped_virtual_layer_rect_ltrb"]
                  and (clipped != crop) == bool(p.get("underlay_unit_id")), "wrong underlay")
            rows.append(dict(group=n, unit=key, source=fresh["source_name"], sha256=src["sha256"],
                             route_uses=count, virtual=rect, clipped=clipped, source_edges=src_box,
                             output_edges=dest_box, underlay=p.get("underlay_unit_id", ""),
                             old_graph=units[key]["old_graph_sha"], decision="FULL_FRAME_SCALE_NOT_VIEWPORT"))
    return rows


def end_state(part):
    end = part["presentation_frames"]-1
    last = [(layer, s) for layer in part["layers"] for s in layer["loop_aware_render_segments"]
            if s["event_start_frame"] <= end <= s["event_end_frame_inclusive"]]
    check(len(last) == 1, "ambiguous foreground")
    layer, segment = last[0]
    src = layer["source"]
    check(layer["virtual_layer_rect_ltrb"] == layer["physical_viewport_crop_ltrb"] and
          layer["effective_renderer_state"] == 1 and segment["source_progression"] == "increment_1" and
          segment["source_name"] == layer["source_name"], "ambiguous clock")
    idx = segment["source_start_frame"] + end - segment["event_start_frame"]
    check(idx == segment["source_end_frame_inclusive"] < src["frame_count"], "wrong terminal movie frame")
    return src["sha256"], idx


def sound_signature(cues, unit, start, end, pins):
    result = []
    for q in cues:
        first, count = q["destination_sample"], q["samples"]
        if first >= end*1600 or first+count <= start*1600:
            continue
        check(q["unit"] == unit and first == start*1600 and first+count <= end*1600 and q["policy"] == "complete"
              and q["basis"] == ass.PARENT["ac4901"], "unproven sample or crossover")
        history.link(pins, Path(q["source"]), q["sha256"])
        result.append((q["bus"], q["request"], q["sound_id"], first-start*1600, count, q["sha256"]))
    check(sorted(x[:3] for x in result) == [("SE", 451, 1070), ("VOICE", 2439, 15100)], "button mix")
    return sorted(result)


def confirm_schedule(part, loops):
    event = loops[part["event"]]
    schedule, = event["parent_z2d_schedules_in_gfdirection_order"]
    segments = sorted((s for l in part["layers"] for s in l["loop_aware_render_segments"]),
                      key=lambda x: x["segment_index"])
    check(schedule["render_segments"] == segments and schedule["motion_mode"] == 3 and
          schedule["active_event_start_frame"] == 0 and
          event["presentation_frame_count"] == part["presentation_frames"] == 142, "button loop binding")
    actual = (schedule["active_event_end_frame_inclusive"], schedule["loop_extension_frames"],
              schedule["scene_loop_frame"])
    check(actual == ((83, 0, 36) if part["event"] == B else (141, 62, 30)), "parent clock drift")


def identify(parts, chapters, mix, units, pages, pins, errors, loops):
    results = []
    groups = {}
    for c in chapters:
        key = c["unit_id"]
        if c["event"] != B:
            continue
        item = parts[key]
        prev = item["underlay_unit_id"]
        parent = parts[prev]
        confirm_schedule(item, loops)
        confirm_schedule(parent, loops)
        check(item["composition_semantics"] == "overlay_on_exact_predecessor_final_composed_frame"
              and key == B+"@"+prev, "missing parent")
        digest, idx = end_state(parent)
        paths = [Path(l["source"]["path"]) for l in parent["layers"]]
        for path, layer in zip(paths, parent["layers"], strict=True):
            history.link(pins, path, layer["source"]["sha256"])
        fixed = old.ordinal(old.rebuild(27, parent, parts), len(paths), 0)
        raw = old.render(paths, fixed, parent["presentation_frames"], errors)
        check(sha(raw) == units[prev]["ordinal_yuv_sha"], "changed predecessor pixels")
        end_hash = sha(raw[-1])
        del raw
        start, end = c["start_frame"], c["end_frame_exclusive"]
        sounds = sound_signature(mix["cues"], key, start, end, pins)
        page, = [x for x in pages if x["unit"] == key]
        caption, = item["subtitles"]
        text = (int(page["new_start"])-start, int(page["new_end"])-start, page["ja"], page["zh"])
        check(text == (0, 30, caption["ja"], caption["zh"]) and page["recording"] == sounds[1][-1]
              and page["basis"] == caption["timing_evidence"] == ass.PARENT["ac4901"], "page drift")
        normalized = {k: item[k] for k in ("event", "presentation_frames", "layers", "retained_audio",
                                            "subtitles", "non_movie_text_z2d_nodes", "runtime_symbolic_nodes")}
        common = sha(history.json_bytes([normalized, sounds, text]))
        sig = sha(history.json_bytes([common, digest, idx, end_hash]))
        canonical = groups.setdefault(sig, key)
        results.append(dict(unit=key, predecessor=prev, start=start, frames=end-start, parent_movie_sha=digest,
                            parent_movie_index=idx, parent_pixels=end_hash, all_button_inputs=common,
                            source_signature=sig, old_composite=units[key]["old_yuv_sha"],
                            final_decode=units[key]["published_sha"], representative=canonical,
                            classification="MODEL_ALIAS" if canonical != key else "KEEP_STATE"))
    return results


def edit_plan(chapters, states, positions):
    aliases = {x["unit"]: x["representative"] for x in states if x["classification"] == "MODEL_ALIAS"}
    check(len(aliases) == len(states)-len({x["source_signature"] for x in states})
          and not set(aliases.values()) & aliases.keys(), "invalid alias chain")
    timeline, kept = [], set()
    cursor = 0
    for c in chapters:
        key = c["unit_id"]
        if key in aliases:
            check(c["event"] == B and aliases[key] in kept, "removing non-button or missing representative")
            continue
        frames = c["end_frame_exclusive"]-c["start_frame"]
        check(key not in kept and frames > 0, "invalid timeline")
        timeline.append(dict(unit=key, old_start=c["start_frame"], old_end=c["end_frame_exclusive"],
                             proposed_start=cursor, proposed_end=cursor+frames))
        kept.add(key)
        cursor += frames
    for x in positions:
        key = x["unit"]
        x["proposed_button"] = aliases.get(key, key)
        check(x["proposed_button"] in kept and (not x["underlay"] or x["underlay"] in kept),
              "lost route or preceding scene")
    return timeline


def verify_all_routes(routes, states, timeline, cues, pages):
    alias = {x["unit"]: x["representative"] for x in states}
    kept = {x["unit"] for x in timeline}
    rows, covered = [], set()
    for row in routes:
        src = row["canonical_route_state_sequence"]
        dst = [alias.get(x, x) for x in src]
        check(set(dst) <= kept and len(dst) == len(row["event_sequence"]), "incomplete route")
        rows.append(dict(route=row["route_index"], events=">".join(row["event_sequence"]),
                         prior=">".join(src), proposed=">".join(dst)))
        covered.update(dst)
    check(len(rows) == len({x["route"] for x in rows}) == 162 and covered == kept, "unvisited route")
    joins = []
    for left, right in zip(timeline, timeline[1:]):
        a, b = left["old_end"], right["old_start"]
        if a == b:
            continue
        check(a < b and left["proposed_end"] == right["proposed_start"], "inverted edit")
        for frame in (a, b):
            check(not any(q["destination_sample"] < frame*1600 < q["destination_sample"]+q["samples"]
                          for q in cues), "audio crosses join")
            check(not any(int(q["new_start"]) < frame < int(q["new_end"]) for q in pages
                          if q["family"] == "ac4901"), "caption crosses join")
        joins.append(dict(before=left["unit"], after=right["unit"], skipped_start=a, skipped_end=b,
                          new_frame=left["proposed_end"]))
    check(sum(x["skipped_end"]-x["skipped_start"] for x in joins) == 1846, "unaccounted skip")
    return rows, joins


def audit(root):
    pins = {}
    units, sources, bindings = geo.readback(root, pins, old.OUT, V370, ["UNITS.csv", "SOURCE_CLOCKS.csv",
                                                                       "INPUTS.json"])
    pages, = geo.readback(root, pins, ass.OUT, old.V369, ["PAGES.csv"])
    primary, index = ass.indexes(root, pins)
    errors = {row["sha256"] for row in sources if row["elementary_replay"] == "MATCH_BOTH"}
    mapped, locations, states, timeline = [], [], [], []
    stats = []
    for n in range(25, 29):
        if n == 28:
            media = [x for x in index if x["review_group_id"] == primary[27]["review_group_id"]]
            parts, sound = old.speech.previous.evidence(primary[27], media, pins)
            folder = Path(sound["source_evidence"]["path"]).parent/"manifests"
        else:
            _, _, mix, _, scripts, chapters, parts, _ = ass.evidence(primary, index, n, pins)
            folder = scripts["ja"].parent
        path = folder/"PRODUCTION_MANIFEST.json"
        doc = geo.pinned(pins, path, bindings[str(path)])
        route = ass.ref(pins, doc["inputs"]["route_authority"])
        visual = ass.ref(pins, doc["inputs"]["visual_authority"])
        selected = resolved(visual, n, pins)
        positions = route_positions(route, parts, selected)
        records = geo.keyed([x for x in units if int(x["group"]) == n], "unit")
        rows = projection_rows(n, parts, selected, positions, records)
        if n == 27:
            bad = {Path(l["source"]["path"]) for p in parts.values() for l in p["layers"]
                   if l["source"]["sha256"] in errors}
            loop = ass.ref(pins, doc["inputs"]["loop_authority"])
            check(loop["exact_slot_binary"]["sha256"] == geo.duo.abi.GAME, "wrong build")
            states = identify(parts, chapters, mix["mix"], records, pages, pins, bad,
                              geo.keyed(loop["events"], "event"))
            timeline = edit_plan(chapters, states, positions)
            routes, joins = verify_all_routes(route["routes"], states, timeline, mix["mix"]["cues"], pages)
        else:
            for x in positions:
                x["proposed_button"] = x["unit"]
        locations.extend(dict(group=n, **x) for x in positions)
        mapped.extend(rows)
        stats.append(dict(group=n, family=old.GROUPS[n], routes=len(route["routes"]),
                          original_buttons=len(selected), positions=len(positions), layer_uses=len(rows),
                          units=len({x["unit"] for x in positions}),
                          recipe_count=len({x["proposed_button"] for x in positions})))
    check(len(states) == len({x["predecessor"] for x in states}) == 18 and
          len({x["all_button_inputs"] for x in states}) == 1 and len(mapped) == 60 and len(locations) == 126,
          "unexpected coverage")
    counts = {k: len({x[k] for x in states}) for k in (
        "source_signature", "parent_pixels", "old_composite", "final_decode")}
    check(counts["source_signature"] == counts["parent_pixels"] == 5 and len(timeline) == 207,
          "state distinction drift")
    for name, digest in pins.items():
        if name in bindings:
            check(digest == bindings[name], "changed v370 input")
    total = timeline[-1]["proposed_end"]
    summary = dict(status="INTERNAL_GEOMETRY_AND_DUPLICATE_AUDIT", **counts, route_rows=sum(s["routes"] for s in stats),
                   button_positions=len(locations), layers=len(mapped), button_movie_hashes=len({x["sha256"] for x in mapped}),
                   button_edits=sum(s["units"] for s in stats), source_events=sum(s["original_buttons"] for s in stats),
                   predecessor_states=len(states), conditional_duplicate_edits=len(states)-counts["source_signature"],
                   old_frames=35654, proposed_frames=total, conditional_reduction_frames=35654-total,
                   ac4901_routes=len(routes), ac4901_new_joins=len(joins),
                   conditional_reduction_seconds=round((35654-total)/30, 6), proposed_units=len(timeline),
                   gate="Route order does not prove cross-event framebuffer carry. Recheck parent, joins, PCM and ASS.",
                   publication=False, human_approved=False, prior_media_modified=False, review_changes=0)
    return old.speech.previous.policy.outputs(summary, pins, FAMILIES=stats, BUTTON_PROJECTION=mapped,
                                              BUTTON_ROUTES=locations, UNDERLAYS=states, CONDITIONAL_EDIT=timeline,
                                              AC4901_ROUTES=routes, CONDITIONAL_JOINS=joins)


def run(root, mode):
    report = audit(root)
    if mode == "save":
        (root/OUT).mkdir(exist_ok=True)
        history.save(root/OUT, report)
    if mode != "preflight":
        check(all((root/OUT/k).read_bytes() == v for k, v in report.items()), "button evidence drift")
    print(report["SUMMARY.json"].decode(), sha(report["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
