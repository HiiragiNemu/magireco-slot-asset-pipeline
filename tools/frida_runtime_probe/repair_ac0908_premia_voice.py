"""Restore only PREMIA req3511 from its parent key; do not infer a device capture of playback."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import numpy as np

from . import rebuild_native416_sample_clock as clock
from .audit_ac0101_native416_evidence import parent_key, walk
from .build_ac0005_title_audio_revision import audio, load, require, verified
from .build_native416_authoritative_longform_review_hub import read_plan
from .measure_native416_overlap_audio import match_position

SCHEMA = "ac0908_premia_parent_voice_v1"
BASE_PLAN = Path(__file__).parent/"series_proposals/native416_authoritative_longform_review_hub_v16_20261212.json"
BASE_SHA = "63A8F050A193D7EAE0C462EA919B2E32786A6994823D21014EB41796AD6C4AAD"
PRIOR = "FDF92891BB34AE0B4B98C4E7C6E5C8C37A480F85CAE02DD5BEFA3008C38365D5"
EVENT, HOST = "ac0908_016", "cap0908_banbanzai_tur_012"
START, END, VOICE = 3237*1600, 3417*1600, 3243*1600
VOICE_SHA = "B69D54EA99DD3D4EB88DAA1C430ABA45B9695D1B88767D492600A15995D666E3"
SE_SHA = "ADAFCC87EEE3D41E519B24FFD8BF897563414DF613334DEAF1731815F1D4EF02"
PINS = {
    "direct": ("native416_direct_callbacks_v288_20261212/DIRECT.json",
               "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985"),
    "motion": ("runtime_ac0908_scene_motion_v82_20260819/AC0908_RUNTIME_SCENE_MOTION.json",
               "FE1FBF90D84FA75272287516FB178BB9BA889C4E0A90EFA943B4E15A9A47B698"),
    "composition": ("ac0908_016_event_composition_authority_v115_20260823/AC0908_016_EVENT_COMPOSITION_AUTHORITY.json",
                    "F08447CB43C9F6FAA61923A3464ACD256C5579444DC01EE5BC971F80A58E07F0"),
    "assets": ("native416_review_coverage_v286_20261212/OGG_SOURCES.json",
               "9CF7BD8914D3D7441D6030A9D5892F0A231477B7799C563A755BD04A928DA378"),
}


def verify_parent(event, cue):
    require(event["status"] == "captured" and event["value"]["event_code"] == "0x5756553949315274"
            and event["value"]["group_name"] == "ac0908", "incorrect parent identity")
    cut, = [c for scene in event["value"]["scenes"] for c in scene["cuts"] if c["cut_name"] == EVENT]
    node, = [n for n in walk(cut["nodes"]) if n["name"] == HOST+".z2d"]
    frame, key = parent_key(cut, node)
    require(cut["cut_end_frame"] == 179 and frame == 6 and cue["event"] == EVENT
            and node["advance_enabled"] == node["calc_enabled"] == 1
            and cue["host"] == HOST and cue["request"] == "3511" and cue["sound_id"] == 16784
            and cue["bus"] == "VOICE" and cue["predicted_frame"] == frame
            and cue["motion"]["fields"] == key["floats"] == [6, 35, 6, 35, 6, 35, -1]
            and cue["motion"]["flags"] == key["flags"] == [0, 1, 1], "voice key drift")


def splice(pcm, se, voice, gain):
    require(len(se) == 183999 and len(voice) == 93865 and END <= len(pcm)
            and 0 < gain <= 1, "wrong premia audio")
    part = np.zeros_like(pcm[START:END])
    part[:len(se)] = se
    part[VOICE-START:VOICE-START+len(voice)] += voice
    part *= gain
    require(np.max(np.abs(part)) <= .97, "unexpected peak")
    pcm[START:END] = part


def contract(prior, report):
    trace = report["mix"]
    rows = trace["cues"]
    changed = [q for q in rows if q["chapter"] == 13]
    require(report["family"] == "ac0908" and report["schema"] == SCHEMA
            and report["supersedes"] == "ac0908_exhaustive_native416_v265"
            and report["source_evidence"]["sha256"] == PRIOR and report["chapters"] == prior["chapters"]
            and trace["gain"] == prior["mix"]["gain"] and trace["pcm_sha256"] != prior["mix"]["pcm_sha256"]
            and trace["outside_chapter_identical"] is True
            and [q for q in rows if q["chapter"] != 13] == [q for q in prior["mix"]["cues"] if q["chapter"] != 13],
            "non-PREMIA change")
    require([(q["request_id"], q["sound_id"], q["bus"], q["destination_sample"], q["samples"],
              q["source"]["sha256"]) for q in changed] ==
            [(426, 1012, "SE", START, 183999, SE_SHA), (3511, 16784, "VOICE", VOICE, 93865, VOICE_SHA)],
            "missing or displaced voice/SE")
    require(set(trace["premia_inputs"]) == set(PINS), "premia proof set changed")
    for key, binding in trace["premia_inputs"].items():
        require(binding["sha256"] == PINS[key][1], "premia authority mismatch")
        verified(binding)
    for row in changed:
        verified(row["source"])
    qa = trace["window_qa"]
    require(qa["voice_after"]["lag"] == 0 and qa["voice_after"]["cosine"] > .35
            and qa["voice_before"]["cosine"] < .1 and qa["se_after"]["lag"] == qa["se_before"]["lag"] == 0
            and qa["se_after"]["cosine"] > .5 and qa["se_before"]["cosine"] > .9, "waveform mismatch")
    for ed in ("none", "ja", "zh"):
        require(report["checks"][ed]["h264_sha256"] == prior["checks"][ed]["h264_sha256"]
                and report["checks"][ed]["aac_sha256"] != prior["checks"][ed]["aac_sha256"],
                "picture change or stale audio")


class Revision:
    SCHEMA = SCHEMA

    def __init__(self, root, group):
        self.inputs = {k: dict(path=str(root/name), sha256=sha) for k, (name, sha) in PINS.items()}
        direct = load(verified(self.inputs["direct"]))
        cue, = [q for q in direct["callbacks"] if q["event"] == EVENT]
        verify_parent(load(verified(self.inputs["motion"]))["events"][EVENT], cue)
        composition = load(verified(self.inputs["composition"]))["event"]
        require(composition["event_id"] == EVENT and composition["caption_event_global_range_inclusive"] == [6, 35]
                and composition["verified_retained_audio"] == dict(request_id=426, sound_code=1012,
                role="SE", start_ms=0, duration_ms=3833), "unbound SE")
        require(group["evidence"]["sha256"] == PRIOR, "wrong prior edition")
        self.prior = load(verified(group["evidence"]))
        self.se = load(verified(self.inputs["assets"]))["snd_01012_bank04_ogg_00381.ogg"]
        self.voice = direct["sources"]["3511"]
        require(self.se["sha256"] == SE_SHA and self.voice["sha256"] == VOICE_SHA, "wrong raw sources")
        self.s = audio(verified(self.se))
        self.v = audio(verified(self.voice))

    def apply(self, pcm, trace, chapters, group):
        chapter = chapters[12]
        require(START == chapter["start_frame"]*1600 and END == chapter["end_frame_exclusive"]*1600
                and chapter["cut"] == EVENT and trace == self.prior["mix"], "baseline PCM drift")
        left, right = pcm[:START].copy(), pcm[END:].copy()
        splice(pcm, self.s, self.v, trace["gain"])
        require(np.array_equal(left, pcm[:START]) and np.array_equal(right, pcm[END:]), "unrelated PCM change")
        revised = [dict(chapter=13, destination_sample=START, samples=len(self.s), request_id=426, sound_id=1012,
                        bus="SE", source=self.se, basis="event_component"),
                   dict(chapter=13, destination_sample=VOICE, samples=len(self.v), request_id=3511, sound_id=16784,
                        bus="VOICE", source=self.voice, basis="matched_parent_key_6_plus_callback_0")]
        return dict(trace, cues=[q for q in trace["cues"] if q["chapter"] < 13]+revised+
                    [q for q in trace["cues"] if q["chapter"] > 13], premia_inputs=self.inputs,
                    outside_chapter_identical=True, pcm_sha256=hashlib.sha256(pcm).hexdigest().upper())

    def compare(self, pcm, decoded, old):
        return dict(voice_before=match_position(self.v, old, VOICE),
                    voice_after=match_position(self.v, decoded, VOICE),
                    se_before=match_position(self.s, old, START),
                    se_after=match_position(self.s, decoded, START))

    def validate(self, report):
        contract(self.prior, report)


def run(mode):
    require(clock.file_sha256(BASE_PLAN) == BASE_SHA, "wrong review plan")
    base = read_plan(BASE_PLAN)
    root = Path(base["hub_root"]).parent
    group, = [g for g in base["groups"] if g["family"] == "ac0908"]
    clock_plan = verified(group["clock_plan"])
    plan = load(clock_plan)
    plan["output"] = str(root/"no_bgm_editions_v291_ac0908_premia_voice_20261212")
    clock.build_family(clock_plan, plan, "ac0908", group, mode, revision=Revision(root, group))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["preflight", "build", "verify"], required=True)
    run(parser.parse_args().mode)
