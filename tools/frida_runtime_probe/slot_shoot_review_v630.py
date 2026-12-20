"""Editorial comparison of existing footage. Never authorizes a game timing or publication."""
import hashlib
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import numpy as np

from . import material_comparison_v629 as prior
from . import slot_photoshoot_v626 as shoot

base, v, m = prior.base, prior.v, prior.m
check, one, film = v.require, shoot.one, base.captions.film
PINS = {**shoot.PINS, 626: prior.audit.PINS[626], 628: prior.PINS[628],
        629: (prior.OUT.as_posix(), "5F4126CE60FA9CC52DF45D7C0D6171EC86B1C2044CC41AD1166D3315D0DF29B7")}
FAMILY = "ac0910"
TITLE = "七海八千代的模特拍摄【七套造型】"
STEM = "S01_" + TITLE + "_ac0910"
PATHS = {lang: f"{folder}/story/{STEM}__{lang}.mp4"
         for lang, folder in (("zh", "ZH"), ("ja", "JP"), ("none", "NONE"))}
TOTAL = 1293
SAMPLES = TOTAL * 1600
INTRO = "同一场拍摄，八千代会换上哪套衣服？便装、连衣裙、礼服、浴衣、女仆装、泳装，最后还有一句特别的邀请。"
FOCUS = ("试审剪辑，不是单局实录。14.333 秒看开场接便装，38.900 秒听「和我签订契约，成为魔法少女吧！」"
         "检查快门声是否盖住开头，末尾是否完整。不含通用转场与奖励叠层。")


def validate_shots(shots, parts, planes, bounds):
    check(len(shots) == 8 and len(parts) == len(planes) == len(bounds) == 16, "scope")
    first = 0
    for shot, n, extra in zip(shots, (430, 119, 119, 119, 119, 119, 119, 149),
                              (65, 0, 0, 0, 0, 0, 0, 4), strict=True):
        check((shot["first"], shot["end"], shot["beyond_cut"]) == (first, first+n, extra)
              and not shot["session_claim"], "shot geometry")
        pair = [p for p in parts if p["event"] == shot["event"]]
        check(len(pair) == 2, "intro + authored hold")
        for p in pair:
            k = p["identity"]
            a, z = planes[k], bounds[k]
            check(p["start_frame"] == first and p["end_exclusive"] == first+p["frames"]
                  and (int(z["first"]), int(z["end"])) == (first, first+p["frames"])
                  and z["event"] == shot["event"] and z["auto_remove"] == "False", "source range")
            check(a["name"] == p["name"] and a["group"] == "EDL_ONLY"
                  and a["frames"] == a["opaque"] == str(p["frames"]) and a["alpha_min"] == "255"
                  and not a["same_pair"] and not a["same_colour"], "opacity/overlap")
            first += p["frames"]
        check(first == shot["end"] and sum(int(bounds[p["identity"]]["beyond_first"]) for p in pair)
              == extra, "unique tail")
    check(first == TOTAL and len({p["digest"] for p in parts}) == 16, "film extent or duplicate")


def prepare(src):
    # Re-evaluate the evidence, not just the prior checklist. Its EDL still grants NO gameplay approval.
    original, tables, srt = shoot.inspect(src)
    check(not original["render_allowed"] and not original["with_bgm"], "baseline changed")
    for name, rows in tables.items():
        check([{k: str(vv) for k, vv in z.items()} for z in rows] == src.rows(626, name), name)
    for name, txt in srt.items():
        check(src.path(626, name).read_text("utf-8") == txt, "translation")
    rows = src.rows(629, "记录/素材与场景待判")
    check(not any(x["family"] == FAMILY for x in src.rows(629, base.HOLDS)), "held")
    planes = m.index([x for x in src.rows(628, "PLANES") if x["group"] == "EDL_ONLY"], "identity")
    bounds = m.index(src.rows(628, "SHOTS"), "identity")
    parts, scans = [], {}
    for p in tables["SOURCES"]:
        k = p["identity"]
        x = one(rows, identity=k)
        check(x["owner"] == FAMILY and x["events"] == p["event"] and x["embedded"] == "ABSENT"
              and x["material_state"] == "CHECK_MATERIAL_VS_SCENE" and not x["catalogue_id"]
              and x["path"] == p["mp4"] and x["mp4_sha256"] == p["sha256"]
              and x["story_credit"] == x["render_allowed"] == "False", k)
        scan = v.probe(Path(p["mp4"]), p["frames"], p["sha256"])
        check(scan["frame_sequence"] == p["digest"] == x["sequence"] and
              scan["source_audio"] == "absent" and scan["payload_sequence"] == x["packets"], k)
        scans[k] = scan
        parts.append(dict(p, name=p["source"], path=p["mp4"], start_frame=p["global_first"],
                          end_exclusive=p["global_end"]))
    validate_shots(tables["SHOTS"], parts, planes, bounds)
    check(src.doc(628, "SUMMARY")["movie_overlap"] == dict(first_pair=976, repeat_local=302, repeat_other=15,
                                                          beyond=69, beyond_first=69), "frame accounting")
    return tables, parts, scans


