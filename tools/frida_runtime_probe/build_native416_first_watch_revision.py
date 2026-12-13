"""Publish a single no-copy first-watch delta over the immutable v23 index; never an upload queue."""

import argparse
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from . import repair_native416_patch_fidelity as fidelity
from . import build_native416_authoritative_longform_review_hub as gate
from .audit_final_media_history import check, file_sha256, sha

silent, legacy, geo, history = fidelity.silent, fidelity.legacy, fidelity.geo, fidelity.history
hub, old = silent.hub, silent.old
OUT = "native416_first_watch_revision_v401_20261213"
NAME = "REVIEW_v401_25groups.m3u8"
V398 = "105348B76E06C3EE9487FE5F1463A88626292C904683F4D64992E061E29E27BB"
V400 = "3165A50379956563277C503275A4DB9A7CE4A3EF9B104140BF11F4DF73E3C45F"
HOLD = {1, 2, 3, 5, 23, 24, 25, 26, 27, 28}
REVISIONS = {18: ("ac4003", 1300, 1301, "游乐园追逐动画（全源收录版）_ac4003"),
             19: ("ac7002", 2619, 2619, "夜空魔女战斗合集_ac7002"),
             20: ("ac8005", 2594, 2594, "Magius玩法提示合集_ac8005")}


def candidates(root, pins):
    tails, = geo.readback(root, pins, silent.OUT, V398, ["EXTENSION.csv"])
    tail, = tails
    path = Path(tail["path"])
    file = path.parents[1]/"BATCH_REVIEW_READY.json"
    history.link(pins, file)
    old_receipt = history.read(file)
    ready = old_receipt["readiness"]
    ref = old_receipt["artifacts"]["video_none"]
    check(tail["event"] == "ac4003_001" and tail["source"] == "main:3844" and tail["ordinal"] == "253"
          and tail["same_prefix_frames"] == tail["parent_frames"] == "1300" and tail["frames"] == "1301"
          and tail["use"] == "EDITORIAL_SOURCE_ONLY" and tail["approved"] == tail["release"] == "False"
          and ready["AUTOMATED_QA_PASSED"] and not ready["HUMAN_PLAYBACK_APPROVED"]
          and not ready["BILIBILI_RELEASE_READY"] and not old_receipt["publishable"] and
          path == file.parent/ref["path"] and ref["sha256"] == tail["sha256"], "wrong extended media")
    # v400's list contains UTF-8 delivery filenames, not only ASCII table names.
    folder = root/fidelity.OUT
    sums = folder/"SHA256SUMS.txt"
    history.link(pins, sums, V400)
    bindings = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        check(name not in bindings and Path(name).name == name, "manifest path")
        history.link(pins, folder/name, digest)
        bindings[name] = digest
    files = history.read(folder/"MEDIA.csv")
    quality = history.read(folder/"CHECKS.csv")
    check(len(bindings) == 7 and len(files) == 2 and {int(x["group"]) for x in files} == {19, 20}
          and len(quality) == 13 and all(x["new_ambiguous"] == "0" for x in quality), "missing QA")
    values = {18: (path, tail, root/silent.OUT/"EXTENSION.csv")}
    for q in files:
        n = int(q["group"])
        check(q["name"] == fidelity.NAMES[n] and q["sha256"] == bindings[q["name"]] and
              q["upload"] == q["approved"] == "False" and q["human_status"] == "HUMAN_PLAYBACK_REQUIRED",
              "unexpected fidelity member")
        values[n] = folder/q["name"], q, folder/"MEDIA.csv"
    return values


