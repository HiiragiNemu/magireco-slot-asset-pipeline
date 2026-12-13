"""Reconcile all six ac0931 selectors to original CRI movies, parent callbacks and lossless EOS bounds."""
import argparse
from itertools import combinations
from pathlib import Path
import struct
import subprocess

import numpy as np

from . import audit_native416_alias_and_tail_scope as tails
from . import audit_native416_challenge_projection as proj
from . import audit_native416_story_ordinals as audit
from . import repair_native416_limiter_clock as limit
from .audit_final_media_history import check, sha

geo, history, sc, cz = audit.geo, audit.history, proj.sc, audit.cz
OUT = "ac0931_six_intros_v413_20261213"
V323 = "84CE65FDB6BC874E84BB0165940CD7921CECE2FD156657B271B83C2A7C71D383"
COVER = "native416_review_coverage_v342_20261213"
V342 = "29E08BB8D6F46FCE6E808BDBEF3D1D8AACEDCBA1AB98E41A54CAC2061BC4CCF8"
FAMILY = "ac0931"
SPF, CUT, FRAMES = 1600, 599, 630
N, SAMPLES = 6*FRAMES, 6*FRAMES*SPF
OLD = "material_collections_v36_native416_review_20260726/ac0931_uwasa_battle_intros_v1"
TOOL = Path(__file__).resolve().parent
PROFILE = "C7A7D0566062D16EC36CDEE11BB56078E5C7D1421FBC0512771F9310A8B720CD"


def bound_route(row):
    # v255 resolved_events is an older production index, not the event table.
    old = (row["resolved_events"], row["resolved_source_count"])
    scene = row["scene_name"]
    if scene == "ac0931_004":
        return (old == ("", "0") and row["row_index"] == "3" and row["event_info_index"] == "3083"
                and row["code_hex"] == "0x75546a257075634f" and row["code_ascii_le"] == "Ocup%jTu")
    return old == (scene, "1")


