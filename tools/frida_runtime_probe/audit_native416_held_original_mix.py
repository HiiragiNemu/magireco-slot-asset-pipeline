"""Verify the actual held reels against source PCM and archived pre-roll/tail decisions."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from . import audit_native416_first_watch_sound_ledger as ledger
from . import repair_native416_limiter_clock as prior
from .audit_final_media_history import check, sha

geo, fam, stages, clock, audio = ledger.geo, ledger.fam, ledger.stages, ledger.clock, ledger.audio
OUT = "native416_held_original_mix_v559_20261216"
MIX = {
    "1": ("ac7205", "5989F42CFC5F018D869DA1308539FB989B81F7B461AFEA44C7E6BC6877548EC7"),
    "2": ("ac1103", "749CDF797BA5D3D17C84698F9C7085F9F73DBD08AF8E39529DFDC9246F8BF04E"),
    "3": ("ac1102", "D8596E03E1EE9B451F2A75DBDA1C23BD0073D37CAA904AEFA35C714EFC308BBD"),
    "5": ("ac1104", "2EA7099229F507FB2987AD98CF8D32E498EEB338105665024EDAC6708E07EFFA"),
    "6": ("ac1101", "5A726FB4FE3679CD64024890A82528401B5511946208FCBB3EFE18FE8C3092F2"),
}
EXTRA = "DAA7C5F006E0C58A5D6632C7AFFBC6115E727B4586A3D0684AB98174398F0473"


def reference(root, pins, key):
    family, digest = MIX[key]
    doc = geo.pinned(pins, root/prior.OUTPUT/family/"PRODUCTION_VERIFICATION.json", digest)
    check(doc["family"] == family and doc["strict_no_bgm"] and not doc["publication_approved"]
          and not doc["source_media_modified"] and not doc["bilibili_uploaded"]
          and sha(geo.history.json_bytes(doc["mix"])) == prior.TRACES[family], "mix or family changed")
    return doc


def placement(c, chapter):
    a = chapter["start_frame"]*1600
    b = chapter["end_frame_exclusive"]*1600
    start, ms = c["start_sample"], c["original_ms"]
    check(c["unit"] == chapter["event"] and c["destination_sample"] == a+start
          and 0 <= start < start+c["samples"] <= b-a, "event clock")
    if c["basis"] == "parent_frame":
        check(c["bus"] == "VOICE" and start % 1600 == 0 and abs(ms*48-start) <= 16, "parent clock")
    else:
        check(ms*48 == start and ((c["basis"] == "event_ms" and c["bus"] == "SE")
              or (c["basis"] == "runtime_ms" and c["unit"] == "ac1103_013" and
                  c["bus"] in ("SE", "VOICE"))), "unknown or unbound clock")
    return b-(a+start)


def recording(c, pins, pcm, bank):
    h = c["sha256"]
    if h == EXTRA:
        # The v436 sample universe lacked one independently parent-bound voice.
        check((c["unit"], c["request"], c["sound_id"], c["start_sample"], c["granule"], c["basis"]) ==
              ("ac1104_017", "2677", 15435, 302*1600, 41931, "parent_frame") and h not in bank,
              "unknown extra source")
        path = Path(c["source"])
        geo.history.link(pins, path, h)
        return audio.ogg.exact(path, h, c["granule"])
    check(bank[h]["path"] == c["source"] and int(bank[h]["eos"]) == c["granule"], "source changed")
    return pcm(h)


def replay(mix, pins, pcm, bank, key):
    chap = geo.keyed(mix["chapters"], "event")
    n = mix["chapters"][-1]["end_frame_exclusive"]*1600
    layers, placed = [], []
    for c in mix["cues"]:
        remaining = placement(c, chap[c["unit"]])
        wave = recording(c, pins, pcm, bank)
        size, why = prior.bounded_length(c["unit"], c["request"], c["bus"], remaining, wave)
        peak = float(np.abs(wave[size:]).max(initial=0.))
        check((size, why, peak) == (c["samples"], c["policy"], c["outside_peak"]), "unexpected truncation")
        delta = c["decoder_delta"]
        if delta:
            standard = clock.audio(Path(c["source"]))
            common = min(len(standard), len(wave))
            check(len(standard)-len(wave) == delta and np.array_equal(standard[:common], wave[:common]),
                  "decoder alignment")
        layers.append((c["destination_sample"], wave[:size]))
        placed.append(dict(group=key, event=c["unit"], request=c["request"], sound=c["sound_id"],
                           bus=c["bus"], basis=c["basis"], local=c["start_sample"], sample=c["destination_sample"],
                           sha256=c["sha256"], in_v436=c["sha256"] in bank, samples=size, eos=len(wave),
                           ordinary_delta=delta, outside=len(wave)-size, outside_peak=peak,
                           restored_signal=delta < 0 and bool(wave[len(wave)+delta:size].any()),
                           unused=remaining-size, pcm=sha(wave[:size]), status="HOLD"))
    buf = ledger.replay.compose(n, n, mix["gain"], layers)
    check(sha(buf) == mix["pcm_sha256"], "old PCM did not replay")
    return buf, placed


def edition_files(pins, key, report, rows, holds, digest):
    result = []
    for z in rows:
        path = Path(z["path"])
        held = holds[z["sha256"]]
        check(z["group"] == held["group"] == key and z["edition"] == held["edition"]
              and held["family"] == z["family"] == report["family"] and z["status"] == "HOLD"
              and z["approved"] == z["upload"] == "False" and held["status"] == "HOLD_REVIEW_AND_UPLOAD"
              and path.samefile(held["path"]), "held file or decision drift")
        geo.history.link(pins, path, z["sha256"])
        check(clock.stream_sha(path, "a:0") == digest == report["checks"][z["edition"]]["aac_sha256"],
              "held AAC payload")
        result.append(dict(group=key, edition=z["edition"], sha256=z["sha256"], path=str(path),
                           delivery=held["path"], frames=z["frames"], aac=digest, hold=True, upload=False))
    check(Counter(z["edition"] for z in result) == {"none": 1, "ja": 1, "zh": 1}, "edition set")
    return result


def build(root):
    pins = {}
    fifo = audio.fifo
    table, holds = geo.readback(root, pins, fifo.locks.WATCH, fifo.locks.V483, ["GROUPS_BY_EDITION.csv", "HOLDS.csv"])
    index = geo.keyed(holds, "sha256")
    pcm, bank, _ = fifo.sound_bank(root, pins)
    mixes, files, cues, excluded = [], [], [], []
    for key, (family, _) in MIX.items():
        doc = reference(root, pins, key)
        mix = doc["mix"]
        buf, positions = replay(mix, pins, pcm, bank, key)
        frames, chapters, se, voice, bgm = prior.TARGETS[family]
        check(frames*1600 == len(buf) and chapters == len(mix["chapters"]) and len(mix["excluded"]) == bgm
              and Counter(z["bus"] for z in positions) == {"VOICE": voice, "SE": se}, "missing calls")
        for z in mix["excluded"]:
            check(z["family"] == family and z["bus"] == "BGM" and z["disposition"] == "EXCLUDE_BGM"
                  and all(t["sound"] != int(z["sound_id"]) for t in positions), "music leak")
            excluded.append(dict(group=key, event=z["event"], request=z["request"], sound=z["sound_id"],
                                 start_ms=z["start_ms"], status=z["disposition"]))
        digest = ledger.replay.payload(buf, 192)
        editions = edition_files(pins, key, doc, [z for z in table if z["group"] == key], index, digest)
        file, = [z for z in editions if z["edition"] == "none"]
        actual = clock.audio(Path(file["path"]))
        check(len(buf) <= len(actual) < len(buf)+1024 and all(int(v["frames"]) == frames for v in editions)
              and sha(actual) == doc["audio_check"]["decoded_sha256"], "decoded held mix drift")
        files.extend(editions)
        cues.extend(positions)
        mixes.append(dict(group=key, family=family, frames=frames, chapters=chapters, voice=voice, se=se,
                           bgm_excluded=bgm, pcm=sha(buf), aac=digest, decoder_padding=len(actual)-len(buf),
                           corrected=sum(z["restored_signal"] for z in positions), hold=True))
    deltas = Counter(z["ordinary_delta"] for z in cues)
    active = [z for z in cues if z["outside_peak"]]
    check(deltas == {0: 259, -128: 19, 987: 4} and {z["request"] for z in active} == {"10385", "1095", "1098"}
          and len(active) == 3 and all(z["outside"] == 1 and z["bus"] == "SE" for z in active)
          and all(not z["outside"] for z in cues if z["bus"] == "VOICE"), "tail policy")
    summary = dict(groups=len(mixes), files=len(files), frames=sum(z["frames"] for z in mixes),
                   chapters=sum(z["chapters"] for z in mixes), voices=sum(z["voice"] for z in mixes),
                   effects=sum(z["se"] for z in mixes), excluded=len(excluded),
                   recordings=len({z["sha256"] for z in cues}), outside_v436=sum(not z["in_v436"] for z in cues),
                   short_decoder=len([z for z in cues if z["ordinary_delta"] < 0]),
                   recovered=sum(z["restored_signal"] for z in cues), nonzero_outside=len(active),
                   upload=False, human_approved=False, render_allowed=False, media_changed=False,
                   scope="Five old held edits, not later comparison cuts. Reproduction does not prove original "
                         "playback, secondary effects, route order or completeness of a voice request list.")
    return stages.policy.outputs(summary, pins, MIXES=mixes, FILES=files, CUES=cues, EXCLUDED=excluded)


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
