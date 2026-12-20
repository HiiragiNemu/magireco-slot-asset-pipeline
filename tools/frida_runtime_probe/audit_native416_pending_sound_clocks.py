"""Reconcile unresolved native416 audio clocks. Natural tails are bounds, not stop commands."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import build_native416_guide_delivery as delivery
from .audit_final_media_history import check, sha

geo, history, base = delivery.geo, delivery.history, delivery.base
V444 = "24109E3C034BC31D0E90CC5DC92AA7C668FDB7708201752C561B073DAFFCF196"
V345 = "86A377EB2240704DA1CDB6E8DE6170E3B001C28A87B71BC291AE6262DB3BDA50"
V306 = "930FE20AB7FF7EFF2202A53048C9D0E0517C8A4C8A1F73E56A0200E2A20E8F7E"
OUT = "native416_pending_sound_clocks_v445_20261215"
SPF = 1600


def scene_role(primary_index, position):
    # Five events put a secondary scene before the primary in the archive.
    check(primary_index in {"0", "1"} and position in {"0", "1"}, "unknown scene slot")
    return "primary" if primary_index == position else "secondary"


def unique(rows, *keys):
    res = {tuple(x[k] for k in keys): x for x in rows}
    check(len(res) == len(rows), "ambiguous parent identity")
    return res


def primary_frame(x, host, cut):
    check(x["event"] == host["event"] == cut["event"] and x["host"] == host["host"] and
          x["family"] == host["family"] == cut["family"] and
          host["role"] == cut["role"] == "primary" and int(cut["cut_offset"]) == 0 and
          x["type3_address"] == cut["address"] == host["address"] and
          x["type3_sha256"] == cut["sha256"] and x["parent_frames"] == int(cut["cut_frames"]) and
          int(host["calls"]) > 0, "wrong event or cut")
    f = x["predicted_frame"]
    if x["comparison"] == "NO_INLINE_KEY":
        check(f == host["start"] == host["key_offset"] == "" and x["motion"] is None
              and host["status"] == "NO_KEY", "borrowed parent start")
        return None
    m = x["motion"]
    check(host["status"] == "STRUCTURAL_KEY" and isinstance(f, int) and 0 <= f < x["parent_frames"] and
          f == int(host["start"]) == m["fields"][0] and int(host["key_offset"]) == m["offset"] and
          json.loads(host["fields"]) == m["fields"] and json.loads(host["flags"]) == m["flags"],
          "parent clock conflict")
    return f


def bounds(start, samples, main_frames, local_end):
    check(samples > 0 and main_frames > 0 and local_end > 0, "empty audio or cut")
    if start is None:
        return dict(start_sample="", end_sample="", past_primary="", past_own_cut="", timing="MISSING_PARENT")
    check(start >= 0, "negative sample")
    end = start+samples
    over, own = max(0, end-main_frames*SPF), max(0, end-local_end*SPF)
    return dict(start_sample=start, end_sample=end, past_primary=over, past_own_cut=own,
                timing="REVIEW_STOP_OR_CARRY" if over or own else "INSIDE_BOUNDS_ONLY")


def secondary_sources(pins, sources, clocks):
    proof = []
    for req, src in sorted(sources.items()):
        path, digest, samples = Path(src["path"]), src["sha256"], src["samples"]
        wave = base.ogg.exact(path, digest, samples)
        pins[str(path)] = digest
        check(len(wave) == samples and (digest not in clocks or int(clocks[digest]["eos"]) == samples),
              "secondary source drift")
        proof.append(dict(request=req, sound_id=src["sound_id"], bus=src["bus"], path=str(path),
                          sha256=digest, in_v436=digest in clocks, samples=samples, pcm_sha256=sha(wave)))
    check(len(proof) == 9 and sum(not x["in_v436"] for x in proof) == 4, "secondary source changes")
    return proof


def build(root):
    pins = {}
    roster, = geo.readback(root, pins, delivery.OUT, V444, ["PENDING_SCOPE.csv"])
    pending = geo.keyed(roster, "family")
    check(len(pending) == 69 and not set(pending) & (set(delivery.old.HOLD) | set(delivery.old.QUARANTINE)),
          "blocked or missing family")

    def keep(rows):
        return [x for x in rows if x["family"] in pending]

    d, components, oggs = base.ogg.scope(root, pins)
    families, evt, cuts, hosts, layers, sec, sources, others = geo.readback(root, pins, base.sc.OUT,
        base.action.cz.V320, ["FAMILIES.csv", "EVENTS.csv", "CUTS.csv", "HOSTS.csv", "LAYERS.csv",
                             "SECONDARY.csv", "SOURCES.json", "OTHER_CUTS.csv"])
    idx, = geo.readback(root, pins, "native416_archive_index_v345_20261213", V345, ["MAIN.csv"])
    limits, = geo.readback(root, pins, "native416_v19_boundaries_v306_20261212", V306, ["BOUNDARIES.json"])
    recordings, corrections = geo.readback(root, pins, base.ogg.OUT, delivery.guide.story.audit.V436,
                                           ["CLOCKS.csv", "CORRECTIONS.csv"])
    clocks, changes = geo.keyed(recordings, "sha256"), geo.keyed(corrections, "sha256")
    proof = secondary_sources(pins, sources, clocks)
    metadata = geo.keyed(keep(families), "family")
    events = geo.keyed(keep(evt), "event")
    scenes = unique(keep(cuts), "event", "address")
    main = geo.keyed([x for x in scenes.values() if x["role"] == "primary"], "event")
    archive = unique(keep(idx), "label", "byte_position")
    h = unique(keep(hosts), "event", "address", "host")
    check(set(metadata) == set(pending) and set(main) == set(events) and len(events) == 3002 and
          len(h) == 11589 and len(scenes) == 3440 and set(scenes) == set(archive), "catalog mismatch")
    for k, cut in scenes.items():
        a = archive[k]
        check(a["event_key"] == events[k[0]]["key"] and
              cut["role"] == scene_role(events[k[0]]["primary_index"], a["main_position"]) and
              all(cut[i] == a[j] for i, j in (("family", "family"), ("scene", "scene"), ("cut", "cut"),
                   ("cut_offset", "shift"), ("cut_frames", "frames"), ("sha256", "cut_sha256"))),
              "different archive parent")
    spans = []
    per_event = defaultdict(list)

    def add(x, origin, src, start, clock, state, cut, host=None):
        name, req = x["event"], x["request"]
        digest, path = src["sha256"], Path(src["path"])
        check(x["family"] == events[name]["family"] and
              (x["bus"] in {"SE", "VOICE"} or (origin == "event" and state == "EXCLUDE_BGM")) and
              (src.get("bus", x["bus"]), str(src.get("sound_id", x["sound_id"]))) ==
              (x["bus"], str(x["sound_id"])), "recording or bus mismatch")
        history.link(pins, path, digest)
        n = int(src.get("samples", src.get("samples_48000")))
        if digest in clocks:
            check(int(clocks[digest]["eos"]) == n and Path(clocks[digest]["path"]) == path,
                  "do not correct EOS twice")
        else:
            check(origin == "secondary" and req in sources, "unverified source")
        end = int(cut["cut_offset"])+int(cut["cut_frames"])
        fields = bounds(start, n, int(main[name]["cut_frames"]), end)
        row = dict(family=x["family"], event=name, origin=origin, host=x.get("host", ""),
                   parent_request=x.get("parent_request", ""), request=req, bus=x["bus"], sound_id=x["sound_id"],
                   slot=x.get("slot", ""), address=cut["address"], cut_sha256=cut["sha256"],
                   host_sha256=host["sha256"] if host else "", key_offset=host["key_offset"] if host else "",
                   scene=cut["scene"], parent_frames=main[name]["cut_frames"], local_end_frame=end,
                   comparison=state, clock=clock, old_frame=x.get("legacy_frame", ""),
                   parent_frame="" if start is None or origin == "event" else start//SPF,
                   samples=n, sha256=digest, in_v436=digest in clocks, demux_delta=changes.get(digest, {}).get("demux_delta", ""),
                   **fields, render_allowed=False)
        spans.append(row)
        per_event[name].append(row)

    for x in keep(d["callbacks"]):
        name = x["event"]
        host = h[name, x["type3_address"], x["host"]]
        f = primary_frame(x, host, main[name])
        check(not x["runtime_motion_match"] and not x["observed_ms"] and not x["approve"], "new live evidence")
        add(x, "primary", d["sources"][x["request"]], None if f is None else SPF*f,
            "missing" if f is None else "parent_frame", x["comparison"], main[name], host)
    for x in keep(sec):
        k = x["event"], x["address"]
        host = h[k+(x["host"],)]
        check(x["role"] == host["role"] == scenes[k]["role"] == "secondary" and
              host["status"] == "STRUCTURAL_KEY" and x["frame"] == host["start"] and
              int(x["sample"]) == int(x["frame"])*SPF and int(x["slot"]) < int(host["calls"]),
              "secondary clock mismatch")
        add(x, "secondary", sources[x["request"]], int(x["sample"]), "scene_global_frame",
            "SECONDARY_KEY", scenes[k], host)
    for x in keep(components):
        check(x["event_key"] == events[x["event"]]["key"] and
              (x["bus"] == "BGM") == (x["disposition"] == "EXCLUDE_BGM"), "wrong event bus")
        add(x, "event", oggs[x["ogg_name"]], int(x["start_ms"])*48, "event_ms", x["disposition"], main[x["event"]])
    return finish(pins, pending, metadata, spans, per_event, proof, events, keep(layers), keep(others), limits)


def finish(pins, pending, metadata, spans, per_event, proof, events, layers, others, limits):
    direct = [x for x in spans if x["origin"] == "primary"]
    exceptions = [x for x in direct if x["comparison"] != "SAME_START"]
    tails = [x for x in direct if x["timing"] == "REVIEW_STOP_OR_CARRY"]
    check(Counter(x["comparison"] for x in direct) == dict(SAME_START=2230, DIFFERENT_START=10,
          RECOVERED_KEY=7, NO_INLINE_KEY=3) and len(exceptions) == 20 and
          Counter(x["bus"] for x in tails) == dict(VOICE=250, SE=3) and len({x["family"] for x in tails}) == 23,
          "direct exceptions drift")
    check({x["event"]: x["request"] for x in exceptions if x["timing"] == "MISSING_PARENT"} ==
          {"ac0401_021": "4242", "ac4911_003": "2760", "ac7211_018": "3284"} and
          {x["event"]: x["past_primary"] for x in exceptions if x["timing"] == "REVIEW_STOP_OR_CARRY"} ==
          {"ac0913_106": 142747}, "unexpected exception clock")
    broken, = [x for x in spans if x["comparison"] == "BLOCK_DURATION"]
    limit = limits["ac6002_016"]
    check((broken["event"], broken["request"], broken["parent_request"], broken["sound_id"]) ==
          ("ac6002_016", "2132", "2134", "9515") and broken["samples"] == limit["pcm"]["samples"] == 499681
          and limit["smz_minus_ogg_samples"] == 324320 and limit["status"] == "BLOCK_DURATION", "duration hold")
    by_family = defaultdict(list)
    for x in spans:
        by_family[x["family"]].append(x)
    nontable = Counter(x["family"] for x in others if x["status"] == "NO_TYPE2_LINK")
    dims = Counter(x["family"] for x in layers if (x["width"], x["height"]) == ("416", "232"))
    movie = Counter(x["family"] for x in layers)
    rows, boundaries = [], []
    for name, ev in events.items():
        active = [x for x in per_event[name] if x["bus"] != "BGM"]
        known = [x for x in active if x["end_sample"] != ""]
        boundaries.append(dict(family=ev["family"], event=name, routes=ev["routes"], secondary=ev["secondary"],
                               primary_index=ev["primary_index"],
                               overlay=bool(ev["overlays"]), primary_calls=sum(x["origin"] == "primary" for x in active),
                               total_non_bgm=len(active), missing=len(active)-len(known),
                               known_ends_max=max((x["end_sample"] for x in known), default=""),
                               past_primary_max=max((x["past_primary"] for x in known), default=""),
                               past_own_max=max((x["past_own_cut"] for x in known), default=""),
                               blocked_duration=any(x["comparison"] == "BLOCK_DURATION" for x in active),
                               render_allowed=False))
    grouped = defaultdict(list)
    for e in boundaries:
        grouped[e["family"]].append(e)
    for f, todo in pending.items():
        m, calls, ev = metadata[f], by_family[f], grouped[f]
        n = Counter(x["origin"] for x in calls)
        check(len(ev) == int(todo["events"]) == int(m["event_count"]) and m["review"] == todo["state"]
              and int(m["primary_calls"]) == n["primary"] and int(m["secondary_calls"]) == n["secondary"] and
              int(m["movie_layers"]) == movie[f], "family counts")
        rows.append(dict(family=f, state=todo["state"], events=len(ev), direct=n["primary"], secondary=n["secondary"],
                         event_parts=n["event"], bgm_excluded=sum(x["bus"] == "BGM" for x in calls),
                         missing=sum(x["missing"] for x in ev), blocked_duration=sum(x["blocked_duration"] for x in ev),
                         outside_primary=sum(bool(x["past_primary_max"]) for x in ev),
                         outside_own=sum(bool(x["past_own_max"]) for x in ev),
                         overlay_events=sum(x["overlay"] for x in ev), secondary_scenes=m["named_secondary"],
                         held_hosts=m["held_sites"], layers=movie[f], native416_layers=dims[f],
                         missing_tables=m["no_table"], unlinked_cuts=nontable[f], lockframe=m["lockframe"],
                         no_audio_evidence=not calls, render_allowed=False))
    counts = Counter(x["origin"] for x in spans)
    correction = Counter(x["origin"] for x in spans if x["demux_delta"] != "")
    check(correction == dict(primary=137, event=16) and
          {x["event"] for x in boundaries if x["primary_index"] == "1"} ==
          {"ac0913_112", "ac4908_033", "ac4908_039", "ac4912_005", "ac4912_006"}, "origin or scene drift")
    check(counts == dict(primary=2250, secondary=161, event=3078) and
          sum(not x["in_v436"] for x in spans) == 64 and
          Counter(x["comparison"] for x in spans if x["origin"] == "event") ==
          dict(REQUIRES_SCHEDULE=2813, EXCLUDE_BGM=264, BLOCK_DURATION=1), "source scope drift")
    summary = dict(families=len(rows), events=len(events), primary_events=len({x["event"] for x in direct}),
                   primary_second=[x["event"] for x in boundaries if x["primary_index"] == "1"],
                   origins=counts, origin_corrections=correction, direct_by_state=Counter(x["timing"] for x in direct),
                   by_origin_outside_primary=Counter(x["origin"] for x in spans if x["past_primary"] and x["bus"] != "BGM"),
                   by_origin_outside_own=Counter(x["origin"] for x in spans if x["past_own_cut"] and x["bus"] != "BGM"),
                   non_bgm_overrun_events=sum(bool(x["past_primary_max"]) for x in boundaries),
                   missing_parent=3, recovered=7, different=10, secondary_added_sources=4,
                   secondary_uses_outside_v436=64, no_calls=[x["family"] for x in rows if x["no_audio_evidence"]],
                   blocked_duration=broken, render_allowed=False, upload=False, human_approved=False,
                   note="Non-additive evidence sites. No observed stops inferred from EOS or parent cut length.")
    return base.policy.outputs(summary, pins, FAMILIES=rows, EVENTS=boundaries, AUDIO_SITES=spans,
                               PRIMARY_EXCEPTIONS=exceptions, SECONDARY_RECORDINGS=proof)


def run(root, mode):
    docs = build(root)
    delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), "69 families / 3002 events / 20 direct exceptions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
