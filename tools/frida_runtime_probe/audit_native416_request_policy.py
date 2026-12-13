"""Distinguish two scene-request policies for retained effect playback; no live observation."""
import argparse
from io import BytesIO
from pathlib import Path

from elftools.elf.elffile import ELFFile

from . import audit_native416_resume_gates as gates
from .audit_final_media_history import check, sha

geo, history = gates.geo, gates.history
OUT = "native416_request_policy_v364_20261213"
V362 = "890EA6CEF384AFAFB85D0EB2736FAC5A4B8034A49A194B62E1DF32608ACE8854"
DEVICE = [0x43B4938] + [0x43B49B4 + i*0x60 for i in range(9)]
# Exact function entries, not greps over a decompiler's reconstructed variable names.
FUNCTIONS = {
    0x43CCD5C: "fnGetEventCode", 0x43CCE10: "fnGetActiveTrg", 0x43CCF58: "fnGetActiveEventCode",
    0x43B3888: "DirectionControllerBase3PreEv",
    0x43B6688: "ChangeAnimationData", 0x43B4E9C: "PlayAnimationEv",
    0x43C21CC: "Macro_EVENT_PLAY", 0x43B48FC: "DevicePlayEventEv",
    0x438B280: "C_AnmBase10fnReqScene", 0x438B61C: "C_AnmBase14fnReqSceneOnly",
    0x437DA50: "C_PlayMan8fnRegist", 0x4386134: "fnPlayManProc",
    0x437FDEC: "C_Scene10fnReqScene", 0x42C428C: "Player8SetScene",
    0x42C87D8: "Playlist5ClearEi", 0x42C8218: "Playlist5Alloc",
    0x42C8424: "Playlist6AddCut", 0x42C84D0: "Playlist8AddBlank",
    0x437F858: "C_Scene11fnProcScene", 0x437FB50: "C_Scene10fnProcSeek",
    0x42C49A4: "Player4PlayEv", 0x429C9A0: "Layer4PlayEi",
    0x42C91FC: "Playlist7SetTime", 0x42C907C: "Playlist11AdvanceTime",
    0x42C2CBC: "Player4CalcEv", 0x429BFFC: "Layer4CalcEv",
    0x42C8D08: "Playlist4Calc", 0x42C8B80: "Playlist8ExecFree",
}


