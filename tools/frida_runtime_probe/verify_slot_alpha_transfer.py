"""Verify the installed Slot split and the planar ARGB32 alpha copy path (read-only MuMu 3 ADB)."""
from pathlib import Path
import re
from zipfile import ZipFile

from . import audit_native416_secondary_audio as sec
from . import report_final_media_history as history
from . import verify_slot_adb_display as device
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned
from .resolve_ac4903_exhaustive_authority import validate_renderer_authority

OUT = "native416_slot_abi_v328_20261213"
SPLIT = "89ACC81D02FF63697603FCE2E5F4281850C092FA833FD8CF3E636B44AB624E24"
GAME = "5A0AE3CE7F25B89A3B9A13D11BF36AAA1DE04FACEB612357FA04F42426F17EBF"
AMAIN = "58E3F7A9DBCE2E3D79D1A5A30F1DBFEEAC5BB4712BD4D8FF4E6328D2631DCA5D"
SPLIT_NAME = "split_config.arm64_v8a.apk"
COPY = "criManaPlayer_CopyFrameToBufferARGB32"
EASY = ("_ZN15CriMvEasyPlayer23CopyFrameToBufferARGB32EPhjjPK15CriMvYuvBuffers"
        "PK14CriMvFrameInfoPK19CriMvAlphaFrameInfoR8CriError")
SYMBOLS = {
    0x13697C: COPY, 0x14D0B4: "criManaPlayer_ConvertFrameInfoToMveasy", 0x136AD4: EASY,
    0x147A0C: "criMvPly_CopyFrameARGB8888Buffer", 0x147D50: "CFT_Ycc420plnToA256V",
}
# Addresses are VAs of this exact arm64 split, not a signature search on unknown modules.
SITES = {
    0x14D134: "sub w9, w9, #1", 0x14D144: "str w9, [x0, #0x60]",
    0x14D1BC: "ldr x9, [x8, #0x48]", 0x14D1C0: "str x9, [x1]",
    0x147A34: "mov x23, x6", 0x147A7C: "ldr x8, [x23]",
    0x147AA4: "ldr w9, [x19, #0x60]", 0x147AA8: "cmp w9, #1", 0x147AAC: "b.ne #0x147b90",
    0x147BF8: "str x8, [sp, #0x120]", 0x147C3C: "ldr x8, [sp, #0x120]",
    0x147C40: "cbz x8, #0x147d20", 0x147C44: "str x8, [sp, #0xd8]",
    0x147C4C: "add x0, sp, #0xd0", 0x147C54: "add x2, sp, #8", 0x147C64: "str xzr, [sp, #8]",
    0x147D50: "ldr x8, [x0, #8]", 0x147D60: "ldr x11, [x2]", 0x147D6C: "cbz x11, #0x147de4",
    0x147DEC: "add x12, x13, #3", 0x147E18: "mov x18, x8", 0x147E1C: "mov x0, x12",
    0x147E24: "ldrb w1, [x18], #1", 0x147E28: "sub w17, w17, #1",
    0x147E2C: "strb w1, [x0], #4", 0x147E30: "cbnz w17, #0x147e24",
}
CALLS = {0x1369E8: SYMBOLS[0x14D0B4], 0x136A0C: EASY, 0x136AE4: SYMBOLS[0x147A0C],
         0x147C38: "CFT_Ycc420plnToAbgr8888", 0x147C68: SYMBOLS[0x147D50]}


def installed():
    # No input, launch, attach or device-side artifact. Don't store the random Android install ID.
    pkg = device.PKG
    paths = device.adb("shell", "pm", "path", pkg).decode().splitlines()
    pattern = r"package:(/data/app/[\w~=+-]+/"+re.escape(pkg)+r"-[\w=+-]+/"+re.escape(SPLIT_NAME)+")"
    matches = [m[1] for p in paths if (m := re.fullmatch(pattern, p.strip()))]
    check(len(matches) == 1, "ambiguous Slot split")
    result = device.adb("shell", "sha256sum", matches[0]).decode().split()
    check(len(result) == 2 and result[1] == matches[0] and result[0].upper() == SPLIT, "installed split drift")
    return dict(serial=device.SERIAL, package=pkg, name=SPLIT_NAME, sha256=SPLIT, inputs_sent=0)


