"""Verify ac4001's three independent clocks; expose all source frames as material only."""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from . import extract_gfdirection_scene_group_authority as gd
from . import extract_named_z2d_chunks_from_apk as z2
from . import extract_selected_cri_usm_argb_authority as cri
from . import extract_z2d_movie_layer_blend_authority as lay
from .extract_crivideo_filename_table_authority import extract_filename_table
from .build_native416_authoritative_longform_review_hub import file_sha256, probe_media, write_json

PLAN = Path(__file__).parent / "series_proposals/ac4001_standby_material_v284_20261212.json"
TITLE = "普通待机画面_五段素材全收录_ac4001"
EVENT = "ac4001_001"
KEY = "3NzQ!tFr"
GROUP_SHA = "FC8D5A5BCBDD35DAA20999FBE8D5475094538B1FCEB62CF110A1DA722EE0E0C7"
CHILD_SHA = "528C19DCE1E0D2D6E009A3B78D6CEAD0ABA3DBC1DF78C71D4F04D1C7C0CB037B"
FULL = [240, 250, 240, 239, 250]
CUTS = [0, 240, 480, 720, 959, 1199]
STARTS = [0, 240, 490, 730, 969, 1219]


def check(value, error):
    if not value:
        raise ValueError(error)


def digest(data):
    return sha256(data).hexdigest().upper()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def check_silence(inputs):
    events = [r for r in rows(inputs["events"]) if r["root"] == "ac4001" or r["event_key"] == KEY]
    check(len(events) == 1 and events[0]["event_key"] == KEY and events[0]["main_animations"] == EVENT
          and events[0]["sound_count"] == "0" and events[0]["control_commands"] == "[]"
          and events[0]["overlay_count"] == "0", "changed event composition")
    for name in ("components", "z2d_sound_callbacks", "subtitle_z2d_catalog",
                 "subtitle_event_timeline", "event_sound_timeline"):
        check(not any("ac4001" in str(r) or KEY in str(r) for r in rows(inputs[name])),
              f"unexpected audio/subtitle: {name}")


def check_layers(layers, names):
    check(len(layers) == len(names) == 5 and len(set(names)) == 5, "incomplete movie set")
    result = []
    for i, (layer, name) in enumerate(zip(layers, names, strict=True)):
        lo, hi = CUTS[i:i+2]
        movie = layer["movie_resource"]
        check(layer["z2d_reference"] == movie["movie_name"] == name + ".dgm"
              and layer["start_frame"] == movie["start_frame"] == lo
              and layer["end_frame_inclusive"] == movie["end_frame_inclusive"] == hi-1
              and movie["time_remap_frame"] == 0x7ffffff and movie["movie_flag"] == 0,
              "movie reference, interval or remap changed")
        check(layer["position"] == layer["pivot"] == [512, 288] and layer["rotation"] == 0
              and layer["scale"] == [1, 1] and layer["opacity"] == layer["final_scale"] == 1
              and [layer["layer_width"], layer["layer_height"]] == [1024, 576]
              and layer["authored_blend_enum"] == 0 and layer["effective_renderer_state"] == 1,
              "unexpected movie transform")
        result.append(dict(name=name, authored=[lo, hi], source_used=[0, hi-lo],
                           source_only_tail_frames=FULL[i]-(hi-lo), material=STARTS[i:i+2]))
    return result


