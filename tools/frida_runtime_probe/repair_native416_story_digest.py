"""v340: omit only the second exact suffix in each v267 story, retaining the unique loop entry.

These are editorial longforms. Use v76r3 per-event audio, not the AAC across v267 joins.
"""
import argparse
from .numbered_story_policy import require_schedulable
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_presentation_release as previous
from . import audit_native416_story_digest as audit
from . import repair_native416_chapter_padding as padding
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, read, sha
from .audit_native416_shared_endings import pinned

grid = previous.fix
hub = grid.hub
FAMILIES = set(audit.FAMILIES[:-1])
OUT = "no_bgm_editions_v340_story_distinct_suffix_20261213"
RELEASE = "authority_v23_35families_20261213"
KIND = "digest_suffix_revision"
PLAN = grid.PLAN.with_name("native416_authoritative_longform_review_hub_v23_20261213.json")
PROOF = {
    "WINDOWS.csv": "84B8C20C6192A4BAD3CFAE4F49C47F2D08AC298288300181A5E84CBAB36532F2",
    "SOURCES.csv": "A9566AA04665A171C43466ECB06A1B0C8915CB806F88FBCDF0C1C18F4BCA88E9",
    "EDITION_ALIGNMENT.csv": "17DEA69DC7D8A5B8E06FC83B119B9AD9D835F9D4C5F03B8FB17E909D28828C80",
    "PCM.csv": "8B644F5445E8D995FAD52970C9CA6D967902C9891DF1F394F190233E495AEC3E",
}
SIZES = dict(zip(audit.FAMILIES[:-1], (3834, 3659, 3739, 3832, 3665, 3705, 4013), strict=True))
SPF = audit.SAMPLES


def edit(f, windows):
    check(f in FAMILIES and len(windows) == 2, "not a verified pair")
    result, cursor = [], 0
    for i, row in enumerate(windows):
        base = audit.CHAPTER*i
        cut, end, length = (int(row[k]) for k in ("second", "second_end", "length"))
        check(row["family"] == f and row["event"] == f+f"_{i+1:03}"
              and row["evidence"] == "v76r3_parent_keys" and end == base+audit.CHAPTER
              and 0 < length == end-cut < 1050 and int(row["distinct"]) > 1
              and int(row["first"]) == cut-1050 and int(row["first_end"]) == end-1050
              and cut == base+1500+int(row["start"]) and int(row["different"]) > 0
              and max(int(row[k]) for k in ("se_end_ms", "voice_end_ms", "subtitle_end_ms"))*30
              < (cut-base)*1000, "invalid duplicate window or later cue")
        result.append(dict(event=row["event"], source_first=base, source_end=cut, removed_end=end,
                           covered_by_first=cut-1050, covered_by_end=end-1050, removed_frames=length,
                           start_frame=cursor, end_frame_exclusive=cursor+cut-base))
        cursor += cut-base
    check(cursor+30 == SIZES[f], "unexpected retained duration")
    result.append(dict(event=f+"_003", source_first=5100, source_end=5130, removed_end=5130,
                       removed_frames=0, start_frame=cursor, end_frame_exclusive=cursor+30))
    return result


def filter_expr(cuts):
    return ("select='"+"+".join(f"between(n,{c['source_first']},{c['source_end']-1})" for c in cuts)
            +"',settb=1/30,setpts=N")


def select_pcm(wave, cut):
    frames = cut["removed_end"]-cut["source_first"]
    end = (cut["source_end"]-cut["source_first"])*SPF
    check(0 < end <= frames*SPF and 0 <= len(wave)-frames*SPF < 1024 and np.isfinite(wave).all(),
          "chapter audio length or values changed")
    check(not wave[end:frames*SPF].any(), "non-silent source removal forbidden")
    return wave[:end]


def binding(path):
    return dict(path=str(path), sha256=file_sha256(path))


def base(root):
    history.link({}, grid.PLAN, previous.PLAN)
    old = hub.read_plan(grid.PLAN)
    index = root/"manual_review_native416_authoritative_longforms/releases"/grid.RELEASE/"HUMAN_REVIEW_INDEX.json"
    history.link({}, index, previous.INDEX)
    check(old["release_id"] == grid.RELEASE and Path(old["hub_root"]).samefile(index.parent.parent.parent),
          "wrong review hub")
    return {g["family"]: g for g in old["groups"] if g["family"] in FAMILIES}


