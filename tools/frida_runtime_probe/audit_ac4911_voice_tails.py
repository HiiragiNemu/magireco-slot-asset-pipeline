"""Bind untimed ac4911 drafts to voices; measure what a Type3-only edit would cut."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

import numpy as np

from .audit_ac0101_native416_evidence import check, load
from .audit_ac4911_native416_closure import STRENGTH
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json
from .transcribe_ac4911_voice_sources import CLOSURE, EXPECTED

TOOL = Path(__file__).parent
ASR = "50562B7E9F6519C508AF8B33484D18454349EC3DF05A64FC25AA04D4EAD312D8"
TEXT = "7FC3125B942C9F33FBB356AA2650732F9525174DF93995D9536DE9D4A15455CC"
SPEAKERS = "AAF5A6A3826F9412F0DC21974E993135FBA28D4783FA527E9D0FC3FE76F38DE0"


def check_text(draft, voices, registry):
    check(draft["status"] == "DRAFT_HUMAN_PLAYBACK_REQUIRED" and draft["render_permission"] is False,
          "not a review draft")
    lines = {s["request"]: s for s in draft["lines"]}
    check(len(draft["lines"]) == len(EXPECTED) and set(lines) == EXPECTED, "voice scope changed")
    for k, item in lines.items():
        check(set(item) == {"request", "speaker", "ja", "zh"} and item["ja"].strip() and item["zh"].strip(),
              "timing or empty text in untimed draft")
        code = voices[str(k)]["code"].split("_")
        speaker = item["speaker"]
        if k == 2439:
            check(speaker is None and code == ["15100"], "unproved speaker")
        else:
            check(speaker == code[1] and speaker in registry, "speaker drift")
    return lines


def tail_metrics(pcm, start_frame, parent_frames, child_frames):
    """Report source energy, not speech recognition or a prescribed trim length."""
    check(pcm.ndim == 2 and pcm.shape[1] == 2 and np.isfinite(pcm).all(), "invalid source PCM")
    check(type(start_frame) is int and 0 <= start_frame < parent_frames <= child_frames, "missing or bad key")
    cut = (parent_frames - start_frame)*1600
    check(cut < len(pcm), "no tail")
    rest = pcm[cut:].astype(np.float64)
    stride = 2400
    bins = rest[:len(rest)//stride*stride].reshape(-1, stride, 2)
    power = np.mean(bins*bins, axis=(1, 2))
    hits = np.where(power >= 10**(-26/10))[0]
    return dict(cut_within_stem=cut, decoded_samples=len(pcm), discarded_samples=len(rest),
                beyond_child_samples=max(0, len(pcm)-(child_frames-start_frame)*1600),
                full_50ms_bins_over_minus26_dBFS=int(len(hits)),
                last_hot_bin_end_sample=cut+stride*(int(hits[-1])+1) if len(hits) else None,
                discarded_energy_fraction=float(np.sum(rest*rest)/max(1e-14, np.sum(pcm.astype(np.float64)**2))))


def build(root):
    paths = {
        "closure": (root/"native416_ac4911_closure_v300_20261212/CLOSURE.json", CLOSURE),
        "listening": (root/"ac4911_voice_check_v301_20261212/ASR.json", ASR),
        "draft": (TOOL/"translations/ac4911_listening_draft_v302.json", TEXT),
        "registry": (TOOL/"speaker_display_registry_v1.json", SPEAKERS),
    }
    refs = {k: dict(path=str(p.resolve()), sha256=h) for k, (p, h) in paths.items()}
    closure, listening, draft, registry = (load(verified(refs[k])) for k in paths)
    check(listening["source_sha256"] == CLOSURE and not listening["render_permission"]
          and not closure["render_permission"], "wrong input boundary")
    lines = check_text(draft, closure["sources"], registry["speakers"])
    checks, binding = {}, {}
    for k, line in lines.items():
        key = str(k)
        src = closure["sources"][key]
        path = verified(src)
        check(listening["voices"][key] == dict(ogg=str(path), sha256=src["sha256"], sound_id=src["sound_id"]),
              "wrong ASR input")
        pcm = audio(path)
        # EOS granule and decoded buffer are different units of evidence (not interchangeable).
        uses = [q for q in closure["cues"] if q["request"] == k and q["bus"] == "VOICE"]
        check(uses and all(v["sound_id"] == src["sound_id"] for v in uses), "wrong cue/source")
        binding[key] = dict(line=line, source=src, occurrences=uses, decoded_samples=len(pcm),
                            decoded_minus_eos=len(pcm)-src["samples"],
                            asr={m: v["results"][key]["text"] for m, v in listening["models"].items()})
        for v in uses:
            event = v["event"]
            if event not in STRENGTH:
                continue
            sc = closure["scenes"][event]
            check(event not in checks and v["origin"] == "DIRECT" and v["channel"] == 7, "unexpected caller")
            checks[event] = dict(request=k, parent=sc["parent_frames"], child=sc["child_frames"],
                                 **tail_metrics(pcm, v["start_frame"], sc["parent_frames"], sc["child_frames"]))
    check(checks.keys() == STRENGTH.keys() and sum(len(v["occurrences"]) for v in binding.values()) == 12,
          "missing branch or alias")
    return dict(schema="ac4911_stem_review_v1", inputs=refs, bindings=binding, cutoff_diagnostics=checks,
                render_permission=False, owner_approved=False, event_timing_approved=False,
                limit="Source energy is not a voice endpoint. Verify onset, hold, loop, exit and masks before editing. "
                      "Do not offset captions by the difference between decoded length and Ogg EOS.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    for k, q in report["cutoff_diagnostics"].items():
        print(k, q["cut_within_stem"], q["full_50ms_bins_over_minus26_dBFS"], q["beyond_child_samples"])
    if args.out:
        check(not args.out.exists(), "preserve immutable report")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".ac4911-tail-") as temp:
            path = Path(temp)/"TAILS.json"
            write_json(path, report)
            check(load(path) == report, "report drift")
            sha = file_sha256(path)
            (path.parent/"SHA256SUMS.txt").write_text(f"{sha}  TAILS.json\n", encoding="ascii")
            path.parent.rename(args.out)
        print(sha)


if __name__ == "__main__":
    main()
