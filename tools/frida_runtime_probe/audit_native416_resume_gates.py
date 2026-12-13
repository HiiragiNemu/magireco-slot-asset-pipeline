"""Conditional playlist handoff for three named revival cuts. No device writes or video outputs."""
import argparse
from io import BytesIO
from pathlib import Path
import struct
from zipfile import ZipFile

from elftools.elf.elffile import ELFFile
import numpy as np

from . import repair_ac1102_ranch_recut as ranch
from .audit_final_media_history import check, sha
from .extract_gfdirection_z2d_resource_bindings import Reader

geo, history = ranch.dual.geo, ranch.history
OUT = "native416_resume_gates_v362_20261213"
HOST = "ac8040_shouri_EF_small"
Z2D = "B328678C5F9C7A5AC48FCD9C8D2978CC9555E2D4DB88B1A187E3F21B5C33B52D"
RESOURCE = ("f54ef94f69da30e9", "332a0f9a5b865383", 11, HOST+".z2d", "2D")
# kind: (family, route, ordinary control, former cut, next cut, next frames, single count, key resource)
SCOPE = {54: ("ac1102", 30, 7, 14, 15, 535, 46, 2),
         55: ("ac1103", 30, 6, 12, 13, 518, 44, 43),
         56: ("ac1104", 14, 13, 16, 17, 474, 66, 27)}


