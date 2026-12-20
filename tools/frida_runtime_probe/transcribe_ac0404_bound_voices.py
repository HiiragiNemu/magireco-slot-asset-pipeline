"""Cross-check ac0404 request labels and the two-page 3046 voice offline. Never assign cue times from ASR."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from . import transcribe_ac0931_bound_voices as prior

check, digest = prior.check, prior.file_sha256
OUT = "ac0404_voice_check_v469_20261216"
EDIT = "ac0404_edit_contract_v468_20261216"
V468 = "A9B4462131E8A25C2DC7E3BA6B552FD15C3C68D9F55B0AA8DAFBEBFFB893FC77"
REQUESTS = {"3947": "fer", "3447": "tur", "3946": "fer", "3446": "tur", "3055": "yac", "3056": "yac"}
EXTRA = "3046"


def table(root, filename, sums):
    path = root/filename
    expected, = [line[:64] for line in sums if line[66:] == filename]
    check(digest(path) == expected, "different edit table")
    return list(csv.DictReader(StringIO(path.read_text(encoding="utf-8-sig"), newline="")))


def select(cues, tracks, decoded):
    chosen = [z for z in cues if z["source"] == "REQUEST_LABEL_DRAFT" or z["request"] == EXTRA]
    drafts = [z for z in chosen if z["source"] == "REQUEST_LABEL_DRAFT"]
    check(len(drafts) == 6 and {z["request"]: z["speaker"] for z in drafts} == REQUESTS, "draft identity")
    parts = [z for z in chosen if z["request"] == EXTRA]
    check([z["starts_voice"] for z in parts] == ["True", "False"] and
          parts[0]["edit_end"] == parts[1]["edit_first"], "continuation")
    sources = {}
    for q in [*REQUESTS, EXTRA]:
        cue, = [z for z in chosen if z["request"] == q and z["starts_voice"] == "True"]
        voice, = [z for z in tracks if z["request"] == q]
        ref, = [z for z in decoded if z["request"] == q]
        check(voice["bus"] == "VOICE" and voice["event"] == cue["event"] and
              int(voice["start"]) == int(cue["edit_first"])*1600 and voice["pcm_sha256"] == ref["pcm_sha256"] and
              int(voice["end"])-int(voice["start"]) == int(ref["decoded_samples"]) == int(ref["ogg_samples"]),
              "track changed")
        sources[q] = dict(event=cue["event"], path=ref["file"], sha256=voice["file_sha256"],
                          samples=int(ref["ogg_samples"]), host=cue["host"])
    check(len({z["sha256"] for z in sources.values()}) == 7, "duplicate recording")
    return sources


def inputs(root):
    folder = root/EDIT
    manifest = folder/"SHA256SUMS.txt"
    check(digest(manifest) == V468, "v468 drift")
    sums = manifest.read_text("ascii").splitlines()
    sources = select(*(table(folder, f, sums) for f in ("CUES.csv", "TRACKS.csv", "DECODE.csv")))
    for z in sources.values():
        check(digest(Path(z["path"])) == z["sha256"], "recording changed")
    path = root/"ac0101_asr_v271_20261212/VOICE_ASR.json"
    check(digest(path) == prior.V271, "model registry drift")
    models = {}
    for name, row in json.loads(path.read_bytes())["models"].items():
        model = Path(row["model_dir"])
        for f, h in row["files_sha256"].items():
            check(digest(model/f) == h, "model drift")
        models[name] = dict(folder=str(model), files=row["files_sha256"])
    check(set(models) == {"large-v3", "large-v3-turbo"}, "model coverage")
    return dict(edit=V468, models=models, sources=sources, params=prior.PARAMS, registry=prior.V271)


def validate(result, data):
    check(result["inputs"] == data and result["render_allowed"] is result["human_approved"] is
          result["upload"] is result["set_game_clock"] is False, "scope drift")
    check(set(result["words"]) == set(data["models"]), "model coverage")
    for group in result["words"].values():
        check(set(group) == set(data["sources"]), "request coverage")
        for q, words in group.items():
            # Very short shouts can return no words or boundaries past EOS; keep the observation, never pad audio.
            check(all(w["word"].strip() and 0 <= w["probability"] <= 1 and
                      0 <= w["start"] <= w["end"] for w in words), "bad recognition")
            check(all(a["start"] <= b["start"] for a, b in zip(words, words[1:])), "bad word order")
            check(result["end_status"][q] == compare_end(q, result["words"], data), "end status drift")


def compare_end(q, groups, data):
    length = data["sources"][q]["samples"]
    return {name: ("NO_WORDS" if not group[q] else
                   "EXCEEDS_EOS" if max(w["end"] for w in group[q])*48000 > length else "WITHIN_SOURCE")
            for name, group in groups.items()}


def listen(data):
    import ctranslate2
    import faster_whisper
    result = dict(inputs=data, words={}, render_allowed=False, human_approved=False, set_game_clock=False,
                  upload=False, scope="Unprompted, isolated recordings. Not a game script or approved captions.",
                  python=sys.version, faster_whisper=faster_whisper.__version__, ctranslate2=ctranslate2.__version__,
                  device="cpu", compute_type="int8")
    for name, spec in data["models"].items():
        model = faster_whisper.WhisperModel(spec["folder"], device="cpu", compute_type="int8", local_files_only=True)
        words = result["words"][name] = {}
        for q, z in data["sources"].items():
            words[q] = prior.recognize(model, z["path"])
            print(name, q, "".join(w["word"] for w in words[q]), flush=True)
        del model
    result["end_status"] = {q: compare_end(q, result["words"], data) for q in data["sources"]}
    validate(result, data)
    return result


def publish(data, folder, mode):
    if mode == "preflight":
        print(mode, list(data["sources"]), list(data["models"]))
        return
    if mode == "save" and not folder.exists():
        doc = listen(data)
        with TemporaryDirectory(dir=folder.parent, prefix="ac0404_text_") as d:
            stage = Path(d)/OUT
            stage.mkdir()
            path = stage/"DRAFT.json"
            path.write_bytes((json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n").encode())
            check(json.loads(path.read_bytes()) == doc, "readback")
            (stage/"SHA256SUMS.txt").write_bytes(f"{digest(path)}  DRAFT.json\n".encode())
            stage.rename(folder)
    path, sums = folder/"DRAFT.json", folder/"SHA256SUMS.txt"
    check(set(folder.iterdir()) == {path, sums}, "extra entry")
    validate(json.loads(path.read_bytes()), data)
    check(sums.read_bytes() == f"{digest(path)}  DRAFT.json\n".encode(), "listening pass drift")
    print(mode, digest(sums), "DRAFT", digest(path))


def run(root, mode):
    publish(inputs(root), root/OUT, mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