def authority(plan):
    inputs = {k: Path(v["path"]) for k, v in plan["inputs"].items()}
    for key, path in inputs.items():
        check(file_sha256(path) == plan["inputs"][key]["sha256"], f"input drift: {key}")
    binary = inputs["binary"]
    check(file_sha256(binary) == cri.SLOT_BINARY_SHA256, "wrong application")
    route, = [r for r in rows(inputs["routes"]) if r["base_name"] == "ac4001"]
    check([route[k] for k in ("kind", "row_index", "selector_raw", "event_info_index",
                              "code_ascii_le", "scene_name", "route_status")]
          == ["105", "0", "0", "4798", KEY, EVENT, "ok"], "route drift")
    check_silence(inputs)
    with ZipFile(plan["apk"]) as apk:
        def section(name, index):
            lo, hi = struct.unpack_from("<II", apk.read(f"assets/{name}_add.bin"), 4*index)
            with apk.open(f"assets/{name}.bin") as fp:
                fp.seek(lo)
                return fp.read(hi-lo)
        group = section("gdb", 105)
        child = section("z2d", 2406)
    check(digest(group) == GROUP_SHA and digest(child) == CHILD_SHA, "compiled scene drift")
    presentation, scene = gd.parse_group_chunk(group)["records"][2:4]
    check(presentation["name"] == scene["name"] == EVENT and presentation["presentation_frame_count"] == 100
          and presentation["scene_references"] == [dict(type3_ordinal=0, instance_offset_frames=0,
                                                       target_name=EVENT, target_frame_count=100)]
          and scene["scene_start_frame"] == 0 and scene["scene_end_frame_inclusive"] == 99,
          "default parent interval mismatch")
    record = group[scene["offset"]:scene["offset"]+scene["total_size"]]
    check("待機ステージ_通常画面".encode() in record and b"ac4001_001_c01.z2d" in record
          and struct.unpack_from("<7f", record, 0x258) == (0, 1198)*3+(-1,)
          and record[0x274:0x277] == bytes([0, 2, 1]), "scene link mismatch")
    names = [s["name"] for s in plan["sources"]]
    check(z2.read_native_relative_name_table(binary, z2.NAME_TABLE_OFFSET, z2.NAME_COUNT)[2406]
          == names[0], "Z2D table drift")
    header = lay.parse_z2d_header(child)
    check(header["filename"] == names[0] + ".z2d" and header["scene_start_frame"] == 0
          and header["scene_frame_count"] == 1199 and header["frame_rate"] == 30
          and header["scene_loop_frame"] == 0, "Z2D clock drift")
    catalog = [r for r in rows(inputs["catalog"]) if r["group"] == "ac4001"]
    official, _ = extract_filename_table(binary)
    check(len(catalog) == 5, "changed catalog coverage")
    for i, (src, row) in enumerate(zip(plan["sources"], catalog, strict=True)):
        check(src["index"] == int(row["package_index"]) == 3834+i and row["package"] == "main"
              and src["name"] == row["official_name"] == official[3834+i]
              and src["path"] == row["durable_media_path"] and int(row["frame_count"]) == FULL[i],
              "unbound catalog media")
    edges = [r["dgm_name"] + ".dgm" for r in rows(inputs["edges"]) if r["family_root"] == "ac4001"]
    check(sorted(edges) == sorted(n + ".dgm" for n in names), "unexpected edge set")
    _, blends, _ = lay.validate_exact_binary(binary)
    layers, _ = lay.resolve_movie_layer_resources(child, blend_state_table=blends, manifest_dgm_references=edges)
    return dict(event=EVENT, key=KEY, group_sha256=GROUP_SHA, child_sha256=CHILD_SHA,
                parent_default_frames=100, child_first_pass_frames=1199,
                material_frames=1219, native_hold_duration="UNRESOLVED",
                decode_rule="libGameProc CZ2DElemMovie::GetDecodeFrame 0x43537b0..0x43537d8: "
                            "remap 0x7ffffff -> max(0, frame-layer_start)",
                half_open_intervals=check_layers(layers, names))


def packets(path, count):
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_data_hash", "sha256",
        "-show_entries", "packet=pts,duration,data_hash:stream=extradata_hash,time_base,codec_name,width,height,r_frame_rate",
        "-of", "json", str(path)]))
    stream, = data["streams"]
    check([stream[k] for k in ("codec_name", "width", "height", "r_frame_rate", "time_base")]
          == ["h264", 416, 232, "30/1", "1/15360"] and stream["extradata_hash"].lower()
          == "sha256:010ae00d17a36eb95a7dde74179112b5de08ffe07cda062446e09dc2799745a2", "format drift")
    video = data["packets"]
    check(sorted(p["pts"] for p in video) == list(range(0, count*512, 512))
          and all(p["duration"] == 512 for p in video), "missing or irregular frames")
    return [p["data_hash"] for p in video]


def decode(source, stream="0:v:0", fmt="gray"):
    pipe = isinstance(source, bytes)
    command = ["ffmpeg", "-v", "error", "-xerror", "-i", "-" if pipe else str(source), "-map", stream]
    command += (["-f", "s16le"] if fmt == "audio" else
                ["-fps_mode", "passthrough", "-pix_fmt", fmt, "-f", "rawvideo"])
    return subprocess.check_output(command+["-"], input=source if pipe else None)


def frame_hashes(path, count):
    block = 416*232*3//2
    data = memoryview(decode(path, fmt="yuv420p"))
    check(len(data) == block*count, "decoded length mismatch")
    return [digest(data[start:start+block]) for start in range(0, len(data), block)]


def sources(plan):
    offsets = cri.read_offsets(Path(plan["cri"]), Path(plan["inputs"]["index"]["path"]))
    frames, hashes, checks = [], [], []
    for src, n in zip(plan["sources"], FULL, strict=True):
        path = Path(src["path"])
        check(file_sha256(path) == src["sha256"], "durable source drift")
        start, end = cri.slice_bounds(offsets, src["index"])
        with Path(plan["cri"]).open("rb") as fp:
            fp.seek(start)
            raw = fp.read(end-start)
        check(digest(raw) == src["raw_sha256"], "CRI slice drift")
        alpha = decode(raw, "0:v:1")
        check(alpha.count(255) == len(alpha) == 416*232*n, "non-opaque source")
        color = np.frombuffer(decode(raw), np.uint8).reshape((n, 232, 416))
        ref = np.frombuffer(decode(path), np.uint8).reshape(color.shape).astype(np.int16)
        mae = np.abs(ref-color[:, ::-1, :]).mean(axis=(1, 2))
        check(mae.mean() < 3 and mae.mean() < np.abs(ref-color).mean(), "wrong source or orientation")
        hashes.extend(packets(path, n))
        frames.extend(frame_hashes(path, n))
        checks.append(dict(**src, frames=n, alpha=255, vflip_gray_mae=round(float(mae.mean()), 5)))
    check(len(set(frames)) == len(frames) == 1219, "duplicate decoded material")
    return checks, hashes, frames