def prepare(root, group):
    pins = {}
    f = group["family"]
    check(f in FAMILIES and group["review_group_id"] == f+"_exhaustive_native416_v267"
          and group["evidence"]["kind"] == "chapter_padding_revision", "not v267")
    proof = {name: [x for x in pinned(pins, root/audit.OUT/name, digest) if x["family"] == f]
             for name, digest in PROOF.items()}
    cuts = edit(f, proof["WINDOWS.csv"])
    hub._validate_evidence(group, group["media"])
    prev = pinned(pins, Path(group["evidence"]["path"]), group["evidence"]["sha256"])
    plan = pinned(pins, Path(prev["plan"]["path"]), prev["plan"]["sha256"])
    eds = {v["edition"]: v["sources"] for v in plan["editions"]}
    check(set(eds) == set(audit.ED) and plan["family"] == f and plan["audio_profile"] == "no_bgm",
          "wrong archive sources")
    for m in group["media"]:
        history.link(pins, Path(m["path"]), m["sha256"])
        refs = [x for x in proof["EDITION_ALIGNMENT.csv"] if x["edition"] == m["edition"]]
        check([x["event"] for x in refs] == [x["event"] for x in cuts[:2]]
              and all(x["sha256"] == m["sha256"] and Path(x["path"]).samefile(m["path"])
                      and max(float(x[k+"_max_frame_mae"]) for k in ("first", "second")) < 7
                      for x in refs), "archive does not correspond to repeated frames")
    tracks, passages = [], []
    for c, triplet in zip(cuts, zip(*(eds[e] for e in audit.ED), strict=True), strict=True):
        identities = [x["identity"] for x in proof["SOURCES.csv"] if x["event"] == c["event"]]
        audio_hashes = set()
        for m in triplet:
            check(m["source_identities"] == identities and m["event"] == c["event"]
                  and m["video_frames"] == c["removed_end"]-c["source_first"], "wrong archive order")
            history.link(pins, Path(m["path"]), m["sha256"])
            audio_hashes.add(grid.cap.stream_sha(Path(m["path"]), "a:0"))
        check(len(audio_hashes) == 1, "archive audio drift")
        pcm = audit.alias.fx.audio(Path(triplet[0]["path"]))
        target = select_pcm(pcm, c)
        if c["removed_frames"]:
            check(not pcm[len(target)-SPF:len(target)].any() and target.any(), "join not quiet")
        else:
            check(not target.any(), "changed result-card sound")
        tracks.append(target)
        passages.append(dict(event=c["event"], archive_aac=audio_hashes.pop(), retained_samples=len(target),
                             retained_pcm=sha(target), omitted_zero_samples=c["removed_frames"]*SPF,
                             decoder_padding_samples=len(pcm)-(c["removed_end"]-c["source_first"])*SPF))
    return cuts, np.concatenate(tracks), passages, pins


def encode(source, cuts, pcm, out):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-i", str(source),
                    "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0", "-map", "0:v:0", "-map", "1:a:0",
                    "-map_metadata", "-1", "-map_chapters", "-1", "-vf", filter_expr(cuts),
                    "-fps_mode", "passthrough", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movie_timescale", "48000",
                    "-video_track_timescale", "15360", "-movflags", "+faststart", str(out)],
                   input=memoryview(pcm).cast("B"), check=True)


def picture_check(source, cuts, dest):
    """Second, independent frame selection in NumPy; compare every retained luma frame."""
    raw = audit.alias.fx.ff("-i", source, "-an", "-vf", "extractplanes=y", "-fps_mode", "passthrough",
                            "-f", "rawvideo", "-")
    full = np.frombuffer(raw, "u1").reshape(audit.FRAMES, audit.H, audit.W)
    expected = [full[c["source_first"]:c["source_end"]] for c in cuts]
    err = audit.stream_diff(dest, expected)
    check(len(err) == cuts[-1]["end_frame_exclusive"] and err.max() < 5 and err.mean() < 2,
          f"video alignment failed: {err.max()}, {err.mean()}")
    return dict(frames=len(err), retained_luma=[sha(part) for part in expected],
                mean_y_error=float(err.mean()), max_frame_y_error=float(err.max()),
                per_frame_errors_sha256=sha(err), first_frame_error=[float(err[c["start_frame"]]) for c in cuts])


