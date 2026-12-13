"""Internal-only v383 cut of the supplied ac0915 longform, reconstructed on the host clocks."""
import argparse
import subprocess
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac0915_editorial_splices as edit
from . import repair_ac0917_editorial_control as control
from .audit_final_media_history import check, sha, file_sha256

coverage, ass, br, mix, geo, history = edit.coverage, edit.ass, edit.br, edit.mix, edit.geo, edit.history
old, bg, bc, speech, enc = coverage.old, coverage.bg, coverage.bc, edit.speech, control.enc
FAMILY, N, LANG = "ac0915", 3552, control.LANG
OUT = "native416_ac0915_editorial_control_v384_20261213"
V383 = "83ED7322985F55FFB7FC45912972CB4231EEE1F295BAB8AF6B1C518FA104CD15"
ISLAND = coverage.PREMIUM[0]
RGB = "954CF10B301CEBD53E004575193AF191C7DCC2B7FF3FCFE0504598E8B29862C4"
SUMS = "89706D663585661B10DC7C3300A15F344B893F749EC142DB10B124AB9506A40D"


def project(rgb, alpha, rect):
    check(rgb.shape == (*alpha.shape, 3) and rgb.dtype == alpha.dtype == np.uint8, "wrong movie planes")
    if rect == bg.CROP and alpha.shape[1:] == (232, 416):
        return rgb, alpha
    return tuple(np.stack([bg.project(f, rect) for f in stream]) for stream in (rgb, alpha))


def planes(scenes, clocks, sources, masks, root, pins):
    """One decode per physical source, not per event, scene, or language."""
    cache, assets, raw, specs, entries = {}, {}, {}, {}, {}
    lookup = geo.keyed(sources, "global_index")
    for scene in scenes.values():
        for layer in scene[bc.VISIBLE]:
            src = layer["source"]
            idx, digest = src["global_index"], src["sha256"]
            rect = tuple(layer["virtual_layer_rect_ltrb"])
            blend = layer["effective_renderer_state"]
            gl = layer["renderer_contract"]["gl_blend_func_separate"]
            check((blend == 1 and gl == [770, 771, 1, 771]) or
                  (blend == 3 and gl == [770, 1, 1, 1] and idx in (7154, 7155)), "unsupported blend")
            if idx in assets:
                check(entries[idx] == (src, rect, blend), "source used with multiple recipes")
                continue
            entries[idx] = (src, rect, blend)
            ref = lookup.pop(str(idx))
            old.register(root, pins, specs, src)
            check(ref["path"] == src["path"] and digest == ref["sha256"], "wrong physical source")
            if digest not in cache:
                hashes = {}
                rgb, alpha = bg.unpack(src, clocks, pins, frame_ids=hashes)
                ids = [sha((a+b).encode("ascii")) for a, b in
                       zip(hashes["color_frames"], hashes["alpha_frames"], strict=True)]
                projected = project(rgb, alpha, rect)
                if src["width"] == 512:
                    mask, = [q for q in masks if q["sha256"] == digest and q["rect"] == str(rect)]
                    check(layer["owning_gdp_layer_index"] == 47 and sha(alpha) == mask["native_sha"] and
                          sha(projected[1]) == mask["projected_sha"], "changed button crop")
                else:
                    check(rect == bg.CROP and (src["width"] == 416 or idx in (7007, 7008)),
                          "changed layer projection")
                if idx not in (2432, 7007, 7008) and src["width"] != 512:
                    check(np.all(alpha == 255), "unexpected transparency")
                cache[digest] = rect, projected, ids
            prior, assets[idx], raw[idx] = cache[digest]
            check(prior == rect and bc.fingerprint(raw[idx]) == ref["paired_frame_digest"],
                  "clock or geometry drift")
    check(not lookup and len(assets) == 42 and len(cache) == 35, "source coverage")
    return assets, raw


def compose(layers, assets):
    """Black isolated pass for absent lower layers. Never borrow an anthology neighbour."""
    frame = None
    for idx, j, blend, _ in layers:
        rgb, alpha = assets[idx]
        check(0 <= j < len(rgb) == len(alpha), "source index")
        image, mask = rgb[j], alpha[j]
        if blend == 3:
            check(frame is not None and idx in (7154, 7155) and mask.min() == 255, "additive source")
            frame = np.minimum(255, frame.astype("u2")+image).astype("u1")
        elif blend == 1:
            if mask.min() == 255:
                frame = image
            else:
                frame = geo.duo.source_over(frame if frame is not None else np.zeros_like(image), image, mask)
        else:
            raise ValueError("unrecognized blend")
    return frame