def inspect_binary(path, syms, calls, sites):
    from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN
    from elftools.elf.elffile import ELFFile

    with path.open("rb") as fh:
        elf = ELFFile(fh)
        check(elf["e_machine"] == "EM_AARCH64" and elf.little_endian, "wrong ELF")
        tab = elf.get_section_by_name(".dynsym")
        defs = {(s["st_value"], s.name) for s in tab.iter_symbols() if s["st_value"]}
        check(set(syms.items()) <= defs, "export mismatch")
        base = elf.get_section_by_name(".plt")["sh_addr"] + 32
        stubs = {base+16*i: tab.get_symbol(x["r_info_sym"]).name for i, x in
                 enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
        md = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)
        trace = []
        for va in sorted(set(calls) | set(sites)):
            off, = elf.address_offsets(va)
            fh.seek(off)
            ins, = md.disasm(fh.read(4), va)
            op = ins.mnemonic+" "+ins.op_str
            if va in calls:
                check(ins.mnemonic == "bl" and stubs[int(ins.op_str[1:], 0)] == calls[va], "wrong call")
                check(not syms or calls[va] in {s for _, s in defs}, "callee missing")
            else:
                check(op == sites[va], f"unverified conversion at {va:#x}")
            trace.append(dict(module=path.name, va=hex(va), bytes=ins.bytes.hex(), instruction=op,
                              callee=calls.get(va, "")))
        return trace


def local(root):
    pins = {}
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    identity = pinned(pins, binary.parents[1]/"SAMPLE_IDENTITY.json",
                      "3552260E053A5AD80D146515AE19CEC0E2EA238E803F5DC69A6F75330283B5F1")
    source = Path(identity["source_path"])
    amain, apk = source.with_name("libAMAIN.so"), source.parents[3]/SPLIT_NAME
    history.link(pins, apk, SPLIT)
    history.link(pins, source, GAME)
    with ZipFile(apk) as z:
        for path, digest in [(binary, GAME), (amain, AMAIN)]:
            member = "lib/arm64-v8a/"+path.name
            check(z.namelist().count(member) == 1 and sha(z.read(member)) ==
                  history.link(pins, path, digest), "library binding mismatch")
    trace = inspect_binary(binary, {}, {0x425D8C0: COPY}, {})
    trace.extend(inspect_binary(amain, SYMBOLS, CALLS, SITES))
    ida = pinned(pins, root/"ac4903_z2d_renderer_order_authority_v160r2_20260824/IDA_Z2D_RENDERER_ORDER.json",
                 "9E80D72C5DF49D13D6045BDD6DED5B0002ECAD9E6A617492090B1FF4F793F704")
    blend = validate_renderer_authority(ida, binary)["renderer_state_1"]
    check(blend["gl_blend_func_separate"] == [770, 771, 1, 771] and blend["equation"] == 32774,
          "wrong renderer")
    movie = pinned(pins, root/"ac0908_cri_movie_runtime_render_authority_v116_20260823"
                   /"CRI_MOVIELAYER_RUNTIME_RENDER_AUTHORITY.json",
                   "8586C0C68BF1B85F4BBFD68F9A5FEEEBC55B412E84A1996D0406A50F205A7696")
    contract = movie["reconstruction_contract"]
    check(contract["alpha_stream"] == contract["color_stream"] == "apply_vflip_exactly_once_before_alphamerge"
          and contract["horizontal_flip"] is False, "unexpected orientation")
    return {"SITES.csv": history.csv_bytes(trace), "INPUTS.json": history.json_bytes(pins),
            "CONTRACT.json": history.json_bytes(dict(planar_alpha="raw_y_byte_to_rgba_offset_3_null_lut",
                blend=blend, conversion=contract, game=GAME, decoder=AMAIN, apk=SPLIT,
                verified_sites=len(trace), runtime_scene_verified=False, gpu_bit_exact=False))}


def audit(root):
    record = installed()
    data = local(root)
    check(installed() == record, "split changed")
    data["SUMMARY.json"] = history.json_bytes(dict(installed=record, checks={k: sha(v) for k, v in data.items()},
        scope="Installed ABI and static planar alpha branch only; not a frame, draw order or audio observation."))
    return data


if __name__ == "__main__":
    sec.run_cli(__doc__, OUT, audit)
