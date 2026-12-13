"""Reconstruct the seven review digests' actual audio and subtitle clocks; no media writes."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_vorbis_origin as vorbis
from . import repair_native416_story_digest as old
from .audit_final_media_history import check, sha

previous, geo, history = vorbis.previous, vorbis.geo, vorbis.history
story = previous.base.story
fx = story.alias.fx
grid = previous.grid
SPF = 1600
OUT = "native416_story_clocks_v437_20261214"
V436 = "5A858B564396D7EEAE2DEE46958BA4D56EBA7398ECD77F237229F00A8235E84F"
BATCH = "D5C9A0BEBF6D68BB0770665055668B6AD836BD005532959B3F0043F60EF91636"
PROD = "production_manifests_v76r3_ac7101_ac7107_event_global_speakers_20260817"
ARCH = "no_bgm_editions_v76r3_ac7101_ac7107_event_global_archives_20260817"
SCOPE = "event_global_exact_parent_scene_and_motion_key"
FAMILIES = tuple(old.SIZES)
EVENTS = [f+s for f in FAMILIES for s in ("_001", "_002")]
EXCEPTIONS = {"8491": (100, 115, 130), "8548": (199, 279, 229), "8695": (366, 445, 447)}


def alignment(whole, wave, sample, radius=512):
    """Normalized linear correlation only over complete placements in the search window."""
    n = len(wave)
    check(n > radius and radius <= sample <= len(whole)-n-radius, "alignment outside media")
    x = wave.astype(np.float64).mean(axis=1)
    y = whole[sample-radius:sample+n+radius].astype(np.float64).mean(axis=1)
    size = 1 << (len(y)-1).bit_length()
    prod = np.fft.rfft(y, size)*np.fft.rfft(x, size).conj()
    corr = np.fft.irfft(prod, size)[:2*radius+1]
    energy = np.r_[0, np.cumsum(y*y)]
    den = (energy[n:]-energy[:-n])*np.sum(x*x)
    check((den > 0).all() and np.isfinite(corr).all(), "unmeasurable signal")
    scores = corr/np.sqrt(den)
    peak = int(scores.argmax())
    check(0 < peak < len(scores)-1 and scores[peak] > .65 and
          scores[peak] > np.max(np.delete(scores, peak)), "ambiguous timing")
    return peak-radius, round(float(scores[peak]), 6)


def anchor(x, others):
    # Pick a quarter-second with the cleanest source-to-interference ratio,
    # using only reference inputs, never the compressed mix under test.
    step = 12000
    count = min(len(x)-step, len(others))//step
    check(count > 2, "short event sound")

    def power(buf):
        y = buf[step:count*step].reshape(count-1, -1)
        return np.mean(y*y, axis=1, dtype=np.float64)

    energy = power(x)
    i = int(np.argmax(energy/(power(others)+.000001)))+1
    return x[i*step:(i+1)*step], i*step


def scope(root, pins):
    direct, parts, oggs = vorbis.scope(root, pins)
    callbacks = [x for x in direct["callbacks"] if x["event"] in EVENTS]
    beds = [x for x in parts if x["event"] in EVENTS]
    check(len(callbacks) == 55 and len(beds) == 14 and {x["event"] for x in beds} == set(EVENTS),
          "incomplete event sounds")
    binary, _ = geo.native(root, pins)
    _, buses = story.bg.read_sound_divide_values(binary, {int(x["sound_id"]) for x in callbacks+beds})
    check(all(x["bus"] == story.bg.VOLUME_BUS[buses[int(x["sound_id"])]] ==
              ("VOICE" if x in callbacks else "SE") for x in callbacks+beds), "bus mismatch")
    hosts, = geo.readback(root, pins, vorbis.sc.OUT, vorbis.prior.cz.V320, ["HOSTS.csv"])
    subs = [x for x in hosts if x["event"] in EVENTS and x["host"].startswith("cap")]
    check(len(subs) == 66, "caption parent count")
    data = geo.pinned(pins, root/PROD/"VERIFICATION.json", old.audit.VERIFICATION)
    check(len(data["events"]) == 14 and all(x["ready"] for x in data["events"]), "v76r3 source gate")
    records = {x["event"]: geo.pinned(pins, root/PROD/"events"/(x["event"]+".json"), x["output_sha256"])
               for x in data["events"]}
    short, = geo.readback(root, pins, vorbis.OUT, V436, ["CORRECTIONS.csv"])
    windows, = geo.readback(root, pins, old.audit.OUT, story.V339, ["WINDOWS.csv"])
    watch, = geo.readback(root, pins, previous.OUT, vorbis.V435, ["FIRST_WATCH.csv"])
    groups = [x for x in watch if x["family"] in FAMILIES]
    check([int(x["group"]) for x in groups] == list(range(9, 16)) and
          tuple(x["family"] for x in groups) == FAMILIES and set(records) == set(EVENTS), "group drift")
    return dict(groups=groups, callbacks=callbacks, beds=geo.keyed(beds, "event"), oggs=oggs, subs=subs,
                sources=direct["sources"], short=geo.keyed(short, "sha256"), windows=windows, records=records)


def current(q, pins, ctx):
    f = q["family"]
    x = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    edits = old.edit(f, [v for v in ctx["windows"] if v["family"] == f])
    table = geo.keyed(x["media"], "edition")
    check(x["schema"] == "native416_digest_v1" and x["family"] == f and x["edit"] == edits and
          q["edition"] == "zh" and q["sha256"] == table["zh"]["sha256"] and
          Path(q["review_file"]).samefile(table["zh"]["path"]) and x["strict_no_bgm"] and
          set(table) == {"none", "ja", "zh"}, "not v340 review")
    for k, item in table.items():
        path = Path(item["path"])
        history.link(pins, path, item["sha256"])
        check(fx.stream_sha(path, "a:0") == x["checks"][k]["aac"] == x["checks"]["zh"]["aac"],
              "audio masters differ")
    return x, table


def archive(root, pins, ctx, x, idx, batches):
    e = x["edit"][idx]["event"]
    arch = root/ARCH/(e+"_event_archive_full_no_bgm_editions_v1")
    path = arch/"BATCH_REVIEW_READY.json"
    batches[e] = history.link(pins, path)
    m = history.read(path)["artifacts"]["manifest"]
    manifest = geo.pinned(pins, arch/m["path"], m["sha256"])
    prod = str(root/PROD/"events"/(e+".json"))
    check(any(row["path"] == prod and row["sha256"] == pins[prod] for row in manifest["source_snapshots"]),
          "manifest provenance")
    arts = manifest["artifacts"]
    for k in previous.top.LANG:
        item = arts["video_"+k]
        check(x["inputs"][str(arch/item["path"])] == item["sha256"], "archive identity")
    qa = geo.pinned(pins, arch/arts["qa"]["path"], arts["qa"]["sha256"])
    check(x["archive"][idx]["archive_aac"] == qa["audio_master_packet_sha256"], "wrong audio lineage")
    old_mix = fx.legacy_pcm(ctx["records"][e]["audio"], 2550*SPF)
    digest = sha(old_mix)
    check(digest == qa["source_scene_pcm_f32le_sha256"] == qa["event_pcm_audits"][0]["sha256"],
          f"{e}: cannot reproduce historical mix")
    srts = {}
    for lang in ("ja", "zh"):
        item = arts["subtitles_"+lang]
        path = arch/item["path"]
        history.link(pins, path, item["sha256"])
        srts[lang] = grid.exits.parse_srt(path)
    return digest, srts


def bound(z, host, first):
    check(z["event_global_start_resolved"] is True and z["timing_scope"] == SCOPE and
          z["event_global_start_frame"] == first and z["start_ms"] == round(first*1000/30)
          and z["z2d_name"] == host, "child-local or shifted onset")


def page_span(t, h):
    fields = json.loads(h["fields"])
    start, end = fields[0], fields[1]+1
    bound(t, h["host"], start)
    check(h["status"] == "STRUCTURAL_KEY" and h["cut_offset"] == "0" and h["cut_frames"] == "2550" and
          h["calls"] == str(int(bool(t["voice_request_id"]))) and 0 <= start < end <= 450, "caption host")
    old_end = round(t["end_ms"]*.03)
    if t["voice_request_id"] in EXCEPTIONS:
        check((start, old_end, end) == EXCEPTIONS[t["voice_request_id"]] and
              "event_global_end_frame_exclusive" not in t, "exception changed")
    else:
        check(old_end == end == t["event_global_end_frame_exclusive"], "unexpected caption duration")
    return start, end, old_end


def pages(ctx, ch, srts):
    e = ch["event"]
    hosts = geo.keyed([x for x in ctx["subs"] if x["event"] == e], "host")
    entries = ctx["records"][e]["subtitles"]
    check(len(entries) == len(hosts) and {x["z2d_name"] for x in entries} == set(hosts), "caption gap")
    rows = []
    for t, ja, zh in zip(entries, srts["ja"], srts["zh"], strict=True):
        h = hosts[t["z2d_name"]]
        first, end, old_end = page_span(t, h)
        check(ja["text"].endswith(t["text"]) and zh["text"].strip() and
              all(t[k] == ja[k] == zh[k] for k in ("start_ms", "end_ms")), "source caption drift")
        rows.append(dict(event=e, host=h["host"], parent_sha256=h["sha256"], request=t["voice_request_id"],
                         base=ch["start_frame"], first=first, end=end, old_end=old_end,
                         old_start_ms=t["start_ms"], old_end_ms=t["end_ms"], ja=ja["text"], zh=zh["text"]))
    check([p["first"] for p in rows] == sorted({p["first"] for p in rows}), "page order")
    return rows


def luma(path, frame):
    raw = fx.ff("-ss", f"{frame/30:.10f}", "-i", path, "-vf", "extractplanes=y", "-frames:v", 451,
                "-fps_mode", "passthrough", "-f", "rawvideo", "-")
    return np.frombuffer(raw, np.uint8).reshape(451, 232, 416)


def presence(table, rows):
    base = rows[0]["base"]
    none = luma(table["none"]["path"], base)
    old, parent = np.zeros(451, int), np.zeros(451, int)
    for row in rows:
        old[row["first"]:row["old_end"]] += 1
        parent[row["first"]:row["end"]] += 1
    result = dict(event=rows[0]["event"], overlap=int((old > 1).sum()), parent_overlap=int((parent > 1).sum()))
    for lang in ("ja", "zh"):
        got = luma(table[lang]["path"], base)
        counts = np.count_nonzero(abs(got.astype(np.int16)-none) > 55, axis=(1, 2))
        # Historical small text: presence diagnostic only. New burns have a stronger glyph test.
        visible = counts > 10
        wrong = np.flatnonzero(visible != (old > 0))
        result.update({lang+"_edge_frames": json.dumps(wrong.tolist()), lang+"_edge_count": len(wrong),
                       lang+"_vs_parent": int((visible != (parent > 0)).sum())})
    return result


def recordings(ctx, ch, pins):
    e = ch["event"]
    voices = geo.keyed([t for t in ctx["callbacks"] if t["event"] == e], "host")
    bed = ctx["beds"][e]
    rec = ctx["records"][e]
    contract = rec["strict_no_bgm_sound_bus_contract"]
    check(contract["status"] == "PASS" and contract["bgm_bus_row_count"] == 0 and
          {t["z2d_name"]: t["voice_request_id"] for t in rec["subtitles"] if t["voice_request_id"]} ==
          {h: t["request"] for h, t in voices.items()}, "dialogue or bus scope")
    for i, cue in enumerate(rec["audio"]):
        req = cue["request_id"]
        if i == 0:
            src = ctx["oggs"][bed["ogg_name"]]
            first, bus, sid = 0, "SE", int(bed["sound_id"])
            check(bed["request"] == bed["parent_request"] == req and cue["source"] == "event_audio_component"
                  and cue["start_ms"] == int(bed["start_ms"]) == 0, "not an event sound")
        else:
            cb = voices.pop(cue["z2d_name"])
            first, bus, sid = cb["predicted_frame"], "VOICE", cb["sound_id"]
            bound(cue, cb["host"], first)
            src = ctx["sources"][req]
            check(cue["source"] == "z2d_req_sound" and req == cb["request"] and src["bus"] == bus and
                  first == cb["motion"]["fields"][0] and src["sound_id"] == sid and cue["code_name"] == src["code"],
                  "callback does not match recording")
        path = Path(src["path"])
        check(str(path) == cue["path"] and path.name == cue["ogg_name"] and
              cue["code_name"].startswith(str(sid)+"_"), "recording lineage")
        n = src["samples" if i else "samples_48000"]
        wave = vorbis.exact(path, src["sha256"], n)
        pins[str(path)] = src["sha256"]
        sample = (ch["start_frame"]+first)*SPF
        delta = int(ctx["short"].get(src["sha256"], {}).get("demux_delta", 0))
        check(sample+n <= ch["end_frame_exclusive"]*SPF and delta in (0, -128), "cue cut short")
        yield dict(event=e, request=req, bus=bus, sid=sid, path=str(path), sha256=src["sha256"], samples=n,
                   demux_delta=delta, first=first, sample=sample, end_sample=sample+n,
                   rounding=cue["start_ms"]*48-first*SPF, pcm=sha(wave)), wave
    check(not voices, "missing dialogue")


def measure(whole, row, wave, historical, voices=()):
    if row["bus"] == "SE":
        others = np.zeros_like(wave)
        for t, y in voices:
            i = t["first"]*SPF
            others[i:i+len(y)] += y
        piece, offset = anchor(wave, others)
    else:
        piece = wave[:row["samples"]+row["demux_delta"]] if historical else wave
        offset = 0
    lag, score = alignment(whole, piece, row["sample"]+offset)
    expected = 239+row["rounding"] if historical else 0
    check(lag == expected, f"unexpected offset {row['request']}: {lag} vs {expected}, {score}")
    return dict(lag=lag, correlation=score, slice_offset=offset, slice_samples=len(piece))


def build(root):
    pins, batches = {}, {}
    ctx = scope(root, pins)
    check(fx.limiter_lag(False) == 239 and fx.limiter_lag(True) == 0, "changed limiter")
    audio, captions, burns = [], [], []
    for q in ctx["groups"]:
        x, table = current(q, pins, ctx)
        whole = fx.audio(q["review_file"])
        for j, ch in enumerate(x["edit"][:2]):
            digest, srts = archive(root, pins, ctx, x, j, batches)
            rows = pages(ctx, ch, srts)
            captions.extend(rows)
            burns.append(presence(table, rows))
            stems = list(recordings(ctx, ch, pins))
            for row, wave in stems:
                audio.append(dict(row, legacy_mix=digest, **measure(whole, row, wave, True, stems[1:])))
        print(q["family"], len(audio), len(captions), flush=True)
    check(sha(json.dumps(batches, sort_keys=True).encode()) == BATCH, "archive manifest drift")
    check(len(captions) == 66 and len(audio) == 69 and
          {p["request"] for p in audio if p["demux_delta"]} == {"8460", "8491", "9007"}, "scope")
    check({x["event"]: x["overlap"] for x in burns if x["overlap"]} ==
          {"ac7104_001": 48, "ac7105_002": 31}, "changed overlap")
    summary = dict(families=7, editions=21, archive_mixes=len(batches), verified_shared_aac=True,
                   limiter_samples=239, voice_lags=Counter(p["lag"] for p in audio if p["bus"] == "VOICE"),
                   se_lags=Counter(p["lag"] for p in audio if p["bus"] == "SE"),
                   weakest_correlation=min(p["correlation"] for p in audio), pages_per_language=66,
                   timing_exceptions=EXCEPTIONS, demux_truncated=3, legacy_srt_overlap_frames=79,
                   presence_vs_nearest_srt={k: sum(z[k+"_edge_count"] for z in burns) for k in ("ja", "zh")},
                   presence_vs_parent={k: sum(z[k+"_vs_parent"] for z in burns) for k in ("ja", "zh")},
                   basis="old hard burns: presence only over 14x451 frames per edition; not OCR or lip-sync QA",
                   source_modified=False, human_approved=False, upload=False, runtime_exact=False)
    return previous.legacy.br.speech.previous.policy.outputs(summary, pins, SOUNDS=audio, PAGES=captions, BURNS=burns)


def run(root, mode):
    out, target = build(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="ogg_origin_") as td:
            stage = Path(td)/OUT
            stage.mkdir()
            history.save(stage, out)
            stage.rename(target)
    if mode != "preflight":
        check(target.resolve(strict=True) == target and set(target.iterdir()) == {target/k for k in out} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == b for k, b in out.items()),
              "audit differs")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
