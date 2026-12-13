"""Read-only v23 media verification, then a one-file-per-group playback list.

The playlist points to the verified immutable release, not a mutable junction.
It is not an upload list. No new release, links, media copies or transcodes.
"""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_native416_layer_geometry as geo
from . import audit_native416_variant_entries as entries
from .audit_final_media_history import check, file_sha256, sha
from .audit_native416_shared_endings import pinned


history = entries.history
HUB = "manual_review_native416_authoritative_longforms"
RELEASE = geo.parent.index.release.fix.RELEASE
OUT = "native416_review_playlist_v359_20261213"
NAME = "REVIEW_v23_31groups_skip_01_02_03_05.m3u8"
PAUSED = {1: "ac7205", 2: "ac1103", 3: "ac1102", 5: "ac1104"}
V358 = "E57088511347F3F0640D543D6604BDC8A49F14AAC2871953E8BFE616DAE62633"
PRIMARY = "18B0F87EF1650D3AEEE5E9A664BA651B2797D52D02D70070B0C9E066AB85F3DB"
INDEX = "025FB46B21423130BD5F681AB2899E22A711480049C21396F11AA27F9D162316"
VERIFICATION = "847E9BA4F299996FBEACA92D79CD753037735551799FE445104BAB5C455A1582"


def queue(primary, rows, holds):
    check(len({x["sha256"] for x in rows}) == len(rows), "duplicate digest")
    check(primary == [x for x in rows if x["primary_review"] == "True"]
          and len({p["review_group_id"] for p in primary}) == len(primary)
          and {p["review_group_id"] for p in primary} == {x["review_group_id"] for x in rows}, "group mapping")
    numbers = {p["review_group_id"]: i for i, p in enumerate(primary, 1)}
    pending, denied = [], []
    for x in rows:
        n = numbers[x["review_group_id"]]
        check(x["family"] not in history.HOLD and x["family"] == primary[n-1]["family"] and
              x["automatic_qa"] == "PASSED" and x["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and x["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
              and x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm"),
              "wrong review state")
        check((n in PAUSED and PAUSED[n] == x["family"]) or
              (n not in PAUSED and x["family"] not in PAUSED.values()), "pause scope")
        if n in PAUSED:
            denied.append((str(n), x["family"], x["edition"], x["review_group_id"], x["review_file"], x["sha256"]))
        elif x["primary_review"] == "True":
            pending.append(dict(group=n, **x))
    check(len(holds) == len(denied) and all(x["status"] == "HOLD_REVIEW_AND_UPLOAD" for x in holds)
          and set(denied) == {(x["group"], x["family"], x["edition"], x["review_group_id"], x["path"], x["sha256"])
                              for x in holds}, "hold coverage")
    return pending


def playlist(rows):
    lines = ["#EXTM3U"]
    for x in rows:
        title, path = x["title"], x["review_file"]
        check(title and Path(path).is_absolute() and Path(path).suffix.lower() == ".mp4"
              and all(ord(c) >= 32 for c in title+path) and x["edition"] in ("zh", "none", "material")
              and x["group"] not in PAUSED and x["family"] not in set(PAUSED.values()) | history.HOLD,
              "invalid playlist item")
        label = f'{x["group"]:02d} {title} [{x["edition"].upper()}]'
        lines.extend([f'#EXTINF:{int(x["frame_count"])/30:.6f},{label}', path])
    return ("\r\n".join(lines)+"\r\n").encode("utf-8")


def validate_links(release, rows, pins):
    actual = {f.resolve(strict=True) for f in release.rglob("*.mp4")}
    expected = set()
    for row in rows:
        path = Path(row["review_file"])
        source = Path(row["source_file"])
        check(path.resolve(strict=True).is_relative_to(release) and path.samefile(source)
              and path.resolve(strict=True) not in expected and row["link_mode"] == "same_volume_hardlink",
              "moved, copied or duplicate media")
        expected.add(path.resolve(strict=True))
        history.link(pins, path, row["sha256"])
    check(actual == expected, "media outside index")


def audit(root):
    hub = root/HUB
    release = (hub/"releases"/RELEASE).resolve(strict=True)
    check((hub/"CURRENT_REVIEW").resolve(strict=True) == release and
          release.is_relative_to(hub.resolve(strict=True)), "wrong review generation")
    pins = {}
    history.link(pins, geo.parent.index.release.fix.PLAN, geo.V23)
    receipt = pinned(pins, release/"VERIFICATION_RECORD.json", VERIFICATION)
    check(receipt["plan"]["sha256"] == geo.V23 and Path(receipt["release_root"]) == release and
          receipt["status"] == "PASS_HUMAN_PLAYBACK_REQUIRED", "unexpected receipt")
    comparison, = geo.readback(root, pins, entries.OUT, V358, ["SUMMARY.json"])
    check(not comparison["changed_media"] and comparison["tested_pairs"] == 6, "variant review changed")
    holds, = geo.readback(root, pins, geo.parent.OUT, geo.tails.SUMS, ["HOLD_FILES.csv"])
    primary = pinned(pins, release/"ONE_PER_GROUP.csv", PRIMARY)
    rows = pinned(pins, release/"HUMAN_REVIEW_INDEX.csv", INDEX)
    pending = queue(primary, rows, holds)
    check(len(rows) == 79 and len(primary) == 35 and len(holds) == 12 and len(pending) == 31 and
          Counter(p["edition"] for p in pending) == Counter(zh=18, none=11, material=2), "unexpected queue")
    validate_links(release, rows, pins)
    frames = sum(int(p["frame_count"]) for p in pending)
    check(frames == 143035 and pending[0]["family"] == "ac0908", "playlist drift")
    media_list = playlist(pending)
    proof = dict(bound_release=str(release), playlist=str(hub/NAME), playlist_sha256=sha(media_list),
                 groups_total=len(primary), files_rehashed=len(rows), paused_groups=PAUSED,
                 paused_files=len(holds), groups_in_list=len(pending), primary_frames=frames,
                 other_editions=len(rows)-len(holds)-len(pending), human_approved=False, upload=False)
    evidence = {"SUMMARY.json": history.json_bytes(proof), "INPUTS.json": history.json_bytes(pins),
                "SELECTED.csv": history.csv_bytes(pending)}
    evidence["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(evidence.items())).encode()
    return media_list, evidence


def run(root, mode):
    path = root/HUB/NAME
    result, proof = audit(root)
    if mode == "save":
        folder = root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, proof)
        check((root/HUB/"CURRENT_REVIEW").resolve(strict=True) ==
              (root/HUB/"releases"/RELEASE).resolve(strict=True), "release switched")
        history.save(root/HUB, {NAME: result})
    if mode in ("save", "verify"):
        check(path.read_bytes() == result and all((root/OUT/k).read_bytes() == b for k, b in proof.items()),
              "playlist drift")
        files = [Path(s) for s in path.read_text("utf-8").splitlines() if not s.startswith("#")]
        check(len(files) == 31 and len(set(files)) == 31 and all(f.is_file() for f in files), "playlist paths")
    print(proof["SUMMARY.json"].decode(), sha(proof["SHA256SUMS.txt"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("preflight", "save", "verify"), required=True)
    args = cli.parse_args()
    run(args.root.resolve(strict=True), args.mode)
