"""Deterministic pre-encode cross-check of the v346 timing experiment; no file writes to media."""
from collections import Counter
from pathlib import Path

from . import audit_native416_overlay_cadence as cadence
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_overlay_readback_v347_20261213"
MANIFEST = "70FB01983CBF2F9673CB4EA14C1FF90A344185E1B195F82B24DC8466BA0E5F8B"
render = cadence.render


def verify_counter(row):
    check(row["corrected"] == [0]*60 + list(range(1, 201)) + [0]
          and row["previous"][:60] == [0]*60 and len(row["previous"]) == 261
          and len(set(row["previous"][60:260])) == 134
          and sum(a != b for a, b in zip(row["previous"][60:260], range(1, 201))) == 66
          and row["previous"][-1] == 200 and row["wrong_in_span"] == 66, "counter mismatch")


def audit(root):
    base = root/cadence.OUT
    pins = {}
    index = base/"SHA256SUMS.txt"
    history.link(pins, index, MANIFEST)
    items = {s[66:]: s[:64] for s in index.read_text(encoding="ascii").splitlines()}
    check(set(items) == {"INPUTS.json", "SUMMARY.json", "CHAPTERS.csv", "COUNTER.json", "DELTA.csv"},
          "unexpected cadence report")
    data = {k: pinned(pins, base/k, v) for k, v in items.items()}
    for path, digest in data["INPUTS.json"].items():
        history.link(pins, Path(path), digest)
    counter = cadence.layer_counter()
    verify_counter(counter)
    check(counter == data["COUNTER.json"], "different FFmpeg counter")
    chapters, delta, info, controls = [], [], {}, []
    prior = {(x["event"], int(x["frame"])): x for x in data["DELTA.csv"]}
    check(len(prior) == len(data["DELTA.csv"]), "duplicate v346 pixel diff")
    for item in data["CHAPTERS.csv"]:
        k, f = item["event"], item["family"]
        p = root/cadence.OLD[f]/"_event_clean_visuals"/k/"render_manifest.json"
        check(str(p) in data["INPUTS.json"], "unbound render input")
        c, sources, report = cadence.evidence(p, pins, info)
        n = c["render_frame_count"]
        legacy = cadence.legacy_graph(c, sources)
        current = render.timed_overlay_graph(c["composition_plan"], sources, c["native_frame_rate"],
                                             416, 232, n, c["render_duration_ms"], "yuv420p")
        a, b = cadence.raw_graph(legacy, n), cadence.raw_graph(current, n)
        rows = cadence.compare(k, int(item["first"]), a, b)
        check(sha(b) == item["revised_raw"] == sha(cadence.raw_graph(current, n)),
              f"{k}: unstable corrected graph")
        # v346 stored the prior raw digest at every changed position. Together
        # with the reproduced corrected film this reconstructs ALL old frame
        # digests, without a retry-until-match or silently ignoring a mismatch.
        drift = []
        for i in range(n):
            entry = prior.get((k, i))
            if entry:
                check(entry["revised_sha256"] == sha(b[i]) and int(entry["global_frame"]) == int(item["first"])+i,
                      "v346 corrected delta mismatch")
            previous = entry["old_sha256"] if entry else sha(b[i])
            if sha(a[i]) != previous:
                drift.append(i)
        check((not drift) == (sha(a) == item["previous_raw"]), "drift accounting")
        delta.extend(rows)
        chapters.append(dict(family=f, event=k, frames=n, changed=len(rows), baseline=sha(a), revised=sha(b),
                             old_raw_drift_frames=";".join(map(str, drift)), revised_three_runs_equal=True,
                             status="QA_ONLY_HOLD_NO_REPLACEMENT"))
        if k in {"ac7205_019", "ac7205_022"}:
            expected = item["delivered_yuv"]
            for iteration in range(3):
                digest = sha(cadence.replay(legacy, n))
                controls.append(dict(event=k, iteration=iteration, delivered=expected, encoded=digest,
                                     matches=expected == digest))
    check({x["event"] for x in data["DELTA.csv"]} == {x["event"] for x in chapters}, "missing chapters")
    timelines = []
    for path, probe in sorted(info.items()):
        result = render.verify_layer_input(path, probe, "30/1", "ffprobe")
        timelines.append(dict(path=str(path), sha256=pins[str(path)], frames=result["frame_count"],
                              pts=result["timeline_sha256"], start=result["first_pts"]))
    check(len(timelines) == 80 and len(chapters) == 32 and len(prior) == 2078, "wrong readback population")
    summary = dict(verified_source_clocks=len(timelines), revised_three_runs_equal=len(chapters),
                   old_raw_drift={x["event"]: x["old_raw_drift_frames"] for x in chapters if x["old_raw_drift_frames"]},
                   first_observation=len(prior), second_observation=len(delta), legacy_reencode_trials=len(controls),
                   repeat_matches=Counter(x["event"] for x in controls if x["matches"]),
                   original_replay_exact=data["SUMMARY.json"]["replay_exact"],
                   state="HOLD_1_2_3_5_REPLAY_IS_DIAGNOSTIC_ONLY",
                   qualification="Repeated encode is diagnostic; its equality is not required for raw frame proof. "
                                 "No new movie or human approval. v346 observations retained as taken.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "REPLAY.csv": history.csv_bytes(controls), "CLOCKS.csv": history.csv_bytes(timelines),
            "CHAPTERS.csv": history.csv_bytes(chapters)}


if __name__ == "__main__":
    cadence.index.hosts.story.cli.run_cli(__doc__, OUT, audit)
