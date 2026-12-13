"""Check the source ordinals actually used by four first-watch films; never infer play order."""
import argparse
from pathlib import Path
import re

import numpy as np

from . import repair_ac0908_entry_premia as top
from .audit_final_media_history import check, sha

history, geo, cz = top.history, top.geo, top.cz
legacy, fidelity, silent = top.legacy, top.rev.fidelity, top.rev.silent
OUT = "native416_story_ordinals_v408_20261213"
V407 = "52462FDA201D433D6ED266F59D68945B0C98CE03A7123A1EB7ACBEB2E56B980E"
# Number of chapters, selected primary layers, end frame. Some chapters are composites.
SCOPE = {4: (14, 15, 3915), 7: (14, 19, 1620), 8: (5, 13, 1354), 22: (17, 24, 5515)}
OTHER = {4: {"ac0908_016", "ac8004_001", "ac8004_002", "ac8004_003", "ac8004_004"},
         22: {"ac0911_013", "ac0911_014", "ac0911_015", "ac0911_016"}}


def signed(root, pins, folder, expected, *files):
    total = root/folder/"SHA256SUMS.txt"
    history.link(pins, total, expected)
    refs = {s[66:]: s[:64] for s in total.read_text(encoding="utf8").splitlines()}
    return [geo.pinned(pins, total.parent/name, refs[name]) for name in files]


def sources(root, pins):
    layers, = geo.readback(root, pins, cz.sc.OUT, cz.V320, ["LAYERS.csv"])
    db = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", cz.sc.BINDINGS)
    return layers, {x["identity"]: x for x in db}, geo.duo.overlay.containers(pins)


def story(q, pins):
    doc = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    history.link(pins, Path(q["review_file"]), q["sha256"])
    check(doc["family"] == q["family"] and {x["edition"] for x in doc["media"]} == set(top.LANG)
          and len(doc["media"]) == 3 and next(x["sha256"] for x in doc["media"]
                                             if x["edition"] == q["edition"]) == q["sha256"], "edition drift")
    if "chapters" in doc:
        return doc, doc["chapters"], {}
    ref = doc["source_evidence"]
    mix = geo.pinned(pins, Path(ref["path"]), ref["sha256"])["mix"]
    events = {}
    for k, h in mix["sources"].items():
        path = Path(k)
        if re.fullmatch(q["family"]+r"_\d{3}", path.stem):
            check(path.stem not in events, "ambiguous event manifest")
            events[path.stem] = geo.pinned(pins, path, h)
    return doc, mix["chapters"], events


def coverage(n, chapters, manifests, layers, db):
    cursor = 0
    layout, skipped, seen = [], set(), set()
    for c in chapters:
        event = c.get("event", c.get("cut"))
        a, b = c["start_frame"], c["end_frame_exclusive"]
        check(event not in seen and cursor == a < b, "repeated or discontinuous chapter")
        seen.add(event)
        cursor = b
        if event in OTHER.get(n, set()):
            skipped.add(event)
            continue
        primary = [x for x in layers if x["event"] == event and x["width"] == "416" and x["role"] == "primary"]
        if manifests:
            manifest = manifests[event]
            check(manifest["render_frame_count"] == b-a and
                  manifest["video_extension_policy"] == "hold_last_frame", "old chapter end")
            matched = []
            for clip in manifest["clips"]:
                item, = [t for t in primary if t["source"] == clip["dgm_name"]]
                profile = db[item["identity"]]
                check(clip["source_sha256"] == profile["mp4_sha256"] and Path(clip["path"]) == Path(profile["path"])
                      and clip["source_frame_count"] == int(item["source_frames"])
                      and round(clip["event_start_ms"]*30/1000) == int(item["first"]), "stale converted reference")
                matched.append(item)
            primary = matched
        head = a
        check(primary, "no selected layers")
        for x in primary:
            i, j = a+int(x["first"]), a+int(x["end"])
            key = x["identity"]
            check(i == head < j <= b and j-i == int(x["source_frames"]) == int(db[key]["frames"])
                  and x["height"] == "232", "primary gap, overlap, crop or scale")
            head = j
            layout.append(dict(group=n, event=event, identity=key, start=i, end=j, hold=0,
                               raw_sha256=db[key]["raw_sha256"]))
        layout[-1]["hold"] = b-head
    check(skipped == OTHER.get(n, set()) and (len(chapters), len(layout), cursor) == SCOPE[n]
          and (n not in (7, 8) or set(manifests) == seen), "chapter scope")
    return layout


