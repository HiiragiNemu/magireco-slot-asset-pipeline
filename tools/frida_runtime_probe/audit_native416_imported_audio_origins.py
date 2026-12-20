"""Audit ten in-place route imports, including the missing lookahead flush of the legacy food mix."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_first_watch_sound_ledger as ledger
from . import audit_native416_route_audio_grid as grid
from . import repair_native416_limiter_clock as legacy
from .audit_final_media_history import check, sha

geo, fam, stages, clock = ledger.geo, ledger.fam, ledger.stages, ledger.clock
OUT = "native416_imported_audio_origins_v557_20261216"
V556 = "031091A43C8D02FBDBD8CA83603C3E41723F984EA1F86B53A7785E03C968085F"
V514 = "1DD137BC43BD03E14BA2F3A0F19A19D451FCA468F75579BC241F90E66C59623B"
V157 = "627AF80505E662D8774A8CC58C1EAA54AD01713892A0D0BB2B5AEA8CED93DC97"
LOOK = 239
ENTRY = {"ac0908_001": (765, 2650, 6698), "ac0911_007": (788, 2756, 6772)}


def mix_tail(layers, n):
    """Flush the actual limiter by feeding silence *before* it. Preserve its historical delay."""
    check(layers and all(at >= 0 and len(w) and w.shape[1:] == (2,) for at, w in layers), "bad layer")
    right = max(at+len(w) for at, w in layers)
    check(right+LOOK <= n, "not enough spare chapter samples")
    x = np.zeros((right+LOOK, 2), "<f4")
    for start, w in layers:
        x[start:start+len(w)] += w
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "f32le", "-ar", "48000", "-ac", "2",
           "-i", "-", "-af", f"alimiter=limit=0.95,apad=whole_len={n},atrim=end_sample={n}",
           "-f", "f32le", "-"]
    out = subprocess.check_output(cmd, input=memoryview(x).cast("B"), timeout=90)
    return right, np.frombuffer(out, "<f4").reshape(n, 2)


def assess(original, trial, right):
    check(0 < right <= len(original)-LOOK and trial.shape == original.shape
          and np.isfinite(trial).all() and not original[right:].any()
          and sha(original[:right]) == sha(trial[:right]) and not trial[right+LOOK:].any(),
          "change outside limiter tail")
    delta = trial[right:right+LOOK]
    return int(np.count_nonzero(delta.any(axis=1))), float(np.abs(delta).max())


def source_range(row, track, start, n):
    check(start >= 0 and n > 0 and start+n <= len(track) and start == int(row["offset"])
          and n == int(row["samples"]) and sha(track[start:start+n]) == row["pcm"], "wrong import window")


def entries(pins, cuts, table, slots, requests, pcm):
    output = []
    for name, (req, sid, chunk) in ENTRY.items():
        row = cuts[name]
        path = Path(row["source"])
        geo.history.link(pins, path, row["sha256"])
        grid.fx.validate_leaf(requests, slots, req, req, 0, sid)
        check(slots[sid][1] == chunk, "different leaf")
        record = table[chunk]
        if name == "ac0911_007":
            prior = geo.pinned(pins, path.parents[1]/"manifests/PRODUCTION_MANIFEST.json", V157)
            ref = prior["authority"]
            auth = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
            item, = auth[name]["audio"]
            check((item["request_id"], item["sound_id"], item["kind"], item["start_ms"], item["duration_ms"],
                   item["source"]["path"]) == (req, sid, "SE", 0, 5500, record["path"]), "rail source")
            check(all(files[11]["event"] == name and Path(files[11]["path"]) == path
                      for files in prior["edition_source_inputs"].values()), "wrong old chapter")
        tone = pcm(record["sha256"])
        n = 165*1600
        check(len(tone) == n+1 and not tone[n:].any(), "nonzero final sample")
        source_range(row, clock.audio(path), 0, n)
        digest = ledger.replay.payload(tone[:n], 192)
        check(digest == clock.stream_sha(path, "a:0"), "single SE AAC changed")
        output.append(dict(group=row["group"], chapter=row["chapter"], event=name, request=req, sound=sid,
                           chunk=chunk, sha256=record["sha256"], samples=n, zero_suffix=1, aac=digest,
                           source=row["source"], import_sha256=row["sha256"]))
    return output


def event_layers(m, event, doc, pcm, bank, measured, start):
    layers, ids = [], []
    for c in doc["audio"]:
        key = str(c["request_id"])
        ref, = (s for s in m["source_snapshots"] if s["label"] == f"{event} audio {key}")
        h = ref["sha256"]
        cue = measured[key]
        check(bank[h]["path"] == c["path"] == ref["path"] and cue["event"] == event
              and cue["basis"] == c["evidence"] and cue["timing_override"] == "False", "cue origin")
        wave = pcm(h)
        pos = int(c["start_ms"])*48
        check(int(cue["measured_sample"]) == start+pos+LOOK and
              len(wave) == int(bank[h]["eos"]), "placement or length drift")
        layers.append((pos, wave))
        ids.append(key)
    return layers, ids


def food(root, pins, base, cuts, bank, pcm, measured):
    check(grid.fx.limiter_lag(False) == LOOK and grid.fx.limiter_lag(True) == 0, "lookahead")
    routes, tails, segments = [], [], {}
    paths = {i: base/f"route_{i}/ac0908_full_no_bgm_editions_v1/manifests/family_editions_manifest.json"
             for i in range(52, 58)}
    events = {f"ac0908_{i:03d}": root/f"production_manifests_v20_frame_grid_20260715/events/ac0908_{i:03d}.json"
              for i in range(2, 10)}
    grid.history.bind_set(pins, root, set(paths.values()) | set(events.values()), 14, grid.LINEAGE)
    used = set()
    for route, manifest in paths.items():
        m = geo.pinned(pins, manifest, pins[str(manifest)])
        sub = manifest.parents[1]
        art = m["artifacts"]
        qa = geo.pinned(pins, sub/art["qa"]["path"], art["qa"]["sha256"])
        check(qa["status"] == "passed" and m["bgm_policy"] == "intentionally_excluded"
              and qa["events"] == m["ordered_events"] == [z["event"] for z in m["timeline"]]
              and len(m["timeline"]) == 3 and qa["timeline"] == m["timeline"], "different route")
        body = m["ordered_events"][1]
        path = Path(cuts[body]["source"])
        check(path.parent.parent == base and art["video_none"]["sha256"] == cuts[body]["sha256"], "wrong route")
        geo.history.link(pins, path, cuts[body]["sha256"])
        audio = clock.audio(path)
        seq = []
        cursor = 0
        for timing, receipt in zip(m["timeline"], qa["event_pcm_audits"], strict=True):
            event = timing["event"]
            n = receipt["presentation_samples"]
            check(event == receipt["event"] and cursor == timing["start_sample"]
                  and timing["end_sample"] == cursor+n and receipt["byte_count"] == 8*n, "wrong boundary")
            row = cuts[event]
            if path == Path(row["source"]):
                check(event not in used, "repeated chapter")
                source_range(row, audio, cursor, n)
                used.add(event)
            doc = geo.pinned(pins, events[event], m["series_proposal_binding"]["event_manifest_sha256"][event])
            layers, keys = event_layers(m, event, doc, pcm, bank, measured, int(row["start"]))
            if event not in segments:
                before = legacy.legacy_pcm(doc["audio"], n)
                right, trial = mix_tail(layers, n)
                changed, peak = assess(before, trial, right)
                final, = [k for k, (at, w) in zip(keys, layers, strict=True) if at+len(w) == right]
                tails.append(dict(event=event, chapter=row["chapter"], request=final,
                                  basis=measured[final]["basis"], inputs=len(keys), sample_start=right,
                                  sample_stop=right+LOOK, delivery_sample=int(row["start"])+right,
                                  available=n-right, changed=changed, peak=peak, pcm=sha(before),
                                  flushed=sha(trial), applied=False, device_confirmed=False))
                segments[event] = before
            buf = segments[event]
            check(receipt["sha256"] == sha(buf), "wrong event mix")
            seq.append(buf)
            cursor += n
        wave = np.concatenate(seq)
        master = sub/art["no_bgm_audio_master"]["path"]
        geo.history.link(pins, master, art["no_bgm_audio_master"]["sha256"])
        digest = ledger.replay.payload(wave, 192)
        check(sha(wave) == qa["source_scene_pcm_f32le_sha256"] and digest == qa["audio_master_packet_sha256"]
              == clock.stream_sha(master, "a:0") == clock.stream_sha(path, "a:0"), "route not reproduced")
        routes.append(dict(route=route, body=body, samples=cursor, pcm=sha(wave), aac=digest,
                           source=str(path), sha256=cuts[body]["sha256"], master=str(master)))
    check(used == set(events), "unbound chapter")
    return routes, tails


def build(root):
    pins = {}
    refs, editions = geo.readback(root, pins, ledger.OUT, V556, ["ROUTE_INPUTS.csv", "FILES.csv"])
    cue_rows, = geo.readback(root, pins, grid.OUT, V514, ["CUES.csv"])
    measured = geo.keyed([z for z in cue_rows if z["group"] == "4"], "request")
    watch, = geo.readback(root, pins, ledger.audio.fifo.locks.WATCH, ledger.audio.fifo.locks.V483, ["FIRST_WATCH.csv"])
    cuts = {}
    for z in watch:
        if z["group"] not in ("4", "22"):
            continue
        doc = geo.pinned(pins, Path(z["evidence_path"]), z["evidence_sha256"])
        files = [v for v in editions if v["group"] == z["group"]]
        check(len(files) == 3 and {t["sha256"] for t in doc["media"]} == {v["sha256"] for v in files},
              "wrong longform editions")
        for v in files:
            geo.history.link(pins, Path(v["path"]), v["sha256"])
            check(v["aac"] == clock.stream_sha(Path(v["path"]), "a:0"), "changed longform sound")
        for row in refs:
            if row["group"] == z["group"] and row["role"] == "PRIOR_EDIT_PCM":
                c = doc["chapters"][int(row["chapter"])-1]
                name = c.get("cut", c.get("event"))
                check(name and name not in cuts and c["frames"]*1600 == int(row["samples"])
                      and c["start_frame"]*1600 == int(row["start"]), "cut mismatch")
                cuts[name] = row
    check(len(cuts) == 10, "missing imports")
    pcm, bank, _ = ledger.audio.fifo.sound_bank(root, pins)
    table = grid.buffers.clocks(root, pins)
    _, slots, requests, _ = grid.fifo.cmd.tables(root, pins)
    pair = entries(pins, cuts, table, slots, requests, pcm)
    routes, tails = food(root, pins, Path(cuts["ac0908_002"]["source"]).parent.parent, cuts, bank, pcm, measured)
    changed = {z["request"] for z in tails if z["changed"]}
    check(changed == {"773", "3501", "769", "770", "3513"} and len(tails) == 8
          and Counter(z["changed"] for z in tails) == {LOOK: 5, 0: 3}, "different tail evidence")
    summary = dict(groups=[4, 22], files=6, imports=len(cuts), parent_se=len(pair), routes=len(routes),
                   event_pcm_checks=3*len(routes), unique_events=len(tails), positions=5*LOOK,
                   voice_requests=sorted(z["request"] for z in tails if z["changed"] and
                                         z["basis"].startswith("exact_gdb_child")),
                   max_delta=max(z["peak"] for z in tails), applied=False, human_approved=False,
                   render_allowed=False, upload=False,
                   scope="Legacy PCM and imported AAC replay. Flush test isolates the tail without retiming. "
                         "No audible-word, device timing or owner approval inference.")
    return stages.policy.outputs(summary, pins, ENTRIES=pair, ROUTES=routes, TAILS=tails)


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
