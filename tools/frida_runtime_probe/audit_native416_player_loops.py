"""v349: compare archived edits to the native Z2D player clock, never render.

Conditional schedule for an uninterrupted cut starting at zero with no resume.
A decode request, a decoder loop flag, a delivered texture and an editorial
frame are four different facts. No guessed decoder output is admitted.
"""
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from elftools.elf.elffile import ELFFile
import numpy as np

from . import audit_native416_overlay_cadence as cadence
from . import audit_native416_unequal_spans as spans
from . import build_ac4901_z2d_loop_authority as loops
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_player_loops_v349_20261213"
ARM = "89ACC81D02FF63697603FCE2E5F4281850C092FA833FD8CF3E636B44AB624E24"
AMAIN = "58E3F7A9DBCE2E3D79D1A5A30F1DBFEEAC5BB4712BD4D8FF4E6328D2631DCA5D"
MAIN = "12BE2759CA5D87C0B9AAEC72CDCAD6902ACC76A41274296C20EAF68EC1393217"
CURRENT = "50C07DB4FD50BC86A59AF055A1CD42D25DD1A9E4DCEEABEE37F5A6C129F695EA"
V346 = "8766C19826F6392CAA23B1BE257D731F1FD4E4A26FF612429E1A78C753E94069"
V124 = "A51A799FFB64AD1350CF9FEA0F24D86D906007FEAB57B7D54D7032367215A7D4"
EVENT = "ac1104_016"
index = spans.index
sc = spans.sc


def native(data, expected, library, words, calls, slots):
    """Bind selected instructions, ARM64 direct branches and vtable targets."""
    check(sha(data) == expected, "different " + library)
    elf = ELFFile(BytesIO(data))
    check(elf["e_machine"] == "EM_AARCH64" and elf.little_endian, "wrong ABI")
    symbols = elf.get_section_by_name(".dynsym")
    plt = elf.get_section_by_name(".plt")["sh_addr"] + 32
    imports = {plt+16*i: symbols.get_symbol(rel["r_info_sym"]).name
               for i, rel in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations())}
    records = []

    def word(addr):
        p = next(elf.address_offsets(addr, 4))
        return data[p:p+4]

    def add(addr, kind, evidence):
        records.append(dict(module=library, address=hex(addr), kind=kind, evidence=evidence))

    for address, (expect, meaning) in words.items():
        check(word(address).hex() == expect, "instruction drift: " + hex(address))
        add(address, "instruction", expect + ": " + meaning)
    for address, name in calls.items():
        opcode = int.from_bytes(word(address), "little")
        check(opcode >> 26 in (5, 37), "not B or BL")
        imm = opcode & 0x3ffffff
        target = address + 4 * (imm - (1 << 26) if imm & (1 << 25) else imm)
        resolved = imports[target]
        check(name in resolved, "wrong PLT function " + resolved)
        add(address, "branch", resolved)
    if slots:
        rela = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
        for addr, (target, name) in slots.items():
            row, = rela[rela[:, 0] == addr]
            info = int(row[1])
            s = symbols.get_symbol(info >> 32)
            check(int(row[2]) == 0 and (info & 0xffffffff) in (257, 1025)
                  and s["st_value"] == target and name in s.name, "different vtable")
            add(addr, "relocation", hex(target) + " " + s.name)
    return records


