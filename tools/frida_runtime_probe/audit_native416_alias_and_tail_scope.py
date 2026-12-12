"""Resolve v321's non-chapter sites; compare raw media spans with cut clocks.

An editorial alias is not a promise of identical game control flow. Never
use these lengths as an implicit hold, loop, or crop instruction.
"""
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_scene_clocks as census
from . import audit_native416_secondary_audio as secondary
from . import repair_native416_limiter_clock as fx
from . import report_final_media_history as history
from .audit_final_media_history import check
from .audit_native416_shared_endings import pinned

OUT = "native416_alias_tail_scope_v323_20261213"
ALIASES = "9CA86AA52D056A3B285B7683127109747998E455D2647E7FBBEF9B304F8B4585"
MATCHES = "7F63E995E093913E0382E8EAE8F48A9F14745C628013251F29516F918569523D"
QA = "368D34D804EF8F93DA4F66538C68AC4C1A59A27FCE8E3EC497CF1413F62022D5"


def fingerprint(table, columns):
    keys = columns.split()
    result = defaultdict(Counter)
    for x in table:
        result[x["event"]][tuple(x[k] for k in keys)] += 1
    return result


def aliases(root, pins, tables, direct, components):
    events, hosts, layers, extra, _ = tables
    info = {x["event"]: x for x in events if x["family"] == "ac4902"}
    matches = pinned(pins, root/secondary.OUT/"MATCHES.csv", MATCHES)
    omitted = [x for x in matches if x["state"] == "NO_DIRECT_CHAPTER"]
    plan = pinned(pins, root/"no_bgm_editions_v191_ac4902_exhaustive_native416_20260824"/
                  "manifests/PRODUCTION_MANIFEST.json", ALIASES)
    alias, retained = plan["complete_presentation_aliases"], plan["ordered_events"]
    check(len(retained) == len(set(retained)) == 48 and len(alias) == 16 and
          set(retained) | set(alias) == set(info) and set(alias.values()) <= set(retained)
          and len(info) == 64, "incomplete alias partition")
    marks = [
        fingerprint(hosts, "role cut_offset cut_frames host sha256 start fields flags"),
        fingerprint(layers, "role source identity first end blend opacity xy"),
        fingerprint(extra, "role host request bus sample"),
        fingerprint(direct, "host request predicted_frame"),
        fingerprint(components, "request sound_id start_ms bus"),
    ]
    groups = []
    for k, target in alias.items():
        check(marks[0][k] and all(data[k] == data[target] for data in marks)
              and all(info[k][a] == info[target][a] for a in ("overlays", "secondary", "primary_index")),
              "editorial alias drift")
        flags = info[k]["control"], info[target]["control"]
        check(flags in (("", ""), ("", "10")), "new control")
        groups.append(dict(event=k, canonical=target, event_lock=flags[0], canonical_lock=flags[1],
                           host_count=marks[0][k].total(), same_authored_layers=True, same_authored_requests=True,
                           hold_control_difference=flags[0] != flags[1], single_session_claimed=False))
    edges = []
    for x in omitted:
        k = x["event"]
        if k in alias:
            target = alias[k]
            check(info[k]["control"] == info[target]["control"], "different lock on callback alias")
            match, = [row for row in matches if row["event"] == target and row["state"] == "EXACT_CUE"
                      and all(row[a] == x[a] for a in ("host", "scene", "frame", "request", "sha256", "aac_sha256"))]
            check(retained[int(match["chapter"])-1] == target, "wrong chapter destination")
            chapter, disposition = match["chapter"], "COVERED_BY_CHAPTER"
        else:
            check(k in {"ac7210_006", "ac7210_008"}, "unknown scope")
            dims = {(y["width"], y["height"]) for y in layers if y["event"] == k and y["role"] == "primary"}
            check(("512", "416") in dims and ("416", "232") not in dims, "unexpected 416 layer")
            target, chapter, disposition = "", "", "DEFER_512_NATIVE_CONTEXT"
        edges.append(dict(event=k, request=x["request"], host=x["host"], canonical=target, chapter=chapter,
                          disposition=disposition, insert=False))
    return groups, edges


