"""Screen both frozen 416x232 delivery lists for the four ac0404 point calls and two guide mixes."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac0404_family_scope as scope
from . import audit_final_media_history as history
from . import audit_native416_release_backlog as backlog
from .audit_final_media_history import check, sha
from .screen_native416_bgm_residue import reduce_audio, spectrum, DOWNSAMPLE

geo = scope.geo
OUT = "ac0404_history_screen_v465_20261216"
V451 = "7CE08E3DD9F32CE36C30509A92176C44BFCF382C27C77F7E4211CACF2D92E346"
V464 = "AFAE63E976BD9F7303503B397114C16AA56A8111D0DE2041E71C528EF2CA90B5"
N = 6000  # one second after stereo mean and 8:1 pooling
LIMIT = .35
REQUESTS = {"3048", "3049", "3050", "3051"}


def find(signal, templates, n=1 << 17):
    """Absolute polarity. Every complete N-sample window, including the last, exactly once."""
    check(len(signal) >= N and n >= N and all(len(w) == 8*N for w in templates.values()), "template size")
    check(np.isfinite(signal).all(), "invalid audio")
    hits = {k: (0., 0) for k in templates}
    for start in range(0, len(signal)-N+1, n-N+1):
        block = signal[start:start+n]
        sums = np.cumsum(np.r_[0., block*block])
        norms = np.sqrt(np.maximum(sums[N:]-sums[:-N], 1e-8))
        if norms.max() < .001:
            continue
        spec = np.fft.rfft(block, n)
        for key, raw in templates.items():
            corr = np.fft.irfft(spec*spectrum(raw, n), n)[N-1:len(block)]/norms
            i = int(np.argmax(abs(corr)))
            if abs(corr[i]) > abs(hits[key][0]):
                hits[key] = (float(corr[i]), (start+i)*DOWNSAMPLE)
    return {key: (round(val, 6), pos) for key, (val, pos) in hits.items()}


def transcode(args, data):
    proc = subprocess.run(args, input=data, capture_output=True, timeout=30, check=True,
                          creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    check(not proc.stderr and proc.stdout, "reference transcode failure")
    return proc.stdout


def build_templates(root, pins):
    cues, refs, plates = geo.readback(root, pins, scope.OUT, V464,
                                      ["AUDIO.csv", "EXCLUDED_EMBEDDED.csv", "SOURCES.csv"])
    clips = {}
    for z in cues:
        if z["request"] in REQUESTS:
            path = Path(z["path"])
            pcm = scope.base.ogg.exact(path, z["sha256"], int(z["samples"]))
            pins[str(path)] = z["sha256"]
            check(sha(pcm) == z["pcm_sha256"], "reference changed")
            clips["request_"+z["request"]] = pcm
    packs = geo.duo.overlay.containers(pins)
    db = geo.pinned(pins, root/"native416_source_bindings_v308_20261212"/"ALL_SOURCES.csv", scope.sc.BINDINGS)
    db = geo.keyed([x for x in db if x["name"].startswith(scope.F+"_")], "identity")
    sources = geo.keyed(plates, "identity")
    for x in refs:
        key = "embedded_"+x["strongest"]
        if key in clips:
            continue
        ref = db[x["identity"]]
        with packs["main"][0].open("rb") as stream:
            stream.seek(int(ref["offset"]))
            data = stream.read(int(ref["size"]))
        check(sha(data) == sources[x["identity"]]["raw_sha256"], "raw media drift")
        raw = scope.embedded_stream(data)
        check(sha(raw) == x["embedded_sha256"], "embedded stream drift")
        pcm = transcode(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "adx",
                           "-i", "pipe:0", "-f", "f32le", "-"], raw)
        clips[key] = np.frombuffer(pcm, "<f4").reshape(-1, 2)
    check(len(clips) == 6, "template count")
    templates, controls = {}, []
    for key, pcm in sorted(clips.items()):
        x = reduce_audio(pcm)
        sums = np.cumsum(np.r_[0., x*x])
        offset = int(np.argmax(sums[N:]-sums[:-N]))
        templates[key] = x[offset:offset+N].astype("<f8").tobytes()
        # A non-grid-aligned copy passed through AAC must be found in spite of encoder delay.
        segment = np.pad(pcm, ((17003, 0), (0, 0)))
        coded = transcode(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "f32le", "-ar",
                             "48000", "-ac", "2", "-i", "pipe:0", "-c:a", "aac", "-b:a", "128k",
                             "-f", "adts", "-"], segment.tobytes())
        back = transcode(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "aac", "-i",
                            "pipe:0", "-f", "f32le", "-"], coded)
        recovered = reduce_audio(np.frombuffer(back, "<f4").reshape(-1, 2))
        score, pos = find(recovered, {key: templates[key]})[key]
        check(score > .70 and abs(pos-(17003+1024+offset*DOWNSAMPLE)) <= 8, "AAC positive control "+key)
        controls.append(dict(template=key, start=offset*DOWNSAMPLE, sha256=sha(templates[key]),
                             score=score, measured=pos, expected=17003+1024+offset*DOWNSAMPLE))
    return templates, controls


def screen(path, templates):
    digest, parts = hashlib.sha256(), []
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
               "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-f", "f32le", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE,
                          creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)) as proc:
        # A buffered read fills each whole block unless this is the final read.
        while raw := proc.stdout.read(1024*1024):
            digest.update(raw)
            parts.append(reduce_audio(np.frombuffer(raw, "<f4").reshape(-1, 2)))
        check(proc.wait() == 0 and parts, "delivery decode failed")
    return digest.hexdigest().upper(), find(np.concatenate(parts), templates)


def collect(root, pins, templates):
    legacy, = geo.readback(root, pins, history.OUTPUT, backlog.V309, ["MEDIA.csv"])
    current, pending = geo.readback(root, pins, "native416_draw_inventory_v451_20261215", V451,
                                     ["GROUPS_BY_EDITION.csv", "PENDING_SCOPE.csv"])
    old = [x for x in legacy if (x["width"], x["height"]) == ("416", "232")]
    current_keys = geo.keyed(current, "sha256")
    check(len(old) == 640 and len(geo.keyed(old, "sha256")) == 640 and
          Counter(x["status"] for x in current) == {"FIRST_WATCH": 67, "HOLD": 30} and
          geo.keyed(pending, "family")[scope.F]["new_group_count"] == "UNDETERMINED" and
          not any(scope.F in str(x) for x in old+current), "inventory changed")
    scores, by_file, out = {}, {}, []
    for cohort, items in [("v309", old), ("v451", current)]:
        for x in items:
            key = x["sha256"]
            path = Path(x["canonical_for_audit"] if cohort == "v309" else x["path"])
            check(path.suffix.lower() == ".mp4" and path.resolve(strict=True).is_relative_to(root),
                  "unexpected file location")
            geo.history.link(pins, path, key)
            if cohort == "v309":
                check(bool(x["pcm_sha256"]) == bool(x["audio_codec"]) and
                      x["audio_codec"] in {"aac", ""}, "legacy audio contract")
                pcm = x["pcm_sha256"]
                if pcm and pcm not in scores:
                    actual, result = screen(path, templates)
                    check(actual == pcm, "legacy PCM digest changed")
                    scores[pcm] = result
            elif key in by_file:
                pcm = by_file[key]
            else:
                pcm, result = screen(path, templates)
                check(pcm not in scores or scores[pcm] == result, "inconsistent PCM score")
                scores[pcm] = result
            by_file[key] = pcm
            status = x.get("status", "HISTORY")
            present = sorted(k for k, (val, _) in scores.get(pcm, {}).items() if abs(val) >= LIMIT)
            row = dict(cohort=cohort, family=x["family"], group=x.get("group", ""), edition=x["edition"],
                       path=str(path), sha256=key, pcm_sha256=pcm, status=status,
                       overlap_with_v451=key in current_keys, reached_threshold="|".join(present),
                       screen=("REVIEW_HIT" if present else "BELOW_THRESHOLD") if pcm else "NO_AUDIO_TRACK")
            for name in sorted(templates):
                row[name+"_score"], row[name+"_sample"] = scores.get(pcm, {}).get(name, ("", ""))
            out.append(row)
    check(len(by_file) == 719 and sum(not v for v in by_file.values()) == 31, "coverage changed")
    return out, scores


def build(root):
    pins = {}
    templates, controls = build_templates(root, pins)
    ledger, scores = collect(root, pins, templates)
    groups = []
    for cohort in ("HISTORY", "FIRST_WATCH", "HOLD"):
        rows = [z for z in ledger if z["status"] == cohort]
        voiced = [z for z in rows if z["pcm_sha256"]]
        for name in sorted(templates):
            best = max(voiced, key=lambda x: abs(x[name+"_score"]))
            groups.append(dict(scope=cohort, files=len(rows), audio_files=len(voiced), template=name,
                               hits=sum(abs(v[name+"_score"]) >= LIMIT for v in voiced),
                               max_abs=abs(best[name+"_score"]), file_sha256=best["sha256"],
                               sample=best[name+"_sample"]))
    summary = dict(entries=len(ledger), files=len({z["sha256"] for z in ledger}), pcm_identifiers=len(scores),
                   templates=len(templates), limit=LIMIT, hits=dict(Counter(
                       z["status"] for z in ledger if z["screen"] == "REVIEW_HIT")),
                   max_abs=max(x["max_abs"] for x in groups), human_approved=False, upload=False,
                   render_allowed=False, scope="Two indexed cohorts, 416x232. Absolute normalized similarity of "
                   "one fixed-rate second after stereo averaging and 8:1 pooling. Short clips, heavy mixing, "
                   "speed changes or polarity cancellation can escape. Neither approval nor a bus classifier.")
    return scope.stages.policy.outputs(summary, pins, LEDGER=ledger, SCREENS=groups, CONTROLS=controls)


def run(root, mode):
    docs = build(root)
    scope.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
