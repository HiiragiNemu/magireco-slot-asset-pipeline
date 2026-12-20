"""Cross-check alternate named audio routes for the four unkeyed caption hosts; no timing overrides."""
import argparse
from collections import Counter
from pathlib import Path
import struct

from . import audit_native416_empty_voice_keys as keys
from . import audit_native416_controller_categories as cat
from .audit_final_media_history import check, sha

geo, fam, stages, cmd = keys.geo, keys.fam, keys.stages, keys.base.delivery.reg.locks.cmd
OUT = "native416_empty_voice_sources_v539_20261216"
V538 = "019C91494C5A3D2B2B36627F28AE26B99815C0461503FA92744BE8D6F71F5425"


def media(w):
    check(len(w) == 24, "bad request width")
    return struct.pack("<8I", *w[10:18])


def unique_source(req, raw, names, catalog, slots, audio, callbacks):
    # Names are a cross-check; also inspect every command of compound requests.
    sid = audio["sound_id"]
    _, chunk, bank = slots[sid]
    ogg = f"snd_{sid:05d}_bank{bank:02d}_ogg_{chunk:05d}.ogg"
    record = catalog[req]
    check([k for k, (_, c, b) in slots.items() if (c, b) == (chunk, bank)] == [sid] and
          Path(audio["path"]).name == ogg and audio["bus"] == "VOICE", "slot identity")
    check(names[int(req)] == record["code_name"] == audio["code"] and
          [s for s, z in catalog.items() if z["code_name"].split("_")[0] == str(sid)] == [req] and
          record["reqdata_count"] == record["reqdata_media_count"] == "1" and record["marker_count"] == "0",
          "request catalog ambiguity")
    single, = raw[int(req)]
    tag = record["first_smz_media"]
    check(tag.endswith(".smz") and len(tag) == 32 and media(single) == tag.encode("ascii") and
          single[0] == bank-1 and single[2:4] == (1, 0) and single[20:22] == (int(req), 0xFFFFFFFF),
          "request has different PLAY")
    references = [(str(k), i) for k, series in raw.items() for i, w in enumerate(series)
                  if media(w) == media(single) or int(req) in w[20:22]]
    check(references == [(req, 0)], "other media or request reference")
    hits = [z for z in callbacks if z["sound_request_id"] == req or z["smz_media"] == tag or
            z["sound_resource_id"] == str(sid) or z["ogg_name"] == ogg]
    check(len(hits) == 1, "other callback path")
    hook, = hits
    check((hook["sound_request_id"], hook["smz_media"], hook["sound_resource_id"], hook["ogg_name"]) ==
          (req, tag, str(sid), ogg) and (hook["sound_request_match_count"], hook["function_name"],
          hook["exec_frame"]) == ("1", "reqSound", "0"), "unbound hook")
    return dict(request=req, sound_id=sid, bank=bank, chunk=chunk, tag=tag, ogg=ogg,
                z2d_index=hook["z2d_index"], host=hook["z2d_name"], local_callback=0, voice_sha256=audio["sha256"])


def matches(row, item):
    target = item["request"]
    return (target in (row["request"], row["ref20"], row["ref21"]) or
            row["sound_id"] == str(item["sound_id"]) or row["ogg"] == item["ogg"])