def check_premium(t, layers):
    # The 49-frame loop of the lower movie is independent of the 200-frame effect.
    plate, fx = layers
    check(0 <= t < 260 and
          (plate[0], plate[1]) == ((2298, t) if t < 100 else (2299, (t-100) % 49)) and
          (fx[0], fx[1]) == ((7007, t) if t < 60 else (7008, t-60)), "island phase")


def pictures(scenes, hosts, raw, assets, sheet, aliases):
    grouped = defaultdict(list)
    for h in hosts:
        grouped[h["event"]].append(h)
    film = np.zeros((N, 232, 416, 3), dtype=np.uint8)
    timeline, possible, witnesses = [], {}, {}
    for cut in sheet:
        e, a = cut["event"], cut["start_frame"]
        seq, _ = coverage.schedule(scenes[e], geo.keyed(grouped[e], "host"), raw)
        possible[e] = seq
        check(a == len(timeline) and len(seq) == cut["old_end"]-cut["old_start"], "chapter clock")
        for t in range(cut["end_frame_exclusive"]-a):
            active = seq[t]
            if e == ISLAND:
                check_premium(t, active)
            frame = compose(active, assets)
            if frame is None:
                check(e == "ac0915_011" and 96 <= t < 100, "unexpected movie gap")
            else:
                film[a+t] = frame
            for index, j, _, _ in active:
                witnesses.setdefault(raw[index][j], a+t)
            timeline.append(dict(frame=a+t, event=e, local=t,
                                 layers="|".join(f"{idx}:{j}:{mode}" for idx, j, mode, _ in active),
                                 unresolved_lower=(e in ("ac0915_010", "ac0915_011") or
                                                   (e == "ac0915_012" and t < 5)),
                                 rgb=sha(film[a+t])))
    check(len(timeline) == N and len(witnesses) == 2900 and
          set(witnesses) == {v for seq in raw.values() for v in seq}, "unrepresented pair")
    for row in aliases:
        src = possible[row["event"]][row["local"]]
        check(np.array_equal(compose(src, assets), film[row["new_frame"]]), "actual substitution changed RGB")
    proof = [dict(source=k, ordinal=j, paired_sha=h, retained_frame=witnesses[h])
             for k, seq in sorted(raw.items()) for j, h in enumerate(seq)]
    check(len(proof) == 4119 and np.all(film[2810:2815] == 0) and film[2815].any(),
          "unknown button/shutter transition")
    return film, timeline, proof


