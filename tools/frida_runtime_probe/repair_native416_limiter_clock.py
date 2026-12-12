"""Reproduce the seven 2026-08 pre-AAC masters and replace only their sound.

These are not v312's PCM16 intermediates. A successful re-creation must match
the individual AND full-scene floating-point hashes in the original QA.
"""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_shared_endings as v20
from . import audit_native416_review_voice_grid as grid
from . import repair_native416_mix_headroom as mix
from . import report_final_media_history as history
from .audit_final_media_history import check, file_sha256, read, sha
from .build_ac0005_title_audio_revision import audio, ff
from .build_native416_authoritative_longform_review_hub import read_plan
from .measure_native416_overlap_audio import limiter_lag
from .rebuild_native416_sample_clock import SPF, clean, grid as check_grid, ogg_samples, similarity, stream_sha
from .resolve_ac1104_event_audio_authority import extract_runtime_caption_nodes

OUTPUT = "no_bgm_editions_v316_native416_limiter_clock_20261213"
KIND = "limiter_clock_revision"
RELEASE = "authority_v21_35families_20261213"
PLAN = mix.V20.with_name("native416_authoritative_longform_review_hub_v21_20261213.json")
SCHEMA = "native416_limiter_clock_v316"
# frames, spans, SE, VOICE, excluded BGM
TARGETS = {
    "ac7206": (1620, 14, 14, 14, 2), "ac1101": (2851, 13, 20, 29, 2),
    "ac1104": (4221, 17, 29, 52, 2), "ac7205": (3827, 21, 32, 9, 3),
    "ac7210": (1354, 5, 6, 4, 0), "ac1102": (4091, 15, 21, 33, 2),
    "ac1103": (3114, 13, 23, 34, 2),
}
DIRECT = "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985"
COMPONENTS = "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E"
OGGS = "9CF7BD8914D3D7441D6030A9D5892F0A231477B7799C563A755BD04A928DA378"
MOTION = "B160C01F745381D97ACB9C305EFB9A2A56E8E8FF23DA9C0F9379C61A8F2618ED"
BANANA = "03714B782C1C7915BDCD306421D47CD4C77487EA50CAAA7BD04C9DE02953E329"
RUNTIME = "35A74060A77B6378245FC593942CCE22A7E0B62E1FF06B6247A5C73532EAFEBC"
INTRO = {"ac7206_001": "10404", "ac1104_002": "1095", "ac1104_008": "1098", "ac7205_001": "10385"}
# Pin the full validated cue journal, exclusion set, pre-AAC reconstruction,
# prior captions and all 98 chapter clocks, not just the number of requests.
TRACES = {
    "ac7206": "89C5B4C2E3471D6C714B0448AC0A8DCA10F9E50CFB6D6739ED1EAE0F90CBCE31",
    "ac1101": "D349670EED34B154195166952331993089248F02FA024A446802E59FB215642F",
    "ac1104": "3D35C64EDE4E003DDD202601223FDAE2131CD3C5D02E2EA7F1A8B37D3ACFB03F",
    "ac7205": "52869C9F0C68646440ED4E29FE952C35EC4E481F7A9CF78C80C67F0F91D7222A",
    "ac7210": "C858F6971D599D01A39A330F0212528E1131396A180A3340AFEEB4473A8342BD",
    "ac1102": "B4EA8E54A6B72B38B0B253923753B1C622A76D3048C2D87CF19274A8269A6B80",
    "ac1103": "F987DED1D04751DC3017553A5FB0F6CCBE10D850A4B9E45D0FC706EFD2E9B9A5",
}


def legacy_pcm(cues, samples):
    """Historical filter replay only. Never use this delayed result to encode."""
    args, parts = [], []
    for i, c in enumerate(cues):
        args.extend(["-i", c["path"]])
        parts.append(f"[{i}:a:0]adelay={c['start_ms']}:all=1,aresample=48000,"
                     f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a{i}]")
    labels = "".join(f"[a{i}]" for i in range(len(parts)))
    parts.append(f"{labels}amix=inputs={len(parts)}:duration=longest:normalize=0:dropout_transition=0,"
                 f"alimiter=limit=0.95,apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB[mix]")
    raw = ff(*args, "-filter_complex", ";".join(parts), "-map", "[mix]", "-f", "f32le",
             "-acodec", "pcm_f32le", "-ar", "48000", "-ac", "2", "-")
    return np.frombuffer(raw, "<f4").reshape(-1, 2)