def native_chain(pins, direct, binary):
    arm = Path(direct["apk"]).with_name("split_config.arm64_v8a.apk")
    history.link(pins, arm, ARM)
    history.link(pins, binary, loops.EXPECTED_SLOT_SHA256)
    with ZipFile(arm) as archive:
        game = archive.read("lib/arm64-v8a/libGameProc.so")
        cri = archive.read("lib/arm64-v8a/libAMAIN.so")
    code = native(game, loops.EXPECTED_SLOT_SHA256, "libGameProc", {
        0x42B1388: ("09794039", "load selected key +0x1e"),
        0x42B138C: ("a9030037", "bit zero bypasses authored end test"),
        0x42B4414: ("083140f9", "Calc: GetKey"),
        0x42B44D8: ("084540f9", "Calc: CreateKeyResource"),
        0x42B45A0: ("083540f9", "Calc: SetKeyTime"),
        0x42B3580: ("77008052", "scene loop != start selects mode 3"),
        0x42B36F0: ("e0030054", "mode 3 branch"),
        0x42B37A4: ("2029201e", "add scene loop point to remainder"),
        0x42B3858: ("080d40f9", "vtable IncFrame"),
        0x435C860: ("603a00b9", "scene wrap writes loop point"),
        0x435E3C0: ("086140f9", "vtable OpenMovie"),
        0x435E48C: ("086540f9", "vtable DecodeMovie"),
        0x4358BBC: ("c10f8052", "HardPlayer constructor passes 0x7e"),
        0x435C80C: ("0801012a", "OR into attributes"),
        0x435C810: ("083c00b9", "write player +0x3c"),
        0x435C0F0: ("003c40b9", "read player +0x3c"),
        0x4359CAC: ("01140553", "extract bit 5 as Play argument"),
        0x425D224: ("21000012", "forward low bit to SetLoop"),
        0x425D228: ("68820139", "store loop choice at +0x60"),
        0x425D3EC: ("1f180071", "compare status 6"),
        0x425D42C: ("68824139", "read loop choice"),
        0x425D434: ("a8000034", "skip restart if zero"),
        0x4359F20: ("c0000035", "nonzero status bypasses Play(false)"),
        0x4359F28: ("e1031f2a", "status zero fallback clears looping"),
        0x425D730: ("1f140071", "frame delivery requires status 5"),
        0x4359F58: ("20080036", "no frame data: skip texture update"),
        0x435A2C0: ("c1010034", "restart seek skipped at requested frame zero"),
    }, {
        0x42B379C: "fmod", 0x435C858: "GetSceneLoopPointTime",
        0x42B3EFC: "HardPlayer6Create", 0x435A338: "HardPlayerC1",
        0x4358BC0: "SetPlayerAttr", 0x4359CA8: "GetPlayerAttr",
        0x4359C9C: "LoadUSMEPKc", 0x425D10C: "LoadUSMEPKhm", 0x425CD64: "SetDataEPKhm",
        0x4258100: "cri_mana_wrapper_set_data", 0x425BE80: "criManaPlayer_SetData",
        0x4359CB4: "GFDirectionCriPlayer4PlayEb", 0x425D230: "CriManaWrapper7SetLoopEb",
        0x425812C: "cri_mana_wrapper_set_loop", 0x425BEB8: "criManaPlayer_Loop",
        0x4359F14: "GFDirectionCriPlayer6Update", 0x425D438: "CriManaWrapper4Stop",
        0x425D440: "CriManaWrapper5Start", 0x4359F2C: "GFDirectionCriPlayer4PlayEb",
        0x4359F54: "GetCurrentFrameData", 0x425D764: "criManaPlayer_ReferFrame",
        0x425D774: "criManaPlayer_IsFrameOnTime", 0x435A2F0: "GFDirectionCriPlayer4Seek",
    }, {
        0x4B8F4F0: (0x44B8CB0, "CGFDirectionNodeMotionZ2D"),
        0x44B8D20: (0x42B12BC, "GetKeyEdPi"),
        0x44B8D28: (0x42B342C, "SetKeyTime"),
        0x44B8D48: (0x42B3DC4, "CreateKeyResource"),
        0x44B8D58: (0x42B43E0, "NodeMotionZ2D4Calc"),
        0x4B8FAC8: (0x44BD9B0, "CZ2DHardPlayer"),
        0x44BD9D8: (0x435C818, "IncFrame"),
        0x44BDA80: (0x4359BA4, "OpenMovie"),
        0x44BDA88: (0x4359E98, "DecodeMovie"),
        0x44BDAA0: (0x435A2AC, "RestartMovie"),
    })
    code.extend(native(cri, AMAIN, "libAMAIN", {
        0x13C0B8: ("013805b9", "store loop flag at +0x538"),
        0x13A43C: ("683a45b9", "read loop flag at +0x538"),
        0x13A440: ("28040034", "zero bypasses reinput"),
        0x13A448: ("1f090071", "input mode 2 uses memory; mode 1 uses reader"),
        0x13A4A0: ("20010035", "nonempty memory input bypasses reinput"),
        0x13A4A8: ("61c243f9", "previous data pointer"),
        0x13A4AC: ("628a47b9", "previous data length"),
    }, {
        0x14B4F4: "CriMvEasyPlayer7SetData", 0x14C194: "CriMvEasyPlayer11SetLoopFlag",
        0x139324: "reinputDataForLooping", 0x13A49C: "criMvPly_PeekInputBufferData",
        0x13A4B0: "criMvPly_AddInputMemory",
    }, {}))
    return code


