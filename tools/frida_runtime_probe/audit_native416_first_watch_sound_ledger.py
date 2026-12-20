"""Join the full 30-group first-watch set to exact AAC replay, retaining route imports and digital silence."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_review_tail_recurrence as tails
from . import rebuild_native416_sample_clock as clock
from .audit_final_media_history import check, sha

geo, fam, stages, audio, replay = tails.geo, tails.fam, tails.stages, tails.audio, tails.replay
OUT = "native416_first_watch_sound_ledger_v556_20261216"
SILENT = {16, 17, 18, 19, 20, 21, 29, 30, 31, 32, 34}
LANG = {"none": "NONE", "ja": "JP", "zh": "ZH", "material": "MATERIAL"}
SPF = 1600


def assemble(n, gain, layers):
    check(n > 0 and 0 < gain <= 1, "invalid route volume or length")
    buf = np.zeros((n, 2), "<f4")
    spans = []
    for start, piece, imported in layers:
        end = start+len(piece)
        check(0 <= start < end <= n and piece.shape == (len(piece), 2), "invalid route range")
        check(not any((imported or prior) and start < b and a < end for a, b, prior in spans),
              "overlapping prior edit")
        spans.append((start, end, imported))
        if imported:
            # A chapter is a replacement: adding to +0 loses signed zeros in the decoded edit.
            buf[start:end] = piece
        else:
            buf[start:end] += piece
    buf *= gain
    return buf


def route(root, pins, k, doc, n, pcm, bank):
    check(doc["strict_no_bgm"] and k in (4, 22), "not this route")
    if k == 4:
        path = root/"no_bgm_editions_v291_ac0908_premia_voice_20261212"/"ac0908"/"PRODUCTION_VERIFICATION.json"
        base = geo.pinned(pins, path, replay.trial.trial.dwell.V291)
        check(doc["imported_v291_audio"] and doc["chapters"] == base["chapters"] and
              all(doc["checks"][e]["aac"] == base["checks"][e]["aac_sha256"] for e in ("ja", "zh", "none")),
              "changed food edit")
        doc = base
    check(doc["strict_no_bgm"] and not doc["publication_approved"] and
          not doc["bilibili_uploaded"] and not doc["source_media_modified"], "route status")
    mix = doc["mix"]
    layers, rows, imports = [], [], {}
    for c in mix["cues"]:
        start, length, ref = c["destination_sample"], c["samples"], c["source"]
        p, h = Path(ref["path"]), ref["sha256"]
        chap = doc["chapters"][c["chapter"]-1]
        left, right = chap["start_frame"]*SPF, chap["end_frame_exclusive"]*SPF
        check(left <= start < start+length <= right, "audio crosses chapter")
        offset = c.get("source_sample", 0)
        if c["basis"] == "verified_no_bgm_route_pcm":
            check(p.suffix == ".mp4" and (start, start+length) == (left, right)
                  and "bus" not in c and "request_id" not in c and offset >= 0, "route range")
            geo.history.link(pins, p, h)
            if h not in imports:
                imports[h] = clock.audio(p)
            piece = imports[h][offset:offset+length]
            role = "PRIOR_EDIT_PCM"
        else:
            role = c["bus"]
            check(role in ("SE", "VOICE") and h in bank and Path(bank[h]["path"]) == p and offset == 0,
                  "unbound direct sound")
            piece = pcm(h)
        check(len(piece) == length, "source or duration drift")
        layers.append((start, piece, role == "PRIOR_EDIT_PCM"))
        rows.append(dict(group=k, chapter=c["chapter"], role=role, request=c.get("request_id", ""),
                         sound=c.get("sound_id", ""), start=start, samples=length, offset=offset,
                         source=str(p), sha256=h, pcm=sha(piece), basis=c["basis"]))
    expected = list(range(1, 10)) if k == 4 else [12]
    check([z["chapter"] for z in rows if z["role"] == "PRIOR_EDIT_PCM"] == expected, "route imports")
    buf = assemble(n, mix["gain"], layers)
    check(sha(buf) == mix["pcm_sha256"], "route gain or span")
    return buf, rows


def countdown(q, pcm, bank, n):
    check(n == 619*SPF and not q["device_sample_proven"] and q["gain"] == .55 and
          q["common_split_sample"] == 120*SPF, "countdown contract")
    waves = {}
    check(len(q["cues"]) == 9 and Counter(t["sid"] for t in q["cues"] if not t["included"]) ==
          {551: 1, 553: 1, 556: 1}, "excluded BGM")
    for t in q["cues"]:
        if not t["included"]:
            check(t["bus"] == "BGM", "missing non-BGM cue")
            continue
        sid, source = t["sid"], t["source"]
        h = source["sha256"]
        check(t["bus"] == "SE" and bank[h]["path"] == source["path"] and
              len(pcm(h)) == source["samples_48000"], "countdown source")
        check(waves.setdefault(sid, h) == h, "changing countdown stem")
    check(set(waves) == {8700, 1005, 1010, 1027}, "unexpected reveal")
    start = q["common_split_sample"]
    common = pcm(waves[8700])
    layers = [(0, common[:start])]
    for t, sid in zip(q["edits"], (1005, 1010, 1027), strict=True):
        a, b = [v*SPF for v in t["interval"]]
        effect = pcm(waves[sid])
        at = t["result_start_sample"]
        check(t["sid"] == sid and a == start and at-a == 96800 and t["samples"] == len(effect)
              and 0 < len(common)-120*SPF <= b-a and at+len(effect) <= b, "result timing")
        layers.extend([(a, common[120*SPF:]), (at, effect)])
        start = b
    check(start == n, "missing outcome")
    return replay.compose(n, n, q["gain"], layers)


def silent(path, n):
    samples = clock.audio(path)
    check(n <= len(samples) < n+1024 and samples.shape[1:] == (2,) and not samples.any(),
          "nonempty audio or wrong padding")
    return np.zeros((n, 2), "<f4")


def verify_delivery(row, delivery, index, bindings, pins):
    target = Path(row["交付路径"])
    ref = index[row["SHA256"]]
    k = int(ref["group"])
    check(ref["status"] == "FIRST_WATCH" and ref["approved"] == ref["upload"] == "False"
          and row["组号"] == f"{k:02d}" and row["版本"] == LANG[ref["edition"]] and
          row["帧数"] == ref["frames"] and row["首看"] == ref["primary"] and
          row["人工状态"] == "HUMAN_PLAYBACK_REQUIRED" and row["投稿"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
          and row["方式"] == "hardlink" and target.resolve().is_relative_to(delivery)
          and target.samefile(row["原始路径"]) and target.samefile(ref["path"]), "delivery drift")
    geo.history.link(pins, target, row["SHA256"])
    checksum = clock.stream_sha(target, "a:0")
    if k in audio.links.GROUPS:
        previous = bindings[row["SHA256"]]
        check(previous["delivery"] == str(target) and previous["aac"] == checksum and
              previous["edition"] == ref["edition"], "v551 mismatch")
    return dict(group=k, family=ref["family"], edition=ref["edition"], frames=int(ref["frames"]),
                primary=ref["primary"] == "True", path=str(target), sha256=ref["sha256"], aac=checksum,
                human_approved=False, upload=False)


def build(root):
    pins = {}
    locks = audio.fifo.locks
    info, screen, catalog = geo.readback(root, pins, locks.WATCH, locks.V483,
        ["SUMMARY.json", "FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv"])
    folder = Path(info["delivery"])
    name = "02_全部64个版本.csv"
    manifest = geo.pinned(pins, folder/name, info["index_sha256"][name])
    matches, prior = geo.readback(root, pins, replay.OUT, tails.V551, ["MATCHES.csv", "FILES.csv"])
    baseline, old = geo.keyed(matches, "group"), geo.keyed(prior, "sha256")
    index = geo.keyed([z for z in catalog if z["status"] == "FIRST_WATCH"], "sha256")
    check(len(index) == len(manifest) == 64 and {z["SHA256"] for z in manifest} == set(index)
          and set(folder.rglob("*.mp4")) == {Path(z["交付路径"]) for z in manifest}, "unexpected media")
    files = [verify_delivery(z, folder, index, old, pins) for z in manifest]
    pcm, bank, _ = audio.fifo.sound_bank(root, pins)
    ledger, imports = [], []
    for z in screen:
        k, frames = int(z["group"]), int(z["frame_count"])
        n = frames*SPF
        editions = [x for x in files if x["group"] == k]
        lead, = [x for x in editions if x["primary"]]
        actual, = {x["aac"] for x in editions}
        check(lead["sha256"] == z["sha256"] and all(x["family"] == z["family"] and
              x["frames"] == frames for x in editions), "review group")
        path = Path(z["evidence_path"])
        geo.history.link(pins, path, z["evidence_sha256"])
        target = Path(lead["path"])
        rate = 192
        if k in audio.links.GROUPS:
            proof = baseline[str(k)]
            check(int(proof["samples"]) == n and proof["recorded"] == actual, "mismatched sample count")
            method, digest = "SOURCE_MIX", proof["reproduced"]
            rate = int(proof["kbps"])
        else:
            if k in SILENT:
                method = "ZERO_PCM"
                buf = silent(target, n)
            else:
                doc = geo.pinned(pins, path, z["evidence_sha256"])
                check(doc["strict_no_bgm"], "wrong audio profile")
                if k in (4, 22):
                    method = "MIX_WITH_PRIOR_EDITS"
                    buf, used = route(root, pins, k, doc, n, pcm, bank)
                    imports.extend(used)
                elif k == 33:
                    method, rate = "TITLE_SE", 160
                    cue = doc["context"]
                    check((cue["request"], cue["sound"], cue["bus"]) == (679, 2300, "SE"), "title")
                    tone = pcm(cue["se_sha256"])
                    check(len(tone) == 236471, "title length")
                    buf = replay.compose(n, n, 1, [(0, tone)])
                else:
                    check(k == 35, "unclassified audio")
                    method = "COUNTDOWN_SE"
                    buf = countdown(doc["evidence"], pcm, bank, n)
            if rate == 192:
                digest = replay.payload(buf, rate)
            else:
                cmd = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "f32le", "-ar", "48000",
                       "-ac", "2", "-i", "pipe:0", "-c:a", "aac", "-b:a", "160k", "-f", "hash", "-"]
                digest = subprocess.check_output(cmd, input=memoryview(buf).cast("B"), timeout=90
                                                 ).decode().strip().split("=")[1].upper()
            del buf
        check(digest == actual, f"{k}: AAC drift")
        ledger.append(dict(group=k, family=z["family"], frames=frames, samples=n, editions=len(editions),
                           original_profile=z["audio_profile"], basis=method, comparison_kbps=rate,
                           payload=actual, replay=digest, review_path=lead["path"],
                           device_verified=False, upload=False))
    status = Counter(z["basis"] for z in ledger)
    check(status == {"ZERO_PCM": 11, "SOURCE_MIX": 15, "MIX_WITH_PRIOR_EDITS": 2, "TITLE_SE": 1,
                     "COUNTDOWN_SE": 1} and len({z["group"] for z in ledger}) == 30
          and sum(z["frames"] for z in ledger) == 125881, "missing first-watch group")
    summary = dict(groups=30, files=len(files), frames=125881, samples=125881*SPF,
                   method=dict(status), imports=sum(z["role"] == "PRIOR_EDIT_PCM" for z in imports),
                   held_groups=len({z["group"] for z in catalog if z["status"] == "HOLD"}),
                   human_approved=False, upload=False, render_allowed=False, media_changed=False,
                   scope="All v483 AAC streams reproduced. Imported cuts are checked as components, not raw "
                         "stems. Zero PCM confirms silence of the file only; not absence of native audio. "
                         "The comparison bitrate for zero PCM is not a historical encoder assertion.")
    return stages.policy.outputs(summary, pins, FILES=files, GROUPS=ledger, ROUTE_INPUTS=imports)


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