def source_wave(path, granule):
    """Recover the actual EOS, not the length reported by a padded final packet."""
    normal = audio(path)
    if len(normal) == granule:
        return normal, 0
    delta = len(normal)-granule
    check(delta == -128 or (delta == 987 and granule == 14821 and file_sha256(path) ==
          "DFC83B3DB79BF4B5E4CB381971A1641D4AF206820A8FE81C5F64851C05F50923"), "unexpected Vorbis tail")
    raw = ff("-flags2", "+skip_manual", "-i", path, "-map", "0:a:0", "-ar", "48000", "-ac", 2,
             "-f", "f32le", "-")
    wave = np.frombuffer(raw, "<f4").reshape(-1, 2)[128:128+granule]
    n = min(len(normal), granule)
    check(len(wave) == granule and np.array_equal(wave[:n], normal[:n]), "unproven Vorbis priming")
    return wave, delta


def bounded_length(event, request, bus, remaining, wave):
    check(remaining > 0 and len(wave) > 0, "empty cue or outside span")
    if remaining >= len(wave):
        return len(wave), "full"
    extra = len(wave)-remaining
    check(bus == "SE" and (extra == 1 or (event, request, extra) == ("ac7205_009", "10393", 27)),
          "unexplained source overrun")
    peak = float(np.abs(wave[remaining:]).max())
    if peak:
        check(extra == 1 and INTRO.get(event) == request and peak < .0001, "active tail overrun")
        return remaining, "single_sub_minus80_sample_outside_editorial_boundary"
    return remaining, "zero_eos_outside_editorial_boundary"


def base():
    check(file_sha256(mix.V20) == v20.PLAN, "base plan drift")
    plan = read_plan(mix.V20)
    index = Path(plan["hub_root"])/"releases"/mix.RELEASE/"HUMAN_REVIEW_INDEX.json"
    check(plan["release_id"] == mix.RELEASE and file_sha256(index) == v20.INDEX, "wrong v20")
    return {g["family"]: g for g in plan["groups"] if g["family"] in TARGETS}


def original(group, pins):
    f = group["family"]
    record = group["evidence"]
    payload = v20.pinned(pins, Path(record["path"]), record["sha256"])
    check(group["media"] == payload["media"], "prior media inventory")
    if f == "ac1102":
        from .repair_ac1102_voice_captions import check_revision
        check_revision(group, payload)
        for row in payload["checks"].values():
            history.link(pins, Path(row["srt_path"]), row["srt_sha256"])
        record = payload["source_evidence"]
        payload = v20.pinned(pins, Path(record["path"]), record["sha256"])
    check(payload["strict_no_bgm"] is True, "prior policy")
    folder = Path(payload["media"][0]["path"]).parents[1]
    m = v20.pinned(pins, folder/"manifests/family_editions_manifest.json", grid.MANIFESTS[f])
    art = m["artifacts"]
    qa = v20.pinned(pins, folder/art["qa"]["path"], art["qa"]["sha256"])
    check(m["series_proposal_binding"]["status"] == "current_identity_bound"
          and m["status"] == "AUTOMATED_QA_PASSED" and qa["status"] == "passed" and m["audio_profile"] == "no_bgm"
          and m["ordered_events"] == qa["events"] == [s["event"] for s in m["timeline"]]
          and m["timeline"] == qa["timeline"] and m["selected_editions"] == ["none", "ja", "zh"],
          "unverified timeline")
    for row in group["media"]:
        history.link(pins, Path(row["path"]), row["sha256"])
        check(stream_sha(Path(row["path"]), "a:0") == qa["audio_master_packet_sha256"], "prior audio drift")
        if f != "ac1102" or row["edition"] == "none":
            check(art["video_"+row["edition"]]["sha256"] == row["sha256"], "unbound edition")
    for role in ("subtitles_ja", "subtitles_zh", "no_bgm_audio_master"):
        history.link(pins, folder/art[role]["path"], art[role]["sha256"])
    binding = m["series_proposal_binding"]
    docs = {k: v20.pinned(pins, Path(binding["production_manifest_root"])/"events"/(k+".json"), digest)
            for k, digest in binding["event_manifest_sha256"].items()}
    check(set(docs) == set(m["ordered_events"]) and len(docs) == len(m["timeline"]), "scope drift")
    return m, qa, docs


