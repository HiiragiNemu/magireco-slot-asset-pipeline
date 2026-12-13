"""Unprompted word-boundary evidence for two missing Uwasa tracks. No automatic approvals."""
import argparse
import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .transcribe_ac0101_bound_voices import digest as file_sha256

OUT = "native416_ac0931_listening_v412_20261213"
OLD = "native416_alias_tail_scope_v323_20261213"
V323 = "84CE65FDB6BC874E84BB0165940CD7921CECE2FD156657B271B83C2A7C71D383"
V271 = "56707158B270ACC8C1AB256F4CDCCDD0BB5DD7C6A80FAF0E38E547BBDB40A723"
EXPECTED = {"8354": "ac0931_004", "8358": "ac0931_001"}
PARAMS = dict(language="ja", beam_size=5, temperature=0., condition_on_previous_text=False,
              vad_filter=False, word_timestamps=True)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def selected(rows):
    wanted = [x for x in rows if x["request"] in EXPECTED]
    check(len(wanted) == 2 and {x["request"]: x["event"] for x in wanted} == EXPECTED and
          all(x["bus"] == "VOICE" and x["frame"] == "1" for x in wanted), "voice identity")
    return {x["request"]: x for x in wanted}


def inputs(root):
    manifest = root/OLD/"SHA256SUMS.txt"
    check(file_sha256(manifest) == V323, "v323 changed")
    table = root/OLD/"AUDIO.csv"
    digest, = [s[:64] for s in manifest.read_text("ascii").splitlines() if s[66:] == table.name]
    check(file_sha256(table) == digest, "different audio catalog")
    with table.open(encoding="utf-8-sig", newline="") as fp:
        sources = selected(csv.DictReader(fp))
    for row in sources.values():
        check(file_sha256(Path(row["path"])) == row["sha256"], "different recording")
    ref = root/"ac0101_asr_v271_20261212/VOICE_ASR.json"
    check(file_sha256(ref) == V271, "model authority")
    models = {}
    for name, row in json.loads(ref.read_bytes())["models"].items():
        folder = Path(row["model_dir"])
        for filename, h in row["files_sha256"].items():
            check(file_sha256(folder/filename) == h, "different ASR model")
        models[name] = dict(folder=str(folder), inputs=row["files_sha256"])
    check(set(models) == {"large-v3", "large-v3-turbo"}, "model set")
    return dict(sources=sources, models=models, params=PARAMS, reference=V271, table=digest, prior=V323)


def recognize(model, path):
    segments, _ = model.transcribe(path, **PARAMS)
    result = []
    for s in segments:
        result.extend(dict(start=round(w.start, 3), end=round(w.end, 3),
                           probability=round(w.probability, 6), word=w.word) for w in s.words)
    return result


def validate(doc, data):
    check(doc["inputs"] == data and doc["status"] == "LISTENING_DRAFT" and doc["approved"] is False
          and doc["set_game_clock"] is False and set(doc["words"]) == set(data["models"]), "draft scope")
    for mapping in doc["words"].values():
        check(set(mapping) == set(EXPECTED), "incomplete pass")
        for req, words in mapping.items():
            check(words and all(0 <= w["start"] <= w["end"] <= int(data["sources"][req]["samples"])/48000
                                and 0 <= w["probability"] <= 1 for w in words) and
                  all(a["start"] <= b["start"] for a, b in zip(words, words[1:])), "draft word span")


def run(root, mode):
    data = inputs(root)
    dest = root/OUT
    if mode == "preflight":
        print("preflight", list(data["sources"]), list(data["models"]))
        return
    if mode == "save" and not dest.exists():
        import faster_whisper
        import ctranslate2
        doc = dict(inputs=data, words={}, approved=False, set_game_clock=False, status="LISTENING_DRAFT",
                   python=sys.version, faster_whisper=faster_whisper.__version__, ctranslate2=ctranslate2.__version__,
                   device="cpu", compute_type="int8")
        for name, spec in data["models"].items():
            model = faster_whisper.WhisperModel(spec["folder"], device="cpu", compute_type="int8",
                                                local_files_only=True)
            doc["words"][name] = {}
            for req, row in data["sources"].items():
                words = recognize(model, row["path"])
                doc["words"][name][req] = words
                print(name, req, len(words), "".join(w["word"] for w in words), flush=True)
            del model
        validate(doc, data)
        with TemporaryDirectory(dir=root, prefix="uwasa_asr_") as td:
            stage = Path(td)/OUT
            stage.mkdir()
            path = stage/"DRAFT.json"
            path.write_bytes((json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n").encode())
            check(json.loads(path.read_bytes()) == doc, "draft readback")
            (stage/"SHA256SUMS.txt").write_bytes(f"{file_sha256(path)}  DRAFT.json\n".encode())
            stage.rename(dest)
    path = dest/"DRAFT.json"
    validate(json.loads(path.read_bytes()), data)
    check((dest/"SHA256SUMS.txt").read_bytes() == f"{file_sha256(path)}  DRAFT.json\n".encode(), "draft drift")
    print("DRAFT", file_sha256(path), "sums", file_sha256(dest/"SHA256SUMS.txt"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
