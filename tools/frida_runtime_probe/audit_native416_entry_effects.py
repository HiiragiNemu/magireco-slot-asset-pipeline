"""Trace legacy restaurant frames independently of the order of scene/result effects."""
import argparse
from pathlib import Path
import subprocess

import numpy as np

from . import repair_ac0005_title_coverage as rev
from . import repair_ac0908_premia_voice as voice
from .audit_final_media_history import check, file_sha256, sha

geo, cz, history = rev.geo, rev.cz, rev.history
proj, legacy, fidelity = rev.proj, rev.legacy, rev.fidelity
OUT = "native416_entry_effects_v406_20261213"
V405 = "8936106E5CB1FF9B1F1BA19D06779BA3943084EEA2F2B040D02D54B8959CE6EF"
RAW = "A7F8793A1AFD56CB3A344231A30942873AD387B7F4427ABC7B079EACB6B306E2"
CAP = "29C0F191A92A6E094F15FBEB9F0D24468A9AA9C3D011D53D1DEDB3738ECF1700"
PARTS = {
    "entry": (0, 165, (1286, 1287), "2687EB7D703DB5064BE03C6AEEF715E2057469FC7CF01794FB516EA95FCAC60B",
              "ED3AE180109D98D235179C98623B2661A31AF225BF8CA79FB6A3A38FAB47B628"),
    "premia": (3237, 180, (1301, 1302, 7007, 7008), "979F0AA0B7B1789BABCA2EB63985C223D4F3922CC1F26A2E44EB819172FEB675",
               "3EE9FACA2975C6B92D3E2A622A61BB21C98CE3BC25EA5B1A69206B261BB78DA8"),
}
CATS = ("ac1101_006", "ac1101_012", "ac1101_013")


def load_queue(root, pins):
    release = root/rev.OUT
    total = release/"SHA256SUMS.txt"
    history.link(pins, total, V405)
    entries = {line[66:]: line[:64] for line in total.read_text(encoding="utf8").splitlines()}
    rows = geo.pinned(pins, release/"FIRST_WATCH.csv", entries["FIRST_WATCH.csv"])
    queue = {int(x["group"]): x for x in rows}
    check(len(queue) == len(rows) == 25, "review groups")
    reports = {}
    for n, family in ((4, "ac0908"), (6, "ac1101")):
        x = queue[n]
        check(x["family"] == family and x["edition"] == "zh" and x["audio_profile"] == "no_bgm"
              and x["human_status"] == "HUMAN_PLAYBACK_REQUIRED", "wrong family or status")
        reports[n] = geo.pinned(pins, Path(x["evidence_path"]), x["evidence_sha256"])
        media = reports[n]["media"]
        check(len(media) == 3 and {m["edition"] for m in media} == {"none", "ja", "zh"} and
              any(m["edition"] == "zh" and m["sha256"] == x["sha256"] for m in media), "edition coverage")
        history.link(pins, Path(x["review_file"]), x["sha256"])
        for m in media:
            history.link(pins, Path(m["path"]), m["sha256"])
    return reports[4], reports[6]


def restaurant(root, pins, report):
    def bind(ref):
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])

    prior = bind(report["source_evidence"])
    voice.contract(prior, report)
    old = bind(prior["source_evidence"])
    check([(x["cut"], x["start_frame"], x["frames"]) for x in report["chapters"] if
           x["timeline_order"] in (1, 13)] == [("ac0908_001", 0, 165), ("ac0908_016", 3237, 180)], "edit clock")
    inputs = old["authority_inputs"]
    alpha = geo.pinned(pins, Path(inputs["cri_argb"]), RAW)
    fixed = geo.pinned(pins, Path(inputs["event_composition"]), voice.PINS["composition"][1])
    cap = Path(fixed["caption_composition"]["event_overlay_path"])
    history.link(pins, cap, CAP)
    check(fixed["event"]["node_order"] == ["ac0908_pre_c10.z2d", "ac8040_premia_EF.z2d",
          "cap0908_banbanzai_tur_012.z2d"], "layer order")
    lookup = {x["global_index"]: x for x in alpha["artifacts"]}
    data = {}
    folder = root/"no_bgm_editions_v264_ac0908_outcome_overlap_20261212"
    for name, (_, _, indices, command_sha, digest) in PARTS.items():
        file, = [Path(p) for p in old["edition_source_inputs"]["none"] if Path(p).stem == name]
        check(file.samefile(folder/"intermediate"/file.name), "v264 did not reuse this part")
        history.link(pins, file, digest)
        log = file.parent.parent/"verification"/"commands"/(name+".txt")
        history.link(pins, log, command_sha)
        # Only the pinned video filter string. Never run archived commands, shell or old output paths.
        text = log.read_text(encoding="utf-8-sig").splitlines()[1]
        graph = text.split("-filter_complex ")[1].split("[v];")[0]+"[v]"
        data[name] = (file, [lookup[i] for i in indices], cap if name == "premia" else None, graph)
    return data