def parent_frames(host, cut):
    """Bound the existing mode-2/3 mapper to this exact one-key layout."""
    pos, t, n, loop = (int(host[k]) for k in ("key_offset", "start", "frames", "loop"))
    last = t+n-1
    expected = [t, last, t, last, t, last, -1]
    flags = [0, 3 if loop else 2, 1]
    check(host["status"] == "STRUCTURAL_KEY" and 0 <= t < int(host["cut_frames"])
          and 0 <= loop < n and json.loads(host["fields"]) == expected
          and json.loads(host["flags"]) == flags and 4 <= pos <= len(cut)-32
          and struct.unpack_from("<I7f4B", cut, pos-4) == (1, *expected, *flags, 0),
          "unsupported key, transition or resume")
    return [loops.scene_frame_at(event_frame=i, key_start_frame=t, scene_start_frame=0,
                                 scene_end_frame_inclusive=n-1, scene_loop_frame=loop,
                                 motion_mode=flags[1]) for i in range(int(host["cut_frames"]))]


def edit_tick(i, first, end, n, role):
    """Planned samples after clock repair. Do not simulate old FFmpeg rounding."""
    check(n > 0 and 0 <= first < end and role in {"background", "loop_background",
          "screen_overlay", "loop_screen_overlay"}, "invalid sample plan")
    if not first <= i < end:
        return None
    if role.startswith("loop_"):
        return (i-first) % n
    if role == "background":
        return min(i-first, n-1)
    return i-first if i-first < n else None


def compare(site, player, plan, render_frames, bg_end, group):
    """Compare within the shared cut only; EOF never means a known pixel."""
    role = plan["role"]
    n, start, end = (int(site[k]) for k in ("source_frames", "first", "end"))
    check(n > 0 and (end-start == n or (site["event"], site["identity"], start, end, n)
          == (EVENT, "main:2604", 121, 144, 5))
          and "duration_ms" not in plan, "unknown layer extent")
    first = cadence.render.frame_at_ms(int(plan["start_ms"]), "30/1")
    stop = bg_end[site["source"]] if role.endswith("background") else render_frames
    differences, uncertain, samples, repeats = [], [], 0, 0
    for i, local in enumerate(player[:render_frames]):
        request = local-start if local is not None and start <= local < end else None
        if request is not None:
            samples += 1
            repeats += int(i >= end)
            if request >= n:
                uncertain.append(i)
                continue
        if edit_tick(i, first, stop, n, role) != request:
            differences.append(i)
    return dict(group=group, event=site["event"], host=site["host"], source=site["source"],
                identity=site["identity"], role=role, source_frames=n, plan_first=first, authored_first=start,
                authored_end=end, compared=min(render_frames, len(player)), requests=samples,
                post_first_pass_requests=repeats, undecided_eof=len(uncertain), request_differences=len(differences),
                first_difference=differences[0] if differences else "",
                last_difference=differences[-1] if differences else "")


