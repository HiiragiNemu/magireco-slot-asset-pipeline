"""Rebuild the three remaining irregular v19 audio clocks. Never encode video.

Original event boundaries are retained. PCM16 checkpoints are evidence, not a
mix source. No inference of event offsets from the loudness of a recording.
"""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import report_final_media_history as history
from . import rebuild_native416_sample_clock as clock
from .audit_final_media_history import check, file_sha256, read, sha
from .build_ac0005_title_audio_revision import audio, chapters, ff, verified
from .build_native416_authoritative_longform_review_hub import (
    probe_media, read_plan, validate_media_contract,
)
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

OUTPUT = "no_bgm_editions_v312_native416_audio_headroom_20261212"
KIND = "float_headroom_revision"
SCHEMA = "native416_mix_headroom_v312"
BASE = "B73BBB7B38179DF9D5AFD31E9BDF98F34D8B13007900CDA201BEE6B7E0BFDC94"
INDEX = "AB414DBEA5613F9C685DEEBB0390E3AF3E4A178A22727FA1BA96DE5FBC35548C"
SLOT = "D0396AB654379CBBE47FDB9FE94D48894D81998F9C8A90B4BDE510AEB6C47E20"
# frames, edit spans, SE, VOICE, embedded chapter count
TARGETS = {"ac4901": (35654, 220, 365, 56, 220), "ac6007": (3016, 10, 19, 20, 10),
           "ac7002": (2619, 5, 0, 0, 0)}
PARENT = {
    "ac4901": "v195_v198_exact_event_global_parent_host_start_plus_exact_child_callback_frame_0",
    "ac6007": "static_parent_gfd_z2d_event_global_start_plus_exact_child_callback_frame_0",
}
EVENT = {"ac4901": "official_event_audio_component_event_global_start_ms",
         "ac6007": "official_event_audio_component_event_global_start"}
GATE = "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED"
SPF = clock.SPF


def base_groups(root):
    check(file_sha256(history.PLAN) == BASE, "unexpected base plan")
    original = read_plan(history.PLAN)
    release = Path(original["hub_root"])/"releases"/original["release_id"]
    check(release.parent.parent.parent.resolve() == root and
          file_sha256(release/"HUMAN_REVIEW_INDEX.json") == INDEX, "wrong v19 directory")
    return {g["family"]: g for g in original["groups"] if g["family"] in TARGETS}


def start(row, family):
    check((row["volume_kind_value"], row["volume_bus"]) in {(1, "SE"), (2, "VOICE")}
          and row["strict_no_bgm_disposition"] == "RETAIN_VERIFIED_" + row["volume_bus"],
          "unverified sound bus")
    ms, frame = row["start_ms"], row.get("start_frame")
    check(type(ms) is int and ms >= 0, "invalid milliseconds")
    if row["timing_evidence"] == EVENT[family]:
        check(frame in (None, ""), "unexpected dual clock")
        return ms * 48
    check(row["timing_evidence"] == PARENT[family] and type(frame) is int and frame >= 0
          and abs(frame*SPF - ms*48) <= 16, "missing exact parent clock")
    return frame * SPF


def span(row, pos, count, size, policy):
    check(0 <= pos < size and count > 0, "outside chapter")
    if pos + count <= size:
        return count, "complete"
    if (row["event"], row["request_id"], row["sound_id"], pos, size) == (
            "ac6007_001", 1034, 4010, 0, 227*SPF):
        check(policy["mode"] == "clip_common_transition_se_at_exact_scene_presentation_boundary"
              and policy["clipped_request_id"] == 1034 and policy["clipped_sound_id"] == 4010
              and policy["boundary_request_id"] == 2192 and policy["boundary_sound_duration_ms"] == 7566
              and count == 480001, "unknown scene tail")
        return size, "preserve_v172_common_se_edit_not_runtime_stop"
    eos = {(1682, 8100, 192000), (2192, 10000, 363200), (2194, 10002, 288000),
           (2199, 10010, 384000), (2196, 10005, 384000)}
    check((row["request_id"], row["sound_id"], size) in eos and pos == 0
          and count == size+1, "unexplained overrun")
    return size, "one_zero_eos_sample"