def make(root, prior, stage, build):
    cuts, wave, archive, pins = prepare(root, prior)
    f = prior["family"]
    n = SIZES[f]
    check(len(wave) == n*SPF, "audio duration")
    media, checks, aac = [], {}, set()
    for m in prior["media"]:
        ed = m["edition"]
        src = Path(m["path"])
        path = stage/src.name
        if build:
            encode(src, cuts, wave, path)
        probe = hub.probe_media(path)
        hub.validate_media_contract(dict(m, frame_count=n, duration_seconds=n/30), probe, ed)
        video, jumps = grid.pts.probe(path, n)
        clock = grid.cap.packets(path, n)
        check(not jumps and video["exact"] and video["average_rate"] == "30/1" and grid.cap.clean(clock)
              and clock["end_error_samples"] == 0, f"clock mismatch: {clock}")
        digest = grid.cap.stream_sha(path, "a:0")
        if not aac:
            match = padding.similarity(wave, audit.alias.fx.audio(path), cuts)
        aac.add(digest)
        checks[ed] = dict(before=m["sha256"], aac=digest, pts=video, packets=clock,
                          picture=picture_check(src, cuts, path))
        media.append(dict(edition=ed, path=str(root/OUT/f/path.name), sha256=file_sha256(path), **probe))
    check(len(aac) == 1 and set(checks) == set(audit.ED) and match >= .98, "new audio drift")
    return dict(schema="native416_digest_v1", status=grid.VERDICT, family=f, media=media,
                prior=prior["evidence"], supersedes=prior["review_group_id"], edit=cuts, checks=checks,
                archive=archive, inputs=pins, target_pcm=sha(wave), min_audible_cosine=match,
                strict_no_bgm=True, source_media_modified=False, blocked_p16_p17_p18_leak_count=0,
                child_local_only_timing_leak_count=0, audio_profile="no_bgm", runtime_exact=False,
                publication_approved=False, human_approved=False, bilibili_uploaded=False)


def revised(root, old, payload):
    f = old["family"]
    dest = root/OUT/f/grid.RECORD
    evidence = dict(kind=KIND, path=str(dest), sha256=sha(history.json_bytes(payload)))
    return dict(old, review_group_id=f+"_exhaustive_native416_v340", audio_profile="no_bgm",
                evidence=evidence, media=payload["media"])


def run_one(root, old, build):
    f = old["family"]
    if build:
        require_schedulable(f)
    folder = root/OUT/f
    if build and not folder.exists():
        with TemporaryDirectory(prefix=".v340_", dir=folder.parent) as tmp:
            stage = Path(tmp)/"verified"
            stage.mkdir()
            payload = make(root, old, stage, True)
            history.save(stage, {grid.RECORD: history.json_bytes(payload)})
            check(not folder.exists(), "destination race")
            stage.rename(folder)
    else:
        payload = make(root, old, folder, False)
    group = revised(root, old, payload)
    check(file_sha256(folder/grid.RECORD) == group["evidence"]["sha256"]
          and {x.name for x in folder.iterdir()} == {grid.RECORD} | {Path(m["path"]).name for m in group["media"]},
          "receipt or folder drift")
    print(f, SIZES[f], group["evidence"]["sha256"], flush=True)
    return group


