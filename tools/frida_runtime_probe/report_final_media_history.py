"""Bind decoded MP4 findings to owner receipts, historical timelines and current chapters."""
import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_final_media_history as qa
from .audit_final_media_history import check, read, file_sha256, sha
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import read_plan
from .measure_native416_overlap_audio import SCREEN_SHA, match_position
from .resolve_ac7206_event_audio_authority import read_sound_divide_values, VOLUME_BUS

PLAN = Path(__file__).parent / "series_proposals/native416_authoritative_longform_review_hub_v19_20261212.json"
HOLD = {"ac0921", "ac6003", "ac6004", "ac6005", "ac7204"}
P14 = "934FA5C26CE646169F2EC4CE9059B436CA8A07E6FD02950F23E4364E3C41AFC0"
PINS = {
    "P11": "B16568E3067E8458C6C946904F29FAD6BFEEDDCB39B1F656C9B705CC595BCBDC",
    "P13": "B33E67AC183107D7E82EACE725019E1A1859F8112D9A6328095426FBDA52462C",
    "P14": P14,
    "P24": "C16B4E6CE4D1F4ED7A97BF2ACD18F2B9E67AC1EA40763214AEE7FCA30EEB7BB5",
}


def link(blob, path, digest=None):
    if str(path) not in blob:
        blob[str(path)] = file_sha256(path)
    if digest:
        check(blob[str(path)] == digest.upper(), f"binding drift: {path}")
    return blob[str(path)]


def score(a, b):
    check(len(a) == len(b) > 0, "unequal or empty PCM windows")
    aa, bb, ab = 0., 0., 0.
    for i in range(0, len(a), 48000):
        x, y = (v[i:i+48000].astype(np.float64) for v in (a, b))
        aa += np.sum(x*x)
        bb += np.sum(y*y)
        ab += np.sum(x*y)
    if not aa or not bb:
        return "both_silent" if not aa and not bb else "one_silent"
    return round(float(ab / np.sqrt(aa*bb)), 6)


def hits(info):
    return {s: z for s, z in info["references"].items() if z["score"] >= qa.THRESHOLD}


def current_checks(items, results):
    families = defaultdict(dict)
    for h, row in items.items():
        f, e = row["family"], row["edition"]
        check(e not in families[f] and f not in HOLD, f"duplicate/forbidden: {f}:{e}")
        families[f][e] = h
        q = results[h]
        check((q["width"], q["height"], q["fps"], q["codec"], q["audio_codec"], q["channels"], q["rate"])
              == (416, 232, "30/1", "h264", "aac", 2, 48000), f"current streams: {h}")
        check(q["frames"] == q["decoded"] == q["declared"] == int(row["frame_count"]), f"length: {h}")
        check(row["audio_profile"] in {"no_bgm", "silent"}, f"wrong profile: {h}")
        check(row["audio_profile"] != "silent" or not q["peak"], f"silent contract: {h}")
    for f, editions in families.items():
        check(set(editions) in ({"none"}, {"material"}, {"none", "ja", "zh"}), f"editions: {f}")
        tracks = [results[h] for h in editions.values()]
        check(len({(q["frames"], q["pcm_sha256"]) for q in tracks}) == 1, f"timeline/PCM drift: {f}")
        if len(tracks) == 3:
            check(all(q["peak"] for q in tracks) and len({q["video_sha256"] for q in tracks}) == 3,
                  f"silent or identical editions: {f}")
    return families


