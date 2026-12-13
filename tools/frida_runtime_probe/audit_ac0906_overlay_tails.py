"""Determine the six distinct small-Kyubey overlays, parent clock and exact nonzero tails."""
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import struct
import subprocess

import numpy as np

from . import audit_ac0931_six_intros as six
from . import audit_native416_entry_effects as effects
from .audit_final_media_history import check, sha

geo, history, proj, sc, cz = six.geo, six.history, six.proj, six.sc, six.cz
OUT = "ac0906_overlay_tails_v417_20261213"
FAMILY = "ac0906"


def paired(routes, events):
    cells = {}
    for row in routes:
        e = row["scene_name"]
        n = int(row["row_index"])
        obj = events[e]
        check(row["base_name"] == FAMILY and obj["kind"] == row["kind"] == "31" and
              obj["code"] == row["code_hex"] and obj["info"] == row["event_info_index"] and
              obj["key"] == row["code_ascii_le"] and row["resolved_events"] == e and
              row["resolved_source_count"] == "1" and row["route_status"] == "ok" and
              not any(obj[k] for k in ("control", "secondary", "overlays")) and n not in cells and
              0 <= n < 12 and int(row["selector_raw"]) == n//6, "unexpected branch or event")
        cells[n] = e
    check(set(cells) == set(range(12)) and set(cells.values()) == set(events) and len(events) == 6 and
          all(cells[n] == cells[n+6] and events[cells[n]]["routes"] == f"{n}:0|{n+6}:1"
              for n in range(6)), "unproven selector alias")
    return [cells[n] for n in range(6)]


def clocks(wave, frame, movie, cut):
    check(wave.ndim == 2 and wave.shape[1] == 2 and 0 <= frame < movie <= cut and
          np.isfinite(wave).all(), "invalid recording")
    a = frame*six.SPF
    active = np.flatnonzero((wave != 0).any(1))
    check(len(active) > 0, "silent source")
    end = int(active[-1])+1+a
    def after(bound):
        return float(np.max(np.abs(wave[bound*six.SPF-a:]), initial=0))
    return dict(start_sample=a, first_signal=a+int(active[0]), end_file=a+len(wave), end_signal=end,
                signal_frames=(end+1599)//1600, past_movie=max(0, end-movie*1600), peak_after_movie=after(movie),
                past_cut=max(0, end-cut*1600), peak_after_cut=after(cut), pcm_sha256=sha(wave))


def decoder_origin(request, total, decoded, frames):
    """Record a nonzero first PTS without inventing silence or moving a callback."""
    check(frames, "missing decoder frames")
    cursor = frames[0]["pts"]
    check(cursor == (128 if request == "8227" else 0), "unexpected decoder origin")
    # Record ffprobe's transient 448-sample PTS discrepancy on the 576-to-128
    # transition. Require the next packet to recover exactly without padding.
    switches = 0
    for i, row in enumerate(frames):
        check(row["nb_samples"] > 0, "empty decoded frame")
        if row["pts"] != cursor:
            check(0 < i < len(frames)-1 and row["pts"] == cursor+448 and
                  frames[i-1]["nb_samples"] in (576, 1024) and row["nb_samples"] == 576 and
                  frames[i+1]["nb_samples"] == 128 and frames[i+1]["pts"] == cursor+576,
                  "unexplained decoded PTS discontinuity")
            switches += 1
        cursor += row["nb_samples"]
    check(cursor == total and total-decoded == frames[0]["pts"], "unaccounted samples")
    return frames[0]["pts"], switches


def independent_decode(request, path, count, wave):
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "frame=pts,nb_samples:stream=time_base,sample_rate,duration_ts",
        "-of", "json", str(path)], timeout=30))
    stream, = probe["streams"]
    check(stream["sample_rate"] == "48000" and stream["time_base"] == "1/48000" and
          stream["duration_ts"] == count, "wrong time base")
    origin, switches = decoder_origin(request, count, len(wave), probe["frames"])
    # Same demuxer, two decoder implementations. This is not the game's audio mixer.
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-c:a", "libvorbis",
        "-i", str(path), "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-f", "f32le", "-"], timeout=30)
    second = np.frombuffer(raw, "<f4").reshape(-1, 2)
    check(wave.shape == second.shape, "decoder duration changed")
    error = float(np.abs(second-wave).max())
    check(error < 1e-5, "decoder alignment changed")
    return dict(request=request, file=str(path), ogg_samples=count, first_pts=origin,
                decoded_samples=len(wave), pts_transients=switches, pcm_sha256=sha(wave),
                libvorbis_sha256=sha(second), max_difference=error)


