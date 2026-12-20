"""Bind ac5102 listening drafts to exact recordings, not empty text templates.

No origin, end point, approval or translation transfers to another scene.
This audit never generates or edits media.
"""
import argparse
from collections import Counter
from pathlib import Path
import re

from . import audit_ac5102_fifo_coverage as coverage
from . import audit_ac5102_unplaced_sources as gaps
from . import audit_native416_caption_origins as origins
from .audit_final_media_history import check, sha

geo, fam, audio = coverage.geo, coverage.fam, gaps.audio
OUT = "ac5102_listening_ledger_v515_20261216"
V456 = "60AFD19237C730A9DB786351D36B190106B663DF429A6628C73904DDFF325867"
V472 = "B7B93472FC2976EAB16F4B5BBF6F35D021CA4B99AF8D1ED69BC88C70FA27DA68"
DRAFT = Path(__file__).with_name("translations")/"ac5102_listening_review_v515.json"
TEXT = "57DE097EC9CF39A4100EB69E5149354CD8FBCA3A96203EA15957497AFCC22EF3"
STATUS = "DRAFT_HUMAN_PLAYBACK_REQUIRED"
SLOTS = {"8": "BODY", "29": "BUTTON", "30": "AIM"}
LOST = "4346"


def lines(document, sources):
    check(document["schema"] == "ac5102-listening-v1" and document["family"] == "ac5102" and
          document["status"] == STATUS, "wrong family or review state")
    index = geo.keyed(document["lines"], "request")
    check(set(index) == set(sources) and set(document["review"]) <= set(index), "incomplete draft")
    for q, x in index.items():
        ref = sources[q]
        check(set(x) == {"request", "sound_id", "sha256", "speaker", "ja", "zh"} and
              x["sound_id"] == ref["sound_id"] and x["sha256"] == ref["sha256"], "recording mismatch")
        for lang in ("ja", "zh"):
            value = x[lang]
            check(value and value.strip() == value and value.isprintable() and gaps.BLANK not in value and
                  not any(c in value for c in "{}\\") and re.search(r"[ぁ-ヿ一-鿿]", value), "bad draft text")
    return index


def speaker(z, host, button):
    slot, parts = z["slot"], z["label"].split("_")
    check(parts[0] == z["sound_id"], "resource mismatch")
    if slot == "30":
        check(not host and not button and z["origin"] == "event" and len(parts) == 4 and
              parts[-1] == "狙えボイス", "unbound aim")
        return parts[2]
    check(host and z["origin"] == "primary", "missing parent")
    if slot == "29":
        check(button is not None, "missing button binding")
        who = button["speaker_code"]
        check(host == "cap5102_"+who+"_"+button["button"] and button["voice_request"] == z["request"] and
              button["voice_sha256"] == z["sha256"] and
              (parts[1:3] == ["sys", who] if len(parts) > 1 else button["button"] == "oshite_001"),
              "wrong button voice")
        return who
    check(slot == "8" and not button and len(parts) >= 3, "unexpected dialogue")
    who = parts[1]
    short = {"sana": "san", "mami": "mam"}.get(who, who)
    check(re.fullmatch("cap5102_magiatc_"+re.escape(short)+r"_\d{3}", host), "local character mismatch")
    return who


def bind(z, ref, label, page, cap, button):
    check(z["family"] == "ac5102" and z["bus"] == ref["bus"] == "VOICE" and
          z["render_allowed"] == "False" and all(z[k] == ref[k] for k in
          ("origin", "request", "sound_id", "samples", "sha256")), "site drift")
    check(label["speaker"] == speaker(ref, z["host"], button), "speaker conflict")
    first = int(z["start_sample"])
    end = int(z["end_sample"])
    check(end-first == int(ref["samples"]) and first >= 0, "source span changed")
    if cap is not None:
        check(page["origin"] == "LABEL_ONLY" and not page["text"] and page["catalog"] == gaps.BLANK and
              page["label"] == ref["label"] and cap["status"] == "BOUND_REQUEST_NOT_TRANSCRIPT" and
              cap["request"] == page["request"] == z["request"] and cap["ogg_sha256"] == z["sha256"] and
              cap["host_sha256"] == page["sha256"] == z["host_sha256"] and
              all(z[k] == cap[k] for k in ("event", "host", "sound_id", "key_offset", "address")) and
              z["clock"] == "parent_frame" and cap["frame"] == z["parent_frame"] and
              first == int(cap["frame"])*1600 and (not button or button["frame"] == cap["frame"]),
              "parent or callback mismatch")
    else:
        check(not page and ref["slot"] == "30" and z["clock"] == "event_ms" and first == 0 and
              z["parent_request"] == z["request"], "foreign event cue")
    return dict(event=z["event"], request=z["request"], role=SLOTS[ref["slot"]], slot=ref["slot"],
                resource=z["sound_id"], speaker=label["speaker"], host=z["host"], address=z["address"],
                key_offset=z["key_offset"], host_sha256=z["host_sha256"], source_sha256=z["sha256"],
                first=first, eos=end, parent=int(z["parent_frames"])*1600,
                template_end_exclusive=int(cap["end_exclusive"]) if cap else None,
                draft_only=True, official_text=False, subtitle_end=None, render_allowed=False)


