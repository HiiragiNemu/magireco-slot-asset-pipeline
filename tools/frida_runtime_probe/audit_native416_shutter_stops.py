"""Follow the accepted shutter STOP path and test existing mixes. Never edit media.

A scheduled stop is not a measured hardware sample. Source projection identifies
presence in the exports, not acceptance by a specific native player instance.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import io
from pathlib import Path
import struct
import tempfile
from zipfile import ZipFile

import numpy as np

from .audit_ac0101_native416_evidence import check, load, rows
from .audit_native416_slot_collisions import binary_points, read_tables, validate_leaf
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json
from .measure_native416_overlap_audio import SCREEN_SHA, control_rows, verify_mask_dispatch

INPUTS = {
    "screen": ("native416_slot_screen_v273_20261212/SLOT_SCREEN.json", SCREEN_SHA),
    "overlap": ("native416_overlap_audit_v275_20261212/OVERLAP_AUDIT.json",
                "F3D09BCBA8E782F6C51FB202976B113241229FDA085B6AF6E3FFE2515F432522"),
    "review": ("manual_review_native416_authoritative_longforms/releases/"
               "authority_v16_34families_20261212/HUMAN_REVIEW_INDEX.json",
               "26CE355504E320968829CDD8FA4DAD21EE39418FEDF58E3D12B9E93F94686475"),
}
SE = {464: (419, 1005), 465: (418, 1004), 466: (422, 1008), 467: (424, 1010)}
GAME = {
    0x4288CD4: "ldr w8, [x1, #0x28]", 0x4288CD8: "mov w0, #1",
    0x4288CDC: "cmp w8, #1", 0x4288CE0: "b.hi #0x4288d0c",
    0x4288A80: "ldr q0, [x22, #0x50]", 0x4288A84: "stur q0, [x20, #0x48]",
    0x428BD40: "@isSequenceReq", 0x428BD44: "mov w26, w0", 0x428BE64: "and w8, w26, #1",
    0x428BE6C: "str w8, [sp, #0x4c]", 0x428D10C: "ldur q1, [x10, #0x48]",
    0x428D118: "stp q1, q0, [x24, #0x90]", 0x428D12C: "ldr w8, [sp, #0x4c]",
    0x428D130: "strb w8, [sp, #0x2e9]", 0x428D13C: "add x2, sp, #0x210", 0x428D144: "@setReqOrder",
    0x427EE98: "ldrh w22, [sp, #0xf0]", 0x427EEA4: "str w22, [sp, #0xf0]",
    0x4282A68: "ldr w25, [x2, #0x50]", 0x4282A6C: "sub w8, w25, #1",
    0x4282A78: "adrp x9, #0x1452000", 0x4282A7C: "add x9, x9, #0x316",
    0x4282A84: "adr x10, #0x4282aa0", 0x4282A88: "ldrh w11, [x9, x8, lsl #1]",
    0x4282A8C: "add x10, x10, x11, lsl #2", 0x4282A9C: "br x10",
    0x4282DFC: "ldrb w8, [x19, #0xd9]", 0x4282E00: "cbz w8, #0x4283028",
    0x4282E04: "ldr w1, [x19, #0x28]", 0x4282E08: "sub w8, w1, #0x813",
    0x4282E0C: "cmp w8, #4", 0x4282E10: "b.hi #0x4282e1c",
    0x4282E1C: "ldr w2, [x19, #0x94]", 0x4282E24: "@seqStop",
    0x4283900: "cmn w2, #1", 0x4283908: "b.eq #0x4283924",
    0x4283948: "mov w1, wzr", 0x428394C: "mov w2, #1", 0x4283950: "@sndStop",
    0x42823F4: "mov w8, #0x42a4", 0x42823FC: "add w9, w21, #1", 0x4282400: "str w9, [x20, x8]",
    0x4282654: "ldr w0, [x23, #0x2a4]", 0x4282658: "@SndStop", 0x4254694: "@SoundMng_stop",
    0x425EDCC: "@SoundMng4stopEi", 0x425F9E0: "sub w8, w0, #0x2f2",
    0x425F9E8: "mov w10, #0x4221", 0x425F9F0: "cmp w8, #0xe",
    0x425F9F8: "ccmp w8, #0, #4, ls", 0x425F9FC: "b.eq #0x425fa34",
    0x425FA44: "@CSndMng7SndStop", 0x4282AFC: "@sndStop", 0x4282B38: "@sndOpen",
}
RUNTIME = {
    0x1282BC: "@CSLMng7SndStop", 0x1303B8: "mov w9, #0x38", 0x1303BC: "umaddl x19, w1, w9, x8",
    0x1303C0: "ldr x0, [x19]", 0x1303C4: "cbz x0, #0x1303d4", 0x1303CC: "ldr x8, [x8, #0x28]",
    0x1303D0: "blr x8", 0x1303D4: "stp xzr, xzr, [x19, #0x20]",
    0x131A10: "@CSLHandler5Clear", 0x134E94: "@CSLHandler5Clear",
    0x12EFA4: "@CSLAndroidSimpleBufferQueue5Clear", 0x12EFAC: "mov w1, #1",
    0x12EFB8: "@CSLPlay12SetPlayState", 0x12FB6C: "ldr x8, [x8, #8]",
    0x12FB70: "blr x8", 0x12FB94: "@CreateSndCls",
}


def instructions(name, raw, expected, points):
    import capstone
    from elftools.elf.elffile import ELFFile

    check(binary_points(name, raw)["sha256"] == expected, "different binary")
    elf = ELFFile(io.BytesIO(raw))
    dyn = elf.get_section_by_name(".dynsym")
    plt = elf.get_section_by_name(".plt")["sh_addr"]
    labels = {plt+32+16*i: dyn.get_symbol(rec["r_info_sym"]).name
              for i, rec in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    arm = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    seen = {}
    for pc, want in points.items():
        off = next(elf.address_offsets(pc))
        op, = arm.disasm(raw[off:off+4], pc)
        text = f"{op.mnemonic} {op.op_str}"
        if want.startswith("@"):
            check(op.mnemonic in ("b", "bl"), "call site changed")
            label = labels[int(op.op_str[1:], 0)]
            check(want[1:] in label, "target changed")
            text += " "+label
        else:
            check(text == want, f"instruction drift {pc:x}")
        seen[hex(pc)] = text
    if name == "libGameProc.so":
        idx = next(elf.address_offsets(0x1452316))
        case = 0x4282AA0 + 4*struct.unpack_from("<17H", raw, idx)[1]
        check(case == 0x4282DFC, "command 2 no longer maps to seqStop")
        seen["command_2"] = hex(case)
    else:
        entries = {0x234C50: ("_ZN9CSLNormal7SndStopEv", 0x1319D4),
                   0x234E80: ("_ZN9CSLStream7SndStopEv", 0x134E54)}
        for rec in elf.get_section_by_name(".rela.dyn").iter_relocations():
            address = rec["r_offset"]
            if address in entries:
                sym = dyn.get_symbol(rec["r_info_sym"])
                check(rec["r_info_type"] == 257 and (sym.name, sym["st_value"]) == entries.pop(address),
                      "virtual stop target drift")
                seen[hex(address)] = sym.name
        check(not entries, "missing virtual stop evidence")
    return dict(sha256=expected, observations=seen)


def schedule(requests, slots):
    commands = control_rows(requests)
    for seq, (leaf, sound) in SE.items():
        check(len(requests[seq]) > 1, "not a sequence")
        check(validate_leaf(requests, slots, seq, 438, 0, 1035) == 3
              and validate_leaf(requests, slots, seq, 439, 719, 1036) == 3
              and validate_leaf(requests, slots, seq, leaf, 710, sound) == 4, "channel drift")
        for w in requests[seq]:
            if (w[2] & 0xffff) != 2:
                continue
            mask = bool(w[2] & 0x40000000)
            if (mask and w[0] & 4) or (not mask and w[0] == 2):
                check(seq == 464 and mask and w[0] == 0x39c and w[3] == 700
                      and w[20] == seq and w[21] == 0xffffffff, "non-wildcard or unaccounted stop")
    return commands


def timing(seq, first, second):
    check(seq in SE and first >= 0 and second-first == 719*48, "wrong shutter interval")
    return dict(basis="MASK_STOP_IF_ACCEPTED" if seq == 464 else "REPLACEMENT_IF_OPENED",
                nominal_boundary_sample=first+(700 if seq == 464 else 719)*48,
                nominal_reopen_sample=second, first_sample=first)


def isolate(arrays):
    """Residualize both the target source and mix against the same nuisance stems."""
    m = np.stack(arrays, axis=-1).reshape(-1, len(arrays)).astype(np.float64)
    check(np.isfinite(m).all() and len(m) > 0, "missing or invalid mix")
    g = m.T @ m
    keep, noise = m[:, [0, -1]], m[:, 1:-1]
    residual = keep - noise @ (np.linalg.pinv(g[1:-1, 1:-1]) @ g[1:-1, [0, -1]])
    xx, xy = (residual.T @ residual)[0]
    yy = residual[:, 1] @ residual[:, 1]
    check(xx > 1e-10, "indistinguishable reference")
    return dict(cosine=round(float(xy/np.sqrt(xx*yy)), 6) if yy > 1e-10 else 0.,
                gain=round(float(xy/xx), 6))


def measure(refs, mix, seq, parallel):
    def delayed(sid, ms):
        lag = ms*48
        data = refs[sid][:len(mix)-lag]
        check(len(data)+lag == len(mix), "short source")
        return np.pad(data, ((lag, 0), (0, 0)))
    stems = [refs[1035], delayed(SE[seq][1], 710), delayed(1036, 719)]
    if parallel:
        stems.append(delayed(3125, 0))
    check(len(mix) == len(stems[0]) == 70236, "bad reference length")
    measurements = {}
    for a, b in ((620, 700), (700, 710), (710, 719), (719, 810), (719, 1200)):
        measurements[f"{a}_{b}"] = isolate([s[a*48:b*48] for s in [*stems, mix]])
    baseline = measurements["620_700"]
    tail = measurements["719_1200"]
    measurements["post_open_tail_supported"] = bool(
        baseline["cosine"] > .8 and baseline["gain"] > .1 and tail["cosine"] > .3
        and .7*baseline["gain"] < tail["gain"] < 1.3*baseline["gain"])
    return measurements


def build(root):
    paths = {k: dict(path=str(root/name), sha256=d) for k, (name, d) in INPUTS.items()}
    screen, overlap, index = (load(verified(paths[k])) for k in ("screen", "overlap", "review"))
    check(overlap["screen_sha256"] == SCREEN_SHA, "wrong overlap input")

    def get(name):
        p, = [Path(i) for i in screen["inputs"] if Path(i).name == name]
        check(file_sha256(p) == screen["inputs"][str(p)], "changed screen input")
        return p

    static = screen["static"]
    binary = Path(static["game_path"])
    with ZipFile(static["apk"]) as apk:
        runtime = apk.read("lib/arm64-v8a/libAMAIN.so")
    proof = dict(mask=verify_mask_dispatch(binary),
                 game=instructions("libGameProc.so", binary.read_bytes(), static["game"]["sha256"], GAME),
                 runtime=instructions("libAMAIN.so", runtime, static["runtime"]["sha256"], RUNTIME))
    slots, requests, _ = read_tables(Path(screen["asset_apk"]), get("sound_request_struct_reqdata.csv"))
    commands = schedule(requests, slots)
    components = rows(get("EVENT_COMPONENTS.csv"))
    parallel = {r["event"] for r in components if r["event"].startswith("ac4901_")
                and r["sound_id"] == "3125" and r["start_ms"] == "0"}
    check(len(parallel) == 6, "3125 coverage changed")
    oggs = load(get("OGG_SOURCES.json"))
    refs, assets = {}, {}
    for sid in (1035, 1036, 1004, 1005, 1008, 1010, 3125):
        row, = [v for k, v in oggs.items() if k.startswith(f"snd_{sid:05d}_")]
        refs[sid] = audio(verified(row))
        assets[str(sid)] = row
    pairs = {(p["family"], p["first"]["event"], p["first"]["start"]): p for p in screen["v12"]["pairs"]
             if p["first"]["sound_id"] == 1035 and p["second"]["sound_id"] == 1036}
    windows = [w for w in overlap["windows"] if w["sound_ids"] == [1035, 1036]]
    check(len(pairs) == len(windows) == 29 and Counter(w["sequence"] for w in windows)
          == {464: 23, 465: 2, 466: 2, 467: 2}, "coverage drift")
    results = []
    for family in sorted({w["family"] for w in windows}):
        row, = [r for r in index if r["family"] == family and r["primary_review"]]
        check(row["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and row["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "unexpected promotion")
        track = audio(verified(dict(path=row["review_file"], sha256=row["sha256"])))
        for w in windows:
            if w["family"] != family:
                continue
            start, event, seq = w["slot_start_sample"], w["event"], w["sequence"]
            p = pairs.pop((family, event, start))
            check(w["slot"] == p["slot"] == 3 and w["measurement_adjustment"] == [0, 0]
                  and p["second"]["start"] == w["second_start_sample"]
                  and p["first"]["source"]["sha256"] == assets["1035"]["sha256"]
                  and p["second"]["source"]["sha256"] == assets["1036"]["sha256"], "pair binding drift")
            point = timing(seq, start, w["second_start_sample"])
            fits = measure(refs, track[start:start+len(refs[1035])], seq, event in parallel)
            results.append(dict(family=family, event=event, sequence=seq, **point, parallel_3125=event in parallel,
                                sec=round(point["nominal_boundary_sample"]/48000, 6), sha256=row["sha256"],
                                post_open_tail_supported=fits.pop("post_open_tail_supported"), fit=fits))
        del track
    check(not pairs and sum(i["parallel_3125"] for i in results) == 6, "unmapped current pair")
    return dict(schema="native416_conditional_shutter_stop_v1", inputs=paths, proof=proof, assets=assets,
                mask_commands=commands, windows=results, supported=sum(i["post_open_tail_supported"] for i in results),
                render_permission=False, exact_device_stop_samples=None, scope="29 identified pairs only; "
                "conditional native stop or replacement, not device timing. Residuals are diagnostic. "
                "Do not trim other simultaneous stems, shift the whole mix, or treat as owner approval.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print("SHUTTER_AUDIT", len(report["windows"]), "after-open supported", report["supported"],
          "by basis", dict(Counter(x["basis"] for x in report["windows"])))
    if args.out:
        check(not args.out.exists(), "preserve immutable report")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".shutter-proof-") as temp:
            path = Path(temp)
            write_json(path/"STOP_AUDIT.json", report)
            check(load(path/"STOP_AUDIT.json") == report, "JSON drift")
            focused = [{k: v for k, v in w.items() if k != "fit"} for w in report["windows"]]
            with (path/"FOCUS.csv").open("w", encoding="utf-8-sig", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(focused[0]))
                writer.writeheader()
                writer.writerows(focused)
            check(len(rows(path/"FOCUS.csv")) == 29, "CSV coverage")
            sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
            (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
            print(sums)
            path.rename(args.out)


if __name__ == "__main__":
    main()
