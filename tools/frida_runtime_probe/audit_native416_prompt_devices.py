"""Distinguish LED call-table clocks from ac0912 conditional and ac5102 event audio controls."""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path

from elftools.elf.elffile import ELFFile

from . import audit_ac0912_counter_evidence as counter
from .audit_final_media_history import check, sha

geo, fam, stages, cat = counter.geo, counter.fam, counter.stages, counter.cat
OUT = "native416_prompt_devices_v525_20261216"
V524 = "A06065F56F8FCC94C234E6A92AA27B222CFFFFD4B1C32E6812329703993FF82D"
V523 = "6FA9E70FC5D2555DBC60CCDE0169BF57077B1B1BAA613E03205D10D7D06791CE"
V522 = "9D24808303FA49755E5608174CDFF22A3B7D8C33018CF5D2FE807947E5B369A7"


def lamp(record):
    op, index, tick = (int(record[k]) for k in ("field8", "field16", "field0"))
    check(0 <= tick < 65536 and int(record["field40"]) == 256 and index >> 16 == 1 and
          0 <= (index & 65535) <= 2 and op in (128, 256), "not an expected lamp device")
    clear = op == 256
    check((int(record["column"]) == 7) == clear and
          ((int(record["field24"]) == 0) if clear else (int(record["field24"]) > 0)), "wrong device")
    return dict(row=record["row"], col=record["column"], event=record["event"], pc=record["address"],
                kind="CLEAR_LAMP_INDEX" if clear else "LAMP_PLAY", index=index & 65535,
                tick=tick, value=record["field24"], ordinary_at_reset=counter.eligible(-1, 0, tick, 256, False),
                skip_at_reset=counter.eligible(-1, 0, tick, 256, True), sound_clock=False)


def classify(slot, targets, operation):
    check(type(slot) is int and 1 <= slot <= 64 and operation in ("STOP_MASK", "PLAY"), "slot or operation")
    if slot not in targets:
        return "DISJOINT"
    return "POTENTIAL_MASK" if operation == "STOP_MASK" else "POTENTIAL_SAME_SLOT"


def request_delay(z):
    # A caption-hosted voice starts at a host callback, not as a delayed child of 804.
    sample = int(z["start_sample"])
    if z["host"]:
        check(z["bus"] == "VOICE" and z["parent"] == z["request"] == "8244" and
              sample == 50*1600, "counter voice host")
        return 0
    check(z["bus"] == "SE" and z["parent"] == "804" and sample >= 0 and sample % 48 == 0,
          "counter result timing")
    return sample//48