def cue(x, shots):
    shot = shots[x["event"]]
    role = (x["bus"], x["slot"], x["clock"], x["local_first"])
    if x["request"] == "3184":
        check(x["event"] == "ac0910_008" and role == ("VOICE", "8", "parent_frame", 36800)
              and x["end_sample"] == 1988791, "not a parent voice")
    else:
        check(x["request"] == shot["se"] and role == ("SE", "3", "event_ms", 0), "unbound SE")
    a, b = x["first_sample"], x["end_sample"]
    check(a == shot["first"]*1600 + x["local_first"] and b == shot["first"]*1600 + x["local_end"]
          and 0 <= a < b <= SAMPLES and x["plays_in_plan"] == 1, "sample bounds")
    return a, b


def mix(tables):
    shots = m.index(tables["SHOTS"], "event")
    items = m.index(tables["AUDIO"], "request")
    check(set(items) == set(shoot.SLATE) | {"3184"}, "expected request set")
    effects, voice = np.zeros((2, SAMPLES, 2), dtype="f8")
    details = []
    for req, x in items.items():
        a, b = cue(x, shots)
        pcm = shoot.ogg.exact(Path(x["original"]), x["sha256"], b-a)
        check(pcm.shape == (b-a, 2) and shoot.ogg.sha(pcm.astype("<f4").tobytes()) == x["pcm"], req)
        tail = shots[x["event"]]["end"] * 1600 - a
        peak = float(np.max(np.abs(pcm[tail:]), initial=0))
        check(peak < 1e-4 and not x["above_minus48"], "audible carry")
        details.append(dict(x, carry_samples=max(0, len(pcm)-tail), carry_peak=peak))
        target = voice if x["bus"] == "VOICE" else effects
        target[a:b] += pcm
    check([x["carry_samples"] for x in details if x["carry_samples"]] ==
          [2, 2, 28155, 32123, 32059, 31610], "tails")
    lo, hi = cue(items["3184"], shots)
    check((lo, hi) == (1867200, 1988791), "cue offset")
    # One common peak trim only. No guess about official volume, duck, stop or fade.
    raw = voice+effects
    gain = float(shoot.audio.mix.peak_gain(float(np.abs(raw).max())))
    pcm = (raw*gain).astype("<f4")
    risk = shoot.audio.activity(voice[lo:hi], effects[lo:hi], lo, -36)
    check(risk["active"] == 232 and risk["se_stronger"] == 45, "overlap")
    return pcm, details, dict(common_gain=gain, voice_overlap=risk, pcm_sha256=shoot.ogg.sha(pcm.tobytes()))


def audio_check(master, pcm, details):
    buf = v.run(*film.FF, "-i", master, "-map", "0:a:0", "-f", "f32le", "-")
    out = np.frombuffer(buf, "<f4").reshape(-1, 2)
    extra = len(out) - SAMPLES
    check(0 <= extra < 1024 and np.isfinite(out).all(), "AAC duration")
    out = out[:SAMPLES]
    def corr(a, b):
        p = float(np.sum(a*b, dtype="f8"))
        return round(p / (float(np.sum(a*a, dtype="f8")) * float(np.sum(b*b, dtype="f8"))) ** .5, 6)
    result = {}
    for x in details:
        a, b = x["first_sample"], x["end_sample"]
        # Compare actual mixture around every onset, not the voice in isolation.
        f, g = pcm[a:b], out[a:b]
        scores = [corr(f[2:-2], g[2+i:len(g)-2+i]) for i in range(-2,3)]
        check(scores[2] == max(scores) and scores[2] > .97, ("AAC sync", x["request"], scores))
        result[x["request"]] = scores[2]
    peak = float(np.abs(out).max())
    check(peak < 1, ("decoded peak", peak))
    return dict(correlation_by_request=result, padding=extra, decoded_peak=peak, audio_sha256=film.audio_hash(master))


