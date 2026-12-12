"""Reproduce the quarantined P16–18 revisions in memory, not as upload products.

Keep four different questions separate: which scenes exist, which pictures and
sounds were packaged, which text survived each edit, and what the player did.
"""
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_scene_clocks as census
from . import audit_native416_secondary_audio as secondary
from . import repair_native416_limiter_clock as fx
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_review_voice_grid import subtitle_clock
from .audit_native416_shared_endings import pinned
from .build_no_bgm_story_family_editions import is_exact_graphical_continuation
from .measure_native416_overlap_audio import match_position

OUT = "native416_quarantine_recheck_v322_20261213"
PACKS = {
    "ac6003": ("v70r1_p16", "DCB9E2EA0E61C2B613A2573271C7FD77811DCDEB51834F4E85088E5352C20E3C",
               "6FDF12A67A7E4F520CD06A03D2E4D170728AA26173D93317DEEB13FE4A95972E"),
    "ac6004": ("v71r3_p17", "3E3D934A89731CAA9AA8142D9EEBF788D919137927FF524B486AA61A9E80FEE0",
               "EF9B0B4033CE6F458ABCBCD5CF6C6EFE63FF9F196D316FEA7C9F4663127D82CE"),
    "ac6005": ("v72_p18", "723D0F284652856673A74BE80A539D308D38BADAE450A012180AE1591BF861AE",
               "2A46A804A99B4D5475E2BE57C0848672E153AB590D3301B7C1EF60D4272FA26E"),
}