def voice_map(root, pins, f, docs, direct):
    rows = [x for x in direct["callbacks"] if x["family"] == f and x["event"] in docs]
    result = {(x["event"], x["request"]): x for x in rows}
    check(len(rows) == len(result) and not any(x["event"] in docs for x in direct["non_direct"]),
          "ambiguous callback")
    if f == "ac1102":
        inactive = result.pop(("ac1102_008", "4034"))
        check(inactive["comparison"] == "NO_INLINE_KEY", "missing-key exception changed")
        prior = v20.pinned(pins, root/"runtime_ac1102_story_scene_motion_v77_20260818/AC1102_RUNTIME_SCENE_MOTION.json",
                           "8E4A2469FB3356A9FDDD54A8C376DA63E59634B9F33BC4746E05CAC353CE2ED6")
        grid.no_key(prior, inactive["event"], inactive["host"])
    if f == "ac1104":
        event, req = "ac1104_017", "2677"
        ref = docs[event]["strict_no_bgm_sound_bus_contract"]["evidence_path"]
        authority = v20.pinned(pins, Path(ref), BANANA)
        nodes = extract_runtime_caption_nodes(v20.pinned(pins, Path(authority["inputs"]["runtime_scene_motion"]), MOTION))
        by_name = {(x["event"], x["z2d_name"]): x["start_frame"] for x in nodes}
        for row in authority["audio_rows"]:
            if row["volume_bus"] == "VOICE":
                check(by_name[row["event"], row["z2d_name"]] == row["start_frame"], "runtime host drift")
        extra, = [x for x in authority["audio_rows"] if x["event"] == event and str(x["request_id"]) == req]
        check(extra["start_frame"] == 302 and result[event, "6214"]["predicted_frame"] == 159
              and (event, req) not in result, "banana callback collision")
        result[event, req] = dict(host=extra["z2d_name"], sound_id=extra["sound_id"], predicted_frame=302,
                                  bus="VOICE")
    return result


def runtime_sounds(docs, pins):
    if "ac1103_013" not in docs:
        return {}
    src, = docs["ac1103_013"]["runtime_event_manifest_sources"]
    check(src["sha256"] == RUNTIME, "runtime evidence drift")
    doc = v20.pinned(pins, Path(src["path"]), RUNTIME)
    rows = {x["request_id"]: x for x in doc["sound_assets"]}
    check(doc["event"] == "ac1103_013" and len(rows) == len(doc["sound_assets"]) == 8
          and rows["229"]["sound_resource_id"] == "554", "runtime scope")
    return rows


def onset(event, cue, voices, runtime):
    req, ms = cue["request_id"], cue["start_ms"]
    check(type(ms) is int and ms >= 0, "bad clock")
    is_voice = cue["source"] == "z2d_req_sound"
    if is_voice:
        host = voices[event, req]
        check(cue.get("event_global_start_resolved") is True and host["bus"] == "VOICE"
              and int(cue["ogg_name"][4:9]) == host["sound_id"], "unbound child voice")
    if event == "ac1103_013":
        actual = runtime[req]
        check(cue.get("evidence") == "official_runtime_capture" and actual["relative_ms"] == ms
              and actual["ogg_name"] == cue["ogg_name"] and req != "229", "runtime clock")
        return ms*48, "runtime_ms"
    if not is_voice:
        check(cue["source"] == "event_audio_component", "unclassified source")
        return ms*48, "event_ms"
    frame = cue.get("event_global_start_frame")
    check(type(frame) is int and frame == host["predicted_frame"] and cue["z2d_name"] == host["host"]
          and frame >= 0 and abs(ms*48 - frame*SPF) <= 16 and cue.get("callback_exec_frame", 0) == 0
          and cue["timing_scope"] in {"event_global_exact_parent_scene_and_motion_key",
                                      "event_global_exact_parent_scene_and_child_callback"}, "unproven parent frame")
    return frame*SPF, "parent_frame"


