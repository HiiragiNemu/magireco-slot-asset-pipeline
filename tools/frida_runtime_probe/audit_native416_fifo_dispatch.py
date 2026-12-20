"""Audit event-level audio order, including PLAY followed by STOP on the same pass.

These are isolated normal-mode projections, not observed device timelines.
No device access, mixing, admission changes, or MP4 output.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

from . import audit_native416_review_handoffs as last
from .audit_final_media_history import check, sha

geo, fam, matrix, locks = last.geo, last.fam, last.matrix, last.locks
clk, cmd, fade = last.clk, locks.cmd, last.fade
OUT = "native416_fifo_dispatch_v508_20261216"
V507 = "06E8A1E6B61D099FC675A963F09F05AE20370BEC306D0D969A38543ABEF76C33"
WILDCARD = 0xffffffff
RELOCS = {
    **clk.dispatch.RELOCS,
    0x4B90310: (1025, "DebugGBTrgArray", 0x4BD75E0),
    0x4B902E8: (1025, "m_buffRequestMessage", 0x4CC2000),
    0x44B71B8: (257, "_ZN2zg3snd9SndSystem22getRequestIdByHashCodeEy", 0x428E2DC),
    0x44B71C0: (257, "_ZN2zg3snd9SndSystem14getRequestByIdEjRNS0_7RequestE", 0x428E2E4),
    0x44B71C8: (257, "_ZN2zg3snd9SndSystem10setRequestERKNS0_7RequestE", 0x428E2EC),
}
TRIGGERS = ("lever", "start", "1st", "2nd", "3rd", "3off", "bet", "a1", "a2")

# Review-sized contiguous code regions [start, end), plus semantic sites.
GAME_BLOCKS = (
    (0x4318BD8, 0x4318EF8, "GBossEvent_parse", "0EB52C983339D487E3A83462B76BE41BB3A95C9E446DA97D2986906A71AAF322"),
    (0x431912C, 0x4319158, "sound_index", "33CEB3EC20F281C88CDCDC854A1C59CF3C86C5F1FA3E00E5831979C8753D48BA"),
    (0x431A69C, 0x431A738, "GBossSound", "5865132BB9E005C8446F307E19A9127AA77378D73B2E00DAEC0CA2F02AB4E905"),
    (0x43EF540, 0x43EFEE8, "event_message", "956B5A0BED34EF2014DE5F47969B2A6A59722D585A4EB657BDDDF82C7AAF3754"),
    (0x42730BC, 0x427311C, "request_hash", "38917E5EF1FBBBD3F534D5D4613EAA708312E18B2871E8D019AF91B4D7F3C07D"),
    (0x4272E28, 0x4272FC0, "request_id", "7A31A0163B9E7CB69277A0C07C94C3B534291A63E13E2FD27273EEAF9CD9BD61"),
    (0x428E2DC, 0x428E308, "forward", "6AF329D1C00D23852898EBECEDD932C8786CC238DC303E04513A7E98D49A3438"),
    (0x428927C, 0x428961C, "request_list", "29E8EE56F4452133FD2C6AD0A7B8FB50C418222227A92300E29BA28934D4731E"),
    (0x428BAF4, 0x428D888, "expand_commands", "D6BBD5B40C9D4CE0998B07D357DC1E95749572FE72E3BCA0ECB28AF8054B02D9"),
    (0x427E7D4, 0x427E7F8, "order_by_channel", "EB1C67B23D0DFA3B831FB83D9FFD773DD71F29F2B3EBAF677526004E1FA9825A"),
    (0x427F0DC, 0x427F104, "service_players", "D92FCF2159E5F2BBC3C4CD12806F14D42A2A09C94EA032A29EBE6429E4528D85"),
    (0x4280D70, 0x4280DF4, "player_enqueue", "AB181C310C418D44E9E47D3E96ABA5ED02AB1219111FBCEFF19F7E0C3751ECDC"),
    (0x4281158, 0x428168C, "player_dequeue", "8EA5F99D631E1DF7640202969F1BF6FE2B5EDCCA79F21F5BA0F6C94EA96D5E90"),
    (0x4282A3C, 0x428336C, "perform", "72FFFAED95AF5EB13AADDF4723942A373F9066AF37CE7BBE690C59F400FD23FF"),
    (0x42838E0, 0x4283BE8, "seq_stop", "DC4615AED070AB1A729782DCD546BE9E2F05950512044C676C687B8B2C900DFE"),
    (0x4282538, 0x4282668, "stop", "2D2C11D855A5E1E5551EA069213F89A06A165444B1D975BEC6736F547A5350DE"),
    (0x428336C, 0x42838E0, "open", "ED6E2E9D1AC708BB8DBACA8DEFD73687092CEA4E63B8EEA25BFFFB66E3F271AA"),
    (0x4254688, 0x4254690, "normal_type", "2A7638A15F8DD405874D2507E7422711D82570F227C302874A95515C56D53FA6"),
    (0x425ECE0, 0x425ED2C, "sound_by_code", "D5F43E5AF9988DE07466E2EE6FF7C875CE449DFC58422F0738DD1C4FD31990A7"),
    (0x4260464, 0x4260A74, "play", "698766C115AB04E3445796CCFD11036198F1541DC2F288794304EB3C669E5557"),
    (0x425FBDC, 0x425FF20, "play_req", "75210678E776E9D1078A143D6B2A1091959769D4D8D28EB02E35C50B710A7377"),
    (0x425F09C, 0x425F254, "wrap", "67816DC8AB613DCE88C72ABA74006079607F90B2E3171EAB28156DEAADA14084"),
)
GAME = {
    0x4318E94: "mov w9, #0x4e53",
    0x4318EAC: "@_ZN2zg10GBossSound6createEPNS_11GBossStringEPc",
    0x4318EB8: "mov w8, w25",
    0x431A6C4: "@_Znwm",
    0x43EF890: "@zgGBossGetSoundCount",
    0x43EF8A0: "mov w24, wzr",
    0x43EFACC: "add w24, w24, #1",
    0x43EFAE8: "@zgGBossGetSoundObject",
    0x43EFAF4: "@zgGBossGetSoundHashCode",
    0x43EFB04: "@zgGBossGetSoundExParamBuffer",
    0x43EFB10: "@zgGBossGetSoundExParamCount",
    0x43EFB44: "cbz w8, #0x43efb70",
    0x43EFB9C: "@zgGBossGetString",
    0x43EFC40: "cbnz w8, #0x43efa88",
    0x43EFC64: "ldr x0, [sp, #0xd8]",
    0x43EFC68: "mov w1, wzr",
    0x43EFC6C: "mov w2, wzr",
    0x43EFC70: "@zgSndReqHashCode",
    0x4272EC8: "stp w20, w19, [sp, #0x38]",
    0x428E2EC: "stp x29, x30, [sp, #-0x10]!",
    0x42892D8: "ldr x8, [x19, #0x58]!",
    0x42892E8: "str x20, [x8, #8]",
    0x428935C: "@_ZN2zg3snd4util15isCaptureEnableEv",
    0x4289360: "tbz w0, #0, #0x428948c",
    0x428949C: "ldr q0, [x19]",
    0x42894A8: "str q1, [x19]",
    0x428BCB4: "@_ZN2zg3snd11RequestCtrl14getRequestListERNSt6__ndk14listINS0_7RequestENS2_9allocatorIS4_EEEE",
    0x428BCBC: "ldr x19, [sp, #0x150]",
    0x428BCF8: "ldr x19, [x19, #8]",
    0x428BD40: "@_ZN2zg3snd11RequestCtrl13isSequenceReqERKNS0_7RequestE",
    0x428BE58: "ldp x23, x8, [x19, #0x50]",
    0x428BE90: "ldr x8, [x19, #0x58]",
    0x428BE94: "add x23, x23, #0x90",
    0x428C1A0: "cbz w22, #0x428c500",
    0x428C1BC: "csel w8, w22, wzr, ne",
    0x428C500: "mov w20, wzr",
    0x428C510: "cbz w23, #0x428c670",
    0x428C670: "ldur x3, [x29, #-0xd0]",
    0x428C694: "@_ZN2zg3snd10PlayerCtrl12getRequestChERNSt6__ndk16vectorI9ZGSndChNoNS2_9allocatorIS4_EEEE13ZGSndFuncTypeyjjjb",
    0x428C8C0: "str d9, [sp, #0x240]",
    0x428C8C8: "str d10, [sp, #0x248]",
    0x428C9EC: "str w8, [sp, #0x260]",
    0x428CA10: "@_ZN2zg3snd10PlayerCtrl11setReqOrderE9ZGSndChNoRNS0_8ReqOrderE",
    0x428D574: "@_ZN2zg3snd10PlayerCtrl11execRequestERNS0_11RequestCtrlE",
    0x427E7E8: "mov x1, x2",
    0x427F0F0: "ldr x8, [x8, #0x78]",
    0x4280DB8: "stp x8, x19, [x20]",
    0x42811C4: "ldr x23, [x22, #8]",
    0x42811FC: "b.ge #0x4281260",
    0x4281260: "str xzr, [x22, #0x40]",
    0x4281270: "ldr w8, [x22, #0x60]",
    0x428127C: "cmp w8, #1",
    0x4281280: "b.ne #0x42812b0",
    0x4281284: "ldrb w8, [x22, #0x99]",
    0x4281288: "cbnz w8, #0x42812b0",
    0x4281294: "ldr x23, [sp, #8]",
    0x42812D4: "stp x8, x26, [x23]",
    0x42812D8: "str x23, [x8, #8]",
    0x42813A0: "ldr w9, [x23, #0x60]",
    0x42813AC: "b.hs #0x42813fc",
    0x42813FC: "cmp w9, #1",
    0x4281400: "b.ne #0x4281394",
    0x4281404: "ldr w9, [x22, #0x68]",
    0x4281408: "ldr w10, [x23, #0x68]",
    0x428140C: "cmp w9, w10",
    0x4281410: "b.lo #0x42812e4",
    0x4281478: "add x2, x21, #0x10",
    0x4281484: "mov w3, #1",
    0x4281488: "@_ZN2zg3snd10PlayerImpl14performRequestERNS0_11RequestCtrlERNS0_8ReqOrderEb",
    0x428148C: "ldr x21, [x21, #8]",
    0x4281504: "ldr x8, [x19, #0x20]",
    0x428150C: "ldr x23, [x19, #0x18]",
    0x428152C: "mov w3, wzr",
    0x4281530: "@_ZN2zg3snd10PlayerImpl14performRequestERNS0_11RequestCtrlERNS0_8ReqOrderEb",
    0x4281534: "ldr x23, [x23, #8]",
    0x4281540: "ldr d0, [x23, #0x40]",
    0x4281548: "b.le #0x4281520",
    0x4281564: "ldr x8, [x19, #0x28]",
    0x4281570: "stp x8, x25, [x21]",
    0x4281574: "str x21, [x8, #8]",
    0x4282AAC: "b.lo #0x42832f8",
    0x4282AFC: "@_ZN2zg3snd10PlayerImpl7sndStopEbb",
    0x4282B38: "@_ZN2zg3snd10PlayerImpl7sndOpenERNS0_11RequestCtrlERKNS0_8ReqOrderE",
    0x4282BA8: "str w5, [x26, #0x2ac]",
    0x4282DFC: "ldrb w8, [x19, #0xd9]",
    0x4282E00: "cbz w8, #0x4283028",
    0x4282E10: "b.hi #0x4282e1c",
    0x4282E1C: "ldr w2, [x19, #0x94]",
    0x4282E24: "@_ZN2zg3snd10PlayerImpl7seqStopEjj",
    0x4283900: "cmn w2, #1",
    0x4283908: "b.eq #0x4283924",
    0x4283950: "@_ZN2zg3snd10PlayerImpl7sndStopEbb",
    0x4283A24: "ldr w3, [x22, #0x38]",
    0x4283A28: "cmp w3, w19",
    0x4283A2C: "b.eq #0x4283a14",
    0x428257C: "b.eq #0x4282654",
    0x428259C: "cbz w8, #0x4282654",
    0x4282658: "@SndStop",
    0x42836D4: "@SndReqBySoundCd",
    0x42837D4: "@SndReqBySoundCd",
    0x4254688: "mov w3, wzr",
    0x42608E0: "@_ZN8SoundMng10sndPlayReqEiii",
    0x425FDE4: "@_ZN8SoundMng10wrapSndReqEi",
    0x425F190: "b #0x44938d0",
}
RUNTIME_BLOCKS = (
    (0x1282A8, 0x1282B0, "forward", "EC92477676585B25D03F5C8FA984D9FAA8A90EFAAF05C5619B0BBD6DA147CAB7"),
    (0x130124, 0x130220, "CSL_pending", "F6144089D8AFB68686CB2A6962C7918D03416AE0EA6C0A22EB28ABA0CECF4040"),
    (0x130374, 0x1303E4, "CSL_stop", "B210F49D7C21F6AFF4AE123D6CB9C5A99C5389802AC6525A4BFB1809CA68DF00"),
    (0x12F818, 0x12F874, "CSL_service", "41563B0C3182D3998FC6396D048D5F6CC656A716F453BCCA512260D2AC7F5339"),
)
RUNTIME = {
    0x1282A8: "ldr x0, [x0]",
    0x130134: "cmp w2, #1",
    0x13013C: "b.ne #0x130154",
    0x1301B4: "ldrh w9, [x20, #8]",
    0x1301C0: "mov w11, #0x38",
    0x1301C4: "umaddl x22, w9, w11, x8",
    0x1301CC: "str x20, [x22, #0x20]",
    0x1303C4: "cbz x0, #0x1303d4",
    0x1303D4: "stp xzr, xzr, [x19, #0x20]",
    0x12F838: "stur wzr, [x10, #-0x1c]",
    0x12F848: "cmp x9, x20",
    0x12F854: "ldur x1, [x9, #-0x10]",
    0x12F864: "@_ZN6CSLMng9PlayStartEP11SSound_Datai",
    0x12F870: "stur xzr, [x9, #-0x10]",
}


def native(root, pins):
    clock = geo.pinned(pins, root/"native416_dispatch_clock_v299_20261212/DISPATCH.json", clk.V299)
    ref = clock["inputs"]["stops"]
    old = geo.pinned(pins, Path(ref["path"]), ref["sha256"])["proof"]
    proof = clock["proof"]
    check(proof["hz"] == 60 and proof["increment_ms"] == clk.dispatch.STEP_MS and
          clock["exact_device_samples"] is None, "clock scope changed")
    package = Path(proof["split"])
    geo.history.link(pins, package, proof["split_sha256"])
    paths = locks.alt.paths
    anchors, regions = [], []
    with ZipFile(package) as archive:
        for lib, key, blocks, sites, rel in (
                ("GameProc", "game", GAME_BLOCKS, GAME, RELOCS),
                ("AMAIN", "runtime", RUNTIME_BLOCKS, RUNTIME, {})):
            blob = archive.read("lib/arm64-v8a/lib"+lib+".so")
            elf = paths.ELFFile(paths.BytesIO(blob))
            expected = old[key]["sha256"]
            facts = clk.dispatch.elf_evidence(blob, expected, sites, rel, {})
            for start, end, role, h in blocks:
                off = next(elf.address_offsets(start, end-start))
                check(sha(blob[off:off+end-start]) == h, "audio code drift: "+role)
                regions.append(dict(module=lib, sha256=expected, role=role, start=hex(start),
                                    end_exclusive=hex(end), block_sha256=h))
            seen = {**facts["instructions"], **facts["relocations"]}
            if lib == "GameProc":
                index = blob[next(elf.address_offsets(0x1576E49))]
                check(0x43EF5A0+4*index == 0x43EF878, "different normal event case")
                seen["0x1576e49"] = "case zero -> 0x43ef878"
                names = {0x4BD75E0+8*i: name for i, name in enumerate(TRIGGERS)}
                for rec in elf.get_section_by_name(".rela.dyn").iter_relocations():
                    a = rec["r_offset"]
                    if a in names:
                        pos = next(elf.address_offsets(rec["r_addend"]))
                        name = blob[pos:pos+16].split(b"\0")[0].decode("ascii")
                        check(rec["r_info_type"] == 1027 and name == names.pop(a), "trigger drift")
                        seen[hex(a)] = name
                check(not names, "missing trigger")
            anchors.extend(dict(module=lib, site=k, observation=v) for k, v in sorted(seen.items()))
    return anchors, regions


@dataclass(frozen=True)
class Node:
    order: int
    command: int
    parent: int
    leaf: int
    delay: int
    opcode: int
    priority: int
    flags: int
    target: int
    sid: int
    bus: str
    ogg: str

    @property
    def key(self):
        return self.order, self.command

    @property
    def token(self):
        return f"{self.order}:{self.command}/{self.parent}/{self.leaf}@{self.delay}"


def normal_batch(nodes):
    """One already slot-filtered tick; no prior higher priority, pauses or intervening service.

    0x4281530 executes zero-delay nodes individually. 0x4281270 collects due nodes;
    ordinary delayed PLAY replaces earlier equal priority PLAY but not opcode 2.
    Both paths end at a single CSL pending pointer, not a polyphonic sum.
    """
    check(nodes and len({n.key for n in nodes}) == len(nodes) and
          len({clk.event_tick(n.delay) for n in nodes}) == 1, "not one ordered batch")
    calls = []
    for n in sorted(nodes, key=lambda x: x.key):
        check(n.priority == 0 and n.opcode in (1, 2), "unsupported opcode or priority")
        if n.opcode == 1:
            check(n.bus == "SE" and n.flags == 2 and n.sid > 1000,
                  "nonstandard play")
            if n.delay:
                calls = [prior for prior in calls if prior.opcode != 1]
        else:
            check(n.target == WILDCARD and n.flags == 0 and not 0x813 <= n.parent <= 0x817,
                  "targeted or special stop")
        calls.append(n)
    return calls, calls[-1] if calls[-1].opcode == 1 else None


def read_nodes(root, pins):
    """Re-expand the actual sound children in event block order, not spreadsheet time order."""
    events, ops = geo.readback(root, pins, matrix.CMD, matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    six = clk.base.ogg.prior.six
    cover, = geo.readback(root, pins, six.COVER, six.V342, ["SUMMARY.json"])

    def read(key):
        ref = cover["inputs"][key]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    pkg, slots, reqs, labels = cmd.tables(root, pins)
    records, hashes = read("events"), read("requests")
    by_key = geo.keyed(records, "event_key")
    with ZipFile(pkg) as archive:
        blocks, strings = cmd.event_archive(archive.read("assets/EventCn.bin"), records)
        lookup = cmd.verify_hashes(archive.read("assets/zg_snd_hashreq_tbl.bin"), hashes, reqs)
    check(strings[0] == b"ac0001" and strings[0].decode() not in TRIGGERS, "alternate trigger")
    index = {(z["event_key"], int(z["sound_order"]), int(z["command_index"])): z for z in ops}
    check(len(index) == len(ops) == 5908 and len(events) == 3969, "command denominator")
    batches, tags = defaultdict(list), {}
    for ev in events:
        k, name = ev["event_key"], ev["event"]
        check(name not in tags and sha(blocks[k]) == ev["event_sha256"], "event drift")
        tags[name] = ev
        sounds, _ = cmd.read_event(blocks[k], strings, by_key[k])
        check(len(sounds) == int(ev["sound_count"]), "sound count drift")
        for order, (off, token, _) in enumerate(sounds):
            parent = lookup[token]
            for i, w in enumerate(reqs[parent]):
                z = index.pop((k, order, i))
                check((z["event"], int(z["relative_offset"]), z["hash_le_hex"], int(z["request"]),
                       int(z["ref20"]), int(z["ref21"]), int(z["delay_ms"]), int(z["raw_opcode"], 0)) ==
                      (name, off, token, parent, w[20], w[21], w[3], w[2]), "request order drift")
                if w[2] == 1:
                    sid = int(z["sound_id"])
                    _, chunk, slot = slots[sid]
                    check(slot == w[0]+1 and z["ogg"] == f"snd_{sid:05d}_bank{slot:02d}_ogg_{chunk:05d}.ogg",
                          "wrong sound slot")
                    targets = (slot,)
                else:
                    targets = fade.control_slots(*w[:3])
                    sid = 0
                n = Node(order, i, parent, w[20], w[3], w[2] & 0xffff, w[4], w[18], w[21],
                         sid, z["bus"], z["ogg"])
                for slot in targets:
                    batches[name, slot, clk.event_tick(n.delay)].append(n)
    check(not index, "extra commands")
    for group in batches.values():
        if len(group) > 1 and any(n.opcode == 1 for n in group):
            for n in group:
                if n.opcode == 1:
                    check(labels[n.leaf].startswith(str(n.sid)+"_"), "unexpected sound alias")
                if n.delay:
                    check(len(reqs[n.parent]) > 1 and int(hashes[n.parent]["marker_count"]) > 0,
                          "missing sequence")
    return batches, tags


def build(root):
    pins = {}
    anchors, regions = native(root, pins)
    pairs, = geo.readback(root, pins, last.OUT, V507, ["PAIRS.csv"])
    ties = {(z["event"], int(z["slot"])): z for z in pairs if z["kind"] == "TIED_PLAY_NO_WINNER"}
    stopped = {z["event"] for z in pairs if z["same_root_prior_stop_tick"]}
    batches, tags = read_nodes(root, pins)
    rows, results = [], []
    for (name, slot, tick), nodes in sorted(batches.items()):
        ev = tags[name]
        if len(nodes) > 1 and any(n.opcode == 1 for n in nodes):
            ordered = sorted(nodes, key=lambda x: x.key)
            calls, pending = normal_batch(ordered)
            pattern = tuple(n.opcode for n in ordered)
            if pattern == (1, 1):
                a, b = ordered
                pair = ties.pop((name, slot))
                check(not tick and pending == b and len(calls) == 2 and
                      all([int(pair[p+"_"+suffix]) for suffix in ("order", "parent", "request")] ==
                          [n.order, n.parent, n.leaf] for n, p in ((a, "a"), (b, "b"))), "v507 tie drift")
                kind = "PLAY_THEN_PLAY"
            elif pattern == (1, 2):
                check((slot, tick, pending) == (4, 43, None) and name in stopped and
                      [(n.parent, n.command, n.leaf, n.delay) for n in calls] ==
                      [(464, 2, 419, 710), (464, 5, 464, 700)], "unexpected delayed stop")
                stopped.remove(name)
                kind = "PLAY_THEN_STOP"
            else:
                check(not tick and pattern in ((2, 1), (2, 2, 1)) and pending == ordered[-1],
                      "undocumented combination")
                kind = "STOP_BEFORE_PLAY"
            rows.append(dict(family=ev["family"], event=name, status=ev["status"], slot=slot, tick=tick,
                             kind=kind, fifo="|".join(n.token for n in ordered),
                             executed_if_normal="|".join(n.token for n in calls),
                             pending_if_normal=pending.leaf if pending else None,
                             pending_sid=pending.sid if pending else None, device_observed=False, render=False))
        if (slot, tick) == (4, 43):
            for target in nodes:
                if target.opcode != 1 or target.parent not in (464, 465, 466, 467):
                    continue
                parent = target.parent
                check(target.command == 2 and target.delay == 710 and target.leaf ==
                      {464: 419, 465: 418, 466: 422, 467: 424}[parent], "unexpected shutter result")
                calls, pending = normal_batch(nodes)
                check((pending is None) == (parent == 464) and len(calls) == 1+(parent == 464),
                      "unexpected result slot")
                for t, req, delay in ((0, 438, 0), (44, 439, 719)):
                    check(any((n.parent, n.order, n.leaf, n.delay) == (parent, target.order, req, delay)
                              for n in batches.get((name, 3, t), ())), "incomplete shutter")
                stop3 = [n for n in batches.get((name, 3, 43), ())
                         if n.opcode == 2 and n.parent == parent and n.order == target.order]
                check(len(stop3) == (parent == 464) and (not stop3 or stop3 == [calls[-1]]),
                      "inconsistent stop target")
                results.append(dict(family=ev["family"], event=name, status=ev["status"], parent=parent,
                                    result=target.leaf, ogg=target.ogg, delay_ms=target.delay, tick=tick,
                                    slot3_stop_before_439=bool(stop3), slot4_fifo="|".join(n.token for n in calls),
                                    slot4_if_normal="CLEARED_BEFORE_SERVICE" if pending is None else "PENDING",
                                    device_observed=False, render=False))
    kinds = Counter(z["kind"] for z in rows)
    check(not ties and not stopped and kinds == {"PLAY_THEN_STOP": 46, "PLAY_THEN_PLAY": 13,
          "STOP_BEFORE_PLAY": 126} and len(set(z["event"] for z in rows)) == 158, "collision coverage")
    check(Counter(z["parent"] for z in results) == {464: 46, 465: 16, 466: 20, 467: 19}
          and len({z["event"] for z in results}) == len(results), "shutter coverage")
    summary = dict(source_events=len(tags), source_commands=5908, events_with_batches=158,
                   batches=len(rows), patterns=dict(kinds), shutter_events=len(results),
                   regions=len(regions), anchors=len(anchors), exact_device_samples=None,
                   scope="Event-message path only; one normal unpaused non-capture batch, no earlier busy player, "
                         "foreign request, remap or interleaved CSL service. Conditional on successful calls. "
                         "Pointer before service is not audible output. No automatic edits.",
                   render_allowed=False, human_approved=False, upload=False)
    return fam.stages.policy.outputs(summary, pins, REGIONS=regions, ANCHORS=anchors,
                                     BATCHES=rows, SHUTTERS=results)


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
