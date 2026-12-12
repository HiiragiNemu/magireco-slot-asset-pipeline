"""Two local Japanese listening passes on the eight exact ac4911 voice sources."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile

from .transcribe_ac0101_bound_voices import digest, run, SNAPSHOTS

CLOSURE = "50586743862CD1BE05D306269A705CA3BF32039EB5A80906C655885C6D316C71"
EXPECTED = {2439, 8209, *range(2760, 2766)}


def collect(data):
    voices = {}
    for cue in data["cues"]:
        if cue["bus"] != "VOICE":
            continue
        key = str(cue["request"])
        src = data["sources"][key]
        if (src["sound_id"], src["samples"]) != (cue["sound_id"], cue["samples"]):
            raise ValueError(f"cue/source mismatch: {key}")
        voices[key] = dict(ogg=src["path"], sha256=src["sha256"], sound_id=src["sound_id"])
    if set(map(int, voices)) != EXPECTED or len({v["sha256"] for v in voices.values()}) != len(EXPECTED):
        raise ValueError("voice set mismatch")
    for entry in voices.values():
        if digest(Path(entry["ogg"])) != entry["sha256"]:
            raise ValueError("voice changed")
    return voices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source = args.root/"native416_ac4911_closure_v300_20261212/CLOSURE.json"
    if args.out.exists() or digest(source) != CLOSURE:
        raise ValueError("existing report or different source evidence")
    voices = collect(json.loads(source.read_text(encoding="utf-8-sig")))
    models = {n: run(args.root.parent/"magireco_asr_models", n, voices) for n in SNAPSHOTS}
    if any(v["results"].keys() != voices.keys() for v in models.values()):
        raise ValueError("incomplete ASR")
    report = dict(schema="ac4911_offline_voice_crosscheck_v1", source=str(source), source_sha256=CLOSURE,
                  status="NOT_GAME_TEXT_NO_AUTOMATIC_APPROVAL", render_permission=False,
                  voices=voices, models=models)
    with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".ac4911-asr-") as temp:
        path = Path(temp)/"ASR.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        if json.loads(path.read_text(encoding="utf-8")) != report:
            raise ValueError("report drift")
        sha = digest(path)
        (path.parent/"SHA256SUMS.txt").write_text(f"{sha}  ASR.json\n", encoding="ascii")
        path.parent.rename(args.out)
    print("ASR", len(voices), sha)


if __name__ == "__main__":
    main()