def assemble(stage, checks):
    dest = stage / "video" / (TITLE + ".mp4")
    dest.parent.mkdir()
    with TemporaryDirectory(dir=stage) as tmp:
        playlist = Path(tmp) / "media.ffconcat"
        metadata = Path(tmp) / "chapters.txt"
        entries, chapters = ["ffconcat version 1.0"], [";FFMETADATA1"]
        for i, row in enumerate(checks):
            path = Path(row["path"]).as_posix()
            check(not any(c in path for c in "'\r\n"), "unsafe playlist path")
            entries += [f"file '{path}'", f"duration {row['frames']/30:.9f}"]
            chapters += ["[CHAPTER]", "TIMEBASE=1/30", f"START={STARTS[i]}",
                         f"END={STARTS[i+1]}", "title=" + row["name"]]
        playlist.write_text("\n".join(entries)+"\n", encoding="utf-8")
        metadata.write_text("\n".join(chapters)+"\n", encoding="utf-8")
        subprocess.run(["ffmpeg", "-v", "error", "-n", "-xerror", "-f", "concat", "-safe", "0",
                        "-auto_convert", "0", "-i", str(playlist), "-f", "ffmetadata", "-i", str(metadata),
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "2:a:0",
                        "-map_chapters", "1", "-c:v", "copy", "-c:a", "aac", "-b:a", "96k",
                        "-af", "atrim=end_sample=1950400,asettb=1/48000,asetpts=N",
                        "-movflags", "+faststart", "-movie_timescale", "48000", str(dest)], check=True)
    return dest


def verify(path, final, plan, info, checks, hashes, frames):
    check(packets(path, 1219) == hashes and frame_hashes(path, 1219) == frames,
          "packet or decoded frame sequence mismatch")
    meta = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_chapters",
                                               "-show_streams", "-of", "json", str(path)]))
    for ch, row, start, end in zip(meta["chapters"], checks, STARTS[:-1], STARTS[1:], strict=True):
        check(ch["tags"]["title"] == row["name"] and abs(float(ch["start_time"])-start/30) < .001
              and abs(float(ch["end_time"])-end/30) < .001, "chapter boundary mismatch")
    audio, = [s for s in meta["streams"] if s["codec_type"] == "audio"]
    pcm = decode(path, "0:a:0", "audio")
    check(audio["time_base"] == "1/48000" and audio["duration_ts"] == 1950400
          and 1950400 <= len(pcm)//4 < 1951424 and not any(pcm), "unexpected audio content or length")
    probe = probe_media(path)
    check(probe["audio_channels"] == 2 and probe["audio_codec"] == "aac"
          and probe["audio_sample_rate"] == 48000 and probe["frame_count"] == 1219, "probe mismatch")
    return dict(schema="ac4001_material_v1", family="ac4001", title=TITLE, audio_profile="silent",
                status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", strict_no_bgm=True,
                human_playback_required=True, publication_approved=False, native_presentation_approved=False,
                source_media_modified=False, bilibili_uploaded=False, evidence=info, sources=checks,
                plan_sha256=file_sha256(PLAN), inputs=plan["inputs"], unique_frames=1219,
                packet_sequence_sha256=digest("".join(hashes).encode()),
                decoded_sequence_sha256=digest("".join(frames).encode()), silent_samples=1950400,
                media=[dict(edition="material", path=str(final), sha256=file_sha256(path), **probe)])


def run(mode):
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    root = Path(plan["out"])
    dest = root / "ac4001"
    final = dest / "video" / (TITLE + ".mp4")
    if mode == "build":
        check(not root.exists(), "preserve existing release")
    info = authority(plan)
    checks, hashes, frames = sources(plan)
    if mode == "preflight":
        print("PASS 5 sources, 1219 unique frames; authored 1199; parent 100; material only")
        return
    filename = "PRODUCTION_VERIFICATION.json"
    if mode == "verify":
        saved = json.loads((dest / filename).read_text(encoding="utf-8"))
        check(saved == verify(final, final, plan, info, checks, hashes, frames), "published evidence drift")
    else:
        with TemporaryDirectory(dir=root.parent, prefix=".ac4001-") as tmp:
            stage = Path(tmp) / "ac4001"
            stage.mkdir()
            path = assemble(stage, checks)
            saved = verify(path, final, plan, info, checks, hashes, frames)
            write_json(stage / filename, saved)
            check(not root.exists(), "concurrent release")
            root.mkdir()
            stage.rename(dest)
    print(mode, file_sha256(dest / filename), saved["media"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["preflight", "build", "verify"], required=True)
    run(parser.parse_args().mode)
