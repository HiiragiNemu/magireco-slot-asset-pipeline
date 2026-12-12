"""Reconcile shutter event keys with real exported chapters; block naïve leaf addition."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import tempfile

from .audit_ac0101_native416_evidence import check, load, rows
from .audit_native416_shutter_stops import SE, schedule
from .audit_native416_slot_collisions import read_tables, validate_leaf
from .build_ac0005_title_audio_revision import verified
from .build_native416_authoritative_longform_review_hub import file_sha256, read_plan, write_json

PLAN = Path(__file__).parent / "series_proposals/native416_authoritative_longform_review_hub_v16_20261212.json"
PLAY = SE | {468: (416, 1002), 469: (420, 1006), 477: (426, 1012)}
BGM = {464: (226, 551, 1348), 466: (227, 552, 1468), 467: (228, 553, 1603)}
ROOT_INPUTS = {
    "stop": ("native416_shutter_stops_v283_20261212/STOP_AUDIT.json",
             "0E16E244742341FDDA941CD6D5FA0B4231E0623E6A8CA6B9A9786689DDC0C00D"),
    "components": ("native416_review_coverage_v286_20261212/EVENT_COMPONENTS.csv",
                   "02577D7D3ED9ED78367D5B12B26B2611040E0214A2AE316D7112FD14F8FFDF0E"),
    "families": ("native416_review_coverage_v286_20261212/FAMILIES.csv",
                 "0AB0835F082ABBF3854DCE658EFACCCDB7C448BAF19ED8CD755760396778A1C7"),
    "ac4901": ("no_bgm_editions_v202_ac4901_exhaustive_native416_20260824/manifests/PRODUCTION_MANIFEST.json",
               "31A11329D05D1F2FCF852175A1E83EDD825B5319908256CD61E45E2ACC0A1D93"),
}


def contract(parent):
    check(parent in PLAY, "unsupported sequence")
    leaf, sid = PLAY[parent]
    result = [(438, 1035, 0, "SE"), (leaf, sid, 710, "SE"), (439, 1036, 719, "SE")]
    if parent in BGM:
        result.append((*BGM[parent], "BGM"))
    return result


def event_sets(components):
    groups = defaultdict(list)
    for r in components:
        parent = int(r["parent_request"])
        if parent not in PLAY:
            check(r["sound_id"] not in {"1035", "1036"}, "unknown shutter parent")
            continue
        key = (r["family"], r["event"], r["event_key"], parent)
        groups[key].append((int(r["request"]), int(r["sound_id"]), int(r["start_ms"]), r["bus"]))
    for key, items in groups.items():
        check(sorted(items) == sorted(contract(key[-1])), f"incomplete or misrouted leaves: {key}")
    check(len({k[2] for k in groups}) == len(groups), "ambiguous parent for event key")
    return groups


def chapter_map(windows, groups, old):
    """Match exact positions AND source identities, not adjacent number suffixes."""
    result = {}
    for w in windows:
        family, event = w["family"], w["event"]
        g = groups[family]
        media, = [v for v in g["media"] if v["edition"] == "zh"]
        check(media["sha256"] == w["sha256"], "focus digest differs")
        doc = old if family == "ac4901" else load(verified(g["evidence"]))
        if family == "ac4901":
            check(media["path"] == doc["outputs"]["zh"], "legacy output mismatch")
        c, = [c for c in doc["chapters"] if c.get("cut", c.get("event")) == event
              and c["start_frame"]*1600 == w["first_sample"]]
        source = c["source_events"] if family == "ac0908" else [event]
        aliases = [k for k, v in doc.get("complete_presentation_aliases", {}).items() if v == event]
        for name in source + aliases:
            check(name not in result, "source key reused in distinct shutters")
            result[name] = dict(cut=event, sample=w["first_sample"], sequence=w["sequence"],
                                alias_kind="presentation_alias" if name in aliases else
                                "shared_cut" if len(source) > 1 else "single")
    return result


def build(root):
    bindings = {k: dict(path=str(root/name), sha256=d) for k, (name, d) in ROOT_INPUTS.items()}
    bindings["plan"] = dict(path=str(PLAN.resolve()),
                            sha256="63A8F050A193D7EAE0C462EA919B2E32786A6994823D21014EB41796AD6C4AAD")
    inputs = {k: verified(v) for k, v in bindings.items()}
    stop = load(inputs["stop"])
    source = load(verified(stop["inputs"]["screen"]))
    table, = [Path(p) for p in source["inputs"] if Path(p).name == "sound_request_struct_reqdata.csv"]
    check(file_sha256(table) == source["inputs"][str(table)], "wrong request table")
    slots, requests, _ = read_tables(Path(source["asset_apk"]), table)
    schedule(requests, slots)
    sequences = {k for k, v in requests.items() if {438, 439} <= {w[20] for w in v if w[2] == 1}}
    check(sequences == set(PLAY), "sequence universe drift")
    for parent in sequences:
        for req, sid, ms, bus in contract(parent):
            slot = validate_leaf(requests, slots, parent, req, ms, sid)
            check(slot == (50 if bus == "BGM" else 3 if sid in (1035, 1036) else 4), "slot changed")
        if parent not in SE:
            check([(w[0], w[2], w[3]) for w in requests[parent] if w[2] != 1]
                  == [(0xe00380, 0x40000002, 700)], "unresolved stop")
    groups = {g["family"]: g for g in read_plan(inputs["plan"])["groups"]}
    states = {r["family"]: r["state"] for r in rows(inputs["families"])}
    mapping = chapter_map(stop["windows"], groups, load(inputs["ac4901"]))
    keyed = event_sets(rows(inputs["components"]))
    result = []
    for (family, event, code, parent), items in keyed.items():
        mapped = mapping.pop(event, None)
        check((mapped is not None) == (family in groups), "missing or unexpected candidate")
        if mapped:
            check(mapped["sequence"] == parent, "sequence differs across shared cut")
        bgm = [sid for _, sid, _, bus in items if bus == "BGM"]
        result.append(dict(family=family, event=event, event_key=code, parent=parent,
                           channel_2_stop_ms=700 if parent == 464 else "",
                           channel_2_reopen_ms=719, channel_3_se=PLAY[parent][1],
                           exclude_bgm=bgm[0] if bgm else "", family_status=states[family],
                           review_cut=mapped["cut"] if mapped else "",
                           first_sample=mapped["sample"] if mapped else "",
                           mapping=mapped["alias_kind"] if mapped else "not_in_review",
                           decision="BLOCK_ADDITIVE_MIX"))
    counts = dict(Counter(r["mapping"] for r in result))
    check(not mapping and len(result) == 109 and counts == {
        "single": 26, "shared_cut": 6, "presentation_alias": 2, "not_in_review": 75},
        "source-to-export reconciliation differs")
    return dict(schema="native416_shutter_event_map_v1", inputs=bindings, event_keys=len(result),
                families=len({r["family"] for r in result}), counts=counts, observed_cuts=len(stop["windows"]),
                masks=sum(r["parent"] == 464 for r in result), excluded_bgm=sum(bool(r["exclude_bgm"]) for r in result),
                events=result, render_permission=False, exact_device_sample=None,
                limit="Event-level known 416 keys only. Not a route count. Parallel SE must not be trimmed with slot 3.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print({k: v for k, v in report.items() if k not in ("inputs", "events")})
    if args.out:
        check(not args.out.exists(), "preserve immutable report")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".event-map-") as temp:
            path = Path(temp)
            write_json(path/"EVENT_MAP.json", report)
            check(load(path/"EVENT_MAP.json") == report, "JSON drift")
            with (path/"EVENT_MAP.csv").open("w", encoding="utf-8-sig", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(report["events"][0]))
                writer.writeheader()
                writer.writerows(report["events"])
            check(rows(path/"EVENT_MAP.csv") == [{k: str(v) for k, v in e.items()} for e in report["events"]],
                  "CSV drift")
            sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
            (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
            print(sums)
            path.rename(args.out)


if __name__ == "__main__":
    main()