def evidence(root, pins):
    directs = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    def table(name):
        ref = directs["inputs"][name]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    dirs = [x for x in table("routes") if x["kind"] == "52"]
    dirs.sort(key=lambda x: int(x["row_index"]))
    check([int(x["row_index"]) for x in dirs] == list(range(6)) and
          all(x["base_name"] == FAMILY and x["route_status"] == "ok" and
              x["selector_raw"] == "0" and bound_route(x) for x in dirs), "wrong routes")
    cuts, hosts, events, extra = geo.readback(root, pins, sc.OUT, cz.V320,
                                             ["CUTS.csv", "HOSTS.csv", "EVENTS.csv", "SECONDARY.csv"])
    families, components, oggs = geo.readback(root, pins, COVER, V342,
                                              ["FAMILIES.csv", "EVENT_COMPONENTS.csv", "OGG_SOURCES.json"])
    fam, = [x for x in families if x["family"] == FAMILY]
    check((fam["static_native_sources"], fam["event_BGM"], fam["route_rows"], fam["event_codes"]) ==
          ("6", "0", "6", "6") and not any(x["family"] == FAMILY for x in extra), "additional effects or music")
    layers, db, packs = audit.sources(root, pins)
    movie = geo.keyed([x for x in layers if x["family"] == FAMILY], "event")
    check({x["identity"] for x in movie.values()} == {k for k, x in db.items() if x["owner"] == FAMILY}
          and len(set(x["identity"] for x in movie.values())) == 6, "incomplete movie inventory")
    events, cuts, se, calls = [geo.keyed([x for x in rows if x["family"] == FAMILY], "event")
                               for rows in (events, cuts, components, directs["callbacks"])]
    check(all(set(cat) == {x["scene_name"] for x in dirs} for cat in (movie, events, cuts, se, calls)),
          "unmatched events")
    samples, = geo.readback(root, pins, tails.OUT, V323, ["AUDIO.csv"])
    bound = [x for x in samples if x["event"] in events]
    check(len(bound) == 12, "unexpected audio count")
    labels = geo.keyed([x for x in table("requests") if x["request_id"] in {a["request"] for a in bound}],
                       "request_id")
    cb = geo.keyed([x for x in table("callbacks") if x["z2d_name"] in {v["host"] for v in calls.values()}],
                   "z2d_name")
    binary, _ = geo.native(root, pins)
    data, states, names = geo.archives(root, pins, binary)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    fresh, _ = proj.gdp.build_report(binary=binary, apk=Path(directs["apk"]))
    check(project == fresh, "different project")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    build, buses = limit.mix.read_sound_divide_values(binary, {3300} | {v["sound_id"] for v in calls.values()})
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and len(buses) == 7, "sound table")
    roster, tracks = [], []
    for row in dirs:
        e = row["scene_name"]
        event, cut, layer, voice, effect = events[e], cuts[e], movie[e], calls[e], se[e]
        check(event["routes"] == row["row_index"]+":0" and event["key"] == row["code_ascii_le"] and
              event["info"] == row["event_info_index"] and event["code"] == row["code_hex"] and
              not event["secondary"] and not event["control"] and not event["overlays"], "route drift")
        p = int(cut["address"], 16)
        raw = data["gdb"][p:p+8+struct.unpack_from("<I", data["gdb"], p+4)[0]]
        check(cut["role"] == "primary" and cut["cut_offset"] == "0" and
              sha(raw) == cut["sha256"] == voice["type3_sha256"] and cut["address"] == voice["type3_address"]
              and int(cut["cut_frames"]) == voice["parent_frames"] == CUT, "missing direct cut")
        children = {x[0]: x for x in sc.site_rows(raw, names, data["z2d"], data["z2d_add"], states, {})}
        hh = geo.keyed([v for v in hosts if v["event"] == e], "host")
        tree = proj.hierarchy(raw, e, CUT, slots, hh)
        check([x[0]["index"] for x in tree] == [5, 35] and
              set(hh) == set(children) == {layer["host"], voice["host"]}, "unverified sibling")
        for slot, _, h, nd, _ in tree:
            name = h["host"]
            _, chunk, items, head, digest, shift, motion, state, special = children[name]
            tr = proj.tr.parent._node_transform(nd, instance_offset_frames=0)
            check(digest == h["sha256"] and state == "STRUCTURAL_KEY" and shift == 0 and not special
                  and not head["scene_loop_frame"] and tr["enabled"] == 1 and tr["translation"] == [0, 0]
                  and tr["scale"] == [1, 1] and tr["anchor_offset"] == [0, 0] and
                  tr["rotation_degrees"] == dict(mode="static", value=0) and
                  tr["opacity"] == dict(mode="static", value=1) and slot["stored_opacity"] == 1 and
                  slot["render_buffer_target"] == 0, "unknown layer or transform")
            if slot["index"] == 5:
                view = [slot["effective_viewport"][k] for k in ("left", "top", "width", "height")]
                _, _, origin = proj.viewport_origin(view, tr["translation"])
                pic, = items
                res = pic["movie_resource"]
                check(name == layer["host"] and motion["fields"] == [0, 629]*3+[-1] and
                      motion["flags"] == [0, 1, 1] and head["scene_frame_count"] == FRAMES and
                      proj.rectangle(pic, origin)[1] == [0, 0, 416, 232] and pic["effective_renderer_state"] == 1
                      and pic["opacity"] == 1 and res["movie_name"] == layer["source"]+".dgm" and
                      (res["start_frame"], res["end_frame_inclusive"], res["time_remap_frame"], res["movie_flag"])
                      == (0, 629, 134217727, 0) and h["calls"] == "0", "not the full native picture")
            else:
                tag = cb[name]
                check(not items and name == voice["host"] and voice["motion"] == motion and
                      voice["predicted_frame"] == 1 and voice["bus"] == "VOICE" and
                      motion["fields"] == [1, 30]*3+[-1] and motion["flags"] == [0, 2, 0] and
                      h["calls"] == "1" and chunk.count(b"\x08reqSound\x00") == 1 and
                      str(sc.cb.base.callback_id(chunk, tag)) == voice["request"] and
                      tag["smz_media"] == labels[voice["request"]]["first_smz_media"] and
                      tag["sound_code_name"] == labels[voice["request"]]["code_name"] and
                      int(tag["sound_resource_id"]) == voice["sound_id"], "voice not parent-bound")
        check(effect["request"] == effect["parent_request"] == "932" and effect["bus"] == "SE"
              and effect["event_key"] == event["key"] and effect["start_ms"] == "0" and
              effect["sound_id"] == "3300", "background SE")
        start = int(row["row_index"])*FRAMES
        profile = db[layer["identity"]]
        check(layer["source"] == profile["name"] and profile["frames"] == "630" and
              (layer["width"], layer["height"]) == ("416", "232"), "media resolution")
        roster.append(dict(event=e, row=int(row["row_index"]), key=event["key"], cut_sha256=sha(raw), first=start,
                           event_info=event["info"], v255_resolved=row["resolved_source_count"],
                           end=start+FRAMES, identity=layer["identity"], name=profile["name"],
                           raw_sha256=profile["raw_sha256"], request=voice["request"], voice_host=voice["host"],
                           voice_node_sha256=hh[voice["host"]]["sha256"], label=labels[voice["request"]]["code_name"]))
        for req, bus, frame, sid, asset in (
                ("932", "SE", 0, 3300, oggs[effect["ogg_name"]]),
                (voice["request"], "VOICE", 1, voice["sound_id"], directs["sources"][voice["request"]])):
            x, = [x for x in bound if x["event"] == e and x["request"] == req]
            check(asset["path"] == x["path"] and asset["sha256"] == x["sha256"] and
                  int(x["samples"]) == asset.get("samples_48000", asset.get("samples")) and
                  x["bus"] == limit.mix.VOLUME_BUS[buses[sid]] == bus and int(x["frame"]) == frame and
                  (bus == "SE" or Path(x["path"]).name == cb[voice["host"]]["ogg_name"]), "wrong audio source")
            tracks.append(dict(event=e, request=req, sound_id=sid, bus=bus, local_frame=frame,
                               global_frame=start+frame, samples=int(x["samples"]), path=x["path"], sha256=x["sha256"]))
    return roster, tracks, db, packs


