"""Verify old held AAC and independently recovered, pre-mux EOS mixes. Keep all diagnostics in memory."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_ac4901_audio_eos as ext
from .audit_final_media_history import check, sha

geo, fam, stages, audio = ext.geo, ext.fam, ext.stages, ext.audio
held = ext.held
OUT = "native416_held_aac_replay_v555_20261216"
V478 = "D0EFD31248266A296E0A52228EB8F3BFD5D8B89922AE06E90FE6C58FB11A7C18"
V554 = "B353FF02DB030F0C24C4DEAC052376B23865E6EF63BC5022336A03A742D45467"
FF = ["ffmpeg", "-v", "error", "-nostdin", "-xerror"]


def packets(buf):
    """Strip only MPEG-4 AAC LC ADTS headers (no CRC, one 48 kHz stereo block)."""
    i = 0
    while i < len(buf):
        head = buf[i:i+7]
        check(len(head) == 7 and head[:3] == b"\xff\xf1\x4c" and head[3] >> 6 == 2 and
              head[6] & 3 == 0, "unexpected AAC transport format")
        size = int.from_bytes(head[3:6], "big") >> 5 & 8191
        check(7 < size <= len(buf)-i, "unexpected packet length")
        yield memoryview(buf)[i+7:i+size]
        i += size


def transcode(x):
    check(x.dtype == np.dtype("<f4") and x.flags.c_contiguous and x.shape[1:] == (2,) and
          np.isfinite(x).all() and np.abs(x).max() < 1, "bad control samples")
    args = [*FF, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
            "-c:a", "aac", "-b:a", "192k", "-f", "adts", "pipe:1"]
    buf = subprocess.check_output(args, input=memoryview(x).cast("B"), timeout=180)
    digest, table = hashlib.sha256(), []
    for q in packets(buf):
        digest.update(q)
        table.append(sha(q))
    check(len(table) == (len(x)+1023)//1024+1, "encoder packet count")
    return buf, digest.hexdigest().upper(), table


def decode(buf, n):
    args = [*FF, "-f", "aac", "-i", "pipe:0", "-f", "f32le", "pipe:1"]
    raw = subprocess.check_output(args, input=buf, timeout=180)
    y = np.frombuffer(raw, "<f4").reshape(-1, 2)
    check(0 <= len(y)-1024-n < 1024 and np.isfinite(y).all(), "transport duration")
    return y[1024:1024+n]


def sources(root, pins):
    columns = ["MIXES.csv", "RECORDINGS.csv", "CALLS.csv", "TAILS.csv"]
    groups, roster, calls, changes = geo.readback(root, pins, held.OUT, V478, columns)
    meta, recordings, extra, tails = geo.readback(root, pins, ext.OUT, V554, ["SUMMARY.json", *columns[1:]])
    groups.append(dict(group="27", family="ac4901", frames="17797", gain=meta["gain"],
                       legacy_pcm=meta["legacy_pcm"], corrected_pcm=meta["corrected_pcm"],
                       modified_positions=meta["changed"]))
    bank = {}
    for z in roster+recordings:
        key = z["sha256"]
        check(bank.setdefault(key, z) == z, "same source has conflicting provenance")
    check(len(bank) == 117, "source coverage")
    return groups, bank, calls+extra, changes+tails


def load_control(root, pins, k, row, status):
    if k == 27:
        base, digest = ext.control.OUT, ext.control.SUMS
    else:
        base, digest = held.prev.control_folder(k), held.prev.CONTROLS[k][2]
    doc, proof = geo.readback(root, pins, base, digest, ["SUMMARY.json", "PLAYBACK.json"])
    check(not doc["approved"] and not doc["publishable"] and doc["frames"] == int(row["frames"]) and
          doc["pcm_sha256"] == row["legacy_pcm"] and set(proof) == {"none", "ja", "zh"}, "changed control")
    files = []
    for edition, meta in proof.items():
        path = root/base/f'INTERNAL_ONLY_{row["family"]}_editorial__{edition}.mp4'
        check(meta["sha256"] not in {x["sha256"] for x in status} and
              meta["audio"]["end_error_samples"] == 0 and meta["pts"]["exact"], "delivery or clock drift")
        files.append(dict(group=k, edition=edition, delivery=str(path), sha256=meta["sha256"],
                          aac=meta["aac"], original_unchanged=True, review=False, upload=False))
    return files, ext.replay.deliver(pins, files), proof["none"]["audio"]["packets"]


def restore(row, calls, changes, wave):
    n = int(row["frames"])*1600
    original = np.zeros((n, 2), "<f4")
    fixed = np.zeros_like(original)
    expected = {(z["event"], z["request"], z["start"]): z for z in changes}
    check(len(expected) == len(changes), "duplicate correction")
    edits = []
    for z in calls:
        if z["action"] == "ALIAS_NO_REPLAY":
            check(z["group"] == "24" and z["request"] == "946" and z["alias"] == "ac6007_008", "wrong alias")
            continue
        x = wave(z["sha256"])
        start, before, after = (int(z[k]) for k in ("start", "old_end", "end"))
        check(0 <= start < before <= after <= n and after-start <= len(x) and not x[after-start:].any(),
              "cut inside a signal")
        if after != before:
            t = expected.pop((z["event"], z["request"], z["start"]))
            check(after-before == 128 and sha(x[before-start:after-start]) == t["tail_pcm_sha256"]
                  and z["action"] == t["action"], "not the declared tail")
            if z["action"] == "RESTORE_SIGNAL":
                check(z["bus"] == "VOICE" and int(t["page_slack"]) >= 0 and int(t["chapter_slack"]) >= 0,
                      "unbound tail")
                edits.append(dict(action=z["action"], old_end=before, end=after, request=z["request"],
                                  event=z["event"], sha256=z["sha256"]))
        original[start:before] += x[:before-start]
        fixed[start:after] += x[:after-start]
    original *= float(row["gain"])
    fixed *= float(row["gain"])
    check(not expected and sha(original) == row["legacy_pcm"] and sha(fixed) == row["corrected_pcm"],
          "unreproducible mix")
    count, delta = held.diff_regions(original, fixed, edits)
    check(count == int(row["modified_positions"]) == len(edits)*128, "unrelated PCM edits")
    return original, fixed, edits, delta


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype="f8"))))


def audit_one(row, files, legacy, packet_count, args):
    original, fixed, edits, delta = args
    n, k = len(original), int(row["group"])
    raw, a, before = transcode(original)
    check(a == legacy and len(before) == packet_count, "old AAC not reproduced")
    path, = [z["delivery"] for z in files if z["edition"] == "none"]
    actual = audio.recut.dual.fx.audio(Path(path))
    check(np.array_equal(decode(raw, n), actual[:n]), "decoder or priming mismatch")
    raw, b, after = transcode(fixed)
    changed = [i for i, (x, y) in enumerate(zip(before, after, strict=True)) if x != y]
    updated = decode(raw, n)
    peak = float(np.abs(updated).max())
    check(peak < 1, "corrected decoded AAC clips")
    windows = []
    for z in edits:
        i, j = z["old_end"], z["end"]
        d = updated[i:j]-actual[i:j]
        windows.append(dict(group=k, **z, pcm_delta=rms(fixed[i:j]-original[i:j]), aac_delta=rms(d),
                            aac_changed=bool(d.any()), word_inference=False))
    stats = dict(group=k, family=row["family"], frames=n//1600, calls=len(edits),
                 pcm_positions=128*len(edits), max_pcm_delta=delta, legacy_aac=a, corrected_aac=b,
                 packets=len(before), changed_packets=len(changed), changed_index_sha256=sha(
                     np.array(changed, dtype="<u4")), corrected_decoded_peak=peak,
                 corrected_decoded_sha256=sha(updated), current_decoded_sha256=sha(actual[:n]),
                 edited_windows_changed=sum(z["aac_changed"] for z in windows))
    return stats, windows


def build(root):
    pins = {}
    groups, bank, calls, changes = sources(root, pins)
    locks = audio.fifo.locks
    status, = geo.readback(root, pins, locks.WATCH, locks.V483, ["GROUPS_BY_EDITION.csv"])
    cache = {}

    def wave(h):
        if h not in cache:
            src = bank[h]
            path = Path(src["path"])
            cache[h] = audio.ogg.exact(path, h, int(src["eos"]))
            check(sha(cache[h]) == src["pcm_sha256"], "decoded recording")
            pins[str(path)] = h
        return cache[h]

    totals, verified, windows = [], [], []
    for row in sorted(groups, key=lambda x: int(x["group"])):
        key = row["group"]
        old = [t for t in status if t["group"] == key]
        check(len(old) == 3 and all(t["status"] == "HOLD" and t["family"] == row["family"] and
              t["upload"] == t["approved"] == "False" for t in old), "unexpected decision")
        files, legacy, length = load_control(root, pins, int(key), row, status)
        args = restore(row, [z for z in calls if z["group"] == key], [z for z in changes if z["group"] == key], wave)
        stats, rows = audit_one(row, files, legacy, length, args)
        totals.append(stats)
        verified.extend(files)
        windows.extend(rows)
        del args
    check(len(cache) == len(bank) and len(verified) == 15 and len(calls) == 589 and
          Counter(z["group"] for z in windows) == {24: 1, 25: 2, 26: 5, 27: 38, 28: 2}, "scope drift")
    summary = dict(groups=5, editions=len(verified), recordings=len(bank), calls=len(calls),
                   voice_tail_positions=len(windows)*128, windows=len(windows),
                   changed_after_aac=sum(z["aac_changed"] for z in windows),
                   different_payloads=sum(z["legacy_aac"] != z["corrected_aac"] for z in totals),
                   upload=False, human_approved=False, render_allowed=False, media_changed=False,
                   scope="Five isolated control clocks. Exact baseline payload and priming; corrected hash only. "
                         "Encoder state can affect later packets; no audible-error count or local packet patch.")
    return stages.policy.outputs(summary, pins, FILES=verified, MIXES=totals, WINDOWS=windows)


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
