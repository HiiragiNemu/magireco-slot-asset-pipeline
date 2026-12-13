"""Compare the two patch collections with all original named slices and caller sites."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_silent_sources as silent
from .audit_final_media_history import check, sha

geo, legacy, cz, history = silent.geo, silent.legacy, silent.cz, silent.history
OUT = "native416_patch_presentation_v399_20261213"
GROUPS = {20: "ac8005", 21: "ac7118"}


def decode_pair(data, n):
    streams, audio = cz.old.elementary(data, n)
    def decode(key):
        buf = subprocess.check_output([*cz.old.FF, "-xerror", "-f", "mpegvideo", "-i", "pipe:0",
                                       "-fps_mode", "passthrough", "-pix_fmt", "yuv420p",
                                       "-f", "rawvideo", "-"], input=streams[key], timeout=45)
        return np.frombuffer(buf, np.uint8).reshape(n, legacy.Y*3//2)
    color = decode(b"@SFV")
    mask = decode(b"@ALP")[:, :legacy.Y]
    pairs = [sha((sha(x)+sha(y)).encode("ascii")) for x, y in zip(color, mask, strict=True)]
    return legacy.flip(color, legacy.W, legacy.H), pairs, int((mask.min(1) == 255).sum()), audio


def read_frames(stream, frames):
    n = frames*legacy.Y*3//2
    packet = stream.read(n)
    check(len(packet) == n, "truncated picture stream")
    return np.frombuffer(packet, np.uint8).reshape(frames, -1)


def classify(ref, selected, site_list, held, alias):
    identity = ref["identity"]
    callers = {s["family"] for s in site_list}
    if identity in selected:
        check(ref["owner"] in callers and identity not in held and identity not in alias, "unsupported selection")
        return "IN_REVIEW"
    if identity in alias:
        check(alias[identity] in selected and ref["owner"] in callers and identity not in held, "unbound alias")
        peer = selected[alias[identity]]
        check(all(ref[k] == peer[k] for k in ("raw_sha256", "mp4_sha256", "frames")), "alias differs")
        return "SAME_MEDIA_SEPARATE_CALL"
    if identity in held:
        check(not site_list, "new direct reference")
        return held[identity]["reason"]
    check(callers and ref["owner"] not in callers, "unaccounted direct source")
    return "EXTERNAL_CALLER_ONLY"


def selected_map(g, q, record, pins, src, layers):
    plan = silent.proposal(record, pins)
    proof, = plan["authority"]
    data = geo.pinned(pins, Path(proof["path"]), proof["sha256"])
    check(data["family"] == plan["family"] == q["family"] and
          int(q["frame_count"]) == plan["expected_total_video_frames"] == data["expected_total_video_frames"],
          "different chapter plan")
    edition, = plan["editions"]
    auth = data["canonical_timeline" if g == 20 else "source_timeline"]
    check(q["edition"] == edition["edition"] and len(edition["sources"]) == len(auth), "edition mismatch")
    alias = {}
    if g == 20:
        pair, = data["binary_aliases"]
        check(pair["sha256"] == src[pair["alias"]]["mp4_sha256"], "alias SHA")
        alias[pair["alias"]] = pair["canonical"]
    else:
        prior = record["source_evidence"]
        prev, = geo.pinned(pins, Path(prior["path"]), prior["sha256"])["outputs"]
        check(record["checks"]["material"]["previous_sha256"] == prev["sha256"], "previous material binding")
    active = geo.keyed([x for x in layers if x["family"] == q["family"] and x["width"] == "416"], "identity")
    chosen = {}
    for j, (p, item) in enumerate(zip(edition["sources"], auth, strict=True)):
        k, = p["source_identities"]
        x = active[k]
        check(j == p["order"] == item["order"] and k == item["source_identity"] and k not in chosen and
              item["event"] == p["event"] == x["event"] and x["source"] == src[k]["name"] and
              p["sha256"] == src[k]["mp4_sha256"] and
              p["video_frames"] == int(x["end"])-int(x["first"]) == int(src[k]["frames"]) ==
              item.get("frames", item.get("video_frames")) and (x["blend"], x["height"], x["opacity"]) ==
              ("0", "232", "1.0") and x["status"] == "STRUCTURAL_KEY", "different layer or chapter")
        history.link(pins, Path(p["path"]), p["sha256"])
        chosen[k] = src[k]
    check(set(active) == set(chosen) | set(alias) and len({s["raw_sha256"] for s in chosen.values()}) ==
          len(chosen), "alias or selection scope")
    return chosen, alias


def run_length(a, b):
    """Longest exact consecutive decoded-pair match; do not count unordered shared frames as a run."""
    previous = [0]*(len(b)+1)
    size, first, second = 0, None, None
    for i, x in enumerate(a):
        next_row = [0]*(len(b)+1)
        for j, y in enumerate(b):
            if x == y:
                n = next_row[j+1] = previous[j]+1
                if n > size:
                    size, first, second = n, i+1-n, j+1-n
        previous = next_row
    return size, first, second


def intersections(keys, chosen):
    memberships = defaultdict(set)
    for k, values in keys.items():
        for key in values:
            memberships[key].add(k)
    shared = Counter()
    for names in memberships.values():
        for a in names:
            for b in names:
                if a < b:
                    shared[a, b] += 1
    rows = []
    for (a, b), count in sorted(shared.items()):
        n, i, j = run_length(keys[a], keys[b])
        rows.append(dict(left=a, right=b, shared_distinct=count, run=n, first=i, second=j,
                         both_in_review=a in chosen and b in chosen, same_sequence=keys[a] == keys[b]))
    return rows


def audit(root):
    pins = {}
    queue, _, layers, rows = silent.inputs(root, pins, GROUPS)
    sites, held = geo.readback(root, pins, cz.arc.OUT, cz.V345, ["SITES.csv", "NO_DIRECT_MAIN.csv"])
    sites_by_source = defaultdict(list)
    for site in sites:
        if site["owner"] in GROUPS.values():
            sites_by_source[site["identity"]].append(site)
    held = geo.keyed([x for x in held if x["owner"] in GROUPS.values()], "identity")
    path, offsets = silent.archive(pins, "patch")
    all_keys, all_selected, proof, programs, checks = {}, {}, [], [], []
    with path.open("rb") as fh:
        for g, family in GROUPS.items():
            q, record = queue[g]
            src = geo.keyed([x for x in rows if x["owner"] == family], "identity")
            chosen, alias = selected_map(g, q, record, pins, src, layers)
            all_selected.update(chosen)
            video = Path(q["review_file"])
            count = int(q["frame_count"])
            report = silent.probe(video, q["sha256"], count, pins)
            cursor = 0
            cmd = [*cz.old.FF, "-xerror", "-i", str(video), "-map", "0:v:0", "-fps_mode", "passthrough",
                   "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
                try:
                    for k in [*chosen, *sorted(src.keys()-chosen.keys())]:
                        ref = src[k]
                        n = int(ref["frames"])
                        role = classify(ref, chosen, sites_by_source[k], held, alias)
                        a, keys, opaque, audio = decode_pair(silent.raw(fh, offsets, "patch", ref), n)
                        all_keys[k] = keys
                        s = set(keys)
                        p = Path(ref["path"])
                        history.link(pins, p, ref["mp4_sha256"])
                        if k in chosen:
                            check(opaque == n, "opaque-only trace")
                            output = read_frames(proc.stdout, n)
                            converted = legacy.decode(p, n)
                            measures = silent.comparisons(a, converted, output)
                            checks.append(dict(group=g, identity=k, start=cursor, end=cursor+n,
                                               decoded_sha256=sha(output), **measures))
                            cursor += n
                            del output, converted
                        proof.append(dict(group=g, identity=k, name=ref["name"], decision=role,
                                          peer=alias.get(k, ""), package=str(path), offset=ref["offset"],
                                          size=ref["size"], raw_sha256=ref["raw_sha256"], frames=n, opaque=opaque,
                                          audio_chunks=audio, distinct_pairs=len(s), pairs=cz.inv.bc.fingerprint(keys),
                                          callers="|".join(sorted({x["family"] for x in sites_by_source[k]})),
                                          sites=len(sites_by_source[k])))
                        del a
                    check(not proc.stdout.read(1) and proc.wait(timeout=30) == 0 and cursor == count, "film length")
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=30)
            programs.append(dict(group=g, family=family, sha256=q["sha256"], path=str(video), frames=count,
                                 sections=len(chosen), pts=report["pts"]["pts_sha256"], silent=True, approved=False))
    check(len(proof) == len(all_keys) == 75 and len(held) == 21 and len(checks) == 52 and
          sum(x["frames"] for x in programs) == 18024, "denominator changed")
    overlaps = intersections(all_keys, all_selected)
    used = {key for k in all_selected for key in all_keys[k]}
    for x in proof:
        seq = all_keys[x["identity"]]
        x["positions_not_in_selected"] = sum(p not in used for p in seq)
        x["pairs_not_in_selected"] = len(set(seq)-used)
    def total(field):
        return sum(x[field] for x in checks)
    unmatched = {y for seq in all_keys.values() for y in seq} - used
    summary = dict(groups=2, named_sources=len(proof), raw_frames=sum(x["frames"] for x in proof),
                   sections=len(checks), first_watch_frames=18024, selected_distinct_pairs=len(used),
                   outside_pairs=len(unmatched), caller_sites=sum(x["sites"] for x in proof),
                   decisions=dict(Counter(x["decision"] for x in proof)), exact_sections=total("identical_to_converted"),
                   strong_edges=total("edges"), weak_edges=total("weak"), ambiguous=total("ambiguous"),
                   max_mae=max(x["peak_mae"] for x in checks), collapsed_in_review=total("current_collapsed"),
                   max_collapsed_step=max(x["max_collapsed_step"] for x in checks),
                   overlap_pairs=len(overlaps), longest_selected_run=max(
                       (x["run"] for x in overlaps if x["both_in_review"]), default=0),
                   release=False, review_changes=0, media_changes=0)
    return legacy.br.speech.previous.policy.outputs(summary, pins, GROUPS=programs, SOURCES=proof, SECTIONS=checks,
                                                   OVERLAPS=overlaps)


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
