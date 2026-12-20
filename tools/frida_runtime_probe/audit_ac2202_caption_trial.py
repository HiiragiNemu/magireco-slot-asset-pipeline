"""Hash-bound audition drafts on the ac2202 editorial grid. Does not publish video or grant approval."""
import argparse
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac2202_native416_decisions as edl
from . import audit_native416_review_voice_sidecars as sides
from .audit_final_media_history import check, sha

geo, fam = edl.geo, edl.fam
OUT = "ac2202_caption_trial_v602_20261216"
V601 = "3D3EEC756B7E3E3155828A3D60DB6A1BDC00A5EEA8BD904641B18F8FC762F500"
V472 = ("native416_caption_origins_v472_20261216",
        "B7B93472FC2976EAB16F4B5BBF6F35D021CA4B99AF8D1ED69BC88C70FA27DA68")
WORDS = "D191AB8CE1E39F9522E53FD7253D56D8BE8A5F2E35FB32CB3EBA041DEC520E56"
HISTORICAL = "B9AF00644CE553AFB77336D65FFD524F3E16D586B7AB457E81916C49844C97CC"
ASR = "12CCCF5E4CFF6A43E32AF878E9D1C51C17D6EC77A7CE542E590E13FEF57F6591"
LANG = ("ja", "zh")


def energies(signal):
    check(signal.ndim == 2 and signal.shape[1] == 2 and np.isfinite(signal).all(), "bad voice")
    # Full frames; check that a partial last frame does not contain a strong late syllable.
    v = np.max(abs(signal), axis=1).astype(np.float64)
    v = np.pad(v, (0, -len(v) % edl.SPF))
    db = 10*np.log10(1e-14+np.mean(v.reshape(-1, edl.SPF)**2, axis=1))
    strong = np.flatnonzero(db >= -21)
    check(strong.size and strong[0] <= 1, "late or missing voice")
    bursts = np.split(strong, np.flatnonzero(np.diff(strong) > 11)+1)
    return int(np.flatnonzero(db >= -42)[-1])+1, [int(z[0]) for z in bursts if len(z) > 1]


def verify_draft(draft, voice, label, old, match):
    req = draft["request"]
    check(req == voice["request"] == label["request"] == match["request_id"] and
          draft["sha256"] == voice["sha256"] and draft["pcm"] == voice["pcm"] and
          draft["host_sha256"] == voice["host_sha256"] == label["sha256"] and
          draft["event"] == voice["event"] == match["events"] and label["families"] == edl.FAMILY
          and label["origin"] == "LABEL_ONLY" and not label["text"] and label["glyphs"] == "0",
          "wrong dialogue, host or status")
    text = label["label"]
    check("_kuroe_" in text and text == match["code_name"] and
          text.endswith("_"+old["prefix"]+"-") and old["prefix"] == match["label_prefix"] and
          old["prefix_matches"] and old["text"].startswith(old["prefix"]) and
          draft["ja"].rstrip("。") == old["text"] == match["asr_text"], "unknown speaker or wording")
    # The obsolete drive letter is metadata, not a file source or hash authority.
    check(PureWindowsPath(old["ogg_path"]).name == PureWindowsPath(match["ogg_path"]).name ==
          Path(voice["path"]).name and
          abs(int(match["duration_ms"])*48-int(voice["samples"])) <= 48, "old label linkage")
    for lang in LANG:
        check("".join(p[lang] for p in draft["pages"]) == draft[lang] and
              all(p[lang].strip() and not any(c in p[lang] for c in "{}<>\\\r\n")
                  for p in draft["pages"]), "missing or unsafe text")