def build(root):
    pins = {}
    document = geo.pinned(pins, DRAFT, TEXT)
    sources, = geo.readback(root, pins, audio.OUT, gaps.V455, ["SOURCES.csv"])
    sites, = geo.readback(root, pins, audio.sel.OUT, audio.prompts.V452, ["SOUNDS.csv"])
    buttons, = geo.readback(root, pins, audio.prompts.OUT, audio.V453, ["BUTTONS.csv"])
    captions, lost = geo.readback(root, pins, gaps.OUT, V456, ["CAPTIONS.csv", "UNPLACED_AUDIO.csv"])
    pages, all_sites = geo.readback(root, pins, origins.OUT, V472, ["PAGES.csv", "SITES.csv"])
    page_by_host = geo.keyed([p for p in pages if p["host"].startswith("cap5102_")], "host")
    hs = gaps.index(captions)
    local = gaps.index([x for x in all_sites if x["family"] == "ac5102"])
    check(local.keys() == hs.keys() and set(page_by_host) == {h for _, h in hs}, "host scope")
    for k, s in local.items():
        cap = hs[k]
        check(s["sha256"] == cap["host_sha256"] and s["first"] == cap["frame"] and
              s["request"] == cap["request"] and s["key_offset"] == cap["key_offset"] and
              s["timing_permission"] == s["render_allowed"] == "False", "host identity changed")
    refs = geo.keyed([s for s in sources if s["bus"] == "VOICE"], "request")
    orphan, = lost
    check(orphan["request"] == LOST and LOST not in refs and orphan["status"] == "UNPLACED_DO_NOT_INFER_BY_NUMBER"
          and orphan["sha256"] == gaps.RAW4346, "unplaced entry changed")
    draft = lines(document, {**refs, LOST: orphan})
    button_map = geo.keyed(buttons, "event")
    out = []
    for z in sites:
        if z["bus"] != "VOICE":
            continue
        ref = refs[z["request"]]
        button = button_map.pop(z["event"]) if ref["slot"] == "29" else None
        cap = hs.pop((z["event"], z["host"])) if z["host"] else None
        out.append(bind(z, ref, draft[z["request"]], page_by_host.get(z["host"]), cap, button))
    check(not button_map and list(hs) == [gaps.EMPTY] and not hs[gaps.EMPTY]["request"] and
          hs[gaps.EMPTY]["status"] == "PLACEHOLDER_NO_LOCAL_VOICE", "missing or unexpected binding")
    counts = Counter(z["request"] for z in out)
    check(counts == {q: int(z["sites"]) for q, z in refs.items()}, "lost placements")
    inventory = []
    for q, label in draft.items():
        ref = refs.get(q, orphan)
        path = Path(ref["path"])
        if q == LOST:
            geo.history.link(pins, path, ref["sha256"])
            check(label["speaker"] == ref["label"].split("_")[1] == "sana", "orphan identity drift")
        else:
            samples = coverage.ogg.exact(path, ref["sha256"], int(ref["samples"]))
            check(sha(samples) == ref["pcm_sha256"], "PCM identity changed")
            pins[str(path)] = ref["sha256"]
        inventory.append(dict(**label, sites=counts[q], role=SLOTS[ref["slot"]] if q != LOST else "UNPLACED",
                              label=ref["label"], source=str(path), note=document["review"].get(q, ""),
                              status=STATUS, official_text=False, approved=False, render_allowed=False))
    outside = [z for z in all_sites if z["family"] != "ac5102" and z["host"] in page_by_host]
    check(Counter(z["request"] for z in outside) == {"2439": 57, "2952": 2}, "external host scope")
    roles = Counter(z["role"] for z in out)
    check(roles == {"BODY": 182, "BUTTON": 120, "AIM": 10} and len(refs) == 87 and
          len({x["pcm_sha256"] for x in refs.values()}) == len(refs), "voice coverage changed")
    summary = dict(events=len({z["event"] for z in out}), placements=len(out), roles=roles,
                   recordings=len(refs), drafts=len(draft), orphan=LOST, excluded_host=gaps.EMPTY,
                   external_occurrences_excluded=len(outside), truncated_labels=sum(
                       z["open_suffix"] == "True" for z in page_by_host.values()), speakers=len({
                           x["speaker"] for x in inventory}), render_allowed=False, human_approved=False,
                   upload=False, scope="Listening drafts only. Never transfer text or timing to other families. "
                   "Empty hosts are not subtitles. A recorded voice can outlive a template.")
    return fam.stages.policy.outputs(summary, pins, RECORDINGS=inventory, SITES=out)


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