def validate(group, payload):
    f = group["family"]
    folder = Path(group["evidence"]["path"]).parent
    root = folder.parent.parent
    check(f in FAMILIES and folder == root/OUT/f and payload["schema"] == "native416_digest_v1"
          and payload["family"] == f and payload["status"] == grid.VERDICT
          and payload["strict_no_bgm"] is True and payload["audio_profile"] == "no_bgm"
          and payload["blocked_p16_p17_p18_leak_count"] == payload["child_local_only_timing_leak_count"] == 0
          and all(payload[field] is False for field in ("human_approved", "runtime_exact", "publication_approved",
                                                       "source_media_modified", "bilibili_uploaded")),
          "invalid digest evidence")
    prior = base(root)[f]
    hub._validate_evidence(prior, prior["media"])
    check(group == revised(root, prior, payload) and payload["prior"] == prior["evidence"]
          and payload["supersedes"] == prior["review_group_id"] and payload["min_audible_cosine"] >= .98
          and len(payload["target_pcm"]) == 64, "lost audio authority")
    bound = payload["inputs"]
    for name, digest in PROOF.items():
        check(bound[str(root/audit.OUT/name)] == digest, "missing source comparison")
    for path, digest in bound.items():
        check(file_sha256(Path(path)) == digest, "changed source")
    windows = [x for x in read(root/audit.OUT/"WINDOWS.csv") if x["family"] == f]
    cuts = edit(f, windows)
    check(payload["edit"] == cuts and len(payload["archive"]) == 3, "unmatched cuts")
    for c, item in zip(cuts, payload["archive"], strict=True):
        check(item["event"] == c["event"] and item["omitted_zero_samples"] == c["removed_frames"]*SPF
              and item["retained_samples"] == (c["source_end"]-c["source_first"])*SPF
              and item["decoder_padding_samples"] == (640 if c["removed_frames"] else 128)
              and len(item["archive_aac"]) == len(item["retained_pcm"]) == 64, "unbound event audio")
    checks = payload["checks"]
    check(set(checks) == set(audit.ED) and len({v["aac"] for v in checks.values()}) == 1, "audio editions")
    for m, before in zip(group["media"], prior["media"], strict=True):
        item = checks[m["edition"]]
        p = item["picture"]
        check(m["edition"] == before["edition"] and item["before"] == before["sha256"]
              and Path(m["path"]) == folder/Path(before["path"]).name
              and len(item["aac"]) == 64 and len(p["retained_luma"]) == 3
              and m["frame_count"] == p["frames"] == item["pts"]["frames"] == SIZES[f]
              and 0 <= p["mean_y_error"] < 2 and 0 <= p["max_frame_y_error"] < 5
              and item["pts"]["exact"] is True and grid.cap.clean(item["packets"])
              and not item["packets"]["end_error_samples"], "failed QA or wrong parent")


def guard(plan, prior):
    check(plan["release_id"] == RELEASE and prior["release_id"] == grid.RELEASE
          and plan["base_plan"] == dict(filename=grid.PLAN.name, sha256=previous.PLAN)
          and plan["base_index_sha256"] == previous.INDEX and "append_groups" not in plan
          and len(plan["replace_groups"]) == 7 and {g["family"] for g in plan["replace_groups"]} == FAMILIES
          and all(g["evidence"]["kind"] == KIND and g["review_group_id"] == g["family"]+"_exhaustive_native416_v340"
                  for g in plan["replace_groups"]), "v340 must only revise the seven prior stories")


def run(root, mode):
    if mode == "build":
        for family in FAMILIES:
            require_schedulable(family)
    old = base(root)
    check(set(old) == FAMILIES, "wrong stories")
    if mode == "build":
        (root/OUT).mkdir(exist_ok=True)
    changes = []
    for f, g in old.items():
        path = root/OUT/f/grid.RECORD
        if mode == "build" and path.exists():
            group = revised(root, g, read(path))
            for m in group["media"]:
                history.link({}, Path(m["path"]), m["sha256"])
            print("verified resume", f, flush=True)
        else:
            group = run_one(root, g, mode == "build")
        validate(group, read(path))
        changes.append(group)
    plan = dict(schema=hub.SCHEMA, release_id=RELEASE, base_plan=dict(filename=grid.PLAN.name, sha256=previous.PLAN),
                base_index_sha256=previous.INDEX, replace_groups=changes)
    guard(plan, hub.read_plan(grid.PLAN))
    blob = history.json_bytes(plan)
    if mode == "build":
        history.save(PLAN.parent, {PLAN.name: blob})
    check(file_sha256(PLAN) == sha(blob), "plan differs")
    print(mode, len(changes), sha(blob))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("build", "verify"), required=True)
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
