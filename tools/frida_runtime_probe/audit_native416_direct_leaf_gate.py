"""Replay both leaf component sheets and attack the direct-audio gate without rendering."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_review_direct_sound as review
from . import build_sp_story_chapter_reviews as story
from . import event_audio_contract as gate
from .audit_final_media_history import check, sha

cat = review.cat
geo, fam = cat.geo, cat.fam
OUT = "native416_direct_leaf_gate_v593_20261216"
OTHER = "A5A2DAFA02E385A309DCA50267FC2AF0E079AD97E5DF826A92CFC0010F9D7D07"


def project(table):
    events = defaultdict(list)
    for z in table:
        if (z["mapping"] in ("WRONG", "PARTIAL") or z["bus"] == "VOICE" or
                z["duration_block"] == "True" or z["event"] == "ac4007_001"):
            events[z["event"]]
    leaves = {}
    for z in table:
        event = z["event"]
        if event not in events:
            continue
        req = z["leaf"]
        command, residual = divmod(int(z["samples"])-int(z["delta_samples"]), 48)
        identity = z["ogg"], z["sha256"], command, z["bus"]
        check(not residual and leaves.setdefault(req, identity) == identity, "leaf projection")
        events[event].append((z["key"], req, int(z["delay_ms"])))
    contract = {}
    for event, commands in events.items():
        key, = {z[0] for z in commands}
        contract[event] = key, tuple((req, delay) for _, req, delay in commands)
    check(contract == gate.EVENTS and leaves == gate.LEAVES, "stale direct-event gate")
    return events


def by_event(table):
    groups = defaultdict(list)
    for c in table:
        groups[c["primary_animation"]].append(c)
    return groups


def materialize(directory, components):
    return [dict(source="event_audio_component", request_id=c["leaf_request_id"],
                 ogg_name=c["ogg_name"], path=str(directory/c["ogg_name"]),
                 duration_ms=int(c["duration_ms"]), start_ms=int(c["start_ms"])) for c in components]


def build(root):
    pins = {}
    table, parents = geo.readback(root, pins, cat.OUT, review.V591, ["PLAY.csv", "PARENTS.csv"])
    _, _, _, _, _, components, _, _ = cat.load(root, pins)
    req, = [Path(p) for p in pins if Path(p).name == "sound_request_struct_reqdata.csv"]
    other = geo.pinned(pins, req.with_name("event_audio_components.csv"), OTHER)
    check(len(components) == len(other) == len(table) == 8153 and
          all((c | {"ogg_path": ""}) == z for c, z in zip(components, other, strict=True)),
          "component versions differ beyond paths")
    projected = project(table)
    directory = root.parent/"magireco_bili_fulltest_20260603/audio_assets/audio/ogg_raw"
    for name, digest, _, _ in gate.LEAVES.values():
        geo.history.link(pins, directory/name, digest)
    check({s["event"] for s in parents if s["legacy"] and s["mapping"] == "SAME"
           and s["legacy_ms"] == "0"} == {"ac4007_001"}, "zero parent changed")
    groups = by_event(components)
    old = by_event(other)
    errors, tested, attacks = {}, [], []
    voices = 0
    for event, entries in groups.items():
        key, = {c["event_key"] for c in entries}
        code = f"0x{int.from_bytes(key.encode('ascii'), 'little'):016x}"
        static = gate.component_errors(entries, code)
        check(static == gate.component_errors(old[event], code), "path-sensitive gate")
        if static:
            errors[event] = static
        if event not in projected:
            continue
        direct = materialize(directory, entries)
        check(not gate.binding_errors(event, direct, code), f"binding {event}")
        holds = gate.audio_errors(event, direct, code)
        check(bool(holds) == (event.startswith("ac4920_") or event == "ac6002_016"), "hold")
        for i, row in enumerate(direct):
            req = row["request_id"]
            if req in gate.VOICE:
                digest = pins[row["path"]]
                check(story.scene_audio_role(row, set(), digest=digest) == "voice", "VOICE as SE")
                voices += 1
            cases = dict(missing=[], doubled=[row, row], child=[dict(row, source="z2d_req_sound")],
                         timing=[dict(row, start_ms=row["start_ms"]+1)], duration=[dict(row, duration_ms=0)],
                         wrong_file=[dict(row, path=str(directory/gate.WRONG_PARENT))])
            for case, mutated in cases.items():
                findings = gate.binding_errors(event, direct[:i]+mutated+direct[i+1:], code)
                check(findings, f"undetected {event}:{req}:{case}")
                attacks.append(dict(event=event, leaf=req, change=case, rejection="|".join(findings)))
        tested.append(dict(event=event, key=key, direct=len(direct), requests="|".join(
            c["request_id"] for c in direct), source_bound=True, static="|".join(static),
            schedule_hold="|".join(holds), render_allowed=False))
    check(errors == {"ac6002_016": ["component_ogg_duration_match:2132"]}, "unexpected static errors")
    check(len(groups) == 5655 and len(tested) == len(projected) == 31 and
          voices == 14 and len(attacks) == 61*6, "gate scope")
    summary = dict(events_with_components=len(groups), sheets=2, components_each=len(components),
                   static_conflicts=errors, replay_events=len(tested), replay_leaves=len(attacks)//6,
                   direct_voice=voices, mutations_rejected=len(attacks),
                   unresolved=sum(bool(z["schedule_hold"]) for z in tested), human_approved=False,
                   render_allowed=False, media_changed=False, upload=False,
                   scope="31 curated direct command sets. No child scheduling or event clearance.")
    return fam.stages.policy.outputs(summary, pins, REPLAY=tested, NEGATIVE_CONTROLS=attacks)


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