def zero_tail(wave, offset, cut=CUT*SPF, end=FRAMES*SPF):
    check(wave.ndim == 2 and wave.shape[1] == 2 and 0 <= offset < cut <= end and
          np.isfinite(wave).all(), "invalid clock or audio")
    nz = np.flatnonzero((wave != 0).any(1))
    check(len(nz) and int(nz[-1])+offset < cut, "genuine signal beyond cut or silent recording")
    return dict(first_signal=int(nz[0])+offset, last_signal=int(nz[-1])+offset,
                margin=cut-int(nz[-1])-offset-1, samples_over_cut=max(0, offset+len(wave)-cut),
                zero_omitted=max(0, offset+len(wave)-end))


def mix_audio(tracks, pins):
    pcm = np.zeros((SAMPLES, 2), dtype="<f4")
    rows = []
    for x in tracks:
        p = Path(x["path"])
        history.link(pins, p, x["sha256"])
        samples = sc.cb.base.ogg_samples(p.read_bytes())
        wave = limit.audio(p)
        check(samples == len(wave) == int(x["samples"]), "unverified Vorbis tail")
        local = int(x["local_frame"])*SPF
        pos = int(x["global_frame"])*SPF
        info = zero_tail(wave, local)
        use = samples-info["zero_omitted"]
        check((pos-local) % (FRAMES*SPF) == 0 and 0 <= pos <= SAMPLES-use and
              not np.any(wave[use:]), "invalid offset or nonzero truncation")
        pcm[pos:pos+use] += wave[:use]
        rows.append(dict(**x, **info, samples_used=use, pcm_sha256=sha(wave)))
    peak = float(np.abs(pcm).max())
    check(np.isfinite(peak) and peak > 0, "invalid program mix")
    gain = min(1., .8/peak)
    pcm *= gain
    return pcm, rows, dict(raw_peak=peak, gain=gain, pcm_sha256=sha(pcm))