def binding(binary):
    data = binary.read_bytes()
    check(sha(data) == geo.duo.abi.GAME, "different binary")
    elf = ELFFile(BytesIO(data))
    off = next(elf.address_offsets(0x1440dd0, 8))
    check(struct.unpack_from("<II", data, off) == (0, 1), "playlist default flags")
    return geo.parent.native(data, geo.duo.abi.GAME, "libGameProc", {
        0x42C876C: ("c88bfe90", "page of playlist defaults"),
        0x42B37CC: ("ca030054", "prior at end"),
        0x42B3858: ("080d40f9", "player IncFrame slot"),
        0x42C8790: ("002800fd", "store playlist flags at +50 including enable +54"),
        0x42C8788: ("00e946fd", "load pair from constant"),
        0x42C8D34: ("e1080054", "require current cut"),
        0x42C8D94: ("40040054", "same play id skips Resume"),
        0x42C8DA0: ("41030054", "previous must be cut"),
        0x42C8DD4: ("00050054", "same cut separate path"),
        0x42C8DEC: ("e20316aa", "pass previous"),
        0x42C8DF0: ("e30314aa", "pass current"),
        0x42C85A8: ("c85640b9", "read playlist enable"),
        0x42C85AC: ("48040034", "skip when clear"),
        0x429AC70: ("1f990071", "priority node type 38"),
        0x429AC80: ("61220091", "project layer hash"),
        0x42B0550: ("081140f9", "third byte virtual setter +20"),
        0x42B0554: ("011c0012", "pass low byte"),
        0x42B055C: ("00013fd6", "invoke third setter"),
        0x42B0908: ("018c00b9", "resume enable stored at +8c"),
        0x42AFBE4: ("c88e40b9", "test on new node"),
        0x42AFBEC: ("88020035", "enabled enters lookup"),
        0x42AFE3C: ("5f990071", "stop at priority layer"),
        0x42AFE54: ("1f810071", "path depth cap"),
        0x42AFEEC: ("3f01086b", "compare node types"),
        0x42AFEF8: ("00800091", "old child name hash"),
        0x42AFEFC: ("41830091", "new child name hash"),
        0x42AFF04: ("00feff34", "mismatch advances sibling"),
        0x42AFC54: ("e00500b4", "node index -1 still visits motion array"),
        0x42AFD10: ("c0620191", "new motion list"),
        0x42AFD48: ("e20317aa", "old matched node"),
        0x42AFD50: ("e40316aa", "new node"),
        0x42AFD98: ("ca9d0794", "recurse even when parent bit off"),
        0x42B1614: ("083940f9", "motion instance virtual +70"),
        0x42B161C: ("603600f9", "save resume pointer"),
        0x42CE12C: ("004700b8", "allocation count table"),
        0x42CE36C: ("f5db4e29", "read single and set counts"),
        0x42CE380: ("e303152a", "single array size"),
        0x42CE584: ("080540f9", "resource load virtual +8"),
        0x42CE5A4: ("e103152a", "keep same array index"),
        0x42CE5B0: ("160000f9", "install typed pointer"),
        0x42CBC1C: ("01600091", "resource hash lives at +18"),
        0x42B1BB4: ("a16a1b53", "32 bytes per motion data"),
        0x42B1C5C: ("00fdff37", "negative reference has no resource"),
        0x42B1C68: ("00010391", "index unit pointer array"),
        0x42B1C70: ("c02a00f9", "attach key resource at +50"),
        0x429B1D0: ("801e00bd", "cut start float"),
        0x42B4660: ("a01e40bd", "read new cut start"),
        0x42B4668: ("2020201e", "check first key start"),
        0x42B469C: ("b72a40f9", "previous active key"),
        0x42B46A0: ("570200b4", "must be non-null"),
        0x42B46B8: ("082540f9", "virtual resource hash"),
        0x42B46E4: ("e0000034", "match continues"),
        0x42B4714: ("083d40f9", "calculated choice slot"),
        0x42B472C: ("293940f9", "choice slot"),
        0x42B4738: ("81fdff54", "mismatch stops"),
        0x42CC428: ("00600091", "resource hash address"),
        0x42CC448: ("e0031f2a", "single choice always zero"),
        0x42CC450: ("e0031f2a", "single calculated choice always zero"),
        0x42B4774: ("093100b9", "flag first use"),
        0x42B47C0: ("133840b9", "old player time"),
        0x42B47C8: ("6802004b", "subtract scene start"),
        0x42B47D4: ("803600bd", "write phase"),
        0x42B47EC: ("803a40bd", "no player fallback time"),
        0x42B3644: ("c1030054", "only first key"),
        0x42B364C: ("093140b9", "first-use flag"),
        0x42B365C: ("023540bd", "phase at +34"),
        0x42B3660: ("1f3100b9", "consume only once"),
        0x42B3664: ("4128211e", "advance by one"),
        0x42B3670: ("2020221e", "test upper bound"),
        0x42B3678: ("0294211e", "test lower bound"),
        0x42B367C: ("408c231e", "choose phase or zero"),
        0x42B3680: ("003500bd", "store"),
        0x42B36C8: ("e129681e", "add phase to elapsed"),
        0x42B36F0: ("e0030054", "loop mode three"),
        0x42B3794: ("0038631e", "subtract loop point"),
        0x42B37A4: ("2029201e", "add loop point"),
        0x42B3854: ("61fcff54", "check loop boundary before advancing"),
        0x435C860: ("603a00b9", "write loop point"),
    }, {
        0x42C8DE0: "Cut19ClearResumeInstance",
        0x42C8DF4: "Playlist6Resume",
        0x42C8E24: "Cut4Calc",
        0x42C85B8: "Cut20GetPriorityNodeLayer",
        0x42C85CC: "Cut20GetPriorityNodeLayer",
        0x42C85EC: "NodeLayer6Resume",
        0x429AC84: "Hasheq",
        0x42B0508: "Reader9ReadUChar",
        0x42B052C: "Reader9ReadUChar",
        0x42B0548: "Reader9ReadUChar",
        0x42AFC44: "NodeLayer17GetMatchNodeLayer",
        0x42AFF00: "Hasheq",
        0x42AFD54: "NodeMotionBase6Resume",
        0x42AFD98: "NodeLayer6Resume",
        0x42CE384: "ResourceSingleEE6Create",
        0x42CE57C: "ResourceSingleEEix",
        0x42CE5A8: "ResourceBaseEEix",
        0x42CBC24: "Reader8ReadHash",
        0x42CBC30: "Reader8ReadHash",
        0x42CBC54: "Reader13ReadString255",
        0x42CBC68: "Reader13ReadString255",
        0x42B1C58: "Reader7ReadInt",
        0x42B1C6C: "ResourceBaseEEix",
        0x429B1C8: "Reader7ReadInt",
        0x42B46E0: "Hashne",
        0x42B47C4: "GetStartTime",
        0x42B379C: "fmod",
        0x435C858: "GetSceneLoopPointTime",
    }, {
        0x4B8F468: (0x44B81A0, "CGFDirectionNodeLayer"),
        0x44B81C8: (0x42B0900, "NodeLayer9SetEnable"),
        0x44B81D0: (0x42B0908, "NodeLayer15SetResumeEnable"),
        0x4B8F4F0: (0x44B8CB0, "CGFDirectionNodeMotionZ2D"),
        0x44B8D30: (0x42B45C4, "NodeMotionZ2D17GetResumeInstance"),
        0x44B8D28: (0x42B342C, "NodeMotionZ2D10SetKeyTime"),
        0x4B8F5D8: (0x44B9AF0, "CGFDirectionResourceSingle"),
        0x44B9B08: (0x42CBC08, "ResourceSingle4Load"),
        0x44B9B48: (0x42CC428, "ResourceSingle7GetHash"),
        0x44B9B70: (0x42CC448, "ResourceSingle14GetChoiceIndex"),
        0x44B9B78: (0x42CC450, "ResourceSingle24GetCalculatedChoiceIndex"),
        0x44BD9D8: (0x435C818, "CZ2DPlayer8IncFrame"),
    })


