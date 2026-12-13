"""Scope the ten transformation alternatives, not the unfinished card entry and result layers."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import struct
import subprocess

import numpy as np

from . import audit_ac5004_chance_layers as prior
from . import extract_cri_movie_runtime_render_authority as mana
from .audit_final_media_history import check, sha

six, geo, history, proj, sc, cz = prior.six, prior.geo, prior.history, prior.proj, prior.sc, prior.cz
audit = six.audit
OUT = "ac5101_transformations_v420_20261213"
FAMILY = "ac5101"
BG = "ac5101_2G_BG_LP"
V116 = "8586C0C68BF1B85F4BBFD68F9A5FEEEBC55B412E84A1996D0406A50F205A7696"
SPF = 1600
N = 6741 + 120 + 21 + 52
REQ = ("1515", *(str(i) for i in range(1517, 1527)))
TAILS = {"ac5101_024": 191936, "ac5101_028": 33216, "ac5101_030": 81664}


def audio_off(root, pins, binary):
    q = geo.pinned(pins, root/"ac0908_cri_movie_runtime_render_authority_v116_20260823"/
                   "CRI_MOVIELAYER_RUNTIME_RENDER_AUTHORITY.json", V116)
    source = q["code_authority"]["cri_embedded_audio"]
    check(Path(q["exact_slot_binary"]["path"]) == binary and source["argument"] == source["official_api_value"] == -1
          and source["official_api_macro"] == "CRIMANA_AUDIO_TRACK_OFF", "different Mana contract")
    with binary.open("rb") as stream:
        elf = mana.ELFFile(stream)
        player = mana._plt_stub(elf, "criManaPlayer_SetAudioTrack")
        check(player == 0x44934A0 and mana._count_direct_bl_calls(elf, player) == 1, "different audio setup")
        mana._require_instruction(mana._instruction(elf, 0x425BDB0), "mov", ("w1", "#-1"))
        mana._require_instruction(mana._instruction(elf, 0x425BDB4), "bl", ("#0x44934a0",))
    return source["official_api_macro"]


def cells(routes, events):
    groups, selected = defaultdict(dict), defaultdict(list)
    for x in routes:
        number, key = int(x["row_index"]), int(x["selector_raw"])
        e = x["scene_name"]
        item = events[e]
        check(x["kind"] == item["kind"] == "141" and item["key"] == x["code_ascii_le"] and
              x["code_hex"] == item["code"] and x["event_info_index"] == item["info"] and
              x["route_status"] == "ok" and x["base_name"] == FAMILY and key not in groups[number],
              "invalid route")
        groups[number][key] = e
        if key == 2:
            check(not x["resolved_events"] and x["resolved_source_count"] == "0" and
                  not any(item[s] for s in ("secondary", "control", "overlays")), "wrong selector or scene")
            selected[e].append(number)
    check(set(groups) == set(range(45)) and len(events) == 45 and len(routes) == 110 and len(selected) == 10 and
          all(set(t) in ({0, 5}, {0, 2, 5}) for t in groups.values()) and
          {e for t in groups.values() for e in t.values()} == set(events), "unexpected family")
    roster = []
    for e, numbers in sorted(selected.items(), key=lambda item: min(item[1])):
        pair = sorted(numbers)
        check(len(pair) == 2 and events[e]["routes"] == "|".join(f"{v}:2" for v in pair)
              and groups[pair[0]][0] == groups[pair[1]][0] and groups[pair[0]][5] != groups[pair[1]][5],
              "not an alias within one selector")
        roster.append(dict(event=e, info=events[e]["info"], key=events[e]["key"],
                           first_row=pair[0], second_row=pair[1], entry=groups[pair[0]][0],
                           result_a=groups[pair[0]][5], result_b=groups[pair[1]][5]))
    return roster


def coverage(layers, db, events, chosen):
    missing = [x for x in layers if not x["identity"]]
    matched = {x["identity"] for x in layers if x["identity"]}
    unused = [x for i, x in db.items() if i not in matched]
    check(len(db) == 90 and len(layers) == 340 and len(matched) == 88 and matched <= set(db)
          and len(missing) == 60 and len({x["source"] for x in missing}) == 6 and
          len({x["event"] for x in missing}) == 30 and {x["name"] for x in unused} ==
          {"ac5101_1G_lev_lp", "ac5101_2G_BG"} and all(x["event"] not in chosen and
          x["status"] == "NO_TABLE_NAME" for x in missing), "different card gaps")
    rows = []
    for e, event in events.items():
        absent = sorted({x["source"] for x in missing if x["event"] == e})
        group = "TRANSFORMATION" if e in chosen else "MISSING_BINDING" if absent else "SEPARATE_LAYER_REVIEW"
        rows.append(dict(event=e, cells=event["routes"], scope=group, missing="|".join(absent)))
    return rows, [dict(name=x["name"], identity=x["identity"], sha256=x["raw_sha256"]) for x in unused]


def verify_host(slot, h, node, child, layers, db, n, loop):
    name = h["host"]
    _, _, items, head, digest, shift, motion, state, special = child
    tr = proj.tr.parent._node_transform(node, instance_offset_frames=0)
    check(slot["stored_opacity"] == 1 and slot["render_buffer_target"] == 0 and
          digest == h["sha256"] and state == "STRUCTURAL_KEY" and shift == 0 and not special and
          head["frame_rate"] == 30 and h["calls"] == "0" and tr["enabled"] == 1 and
          tr["translation"] == tr["anchor_offset"] == [0, 0] and tr["scale"] == [1, 1] and
          tr["rotation_degrees"] == dict(mode="static", value=0) and tr["opacity"] == dict(mode="static", value=1),
          "unexpected node")
    view = [slot["effective_viewport"][k] for k in ("left", "top", "width", "height")]
    _, _, origin = proj.viewport_origin(view, tr["translation"])
    length, restart, paths = (120, 0, [BG]) if name == BG else (n, loop, [name, name+"_lp"])
    check((head["scene_loop_frame"], head["scene_frame_count"]) == (restart, length) and
          motion["fields"] == [0, length-1]*3+[-1] and motion["flags"] == [0, 3 if restart else 2, 1]
          and len(items) == len(paths), "unsupported loop")
    by_name = geo.keyed([x for x in layers if x["host"] == name], "source")
    check(set(by_name) == set(paths), "missing movie")
    for path, pic in zip(paths, items, strict=True):
        x = by_name[path]
        res = pic["movie_resource"]
        a, b = int(x["first"]), int(x["end"])
        check((a, b) == ((0, 120) if name == BG else (0, loop) if path == name else (loop, n)) and
              b-a == int(x["source_frames"]) == int(db[x["identity"]]["frames"]) and
              (x["width"], x["height"], x["blend"]) == ("416", "232", "0") and
              x["authored"] == db[x["identity"]]["name"] == path and
              pic["effective_renderer_state"] == 1 and pic["opacity"] == 1 and
              proj.rectangle(pic, origin)[1] == [0, 0, 416, 232] and res["movie_name"] == path+".dgm" and
              (res["start_frame"], res["end_frame_inclusive"], res["time_remap_frame"], res["movie_flag"]) ==
              (a, b-1, 134217727, 0), "different layer")
    return motion


def verify_cut(x, assets, slots, cut, hosts, layers, db):
    data, states, names = assets
    e, n, a = x["event"], int(cut["cut_frames"]), int(cut["address"], 16)
    raw = data["gdb"][a:a+8+struct.unpack_from("<I", data["gdb"], a+4)[0]]
    check(sha(raw) == cut["sha256"] and cut["role"] == "primary" and cut["cut_offset"] == "0" and
          cut["cut"] == cut["scene"] == e, "unexpected parent")
    sites = {t[0]: t for t in sc.site_rows(raw, names, data["z2d"], data["z2d_add"], states, {})}
    hh = geo.keyed([q for q in hosts if q["event"] == e], "host")
    ll = [q for q in layers if q["event"] == e]
    tree = proj.hierarchy(raw, e, n, slots, hh)
    check([t[0]["index"] for t in tree] == [5, 6] and set(hh) == set(sites) and
          tree[0][2]["host"] == BG and len(ll) == 3, "unexpected layer order")
    front = tree[1][2]["host"]
    loop = int(hh[front]["loop"])
    check(n-loop == (90 if e == "ac5101_025" else 30), "unsupported cycle")
    cmds = [verify_host(slot, h, nd, sites[h["host"]], ll, db, n, loop) for slot, _, h, nd, _ in tree]
    check(cz.br.movie_clock(cmds[0]["fields"], cmds[0]["flags"], 120, 0, n) ==
          [k % 120 for k in range(n)], "wrong background clock")
    return dict(**x, cut_frames=n, loop=loop, period=n-loop, name=front, cut_sha256=sha(raw),
                host_sha256=hh[front]["sha256"], background_sha256=hh[BG]["sha256"])


def requests(pins, direct, table, roster, labels, records, components, oggs, binary):
    refs = {}
    request = geo.keyed([x for x in table("requests") if x["request_id"] in REQ], "request_id")
    details = geo.pinned(pins, Path(direct["inputs"]["requests"]["path"]).with_name(
        "sound_request_struct_reqdata.csv"), prior.REQDATA)
    leaf = geo.keyed([x for x in details if x["request_id"] in REQ], "request_id")
    ids = {k: int(x["code_name"].split("_")[0]) for k, x in request.items()}
    build, buses = six.limit.mix.read_sound_divide_values(binary, set(ids.values()))
    check(len(ids) == len(buses) == 11 and ids["1515"] == 7002 and set(buses.values()) == {1} and
          build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b", "not SE-only")
    for item in roster:
        e = item["event"]
        obj = labels[e]
        keys = obj["sound_request_ids"].split(";")
        check(len(keys) == 2 and keys[0] == "1515" and obj["event_key"] == item["key"] and
              obj["main_animations"] == e and not obj["overlays"] and obj["control_commands"] == "[]" and
              not obj["subtitle_texts"] and obj["audio_component_count"] == "2" and
              obj["sound_labels"].startswith("変身確定;") and "変身_" in obj["sound_labels"],
              "unexpected audio or label")
        item.update(label=obj["sound_labels"], request=keys[1])
        for j, k in enumerate(keys):
            rec, = [x for x in records if x["primary_animation"] == e and x["parent_sound_order"] == str(j)]
            c, = [x for x in components if x["event"] == e and x["request"] == k]
            req, data = request[k], leaf[k]
            check(rec["event_key"] == c["event_key"] == item["key"] and
                  rec["parent_request_id"] == rec["leaf_request_id"] == c["parent_request"] ==
                  data["reqdata_ref_id_a"] == k and rec["leaf_code_name"] == req["code_name"] == data["code_name"]
                  and rec["smz_media"] == req["first_smz_media"] == data["smz_media"] and
                  rec["ogg_name"] == c["ogg_name"] and rec["start_ms"] == c["start_ms"] == "0" and
                  c["bus"] == "SE" and int(c["sound_id"]) == ids[k] and
                  req["reqdata_count"] == "1" and req["marker_count"] == "0" and
                  not data["fade_extra_hex"] and not data["ducking_extra_hex"] and
                  [int(data[f"u32_{z:02}"]) for z in range(10)] ==
                  [2 if j else 3, 0, 1, 0, 0, 1, *([16777472]*4)], "not an immediate effect")
            ref = oggs[c["ogg_name"]]
            check(refs.setdefault(k, ref) == ref and Path(ref["path"]).name == c["ogg_name"], "ambiguous leaf")
    check(set(refs) == set(REQ) and len(records) == len(components) == 20, "missing SE")
    waves, rows = {}, []
    for k in REQ:
        ref = refs[k]
        p = Path(ref["path"])
        history.link(pins, p, ref["sha256"])
        wave = six.limit.audio(p)
        n = ref["samples_48000"]
        check(n == len(wave) == sc.cb.base.ogg_samples(p.read_bytes()) and np.isfinite(wave).all(), "bad sample count")
        info = prior.vorbis.independent_decode(k, p, n, wave)
        check(info["first_pts"] == 0, "late audio packet")
        rows.append(dict(**info, sound_id=ids[k], bus="SE", sha256=ref["sha256"], label=request[k]["code_name"]))
        waves[k] = wave
    return waves, rows


def evidence(root, pins):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    families, components, oggs, report = geo.readback(root, pins, six.COVER, six.V342,
        ["FAMILIES.csv", "EVENT_COMPONENTS.csv", "OGG_SOURCES.json", "SUMMARY.json"])

    def local(rows):
        return [x for x in rows if x["family"] == FAMILY]

    def table(name, inputs=direct["inputs"]):
        ref = inputs[name]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    f, = local(families)
    check(f["state"] == "CLASSIFICATION_PENDING" and not local(direct["callbacks"]), "classification changed")
    cuts, hosts, events, extra = geo.readback(root, pins, sc.OUT, cz.V320,
                                             ["CUTS.csv", "HOSTS.csv", "EVENTS.csv", "SECONDARY.csv"])
    events = geo.keyed(local(events), "event")
    cuts = geo.keyed(local(cuts), "event")
    roster = cells([x for x in table("routes") if x["kind"] == "141" or x["base_name"] == FAMILY], events)
    chosen = {x["event"] for x in roster}
    check(not local(extra) and set(cuts) == set(events), "different cut count or secondary")
    layers, db, packs = audit.sources(root, pins)
    db = {i: x for i, x in db.items() if x["owner"] == FAMILY}
    inventory, unused = coverage(local(layers), db, events, chosen)
    binary, _ = geo.native(root, pins)
    off = audio_off(root, pins, binary)
    assets = geo.archives(root, pins, binary)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    fresh, _ = proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))
    check(project == fresh, "different project")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    chapters = [verify_cut(x, assets, slots, cuts[x["event"]], local(hosts), local(layers), db) for x in roster]
    selected = geo.keyed([x for x in db.values() if x["name"].startswith("ac5101_2G_1on_") or x["name"] == BG],
                         "name")
    check({x["name"] for x in chapters} | {x["name"]+"_lp" for x in chapters} | {BG} == set(selected)
          and len(selected) == 21 and sum(x["cut_frames"] for x in chapters) == 6741, "movie coverage")
    labels, records = [[x for x in table(k, report["inputs"]) if x["root"] == FAMILY and
                        x["primary_animation"] in chosen] for k in ("events", "components")]
    waves, sources = requests(pins, direct, table, chapters, geo.keyed(labels, "primary_animation"), records,
                              [x for x in local(components) if x["event"] in chosen], oggs, binary)
    return chapters, waves, sources, selected, packs, off, inventory, unused


def span(n, waves):
    check(n > 0 and len(waves) == 2, "expected two leaf events")
    ends = []
    for wave in waves:
        check(wave.shape == (len(wave), 2) and np.isfinite(wave).all(), "invalid source")
        nz = np.flatnonzero((wave != 0).any(axis=1))
        check(len(nz), "empty source")
        ends.append(int(nz[-1])+1)
    frames = max(n, (max(ends)+SPF-1)//SPF)
    return frames, max(0, max(ends)-n*SPF)


def clock(n, loop, stop):
    check(0 < loop < n <= stop, "invalid interval")
    seq = cz.br.movie_clock([0, n-1]*3+[-1], [0, 3, 1], n, loop, stop)
    check(seq == list(range(n))+[loop+i % (n-loop) for i in range(stop-n)], "different LP schedule")
    return seq


def audio_mix(chapters, waves):
    pcm = np.zeros((N*SPF, 2), "<f4")
    pos, records = 0, []
    for c in chapters:
        event, n = c["event"], c["cut_frames"]
        pair = ["1515", c["request"]]
        size, over = span(n, [waves[k] for k in pair])
        check(over == TAILS.get(event, 0), "unexpected nonzero tail")
        c.update(start_frame=pos, end_frame_exclusive=pos+size, editorial_tail=size-n, overrun=over)
        for k in pair:
            data = waves[k]
            used = min(size*SPF, len(data))
            check(not np.any(data[used:]) and pos+size <= N, "cutting audio")
            pcm[pos*SPF:pos*SPF+used] += data[:used]
            records.append(dict(event=event, request=k, start_sample=pos*SPF, samples=len(data),
                                used=used, exact_zero_omitted=len(data)-used))
        pos += size
    peak = float(np.abs(pcm).max())
    # Float Vorbis reconstruction is not clipped to +/-1. Keep both original waves.
    bound = max(float(np.abs(waves["1515"]).max()) + float(np.abs(waves[k]).max()) for k in REQ[1:])
    check(pos == N and 0 < peak <= bound+1e-6 and len(records) == 20, "invalid effect program")
    gain = min(1., .8/peak)
    pcm *= gain
    check(np.isfinite(pcm).all() and .0 < np.abs(pcm).max() <= .800001, "post-gain overload")
    return pcm, records, dict(raw_peak=peak, gain=gain, pcm_sha256=sha(pcm))


def movie(stream, offsets, x):
    n = int(x["frames"])
    raw = audit.silent.raw(stream, offsets, "patch", x)
    frame, ids, opaque, sfa = audit.fidelity.patch.decode_pair(raw, n)
    check(opaque == n and sfa == (0 if x["name"] == BG else n+2), "mask or embedded stream differs")
    nonzero, digest = 0, ""
    if sfa:
        buf = subprocess.check_output([*cz.old.FF, "-xerror", "-i", "pipe:0", "-map", "0:a:0", "-ar",
                                       "48000", "-ac", "2", "-f", "f32le", "-"], input=raw, timeout=45)
        check(len(buf) == n*SPF*8 and np.isfinite(np.frombuffer(buf, "<f4")).all(), "embedded stream")
        nonzero = int(np.count_nonzero(np.frombuffer(buf, "<f4")))
        digest = sha(buf)
    return frame, ids, dict(name=x["name"], identity=x["identity"], raw_sha256=x["raw_sha256"], frames=n,
                            unique=len(set(ids)), opaque=opaque, yuv_sha256=sha(frame), sfa_packets=sfa,
                            sfa_nonzero=nonzero, sfa_pcm_sha256=digest, use_embedded=False)


def video(chapters, selected, packs, off):
    check(off == "CRIMANA_AUDIO_TRACK_OFF", "do not choose an audio stream by loudness")
    path, offsets = packs["patch"]
    rows, keys = [], {}
    film = np.empty((N, audit.legacy.Y*3//2), np.uint8)
    with path.open("rb") as stream:
        _, _, bg = movie(stream, offsets, selected[BG])
        rows.append(bg)
        for c in chapters:
            name, a, b = c["name"], c["start_frame"], c["end_frame_exclusive"]
            loop, n = c["loop"], c["cut_frames"]
            main, head, info = movie(stream, offsets, selected[name])
            tail, rest, lp = movie(stream, offsets, selected[name+"_lp"])
            check(len(main) == loop and len(tail) == n-loop and len(set(rest)) == len(rest), "wrong source pair")
            seq = clock(n, loop, b-a)
            film[a:a+loop] = main
            film[a+loop:b] = tail[np.array(seq[loop:])-loop]
            keys[c["event"]] = head+rest
            c.update(first_pass_sha256=sha(film[a:a+n]), display_sha256=sha(film[a:b]),
                     ordinal_sha256=sha(np.asarray(seq, "<i4")), same_as_loop_start=bool(head[-1] == rest[0]))
            rows.extend((info, lp))
            del main, tail
    pairs = [dict(left=a, right=b, shared=len(set(keys[a]) & set(keys[b])),
                  smaller=min(len(keys[a]), len(keys[b]))) for a, b in combinations(keys, 2)]
    check(len(pairs) == 45 and all(x["shared"] < x["smaller"] for x in pairs)
          and len(set(c["first_pass_sha256"] for c in chapters)) == 10 and
          sum(bool(x["sfa_nonzero"]) for x in rows) == 11, "duplicate or unknown clip")
    return film, rows, pairs


def build(root):
    pins = {}
    chapters, waves, sounds, selected, packs, off, scopes, unused = evidence(root, pins)
    pcm, tracks, levels = audio_mix(chapters, waves)
    film, rows, pairs = video(chapters, selected, packs, off)
    state = dict(family=FAMILY, whole_family=False, selector=2, choices=20, distinct=10, frames=N,
                 native_cut_frames=6741, editorial_frames=N-6741, seconds=N/30, original_movies=21,
                 raw_nonzero_sfa_excluded=11, movie_audio=off, max_shared=max(p["shared"] for p in pairs),
                 scope=Counter(x["scope"] for x in scopes), missing_bindings=60, missing_names=6,
                 archive_only_sources=len(unused), audio_samples=len(pcm), voice_requests=0, event_effects=20,
                 film_sha256=sha(film), **levels, user_approved=False, upload=False, runtime_exact=False,
                 audio_policy="SE leaves only; embedded Mana track disabled; listening still required")
    out = audit.legacy.br.speech.previous.policy.outputs(state, pins, SCOPE=scopes, UNPLACED=unused, SOUND=sounds,
                            TRACKS=tracks, CHAPTERS=chapters, MOVIES=rows, PAIRS=pairs)
    return out, film, pcm, chapters, state


def examine(root):
    return build(root)[0]


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
