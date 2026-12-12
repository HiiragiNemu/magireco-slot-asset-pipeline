"""Repair exactly three duplicated P12 shutter starts on the verified v265 mix."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np

from . import ac4902_slot_contract as contract
from .audit_native416_audio_sources import SOUND_ASSETS, sha
from .build_ac0005_title_audio_revision import audio, load, require, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan
from .rebuild_native416_sample_clock import build_family

V12 = "1233C5BC85795F122B06076D34D9A54C338723126231BB2EF9D7DE05D7721237"
V265 = "B4DB8DD186804429919D72BAFF030CCC523E42B87FA01E1720B9721A6C64AA54"
OUTPUT = "no_bgm_editions_v272_ac4902_exact_slot_aliases_20261212"
PLANS = Path(__file__).parent / "series_proposals"


def inspect_slots(apk):
    with ZipFile(apk) as z:
        requests = z.read("assets/zg_snd_request_tbl.bin")
        table = z.read("assets/sound_id.dat")
    for name, blob in (("zg_snd_request_tbl.bin", requests), ("sound_id.dat", table)):
        require(sha(blob) == SOUND_ASSETS[name], f"sound asset changed: {name}")
    slots = {sid: bank for sid, _, _, bank, _ in struct.iter_unpack("<HHiHH", table[7:])}
    for sid, pos in ((3123, 0x29FEC), (3126, 0x2A13C)):
        record = struct.unpack_from("<24I", requests, pos)
        require(requests[pos-72:].startswith(f"{sid}_".encode()) and
                record[0] == 48 and record[2:4] == (1, 0) and
                record[20] == contract.SOURCES[sid][0] and slots[sid] == 49, "slot mismatch")
    return dict(apk=str(apk), request_sha256=sha(requests), sound_id_sha256=sha(table))


def untouched(pcm):
    digest = hashlib.sha256()
    cursor = 0
    for _, start in contract.WINDOWS.values():
        digest.update(pcm[cursor:start])
        cursor = start+contract.LENGTH
    digest.update(pcm[cursor:])
    return digest.hexdigest().upper()


def error_ratio(expected, actual):
    return float(np.sqrt(np.sum((expected-actual)**2, dtype=np.float64) /
                         np.sum(expected**2, dtype=np.float64)))


class Repair:
    SCHEMA = contract.SCHEMA

    def __init__(self, apk):
        self.slot_sources = inspect_slots(apk)

    def apply(self, pcm, trace, chapters, group):
        require(group["evidence"]["sha256"] == contract.BASE_SHA, "unexpected base")
        prior = load(verified(group["evidence"]))
        self.prior = prior
        require(prior["mix"] == trace and prior["chapters"] == chapters and
                prior["media"] == group["media"], "original mix not reproducible")
        kept, aliases = contract.partition(trace["cues"], chapters)
        digest = untouched(pcm)
        for part in aliases:
            a = part["destination_sample"]
            b = a+part["samples"]
            one, two = (audio(verified(part[key]["source"])) for key in ("kept", "omitted"))
            require(one.shape == two.shape == (contract.LENGTH, 2) and
                    sha(one) == sha(two) == contract.PCM_SHA, "decoded stereo differs")
            # Sum the original sources in original order so overlapping voices and
            # independent SE buses are preserved, with no change of global gain.
            before = np.zeros_like(one)
            after = np.zeros_like(one)
            for cue in trace["cues"]:
                pos = cue["destination_sample"]
                left, right = max(a, pos), min(b, pos+cue["samples"])
                if left >= right:
                    continue
                clip = audio(verified(cue["source"]))[left-pos:right-pos]
                before[left-a:right-a] += clip
                if cue != part["omitted"]:
                    after[left-a:right-a] += clip
            require(np.array_equal(before*trace["gain"], pcm[a:b]), "baseline window changed")
            require(np.allclose(before-after, one, atol=4e-7, rtol=0), "unintended audio change")
            pcm[a:b] = after*trace["gain"]
        require(untouched(pcm) == digest and np.max(np.abs(pcm)) <= .971,
                "unexpected change outside windows or clipping")
        return dict(cues=kept, exact_pcm_aliases=aliases, slot_sources=self.slot_sources,
                    gain=trace["gain"], previous_pcm_sha256=trace["pcm_sha256"],
                    unchanged_regions_sha256=digest, pcm_sha256=sha(pcm))

    def validate(self, report):
        contract.check_revision(self.prior, report)

    @staticmethod
    def compare(pcm, decoded, old):
        qa = []
        for n, (_, a) in contract.WINDOWS.items():
            b = a+contract.LENGTH
            before, after = [error_ratio(pcm[a:b], track[a:b]) for track in (old, decoded)]
            require(after < .15 and after < .5*before, f"shutter not corrected {n}: {before}/{after}")
            qa.append(dict(chapter=n, old_relative_error=before, new_relative_error=after))
        return qa


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["preflight", "build", "verify"], default="preflight")
    args = parser.parse_args()
    base = PLANS/"native416_authoritative_longform_review_hub_v12_20261212.json"
    clock = PLANS/"native416_sample_clock_v265_20261212.json"
    require(file_sha256(base) == V12 and file_sha256(clock) == V265, "inputs changed")
    hub, plan = read_plan(base), load(clock)
    root = Path(hub["hub_root"]).parent
    group = hub["groups"][25]
    require(group["family"] == "ac4902" and group["review_group_id"] ==
            "ac4902_exhaustive_native416_v265", "wrong group 26")
    plan["output"] = str(root/OUTPUT)
    apk = root.parent/"com.universal777.magireco-Ga9DaxEd9F9Lqn9OVKVSfw=="/"split_InstallTimePack.apk"
    build_family(clock, plan, "ac4902", group, args.mode, revision=Repair(apk))
    if args.mode != "preflight":
        report = load(root/OUTPUT/"ac4902/PRODUCTION_VERIFICATION.json")
        contract.check_revision(load(verified(group["evidence"])), report)


if __name__ == "__main__":
    main()
