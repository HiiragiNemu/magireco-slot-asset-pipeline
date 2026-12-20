"""Event control is a registration counter, not a cut length. Check the two request modes and retry."""
import argparse
from collections import Counter
from pathlib import Path
import struct
from zipfile import ZipFile

from . import audit_native416_alternate_slots as alt
from .audit_final_media_history import check, sha

geo, fam, stages, matrix = alt.geo, alt.fam, alt.stages, alt.matrix
cmd = stages.cmd
OUT = "native416_request_lockframes_v503_20261216"
V502 = "D0AEB629A711085827B9DBFF0C051EE20BD5C5FE92989D79C245570BDC321B55"
WATCH = "native416_review_inventory_v483_20261216"
V483 = "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52"
FUNCS = {
    0x437D97C: ("fnCntPlayWrnFrmEv", "76D7D77B17E259D8804A027528465E3B017CC5E9811071DD44C8821DC9CEC883"),
    0x437DA50: ("fnRegistEyhhPvPKctt", "71FA5A05E599FB989A12D3EAACE5A9F77BE01625ECA323D7E498D332DA0993B5"),
    0x437DE5C: ("fnGetPlayWrnER", "692C037F3366D94CFAB14C688A2BFB4E4EFEA935BA54C3925AD8174A6E814319"),
    0x437DFE8: ("fnIsPlayWrnEt", "6162CF910E91C04BD90006908D404E00F000B63F7D1F7C4B189A52DC0AC7DD36"),
    0x437E020: ("fnClrPlayWrnTimeEt", "79B6073CF77CE7C6B4A8D54DBD2CFD5FD0F0CF77BF07A7257AAE1DCB25190136"),
    0x438610C: ("fnCmnPreEv", "13E44596B1A6CE130222185FA2FE1B035C400C4D171B4FCFE57CFF4FA8810821"),
    0x4386134: ("fnPlayManProcEv", "6B003227BA6C2F8C9701AB8535902B72B838F8FCA46BC20EDA6357088A4FA1A9"),
    0x4386400: ("fnCmnPostEv", "6A64F66EC94DD30D9215F343F1B4B85C65E1E3EAB1A5E6EB1EA4A2C78F79C1D5"),
    0x438B280: ("C_AnmBase10fnReqScene", "BAAF48858FF44F2FCC18F29E3A8988F39184007CF5B75E9A63E499EBDC323E5F"),
    0x438B61C: ("fnReqSceneOnly", "31F6A7BCAE30DEF3383474AD5AEA68B942E46FD5C5E96049BB1B7A6F6FA5257A"),
    0x4394624: ("fnReqSndEventCodeEy", "B2151617BB5B291F11A5A195AEA3B38ED3FDB82483914DBCE6A44E487D778354"),
}
CALLS = {
    0x43B5008: "fnReqSceneOnly", 0x43B5048: "fnIsPlayWrnEt", 0x43B505C: "fnClrPlayWrnTimeEt",
    0x43B5104: "C_AnmBase10fnReqScene", 0x438B2C8: "fnRegist", 0x438B664: "fnRegist",
    0x437DC34: "zgGBossGetControlObject", 0x437DC44: "zgGBossGetControlElementParam",
    0x437DC54: "sscanf", 0x438B2F0: "C_Scene10fnReqScene", 0x438B2FC: "fnReqSndEventCode",
    0x438B68C: "C_Scene10fnReqScene", 0x4386120: "fnPlayManProc", 0x4386418: "fnCntPlayWrnFrm",
    0x4386170: "fnGetPlayWrn", 0x438621C: "fnRegist", 0x4386244: "C_Scene10fnReqScene",
    0x4386258: "fnReqSndEventCode",
}
SITES = {
    0x43B4EF4: "initial seek only", 0x43B4FF0: "skip non-regular codes", 0x43B50EC: "unchanged active slot",
    0x438B2B4: "ordinary mode zero", 0x438B654: "earlier scene-only mode one",
    0x437DBA8: "remaining counter", 0x437DBAC: "zero grants immediately", 0x437DBC8: "save mode in wait record",
    0x437DC8C: "queue returns false", 0x437DC38: "missing control uses zero", 0x437DC40: "LockFrame",
    0x437DC4C: "decimal conversion", 0x437DCF4: "negative value clamps to zero",
    0x437DD08: "code and remaining counter", 0x437DD1C: "grant", 0x437D998: "decrement unless zero",
    0x437E040: "explicit clear", 0x437DF20: "defer nonempty queue until zero",
    0x4386204: "retry mode", 0x4386224: "retry must succeed", 0x438624C: "scene-only skips event sound",
    0x43946A4: "store event key in sound queue", 0x43946B8: "increase sound queue length",
}