def collect(group, pins):
    family = group["family"]
    e = group["evidence"]
    p = Path(e["path"])
    history.link(pins, p, e["sha256"])
    evidence = read(p)
    if family == "ac7002":
        plan = p.parent/"PLAN_SNAPSHOT.json"
        history.link(pins, plan, "EEC318FCCF4B58B9EB3020A7F38482B236C11041703A2A27A55D312B03800880")
        entries, = read(plan)["editions"]
        rows, cursor = [], 0
        for j, item in enumerate(entries["sources"]):
            history.link(pins, Path(item["path"]), item["sha256"])
            check(item["order"] == j, "silent order")
            rows.append(dict(event=item["event"], start_frame=cursor,
                             end_frame_exclusive=cursor+item["video_frames"]))
            cursor += item["video_frames"]
        check(evidence["outputs"][0]["sha256"] == group["media"][0]["sha256"], "silent base")
        return rows, {}, p.parent
    m = p.parent/"manifests/PRODUCTION_MANIFEST.json"
    if family == "ac4901":
        link, = group["supplemental_evidence"]
        check(Path(link["path"]) == m and link["kind"] == "route_manifest", "wrong chapter reference")
        history.link(pins, m, link["sha256"])
        units = m.with_name("UNIT_MANIFESTS.json")
        history.link(pins, units, "71A1C0089A8B6E55858C3C2FD3BCA5507FF3EF08DAEEFADAB78D645A25303114")
        items = read(units)
        for ref in read(m)["inputs"].values():
            history.link(pins, Path(ref["path"]), ref["sha256"])
    else:
        history.link(pins, m, "952A172BEEEB496C23D6DC35C35808F724141B904882DDE6E16E51482D1F18CF")
        ref = read(m)["authority"]
        check(ref == group["authority"], "ac6007 authority mismatch")
        history.link(pins, Path(ref["path"]), ref["sha256"])
        authority = read(Path(ref["path"]))
        items = authority["event_manifests"]
        check(read(m)["ordered_events"] == authority["editorial_order"], "ac6007 order")
        check(all((x["request_id"], x["sound_id"]) == (225, 550)
                  for u in items.values() for x in u["excluded_bgm"]), "excluded BGM changed")
    rows = read(m)["chapters"]
    order = [x.get("unit_id", x["event"]) for x in rows]
    check(order == read(m).get("ordered_units", read(m).get("ordered_events"))
          and Counter(order) == Counter(items.keys())
          and read(m)["outputs"] == {x["edition"]: x["path"] for x in group["media"]},
          "inventory changed")
    return rows, items, p.parent


def sources(root, pins):
    screen = root/"native416_slot_screen_v273_20261212/SLOT_SCREEN.json"
    history.link(pins, screen, SLOT)
    slot = read(screen)
    overlay = slot["extra_packed_callbacks"]
    name, = [x for x in slot["inputs"] if Path(x).name == "OGG_SOURCES.json"]
    history.link(pins, Path(name), slot["inputs"][name])
    sources = read(Path(name))
    for k, v in overlay.items():
        check(k not in sources or sources[k]["sha256"] == v["sha256"], "conflicting source")
        sources[k] = v
    binary = Path(slot["static"]["game_path"])
    history.link(pins, binary, slot["static"]["game"]["sha256"])
    return sources, binary


def old_s16(raw, observed):
    """Quantization is measured on uncompressed legacy PCM, not AAC overshoots."""
    check(raw.shape == observed.shape and observed.dtype == np.dtype("<i2"), "intermediate format")
    scaled = np.rint(raw*32768)
    saturated = (scaled < -32768) | (scaled > 32767)
    quantized = np.clip(scaled, -32768, 32767).astype("<i2")
    check(np.array_equal(quantized, observed), "old PCM16 mix cannot be reproduced")
    return int(saturated.sum()), int(saturated.any(axis=1).sum())


def old_unit(directory, key, legacy, pins):
    p = directory/"intermediate/units"/(key.replace("@", "__on__")+".nut")
    check(p.resolve(strict=True).parent == (directory/"intermediate/units").resolve(), "outside units")
    history.link(pins, p)
    raw = ff("-i", p, "-map", "0:a:0", "-c", "copy", "-f", "s16le", "-")
    return old_s16(legacy, np.frombuffer(raw, "<i2").reshape(-1, 2))


