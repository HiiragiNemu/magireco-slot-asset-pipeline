"""Reconcile Mami SU1 and SU2, with no autonomous result clip or claims of observed playback."""
import argparse
from collections import Counter
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac8000_transition_contexts as overlay
from .audit_final_media_history import check, sha

geo, fam, stage, edl, SPF = overlay.geo, overlay.fam, overlay.stage, overlay.edl, overlay.SPF
grid, planes = overlay.grid, overlay.planes
caption = grid.caption
OUT = "ac4907_mami_edits_v608_20261217"
WORDS = "7327D67E8108436CB1DDAE8835E024892FF0116319F7AA53E24DE229951732F5"
FAMILY = "ac4907"
SU = ("ac4907_001", "ac4907_003")
FINAL = "ac4907_005"
DIALOGUE = {"7267": (SU[0], "8"), "7268": (SU[1], "9"), "7269": (FINAL, "8")}


def scope(all_rows):
    return edl.select(all_rows, "family", FAMILY)


def role(order):
    key = tuple(z for z in order if z in SU)
    check(key in ((), SU[:1], SU), "reversed or missing stage")
    return "SU1_SU2" if key == SU else "SU1" if key else "NO_416"


def routes(root, pins):
    categories, patterns = geo.readback(root, pins, *edl.bank.previous.V520R, ["CATEGORIES.csv", "PATTERNS.csv"])
    controls, = geo.readback(root, pins, stage.contexts.OUT, stage.V497, ["ROWS.csv"])
    selectors, raw = geo.readback(root, pins, *edl.V493, ["SELECTORS.csv", "EVENTS.csv"])
    events, commands = geo.readback(root, pins, stage.slot.pairs.matrix.CMD, stage.slot.pairs.matrix.V454,
                                    ["EVENTS.csv", "COMMANDS.csv"])
    ctr = geo.keyed(scope(controls), "row")
    selected = geo.keyed(scope(selectors), "row")
    pattern = geo.keyed(scope(patterns), "row")
    category, = scope(categories)
    check(category["category"] == "106" and category["kind"] == "118" and category["observed"] == "False"
          and len(ctr) == 16 and set(ctr) == set(selected) == set(pattern), "dispatch")
    by_id, cuts = geo.keyed(scope(events), "event"), geo.keyed(scope(raw), "event")
    check(set(by_id) == set(cuts) and len(cuts) == 6 and
          {e for e in cuts if int(cuts[e]["references"])} == set(SU), "missing or extra primary")
    neutral = cuts["ac4907_006"]
    check(neutral["primary_frames"] == "100" and not int(neutral["other_size"]) and
          not int(neutral["voice"]) and not int(neutral["se"]), "unclassified wait")
    for e, request, label in zip(SU, ("1795", "1796"), ("8400_マミFB_SU1", "8401_マミFB_SU2"), strict=True):
        cmd, = edl.select(commands, "event", e)
        check(cmd["operation"] == "PLAY" and cmd["bus"] == "SE" and cmd["label"] == label
              and cmd["nominal_slots_1"] == "3" and cmd["delay_ms"] == "0" and cmd["request"] == request,
              "unbound stage")
    ending = edl.select(commands, "event", FINAL)
    check([(z["operation"], z["request"], z["nominal_slots_1"], z["bus"]) for z in ending] ==
          [("STOP_MASK", "77", "25|29", ""), ("STOP_MASK", "75", "8|9|10|22|23|24", ""),
           ("PLAY", "1798", "3", "SE"), ("PLAY", "1800", "4", "SE"),
           ("PLAY", "1800", "50", "BGM"), ("PLAY", "1800", "4", "SE")], "unknown result")
    visits, table = Counter(), []
    for row in sorted(ctr, key=int):
        z, pat = ctr[row], pattern[row]
        check(z["assignments"] == selected[row]["assignments"] and z["merge_allowed"] == "False"
              and pat["kind"] == "118" and pat["category"] == "106", "selector")
        order = []
        for part in z["assignments"].split("|"):
            col, event = part.split(":")
            check(f"118:{row}:{col}" in by_id[event]["selector_visits"].split("|"), "event mismatch")
            order.append(event)
            visits[event] += 1
        table.append(dict(row=row, label=pat["label"], cells=z["assignments"], native_scope=role(order),
                          deferred="|".join(z for z in order if z not in SU), has_voice_stop=FINAL in order,
                          actual_exit_known=False))
    check(visits == {SU[0]: 12, SU[1]: 6, FINAL: 10, "ac4907_006": 5, "ac4907_002": 1, "ac4907_007": 1},
          "unexpected occurrences")
    return table