def binding(binary):
    """Save complete decoded functions; pin critical data flow and resolve branch destinations."""
    from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN

    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "different libGameProc")
    elf = ELFFile(BytesIO(raw))
    symbols = elf.get_section_by_name(".dynsym")
    selected = {s["st_value"]: s for s in symbols.iter_symbols() if s["st_value"] in FUNCTIONS
                and FUNCTIONS[s["st_value"]] in s.name}
    check(selected.keys() == FUNCTIONS.keys(), "function binding")
    dis = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)
    decoded = []
    for va, name in FUNCTIONS.items():
        size = selected[va]["st_size"]
        start = next(elf.address_offsets(va, size))
        body = list(dis.disasm(raw[start:start+size], va))
        check(body and len(body)*4 == size, "partial function: "+name)
        decoded.extend(dict(function=name, pc=hex(i.address), word=i.bytes.hex(),
                            mnemonic=i.mnemonic, operands=i.op_str) for i in body)
    words = {
        0x43CCDAC: ("w8, [x8, x9, lsl #1]", "16-bit event index"),
        0x43CCDB0: ("w9, #0x18", "EventInfo stride"),
        0x43CCE88: ("x8, #0x43ccf3c", "nonempty trigger"),
        0x43CCF08: ("x25, x25, #1", "try lower trigger"),
        0x43CCF0C: ("x8, #0x43ccecc", "continue only while empty"),
        0x43CCF38: ("w21, wzr", "no predecessor resolves to slot zero"),
        0x43CCFE4: ("x0, [x9, x8]", "active event code"),
        0x43B685C: ("x26, x19, #0xe10", "selector array base"),
        0x43B6858: ("w9, #0x288", "slot stride"),
        0x43B6870: ("x27, x21, #0x280", "code inside active slot"),
        0x43B688C: ("x0, [x27]", "active code"),
        0x43B69EC: ("x0, [x8, #0x280]", "other slot code"),
        0x43B5074: ("w9, #0x1090", "same code offset"),
        0x43B50BC: ("x24, x24, #0x288", "scan backwards"),
        0x43B50D4: ("x21, #0x43b50b8", "zero code skipped, not itself an AddBlank"),
        0x43B50EC: ("#0x43b4ec4", "skip unchanged selector"),
        0x43B50F4: ("x1, x21", "selected code"),
        0x43B50F8: ("w2, wzr", "animation request retains previous record"),
        0x43B4FFC: ("w2, wzr", "earlier scene-only request also retains"),
        0x43C22DC: ("x9, [x8, #0xd18]", "separate device event slot"),
        0x43C22E0: ("w10, [x8, #0xd20]", "pending state"),
        **{a: ("w2, #1", "device slot %d clears previous" % i) for i, a in enumerate(DEVICE)},
        0x438B2BC: ("w22, w2", "save flag"), 0x438B2E4: ("w2, w22", "forward if accepted"),
        0x438B658: ("w22, w2", "save scene-only"), 0x438B680: ("w2, w22", "forward scene-only"),
        0x437DA90: ("w25, w2", "save for registration"),
        0x437DBC4: ("w25, [sp, #0x30]", "queued byte at record+8"),
        0x437DBFC: ("w8, [x20, #8]", "in-capacity queue append"),
        0x43861C4: ("w21, [x26, #8]", "read pending byte"),
        0x4386240: ("w2, w21", "successful retry"),
        0x437FE40: ("w2, #0xff", "test request byte"),
        0x437FE4C: ("w19, ne", "convert to clear boolean"),
        0x437FF90: ("d0, #0000000000000000", "zero leading delay"),
        0x437FF98: ("w2, w19", "forward flag"),
        0x42C42B0: ("w21, w2", "save clear argument"),
        0x42C4378: ("w8, #0x26", "priority layer"),
        0x42C43B0: ("w0, #0x42c4340", "matched hash"),
        0x42C4340: ("x0, x26, #0x120", "playlist on layer"),
        0x42C4344: ("w1, w21", "pass clear mode"),
        0x42C4500: ("#0x42c4518", "no lead blank under one frame"),
        0x42C4518: ("w1, [x23, #8]", "cut instance offset"),
        0x42C4520: ("#0x42c4464", "unmatched layer yields blank"),
        0x42C4528: ("#0x42c4534", "offset below one skips blank"),
        0x42C87D8: ("w1, #0x42c87e0", "zero bypasses only reset of previous"),
        0x42C87DC: ("xzr, [x0, #0x20]", "discard previous"),
        0x42C87E4: ("x9, [x8, #8]!", "head and base for final clear"),
        0x42C87EC: ("x10, x0, #0x30", "pending free list"),
        0x42C8810: ("x9, [x13]", "link retired item"),
        0x42C88A8: ("xzr, xzr, [x8, #8]", "clear active and last update"),
        0x42C88AC: ("xzr, [x8]", "clear head"),
        0x42C8234: ("x20, [x0, #0x128]", "pool head not pending list"),
        0x42C82DC: ("w8, [x20, #0x10]", "item serial"),
        0x42C82E0: ("w9, [x21]", "next serial"),
        0x42C84A4: ("w1, #2", "cut type"), 0x42C84B0: ("x0, [x19, #8]", "new head"),
        0x42C8554: ("w1, #3", "blank type"),
        0x42C49D8: ("w1, #1", "initialize newly queued layers"),
        0x429C9B0: ("x8, #0x429c9d4", "already active, do not restart"),
        0x429C9B8: ("x8, [x0, #0x130]", "select head"),
        0x42C92CC: ("x23, [x19, #0x10]", "seek changes current, not previous"),
        0x42C90B4: ("w9, #0x42c91dc", "pause inhibits advancement"),
        0x42C915C: ("x8, #0x42c90e8", "walk only if successor exists"),
        0x42C9164: ("x24, [x19, #0x10]", "select even terminal item"),
        0x42C8D14: ("x8, #0x42c8d54", "no current: drain retired items"),
        0x42C8D48: ("x8, [x0, #0x20]", "previous calculated item"),
        0x42C8D90: ("w10, w9", "serial comparison"),
        0x42C8D9C: ("w9, #2", "previous must be cut"),
        0x42C8DD0: ("x22, x20", "same cut has a separate path"),
        0x42C8DEC: ("x2, x22", "previous cut"), 0x42C8DF0: ("x3, x20", "new cut"),
        0x42C8E58: ("x8, x8, [x0, #0x18]", "record current at +18 and +20"),
        0x42C8BCC: ("x8, [x20, #0x20]", "pending vs previous"),
        0x42C8BEC: ("xzr, [x20, #0x20]", "remove stale previous"),
    }
    code = {int(x["pc"], 16): x for x in decoded}
    for a, (operand, _) in words.items():
        check(code[a]["operands"] == operand, f"unexpected instruction {a:x}")
    calls = {
        0x43CCFA4: "fnGetActiveTrg",
        0x43B3C70: "DevicePlayEvent", 0x43B3C78: "DeviceSetChoiceNoFrm", 0x43B3C88: "PlayAnimation",
        0x43B6888: "fnGetActiveEventCode", 0x43B69E0: "fnGetEventCode",
        0x43B5008: "fnReqSceneOnly", 0x43B5104: "C_AnmBase10fnReqScene",
        **{a+12: "C_AnmBase10fnReqScene" for a in DEVICE},
        0x438B2C8: "fnRegist", 0x438B2F0: "C_Scene10fnReqScene",
        0x438B664: "fnRegist", 0x438B68C: "C_Scene10fnReqScene",
        0x438621C: "fnRegist", 0x4386244: "C_Scene10fnReqScene",
        0x437FE50: "zgGBossGetAnimObject", 0x437FF34: "GetDirectionUnit",
        0x437FF74: "zgGBossGetAnimSceneName", 0x437FF80: "Unit8GetScene", 0x437FF9C: "Player8SetScene",
        0x42C43AC: "Hasheq", 0x42C4348: "Playlist5Clear", 0x42C44F4: "Hasheq",
        0x42C4484: "AddBlank", 0x42C4514: "AddBlank", 0x42C4530: "AddBlank", 0x42C4544: "AddCut",
        0x42C84A8: "Playlist5Alloc", 0x42C8558: "Playlist5Alloc",
        0x437F898: "Player4PlayEv", 0x437F8A0: "fnProcSeek", 0x437FBB0: "Layer7SetTime",
        0x42C49DC: "Layer4Play", 0x429C9D0: "Playlist7SetTime",
        0x42C9314: "Cut7SetTime", 0x42C9198: "Cut7SetTime", 0x42C91D4: "Cut12AdvancedTime",
        0x42C2D04: "Layer4Calc", 0x429C004: "Playlist4Calc", 0x42C8D58: "Playlist8ExecFree",
        0x42C8DE0: "ClearResumeInstance", 0x42C8DF4: "Playlist6Resume", 0x42C8E00: "MotionBlend",
        0x42C8E24: "Cut4Calc", 0x42C8E48: "Playlist8ExecFree", 0x42C8E84: "Playlist6Resume",
        0x42C8C14: "ReleaseResources",
    }
    check(calls.keys() <= code.keys(), "call outside bound function")
    evidence = geo.parent.native(raw, geo.duo.abi.GAME, "libGameProc",
                                 {a: (code[a]["word"], v) for a, (_, v) in words.items()}, calls, {})
    return evidence, decoded