def tails(root, pins, tables, direct, components):
    events, _, layers, _, scope = tables
    raws = {x["name"]: x for x in scope}
    ref = direct["inputs"]["callbacks"]
    names = {(x["z2d_name"], x["sound_request_id"]): x["ogg_name"]
             for x in pinned(pins, Path(ref["path"]), ref["sha256"])}
    qa = {x["event"]: x for x in pinned(pins, root/"validation_outputs_v16_ac0931_verified/full_qa_audit.csv", QA)}
    rows, audio = [], []
    for event in events:
        if event["family"] not in ("ac0906", "ac0931"):
            continue
        k = event["event"]
        layer, = [x for x in layers if x["event"] == k]
        raw = raws[layer["source"]]
        cut, frames = int(layer["cut_frames"]), int(layer["source_frames"])
        check(not event["secondary"] and layer["status"] == "STRUCTURAL_KEY" and layer["width"] == "416"
              and layer["identity"] == raw["identity"] and int(layer["first"]) == 0
              and int(layer["end"]) == frames and int(layer["layout_frames"]) == frames, "layer grid")
        sound, = [x for x in components if x["event"] == k]
        check(sound["bus"] == "SE" and int(sound["start_ms"]) == 0, "base SE")
        sources = [(sound["request"], "SE", 0, sound["ogg_name"])]
        for x in direct["callbacks"]:
            if x["event"] == k:
                check(x["bus"] == "VOICE" and x["motion"], "not an exact direct voice")
                sources.append((x["request"], "VOICE", x["predicted_frame"], names[x["host"], x["request"]]))
        ends = []
        for req, bus, frame, name in sources:
            check(Path(name).name == name and name.endswith(".ogg"), "unexpected OGG name")
            p = root.parent/"magireco_bili_fulltest_20260603/audio_assets/audio/ogg_raw"/name
            digest = history.link(pins, p)
            samples = census.cb.base.ogg_samples(p.read_bytes())
            end = frame*fx.SPF+samples
            ends.append(end)
            audio.append(dict(event=k, request=req, bus=bus, frame=frame, samples=samples, end_sample=end,
                              beyond_movie=max(0, end-frames*fx.SPF), beyond_cut=max(0, end-cut*fx.SPF),
                              path=str(p), sha256=digest))
        rows.append(dict(event=k, selectors=event["routes"], movie=raw["name"], sha256=raw["raw_sha256"],
                         parent_frames=cut, movie_frames=frames, parent_minus_movie=cut-frames,
                         audio_end_sample=max(ends), audio_over_movie=max(0, max(ends)-frames*fx.SPF),
                         audio_over_cut=max(0, max(ends)-cut*fx.SPF), voices=len(sources)-1,
                         previous_extension=qa.get(k, {}).get("video_extension_policy", ""),
                         state="HOLD_STOP_OR_EXTENSION_UNPROVEN", render_permission=False))
    return rows, audio


def audit(root):
    pins = {}
    tables = secondary.tables(root, pins, "EVENTS.csv", "HOSTS.csv", "LAYERS.csv", "SECONDARY.csv", "SOURCE_SCOPE.csv")
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", census.DIRECT)
    components = pinned(pins, root/census.COVER/"EVENT_COMPONENTS.csv", fx.COMPONENTS)
    groups, edges = aliases(root, pins, tables, direct["callbacks"], components)
    rows, audio = tails(root, pins, tables, direct, components)
    stats = dict(checked_aliases=len(groups), lock_differences=sum(x["hold_control_difference"] for x in groups),
                 indirect_sites=dict(Counter(x["disposition"] for x in edges)),
                 selector_cells=sum(len(x["selectors"].split("|")) for x in rows),
                 unique_raw_movies=len({x["sha256"] for x in rows}), events=len(rows),
                 voice_requests=sum(x["voices"] for x in rows), direct_and_base_audio=len(audio),
                 events_with_sound_past_movie=sum(x["audio_over_movie"] > 0 for x in rows),
                 events_with_sound_past_cut=sum(x["audio_over_cut"] > 0 for x in rows),
                 approval=False, render_permission=False)
    check(stats["lock_differences"] == 10 and stats["indirect_sites"] == dict(COVERED_BY_CHAPTER=8,
          DEFER_512_NATIVE_CONTEXT=2) and len(rows) == stats["unique_raw_movies"] == 12 and len(audio) == 28
          and stats["selector_cells"] == 18, "scope changed")
    return {"SUMMARY.json": history.json_bytes(stats), "INPUTS.json": history.json_bytes(pins),
            "ALIASES.csv": history.csv_bytes(groups), "INDIRECT.csv": history.csv_bytes(edges),
            "TAILS.csv": history.csv_bytes(rows), "AUDIO.csv": history.csv_bytes(audio)}


if __name__ == "__main__":
    secondary.run_cli(__doc__, OUT, audit)