def align(draft, voice, label, old, match):
    q = draft["request"]
    event, slot = DIALOGUE[q]
    check(voice["event"] == draft["event"] == event and voice["request"] == label["request"] == q
          and voice["source_sha256"] == draft["source_sha256"] and draft["host_sha256"] == label["sha256"]
          and voice["host"] == label["host"] and label["origin"] == "LABEL_IN_CATALOG"
          and not label["text"] and label["glyphs"] == "0" and label["open_suffix"] == "True"
          and voice["slot"] == slot and voice["bus"] == "VOICE" and voice["nominal"] == "9600"
          and "_mami_" in label["label"] and label["label"].endswith("_"+label["catalog"]+"-")
          and draft["scope"] == ("416_EDIT" if event in SU else "DEFERRED_512_TEXT_ONLY"), "voice identity")
    plain = draft["ja"].replace("、", "").rstrip("！")
    check(label["catalog"] and plain.startswith(label["catalog"]), "prefix drift")
    if event in SU:
        check(old["prefix_matches"] and old["prefix"] == label["catalog"] and
              old["text"] == match["asr_text"] == plain and match["events"] == event
              and match["request_id"] == q and match["code_name"] == label["label"]
              and PureWindowsPath(old["ogg_path"]).name == PureWindowsPath(match["ogg_path"]).name ==
              Path(voice["path"]).name and abs(int(match["duration_ms"])*48-int(voice["length"])) <= 48,
              "listening or historical identity")
    for lang in caption.LANG:
        check("".join(p[lang] for p in draft["pages"]) == draft[lang] and
              all(p[lang].strip() and not any(c in p[lang] for c in "{}<>\\\r\n") for p in draft["pages"]),
              "wording")


def trial(row, wave, base):
    end, _ = caption.energies(wave)
    left, right = row["pages"]
    x = left["end"]
    check(left["first"] == 0 and x == right["first"] and right["end"] == end and
          30 <= x <= end-30, "page span")
    # Manually heard second phrase. Verify an energy rise here; do not infer words from amplitude.
    def rms(chunk):
        return np.sqrt(np.mean(chunk.astype(np.float64)**2))
    stop = x*SPF
    before, after = rms(wave[stop-3*SPF:stop]), rms(wave[stop:stop+3*SPF])
    check(after > 3*before and before > 0, "phrase break")
    return [dict(event=row["event"], request=row["request"], part=i+1,
                 first=base+p["first"], end=base+p["end"], source_first=p["first"], source_end=p["end"],
                 ja=("" if i else "巴マミ：")+p["ja"], zh=("" if i else "巴麻美：")+p["zh"],
                 sha256=row["source_sha256"], human_approved=False) for i, p in enumerate((left, right))]