def replace(item, n, path, digest, length, proof, probe):
    family, before, after, title = REVISIONS[n]
    check(item["family"] == family and int(item["frame_count"]) == before and int(length) == after and
          item["edition"] == "none" and item["audio_profile"] == "no_bgm" and item["sha256"] != digest and
          item["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and
          item["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES", "wrong parent or edition")
    return dict(item, title=title, review_group_id=family+"_first_watch_v401", frame_count=str(after),
                review_file=str(path), source_file=str(path), link_mode="index_only", samefile="True",
                sha256=digest, evidence_path=proof[0], evidence_sha256=proof[1],
                duration_seconds=f"{after/30:.6f}", probe_sha256=probe)


def validate(queue, excluded):
    numbers = [x["group"] for x in queue]
    check(numbers == sorted(set(range(1, 36))-HOLD) and len({x["family"] for x in queue}) == 25
          and len({x["sha256"] for x in queue}) == len({x["review_file"] for x in queue}) == 25
          and sum(int(x["frame_count"]) for x in queue) == 74416, "invalid review playlist")
    for x in queue:
        check(x["family"] not in history.HOLD and x["sha256"] not in excluded and not gate.history_hold(x["sha256"])
              and x["automatic_qa"] == "PASSED" and x["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and x["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES" and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm"),
              "invalid review or audio status")
    return hub.playlist(queue)


def audit(root):
    pins = {}
    primary, index = silent.ass.indexes(root, pins)
    channel = root/hub.HUB
    release = (channel/"releases"/hub.RELEASE).resolve(strict=True)
    hub.validate_links(release, index, pins)
    summary, keep, held = geo.readback(root, pins, old.OUT, silent.edit.coverage.bg.states.V370,
                                      ["SUMMARY.json", "FIRST_WATCH.csv", "HOLDS.csv"])
    prior = [dict(x, group=int(x["group"])) for x in keep]
    history.link(pins, channel/old.NAME, summary["playlist_sha256"])
    check(hub.playlist(prior) == (channel/old.NAME).read_bytes() and
          prior == [dict(x, group=i) for i, x in enumerate(primary, 1) if i not in HOLD] and
          len(held) == 30 and {int(x["group"]) for x in held} == HOLD and
          all(x["status"] == "HOLD_REVIEW_AND_UPLOAD" for x in held), "old playlist or exclusions")
    replace_with = candidates(root, pins)
    excluded = {x["sha256"] for x in held}
    queue, delta = [], []
    for x in prior:
        n = x["group"]
        if n not in REVISIONS:
            queue.append(x)
            continue
        path, q, proof = replace_with[n]
        check(path.resolve(strict=True).is_relative_to(root) and not path.is_symlink() and
              path.suffix.lower() == ".mp4", "unstable target")
        report = silent.probe(path, q["sha256"], int(q["frames"]), pins)
        check(q["pts"] == report["pts"]["pts_sha256"], "different clock")
        original = Path(x["review_file"])
        if n == 18:
            old_pixels = legacy.decode(original, 1300)
            new_pixels = legacy.decode(path, 1301)
            check(np.array_equal(old_pixels, new_pixels[:-1]) and not np.array_equal(new_pixels[-1], new_pixels[-2])
                  and not legacy.br.clock.audio(original).any(), "changed prefix, sound, or duplicate tail")
        else:
            check(x["sha256"] == q["old_sha256"] and x["review_file"] == q["old_path"] and
                  legacy.dual.cap.stream_sha(original, "a:0") == q["aac"] == report["aac"], "different audio")
        queue.append(replace(x, n, path, q["sha256"], q["frames"],
                             (str(proof), pins[str(proof)]), report["media"]["probe_sha256"]))
        delta.append(dict(group=n, family=x["family"], old_path=str(original), old_sha256=x["sha256"],
                          replacement=str(path), sha256=q["sha256"], frame_delta=int(q["frames"])-int(x["frame_count"]),
                          reason="INCLUDE_SOURCE_ONLY_LAST_FRAME" if n == 18 else "ORIGINAL_YUV",
                          approval=False, publish=False))
        excluded.add(x["sha256"])
    data = validate(queue, excluded)
    check(len(delta) == 3 and all(file_sha256(Path(x["review_file"])) == x["sha256"] for x in queue),
          "review file changed")
    details = dict(review_groups=len(queue), original_release=hub.RELEASE, old_files_checked=len(index),
                   held_groups=sorted(HOLD), held_editions=len(held), editions=dict(Counter(x["edition"] for x in queue)),
                   updated_groups=sorted(REVISIONS), retained=22, total_frames=74416, duration_seconds=74416/30,
                   playlist=str(channel/NAME), sha256=sha(data), previous=str(channel/old.NAME),
                   previous_sha256=summary["playlist_sha256"], new_copies=0, changed_release=False,
                   approved=False, upload=False)
    return data, legacy.br.speech.previous.policy.outputs(details, pins, FIRST_WATCH=queue, REVISIONS=delta, HOLDS=held)


def publish(target, data):
    if target.exists():
        check(target.is_file() and not target.is_symlink() and target.read_bytes() == data, "playlist collision")
        return
    with NamedTemporaryFile(dir=target.parent, prefix="first_watch_", suffix=".tmp", delete=False) as fp:
        tmp = Path(fp.name)
        fp.write(data)
    try:
        check(tmp.read_bytes() == data, "playlist write failed")
        target.hardlink_to(tmp)  # Atomic no-replace publication; the temporary name is then released.
    finally:
        tmp.unlink(missing_ok=True)


def run(root, mode):
    data, out = audit(root)
    folder = root/OUT
    path = root/hub.HUB/NAME
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
        check((path.parent/"CURRENT_REVIEW").resolve(strict=True) ==
              (path.parent/"releases"/hub.RELEASE).resolve(strict=True), "release changed")
        publish(path, data)
    if mode != "preflight":
        check(path.read_bytes() == data and all((folder/k).read_bytes() == v for k, v in out.items()),
              "playlist receipt changed")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