def scope(root, f, docs, pins):
    ref = root/"native416_review_coverage_v314_20261212"
    leaves = [x for x in v20.pinned(pins, ref/"EVENT_COMPONENTS.csv", COMPONENTS) if x["event"] in docs]
    bgm = [x for x in leaves if x["bus"] == "BGM"]
    direct = v20.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", DIRECT)
    voices = voice_map(root, pins, f, docs, direct)
    runtime = runtime_sounds(docs, pins)
    raw = Counter((x["event"], x["request"], x["ogg_name"], int(x["start_ms"])) for x in leaves if x["bus"] == "SE")
    duplicates = {k: n for k, n in raw.items() if n > 1}
    check(duplicates == ({("ac1104_013", "1103", "snd_04412_bank03_ogg_09020.ogg", 0): 2}
                         if f == "ac1104" else {}), "unexplained component alias")
    expected = Counter({(e, req, name, runtime[req]["relative_ms"] if e == "ac1103_013" else ms): 1
                        for e, req, name, ms in raw})
    observed = Counter((e, x["request_id"], x["ogg_name"], x["start_ms"]) for e, d in docs.items()
                       for x in d["audio"] if x["source"] == "event_audio_component")
    check(expected == observed and len(bgm) == TARGETS[f][-1] and len(leaves) == sum(raw.values()) + len(bgm),
          "event component set changed")
    check(Counter(voices.keys()) == Counter((e, c["request_id"]) for e, d in docs.items()
          for c in d["audio"] if c["source"] == "z2d_req_sound"), "voice request set changed")
    if runtime:
        check(Counter(c["request_id"] for c in docs["ac1103_013"]["audio"]) ==
              Counter(k for k in runtime if k != "229"), "runtime request set")
    refs = v20.pinned(pins, ref/"OGG_SOURCES.json", OGGS)
    return voices, direct["sources"], refs, runtime, bgm


def bind_wave(cue, event, pins, snapshots, voices, refs, cache):
    req = cue["request_id"]
    name, path = cue["ogg_name"], Path(cue["path"])
    sid = int(name[4:9])
    digest = history.link(pins, path)
    check(path.name == name and cue["code_name"].split("_")[0] == str(sid) and cue.get("sound_id", sid) == sid,
          "source ID")
    for label in (" audio ", " audio request "):
        snap = snapshots[event+label+req]
        check(snap["path"] == str(path) and snap["sha256"] == digest, "source snapshot mismatch")
    if cue.get("timing_override_source"):
        override = Path(__file__).parent/"z2d_event_timing_overrides"/Path(cue["timing_override_source"]).name
        history.link(pins, override, cue["timing_override_sha256"])
    bus = "VOICE" if cue["source"] == "z2d_req_sound" else "SE"
    check(cue.get("volume_bus", bus) == bus and cue.get("strict_no_bgm_disposition", "RETAIN_VERIFIED_"+bus)
          == "RETAIN_VERIFIED_"+bus, "unproven bus")
    if bus == "SE" or req != "2677":
        ref = refs[name] if bus == "SE" else voices[req]
        check(ref["path"] == str(path) and ref["sha256"] == digest, "secondary source binding")
    else:
        check((event, sid) == ("ac1104_017", 15435), "unexpected indirect voice")
    if path not in cache:
        granule = ogg_samples(path.read_bytes())
        cache[path] = source_wave(path, granule)
    wave, delta = cache[path]
    check(abs(len(wave)-48*cue["duration_ms"]) <= 48, "duration or EOS mismatch")
    return wave, delta, bus, sid, digest


