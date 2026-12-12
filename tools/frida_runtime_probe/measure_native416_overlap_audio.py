"""Measure the 73 v13 same-slot overlaps, and expand the 23 route-PCM chapters.

Source projection is diagnostic. Neither a positive nor a negative fit decides
which requests the game would have accepted or the exact stop sample.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np

from .audit_ac0101_native416_evidence import check, load, rows
from .audit_native416_slot_collisions import binary_points, read_tables, same_slot, validate_leaf
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

SCREEN_SHA = "D0396AB654379CBBE47FDB9FE94D48894D81998F9C8A90B4BDE510AEB6C47E20"
INDEX_SHA = "329FB50B42AF550D4256EE34A64E5D5A473D213F6A591DF10C0FC2F2105EFD94"
SILENCE_SCREEN = 1e-4


def limiter_lag(compensated):
    impulse = np.zeros((6000, 2), dtype="<f4")
    impulse[1700] = .5
    opts = "alimiter=limit=0.95"+(":latency=1" if compensated else "")
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", "48000",
                                  "-ac", "2", "-i", "pipe:0", "-af", opts, "-f", "f32le", "-"],
                                  input=impulse.tobytes())
    track = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
    check(track.shape == impulse.shape and float(track.max()) > .4, "limiter impulse missing")
    return int(np.argmax(track[:, 0]))-1700


def match_position(x, track, start, radius=1024):
    """Find a source in its existing mix, never infer a native game time."""
    lo = max(0, start-radius)
    a = x[:150000, 0].astype(np.float64)
    b = track[lo:start+len(a)+radius, 0].astype(np.float64)
    check(len(b) >= len(a) > 0, "short source alignment window")
    if not np.any(a):
        return None
    n = 1 << (len(b)+len(a)-2).bit_length()
    cc = np.fft.irfft(np.fft.rfft(b, n)*np.fft.rfft(a[::-1], n), n)[len(a)-1:len(b)]
    sums = np.cumsum(np.r_[0, b*b])
    energy = np.maximum(0, sums[len(a):]-sums[:-len(a)])
    # A quiet tail can have zero prefix-sum energy and nonzero FFT roundoff.
    # Do not let such a window outrank the real signal (or score above one).
    valid = energy > max(1e-12, 1e-12*float(sums[-1]))
    if not valid.any():
        return None
    cosine = np.full_like(cc, -np.inf)
    cosine[valid] = cc[valid]/(np.linalg.norm(a)*np.sqrt(energy[valid])+1e-12)
    i = int(cosine.argmax())
    exact = b[i:i+len(a)]
    score = float(a @ exact)/(np.linalg.norm(a)*np.linalg.norm(exact)+1e-12)
    return dict(lag=i+lo-start, cosine=round(float(np.clip(score, -1., 1.)), 6))


def projection(x, y, z):
    """Two-regressor fit to stereo samples. Normalized partial correlations
    remove the contribution shared with the other source (including leakage).
    """
    check(x.shape == y.shape == z.shape and len(x) > 0, "missing common samples")
    m = np.stack([a.reshape(-1) for a in (x, y, z)]).astype(np.float64)
    check(np.isfinite(m).all(), "invalid waveform")
    peaks = np.max(abs(m), axis=1).tolist()
    result = dict(samples=len(x), source_peaks=peaks[:2], track_peak=peaks[2])
    if not min(peaks[:2]):
        return dict(**result, status="zero_source_in_overlap")
    if min(peaks[:2]) < SILENCE_SCREEN:
        return dict(**result, status="source_below_minus_80dbfs_peak")
    g = m @ m.T
    if np.linalg.det(g[:2, :2]) <= 1e-7*g[0, 0]*g[1, 1]:
        return dict(**result, status="indistinguishable")
    gain = np.linalg.solve(g[:2, :2], g[:2, 2])
    partial = []
    for i, j in ((0, 1), (1, 0)):
        a = g[i, i] - g[i, j]**2 / g[j, j]
        b = g[2, 2] - g[2, j]**2 / g[j, j]
        c = g[i, 2] - g[i, j]*g[j, 2] / g[j, j]
        partial.append(float(c/np.sqrt(a*b)) if a*b > 1e-14 else 0.)
    status = ("both_sources_supported" if min(partial) >= .15 and min(gain) >= .02 and len(x) >= 480
              else "weak_or_ambiguous_fit")
    return dict(**result, status=status, gain=gain.tolist(), partial_cosine=partial)


def route_sources(screen, components, sources, slots, requests):
    """Rejoin audio only along a bound chapter -> route segment -> event chain."""
    expanded, records, captures = [], [], {}
    for part in screen["v12"]["opaque_route_windows"]:
        path = verified(part["source"])
        name = part["event"]
        ref = None
        if name in {"ac0908_001", "ac0908_016", "ac0911_007"}:
            cue, = [c for c in components if c["event"] == name]
            cues = [dict(request_id=cue["request"], path=sources[cue["ogg_name"]]["path"],
                         code_name=cue["sound_id"], start_ms=cue["start_ms"], duration_ms=cue["duration_ms"])]
            origin = "single_parent_table_leaf"
            start = 0
        else:
            if part["family"] == "ac0908":
                match = re.fullmatch(r"ac0908 路线(5[2-7]) .+__none\.mp4", path.name)
                check(match is not None, "wrong food route")
                route = (path.parent.parent/f"route_{match[1]}"/"ac0908_full_no_bgm_editions_v1"
                         /"manifests/family_editions_manifest.json")
                manifest = load(route)
                check(manifest["artifacts"]["video_none"]["sha256"] == part["source"]["sha256"],
                      "unbound v27 route")
                ref, = (m for m in manifest["source_snapshots"] if m["path"].endswith(name+".json")
                        and "production manifest" in m["label"])
                origin = "v27_legacy_placement_not_new_timing_authority"
            else:
                route = path.parent.parent/"ROUTE_MANIFEST.json"
                manifest = load(route)
                check(manifest["media"]["none"]["sha256"] == part["source"]["sha256"]
                      and manifest["audio_profile"] == "strict_no_bgm", "unbound v75 route")
                ref = manifest["event_manifest_bindings"][name]
                verified(manifest["timing_authority_summary"])
                origin = "v75_manifest"
            captures[str(route)] = file_sha256(route)
            span, = (line for line in manifest["timeline"] if line["event"] == name)
            start = span["start_sample"]
            check(span["end_sample"]-start == part["samples"], f"cut length: {name}")
            cues = load(verified(ref))["audio"]
        records.append(dict(event=name, basis=origin, file=part["source"], event_binding=ref,
                            source_start=start, samples=part["samples"], start=part["start"]))
        for c in cues:
            sid = int(re.match(r"^(\d+)", c["code_name"])[1])
            source = Path(c["path"])
            rid, ms = int(c["request_id"]), int(c["start_ms"])
            check(source.name.startswith(f"snd_{sid:05d}_"), "wrong source")
            validate_leaf(requests, slots, rid, rid, 0, sid)
            expanded.append(dict(event=name, request=rid, sound_id=sid, slot=slots[sid][2],
                                 start=part["start"]+ms*48, samples=int(c["duration_ms"])*48,
                                 source=dict(path=str(source), sha256=file_sha256(source))))
    binary = Path(screen["static"]["game_path"])
    check(file_sha256(binary) == screen["static"]["game"]["sha256"], "slot input changed")
    _, buses = read_sound_divide_values(binary, {q["sound_id"] for q in expanded})
    for cue in expanded:
        cue["bus"] = VOLUME_BUS[buses[cue["sound_id"]]]
    retained = [q for q in expanded if q["bus"] != "BGM"]
    # These are mandatory exclusions by bus, not proof the old render excluded them.
    excluded = [q for q in expanded if q["bus"] == "BGM"]
    check({(i["event"], i["sound_id"]) for i in excluded} ==
          {("ac0911_009", 551), ("ac0911_010", 552), ("ac0911_011", 553)}, "BGM scope drift")
    check(len(records) == 23 and len({c["event"] for c in records}) == 23, "missing route")
    overlaps = []
    for name in {c["event"] for c in records}:
        for slot, a, b in same_slot([q for q in retained if q["event"] == name], slots):
            overlaps.append(dict(event=name, slot=slot, first=a["sound_id"], second=b["sound_id"]))
    return dict(manifests=captures, windows=records, retained=retained, must_exclude=excluded,
                same_slot=sorted(overlaps, key=lambda a: a["event"]))


def control_rows(requests):
    result = {}
    for parent in (464, 465, 466, 467):
        commands = requests[parent]
        check([(w[0], w[3], w[20]) for w in commands if w[2] == 1 and w[0] == 2] ==
              [(2, 0, 438), (2, 719, 439)], "different shutter commands")
        stops = [w for w in commands if w[2] == 0x40000002 and w[0] & (1 << 2)]
        result[str(parent)] = [dict(stop_ms=w[3], mask=hex(w[0])) for w in stops]
    check(result == {"464": [{"stop_ms": 700, "mask": "0x39c"}], "465": [], "466": [], "467": []},
          "channel-2 stop coverage changed")
    return result


def verify_mask_dispatch(binary):
    from elftools.elf.elffile import ELFFile
    import io
    import capstone

    raw = binary.read_bytes()
    binary_points("libGameProc.so", raw)
    elf = ELFFile(io.BytesIO(raw))
    dyn = elf.get_section_by_name(".dynsym")
    plt = elf.get_section_by_name(".plt")["sh_addr"]
    names = {plt+32+16*i: dyn.get_symbol(r["r_info_sym"]).name
             for i, r in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    arm = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    checks = {0x427D1F8: "tbnz w25, #0x1e, #0x427d284", 0x427D2A8: "b #0x44944c0",
              0x428FA68: "mov w25, #1", 0x428FA74: "str w24, [x28], #4",
              0x428FA7C: "add w24, w24, #1", 0x428FA80: "lsl x25, x25, #1",
              0x428FA84: "cmp w24, #0x40", 0x428FA8C: "tst x25, x20"}
    for pc, expected in checks.items():
        offset = next(elf.address_offsets(pc))
        opcode, = arm.disasm(raw[offset:offset+4], pc)
        check(expected == f"{opcode.mnemonic} {opcode.op_str}", "mask instruction changed")
    name = names[0x44944C0]
    check("getReqChannelByBit" in name and dyn.get_symbol_by_name(name)[0]["st_value"] == 0x428F9BC,
          "wrong mask dispatcher")
    return {hex(k): v for k, v in checks.items()}


def build(root):
    path = root/"native416_slot_screen_v273_20261212/SLOT_SCREEN.json"
    index = (root/"manual_review_native416_authoritative_longforms/releases/"
             "authority_v13_33families_20261212/HUMAN_REVIEW_INDEX.json")
    check(file_sha256(path) == SCREEN_SHA and file_sha256(index) == INDEX_SHA, "wrong screen or index")
    screen, media = load(path), load(index)
    inputs = screen["inputs"]

    def input_file(name):
        p, = [Path(i) for i in inputs if Path(i).name == name]
        check(file_sha256(p) == inputs[str(p)], "screen input changed")
        return p

    components = rows(input_file("EVENT_COMPONENTS.csv"))
    slots, requests, _ = read_tables(Path(screen["asset_apk"]), input_file("sound_request_struct_reqdata.csv"))
    routes = route_sources(screen, components, load(input_file("OGG_SOURCES.json")), slots, requests)
    controls = control_rows(requests)
    mask_proof = verify_mask_dispatch(Path(screen["static"]["game_path"]))
    limiter = dict(before=limiter_lag(False), compensated=limiter_lag(True))
    check(limiter == {"before": 239, "compensated": 0}, "host limiter timing differs")
    report = []
    edited = defaultdict(list)
    for pair in screen["v12"]["pairs"]:
        if pair["disposition"] != "removed_in_v272":
            edited[pair["family"]].append(pair)

    @lru_cache(maxsize=24)
    def decode(path):
        return audio(path)

    for family, pairs in edited.items():
        candidate, = [m for m in media if m["family"] == family and m["primary_review"]]
        track = audio(verified(dict(path=candidate["review_file"], sha256=candidate["sha256"])))
        for cue in routes["retained"] + routes["must_exclude"]:
            if cue["event"].split("_")[0] == family:
                wave = decode(verified(cue["source"]))
                length = next(w["samples"] for w in routes["windows"] if w["event"] == cue["event"])
                room = len(track)-cue["start"]
                cue["track_alignment"] = match_position(wave[:min(length, room)], track, cue["start"])
        for pair in pairs:
            a, b = pair["first"], pair["second"]
            first, second = (decode(verified(q["source"])) for q in (a, b))
            fit = [match_position(x, track, r["start"]) for x, r in ((first, a), (second, b))]
            # Only compensate for an independently reproduced historical filter
            # or ac6007's recorded millisecond serialization, not arbitrary lags.
            if family in {"ac7205", "ac1103", "ac1102", "ac1104", "ac1101", "ac7210", "ac7105"}:
                delta = [limiter["before"]]*2
            elif family == "ac6007" and a["event"] == "ac6007_009":
                delta = [433*48-13*1600, 0]
            else:
                delta = [0, 0]
            check(all(not x or x["cosine"] < .2 or x["lag"] == d for x, d in zip(fit, delta)),
                  f"inconsistent source offset: {family} {a['event']} {fit}")
            pos = b["start"]+delta[1]
            offset = pos - (a["start"]+delta[0])
            length = min(len(first)-offset, len(second), a["samples"]-offset, b["samples"])
            check(length > 0 and a["event"] == b["event"] and offset >= 0, "invalid overlap")
            result = projection(first[offset:offset+length], second[:length], track[pos:pos+length])
            seq = None
            if (a["sound_id"], b["sound_id"]) == (1035, 1036):
                if family in {"ac0908", "ac0911"}:
                    check(a["request"] == b["request"], "unknown shutter pair")
                    seq = a["request"]
                else:
                    parents = {int(r["parent_request"]) for r in components if r["event"] == a["event"]
                               and r["request"] in ("438", "439")}
                    seq, = parents
                check(offset == 719*48 and str(seq) in controls, "wrong shutter interval")
            report.append(dict(family=family, event=a["event"], slot=pair["slot"],
                               alignment=fit, measurement_adjustment=delta,
                               sound_ids=[a["sound_id"], b["sound_id"]], slot_start_sample=a["start"],
                               second_start_sample=pos, second_start_sec=round(pos/48000, 6), sequence=seq,
                               explicit_stop_before_open=bool(controls.get(str(seq))),
                               sha256=candidate["sha256"], **result))
        del track
    check(len(report) == screen["v13_remaining_pairs"], "missing collisions")
    return dict(schema="native416_overlap_projection_v1", screen_sha256=SCREEN_SHA, index_sha256=INDEX_SHA,
                render_permission=False, routes=routes, sequence_channel2_mask_stops=controls, windows=report,
                mask_dispatch=mask_proof, limiter_impulse_lag_samples=limiter,
                classes=dict(Counter(row["status"] for row in report)),
                scope="Source fit at manifest offsets, not native playback, priority, acceptance or timing proof")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = build(args.root)
    routes = result["routes"]
    print("AUDIT", result["classes"], "route cues", len(routes["retained"]), "must exclude",
          [(q["sound_id"], q["track_alignment"]) for q in routes["must_exclude"]],
          "route nominal overlaps", routes["same_slot"])
    if args.out:
        name = "OVERLAP_AUDIT.json"
        if args.out.exists():
            check(load(args.out/name) == result, "saved measurement drift")
        else:
            with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".overlap-") as temp:
                stage = Path(temp)
                write_json(stage/name, result)
                check(load(stage/name) == result, "projection reopen mismatch")
                with (stage/"FOCUS.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(result["windows"][0]))
                    writer.writeheader()
                    writer.writerows(result["windows"])
                check(len(rows(stage/"FOCUS.csv")) == 73, "short focus list")
                sums = "".join(f"{file_sha256(x)}  {x.name}\n" for x in sorted(stage.iterdir()))
                (stage/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
                stage.rename(args.out)
        for line in (args.out/"SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
            digest, file = line.split("  ")
            check(file in {name, "FOCUS.csv"} and digest == file_sha256(args.out/file), "bad saved digest")
        print(name, file_sha256(args.out/name))


if __name__ == "__main__":
    main()