def grid(binary, kind, routes):
    """Read all cells, including zero entries omitted by nonempty route exports."""
    result = grids(binary, {kind: [x for x in routes if int(x["kind"]) == kind]})[kind]
    check(len(result[0]) == 9, "scene request model requires nine selectors")
    return result


def grids(binary, by_kind):
    """Batch read native table rows. Table width is not always the player model width."""
    import struct
    import numpy as np

    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "wrong route image")
    elf = ELFFile(BytesIO(raw))
    rel = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
    sym = elf.get_section_by_name(".dynsym")

    def table(slot, name):
        (_, info, add), = rel[rel[:, 0] == slot]
        s = sym.get_symbol(int(info) >> 32)
        check((int(info) & 0xffffffff) == 1025 and add == 0 and s.name == name, "bad table symbol")
        return s["st_value"], s["st_size"]

    def unpack(va, fmt):
        return struct.unpack_from(fmt, raw, next(elf.address_offsets(va, struct.calcsize(fmt))))

    dt, size = table(0x4B8FFA0, "DirInfoTable")
    ev, span = table(0x4B8FFA8, "EventInfo")
    check(size == 290*16 and span % 24 == 0, "table size")
    pointers = {}
    for addr, info, start in rel[(rel[:, 0] >= dt) & (rel[:, 0] < dt+size)]:
        check(int(addr) not in pointers and int(info) == 1027, "invalid route table relocation")
        pointers[int(addr)] = int(start)
    # Reuse the read-only ELF mapping, not one full image load per family.
    table_offset = next(elf.address_offsets(ev, span))
    codes = struct.Struct("<Q")
    results = {}
    for kind, entries in by_kind.items():
        check(0 <= kind < 290 and all(int(x["kind"]) == kind for x in entries), "wrong kind")
        base = dt+16*kind
        count, cols = unpack(base+8, "<HH")
        check(count and cols in (9, 10) and base in pointers, "unsupported grid")
        size_bytes = count*cols*2
        offset = next(elf.address_offsets(pointers[base], size_bytes))
        indices = struct.iter_unpack(f"<{cols}H", memoryview(raw)[offset:offset+size_bytes])
        results[kind] = match_cells(indices, entries, span//24,
                                    lambda index: codes.unpack_from(raw, table_offset+24*index)[0])
    return results


