"""Native 416 EventCn: preserve controls even when component CSV has no audio file.

EventInfo indices are not offsets into EventCn. Join the complete eight-byte key;
require exhaustive reconciliation with the separate playback component table.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_ac5102_prompt_variants as prior
from . import audit_native416_slot_collisions as channels
from .audit_final_media_history import check, sha
from .build_native416_review_coverage import owner_dispatch

geo, base = prior.prior.geo, prior.prior.base
history = prior.prior.binding.history
delivery = prior.prior.binding.prior.delivery
OUT = "native416_event_commands_v454_20261216"
V451 = "7CE08E3DD9F32CE36C30509A92176C44BFCF382C27C77F7E4211CACF2D92E346"
EVENTS = "A2BFD7522ABEC0A0EF3F6793DC00430F1B26E52F1A05A88DCE962E7D36FFB3BA"
TIMELINE = "DF87F7DBE56AF41BDD1FB047EFF5A0D253C1405C290551541AA7913BE5C621C5"
REQDATA = "B6270A5F65286BEE328672E6B10BE249E474DF0E4786BCE75800C387AC3BC17A"
OPCODES = {1: "PLAY", 2: "STOP_CHANNEL", 0x40000002: "STOP_MASK", 4: "OP4", 0x40000004: "OP4_MASK"}


def event_archive(data, event_table):
    check(sha(data) == EVENTS and struct.unpack_from("<4sII", data, 16) == (b"JMPT", 20, 2),
          "EventCn archive mismatch")
    start, end = struct.unpack_from("<II", data, 28)
    check(start == 36 and struct.unpack_from("<4sII", data, start) == (b"EVLT", end-start, len(event_table))
          and len(event_table) == 9732 and struct.unpack_from("<4sII", data, end) == (b"STBK", len(data)-end, 11436),
          "unexpected event index")
    offsets = struct.unpack_from("<11436I", data, end+12)
    check(offsets[0] == end+12+4*len(offsets) and all(x < y for x, y in zip(offsets, offsets[1:])),
          "string table offsets")
    strings = [data[x:y].rstrip(b"\0") for x, y in zip(offsets, (*offsets[1:], len(data)), strict=True)]
    pos = start+12+len(event_table)*12
    blocks = {}
    for i, item in enumerate(event_table):
        code, offset = struct.unpack_from("<8sI", data, start+12+i*12)
        key = item["event_key"]
        check(code == key.encode("ascii") and key not in blocks and int(item["event_index"]) == i and
              offset == pos == int(item["event_offset_hex"], 16), "EventCn key or offset mismatch")
        tag, n = struct.unpack_from("<4sI", data, pos)
        check(tag == b"EVT_" and n >= 12 and pos+n <= end, "bad event boundary")
        blocks[key] = data[pos:pos+n]
        pos += n
    check(pos == end, "incomplete event table")
    return blocks, strings


def read_event(block, strings, record):
    tag, size, count = struct.unpack_from("<4sII", block)
    check(tag == b"EVT_" and size == len(block), "event length")
    pos, anim, other, sounds = 12, [], [], []
    for _ in range(count):
        tag, length = struct.unpack_from("<4sI", block, pos)
        check(length >= 8 and not length % 4 and pos+length <= size, "child length")
        payload = block[pos+8:pos+length]
        if tag == b"ANIM":
            fields = struct.unpack("<"+"I"*(len(payload)//4), payload)
            owner, n = fields[:2]
            check(n in (1, 2) and n+3 <= len(fields) and fields[n+2] == int(record["overlay_count"]) and
                  len(fields) == n+3+2*fields[n+2] and strings[owner] == record["root"].encode(), "animation scope")
            anim.append([strings[k].decode("ascii") for k in fields[2:2+n]])
        elif tag == b"SND_":
            check(len(payload) == 20 and struct.unpack_from("<III", payload, 8) == (2, 0, 0), "sound parameters")
            sounds.append((pos, payload[:8].hex().upper(), ";".join(map(str, struct.unpack("<5I", payload)))))
        else:
            check(tag == b"CTRL" and length == 20, "unknown child")
            other.append(payload.hex())
        pos += length
    check(pos == size and len(anim) == 1 and anim[0] == record["main_animations"].split(";") and
          record["primary_animation"] in anim[0] and len(sounds) == int(record["sound_count"]), "event membership")
    return sounds, other


def verify_hashes(data, hashes, requests):
    check(sha(data) == channels.SOUND_ASSETS["zg_snd_hashreq_tbl.bin"] and
          struct.unpack_from("<I", data, 28)[0] == len(hashes) == 10420 and
          len(data) == 64+16*len(hashes), "request index size")
    table = {}
    for i, ref in enumerate(hashes):
        name, duration, tail = struct.unpack_from("<8sII", data, 64+16*i)
        key = name.hex().upper()
        check(key == ref["hash_le_hex"] and key not in table and (duration, tail) ==
              (int(ref["duration_ms_u32"]), 0) and i == int(ref["request_id"]) == int(ref["record_index"])
              and int(ref["reqdata_count"]) == len(requests.get(i, ())), "request hash mismatch")
        table[key] = i
    return table


def tables(root, pins):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", base.sc.DIRECT)
    package = Path(direct["apk"])
    records = Path(direct["inputs"]["requests"]["path"]).with_name("sound_request_struct_reqdata.csv")
    history.link(pins, records, REQDATA)
    slots, requests, labels = channels.read_tables(package, records)
    return package, slots, requests, labels


def decode_operation(w, parent):
    check(len(w) == 24 and w[2] in OPCODES, "unmodeled command")
    op = OPCODES[w[2]]
    if op == "PLAY":
        check(0 <= w[0] < 64, "invalid PLAY channel")
        affected = [w[0]]
    else:
        check(w[20] == parent and w[21] == 0xffffffff, "unexpected control filter")
        if op == "STOP_CHANNEL":
            check(0 <= w[0] < 64, "invalid STOP channel")
            affected = [w[0]]
        elif op == "STOP_MASK":
            check(0 < w[0] <= 0xffffffff, "empty stop mask")
            affected = [i for i in range(32) if w[0] & (1 << i)]
        else:
            affected = []  # opcode 4 isn't a verified stop
    return dict(operation=op, raw_opcode=hex(w[2]), raw_w0=hex(w[0]), raw_w1=w[1],
                delay_ms=w[3], priority_w4=w[4], raw_w5=w[5], ref20=w[20], ref21=w[21],
                nominal_channels_0="|".join(map(str, affected)),
                nominal_slots_1="|".join(str(i+1) for i in affected))


def match_play(component, w, slots):
    sid = int(component["sound_id"])
    _, chunk, slot = slots[sid]
    check(w[2] == 1 and w[0]+1 == slot and int(component["request"]) == w[20] and
          int(component["start_ms"]) == w[3] and
          f"snd_{sid:05d}_bank{slot:02d}_ogg_{chunk:05d}.ogg" == component["ogg_name"], "PLAY leaf mismatch")
    return dict(bus=component["bus"], sound_id=sid, ogg=component["ogg_name"])


def route_index(routes, scope, aliases):
    by_key, by_cell, infos = {}, set(), {}
    visits = defaultdict(list)
    for x in routes:
        owner = x["base_name"]
        if aliases.get(owner, owner) not in scope:
            continue
        key, coord = x["code_ascii_le"], (x["kind"], x["row_index"], x["selector_raw"])
        check(key.encode() == int(x["code_hex"], 16).to_bytes(8, "little") and coord not in by_cell and
              x["route_status"] == "ok", "selector drift")
        by_cell.add(coord)
        info = x["event_info_index"]
        row = (info, owner, x["scene_name"])
        check(by_key.setdefault(key, row) == row and infos.setdefault(info, key) == key, "ambiguous EventInfo")
        visits[key].append(":".join(coord))
    return by_key, visits


def bind_event(record, block, strings, scheduled, table, labels):
    sounds, other = read_event(block, strings, record)
    bound = []
    for i, ((offset, key, fields), item) in enumerate(zip(sounds, scheduled, strict=True)):
        parent = table[key]
        check(int(item["sound_order"]) == i and int(item["request_id"]) == parent and
              item["code_name"].rstrip() == labels[parent] and item["hash_le_hex"] == key and
              item["snd_values"] == fields and all(item[k] == record[k] for k in
                ("event_key", "root", "primary_animation", "event_index")), "event signature disagreement")
        bound.append((parent, key, offset))
    check(";".join(str(z[0]) for z in bound) == record["sound_request_ids"], "event sound order")
    return bound, other


def build(root):
    pins = {}
    package, slots, requests, labels = tables(root, pins)
    six = base.ogg.prior.six
    cover, components, fams = geo.readback(root, pins, six.COVER, six.V342,
                                           ["SUMMARY.json", "EVENT_COMPONENTS.csv", "FAMILIES.csv"])
    current, = geo.readback(root, pins, "native416_draw_inventory_v451_20261215", V451, ["FAMILY_SCOPE.csv"])
    scope = geo.keyed(current, "family")
    check(len(scope) == 116 and set(scope) == {x["family"] for x in fams}, "different 416 roster")

    def read(k):
        ref = cover["inputs"][k]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    timeline = Path(cover["inputs"]["events"]["path"]).with_name("event_timeline_sounds.csv")
    ordered = prior.prior.grouped(geo.pinned(pins, timeline, TIMELINE), "event_key")
    routes = read("routes")
    aliases = owner_dispatch(routes, scope)
    index, visits = route_index(routes, scope, aliases)
    records = read("events")
    with ZipFile(package) as archive:
        blocks, strings = event_archive(archive.read("assets/EventCn.bin"), records)
        hash_index = verify_hashes(archive.read("assets/zg_snd_hashreq_tbl.bin"), read("requests"), requests)
    check(set(index) <= set(blocks) and len(index) == 3969 and sum(map(len, visits.values())) == 15519,
          "416 selector scope")
    leaves = {(x["event_key"], int(x["parent_request"]), int(x["request"]), int(x["start_ms"])): x
              for x in components}
    check(len(leaves) == len(components) == 4427, "ambiguous PLAY")
    events, commands = [], []
    for record in records:
        key = record["event_key"]
        if key not in index:
            continue
        info, owner, scene = index[key]
        check((owner, scene) == (record["root"], record["primary_animation"]), "different main scene")
        family = aliases.get(owner, owner)
        resolved, other = bind_event(record, blocks[key], strings, ordered[key], hash_index, labels)
        location = dict(family=family, dispatcher=owner, event=scene, event_key=key,
                        event_info=info, cn_index=record["event_index"], cn_offset=record["event_offset_hex"])
        local = []
        for order, (parent, token, offset) in enumerate(resolved):
            check(requests[parent], "request not in playback or control table")
            for i, words in enumerate(requests[parent]):
                op = decode_operation(words, parent)
                if op["operation"] == "PLAY":
                    ref = leaves.pop((key, parent, words[20], words[3]))
                    check(ref["event"] == scene and ref["family"] == owner, "different playback source")
                    leaf = match_play(ref, words, slots)
                else:
                    leaf = dict(bus="", sound_id="", ogg="")
                local.append(dict(**location, sound_order=order, relative_offset=offset, hash_le_hex=token,
                                  request=parent, label=labels[parent], command_index=i, **op, **leaf))
        commands.extend(local)
        counts = Counter(x["operation"] for x in local)
        stop = counts["STOP_CHANNEL"]+counts["STOP_MASK"]
        events.append(dict(**location, status=scope[family]["status"], selector_visits="|".join(visits[key]),
                           event_sha256=sha(blocks[key]), sound_count=len(resolved), requests=record["sound_request_ids"],
                           other_ctrl_hex="|".join(other), plays=counts["PLAY"], stops=stop,
                           other_ops=len(local)-stop-counts["PLAY"], stop_without_play=bool(stop and not counts["PLAY"]),
                           schedule_proven=False, render_allowed=False))
    counts = Counter(x["operation"] for x in commands)
    check(not leaves and counts == dict(PLAY=4427, STOP_MASK=962, STOP_CHANNEL=320, OP4=17, OP4_MASK=182) and
          len(events) == len(index) == len({x["event"] for x in events}), "incomplete command inventory")
    grouped = prior.prior.grouped(events, "family")
    by_family = []
    for name, source in sorted(scope.items()):
        es = grouped[name]
        by_family.append(dict(family=name, status=source["status"], events=len(es),
                              root_requests=sum(x["sound_count"] for x in es),
                              play_commands=sum(x["plays"] for x in es),
                              stop_commands=sum(x["stops"] for x in es),
                              events_with_stops=sum(bool(x["stops"]) for x in es),
                              stops_without_play=sum(x["stop_without_play"] for x in es),
                              other_commands=sum(x["other_ops"] for x in es), render_allowed=False))
    no_media = [x for x in events if x["stop_without_play"]]
    summary = dict(families=len(scope), selector_positions=sum(map(len, visits.values())), events=len(events),
                   primary_requests=sum(x["sound_count"] for x in events), commands=counts,
                   events_with_stops=sum(bool(x["stops"]) for x in events),
                   families_with_stops=sum(bool(x["events_with_stops"]) for x in by_family),
                   events_stop_without_play=len(no_media), stop_only_by_review_status=Counter(x["status"] for x in no_media),
                   selected_cells_stop_without_play=sum(len(visits[x["event_key"]]) for x in no_media),
                   distinct_non_positional_indices=sum(int(x["event_info"]) != int(x["cn_index"])+1 for x in events),
                   apk=str(package), eventcn_sha256=EVENTS,
                   scope="EventCn only, not Z2D callbacks. Channels are explicit operands, not evidence of stop dispatch.",
                   unresolved="Keep raw w1, exact parent order, delay, filters and OP4 records. Do not infer when a selector runs.",
                   render_allowed=False, upload=False, human_approved=False)
    summary["asset_sha256"] = {k: channels.SOUND_ASSETS[k] for k in
                                ("sound_id.dat", "zg_snd_request_tbl.bin", "zg_snd_hashreq_tbl.bin")}
    return base.policy.outputs(summary, pins, EVENTS=events, COMMANDS=commands, FAMILIES=by_family,
                               STOP_WITHOUT_PLAY=no_media)


def run(root, mode):
    docs = build(root)
    delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
