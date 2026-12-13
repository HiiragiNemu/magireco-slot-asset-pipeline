"""Trace eight silent v23 files to their original source ordinals, not to inferred session lengths."""

import argparse
from pathlib import Path
import json

import numpy as np

from . import audit_ac7002_source_coverage as legacy
from . import audit_ac0915_editorial_splices as edit
from .audit_final_media_history import check, sha

cz, geo, history, sb = legacy.cz, legacy.geo, legacy.history, legacy.sb
ass, old, hub = edit.ass, edit.coverage.old, edit.ass.hub
OUT = "native416_silent_sources_v398_20261213"
GROUPS = {16: "ac4002", 17: "ac4004", 18: "ac4003", 29: "ac0001", 30: "ac0002",
          31: "ac0003", 32: "ac0004", 34: "ac4001"}


def inputs(root, pins, groups):
    primary, index = ass.indexes(root, pins)
    rows, = geo.readback(root, pins, old.OUT, edit.coverage.bg.states.V370, ["FIRST_WATCH.csv"])
    playlist = root/hub.HUB/old.NAME
    check(len(rows) == 25 and playlist.read_bytes() == hub.playlist([dict(q, group=int(q["group"])) for q in rows]),
          "unexpected first watch list")
    history.link(pins, playlist)
    queue = {}
    for number, family in groups.items():
        q, = [x for x in rows if int(x["group"]) == number]
        media, = [x for x in index if x["family"] == family]
        check(media == primary[number-1] and q == dict(media, group=str(number)) and
              q["edition"] in ("none", "material") and q["audio_profile"] in ("silent", "no_bgm") and
              q["human_status"] == "HUMAN_PLAYBACK_REQUIRED" and q["automatic_qa"] == "PASSED" and
              q["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES" and
              Path(q["review_file"]).samefile(q["source_file"]), "different single-file review group")
        record = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
        if "media" in record:
            m, = record["media"]
            check(m["sha256"] == q["sha256"] and m["edition"] == q["edition"], "different production item")
        elif "artifacts" in record:
            check(record["artifacts"]["video_none"]["sha256"] == q["sha256"], "old ready record")
        else:
            m, = record["outputs"]
            check(m["sha256"] == q["sha256"], "output not in verification")
        queue[number] = q, record
    hosts, layers = geo.readback(root, pins, cz.sc.OUT, cz.V320, ["HOSTS.csv", "LAYERS.csv"])
    sources = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", cz.sc.BINDINGS)
    return queue, hosts, layers, sources


def proposal(record, pins):
    if "source_evidence" in record:
        ref = record["source_evidence"]
        record = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    path = Path(__file__).resolve().parent/"series_proposals"/Path(record["plan_path"]).name
    return geo.pinned(pins, path, record["plan_file_sha256"])


def probe(path, digest, count, pins):
    report = legacy.dual.probe(path, count)
    pcm = legacy.br.clock.audio(path)
    check(report["sha256"] == digest and len(pcm) >= count*1600 and not pcm.any(), "unexpected media or audio")
    pins[str(path)] = digest
    return report


def bounded(g, host, layers, frames):
    """Compute the old request and material-only lengths, independently of the decoded match."""
    cut, n = int(host["cut_frames"]), int(host["frames"])
    check(host["role"] == "primary" and host["status"] == "STRUCTURAL_KEY" and
          host["calls"] == host["start"] == host["cut_offset"] == "0" and len(layers) == int(host["layers"]) and
          json.loads(host["fields"]) == [0, n-1]*3+[-1] and
          json.loads(host["flags"]) == [0, {17: 3, 31: 4}.get(g, 2), 1] and
          int(host["loop"]) == (105 if g == 17 else 0), "different parent key")
    check(cut <= n and (g == 34 or cut == frames), "parent cut mismatch")
    end, spans = 0, []
    for layer in layers:
        a, b, length = (int(layer[key]) for key in ("first", "end", "source_frames"))
        check(layer["event"] == host["event"] and layer["host"] == host["host"] and
              layer["source"] == layer["authored"] and a == end and 0 < b-a == int(layer["layout_frames"]) <= length
              and (layer["width"], layer["height"], layer["opacity"], layer["blend"]) == ("416", "232", "1.0", "0"),
              "changed movie range or transform")
        take = length if g == 34 else min(b, cut)-a
        check(take > 0, "empty editorial section")
        spans.append(take)
        end = b
    check(n == end and sum(spans) == frames and
          sum(int(z["source_frames"]) for z in layers) == frames + (g == 18), "source coverage")
    return spans


def archive(pins, package):
    conf = geo.pinned(pins, sb.PLAN, sb.PLAN_SHA)
    path = Path(conf["cri"])
    if package == "main":
        idx = conf["inputs"]["index"]
        file = Path(idx["path"])
        history.link(pins, file, idx["sha256"])
    else:
        check(package == "patch", "unknown archive")
        path = path.parent.parent/"Unpacked_patch"/"cri2.bin"
        file = path.with_name("cri2_add.bin")
        history.link(pins, file, sb.PATCH_INDEX)
    return path, sb.media.cri.read_offsets(path, file)


def raw(fh, offsets, package, q):
    name, idx = q["identity"].split(":")
    check(name == package, "archive mismatch")
    a, b = sb.media.cri.slice_bounds(offsets, int(idx))
    check(a == int(q["offset"]) and b-a == int(q["size"]), "wrong source interval")
    fh.seek(a)
    buf = fh.read(b-a)
    check(len(buf) == b-a and all(q[k] == v for k, v in sb.fingerprint(buf).items()), "changed raw media")
    return buf


def blocks(yuv):
    return yuv[:, :legacy.Y].reshape(-1, 58, 4, 104, 4).sum(axis=(2, 4), dtype=np.int16).reshape(len(yuv), -1)


def distance(x, y):
    return np.abs(x-y).mean(axis=1)/16


def comparisons(source, converted, output):
    check(source.shape == converted.shape == output.shape and len(output) >= 2, "unaligned comparison")
    a, b, c = [blocks(z) for z in (source, converted, output)]
    transitions = distance(a[1:], a[:-1])
    err = distance(a, c)
    left, right = distance(a[:-1], c[1:])-err[1:], distance(a[1:], c[:-1])-err[:-1]
    strong = transitions >= 1.5
    def same(data):
        return (data[1:] == data[:-1]).all(1)
    repeated = same(source)
    old_loss = ~repeated & same(converted)
    current_loss = ~repeated & same(output)
    return dict(edges=int(strong.sum()), weak=int((~strong).sum()),
                ambiguous=int((strong & ((left <= 0) | (right <= 0))).sum()),
                peak_mae=round(float(err.max()), 8), converted_peak=round(float(distance(b, c).max()), 8),
                identical_to_converted=np.array_equal(converted, output),
                source_equal=int(repeated.sum()), converted_collapsed=int(old_loss.sum()),
                current_collapsed=int(current_loss.sum()),
                max_collapsed_step=round(float(transitions[current_loss].max(initial=0)), 8),
                collapsed_at=json.dumps((np.flatnonzero(current_loss)+1).tolist()))


def extension(current, candidate, tail):
    check(len(candidate) == len(current)+1 and np.array_equal(candidate[:-1], current) and len(tail) == 2,
          "not an exact decoded extension")
    a, b = blocks(tail), blocks(candidate[-2:])
    scores = [round(float(distance(a[i:i+1], b[j:j+1])[0]), 8) for i, j in ((0, 0), (1, 0), (0, 1), (1, 1))]
    check(scores[0] < scores[1] and scores[3] < scores[2], "tail mapping ambiguous")
    return scores


def retained(record, pins, current, raw_tail, key):
    plan = proposal(record, pins)
    policy, = [x for x in plan["authority"] if x["role"] == "parent_cut_boundary_authority"]
    rule = geo.pinned(pins, Path(policy["path"]), policy["sha256"])
    chapter, = plan["editions"][0]["sources"]
    check(rule["decision"] == "PARENT_CUT_EXACT_OUTPUT_IS_1300_VIDEO_FRAMES" and
          rule["event"] == chapter["event"] == "ac4003_001" and
          (chapter["input_video_frames"], chapter["video_frames"]) == (1301, 1300), "different trim")
    p = Path(chapter["path"])
    report = probe(p, chapter["sha256"], 1301, pins)
    data = legacy.decode(p, 1301)
    scores = extension(current, data, raw_tail)
    return dict(group=18, event=rule["event"], path=str(p), sha256=report["sha256"], frames=1301,
                source="main:3844", ordinal=253, native_pair=key, same_prefix_frames=len(current),
                last_pair_mae=scores, pts=report["pts"]["pts_sha256"], parent_frames=1300,
                use="EDITORIAL_SOURCE_ONLY", approved=False, release=False)

def audit(root):
    pins = {}
    queue, hosts, layers, rows = inputs(root, pins, GROUPS)
    path, offsets = archive(pins, "main")
    results, groups, unused, seen = [], [], [], {}
    with path.open("rb") as fh:
        for g, family in GROUPS.items():
            item, record = queue[g]
            count = int(item["frame_count"])
            host, = [x for x in hosts if x["family"] == family]
            order = sorted((x for x in layers if x["family"] == family), key=lambda x: int(x["first"]))
            spans = bounded(g, host, order, count)
            src = geo.keyed([x for x in rows if x["owner"] == family], "identity")
            check(len(src) == len(order) and set(src) == {x["identity"] for x in order}, "missing or reused layer")
            video = Path(item["review_file"])
            report = probe(video, item["sha256"], count, pins)
            final = legacy.decode(video, count)
            if g == 34:
                check([x["sha256"] for x in record["sources"]] ==
                      [src[x["identity"]]["mp4_sha256"] for x in order], "different material order")
            if g in (29, 30, 31, 32):
                plan = proposal(record, pins)
                parts = plan["editions"][0]["sources"]
                check(plan["family"] == family and len(parts) == len(order) and all(
                      part["source_identities"] == [f'cri:{x["identity"]}/z2d:{x["host"]}:movie:{i}']
                      and part["video_frames"] == spans[i] for i, (x, part) in enumerate(zip(order, parts))),
                      "different scene order")
            cursor = 0
            for x, n in zip(order, spans, strict=True):
                ref = src[x["identity"]]
                check(ref["name"] == x["source"] and ref["frames"] == x["source_frames"], "source name drift")
                a, pairs = legacy.source(raw(fh, offsets, "main", ref), int(ref["frames"]))
                for k in pairs:
                    check(seen.setdefault(k, ref["identity"]) == ref["identity"], "cross-source repeat")
                original = Path(ref["path"])
                history.link(pins, original, ref["mp4_sha256"])
                b = legacy.decode(original, len(a))
                proof = comparisons(a[:n], b[:n], final[cursor:cursor+n])
                if n != len(a):
                    check(g == 18 and len(a)-n == 1 and ref["identity"] == "main:3844" and
                          pairs[-1] not in pairs[:-1], "unexpected missing frame")
                    unused.append(retained(record, pins, final, a[-2:], pairs[-1]))
                results.append(dict(group=g, family=family, identity=x["identity"], name=ref["name"],
                                    source=str(path), offset=ref["offset"], size=ref["size"],
                                    raw_sha256=ref["raw_sha256"], pair_hash=cz.inv.bc.fingerprint(pairs),
                                    source_frames=len(a), distinct=len(set(pairs)), start=cursor, end=cursor+n,
                                    layout_start=x["first"], layout_end=x["end"], converted=str(original), **proof))
                cursor += n
            check(cursor == count, "movie length")
            groups.append(dict(group=g, family=family, edition=item["edition"], path=str(video),
                               sha256=item["sha256"], host=host["host"], mode=json.loads(host["flags"])[1],
                               frames=count, parent=int(host["cut_frames"]), scene=int(host["frames"]),
                               sources=len(src), decoded_sha256=sha(final), pts=report["pts"]["pts_sha256"],
                               audio_silent=True, observed=False, approved=False))
            del final, a, b
    def total(k):
        return sum(x[k] for x in results)
    check(len(unused) == 1 and len(results) == 25 and total("source_frames") == 10152 and
          sum(g["frames"] for g in groups) == 10151 and not total("ambiguous"), "unexpected scope or neighbor")
    summary = dict(groups=len(groups), sources=len(results), raw_frames=total("source_frames"),
                   review_frames=10151, source_pairs=len(seen), cross_source_repeats=0,
                   strong_edges=total("edges"), weak_edges=total("weak"), ambiguous=total("ambiguous"),
                   converted_collapses=total("converted_collapsed"), review_collapses=total("current_collapsed"),
                   max_collapsed_step=max(x["max_collapsed_step"] for x in results),
                   exact_converted_sections=total("identical_to_converted"), source_only=1,
                   review_changes=0, media_changes=0, approved=False)
    return legacy.br.speech.previous.policy.outputs(summary, pins, GROUPS=groups, SECTIONS=results, EXTENSION=unused)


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
