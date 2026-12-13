"""Re-encode the group 19/20 picture planes once, preserving the current silent AAC streams."""

import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_patch_presentation as patch
from .audit_final_media_history import check, file_sha256, sha

silent, legacy, geo, history, cz = patch.silent, patch.legacy, patch.geo, patch.history, patch.cz
V397 = "641C9BFF5587E1DE206E6800564CCCDE4768CEE5000915D46958A5C2048EFBAB"
V399 = "C6C0577D9C94D3B54E204ADC2F580F6DDF63B96D77A9E54E3C14D53B1494A945"
OUT = "native416_patch_fidelity_v400_20261213"
FAMILIES = {19: "ac7002", 20: "ac8005"}
SIZES = {19: 2619, 20: 2594}
NAMES = {19: "夜空魔女战斗合集_ac7002__none.mp4", 20: "Magius玩法提示合集_ac8005__none.mp4"}
QUAL = ["-c:v", "libx264", "-preset", "slow", "-crf", "15", "-pix_fmt", "yuv420p"]


def layout(rows, length):
    cursor, seen = 0, set()
    for x in rows:
        start, end, n = (int(x[k]) for k in ("start", "end", "frames"))
        check(start == cursor and end-start == n and n >= 2 and x["identity"] not in seen, "source order or span")
        cursor = end
        seen.add(x["identity"])
    check(length > 0 and cursor == length, "source length")


def trace(root, pins, bindings):
    old, = geo.readback(root, pins, legacy.OUT, V397, ["SOURCES.csv"])
    raw, parts = geo.readback(root, pins, patch.OUT, V399, ["SOURCES.csv", "SECTIONS.csv"])
    by = geo.keyed([x for x in raw if x["group"] == "20" and x["decision"] == "IN_REVIEW"], "identity")
    rows = {19: [dict(x, raw_sha256=x["sha256"], size=x["bytes"], original=x["decoded_review_sha256"])
                 for x in old],
            20: [dict(by[x["identity"]], start=x["start"], end=x["end"], original=x["decoded_sha256"])
                 for x in parts if x["group"] == "20"]}
    check(len(old) == 6 and len(rows[20]) == len(by) == 7, "not the audited 13 sources")
    by_id = geo.keyed(bindings, "identity")
    for g in FAMILIES:
        layout(rows[g], SIZES[g])
        for x in rows[g]:
            ref = by_id[x["identity"]]
            check(ref["owner"] == FAMILIES[g] and all(ref[k] == x[k] for k in
                  ("name", "frames", "size", "offset", "raw_sha256")), "source binding mismatch")
            x.update(ref)
    return rows


