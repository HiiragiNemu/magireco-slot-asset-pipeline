"""Audit continuation pages against event-local source clocks and the first-watch edit.

A unique active source at a page change is a compatibility check, not a speaker
assignment, observed playout or permission to fire that request a second time.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_native416_contiguous_plans as grid
from .audit_final_media_history import check, sha

geo, fam, SPF = grid.geo, grid.fam, grid.SPF
OUT = "native416_page_continuations_v605_20261217"
V288 = ("native416_direct_callbacks_v288_20261212",
        "F271BD7617893DB2E43A1216631C1DEC8ACD38A6A5950A1337CF42262F04FAAB")
V480 = ("native416_first_watch_pages_v480_20261216",
        "B04CD155258C8BFCA87F8852205F2DA257F91BCE168A9DE667E5B8CE4DB54B6B")
V483 = ("native416_review_inventory_v483_20261216",
        "745C3700BE86315D848487A63E35BD18729D79C379825C28924D25710386EA52")
V547 = ("native416_review_page_bindings_v547_20261216",
        "DBE882D0FC1713CA2D39E884A1A960902F8342DC70E211209821930E8D2F3353")


def covering(voices, frame):
    point = frame*SPF
    fits = [z for z in voices if z["start"] < point < z["end"]]
    check(len(fits) == 1 and not any(z["start"] == point for z in voices), "ambiguous or missing source")
    return fits[0]


def index(data, *cols):
    tab = {tuple(z[k] for k in cols): z for z in data}
    check(len(tab) == len(data), "ambiguous key")
    return tab


def clean(text):
    return "".join(text.split())


def edited(row, text, page, voice, subtitles):
    start, group, event = int(voice["chapter_first"]), page["group"], row["event"]
    a, b = int(page["first"])-start, int(page["end"])-start
    check(voice["event"] == event and voice["request"] == page["request"] == row["candidate"]
          and voice["host"] == row["trigger"] and voice["parent_sha256"] == row["trigger_sha256"]
          and voice["sha256"] == row["source_sha256"] and int(voice["sample"])-start*SPF == row["start"]
          and int(voice["samples"]) == row["end"]-row["start"]
          and int(page["part"]) > 1 and a == row["first"] < b and int(page["end"]) <= int(voice["chapter_end"]),
          "wrong track, trigger or time")
    for lang in ("ja", "zh"):
        line = subtitles[group, page["page"], lang]
        check(line["first"] == page["first"] and line["end"] == page["end"]
              and sha(line["text"].encode()) == page[lang+"_sha256"], "subtitle changed")
        if lang == "ja":
            check(clean(text) and clean(line["text"]).endswith(clean(text)), "glyph mismatch")
    delta = b-row["key_end"]
    check(not delta or (group == "40" and delta > 0 and b == (row["end"]+SPF-1)//SPF),
          "unexplained page end")
    return dict(group=group, page=page["page"], part=page["part"], event=event, host=row["host"],
                candidate=row["candidate"], ordinal=page["ordinal"], local_first=a, key_end=row["key_end"],
                edit_end=b, extension=delta, basis="VOICE_CEIL" if delta else "KEY_END",
                ja_sha256=page["ja_sha256"], zh_sha256=page["zh_sha256"], playback_approved=False)


def build(root):
    pins = {}
    pages, sites = geo.readback(root, pins, *grid.caption.V472, ["PAGES.csv", "SITES.csv"])
    cuts, layers = geo.readback(root, pins, *grid.stage.clocks.V320, ["CUTS.csv", "HOSTS.csv"])
    direct, = geo.readback(root, pins, *V288, ["DIRECT.json"])
    inventory, = geo.readback(root, pins, *V483, ["FAMILY_SCOPE.csv"])
    tracks, lines = geo.readback(root, pins, *V547, ["VOICES.csv", "PAGES.csv"])
    subs, = geo.readback(root, pins, *V480, ["PAGES.csv"])
    bank = {z["sha256"]: z for z in grid.edl.buffers.clocks(root, pins).values()}
    subset = [z for z in sites if not z["request"] and z["origin"] == "EXACT"]
    focus = {z["event"] for z in subset}
    primary = geo.keyed([z for z in cuts if z["event"] in focus and z["role"] == "primary"], "event")
    hosts = index([z for z in layers if z["event"] in focus and z["role"] == "primary"], "event", "host")
    echoes = index([z for z in lines if z["event"] in focus and z["part"] != "1"], "event", "host")
    voices, bilingual = index(tracks, "group", "ordinal"), index(subs, "group", "page", "edition")
    glyph, state = geo.keyed(pages, "host"), geo.keyed(inventory, "family")
    entries = [z for z in sites if z["event"] in focus]
    calls = index([z for z in direct["callbacks"] if z["event"] in focus], "event", "host")
    check(set(calls) == {(z["event"], z["host"]) for z in entries if z["request"]}, "missing callback")
    audio, seen = [], set()
    for z in entries:
        e, h = z["event"], z["host"]
        cut, obj = primary[e], hosts[e, h]
        check(z["clock"] == "EVENT_LOCAL" and z["source"] == "V320" and z["role"] == "primary"
              and z["status"] == obj["status"] == "STRUCTURAL_KEY" and z["sha256"] == obj["sha256"]
              and z["key_offset"] == obj["key_offset"] and obj["calls"] == z["calls"] == str(int(bool(z["request"])))
              and z["first"] == obj["start"] and obj["address"] == cut["address"]
              and cut["cut_offset"] == obj["layout_delta"] == "0", "parent key")
        if not z["request"]:
            continue
        cb = calls[e, h]
        src = direct["sources"][z["request"]]
        clock = bank[src["sha256"]]
        check(src["bus"] == cb["bus"] == "VOICE" and cb["type3_sha256"] == cut["sha256"]
              and cb["request"] == z["request"] and cb["sound_id"] == src["sound_id"]
              and cb["motion"]["fields"] == json.loads(obj["fields"])
              and cb["motion"]["offset"] == int(obj["key_offset"]) and cb["predicted_frame"] == int(z["first"])
              and src["path"] == clock["path"] and src["samples"] == int(clock["eos"]), "voice evidence")
        if src["sha256"] not in seen:
            geo.history.link(pins, Path(src["path"]), src["sha256"])
            seen.add(src["sha256"])
        first = cb["predicted_frame"]*SPF
        audio.append(dict(event=e, request=z["request"], host=h, sha256=z["sha256"], start=first,
                          end=first+src["samples"], source=src["sha256"],
                          runtime_motion_match=cb["runtime_motion_match"], observed_ms=cb["observed_ms"]))
    context, records, watch = grid.group(audio), [], []
    for z in subset:
        e, h, f = z["event"], z["host"], z["family"]
        status = state[f]["status"]
        obj, page = hosts[e, h], glyph[h]
        first, stop = json.loads(obj["fields"])[:2]
        frames = int(primary[e]["cut_frames"])
        check(0 <= first == int(z["first"]) < frames and stop >= first and page["glyph_text"] == "True"
              and page["sha256"] == z["sha256"] and not page["request"] and obj["calls"] == "0"
              and state[f]["human_approved"] == state[f]["publish"] == "False", "continuation host")
        voice = covering(context[e], first)
        key = (e, h)
        check((key in echoes) == status.startswith("FIRST_WATCH"), "unexpected distribution")
        item = dict(event=e, family=f, status=status, host=h, host_sha256=z["sha256"],
                    cut_sha256=primary[e]["sha256"], key_offset=z["key_offset"], first=first, key_end=stop+1,
                    parent_frames=frames, beyond_parent=stop+1 > frames, candidate=voice["request"],
                    trigger=voice["host"], trigger_sha256=voice["sha256"], start=voice["start"],
                    end=voice["end"], source_sha256=voice["source"], past_cut=voice["end"] > frames*SPF,
                    source_elapsed=first*SPF-voice["start"], glyph_sha256=sha(page["text"].encode()),
                    retrigger=False, promote=False)
        records.append(item)
        if key in echoes:
            p = echoes[key]
            watch.append(edited(item, page["text"], p, voices[p["group"], p["ordinal"]], bilingual))
    delta = [z for z in watch if z["extension"]]
    check(len(focus) == 64 and len(subset) == len(records) == 79 and len(audio) == 123 and
          len(watch) == len(echoes) == 32 and len(delta) == 14 and
          [(z["candidate"], z["first"]) for z in records if z["event"] == "ac6004_006"]
          == [("3260", 179), ("3260", 290)], "continuation coverage")
    summary = dict(events=len(focus), families=len({z["family"] for z in records}), pages=len(records),
                   page_sources=len({z["host_sha256"] for z in records}), calls_checked=len(audio),
                   source_count=len(seen), distinct_candidates=len({z["candidate"] for z in records}),
                   candidates_by_event=len({(z["event"], z["candidate"]) for z in records}),
                   states=dict(Counter(z["status"] for z in records)), past_cut=sum(z["past_cut"] for z in records),
                   beyond_parent=sum(z["beyond_parent"] for z in records), current_pages=len(watch),
                   editorial_extensions=len(delta), extension_min=min(z["extension"] for z in delta),
                   extension_max=max(z["extension"] for z in delta), render_allowed=False, media_changed=False,
                   human_approved=False, upload=False,
                   scope="Exact text hosts without calls only. Coverage by a single untrimmed source is not "
                         "speaker proof, mix continuity, stop policy or proof of the authored display endpoint.")
    return fam.stages.policy.outputs(summary, pins, CONTINUATIONS=records, VOICES=audio, CURRENT=watch)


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
