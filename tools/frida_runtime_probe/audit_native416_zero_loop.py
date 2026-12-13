"""Mode 3 with loop point zero: distinguish an uninterrupted first pass from key persistence."""

import argparse
import json
import math
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_native416_challenge_layers as seed
from .audit_final_media_history import check, sha

arc, gd, cb, sc, br, geo = seed.arc, seed.gd, seed.cb, seed.sc, seed.br, seed.geo
history, player = seed.history, seed.lookup.geo.parent
OUT = "native416_zero_loop_v396_20261213"
V395 = "DAD5162A5AD18987FD1CC829F478094E38FA32F595649C04CC8883AD71DC9939"


def native(binary):
    return player.native(binary.read_bytes(), player.loops.EXPECTED_SLOT_SHA256, "libGameProc", {
        0x42B1388: ("09794039", "selected key flags +30"),
        0x42B138C: ("a9030037", "low bit bypasses ordinary end check"),
        0x42B4414: ("083140f9", "Calc selects key"),
        0x42B45A0: ("083540f9", "Calc sets key time"),
        0x42B350C: ("4ca7422d", "load right edge and authored loop parameter"),
        0x42B3510: ("57774039", "read mode from flag byte +29"),
        0x42B353C: ("a0020054", "same start and loop keeps authored mode and parameters"),
        0x42B3580: ("77008052", "different start and loop synthesizes mode 3"),
        0x42B35C8: ("8a010054", "use full scene at matching player size"),
        0x42B35F8: ("a0392c1e", "right offset"),
        0x42B3600: ("4c39211e", "left offset"),
        0x42B361C: ("0d38211e", "effective period"),
        0x42B3628: ("0fe4002f", "default transfer is zero"),
        0x42B36B4: ("003540bd", "optional state transfer: excluded here"),
        0x42B36D4: ("69020054", "not past final tick uses common modulo path before mode test"),
        0x42B36EC: ("ff0e0071", "test mode 3"),
        0x42B36F0: ("e0030054", "branch after last tick"),
        0x42B3774: ("2969201e", "clamp authored loop argument at zero"),
        0x42B3780: ("c139291e", "length minus loop index"),
        0x42B3790: ("2168221e", "minimum period one"),
        0x42B37A4: ("2029201e", "add loop start"),
        0x42B37A8: ("0800381e", "convert scene sample to integer"),
        0x42B37AC: ("1601160b", "add scene start"),
        0x42B3858: ("080d40f9", "player increment branch"),
    }, {0x42B3524: "GetStartTime", 0x42B3534: "GetSceneLoopPointTime", 0x42B35A0: "GetEndTime",
        0x42B3738: "fmod", 0x42B379C: "fmod"},
        {0x44B8D20: (0x42B12BC, "GetKeyEdPi"), 0x44B8D28: (0x42B342C, "SetKeyTime")})


def samples(fields, flags, header, stop, *, transferred, same_player_size):
    """One key, no offset transfer, zero scene origin, loop=0. No GPU timing assertion."""
    n, start = header["scene_frame_count"], fields[0]
    check(transferred is False and same_player_size is True and header["scene_start_frame"] ==
          header["scene_loop_frame"] == 0 and header["scene_end_frame_inclusive"] == n-1 and
          header["frame_rate"] == 30 and 0 < n <= stop-start and 0 <= start < stop < 2**24 and
          fields == [start, start+n-1]*3+[-1] and flags in ([0, 3, 0], [0, 3, 1]), "model not applicable")
    first, prior = [], []
    for t in range(start, stop):
        if t <= fields[3]:
            first.append(int(math.fmod(t-fields[4], n)))
        elif flags[2]:
            loop = max(fields[6], 0)
            prior.append(loop+int(math.fmod(t-fields[0]-loop, max(1, n-loop))))
    check(first == list(range(n)) and prior == [i % n for i in range(len(prior))], "clock mismatch")
    return first, prior


