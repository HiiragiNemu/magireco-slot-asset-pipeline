"""An isolated internal control of supplied ac4901 streams. No hub, upload or user approval."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac4901_editorial_map as edit
from .audit_final_media_history import check, sha, file_sha256

job, br, geo, history, ass = edit.inv.native, edit.br, edit.geo, edit.history, edit.inv.ass
speech, enc, control = job.speech, job.enc, job.control
N, LANG = edit.N, control.LANG
OUT = "native416_ac4901_editorial_control_v394_20261213"
V393 = "B9215CA2A66E688EF3710357520A3EF039F24831C6BE71415F16BF8A28E8CF52"
RGB = "A88B87B8F76AFCD9773E7757D4BB30BCF4600A9BCD1E51DD8A91E9664DF96123"
SUMS = "6CDD81B1CDF6EA87DC2040DA102273FD4CE2B73B0CFB9812A92FF650CD846B82"


def rewrite(lines, pages, lang):
    dialogue = [x for x in lines if x.startswith("Dialogue: ")]
    header = [x for x in lines if not x.startswith("Dialogue: ")]
    order = [x["original_page"] for x in pages]
    missing = [7, *range(10, 15), *range(27, 33), *range(45, 50)]
    check(len(dialogue) == 56 and sorted(order+missing) == list(range(1, 57)) and
          [x["original_page"] for x in pages if x["event"] == edit.BUTTON] == [50], "page identity")
    def fields(j):
        return dialogue[j-1].split(",", 9)
    check(all(fields(n)[:1]+fields(n)[3:] == fields(50)[:1]+fields(50)[3:] for n in missing),
          "nonmatching isolated caption")
    last = 0
    for x in pages:
        row = fields(x["original_page"])
        check(row[-1] == speech.old._ass_text(x[lang]) and last <= x["start"] < x["end"] <= N,
              "caption order or content")
        for j, label in enumerate(("start", "end"), 1):
            cs = x[label+"_cs"]
            check(speech.cs_for_frame(x[label]) == cs, "wrong tick")
            row[j] = speech.old._ass_time(10*cs)
        header.append(",".join(row))
        last = x["end"]
    return ("\n".join(header)+"\n").encode("utf-8-sig")


def layer_indices(entries):
    own = {x["target"]: x for x in entries if x["direct"]}
    check(len(own) == sum(1 for x in entries if x["direct"]) and
          all(x["target"] in own and own[x["target"]]["unit"] == x["witness"] and
              own[x["target"]]["local"] == x["local"] and own[x["target"]]["stack"] == x["stack"]
              for x in entries), "wrong loop target")
    return sorted(own)


def build(root):
    summary, pins, tables, (scripts, retained, assets, pcm) = edit.build(root, render=True)
    audit = speech.previous.policy.outputs(summary, dict(pins), **tables)
    path = root/edit.OUT
    history.link(pins, path/"SHA256SUMS.txt", V393)
    check(sha(audit["SHA256SUMS.txt"]) == V393 and all((path/k).read_bytes() == v for k, v in audit.items()),
          "different edit grid")
    cuts = tables["CHAPTERS"]
    br.clock.grid(cuts, N)
    film = np.empty((N, 232, 416, 3), dtype=np.uint8)
    pictures = []
    for row in cuts:
        u, a, b = row["unit"], row["start_frame"], row["end_frame_exclusive"]
        check(len(retained[u]) == b-a and all(retained[u]), "empty source")
        for t, frame in enumerate(retained[u], a):
            film[t] = job.compose(frame, assets)
        check(sha(pcm[a*edit.SPF:b*edit.SPF]) == row["pcm_sha256"], "changed mix")
        pictures.append(dict(unit=u, first=a, end=b, rgb_sha256=sha(film[a:b]), first_sha=sha(film[a]),
                             last_sha=sha(film[b-1]), stack_sha=edit.bc.fingerprint(retained[u])))
    check(len(cuts) == len({(v["rgb_sha256"], q["pcm_sha256"])
          for q, v in zip(cuts, pictures, strict=True)}), "duplicate whole chapter")
    # Compare every restart to its original opaque source, including aliased occurrences.
    discard = {}
    for row in tables["LOOPS"]:
        k, j, t = row["source"], row["ordinal"], row["target"]
        img, alpha = assets[k]
        check(alpha[j].min() == 255 and np.array_equal(img[j], film[t]), "changed loop frame")
        if row["direct"] and j:
            discard[t] = img[j-1]
    check(len(layer_indices(tables["LOOPS"])) == 1988 and len(discard) > 0, "loop coverage changed")
    subs = {path.name: rewrite(path.read_text(encoding="utf-8-sig").splitlines(), tables["CAPTIONS"], lang)
            for lang, path in scripts.items()}
    summary = dict(summary, status="INTERNAL_ONLY_ISOLATED_NO_BGM", groups=1, editions=3, rgb_sha256=sha(film),
                   compared_noninitial_ticks=len(discard), native_session_verified=False, publishable=False)
    summary.pop("media_changes")
    detail = {k:v for k, v in tables.items() if k != "WITNESSES"}
    return summary, pins, dict(detail, PICTURES=pictures), subs, film, pcm, discard


def as_y(rgb):
    x = rgb.astype(np.float32)
    return x[..., 0]*.299+x[..., 1]*.587+x[..., 2]*.114


def compare(y, film, anchors, historic):
    check(len(anchors) and len(historic) and set(historic) <= set(anchors), "unbound loop")
    errors, gaps, margins = [], [], []
    for t in anchors:
        target = as_y(film[t])
        err = float(np.abs(target-y[t]).mean())
        errors.append(err)
        if t in historic:
            old = as_y(historic[t])
            gap = float(np.abs(target-old).mean())
            if gap >= 2:
                gaps.append(gap)
                margins.append(float(np.abs(y[t]-old).mean())-err)
    check(max(errors) < 6 and margins and min(margins) > 0, "wrong loop decode or phase")
    return dict(frames=len(errors), worst_error=round(max(errors), 6), high_delta=len(gaps),
                min_margin=round(min(margins), 6))


def path_at(folder, lang):
    return folder/f"INTERNAL_ONLY_ac4901_editorial__{lang}.mp4"


def playback(folder, data, create):
    summary, pins, tables, scripts, film, pcm, discard = data
    if create:
        history.save(folder, scripts)
    check(all((folder/name).read_bytes() == blob for name, blob in scripts.items()), "script changed")
    filters = {lang: ass.STABLE.format(name=f"ac4901_exhaustive_{lang}.ass") for lang in LANG[1:]}
    pages = tables["CAPTIONS"]
    windows = [dict(observed_start=x["start"], observed_end=x["end"]) for x in pages]
    times = [dict(start_ms=q["start_cs"]*10, end_ms=q["end_cs"]*10) for q in pages]
    if create:
        enc.encode(folder, film, pcm, filters, path_for=path_at)
    none = path_at(folder, "none")
    ref = enc.grid.pix.bottom(none, N)
    checks, files = {}, {}
    anchors = layer_indices(tables["LOOPS"])
    check(all(not any(x["start"] <= t < x["end"] for x in pages) for t in anchors), "caption in loop window")
    for lang in LANG:
        path = path_at(folder, lang)
        record = enc.probe(path, N)
        audio = br.clock.audio(path)
        record["peak"] = round(float(np.abs(audio).max()), 8)
        check(record["peak"] < 1, "AAC clipping")
        record["min_chapter_cosine"] = round(br.clock.similarity(pcm, audio, tables["CHAPTERS"]), 8)
        del audio
        y = np.frombuffer(geo.ao.media.decode(path), "u1").reshape(N, 232, 416)
        record["cycles"] = compare(y, film, anchors, discard)
        if lang == "none":
            clean = y
            record["max_luma_mae"] = control.luma_error(film, clean)
            record["dark_spans"] = speech.dark_spans(clean)
            check(not record["dark_spans"], "unexpected black frames")
        else:
            record["seams"] = speech.verify_caption_frames(clean, y, windows)
            record["glyphs"] = enc.grid.burn_check(none, ref, path, filters[lang], times, edit.F, lang)
            check(not record["glyphs"]["weak"] and record["glyphs"]["visible"] == summary["caption_frames"],
                  "unexpected caption signal")
        checks[lang] = record
        files[path.name] = record["sha256"]
        print(lang, record["cycles"], record["min_chapter_cosine"], flush=True)
        del y
    check(len(set(files.values())) == 3 and len({x["aac"] for x in checks.values()}) == 1,
          "ambiguous editions")
    out = speech.previous.policy.outputs(summary, pins, **tables)
    out.update(scripts)
    out["PLAYBACK.json"] = history.json_bytes(checks)
    files.update({k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(files.items())).encode()
    if create:
        history.save(folder, out)
    check(all((folder/k).read_bytes() == v for k, v in out.items()) and
          {p.name for p in folder.iterdir()} == set(files) | {"SHA256SUMS.txt"}, "unexpected output")
    return sha(out["SHA256SUMS.txt"])


def run(root, mode):
    folder = root/OUT
    check(mode in ("preflight", "save", "verify") and (mode != "save" or not folder.exists()), "mode or path")
    if mode == "verify":
        check(folder.resolve(strict=True).parent == root and file_sha256(folder/"SHA256SUMS.txt") == SUMS,
              "unbound directory or changed files")
    data = build(root)
    print(history.json_bytes(data[0]).decode(), flush=True)
    if mode != "preflight":
        check(data[0]["rgb_sha256"] == RGB, "unverified render")
    if mode == "save":
        with TemporaryDirectory(dir=root, prefix="ac4901_internal_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            digest = playback(stage, data, True)
            print("rendered", digest, flush=True)
            check(digest == SUMS and not folder.exists(), "unexpected revision or concurrent output")
            stage.rename(folder)
            print(folder, digest)
    elif mode == "verify":
        digest = playback(folder, data, False)
        check(digest == SUMS, "unrecognized outputs")
        print(folder, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
