"""Audit only: interpret local parent motion of the four bound counter layouts.

No runtime value, output pixels, playback length or slot admission inferred.
Only the exact consecutive signed-short case present in these layouts is supported.
"""
import argparse
from io import BytesIO
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile

from . import audit_ac0912_counter_layers as layers
from .audit_final_media_history import check, sha

geo, fam, stages, link = layers.geo, layers.fam, layers.stages, layers.link
OUT = "ac0912_counter_motion_v531_20261216"
V528 = "0E83E5C2964451F5A070E8D9884D623C772BB62DEADB2E612EB810E5EA4D4858"
ROOT, OFFSET = 0x90000000, 0x90000001
BODIES = {
    0x43520C4: ("CreateData", "22D20910A478ACFA30247BCE10A7B34C3ED6E01025F5D6A73064759EB1C40256"),
    0x4365D54: ("ReadAnimRoot", "3733CB3381CB8F86CFB08B7F070BC692F3996F4A2E5165AF8DAC377DF10B5DC9"),
    0x43679A8: ("ReadAnimKeyFrameData", "22D741655FA613C2A524862FF61FFAE65F0AE64F35F57901B2F193BD1560418E"),
    0x4367B94: ("ReadAnimDatData", "04514B5CC0EC8E63265CC1F50CF0ACE48BC7425D319E3AFB70106BCC991794EE"),
    0x4367F10: ("ReadDirectAnim", "74EEC0E9D83BFD0C8F904F93132694055AACD5001C021FAF9FFE7CD5625105CC"),
    0x4367628: ("ReadLayerBase", "7E390F0B4EE474BCCA69E0E0D808A8726A4929A2D7D8A26EA829237270FFF7F3"),
    0x4365C1C: ("ReadNullLayer", "89565806F24AD5B3CC350DE2915ECE4216214DB66A45E5FD2B4B29DD9D57057F"),
    0x43524EC: ("GetKeyData", "AF71ED8CA31F2A1AC7D11720AF138A2147D01A869ECEA2EB073CC8BE5D6AAF08"),
    0x43517FC: ("GetValueArray", "4AA92537D9C70FC933905B3A87D465A8D6C03481C5E007CF84E7263C1F098044"),
    0x43529FC: ("GetuAnimValue", "7E9850A286DEE02BD340FBD3C6E6DE49AC8486F03B4526045DA83ADE86510D30"),
    0x434FF44: ("MakeLayerMatrix", "10A17CE6B931EF2527A1EBBCACFEA176299DAD9015569B36AA17D74468F25D56"),
    0x4360AEC: ("calc_link_layer_matrix", "CBEEEFD9D0B3579913EC208E2A3DC1181FCB9EA650FBF484656BA29F2070C24B"),
    0x4350398: ("GetLinkLayerID", "9A739141555C266CC1645A055A0813E76D0A0E5559FF253FBE982378360980B4"),
    0x4360B9C: ("calc_layer_matrix", "32BBD55150EF0B998C3BFE193B7BD124B43715D890632B59D7774ABCF549A45E"),
    0x43645FC: ("ReadZ2D", "D205E91CF465A18A45ED89E36394AB4063DC88D2DA33BCE85EB4E6382C97334C"),
    0x4364F4C: ("ReadRecursiveElem", "4536E65140284F811C949FB8B591C6EBC9C957CFAEF8084AFB91979770C52BB5"),
    0x4350DAC: ("Calc2DPoint", "862DC70C262F26A4B54A2E7F380E389B404FC89BE3A406DF011FB3283E3172F2"),
    0x4350B68: ("Make2DPoint", "95677EA13644C4B829AFE35D66DA9116CEC992E8AA4DAA8C23DDB12358E30366"),
}
SITES = {
    # Read target IDs; attach tracks to matching layers.
    0x4364F74: "ldr w2, [x8], #4",
    0x4364FB0: "ldrb w25, [x9]",
    0x4364B94: "ldr w1, [x26, #0x1c]",
    0x4364B98: "FindElem",
    0x4364C90: "str x26, [x8]",
    # Compact animation headers and axis mask.
    0x4365D58: "cmp w8, #0xd",
    0x4365D90: "ldr w20, [x8], #4",
    0x4365EC8: "ldr w1, [x9]",
    0x4365EE0: "ldr w4, [x9, #4]",
    0x4365EEC: "ldrb w2, [x9, #8]",
    0x4365EF0: "ldrb w6, [x9, #0xb]",
    0x4365EF4: "ldrb w3, [x9, #9]",
    0x4365EF8: "ldrb w5, [x9, #0xa]",
    0x4365F08: "CreateData",
    0x43520F4: "strb w5, [x0, #0x22]",
    0x43520F8: "strb w2, [x0, #0x20]",
    0x43520FC: "strb w6, [x0, #0x21]",
    0x43521B0: "str w22, [x19, #0x28]",
    0x43521B4: "strb w21, [x19, #0x23]",
    0x43521B8: "str w20, [x19, #0x1c]",
    # Scale, flags, consecutive frame mode and two-byte samples.
    0x4365F40: "ldrh w9, [x8, #4]",
    0x4365F44: "ldr w4, [x8]",
    0x4365F54: "strh w9, [x20, #0x24]",
    0x4365F5C: "ldrh w9, [x8, #6]",
    0x4365F70: "strh w9, [x20, #0x26]",
    0x4365F78: "ldrb w3, [x8, #8]",
    0x4365F88: "ReadAnimKeyFrameData",
    0x43679AC: "stp w3, w4, [x1, #0x38]",
    0x43679B8: "tbnz w9, #1, #0x4367a28",
    0x4367A00: "tbnz w9, #1, #0x4367a5c",
    0x4367A54: "str w4, [x8]",
    0x4365FC4: "ReadAnimDatData",
    0x4367BD8: "tbz w23, #0, #0x4367c34",
    0x4367C38: "tbz w8, #1, #0x4367c90",
    0x4367F38: "cmp w8, #4",
    0x4367F70: "lsl w3, w3, #1",
    0x4367D78: "b.eq #0x4367dd8",
    0x4367DD8: "ldr x1, [x19, #0x30]",
    # Component binding: shared Y, signed values and divisor.
    0x4352514: "tst w10, #4",
    0x4352518: "cset w12, eq",
    0x4352528: "ldr x8, [x13, w12, uxtw #3]",
    0x435252C: "cbz x8, #0x43524f4",
    0x4352564: "mov w12, wzr",
    0x43525A4: "add w9, w9, w2",
    0x43525AC: "add w9, w11, w2",
    0x43525CC: "cmp w11, #4",
    0x43525D0: "b.eq #0x43526c8",
    0x43526C8: "ldrsh w8, [x8, w2, uxtw #1]",
    0x43526D0: "ldrh w8, [x0, #0x24]",
    0x43526DC: "fdiv s0, s0, s1",
    # Boundary lookup and endpoint clamping.
    0x435189C: "subs w15, w25, w10",
    0x43518A0: "b.mi #0x43518c4",
    0x43518A8: "b.ge #0x435198c",
    0x43518C4: "str wzr, [sp, #0x24]",
    0x4351908: "add w9, w9, w15",
    0x4351910: "add w9, w10, w15",
    0x4351918: "b.eq #0x4351990",
    0x435198C: "sub w15, w8, #1",
    0x4351990: "mov w8, #-1",
    0x4351A30: "GetKeyData",
    0x4351A54: "GetKeyData",
    0x43519E0: "GetuAnimValue",
    0x4352A0C: "cbz x1, #0x4352ac4",
    0x4352A18: "b.eq #0x4352a94",
    0x4352A1C: "cbz x2, #0x4352a94",
    0x4352ABC: "str w8, [x4]",
    0x4352ADC: "ldr w8, [x2, #0x10]",
    # Layer defaults and parent walking.
    0x4365C24: "ReadLayerBase",
    0x43676C8: "ldrh w8, [x21, #2]",
    0x4367718: "str wzr, [x19, #0x90]",
    0x4367760: "str w14, [x19, #0x90]",
    0x43677B0: "str s0, [x19, #0x50]",
    0x43677BC: "str s0, [x19, #0x54]",
    0x43677D0: "stur d0, [x19, #0x5c]",
    0x43677FC: "str s0, [x19, #0x5c]",
    0x4367808: "str s0, [x19, #0x60]",
    0x4367894: "str s1, [x19, #0x70]",
    0x43678D0: "str s0, [x19, #0x84]",
    0x43678E0: "str s1, [x19, #0x88]",
    0x4350398: "ldr w0, [x0, #0x90]",
    0x4360B50: "MakeLayerMatrix",
    0x4360B64: "GetLinkLayerID",
    0x4360B6C: "cbnz w0, #0x4360b2c",
    # Frame zero uses defaults; type 2 position and type 3 scale.
    0x434FF88: "cbz w1, #0x434ffd0",
    0x434FFAC: "cmp w11, #2",
    0x4350180: "GetValueArray",
    0x43501E0: "cmp w11, #3",
    0x4350218: "GetValueArray",
    0x4350BB4: "Calc2DPoint",
    0x4350E1C: "cbz w21, #0x4350e60",
    0x4350E40: "cmp w11, #2",
    0x4350E60: "ldur d2, [x22, #0x5c]",
    0x43510CC: "cmp w11, #3",
    0x4351088: "GetValueArray",
    0x4351150: "GetValueArray",
    0x4351174: "bif v2.8b, v1.8b, v0.8b",
    0x4350FEC: "ldr w8, [x22, #0x90]",
    0x435101C: "b.eq #0x4350e14",
}


