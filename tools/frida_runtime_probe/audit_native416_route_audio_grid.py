"""Audit local v483 AAC against the exact upstream cut, without retiming it.

Contrast a measured sample delay with observed PlayStart spacing. The latter
is an entry to a function in a different run, not a synchronization target.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from . import audit_native416_buffer_observations as buffers
from . import measure_native416_overlap_audio as fx
from .audit_final_media_history import check, sha

geo, fam, fifo = buffers.geo, buffers.fam, buffers.fifo
history, receipts = buffers.history, buffers.receipts
review = history.review
OUT = "native416_route_audio_grid_v514_20261216"
V291 = "BBDFAB89F819C9AC1BD090CD2EAB11E37E7C5D7CACBAD49864A0B53940531CC2"
V511 = "39E65869DD056C8044E7B705A239EEC36A82949883BE4874C8C93407EDE2C96D"
V513 = "C00538CDFE714673337C9FBB1B4FF11F8EDA1E61B048D5119A4984B92ED20937"
LINEAGE = "C6198547BADF1AB9A8603A17A82307098EF4B8CF62986DA952BE1F01AC627E05"


def placement(frame, millis=None):
    check(frame >= 0 and frame == int(frame), "nonintegral frame")
    grid = int(frame)*1600
    if millis is None:
        return grid, grid
    check(millis == (int(frame)*1000+15)//30, "changed millisecond placement")
    return grid, millis*48+239


def food_inputs(root, pins, current, bank):
    check(current["imported_v291_audio"], "not imported")
    old = geo.pinned(pins, root/"no_bgm_editions_v291_ac0908_premia_voice_20261212"/
                     "ac0908/PRODUCTION_VERIFICATION.json", V291)
    parts = old["mix"]["cues"][:9]
    manifests, wanted = set(), {}
    for i, part in enumerate(parts):
        cut = current["chapters"][i]
        prior = old["chapters"][i]
        name = cut["cut"]
        source = part["source"]
        path = Path(source["path"])
        geo.history.link(pins, path, source["sha256"])
        check(name == prior["cut"] and part["chapter"] == i+1 == cut["timeline_order"] and
              part["destination_sample"] == cut["start_frame"]*1600 == prior["start_frame"]*1600 and
              part["samples"] == cut["frames"]*1600 == prior["frames"]*1600, "cut drift")
        if i == 0:
            check(name == "ac0908_001" and part["source_sample"] == 0, "missing outer entrance")
            wanted[name] = [(765, 0, 0, "single_parent")]
            continue
        match = re.fullmatch(r"ac0908 路线(5[2-7]) .+__none\.mp4", path.name)
        check(match is not None, "foreign source")
        route = (path.parent.parent/f"route_{match[1]}"/"ac0908_full_no_bgm_editions_v1"/
                 "manifests/family_editions_manifest.json")
        doc = json.loads(route.read_bytes())
        manifests.add(route)
        check(doc["artifacts"]["video_none"]["sha256"] == source["sha256"], "different route")
        timeline, = [z for z in doc["timeline"] if z["event"] == name]
        check(timeline["start_sample"] == part["source_sample"] and
              timeline["end_sample"]-timeline["start_sample"] == part["samples"], "route source range")
        ref, = [x for x in doc["source_snapshots"] if x["path"].endswith(name+".json") and
                "production manifest" in x["label"]]
        manifest = root/"production_manifests_v20_frame_grid_20260715"/"events"/(name+".json")
        check(Path(ref["path"]) == manifest, "unknown placement manifest")
        manifests.add(manifest)
        wanted[name] = []
        for cue in geo.pinned(pins, manifest, ref["sha256"])["audio"]:
            req = int(cue["request_id"])
            check(Path(bank[req][2]["path"]) == Path(cue["path"]), "source changed")
            frame = float(cue.get("absolute_start_frame") or 0)
            grid, observed = placement(frame, int(cue["start_ms"]))
            wanted[name].append((req, grid, observed, cue["evidence"]))
    history.bind_set(pins, root, manifests, 14, LINEAGE)
    check(len(wanted) == 9, "repeated event")
    return wanted


def rail_inputs(current, bank):
    wanted = {}
    for index in (1, 2, 4):
        cut = current["chapters"][index-1]
        name = cut["event"]
        cues = [z for z in current["mix"]["cues"] if z["chapter"] == index]
        wanted[name] = []
        for c in cues:
            req = c["request_id"]
            sid, _, src = bank[req]
            check(c["sound_id"] == sid and src["sha256"] == c["source"]["sha256"] and
                  c["samples"] == int(src["eos"]), "different rail cue")
            pos = c["destination_sample"]-cut["start_frame"]*1600
            check(pos >= 0 and pos % 1600 == 0, "rail cue off grid")
            wanted[name].append((req, pos, pos, c["basis"]))
    return wanted


def screen(mix, pos, length, cues, sources):
    layers = [(pos+when, sources[q]) for q, _, when, _ in cues]
    out = []
    for i, (q, offset, expected, basis) in enumerate(cues):
        target = layers[i]
        start, wave = target
        grid = pos+offset
        end = min(pos+length, start+len(wave))
        # Use the left channel to locate the source, without constraining the peak
        # to any of our hypotheses. Then isolate gain against the other stems.
        peak = fx.match_position(wave[:end-start], mix[pos:pos+length], offset, radius=1024)
        check(peak and peak["lag"] == expected-offset, f"unexplained alignment {q}: {peak}")
        other = layers[:i]+layers[i+1:]
        values = review.fit(mix, start, end, target, other, grid if grid != start else None)
        check(values["cosine"] > .92 and .6 < values["gain"] < .7 and
              abs(values["alternative_gain"] or 0) < .005, "source fit drift")
        out.append(dict(request=q, basis=basis, nominal_sample=grid, measured_sample=grid+peak["lag"],
                        lag=peak["lag"], search_cosine=peak["cosine"], fit_end=end, **values))
    return out


def crosscheck(first, other, clock, mixed):
    a, b = first["request"], other["request"]
    check(first["session"] == other["session"] and first["start_ms"] < other["start_ms"], "different sessions")
    return dict(session=first["session"], first=a, second=b, observation=clock,
                entry_delta_ms=other["start_ms"]-first["start_ms"],
                edition_delta_samples=mixed[b]-mixed[a], same_clock=False, rebase=False)


def controls(july, june, measured):
    clocks = []
    for label, entries, targets in (("journal", july, ((766, 3501), (782, 8030), (783, 8031), (785, 8033))),
                                    ("buffer", june, ((766, 3501), (767, 3502)))):
        for a, b in targets:
            pair = {}
            for q in (a, b):
                v, = [z for z in entries if int(z["request"]) == q]
                m = measured[q]
                check((int(v["resource"]), int(v["chunk"])) == (m["resource"], m["chunk"]), "wrong sound")
                session = v["session"] if label == "buffer" else v["log"]+":"+v["line"]
                pair[q] = dict(session=session, request=q, start_ms=int(v["start_ms"]))
            clocks.append(crosscheck(pair[a], pair[b], label, {q: measured[q]["measured_sample"] for q in pair}))
    return clocks


def build(root):
    pins = {}
    catalog = buffers.clocks(root, pins)
    _, slots, requests, names = fifo.cmd.tables(root, pins)
    july, = geo.readback(root, pins, receipts.OUT, V511, ["STARTS.csv"])
    june, = geo.readback(root, pins, buffers.OUT, V513, ["KITCHEN.csv"])
    files, = geo.readback(root, pins, review.OUT, history.V509, ["FILES.csv"])
    watch, = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["FIRST_WATCH.csv"])
    check(fx.limiter_lag(False) == 239 and fx.limiter_lag(True) == 0, "limiter changed")
    bank = {}
    for req, name in names.items():
        match = re.match(r"^(\d+)_", name)
        if match and (sid := int(match[1])) in slots and (chunk := slots[sid][1]) in catalog:
            bank[req] = sid, chunk, catalog[chunk]
    results, media = [], []
    for group in ("4", "22"):
        item, = [z for z in watch if z["group"] == group]
        current = geo.pinned(pins, Path(item["evidence_path"]), item["evidence_sha256"])
        family = current["family"]
        editions = [z for z in files if z["family"] == family]
        check({z["sha256"] for z in editions} == {z["sha256"] for z in current["media"]} and
              all(z["approved"] == "False" and z["status"] == "FIRST_WATCH" for z in editions), "review drift")
        mix = review.shared_aac(pins, editions, media)
        wanted = food_inputs(root, pins, current, bank) if group == "4" else rail_inputs(current, bank)
        for event, cues in wanted.items():
            cut, = [z for z in current["chapters"] if z.get("cut", z.get("event")) == event]
            sources = {}
            for q, _, _, _ in cues:
                sid, chunk, src = bank[q]
                fx.validate_leaf(requests, slots, q, q, 0, sid)
                check(int(Path(src["path"]).stem.split("_")[1]) == sid, "aliased chunk")
                sources[q] = buffers.source(pins, src)
            for row in screen(mix, cut["start_frame"]*1600, cut["frames"]*1600, cues, sources):
                sid, chunk, _ = bank[row["request"]]
                results.append(dict(group=group, event=event, resource=sid, chunk=chunk, **row,
                                    timing_override=False, approved=False))
    index = geo.keyed(results, "request")
    deltas = controls(july, june, index)
    counts = Counter(z["lag"] for z in results)
    check(counts == {0: 7, 223: 2, 239: 16, 255: 1}, "different delays")
    summary = dict(checked_files=len(media), shared_audio=len({v["aac_sha256"] for v in media}),
                   chapters=len({z["event"] for z in results}), cues=len(results), lag_samples=counts,
                   minimum_partial_cosine=min(z["cosine"] for z in results),
                   max_grid_competitor=max(abs(z["alternative_gain"] or 0) for z in results),
                   child_basis=sum(z["basis"].startswith("exact_gdb_child") for z in results),
                   render_allowed=False, timing_override=False, approved=False,
                   scope="Current edit only. Inherited sub-frame delay is not a native event start. "
                         "No uniform shift, no new timing authority and no proof of device output.")
    return fam.stages.policy.outputs(summary, pins, CUES=results, CONTROLS=deltas, FILES=media)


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