def mix(group, root):
    f = group["family"]
    frames, count, se, voices, _ = TARGETS[f]
    pins = {}
    rows, items, directory = collect(group, pins)
    clock.grid(rows, frames)
    check(len(rows) == count, "wrong span count")
    track = np.zeros((frames*SPF, 2), dtype="<f4")
    for media in group["media"]:
        history.link(pins, Path(media["path"]), media["sha256"])
    refs, binary = sources(root, pins)
    waves, buses, journal, units = {}, {}, [], []
    for n, c in enumerate(rows, 1):
        a, b = c["start_frame"], c["end_frame_exclusive"]
        unit = c.get("unit_id", c["event"])
        info = items.get(unit, {})
        target = track[a*SPF:b*SPF]
        legacy = np.zeros_like(target)
        if items:
            check(info["event"] == c["event"] and info["presentation_frames"] == b-a, "chapter identity")
        for x in info.get("retained_audio", []):
            pos = start(x, f)
            name, sid = x["ogg_name"], x["sound_id"]
            ref = x.get("official_source") or refs[name]
            check(Path(ref["path"]).name == name and name.startswith(f"snd_{sid:05d}_")
                  and x["event"] == c["event"] and x.get("ogg_path", ref["path"]) == ref["path"],
                  "source identity")
            if name not in waves:
                p = Path(ref["path"])
                history.link(pins, p, ref["sha256"])
                waves[name] = audio(p)
            check(pins[ref["path"]] == ref["sha256"], "source collision")
            wave = waves[name]
            check(clock.duration_matches(Path(ref["path"]), len(wave), x["duration_ms"]), "source duration")
            check(buses.setdefault(sid, x["volume_bus"]) == x["volume_bus"], "bus drift")
            used, why = span(x, pos, len(wave), len(target), info.get("tail_policy"))
            if why == "one_zero_eos_sample":
                check(not np.any(wave[used:]), "nonempty EOS")
            old_pos = x["start_ms"] * 48
            dest = legacy[old_pos:old_pos+len(wave)]
            dest += wave[:len(dest)]
            target[pos:pos+used] += wave[:used]
            journal.append(dict(chapter=n, unit=unit, source=ref["path"], sha256=ref["sha256"],
                                bus=x["volume_bus"], request=x["request_id"], sound_id=sid,
                                basis=x["timing_evidence"], from_ms_sample=old_pos, start_sample=pos,
                                destination_sample=a*SPF+pos, samples=used, policy=why))
        old_clip, instants = old_unit(directory, unit, legacy, pins) if f == "ac4901" else (None, None)
        units.append(dict(unit=unit, source_peak=float(np.max(np.abs(target))),
                          old_s16_saturated_channels=old_clip, old_s16_saturated_instants=instants))
    check(Counter(x["bus"] for x in journal) == +Counter(SE=se, VOICE=voices), "missing cues")
    if buses:
        build, actual = read_sound_divide_values(binary, set(buses))
        check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b"
              and all(VOLUME_BUS[actual[k]] == v for k, v in buses.items()), "bus mismatch")
    peak = float(max(track.max(), -track.min()))
    check(np.isfinite(peak) and (peak > 0) == bool(se or voices), "unexpected peak")
    gain = min(1., .80/peak) if peak else 1.
    track *= gain
    trace = dict(source_peak=peak, gain=gain, pcm_sha256=sha(track), chapters=rows, cues=journal,
                 chapter_qa=units, sources=pins, corrected_frame_rounding=sum(
                     x["start_sample"] != x["from_ms_sample"] for x in journal),
                 legacy_clipped_units=sum(bool(x["old_s16_saturated_channels"]) for x in units),
                 legacy_clipped_channel_samples=sum(x["old_s16_saturated_channels"] or 0 for x in units))
    return track, trace


PCM = {
    "ac4901": "B2E4D9A4AB635B1B738A6CF32CF6F5DA34437CDB4D41F34DC643BF95441677A1",
    "ac6007": "ABD7CFC5D960DC34926E1769FE430D33A0DE09979BDD5544C18123C896F8D287",
    "ac7002": "1E9C6AD3CA6E0A51D1F09BEEEAA30243E65AD0EFB6C406769F529327DD30E212",
}
V20 = history.PLAN.with_name("native416_authoritative_longform_review_hub_v20_20261212.json")
RELEASE = "authority_v20_35families_20261212"


def validate_trace(family, trace):
    frames, count, se, voice, _ = TARGETS[family]
    rows, cues = trace["chapters"], trace["cues"]
    clock.grid(rows, frames)
    check(len(rows) == len(trace["chapter_qa"]) == count and trace["pcm_sha256"] == PCM[family],
          "unexpected mix")
    check(Counter(c["bus"] for c in cues) == +Counter(SE=se, VOICE=voice), "wrong bus counts")
    check(trace["corrected_frame_rounding"] == {"ac7002": 0, "ac4901": 1, "ac6007": 15}[family],
          "unexpected cue changes")
    for cue in cues:
        n = cue["chapter"]
        check(1 <= n <= count, "invalid chapter")
        row = rows[n-1]
        check(cue["unit"] == row.get("unit_id", row["event"])
              and cue["basis"] in (EVENT[family], PARENT[family])
              and cue["samples"] > 0 and cue["start_sample"] >= 0
              and abs(cue["start_sample"] - cue["from_ms_sample"]) <= 16
              and cue["destination_sample"] == SPF*row["start_frame"] + cue["start_sample"]
              and cue["destination_sample"] + cue["samples"] <= SPF*row["end_frame_exclusive"]
              and trace["sources"][cue["source"]] == cue["sha256"], "cue coverage")
    if family == "ac4901":
        check(trace["legacy_clipped_units"] == 201 and trace["legacy_clipped_channel_samples"] == 112826
              and all(r["old_s16_saturated_channels"] is not None for r in trace["chapter_qa"]),
              "unexpected legacy comparison")
    check(0 < trace["gain"] <= 1 and trace["gain"] * trace["source_peak"] <= .800001,
          "headroom lost")


