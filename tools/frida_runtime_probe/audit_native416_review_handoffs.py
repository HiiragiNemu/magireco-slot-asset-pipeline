"""Audit possible same-slot SE handoffs and test the actual first-watch AAC, not device output.

An event pair is a source diagnostic. One editorial occurrence may cover several
event keys, and a single film may have many occurrences. Do not count as films.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_fade_dispatch as fade
from .audit_final_media_history import check, sha

geo, fam, matrix, clk, locks = fade.geo, fade.fam, fade.matrix, fade.clk, fade.locks
watch = fade.prev.watch
OUT = "native416_review_handoffs_v507_20261216"
V506 = "17468D84D459F79E9B281C24703A97545A9E96E8D11675B191B77BAEE07C0938"
GROUPS = {"ac0908": "4", "ac7210": "8", "ac0911": "22", "ac0914": "40", "ac0912": "41"}


def placement(z, component, w, slots, clock):
    direct = fade.cmd.match_play(component, w, slots)
    check(all(str(v) == z[k] for k, v in direct.items()) and
          (component["family"], component["event"], component["event_key"]) ==
          (z["dispatcher"], z["event"], z["event_key"]) and Path(clock["path"]).name == direct["ogg"],
          "source component mismatch")
    check(w[4] == 0 and int(z["nominal_slots_1"]) == w[0]+1 and int(z["delay_ms"]) == w[3]
          and w[20] == int(z["ref20"]) and int(clock["eos"]) > 0, "direct slot mismatch")
    check((direct["bus"] == "BGM") == (component["disposition"] == "EXCLUDE_BGM"), "music mismatch")
    tick = clk.event_tick(w[3])
    return dict(event=z["event"], family=z["family"], origin="event", slot=w[0]+1, bus=z["bus"],
                parent=int(z["request"]), request=w[20], order=int(z["sound_order"]),
                command=int(z["command_index"]), nominal=w[3]*48, tick=tick, projected=tick*800,
                source_sha256=clock["sha256"], length=int(clock["eos"]),
                blocked=component["disposition"] != "REQUIRES_SCHEDULE")


def direct(root, pins, scope):
    events, ops = geo.readback(root, pins, matrix.CMD, matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    six = clk.base.ogg.prior.six
    leaves, = geo.readback(root, pins, six.COVER, six.V342, ["EVENT_COMPONENTS.csv"])
    clocks, = geo.readback(root, pins, clk.base.ogg.OUT, fade.cmd.delivery.guide.story.audit.V436, ["CLOCKS.csv"])
    by_name = {Path(x["path"]).name: x for x in clocks}
    by_hash = geo.keyed(clocks, "sha256")
    pool = {(z["event_key"], z["parent_request"], z["request"], z["start_ms"]): z for z in leaves}
    check(len(pool) == len(leaves) == 4427 and len(by_name) == len(clocks) == 2406 and len(events) == 3969
          and {z["family"] for z in events} == set(scope)-{"ac7111"}
          and scope["ac7111"] == "CLASSIFICATION_PENDING"
          and {(z["family"], z["dispatcher"]) for z in ops if z["family"] != z["dispatcher"]}
          == {("ac7109", "ac7108")}, "source denominator drift")
    _, slots, reqs, _ = fade.cmd.tables(root, pins)
    placements, controls = [], defaultdict(list)
    for z in ops:
        w = reqs[int(z["request"])][int(z["command_index"])]
        if z["operation"] == "PLAY":
            c = pool.pop((z["event_key"], z["request"], z["ref20"], z["delay_ms"]))
            placements.append(placement(z, c, w, slots, by_name[z["ogg"]]))
        elif z["operation"].startswith("STOP"):
            targets = fade.control_slots(*w[:3])
            controls[z["event"]].append(dict(z, nominal_slots_1="|".join(map(str, targets))))
    check(not pool and Counter(z["bus"] for z in placements) == dict(SE=4035, VOICE=14, BGM=378)
          and [(z["event"], z["request"]) for z in placements if z["blocked"] and z["bus"] != "BGM"]
          == [("ac6002_016", 2132)], "unresolved scope changed")
    pairs, reorders = clk.candidates(placements, controls)
    result, sources = clk.analyze(pairs, by_hash, pins)
    return events, placements, result, sources, reorders, by_hash


def reconcile(previous, result, scope):
    old = [x for x in previous if x["a_order"] and x["b_order"]]
    pending = [x for x in result if scope[x["family"]] in ("AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING")]
    def signature(z):
        return tuple(str(z[k]) for k in (
            "event", "slot", "a_request", "b_request", "a_parent", "b_parent", "a_order", "b_order",
            "a_start", "b_start", "a_sha256", "b_sha256", "nominal_overlap", "projected_overlap",
            "screen", "kind", "raw_stops", "shared_ge_minus48_10ms", "full_pcm_equal"))
    check(Counter(map(signature, old)) == Counter(map(signature, pending)),
          "earlier direct comparison changed; retain the separate callback screen")
    return len(old), len(previous)-len(old)


def diagnostic(stems, target, decoded, due):
    """Fit the old sound against known companions at actual table offsets; test removal as a control."""
    check(len({k for k, _, _ in stems}) == len(stems) and target in {k for k, _, _ in stems},
          "ambiguous reference")
    first, *others = sorted(stems, key=lambda a: a[0] != target)
    check(first[1] <= due-7200 and due+24000 <= min(len(decoded), first[1]+len(first[2])),
          "insufficient in-chapter coverage")

    def fit(start, end):
        arr = []
        for _, offset, wave in [first, *others]:
            check(offset >= 0, "negative stem time")
            segment = np.zeros_like(decoded[start:end])
            i, j = max(offset, start), min(offset+len(wave), end)
            if j > i:
                segment[i-start:j-start] = wave[i-offset:j-offset]
            arr.append(segment)
        measured = clk.dispatch.isolate(arr+[decoded[start:end]])
        negative = clk.dispatch.isolate(arr+[sum(arr[1:], np.zeros_like(arr[0]))])
        check(abs(negative["gain"]) < .00001, "old signal found in constructed negative")
        return measured, negative

    pre, _ = fit(due-7200, due-3200)
    post, negative = fit(due, due+24000)
    supported = (pre["cosine"] > .8 and pre["gain"] > .1 and post["cosine"] > .3 and
                 .7*pre["gain"] < post["gain"] < 1.3*pre["gain"])
    return dict(pre_cosine=pre["cosine"], pre_gain=pre["gain"], post_cosine=post["cosine"],
                post_gain=post["gain"], negative_gain=negative["gain"], retained=supported)


def group_audio(pins, primary, report, edits, links):
    group = primary["group"]
    check(report["strict_no_bgm"] and report["family"] == primary["family"]
          and primary["human_status"] == "HUMAN_PLAYBACK_REQUIRED", "changed playback state")
    files = []
    for m in report["media"]:
        lang, path = m["edition"], Path(m["path"])
        edit, = [e for e in edits if e["group"] == group and e["edition"] == lang]
        link, = [x for x in links if int(x["组号"]) == int(group) and x["原始路径"] == str(path)]
        dest = Path(link["交付路径"])
        check(edit["status"] == "FIRST_WATCH" and edit["approved"] == edit["upload"] == "False"
              and edit["path"] == str(path) and dest.samefile(path) and link["方式"] == "hardlink"
              and link["人工状态"] == "HUMAN_PLAYBACK_REQUIRED" and link["投稿"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
              and link["SHA256"] == edit["sha256"] == m["sha256"] and int(edit["frames"]) == m["frame_count"]
              and (m["audio_codec"], m["audio_sample_rate"], m["audio_channels"]) == ("aac", 48000, 2)
              and (m["width"], m["height"], m["frame_rate"]) == (416, 232, "30/1"), "watch file drift")
        geo.history.link(pins, path, m["sha256"])
        aac = watch.rocket.cap.stream_sha(path, "a:0")
        check(aac == report["checks"][lang]["aac_sha256" if group == "22" else "aac"], "AAC drift")
        files.append(dict(group=group, edition=lang, path=str(path), sha256=m["sha256"], aac_sha256=aac,
                          delivery=str(dest), samefile=True, approved=False))
    check(Counter(x["edition"] for x in files) == Counter(("none", "ja", "zh"))
          and len({x["aac_sha256"] for x in files}) == 1
          and any(x["path"] == primary["source_file"] and x["sha256"] == primary["sha256"] for x in files),
          "not a single mix across editions")
    decoded = watch.rocket.limit.audio(Path(primary["source_file"]))
    check(len(decoded) >= int(primary["frame_count"])*1600, "short AAC")
    return files, decoded


def presentation(group, chapter, mapping):
    if group == "41":
        k = chapter["result"]
        return mapping.get(k, []), chapter["transition"]
    if group == "4":
        return chapter["source_events"], chapter["start_frame"]
    return [chapter["event"]], chapter["start_frame"]


def measure(root, pins, result, scope, placements, clocks):
    watched, edits, info = geo.readback(root, pins, locks.WATCH, locks.V483,
                                        ["FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv", "SUMMARY.json"])
    link_file = "02_全部64个版本.csv"
    links = geo.pinned(pins, Path(info["delivery"])/link_file, info["index_sha256"][link_file])
    routes, cuts = geo.readback(root, pins, watch.OUT, fade.prev.V504, ["ROUTES.csv", "RESULTS.csv"])
    refs, mapping = {}, defaultdict(list)
    index = geo.keyed(cuts, "event")
    for route in routes:
        event, rep = route["result"], route["representative"]
        check(route["commands_equal"] == "True" and rep in index and refs.setdefault(event, rep) == rep,
              "guide alias changed")
    for event, rep in sorted(refs.items()):
        mapping[rep].append(event)
    check(len(refs) == 98 and len(mapping) == 14, "guide alias coverage")
    focus = [z for z in result if scope[z["family"]].startswith("FIRST_WATCH")]
    matches = geo.keyed(focus, "event")
    check(len(matches) == 111 and {z["family"] for z in focus} == set(GROUPS), "watch scope")
    bank, assets, windows, covered = {}, [], [], []

    def pcm(h):
        if h not in bank:
            cl = clocks[h]
            path = Path(cl["path"])
            bank[h] = clk.base.ogg.exact(path, h, int(cl["eos"]))
            pins[str(path)] = h
        return bank[h]

    def signature(e):
        return sorted((z["request"], z["nominal"], z["source_sha256"]) for z in placements
                      if z["event"] == e and z["bus"] != "BGM")

    for family, group in GROUPS.items():
        row, = [w for w in watched if w["group"] == group and w["family"] == family]
        doc = geo.pinned(pins, Path(row["evidence_path"]), row["evidence_sha256"])
        files, decoded = group_audio(pins, row, doc, edits, links)
        assets.extend(files)
        for chapter in doc["chapters"]:
            siblings, frame = presentation(group, chapter, mapping)
            hits = [e for e in siblings if e in matches]
            if not hits:
                continue
            check(len(hits) == len(siblings) and len(hits) == len(set(hits)), "unbound chapter key")
            rep = chapter["result"] if group == "41" else hits[0]
            x = matches[rep]
            base = signature(rep)
            check(rep in hits and all(signature(e) == base for e in hits) and x["kind"] == "SAME_ROOT_SEQUENCE",
                  "incompatible alias or handoff")
            covered.extend(hits)
            stems = [(req, offset, pcm(h)) for req, offset, h in base]
            if group == "40":
                local = [z for z in doc["audio_events"] if z["event"] == rep]
                check(sorted((int(z["request"]), z["local_sample"], z["sha256"])
                             for z in local if z["bus"] == "SE") == base, "different effect positions")
                voices = [(int(z["request"]), z["local_sample"], pcm(z["sha256"]))
                          for z in local if z["bus"] == "VOICE"]
                check(sorted(t[0] for t in voices) == [8333, 8334], "different voice companions")
                stems.extend(voices)
            due = x["projected_begin"]
            start, end = frame*1600, chapter["end_frame_exclusive"]*1600
            test = diagnostic(stems, x["a_request"], decoded[start:end], due)
            if group == "41":
                prior = index[rep]
                check(int(prior["sample_start"]) == start+due and due+24000 <= 50*1600
                      and abs(float(prior["post_gain"])-test["post_gain"]) < .00001, "guide projection drift")
            windows.append(dict(group=group, family=family, representative=rep, source_events="|".join(hits),
                                frame=frame, start_sample=start+due, end_sample_exclusive=start+due+24000,
                                start_seconds=round((start+due)/48000, 6), end_seconds=round((start+due)/48000+.5, 6),
                                **{k: x[k] for k in ("slot", "a_request", "b_request", "same_root_prior_stop_tick")},
                                **test, active_on_device="UNKNOWN", trim=False, human_approved=False))
    check(Counter(covered) == Counter(matches.keys()) and len(windows) == 24 and len(assets) == 15,
          "incomplete editorial mapping")
    return windows, assets


def build(root):
    pins = {}
    base, = geo.readback(root, pins, locks.WATCH, locks.V483, ["FAMILY_SCOPE.csv"])
    scope = {z["family"]: z["status"] for z in base}
    prior, = geo.readback(root, pins, clk.OUT, fade.V459, ["COLLISIONS.csv"])
    fades, = geo.readback(root, pins, fade.OUT, V506, ["FADES.csv"])
    events, placements, result, sources, reorders, clocks = direct(root, pins, scope)
    prev_count, callback = reconcile(prior, result, scope)
    check((prev_count, callback) == (244, 35) and len(scope) == 116 and len(result) == 390
          and len({z["event"] for z in result}) == 265 and all(z["bus"] == "SE" for z in result)
          and not {z["event"] for z in fades} & {z["event"] for z in result}, "pair denominator drift")
    windows, files = measure(root, pins, result, scope, placements, clocks)
    for z in result:
        z.update(status=scope[z["family"]], review_group=GROUPS.get(z["family"], ""), automatic_trim=False)
    by_family = []
    for family, status in sorted(scope.items()):
        items = [z for z in result if z["family"] == family]
        by_family.append(dict(family=family, status=status, review_group=GROUPS.get(family, ""),
                              source_events=sum(z["family"] == family for z in events),
                              direct_plays=sum(z["family"] == family for z in placements),
                              collision_events=len({z["event"] for z in items}), source_pairs=len(items),
                              windows=sum(z["family"] == family for z in windows), approved=False))
    summary = dict(families=len(scope), events=len(events), direct_plays=len(placements), excluded_bgm=378,
                   duration_blocked=1, pairs=len(result), collision_events=265, source_ogg=len(sources),
                   families_with_pairs=sum(z["source_pairs"] > 0 for z in by_family), pending_pairs=prev_count,
                   distinct_callback_scope=callback, ties=sum(z["kind"] == "TIED_PLAY_NO_WINNER" for z in result),
                   same_pcm=sum(z["full_pcm_equal"] for z in result),
                   prior_stop_pairs=sum(z["same_root_prior_stop_tick"] is not None for z in result),
                   hold_pairs=sum(z["status"] == "HOLD" for z in result),
                   quarantine_pairs=sum(z["status"] == "QUARANTINED" for z in result),
                   watch_pairs=sum(bool(z["review_group"]) for z in result), review_groups=5, editions=len(files),
                   distinct_windows=len(windows), retained=sum(z["retained"] for z in windows),
                   negative_positives=sum(abs(z["negative_gain"]) >= .00001 for z in windows),
                   scope="Event-level nonmusic source overlaps; actual old SE tail measured only in listed watch "
                         "windows. A matching AAC does not prove a specific device voice, trigger, or stopping sample. "
                         "Not a count of defects or movies; no inference for other callbacks or across events.",
                   render_allowed=False, human_approved=False, upload=False)
    return fam.stages.policy.outputs(summary, pins, FAMILIES=by_family, PAIRS=result, SOURCES=sources,
                                     REORDERED=reorders, WINDOWS=windows, FILES=files)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
