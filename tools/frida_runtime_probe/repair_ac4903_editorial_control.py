"""ac4903 internal comparison only. One roulette bed; all variants before their outcomes."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_branch_edits as audit
from . import repair_ac0917_editorial_control as control
from .audit_final_media_history import check, sha, file_sha256

bg, old, geo, history = audit.bg, audit.old, audit.geo, audit.history
clock, speech, enc, SPF = audit.clock, audit.speech, control.enc, audit.SPF
OUT = "native416_ac4903_editorial_control_v375_20261213"
V374 = "DFD650F0150BA569AA20CF19B67EF70F412AEC261F71EE2788C26CA9F9639ADD"
SUMS = "F8C237658C0153AA821DB3418212D77E4491C054050852F72B8C3E8167E6755A"
F, N, LANG = "ac4903", 3765, control.LANG
R1, R2, R3 = ROULETTE = audit.ROULETTE
RGB = "7040D34BC99322BA8B949E4FFFC584B1A0B2E6FE334FDCF485FE339CAC7F3FCB"
PCM = "FD71D6D4657A0F1B2CC8879A561D21CB4D9A35E5CF745F4FEBE47FEF184D1E79"
MAMI, WIN = "ac4903_013", "ac4903_015"


def load(root):
    pins = {}
    records, sheet, edits = geo.readback(root, pins, audit.OUT, V374,
                                         ["INPUTS.json", "CHAPTERS.csv", "ROUTES.csv"])
    refs, clocks = geo.readback(root, pins, old.OUT, bg.states.V370, ["INPUTS.json", "SOURCE_CLOCKS.csv"])
    pri, idx = old.ass.indexes(root, pins)
    fixed, _, pages, media, current, mix, original, scripts = old.ass.prepare(root, 23, pri, idx, pins, {})
    old.ass.check_media(media, current, mix, original, pins)
    for name, blob in fixed.items():
        history.link(pins, root/old.ass.OUT/name, sha(blob))
    plan_path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
    plan = geo.pinned(pins, plan_path, records[str(plan_path)])
    name = Path(plan["authority"])
    authority = geo.pinned(pins, name, records[str(name)])
    parts = authority["event_manifests"]
    snapshots = geo.pinned(pins, Path(authority["input_bindings"][2]["path"]), audit.SNAPSHOT)["events"]
    table = geo.pinned(pins, root/"native_dirinfo_event_tables_v255_20260824"/"dirinfo_event_routes.csv", bg.TABLE)
    order, rows = audit.routes(23, table, snapshots, authority["routes"], plan["chapters"])
    check([q["event"] for q in sheet if q["event"] in parts] == order and
          [q["path"] for q in edits if q["group"] == "23"] == [q["path"] for q in rows], "v374 drift")
    path = Path(authority["input_bindings"][0]["path"])
    _, hosts, census, parsed = audit.game(root, pins, path)
    mapping = bg.layer_map(geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                           "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)["project"]["layers"])
    chunks = authority["movie_layer_authority"]["z2d_chunks"]
    nodes, layers, table = audit.timelines(23, hosts, census, parsed, snapshots, chunks, mapping, parts, refs, pins)
    check([(x["event"], x["index"], x["after_first_pass"]) for x in layers if x["after_first_pass"]]
          == [(WIN, 4118, 140)] and [x["layer"] for x in nodes if x["event"] == WIN] == [5, 6],
          "changed victory composition")
    contract = authority["renderer_contract"]
    check([contract[f"renderer_state_{k}"]["gl_blend_func_separate"] for k in (1, 3)]
          == [[770, 771, 1, 771], [770, 1, 1, 1]], "blend state mismatch")
    pcm, omitted = audit.audio_review(root, path, name, 23, mix, parts, pins)
    check(len(omitted) == 3 and all(x["disposition"] == "ZERO_EOS" for x in omitted), "nonempty trim")
    return (pins, refs, geo.keyed(clocks, "sha256"), parts, plan["chapters"], order, rows, table, layers,
            pcm, mix["mix"]["cues"], pages, scripts)


def edit_order(order, rows):
    check(len(order) == len(set(order)) and all(order.count(e) == 1 for e in ROULETTE), "incomplete alternatives")
    result = [x for x in order if x not in (R2, R3)]
    at = result.index(R1)+1
    result[at:at] = [R2, R3]
    for row in rows:
        route = row["path"].split("|")
        check([e for e in result if e in route] == route, "grouping reverses path")
        row["control_chapters"] = [result.index(e)+1 for e in route]
    return result


def shared_bed(by_event, original, cues, pages):
    windows = []
    for e in ROULETTE:
        c = by_event[e]
        start, end = control.limits(c)
        q, = [x for x in cues if x["chapter"] == c["number"]]
        check(q["request_id"] == 1715 and q["bus"] == "SE" and q["destination_sample"] == start*SPF
              and q["samples"] == (end-start)*SPF == 165*SPF and not any(x["event"] == e for x in pages),
              "not one common bed")
        windows.append((q["source"]["sha256"], sha(original[start*SPF:end*SPF])))
    check(len(set(windows)) == 1, "different roulette audio")
    return windows[0]


def tail_guard(a, b, left, right, base, pcm, cues, pages):
    check(a < b <= left < right and b-a == right-left, "alias span")
    for first, end in ((base+a, base+b), (base+left, base+right)):
        check(not pcm[first*SPF:end*SPF].any() and
              not any(q["destination_sample"] < end*SPF and q["destination_sample"]+q["samples"] > first*SPF
                      for q in cues) and
              not any(p["new_start"] < end and p["new_end"] > first for p in pages), "occupied tail")


def edit(chapters, order, table, original, cues, pages):
    by_event = {c["event"]: dict(c, number=i) for i, c in enumerate(chapters, 1)}
    shared_bed(by_event, original, cues, pages)
    seq = {e: table[e][0].copy() for e in order}
    check(seq[R1][:53] == seq[R1][53:] and len(seq[R1]) == 106 and (len(seq[R2]), len(seq[R3])) == (56, 32),
          "visual roulette changed")
    seq[R1] = seq[R1][:53]
    seq[R3].extend([seq[R3][-1]]*24)
    check(len(seq[MAMI]) == 480 and all(len(frame) == 1 for frame in seq[MAMI][78:]), "extra Mami layer")
    # [78,131) of the first pass still carries a voice and caption. Never remove based on image alone.
    tail_guard(131, 240, 371, 480, by_event[MAMI]["start_frame"], original, cues, pages)
    seq[MAMI] = seq[MAMI][:371]
    check(len(seq[WIN]) == 260 and all(len(layers) == 2 for layers in seq[WIN]), "missing victory layer")
    audio = np.zeros_like(original[:N*SPF])
    sheet, moved, shifted = [], [], []
    cursor = 0
    for e in order:
        c = by_event[e]
        start, stop = control.limits(c)
        duration = len(seq[e])
        check(e in (*ROULETTE, MAMI) or stop-start == duration, "unexpected trim")
        base = cursor
        cursor += duration
        sheet.append(dict(event=e, old_start=start, old_end=stop, start_frame=base, end_frame_exclusive=cursor,
                          title=c["title"], audio_group=R1 if e in ROULETTE else e))
        if e in (R2, R3):
            continue
        n = 165 if e == R1 else duration
        block = original[start*SPF:(start+n)*SPF]
        check(len(block) == n*SPF and stop >= start+n, "out of bounds audio")
        audio[base*SPF:(base+n)*SPF] = block
        for q in cues:
            if q["chapter"] == c["number"]:
                a = q["destination_sample"]+(base-start)*SPF
                b = a+q["samples"]
                check(base*SPF <= a < b <= (base+n)*SPF, "tail would be lost")
                moved.append(dict(event=e, request=q["request_id"], source=q["source"]["sha256"],
                                  bus=q["bus"], start=a, end=b))
        for p in pages:
            if p["event"] == e:
                x, y = [p[k]+base-start for k in ("new_start", "new_end")]
                v, = [m for m in moved if m["event"] == e and m["request"] == p["request"] and m["bus"] == "VOICE"]
                check(base <= x < y <= cursor and v["source"] == p["recording"] and
                      v["start"] == p["start_sample"]+(base-start)*SPF, "broken caption")
                shifted.append(dict(event=e, retained=True, old_page=p["page"], request=p["request"],
                                    new_start=x, new_end=y, start_cs=speech.cs_for_frame(x),
                                    end_cs=speech.cs_for_frame(y)))
    clock.grid(sheet, N)
    grouped = geo.keyed(sheet, "event")
    bed, = [q for q in moved if q["request"] == 1715]
    check(bed["end"] == grouped[R3]["end_frame_exclusive"]*SPF and
          len(shifted) == len(pages) == 12 and len(moved) == 26 and
          {m["source"] for m in moved} == {m["source"]["sha256"] for m in cues}, "recording loss")
    return seq, sheet, moved, shifted, audio


def pictures(parts, clocks, refs, pins, layers, seq, sheet):
    film = np.empty((N, 232, 416, 3), dtype="u1")
    positions, ids, indices, seen = [], {}, {}, set()
    first = geo.keyed(sheet, "event")
    assets = {}
    for item in layers:
        if item["index"] != "":
            indices[item["index"]] = item["sha256"]
    check(len(indices) == 35 and len(set(indices.values())) == 34 and indices[4093] == indices[4094],
          "source identities")
    for e, sequence in seq.items():
        base = first[e]["start_frame"]
        for l in old.layers(parts[e]):
            src = l["source"]
            key = refs[src["path"]]
            check(key == indices[src["global_index"]] and
                  (l["layer_width"], l["layer_height"]) == (1024, 576) and
                  l["effective_renderer_state"] == (3 if src["global_index"] == 4119 else 1),
                  "wrong plane")
            if key in assets:
                continue
            proof = {}
            rgb, alpha = bg.unpack(dict(src, sha256=key), clocks, pins, frame_ids=proof)
            if src["global_index"] in (7013, 7014):
                check((src["width"], src["height"]) == (256, 144), "replacement layer")
                rgb, alpha = geo.duo.canvas(rgb), geo.duo.canvas(alpha)
            elif src["global_index"] in (4120, 4121):
                check(e == "ac4903_001" and rgb.shape[1:] == (232, 416, 3) and
                      0 < alpha.min() < alpha.max() == 255, "opening opacity drift")
                rgb = geo.duo.source_over(np.zeros_like(rgb), rgb, alpha)
                alpha = None
            else:
                check(rgb.shape[1:] == (232, 416, 3) and alpha.min() == 255, "transparent story")
                alpha = None
            assets[key] = rgb, alpha
            ids.update({(key, i): v for i, v in enumerate(zip(*proof.values(), strict=True))})
        for i, frame in enumerate(sequence):
            bg_key, *fx = frame
            key, j = bg_key
            image = assets[key][0][j]
            check(assets[key][1] is None and len(fx) < 2, "missing base")
            if fx:
                (k, f), = fx
                rgb, mask = assets[k]
                if k == indices[4119]:
                    check(i < 60, "unexpected additive span")
                    image = np.minimum(255, image.astype("u2")+rgb[f]).astype("u1")
                else:
                    check(e == WIN and k in (indices[7013], indices[7014]), "unexpected alpha blend")
                    image = geo.duo.source_over(image, rgb[f], mask[f])
            film[base+i] = image
            seen.update(frame)
            positions.append(dict(frame=base+i, event=e, local=i, layers="|".join(f"{k}:{j}" for k, j in frame),
                                  hold=e == R3 and i >= 32, rgb=sha(image)))
        assets = {k: val for k, val in assets.items() if k == indices[4119]}
    aliases = []
    for i in range(131, 240):
        a, b = (indices[4115], i), (indices[4116], i)
        target = first[MAMI]["start_frame"]+i
        check(ids[a] == ids[b] and a in seen and b not in seen and seq[MAMI][i] == (a,), "not an alias")
        aliases.append(dict(event=MAMI, source=4116, ordinal=i, represented_by=4115, target=target))
    for i in range(53):
        target = first[R1]["start_frame"]+i
        check(seq[R1][i] == ((indices[4093], i),), "roulette sequence")
        aliases.append(dict(event=R1, source=4094, ordinal=i, represented_by=4093, target=target))
    complete = {(indices[q["source"]], q["ordinal"]) for q in aliases} | seen
    check(complete == set(ids) and len(positions) == N, "unrepresented source frame")
    return film, positions, aliases, len(ids)


def rewrite(src, pages):
    text = src.read_text(encoding="utf-8-sig").splitlines()
    lines = [x for x in text if x.startswith("Dialogue: ")]
    body = [x for x in text if not x.startswith("Dialogue: ")]
    check(sorted(q["old_page"] for q in pages) == list(range(1, len(lines)+1)), "lost subtitle")
    for q in pages:
        fields = lines[q["old_page"]-1].split(",", 9)
        fields[1:3] = [speech.old._ass_time(q[k]*10) for k in ("start_cs", "end_cs")]
        body.append(",".join(fields))
    return ("\n".join(body)+"\n").encode("utf-8-sig")


def build(root):
    (pins, refs, clocks, parts, chapters, prior, routes, table, layers, pcm, cues, pages, scripts) = load(root)
    order = edit_order(prior, routes)
    seq, sheet, clips, captions, audio = edit(chapters, order, table, pcm, cues, pages)
    film, timeline, aliases, unique = pictures(parts, clocks, refs, pins, layers, seq, sheet)
    scripts = {p.name: rewrite(p, captions) for p in scripts.values()}
    summary = dict(status="INTERNAL_EDITORIAL_CONTROL_ONLY", family=F, groups=1, versions=3, routes=len(routes),
                   events=len(sheet), frames=N, original_frames=4204, prior_order_failures=7, current_order_failures=0,
                   voice=sum(c["bus"] == "VOICE" for c in clips), se=sum(c["bus"] == "SE" for c in clips),
                   shared_1715_beds=1, bgm_removed=7, subtitles=len(captions), pcm_sha256=sha(audio),
                   rgb_sha256=sha(film), old_roulette_holds=301, retained_hold=24, combined_roulette_frames=165,
                   represented_source_file_frames=unique, aliases=len(aliases), mami_shared_silent_frames=109,
                   victory_background_extra_requests=140, scope="editorial; not a session",
                   unresolved=["two unlisted add layers", "roulette shared SE edit", "device composition at victory",
                               "partially transparent 001 on an isolated zero background"],
                   source_media_changes=0, review_changes=0, approved=False, publishable=False)
    tables = dict(CUTS=sheet, ROUTES=routes, TIMELINE=timeline, AUDIO=clips, SUBTITLES=captions, ALIASES=aliases)
    check(summary["rgb_sha256"] == RGB and summary["pcm_sha256"] == PCM and
          (unique, len(aliases)) == (4030, 162), "preflight mismatch")
    return summary, pins, tables, scripts, film, audio


def path_at(folder, lang):
    return folder/f"INTERNAL_ONLY_ac4903_editorial__{lang}.mp4"


def playback(folder, data, create):
    summary, pins, tables, scripts, film, pcm = data
    if create:
        history.save(folder, scripts)
    check(all((folder/k).read_bytes() == v for k, v in scripts.items()), "caption file drift")
    filters = {k: old.ass.STABLE.format(name=f"{F}_exhaustive_{k}.ass") for k in LANG[1:]}
    if create:
        enc.encode(folder, film, pcm, filters, path_for=path_at)
    none = path_at(folder, "none")
    ref = enc.grid.pix.bottom(none, N)
    windows = [dict(observed_start=x["new_start"], observed_end=x["new_end"]) for x in tables["SUBTITLES"]]
    slots = [dict(start_ms=x["start_cs"]*10, end_ms=x["end_cs"]*10) for x in tables["SUBTITLES"]]
    checks, hashes = {}, {}
    for lang in LANG:
        p = path_at(folder, lang)
        record = enc.probe(p, N)
        y = np.frombuffer(geo.ao.media.decode(p), "u1").reshape(N, 232, 416)
        audio = clock.audio(p)
        record["peak"] = round(float(np.abs(audio).max()), 8)
        record["min_chapter_cosine"] = round(clock.similarity(pcm, audio, tables["CUTS"]), 8)
        check(record["peak"] < 1, "AAC clipping")
        if lang == "none":
            clean = y
            record["max_luma_mae"] = control.luma_error(film, clean)
            record["black_spans"] = speech.dark_spans(clean)
            check(not record["black_spans"], "empty control picture")
        else:
            record["seams"] = speech.verify_caption_frames(clean, y, windows)
            record["glyphs"] = enc.grid.burn_check(none, ref, p, filters[lang], slots, F, lang)
        checks[lang] = record
        hashes[p.name] = record["sha256"]
    check(len(set(hashes.values())) == 3 and len({v["aac"] for v in checks.values()}) == 1,
          "edition mismatch")
    out = speech.previous.policy.outputs(summary, pins, **tables)
    out.update(scripts)
    out["PLAYBACK.json"] = history.json_bytes(checks)
    hashes.update({k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"})
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode()
    if create:
        history.save(folder, out)
    check(all((folder/k).read_bytes() == v for k, v in out.items()) and
          {p.name for p in folder.iterdir()} == set(hashes) | {"SHA256SUMS.txt"}, "unexpected contents")
    return sha(out["SHA256SUMS.txt"])


def run(root, mode):
    folder = root/OUT
    check(mode in ("preflight", "save", "verify") and (mode != "save" or not folder.exists()), "mode or path")
    if mode == "verify":
        check(folder.resolve(strict=True).parent == root and file_sha256(folder/"SHA256SUMS.txt") == SUMS,
              "unbound directory or changed files")
    data = build(root)
    print(history.json_bytes(data[0]).decode(), flush=True)
    if mode == "save":
        with TemporaryDirectory(dir=root, prefix="ac4903_internal_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            digest = playback(stage, data, True)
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