def package(root, f, pins):
    prefix, idx_hash, manifest_hash = PACKS[f]
    folder = root/f"bilibili_incremental_review_{prefix}_{f}_event_global_timing_20260817"
    manifest = "REVIEW_MANIFEST.json" if f == "ac6005" else "SOURCE_FAMILY_MANIFEST.json"
    doc = pinned(pins, folder/"manifests"/manifest, manifest_hash)
    idx = pinned(pins, folder/"manifests"/"REVIEW_INDEX.csv", idx_hash)
    check(not doc["publishable"] and doc["audio_profile"] == "no_bgm"
          and [x["edition"] for x in idx] == ["none", "ja", "zh"], "unexpected release state")
    base = folder if f == "ac6005" else Path(idx[0]["source_absolute_path"]).parents[1]

    def bound(name):
        ref = doc["artifacts"][name]
        path = base/ref.get("path", ref.get("relative_path"))
        history.link(pins, path, ref["sha256"])
        return path

    qa = pinned(pins, bound("qa"), doc["artifacts"]["qa"]["sha256"])
    check(qa["status"] == "passed" and qa["timeline"] == doc["timeline"] and
          doc["ordered_events"] == [t["event"] for t in doc["timeline"]], "unexpected QA or timeline")
    media = []
    for item in idx:
        edition = item["edition"]
        src = bound("video_"+edition)
        dst = folder/item["relative_path"] if f == "ac6005" else Path(item["packaged_absolute_path"])
        check(dst.is_relative_to(folder) and src.samefile(dst) and item["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and item["frame_rate"] == "30/1" and pins[str(src)] == item["sha256"]
              and fx.stream_sha(dst, "a:0") == qa["audio_master_packet_sha256"], "media binding")
        media.append(dict(family=f, edition=edition, path=str(dst), sha256=item["sha256"], width=item["width"],
                          height=item["height"], audio_sha256=qa["audio_master_packet_sha256"],
                          status="QUARANTINED", publishable=False))
    srt = [subtitle_clock(bound("subtitles_"+ed)) for ed in ("ja", "zh")]
    check(srt[0] == srt[1] and srt[0], "language clocks differ")
    decoded = fx.audio(bound("video_none"))
    check(np.isfinite(decoded).all() and 0 <= len(decoded)-doc["timeline"][-1]["end_sample"] < 1024,
          "AAC length or data changed")
    return doc, qa, media, srt[0], decoded


def caption_rows(t, d, hosts, remaining):
    """Account for silent graphical continuations as well as voice-bound entries."""
    for x in d["subtitles"]:
        req = x["voice_request_id"]
        if not req:
            check(is_exact_graphical_continuation(x), "unresolved caption")
            h, = [h for h in hosts if h["host"] == x["z2d_name"]]
            check(int(h["start"]) == x["event_global_start_frame"] == round(x["start_ms"]*.03),
                  "text has no verified parent start")
        a, b = (round(t["start_frame"]*1000/30)+x[name] for name in ("start_ms", "end_ms"))
        hits = [(i, j) for i, j in remaining if abs(i-a) <= 1 and abs(j-b) <= 1]
        check(len(hits) <= 1, "ambiguous subtitle")
        if hits:
            remaining.remove(hits[0])
        yield dict(event=t["event"], request=req, host=x.get("z2d_name", ""), text=x["text"],
                   chapter_ms=x["start_ms"], start_ms=a, end_ms=b, in_both_srt=bool(hits),
                   kind="VOICE_BOUND" if req else "GRAPHICAL_CONTINUATION")


def compare_p16(items, captions):
    """Independent burn-in control. Do not use image deltas as text identity."""
    # Decode just the first 23 seconds; all three gaps and two adjacent controls.
    def gray(item):
        raw = fx.ff("-i", item["path"], "-map", "0:v:0", "-an", "-frames:v", "690",
                    "-pix_fmt", "gray", "-f", "rawvideo", "-")
        return np.frombuffer(raw, np.uint8).reshape(690, 232, 416)

    baseline = gray(items[0])
    for item in items[1:]:
        decoded = gray(item)
        for row in captions:
            if row["event"] not in ("ac6003_006", "ac6003_007"):
                continue
            first, end = (round(row[k]*.03) for k in ("start_ms", "end_ms"))
            delta = np.abs(decoded[first+1:end-1].astype(np.int16)-baseline[first+1:end-1])
            count = np.count_nonzero(delta > 55, axis=(1, 2))
            check(len(count) > 0 and (count.min() > 100 if row["in_both_srt"] else count.max() == 0),
                  "burn-in differs from subtitle file")
            yield dict(event=row["event"], edition=item["edition"], start=first+1, end_exclusive=end-1,
                       expected_from_srt=row["in_both_srt"], peak_luma_delta=int(delta.max()),
                       min_changed_pixels=int(count.min()), max_changed_pixels=int(count.max()))


def check_layers(t, d, layers, pins):
    dims = d["native_dimensions"]
    check((dims["width"], dims["height"]) in ((416, 232), (512, 416)), "unknown native dimensions")
    authored = Counter((y["source"], int(y["first"]), int(y["end"])) for y in layers
                       if y["role"] == "primary" and (int(y["width"]), int(y["height"])) ==
                       (dims["width"], dims["height"]))
    actual = Counter()
    for x in d["clips"]:
        history.link(pins, Path(x["path"]), x["source_sha256"])
        actual[x["dgm_name"], round(x["event_start_ms"]*.03), round(x["event_end_ms"]*.03)] += 1
    if t["event"] == "ac6005_013":
        check(d["video_extension_policy"] == "hold_last_frame"
              and authored-actual == Counter([("ac6005_011_c03_LP", 118, 141), ("ac6005_013_CU_add", 1, 91)])
              and actual-authored == Counter([("ac6005_011_c03_LP", 118, 162)])
              and actual["ac6005_013_CU", 1, 91] == 1, "CU edit changed")
    else:
        check(authored == actual, "primary picture grid changed: "+t["event"])
    return {x[0] for x in actual} if dims["width"] == 416 else set()


def cue_rows(t, d, direct, components, extras, snapshots, pins, decoded):
    k = t["event"]
    runtime = d["runtime_event_manifest_sources"]
    cues = d["audio"]
    voices = {str(x["request"]): x for x in direct}
    effects = {x["request"]: x for x in components if x["bus"] != "BGM"}
    added = {x["request"]: x for x in extras}
    check(len(direct) == len(voices) and all(x["bus"] == "VOICE" for x in direct)
          and all(x["bus"] == "SE" for x in effects.values()), "mixed request types")
    expected = set(voices) | set(effects)
    if k == "ac6004_011":
        check(runtime and added["1040"]["frame"] == "90", "unbound extra ANTEN")
        expected.add("1040")
    check(Counter(x["request_id"] for x in cues) == Counter(expected), "request coverage "+k)
    if runtime:
        ref, = runtime
        log = pinned(pins, Path(ref["path"]), ref["sha256"])
        check(log["event"] == k and int(log["code_hex"], 16) == int(d["event_code_hex"], 16)
              and Counter((x["request_id"], x["relative_ms"], x["ogg_name"]) for x in log["sound_assets"])
              == Counter((x["request_id"], x["start_ms"], x["ogg_name"]) for x in cues),
              "runtime audio mismatch")
    for x in cues:
        req, p = x["request_id"], Path(x["path"])
        digest = history.link(pins, p, snapshots[p])
        check(p.name == x["ogg_name"], "wrong sound")
        if req in voices:
            frame = voices[req]["predicted_frame"]
            ms = round(frame*1000/30)
        elif req in effects:
            check(x["ogg_name"] == effects[req]["ogg_name"], "wrong component")
            ms = int(effects[req]["start_ms"])
            frame = round(ms*.03)
        else:
            frame = int(added[req]["frame"])
            ms = round(frame*1000/30)
        check(runtime or abs(x["start_ms"]-ms) <= 1, "unexplained displacement")
        start = t["start_sample"] + x["start_ms"]*48
        observed = dict(lag="", cosine="")
        if req in voices:
            wave = fx.audio(p)
            check(start+len(wave) <= t["end_sample"], "voice extends beyond edit")
            observed = match_position(wave, decoded, start, 512)
            check(observed and observed["lag"] == 239 and observed["cosine"] > .25, "voice match changed")
        yield dict(event=k, request=req, role="VOICE" if req in voices else "SE", source_sha256=digest,
                   static_frame=frame, source_start_ms=x["start_ms"], duration_ms=x["duration_ms"],
                   sound_clock="RUNTIME" if runtime else "STRUCTURAL", edited_sample=start, **observed)


def by_event(table):
    result = defaultdict(list)
    for row in table:
        result[row["event"]].append(row)
    return result


def audit(root):
    pins = {}
    events, hosts, layers, extra, scope = secondary.tables(
        root, pins, "EVENTS.csv", "HOSTS.csv", "LAYERS.csv", "SECONDARY.csv", "SOURCE_SCOPE.csv")
    refs = pinned(pins, root/census.COVER/"SUMMARY.json", census.BASE)["inputs"]
    components = pinned(pins, root/census.COVER/"EVENT_COMPONENTS.csv", fx.COMPONENTS)
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", fx.DIRECT)
    pictures, slots, callbacks, sounds, other = map(by_event, (layers, hosts, direct["callbacks"], components, extra))
    summary, media, cues, captions, coverage, routes, pixels = [], [], [], [], [], [], []
    for f in PACKS:
        family = pinned(pins, Path(refs[f]["path"]), refs[f]["sha256"])
        name = "runtime_scene_motion" if f == "ac6005" else "runtime_family_scene_motion"
        ref = family["source_bindings"][name]
        scenes = pinned(pins, Path(ref["path"]), ref["sha256"])["events"]
        doc, qa, items, srt, decoded = package(root, f, pins)
        media.extend(items)
        snapshots = {Path(x["path"]): x["sha256"] for x in doc["source_snapshots"]}
        selected = doc["ordered_events"]
        check(set(scenes) == set(selected), "runtime scope changed")
        e = {x["event"]: x for x in events if x["family"] == f}
        route_map = defaultdict(list)
        for k, info in e.items():
            for site in info["routes"].split("|"):
                row, selector = map(int, site.split(":"))
                route_map[row].append((selector, k))
        for row, chain in sorted(route_map.items()):
            ordered = [k for _, k in sorted(chain)]
            routes.append(dict(family=f, row=row, ordered="|".join(ordered), exact_sequence=ordered == selected,
                               outside_edit="|".join(k for k in ordered if k not in selected)))
        universe = {x["source"] for x in layers if x["family"] == f and x["role"] == "primary" and x["width"] == "416"}
        used = set()
        full = hashlib.sha256()
        previous = 0
        row_start = len(captions)
        for t, pcm in zip(doc["timeline"], qa["event_pcm_audits"], strict=True):
            k = t["event"]
            p, = [p for p in snapshots if p.parts[-2:] == ("events", k+".json")]
            d = pinned(pins, p, snapshots[p])
            check(k == d["event"] == pcm["event"] and int(d["event_code_hex"], 16) == int(e[k]["code"], 16)
                  and previous == t["start_frame"] and t["end_frame"]-previous == d["render_frame_count"]
                  and t["start_sample"] == previous*fx.SPF and t["end_sample"] == t["end_frame"]*fx.SPF
                  and t["end_sample"]-t["start_sample"] == pcm["presentation_samples"], "edit grid")
            previous = t["end_frame"]
            check(slots[k] and {h["scene"] for h in slots[k]} == {s["name"] for s in scenes[k]["scenes"]},
                  "scene set changed")
            for host in slots[k]:
                secondary.verify_host(e[k], host, scenes[k])
            used |= check_layers(t, d, pictures[k], pins)
            cues.extend(cue_rows(t, d, callbacks[k], sounds[k], other[k], snapshots, pins, decoded))
            replay = fx.legacy_pcm(d["audio"], pcm["presentation_samples"])
            check(sha(replay) == pcm["sha256"], "historical event PCM mismatch")
            full.update(replay)
            captions.extend(caption_rows(t, d, slots[k], srt))
        if f != "ac6005":
            check(full.hexdigest().upper() == qa["source_scene_pcm_f32le_sha256"], "whole-scene PCM mismatch")
        check(not srt, "unmatched SRT intervals")
        for k, info in sorted(e.items()):
            keys = {x["source"] for x in pictures[k] if x["role"] == "primary" and x["width"] == "416"}
            requests = {x["request"] for x in cues if x["event"] == k}
            coverage.append(dict(family=f, event=k, code=info["code"], routes=info["routes"],
                                 in_edit=k in selected, runtime_hosts_checked=len(slots[k]) if k in scenes else 0,
                                 primary416="|".join(sorted(keys)), absent416="|".join(sorted(keys-used)),
                                 secondary=info["secondary"], secondary_requests="|".join(x["request"] for x in other[k]),
                                 secondary_in_edit="|".join(x["request"] for x in other[k] if x["request"] in requests),
                                 bgm_excluded="|".join(x["request"] for x in sounds[k] if x["bus"] == "BGM"),
                                 approval=False))
        local = captions[row_start:]
        if f == "ac6003":
            pixels.extend(compare_p16(items, local))
        emitted = [x["start_ms"] for x in local if x["in_both_srt"]]
        summary.append(dict(family=f, revision=PACKS[f][0], events=len(e), routes=len(route_map),
                            events_in_edit=len(selected), frames=previous, declared_text=len(local),
                            srt_each=sum(x["in_both_srt"] for x in local),
                            missing_continuations=sum(not x["in_both_srt"] for x in local),
                            srt_backsteps=sum(b < a for a, b in zip(emitted, emitted[1:])),
                            orphan416=[x["name"] for x in scope if x["owner"] == f and x["bound_in"] == "NO_ROUTED_LAYER"],
                            routed_primary416=len(universe), in_edit416=len(used), peak=float(np.max(np.abs(decoded))),
                            over_full_scale=int(np.count_nonzero(np.abs(decoded) > 1))))
    gaps = sorted((x for x in captions if not x["in_both_srt"]), key=lambda x: x["start_ms"])
    check([(x["event"], x["kind"], x["start_ms"]) for x in gaps] ==
          [("ac6003_006", "GRAPHICAL_CONTINUATION", 9466), ("ac6003_007", "GRAPHICAL_CONTINUATION", 20100),
           ("ac6003_007", "GRAPHICAL_CONTINUATION", 21567)], "subtitle gaps changed")
    check([(x["routed_primary416"], x["in_edit416"], x["over_full_scale"]) for x in summary] ==
          [(41, 22, 3), (34, 18, 7), (44, 9, 4)], "coverage or AAC changed")
    check(len(coverage) == 59 and len(routes) == 36 and len(media) == 9 and len(pixels) == 10
          and len(cues) == 45 and len(captions) == 30, "scope changed")
    stats = dict(groups=summary, files=len(media), route_rows=len(routes), event_codes=len(coverage),
                 events_replayed=sum(x["events_in_edit"] for x in summary),
                 hosts_checked=sum(x["runtime_hosts_checked"] for x in coverage),
                 audio_sources=len(cues), runtime_cues=sum(x["sound_clock"] == "RUNTIME" for x in cues),
                 voice_matches=sum(x["role"] == "VOICE" for x in cues), exact_srt_gaps=len(gaps),
                 publication_approved=False, production_allowed=False, state="QUARANTINED",
                 scope="Later candidates only. Edited order is not necessarily native. Source counts are not "
                       "a count of missing stories. Matched host keys do not prove lips, stops or full playback.")
    return {"SUMMARY.json": history.json_bytes(stats), "INPUTS.json": history.json_bytes(pins),
            "FILES.csv": history.csv_bytes(media), "EVENTS.csv": history.csv_bytes(coverage),
            "ROUTES.csv": history.csv_bytes(routes), "CAPTIONS.csv": history.csv_bytes(captions),
            "P16_BURN_IN.csv": history.csv_bytes(pixels),
            "AUDIO.csv": history.csv_bytes(cues), "MISSING_TEXT.csv": history.csv_bytes(gaps)}


if __name__ == "__main__":
    secondary.run_cli(__doc__, OUT, audit)