def check_revision(group, report):
    f = group["family"]
    frames, _, _, _, embedded = TARGETS[f]
    source, = [g for g in read_plan(history.PLAN)["groups"] if g["family"] == f]
    check(file_sha256(history.PLAN) == BASE and report["base_plan_sha256"] == BASE
          and group["review_group_id"] == f + "_exhaustive_native416_v312"
          and report["schema"] == SCHEMA and report["family"] == f
          and report["source_evidence"] == source["evidence"]
          and report["media"] == group["media"] and report["strict_no_bgm"] is True
          and all(report.get(k) is False for k in ("publication_approved", "source_media_modified", "bilibili_uploaded"))
          and report["status"] == GATE and report["child_local_only_timing_leak_count"] == 0
          and report["blocked_p16_p17_p18_leak_count"] == 0, "unsafe revision")
    for k in ("title", "event_container_count", "unique_complete_presentation_count", "editorial_unit_count",
              "content_type"):
        check(group.get(k) == source.get(k), "scope change")
    verified(source["evidence"])
    validate_trace(f, report["mix"])
    checks = report["checks"]
    check(len(checks) == len(group["media"]) == len(source["media"])
          and len({row["aac_sha256"] for row in checks.values()}) == 1, "edition mismatch")
    for old, new in zip(source["media"], group["media"], strict=True):
        c = checks[old["edition"]]
        check(old["edition"] == new["edition"] and new["sha256"] != old["sha256"]
              and report["mix"]["sources"][old["path"]] == old["sha256"]
              and c["frames"] == new["frame_count"] == frames and c["chapters"] == embedded
              and c["picture_sha256"] == c["old_picture_sha256"] and len(c["picture_sha256"]) == 64
              and c["chapter_grid_unchanged"] is True and len(c["aac_sha256"]) == 64
              and clock.clean(c["after"]) and not clock.clean(c["before"]), "unverified remux")
    metrics = report["audio_check"]
    if f == "ac7002":
        check(metrics["peak_after"] == metrics["peak_before"] == 0, "silent lane changed")
    else:
        check(0 < metrics["peak_after"] < 1 < metrics["peak_before"]
              and metrics["min_cosine"] >= .96 and metrics["over_full_scale_after"] == 0,
              "audio regression")


def new_group(old, evidence, report):
    fields = ("family", "title", "content_type", "event_container_count", "unique_complete_presentation_count",
              "editorial_unit_count")
    return {**{k: old[k] for k in fields if k in old}, "audio_profile": "no_bgm",
            "review_group_id": old["family"]+"_exhaustive_native416_v312",
            "evidence": {"kind": KIND, **evidence}, "media": report["media"]}


def compare(old, candidate, pcm, trace, f):
    before, after = audio(old), audio(candidate)
    n = len(pcm)
    # The silent v94 concat has 1,856 excess decoded samples despite its nominal end PTS.
    check(len(before)-n == {"ac7002": 1856, "ac6007": 512, "ac4901": 640}[f],
          "v309 reference duration changed")
    check(n <= len(after) < n+1024, "new AAC sample count")
    peak = lambda x: float(np.max(np.abs(x)))
    metrics = dict(peak_before=peak(before), peak_after=peak(after),
                   over_full_scale_before=int((np.abs(before) > 1).sum()),
                   over_full_scale_after=int((np.abs(after) > 1).sum()),
                   decoded_pcm_sha256=sha(after), decoded_samples=len(after))
    if f != "ac7002":
        metrics["min_cosine"] = clock.similarity(pcm, after, trace["chapters"])
    return metrics