def read_singles(group, count):
    check(group[16:20] == b"GD\x00\x01" and group[28:32] == b"GDB\0"
          and struct.unpack_from("<I", group, 32)[0] == 164 and struct.unpack_from("<I", group, 40)[0] == 35
          and struct.unpack_from("<II", group, 44+29*4) == (count, 0)
          and group[200:204] == b"GDB\1", "unsupported group header")
    end = 208+struct.unpack_from("<I", group, 204)[0]
    check(208 < end < len(group) and group[end:end+4] == b"GDB\2", "resource bounds")
    reader = Reader(group[:end], 208)
    items = []
    for j in range(count):
        items.append((reader.fixed(8).hex(), reader.fixed(8).hex(), reader.u8(), reader.string255(), reader.string255()))
    check(reader.offset == end and items.count(RESOURCE) == 1, "ambiguous resource table")
    return items


def hierarchy(runtime, name):
    """Match priority layer, then the two child levels by type and both hash halves."""
    scene, = [s for s in runtime["scenes"] if s["name"] == name]
    cut, = scene["cuts"]
    layer = runtime["layers"][5]
    check(layer["index"] == 5 and layer["speed"] == 1, "layer changed")
    children = cut["nodes"]
    expected = [(38, layer["hash_low"], layer["hash_high"]), (8, 3730981313, 4199595419),
                (20, *struct.unpack("<II", bytes.fromhex(RESOURCE[0])))]
    for signature, title in zip(expected, ["通常画面", "2DLayer", HOST+".z2d"], strict=True):
        matches = [x for x in children if (x["type"], x["hash_low"], x["hash_high"]) == signature]
        check(len(matches) == 1 and matches[0]["name"] == title, "missing or ambiguous ancestor")
        children = matches[0]["children"]
    check(matches[0]["motion_count"] == 1 and matches[0]["motions"][0]["is_z2d_motion"], "motion class")
    return expected, layer["active"]


def requested(elapsed, previous):
    """Only the bounded 260-frame, loop=60, start=0, mode-3 case; None means detached."""
    check(type(elapsed) is int and elapsed >= 0 and (previous is None or
          (type(previous) is int and 0 <= previous < 260)), "unobserved clock domain")
    phase = 0 if previous is None else previous+1
    return geo.parent.loops.scene_frame_at(event_frame=elapsed+phase, key_start_frame=0,
        scene_start_frame=0, scene_end_frame_inclusive=259, scene_loop_frame=60, motion_mode=3)


def compare(source_rows, limit):
    planes = []
    for row in sorted(source_rows, key=lambda q: q["identity"]):
        with Path(row["pack"]).open("rb") as asset:
            asset.seek(int(row["offset"]))
            blob = asset.read(int(row["size"]))
        n = int(row["frames"])
        check((row["identity"], n) == (("patch:1811", 60) if not planes else ("patch:1812", 200))
              and (int(row["width"]), int(row["height"])) == (256, 144)
              and sha(blob) == row["raw_sha256"] == geo.ao.RAW[row["identity"]], "wrong effect")
        yuv = geo.ao.media.decode(blob, "0:v:1", "yuv420p")
        alpha = np.frombuffer(yuv, "u1").reshape(n, -1)[:, :144*256].copy()
        check(sha(alpha) == row["raw_y_sha256"], "alpha drift")
        planes.extend(alpha)
    check(len(planes) == 260, "effect incomplete")
    rows = []
    for t in range(limit):
        a, b = requested(t, None), requested(t, 259)
        delta = np.abs(planes[a].astype(np.int16)-planes[b])
        rows.append(dict(local=t, detached=a, uninterrupted=b, peak=int(delta.max()),
                         alpha_changes_above_32=int((delta > 32).sum())))
    check(all(x["peak"] > 32 for x in rows) and rows[0]["alpha_changes_above_32"] == 36272, "no discriminator")
    return rows