def cue_grid(row, voice, chapter, wave):
    stop, strong = energies(wave)
    base, rest = divmod(int(voice["global_start"]), edl.SPF)
    check(not rest and len(wave) == int(voice["samples"]) and voice["role"] == "VOICE"
          and int(chapter["first"])*edl.SPF+int(voice["start"]) == int(voice["global_start"])
          and int(voice["global_end"]) == base*edl.SPF+len(wave) <= int(chapter["end_sample"])
          and voice["request"] == chapter["voice"] == row["request"] and
          voice["event"] == chapter["event"] == row["event"], "off parent grid")
    pages, cursor = [], 0
    for i, p in enumerate(row["pages"]):
        a, b = p["first"], p["end"]
        check(a == cursor and (not i or a in strong) and a+30 <= b <= stop, "unstable page break")
        pages.append(dict(event=row["event"], request=row["request"], page=i+1,
                          first=base+a, end=base+b, start_ms=sides.ms(base+a), end_ms=sides.ms(base+b),
                          source_first=a, source_end=b, audio_end=int(voice["global_end"]),
                          ja=("黒江：" if not i else "")+p["ja"], zh=("黑江：" if not i else "")+p["zh"],
                          strong_onsets="|".join(map(str, strong)), audio_sha256=voice["sha256"],
                          human_approved=False, native_glyph=False))
        cursor = b
    check(cursor == stop, "late voice or changed end")
    return pages


def build(root):
    pins = {}
    chapters, audio, summary = geo.readback(root, pins, edl.OUT, V601,
                                            ["DECISIONS.csv", "AUDIO.csv", "SUMMARY.json"])
    voices = geo.keyed([z for z in audio if z["role"] == "VOICE"], "request")
    labels, = geo.readback(root, pins, *V472, ["PAGES.csv"])
    source = Path(__file__).parent/"translations/ac2202_native416_listening_v602.json"
    text = geo.pinned(pins, source, WORDS)
    check(text["speaker_code"] == "kuroe" and text["ja_name"] == "黒江" and text["zh_name"] == "黑江"
          and text["status"] == "DRAFT_HUMAN_PLAYBACK_REQUIRED", "unbound name or approval")
    history = root/"voice_asr_v1"
    old = geo.pinned(pins, history/"voice_subtitle_overrides.json", HISTORICAL)["accepted"]
    review = geo.pinned(pins, history/"truncated_voice_asr_audit.csv", ASR)
    pages = []
    for chapter, row in zip(chapters, text["cues"], strict=True):
        key = chapter["voice"]
        label, = edl.select(labels, "request", key)
        candidate, = edl.select(review, "request_id", key)
        voice = voices[key]
        verify_draft(row, voice, label, old[key], candidate)
        wave = edl.buffers.source(pins, dict(path=voice["path"], sha256=voice["sha256"], eos=voice["samples"]))
        check(sha(wave) == voice["pcm"], "different PCM")
        pages.extend(cue_grid(row, voice, chapter, wave))
    limits = [(p["first"], p["end"]) for p in pages]
    check(limits == [(30, 104), (104, 187), (366, 492), (699, 889)] and len(voices) == 3,
          "invalid language pairs")
    style, fonts = sides.pg.resources(root, pins)
    docs, files = {}, []
    for lang in LANG:
        cues = [dict(start_ms=p["start_ms"], end_ms=p["end_ms"], text=p[lang]) for p in pages]
        name = f"ac2202_416_EDL_ONLY__{lang}.srt"
        with TemporaryDirectory() as tmp:
            docs[name] = sides.test_srt(Path(tmp), cues, limits, summary["frames"], style, fonts)
        files.append(dict(language=lang, file=name, sha256=sha(docs[name]), pages=len(limits),
                          checked_frames=summary["frames"], srt_only=True, human_approved=False))
    result = dict(voices=3, pairs=len(pages), languages=list(LANG), checked_frames=summary["frames"]*2,
                  excluded_result=edl.RESULT, native_glyphs=0, human_approved=False, render_allowed=False,
                  upload=False, media_changed=False,
                  scope="Editorial trial, original label prefixes, historical ASR and listening. "
                        "Full voice retained; page ends cover foreground, not the entire echo. "
                        "Use on the v601 EDL only. No rendered audience product.")
    out = fam.stages.policy.outputs(result, pins, PAGES=pages, SUBTITLES=files)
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