def tree(cut, group, slots, archives):
    packed, states, stems = archives
    p = int(cut["address"], 16)
    raw = packed["gdb"][p:p+8+struct.unpack_from("<I", packed["gdb"], p+4)[0]]
    check(sha(raw) == cut["sha256"] and cut["role"] == "primary" and cut["cut_offset"] == "0" and
          cut["event"] == cut["cut"] == cut["scene"], "wrong parent")
    rows = proj.hierarchy(raw, cut["event"], int(cut["cut_frames"]), slots, group, layout=((8, 1), (35, len(group)-1)))
    sites = {x[0]: x for x in sc.site_rows(raw, stems, packed["z2d"], packed["z2d_add"], states, {})}
    check(sites.keys() == group.keys(), "unknown child")
    for slot, _, h, node, _ in rows:
        name = h["host"]
        _, _, items, header, digest, _, key, status, special = sites[name]
        check(h["sha256"] == digest and key["fields"] == json.loads(h["fields"]) and
              key["flags"] == json.loads(h["flags"]) == [0, 2, 0] and
              status == "STRUCTURAL_KEY" and not special and header["scene_loop_frame"] == 0 and
              key["fields"] == [int(h["start"]), int(h["start"])+header["scene_frame_count"]-1]*3+[-1],
              "unbound host clock")
        if slot["index"] == 8:
            transform = proj.tr.parent._node_transform(node, instance_offset_frames=0)
            z, = items
            check(transform["enabled"] and transform["translation"] == transform["anchor_offset"] == [0, 0]
                  and transform["scale"] == [1, 1] and transform["opacity"] == {"mode": "static", "value": 1}
                  and transform["rotation_degrees"] == {"mode": "static", "value": 0} and
                  slot["stored_viewport_ltrb"] == [128, 0, 1152, 576] and slot["stored_opacity"] == 1
                  and proj.rectangle(z, [128, 0])[1] == [0, 0, 416, 232] and
                  z["effective_renderer_state"] == 1 and z["opacity"] == 1 and
                  z["movie_resource"]["movie_flag"] == 0 and z["start_frame"] == int(h["start"]) == 0
                  and int(h["calls"]) == 0, "changed native composition")
        else:
            check(not items and int(h["calls"]) == 1, "unexpected caption host")
    return sites


