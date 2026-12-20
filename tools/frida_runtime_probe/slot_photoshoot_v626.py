"""Photograph selection coverage / caption comparison for the user's existing clips.
The full-source reel is a paper edit. No PTS, playback or render permission is inferred.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import uuid

import numpy as np

from . import audit_native416_vorbis_origin as ogg
from . import material_titles_v625 as base
from . import slot_exit_audio_v624 as audio

v, ledger, m, captions = base.v, base.ledger, base.m, base.captions
check, one = v.require, captions.one
OUT = "slot_photoshoot_v626_20261220"
PREVIOUS = (base.OUT.as_posix(), "8C54E3525B54F143D182788C113FB2E892E869770B94934C4C5719787B8713AF")
PINS = {n: ledger.PINS[n] for n in (308, 493, 500, 604, 606)}
PINS.update({
    320: ("native416_scene_clocks_v320_20261213", "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"),
    436: ("native416_vorbis_origin_v436_20261214", "5A858B564396D7EEAE2DEE46958BA4D56EBA7398ECD77F237229F00A8235E84F"),
    445: ("native416_pending_sound_clocks_v445_20261215", "B0562C20429E07EBEE1E5232A5F167D3747352621FB0214CE201939D9F03E1BE"),
    454: audio.COMMANDS,
    459: ("native416_pending_slot_clocks_v459_20261216", "C030575D6E5A891797795A723B7AAA90BADF6974B86013431244C9749512E7AE"),
    472: ("native416_caption_origins_v472_20261216", "B7B93472FC2976EAB16F4B5BBF6F35D021CA4B99AF8D1ED69BC88C70FA27DA68"),
    625: PREVIOUS,
})
FAMILY = "ac0910"
HOST = "cap0910_model_yac_001"
CAP_SHA = "2549ED2C59621BB11AA302016EE1679983D01D2F1A86C5C380263CE264D3B1F7"
SCRIPT = "私と契約して魔法少女になりなさい"
SLATE = {
    "774": ("やちよﾓﾃﾞﾙ導入", "八千代的模特拍摄"),
    "775": ("撮影_私服", "便装"), "776": ("撮影_ﾜﾝﾋﾟ", "连衣裙"), "777": ("撮影_ﾄﾞﾚｽ", "礼服"),
    "778": ("撮影_浴衣", "浴衣"), "779": ("撮影_ﾒｲﾄﾞ", "女仆装"), "780": ("撮影_水着", "泳装"),
    "781": ("撮影_QB着ぐるみ", "丘比玩偶服"),
}


def program(by_row):
    # Ordered set union, not the concatenation of the three routes.
    check(len(by_row) == 37 and all(cells and cells[0] == "ac0910_001" and
          len(cells) == len(set(cells)) for cells in by_row.values()), "entrance")
    bonus = {k for k, seq in by_row.items() if "ac0910_008" in seq}
    check(bonus == {"20", "21", "22", "35", "36"}, "bonus witnesses")
    result = {}
    for witness in ("2", "25", "35"):
        for event in by_row[witness]:
            result.setdefault(event, witness)
    check(len(result) == 8 and list(result)[-1] == "ac0910_008", "alternate selection")
    return result


def selection(src):
    events = m.index(src.rows(493, "EVENTS"), "event")
    rows = src.rows(493, "SELECTORS")
    ledger.selector_links(rows, events)
    local = [x for x in rows if x["family"] == FAMILY]
    seq = {x["row"]: [z.split(":")[1] for z in x["assignments"].split("|")] for x in local}
    shots = program(seq)
    branch, effects = [], []
    emap = [x for x in src.rows(320, "EVENTS") if x["family"] == FAMILY]
    for x in emap:
        event = x["event"]
        ref = one(src.rows(454, "EVENTS"), event=event)
        sites = set(x["routes"].split("|"))
        check(x["key"] == ref["event_key"] and x["info"] == ref["event_info"] and x["kind"] == "35"
              and sites == set(events[event]["selectors"].split("|"))
              and {"35:"+k for k in sites} == set(ref["selector_visits"].split("|")), event)
        if event not in shots:
            layers = [q for q in src.rows(320, "LAYERS") if q["event"] == event]
            tracks = [z for z in src.rows(445, "AUDIO_SITES") if z["event"] == event]
            check(len(layers) == 2 and all(u["role"] == "secondary" for u in layers)
                  and {u["identity"] for u in layers} == set(events[event]["sources"].split("|"))
                  and all(y["bus"] in {"SE", "BGM"} for y in tracks), "extra shot?")
            for part in layers:
                stored = one(src.rows(625, base.SOURCES), identity=part["identity"])
                check(stored["catalogue_id"] in {"M131", "M144", "U207"} and
                      stored["name"] == part["source"], "unmatched shutter")
                effects.append(dict(event=event, selector_visits=ref["selector_visits"],
                                    source=part["source"], host=part["host"], identity=part["identity"],
                                    material=stored["catalogue_id"], sha256=stored["mp4_sha256"],
                                    bgm_excluded="|".join(y["request"] for y in tracks if y["bus"] == "BGM"),
                                    se_not_in_material="|".join(y["request"] for y in tracks if y["bus"] == "SE"),
                                    scene_credit=False))
    for row in local:
        evs = seq[row["row"]]
        separate = [ev for ev in evs if ev not in shots]
        check(not separate or separate == evs[-1:], "unexpected join")
        branch.append(dict(row=row["row"], assignments=row["assignments"],
                           shot_ids="|".join(q for q in evs if q in shots), effects="|".join(separate),
                           bonus="ac0910_008" in evs, session_timing=False))
    check(len(emap) == 12 and len(effects) == 8 and len({z["identity"] for z in effects}) == 5
          and sum(bool(z["effects"]) for z in branch) == 20, "shutter coverage")
    return shots, branch, effects


def tail_power(pcm, first):
    check(0 <= first and pcm.ndim == 2 and pcm.shape[1] == 2, "audio cut")
    blocks, end = audio.power_windows(pcm[first:])
    if len(end):
        blocks = np.append(blocks, np.mean(end**2))
    peak = float(blocks.max(initial=0))
    return dict(past=max(0, len(pcm)-first), partial=len(end),
                peak_rms_dbfs=round(10*np.log10(peak), 4) if peak else "",
                above_minus48=int((blocks >= 10**(-4.8)).sum()))


def sounds(src, event, cut, start):
    rows = [z for z in src.rows(445, "AUDIO_SITES") if z["event"] == event]
    check(Counter(x["bus"] for x in rows) == ({"SE": 1, "VOICE": 1} if event == "ac0910_008"
                                                else {"SE": 1}), "bus count")
    result, stems = [], {}
    for x in rows:
        req, bus = x["request"], x["bus"]
        s = one(src.rows(459, "BINDINGS"), event=event, request=req)
        ref = one(src.rows(436, "CLOCKS"), sha256=x["sha256"])
        check(s["blocked"] == "False" and s["bus"] == bus and s["source_sha256"] == x["sha256"]
              and x["address"] == cut["address"] and x["cut_sha256"] == cut["sha256"]
              and x["parent_frames"] == cut["cut_frames"] and s["length"] == x["samples"] == ref["eos"]
              and s["nominal"] == s["projected"] == x["start_sample"], req)
        a, b = int(x["start_sample"]), int(x["end_sample"])
        if bus == "SE":
            marker = one(src.rows(454, "COMMANDS"), event=event, request=req, operation="PLAY")
            check(s["slot"] == marker["nominal_slots_1"] == "3" and x["clock"] == "event_ms" and a == 0
                  and marker["delay_ms"] == "0" and marker["bus"] == "SE"
                  and SLATE[req][0] in marker["label"], req)
        else:
            check(s["slot"] == "8" and req == "3184" and x["clock"] == "parent_frame"
                  and x["host"] == HOST and x["key_offset"] == "1488" and x["host_sha256"] == CAP_SHA
                  and int(x["parent_frame"])*1600 == a == 36800 and b == 158391, req)
        pcm = ogg.exact(Path(ref["path"]), x["sha256"], int(x["samples"]))
        check(len(pcm) == b-a and np.isfinite(pcm).all(), "PCM")
        tail = tail_power(pcm, int(cut["cut_frames"])*1600-a)
        check(tail["past"] == int(x["past_primary"]) and tail["above_minus48"] == 0, "tail risk")
        result.append(dict(event=event, request=req, bus=bus, slot=s["slot"], clock=x["clock"],
                           local_first=a, local_end=b, first_sample=start*1600+a, end_sample=start*1600+b,
                           original=ref["path"], sha256=x["sha256"], plays_in_plan=1,
                           pcm=hashlib.sha256(pcm.astype("<f4").tobytes()).hexdigest().upper(), **tail))
        stems[bus] = pcm
    return result, stems


def caption(src, offset):
    row = one(src.rows(472, "SITES"), host=HOST, event="ac0910_008", request="3184")
    h = one(src.rows(320, "HOSTS"), host=HOST, event=row["event"])
    page = one(src.rows(472, "PAGES"), host=HOST, request="3184")
    check(row["first"] == h["start"] == "23" and row["key_offset"] == h["key_offset"] == "1488"
          and h["sha256"] == row["sha256"] == page["sha256"] == CAP_SHA and row["clock"] == "EVENT_LOCAL"
          and page["glyph_text"] == page["open_suffix"] == "True" and page["origin"] == "EXACT"
          and page["text"] == SCRIPT and page["label"].startswith("16138_yac_"), "incomplete script")
    return dict(event=row["event"], request="3184", first=offset+23, end=offset+99, host=HOST,
                script_sha256=CAP_SHA, marker_only=page["label"], ja=SCRIPT, zh="和我签订契约，成为魔法少女吧！",
                dwell="editorial: to next frame after audio end", timing_approved=False)


def subtitles(item):
    def time(t):
        ms = round(t*1000/30)
        return f"00:00:{ms//1000:02},{ms%1000:03}"
    check(0 <= item["first"] < item["end"] < 1800 and item["ja"] == SCRIPT, "subtitle scope")
    return {f"ac0910_EDL_ONLY__{k}.srt": f'1\n{time(item["first"])} --> {time(item["end"])}\n'
            + label + item[k][:pos] + "\n" + item[k][pos:] + "\n\n"
            for k, label, pos in (("ja", "七海やちよ：", 6), ("zh", "七海八千代：", 7))}


def planes(src, event, cut, cursor):
    host = one(src.rows(320, "HOSTS"), event=event, host=event)
    layers = sorted((x for x in src.rows(320, "LAYERS") if x["event"] == x["host"] == event),
                    key=lambda z: int(z["first"]))
    intro, loop = layers
    check(host["start"] == intro["first"] == "0" and host["flags"] == "[0, 3, 1]"
          and host["loop"] == intro["end"] == loop["first"] and loop["end"] == host["frames"]
          and cut["cut_offset"] == "0" and host["cut_frames"] == cut["cut_frames"], event)
    result = []
    for z in layers:
        key = z["identity"]
        x = one(src.rows(625, "记录/素材与场景待判"), identity=key)
        ref = one(src.rows(308, "ALL_SOURCES"), identity=key)
        linked = one(src.rows(500, "SOURCES"), identity=key)
        check(x["events"] == event and z["status"] == "STRUCTURAL_KEY" and z["blend"] == "0"
              and z["opacity"] == "1.0" and (z["width"], z["height"]) == ("416", "232")
              and x["name"] == z["source"] and x["frames"] == z["source_frames"] and not x["catalogue_id"]
              and linked["sfa_packets"] == "0" and x["embedded"] == "ABSENT" and x["other_source"] == "False"
              and all(x[k] == ref[k] == linked[k] for k in ("name", "frames", "mp4_sha256", "alpha_sha256", "path")),
              key)
        count = int(x["frames"])
        scan = v.probe(Path(x["path"]), count, x["mp4_sha256"])
        check(scan["frame_sequence"] == x["sequence"] and scan["payload_sequence"] == x["packets"]
              and len(set(scan["images"])) == int(x["distinct_frames"]), key)
        seen = [i for i in src.rows(606, "SOURCES") if i["identity"] == key]
        check(not seen or len(seen) == 1 and seen[0]["opaque"] == x["frames"], "partial alpha")
        result.append(dict(event=event, identity=key, source=x["name"], frames=count,
                           global_first=cursor, global_end=cursor+count,
                           layout=int(z["layout_frames"]), alpha_sha256=x["alpha_sha256"],
                           v606_opacity_verified=bool(seen), first_in_host=z["first"], end_in_host=z["end"],
                           distinct_frames=x["distinct_frames"], digest=x["sequence"],
                           mp4=x["path"], sha256=x["mp4_sha256"], host_sha256=host["sha256"]))
        cursor += count
    return result


def inspect(src):
    base.require_schedulable(FAMILY)
    check(FAMILY not in ledger.BANNED and not any(z["family"] == FAMILY for z in src.rows(625, base.HOLDS)),
          "held")
    order, routes, shutters = selection(src)
    cursor = 0
    shots, files, cues = [], [], []
    for event, row in order.items():
        cut = one(src.rows(320, "CUTS"), event=event, role="primary")
        baseline = one(src.rows(604, "EVENTS"), event=event)
        slices = planes(src, event, cut, cursor)
        files.extend(slices)
        nominal, full = int(cut["cut_frames"]), sum(p["frames"] for p in slices)
        tracks, stems = sounds(src, event, cut, cursor)
        cues.extend(tracks)
        req = one(tracks, bus="SE")["request"]
        extra = sum(int(x["end"])-int(x["first"]) for x in src.rows(604, "SPANS")
                    if x["event"] == event and x["replay"] == "True")
        check(extra == max(0, (len(stems["SE"])+1599)//1600 - full)
              and (baseline["condition"] == "PLANNED") == bool(extra), "old replay")
        shots.append(dict(event=event, heading=SLATE[req][1], witness=row, se=req, nominal=nominal,
                          once=full, first=cursor, end=cursor+full, beyond_cut=full-nominal,
                          previous=baseline["condition"], previous_extra=extra,
                          cut_sha256=cut["sha256"], session_claim=False))
        if "VOICE" in stems:
            sub = caption(src, cursor)
            risk = audio.activity(stems["VOICE"], stems["SE"][36800:158391], 36800, -36)
        cursor += full
    optional = [x for x in src.rows(320, "LAYERS") if x["family"] == FAMILY and
                x["role"] == "primary" and x["host"] != x["event"]]
    check(len(optional) == 4 and all(z["event"] == "ac0910_008" and z["host"] == "ac8040_premia_EF"
                                     for z in optional) and
          {z["source"] for z in optional if not z["identity"]} ==
          {"ac8040_premia_EF_add", "ac8040_premia_EF_add_LP"}, "additional scene layers")
    check(len(files) == len({x["digest"] for x in files}) == 16 and
          {x["identity"] for x in files} == {x["identity"] for x in src.rows(308, "ALL_SOURCES")
                                             if x["owner"] == FAMILY} and
          len({x["identity"] for x in files}) == 16 and
          len(cues) == 9 and set(x["se"] for x in shots) == set(SLATE) and cursor == 1293
          and sum(z["nominal"] for z in shots) == 1224 and sum(z["previous_extra"] for z in shots) == 82
          and sub["first"] == 1167 and sub["end"] == 1243, "EDL drift")
    summary = dict(version=626, inputs=PINS, family=FAMILY, selector_count=len(routes), outfits=7,
                   old_provisional=6, retained_visual_parts=len(files), frame_total_once=cursor,
                   old_extra_replay=82, timeline="full source once, EDL only; not a natural session",
                   rows_with_shutter=sum(bool(x["effects"]) for x in routes), omitted_ef_layers=len(optional),
                   missing_ef_ids=2, outside_nominal=[x["beyond_cut"] for x in shots],
                   unchecked_alpha=[z["identity"] for z in files if not z["v606_opacity_verified"]],
                   voice_se_equal_gain=risk, new_media=0, render_allowed=False, publication=False,
                   human_approved=False, with_bgm=False,
                   next_check="Verify alpha outside v606, entrance and bonus exit, equal-gain listening and "
                              "whether near-silent SE tails justify carries. Keep unrelated effects separate.")
    tables = {"BRANCHES": routes, "SHOTS": shots, "SOURCES": files, "AUDIO": cues, "SHUTTERS": shutters,
              "OMITTED_FX": optional, "PAGE": [sub]}
    return summary, tables, subtitles(sub)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    if args.write:
        check(not target.exists(), target)
    meta, tables, docs = inspect(captions.Sources(root, PINS))
    docs["SUMMARY.json"] = json.dumps(meta, ensure_ascii=False, indent=2)+"\n"
    if args.write:
        stage = target.with_name(".v626-"+uuid.uuid4().hex)
        stage.mkdir()
        for name, body in docs.items():
            (stage/name).write_text(body, encoding="utf-8")
        for key, items in tables.items():
            v.save_rows(stage/(key+".csv"), items)
        lines = [f"{v.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())]
        (stage/"SHA256SUMS.txt").write_text("".join(lines), encoding="utf-8")
        ledger.verify(stage, tables, docs)
        check(not target.exists(), target)
        stage.rename(target)
    ledger.verify(target, tables, docs)
    print("verified", meta["version"], meta["selector_count"], meta["outfits"], v.sha(target/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