def package(dest, old_group, mode, pcm, trace, *, schema, base, compare_audio,
            make_group, validate, expected_embedded):
    """Encode once, stream-copy every picture, validate before publishing the group."""
    f = old_group["family"]
    frames = len(pcm)//SPF
    check(mode in ("build", "verify") and pcm.shape == (frames*SPF, 2)
          and pcm.dtype == np.dtype("<f4") and sha(pcm) == trace["pcm_sha256"], "unbound master")
    writing = mode == "build"
    check(not dest.exists() if writing else dest.is_dir(), f"unexpected destination: {dest}")
    if writing:
        dest.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".mix-") as work:
        stage = Path(work)/"candidate" if writing else dest
        aac = Path(work)/"new.m4a"
        if writing:
            (stage/"video").mkdir(parents=True)
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-n", "-f", "f32le", "-ar", "48000",
                            "-ac", "2", "-i", "pipe:0", "-af", "asettb=1/48000,asetpts=N",
                            "-c:a", "aac", "-b:a", "192k", str(aac)], input=memoryview(pcm).cast("B"), check=True)
        checks, media = {}, []
        for m in old_group["media"]:
            edition, old = m["edition"], Path(m["path"])
            rel = Path("video")/old.name
            new = stage/rel
            if writing:
                ff("-n", "-i", old, "-i", aac, "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", 0,
                   "-map_chapters", 0, "-c", "copy", "-movflags", "+faststart", new)
            probe = probe_media(new)
            validate_media_contract(m, probe, f)
            media.append(dict(edition=edition, path=str(dest/rel), sha256=file_sha256(new), **probe))
            cs = chapters(old)
            check(len(cs) == expected_embedded, "changed chapter table")
            check(all(abs(float(a["start_time"])*30-b["start_frame"]) < .04
                      and abs(float(a["end_time"])*30-b["end_frame_exclusive"]) < .04
                      for a, b in zip(cs, trace["chapters"])), "chapter grid")
            checks[edition] = dict(frames=frames, chapters=len(cs), chapter_grid_unchanged=cs == chapters(new),
                                   old_picture_sha256=clock.stream_sha(old, "v:0"),
                                   picture_sha256=clock.stream_sha(new, "v:0"),
                                   aac_sha256=clock.stream_sha(new, "a:0"),
                                   before=clock.packets(old, frames), after=clock.packets(new, frames))
            if edition == "none":
                metrics = compare_audio(old, new, pcm, trace, f)
                print("AUDIO", f, metrics, flush=True)
        report = dict(schema=schema, family=f, base_plan_sha256=base, source_evidence=old_group["evidence"],
                      media=media, mix=trace, checks=checks, audio_check=metrics, status=GATE,
                      publication_approved=False, strict_no_bgm=True, child_local_only_timing_leak_count=0,
                      blocked_p16_p17_p18_leak_count=0, source_media_modified=False, bilibili_uploaded=False)
        name = "PRODUCTION_VERIFICATION.json"
        raw = history.json_bytes(report)
        group = make_group(old_group, dict(path=str(dest/name), sha256=sha(raw)), report)
        validate(group, report)
        sums = {name: sha(raw), **{Path(m["path"]).relative_to(dest).as_posix(): m["sha256"] for m in media}}
        artifacts = {name: raw, "SHA256SUMS.txt": "".join(f"{v}  {k}\n" for k, v in sums.items()).encode()}
        if writing:
            history.save(stage, artifacts)
            stage.rename(dest)
        for k, v in artifacts.items():
            check((dest/k).read_bytes() == v, "verification record changed")
        print("PASS", mode, f, sha(raw), flush=True)
        return group


def process(root, old_group, mode):
    f = old_group["family"]
    pcm, trace = mix(old_group, root)
    validate_trace(f, trace)
    print("CHECK", f, trace["pcm_sha256"], trace["legacy_clipped_units"],
          trace["legacy_clipped_channel_samples"], trace["source_peak"], flush=True)
    if mode != "preflight":
        return package(root/OUTPUT/f, old_group, mode, pcm, trace, schema=SCHEMA, base=BASE,
                       compare_audio=compare, make_group=new_group, validate=check_revision,
                       expected_embedded=TARGETS[f][-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("preflight", "build", "verify"), default="preflight")
    parser.add_argument("--family", choices=tuple(TARGETS), action="append")
    parser.add_argument("--write-plan", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    base = base_groups(root)
    selected = args.family or list(base)
    if args.write_plan:
        check(args.mode == "verify" and selected == list(base), "verify all families before proposing v20")
    groups = [process(root, base[f], args.mode) for f in selected]
    if args.write_plan:
        plan = dict(schema=read(history.PLAN)["schema"], release_id=RELEASE,
                    base_plan=dict(filename=history.PLAN.name, sha256=BASE),
                    base_index_sha256=INDEX, replace_groups=groups)
        history.save(V20.parent, {V20.name: history.json_bytes(plan)})
        print("PLAN", file_sha256(V20))


if __name__ == "__main__":
    main()