def native(binary):
    paths = alt.paths
    paths.native(binary)
    raw = binary.read_bytes()
    check(sha(raw) == geo.duo.abi.GAME, "wrong playback library")
    image = paths.ELFFile(paths.BytesIO(raw))
    def take(pc, size):
        off = next(image.address_offsets(pc, size))
        return raw[off:off+size]
    check(take(0x10F7B19, 10) == b"LockFrame\0" and take(0x129C6BF, 3) == b"%d\0", "lock field")
    tab = image.get_section_by_name(".dynsym")
    plt = image.get_section_by_name(".plt")["sh_addr"]
    funcs = {**FUNCS, 0x43B4E9C: ("PlayAnimationEv", "")}
    names = {s["st_value"]: s for s in tab.iter_symbols() if s["st_value"] in funcs
             and funcs[s["st_value"]][0] in s.name}
    calls = {plt+32+16*i: tab.get_symbol(x["r_info_sym"]).name
             for i, x in enumerate(image.get_section_by_name(".rela.plt").iter_relocations())}
    dis = stages.Cs(stages.CS_ARCH_ARM64, stages.CS_MODE_LITTLE_ENDIAN)
    proof, sound = [], set()
    for entry, (name, expected) in funcs.items():
        data = take(entry, names[entry]["st_size"])
        h = sha(data)
        check(h == expected or entry == 0x43B4E9C, "function drift: "+name)
        body = list(dis.disasm(data, entry))
        check(len(data) == len(body)*4, "incomplete decoding")
        for op in body:
            pc = op.address
            dest = calls.get(int(op.op_str[1:], 0), "") if op.mnemonic in ("b", "bl") else ""
            if "fnReqSndEventCode" in dest:
                sound.add(pc)
            if pc in CALLS:
                check(op.mnemonic == "bl" and CALLS[pc] in dest, "different playback call")
            if pc in CALLS or pc in SITES:
                proof.append(dict(pc=hex(pc), name=names[entry].name, effect=SITES.get(pc, dest),
                                  operation=op.mnemonic, operand=op.op_str, sha256=h))
    check(sound == {0x438B2FC, 0x4386258} and len(proof) == len(SITES)+len(CALLS), "direct sound requests")
    return proof


def lock(data, strings):
    if not data:
        return None
    check(len(data) == 1 and len(data[0]) == 24, "unexpected control count or size")
    n, key, arg = struct.unpack("<III", bytes.fromhex(data[0]))
    check(n == 1 and max(key, arg) < len(strings) and strings[key] == b"LockFrame", "not a lock")
    text = strings[arg]
    check(text.isdigit() and str(int(text)).encode() == text and 0 < int(text) < 2**31, "unknown lock value")
    return int(text)


def initial(row, asked):
    """Fully populated controller array, fresh registration slot. No replay skip or overrides."""
    check(type(asked) is int and 0 <= asked <= 8 and
          all(type(k) is int and 0 <= k <= 8 and v for k, v in row.items()), "bad scene row")
    effective, _ = alt.paths.lookup(row, asked)
    if effective is None:
        return []
    return [(c, row[c], "SCENE_ONLY" if c < effective else "ACTIVE_IF_CHANGED")
            for c in sorted(row) if c <= effective]


