"""Group 26 internal recut of the supplied movie streams; never updates the review hub."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac4902_editorial_map as edit
from .audit_final_media_history import check, sha, file_sha256

job, br, geo, history, ass = edit.compositor, edit.br, edit.geo, edit.history, edit.ass
speech, enc, control = job.speech, job.enc, job.control
FAMILY, N, LANG = edit.F, 11933, control.LANG
OUT = "native416_ac4902_editorial_control_v387_20261213"
V386 = "6358DABBB5A211B8ED1B196959AE0C01BBCC0FA1C3420FB5D9FBD30834565EDC"
RGB = "90CAD5B6D34E8A4965CBD02EE60093D278C11116B2F0FB830CB76F0EBB46669B"
SUMS = "9D2E74BC43A10CBF19684AB154457709D3D53B4EB9B7D2376D43543129173ABE"


def rewrite(lines, pages, lang):
    dialogue = [x for x in lines if x.startswith("Dialogue: ")]
    header = [x for x in lines if not x.startswith("Dialogue: ")]
    order = [x["original_page"] for x in pages]
    check(len(dialogue) == 40 and sorted(order+[17, 22]) == list(range(1, 41)) and
          [x["original_page"] for x in pages if x["request"] == 8209] == [7],
          "lost or repeated page")
    def fields(j):
        return dialogue[j-1].split(",", 9)
    check(all(fields(n)[:1]+fields(n)[3:] == fields(7)[:1]+fields(7)[3:] for n in (17, 22)),
          "mismatched repeated page")
    last = 0
    for x in pages:
        row = fields(x["original_page"])
        check(row[-1] == speech.old._ass_text(x[lang]) and last <= x["start"] < x["end"] <= N,
              "different text or caption overlap")
        for j, label in enumerate(("start", "end"), 1):
            cs = x[label+"_cs"]
            check(speech.cs_for_frame(x[label]) == cs, "wrong burn tick")
            row[j] = speech.old._ass_time(10*cs)
        header.append(",".join(row))
        last = x["end"]
    return ("\n".join(header)+"\n").encode("utf-8-sig")


def check_cycle(seq, idx, start, period, span):
    check(len(seq) == start+span and all(len(q) == 1 and q[0][:2] == (idx, j % period)
          for j, q in enumerate(seq[start:], period)), "shifted cycle or competing layer")


def build(root):
    summary, pins, tables, (scripts, retained, assets, pcm) = edit.build(root, render=True)
    audit = speech.previous.policy.outputs(summary, dict(pins), **tables)
    path = root/edit.OUT
    history.link(pins, path/"SHA256SUMS.txt", V386)
    check(sha(audit["SHA256SUMS.txt"]) == V386 and all((path/k).read_bytes() == v for k, v in audit.items()),
          "different v386 edit")
    loops, earlier = geo.readback(root, pins, edit.splice.OUT, edit.V385, ["LOOPS.csv", "CHAPTERS.csv"])
    prior = geo.keyed(earlier, "unit")
    cuts = tables["CHAPTERS"]
    br.clock.grid(cuts, N)
    present = geo.keyed(cuts, "unit")
    spans = []
    for q in loops:
        unit, idx, period = q["unit"], int(q["asset"]), int(q["period"])
        start = int(q["first"])-int(prior[unit]["start_frame"])
        n = len(retained[unit])-start
        check(0 < n <= int(q["length"]), "missing loop")
        check_cycle(retained[unit], idx, start, period, n)
        a = present[unit]["start_frame"]+start
        spans.append(dict(unit=unit, source=idx, first=a, end=a+n, restored=n, via_witness=int(q["length"])-n))
    check((sum(x["restored"] for x in spans), sum(x["via_witness"] for x in spans)) == (318, 284),
          "unexplained cycle frames")
    film = np.empty((N, 232, 416, 3), dtype=np.uint8)
    pictures = []
    for row in cuts:
        e, a, b = row["unit"], row["start_frame"], row["end_frame_exclusive"]
        check(len(retained[e]) == b-a and all(retained[e]), "empty local frame")
        for t, frame in enumerate(retained[e], a):
            film[t] = job.compose(frame, assets)
        check(sha(pcm[a*edit.SPF:b*edit.SPF]) == row["pcm_sha256"], "changed PCM")
        pictures.append(dict(unit=e, first=a, end=b, rgb_sha256=sha(film[a:b]), first_sha=sha(film[a]),
                             last_sha=sha(film[b-1]), stack_sha=edit.bc.fingerprint(retained[e])))
    check(len(cuts) == len(set((v["rgb_sha256"], q["pcm_sha256"])
          for q, v in zip(cuts, pictures, strict=True))), "duplicate full chapter")
    subs = {path.name: rewrite(path.read_text(encoding="utf-8-sig").splitlines(), tables["CAPTIONS"], lang)
            for lang, path in scripts.items()}
    summary = dict(summary, status="INTERNAL_EDITORIAL_CONTROL_ONLY", groups=1, editions=3, rgb_sha256=sha(film),
                   loop_frames_direct=318, loop_frames_mapped=284, original_frames=19079,
                   se_zero_tail=52, native_session_verified=False, publishable=False)
    summary.pop("media_changes")
    kept = {k: tables[k] for k in ("CHAPTERS", "CUES", "CAPTIONS", "POSITIONS", "BUTTONS", "SUFFIXES")}
    return summary, pins, dict(kept, PICTURES=pictures, LOOPS=spans), subs, film, pcm


def check_loops(film, y, spans):
    """Compare all loop frames against both the old freeze and the projected cycle."""
    errors, old = [], []
    for q in spans:
        a, b = q["first"], q["end"]
        check(0 < a < b <= len(y) and b-a == q["restored"], "unknown loop interval")
        for i in range(a, b, 32):
            j = min(i+32, b)
            rgb = film[i:j].astype(np.float32)
            target = rgb[..., 0]*.299+rgb[..., 1]*.587+rgb[..., 2]*.114
            errors.extend(np.abs(target-y[i:j]).mean((1, 2)).tolist())
            old.extend(np.abs(y[a-1].astype(np.int16)-y[i:j]).mean((1, 2)).tolist())
    check(len(errors) == 318 and max(errors) < 6 and sum(old) > sum(errors), "loop decode mismatch")
    return dict(frames=len(errors), worst=round(max(errors), 6), mean=round(float(np.mean(errors)), 6),
                distance_to_hold=round(float(np.mean(old)), 6))


def path_at(folder, lang):
    return folder/f"INTERNAL_ONLY_ac4902_editorial__{lang}.mp4"


def playback(folder, data, create):
    summary, pins, tables, scripts, film, pcm = data
    if create:
        history.save(folder, scripts)
    check(all((folder/name).read_bytes() == blob for name, blob in scripts.items()), "script changed")
    filters = {lang: ass.STABLE.format(name=f"ac4902_exhaustive_{lang}.ass") for lang in LANG[1:]}
    pages = tables["CAPTIONS"]
    windows = [dict(observed_start=x["start"], observed_end=x["end"]) for x in pages]
    times = [dict(start_ms=q["start_cs"]*10, end_ms=q["end_cs"]*10) for q in pages]
    if create:
        enc.encode(folder, film, pcm, filters, path_for=path_at)
    none = path_at(folder, "none")
    ref = enc.grid.pix.bottom(none, N)
    checks, files = {}, {}
    for lang in LANG:
        path = path_at(folder, lang)
        record = enc.probe(path, N)
        audio = br.clock.audio(path)
        record["peak"] = round(float(np.abs(audio).max()), 8)
        check(record["peak"] < 1, "AAC clipping")
        record["min_chapter_cosine"] = round(br.clock.similarity(pcm, audio, tables["CHAPTERS"]), 8)
        y = np.frombuffer(geo.ao.media.decode(path), "u1").reshape(N, 232, 416)
        if lang == "none":
            record["cycles"] = check_loops(film, y, tables["LOOPS"])
            clean = y
            record["max_luma_mae"] = control.luma_error(film, clean)
            record["dark_spans"] = speech.dark_spans(clean)
            check(not record["dark_spans"], "unexpected black frames")
        else:
            record["seams"] = speech.verify_caption_frames(clean, y, windows)
            record["glyphs"] = enc.grid.burn_check(none, ref, path, filters[lang], times, FAMILY, lang)
            check(not record["glyphs"]["weak"] and record["glyphs"]["visible"] == 3810,
                  "unexpected caption signal")
        checks[lang] = record
        files[path.name] = record["sha256"]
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
        with TemporaryDirectory(dir=root, prefix="ac4902_internal_") as tmp:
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