def remix(root, group):
    f = group["family"]
    frames, spans, se, voice, excluded = TARGETS[f]
    pins = {}
    m, qa, docs = original(group, pins)
    snaps = {s["label"]: s for s in m["source_snapshots"] if s["path"].endswith(".ogg")}
    voices, direct, refs, runtime, bgm = scope(root, f, docs, pins)
    check(len(snaps) == 2*(se+voice) and len(docs) == spans, "audio inventory")
    static = v20.pinned(pins, root/"native416_slot_screen_v273_20261212/SLOT_SCREEN.json", mix.SLOT)["static"]
    binary = Path(static["game_path"])
    history.link(pins, binary, static["game"]["sha256"])
    expected_bus = {int(c["sound_id"]): "BGM" for c in bgm}
    out = np.zeros((frames*SPF, 2), "<f4")
    legacy = np.zeros_like(out)
    journal, spans_qa, chapters, waves = [], [], [], {}
    for s, prior in zip(m["timeline"], qa["event_pcm_audits"], strict=True):
        event = s["event"]
        d = docs[event]
        a, b = s["start_sample"], s["end_sample"]
        check(a == s["start_frame"]*SPF and b == s["end_frame"]*SPF and s["inserted_gap_frames"] == 0
              and event == prior["event"] == d["event"] and d["render_frame_count"]*SPF == b-a
              and prior["presentation_samples"] == b-a, "edit clock mismatch")
        chapters.append(dict(event=event, start_frame=s["start_frame"], end_frame_exclusive=s["end_frame"]))
        for c in d["audio"]:
            wave, delta, bus, sid, digest = bind_wave(c, event, pins, snaps, direct, refs, waves)
            check(expected_bus.setdefault(sid, bus) == bus, "conflicting bus")
            pos, basis = onset(event, c, voices, runtime)
            used, policy = bounded_length(event, c["request_id"], bus, b-a-pos, wave)
            out[a+pos:a+pos+used] += wave[:used]
            journal.append(dict(unit=event, request=c["request_id"], sound_id=sid, bus=bus, source=c["path"],
                                sha256=digest, basis=basis, original_ms=c["start_ms"], start_sample=pos,
                                destination_sample=a+pos, samples=used, granule=len(wave), decoder_delta=delta,
                                policy=policy, outside_peak=float(abs(wave[used:]).max(initial=0))))
        old = legacy_pcm(d["audio"], b-a)
        check(sha(old) == prior["sha256"] and np.isfinite(old).all() and not np.any(old[:239])
              and float(abs(old).max()) <= 1, f"{event} pre-encode master mismatch")
        legacy[a:b] = old
        spans_qa.append(dict(event=event, prior_pcm=prior["sha256"], prior_peak=float(abs(old).max()),
                             at_full_scale=int((abs(old) == 1).sum()), last_239_peak=float(abs(out[b-239:b]).max())))
    check_grid(chapters, frames)
    check(sha(legacy) == qa["source_scene_pcm_f32le_sha256"], "old f32 master drift")
    build_id, buses = mix.read_sound_divide_values(binary, set(expected_bus))
    check(build_id == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b"
          and all(mix.VOLUME_BUS[buses[k]] == v for k, v in expected_bus.items()), "sound table mismatch")
    check(Counter(c["bus"] for c in journal) == Counter(SE=se, VOICE=voice), "wrong mix inventory")
    peak = float(abs(out).max())
    check(np.isfinite(peak) and peak > 0, "empty or nonfinite PCM")
    gain = min(1., .8/peak)
    out *= gain
    trace = dict(chapters=chapters, chapter_qa=spans_qa, cues=journal, excluded=bgm, sources=pins,
                 raw_peak=peak, gain=gain, pcm_sha256=sha(out), legacy_sha256=sha(legacy),
                 legacy_aac=qa["audio_master_packet_sha256"], legacy_delay_samples=239,
                 decoder_tail_deltas={p.name: delta for p, (w, delta) in waves.items() if delta})
    return out, trace


def compare(old, new, pcm, trace, family):
    before, after = audio(old), audio(new)
    check(len(before) == len(after) and len(pcm) <= len(after) < len(pcm)+1024, "decoder length")
    i, k = np.unravel_index(abs(before).argmax(), before.shape)
    # An overrange in the float decode can disappear in the s16 statistics.
    short = np.frombuffer(ff("-i", old, "-map", "0:a:0", "-f", "s16le", "-"), "<i2").reshape(-1, 2)
    mask = np.abs(before) > 1
    check(short.shape == before.shape and np.all(short[mask] == np.where(before[mask] > 0, 32767, -32768)),
          "integer decode does not explain overshoot")
    return dict(peak_before=float(abs(before).max()), peak_after=float(abs(after).max()),
                old_peak_sample=int(i), old_peak_channel=int(k), old_decoder_excess=int(mask.sum()),
                new_decoder_excess=int((abs(after)>1).sum()), decoded_sha256=sha(after),
                min_cosine=similarity(pcm, after, trace["chapters"]))


def group_for(old, binding, report):
    return dict(old, review_group_id=old["family"]+"_exhaustive_native416_v316", audio_profile="no_bgm",
                evidence=dict(binding, kind=KIND), media=report["media"])