def native(binary):
    data = binary.read_bytes()
    check(sha(data) == geo.duo.abi.GAME, "wrong playback library")
    image = ELFFile(BytesIO(data))

    def take(addr, size):
        pos = next(image.address_offsets(addr, size))
        return data[pos:pos+size]

    check(struct.unpack("<3I", take(0x14BAEF8, 12)) == (1, 2, 4), "axis mask")
    tab = image.get_section_by_name(".dynsym")
    plt = image.get_section_by_name(".plt")["sh_addr"]
    names = {s["st_value"]: s for s in tab.iter_symbols() if s["st_value"] in BODIES
             and BODIES[s["st_value"]][0] in s.name}
    calls = {plt+32+16*i: tab.get_symbol(x["r_info_sym"]).name
             for i, x in enumerate(image.get_section_by_name(".rela.plt").iter_relocations())}
    dis = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    evidence = []
    for pc, (func, expected) in BODIES.items():
        raw = take(pc, names[pc]["st_size"])
        check(sha(raw) == expected, "different function: "+func)
        ops = list(dis.disasm(raw, pc))
        check(len(ops)*4 == len(raw), "partial function")
        for op in ops:
            if op.address not in SITES:
                continue
            desc = SITES[op.address]
            actual = op.mnemonic+" "+op.op_str
            if op.mnemonic == "bl":
                target = calls[int(op.op_str[1:], 0)]
                check(desc in target, "different callee")
                actual = target
            else:
                check(actual == desc, "track interpretation changed")
            evidence.append(dict(function=func, sha256=expected, pc=hex(op.address), operation=actual))
    check(len(evidence) == len(SITES) == 98, "unverified track evidence")
    return evidence