def picture(item, db, packs):
    profile = db[item["identity"]]
    name = item["identity"].split(":")[0]
    path, index = packs[name]
    check(profile["raw_sha256"] == item["raw_sha256"], "changed picture")
    with path.open("rb") as stream:
        raw = audit.silent.raw(stream, index, name, profile)
    yuv, ids, opaque, sfa = audit.fidelity.patch.decode_pair(raw, FRAMES)
    check(opaque == FRAMES, "requires a composition plan")
    if sfa:
        sound = subprocess.check_output([*cz.old.FF, "-xerror", "-i", "pipe:0", "-map", "0:a:0",
                                         "-ar", "48000", "-ac", "2", "-f", "f32le", "-"], input=raw, timeout=30)
        check(sfa == 632 and len(sound) == FRAMES*SPF*8 and not np.any(np.frombuffer(sound, "<f4")),
              "nonzero or incomplete embedded audio")
    return yuv, ids, sfa


def old_material(root, pins, roster, db):
    folder = root/OLD
    old = geo.pinned(pins, folder/"material_collection_manifest.json", PROFILE)
    plan = geo.pinned(pins, TOOL/"material_collection_plans/ac0931_uwasa_battle_intros_v1.json",
                      "B63012EB67D31C17B71D9434426A892EEB6A79D5B78B607B9F2DF44A552B01A2")
    path = Path(old["output"])
    history.link(pins, path, old["output_sha256"])
    check(old["covered_events"] == plan["covered_events"] and old["duration_ms"] == 105000 and
          old["expected_audio_state"] == "digital_silence" and not old["publishable"] and
          old["clip_count"] == len(old["sources"]) == 5, "old scope changed")
    for x, e in zip(old["sources"], old["covered_events"], strict=True):
        item, = [y for y in roster if y["event"] == e]
        check(x["official_name"] == item["name"] and x["source_sha256"] == db[item["identity"]]["mp4_sha256"],
              "different old identity")
    gap = [x["event"] for x in roster if x["event"] not in old["covered_events"]]
    check(gap == ["ac0931_004"], "not the missing fourth event")
    return gap


def audit_six(root):
    pins = {}
    roster, tracks, db, packs = evidence(root, pins)
    gap = old_material(root, pins, roster, db)
    _, audio, mix = mix_audio(tracks, pins)
    rows, ids = [], {}
    for x in roster:
        yuv, keys, sfa = picture(x, db, packs)
        ids[x["event"]] = keys
        rows.append(dict(**x, unique=len(set(keys)), tail_only=len(set(keys[CUT:])-set(keys[:CUT])),
                         raw_audio_packets=sfa, decoded_sha256=sha(yuv), pairs_sha256=sha("".join(keys).encode())))
    pairs = [dict(a=a, b=b, shared=len(set(ids[a]) & set(ids[b])), same_clock=sum(x == y for x, y in
                  zip(ids[a], ids[b], strict=True))) for a, b in combinations(ids, 2)]
    check(len(pairs) == 15 and max(x["same_clock"] for x in pairs) < CUT and
          len({x["raw_sha256"] for x in rows}) == 6 and len({x["sha256"] for x in audio}) == 7 and
          sum(bool(x["raw_audio_packets"]) for x in rows) == 2, "different sequence inventory")
    summary = dict(family=FAMILY, scope="SLOT_STORY_GAMEPLAY_INTROS_NOT_CLEAN_STORY", frames=N, seconds=N/30,
                   chapter_frames=FRAMES, native_parent=CUT, native_single_session=False, approved=False,
                   publishable=False, old_material_omitted=gap, required_caption_requests=[x["request"] for x in rows],
                   max_shared_picture_pairs=max(x["shared"] for x in pairs), parent_tail_frames=6*(FRAMES-CUT),
                   distinct_tail_sum=sum(x["tail_only"] for x in rows), audio_samples=SAMPLES, **mix,
                   min_margin_samples=min(x["margin"] for x in audio), zero_omitted=sum(x["zero_omitted"] for x in audio),
                   clipped_nonzero=0, new_sound_guesses=0)
    return audit.legacy.br.speech.previous.policy.outputs(summary, pins, CHAPTERS=rows, TRACKS=audio, PAIRS=pairs)


def run(root, mode):
    folder, out = root/OUT, audit_six(root)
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