def validate(group, report):
    f = group["family"]
    old = base()[f]
    frames, spans, se, voice, excluded = TARGETS[f]
    check(group == group_for(old, group["evidence"], report) and group["evidence"]["kind"] == KIND
          and report["family"] == f and report["schema"] == SCHEMA and report["base_plan_sha256"] == v20.PLAN
          and report["source_evidence"] == old["evidence"] and report["strict_no_bgm"] is True
          and report["status"] == mix.GATE and report["child_local_only_timing_leak_count"] == 0
          and report["blocked_p16_p17_p18_leak_count"] == 0 and all(report.get(k) is False for k in
          ("publication_approved", "bilibili_uploaded", "source_media_modified")), "unsafe replacement")
    trace = report["mix"]
    check(sha(history.json_bytes(trace)) == TRACES[f], "changed replay evidence")
    check_grid(trace["chapters"], frames)
    check(len(trace["chapters"]) == len(trace["chapter_qa"]) == spans and trace["legacy_delay_samples"] == 239
          and len(trace["excluded"]) == excluded and all(x["bus"] == "BGM" for x in trace["excluded"])
          and Counter(c["bus"] for c in trace["cues"]) == Counter(SE=se, VOICE=voice)
          and 0 < trace["gain"] <= 1 and 0 < trace["raw_peak"]*trace["gain"] <= .800001, "invalid trace")
    check(trace["sources"][old["evidence"]["path"]] == old["evidence"]["sha256"], "missing prior evidence")
    if f == "ac1102":
        from .repair_ac1102_voice_captions import check_revision
        # The revision retains the corrected JA/ZH pictures, not v120's captions.
        pins = {}
        prior = v20.pinned(pins, Path(old["evidence"]["path"]), old["evidence"]["sha256"])
        check_revision(old, prior)
        for entry in prior["checks"].values():
            history.link(pins, Path(entry["srt_path"]), entry["srt_sha256"])
        check(pins.items() <= trace["sources"].items(), "lost caption lineage")
    check(len(group["media"]) == len(report["checks"]) == 3
          and len({c["aac_sha256"] for c in report["checks"].values()}) == 1, "mixed editions")
    for a, b in zip(old["media"], group["media"], strict=True):
        c = report["checks"][b["edition"]]
        check(a["edition"] == b["edition"] and b["sha256"] != a["sha256"]
              and trace["sources"][a["path"]] == a["sha256"] and b["frame_count"] == c["frames"] == frames
              and c["chapters"] == 0 and c["chapter_grid_unchanged"] is True
              and len(c["old_picture_sha256"]) == 64 and c["old_picture_sha256"] == c["picture_sha256"]
              and len(c["aac_sha256"]) == 64 and c["aac_sha256"] != trace["legacy_aac"]
              and all(clean(c[w]) and not c[w]["end_error_samples"] for w in ("before", "after")),
              "changed picture, missing clock or audio replacement")
    a = report["audio_check"]
    check(a["peak_before"] > 1 and a["old_decoder_excess"] > 0 and 0 < a["peak_after"] < 1
          and a["new_decoder_excess"] == 0 and a["min_cosine"] >= .96, "decoded regression")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("preflight", "build", "verify"), default="preflight")
    cli.add_argument("--family", choices=tuple(TARGETS), action="append")
    cli.add_argument("--write-plan", action="store_true")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    old = base()
    selected = args.family or list(TARGETS)
    check(len(set(selected)) == len(selected) and set(old) == set(TARGETS), "family scope")
    check(not args.write_plan or (args.mode == "verify" and selected == list(TARGETS)), "verify all before proposing")
    check((limiter_lag(False), limiter_lag(True)) == (239, 0), "limiter behavior changed")
    groups = []
    for f in selected:
        group = old[f]
        pcm, trace = remix(root, group)
        check(sha(history.json_bytes(trace)) == TRACES[f], "preflight drift")
        print("CHECK", f, trace["pcm_sha256"], sha(history.json_bytes(trace)), trace["raw_peak"], flush=True)
        if args.mode != "preflight":
            groups.append(mix.package(root/OUTPUT/f, group, args.mode, pcm, trace, schema=SCHEMA, base=v20.PLAN,
                                      compare_audio=compare, make_group=group_for, validate=validate, expected_embedded=0))
    if args.write_plan:
        plan = dict(schema=read(mix.V20)["schema"], release_id=RELEASE,
                    base_plan=dict(filename=mix.V20.name, sha256=v20.PLAN),
                    base_index_sha256=v20.INDEX, replace_groups=groups)
        history.save(PLAN.parent, {PLAN.name: history.json_bytes(plan)})
        print("PLAN", file_sha256(PLAN))


if __name__ == "__main__":
    main()
