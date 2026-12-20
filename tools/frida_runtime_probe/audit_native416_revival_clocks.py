"""Cross-check seven WIN_fukkatu clocks, keeping end-of-stream apart from stage duration."""
import argparse
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from . import audit_native416_review_audio_equivalence as audio
from .audit_final_media_history import check, sha

geo, bank, fam, vor = audio.geo, audio.bank, audio.fam, audio.vor
OUT = "native416_revival_clocks_v598_20261216"
V445 = ("native416_pending_sound_clocks_v445_20261215",
        "B0562C20429E07EBEE1E5232A5F167D3747352621FB0214CE201939D9F03E1BE")
V506 = ("native416_fade_dispatch_v506_20261216",
        "17468D84D459F79E9B281C24703A97545A9E96E8D11675B191B77BAEE07C0938")
V597 = "2A33BA9C7FBB9EFB813956848792C976368C39A783A1802597A9C14D76AF62B9"
EVENT = "ac6002_016"


def endpoints(start, frames, last, cut):
    """Report signed half-open differences. Positive values extend past a cut."""
    check(start >= 0 and frames > 0 and -1 <= last < frames and cut > 0, "source range")
    return dict(start=start, end=start+frames, last_end=start+last+1 if last >= 0 else None,
                zero_tail=frames-last-1, eos_minus_cut=start+frames-cut,
                signal_minus_cut=start+last+1-cut if last >= 0 else None)


def followups(sites, bindings, marker):
    hits = [z for z in sites if z["scene"] == "WIN_fukkatu" and z["request"] == "946"]
    check(len(hits) == len({z["event"] for z in hits}) == 7, "WIN reference set")
    result = []
    for z in hits:
        event = z["event"]
        cues = [t for t in sites if t["event"] == event and t["origin"] == "event"]
        se, = [t for t in cues if t["bus"] == "SE"]
        bgm, = [t for t in cues if t["bus"] == "BGM"]
        start, end = int(z["start_sample"]), int(z["local_end_frame"])*1600
        check(z["clock"] == "scene_global_frame" and z["host"] == "ac8000_cmn_tx_WIN"
              and z["sha256"] == marker["digest"] and z["samples"] == marker["samples"]
              and start == int(z["parent_frame"])*1600 == end-260*1600
              and bgm["request"] == "225" and se["parent_request"] == bgm["parent_request"],
              "unexpected stage or parent")
        projected = {}
        for t, slot in [(z, "5"), (bgm, "50")]:
            x, = [b for b in bindings if b["event"] == event and b["request"] == t["request"]]
            check(x["slot"] == slot and x["nominal"] == t["start_sample"]
                  and x["source_sha256"] == t["sha256"], "slot binding")
            projected[slot] = int(x["projected"])
        boundary = endpoints(start, int(z["samples"]), int(marker["last_nonzero"]), end)
        result.append(dict(event=event, parent=se["parent_request"], sound=se["request"],
                           main_cut=int(z["parent_frames"])*1600, secondary_cut=end, **boundary,
                           se_eos_minus_win=int(se["end_sample"])-start,
                           bgm_minus_win=int(bgm["start_sample"])-start,
                           bgm_projected_minus_win=projected["50"]-start,
                           bgm_included=False, infer_stop=False))
    return result


