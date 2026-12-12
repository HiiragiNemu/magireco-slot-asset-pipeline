"""Restore ac0005's event-level title SE without changing the v252 picture."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from .build_native416_authoritative_longform_review_hub import (
    file_sha256, probe_media, validate_media_contract, write_json,
)
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values


SCHEMA = "magireco-ac0005-title-audio-revision-v1"
KEYS = {"ac0005_001": "*LcFELU7", "ac0005_002": "*LcFZLad"}
FRAMES, RATE, SE_SAMPLES = 1300, 48000, 236471
SAMPLES = FRAMES * RATE // 30
RELATIVE = Path("video/ac0005_调整屋会谈完整章节_标题音效修正__none.mp4")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verified(binding):
    path = Path(binding["path"])
    require(path.is_file() and file_sha256(path) == binding["sha256"], f"input drift: {path}")
    return path


def rows(path, field, value):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [r for r in csv.DictReader(stream) if r[field] == value]


def check_event_tables(routes, events, sounds, components, reqdata, se_name):
    require(len(routes) == 2 and {
        (x["kind"], x["row_index"], x["selector_raw"], x["scene_name"], x["code_ascii_le"])
        for x in routes if x["route_status"] == "ok"
    } == {("4", str(i), "0", event, key) for i, (event, key) in enumerate(KEYS.items())},
            "DirInfo route drift")
    require(len(events) == 2 and {
        (x["primary_animation"], x["event_key"], x["sound_request_ids"], x["audio_component_count"])
        for x in events
    } == {("ac0005_001", KEYS["ac0005_001"], "679", "1"), ("ac0005_002", KEYS["ac0005_002"], "", "0")},
            "event sound set drift")
    require(len(sounds) == len(components) == len(reqdata) == 1, "unexpected sound multiplicity")
    s, c, d = sounds[0], components[0], reqdata[0]
    require(all(x["event_key"] == KEYS["ac0005_001"] and x["primary_animation"] == "ac0005_001"
                and x["ogg_name"] == se_name and x["duration_ms"] == "4926"
                and x["ogg_duration_match"] == "yes" for x in (s, c)), "title component identity")
    require(s["request_id"] == c["parent_request_id"] == c["leaf_request_id"] == d["request_id"]
            == d["reqdata_ref_id_a"] == "679" and s["sound_code"] == c["leaf_sound_code"] == "2300"
            and c["start_ms"] == "0" and c["smz_matches_leaf_request"] == "yes"
            and c["smz_media"] == s["smz_media"] == d["smz_media"]
            and c["reqdata_type"] == d["reqdata_type"] == "6"
            and d["reqdata_count"] == "1", "request, media or event-global start drift")


def preflight(plan):
    require(plan["schema"] == SCHEMA, "wrong revision plan")
    p = {k: verified(v) for k, v in plan["inputs"].items()}
    m, qa, snap = (load(p[k]) for k in ("visual_manifest", "visual_qa", "visual_plan"))
    require(m["family"] == snap["family"] == "ac0005" and m["audio_profile"] == "no_bgm"
            and Path(m["output"]["path"]).samefile(p["video"])
            and [c["frames"] for c in m["canonical_timeline"]] == [100, 1200]
            and qa["status"] == "PASS" and qa["video_frames"] == FRAMES
            and qa["decoded_audio_peak"] == 0 and not qa["failed_checks"]
            and Path(qa["output"]).samefile(p["video"]), "v252 visual authority drift")
    require(len(snap["authority"]) == 2, "missing draw order or route authority")
    for item in snap["authority"]:
        verified(item)
    check_event_tables(rows(p["routes"], "base_name", "ac0005"),
                       *(rows(p[k], "root", "ac0005") for k in ("events", "sounds", "components")),
                       rows(p["reqdata"], "request_id", "679"), p["se"].name)
    build_id, buses = read_sound_divide_values(p["binary"], {2300})
    require(VOLUME_BUS[buses[2300]] == "SE", "sound 2300 is not on SE bus")
    return p, build_id


def ff(*args):
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", *map(str, args)],
                          check=True, stdout=subprocess.PIPE).stdout


def audio(path):
    pcm = ff("-i", path, "-map", "0:a:0", "-ar", RATE, "-ac", "2", "-f", "f32le", "-")
    return np.frombuffer(pcm, dtype="<f4").reshape(-1, 2)


def frames(path):
    return ff("-i", path, "-map", "0:v:0", "-f", "framehash", "-hash", "sha256", "-")


def chapters(path):
    cmd = ["ffprobe", "-v", "error", "-of", "json", "-show_chapters", str(path)]
    return json.loads(subprocess.check_output(cmd))["chapters"]


def check_audio(reference, decoded):
    require(len(reference) == SE_SAMPLES and SAMPLES <= len(decoded) < SAMPLES + 1024,
            "audio sample count drift")
    # Compare both channels at zero delay; check the decay separately across the 100f edit.
    def similarity(lo, hi):
        a, b = reference[lo:hi].astype(float), decoded[lo:hi].astype(float)
        return float(np.sum(a * b) / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-18))
    score, tail = similarity(0, SE_SAMPLES), similarity(160000, SE_SAMPLES)
    peak = float(np.max(np.abs(decoded[SE_SAMPLES + 2048:])))
    require(score > 0.98 and tail > 0.90 and peak < 0.0001, "SE identity, tail or silence drift")
    return {"zero_delay_similarity": score, "decay_similarity": tail, "trailing_peak": peak}


def verify_output(p, out):
    probe = probe_media(out)
    expected = dict(load(p["visual_manifest"])["output"], frame_count=FRAMES)
    validate_media_contract(expected, probe, "ac0005")
    before, after = frames(p["video"]), frames(out)
    require(before == after and sum(not row.startswith(b"#") for row in before.splitlines()) == FRAMES,
            "decoded video/timestamp drift")
    require(chapters(p["video"]) == chapters(out) and len(chapters(out)) == 2, "chapter drift")
    require(not np.any(audio(p["video"])), "unexpected pre-existing audio")
    metrics = check_audio(audio(p["se"]), audio(out))
    return {**metrics, "video_framehash_sha256": hashlib.sha256(after).hexdigest().upper(),
            "unchanged_frames": FRAMES, "unchanged_chapters": 2}, probe


def build(plan_path, *, publish=False, verify=False):
    plan = load(plan_path)
    root = Path(plan["output_root"])
    p, build_id = preflight(plan)
    if verify:
        old = load(root / "PRODUCTION_VERIFICATION.json")
        qa, probe = verify_output(p, root / RELATIVE)
        require(old["media"][0]["sha256"] == file_sha256(root / RELATIVE)
                and old["plan"]["sha256"] == file_sha256(plan_path)
                and old["checks"] == qa and old["media"][0]["probe_sha256"] == probe["probe_sha256"],
                "published verification drift")
        return "PASS_REOPEN ac0005 frames=1300 SE=679 chapter_count=2"
    require(not root.exists(), "immutable output already exists")
    if not publish:
        return "PASS_PREFLIGHT ac0005 rows=2 event=ac0005_001 request=679 sound=2300 bus=SE start_ms=0"
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=root.name + ".staging-") as tmp:
        stage = Path(tmp)
        out = stage / RELATIVE
        out.parent.mkdir()
        # The 100-frame edit is not an audio stop. Carry the original SE decay into the main.
        ff("-n", "-i", p["video"], "-i", p["se"], "-map", "0:v:0", "-map", "1:a:0",
           "-map_chapters", "0", "-c:v", "copy", "-c:a", "aac", "-ar", RATE, "-ac", 2,
           "-b:a", "160k", "-af", f"apad=whole_len={SAMPLES},atrim=end_sample={SAMPLES}",
           "-movflags", "+faststart", out)
        qa, probe = verify_output(p, out)
        for key in ("video", "se"):
            verified(plan["inputs"][key])
        record = {
            "schema": SCHEMA, "family": "ac0005", "status": "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
            "plan": {"path": str(plan_path.resolve()), "sha256": file_sha256(plan_path)},
            "strict_no_bgm": True, "child_local_only_timing_leak_count": 0,
            "blocked_p16_p17_p18_leak_count": 0, "source_media_modified": False,
            "bilibili_uploaded": False, "native_single_session_claimed": False,
            "source_video_sha256": plan["inputs"]["video"]["sha256"],
            "event_audio": {"event": "ac0005_001", "event_key": KEYS["ac0005_001"],
                            "request_id": 679, "sound_id": 2300, "bus": "SE", "start_ms": 0,
                            "source_samples": SE_SAMPLES, "slot_build_id": build_id,
                            "tail_policy": "editorial: preserve whole SE over the cut; not a runtime stop claim"},
            "checks": qa, "media": [{"path": str(root / RELATIVE), "edition": "none",
                                      "sha256": file_sha256(out), **probe,
                                      "human_status": "HUMAN_PLAYBACK_REQUIRED"}],
        }
        write_json(stage / "PRODUCTION_VERIFICATION.json", record)
        (stage / "READY").write_text("HUMAN_PLAYBACK_REQUIRED\n", encoding="ascii")
        stage.rename(root)
    return f"PASS_CANDIDATE {root} {qa}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(build(args.plan, publish=args.publish, verify=args.verify))
