"""Audit possible transitions in two unpublished EDLs, not an observed playthrough."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import uuid

import numpy as np

from . import edl_mix_audit_v615 as mix
from . import material_supplement_v613 as v
from . import slot_caption_review_v618 as captions
from . import slot_evidence_ledger_v620 as ledger

check = v.require
OUT = "slot_exit_audio_v624_20261220"
COMMANDS = ("native416_event_commands_v454_20261216", "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286")
PINS = {**mix.PINS, 454: COMMANDS, 493: ledger.PINS[493], 615: ledger.PINS[615]}
SPF = mix.SAMPLES_PER_FRAME
BLOCK = 480
TIERS = {"ac2202": (601, "69", 5), "ac4907": (608, "118", 16)}


def power_windows(signal):
    check(signal.ndim == 2 and signal.shape[1] == 2 and np.isfinite(signal).all(), "bad stereo input")
    chunk = np.asarray(signal, dtype=np.float64)
    n = len(chunk) // BLOCK
    # Stay inside the requested interval. Account for the last partial block separately.
    return (np.square(chunk[:n*BLOCK]).reshape(n, BLOCK*2).mean(axis=1),
            chunk[n*BLOCK:])


def delta_db(vp, ep):
    return round(float(10*np.log10(ep/vp)), 3) if vp > 0 and ep > 0 else None


def speech_band(signal):
    """Relative energy only. Identical windows on both stems, not an intelligibility score."""
    n = len(signal)//BLOCK
    wave = signal[:n*BLOCK].reshape(n, BLOCK, 2).astype("f8")
    spec = np.fft.rfft(wave * np.hanning(BLOCK)[None, :, None], axis=1)
    # 48 kHz / 480 samples = 100 Hz per bin. Include 300–3400 Hz.
    return (np.abs(spec[:, 3:35, :]) ** 2).sum(axis=(1, 2))


def activity(speech, effects, origin, floor_db):
    check(len(speech) == len(effects) and origin >= 0, "window alignment")
    a, remainder = power_windows(speech)
    b, _ = power_windows(effects)
    active = a >= 10**(floor_db / 10)
    stronger = active & (b > a)
    band_a, band_b = speech_band(speech), speech_band(effects)
    edges = np.flatnonzero(np.diff(np.r_[False, stronger, False])).reshape(-1, 2)
    left, right = max(edges, key=lambda x:x[1]-x[0], default=(0, 0))
    return dict(floor_db=floor_db, blocks=len(a), remainder=len(remainder),
                active=int(active.sum()), se_stronger=int(stronger.sum()),
                active_db=delta_db(a[active].sum(), b[active].sum()),
                band_db=delta_db(band_a[active].sum(), band_b[active].sum()),
                band_se_stronger=int((active & (band_b > band_a)).sum()),
                longest_ms=int(right-left)*10,
                run_first=int(left)*BLOCK+origin if right else "",
                run_end=int(right)*BLOCK+origin if right else "")


def partition(start, end, boundary, pages):
    """Split the file suffix at a hypothetical cut, without equating samples with words."""
    check(0 <= start < end and start <= boundary, "chronology")
    edge = start
    for a, b in pages:
        check(edge == a < b <= end, "page gap or overlap")
        edge = b
    suffix = max(0, end-boundary)
    covered = max(0, edge-boundary)
    return dict(remaining_samples=suffix, covered_after=covered,
                after_pages=suffix-covered if pages else 0,
                covered_frames=covered//SPF, no_page=not pages)


def classify_transition(next_event, slot, commands):
    if not next_event:
        return "END_OF_SELECTOR", "", ""
    cmds = commands.get(next_event, [])
    check(cmds and all(x["event"] == next_event for x in cmds), "missing next command list")
    hits = [x for x in cmds if slot in x["nominal_slots_1"].split("|") and x["delay_ms"] == "0"]
    stops = [x["request"] for x in hits if x["operation"] in ("STOP_MASK", "STOP_CHANNEL")]
    plays = [x["request"] for x in hits if x["operation"] == "PLAY"]
    mode = "STOP_AT_NEXT_ENTRY" if stops else "SAME_SLOT_PLAY" if plays else "NO_DIRECT_SLOT_COMMAND"
    return mode, "|".join(stops), "|".join(plays)


def schedules(src):
    commands = defaultdict(list)
    events = {x["event"]:x for x in src.rows(454, "EVENTS") if x["family"] in TIERS}
    for cmd in src.rows(454, "COMMANDS"):
        if cmd["family"] in TIERS:
            check(cmd["event_key"] == events[cmd["event"]]["event_key"], "command parent")
            commands[cmd["event"]].append(cmd)
    for f, (n, kind, expected) in TIERS.items():
        path_map = src.doc(n, "INPUTS")
        for table in ("COMMANDS", "EVENTS"):
            path = src.path(454, table+".csv")
            check(path_map[str(path)] == src.indices[454][table+".csv"], "changed schedule")
        selected = {x["row"]:x for x in src.rows(493,"SELECTORS") if x["family"] == f}
        routes = src.rows(n,"SELECTORS")
        check(len(selected) == len(routes) == expected and
              len({x["row"] for x in routes}) == expected, f)
        visits = defaultdict(set)
        for row in routes:
            key = row["row"]
            reference = selected[key]
            check(reference["assignments"] == row["cells"] and
                  reference["render_allowed"] == reference["timeline_known"] == "False", "unknown coordinates")
            coords = [z.split(":") for z in row["cells"].split("|")]
            check(len(coords) == int(reference["cells"]) == len(set(a for a, _ in coords)), "duplicate slot")
            for column, event in coords:
                check(event in events and events[event]["family"] == f, "scope")
                visits[event].add(f"{kind}:{key}:{column}")
        check(dict(visits) == {e:set(x["selector_visits"].split("|")) for e,x in events.items()
                               if x["family"] == f}, "visit mismatch")
    return commands


def inspect(src):
    commands = schedules(src)
    cues = src.rows(615,"CUES")
    pages = src.rows(615,"PAGES")
    check(len(cues) == 10 and len(pages) == 8 and
          all(z["human_approved"] == "False" for z in pages), "snapshot changed")
    risks, cells, tails, route_index = [], [], [], []
    for family, (n, kind, total) in TIERS.items():
        kuro = family == "ac2202"
        chapters = {x["event"]:x for x in src.rows(n, "DECISIONS" if kuro else "CHAPTERS")}
        source_tracks = src.rows(n, "AUDIO" if kuro else "TRACK")
        source_pages = src.rows(602 if kuro else 608,"PAGES")
        for event, ch in chapters.items():
            first, end = int(ch["first"])*SPF, int(ch["end"])*SPF
            boundary = first + int(ch["parent_frames" if kuro else "parent"])*SPF
            check(ch["actual_exit_known"] == "False" and first < boundary <= end, event)
            buses = {}
            for item in (z for z in cues if z["event"] == event):
                req, bus = item["request"], item["bus"]
                track = captions.one(source_tracks, event=event, request=req)
                start, stop = int(item["first_sample"]), int(item["end_exclusive"])
                check(bus == track["role" if kuro else "bus"] and bus not in buses and
                      track["plays"] == "1" and track["sha256"] == item["sha256"] and
                      track["pcm"] == item["float_pcm_sha256"] and
                      int(track["global_start" if kuro else "first"]) == start and
                      int(track["global_end" if kuro else "end"]) == stop and
                      int(item["nominal_parent_end_sample"]) == boundary and first <= start < stop <= end, req)
                pcm = mix.decode(Path(item["path"]), item["sha256"], track["pcm"], stop-start)
                sub = [x for x in pages if x["request"] == req]
                check(bool(sub) == (bus == "VOICE"), "missing pages")
                spans = [(int(x["first_frame"])*SPF,int(x["end_frame"])*SPF) for x in sub]
                check(spans == [(int(x["first"])*SPF,int(x["end"])*SPF)
                                for x in source_pages if x["event"] == event and x["request"] == req], "page origin")
                split = partition(start, stop, boundary, spans)
                check(split["remaining_samples"] == int(item["beyond_parent"]), "changed tail")
                left = min(stop, boundary)
                tail = pcm[left-start:]
                grid, rest = power_windows(tail)
                post, _ = power_windows(tail[split["covered_after"]:])
                tails.append(dict(event=event,request=req,bus=bus,slot=track["slot"],nominal_frame=boundary//SPF,
                                  last_caption_frame=spans[-1][1]//SPF if spans else "",
                                  file_end_sample=stop, **split, count_10ms=len(grid),
                                  blocks_above_minus36=int((grid >= 10**-3.6).sum()),
                                  blocks_above_minus48=int((grid >= 10**-4.8).sum()),
                                  after_pages_active_10ms=int((post >= 10**-4.8).sum()) if spans else "",
                                  last_samples=len(rest), peak=round(mix.measure(tail),7),
                                  full_edl_loss=0, measured_transition=False))
                aligned = np.zeros((end-first,2),dtype=np.float32)
                aligned[start-first:stop-first] = pcm
                buses[bus] = (aligned, req, track["slot"])
            check(set(buses) == {"VOICE","SE"},event)
            voice, request, _ = buses["VOICE"]
            se, _, _ = buses["SE"]
            for row in [x for x in pages if x["event"] == event]:
                a, b = int(row["first_frame"])*SPF, int(row["end_frame"])*SPF
                aa, bb = a-first, b-first
                check(row["request"] == request and 0 <= aa < bb <= len(voice), "page binding")
                check(mix.page_delta(voice[aa:bb],se[aa:bb]) == float(row["se_minus_voice_rms_db"]), "RMS drift")
                for db in (-48, -36, -30):
                    risks.append(dict(event=event,request=request,first_sample=a,end_sample=b,
                                      zh=row["zh"],ja=row["ja"],page_db=row["se_minus_voice_rms_db"],
                                      **activity(voice[aa:bb],se[aa:bb],a,db)))
        for row in src.rows(n,"SELECTORS"):
            seq = [z.split(":")[1] for z in row["cells"].split("|")]
            review = [ev for ev in seq if ev in chapters]
            route_index.append(dict(family=family,row=row["row"],cells=row["cells"],covered="|".join(review),
                                    deferred="|".join(e for e in seq if e not in chapters),
                                    actual_exit_known=False, approved=False))
            for ev in review:
                pos = seq.index(ev)
                nxt = seq[pos+1] if pos+1 < len(seq) else ""
                for t in (z for z in tails if z["event"] == ev):
                    mode, stop, play = classify_transition(nxt,t["slot"],commands)
                    cells.append(dict(family=family,row=row["row"],event=ev,next_event=nxt,request=t["request"],
                                      bus=t["bus"],slot=t["slot"],candidate=mode,stop=stop,play=play,
                                      nominal_remaining=t["remaining_samples"],nominal_page_frames=t["covered_frames"],
                                      same_slot_at_nominal=bool(play and t["remaining_samples"]),
                                      actual_exit_known=False, timeline_authorized=False))
    check((len(route_index),len(tails),len(risks),len(cells)) == (21,10,24,46), "branch scope")
    counts = Counter((x["request"],x["candidate"]) for x in cells)
    check(counts["7268","STOP_AT_NEXT_ENTRY"] == counts["7268","END_OF_SELECTOR"] == 3 and
          counts["7267","STOP_AT_NEXT_ENTRY"] == 3 and counts["7267","NO_DIRECT_SLOT_COMMAND"] == 6 and
          counts["1287","SAME_SLOT_PLAY"] == 1, "stop map changed")
    stats = dict(version=624,inputs=PINS,selectors=len(route_index),sites=len(cells),files=len(tails),
                 pages=len(risks)//3, thresholds=[-48,-36,-30],units="10 ms stereo RMS, aligned on each page",
                 scope="Independent nominal exit scenarios on the editorial grid; no measured cut or inferred gain.",
                 human_approved=False,render_allowed=False,media_changed=False,with_bgm=False)
    return stats,{"BRANCHES":route_index,"SITES":cells,"TAILS":tails,"PAGES":risks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    if args.write:
        check(not target.exists(),target)
    meta, tables = inspect(captions.Sources(root,PINS))
    docs = {"SUMMARY.json":json.dumps(meta,ensure_ascii=False,indent=2)+"\n"}
    if args.write:
        stage = target.with_name(".v624-"+uuid.uuid4().hex)
        stage.mkdir()
        (stage/"SUMMARY.json").write_text(docs["SUMMARY.json"],encoding="utf-8")
        for key, items in tables.items():
            v.save_rows(stage/(key+".csv"),items)
        lines = [f"{v.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())]
        (stage/"SHA256SUMS.txt").write_text("".join(lines),encoding="utf-8")
        ledger.verify(stage,tables,docs)
        check(not target.exists(),target)
        stage.rename(target)
    ledger.verify(target,tables,docs)
    print("verified",meta["version"],meta["selectors"],meta["sites"],v.sha(target/"SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