def scope(root, pins, gdb):
    baseline = pinned(pins, root/cadence.OUT/"INPUTS.json", V346)
    chapters = pinned(pins, root/cadence.OUT/"CHAPTERS.csv", spans.REPLAY)
    main = pinned(pins, root/index.OUT/"MAIN.csv", MAIN)
    hosts = pinned(pins, root/sc.OUT/"HOSTS.csv", spans.HOSTS)
    layers = pinned(pins, root/sc.OUT/"LAYERS.csv", index.hosts.digest.LAYERS)
    cases = {x["event"] for x in chapters}
    check(len(cases) == len(chapters) == 32, "chapter drift")
    mains = index.keyed([x for x in main if x["label"] in cases and x["scene"] == x["label"]], "label")
    layouts, sites = defaultdict(list), defaultdict(list)
    for row in hosts:
        if row["event"] in cases and int(row["layers"]):
            layouts[row["event"]].append(row)
    for row in layers:
        if row["event"] in cases and row["status"] == "STRUCTURAL_KEY":
            sites[row["event"]].append(row)
    tracks, edits, revival, captures = [], [], [], []
    for entry in chapters:
        e, f = entry["event"], entry["family"]
        summary = root/cadence.OLD[f]/"_event_clean_visuals"/e/"render_manifest.json"
        report = pinned(pins, summary, baseline[str(summary)])
        source = Path(report["source_manifest"]["path"])
        m = pinned(pins, source, baseline[str(source)])
        cut = mains[e]
        p, length = int(cut["byte_position"], 16), int(cut["frames"])
        raw = gdb[p:p+8+struct.unpack_from("<I", gdb, p+4)[0]]
        rendered = int(entry["frames"])
        check(sha(raw) == cut["cut_sha256"] and int.from_bytes(cut["event_key"].encode(), "little")
              == int(m["event_code_hex"], 16) and m["event"] == cut["cut"] == e
              and int(cut["shift"]) == 0 and m["render_frame_count"] == rendered
              and m["native_frame_rate"] == "30/1" and m["composition_plan"]["model"] == "timed_full_frame_layers",
              "source manifest, rate or cut mismatch")
        hosts_by_name = index.keyed(layouts[e], "host")
        clocks = {}
        for name, h in hosts_by_name.items():
            check(h["role"] == "primary" and h["scene"] == h["cut"] == e and int(h["address"], 16) == p
                  and int(h["cut_frames"]) == length and int(h["cut_offset"]) == 0, "host mismatch")
            clocks[name] = [x + int(h["start"]) if x is not None else None for x in parent_frames(h, raw)]
        plan = index.keyed(m["composition_plan"]["clips"], "dgm_name")
        clips = index.keyed(m["clips"], "dgm_name")
        selected = index.keyed(sites[e], "source")
        check(plan.keys() == clips.keys() == selected.keys() and
              set(clocks) == {x["host"] for x in selected.values()}, "partial source join")
        backgrounds = sorted((v for v in plan.values() if v["role"].endswith("background")),
                             key=lambda v: v["start_ms"])
        bg_end = {v["dgm_name"]: cadence.render.frame_at_ms(backgrounds[i+1]["start_ms"], "30/1")
                  if i+1 < len(backgrounds) else rendered for i, v in enumerate(backgrounds)}
        marks = []
        for name, layer in selected.items():
            clip = clips[name]
            check(baseline[clip["path"]] == clip["source_sha256"]
                  and int(clip.get("source_frame_count", layer["source_frames"])) == int(layer["source_frames"])
                  and layer["scene"] == e and layer["authored"] == name and layer["identity"]
                  and int(layer["address"], 16) == p, "layer identity drift")
            history.link(pins, Path(clip["path"]), clip["source_sha256"])
            h = hosts_by_name[layer["host"]]
            check(int(h["start"]) <= int(layer["first"]) < int(layer["end"]) <= int(h["start"])+int(h["frames"]),
                  "layer exceeds parent")
            marks.append(compare(layer, clocks[layer["host"]], plan[name], rendered, bg_end, entry["group"]))
        tracks.extend(marks)
        media_ms = int(m["video_duration_ms"])
        audio_ms = max([0]+[int(x["start_ms"])+int(x["duration_ms"]) for x in m["audio"]])
        text_ms = max([0]+[int(x["end_ms"]) for x in m["subtitles"]])
        limits = int(m["timeline_content_end_ms"])
        authored = cadence.render.frame_at_ms(media_ms, "30/1")
        rounding = (rendered == authored+1 and media_ms == limits and
                    max(audio_ms, text_ms)*30 <= authored*1000 < limits*30)
        edits.append(dict(group=entry["group"], family=f, event=e, cut=length, render=rendered,
                          outside_cut=max(0, rendered-length), not_in_edit=max(0, length-rendered),
                          hosts=len(clocks), layers=len(marks), video_ms=media_ms, audio_end_ms=audio_ms,
                          text_end_ms=text_ms, content_end_ms=limits, round_trip_candidate=rounding,
                          differing_layers=sum(a["request_differences"] > 0 for a in marks),
                          undecided_eof=sum(a["undecided_eof"] for a in marks)))
        if e == EVENT:
            revival = clocks["ac1104_lev_c019_c020_fukkatu_win"]
            captures = [m, entry]
    check(len(tracks) == 150 and sum(x["hosts"] for x in edits) == 58, "incomplete scope")
    return tracks, edits, revival, captures