def original(profile, archives):
    pkg = profile["identity"].split(":")[0]
    archive, idx = archives[pkg]
    with archive.open("rb") as f:
        blob = silent.raw(f, idx, pkg, profile)
    return fidelity.patch.decode_pair(blob, int(profile["frames"]))


def lost(a, b, start):
    check(a.shape == b.shape, "different lengths")
    same = (b[1:] == b[:-1]).all(axis=1)
    diff = (a[1:] != a[:-1]).any(axis=1)
    return [int(v)+start+1 for v in np.flatnonzero(same & diff)]


def measure(section, source, decoded, stage):
    start = section["start"]
    score = fidelity.compare(source, decoded)
    drops = lost(source, decoded, start)
    check(len(drops) == score["collapsed"], "inconsistent metrics")
    return dict(group=section["group"], event=section["event"], identity=section["identity"],
                stage=stage, start=start, end=section["end"], **score,
                lost_global=",".join(map(str, drops)), decoded_sha256=sha(decoded))


def tail(source, film, section):
    first, count = section["end"], section["hold"]
    if not count:
        return 0.0
    window = film[first:first+count, :legacy.Y]
    check(len(window) == count, "truncated hold")
    return round(float(np.abs(window.astype(np.int16)-source[-1, :legacy.Y]).mean(axis=1).max()), 6)


def audit(root):
    pins = {}
    queue, = signed(root, pins, top.OUT, V407, "FIRST_WATCH.csv")
    layers, db, archives = sources(root, pins)
    segments, scores, files, exclusions = [], [], [], []
    check(db["patch:1526"]["raw_sha256"] == db["patch:1527"]["raw_sha256"], "not an alias")
    alias, _, _, _ = original(db["patch:1527"], archives)
    for n in SCOPE:
        q, = [x for x in queue if int(x["group"]) == n]
        doc, chapters, manifests = story(q, pins)
        plan = coverage(n, chapters, manifests, layers, db)
        records = []
        top.trace.versions(doc, {}, records)
        check(len({x["aac"] for x in records}) == 1 and all(x["frames"] == SCOPE[n][2] for x in records),
              "clock or AAC mismatch")
        files.extend(dict(group=n, **row) for row in records)
        films = {x["edition"]: legacy.decode(Path(x["path"]), x["frames"]) for x in records
                 if n == 8 or x["edition"] == "none"}
        for ev in sorted(OTHER.get(n, ())):
            exclusions.append(dict(group=n, event=ev, reason="SEPARATE_COMPOSITE_NOT_A_PRIMARY_SPLICE"))
        for row in plan:
            profile = db[row["identity"]]
            source, keys, opaque, audio = original(profile, archives)
            if row["identity"] == "patch:1526":
                check(np.array_equal(source, alias), "alias does not decode identically")
            segments.append(dict(**row, decoded_sha256=sha(source), pairs_sha256=sha("".join(keys).encode()),
                                 opaque=opaque, embedded_audio_packets=audio,
                                 hold_peak_y=tail(source, films["none"], row)))
            if n in (7, 8):
                path = Path(profile["path"])
                history.link(pins, path, profile["mp4_sha256"])
                converted = legacy.decode(path, len(source))
                scores.append(measure(row, source, converted, "converted"))
            for ed, film in films.items():
                scores.append(measure(row, source, film[row["start"]:row["end"]], ed))
        del films, film
    primary = [x for x in scores if x["stage"] == "none"]
    summary = dict(files=len(files), chapters=sum(s[0] for s in SCOPE.values()),
                   measured_chapters=len({x["event"] for x in segments}), separate_composites=len(exclusions),
                   primary_layers=len(segments), distinct_ranges=len({x["identity"] for x in segments}),
                   decoded_frames=sum(x["end"]-x["start"] for x in segments),
                   hold_frames=sum(x["hold"] for x in segments), visible=sum(x["visible"] for x in primary),
                   ambiguous=sum(x["ambiguous"] for x in primary), collapsed=sum(x["collapsed"] for x in primary),
                   findings=[(x["group"], x["identity"], x["lost_global"], x["positions"])
                             for x in primary if x["collapsed"] or x["ambiguous"]],
                   metrics="NONE is the uncaptioned control. Local neighbour ambiguity is not a proven clock shift.",
                   timing_changed=False, approved=False, upload=False)
    return legacy.br.speech.previous.policy.outputs(summary, pins, MEDIA=files, SECTIONS=segments,
                                                     COMPARISONS=scores, SEPARATE=exclusions)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
