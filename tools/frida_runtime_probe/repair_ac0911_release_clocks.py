"""Conform the other ten spoken ac0911 chapters to the parent frame clock."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from . import ac0911_bus_contract as contract
from .audit_ac0911_release_clocks import inspect
from .audit_native416_audio_sources import sha
from .audit_native416_slot_collisions import PLANS
from .build_ac0005_title_audio_revision import audio, load, require, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan
from .measure_native416_overlap_audio import match_position
from .rebuild_native416_sample_clock import build_family
from .repair_ac0911_bus_leaks import Repair
from .repair_ac4902_exact_slot_aliases import V265
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

OUTPUT = "no_bgm_editions_v280_ac0911_parent_clock_20261212"
V14 = "B5DF7EBFFBE6D9B6C0D9733813D9D41027970254E90E702E70CD0AA2EE33D89E"


class GridRepair(Repair):
    SCHEMA = contract.GRID_SCHEMA

    def __init__(self, root, binary):
        super().__init__(root, binary)
        self.clock_ref = dict(path=str(root/"ac0911_release_clocks_v279_20261212/CLOCKS.json"),
                              sha256=contract.CLOCKS)
        self.clocks = load(verified(self.clock_ref))
        require(self.clocks == inspect(root), "v14 parent clock evidence drift")
        self.probes = []

    def apply(self, pcm, trace, chapters, group):
        require(group["evidence"]["sha256"] == contract.V276, "wrong bus repair")
        self.previous = load(verified(group["evidence"]))
        base = self.previous["source_evidence"]
        old = super().apply(pcm, trace, chapters, dict(evidence=base, media=load(verified(base))["media"]))
        require(old == {k: v for k, v in self.previous["mix"].items() if k != "window_qa"} and
                self.previous["media"] == group["media"], "bus repair not reproduced")
        contract.validate(self.prior, self.previous)
        by_name = {r["event"]: r for r in self.clocks["events"]}
        keep = []
        for n, chapter in enumerate(chapters, 1):
            name = chapter["event"]
            prior = [x for x in old["cues"] if x["chapter"] == n]
            if name not in by_name:
                keep.extend(prior)
                continue
            event = by_name[name]
            start = event["chapter_start_sample"]
            end = chapters[n]["start_frame"]*1600
            unchanged = n in contract.REPAIRS
            require(start == chapter["start_frame"]*1600 and
                    (event["disposition"] == "on_grid") == unchanged, "chapter grid drift")
            retained = [q for q in self.routes["retained"] if q["event"] == name]
            _, values = read_sound_divide_values(self.binary, {q["sound_id"] for q in retained})
            window = pcm[start:end]
            if unchanged:
                keep.extend(prior)
            else:
                cue, = prior
                require(cue["destination_sample"] == start and cue["samples"] == len(window) and
                        cue["basis"] == "verified_no_bgm_route_pcm", "unexpected legacy audio")
                window.fill(0)
            for ref, row, bus in zip(event["audio"], retained, ("SE", "VOICE"), strict=True):
                offset = 0 if bus == "SE" else event["start_frame"]*1600
                require(VOLUME_BUS[values[row["sound_id"]]] == ref["bus"] == row["bus"] == bus and
                        ref["request"] == row["request"] and ref["sound"] == row["sound_id"] and
                        ref["parent_sample"] == offset, "unexpected clock or source")
                wave = audio(verified(row["source"]))
                stop = offset+len(wave)
                require(stop <= len(window) and abs(len(wave)-row["samples"]) <= 48,
                        f"unresolved duration {name} {bus}: {len(wave)} vs {row['samples']}")
                self.probes.append((name, ref, wave, start+offset))
                if not unchanged:
                    window[offset:stop] += wave
                    keep.append(dict(chapter=n, source=row["source"], samples=len(wave),
                                     destination_sample=start+offset, sound_id=row["sound_id"],
                                     bus=bus, request_id=row["request"],
                                     basis="official_event_audio_component_event_global_start" if bus == "SE"
                                     else "event_global_exact_parent_scene_and_motion_key"))
            if not unchanged:
                window *= old["gain"]
        peak = float(np.max(np.abs(pcm)))
        require(peak <= .99 and len(self.probes) == 24, f"clipping or incomplete repair: {peak}")
        return dict(old, cues=keep, clock_report=self.clock_ref, peak=peak,
                    prior_pcm_sha256=old["pcm_sha256"], pcm_sha256=sha(pcm))

    def compare(self, pcm, decoded, old):
        scores = {}
        for name, ref, wave, start in self.probes:
            score = match_position(wave, decoded, start, 12000)
            require(score and score["lag"] == 0 and score["cosine"] > .12, f"{name}: {score}")
            scores.setdefault(name, []).append(dict(request=ref["request"], sound=ref["sound"], **score))
        return [dict(event=event, audio=audio_scores) for event, audio_scores in scores.items()]

    def validate(self, report):
        contract.validate_grid(self.previous, report, self.clocks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["preflight", "build", "verify"], default="preflight")
    args = parser.parse_args()
    base = PLANS/"native416_authoritative_longform_review_hub_v14_20261212.json"
    clock = PLANS/"native416_sample_clock_v265_20261212.json"
    require(file_sha256(base) == V14 and file_sha256(clock) == V265, "wrong revisions")
    hub, plan = read_plan(base), load(clock)
    root = Path(hub["hub_root"]).parent
    group = hub["groups"][21]
    require(group["family"] == "ac0911", "unexpected group")
    plan["output"] = str(root/OUTPUT)
    build_family(clock, plan, "ac0911", group, args.mode, revision=GridRepair(root, verified(plan["binary"])))


if __name__ == "__main__":
    main()