def audit(root):
    pins = {}
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    def table(name):
        ref = direct["inputs"][name]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    cuts, hosts, events = geo.readback(root, pins, sc.OUT, cz.V320, ["CUTS.csv", "HOSTS.csv", "EVENTS.csv"])
    components, ogg = geo.readback(root, pins, six.COVER, six.V342, ["EVENT_COMPONENTS.csv", "OGG_SOURCES.json"])
    ledger, = geo.readback(root, pins, six.tails.OUT, six.V323, ["AUDIO.csv"])
    layers, db, packs = six.audit.sources(root, pins)
    def scoped(rows):
        return geo.keyed([x for x in rows if x["family"] == FAMILY], "event")
    events, cuts, layers, se = map(scoped, (events, cuts, layers, components))
    ordered = paired([x for x in table("routes") if x["kind"] == "31"], events)
    check(set(cuts) == set(events) == set(layers) == set(se) and
          {x["identity"] for x in layers.values()} == {k for k, v in db.items() if v["owner"] == FAMILY},
          "incomplete sources")
    binary, _ = geo.native(root, pins)
    archives = geo.archives(root, pins, binary)
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    calls = [x for x in direct["callbacks"] if x["family"] == FAMILY]
    callbacks = geo.keyed([x for x in table("callbacks") if x["z2d_name"] in {y["host"] for y in calls}], "z2d_name")
    _, buses = six.limit.mix.read_sound_divide_values(binary, {int(x["sound_id"]) for x in [*calls, *se.values()]})
    tracks, shots, frames, cache = [], [], {}, {}
    for event in ordered:
        h = geo.keyed([x for x in hosts if x["event"] == event], "host")
        cut, layer, bed = cuts[event], layers[event], se[event]
        children = tree(cut, h, slots, archives)
        name = layer["host"]
        movie, stop = int(layer["source_frames"]), int(cut["cut_frames"])
        visual, = children[name][2]
        ref = db[layer["identity"]]
        check(name == ref["name"] == layer["source"] and visual["movie_media_reference"] == name+".dgm"
              and visual["end_frame_inclusive"]+1 == int(layer["end"]) == movie == int(ref["frames"])
              and layer["width"] == "416" and layer["height"] == "232", "not the native clip")
        _, mask, ids, stats = effects.planes(packs, dict(ref, width=416, height=232), ref["raw_sha256"])
        check(not stats["ignored_sfa_packets"] and not (mask.min(1) == 255).any()
              and mask.max() == 255 and mask.min() == 0, "not a transparent overlay")
        frames[event] = ids
        check(bed["event_key"] == events[event]["key"] and bed["start_ms"] == "0" and
              bed["parent_request"] == bed["request"] and bed["bus"] == "SE", "not direct event SE")
        sources = [(bed["request"], int(bed["sound_id"]), 0, "SE", ogg[bed["ogg_name"]], "event")]
        voices = [x for x in calls if x["event"] == event]
        check({x["host"] for x in voices} == set(h)-{name}, "missing call")
        for voice in voices:
            host, req = voice["host"], voice["request"]
            cb, site, src = callbacks[host], children[host], direct["sources"][req]
            check(cb["function_name"] == "reqSound" and cb["sound_request_id"] == req and
                  cb["exec_frame"] == "0" and cb["sound_request_match_count"] == "1" and
                  int(cb["sound_resource_id"]) == voice["sound_id"] == src["sound_id"] and
                  cb["ogg_name"] == Path(src["path"]).name and voice["motion"] == site[6] and
                  voice["type3_sha256"] == cut["sha256"] and voice["bus"] == "VOICE" and
                  int(h[host]["start"]) == voice["predicted_frame"] == site[6]["fields"][0], "voice drift")
            sources.append((req, voice["sound_id"], voice["predicted_frame"], "VOICE", src, host))
        local = []
        for req, sid, start, bus, src, host in sources:
            x, = [row for row in ledger if row["event"] == event and row["request"] == req]
            path = Path(src["path"])
            history.link(pins, path, src["sha256"])
            if path not in cache:
                wave = six.limit.audio(path)
                count = sc.cb.base.ogg_samples(path.read_bytes())
                cache[path] = wave, count, independent_decode(req, path, count, wave)
            wave, count, decoded = cache[path]
            check(x["bus"] == bus == six.limit.mix.VOLUME_BUS[buses[sid]] and x["sha256"] == src["sha256"] and
                  x["path"] == str(path) and int(x["frame"]) == start and
                  int(x["samples"]) == count == src.get("samples", src.get("samples_48000")), "unbound audio")
            local.append(dict(event=event, request=req, host=host, sound_id=sid, frame=start, bus=bus, path=str(path),
                              sha256=x["sha256"], ogg_samples=count, decoded_samples=len(wave),
                              first_pts=decoded["first_pts"], pts_transients=decoded["pts_transients"],
                              **clocks(wave, start, movie, stop)))
        tracks.extend(local)
        shots.append(dict(event=event, selection=events[event]["routes"], host=name,
                          cut_sha256=cut["sha256"], host_sha256=h[name]["sha256"], **stats,
                          cut=stop, max_signal_end=max(x["signal_frames"] for x in local),
                          transparent_pixels=int((mask == 0).sum()), total_pixels=int(mask.size),
                          background="NO_UNDERLAY_IN_THIS_EVENT", auto_render=False))
    comparisons = [dict(left=a, right=b, different=frames[a] != frames[b],
                        shared=len(set(frames[a]) & set(frames[b]))) for a, b in combinations(ordered, 2)]
    late = [(x["event"], x["request"], x["past_cut"]) for x in tracks if x["past_cut"] and x["bus"] == "VOICE"]
    check(len(ordered) == len(frames) == 6 and all(x["different"] for x in comparisons) and
          sum(x["event"] in events for x in ledger) == len(tracks) and len(cache) == 11 and
          Counter(x["bus"] for x in tracks) == {"SE": 6, "VOICE": 10} and
          late == [("ac0906_005", "8219", 25429)], "unexpected scope")
    checks = [dict(family=FAMILY, **x[2]) for x in cache.values()]
    previous, = geo.readback(root, pins, six.OUT,
        "1689E21C68CE15AD1F8BB52B8FDE3538921223B57528BE955E8C1140D28155A5", ["TRACKS.csv"])
    for req, track in {x["request"]: x for x in previous}.items():
        path = Path(track["path"])
        history.link(pins, path, track["sha256"])
        wave = six.limit.audio(path)
        check(sha(wave) == track["pcm_sha256"], "prior source decode drift")
        details = independent_decode(req, path, int(track["samples"]), wave)
        check(not details["first_pts"], "prior recording origin changed")
        checks.append(dict(family=six.FAMILY, **details))
    check(len(checks) == 18, "not all recordings verified")
    summary = dict(family=FAMILY, selector_cells=12, unique_events=6, raw_native_clips=6,
                   native_frames=sum(map(len, frames.values())), two_decoders=len(checks),
                   max_decoder_difference=max(x["max_difference"] for x in checks),
                   se=6, voice=10, se_past_cut=sum(bool(x["past_cut"]) and x["bus"] == "SE" for x in tracks),
                   voice_past_cut=late, status="OVERLAY_NOT_STANDALONE_STORY",
                   decoder_origin_pending=sorted({x["request"] for x in tracks if x["first_pts"]}),
                   needs=["underlay context or explicit component montage", "sound lifetime at boundary",
                          "confirm decoder origin of 8227 before any mixing"],
                   observed_stop=False, media_changed=False, approved=False, upload=False)
    return six.audit.legacy.br.speech.previous.policy.outputs(summary, pins, SOURCES=shots, AUDIO=tracks,
                                                            PAIRS=comparisons, DECODERS=checks)


def run(root, mode):
    folder, out = root/OUT, audit(root)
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