def build(root):
    pins = {}
    sites, = geo.readback(root, pins, *V445, ["AUDIO_SITES.csv"])
    bindings, = geo.readback(root, pins, *bank.previous.V459, ["BINDINGS.csv"])
    fades, = geo.readback(root, pins, *V506, ["FADES.csv"])
    context = bank.cat.stage
    routes, = geo.readback(root, pins, context.contexts.OUT, context.V497, ["ROWS.csv"])
    route, = [z for z in routes if EVENT in z["assignments"]]
    check(route["assignments"] == "0:ac6002_015|2:ac6002_016" and route["row"] == "11"
          and route["merge_allowed"] == "False", "row 11 or permission changed")
    fade, = [z for z in fades if z["event"] == EVENT]
    check((fade["parent"], fade["slots"], fade["delay_ms"], fade["duration_ms"],
           fade["exact_stop_sample"]) == ("2134", "1", "10000", "4000", ""), "fade target")
    _, _, reqs, _ = bank.cmd.tables(root, pins)
    check([(u[2], u[0]+1, u[3], u[20]) for u in reqs[2134]] ==
          [(4, 1, 10000, 2134), (1, 3, 0, 2132), (1, 50, 14520, 225)], "parent 2134")
    sources, = geo.readback(root, pins, audio.OUT, V597, ["SOURCES.csv"])
    info = geo.keyed(sources, "request")
    result = followups(sites, bindings, info["946"])
    check(all((z["eos_minus_cut"], z["signal_minus_cut"]) == (7973, -11456) for z in result),
          "shared victory tail")
    local, = [z for z in result if z["event"] == EVENT]
    check(local["main_cut"] == 641600 and local["secondary_cut"] == 920000
          and local["se_eos_minus_win"] == -4319, "scene boundaries")
    specific = geo.keyed([z for z in sites if z["event"] == EVENT], "request")
    check(set(specific) == {"2786", "3248", "946", "225", "2132"}, "request coverage")
    table, _, _, prior = bank.compare(root, pins)
    comparison = []
    with ZipFile(prior["apk"]) as archive, archive.open("assets/ogg.bin") as packed:
        for req, slot, frame in [("2132", "3", 0), ("2786", "8", 197), ("3248", "8", 268), ("946", "5", 315)]:
            leaf = table[int(req)]
            packed.seek(leaf["ogg_offset"])
            raw = packed.read(leaf["size"])
            a, wave = audio.decode(raw, leaf)
            other = vor.decode(raw, "-c:a", "libvorbis")
            check(other.shape == wave.shape and a["pcm"] == info[req]["pcm"], "decoder or v597 drift")
            delta = float(np.max(np.abs(wave-other)))
            check(delta < 1e-5, "decoder disagreement")
            site = specific[req]
            cue, = [z for z in bindings if z["event"] == EVENT and z["request"] == req]
            check(cue["source_sha256"] == site["sha256"] == leaf["digest"] and cue["slot"] == slot
                  and int(cue["nominal"]) == int(site["start_sample"]) == frame*1600
                  and cue["projected"] == cue["nominal"] and len(wave) == int(site["samples"]),
                  "source or position drift")
            cut = local["secondary_cut" if req == "946" else "main_cut"]
            boundary = endpoints(frame*1600, len(wave), a["last_nonzero"], cut)
            tail = boundary["zero_tail"]
            alternate_zero = len(other)-1-int(np.flatnonzero(other.any(axis=1))[-1])
            check(alternate_zero == tail, "nonzero boundary disagreement")
            comparison.append(dict(request=req, slot=slot, frame=frame, cut=cut, **boundary,
                                   encoded=leaf["digest"], pcm=a["pcm"], libvorbis=sha(other),
                                   max_error=delta, nominal_ms=leaf["nominal_ms"],
                                   header_frames=leaf["smz_frames"], apply_stop=False))
    se, first, second, win = comparison
    check((se["end"], se["last_end"], se["zero_tail"]) == (499681, 355264, 144417)
          and second["start"]-first["end"] == 595 and win["start"]-se["last_end"] == 148736,
          "source or spacing changed")
    summary = dict(events=len(result), event=EVENT, selector=route["row"], commands=3, fade_slot=1,
                   voice_gap=second["start"]-first["end"], nominal_2132_ms=se["nominal_ms"],
                   se_eos=se["end"], se_zero_tail=se["zero_tail"], se_to_win=win["start"]-se["end"],
                   signal_gap=win["start"]-se["last_end"], win_tail=win["eos_minus_cut"],
                   win_signal_margin=-win["signal_minus_cut"], bgm_request_excluded=225,
                   earliest_se_end_vs_win=min(z["se_eos_minus_win"] for z in result),
                   latest_se_end_vs_win=max(z["se_eos_minus_win"] for z in result),
                   human_approved=False, upload=False, media_changed=False, render_allowed=False,
                   scope="Unmixed samples at 48 kHz, not inferred stop, mute, hold or approval. "
                         "Shared WIN cannot supply an event boundary. Preserve the ac6002_016 hold.")
    return fam.stages.policy.outputs(summary, pins, WINS=result, SOURCES=comparison)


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
