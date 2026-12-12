"""Reconcile authored Z2D movie names, compiled CRI lookup and raw log semantics.

A table hit does not imply playback. A table miss rejects that exact name;
it does not rule out an independently evidenced runtime name change.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from . import repair_ac1103_dual_stream as dual
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

geo, history = dual.geo, dual.history
OUT = "native416_movie_lookup_v353_20261213"
CAPTURE = "runtime_sequence_20260613/captures/ac1103_011_to_013_v1"
LOGS = {"event": "8177E7DD7AC8AFF18C312373F6E010CBA30D9674E1D96170129CB7C87E358933",
        "runtime": "D2B52521E9BA9E043EC812F45FE266D67716A1422C2157B4F69EF787394130B5"}
V352 = "64494FEC9E186C5EBF0E4F681D1715F58DCEF1DBF60FAD48AEB84041F6432109"
EVENT = "ac1103_013"


def native(binary):
    return geo.parent.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", {
        0x425A79C: ("7b1200b0", "filename table page"),
        0x425A7A0: ("7b230291", "table at 0x44a7088"),
        0x425A7A8: ("39cf8352", "7801 slots"),
        0x425A7C8: ("390700f1", "decrement remaining"),
        0x425A7CC: ("7b230091", "increment slot by 8"),
        0x425A7D8: ("760340f9", "load string pointer"),
        0x4354388: ("281540f9", "element changed name pointer"),
        0x435438C: ("680000b5", "prefer changed name"),
        0x4354390: ("281140f9", "fallback original element name"),
        0x4358BCC: ("7fae00f9", "HardPlayer starts with null remap table"),
        0x4358BD8: ("7f6201b9", "HardPlayer starts with zero remap count"),
        0x4359BDC: ("88ae40f9", "read remap table"),
        0x4359BE4: ("c80100b4", "null table bypass"),
        0x4359BE8: ("966241b9", "remap count"),
        0x4359BEC: ("96010034", "empty table bypass"),
        0x4359C14: ("20ffff35", "compare mismatch continues"),
        0x4359C18: ("150340f9", "matched entry supplies effective name"),
        0x4359C34: ("623f8052", "bounded name copy length 507"),
        0x4359C40: ("c1058052", "dot separator"),
        0x4359C54: ("1f000039", "terminate before final extension"),
        0x425B038: ("d8a58e52", "optional .usm marker low half"),
        0x425B044: ("78aead72", "optional .usm marker high half"),
        0x425B1B4: ("7f011aeb", "exact byte length compare"),
        0x425B1B8: ("a1feff54", "length differs: next string"),
        0x425B188: ("20030034", "long string equal: use index"),
        0x425B1D8: ("7f010c6b", "inline string compare byte"),
        0x425B1DC: ("81fdff54", "inline mismatch: next string"),
        0x425B1E8: ("41ffff54", "repeat to end of inline string"),
        0x425B198: ("c0030054", "exhausted names: return false"),
        0x425B210: ("f3031f2a", "no match sets result 0"),
        0x425B230: ("60020012", "return boolean"),
        0x425D0E0: ("f503002a", "save LoadUSMFileByName result"),
        0x425D0F0: ("95010036", "miss skips byte load"),
        0x425D120: ("f6031f2a", "failed name load returns false"),
        0x425D144: ("c0020012", "return LoadUSM result"),
        0x4359CA0: ("e0060036", "failed load skips Play"),
        0x4359D84: ("e0031f2a", "OpenMovie failure"),
        0x435E3C0: ("086140f9", "dispatch OpenMovie"),
        0x435E3C8: ("1f040071", "test result against one"),
        0x435E3CC: ("c1060054", "not success: change movie state"),
        0x435E4A8: ("e1031f2a", "state argument zero"),
        0x435435C: ("01000039", "write state byte"),
    }, {
        0x4359BD8: "CZ2DPlayMovie12GetMovieName",
        0x435F198: "SetChangeMovieName",
        0x43609E8: "SetChangeMovieName",
        0x4359C10: "strcmp", 0x4359C38: "strncpy", 0x4359C4C: "__strrchr_chk",
        0x4359C9C: "LoadUSMEPKc", 0x425D0D8: "LoadUSMFileByName",
        0x425B184: "memcmp", 0x425B1FC: "LoadUSMFileEi",
        0x425D10C: "LoadUSMEPKhm", 0x4359CB4: "GFDirectionCriPlayer4Play",
        0x4359D80: "GFDirectionCriPlayer8Finalize", 0x435E4AC: "ChangeMovieState",
    }, {0x44BDA80: (0x4359BA4, "OpenMovie")})


def classify(layer, catalog):
    name = layer["source"]
    check(re.fullmatch("[A-Za-z0-9_]{1,500}", name), "unexpected effective stem")
    src = catalog.get(name)
    if src is None:
        check(layer["status"] == "NO_TABLE_NAME" and not layer["identity"], "false hit")
        return "DEFAULT_EXACT_NAME_MISS"
    check(layer["status"] != "NO_TABLE_NAME"
          and layer["identity"] == src["package"]+":"+src["package_index"], "wrong table binding")
    return "TABLE_HIT_ONLY"


def exact_peer(x, rows):
    # No suffix transform. The two elements must be separately authored.
    peer, = [v for v in rows if v["event"] == x["event"] and v["name"] == x["bound_same_span"]]
    same = ("host", "local_first", "local_end", "slot", "child_order", "host_first",
            "host_frames", "mode", "loop", "rectangle", "parameter_sha256")
    check(all(x[k] == peer[k] for k in same) and x["tag"] != peer["tag"]
          and x["renderer_state"] == "3" and peer["renderer_state"] == "1"
          and not x["identity"] and peer["identity"], "different or aliased sibling")
    return peer


def missing_sites(missing, bound, layers):
    events = {s["event"] for s in missing}
    index = geo.keyed([dict(x, key=(x["event"], x["host"], x["source"])) for x in layers
                       if x["role"] == "primary" and x["event"] in events], "key")
    evidence = []
    for x in missing:
        peer = exact_peer(x, bound)
        for v in (x, peer):
            s = index[v["event"], v["host"], v["name"]]
            check(s["identity"] == v["identity"] and s["authored"] == v["name"]
                  and int(s["element"], 16) == 0x70000000+int(v["tag"])
                  and int(s["blend"]) == (0 if v["identity"] else 2)
                  and all(int(s[side]) == int(v["host_first"])+int(v["local_"+side]) for side in ("first", "end")),
                  "host or span drift")
        evidence.append(dict(event=x["event"], host=x["host"], absent=x["name"], tag=x["tag"],
                             separate_name=peer["name"], separate_tag=peer["tag"], separate_id=peer["identity"],
                             status="DEFAULT_MISS_NOT_A_SUBSTITUTE", runtime_override="UNOBSERVED"))
    return evidence


def inventory(layers, catalog):
    unique = set()
    misses, add = [], []
    for x in layers:
        key = tuple(x[k] for k in ("family", "event", "role", "address", "host", "element"))
        check(key not in unique, "repeated binding")
        unique.add(key)
        kind = classify(x, catalog)
        if kind == "DEFAULT_EXACT_NAME_MISS":
            misses.append(dict(**x, default_lookup=kind, render_allowed=False))
        elif "_add" in x["source"]:
            add.append(x)
    summary = dict(sites=len(layers), misses=len(misses), families=len({x["family"] for x in misses}),
                   events=len({x["event"] for x in misses}), miss_names=len({x["source"] for x in misses}),
                   primary=sum(x["role"] == "primary" for x in misses), hit_sites=len(layers)-len(misses),
                   hit_names=len({x["source"] for x in layers if x["identity"]}),
                   literal_add_hit_names=len({x["source"] for x in add}), literal_add_hits=len(add),
                   literal_add_misses=sum("_add" in x["source"] for x in misses))
    check(summary == dict(sites=18272, misses=1547, families=51, events=508, miss_names=212, primary=1460,
                          hit_sites=16725, hit_names=3578, literal_add_hit_names=57, literal_add_hits=886,
                          literal_add_misses=892), "lookup inventory drift")
    return summary, misses


def read_log(pins, root, suffix):
    path = root/CAPTURE/f"ac1103_011_to_013_v1__{suffix}.jsonl"
    history.link(pins, path, LOGS[suffix])
    return [json.loads(line).get("message", {}).get("payload", {}) for line in path.read_text("utf-8-sig").splitlines()]


def observation(asset, entry, origin, catalog):
    name = asset["official_name"]
    check(entry["kind"] == "z2d_string_set" and entry["symbol"].endswith("CZ2DString9SetStringEPKc")
          and entry["text_utf8"] == "["+asset["dgm_name"]+"]" and asset["dgm_name"] == name+".dgm"
          and not entry["read_error"] and entry["unix_ms"]-origin == asset["relative_ms"]
          and asset["source_exists"] == ("yes" if name in catalog else ""), "unverified name write")
    return dict(line=asset["line_number"], relative_ms=asset["relative_ms"], name=name,
                observation="STRING_SET_ONLY", table_hit=name in catalog, open_result="NOT_OBSERVED",
                displayed="NOT_OBSERVED")


def raw_evidence(root, pins, catalog, layers):
    doc = pinned(pins, root/"runtime_event_manifest_sources_v67_curated_20260803/ac1103_013/event_manifest.json",
                 dual.fx.RUNTIME)
    events, runtime = (read_log(pins, root, k) for k in ("event", "runtime"))
    origin = doc["context_unix_ms"]
    for k, time in [("forced_event_context_started", origin), ("scene_request_executed", doc["scene_request_unix_ms"])]:
        item, = [u for u in events if u.get("kind") == k and u["forced_event_label"] == EVENT]
        check(item["unix_ms"] == time and item["forced_event_code"] == doc["code_hex"]
              and item["forced_event_request_id"] == doc["request_id"] == 2, "wrong event context")
    rows = [observation(x, runtime[x["line_number"]-1], origin, catalog) for x in doc["video_assets"]]
    check(len(rows) == 14 and sum(x["table_hit"] for x in rows) == 10
          and Counter(x["name"] for x in rows) == Counter(x["source"] for x in layers if x["event"] == EVENT),
          "runtime name count")
    logs = [(i, u["text_utf8"]) for i, u in enumerate(runtime, 1) if u.get("kind") == "z2d_string_set"
            and origin <= u["unix_ms"] < origin+19000 and u["text_utf8"].endswith(".dgm]")]
    check(logs == [(x["line"], "["+x["name"]+".dgm]") for x in rows], "extra movie observations")
    # The audio entries come from a different trace point; never downgrade
    # or promote one channel on the strength of another.
    for x in doc["sound_assets"]:
        entry = runtime[x["line_number"]-1]
        check(entry["kind"] == x["kind"] == "sound_mng_play_bytes" and entry["text_utf8"] == x["code_name"]
              and entry["unix_ms"]-origin == x["relative_ms"], "different audio observation")
    check(len(doc["sound_assets"]) == 8, "missing audio observations")
    check(not any(re.search("open_movie|movie_open|load_usm|movie_draw|draw_movie",
                            str(x.get("kind", "")), re.I) for x in runtime+events), "re-audit movie log scope")
    return rows


def audit(root):
    pins = {}
    binary = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    history.link(pins, binary, geo.duo.abi.GAME)
    checks = native(binary)
    names, _ = geo.cri.extract_filename_table(binary)
    catalog = geo.keyed(pinned(pins, root/"native416_static_source_universe_v219r5_20260824"/
                        "ALL_COMPILED_CRI_MEDIA_PROBES.csv", geo.sc.CATALOG), "official_name")
    check(len(catalog) == len(names) == 7801 and all(int(catalog[n]["global_index"]) == i
          for i, n in enumerate(names)), "compiled table changed")
    layers, = geo.ao.sec.tables(root, pins, "LAYERS.csv")
    summary, misses = inventory(layers, catalog)
    placements, absent = geo.readback(root, pins, geo.OUT, dual.GEOMETRY, ["PLACEMENTS.csv", "ABSENT.csv"])
    held = missing_sites(absent, placements, layers)
    unbound, = geo.readback(root, pins, dual.OUT, V352, ["UNBOUND.csv"])
    check(len(held) == 30 and len({x["absent"] for x in held}) == 8
          and Counter(x["event"].split("_")[0] for x in held) == Counter(ac1102=10, ac1103=10, ac1104=10)
          and unbound == [x for x in absent if x["event"].startswith("ac1103_")], "wrong comparison set")
    observations = raw_evidence(root, pins, catalog, layers)
    summary.update(native_checks=len(checks), held_default_misses=30, ac1103_default_misses=len(unbound),
                   ac1103_013_name_writes=14, ac1103_013_sound_records=8, observed_movie_opens=0,
                   playback_confirmed=False, automatically_approved=False, release_changed=False)
    proof = {"SUMMARY.json": history.json_bytes(summary), "NATIVE.csv": history.csv_bytes(checks),
             "INPUTS.json": history.json_bytes(pins), "MISSING_NAMES.csv": history.csv_bytes(misses),
             "HELD_SIBLINGS.csv": history.csv_bytes(held), "REVIVAL.csv": history.csv_bytes(observations)}
    proof["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(proof.items())).encode()
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    reports = audit(args.root)
    if args.save:
        folder = args.root/OUT
        folder.mkdir(exist_ok=True)
        history.save(folder, reports)
    print(reports["SUMMARY.json"].decode(), sha(reports["SHA256SUMS.txt"]))