def read_axis(raw, pos, count):
    size = 2*count
    end = (pos+size+3) & ~3
    check(count > 0 and 0 <= pos <= pos+size <= end <= len(raw) and pos % 4 == 0
          and not any(raw[pos+size:end]), "truncated or unaligned samples")
    return struct.unpack_from(f"<{count}h", raw, pos), end


def read_track(raw, pos, meta):
    node, count, kind, interpolation, mask, dtype = meta
    check(node in (ROOT, OFFSET) and 1 <= count <= 240 and kind in (2, 3) and interpolation == 1
          and mask in (1, 3) and dtype == 4 and 0 <= pos <= len(raw)-16, "unsupported track")
    start, divisor, flags, key, last = struct.unpack_from("<iHHii", raw, pos)
    check(start >= 0 and start+count <= 240 and divisor > 0 and flags in (2, 6)
          and key == 0 and last == count-1 and not (flags == 6 and mask != 1), "unsupported time coding")
    first = pos
    x, pos = read_axis(raw, pos+16, count)
    y = None
    if mask & 2:
        y, pos = read_axis(raw, pos, count)
    elif flags & 4:
        y = x
    return dict(node=node, kind=kind, first=start, last_inclusive=start+last, samples=count, divisor=divisor,
                mask=mask, flags=flags, values=(x, y), payload_sha256=sha(raw[first:pos])), pos


def sample(track, frame, defaults):
    check(type(frame) is int and 0 <= frame < 240, "not a local frame")
    if frame == 0:
        return defaults
    idx = min(max(frame-track["first"], 0), track["samples"]-1)
    return tuple(axis[idx]/track["divisor"] if axis is not None else fallback
                 for axis, fallback in zip(track["values"], defaults, strict=True))