def boundaries(root, pins, player, m, entry):
    rows = pinned(pins, root/spans.OUT/"CURRENT.csv", CURRENT)
    site, = [x for x in rows if x["event"] == EVENT]
    layer_path = Path(m["ac1104_generated_manifest_provenance"]["layer_authority"])
    old = pinned(pins, layer_path, V124)["runtime_parent_event_ranges"][EVENT]
    layer = old["z2d_parent_ranges"][site["host"]]
    clip = m["clips"][2]
    check((old["cut_start_frame"], old["cut_end_frame"], layer["start_frame"], layer["end_frame_inclusive"],
           int(site["parent_loop"]), int(site["local_first"]), int(site["local_end"]), site["identity"],
           int(entry["first"]), m["render_frame_count"]) == (0, 259, 0, 143, 121, 121, 144, "main:2604", 3428, 261)
          and clip["source_frame_contract"] == "short_loop_asset_presented_once_then_final_frame_held"
          and player == list(range(121)) + list(range(121, 144))*6 + [121], "different short loop")
    sources = index.keyed(pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv",
                                 sc.BINDINGS), "identity")
    data = sources[site["identity"]]
    check(data["mp4_sha256"] == clip["source_sha256"] and data["name"] == site["source"]
          and int(data["frames"]) == 5, "other source")
    pack = pinned(pins, spans.bindings.PLAN, spans.bindings.PLAN_SHA)["cri"]
    with Path(pack).open("rb") as f:
        rgb, alpha = spans.channels(f, data)
    pixels = []
    for i, frame in enumerate(rgb):
        delta = np.abs(frame.astype(np.int16)-rgb[4])
        pixels.append(dict(source_frame=i, raw_rgb_sha256=sha(frame.tobytes()), alpha_min=int(alpha[i].min()),
                           peak_abs_change_vs_last=int(delta.max()),
                           changed_pixels_vs_last=int(np.any(delta, axis=2).sum())))
    check(int(alpha.min()) == 255 and len({x["raw_rgb_sha256"] for x in pixels}) == 5, "new channel evidence")
    samples = []
    for i in range(121, len(player)):
        request = player[i]-121
        samples.append(dict(event_frame=i, film_frame=3428+i, key_frame=player[i], request=request,
                            past_source=request >= 5, old_planned_frame=min(i-121, 4),
                            restart_each_scene_hypothesis=request % 5, continuous_hypothesis=(i-121) % 5,
                            actual_decoded_frame="UNVERIFIED"))
    return samples, pixels, dict(pack=pack, offset=data["offset"], size=data["size"], digest=data["raw_sha256"])