def video_deviation(path):
    raw = json.loads(qa.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=time_base:packet=pts", "-of", "json", str(path)]))
    tick = qa.Fraction(raw["streams"][0]["time_base"])
    times = sorted(int(p["pts"]) for p in raw["packets"])
    return round(max(abs(30*p*tick.numerator - i*tick.denominator) for i, p in enumerate(times))
                 * 1000 / (30*tick.denominator), 6)


def family_manifest(entries, digest):
    for _, _, path, _ in entries:
        if path.parent.name != "video":
            continue
        for name in ("family_editions_manifest.json", "chapter_review_manifest.json"):
            p = path.parents[1] / "manifests" / name
            if p.is_file():
                obj = read(p)
                if any(v.get("sha256", "").upper() == digest for k, v in obj["artifacts"].items()
                       if k.startswith("video") and isinstance(v, dict)):
                    return p, obj
    return None, None


def captions(path):
    def ms(t):
        h, m, s, frac = map(int, re.split("[:,.]", t))
        return 3600000*h + 60000*m + 1000*s + frac
    result = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        _, times, *text = block.splitlines()
        start, end = map(ms, times.split(" --> "))
        result.append((start, end, "\n".join(text)))
    return result


def subtitle_signature(cues, first, last):
    # SRT values are rounded milliseconds. Compare event-relative positions on the frame grid.
    return [(round(a*.03)-first, round(b*.03)-first, text) for a, b, text in cues
            if first <= round(a*.03) < last]


def event_sources(manifest, pins):
    labels = {x["label"]: x for x in manifest["source_snapshots"]}
    events = []
    for t in manifest["timeline"]:
        e = t["event"]
        ref = labels[e + " v20 production manifest"]
        p = Path(ref["path"])
        link(pins, p, ref["sha256"])
        data = read(p)
        check(data["event"] == e, f"event drift: {e}")
        visual = labels[e + " clean visual"]
        try:
            link(pins, Path(visual["path"]), visual["sha256"])
            visual_status = "rehash_pass"
        except PermissionError:
            visual_status = "intermediate_access_denied_snapshot_only"
        except FileNotFoundError:
            visual_status = "intermediate_missing_snapshot_only"
        layers, unbound, child = [], [], []
        for a in data["audio"]:
            req = str(a["request_id"])
            key = e + " audio request " + req
            if key not in labels:
                unbound.append(req)
                continue
            source = labels[key]
            h = link(pins, Path(a["path"]), source["sha256"])
            sid = int(re.fullmatch(r"snd_(\d+)_.*", a["ogg_name"])[1])
            layers.append((sid, req, a["start_ms"], a["duration_ms"], h))
            if "child_frame_callback" in a.get("evidence", "") and not data.get("runtime_event_manifest_sources"):
                child.append(req)
        events.append(dict(event=e, start=t["start_frame"], end=t["end_frame"],
                           visual=visual["sha256"], visual_status=visual_status, visual_path=visual["path"],
                           layers=layers, child=child, unbound=unbound))
    return events


def occurrence_audio(timeline, track, buses, refs, digest):
    for t in timeline:
        for sid, req, ms, _, h in t["layers"]:
            if VOLUME_BUS[buses[sid]] != "BGM":
                continue
            wave, expected = refs[sid]
            check(h == expected, f"unbound reference {sid}")
            at = t["start"]*1600 + 48*ms
            fragment = wave[:min(144000, t["end"]*1600-at)]
            check(len(fragment) > 0, f"audio outside {t['event']}")
            match = match_position(fragment, track, at)
            yield dict(sha256=digest, event=t["event"], request=req, sound_id=sid, bus="BGM",
                       ogg_sha256=h, expected_sample=at, seconds=round(at/48000, 6),
                       verified_samples=len(fragment), **(match or {"lag": "", "cosine": 0.}))


def compare_events(events, cues, track, digest):
    previous = defaultdict(list)
    for event in events:
        start, end = event["start"], event["end"]
        signature = subtitle_signature(cues, start, end)
        key = event["visual"], end-start
        for other in previous[key]:
            s, e = other["start"], other["end"]
            sources_equal = (not event["unbound"] and not other["unbound"]
                             and sorted(event["layers"]) == sorted(other["layers"]))
            captions_equal = signature == subtitle_signature(cues, s, e)
            similarity = score(track[1600*s:1600*e], track[1600*start:1600*end])
            verified_both = event["visual_status"] == other["visual_status"] == "rehash_pass"
            duplicate = (verified_both and sources_equal and captions_equal
                         and isinstance(similarity, float) and similarity >= .99)
            yield dict(sha256=digest, first_event=other["event"], second_event=event["event"],
                       first_frame=s, second_frame=start, duration_frames=end-start, visual_sha256=key[0],
                       same_bound_layers=sources_equal, same_caption_track=captions_equal, pcm_cosine=similarity,
                       finding="DUPLICATE_COMPLETE_PRESENTATION" if duplicate else "SHARED_PICTURE_RECHECK_AUDIO")
        previous[key].append(event)


def owner_other(digest, row, q, pins):
    path = Path(row["source_absolute_path"])
    if row["family"] == "ac4906":
        manifest = path.parent / "material_collection_manifest.json"
        link(pins, manifest)
        check(read(manifest)["output_sha256"] == digest and q["screen"] == "no_audio",
              "material audio or binding drift")
        return "silent_material", []
    manifest, = (path.parents[1] / "manifest").glob("*.json")
    link(pins, manifest)
    obj = read(manifest)
    options = obj["routes"] + ([obj["showcase"]] if "showcase" in obj else [])
    route, = [t for t in options if (t.get("editions") or t["media"])["zh"]["sha256"] == digest]
    check(route.get("frame_count", route.get("total_frames")) == q["frames"], "route length drift")
    refs = {t["label"]: t for t in obj["source_snapshots"]}
    if "timeline" in route:
        timeline = route["timeline"]
        check([t["event"] for t in timeline] == route["ordered_events"], "ac7210 order drift")
    else:
        key = ("approved ac0908 showcase manifest" if "dirinfo_row" not in route
               else route["route_order"][1] + " v27 family manifest")
        ref = refs[key]
        p = Path(ref["path"])
        link(pins, p, ref["sha256"])
        timeline = read(p)["timeline"]
        if "route_order" in route:
            check([t["event"] for t in timeline] == route["route_order"], "ac0908 order drift")
    events = []
    for item in timeline:
        e = item["event"]
        start, end = item["start_frame"], item["end_frame"]
        check(start == (events[-1]["end"] if events else 0) and end > start, "invalid route timeline")
        child = []
        ref = refs.get(e + " prepared production manifest") or refs.get(e + " prepared v24 manifest")
        if ref:
            p = Path(ref["path"])
            link(pins, p, ref["sha256"])
            ev = read(p)
            check(ev["event"] == e, "route event drift")
            if not ev.get("runtime_event_manifest_sources"):
                child = [str(a["request_id"]) for a in ev["audio"] if "child_frame_callback" in a.get("evidence", "")]
        else:
            check(e in {"ac0908_001", "ac7210_002", "ac7210_003"}, "missing route source")
        events.append(dict(event=e, start=start, end=end, child=child))
    check(events[-1]["end"] == q["frames"], "incomplete route")
    return "route_timeline_only", events


def verify_registry(root, pins, music):
    from .build_sp_story_chapter_reviews import KNOWN_MUSIC
    table = root / "native416_review_coverage_v305_20261212/EVENT_COMPONENTS.csv"
    link(pins, table, "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E")
    rows = read(table)
    matches = [t for t in rows if t["bus"] == "BGM" or t["request"] in KNOWN_MUSIC]
    check(len(matches) == 378 and all(t["bus"] == "BGM" for t in matches), "ambiguous BGM registry")
    observed = {(x["request"], int(x["sound_id"]), x["ogg_name"]) for x in matches}
    expected = {(req, sid, Path(music[str(sid)]["path"]).name) for req, (sid, _) in KNOWN_MUSIC.items()}
    check(observed == expected and all(music[str(sid)]["sha256"] == h for sid, h in KNOWN_MUSIC.values()),
          "music binding drift")


def owner_analysis(root, records, owners, parts, results, pins):
    timelines, cache, tracks = {}, {}, {}
    sources = []
    for digest, row in owners.items():
        p, obj = family_manifest(records[digest], digest)
        if p is None:
            continue
        link(pins, p, PINS.get(parts.get(digest)))
        if p not in cache:
            cache[p] = event_sources(obj, pins)
        timeline = cache[p]
        check(timeline[-1]["end"] == results[digest]["frames"], f"bad timeline: {p}")
        timelines[digest] = timeline
        sub = obj["artifacts"].get("subtitles_" + row["edition"]) or obj["artifacts"]["subtitles"]
        subpath = p.parents[1] / sub["path"]
        link(pins, subpath, sub["sha256"])
        tracks[digest] = captions(subpath)
        for t in timeline:
            sources.append(dict(sha256=digest, part=parts.get(digest, ""), family=row["family"],
                                manifest=str(p), event=t["event"], start_frame=t["start"], end_frame=t["end"],
                                child_local_review="|".join(t["child"]), not_in_mix_snapshot="|".join(t["unbound"]),
                                visual_path=t["visual_path"], visual_status=t["visual_status"],
                                reviewed_source_sha256=t["visual"], layers=json.dumps(t["layers"])))
    screen = root / "native416_slot_screen_v273_20261212/SLOT_SCREEN.json"
    link(pins, screen, SCREEN_SHA)
    static = read(screen)["static"]
    binary = Path(static["game_path"])
    link(pins, binary, static["game"]["sha256"])
    ids = {x[0] for timeline in cache.values() for t in timeline for x in t["layers"]} | qa.IDS
    build, buses = read_sound_divide_values(binary, ids)
    check({s for s in buses if VOLUME_BUS[buses[s]] == "BGM"} == qa.IDS, "unexpected music table")
    music = read(root / "native416_bgm_screen_v304_20261212/BGM_SCREEN.json")["music"]
    verify_registry(root, pins, music)
    refs = {int(s): (audio(verified(o)), o["sha256"]) for s, o in music.items()}
    duplicates, matches = [], []
    for h, timeline in timelines.items():
        visuals = [x["visual"] for x in timeline]
        has_music = any(VOLUME_BUS[buses[x[0]]] == "BGM" for t in timeline for x in t["layers"])
        if not has_music and len(set(visuals)) == len(visuals):
            continue
        track = audio(Path(owners[h]["source_absolute_path"]))
        check(sha(track) == results[h]["pcm_sha256"], f"decoded audio drift: {h}")
        duplicates.extend(compare_events(timeline, tracks[h], track, h))
        matches.extend(occurrence_audio(timeline, track, buses, refs, h))
    return timelines, sources, duplicates, matches, dict(
        binary_build_id=build, bus_lookups=len(buses), distinct_manifests=len(cache),
        source_events=sum(map(len, cache.values())), bound_layers=sum(len(t["layers"]) for v in cache.values() for t in v),
        distinct_child_review_events=sum(bool(t["child"]) for v in cache.values() for t in v),
        missing_mix_snapshot=sum(len(t["unbound"]) for v in cache.values() for t in v))


def chapters(group, pins, frames):
    f = group["family"]
    obj = group["evidence"]
    path = Path(obj["path"])
    link(pins, path, obj["sha256"])
    source = read(path)
    if f in {"ac6007", "ac4901"}:
        path = path.parent / "manifests/PRODUCTION_MANIFEST.json"
        link(pins, path)
        source = read(path)
    elif f in {"ac1101", "ac1102", "ac1103", "ac1104", "ac7206"}:
        if f == "ac1102":
            path = verified(source["source_evidence"])
            link(pins, path)
        path, = path.parent.glob("*/manifests/family_editions_manifest.json")
        link(pins, path)
        source = read(path)
    chapters = source.get("chapters") or source["timeline"]
    out = []
    for x in chapters:
        start = x["start_frame"]
        end = x.get("end_frame_exclusive", x.get("end_frame"))
        check(start == (out[-1][1] if out else 0) and end > start, f"bad chapter boundary {f}")
        out.append((start, end, x.get("unit_id", x["event"])))
    check(out[-1][1] == frames, f"unbound chapter length {f}")
    return out


def describe(chapters, first, length):
    return "|".join(key for a, b, key in chapters if first < b and first+length > a)


def current_repeats(families, current, results, pins):
    groups = {g["family"]: g for g in read_plan(PLAN)["groups"]}
    check(groups.keys() == families.keys(), "wrong group set")
    link(pins, PLAN, "B73BBB7B38179DF9D5AFD31E9BDF98F34D8B13007900CDA201BEE6B7E0BFDC94")
    for f, versions in families.items():
        h = versions.get("none") or versions["material"]
        check({x["sha256"] for x in groups[f]["media"]} == set(versions.values()), f"plan drift {f}")
        if not any(results[key]["repeats"] for key in versions.values()):
            continue
        spans = chapters(groups[f], pins, results[h]["frames"])
        track = audio(Path(current[h]["source_file"]))
        check(sha(track) == results[h]["pcm_sha256"], f"PCM drift {f}")
        for edition, key in versions.items():
            for i, j, n in results[key]["repeats"]:
                a = track[i*1600:(i+n)*1600]
                b = track[j*1600:(j+n)*1600]
                yield dict(sha256=key, family=f, edition=edition, first_frame=i, second_frame=j, length=n,
                           first_unit=describe(spans, i, n), second_unit=describe(spans, j, n),
                           seconds=round(n/30, 4), pcm_cosine=score(a, b),
                           scope="EXACT_PICTURE_WINDOW_NOT_WHOLE_EVENT")


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def json_bytes(data):
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def save(out, artifacts):
    for name, blob in artifacts.items():
        path = out / name
        if path.exists():
            check(path.read_bytes() == blob, f"refusing to overwrite {path}")
    for name, blob in artifacts.items():
        path = out / name
        if not path.exists():
            with path.open("xb") as f:
                f.write(blob)
        check(file_sha256(path) == sha(blob), f"write mismatch: {path}")


def association(entries, kind, version=0):
    return next((row for k, v, _, row in entries if k == kind and v == version), None)


def historical_status(info, proven_bgm, duplicate, held):
    if held:
        return "QUARANTINE"
    if proven_bgm:
        return "FAIL_STRICT_NO_BGM"
    if duplicate:
        return "FAIL_DUPLICATE_PRESENTATION"
    if hits(info):
        return "HOLD_BGM_REFERENCE_MATCH"
    if info["clock"] and not qa.clean(info["clock"]):
        return "RECHECK_PACKET_CLOCK"
    if info["repeats"]:
        return "RECHECK_SHARED_PICTURE"
    return "NO_SIGNAL_IN_TESTED_CHECKS"


def build(root, out, data):
    records, parts, pins, results, counts = data
    check(len(records) == 778 and counts == (3443, 868), "historical coverage changed")
    hub = {h: t for h, items in records.items() if (t := association(items, "hub"))}
    current = {h: t for h, items in records.items() if (t := association(items, "native", 19))}
    owners = {h: t for h, t in hub.items() if t["owner_approved"] == "True"}
    check(len(owners) == 29 and parts.keys() <= owners.keys(), "owner receipts changed")
    families = current_checks(current, results)
    check(len(families) == 35 and len(current) == 79, "current cohort changed")
    timelines, source_rows, duplicates, music, meta = owner_analysis(root, records, owners, parts, results, pins)
    scopes = {h: "family_layers" for h in timelines}
    for h, row in owners.items():
        if h not in timelines:
            scopes[h], timelines[h] = owner_other(h, row, results[h], pins)
    confirmed = {r["sha256"] for r in music if r["cosine"] >= .9 and abs(r["lag"]) <= 480}
    repeated = {r["sha256"] for r in duplicates if r["finding"] == "DUPLICATE_COMPLETE_PRESENTATION"}
    check({h for h in owners if hits(results[h])} == confirmed, "owner BGM screen / source mismatch")
    check({parts.get(h, owners[h]["family"]) for h in confirmed} == {"P11", "P13", "P24", "ac1103"}
          and {parts[h] for h in repeated} == {"P14"}, "positive controls changed")
    repeats = list(current_repeats(families, current, results, pins))
    check(not any(hits(results[h]) for h in current), "v19 BGM hold")
    paths, index, revisions, reviews = [], [], [], []
    replacements = {f: versions.get("zh", "") for f, versions in families.items()}
    for h, items in records.items():
        q = results[h]
        check(q["frames"] == q["declared"] == q["decoded"] > 0 and q["fps"] == "30/1"
              and q["codec"] == "h264" and (q["audio_codec"], q["rate"], q["channels"])
              in {("aac", 48000, 2), ("", 0, 0)}, f"stream mismatch {h}")
        main = items[0][2]
        row = hub.get(h) or items[0][3]
        f = row.get("family") or row.get("review_group_id", "").split("_")[0]
        if not f:
            match = re.search("ac[0-9]{4}", str(main.relative_to(root)))
            f = match[0] if match else ""
        held = any(x in str(path) or x in str(t.get("path_quarantine_family", "")) or x in f
                   for x in HOLD for _, _, path, t in items)
        check(not (held and h in current), "quarantine alias in current")
        versions = sorted({v for _, v, _, _ in items if v})
        kindset = sorted({k for k, _, _, _ in items})
        status = historical_status(q, h in confirmed, h in repeated, held)
        clock = q["clock"] or {}
        entry = dict(sha256=h, family=f, edition=row.get("edition", ""), part=parts.get(h, ""),
                     title=row.get("title") or row.get("title_zh") or main.stem,
                     width=q["width"], height=q["height"], fps=q["fps"], frames=q["frames"],
                     duration_by_frames=round(q["frames"]/30, 6), codec=q["codec"], audio_codec=q["audio_codec"],
                     sample_rate=q["rate"], channels=q["channels"], screen=q["screen"],
                     video_timing_max_ms=video_deviation(main) if q["pts_errors"] or q["duration_errors"] else 0,
                     aac_pts_max_samples=clock.get("max_pts_error_samples", ""),
                     aac_end_error_samples=clock.get("end_error_samples", ""),
                     irregular_packets=clock.get("internal_duration_errors", ""),
                     pcm_sha256=q["pcm_sha256"], video_sha256=q["video_sha256"],
                     bgm_screen_ids="|".join(hits(q)), moving_window_count=len(q["repeats"]),
                     result=status, current_v19=h in current, versions="|".join(map(str, versions)),
                     original_owner_receipt=h in owners, already_submitted_receipt=h in parts,
                     historical_bucket=hub.get(h, {}).get("corrected_bucket", ""),
                     historical_bgm_action=hub.get(h, {}).get("sound_bus_audit_action", ""),
                     roles="|".join(kindset), canonical_for_audit=str(main))
        index.append(entry)
        seen = set()
        for kind, v, path, source in items:
            if path not in seen:
                paths.append(dict(sha256=h, path=str(path), canonical=path == main,
                                  samefile=path.samefile(main), first_cohort=kind, first_version=v or ""))
                seen.add(path)
            if kind in {"native", "hub", "inventory"}:
                check((int(source["width"]), int(source["height"])) == (q["width"], q["height"]),
                      f"dimensions: {path}")
            if kind == "native" and str(path) == source["review_file"]:
                check(int(source["frame_count"]) == q["frames"], f"frames: {path}")
                family = source.get("family") or source["review_group_id"].split("_")[0]
                to = families.get(family, {}).get(source["edition"], "")
                revisions.append(dict(version=v, family=family, edition=source["edition"], sha256=h,
                                      frames=q["frames"], v19_same_file_bytes=h == to, v19_sha256=to,
                                      v19_minus_old_frames=results[to]["frames"]-q["frames"] if to else "",
                                      result=status, review_path=str(path)))
        if h in owners:
            t = timelines.get(h, [])
            review = "HISTORICAL_ONLY_REASSESS" if row["corrected_bucket"] == "WITHDRAWN" else "KEEP_HISTORICAL_RECEIPT"
            if h in confirmed or h in repeated:
                review = "DO_NOT_REUSE_AS_FINAL"
            fresh = replacements.get(f, "") if row["edition"] == "zh" else families.get(f, {}).get(row["edition"], "")
            reviews.append(dict(part=parts.get(h, ""), title=row["title"], family=f, edition=row["edition"],
                                historical_bucket=row["corrected_bucket"], historical_sha256=h, result=status,
                                disposition=review, source_scope=scopes[h], manifest_events=len(t) if t else "",
                                occurrence_order="|".join(x["event"] for x in t),
                                child_local_recheck=sum(bool(x["child"]) for x in t) if t else "",
                                bgm_occurrences=sum(x["sha256"] == h for x in music),
                                exact_visual_overlap_count=len(q["repeats"]), source=row["source_absolute_path"],
                                v19_different_scope_candidate=current[fresh]["review_file"] if fresh else "",
                                v19_sha256=fresh, v19_approval="NOT_INHERITED" if fresh else ""))
    check(len(paths) == len({x["path"] for x in paths}) == counts[0] and len(revisions) == 1093, "path coverage")
    reviews.sort(key=lambda t: (t["part"] or "Z", t["family"], t["edition"]))
    groups = []
    for family, versions in families.items():
        records_in_group = [row for row in index if row["sha256"] in versions.values()]
        prim = versions.get("zh") or versions.get("none") or versions["material"]
        n = results[prim]
        groups.append(dict(family=family, title=current[prim]["title"], files=len(versions),
                           duration_by_frames=round(n["frames"]/30, 6), edition_pcm_identical=len(versions) == 3,
                           bgm_hits=sum(len(hits(results[k])) for k in versions.values()),
                           max_video_pts_ms=max(q["video_timing_max_ms"] for q in records_in_group),
                           aac_pts_max_samples=n["clock"]["max_pts_error_samples"],
                           aac_clock_check="PASS" if qa.clean(n["clock"]) else "REVIEW",
                           moving_windows_primary=len(n["repeats"]),
                           moving_windows_any=any(q["moving_window_count"] for q in records_in_group),
                           human_status=current[prim]["human_status"], primary_file=current[prim]["review_file"]))
    summary = dict(schema="final_media_qa_v309", unique_paths=counts[0], physical_files=counts[1],
                   unique_mp4=len(index), decoded_frames=sum(x["frames"] for x in index),
                   screen=dict(Counter(x["screen"] for x in index)), distinct_scanned_pcm=len({
                       x["pcm_sha256"] for x in index if x["screen"] == "tested"}),
                   historical_hub=len(hub), historical_approved=len(owners), submitted_receipts=len(parts),
                   current_groups=len(groups), current_mp4=len(current), native_index_occurrences=len(revisions),
                   native_distinct=len({x["sha256"] for x in revisions}),
                   current_decoded_frames=sum(results[k]["frames"] for k in current),
                   current_bgm_screen_hits=sum(x["bgm_hits"] for x in groups),
                   current_picture_review=[x["family"] for x in groups if x["moving_windows_any"]],
                   current_irregular_aac=[x["family"] for x in groups if x["aac_clock_check"] != "PASS"],
                   current_three_editions=sum(x["files"] == 3 for x in groups),
                   current_video_pts_max_ms=max(x["max_video_pts_ms"] for x in groups),
                   screen_hits=sum(bool(hits(q)) for q in results.values()),
                   prior_hub_hits=sum(bool(hits(results[h])) for h in hub),
                   flagged_without_old_bus_action=[x["part"] for x in index if x["sha256"] in hub
                                                  and x["bgm_screen_ids"] and not x["historical_bgm_action"]],
                   historical_owner_confirmed_bgm=len(confirmed), bound_bgm_occurrences=len(music),
                   historical_owner_confirmed_duplicate=len(repeated), owner_timeline_coverage=sum(map(bool, timelines.values())),
                   owner_checks=dict(Counter(scopes.values())),
                   current_distinct_decoded_av=len({(results[h]["video_sha256"], results[h]["pcm_sha256"]) for h in current}),
                   owner_source_visual_status=dict(Counter(x["visual_status"] for x in source_rows)),
                   nonuniform_aac=sum(1 for q in results.values() if q["clock"] and not qa.clean(q["clock"])),
                   aac_over_one_frame_end_error=sum(1 for q in results.values()
                                                    if q["clock"] and abs(q["clock"]["end_error_samples"]) > 1600),
                   moving_window_files=sum(bool(q["repeats"]) for q in results.values()), **meta,
                   approval_granted=False, publication=False, source_media_modified=False)
    tables = {"MEDIA": index, "PATHS": paths, "V19_GROUPS": groups, "NATIVE_REVISIONS": revisions,
              "OWNER_RECHECK": reviews, "SOURCE_EVENTS": source_rows, "BGM_OCCURRENCES": music,
              "SHARED_PICTURE_EVENTS": duplicates, "V19_REPEAT_WINDOWS": repeats}
    artifacts = {name + ".csv": csv_bytes(rows) for name, rows in tables.items()}
    artifacts.update({"SUMMARY.json": json_bytes(summary), "INPUTS.json": json_bytes(pins)})
    return artifacts, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--publish-report", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    out = root / qa.OUTPUT
    artifacts, summary = build(root, out, qa.compute(root, out, 4))
    print(json.dumps(summary, ensure_ascii=False))
    if args.publish_report:
        digests = {name: sha(blob) for name, blob in artifacts.items()}
        digests["TECHNICAL.jsonl"] = file_sha256(out / "TECHNICAL.jsonl")
        artifacts["SHA256SUMS.txt"] = "".join(f"{h}  {name}\n" for name, h in sorted(digests.items())).encode()
        save(out, artifacts)
        print("SHA256SUMS", file_sha256(out / "SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