def parse(raw, digits):
    check(1 <= digits <= 4 and len(raw) == (1660 if digits == 4 else 1608), "layout bounds")
    n = 2+int(digits == 4)
    check(struct.unpack_from("<II16s", raw, 0xC0) == (ROOT, 2, b"Null_result_all\0") and
          struct.unpack_from("<II28s", raw, 0x108) ==
          (OFFSET, n-2, b"Null_result_0000_position".ljust(28, b"\0")), "different layout tree")
    root = struct.unpack_from("<HHhh8fhhI", raw, 0xD8)
    offset = struct.unpack_from("<HHIhh5fhhI", raw, 0x12C)
    check(root == (0, 0x71A, 0, 239, 640, 280, 3.5, 3.5, -0.13962633907794952, 0, 50, 50, 100, 100, 0xFFFFFF)
          and offset == (0, 0x756, ROOT, 0, 239, 50, 50, 0, 50, 50, 100, 100, 0xFFFFFF), "parent defaults")
    check(struct.unpack_from("<IHHI", raw, 0x428) == (0x40000000, 0, n, n), "wrong track count")
    pos = 0x434+12*n
    tracks = []
    for i in range(n):
        info = struct.unpack_from("<II4B", raw, 0x434+12*i)
        track, pos = read_track(raw, pos, info)
        tracks.append(track)
    check(struct.unpack_from("<I", raw, pos)[0] == 0x68000000 and
          [(t["node"], t["kind"], t["first"], t["samples"], t["divisor"], t["mask"], t["flags"])
           for t in tracks] == [(ROOT, 2, 0, 38, 10, 3, 2), (ROOT, 3, 0, 38, 1000, 1, 6),
                                (OFFSET, 2, 19, 11, 10, 1, 2)][:n], "different tracks")
    frames = []
    for i in range(240):
        x, y = sample(tracks[0], i, root[4:6])
        sx, sy = sample(tracks[1], i, root[6:8])
        dx, dy = sample(tracks[2], i, offset[5:7]) if n == 3 else offset[5:7]
        frames.append(dict(digits=digits, local_frame=i, root_x=x, root_y=y, scale_x=sx,
                           scale_y=sy, position_x=dx, position_y=dy))
    check(all(f["scale_x"] == f["scale_y"] and f["position_y"] == 50 for f in frames), "axis reuse")
    check([f["position_x"] for f in frames] == ([50]*240 if n == 2 else
          [50]*20+[63, 76, 89, 102, 114.9, 127.9, 140.9, 153.9, 166.9]+[180]*211), "local shift")
    check(all((f["root_x"], f["root_y"], f["scale_x"]) == (640, 280, 1) for f in frames[37:])
          and frames[36]["scale_x"] == 1.025 and max(f["scale_x"] for f in frames) == 5.19,
          "unexpected settled interval")
    return tracks, frames


def build(root):
    pins = {}
    hosts, anchors = geo.readback(root, pins, layers.OUT, V528, ["HOSTS.csv", "ANCHORS.csv"])
    binary = link.resources(root, pins)
    proof = native(binary)
    data, _, stems = geo.archives(root, pins, binary)
    records, samples = [], []
    selected = [z for z in hosts if int(z["physical"]) in range(159, 163)]
    check(len(selected) == 4 and len(anchors) == 24, "layout coverage")
    for digits, row in enumerate(selected, 1):
        ix = stems[row["host"]]
        a, b = struct.unpack_from("<II", data["z2d_add"], ix*4)
        blob = data["z2d"][a:b]
        check(ix == 4286+digits*2 and sha(blob) == row["sha256"] and row["loop_frame"] == "120", "wrong layout")
        previous = [z for z in anchors if z["digits"] == str(digits)]
        check([z["track_block_sha256"] for z in previous] ==
              [z["track_block_sha256"] for z in layers.anchors(blob, digits)], "layout digest drift")
        tracks, frames = parse(blob, digits)
        for t in tracks:
            records.append(dict(host=row["host"], digits=digits,
                                **{k: v for k, v in t.items() if k != "values"}))
        samples.extend(frames)
    check(len({z["payload_sha256"] for z in records}) == 3, "new motion variant")
    summary = dict(tracks=len(records), different_payloads=3, local_frames=len(samples), library_sites=len(proof),
                   stable_from=37, max_uniform_scale=5.19, four_digit_motion=[19, 29], first_changed_frame=20,
                   local_offset_change=130, translate_y=False, render_allowed=False, human_approved=False,
                   upload=False, scope="Layout-local timeline in authored decimal units. No screen coordinates, "
                   "external transforms, visibility, admission time, actual number or audio timing inferred.")
    return stages.policy.outputs(summary, pins, SITES=proof, TRACKS=records, LOCAL=samples)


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
