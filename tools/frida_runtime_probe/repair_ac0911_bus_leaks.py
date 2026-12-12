"""Replace only the two contaminated legacy ac0911 chapters. Copy all H.264."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from . import ac0911_bus_contract as contract
from .audit_native416_audio_sources import sha
from .audit_native416_slot_collisions import PLANS, V13
from .build_ac0005_title_audio_revision import audio, load, require, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan
from .measure_native416_overlap_audio import match_position
from .rebuild_native416_sample_clock import build_family
from .repair_ac4902_exact_slot_aliases import V265
from .resolve_ac7206_event_audio_authority import VOLUME_BUS, read_sound_divide_values

OUTPUT = "no_bgm_editions_v276_ac0911_remove_bus_leaks_20261212"
SPAN = 510*1600


def check_voice(voice, sub):
    require(voice["timing_scope"] == "event_global_exact_parent_scene_and_motion_key" and
            voice["event_global_start_resolved"] is True and voice["callback_exec_frame"] == 0 and
            voice["event_global_start_frame"] == sub["event_global_start_frame"] == 10 and
            voice["start_ms"] == sub["voice_start_ms"] == sub["start_ms"] == 333 and
            voice["z2d_name"] == sub["z2d_name"] and sub["speaker_code"] == "kuroe" and
            voice["request_id"] == sub["voice_request_id"], "voice timing or speaker changed")
    return dict(path=voice["timing_override_source"], sha256=voice["timing_override_sha256"])


class Repair:
    SCHEMA = contract.SCHEMA

    def __init__(self, root, binary):
        self.binary = binary
        screen = root/"native416_overlap_audit_v275_20261212/OVERLAP_AUDIT.json"
        self.ref = dict(path=str(screen), sha256=contract.SCREEN)
        self.routes = load(verified(self.ref))["routes"]
        self.inputs = {}

    def apply(self, pcm, trace, chapters, group):
        require(group["evidence"]["sha256"] == contract.BASE, "wrong prior report")
        self.prior = load(verified(group["evidence"]))
        require(self.prior["mix"] == trace and self.prior["chapters"] == chapters and
                group["media"] == self.prior["media"], "original not reproduced")
        log, exclusions, overrides = [], [], []
        for cue in trace["cues"]:
            n = cue["chapter"]
            if n not in contract.REPAIRS:
                log.append(cue)
                continue
            event, start, requests, sids = contract.REPAIRS[n]
            windows = self.routes["windows"]
            window, = (w for w in windows if w["event"] == event)
            require(window["file"] == cue["source"] and
                    window["source_start"] == cue["source_sample"] and
                    window["start"] == cue["destination_sample"] == start == chapters[n-1]["start_frame"]*1600
                    and window["samples"] == cue["samples"] == SPAN and chapters[n-1]["event"] == event,
                    "legacy cut drift")
            doc = load(verified(window["event_binding"]))
            rows = doc["audio"]
            require(doc["event"] == event and tuple(int(q["request_id"]) for q in rows) == requests,
                    "unexpected request set")
            sub, = doc["subtitles"]
            override = check_voice(rows[1], sub)
            verified(override)
            overrides.append(override)
            _, values = read_sound_divide_values(self.binary, set(sids))
            require([VOLUME_BUS[values[sid]] for sid in sids] == ["SE", "VOICE", "BGM"], "bus changed")
            retained = [q for q in self.routes["retained"] if q["event"] == event]
            bgm, = (q for q in self.routes["must_exclude"] if q["event"] == event)
            require([q["sound_id"] for q in retained+[bgm]] == list(sids) and
                    all(q["request"] == request and q["source"]["path"] == src["path"]
                        for q, request, src in zip(retained+[bgm], requests, rows, strict=True)) and
                    rows[0]["start_ms"] == 0 and bgm["bus"] == "BGM", "cue identity changed")
            exclusions.append(bgm)
            out = pcm[start:start+SPAN]
            out.fill(0)
            last = 0
            for q, offset, basis in zip(retained, (0, 16000),
                                        ("official_event_audio_component_event_global_start", rows[1]["timing_scope"]),
                                        strict=True):
                wave = audio(verified(q["source"]))
                end = offset+len(wave)
                require(end <= SPAN and abs(len(wave)-q["samples"]) <= 48, "unresolved source duration")
                out[offset:end] += wave
                last = max(end, last)
                log.append(dict(chapter=n, source=q["source"], samples=len(wave), destination_sample=start+offset,
                                sound_id=q["sound_id"], bus=q["bus"], request_id=q["request"], basis=basis))
            out *= trace["gain"]
            self.inputs[n] = (bgm, last)
        require(len(exclusions) == 2 and np.max(np.abs(pcm)) <= .971, "incomplete repair or clipping")
        return dict(cues=log, gain=trace["gain"], prior_pcm_sha256=trace["pcm_sha256"],
                    pcm_sha256=sha(pcm), route_screen=self.ref, excluded_bgm=exclusions, overrides=overrides)

    def compare(self, pcm, decoded, old):
        result = []
        for n, (bgm, last) in self.inputs.items():
            start = contract.REPAIRS[n][1]
            end = start+SPAN
            source = audio(verified(bgm["source"]))
            before, after = [match_position(source, track, bgm["start"]) for track in (old, decoded)]
            x, y = pcm[start:end], decoded[start:end]
            similarity = float(np.sum(x*y)/np.sqrt(np.sum(x*x)*np.sum(y*y)))
            result.append(dict(chapter=n, removed_sound=bgm["sound_id"], old_bgm_cosine=before["cosine"],
                               new_bgm_cosine=after["cosine"], mix_cosine=similarity,
                               tail_peak=float(np.max(abs(y[last+4096:-4096])))))
        return result

    def validate(self, report):
        contract.validate(self.prior, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["preflight", "build", "verify"], default="preflight")
    args = parser.parse_args()
    base = PLANS/"native416_authoritative_longform_review_hub_v13_20261212.json"
    clock = PLANS/"native416_sample_clock_v265_20261212.json"
    require(file_sha256(base) == V13 and file_sha256(clock) == V265, "wrong revisions")
    hub, plan = read_plan(base), load(clock)
    root = Path(hub["hub_root"]).parent
    group = hub["groups"][21]
    require(group["family"] == "ac0911", "unexpected group")
    plan["output"] = str(root/OUTPUT)
    build_family(clock, plan, "ac0911", group, args.mode, revision=Repair(root, verified(plan["binary"])))


if __name__ == "__main__":
    main()
