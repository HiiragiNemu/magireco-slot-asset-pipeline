"""Join the two compact editorial clocks to all primary voices, root commands and secondary layers."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from . import audit_native416_collection_clock as edl
from . import audit_ac1101_secondary_scope as secondary
from . import audit_ac7210_title_clock as title
from .audit_final_media_history import check, sha

geo, fam, trim, SPF = edl.geo, edl.fam, edl.trim, edl.SPF
audit, mapping, audio = trim.audit, trim.mapping, trim.sound
OUT = "native416_collection_layers_v583_20261216"
V582 = "67A6F6124344537191902174BA7BAFBCA93A88AEB2497720C4640BEA2C23A71A"
V415 = "D4EE7A2D1B495EE3D833B6B7DDD8CFCA5C8BD4800894C788799944B0A66BC316"
ROCKET = "ac7210_004"


def bind_voice(ch, host, cb, direct, cue, report, pages):
    event, q = ch["event"], cue["request"]
    frame, offset = int(host["start"]), int(ch["out"])
    shift = offset-int(ch["first"])
    check(host["role"] == "primary" and host["status"] == "STRUCTURAL_KEY" and
          host["host"] == report["host"] == cb["host"] and cb["event"] == report["event"] == event and
          host["sha256"] == direct["chunks"][cb["host"]]["sha256"] and
          cb["motion"] == dict(offset=int(host["key_offset"]), fields=json.loads(host["fields"]),
                               flags=json.loads(host["flags"])) and cb["predicted_frame"] == frame and
          report["basis"] in ("PARENT_STATIC_KEY", "PARENT_RUNTIME_KEY"), "unbound parent timing")
    a, b = report["start"]+shift, report["end"]+shift
    first, end = int(cue["new_start"]), int(cue["new_end"])
    check(cue["event"] == event and report["requests"] == cb["request"] == q and
          cb["bus"] == cue["bus"] == "VOICE" and a == frame+offset and first == a*SPF and
          end == first+int(cue["samples"]) and end <= b*SPF <= int(ch["out_end"])*SPF and
          frame == cb["motion"]["fields"][0] and report["first"] == report["start"] and
          report["stop"] == int(ch["first"])+cb["motion"]["fields"][1]+1, "voice/page drift")
    check(sorted(z["edition"] for z in pages) == ["ja", "zh"] and all(z["event"] == event and
          int(z["page"]) == report["page"] and int(z["first"]) == a and int(z["end"]) == b
          and z["text"].strip() for z in pages), "caption pair drift")
    return dict(group=ch["group"], event=event, request=q, page=report["page"], host=host["host"],
                basis=report["basis"], local=frame, source_first=report["start"], source_end=report["end"],
                first=a, end=b, voice_first=first, voice_end=end, samples_after_voice=b*SPF-end,
                display_extension=b-shift-report["stop"], cut_sha256=cb["type3_sha256"],
                host_sha256=host["sha256"], approval=False)


def components(clocks, cuts, scenes, hosts, layers, schedule):
    by_scene = {(z["event"], z["role"]): z for z in scenes if z["event"] in clocks}
    check(len(cuts) == len(by_scene) == 20 and len(hosts) == 39 and len(layers) == 38, "scene scope")
    basis, extras = {}, []
    for cut in cuts:
        e, role = cut["event"], cut["role"]
        ref = by_scene.pop((e, role))
        part = [z for z in hosts if z["event"] == e and z["role"] == role]
        check(ref["scene_sha256"] == cut["sha256"] and ref["cut"] == cut["cut"] and
              ref["exit_observed"] == "False" and ref["frames"] == cut["cut_frames"] and
              ref["offset"] == cut["cut_offset"] and len(part) == int(ref["matched"]), "motion snapshot drift")
        for h in part:
            slots = [z for z in layers if z["event"] == e and z["host"] == h["host"]]
            check(len(slots) == int(h["layers"]) and not h["non_movie"] and h["address"] == cut["address"]
                  and h["status"] == "STRUCTURAL_KEY", "unexpected layer")
            if h["host"] == clocks[e]["host"]:
                check(role == "primary" and slots and h["calls"] == "0", "not a clean base")
                for z in slots:
                    key = e, z["element"]
                    check(key not in basis, "duplicate movie slot")
                    basis[key] = z
            elif h["host"] in (title.TITLE, title.DARK):
                extras.extend(slots)
            else:
                check(not slots and h["calls"] == "1" and h["host"].startswith("cap") and role == "primary",
                      "unexplained non-base layer")
    seen = set()
    for z in schedule:
        k = z["event"], z["slot"]
        slot = basis[k]
        seen.add(k)
        a, b = int(z["source_index"]), int(z["next_index"])
        step = int(z["step"])
        check(slot["identity"] == z["identity"] and step in (0, 1) and 0 <= a < int(slot["source_frames"])
              and b == a+step*(int(z["out_end"])-int(z["out"])) <= int(slot["source_frames"]),
              "span exceeds its original slot")
    check(len(basis) == 33 and set(basis) == seen and len(extras) == 5 and not by_scene, "partial coverage")
    return extras


def commands(ops, tables, ledger, edits, sources):
    _, slots, reqs, labels = tables
    evidence = []
    remaining = {(x["event"], x["request"]): x for x in ledger if x["bus"] == "SE"}
    check(len(remaining) == 20 and len(ops) == 23, "SE count")
    for x in ops:
        event, parent, j = x["event"], int(x["request"]), int(x["command_index"])
        op = secondary.cmd.decode_operation(reqs[parent][j], parent)
        check(all(x[k] == str(v) for k, v in op.items()) and labels[parent] == x["label"], "command drift")
        delay, q = op["delay_ms"], x["ref20"]
        out = int(edits[event]["out"])*SPF+delay*48
        if op["operation"] == "STOP_MASK":
            check(event == "ac7210_002" and parent == 75 and op["nominal_slots_1"] == "8|9|10|22|23|24",
                  "unknown stop scope")
            action = "CONTROL_ONLY"
        else:
            lane = secondary.cmd.channels.validate_leaf(reqs, slots, parent, int(q), delay, int(x["sound_id"]))
            check(str(lane) == x["nominal_slots_1"] and op["operation"] == "PLAY", "command slot")
            if x["bus"] == "BGM":
                check(parent == 10411 and q == "226" and x["sound_id"] == "551" and
                      delay == 3260 and (event, q) not in sources, "unexpected music")
                action = "EXCLUDE_BGM"
            else:
                s = remaining.pop((event, q))
                entry = sources[event, q]
                check(entry["sound_id"] == x["sound_id"] and entry["bus"] == x["bus"] == "SE" and
                      int(s["new_start"]) == out and int(s["local"]) == delay*48, "SE onset mismatch")
                action = "IN_EDIT"
        evidence.append(dict(event=event, parent=parent, command=j, request=q, operation=op["operation"],
                             slots=op["nominal_slots_1"], delay_ms=delay, schedule_sample=out, action=action,
                             past_edit=out >= int(edits[event]["out_end"])*SPF))
    check(not remaining and Counter(x["action"] for x in evidence) ==
          dict(EXCLUDE_BGM=2, CONTROL_ONLY=1, IN_EDIT=20), "lost command")
    return evidence


def effect_spans(extras, entries, table, transition, packs):
    rows, alpha = [], None
    catalog = geo.keyed(entries, "identity")
    for x in extras:
        ident = x["identity"]
        src = catalog.pop(ident)
        color, mask, ids, stats = title.effects.planes(packs, src, src["sha256"])
        check(all(str(v) == src[k] for k, v in stats.items()) and stats["ignored_sfa_packets"] == 0 and
              x["source_frames"] == src["frames"] and x["width"] == src["width"] and x["height"] == src["height"],
              "effect digest or shape")
        if x["host"] == title.TITLE:
            matches = [z for z in table if z["identity"] == ident]
            check(all(ids[int(z["source_frame"])] == z["pair"] and z["state"] == src["state"] and
                      z["event"] == x["event"] for z in matches), "title pair")
            shown = [int(z["frame"]) for z in matches if z["signal"] == "True"]
            action = "TITLE_ADDITIVE" if src["state"] == "3" else "TITLE_NORMAL"
        else:
            check(x["host"] == transition["host"] == title.DARK and x["event"] == ROCKET and
                  ident == "patch:1803" and x["first"] == transition["offset"] and
                  (color[:, :208*120] == 16).all() and (color[:, 208*120:] == 128).all() and
                  not mask[0].any() and mask[1:].max(1).min() > 0 and mask.max() == 153, "not dark overlay")
            alpha = mask
            shown = [int(x["first"])+i for i in np.flatnonzero(mask.any(axis=1)).tolist()]
            action = "BLACK_MASK"
        check(shown and shown == list(range(shown[0], shown[-1]+1)), "unexpected nonzero range")
        rows.append(dict(event=x["event"], layer=action, identity=ident, source_sha256=src["sha256"],
                         first=shown[0], end=shown[-1]+1, signal_frames=len(shown), disposition="EFFECT_ONLY",
                         added_to_story=False))
    check(not catalog and alpha is not None and len(table) == 490, "effects unresolved")
    return rows, alpha


def count_overlap(a, b, others):
    return sum(any(start <= t < end for start, end in others) for t in range(a, b))


def map_edits(schedules, chapters, effects, voices, calls):
    result = []
    for s in schedules:
        e = s["event"]
        left, right = int(s["out"]), int(s["out_end"])
        ch = chapters[e]
        offset = int(ch["out"])
        local = left-offset
        check(left < right <= int(ch["out_end"]) and local == int(s["first"])-int(ch["first"]) >= 0
              and int(s["end"])-int(s["first"]) == right-left, "wrong offset")
        text = [(q["first"], q["end"]) for q in voices if q["event"] == e]
        extra = [(offset+q["first"], offset+q["end"]) for q in effects if q["event"] == e]
        voice = [(q["voice_first"]//SPF, (q["voice_end"]+SPF-1)//SPF) for q in voices if q["event"] == e]
        fx = [(int(q["new_start"])//SPF, (int(q["new_end"])+SPF-1)//SPF)
              for q in calls if q["event"] == e and q["bus"] == "SE"]
        result.append(dict(**s, local=local, caption=count_overlap(left, right, text),
                           voice_range=count_overlap(left, right, voice), se_range=count_overlap(left, right, fx),
                           effect=count_overlap(left, right, extra)))
    return result


def build(root):
    pins = {}
    schedules, = geo.readback(root, pins, edl.OUT, V582, ["EDL.csv"])
    parts, calls, pages = geo.readback(root, pins, mapping.tails.OUT, mapping.V490,
                                      ["CHAPTERS.csv", "CALLS.csv", "PAGES.csv"])
    clocks, = geo.readback(root, pins, mapping.units.OUT, audit.V411, ["BASE_CLOCKS.csv"])
    scenes, = geo.readback(root, pins, trim.exits.OUT, trim.V579, ["SCENES.csv"])
    layers, _, packs = audit.src.sources(root, pins)
    hosts, cuts, sites, assets = secondary.sec.tables(root, pins, "HOSTS.csv", "CUTS.csv", "SECONDARY.csv",
                                                     "SOURCES.json")
    entries, table, transitions = geo.readback(root, pins, title.OUT, V415,
                                              ["SOURCES.csv", "TITLE_CLOCK.csv", "TRANSITIONS.csv"])
    edits = geo.keyed(parts, "event")
    def select(data):
        return [q for q in data if q["event"] in edits]

    extras = components(geo.keyed(clocks, "event"), select(cuts), scenes, select(hosts), select(layers), schedules)
    transition, = select(transitions)
    effects, alpha = effect_spans(extras, entries, table, transition, packs)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", secondary.clocks.sc.DIRECT)
    refs = {(z["event"], z["request"]): z for z in select(direct["callbacks"])}
    ops, = geo.readback(root, pins, secondary.cmd.OUT, secondary.prev.V454, ["COMMANDS.csv"])
    records, pending = geo.readback(root, pins, audio.OUT, edl.units.V410, ["CUES.csv", "PENDING.csv"])
    old = {(z["event"], z["request"]): z for z in select(records)}
    check(len(old) == len(calls) == 38 and len(refs) == 18, "cue scope")
    tables = secondary.cmd.tables(root, pins)
    _, slots, reqs, labels = tables
    results = commands(select(ops), tables, calls, edits, old)
    queue, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FIRST_WATCH.csv"])
    voices, seen = [], set()
    for g in ("7", "8"):
        q, = [z for z in queue if z["group"] == g]
        report, doc = audio.prior_mix(q, pins)
        check(not report["human_approved"] and not report["publishable"] and not report["runtime_exact"],
              "unexpected promotion")
        check({(x["event"], x["request"]) for x in doc["mix"]["excluded"]} ==
              {(z["event"], z["request"]) for z in results if edits[z["event"]]["group"] == g
               and z["action"] == "EXCLUDE_BGM"}, "music changed")
        for w in report["captions"]["page_windows"]:
            e, req = w["event"], w["requests"]
            cb = refs.pop((e, req))
            src, chunk = direct["sources"][req], direct["chunks"][cb["host"]]
            host, = [h for h in hosts if h["event"] == e and h["host"] == cb["host"]]
            cut, = [z for z in cuts if z["event"] == e and z["role"] == "primary"]
            cue, = [t for t in calls if t["event"] == e and t["request"] == req]
            record = old[e, req]
            check(cb["type3_sha256"] == cut["sha256"] and cb["type3_address"] == cut["address"] and
                  cb["parent_frames"] == int(cut["cut_frames"]) and not cb["approve"] and chunk["request"] == req
                  and src["sha256"] == record["sha256"] and str(cb["sound_id"]) == record["sound_id"]
                  and src["samples"] == int(cue["samples"]) and src["bus"] == "VOICE" and
                  labels[int(req)] == src["code"], "voice source changed")
            lane = secondary.leaf(int(req), cb["sound_id"], slots, reqs)
            pair = [p for p in pages if p["group"] == g and int(p["page"]) == w["page"]]
            row = bind_voice(edits[e], host, cb, direct, cue, w, pair)
            check((g, row["first"], lane) not in seen, "same-slot simultaneous speech")
            seen.add((g, row["first"], lane))
            voices.append(dict(**row, nominal_slot=lane))
    check(not refs and len(voices)*2 == len(pages) == 36 and
          {(z["request"], z["nominal_slot"], z["first"]) for z in voices if z["event"] == ROCKET}
          == {("3280", 8, 1189), ("3594", 9, 1189)}, "voice map incomplete")
    spans = map_edits(schedules, edits, effects, voices, calls)
    check(len(spans) == 63 and sum(z["effect"] for z in spans) == 79+29 and
          not any(z["effect"] for z in spans if z["policy"] != "PRIMARY"), "effect crosses cut")
    site, = select(sites)
    held, = select(pending)
    ch = edits[ROCKET]
    start = int(ch["out"])+int(site["frame"])
    check(site["event"] == transition["event"] == held["event"] == ROCKET and
          held["request"] == site["request"] == "1040" and transition["sound_sha256"] == held["sha256"] and
          site["sound_id"] == "4025" and secondary.leaf(1040, 4025, slots, reqs) == 5 and
          held["in_base_as_separate_cue"] == held["actual_playback_known"] == "False" and
          (ROCKET, "1040") not in old and start == 1224 and int(held["start_frame"]) == 1240 and
          all(z["end"] < start for z in voices if z["event"] == ROCKET), "darkening scope")
    src = assets["1040"]
    check(src["sha256"] == held["sha256"] and src["bus"] == "SE", "unknown secondary")
    path = Path(src["path"])
    wave = audit.prev.ogg.exact(path, src["sha256"], src["samples"])
    pins[str(path)] = src["sha256"]
    cue, = [c for c in calls if c["event"] == ROCKET and c["request"] == "2260"]
    rocket, = [z for z in queue if z["group"] == "8"]
    _, rocket_doc = audio.prior_mix(rocket, pins)
    other, = [j for j in rocket_doc["mix"]["cues"] if j["unit"] == ROCKET and j["request"] == "2260"]
    p = Path(other["source"])
    base = audit.prev.ogg.exact(p, other["sha256"], other["granule"])
    pins[str(p)] = other["sha256"]
    lane = secondary.leaf(2260, other["sound_id"], slots, reqs)
    check(lane == 3 and sha(base) == cue["pcm_sha256"] and int(cue["new_start"]) == int(ch["out"])*SPF,
          "base shifted")
    count, hit = secondary.hit_counts(start*SPF, wave, int(cue["new_start"]), base)
    pos = int(np.flatnonzero(wave.any(axis=1))[-1])+1
    check(count == len(wave) == 102197 and pos == int(transition["signal_end_exclusive"]) == 100672 and
          hit > 0 and len(alpha) == 30, "changed transition")
    dark = dict(event=ROCKET, old=int(held["start_frame"]), draft=start, slot=5, request=1040,
                overlaps_request=2260, other_slot=lane, overlap_samples=count, both_nonzero=hit,
                mask_frames=len(alpha), signal_after_mask=pos-len(alpha)*SPF, voice_overlap=0,
                observed=False, apply=False)
    extra = [s for s in spans if s["policy"] == "SOURCE_COMPLETION"]
    check(sum(s["voice_range"] for s in extra) == 47 and sum(s["caption"] for s in extra) == 47,
          "changed coverage after cut")
    summary = dict(chapters=len(edits), spans=len(spans), primary_slots=33, other_slots=len(effects),
                   voice=len(voices), se=20, excluded_bgm=2, omitted_secondary=1, dark=dark,
                   caption_beyond=sum(s["caption"] for s in extra), se_range_beyond=sum(s["se_range"] for s in extra),
                   render_allowed=False, human_approved=False, upload=False, media_changed=False,
                   scope="All v582 base spans. Effects and secondary sound are references, not evidence of playback.")
    return fam.stages.policy.outputs(summary, pins, SPANS=spans, VOICES=voices, EFFECTS=effects, COMMANDS=results)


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