def normalized(graph, count):
    marker = "vflip,setpts=PTS-STARTPTS"
    check(graph.count(marker) == count*2 and graph.count("alphamerge") == count, "legacy filter shape")
    return graph.replace(marker, "vflip,settb=1/30,setpts=N")


def replay(paths, caption, graph, frames):
    args = [s for path in paths for s in ("-i", str(path))]
    if caption:
        args += ["-loop", "1", "-framerate", "30", "-i", str(caption)]
    data = subprocess.check_output([*cz.old.FF, "-xerror", *args, "-filter_complex", graph, "-map", "[v]",
                                    "-r", "30", "-fps_mode", "cfr", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
                                   timeout=45)
    return np.frombuffer(data, np.uint8).reshape(frames, rev.Y*3//2)


def duplicates(yuv):
    return np.flatnonzero((yuv[1:] == yuv[:-1]).all(1)).tolist()


def clocks(name, old, new):
    first, count = PARTS[name][:2]
    stop = 87 if name == "entry" else 180
    doubled = [0, 22] if name == "entry" else [0]
    check(len(old) == len(new) == count and duplicates(old[:stop]) == doubled and not duplicates(new[:stop]),
          "unexpected duplication pattern")
    check(all(np.all(clip[stop:] == clip[stop-1]) for clip in (old, new)), "editorial hold drift")
    before, after = [len({sha(f) for f in clip}) for clip in (old, new)]
    check(after == stop and after-before == len(doubled), "missing unique source frame")
    return dict(name=name, start=first, length=count, held=count-stop, old_unique=before, new_unique=after,
                repeat_first=[first+i for i in doubled], legacy_sha=sha(old), ordinal_sha=sha(new))


def planes(packs, x, digest):
    pack, idx = x["identity"].split(":")
    archive, offsets = packs[pack]
    a, b = geo.duo.overlay.media.cri.slice_bounds(offsets, int(idx))
    check((a, b-a) == (int(x["offset"]), int(x["size"])), "offset mismatch")
    with archive.open("rb") as fh:
        fh.seek(a)
        raw = fh.read(b-a)
    check(sha(raw) == digest, "different raw source")
    n, w, h = (int(x[k]) for k in ("frames", "width", "height"))
    streams, audio = cz.old.elementary(raw, n)

    def channel(k):
        buf = subprocess.check_output([*cz.old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0",
                                       "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
                                      input=streams[k], timeout=45)
        return legacy.flip(np.frombuffer(buf, np.uint8).reshape(n, w*h*3//2), w, h)

    c, alpha = channel(b"@SFV"), channel(b"@ALP")[:, :w*h]
    ids = [sha(f)+sha(a) for f, a in zip(c, alpha, strict=True)]
    stats = dict(identity=x["identity"], frames=n, width=w, height=h, pack=str(archive), offset=a, size=b-a,
                 sha256=digest, pairs=len(set(ids)), sha_pairs=sha("".join(ids).encode("ascii")),
                 alpha_min=int(alpha.min()), alpha_max=int(alpha.max()), ignored_sfa_packets=audio)
    return c, alpha, ids, stats


def samples_for_cut(a, b, limit):
    check(0 <= a < b and limit >= 0, "bad source extent")
    return min(b-a, max(0, limit-a))


def premia_scope(layers):
    result = []
    for x in layers:
        if x["identity"] != "patch:1806":
            continue
        a, b, cut = (int(x[k]) for k in ("first", "end", "cut_frames"))
        check(b-a == 200 and x["status"] == "STRUCTURAL_KEY" and x["source"] == "ac8040_premia_EF_LP",
              "changed PREMIA loop")
        count = samples_for_cut(a, b, cut)
        result.append(dict(event=x["event"], first=a, end=b, parent=cut, within_parent=count,
                           outside_parent=200-count, runtime_display_verified=False))
    check(len(result) == 31 and sum(x["within_parent"] == 200 for x in result) == 10 and
          [x["within_parent"] for x in result if x["event"] == "ac0908_016"] == [120], "premia references")
    return result


def read_parts(pins, packs, parts, rows):
    evidence, refs = [], {}
    for name, (file, items, cap, graph) in parts.items():
        paths = []
        for x in items:
            path = Path(x["path"])
            digest = history.link(pins, path)
            ref = dict(identity=f'{x["package"]}:{x["package_index"]}', offset=x["start_offset"],
                       size=x["size"], frames=x["frame_count"], width=x["width"], height=x["height"])
            _, alpha, ids, metrics = planes(packs, ref, digest)
            if ref["identity"] == "patch:1806":
                check(len(set(ids[120:])-set(ids[:120])) == 80 and np.all(alpha[120:].max(axis=1) > 0),
                      "tail coverage changed")
            rows.append(metrics)
            paths.append(path)
        n = PARTS[name][1]
        prior = replay(paths, cap, graph, n)
        ordinal = replay(paths, cap, normalized(graph, len(paths)), n)
        checks = clocks(name, prior, ordinal)
        raw = legacy.decode(file, n)
        quality = fidelity.compare(prior, raw)
        check(quality["peak"] < 1 and not quality["ambiguous"], "legacy filter replay mismatch")
        evidence.append(dict(**checks, legacy_file=str(file), old_replay_peak=quality["peak"]))
        refs[name] = prior, ordinal
    return evidence, refs


def account_cats(pins, root, data, missing, layers, packs, metrics):
    def table(key):
        path = root/geo.duo.OUT/(key+".csv")
        return geo.pinned(pins, path, data["source_inputs"][str(path)])

    schedule, chapters, sources = map(table, ("SCHEDULE", "CHAPTERS", "SOURCES"))
    lost, sounds = table("UNBOUND"), table("UNRESOLVED_SOUNDS")
    check(sorted((x["event"], x["host"], x["name"]) for x in lost if x["status"] == "UNBOUND_NO_SUBSTITUTION")
          == sorted((x["event"], x["host"], x["authored"]) for x in missing if x["group"] == "6") and
          len(lost) == 10 and [x["request"] for x in sounds if x["auto_add"] == "False"] == ["947", "1040"],
          "unbound references or pending sounds")
    refs = {x["identity"]: x for x in sources}
    position, observations = 0, []
    all_ids = {}
    for chapter in chapters:
        event = chapter["event"]
        length = int(chapter["prior_frames"])
        if event in CATS:
            for x in [i for i in schedule if i["event"] == event]:
                key = x["identity"]
                a, b = int(x["first"]), int(x["end"])
                row, = [i for i in layers if i["event"] == event and i["identity"] == key]
                check((a, b, position+a, position+b, x["host"]) ==
                      (int(row["first"]), int(row["end"]), int(x["global_first"]), int(x["global_end"]), row["host"])
                      and b <= length and b-a == int(x["source_frames"]), "chapter or source clock")
                if key not in all_ids:
                    _, _, all_ids[key], record = planes(packs, refs[key], refs[key]["raw_sha256"])
                    metrics.append(record)
                cut = int(row["cut_frames"])
                used = samples_for_cut(a, b, cut)
                observations.append(dict(event=event, identity=key, role=x["role"], start=position+a,
                                         end=position+b, within=used, beyond=b-a-used, parent=cut,
                                         chapter=length, held=int(chapter["hold"])))
        position += length
    check(position == 2851 and len(observations) == 20 and len(all_ids) == 14, "cat route set")
    inside, extras = set(), []
    for x in observations:
        ids = all_ids[x["identity"]]
        inside.update(ids[:x["within"]])
        extras.extend(ids[x["within"]:])
    check(len(extras) == 80 and len(set(extras)-inside) == 3, "source overlap changed")
    return observations


def versions(report, refs, versions):
    for row in report["media"]:
        path = Path(row["path"])
        ed = row["edition"]
        observed = legacy.dual.probe(path, row["frame_count"])
        qa = report["checks"][ed]
        check(observed["media"]["probe_sha256"] == row["probe_sha256"] and
              observed["aac"] == qa.get("aac", qa.get("aac_sha256")) and
              observed["sha256"] == row["sha256"], "movie changed")
        video = legacy.dual.cap.stream_sha(path, "v:0")
        item = dict(edition=ed, path=str(path), sha256=row["sha256"], h264=video, aac=observed["aac"],
                    frames=row["frame_count"], pts=observed["pts"]["pts_sha256"])
        versions.append(item)
        if not refs:
            continue
        check(qa["h264_sha256"] == video, "v291 stream changed")
        data = legacy.decode(path, row["frame_count"])
        for name, (old, normal) in refs.items():
            a, n = PARTS[name][:2]
            seq = data[a:a+n]
            before, after = fidelity.compare(old, seq), fidelity.compare(normal, seq)
            check(before["peak"] < 2 and not before["ambiguous"] and after["ambiguous"] >= 10,
                  "legacy diagnosis no longer applies")
            item[name+"_old_mean"] = before["mean"]
            item[name+"_ordinal_mean"] = after["mean"]
            item[name+"_ordinal_ambiguous"] = after["ambiguous"]
        del data


def audit(root):
    pins = {}
    food, cats = load_queue(root, pins)
    layers, hosts = geo.readback(root, pins, proj.sc.OUT, cz.V320, ["LAYERS.csv", "HOSTS.csv"])
    misses, = geo.readback(root, pins, proj.dispatch.OUT, proj.V403, ["FIRST_WATCH.csv"])
    slots = [x for x in misses if x["group"] in ("4", "6")]
    check(len(slots) == 12 and all(x["default_no_primitive"] == "True" and x["substitute"] == "False" and
          x["runtime_remap"] == "UNOBSERVED" for x in slots), "unknown draw state")
    check([(x["identity"], int(x["first"]), int(x["end"]), int(x["cut_frames"])) for x in layers
           if x["event"] in ("ac0908_001", "ac0908_016") and x["identity"]] == [
              ("main:1286", 0, 22, 87), ("main:1287", 22, 87, 87), ("main:1301", 0, 90, 180),
              ("main:1302", 90, 180, 180), ("patch:1805", 0, 60, 180), ("patch:1806", 60, 260, 180)],
          "different layer order or clock")
    check([(x["flags"], x["loop"]) for x in hosts if x["event"] == "ac0908_001"] ==
          [("[0, 3, 1]", "22")], "entry loop policy")
    survey = premia_scope(layers)
    packs = geo.duo.overlay.containers(pins)
    sources, food_files, cat_files = [], [], []
    evidence, refs = read_parts(pins, packs, restaurant(root, pins, food), sources)
    observation = account_cats(pins, root, cats, slots, layers, packs, sources)
    versions(food, refs, food_files)
    versions(cats, {}, cat_files)
    live = geo.pinned(pins, root/"native416_device3_adb_live_v405_20261213/content.json",
                      "D209EECF08635CF169397054DF893784E2078AFC05C5E4D491DE3D2A8444DDB4")
    check(live["inputs_sent"] == 0 and not live["production_allowed"] and live["clear_anchors"] == 13 and
          live["outcome"] == "ORDER_AND_ORIENTATION_MATCH", "not a corroborating idle sample")
    summary = dict(rechecked_files=len(food_files+cat_files), previous=rev.PLAYLIST,
                   decision_04="REVISION_REQUIRED_ENTRY_AND_PREMIA", old_inherited_parts=2,
                   lost_composite_positions=3, ordinal_test_is_alpha_fix=False,
                   decision_06="PENDING_HOLDS_AND_SOUNDS_947_1040", cat_tail_beyond_parent=80,
                   cat_tail_reused_inside_parent=77, cat_other_positions=3,
                   premia_unplayed_here=80, premia_full_static_spans=10,
                   unbound_default_skips=len(slots), exact_display_verified=False,
                   adb_idle_only=live["reference_frame_zero_based"], gameplay_inputs_sent=0,
                   files_replaced=0, upload=False, approved=False)
    return legacy.br.speech.previous.policy.outputs(summary, pins, LEGACY=evidence, RESTAURANT=food_files,
        CATS=cat_files, WINDOWS=observation, SOURCES=sources, PREMIA=survey, NO_SUBSTITUTION=slots)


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