def encode(path, film, audio):
    check(not path.exists(), "no overwrite")
    cmd = [*cz.old.FF, "-xerror", "-n", "-f", "rawvideo", "-pixel_format", "yuv420p", "-video_size", "416x232",
           "-framerate", "30", "-i", "pipe:0", "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
           "-map_metadata", "-1", "-map_chapters", "-1", "-fps_mode", "passthrough",
           *QUAL, "-c:a", "copy", "-movie_timescale", "48000", "-video_track_timescale", "15360",
           "-movflags", "+faststart", str(path)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        try:
            for frame_block in film:
                proc.stdin.write(memoryview(frame_block).cast("B"))
            proc.stdin.close()
            check(proc.wait(timeout=180) == 0, "encoder failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)


def compare(a, b):
    check(a.shape == b.shape and len(a) > 1, "shape mismatch")
    x, y = silent.blocks(a), silent.blocks(b)
    mae = silent.distance(x, y)
    gap = silent.distance(x[1:], x[:-1])
    margin = np.minimum(silent.distance(y[:-1], x[1:])-mae[:-1], silent.distance(y[1:], x[:-1])-mae[1:])
    strong = gap >= 1.5
    loss = (a[1:] != a[:-1]).any(1) & (b[1:] == b[:-1]).all(1)
    yuv = np.abs(a.astype(np.int16)-b).mean(axis=1)
    return dict(peak=round(float(mae.max()), 8), mean=round(float(mae.mean()), 8),
                yuv_mean=round(float(yuv.mean()), 8), yuv_peak=round(float(yuv.max()), 8),
                collapsed=int(loss.sum()), max_collapsed_step=round(float(gap[loss].max(initial=0)), 8),
                visible=int(strong.sum()), ambiguous=int((strong & (margin <= 0)).sum()),
                positions=",".join(str(x+1) for x in np.flatnonzero(strong & (margin <= 0))))


def verify_quality(rows):
    check(rows and all(x["new_mean"] < x["old_mean"] and x["new_yuv_mean"] < x["old_yuv_mean"]
          and x["new_peak"] < x["old_peak"] and x["new_ambiguous"] == 0 and
          x["new_visible"] == x["old_visible"] and x["new_max_collapsed_step"] < 0.12
          for x in rows), "check per-section fidelity")


def verify_video(path, n, audio):
    report = legacy.dual.probe(path, n)
    pcm = legacy.br.clock.audio(path)
    check(report["aac"] == audio and len(pcm) >= n*1600 and not pcm.any(), "changed or non-silent audio")
    return report


def group(n, item, refs, archive, positions, folder, create, pins):
    path = Path(item["review_file"])
    count = SIZES[n]
    check(item["edition"] == "none" and count == int(item["frame_count"]), "review variant")
    before = silent.probe(path, item["sha256"], count, pins)
    src, positions_seen, planes = [], set(), 0
    with archive.open("rb") as fh:
        for x in refs:
            raw = silent.raw(fh, positions, "patch", x)
            a, keys, opaque, audio = patch.decode_pair(raw, int(x["frames"]))
            check(opaque == len(a) and not audio and cz.inv.bc.fingerprint(keys) == x["pairs"],
                  "source mask, embedded sound, or picture change")
            positions_seen.update(keys)
            src.append(a)
            planes += len(cz.old.elementary(raw, len(a))[0][b"@SFV"])
    check(len(positions_seen) == (2559 if n == 19 else 2594), "decoded inventory changed")
    row = dict(group=n, family=item["family"], name=NAMES[n], old_path=str(path), old_sha256=item["sha256"],
               frames=count, independent_pairs=len(positions_seen), source_picture_bytes=planes,
               aac=before["aac"], audio_profile="no_bgm", edition="none", approved=False, upload=False)
    print(n, count, row["independent_pairs"], planes, flush=True)
    result = []
    if folder is None:
        return row, result, {}
    target = folder/NAMES[n]
    if create:
        encode(target, src, path)
    check(target.is_file() and not target.is_symlink() and target.resolve().parent == folder.resolve(),
          "wrong playback path")
    report = verify_video(target, count, before["aac"])
    check(0 < target.stat().st_size < planes*2, "check file size")
    row.update(sha256=report["sha256"], bytes=target.stat().st_size, pts=report["pts"]["pts_sha256"],
               average_kbps=round(target.stat().st_size*8*30/count/1000, 2),
               human_status="HUMAN_PLAYBACK_REQUIRED")
    prev, new = legacy.decode(path, count), legacy.decode(target, count)
    for x, a in zip(refs, src, strict=True):
        lo, hi = int(x["start"]), int(x["end"])
        check(sha(prev[lo:hi]) == x["original"], "old decoded binding")
        old_score, new_score = compare(a, prev[lo:hi]), compare(a, new[lo:hi])
        result.append(dict(group=n, identity=x["identity"], raw_sha256=x["raw_sha256"], pairs=x["pairs"],
                           start=lo, end=hi, output=sha(new[lo:hi]),
                           **{"old_"+k: v for k, v in old_score.items()}, **{"new_"+k: v for k, v in new_score.items()}))
    print(row["average_kbps"], [(x["identity"], round(x["new_peak"], 3), x["new_ambiguous"],
                                x["new_collapsed"]) for x in result], flush=True)
    verify_quality(result)
    return row, result, report


def build(root, folder, create):
    pins = {}
    queue, _, _, bindings = silent.inputs(root, pins, FAMILIES)
    archive, positions = silent.archive(pins, "patch")
    refs = trace(root, pins, bindings)
    media, checks, reports = [], [], {}
    for n in FAMILIES:
        q, measures, report = group(n, queue[n][0], refs[n], archive, positions, folder, create, pins)
        media.append(q)
        checks.extend(measures)
        reports[q["name"]] = report
    if folder is None:
        return
    check(sum(x["old_ambiguous"] for x in checks) == 4, "unmatched old comparison")
    summary = dict(groups=len(media), files=len(media), frames=sum(SIZES.values()), sections=len(checks),
                   original_source="opaque native YUV420p; flipped per plane", encoding=QUAL,
                   encoder=subprocess.check_output(["ffmpeg", "-version"]).decode("utf8").splitlines()[0],
                   audio_copy_verified=True, changes_to_old_files=0, approved=False, uploaded=False)
    for which in ("old", "new"):
        scope = lambda key: [x[which+"_"+key] for x in checks]
        summary[which] = dict(peak=max(scope("peak")), collapsed=sum(scope("collapsed")),
                              visible=sum(scope("visible")), ambiguous=sum(scope("ambiguous")))
    out = legacy.br.speech.previous.policy.outputs(summary, pins, MEDIA=media, CHECKS=checks)
    out["PLAYBACK.json"] = history.json_bytes(reports)
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes.update({x["name"]: x["sha256"] for x in media})
    out["SHA256SUMS.txt"] = "".join(f"{d}  {k}\n" for k, d in sorted(hashes.items())).encode("utf8")
    if create:
        history.save(folder, out)
    check(all((folder/k).read_bytes() == v for k, v in out.items()) and
          set(x.name for x in folder.iterdir()) == set(hashes) | {"SHA256SUMS.txt"} and
          all(file_sha256(folder/k) == v for k, v in hashes.items()), "unverified candidate")
    print(summary, sha(out["SHA256SUMS.txt"]), flush=True)


def run(root, mode):
    out = root/OUT
    if mode == "preflight":
        build(root, None, False)
    elif mode == "verify":
        check(out.resolve(strict=True).parent == root, "external stage")
        build(root, out, False)
    else:
        check(mode == "save" and not out.exists(), "wrong mode or already built; use verify")
        with TemporaryDirectory(dir=root, prefix="opaque_sources_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            build(root, stage, True)
            check(not out.exists(), "concurrent build")
            stage.rename(out)
            print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