def build(root):
    pins = {}
    plan, cuts, mapping, routes, cues, pages = geo.readback(
        root, pins, edit.OUT, V383, ["SUMMARY.json", "CUTS.csv", "MAPPING.csv", "ROUTES.csv",
                                    "CUES.csv", "PAGES.csv"])
    refs, ledger, measured = geo.readback(root, pins, coverage.OUT, edit.V381,
                                          ["SOURCES.csv", "EVENTS.csv", "MEASURED.csv"])
    masks, = geo.readback(root, pins, bg.OUT, bc.ctl.V372, ["MASKS.csv"])
    clocks, = geo.readback(root, pins, old.OUT, bg.states.V370, ["SOURCE_CLOCKS.csv"])
    scenes, parts, events, hosts, media, chapters = coverage.load(root, pins)
    for row in measured:
        x = media[row["edition"]]
        check(x["sha256"] == row["sha256"] and x["review_file"] == row["file"], "wrong predecessor")
        history.link(pins, Path(row["file"]), row["sha256"])
    assets, raw = planes(scenes, geo.keyed(clocks, "sha256"), refs, masks, root, pins)
    census, models, _ = coverage.picture_ledger(scenes, events, hosts, raw)
    check(history.csv_bytes(census) == history.csv_bytes(ledger), "event changed")
    primary, index = ass.indexes(root, pins)
    _, _, evidence, _, scripts, _, _, nodes = ass.evidence(primary, index, 25, pins)
    base = geo.pinned(pins, mix.PLAN, mix.slots.V265)
    pcm, trace = mix.reproduce(25, root, base, chapters, evidence, pins)
    prior = ass.layout(25, evidence, chapters, parts, nodes, pins, {})
    original = geo.keyed(chapters, "event")
    source = {k: models[k] for k in original}
    keep = edit.authorize(edit.CUTS, source, original, pcm, trace["cues"], prior)
    sheet, shifted, text, audio = edit.rebind(chapters, keep, pcm, trace["cues"], prior)
    aliases = edit.witnesses(geo.keyed(sheet, "event"), source, keep)
    for data, pub in ((sheet, cuts), (aliases, mapping), (shifted, cues), (text, pages)):
        check(history.csv_bytes(data) == history.csv_bytes(pub), "different splice plan")
    check(len(routes) == 42 and len(sheet) == 18 and len(aliases) == 381 and len(audio) == N*edit.SPF and
          sha(audio) == plan["modeled_pcm"] and not plan["approved"], "unexpected prior")
    subs = {}
    for lang, path in scripts.items():
        history.link(pins, path)
        ass.script_bytes(path, lang, prior)
        subs[path.name] = speech.project_ass(path, text)
        check(sha(subs[path.name]) == plan["script_hashes"][lang], "caption change")
    film, timeline, proof = pictures(scenes, hosts, raw, assets, sheet, aliases)
    holes = assets[7008][1] < 6
    summary = dict(status="INTERNAL_EDITORIAL_CONTROL_ONLY", family=FAMILY, groups=1, editions=3,
                   frames=N, old_frames=3933, chapters=18, routes=42, complete_aliases=3, omitted_silent=381,
                   source_frames=4119, distinct_plane_pairs=2900, correspondence="sampled; not necessarily visible",
                   corrected_island_loop=111, other_two_islands_retained=148, button_clone_removed=4,
                   audio_requests=len(shifted), voice=15, se=19, bgm_exclusions=1, caption_pages=len(text),
                   rgb_sha256=sha(film), pcm_sha256=sha(audio), native_session_verified=False,
                   unresolved=["conditional layer 5 behind buttons 010/011 and shutter 012",
                               "isolated pass; missing draw state at boundary",
                               "dynamic counter not represented", "six unloaded add definitions; no substitution"],
                   source_media_changes=0, review_changes=0, approved=False, publishable=False)
    tables = dict(CUTS=sheet, ROUTES=routes, AUDIO=shifted, CAPTIONS=text, TIMELINE=timeline,
                  ALIASES=aliases, SOURCE_COVERAGE=proof)
    return summary, pins, tables, subs, film, audio, holes


def restored(y, holes):
    check(y.shape == (200, 232, 416) and holes.shape == (200, 232, 416), "measurement size")
    # Same raw Y mask used in v381. None of the 111 repaired frames bears a caption.
    values = coverage.measure_luma(y, holes)
    repaired = values[89:]
    check(len(repaired) == 111 and np.all(repaired > 100), "base disappeared")
    return dict(first=1138, end=1249, mask_min=int(holes.sum(axis=(1, 2)).min()),
                low=round(float(repaired.min()), 4), high=round(float(repaired.max()), 4),
                luma_sha256=sha(repaired.astype("<f8").tobytes()))


def path_at(folder, lang):
    return folder/f"INTERNAL_ONLY_ac0915_editorial__{lang}.mp4"


def playback(folder, data, create):
    summary, pins, tables, scripts, film, pcm, holes = data
    if create:
        history.save(folder, scripts)
    check(all((folder/name).read_bytes() == blob for name, blob in scripts.items()), "script changed")
    filters = {lang: ass.STABLE.format(name=f"ac0915_exhaustive_{lang}.ass") for lang in LANG[1:]}
    pages = tables["CAPTIONS"]
    windows = [dict(observed_start=x["new_start"], observed_end=x["new_end"]) for x in pages]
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
        record["min_chapter_cosine"] = round(br.clock.similarity(pcm, audio, tables["CUTS"]), 8)
        y = np.frombuffer(geo.ao.media.decode(path), "u1").reshape(N, 232, 416)
        # Avoid full-range luma conversion for comparison to the old limited Y measurements.
        raw = subprocess.check_output([*old.FF, "-xerror", "-i", str(path), "-map", "0:v:0",
                                       "-vf", "trim=start_frame=1049:end_frame=1249,extractplanes=y",
                                       "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                                      timeout=90)
        record["premium"] = restored(np.frombuffer(raw, "u1").reshape(200, 232, 416), holes)
        if lang == "none":
            clean = y
            record["max_luma_mae"] = control.luma_error(film, clean)
            record["dark_spans"] = speech.dark_spans(clean)
            check(record["dark_spans"] == [[2810, 2815]], f"unexpected dark interval {record['dark_spans']}")
        else:
            record["seams"] = speech.verify_caption_frames(clean, y, windows)
            record["glyphs"] = enc.grid.burn_check(none, ref, path, filters[lang], times, FAMILY, lang)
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
        with TemporaryDirectory(dir=root, prefix="ac0915_internal_") as tmp:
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
