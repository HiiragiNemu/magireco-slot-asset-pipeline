"""Check marker record units and the scope of channel stops; no guessed transition."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from . import audit_native416_parent_audio_catalog as cat
from .audit_final_media_history import check, sha

geo, fam, clocks = cat.geo, cat.fam, cat.clocks
OUT = "native416_stage_marker_clock_v594_20261216"
MARKERS = "23D6FA764F39EB00858B0667B31F776C408DF9CEDAFDBCB1AB98426CB1D08A32"
EVENT_MARKERS = "2A283E5360A1580B3CD81CA84BD73FCBB56FE76460820B2DFB91542D5BE93F5C"
CHILD = "D7C830302197CFEB88679E6E32E5F5C70D1F01E1D9E766ED735ABCD4A538AFD3"


def marker(row):
    raw = bytes.fromhex(row["marker_raw_hex"])
    ms = int(row["marker_time_ms"])
    name = row["marker_name"].encode("ascii")
    check(0 < len(name) <= 32 and b"\0" not in name and
          raw == ms.to_bytes(4, "little")+name.ljust(32, b"\0"), "marker record")
    return ms


def fits(value, frames):
    check(value >= 0 and frames > 0, "marker domain")
    return dict(as_ms=value*30 < frames*1000, as_tick30=value < frames, as_tick60=value < 2*frames,
                samples_if_ms=value*48, containing_frame=value*30//1000,
                next_frame=(value*30+999)//1000, next_tick60=(value*60+999)//1000)


def stop32(row):
    tag, arg = int(row["u32_02"]), int(row["u32_00"])
    return (tag == 2 and arg == 31) or (tag == 0x40000002 and bool(arg & (1 << 31)))


def build(root):
    pins = {}
    _, selected, ops, _, sounds, _, labels, req = cat.load(root, pins)
    cuts, = geo.readback(root, pins, *clocks.V320, ["CUTS.csv"])
    primary = geo.keyed([z for z in cuts if z["role"] == "primary"], "event")
    path, = [Path(p) for p in pins if Path(p).name == "sound_request_struct_reqdata.csv"]
    events, = [Path(p) for p in pins if Path(p).name == "event_timeline_events.csv"]
    raw = geo.pinned(pins, path.with_name("sound_request_struct_markers.csv"), MARKERS)
    sites = geo.pinned(pins, events.with_name("event_timeline_markers.csv"), EVENT_MARKERS)
    callbacks = geo.pinned(pins, root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv", CHILD)
    check(all(z["sound_request_id"] in labels and z["sound_request_match_count"] == "1"
              for z in callbacks), "ambiguous child references")
    records = cat.indexed(raw, "request_id", "marker_index")
    check(set(records) == {(k, str(i)) for k, z in labels.items()
                           for i in range(int(z["marker_count"]))}, "missing request markers")
    touched = []
    for z in raw:
        request = z["request_id"]
        check(z["code_name"].rstrip() == labels[request]["code_name"], "marker label")
        touched.append(dict(request=request, index=z["marker_index"], name=z["marker_name"],
                            value=marker(z), raw_sha256=sha(bytes.fromhex(z["marker_raw_hex"]))))
    indexes = cat.indexed(sites, "event_key", "parent_sound_order", "marker_index")
    check(set(indexes) == {(s["event_key"], s["sound_order"], str(i)) for s in sounds
                           for i in range(int(labels[s["request_id"]]["marker_count"]))},
          "lost event markers")
    parents = cat.indexed(sounds, "event_key", "sound_order")
    commands = defaultdict(list)
    for z in ops:
        commands[z["event_key"], z["sound_order"]].append(z)
    entries = []
    stage = Counter()
    for (key, order, idx), z in indexes.items():
        parent = parents[key, order]
        event, rid = z["primary_animation"], z["parent_request_id"]
        check((parent["primary_animation"], parent["request_id"]) == (event, rid), "parent identity")
        ref = records[rid, idx]
        check(all(ref[f] == z[f] for f in ("marker_time_ms", "marker_name")), "marker reference")
        if key not in selected:
            continue
        check(selected[key]["event"] == event and event in primary, "missing cut join")
        frames = int(primary[event]["cut_frames"])
        clock = fits(marker(ref), frames)
        if rid in {"1768", "1788", "2010"}:
            seq = [(c["request"], c["operation"], c["nominal_slots_1"], c["delay_ms"])
                   for c in commands[key, order]]
            check(seq == [(rid, "STOP_CHANNEL", "3", "0"), (rid, "PLAY", "32", "0")],
                  "stage command list")
            stage[rid] += 1
        entries.append(dict(key=key, event=event, order=order, request=rid, name=z["marker_name"],
                            value=marker(ref), frames=frames, **clock, proves_stop=False))
    subset = [z for z in entries if z["name"].endswith("_stc")]
    def counts(group):
        return {k: sum(x[k] for x in group) for k in ("as_ms", "as_tick30", "as_tick60")}

    check(stage == {"1768": 30, "1788": 10, "2010": 10}, "stage coverage")
    check(counts(entries) == dict(as_ms=254, as_tick30=11, as_tick60=19) and
          counts(subset) == dict(as_ms=57, as_tick30=0, as_tick60=0), "marker timing population")
    stop_rows = []
    for row in req:
        if stop32(row):
            rid = row["request_id"]
            stop_rows.append(dict(request=rid, index=row["reqdata_index"], tag=row["u32_02"],
                                  argument=row["u32_00"], parents=sum(s["request_id"] == rid for s in sounds),
                                  callbacks=sum(s["sound_request_id"] == rid for s in callbacks)))
    channel = [z for z in ops if "32" in z["nominal_slots_1"].split("|")]
    check(len(stop_rows) == 2 and {z["request"] for z in stop_rows} == {"98", "102"} and
          not any(z["parents"] or z["callbacks"] for z in stop_rows) and
          Counter(z["operation"] for z in channel) == {"PLAY": 72}, "slot32 stop candidates")
    summary = dict(request_markers=len(records), requests=len({z["request"] for z in touched}),
                   markers=len(sites), event_keys=len({z["event_key"] for z in sites}),
                   selected=len(entries), untested=len(sites)-len(entries), selected_fit=counts(entries),
                   stage_fit=counts(subset), stop3_play32=stage, nominal_slot32=len(channel),
                   reqdata=len(req), parents=len(sounds), callbacks=len(callbacks),
                   render_allowed=False, media_changed=False, human_approved=False, upload=False,
                   scope="In-cut fit test, not a proof of scheduler units, consumer, phase, or tail. "
                         "No STOP in these references does not exclude external command or envelope changes.")
    return fam.stages.policy.outputs(summary, pins, MARKERS=touched, CLOCKS=entries, STOP32=stop_rows)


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