def match_cells(indices, entries, limit, lookup):
    catalog = {(int(x["row_index"]), int(x["selector_raw"])): x for x in entries}
    check(len(catalog) == len(entries), "duplicate selector")
    out = []
    for row, values in enumerate(indices):
        codes = []
        for i, index in enumerate(values):
            check(0 <= index < limit, "bad event index")
            code = lookup(index)
            if code:
                x = catalog.pop((row, i), None)
                check(x and x["route_status"] == "ok" and int(x["event_info_index"]) == index
                      and int(x["code_hex"], 16) == code, "native route mismatch")
            codes.append(code)
        out.append(codes)
    check(not catalog, "route names not present in grid")
    return out


def sequence(slots, selector):
    """Non-initial code scan, when selector changed. Only positive non-sentinel events."""
    check(len(slots) == 9 and type(selector) is int and 0 <= selector < 9, "invalid selector")
    for i in range(selector, -1, -1):
        code = slots[i]
        check(type(code) is int and 0 <= code < 1 << 63, "unsupported code")
        if code:
            return code
    return None


def handoff(clear, steps):
    """Model +0x20 for a previously calculated A replaced by a distinct B on one playlist.

    All inputs are hypothetical; a reached Resume call is NOT a successful resource transfer.
    """
    check(type(clear) is int and clear in (0, 1), "unbound mode")
    previous = None if clear else "A"
    retired, current = "A", None
    for op in steps:
        if op in ("play_blank", "play_B"):
            current = op[5:]
        elif op == "calc":
            if current == "B":
                return "CALL_RESUME" if previous == "A" else "NO_PREDECESSOR"
            if current is None:
                if previous == retired:
                    previous = None
                retired = None
            else:
                previous = current
        else:
            raise ValueError("unknown operation")
    raise ValueError("no first calculation of B")


def single_cut(event, cut, runtime):
    e = event["event"]
    check(not any(event[k] for k in ("secondary", "control", "overlays"))
          and cut["role"] == "primary" and event["primary_index"] == cut["cut_offset"] == "0"
          and cut["scene"] == cut["cut"] == cut["event"] == e, "not a zero-offset primary cut")
    check(runtime["arch"] == "arm64" and runtime["event_code"] == event["code"]
          and runtime["group_name"] == event["family"] and runtime["scene_count"] == 1, "scene identity")
    scene, = runtime["scenes"]
    instance, = scene["cuts"]
    check(scene["name"] == instance["cut_name"] == e and instance["cut_start_frame"] == 0
          and instance["instance_offset_frames"] == 0
          and instance["cut_end_frame"]+1 == int(cut["cut_frames"]), "unexpected offset or span")


def directory(root, pins):
    ref = geo.pinned(pins, root/geo.sc.COVER/"SUMMARY.json", geo.sc.BASE)["inputs"]["routes"]
    return geo.pinned(pins, Path(ref["path"]), ref["sha256"])


