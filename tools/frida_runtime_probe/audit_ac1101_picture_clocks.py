"""Compare the withdrawn cat edit with retained parent clocks, without a new render."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_ac1101_compact_edit as draft
from . import audit_ac5102_picture_clocks as film
from .audit_final_media_history import check, sha

fam, geo, prev = draft.fam, draft.geo, draft.audit
sec, alpha = prev.alpha.sec, prev.alpha
sc = sec.census
F = "ac1101"
OUT = "ac1101_picture_clocks_v485_20261216"
V484 = "45055B67721A8EB6DF4D472B509B573176D60982AB84E0453AE4BD00908E748B"
V406 = "6524322A96D241136389C8ADE7A824A7A89BDCAF5AE315EDB31863EB451A672E"


def local(rows):
    return [z for z in rows if z["event"].startswith(F+"_")]


def timeline(fields, flags, size, loop, stop):
    # The parent can end before the child, including before its first loop.
    check(flags == [0, 3 if loop else 1, 1] and (loop or fields[0]+size == stop),
          "unsupported repeat or exit policy")
    result = film.branch.movie_clock(fields, flags, size, loop, stop)
    expected = film.frames(fields[0], size, loop, int(bool(loop)), max(stop, fields[0]+size))
    check(result == expected[:stop], "conditional clock mismatch")
    return result


def keys_in_cut(payload, cut):
    start = int(cut["address"], 16)
    n, = struct.unpack_from("<I", payload, start+4)
    chunk = payload[start:start+8+n]
    check(sha(chunk) == cut["sha256"] and len(chunk) == 8+n, "wrong cut")
    sites = list(sc.z2d_sites(chunk, motion=True))
    for i, (name, pos, _) in enumerate(sites):
        end = sites[i+1][1]-5 if i+1 < len(sites) else len(chunk)
        yield name, (chunk, pos, end)


def bound_host(root, pins, h, cut, event, runtime, src, chunk, viewport):
    check(all(h[k] == cut[k] for k in ("event", "scene", "role", "address", "cut_frames", "cut_offset", "cut")),
          "scene or cut mismatch")
    first = sec.verify_host(event, h, runtime)
    slot, order = alpha.host_slot(runtime, h, viewport)
    raw = root/"ac1101_z2d_layer_authority_v128r1_20260824"/(h["host"]+".z2d")
    geo.history.link(pins, raw, h["sha256"])
    data = raw.read_bytes()
    hdr = sc.mv.parse_z2d_header(data)
    delta, key, status = sc.motion(*src, hdr, h["sha256"])
    check(delta == int(h["layout_delta"]) == 0 and key["offset"] == int(h["key_offset"])
          and status == h["status"] == "STRUCTURAL_KEY" and key["fields"] == json.loads(h["fields"])
          and key["flags"] == json.loads(h["flags"]) and hdr == chunk["header"] and
          hdr["filename"] == raw.name and hdr["frame_rate"] == 30 and hdr["scene_start_frame"] == 0 and
          hdr["scene_frame_count"] == int(h["frames"]) and hdr["scene_loop_frame"] == int(h["loop"]),
          "static and retained key disagree")
    table, = sc.mv.parse_pubroot_movie_resource_tables(data, z2d_version=hdr["version"])
    refs = geo.keyed(table["resources"], "movie_name")
    check(len(refs) == len(chunk["movie_layers"]) == int(h["layers"]), "unaccounted movie resource")
    t, n, loop, length = (int(h[k]) for k in ("cut_offset", "frames", "loop", "cut_frames"))
    clock = [None]*t+timeline(key["fields"], key["flags"], n, loop, length)
    return refs, clock, dict(event=h["event"], scene=h["scene"], host=h["host"], cut=h["cut"],
        cut_sha256=cut["sha256"], host_sha256=h["sha256"], slot=slot, order=order, first=first,
        end=t+length, frames=n, loop=loop, mode=key["flags"][1], first_pass_end=first+n,
        repeat_ticks=max(0, t+length-first-n), past_parent=max(0, first+n-t-length), actual_display=False)


def slot_check(row, v, peer):
    check(v["source"] == row["source"] and v["event"] == row["event"] and
          v["host"] == row["host"] and v["default_no_primitive"] == "True" and
          v["peer_scope"] == "SAME_SPAN" and v["substitute"] == "False" and v["runtime_remap"] == "UNOBSERVED"
          and not v["identity"] and row["status"] == "NO_TABLE_NAME" and
          v["same_span"] == peer["element"]+":"+peer["identity"] and peer["identity"] and
          peer["status"] == "STRUCTURAL_KEY" and peer["blend"] == "0" and
          all(v[k] == row[k] == peer[k] for k in ("event", "host", "first", "end")), "unsafe add alias")


def placements(host, refs, clock, entries, layer_info, schedule, misses):
    results = []
    first = host["first"]
    by_name = geo.keyed(layer_info, "z2d_reference")
    check(len(entries) == len(refs), "different layer count")
    for x in entries:
        name = x["source"]
        ref = refs.pop(name+".dgm")
        origin = by_name[name+".dgm"]
        tag = alpha.join_layer(x, origin, first)
        a, b = int(x["first"])-first, int(x["end"])-first
        check(ref["movie_flag"] == 0 and ref["time_remap_frame"] == 0x7ffffff and
              ref["start_frame"] == a and ref["end_frame_inclusive"]+1 == b and
              ref["movie_element_id"] == int(x["element"], 16) and x["source"] == x["authored"],
              "layer or clock override")
        spans = film.runs(clock, a, b)
        skip = tag is None
        peer = ""
        if skip:
            miss = misses.pop((x["event"], name))
            twin, = [z for z in entries if z["element"] == miss["same_span"].split(":")[0]]
            slot_check(x, miss, twin)
            peer = twin["identity"]
        else:
            old = schedule.pop((x["event"], name))
            check(old["identity"] == x["identity"] and old["host"] == x["host"] and
                  all(old[k] == x[k] for k in ("first", "end", "source_frames")) and b-a <= int(x["source_frames"])
                  and (int(old["slot"]), int(old["order"]), int(old["tag"])) ==
                  (host["slot"], host["order"], tag), "schedule drift")
        results.append(dict(event=x["event"], scene=x["scene"], host=x["host"], source=name,
            identity=x["identity"], slot=host["slot"], order=host["order"], tag=tag, first=first+a, end=first+b,
            role="UNBOUND_NO_SUBSTITUTION" if skip else old["role"], peer_only=peer,
            default_draw=not skip, source_frames=x["source_frames"], runs=json.dumps(spans, separators=(",", ":")),
            active=sum(right-left for left, right, _ in spans), actual_display=False))
    return results


def project(event, rows, extent, part):
    """Compare every parent tick to both cuts. Never extend the parent into an editorial tail."""
    n = int(part["end"])-int(part["first"])
    size = int(part["out_end"])-int(part["out"])
    check(0 < size == int(part["keep_end"])-int(part["first"]) <= n, "different draft cut")
    bg = sorted([z for z in rows if z["role"] == "background"], key=lambda z: (z["slot"], z["order"], -z["tag"]))
    bound = max(z["end"] for z in bg)
    check(bound <= n and min(z["first"] for z in bg) == 0, "missing base")
    predicted = [[] for _ in range(extent)]
    legacy = [[] for _ in range(n)]
    for z in bg:
        for a, b, offset in json.loads(z["runs"]):
            check(0 <= a < b <= extent and 0 <= offset < offset+b-a <= int(z["source_frames"]),
                  "unbound loop position")
            for i in range(a, b):
                predicted[i].append((z["identity"], i-a+offset))
        for i in range(z["first"], z["end"]):
            legacy[i].append((z["identity"], i-z["first"]))
    check(all(predicted) and all(legacy[:bound]), "hole in a parent or edit")
    frames = []
    for i in range(max(extent, n)):
        same_scope = i < min(extent, size)
        old_id, old_index = legacy[min(i, bound-1)][-1] if i < n else ("", "")
        exp_id, exp_index = predicted[i][-1] if i < extent else ("", "")
        changed = same_scope and (old_id, old_index) != (exp_id, exp_index)
        check(not changed or i >= bound, "first pass should match")
        frames.append(dict(event=event, local=i, prior=int(part["first"])+i if i < n else "",
            draft=int(part["out"])+i if i < size else "", in_parent=i < extent,
            old_source=old_id, old_ordinal=old_index, held=bound <= i < n,
            expected_source=exp_id, expected_ordinal=exp_index, different_in_draft=changed,
            overlap=len(legacy[i]) if i < n else 0))
    return frames, dict(event=event, parent=extent, first_pass=bound, old=n, draft=size,
        hold_old=n-bound, hold_draft=max(0, size-bound), hold_in_parent=max(0, min(extent, size)-bound),
        hold_after_parent=max(0, size-max(extent, bound)), first_pass_beyond=max(0, min(size, bound)-extent),
        ordinal_diff=sum(x["different_in_draft"] for x in frames),
        multibase=sum(x["overlap"] > 1 for x in frames[:size]), parent_not_in_draft=max(0, extent-size))


def build(root):
    pins = {}
    view, schedule, unbound = geo.readback(root, pins, alpha.OUT, prev.V329,
                                         ["CHAPTERS.csv", "SCHEDULE.csv", "UNBOUND.csv"])
    overview, parts = geo.readback(root, pins, draft.OUT, V484, ["SUMMARY.json", "PARTS.csv"])
    misses, wins = geo.readback(root, pins, "native416_entry_effects_v406_20261213", V406,
                                ["NO_SUBSTITUTION.csv", "WINDOWS.csv"])
    sources = {(z["event"], z["name"]): z for z in schedule}
    missing = {(z["event"], z["source"]): z for z in local(misses)}
    check(len(missing) == len(unbound) == 10 and set(missing) == {(z["event"], z["name"]) for z in unbound}
          and len(sources) == len(schedule) == 51 and overview["render_allowed"] is False, "scope")
    rel, digest = sec.CAPTURES[F]
    live = geo.pinned(pins, root/rel, digest)["events"]
    layers = geo.pinned(pins, root/"ac1101_movie_layer_reachability_authority_v129r1_20260824"
                        /"AC1101_MOVIELAYER_REACHABILITY_AUTHORITY.json", alpha.AUTH)["z2d_chunks"]
    viewport = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"
                          /"GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", alpha.GDP)["project"]["layers"]
    chunks = geo.keyed(layers, "name")
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as package:
        blob = package.read("assets/gdb.bin")
    check(sha(blob) == direct["members"]["gdb"], "GDB drift")
    events, cuts, hosts, sites = [local(z) for z in sec.tables(root, pins, "EVENTS.csv", "CUTS.csv",
                                                             "HOSTS.csv", "LAYERS.csv")]
    by_id, edits = geo.keyed(events, "event"), geo.keyed(parts, "event")
    check(by_id.keys() == edits.keys() == live.keys() and len(by_id) == 13 and len(cuts) == 15, "events")
    nodes, spans = [], []
    for cut in cuts:
        e = cut["event"]
        links = list(keys_in_cut(blob, cut))
        keys = dict(links)
        check(len(links) == len(keys), "ambiguous movie owner")
        for h in hosts:
            if h["event"] != e or h["scene"] != cut["scene"] or not int(h["layers"]):
                continue
            name = h["host"]
            refs, clock, node = bound_host(root, pins, h, cut, by_id[e], live[e], keys[name], chunks[name], viewport)
            nodes.append(node)
            entries = [x for x in sites if x["event"] == e and x["host"] == name]
            spans.extend(placements(node, refs, clock, entries, chunks[name]["movie_layers"], sources, missing))
    check(not sources and not missing and len(spans) == len(sites) == 61 and len(nodes) == 20,
          "incomplete host coverage")
    frames, chapters = [], []
    for prior in view:
        e = prior["event"]
        cut, = [c for c in cuts if c["event"] == e and c["role"] == "primary"]
        projection, counts = project(e, [z for z in spans if z["event"] == e], int(cut["cut_frames"]), edits[e])
        check(int(prior["hold"]) == counts["hold_old"] and int(prior["overlapping_background"]) ==
              counts["multibase"] and int(prior["background_end"]) == counts["first_pass"], "prior holds")
        for x in local(wins):
            if x["event"] == e:
                check(int(x["parent"]) == counts["parent"] and int(x["held"]) == counts["hold_old"], "v406")
        frames.extend(projection)
        chapters.append(counts)
    totals = {k: sum(z[k] for z in chapters) for k in chapters[0] if k != "event"}
    check((totals["old"], totals["draft"], totals["hold_old"], totals["hold_in_parent"],
           totals["hold_after_parent"], totals["first_pass_beyond"], totals["multibase"]) ==
          (2851, 2588, 482, 145, 266, 52, 108) and
          {z["event"]: z["ordinal_diff"] for z in chapters if z["ordinal_diff"]} ==
          {"ac1101_004": 39, "ac1101_006": 88, "ac1101_007": 5, "ac1101_012": 9}, "unexpected clock budget")
    extra = {(z["old_source"], z["old_ordinal"]) for z in frames
             if not z["in_parent"] and z["draft"] != "" and not z["held"]}
    check(len(extra) == 33 and len(edits) == len(chapters), "first pass overrun")
    summary = dict(totals, events=len(events), cuts=len(cuts), hosts=len(nodes), layers=len(spans),
                   unique_beyond=len(extra), default_no_draw=len(unbound), remap_observed=False,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Nominal primary traversal only. Secondary clocks are independent. Ordinals are not pixels.")
    return fam.stages.policy.outputs(summary, pins, HOSTS=nodes, LAYERS=spans, FRAMES=frames, CHAPTERS=chapters)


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
