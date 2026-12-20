"""Reproduce the 15 current bilingual longform AAC payloads from stems, hashing to stdout only."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_review_dialogue_trial as trial
from . import build_ac5001_draw_collection as draw
from .audit_final_media_history import check, sha

geo, fam, stages, audio = trial.geo, trial.fam, trial.stages, trial.audio
OUT = "native416_review_audio_replay_v551_20261216"
V450 = "B6086BA7E846E2240907DC50A4C1C3744C6BA2D4B50B7B33C861A72721DB9C85"
LOW = {7, 8, 36, 37, 39}


def payload(mix, rate):
    """Match the exact AAC encoder input. The output muxer discards packets after hashing them."""
    check(rate in (192, 256) and mix.ndim == 2 and mix.shape[1] == 2 and len(mix) > 0
          and mix.dtype == np.dtype("<f4") and mix.flags.c_contiguous and np.isfinite(mix).all(),
          "expected nonempty little-endian stereo float32")
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "f32le", "-ar", "48000",
            "-ac", "2", "-i", "pipe:0", "-c:a", "aac", "-b:a", f"{rate}k",
            "-f", "hash", "-hash", "sha256", "pipe:1"]
    raw = subprocess.check_output(args, input=memoryview(mix).cast("B"), timeout=300)
    name, sep, h = raw.decode("ascii").strip().upper().partition("=")
    check(name == "SHA256" and sep and len(h) == 64 and not set(h)-set("0123456789ABCDEF"), "AAC hash")
    return h


def deliver(pins, current):
    check(Counter(z["edition"] for z in current) == {"none": 1, "ja": 1, "zh": 1}
          and len({z["aac"] for z in current}) == 1, "mixed track set")
    for item in current:
        path = Path(item["delivery"])
        geo.history.link(pins, path, item["sha256"])
        check(audio.recut.dual.cap.stream_sha(path, "a:0") == item["aac"], "changed payload")
    return current[0]["aac"]


def draw_tail(root, pins, row, mix, stems, digest):
    doc, = geo.readback(root, pins, draw.OUT, V450, [draw.META])
    prior, segs = geo.readback(root, pins, draw.draw.OUT, draw.V432, [draw.META, "SEGMENTS.csv"])
    model = doc["mix"]
    check(doc["automatic_qa"] == "PASSED" and not doc["publishable"] and not doc["human_approved"]
          and doc["strict_no_bgm"] and not model["bgm"] and model["voice"] == 1 and model["se"] == 56
          and doc["frames"] == draw.N == int(row["frames"]) and doc["source_body"] == draw.OLD
          and model["intro_gain"] == float(row["gain"]) and model["body_gain"] == prior["mix"]["gain"]
          and model["appended_audio"] == "none" and int(row["covered_frames"]) == draw.A
          and {q["aac"] for q in doc["checks"].values()} == {digest}, "different draw")
    body, _, uses = draw.cards_pcm(root, pins, segs, prior["mix"])
    count = sum(uses.values())
    uses.update(q["request"] for q in stems)
    check(uses == model["uses"] and count == 55 and len(segs) == 45 and
          not mix[draw.A*1600:].any(), "draw cue overlap")
    mix[draw.A*1600:draw.B*1600] = body
    check(sha(mix) == model["pcm_sha256"] and not mix[draw.B*1600:].any(), "body or comparison drift")
    return count


def compose(n, length, gain, layers):
    check(0 < length <= n and 0 < gain <= 1 and layers, "bad reference clock")
    out = np.zeros((n, 2), "<f4")
    for p, wave in layers:
        check(0 <= p < p+len(wave) <= length and wave.shape == (len(wave), 2), "stem clock")
        out[p:p+len(wave)] += wave
    out[:length] *= gain
    return out


def build(root):
    pins = {}
    groups, cues = audio.binding(root, pins, "GROUPS.csv", "STEMS.csv")
    files, = geo.readback(root, pins, trial.coverage.OUT, trial.V549, ["FILES.csv"])
    pcm, bank, _ = audio.fifo.sound_bank(root, pins)
    results = []
    check([int(g["group"]) for g in groups] == list(audio.links.GROUPS), "v547 coverage")
    for row in groups:
        key = row["group"]
        k, n, m = int(key), int(row["frames"]), int(row["covered_frames"])
        roster = [s for s in cues if s["group"] == key]
        current = [v for v in files if v["group"] == key]
        check(all(int(v["frames"]) == n and v["human_approved"] == "False" for v in current), "status")
        recorded = deliver(pins, current)
        layers = audio.rebuild(row, roster, pins, pcm, bank)
        buf = compose(n*1600, m*1600, float(row["gain"]), layers)
        check(sha(buf[:m*1600]) == row["pcm_sha256"] and (m != n) == (k == 38), "changed v547 clock")
        added = draw_tail(root, pins, row, buf, roster, recorded) if k == 38 else 0
        rate = 192 if k in LOW else 256
        actual = payload(buf, rate)
        check(actual == recorded, f"{k}: AAC payload mismatch; check original encoder build and mix")
        voices = sum(z["bus"] == "VOICE" for z in roster)
        check(voices == int(row["voices"]) and all(z["bus"] in ("SE", "VOICE") for z in roster),
              "unexpected bus")
        results.append(dict(group=k, family=row["family"], frames=n, samples=len(buf), voices=voices,
                            effects=len(roster)-voices+added, extra_body_effects=added, kbps=rate,
                            pcm_sha256=sha(buf), recorded=recorded, reproduced=actual, editions=len(current)))
        del buf, layers
    counts = {k: sum(z[k] for z in results) for k in ("frames", "samples", "voices", "effects", "editions")}
    check(counts == dict(frames=83257, samples=133211200, voices=183, effects=272, editions=45),
          "full mix scope")
    summary = dict(groups=len(results), **counts, exact=len({z["recorded"] for z in results}),
                   human_approved=False, upload=False, render_allowed=False, media_changed=False,
                   scope="Hashes of AAC packet payloads in order, not container bytes. Includes complete draw. "
                         "Confirms the editorial mix as delivered, not a native mix or word boundary.")
    return stages.policy.outputs(summary, pins, MATCHES=results, FILES=files)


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