def make_master(dest, tmp, parts, scans, shots, pcm):
    clean = tmp/"user-footage.mp4"
    v.remux(clean, parts)
    v.verify_cuts(v.probe(clean, TOTAL), parts, scans)
    meta = tmp/"index.ffmeta"
    meta.write_text(";FFMETADATA1\n"+"".join(
        f"[CHAPTER]\nTIMEBASE=1/30\nSTART={x['first']}\nEND={x['end']}\nTITLE={x['heading']}\n"
        for x in shots), encoding="utf-8")
    sp.run(film.FF+["-n", "-i", clean, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
                    "-f", "ffmetadata", "-i", meta, "-map", "0:v:0", "-map", "1:a:0", "-map_chapters", "2",
                    "-map_metadata", "2", "-c:v", "copy", "-video_track_timescale", "15360", "-c:a", "aac",
                    "-b:a", "192k", "-movie_timescale", "48000", "-movflags", "+faststart", dest],
           input=pcm.tobytes(), check=True, timeout=150)


def verify_master(master, tmp, parts, scans, shots):
    meta = film.probe(master)
    check((meta["width"], meta["height"], meta["frames"]) == (416, 232, TOTAL)
          and meta["audio"][:3] == ["0.000000", SAMPLES, "1/48000"], meta)
    for (a, b, label), x in zip(meta["chapters"], shots, strict=True):
        check(abs(float(a)-x["first"]/30) <= .001 and abs(float(b)-x["end"]/30) <= .001
              and label == x["heading"], ("chapter mismatch", a, b, label, x["heading"]))
    clip = tmp/"readback.mp4"
    sp.run(film.FF+["-n", "-i", master, "-map", "0:v:0", "-map_chapters", "-1", "-map_metadata", "-1",
                    "-an", "-c:v", "copy", "-video_track_timescale", "15360", clip], check=True, timeout=120)
    verified = v.probe(clip, TOTAL)
    v.verify_cuts(verified, parts, scans)
    return meta, verified["frame_sequence"]


def run_trial(src, stage, plan, build):
    tables, parts, scans = plan
    pcm, cues, mixinfo = mix(tables)
    master = stage/PATHS["none"]
    text = {}
    with TemporaryDirectory(dir="A:/" if Path("A:/").is_dir() else None) as scratch:
        tmp = Path(scratch)
        if build:
            for rel in PATHS.values():
                (stage/rel).parent.mkdir(parents=True)
            make_master(master, tmp, parts, scans, tables["SHOTS"], pcm)
        meta, seq = verify_master(master, tmp, parts, scans, tables["SHOTS"])
        qa = dict(meta=meta, video_sequence=seq, **mixinfo, **audio_check(master, pcm, cues))
        styles, fonts = film.style_inputs({}, src.root)
        hashes = {"none": v.sha(master)}
        for lang in ("zh", "ja"):
            work = tmp/lang
            work.mkdir()
            dest = stage/PATHS[lang]
            cues_sub = film.sr.parse_srt(src.path(626, f"ac0910_EDL_ONLY__{lang}.srt"))
            (page,) = cues_sub
            check(page["start_ms"] == 38900 and page["end_ms"] == 41433
                  and page["text"].replace("\n", "").endswith(tables["PAGE"][0][lang]), "whole line")
            job = dict(key=630, family=FAMILY, filename=dest.name, master=master, original=master,
                       original_sha256=hashes["none"], audio_sha256=qa["audio_sha256"], mode="reburn",
                       meta=meta, track=[(1167, 1243, page["text"])])
            vf = film.caption_spec(job, work, styles, fonts)
            if build:
                # All tracks use 48000, including chapter advances not divisible by 1 ms.
                sp.run(film.FF+["-n", "-i", master, "-map", "0:v:0", "-map", "0:a:0",
                                "-map_chapters", "0", "-map_metadata", "0", "-vf", vf,
                                "-fps_mode", "passthrough", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                "-crf", "13", "-c:a", "copy", "-movie_timescale", "48000",
                                "-movflags", "+faststart", dest], cwd=work, check=True, timeout=300)
            qa[lang] = film.test_video(job, dest, work, vf)
            check(qa[lang]["active"] == 76, "caption coverage")
            hashes[lang] = qa[lang]["sha256"]
            text[f"记录/试审__{lang}.srt"] = (work/"probe.srt").read_text("utf-8")
    check(len(set(hashes.values())) == 3, "missing edition")
    qa.update(hashes=hashes, admission="EDITORIAL_REVIEW_ONLY", native_session=False, gameplay=False,
              parent_schedule_approved=False, auto_publish=False, with_bgm=False, human_approval=False)
    return qa, {"记录/试审音轨": cues, **{"记录/试审_"+t: tables[t] for t in
            ("SOURCES", "SHOTS", "BRANCHES", "PAGE", "OMITTED_FX", "SHUTTERS")}}, text
