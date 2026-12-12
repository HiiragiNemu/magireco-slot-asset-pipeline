"""Offline, unconstrained Japanese listening pass. ASR is never timing or approval."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile

V262 = "ABAA8220A344F9D7A41758A05A672A96FE67D01E90162C5A08A2710DAA75A3FB"
SNAPSHOTS = {
    "large-v3-turbo": ("mobiuslabsgmbh", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"),
    "large-v3": ("Systran", "edaa852ec7e145841d8ffdb056a99866b5f0a478"),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def collect(source):
    if digest(source) != V262:
        raise ValueError("unexpected source evidence")
    cues = json.loads(source.read_text(encoding="utf-8-sig"))["no_bgm_cue_candidates"]
    records = {}
    for c in cues:
        if c["bus"] != "VOICE":
            continue
        key = str(c["request"])
        record = {k: c[k] for k in ("host", "sound_id", "ogg", "sha256", "duration_samples")}
        if records.setdefault(key, record) != record:
            raise ValueError("ambiguous request identity")
    if len(records) != 17 or len({s["sha256"] for s in records.values()}) != len(records):
        raise ValueError("voice set mismatch")
    for value in records.values():
        if digest(Path(value["ogg"])) != value["sha256"]:
            raise ValueError("OGG drift")
    return records


def run(root, name, data):
    import faster_whisper
    import ctranslate2

    org, sha = SNAPSHOTS[name]
    model_root = root / f"models--{org}--faster-whisper-{name}" / "snapshots" / sha
    inputs = {n: digest(model_root / n) for n in
              ("model.bin", "config.json", "tokenizer.json", "vocabulary.json", "preprocessor_config.json")}
    model = faster_whisper.WhisperModel(str(model_root), device="cpu", compute_type="int8",
                                        local_files_only=True)
    params = dict(language="ja", beam_size=5, temperature=0.0, condition_on_previous_text=False,
                  vad_filter=False, without_timestamps=True, max_new_tokens=48)
    results = {}
    for key, entry in data.items():
        segments, _ = model.transcribe(entry["ogg"], **params)
        rows = [dict(text=s.text.strip(), avg_logprob=s.avg_logprob,
                     no_speech_prob=s.no_speech_prob) for s in segments]
        results[key] = dict(text="".join(s["text"] for s in rows), segments=rows)
        print(name, key, results[key]["text"], flush=True)
    return dict(model_dir=str(model_root), files_sha256=inputs, parameters=params,
                faster_whisper=faster_whisper.__version__, ctranslate2=ctranslate2.__version__,
                device="cpu", compute_type="int8", results=results)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--models", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    data = collect(args.source)
    result = dict(schema="ac0101_unprompted_asr_v1", source=str(args.source), source_sha256=V262,
                  status="CANDIDATES_ONLY", production_allowed=False, voices=data,
                  models={name: run(args.models, name, data) for name in SNAPSHOTS})
    with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".ac0101-voice-") as tmp:
        path = Path(tmp) / "VOICE_ASR.json"
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")
        if json.loads(path.read_text(encoding="utf-8")) != result:
            raise ValueError("ASR record reopen failed")
        (path.parent / "SHA256SUMS.txt").write_text(f"{digest(path)}  {path.name}\n", encoding="ascii")
        path.parent.rename(args.out)
    print("CANDIDATES_ONLY", len(data), digest(args.out / "VOICE_ASR.json"))


if __name__ == "__main__":
    main()
