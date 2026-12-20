"""Read the counter host layers and local anchors; never synthesize a screen."""
import argparse
from collections import Counter
from pathlib import Path
import struct

from . import audit_ac0912_counter_choices as link
from .audit_final_media_history import check, sha

geo, fam, stages, sc = link.geo, link.fam, link.stages, link.sc
OUT = "ac0912_counter_layers_v528_20261216"
V527 = "DA10BBB67FE643C0AF3E89EB6A7F4D706EE6A98064495177682D38782A8D26EE"
COMMON = "628F1E84674DDE8B0B82BFC1B61108E06FB8C228B526F362F19122C2154E24FA"
PREFIX = "ac8050_tx_count_uwa_"
SYMBOLS = tuple(f"{k:02d}" for k in range(10))+("G", "Plus")
ANCHORS = ("null_g",)+tuple("null_keta_"+p for p in link.PLACES)+("null_plu",)
OFFSETS = (0x15C, 0x19C, 0x1E4, 0x22C, 0x274, 0x2BC)


def position(i, length):
    """Expected local transform only; no clipping or device coordinates implied."""
    check(1 <= length <= 4 and 0 <= i < 6, "invalid anchor")
    units = min(length-1, 2)*130+50
    if i == 0:
        return units+210, 110
    left = units-260*(length-1)
    if i == 5:
        return left-205, 110
    return max(left, units-260*(i-1)), 65 if i <= length else 30065


def sample_block(raw, offset, digits):
    count = 2+int(digits == 4)
    check(struct.unpack_from("<IHHI", raw, offset) == (0x40000000, 0, count, count), "track count")
    for j in range(count):
        triple = struct.unpack_from("<III", raw, offset+12+12*j)
        check(triple == ((0x90000000, 38, 0x04030102), (0x90000000, 38, 0x04010103),
                         (0x90000001, 11, 0x04010102))[j], "track binding")
    pos = offset+12+12*count
    check(sha(raw[pos:pos+260]) == COMMON, "shared tracks")
    pos += 260
    if digits == 4:
        check(struct.unpack_from("<iHHii", raw, pos) == (19, 10, 2, 0, 10), "extra track")
        check(struct.unpack_from("<11hH", raw, pos+16) ==
              (500, 630, 760, 890, 1020, 1149, 1279, 1409, 1539, 1669, 1800, 0), "sample values")
        pos += 40
    check(struct.unpack_from("<I", raw, pos)[0] == 0x68000000, "track boundary")
    return sha(raw[offset:pos])


def anchors(raw, digits):
    check(len(raw) == (1660 if digits == 4 else 1608) and
          struct.unpack_from("<II", raw, 0x108) == (0x90000001, int(digits == 4)) and
          raw[0x110:0x12C].rstrip(b"\0") == b"Null_result_0000_position", "layout parent")
    digest = sample_block(raw, 0x428, digits)
    result = []
    for i, (name, addr) in enumerate(zip(ANCHORS, OFFSETS, strict=True)):
        start = (addr+len(name)+4) & ~3
        ident = 0x90000002+i
        check(struct.unpack_from("<II", raw, addr-8) == (ident, 0) and
              raw[addr:start] == name.encode().ljust(start-addr, b"\0"), "anchor identity")
        x, y = position(i, digits)
        observed = struct.unpack_from("<IIhh7fhhI", raw, start)
        check(observed == (0x07520000, 0x90000001, 0, 239, x, y, 0.5, 0.5, 0, 50, 50, 100, 100, 0xFFFFFF),
              "local anchor")
        result.append(dict(digits=digits, anchor=name, local_x=x, local_y=y, object_id=hex(ident),
                           offset=hex(addr), extra_parent_track=digits == 4, track_block_sha256=digest))
    return result