def build(root):
    pins = {}
    paths = routes(root, pins)
    parts, plan = geo.readback(root, pins, *planes.V604, ["SPANS.csv", "AUDIO.csv"])
    events, clips, shared = geo.readback(root, pins, *overlay.V606, ["EVENTS.csv", "SOURCES.csv", "SHARED.csv"])
    marks = geo.keyed(scope(events), "event")
    check(set(marks) == set(SU) and all(t["needs_backdrop"] == t["embedded_nonzero"] == "False"
          and t["original"] == t["distinct"] == "120" for t in marks.values())
          and not any(z["a"] in marks and z["b"] in marks for z in shared), "shared picture or audio")
    inputs = geo.keyed(clips, "identity")
    selected = grid.group(parts)
    authored = grid.group(plan)
    cues, = geo.readback(root, pins, *edl.bank.previous.V459, ["BINDINGS.csv"])
    labels, = geo.readback(root, pins, *caption.V472, ["PAGES.csv"])
    source = {z["sha256"]: z for z in edl.buffers.clocks(root, pins).values()}
    # 453 belongs to the deferred large-button effect. v436 did not index it.
    # Bind this one via the later v445 source map and check Ogg granules directly.
    extras, = geo.readback(root, pins, *edl.prior.V445, ["INPUTS.json"])
    decoded = {}
    statements = geo.pinned(pins, Path(__file__).parent/"translations/ac4907_native416_listening_v608.json", WORDS)
    check(statements["status"] == "DRAFT_HUMAN_PLAYBACK_REQUIRED" and statements["speaker_code"] == "mami"
          and statements["ja_name"] == "巴マミ" and statements["zh_name"] == "巴麻美", "identity")
    old = geo.pinned(pins, root/"voice_asr_v1/voice_subtitle_overrides.json", caption.HISTORICAL)["accepted"]
    prior = geo.pinned(pins, root/"voice_asr_v1/truncated_voice_asr_audit.csv", caption.ASR)
    utterances = geo.keyed(statements["cues"], "request")
    check(set(utterances) == set(DIALOGUE), "missing outcome")
    records, voices, track = [], {}, []
    for z in scope(cues):
        e, q = z["event"], z["request"]
        start, length = int(z["nominal"]), int(z["length"])
        h = z["source_sha256"]
        indexed = h in source
        if indexed:
            s = source[h]
        else:
            check((e, q, z["bus"], z["slot"]) == ("ac4907_002", "453", "SE", "25"),
                  "unindexed source")
            p, = [name for name, digest in extras.items() if digest == h]
            check(Path(p).name == "snd_01072_bank25_ogg_00420.ogg", "unexpected effect")
            s = dict(path=p, sha256=h, eos=length)
        excluded = (e, z["parent"], q, z["bus"], z["slot"]) == (FINAL, "1800", "231", "BGM", "50")
        check(int(s["eos"]) == length and z["blocked"] == str(excluded) and
              excluded == (z["bus"] == "BGM"), "unknown cue or changed exclusion")
        if e in SU:
            item, = edl.select(authored[e], "request", q)
            check(item["start"] == z["nominal"] == z["projected"] and item["source"] == s["sha256"]
                  and item["bus"] == z["bus"] != "BGM" and int(item["end"]) == start+length, "cue drift")
        if excluded:
            geo.history.link(pins, Path(s["path"]), h)
            records.append(dict(event=e, request=q, parent=z["parent"], slot=z["slot"], bus=z["bus"],
                                sha256=h, nominal=start, projected=int(z["projected"]), samples=length,
                                scope="EXCLUDE_BGM", clock_basis="v436", pcm_sha256="", allow_playback=False))
            continue
        if h not in decoded:
            decoded[h] = edl.buffers.source(pins, s)
        wave = decoded[h]
        check(len(wave) == length and wave.shape[1] == 2, "audio extent")
        if q in DIALOGUE:
            draft = utterances[q]
            label, = edl.select(labels, "request", q)
            match = None
            if e in SU:
                match, = edl.select(prior, "request_id", q)
            check(sha(wave) == draft["pcm_sha256"], "decoded voice")
            align(draft, dict(z, path=s["path"]), label, old.get(q), match)
            voices[q] = wave
        records.append(dict(event=e, request=q, parent=z["parent"], slot=z["slot"], bus=z["bus"],
                            sha256=s["sha256"], nominal=start, projected=int(z["projected"]), samples=length,
                            scope="416_DRAFT" if e in SU else "DEFER",
                            clock_basis="v436" if indexed else "v445_direct_eos",
                            pcm_sha256=sha(wave), allow_playback=False))
    check(len(records) == 13 and [(z["parent"], z["request"]) for z in records if z["bus"] == "BGM"]
          == [("1800", "231")], "BGM ledger")
    pages, chapters, offset, timeline = [], [], 0, []
    for e, q, se in zip(SU, ("7267", "7268"), ("1795", "1796"), strict=True):
        local = edl.select(records, "event", e)
        check(len(local) == 2 and {z["request"] for z in local} == {q, se}, "missing line or SE")
        length = int(marks[e]["projected"])
        for x in local:
            a = offset*SPF+x["nominal"]
            track.append(dict(event=e, request=x["request"], bus=x["bus"], first=a, end=a+x["samples"],
                              slot=x["slot"], sha256=x["sha256"], pcm=x["pcm_sha256"], plays=1))
        a, b = selected[e][:2]
        check(a["first"] == "0" and a["end"] == b["first"] == "90" and b["end"] == "120"
              and (max(x["nominal"]+x["samples"] for x in local)+SPF-1)//SPF == length, "chapter span")
        for z in selected[e]:
            k = z["identity"]
            check(z["raw_sha256"] == inputs[k]["sha256"], "plane mismatch")
            timeline.append(dict(event=e, identity=k, raw_sha256=z["raw_sha256"], first=offset+int(z["first"]),
                                 end=offset+int(z["end"]), local_first=0, local_end=z["local_end"],
                                 replay=z["replay"], retrigger_audio=False))
        pages.extend(trial(utterances[q], voices[q], offset+6))
        chapters.append(dict(event=e, first=offset, end=offset+length, request=q,
                             parent=120, extension=length-120, source_frames=120, actual_exit_known=False))
        offset += length
    check(offset == 622 and len(timeline) == 17 and sum(z["bus"] == "VOICE" for z in track) == 2
          and all(t["end"] <= offset*SPF for t in track), "edit drift")
    limits = [(p["first"], p["end"]) for p in pages]
    check(limits == [(6, 73), (73, 163), (270, 335), (335, 494)], "timebase")
    style, fonts = caption.sides.pg.resources(root, pins)
    docs = {}
    for lang in caption.LANG:
        subs = [dict(start_ms=caption.sides.ms(p["first"]), end_ms=caption.sides.ms(p["end"]), text=p[lang])
                for p in pages]
        with TemporaryDirectory() as tmp:
            docs[f"ac4907_416_EDL_ONLY__{lang}.srt"] = caption.sides.test_srt(
                Path(tmp), subs, limits, offset, style, fonts)
    result = dict(selectors=len(paths), partitions=dict(Counter(z["native_scope"] for z in paths)),
                  motion_sources=4, original=240, extended=offset-240, frames=offset, samples=offset*SPF,
                  distinct_sounds=len({z["sha256"] for z in track}), pages=len(pages), checked_frames=offset*2,
                  result_rows=sum(z["has_voice_stop"] for z in paths), bgm_excluded=[231],
                  media_changed=False, human_approved=False, upload=False, render_allowed=False,
                  scope="416 audition plan only. No timing assumption on entry to SU2 or the 512 result. "
                        "Full echo retained in source intervals. 7269 listening draft is excluded from the sidecars.")
    out = fam.stages.policy.outputs(result, pins, SELECTORS=paths, CHAPTERS=chapters, SPANS=timeline,
                                    COMMANDS=records, TRACK=track, PAGES=pages)
    del out["SHA256SUMS.txt"]
    out.update(docs)
    out["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(out.items())).encode()
    return out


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
