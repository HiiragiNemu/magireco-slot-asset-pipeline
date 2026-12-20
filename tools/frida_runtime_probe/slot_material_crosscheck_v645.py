"""Reconcile pending material with 416 scenes and audit all ac1203 caption pages.

Evidence only: a match to a compiled layer is not proof of final playback. A
matching preview is neither a reusable alpha mask nor another review item.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import material_desk_v644 as desk
from . import material_sizes_v633 as storage
from . import slot_cut_boundaries_v639 as audio
from . import slot_caption_review_v618 as captions

check, index = desk.check, desk.index
OUT = "slot_material_crosscheck_v645_20261220"
PINS = {k: desk.t.PINS[k] for k in (320, 632, 633, 635, 642, 643)}
PINS.update({k: audio.PINS[k] for k in (436, 445, 454, 459)})
PINS[472] = desk.b.fx.PINS[472]
PINS[644] = (desk.OUT.as_posix(), "17ACC166B120BBE3D8D89643F8B65D9E372EF866F0C79099C86DFD9D13635F97")
F = "ac1203"


def overlap(window, other):
    """Half-open intervals. Overlapping 416 planes only count once."""
    a, b = window
    check(0 <= a < b, "bad time")
    spans = []
    for c, d in other:
        check(0 <= c < d, "bad plane")
        if min(d, b) > max(c, a):
            spans.append((max(a, c)-a, min(d, b)-a))
    absent, _ = desk.t.intervals.spans(spans, b-a)
    return b-a-absent


def relation(sites):
    if any(x["held"] for x in sites):
        return "HELD_CALLER"
    check(sites and all(x["role"] == "primary" for x in sites), "unclassified context")
    mix = {x["coexists_416"] for x in sites}
    if mix == {True, False}:
        return "BOTH_CONTEXTS"
    return "ALONGSIDE_416" if True in mix else "NO_416_BASE"


def frames(x):
    return int(x["first"]), int(x["end"])


def named_only(x, known_hosts, used_names):
    edges = list(filter(None, x["hosts"].split("|")))
    check(x["name"] not in used_names and len(edges) == len(set(edges)) == int(x["named_hits"])
          and edges and known_hosts.isdisjoint(edges), "parent search changed")
    return "SEVERAL_NAMES" if len(edges) > 1 else ("SELF_NAME" if edges == [x["name"]] else "ONE_OTHER_NAME")


def delivered(src):
    catalog = index(src.rows(642, "SOURCES"), "identity")
    changed = index(src.rows(644, "记录/来源变更66"), "identity")
    check(len(changed) == 66 and len(catalog) == 7801, "source version")
    for key, x in changed.items():
        check(all(x[k] == catalog[key][k] for k in ("source_sha256", "name", "frames", "size", "path")),
              "delta identity")
        catalog[key] = x
    return catalog


def queue(src, catalog):
    left = index(src.rows(644, "记录/待查其他画幅"), "identity")
    raw = index(src.rows(633, "OTHER"), "identity")
    active = {x["identity"]: x for x in src.rows(643, "ACTIONS") if x["size"] == "512x416"}
    blocks = {x["family"] for x in src.rows(644, "暂缓与隔离")} | desk.b.policy.BANNED
    recording = index(src.rows(635, "TRACKS"), "identity")
    layers = src.rows(320, "LAYERS")
    hosts = {x["host"] for x in src.rows(320, "HOSTS")}
    used_names = {x["source"] for x in layers} | {x["authored"] for x in layers}
    links, bases, seen = {}, defaultdict(list), defaultdict(set)
    for x in layers:
        ev, key = x["event"], x["identity"]
        if x["role"] == "primary" and (x["width"], x["height"]) == ("416", "232"):
            bases[ev].append(x)
        if key in left:
            seen[key].add(ev)
        if key in active:
            loc = (ev, key)
            check(loc not in links, "ambiguous occurrence")
            links[loc] = x

    ledger, sites, contexts = [], [], defaultdict(list)
    for x in src.rows(643, "POSITIONS"):
        if x["size"] != "512x416":
            continue
        ev, key = x["event"], x["identity"]
        layer = links.pop((ev, key))
        check(x["source_sha256"] == active[key]["source_sha256"] == catalog[key]["source_sha256"]
              and x["name"] == layer["source"] and frames(x) == frames(layer)
              and all(x[k] == layer[k] for k in ("family", "host", "role", "xy"))
              and x["caller_held"] == str(x["family"] in blocks), "position drift")
        shared = overlap(frames(layer), [frames(item) for item in bases[ev]])
        item = dict(identity=key, event=ev, source=x["name"], role=x["role"], host=x["host"],
                    first=x["first"], end=x["end"], blend=layer["blend"], offset=x["cut_offset"],
                    coexists_416=shared > 0, concurrent_frames=shared,
                    native_416="|".join(y["identity"] for y in bases[ev] if overlap(frames(x), [frames(y)])),
                    held=x["family"] in blocks, past_cut=x["past_cut"], past_parent=x["past_parent"],
                    cut_sha256=x["cut_sha256"], host_sha256=x["host_sha256"], render=False)
        sites.append(item)
        contexts[key].append(item)
    check(not links and contexts.keys() == active.keys() and len(sites) == 256, "position count")
    named = []
    for key, x in left.items():
        original, info = raw[key], catalog[key]
        check(x["render"] == "False" and x["owner"] not in blocks and x["size"] != "512x288"
              and all(x[t] == info[t] for t in ("owner", "size", "name", "frames"))
              and original["source_sha256"] == info["source_sha256"] and info["source_sha256"]
              and set(filter(None, x["events"].split("|"))) == seen[key], "source record")
        group, label = x["check"], ""
        if group in {"CHECK_EVENT_LAYER", "CHECK_OTHER_PARENT"}:
            check(original["status"] == "CHECK_CONTEXT" and original["canonical"] == key
                  and original["audio"] in {"ABSENT", "ZERO"} and not original["restriction"], "not silent")
        if group == "CHECK_EVENT_LAYER":
            label = relation(contexts[key])
            check(active[key]["action"] != "BLOCKED_CALLER" or label == "HELD_CALLER", "hold")
        elif group == "CHECK_OTHER_PARENT":
            check(not seen[key], "has event")
            label = named_only(original, hosts, used_names)
            for host in original["hosts"].split("|"):
                named.append(dict(host=host, identity=key, source=x["name"], event_proven=False))
        elif group == "REFERENCE_ONLY":
            same = catalog[x["peer"]]["source_sha256"] == info["source_sha256"]
            label = "IDENTICAL_MP4" if same else "PICTURE_ONLY"
            check(x["evidence"] == label and original["canonical"] == x["peer"], "peer")
        elif group == "NONZERO_AUDIO":
            rec = recording[key]
            check(int(rec["nonzero"]) and rec["sha256"] == info["source_sha256"]
                  and rec["silent_material"] == "False", "audio")
            label = "RETAIN_AUDIO"
        else:
            check(group == "NO_DIRECT_EDGE" and not seen[key] and original["named_hits"] == "0", "unknown")
            label = group
        ledger.append(dict(**x, assessment=label, exception=active[key]["action"] if key in active else "",
                           source_sha256=info["source_sha256"], source_file=info["path"],
                           named_hosts=original["hosts"], new_group=False, approved=False))
    return ledger, sites, named


def borders(src, catalog, ledger, sites):
    """M104 contains the 416 originals, not the concurrent 512 frames."""
    mats = index(src.rows(644, "记录/全部素材段含第一辑"), "name")
    items = [x for x in ledger if x["owner"] == "ac0905"]
    check(len(items) == 8 and len({x["source_sha256"] for x in items}) == 8, "window sources")
    records = []
    for x in items:
        desk.v.check(Path(x["source_file"]), x["source_sha256"])
        uses = [v for v in sites if v["identity"] == x["identity"]]
        check(bool(uses) == (x["assessment"] == "ALONGSIDE_416"), "unused border")
        if not uses:
            check(x["name"] == "ac0905_SU3_ef_waku_S_2" and x["frames"] == "95", "unplaced border")
        for y in uses or [None]:
            base = catalog[y["native_416"]] if y else None
            if y:
                check(y["blend"] == "2" and y["concurrent_frames"] == int(x["frames"])
                      and base["cut_id"] == mats[base["name"]]["id"] == "M104"
                      and base["source_sha256"] == mats[base["name"]]["source_sha256"]
                      and base["target_start"] == mats[base["name"]]["first"], "border pair")
            records.append(dict(border=x["name"], identity=x["identity"], frames=x["frames"],
                                event=y["event"] if y else "", base=base["name"] if base else "",
                                base_at_M104=base["target_start"] if base else "",
                                layer_first=y["first"] if y else "", layer_end=y["end"] if y else "",
                                cut_sha256=y["cut_sha256"] if y else "", source_sha256=x["source_sha256"],
                                append_to_scene=False))
    check({x["event"] for x in records if x["border"].endswith("_S_3")} == {"ac0905_004", "ac0905_008"}
          and len(records) == 9, "reuse")
    return records


def audio_key(x):
    return x["event"], x["origin"], x["request"]


def family(src, table):
    return [x for x in src.rows(*table) if x["family"] == F]


def audit_audio(src):
    calls = family(src, (445, "AUDIO_SITES"))
    binds = family(src, (459, "BINDINGS"))
    old = family(src, (632, "CALLS"))
    lookup = {audio_key(x): x for x in binds}
    check(len(calls) == len({audio_key(x) for x in calls}) == len(lookup) == len(binds) == 52
          and len(old) == 36 and all(x in calls for x in old), "ac1203 manifest")
    cmd = family(src, (454, "COMMANDS"))
    check(Counter((s["event"], s["request"], s["ref20"], s["bus"], int(s["delay_ms"])*48)
                  for s in cmd if s["operation"] == "PLAY") ==
          Counter((s["event"], s["parent_request"], s["request"], s["bus"], int(s["start_sample"]))
                  for s in calls if s["origin"] == "event"), "event command")
    check([(x["event"], x["request"], x["delay_ms"]) for x in cmd if x["operation"] == "OP4"]
          == [("ac1203_019", "1177", "10000")], "unknown operation")
    clock = {x["sha256"]: Path(x["path"]) for t in ((436, "CLOCKS"), (445, "SECONDARY_RECORDINGS"))
             for x in src.rows(*t)}
    cuts = {(x["event"], x["role"]): x for x in family(src, (320, "CUTS"))}
    hosts = {(x["event"], x["role"], x["host"]): x for x in family(src, (320, "HOSTS"))}
    specs, result = {}, []
    for x in calls:
        ev, origin, req = audio_key(x)
        align = lookup[ev, origin, req]
        role = "secondary" if origin == "secondary" else "primary"
        clip = cuts[ev, role]
        check(align["source_sha256"] == x["sha256"] and align["nominal"] == x["start_sample"]
              and align["bus"] == x["bus"] and align["length"] == x["samples"]
              and x["parent_frames"] == cuts[ev, "primary"]["cut_frames"]
              and x["cut_sha256"] == clip["sha256"] and x["render_allowed"] == "False"
              and int(x["local_end_frame"]) == int(clip["cut_offset"])+int(clip["cut_frames"]), "cut binding")
        if origin != "event":
            host = hosts[ev, role, x["host"]]
            check(x["host_sha256"] == host["sha256"] and x["key_offset"] == host["key_offset"]
                  and x["parent_frame"] == host["start"] and int(x["start_sample"]) == int(host["start"])*audio.SPF,
                  "double adjustment or child-only clock")
        if x["bus"] == "BGM":
            check(req == "225" and align["blocked"] == "True", "BGM gate")
            continue
        check(x["bus"] in {"VOICE", "SE"} and align["blocked"] == "False"
              and align["projected"] == align["nominal"], "no single time")
        digest = x["sha256"]
        pair = clock[digest], int(x["samples"])
        check(specs.setdefault(digest, pair) == pair, "recording key")
    with ThreadPoolExecutor(max_workers=4) as pool:
        signals = dict(pool.map(audio.decode, specs.items()))
    for x in calls:
        if x["bus"] == "BGM":
            continue
        ev, origin, req = audio_key(x)
        signal = signals[x["sha256"]]
        start = int(x["start_sample"])
        parent = audio.measure(signal, start, int(x["parent_frames"])*audio.SPF)
        own = audio.measure(signal, start, int(x["local_end_frame"])*audio.SPF)
        check(parent["past"] == int(x["past_primary"]) and own["past"] == int(x["past_own_cut"])
              and start+len(signal) == int(x["end_sample"]), "measured tail")
        result.append(dict(event=ev, origin=origin, request=req, bus=x["bus"], host=x["host"],
                           in_v632=x in old, start=start, end=start+len(signal), parent_frames=x["parent_frames"],
                           layer_end=x["local_end_frame"], past_parent_nonzero=parent["nonzero"],
                           past_layer_nonzero=own["nonzero"], last_nonzero_exclusive=parent["last_signal_exclusive"],
                           cut_sha256=x["cut_sha256"], host_sha256=x["host_sha256"],
                           source_sha256=x["sha256"], path=str(clock[x["sha256"]]), render=False))
    matrix = index(family(src, (644, "记录/事件条件2966项")), "event")
    check(len(matrix) == 21 and len(signals) == 46 and len(result) == 50, "clock scope")
    for ev, row in matrix.items():
        check(Counter(x["bus"] for x in calls if x["event"] == ev) ==
              Counter(VOICE=int(row["voice"]), SE=int(row["se"]), BGM=int(row["bgm_excluded"])), "event coverage")
    return result


def page_status(origin, text, request):
    if origin == "EXACT":
        check(text.strip(), "empty written page")
        return "VOICE_TEXT" if request else "TEXT_NO_NEW_CALL"
    if origin == "LABEL_ONLY":
        check(request and not text, "missing or manufactured text")
        return "WORDING_OPEN"
    check(origin == "EMPTY_NO_CALL" and not request and not text, "empty caption key")
    return "EMPTY"


def pages(src, sounds):
    sites = family(src, (472, "SITES"))
    pages_by_host = index([x for x in src.rows(472, "PAGES") if x["families"] == F], "host")
    voices = {(x["event"], x["host"]): x for x in sounds if x["bus"] == "VOICE"}
    check(len(voices) == 18 and len(sites) == len(pages_by_host) == 22, "caption count")
    result = []
    for s in sites:
        ev, name = s["event"], s["host"]
        page = pages_by_host[name]
        r = s["request"]
        check(s["sha256"] == page["sha256"] and s["origin"] == page["origin"]
              and r == page["request"] and int(s["calls"]) == int(bool(r))
              and s["status"] == "STRUCTURAL_KEY" and s["timing_permission"] == "False", "caption binding")
        at = int(s["first"])*audio.SPF
        if r:
            v = voices.pop((ev, name))
            check(v["request"] == r and v["start"] == at and v["host_sha256"] == s["sha256"], "voice key")
        covering = [x for x in sounds if x["event"] == ev and x["bus"] == "VOICE" and
                    x["start"] < at < x["last_nonzero_exclusive"]]
        result.append(dict(event=ev, host=name, first=s["first"], request=r, text=page["text"],
                           state=page_status(s["origin"], page["text"], r),
                           prior_voice_spans_start="|".join(x["request"] for x in covering),
                           label_is_not_text=page["label"], host_sha256=s["sha256"],
                           inferred_request=False, approved=False))
    check(not voices and {x["request"] for x in result if x["state"] == "WORDING_OPEN"} == {"2686", "2696"}
          and {x["prior_voice_spans_start"] for x in result if x["state"] == "TEXT_NO_NEW_CALL"}
          == {"2685", "8631", "2697"}, "missing caption continuation")
    return result


def secondary(src, catalog, sounds):
    actions = [x for x in sounds if x["origin"] == "secondary"]
    planes = family(src, (320, "LAYERS"))
    items = index(src.rows(643, "AC1203"), "event")
    records, versions = [], {}
    for x in actions:
        ev = x["event"]
        ref = items[ev]
        start, end = int(ref["secondary_first"]), int(ref["secondary_end"])
        check(x["request"] == ref["secondary_se"] and x["start"] == start*audio.SPF
              and int(x["layer_end"]) == end, "wrong secondary key")
        films = sorted([q for q in planes if q["event"] == ev and q["role"] == "secondary"], key=frames)
        timeline = []
        for f in films:
            item = catalog[f["identity"]]
            a, b = frames(f)
            check(f["source"] == item["name"] and f["source_frames"] == item["frames"]
                  and a-start == int(item["target_start"]) and b-a == int(item["frames"])
                  and f["status"] == "STRUCTURAL_KEY", "wrong reel reference")
            timeline.append((item["target_cut"], item["source_sha256"], a-start, b-start,
                             f["blend"], f["xy"], f["opacity"]))
        check(desk.t.intervals.spans([frames(k) for k in films], end)[0] == start, "uncovered secondary")
        signature = x["cut_sha256"], x["host_sha256"], x["source_sha256"], tuple(timeline)
        check(versions.setdefault(x["request"], signature) == signature, "different effect reuse")
        records.append(dict(event=ev, slots=ref["selector_slots"], scene=ref["secondary"], first=start, end=end,
                            frames=end-start, beyond_primary=max(0, end-int(ref["primary_frames"])),
                            material=timeline[0][0], sources="|".join(k["identity"] for k in films),
                            request=x["request"], nonzero_after_own_end=x["past_layer_nonzero"],
                            inactive_as_new_part=True, replace_placement=False, render=False))
    check(Counter(x["material"] for x in records) == {"U075": 4, "U145": 1, "U151": 2}
          and len(versions) == 3, "secondary scope")
    return records


def run(root, mode):
    src = captions.Sources(root, PINS)
    catalog = delivered(src)
    ledger, sites, names = queue(src, catalog)
    window = borders(src, catalog, ledger, sites)
    sound = audit_audio(src)
    text = pages(src, sound)
    reused = secondary(src, catalog, sound)
    tally = Counter(x["assessment"] for x in ledger)
    check(tally == {"HELD_CALLER": 2, "BOTH_CONTEXTS": 2, "ALONGSIDE_416": 20, "NO_416_BASE": 108,
                    "SELF_NAME": 246, "ONE_OTHER_NAME": 315, "SEVERAL_NAMES": 150, "IDENTICAL_MP4": 60,
                    "PICTURE_ONLY": 2, "RETAIN_AUDIO": 33, "NO_DIRECT_EDGE": 80}, "routing")
    summary = dict(version=645, pinned=PINS, pending=len(ledger), classifications=tally,
                   event_windows=len(sites), callers=len({x["event"] for x in sites}),
                   named_edges=len(names), named_hosts=len({x["host"] for x in names}),
                   ac1203_calls=Counter(x["bus"] for x in sound), excluded_bgm=2,
                   additional_calls=Counter(x["bus"] for x in sound if not x["in_v632"]),
                   pages=Counter(x["state"] for x in text),
                   past_own_audio=sum(bool(x["past_layer_nonzero"]) for x in sound),
                   past_primary_audio=sum(bool(x["past_parent_nonzero"]) for x in sound),
                   render=False, approved=False, online=False, complete=False)
    check(len(ledger) == 1018 and len(names) == 1601 and summary["named_hosts"] == 802
          and summary["callers"] == 124, "report scope")
    storage.publish(root, OUT, mode, summary, {"QUEUE": ledger, "CONTEXTS": sites, "NAMES": names,
                    "M104_BORDERS": window, "AC1203_AUDIO": sound, "AC1203_TEXT": text, "AC1203_REUSE": reused})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = cli.parse_args()
    run(args.root.resolve(strict=True), args.mode)
