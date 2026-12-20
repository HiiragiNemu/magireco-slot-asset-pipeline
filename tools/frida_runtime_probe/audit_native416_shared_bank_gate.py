"""Replay ambiguous sound prefixes against the actual manifest and child bindings."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_native416_review_audio_equivalence as audio
from . import audit_native416_direct_leaf_gate as direct
from . import event_audio_contract as gate
from .audit_final_media_history import check, sha

geo, bank, fam = audio.geo, audio.bank, audio.fam
OUT = "native416_shared_bank_gate_v599_20261216"


def project(table):
    shared = {}
    for z in table:
        if z["join"] != "ALIGNED_SHARED_PREFIX":
            continue
        slot, = [x for x in table if x["sound"] == z["sound"] and x["request"] != z["request"]]
        check(slot["join"] == "PREFIX_COLLISION_WRONG_SLOT" and slot["slot"] != z["slot"]
              and slot["digest"] == z["digest"] and slot["ogg"] == z["ogg"], "slot ambiguity changed")
        shared[z["request"]] = slot["request"], z["ogg"], int(z["nominal_ms"]), z["digest"]
    return shared


def replay(row, event):
    req = row["request_id"]
    other, filename, ms, digest = gate.SHARED_BANK[req]
    check((row["ogg_name"], row["duration_ms"]) == (filename, ms), "row identity")
    expected = ["stage_change_marker_and_stop_unresolved"] if event in gate.EVENTS else []
    check(gate.audio_errors(event, [row]) == expected, "identity or stage hold changed")
    tests = [dict(request_id=other), dict(request_id="0"+other), dict(duration_ms=0),
             dict(path=gate.WRONG_PARENT), dict(source_sha256="0"*64), dict(ogg_name="wrong.ogg")]
    for patch in tests:
        errors = gate.audio_errors(event, [row | patch])
        check(any(e.startswith(("sound_slot_collision:", "shared_bank_")) for e in errors),
              "ambiguous binding accepted")
    return dict(event=event, source=row["source"], request=req, rejected=other, name=filename,
                sha256=digest, duration=ms, rejected_controls=len(tests), stage_hold=bool(expected),
                timing_authority=False)


def build(root):
    pins = {}
    table, = geo.readback(root, pins, bank.OUT, audio.V596, ["DIAGNOSTICS.csv"])
    shared = project(table)
    check(shared == gate.SHARED_BANK and len(shared) == 12, "stale bank contract")
    _, _, _, _, _, components, _, _ = bank.cat.load(root, pins)
    callbacks = geo.pinned(pins, root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv",
                           bank.previous.marker.CHILD)
    directory = root.parent/"magireco_bili_fulltest_20260603/audio_assets/audio/ogg_raw"
    for _, name, _, digest in shared.values():
        geo.history.link(pins, directory/name, digest)
    plays = []
    for z in components:
        req = z["leaf_request_id"]
        if req in shared:
            check(not gate.component_errors([z]) and
                  f"sound_slot_collision:{shared[req][0]}" in gate.component_errors(
                      [z, z | {"leaf_request_id": shared[req][0]}]), "pre-collapse collision")
            plays.append(replay(direct.materialize(directory, [z])[0], z["primary_animation"]))
    for z in callbacks:
        req = z["sound_request_id"]
        if req in shared:
            plays.append(replay(dict(source="z2d_req_sound", request_id=req,
                                     ogg_name=z["ogg_name"], path=str(directory/z["ogg_name"]),
                                     duration_ms=int(z["sound_duration_ms"])), z["z2d_name"]))
    refs = Counter(z["request"] for z in plays)
    expected = {z["request"]: int(z["event_uses"])+int(z["callback_uses"])
                for z in table if z["request"] in shared}
    check(refs == expected and sum(refs.values()) == 41 and refs["8301"] == 3, "missing source")
    held = sum(z["stage_hold"] for z in plays)
    check(held == 10, "stage hold drift")
    summary = dict(prefixes=len(shared), references=len(plays), stage_holds=held,
                   pre_collapse_checks=38, named_callbacks=refs["8301"],
                   rejected=sum(z["rejected_controls"] for z in plays), media_changed=False,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="File identity only. No timing inferred for a child or parent.")
    return fam.stages.policy.outputs(summary, pins, BINDINGS=plays)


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