def population(root, pins):
    inputs = geo.pinned(pins, root/stages.sc.COVER/"SUMMARY.json", stages.sc.BASE)["inputs"]
    binary = Path(inputs["binary"]["path"])
    pins[str(binary)] = geo.duo.abi.GAME
    proof = native(binary)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212"/"DIRECT.json", stages.sc.DIRECT)
    records = geo.pinned(pins, Path(inputs["events"]["path"]), inputs["events"]["sha256"])
    with ZipFile(direct["apk"]) as package:
        blocks, strings = cmd.event_archive(package.read("assets/EventCn.bin"), records)
    by_key = geo.keyed(records, "event_key")
    events, commands = geo.readback(root, pins, matrix.CMD, matrix.V454, ["EVENTS.csv", "COMMANDS.csv"])
    scene, cuts, nodes = geo.readback(root, pins, matrix.SCENE, matrix.V320, ["EVENTS.csv", "CUTS.csv", "HOSTS.csv"])
    families, = geo.readback(root, pins, WATCH, V483, ["FAMILY_SCOPE.csv"])
    current = geo.keyed(families, "family")
    scene = geo.keyed(scene, "event")
    main = geo.keyed([z for z in cuts if z["role"] == "primary"], "event")
    hosts, ops = (stages.sel.grouped(x) for x in (nodes, commands))
    found, catalog = [], {}
    for z in events:
        event, key = z["event"], z["event_key"]
        state = current[z["family"]]["status"]
        item = by_key[key]
        check(item["primary_animation"] == event and sha(blocks[key]) == z["event_sha256"], "event mismatch")
        _, fields = cmd.read_event(blocks[key], strings, item)
        value = lock(fields, strings)
        check("|".join(fields) == z["other_ctrl_hex"] and
              (scene[event]["control"] if event in scene else "") == (str(value) if value else ""), "lock drift")
        catalog[event] = (value, z)
        if not value:
            continue
        row = scene[event]
        frames = int(main[event]["cut_frames"])
        check(row["key"] == key and row["primary_index"] == main[event]["cut_offset"] == "0" and
              frames > value and z["schedule_proven"] == "False", "primary protection scope")
        callbacks = [u for u in hosts[event] if int(u["calls"])]
        late = [u for u in callbacks if u["start"] and int(u["cut_offset"])+int(u["start"]) >= value]
        found.append(dict(family=z["family"], event=event, key=key, event_sha256=z["event_sha256"],
            review=state, control_hex=fields[0], lock_counter=value, primary_frames=frames, refs=row["routes"],
            play=z["plays"], stop=z["stops"], excluded_bgm=sum(q["bus"] == "BGM" for q in ops[event]),
            callback_hosts=len(callbacks), hosts_starting_at_or_after_counter="|".join(u["host"] for u in late),
            without_key="|".join(u["host"] for u in callbacks if not u["start"]), render_allowed=False))
    check(len(catalog) == 3969 and set(catalog)-scene.keys() == {"ac7108_001", "ac7108_002", "ac7108_003"}
          and len(found) == 194 and len({z["family"] for z in found}) == 33, "event census")
    return proof, found, catalog


def build(root):
    pins = {}
    proof, found, catalog = population(root, pins)
    cells, = geo.readback(root, pins, alt.OUT, V502, ["SLOTS.csv"])
    grouped = stages.sel.grouped(cells, "family")
    examples, initial_only = [], Counter()
    for family, members in grouped.items():
        for k, row in stages.sel.grouped(members, "row").items():
            cols = {int(z["col"]): z["event"] for z in row}
            check(len(cols) == len(row), "repeated row position")
            for c, e, policy in initial(cols, 8):
                hold, src = catalog[e]
                event_sound = policy == "ACTIVE_IF_CHANGED"
                if not event_sound:
                    initial_only[e] += 1
                examples.append(dict(family=family, row=k, column=c, event=e, entry=policy,
                    counter_if_granted=hold, check_and_clear_if_locked=not event_sound,
                    event_sound_if_granted=event_sound, event_commands=src["requests"],
                    child_callback_playback="UNKNOWN", measured=False))
    summary = dict(events=len(catalog), protected=len(found), references=sum(len(z["refs"].split("|")) for z in found),
        families=len({z["family"] for z in found}), status=Counter(z["review"] for z in found),
        later_hosts_in_events=sum(bool(z["hosts_starting_at_or_after_counter"]) for z in found),
        event_plays=sum(int(z["play"]) for z in found), stops=sum(int(z["stop"]) for z in found),
        bgm=sum(z["excluded_bgm"] for z in found), start_unresolved=[z["event"] for z in found if z["without_key"]],
        example_positions=Counter(z["entry"] for z in examples), earlier_events=len(initial_only),
        scope="Hypothetical initial seek to column 8 on 310 raw rows only. Scene-only skips the direct sound "
              "event both immediately and on retry. Does not suppress proven child callbacks or other devices. "
              "No frame count, real seek, success, actual callback or ordinal inferred from registration.",
        render_allowed=False, human_approved=False, upload=False)
    check(summary["references"] == 1207 and summary["start_unresolved"] == ["ac1102_008"]
          and summary["example_positions"] == {"SCENE_ONLY": 956, "ACTIVE_IF_CHANGED": 310}, "example coverage")
    return fam.stages.policy.outputs(summary, pins, LOCKS=found, INITIAL_QUERY_8=examples, ANCHORS=proof)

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