def outputs(summary, pins, **tables):
    out = {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins)}
    out.update({key+".csv": history.csv_bytes(rows) for key, rows in tables.items()})
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())).encode()
    return out


def audit(root):
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    pins = {}
    history.link(pins, binary, geo.duo.abi.GAME)
    evidence, decoded = binding(binary)
    prior, bound = geo.readback(root, pins, gates.OUT, V362, ["SUMMARY.json", "GATES.csv"])
    check(len(prior["transitions"]) == 3 and prior["observed_handoffs"] == 0, "recheck observed cases")
    events, cuts = geo.ao.sec.tables(root, pins, "EVENTS.csv", "CUTS.csv")
    runtime = geo.runtime_nodes(root, pins)
    routes = directory(root, pins)
    pairs = []
    cell_count = 0
    for case in prior["transitions"]:
        kind, row = case["kind"], case["row"]
        entries = [x for x in routes if int(x["kind"]) == kind and int(x["row_index"]) == row]
        check([(x["scene_name"], int(x["selector_raw"])) for x in entries] ==
              [(case["earlier"], 0), (case["later"], 2)], "route changed")
        matrix = grid(binary, kind, routes)
        cell_count += len(matrix)*9
        slots = matrix[row]
        for j, x in enumerate(entries):
            e = x["scene_name"]
            event, = [v for v in events if v["event"] == e]
            cut, = [v for v in cuts if v["event"] == e]
            prior_cut, = [v for v in bound if v["event"] == e]
            single_cut(event, cut, runtime[e])
            check(x["code_hex"] == event["code"] and x["event_info_index"] == event["info"]
                  and x["kind"] == event["kind"] == prior_cut["kind"] and x["route_status"] == "ok"
                  and cut["sha256"] == prior_cut["cut_sha256"] and prior_cut["slot"] == "5"
                  and prior_cut["static_resume_enabled"] == str(j), "not the proven pair")
        scan = [sequence(slots, k) for k in range(3)]
        check(scan == [slots[0], slots[0], slots[2]], "unexpected selector fallback")
        pairs.append(dict(kind=kind, row=row, earlier=case["earlier"], later=case["later"],
                          fallback_if_scanned="|".join(map(hex, scan)), structural_lead_blank=0,
                          actual_request_path=None, actual_key=None, status=case["status"]))
    paths = {
        "matched_direct": ("play_B", "calc"),
        "empty_calculation": ("calc", "play_B", "calc"),
        "calculated_blank": ("play_blank", "calc", "play_B", "calc"),
        "blank_skipped_by_seek": ("play_blank", "play_B", "calc"),
    }
    scenarios = [dict(entry=entry, clear=clear, scenario=k, operation_order="|".join(ops),
                      result=handoff(clear, ops)) for clear, entry in enumerate(("PlayAnimation", "DevicePlayEvent"))
                 for k, ops in paths.items()]
    hypotheses = [dict(if_last_frame=i, first=gates.requested(0, i), next=gates.requested(1, i))
                  for i in [None, *range(260)]]
    summary = dict(bound_functions=len(FUNCTIONS), decoded_instructions=len(decoded), anchors=len(evidence),
                   native_selector_cells=cell_count,
                   pairs=len(pairs), scene_count=2*len(pairs), device_reset_sites=len(DEVICE),
                   hypothetical_cases=len(scenarios), observed_handoffs=0, approved=False, changed_media=False,
                   requires=["actual accepted request and intervening activity on the same layer",
                             "seek or pause, recorded old time and first valid key on the new cut",
                             "resource-level handoff or independent same-run output discriminator"])
    return outputs(summary, pins, NATIVE=evidence, DECODED=decoded, PAIRS=pairs, SCENARIOS=scenarios,
                   CONDITIONAL_CLOCKS=hypotheses)


def run(audit_fn, folder_name, description):
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument("root", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    result = audit_fn(args.root)
    if args.save:
        folder = args.root/folder_name
        folder.mkdir(exist_ok=True)
        history.save(folder, result)
    print(result["SUMMARY.json"].decode(), sha(result["SHA256SUMS.txt"]))


if __name__ == "__main__":
    run(audit, OUT, __doc__)