def check_layer(z, symbol, phase):
    start = phase*120
    check(symbol in SYMBOLS and phase in (0, 1), "layer identity")
    name = PREFIX+symbol+("_LP" if phase else "")
    m = z["movie_resource"]
    check(z["movie_media_reference"] == z["authored_layer_reference"] == m["movie_name"] == name+".dgm"
          and (m["start_frame"], m["end_frame_inclusive"], m["time_remap_frame"], m["movie_flag"])
          == (start, start+119, 134217727, 0) and
          (z["start_frame"], z["end_frame_inclusive"], z["frame_count"]) == (start, start+119, 120),
          "wrong movie or local time")
    parent = {"G": 0x90000002, "Plus": 0x90000007}.get(symbol, 0)
    check(z["layer_user_value"] & 0xFFFFFFFF == parent and z["pivot"] == [360, 400] and
          z["position"] == ([50, 50] if parent else [360, 400]) and z["scale"] == [1, 1] and
          (z["rotation"], z["opacity"], z["layer_width"], z["layer_height"], z["authored_blend_enum"],
           z["effective_renderer_state"]) == (0, 1, 720, 800, 0, 1), "local layer transform")
    return dict(symbol=symbol, phase="LP" if phase else "intro", movie=name, user_value=hex(parent),
                start=start, last_inclusive=start+119, movie_id=z["movie_element_id_hex"],
                position=",".join(str(int(p)) for p in z["position"]), pivot="360,400",
                source_tag=m["source_hash_hex"], original_tag=m["original_hash_hex"])


def build(root):
    pins = {}
    choices, leaves = geo.readback(root, pins, link.OUT, V527, ["CHOICES.csv", "LEAVES.csv"])
    check({s["anchor"] for s in leaves if s["anchor"]} == set(ANCHORS[1:5]), "scene anchor names")
    binary = link.resources(root, pins)
    data, states, stems = geo.archives(root, pins, binary)
    hosts, layers, layout = [], [], []
    for choice in choices:
        n, key, host = int(choice["choice"]), int(choice["physical"]), choice["host"]
        is_layout = choice["slot"] == "233"
        ix = stems[host]
        check(ix == (4288+2*n if is_layout else 4326+key-163), "wrong host")
        a, b = struct.unpack_from("<II", data["z2d_add"], ix*4)
        check(0 <= a < b <= len(data["z2d"]), "host bounds")
        raw = data["z2d"][a:b]
        header = sc.mv.parse_z2d_header(raw)
        digest = sha(raw)
        movies, special = sc.movie_layers(raw, states, header, digest)
        w, h = (1280, 1024) if is_layout else (720, 800)
        check(header == dict(filename=host+".z2d", frame_rate=30.0, version=15, scene_start_frame=0,
                             scene_end_frame_inclusive=239, scene_frame_count=240, scene_loop_frame=120,
                             canvas_width=w, canvas_height=h) and not special, "host clock or canvas")
        if is_layout:
            layout.extend(anchors(raw, n+1))
        symbols = ("G", "G", "Plus", "Plus") if is_layout else (SYMBOLS[n],)*2
        for k, (movie, symbol) in enumerate(zip(movies, symbols, strict=True)):
            layers.append(dict(host=host, physical=key, layer=k, **check_layer(movie, symbol, k % 2)))
        hosts.append(dict(host=host, physical=key, z2d_index=ix, start=a, size=b-a, sha256=digest,
                          width=w, height=h, fps=30, frames=240, loop_frame=120, layers=len(symbols)))
    counts = Counter(z["movie"] for z in layers)
    check(len(hosts) == len({z["z2d_index"] for z in hosts}) == 44 and len(layout) == 24 and
          len(counts) == 24 and set(counts.values()) == {4}, "layer reuse")
    summary = dict(hosts=len(hosts), movie_references=len(layers), different_names=len(counts),
                   start=0, loop_frame=120, end_inclusive=239, local_anchors=len(layout), symbol_count=12,
                   scope="Local coordinates only. Track data is not a decoded transform; final clipping, loop "
                         "count, sampling and event-global timings remain open.",
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, HOSTS=hosts, MOVIES=layers, ANCHORS=layout)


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