def describe(z, events, commands, callbacks):
    name = z["event"]
    roots = [s for s in commands if s["event"] == name]
    ids = {int(s["sound_order"]): s["request"] for s in roots}
    check(set(ids) == set(range(int(events[name]["sound_count"]))) and
          ";".join(ids[i] for i in sorted(ids)) == events[name]["requests"], "lost event requests")
    own, = [s for s in callbacks if s["event"] == name and s["request"] == z["request"]]
    check(own["host"] == z["host"] and str(own["predicted_frame"]) == z["local_first"], "site mismatch")
    nearby = [s for s in callbacks if s["event"] == name and s["request"] != z["request"]]
    check(all(s["predicted_frame"] != "" and s["host"] != z["host"] for s in nearby), "other missing key")
    return dict(event=name, request=z["request"], state=z["state"], host=z["host"], keyed_first=z["local_first"],
                root_requests=events[name]["requests"], root_ops="|".join(s["operation"] for s in roots),
                se="|".join(s["sound_id"] for s in roots if s["bus"] == "SE"),
                excluded_bgm="|".join(s["sound_id"] for s in roots if s["bus"] == "BGM"),
                other_children="|".join(f'{s["request"]}:{s["predicted_frame"]}' for s in nearby),
                event_sha256=events[name]["event_sha256"], root_match=False, infer_silence=False,
                substitute=False, render=False)


def build(root):
    pins = {}
    sites, = geo.readback(root, pins, keys.OUT, V538, ["SITES.csv"])
    events, commands = geo.readback(root, pins, cmd.OUT, cat.V454, ["EVENTS.csv", "COMMANDS.csv"])
    by_name = geo.keyed(events, "event")
    _, slots, raw, names = cmd.tables(root, pins)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", keys.sc.DIRECT)
    def table(key):
        d = direct["inputs"][key]
        return geo.pinned(pins, Path(d["path"]), d["sha256"])
    catalog = geo.keyed(table("requests"), "request_id")
    hooks = table("callbacks")
    check(len(catalog) == 10420 and len(raw) == 10408 and len(slots) == 9951 and len(hooks) == 4454 and
          all(int(z["reqdata_count"]) == len(raw.get(int(k), ())) for k, z in catalog.items()) and
          sum(map(len, raw.values())) == 11083, "incomplete command inventory")
    check(len(by_name) == 3969 and len(commands) == 5908 and len(direct["callbacks"]) == 2992 and
          len(direct["sources"]) == 1547 and len(direct["non_direct"]) == 182, "coverage")
    bound = []
    for req in keys.COMPARE:
        audio = direct["sources"][req]
        geo.history.link(pins, Path(audio["path"]), audio["sha256"])
        item = unique_source(req, raw, names, catalog, slots, audio, hooks)
        check([k for k, value in direct["sources"].items() if value["sha256"] == audio["sha256"]] == [req],
              "identical callback file")
        check(not any(matches(c, item) for c in commands), "other direct root")
        check({s["host"] for s in sites if s["request"] == req} == {item["host"]}, "unknown carrier")
        bound.append(item)
    selected = {z["event"] for z in sites}
    subset = [z for z in commands if z["event"] in selected]
    check(len(selected) == 7 and len(subset) == 13 and Counter(z["bus"] for z in subset) ==
          {"SE": 7, "BGM": 2, "": 4} and Counter(z["operation"] for z in subset) ==
          {"PLAY": 9, "STOP_MASK": 3, "OP4": 1}, "unexpected alternate command")
    check(all((z["bus"] == "BGM") == (z["sound_id"] == "550") for z in subset) and
          {z["event"] for z in subset if z["bus"] == "BGM"} == {"ac7211_016", "ac7211_018"},
          "music changed")
    visits = [describe(s, by_name, commands, direct["callbacks"]) for s in sites]
    summary = dict(events=len(by_name), root_commands=len(commands), request_headers=len(catalog),
                   populated_requests=len(raw), command_records=sum(map(len, raw.values())), hooks=len(hooks),
                   distinct_voices=len(bound), alternate_named_paths=0, compared_sites=len(visits),
                   excluded_music=2, render_allowed=False, human_approved=False, upload=False,
                   scope="No alternate named source within these tables. Raw reference fields are a screen only. "
                         "No proof of absence of runtime sound, carried playback, aliases under different encodings "
                         "or injected keys. No borrowing adjacent callback times. BGM 550 remains excluded.")
    return stages.policy.outputs(summary, pins, SOURCES=bound, VISITS=visits, ROOTS=subset)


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
