"""Challenge host opacity vs. movie time: validate the keyed transition and its exact source coverage."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
import subprocess
from zipfile import ZipFile

import numpy as np

from . import audit_native416_silent_sources as silent
from . import build_ac0915_gfdirection_presentation_authority as parent
from .audit_final_media_history import check, sha

cz, geo, history = silent.cz, silent.geo, silent.history
zero = silent.legacy.zero
OUT = "native416_challenge_transition_v402_20261213"
V396 = "144134638EB5D0F93856B9AF64736E5711B5D3FBF19219E934E7D531096558DA"


def float_clock(path):
    player = zero.player
    return player.native(path.read_bytes(), player.loops.EXPECTED_SLOT_SHA256, "libGameProc", {
        0x42A66C0: ("819a40fd", "node time"),
        0x42A66C4: ("2808601e", "apply layer time scale"),
        0x42A6714: ("889e00fd", "store effective node time"),
        0x42A6754: ("809e40fd", "motion time"),
        0x42A67A0: ("809e40fd", "parameter time"),
        0x42A67A8: ("083940f9", "parameter virtual Calc"),
        0x42A67AC: ("00013fd6", "invoke Calc"),
        0x42B7870: ("084940f9", "dispatch pre-infinity flag"),
        0x42B7894: ("084d40f9", "dispatch post-infinity flag"),
        0x42B7A98: ("017000b9", "store pre-infinity"),
        0x42B7AA0: ("017400b9", "store post-infinity"),
        0x42B7910: ("e00200bd", "float key time"),
        0x42B7918: ("e00600b9", "curve discriminator"),
        0x42B792C: ("e00a00bd", "float key value"),
        0x42B73DC: ("687240b9", "read pre-infinity"),
        0x42B73E4: ("a0010054", "only value 1 enters wrap before first key"),
        0x42B7408: ("0dffff54", "within range including final time"),
        0x42B740C: ("687640b9", "read post-infinity"),
        0x42B7410: ("1f050071", "test post-infinity mode 1"),
        0x42B7414: ("a1feff54", "otherwise preserve time"),
        0x42B756C: ("0021601e", "binary search compares actual time to key"),
        0x42B7584: ("b47eb50a", "clamp preceding key at zero"),
        0x42B75A4: ("000840bd", "pre-first value from key"),
        0x42B75A8: ("606200bd", "store parameter result"),
        0x42B75CC: ("1f050071", "linear curve"),
        0x42B75F8: ("9f02006b", "compare successor against count"),
        0x42B75FC: ("ea020054", "no successor: take terminal value"),
        0x42B7624: ("4018201e", "fraction of key interval"),
        0x42B7630: ("4004001f", "interpolated value"),
        0x42B7658: ("a00a40bd", "final key value"),
        0x42B765C: ("d3ffff17", "commit terminal value"),
        0x42BB8E0: ("7f0e06b8", "initialize node-local result"),
        0x42BB8E4: ("73821ff8", "default value pointer"),
        0x42B7AE0: ("002c40f9", "read value pointer"),
        0x42A73FC: ("1f4d0071", "parameter id 19"),
        0x42A7400: ("c0fdff54", "route to float GetValue"),
        0x42A73C0: ("000040bd", "parameter value"),
        0x4360640: ("00bc00bd", "store player transparency"),
        0x435E914: ("00bc40bd", "read player transparency"),
    }, {0x42B784C: "ReadUChar", 0x42B7860: "ReadUChar", 0x42B7884: "ReadUChar",
        0x42B78AC: "ReadInt", 0x42B7900: "ReadFloat", 0x42B7914: "ReadInt", 0x42B7920: "ReadFloat",
        0x42B7420: "fmodf", 0x42B7434: "fmod", 0x42B74E8: "SingleParameterIfE8CalcTime",
        0x42B75F4: "GetSize", 0x42A6940: "SetParameterZ2D", 0x42A73BC: "SingleParameterIfE8GetValue",
        0x42A73C8: "SetTransparency"},
        {0x4B8F520: (0x44B9030, "SingleParameterIfE"), 0x44B90A0: (0x42B7824, "4Load"),
         0x44B90B0: (0x42B74B4, "4CalcEd"), 0x44B90D0: (0x42B7A98, "SetPreInfinityLoopType"),
         0x44B90D8: (0x42B7AA0, "SetPostInfinityLoopType")})


def opacity(parameter, time):
    """No time transfer. Only the static and two-key non-wrapping cases actually present here."""
    check(parameter["parameter_id"] == 19 and parameter["value_type"] == 2 and
          parameter["reference_flag"] == 0 and parameter["load_flags"] == [0, 0, 0] and
          0 <= time < 2**24, "unexpected parameter, reference, or infinity mode")
    if parameter["key_count"] == 0:
        check(parameter["static_value"] == 1, "unexpected constant")
        return 1.0
    keys = parameter["keys"]
    check(parameter["key_count"] == len(keys) == 2 and
          all(x["curve_type"] == 1 and 0 <= x["value"] <= 1 for x in keys), "not a linear pair")
    a, b = keys
    check(0 <= a["time"] < b["time"], "non-monotone opacity")
    if time <= a["time"]:
        return a["value"]
    if time >= b["time"]:
        return b["value"]
    return a["value"] + (b["value"]-a["value"])*((time-a["time"])/(b["time"]-a["time"]))


def node_info(blob, host):
    node = parent.parse_node(blob, host["host"]+".z2d", allow_keyed_float=True)
    t = parent._node_transform(node, instance_offset_frames=0)
    p, = [x for x in node["parameters"] if x["parameter_id"] == 19]
    index = int(host["key_offset"])
    fields, flags = json.loads(host["fields"]), json.loads(host["flags"])
    check(node["secondary_index"] == -1 and not node["resource_override_parameter_147_present"] and
          t["enabled"] == 1 and t["scale"] == [1, 1] and t["anchor_offset"] == [0, 0] and
          t["rotation_degrees"] == {"mode": "static", "value": 0} and
          index == int(node["parameter_payload_end_offset_hex"], 16)+16 and
          struct.unpack_from("<I7f4B", blob, index-4) == (1, *fields, *flags, 0), "different node or motion")
    at, end = [int(p[k], 16) for k in ("offset_hex", "end_offset_hex")]
    block = blob[at:end]
    check(block[:16] == struct.pack("<IIII", 5, 19+(2<<16), 0, 0) and
          int.from_bytes(block[16:20], "little") == p["key_count"], "unexpected float layout")
    if p["key_count"]:
        check(struct.unpack("<fiffif", block[20:]) == (158, 1, 1, 159, 1, 0) and
              host["event"] == "ac2001_001" and host["host"].endswith("_iroha_taiki") and
              t["translation"] == [0, -224], "changed transition keys")
    else:
        check(block[20:] == struct.pack("<f", 1), "changed static opacity")
    return p, dict(event=host["event"], host=host["host"], offset=node["offset_hex"], x=t["translation"][0],
                   y=t["translation"][1], parameter_offset=p["offset_hex"], parameter_sha256=sha(block),
                   keyed=p["key_count"], fields=host["fields"], flags=host["flags"],
                   secondary_index=node["secondary_index"], override147=False, observed=False)


def sequence(h, zero_row):
    fields, flags = json.loads(h["fields"]), json.loads(h["flags"])
    n, cut, start = (int(h[k]) for k in ("frames", "cut_frames", "start"))
    check(h["loop"] == "0" and h["status"] == "STRUCTURAL_KEY" and h["cut_offset"] == "0",
          "unsupported parent key")
    if flags[1] == 3:
        header = dict(scene_frame_count=n, scene_start_frame=0, scene_loop_frame=0,
                      scene_end_frame_inclusive=n-1, frame_rate=30)
        first, extra = zero.samples(fields, flags, header, cut, transferred=False, same_player_size=True)
        check(zero_row["host_sha256"] == h["sha256"] and h["event"] == zero_row["event"] and
              not extra and cz.inv.bc.fingerprint(first) == zero_row["clock"], "different first pass")
        return list(enumerate(first, start))
    seq = cz.br.movie_clock(fields, flags, n, 0, cut)
    return [(t, x) for t, x in enumerate(seq) if x is not None]


def planes(data, n):
    streams, voice = cz.old.elementary(data, n)
    check(voice == 0, "unexpected audio")
    def one(channel):
        buf = subprocess.check_output([*cz.old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0",
                                       "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
                                       "-f", "rawvideo", "-"], input=streams[channel], timeout=45)
        return np.frombuffer(buf, np.uint8).reshape(n, silent.legacy.Y*3//2)
    color, alpha = one(b"@SFV"), one(b"@ALP")[:, :silent.legacy.Y]
    keys = [sha((sha(x)+sha(y)).encode("ascii")) for x, y in zip(color, alpha, strict=True)]
    return keys, alpha.max(1), silent.blocks(color), silent.blocks(alpha)


def similarity(movie):
    """Compare alternatives only; this is neither an assignment nor a duplicate rule."""
    c, d = movie["main:3037"][2], movie["main:3038"][2]
    dist = np.stack([silent.distance(x[None], d) for x in c])
    i = np.arange(len(c))
    phases = [(float(dist[i, (i+s)%p].mean()), p, s) for p in (60, 61) for s in range(p)]
    best, period, offset = min(phases)
    data = np.concatenate(movie["main:3036"][2:], axis=1)
    old = np.stack([silent.distance(x[None], data[:103]) for x in data[103:]])
    t = np.arange(len(old))
    windows = sorted((float(old[t, t+s].mean()), s) for s in range(104-len(t)))
    check((period, offset, windows[0][1]) == (60, 40, 13), "unexpected comparison")
    return [dict(identity="main:3037", reference="main:3038", first=0, count=len(c), period=period, offset=offset,
                 candidates=len(phases), best=round(best, 8), next=round(sorted(phases)[1][0], 8),
                 nearest=int((dist.argmin(1) == (i+offset)%period).sum()), exact=False, substitute=False),
            dict(identity="main:3036", reference="main:3036", first=103, count=len(t), period=0,
                 offset=windows[0][1], candidates=len(windows), best=round(windows[0][0], 8),
                 next=round(windows[1][0], 8), nearest=int((old.argmin(1) == t+windows[0][1]).sum()),
                 exact=False, substitute=False)]

def audit(root):
    pins = {}
    sources, layers = geo.readback(root, pins, cz.OUT, zero.V395, ["SOURCES.csv", "LAYERS.csv"])
    replay, = geo.readback(root, pins, zero.OUT, V396, ["HOSTS.csv"])
    z, = cz.narrow(replay)
    cut_rows, host_rows = geo.readback(root, pins, cz.sc.OUT, cz.V320, ["CUTS.csv", "HOSTS.csv"])
    base, = geo.readback(root, pins, "native416_review_coverage_v342_20261213", cz.V342, ["SUMMARY.json"])
    binary = Path(base["inputs"]["binary"]["path"])
    history.link(pins, binary, base["inputs"]["binary"]["sha256"])
    code = float_clock(binary)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", cz.sc.DIRECT)
    with ZipFile(direct["apk"]) as archive:
        gdb = archive.read("assets/gdb.bin")
    check(sha(gdb) == direct["members"]["gdb"], "wrong scene package")
    bindings = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", cz.sc.BINDINGS)
    by_id = geo.keyed([x for x in bindings if x["owner"] in cz.FAMILIES], "identity")
    path, index = silent.archive(pins, "main")
    movie = {}
    with path.open("rb") as fh:
        for x in sources:
            k = x["identity"]
            entry = by_id[k]
            data = silent.raw(fh, index, "main", entry)
            movie[k] = planes(data, int(x["frames"]))
            check(x["raw_sha256"] == entry["raw_sha256"] and x["pairs"] == cz.inv.bc.fingerprint(movie[k][0]),
                  "different source")
    check(len(movie) == len(by_id) == 8, "wrong scope")
    active, requested = defaultdict(set), defaultdict(set)
    nodes, samples, cuts = [], [], {}
    for row in cz.narrow(cut_rows):
        begin = int(row["address"], 16)
        end = begin+8+struct.unpack_from("<I", gdb, begin+4)[0]
        blob = gdb[begin:end]
        check(blob[:4] == b"GDB\x03" and sha(blob) == row["sha256"] and
              row["cut_offset"] == "0" and row["role"] == "primary", "unexpected cut")
        cuts[row["event"]] = blob
    misses = [x for x in layers if not x["identity"]]
    for h in cz.narrow(host_rows):
        e, host = h["event"], h["host"]
        p, node = node_info(cuts[e], h)
        nodes.append(node)
        refs = [x for x in layers if x["event"] == e and x["host"] == host]
        check(len(refs) == int(h["layers"]), "changed layer coverage")
        ids = {x["identity"] for x in refs if x["identity"]}
        if not ids:
            check(not refs and h["calls"] == "1", "unclassified node")
            continue
        k, = ids
        check(any(x["identity"] == k and x["state"] == "1" and x["opacity"] == "1.0" for x in refs) and
              int(h["frames"]) == len(movie[k][0]), "unknown source scope")
        for t, local in sequence(h, z):
            value = opacity(p, t)
            requested[k].add(local)
            mask = int(movie[k][1][local])
            if value > 0:
                active[k].add(local)
            samples.append(dict(event=e, host=host, tick=t, identity=k, local=local, opacity=value,
                                alpha_max=mask, eligible=bool(value and mask), display_verified=False))
    check(len(cuts) == 4 and len(nodes) == 12 and sum(x["keyed"] for x in nodes) == 2 and len(misses) == 7,
          "host scope changed")
    counts, census = Counter(), []
    for k, (keys, mask, _, _) in movie.items():
        for j, key in enumerate(keys):
            if j in active[k]:
                state = "NONZERO_HOST_AND_SOURCE" if mask[j] else "SOURCE_ALPHA_ZERO"
            elif j in requested[k]:
                state = "HOST_OPACITY_ZERO"
            elif not requested[k]:
                state = "NO_DIRECT_CALL"
            else:
                state = "OUTSIDE_PARENT"
            counts[state] += 1
            census.append(dict(identity=k, ordinal=j, pair=key, alpha_max=int(mask[j]), state=state))
    exposed = {x["pair"] for x in census if x["state"] in ("NONZERO_HOST_AND_SOURCE", "SOURCE_ALPHA_ZERO")}
    pending = [x for x in census if x["state"] not in ("NONZERO_HOST_AND_SOURCE", "SOURCE_ALPHA_ZERO")]
    check(counts["HOST_OPACITY_ZERO"] == 18 and counts["OUTSIDE_PARENT"] == 71 and
          counts["NO_DIRECT_CALL"] == 201 and sum(map(len, requested.values())) == 1142 and
          requested["main:3035"] - active["main:3035"] == set(range(45, 63)) and
          len({x["pair"] for x in pending}-exposed) == len(pending) == 290 and
          all(x["alpha_max"] for x in pending), "unexplained missing or repeat")
    summary = dict(sources=8, events=4, nodes=len(nodes), native_checks=len(code), positions=len(census),
                   eligibility=dict(counts), eligible_pairs=len({x["pair"] for x in census if
                       x["state"] == "NONZERO_HOST_AND_SOURCE"}), pending_distinct=len(pending),
                   host_requested=1142, nonzero_parameter=1124, switching_at=159,
                   source_gaps_are_not_duplicates=True, unresolved_names=len({x["movie"] for x in misses}),
                   display_verified=False, source_changes=0, review_changes=0, approved=False)
    return cz.br.speech.previous.policy.outputs(summary, pins, NATIVE=code, NODES=nodes, SAMPLES=samples,
                                              CENSUS=census, COMPARISONS=similarity(movie), MISSES=misses)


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