def held_files(root, pins, edits):
    hub = root/"manual_review_native416_authoritative_longforms"
    release = hub/"releases"/index.release.fix.RELEASE
    check((hub/"CURRENT_REVIEW").samefile(release), "review target changed")
    current = pinned(pins, release/"HUMAN_REVIEW_INDEX.json", index.release.INDEX)
    groups = {"ac7205": 1, "ac1103": 2, "ac1102": 3, "ac1104": 5}
    check({(e["family"], int(e["group"])) for e in edits} == set(groups.items()), "different review groups")
    held = []
    for x in current:
        f = x["family"]
        if f not in groups:
            continue
        path = Path(x["review_file"])
        check(path.is_relative_to(release) and path.samefile(x["source_file"]) and
              x["human_status"] == "HUMAN_PLAYBACK_REQUIRED", "review identity changed")
        history.link(pins, path, x["sha256"])
        held.append(dict(group=groups[f], family=f, edition=x["edition"], review_group_id=x["review_group_id"],
                         path=str(path), sha256=x["sha256"], status="HOLD_REVIEW_AND_UPLOAD",
                         reason="overlay_clock_and_decoder_phase" if f == "ac1104" else "overlay_clock"))
    check(len(held) == 12 and {(x["family"], x["edition"]) for x in held} ==
          {(k, lang) for k in groups for lang in ("none", "ja", "zh")}, "incomplete hold list")
    return held


def audit(root):
    pins = {}
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    binary = pinned(pins, root/index.release.CENSUS/"SUMMARY.json", index.hosts.CENSUS)["inputs"]["binary"]
    check(binary["sha256"] == loops.EXPECTED_SLOT_SHA256, "wrong module")
    chain = native_chain(pins, direct, Path(binary["path"]))
    with ZipFile(direct["apk"]) as z:
        gdb = z.read("assets/gdb.bin")
    check(sha(gdb) == direct["members"]["gdb"], "other GDB")
    tracks, edits, clock, inputs = scope(root, pins, gdb)
    held = held_files(root, pins, edits)
    rows, raw, slice_ref = boundaries(root, pins, clock, *inputs)
    counts = Counter(x["event"] for x in tracks if x["request_differences"])
    check(len(rows) == 139 and sum(x["undecided_eof"] for x in tracks) ==
          sum(x["past_source"] for x in rows) == 108, "different EOF status")
    report = dict(native_checks=len(chain), chapters=len(edits), keys=sum(x["hosts"] for x in edits),
                  layer_occurrences=len(tracks), differing_chapters=len(counts), differing_layers=sum(counts.values()),
                  non_eof_request_differences=sum(x["request_differences"] for x in tracks),
                  round_trip_candidates=[x["event"] for x in edits if x["round_trip_candidate"]],
                  cut_longer=sum(x["not_in_edit"] > 0 for x in edits),
                  edit_longer=sum(x["outside_cut"] > 0 for x in edits),
                  unverified_eof_requests=108, first_hypothesis_split=next(x["event_frame"] for x in rows
                      if x["restart_each_scene_hypothesis"] != x["continuous_hypothesis"]),
                  state="HOLD_1_2_3_5", holds=len(held), release_changed=False, approved=False, movies_written=0,
                  open_loop_default=True, zero_status_fallback_loop=False,
                  scope="If uninterrupted, no resume: compare planned source ticks on the shorter cut/edit "
                        "interval, not pixels or playback. Differences include deliberate edits. "
                        "5-frame clip: no assumption about player phase or delivery; neither hypothesis is a render.")
    return {"SUMMARY.json": history.json_bytes(report), "NATIVE.csv": history.csv_bytes(chain),
            "HOLD_FILES.csv": history.csv_bytes(held),
            "CHAPTERS.csv": history.csv_bytes(edits), "LAYERS.csv": history.csv_bytes(tracks),
            "AC1104_016.csv": history.csv_bytes(rows), "SOURCE.csv": history.csv_bytes(raw),
            "INPUTS.json": history.json_bytes(dict(files=pins, amain=AMAIN, gdb=direct["members"]["gdb"],
                                                   apk=direct["apk"], cri=slice_ref))}


if __name__ == "__main__":
    index.hosts.story.cli.run_cli(__doc__, OUT, audit)