def audit(root):
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    pins = {}
    history.link(pins, binary, geo.duo.abi.GAME)
    native = binding(binary)
    names = geo.sc.cb.gd.read_scene_group_names(binary)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", geo.sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        index = apk.read("assets/gdb_add.bin")
        check(sha(index) == direct["members"]["gdb_add"], "wrong boundaries")
    starts = struct.unpack("<292I", index)
    packed, _, stems = geo.archives(root, pins, binary)
    a, b = struct.unpack_from("<II", packed["z2d_add"], 4*stems[HOST])
    check(sha(packed["z2d"][a:b]) == Z2D, "different host")
    runtime = geo.runtime_nodes(root, pins)
    views = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                       "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)["project"]["layers"]
    route_ref = geo.pinned(pins, root/geo.sc.COVER/"SUMMARY.json", geo.sc.BASE)["inputs"]["routes"]
    routes = geo.pinned(pins, Path(route_ref["path"]), route_ref["sha256"])
    events, cuts, hosts = geo.ao.sec.tables(root, pins, "EVENTS.csv", "CUTS.csv", "HOSTS.csv")
    layers, = geo.readback(root, pins, geo.OUT, ranch.dual.GEOMETRY, ["PLACEMENTS.csv"])
    sources, = geo.readback(root, pins, ranch.ranch.OUT, ranch.V360, ["SOURCES.csv"])
    time = compare([x for x in sources if x["identity"] in {"patch:1811", "patch:1812"}], 535)
    rows, results = [], []
    for kind, (family, row, control, earlier, later, n, count, idx) in SCOPE.items():
        group = packed["gdb"][starts[kind]:starts[kind+1]]
        single = read_singles(group, count)
        check(names[kind] == family and single[idx] == RESOURCE, "resource mismatch")
        appearances = [f"{family}_{i:03}" for i in (control, earlier, later)]
        route = [(int(x["selector_raw"]), x["scene_name"]) for x in routes
                 if int(x["kind"]) == kind and int(x["row_index"]) == row]
        check(route == [(0, appearances[1]), (2, appearances[2])], "different path")
        paths = []
        for j, e in enumerate(appearances):
            event, = [x for x in events if x["event"] == e]
            cut, = [x for x in cuts if x["event"] == e and x["role"] == "primary"]
            host, = [x for x in hosts if x["event"] == e and x["role"] == "primary" and x["host"] == HOST]
            check(event["kind"] == str(kind) and host["sha256"] == Z2D and host["address"] == cut["address"]
                  and host["cut_frames"] == cut["cut_frames"] and host["frames"] == "260"
                  and host["loop"] == "60" and host["start"] == "0", "wrong key")
            frames = int(cut["cut_frames"])
            start = int(cut["address"], 16)-starts[kind]
            check(0 <= start < len(group)-8 and group[start:start+4] == b"GDB\3", "bad group")
            data = group[start:start+8+struct.unpack_from("<I", group, start+4)[0]]
            check(sha(data) == cut["sha256"] and struct.unpack_from("<III", data, 16) == (frames, 0, frames-1)
                  and struct.unpack_from("<i", data, int(host["key_offset"])+32)[0] == idx,
                  "motion key does not bind resource")
            info = geo.check_host(host, event, runtime[e], data, views)
            flag = int(j == 2)
            check(info["node_flags"] == [0, 1, flag] and info["mode"] == 3 and info["slot"] == 5
                  and info["child_order"] == 2, "different resume gate")
            path, active = hierarchy(runtime[e], e)
            paths.append(path)
            original = [x for x in layers if x["event"] == e and x["host"] == HOST]
            check(sorted((x["identity"], int(x["local_first"]), int(x["local_end"])) for x in original)
                  == [("patch:1811", 0, 60), ("patch:1812", 60, 260)]
                  and all(x["parameter_sha256"] == info["parameter_sha256"] for x in original), "wrong projection")
            rows.append(dict(kind=kind, event=e, cut_frames=frames, slot=5, path=str(path), snapshot_active=active,
                             key_index=idx, resource_hash=single[idx][0], static_resume_enabled=flag, role=(
                             "ordinary_control", "preceding", "following")[j], cut_sha256=cut["sha256"],
                             observed_transition=False))
        check(paths[1] == paths[2] and [x["cut_frames"] for x in rows[-2:]] == [260, n], "transition geometry")
        results.append(dict(kind=kind, row=row, earlier=appearances[1], later=appearances[2], eligible=True,
                            first_if_reset=0, first_if_after_259=60, n=n, different_requests=sum(
                            x["detached"] != x["uninterrupted"] for x in time[:n]),
                            different_alpha=sum(x["peak"] > 32 for x in time[:n]), actual_phase=None,
                            status="HOLD_REQUIRE_SAME_PLAYLIST_HANDOFF"))
    summary = dict(native_bindings=len(native), hosts=len(rows), transitions=results, playlist_default=1,
                   first_alpha_delta_gt32=time[0]["alpha_changes_above_32"], native_effect_pixels=256*144,
                   observed_handoffs=0, changed_media=False, approved=False,
                   requires=["same active layer and playlist with previous calculated cut, no intervening blank",
                             "live slot of old player and old frame, first calculated key and next sample",
                             "capture for the effect plane or texture on the paired path; not a detached invocation"])
    output = {"SUMMARY.json": history.json_bytes(summary), "NATIVE.csv": history.csv_bytes(native),
              "GATES.csv": history.csv_bytes(rows), "PREDICTIONS.csv": history.csv_bytes(time),
              "INPUTS.json": history.json_bytes(pins)}
    output["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(output.items())).encode()
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    result = audit(args.root)
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, result)
    print(result["SUMMARY.json"].decode(), sha(result["SHA256SUMS.txt"]))