def replay(root, pins):
    baseline, = geo.readback(root, pins, "native416_review_coverage_v342_20261213", seed.V342, ["SUMMARY.json"])
    host_rows, cut_rows, layer_rows = geo.readback(root, pins, sc.OUT, seed.V320,
                                                  ["HOSTS.csv", "CUTS.csv", "LAYERS.csv"])
    hosts = [x for x in host_rows if x["loop"] == "0" and x["layers"] != "0" and x["flags"] and
             json.loads(x["flags"])[1] == 3]
    families = {x["family"] for x in hosts}
    cuts = {(x["event"], x["role"]): x for x in cut_rows}
    refs = baseline["inputs"]
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    code = native(binary)
    routes, timeline = [geo.pinned(pins, Path(refs[k]["path"]), refs[k]["sha256"]) for k in ("routes", "events")]
    actual = sc.routed_events(routes, timeline, families)
    _, states, _ = sc.mv.validate_exact_binary(binary)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as pkg:
        data = {k: pkg.read("assets/"+k+".bin") for k in direct["members"]}
    check({k: sha(v) for k, v in data.items()} == direct["members"], "package drift")
    stems = {n:i for i, n in enumerate(cb.z2.read_native_relative_name_table(
        binary, cb.z2.NAME_TABLE_OFFSET, cb.z2.NAME_COUNT))}
    names, starts = gd.read_scene_group_names(binary), struct.unpack("<292I", data["gdb_add"])
    indices = gd.archive_indices(names, gd.read_gdb_archive_names(binary), starts, data["gdb"])
    lookup = {(x["event"], x["role"], x["host"]): x for x in hosts}
    cells = {(e, role) for e, role, _ in lookup}
    layers = [x for x in layer_rows if (x["event"], x["role"], x["host"]) in lookup]
    check(len(hosts) == len(lookup) == 58 and len(layers) == 92 and len(cells) == 57 and len(families) == 13,
          "scope changed")
    results, cache = [], {}
    for event, role, scene, offset, rec, address, blob in sc.cut_groups(
            names, starts, data["gdb"], actual, families, [], archive_indices=indices):
        e = event["event"]
        if (e, role) not in cells:
            continue
        ref = cuts[e, role]
        check(sha(blob) == ref["sha256"] and rec["frame_count"] == int(ref["cut_frames"]) and
              ref["address"] == hex(address) and offset == int(ref["cut_offset"]) == 0, "different cut")
        for site in sc.site_rows(blob, stems, data["z2d"], data["z2d_add"], states, cache):
            name, _, children, header, digest, _, key, status, _ = site
            q = lookup.pop((e, role, name), None)
            if q is None:
                continue
            check(digest == q["sha256"] and key["offset"] == int(q["key_offset"]) and
                  key["fields"] == json.loads(q["fields"]) and key["flags"] == json.loads(q["flags"]) and
                  q["status"] == status == "STRUCTURAL_KEY" and q["calls"] == "0" and
                  int(q["layers"]) == len(children) and int(q["frames"]) == header["scene_frame_count"] and
                  int(q["cut_frames"]) == rec["frame_count"] and int(q["start"]) == key["fields"][0] and
                  struct.unpack_from("<I7f4B", blob, key["offset"]-4) ==
                  (1, *key["fields"], *key["flags"], 0), "changed key")
            first, extension = samples(key["fields"], key["flags"], header, rec["frame_count"],
                                       transferred=False, same_player_size=True)
            results.append(dict(family=q["family"], event=e, role=role, host=name, host_sha256=digest,
                                start=key["fields"][0], cut_frames=rec["frame_count"], persistent=key["flags"][2],
                                first_pass=len(first), extra=len(extension), extra_unique=0,
                                inactive=rec["frame_count"]-key["fields"][0]-len(first)-len(extension),
                                clock=seed.inv.bc.fingerprint(first+extension), observed=False, release=False))
    check(not lookup, "unbound selection")
    return code, results, layers


def audit(root):
    pins = {}
    code, rows, layers = replay(root, pins)
    prior, = geo.readback(root, pins, seed.OUT, V395, ["HOSTS.csv"])
    old, = [x for x in prior if x["mode"] == "MODE3_ZERO_LOOP_UNRESOLVED"]
    new, = [x for x in rows if x["event"] == old["event"] and x["host"] == old["host"]]
    check(new["host_sha256"] == old["digest"] and new["first_pass"] == 346 and new["inactive"] == 61 and
          new["extra"] == new["persistent"] == 0, "different ac2002 cut")
    check((sum(x["first_pass"] for x in rows), sum(x["extra"] for x in rows),
           sum(x["inactive"] for x in rows)) == (10126, 5855, 3621), "clock totals changed")
    summary = dict(families=len({x["family"] for x in rows}), events=len({x["event"] for x in rows}),
                   hosts=len(rows), host_hashes=len({x["host_sha256"] for x in rows}), layers=len(layers),
                   native_checks=len(code), existing_entry_rows=sum(x["family"] in {"ac7002","ac7205","ac7206"}
                                                                    for x in rows),
                   extra_hosts=sum(bool(x["extra"]) for x in rows), stopped_hosts=sum(bool(x["inactive"]) for x in rows),
                   first_pass=10126, repeated_local_ticks=5855, stopped_local_ticks=3621, scene_clock_only=True,
                   ac2002_source_first_pass=346, ac2002_past_active=61, media_changes=0, review_changes=0,
                   approved=False)
    return br.speech.previous.policy.outputs(summary, pins, NATIVE=code, HOSTS=rows, LAYERS=layers)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
