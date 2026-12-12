"""Edit existing ac4913 clips into one all-results review, never a native session.

No emulator, patches, synthetic frames or speech. Reject unexpected extra layers,
unverified aliases, non-silent embedded audio and anything outside the four SE.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from zipfile import ZipFile

import numpy as np

from . import build_ac4001_standby_material as st
from .audit_ac0101_native416_evidence import check, load
from .audit_native416_dispatch_clock import due_tick
from .audit_native416_parent_callbacks import motion_key, read_sound_divide_values, VOLUME_BUS
from .audit_native416_slot_collisions import read_tables, validate_leaf
from .build_ac0005_title_audio_revision import audio, verified, chapters
from .build_ac4901_z2d_loop_authority import scene_frame_at
from .build_native416_authoritative_longform_review_hub import (
    probe_media, file_sha256, write_json, validate_media_contract,
)
from .measure_native416_overlap_audio import match_position
from .rebuild_native416_sample_clock import packets, clean


PLAN = Path(__file__).with_name("series_proposals") / "ac4913_countdown_v303_20261212.json"
PLAN_SHA = "A5DA6DF7106F35300B9D2BE155B6835E8CB83623ED1B258DD8051455F21928F0"
GROUP_SHA = "3E3785FE24C56D527DDCB93FA3C6E8A5004F8009D8C500128BD902AEBCFE904B"
KIND = "countdown_all_results"
FAMILY = "ac4913"
TITLE = "AT倒计时：发展、WIN与麻美告知"
FILENAME = "AT倒计时_发展_WIN与麻美告知_ac4913__none.mp4"
KEYS = ("@o$vD@+3", "@o$v4aWs", "@o$vPq%b", "@o$vpO9S", "@o$vhM@K", "@o$vc5*F")
EVENTS = tuple(f"ac4913_{i:03d}" for i in range(1, 7))
PREFIX = "ac4913_at_cntdown_lev_"
COMMON = PREFIX + "cmn"
OUTCOMES = tuple(PREFIX + x + "_LP" for x in ("hat", "uichan", "tkmami"))
# (leaf request, sound ID, raw ms). This is not a request-number range.
RESULTS = ((419, 1005, 6015), (424, 1010, 6007), (434, 1027, 6007))
MUSIC = ((226, 551, 6653), (228, 553, 6956), (231, 556, 7028))
SE_LENGTHS = {8700: 289180, 1005: 126002, 1010: 197484, 1027: 182020}
EDITS = (0, 120, 260, 444, 619)
SPF = 1600
PIXELS = 416 * 232
GAIN = 0.55


def check_components(rows):
    expected = {(KEYS[2*i], 1857+i, *leaf) for i in range(3)
                for leaf in ((1855, 8700, 0), RESULTS[i], MUSIC[i])}
    actual = {(r["event_key"], int(r["parent_request_id"]), int(r["leaf_request_id"]),
               int(r["leaf_sound_code"]), int(r["start_ms"])) for r in rows}
    check(len(rows) == 9 and actual == expected, "ac4913 missing, duplicate or unaccounted sound")


def check_layer(layer, lo, hi):
    m = layer["movie_resource"]
    ref = layer["z2d_reference"]
    check(ref.endswith(".dgm") and ref == m["movie_name"] == layer["authored_layer_reference"]
          and layer["start_frame"] == m["start_frame"] == lo
          and layer["end_frame_inclusive"] == m["end_frame_inclusive"] == hi-1
          and m["time_remap_frame"] == 0x7ffffff and m["movie_flag"] == 0
          and layer["position"] == layer["pivot"] == [512, 288] and layer["rotation"] == 0
          and layer["scale"] == [1, 1] and layer["opacity"] == layer["final_scale"] == 1
          and [layer["layer_width"], layer["layer_height"]] == [1024, 576]
          and layer["authored_blend_enum"] == 0 and layer["effective_renderer_state"] == 1,
          "unexpected ac4913 transform, timing or movie reference")
    return ref[:-4]


def resolve_hosts(files, apk):
    binary = files["binary"]
    with ZipFile(apk) as pack:
        gb, gi, zb, zi = (pack.read("assets/"+k+".bin") for k in ("gdb", "gdb_add", "z2d", "z2d_add"))
    starts = struct.unpack("<292I", gi)
    chunk = gb[starts[124]:starts[125]]
    check(st.gd.read_scene_group_names(binary)[124] == FAMILY and st.digest(chunk) == GROUP_SHA,
          "unexpected GDB")
    group = st.gd.parse_group_chunk(chunk)
    routes = sorted((r for r in st.rows(files["routes"]) if r["base_name"] == FAMILY),
                    key=lambda r: (int(r["row_index"]), int(r["selector_raw"])))
    events = [r for r in st.rows(files["events"]) if r["root"] == FAMILY or r["event_key"] in KEYS]
    pres = group["type2_presentations"]
    check(len(routes) == len(events) == len(pres) == len(group["type3_records"]) == 6, "event coverage")
    names = st.z2.read_native_relative_name_table(binary, st.z2.NAME_TABLE_OFFSET, st.z2.NAME_COUNT)
    _, blend, _ = st.lay.validate_exact_binary(binary)
    edges = [r for r in st.rows(files["edges"]) if r["family_root"] == FAMILY]
    check(len(edges) == 7, "unexpected edge set")
    sources, cells = {}, []
    for i, route in enumerate(routes):
        scene, code = EVENTS[i], KEYS[i]
        row, alias = divmod(i, 2)
        frames = 130 if alias else 250
        ev, = (r for r in events if r["event_key"] == code)
        check((route["kind"], route["row_index"], route["selector_raw"], route["event_info_index"],
               route["code_ascii_le"], route["scene_name"], route["route_status"])
              == ("124", str(row), str(alias*4), str(5346+i), code, scene, "ok")
              and ev["root"] == FAMILY and ev["main_animations"] == ev["primary_animation"] == scene
              and ev["sound_request_ids"] == ("" if alias else str(1857+row))
              and int(ev["sound_count"]) == 1-alias and ev["control_commands"] == "[]"
              and not any(ev[k] for k in ("overlays", "markers", "subtitle_texts")), "event mismatch")
        parent, = (p for p in pres if p["name"] == scene)
        link, = parent["scene_references"]
        rec = group["type3_records"][link["type3_ordinal"]]
        check(rec["name"] == link["target_name"] == scene and rec["scene_start_frame"] == 0
              and not link["instance_offset_frames"] and link["target_frame_count"] == rec["frame_count"]
              == frames, "parent timing")
        blob = chunk[rec["offset"]:rec["offset"]+rec["total_size"]]
        refs = [n.decode() for n in re.findall(rb"([A-Za-z0-9_]+)\.z2d\x00", blob)]
        check(refs == ([OUTCOMES[row]] if alias else [COMMON, OUTCOMES[row]]), "alias host mismatch")
        keys = []
        for host in refs:
            idx = names.index(host)
            lo, hi = struct.unpack_from("<II", zi, idx*4)
            data = zb[lo:hi]
            head = st.lay.parse_z2d_header(data)
            common = host == COMMON
            size = 120 if common else 130
            first = 0 if alias or common else 120
            last = first + size-1
            key = motion_key(blob, host+".z2d", size)
            check(b"reqSound" not in data and b"JM_" not in data
                  and head["filename"] == host+".z2d" and head["frame_rate"] == 30
                  and head["scene_start_frame"] == 0 and head["scene_frame_count"] == size
                  and head["scene_end_frame_inclusive"] == size-1
                  and head["scene_loop_frame"] == (0 if common else 65)
                  and key and key["fields"] == [first, last]*3+[-1]
                  and key["flags"] == ([0, 2, 0] if common else [0, 3, 1]), "motion or callback drift")
            keys.append(dict(host=host, **key))
            if host in sources:
                continue
            dgms = [q["dgm_name"]+".dgm" for q in edges if q["z2d_name"] == host]
            layers, _ = st.lay.resolve_movie_layer_resources(
                data, blend_state_table=blend, manifest_dgm_references=dgms)
            spans = [(0, 120)] if common else [(0, 65), (65, 130)]
            movies = [check_layer(layer, *span) for layer, span in zip(layers, spans, strict=True)]
            check([n+".dgm" for n in movies] == dgms, "movie order or edges drift")
            sources[host] = dict(z2d_index=idx, sha256=st.digest(data), loop=head["scene_loop_frame"],
                                 movies=movies, intervals=spans)
        cells.append(dict(row=row, selector=4*alias, event=scene, code=code, frames=frames,
                          visual_alias_of=EVENTS[i-1] if alias else None, keys=keys))
    return dict(group_sha256=GROUP_SHA, hosts=sources, cells=cells)


def soundtrack(files, apk):
    links = [r for r in st.rows(files["components"]) if r["root"] == FAMILY]
    check_components(links)
    leaves = [r for r in st.rows(files["event_se"]) if r["family"] == FAMILY]
    check(len(leaves) == 9, "coverage disagreement")
    slots, requests, _ = read_tables(apk, files["reqdata"])
    _, buses = read_sound_divide_values(files["binary"], {int(r["leaf_sound_code"]) for r in links})
    oggs = load(files["ogg"])
    pcm, proof = {}, []
    for item in links:
        p, index, leaf, ms, sid = (int(item[k]) for k in ("parent_request_id", "reqdata_index",
                                                          "leaf_request_id", "start_ms", "leaf_sound_code"))
        music = sid not in SE_LENGTHS
        w = requests[p][index]
        row, = (q for q in leaves if int(q["parent_request"]) == p and int(q["request"]) == leaf)
        channel = 49 if music else (2 if sid == 8700 else 3)
        check(len(requests[p]) == 3 and (w[0], w[2], w[3], w[4], w[18], w[20])
              == (channel, 1, ms, 0, 2, leaf) and validate_leaf(requests, slots, p, leaf, ms, sid) == channel+1
              and row["event"] == item["primary_animation"] == EVENTS[2*(p-1857)]
              and row["event_key"] == item["event_key"] and row["ogg_name"] == item["ogg_name"]
              and row["bus"] == VOLUME_BUS[buses[sid]] == ("BGM" if music else "SE")
              and (int(row["start_ms"]), int(row["sound_id"])) == (ms, sid)
              and not item["subtitle_text"] and item["smz_matches_leaf_request"] == "yes"
              and item["ogg_duration_match"] == "yes", "request, Ogg or bus drift")
        binding = oggs[row["ogg_name"]]
        proof.append(dict(parent=p, leaf=leaf, sid=sid, channel=channel, ms=ms, tick=due_tick(ms),
                          bus=row["bus"], included=not music, source=binding))
        if not music and sid not in pcm:
            pcm[sid] = audio(verified(binding))
            check(len(pcm[sid]) == binding["samples_48000"] == SE_LENGTHS[sid], "SE duration")
    check(set(pcm) == SE_LENGTHS.keys() and len({q["source"]["sha256"] for q in proof if q["included"]}) == 4,
          "inconsistent common SE")
    return pcm, proof


def decode_movie(raw, count):
    streams = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate",
         "-of", "json", "-"], input=raw))["streams"]
    check([s["codec_type"] for s in streams] in (["video", "video"], ["video", "video", "audio"])
          and all((s["width"], s["height"], s["r_frame_rate"]) == (416, 232, "30/1") for s in streams[:2]),
          "unexpected package stream")
    if len(streams) == 3:
        samples = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-xerror", "-i", "-", "-map", "0:a", "-f", "f32le", "-"], input=raw)
        check(len(samples) == count*SPF*8 and not np.frombuffer(samples, "<f4").any(), "non-silent embedded audio")
    alpha = st.decode(raw, "0:v:1")
    check(len(alpha) == alpha.count(255) == count*PIXELS, "non-opaque package alpha")
    yuv = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-xerror", "-i", "-", "-map", "0:v:0", "-vf", "vflip",
         "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], input=raw)
    return np.frombuffer(yuv, np.uint8).reshape(count, PIXELS*3//2)


def pictures(plan, files, hosts):
    official, _ = st.extract_filename_table(files["binary"])
    catalog = [r for r in st.rows(files["catalog"]) if r["group"] == FAMILY]
    cri = Path(plan["cri"])
    offsets = st.cri.read_offsets(cri, files["index"])
    names = [name for h in hosts.values() for name in h["movies"]]
    check(len(catalog) == len(plan["sources"]) == len(set(names)) == len(names) == 7, "clip coverage")
    decoded, hashes = {}, {}
    with cri.open("rb") as stream:
        for src in plan["sources"]:
            name, idx, count = src["name"], src["index"], src["frames"]
            row, = (r for r in catalog if r["official_name"] == name)
            check(row["package"] == "main" and idx == int(row["package_index"]) and name == official[idx]
                  and count == int(row["frame_count"]) == (120 if name == hosts[COMMON]["movies"][0] else 65)
                  and str(verified(src)) == row["durable_media_path"], "unbound catalog media")
            lo, hi = st.cri.slice_bounds(offsets, idx)
            stream.seek(lo)
            raw = stream.read(hi-lo)
            check(st.digest(raw) == src["raw_sha256"], "package movie drift")
            decoded[name] = decode_movie(raw, count)
            hashes[name] = st.digest(decoded[name])
    check(set(decoded) == set(names) and len(set(hashes.values())) == 7, "duplicate/missing movie")
    return {k: np.concatenate([decoded[n] for n in h["movies"]]) for k, h in hosts.items()}, hashes


def frame_map(count):
    """First pass in full, then only the authored LP to support the editorial sound tail."""
    check(130 <= count < 195, "unbounded LP tail")
    return [scene_frame_at(event_frame=f, key_start_frame=0, scene_start_frame=0,
                           scene_end_frame_inclusive=129, scene_loop_frame=65, motion_mode=3)
            for f in range(count)]


def compose(hosts, pcm):
    # Split the common request exactly at the common picture boundary. Its whoosh
    # suffix is local to each distinct reveal. The countdown itself plays once.
    intro = 120*SPF
    video = [hosts[COMMON]]
    sound = [pcm[8700][:intro]]
    edits = []
    for i, (host, (_, sid, ms)) in enumerate(zip(OUTCOMES, RESULTS, strict=True)):
        start = due_tick(ms)*800-intro
        suffix = pcm[8700][intro:]
        count = max(130, (max(len(suffix), start+len(pcm[sid]))+SPF-1)//SPF)
        check(EDITS[i+2]-EDITS[i+1] == count and start == 96800, "result timing drift")
        mix = np.zeros((count*SPF, 2), dtype="<f4")
        mix[:len(suffix)] += suffix
        mix[start:start+len(pcm[sid])] += pcm[sid]
        sound.append(mix)
        video.append(hosts[host][frame_map(count)])
        edits.append(dict(host=host, interval=list(EDITS[i+1:i+3]), lp_tail=count-130,
                          sid=sid, result_start_sample=EDITS[i+1]*SPF+start, samples=len(pcm[sid])))
    track = np.concatenate(sound)*GAIN
    check(len(track) == EDITS[-1]*SPF and np.max(np.abs(track)) < .95, "length or headroom")
    return np.concatenate(video), track, edits


def check_export(path, video, track, pcm, edits):
    media = probe_media(path)
    validate_media_contract(media, media, FAMILY)
    check(media["frame_count"] == len(video) == EDITS[-1], "frame count")
    clock = packets(path, EDITS[-1])
    check(clean(clock) and clock["end_error_samples"] == 0, "packet sample drift")
    ch = chapters(path)
    check(len(ch) == 4 and [round(float(c["start_time"])*30) for c in ch] == list(EDITS[:-1])
          and [round(float(c["end_time"])*30) for c in ch] == list(EDITS[1:]), "chapter boundaries")
    yuv = np.frombuffer(st.decode(path, fmt="yuv420p"), np.uint8).reshape(video.shape)
    errors = [float(np.abs(a[:PIXELS].astype(np.int16)-b[:PIXELS]).mean()) for a, b in zip(video, yuv)]
    check(max(errors) < 4 and np.mean(errors) < 1.7, "source order or quality")
    recovered = audio(path)
    check(len(track) <= len(recovered) < len(track)+1024 and np.max(np.abs(recovered)) < 1, "AAC duration/peak")
    recovered = recovered[:len(track)]
    match = {8700: match_position(pcm[8700], recovered, 0)}
    for entry in edits:
        sid = entry["sid"]
        match[sid] = match_position(pcm[sid], recovered, entry["result_start_sample"])
    check(all(m and not m["lag"] and m["cosine"] > .97 for m in match.values()), f"SE lag: {match}")
    a, b = track.astype(float), recovered.astype(float)
    sim = (a*b).sum(0)/np.sqrt((a*a).sum(0)*(b*b).sum(0))
    check(np.min(sim) > .99, "stereo mix drift")
    return media, dict(clock=clock, chapters=ch, source_lags=match, stereo_cosine=sim.tolist(),
                       mae_mean=float(np.mean(errors)), mae_max=max(errors), decoded_peak=float(np.max(np.abs(b))))


def render(out, video, track, pcm, evidence):
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="ac4913_work_") as tmp:
        folder = Path(tmp)
        stage = folder/"release"
        stage.mkdir()
        target, raw, meta = stage/FILENAME, folder/"audio.f32", folder/"chapters.txt"
        track.tofile(raw)
        titles = ["倒计时", "发展", "WIN", "麻美告知"]
        meta.write_text(";FFMETADATA1\n"+"".join(
            f"[CHAPTER]\nTIMEBASE=1/30\nSTART={EDITS[i]}\nEND={EDITS[i+1]}\ntitle={title}\n"
            for i, title in enumerate(titles)), encoding="utf-8", newline="\n")
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-n", "-f", "rawvideo", "-pix_fmt", "yuv420p",
                        "-video_size", "416x232", "-framerate", "30", "-i", "-", "-f", "f32le", "-ar", "48000",
                        "-ac", "2", "-i", str(raw), "-f", "ffmetadata", "-i", str(meta), "-map", "0:v",
                        "-map", "1:a", "-map_chapters", "2", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
                        "-c:a", "aac", "-b:a", "192k", "-movie_timescale", "48000", "-video_track_timescale",
                        "15360", "-movflags", "+faststart", str(target)], input=video.tobytes(), check=True)
        media, qa = check_export(target, video, track, pcm, evidence["edits"])
        item = dict(edition="none", path=str(out/FILENAME), sha256=file_sha256(target), **media)
        record = dict(schema="ac4913_countdown_v1", family=FAMILY, media=[item], evidence=evidence, checks=qa,
                      status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_playback_required=True,
                      audio_profile="no_bgm", source_media_modified=False, strict_no_bgm=True,
                      native_presentation_approved=False, publication_approved=False)
        proof = stage/"PRODUCTION_VERIFICATION.json"
        write_json(proof, record)
        digest = file_sha256(proof)
        (stage/"SHA256SUMS.txt").write_text(f"{item['sha256']}  {target.name}\n{digest}  {proof.name}\n",
                                            encoding="utf-8")
        check(not out.exists(), "immutable output already exists")
        stage.rename(out)
    check(file_sha256(out/proof.name) == digest and file_sha256(out/FILENAME) == item["sha256"],
          "published hash drift")
    print(item, digest, qa["source_lags"], qa["stereo_cosine"], qa["mae_max"])


def validate_group(group, record):
    """Keep the editor's hold separate from native timing or human acceptance."""
    proof, qa = record["evidence"], record["checks"]
    media, = record["media"]
    check(group["family"] == record["family"] == FAMILY and group["evidence"]["kind"] == KIND
          and group["review_group_id"] == "ac4913_countdown_v303"
          and group["content_type"] == "gameplay_effect" and group["event_container_count"] == 6
          and group["unique_complete_presentation_count"] == 3
          and group["audio_profile"] == record["audio_profile"] == "no_bgm"
          and record["schema"] == "ac4913_countdown_v1" and record["strict_no_bgm"] is True
          and record["publication_approved"] is record["native_presentation_approved"] is False
          and record["human_playback_required"] is True and proof["device_sample_proven"] is False
          and proof["plan_sha256"] == PLAN_SHA and proof["group_sha256"] == GROUP_SHA
          and group["media"] == [media] and media["edition"] == "none"
          and media["frame_count"] == EDITS[-1]
          and [c["event"] for c in proof["cells"]] == list(EVENTS)
          and [c["visual_alias_of"] for c in proof["cells"]] == [None, EVENTS[0], None, EVENTS[2], None, EVENTS[4]]
          and len(set(proof["yuv_sha256"].values())) == 7 and proof["common_split_sample"] == 192000,
          "ac4913 coverage or status")
    expected = {(1857+i, *leaf, bus, include) for i in range(3)
                for leaf, bus, include in (((1855, 8700, 0), "SE", True),
                                           (RESULTS[i], "SE", True), (MUSIC[i], "BGM", False))}
    check(len(proof["cues"]) == 9 and expected == {
        (q["parent"], q["leaf"], q["sid"], q["ms"], q["bus"], q["included"]) for q in proof["cues"]
    }, "ac4913 bus or sound set")
    for i, (host, edit) in enumerate(zip(OUTCOMES, proof["edits"], strict=True)):
        sid = RESULTS[i][1]
        check(edit == dict(host=host, interval=list(EDITS[i+1:i+3]), lp_tail=EDITS[i+2]-EDITS[i+1]-130,
                           sid=sid, result_start_sample=EDITS[i+1]*SPF+96800, samples=SE_LENGTHS[sid]),
              "ac4913 result edit")
    check(clean(qa["clock"]) and not qa["clock"]["end_error_samples"]
          and set(map(int, qa["source_lags"])) == set(SE_LENGTHS)
          and all(m["lag"] == 0 and m["cosine"] > .97 for m in qa["source_lags"].values())
          and min(qa["stereo_cosine"]) > .99 and qa["mae_max"] < 4 and qa["mae_mean"] < 1.7,
          "ac4913 export QA")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render", action="store_true", help="default verifies the complete edit without writing")
    args = parser.parse_args()
    check(file_sha256(PLAN) == PLAN_SHA, "plan drift")
    plan = load(PLAN)
    out = Path(plan["out"])
    check(not args.render or not out.exists(), "immutable output already exists")
    files = {k: verified(v) for k, v in plan["inputs"].items()}
    apk = Path(plan["apk"])
    proof = resolve_hosts(files, apk)
    pcm, cues = soundtrack(files, apk)
    hosts, hashes = pictures(plan, files, proof["hosts"])
    video, track, edits = compose(hosts, pcm)
    proof.update(plan_sha256=PLAN_SHA, inputs=plan["inputs"], sources=plan["sources"], yuv_sha256=hashes,
                 cues=cues, edits=edits, gain=GAIN, common_split_sample=120*SPF,
                 editorial_policy="One countdown; all three outcomes; selector 4 aliases; authored LP for SE tail only. "
                 "Common SE suffix per outcome. Default 60Hz projection, not device phase or native hold length.",
                 device_sample_proven=False)
    print("Preflight:", len(proof["cells"]), "cells;", len(hashes), "movies;", len(video), "frames;",
          len(track), "samples;", "peak", float(np.max(np.abs(track))))
    if args.render:
        render(out, video, track, pcm, proof)


if __name__ == "__main__":
    main()