def branches(binary):
    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "image")
    elf = ELFFile(BytesIO(raw))
    decoder = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    expected = {
        0x43B5FC8: ("cmp", "x8, #0x80"), 0x43B5FCC: ("b.eq", "#0x43b6150"),
        0x43B5FD0: ("cmp", "x8, #0x100"), 0x43B5FE4: ("mov", "w2, #2"),
        0x43C14C0: ("cmp", "w8, #2"), 0x43C14C4: ("b.eq", "#0x43c14dc"),
        0x43C14EC: ("str", "x9, [x8, #0x690]"), 0x43C14F0: ("strh", "wzr, [x8, #0x6a0]"),
        0x43C1388: ("add", "x19, x8, #0x690"), 0x43C13D4: ("strh", "w9, [x19, #0x10]"),
        0x43B5B74: ("mov", "w8, #0x838"), 0x43B5B78: ("mov", "w9, #0x880"),
        0x43B5BB8: ("ldrb", "w8, [x26, #0x29]"), 0x43B5BC0: ("ldrh", "w22, [x26]"),
        0x43B5C0C: ("ldrh", "w9, [x8], #8"), 0x43B5C14: ("b.ge", "#0x43b5bfc"),
        0x43B5C1C: ("b.lo", "#0x43b5bfc"), 0x43B5C54: ("str", "x28, [x8, #0x28]"),
    }
    sym = elf.get_section_by_name(".dynsym")
    plt = elf.get_section_by_name(".plt")
    calls = {plt["sh_addr"]+32+16*i: sym.get_symbol(x["r_info_sym"]).name
             for i, x in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    result = []
    for pc, marker in sorted({**expected, **counter.BRANCHES}.items()):
        start = next(elf.address_offsets(pc, 4))
        op, = decoder.disasm(raw[start:start+4], pc)
        if isinstance(marker, tuple):
            check((op.mnemonic, op.op_str) == marker, f"device check at {pc:#x}")
            meaning = ""
        else:
            check(op.mnemonic == "bl" and marker in calls[int(op.op_str[1:], 0)], "macro branch")
            meaning = marker
        result.append(dict(pc=hex(pc), op=op.mnemonic, args=op.op_str, target=meaning, word=op.bytes.hex()))
    return result


def build(root):
    pins = {}
    code, = geo.readback(root, pins, counter.align.OUT, V522, ["RECORDS.csv"])
    controls, = geo.readback(root, pins, "ac5102_control_scope_v523_20261216", V523, ["ROWS.csv"])
    links, sounds, uses = geo.readback(root, pins, counter.OUT, V524, ["LINKS.csv", "SOUNDS.csv", "COUNTERS.csv"])
    pending, audio = geo.readback(root, pins, "native416_guide_coverage_v441_20261214",
                                  counter.V441, ["DEFERRED.csv", "AUDIO.csv"])
    ref = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]["binary"]
    binary = Path(ref["path"])
    pins[str(binary)] = geo.duo.abi.GAME
    anchors = branches(binary)
    devices = [lamp(z) for z in code]
    counts = Counter(z["kind"] for z in devices)
    check(counts == {"CLEAR_LAMP_INDEX": 320, "LAMP_PLAY": 770}, "lamp count")
    pairs = Counter((x["row"], x["event"], x["index"]) for x in devices if x["kind"] == "CLEAR_LAMP_INDEX")
    check(pairs == Counter((x["row"], x["control"], index) for x in controls if x["control"]
                           for index in (1, 2)), "separate control identity")
    prompts = [z for z in devices if z["tick"]]
    check(len(prompts) == 160 and all(z["col"] == "4" and z["index"] == 1 and not z["ordinary_at_reset"]
                                     and z["skip_at_reset"] for z in prompts), "lamp clocks")

    # The static ac0912 macro can name 299 (STOP_MASK) and sounds by code.
    # Compare only sound slots actually linked in that row. No simulated mixed track.
    _, slots, req, labels = counter.commands.tables(root, pins)
    aux = geo.keyed(pending, "event")
    mask = geo.keyed(sounds, "request")["104"]
    stop = set(map(int, mask["slots"].split("|")))
    check(stop == {8, 9, 10, 22, 23, 24, 25, 29} and mask["command"] == "STOP_MASK" and
          mask["code"] == "299", "mask 299")
    sids = {q: int(labels[q].split("_")[0]) for q in (450, 451, 453, 2439, 8208, 8209)}
    _, table = counter.div.read_sound_divide_values(binary, set(sids.values()))
    button_rows, seen = [], set()
    for z in links:
        if z["opcode"] != "0x8000" or z["event"] == counter.COUNTER:
            continue
        key = z["row"], z["event"]
        check(key not in seen, "button duplicate")
        seen.add(key)
        item = aux[z["event"]]
        for x in filter(None, [item["primary_request"], *item["secondary_requests"].split("|")]):
            q = int(x)
            slot = counter.commands.channels.validate_leaf(req, slots, q, q, 0, sids[q])
            bus = counter.div.VOLUME_BUS[table[sids[q]]]
            check((slot, bus) in ((25, "SE"), (29, "VOICE")), "unexpected button")
            button_rows.append(dict(row=z["row"], column=z["column"], event=z["event"], request=q,
                                    sound=sids[q], bus=bus, slot=slot))
    by_row = defaultdict(list)
    for z in button_rows:
        by_row[z["row"]].append(z)
    results = defaultdict(list)
    for z in audio:
        results[z["event"]].append(z)
    comparison = []
    for use in uses:
        row, event = use["row"], use["result"]
        timeline = []
        for z in results[event]:
            slot = counter.commands.channels.validate_leaf(req, slots, int(z["parent"]), int(z["request"]),
                                                           request_delay(z), int(z["sound_id"]))
            timeline.append(("RESULT", event, int(z["request"]), z["bus"], slot))
        for z in by_row[row]:
            timeline.append(("ENTRY_BUTTON" if z["column"] == "0" else "RESULT_BUTTON", z["event"],
                             z["request"], z["bus"], z["slot"]))
        check(len(timeline) == (8 if use["entry_button"] else 6), "row references")
        for role, name, request, bus, slot in timeline:
            comparison.append(dict(row=row, role=role, event=name, request=request, bus=bus, slot=slot,
                                   mask_299=classify(slot, stop, "STOP_MASK"),
                                   normal_se=classify(slot, {27}, "PLAY"),
                                   qb_direct=classify(slot, {29}, "PLAY") if use["qb_direct_match"] == "True"
                                   else "NO_DIRECT_MATCH", active="UNKNOWN", authorize_trim=False))
    affected = Counter(z["role"] for z in comparison if z["mask_299"] == "POTENTIAL_MASK")
    check(len(seen) == 194 and len(button_rows) == 388 and len(comparison) == 504, "input volume")
    check(affected == {"RESULT": 72, "ENTRY_BUTTON": 72, "RESULT_BUTTON": 144} and
          all(z["normal_se"] == "DISJOINT" for z in comparison), "unexpected mask/slot coverage")
    summary = dict(ac5102_devices=counts, ac5102_prompt_lamp_ticks=len(prompts), ac0912_buttons=len(seen),
                   guide_positions=len(comparison), mask_overlap=affected,
                   direct_qb_slot_overlap=sum(z["qb_direct"] == "POTENTIAL_SAME_SLOT" for z in comparison),
                   se_slot_overlap=sum(z["normal_se"] == "POTENTIAL_SAME_SLOT" for z in comparison),
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Possible overlaps by row, not playback. No assertion that a control, call, voice "
                         "or lamp was active. Native LED fields are not audio or caption cues.")
    return stages.policy.outputs(summary, pins, ANCHORS=anchors, LAMPS=devices,
                                 BUTTONS=button_rows, COMPARISONS=comparison)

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
