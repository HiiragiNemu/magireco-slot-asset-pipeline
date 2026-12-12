"""Reconcile authored MovieLayer spans with Movie records, source tails and v23."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from elftools.elf.elffile import ELFFile
import numpy as np

from . import audit_native416_archive_index as index
from . import audit_native416_source_bindings as bindings
from . import build_ac4001_standby_material as material
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_unequal_spans_v348_20261213"
UNEVEN = "7C514E3BE04CAB57496B66B38BEEC9367DE7BED561CA503A4AAB5460736BBE1F"
HOSTS = "43237581B19B7B3EEB3895F57BED6880689AAE1CFF3994FDA2A34E4C3B1149CD"
SCHEDULE = "589137B7B32ADD22165DCFE208D3CEEB8A80C74386390FF22AAFE2D6C57B5C3E"
REPLAY = "BD800196ED2567AEE80D201191963D10BFC2673EFF5E9F26423227822002BF26"
RENDER = "57116D81601C0C9B151A08473FCA09F7F0C70B9502C6420E36F4965252E26DDE"
SOURCE_PLAN = "D5465F8EC2E98B1EDF48E2CBE153A671B51D8377CC5D499352E49E1D3E06D835"
EVENTS = "56D9527E2D6C5D84EE484619CFD553DC09D24B47005E112A7F3DDCD1023D6528"
CODE = {(0x435378C, 0x43537F0): "6E35D5CF92F778E35A12F99C251D04A1517FA6F1BC400DB38FC12810651919E2",
        (0x4353B78, 0x4353B8C): "D5F65B789139B96B0678DD1F3AC59115B08E55CBC0C829CEB882BA9E530DB826"}
sc = index.sc


def movie_span(layer, parent, records):
    # Match ID, never the first same-name resource. DecodeFrame subtracts
    # Movie.start on the no-remap branch. It does not prove decoder EOF behavior.
    matches = [x for x in records if x["movie_element_id"] == int(layer["element"], 16)]
    check(len(matches) == 1, "ambiguous movie element")
    movie = matches[0]
    first, end = movie["start_frame"], movie["end_frame_inclusive"] + 1
    shift = int(parent["start"])
    check(movie["movie_name"] == layer["source"]+".dgm" and movie["time_remap_frame"] == 0x7ffffff
          and movie["movie_flag"] == 0 and parent["status"] == layer["status"] == "STRUCTURAL_KEY"
          and (first+shift, end+shift) == (int(layer["first"]), int(layer["end"]))
          and 0 <= first < end <= int(parent["frames"]) and end-first == int(layer["layout_frames"]),
          "movie/layer disagreement or remapping")
    n = int(layer["source_frames"])
    check(n > 0 and n != end-first, "expected unequal extent")
    return dict(local_first=first, local_end=end, source_frames=n, requested=end-first,
                source_only=max(0, n-(end-first)), past_eof=max(0, (end-first)-n),
                parent_loop=int(parent["loop"]), exceeds_parent=end+shift > int(layer["cut_frames"]))


def collect(root, pins):
    refs = pinned(pins, root/index.release.CENSUS/"SUMMARY.json", index.hosts.CENSUS)["inputs"]
    binary = Path(refs["binary"]["path"])
    history.link(pins, binary, refs["binary"]["sha256"])
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        for (a, b), digest in CODE.items():
            stream.seek(next(elf.address_offsets(a, b-a)))
            check(sha(stream.read(b-a)) == digest, "Movie decode code changed")
    direct = pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    with ZipFile(direct["apk"]) as apk:
        data, offsets = (apk.read("assets/"+m+".bin") for m in ("z2d", "z2d_add"))
    check(sha(data) == direct["members"]["z2d"] and sha(offsets) == direct["members"]["z2d_add"], "Z2D drift")
    z = sc.cb.z2
    stems = {n: i for i, n in enumerate(z.read_native_relative_name_table(binary, z.NAME_TABLE_OFFSET, z.NAME_COUNT))}
    host_rows = pinned(pins, root/sc.OUT/"HOSTS.csv", HOSTS)
    movies = pinned(pins, root/sc.OUT/"LAYERS.csv", index.hosts.digest.LAYERS)
    unequal = pinned(pins, root/index.OUT/"UNEQUAL_SPANS.csv", UNEVEN)
    groups, cache, by_site, out = defaultdict(list), {}, {}, []
    for x in host_rows:
        groups[x["event"], x["scene"], x["host"], x["address"]].append(x)
    for x in unequal:
        key = (x["family"], x["scene"], x["host"], x["identity"], x["first"], x["end"], x["byte_position"])
        check(key not in by_site, "non-unique site")
        by_site[key] = x
    for m in movies:
        if (m["width"], m["height"]) != ("416", "232") or m["source_frames"] == m["layout_frames"]:
            continue
        name = m["host"]
        parent, = groups[m["event"], m["scene"], name, m["address"]]
        x = by_site.pop((m["family"], m["scene"], name, m["identity"], m["first"], m["end"], m["address"]))
        if name not in cache:
            a, b = struct.unpack_from("<II", offsets, stems[name]*4)
            chunk = data[a:b]
            hd = sc.mv.parse_z2d_header(chunk)
            tables = sc.mv.parse_pubroot_movie_resource_tables(chunk, z2d_version=hd["version"])
            cache[name] = (sha(chunk), hd, [item for t in tables for item in t["resources"]])
        digest, hd, resources = cache[name]
        check(parent["sha256"] == digest == x["host_sha256"] and hd["filename"] == name+".z2d"
              and hd["frame_rate"] == 30 and hd["scene_loop_frame"] == int(parent["loop"])
              and hd["scene_frame_count"] == int(parent["frames"]), "clock drift")
        out.append(dict(family=m["family"], event=m["event"], key=x["event_key"], host=name,
                        host_sha256=digest, source=m["source"], identity=m["identity"], element=m["element"],
                        **movie_span(m, parent, resources)))
    check(not by_site and len(out) == 263 and len(cache) == 16, "not all mismatches were classified")
    return out


def channels(file, item):
    file.seek(int(item["offset"]))
    data = file.read(int(item["size"]))
    check(sha(data) == item["raw_sha256"], "raw CRI drift")
    raw = bindings.elementary(data)
    check(sha(raw[b"@SFV"]) == item["color_sha256"] and sha(raw[b"@ALP"]) == item["alpha_sha256"],
          "elementary stream mismatch")
    n = int(item["frames"])
    rgb = np.frombuffer(bindings.decode(raw[b"@SFV"], "rgb24"), "u1").reshape(n, 232, 416, 3)
    alpha = np.frombuffer(bindings.decode(raw[b"@ALP"], "gray"), "u1").reshape(n, 232, 416)
    return rgb, alpha


def controls(pins, cases, lookup):
    results = {}
    plan = pinned(pins, bindings.PLAN, bindings.PLAN_SHA)
    with Path(plan["cri"]).open("rb") as fh:
        for row in cases:
            identity, n = row["identity"], row["requested"]
            if identity in results:
                check(results[identity]["request"] == n, "inconsistent prefix")
                continue
            item = lookup[identity]
            check(item["name"] == row["source"] and identity.startswith("main:"), "wrong source")
            color, alpha = channels(fh, item)
            first = n if n < len(color) else 0
            c, a = color[first:], alpha[first:]
            if row["family"] == "ac1101":
                check(not np.any(c) and a.max() <= 3, "title tail needs additional review")
            else:
                check(a.min() == 255, "non-opaque held or omitted tail")
            results[identity] = dict(identity=identity, name=item["name"], request=n,
                                     raw_sha256=item["raw_sha256"], tested_from=first, tested_to=len(color),
                                     rgb_max=int(c.max()), alpha_min=int(a.min()), alpha_max=int(a.max()),
                                     distinct_rgba=len({sha(x.tobytes()+y.tobytes()) for x, y in zip(c, a)}))
    return list(results.values()), str(plan["cri"])


def validate_cases(root, pins, rows):
    hub = root/"manual_review_native416_authoritative_longforms"
    release = hub/"releases"/index.release.fix.RELEASE
    check((hub/"CURRENT_REVIEW").samefile(release), "review target changed")
    current = pinned(pins, release/"HUMAN_REVIEW_INDEX.json", index.release.INDEX)
    reviewed = {x["family"]: x for x in current if x["edition"] in ("none", "material")}
    cases = [x for x in rows if x["family"] in reviewed]
    check(Counter(x["family"] for x in cases) == {"ac0915": 2, "ac4001": 2, "ac1101": 4, "ac1104": 1},
          "revisit active scope")
    proofs = {}
    for family in sorted({x["family"] for x in cases}):
        x = reviewed[family]
        history.link(pins, Path(x["review_file"]), x["sha256"])
        proofs[family] = pinned(pins, Path(x["evidence_path"]), x["evidence_sha256"])
    raw = index.keyed(pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv",
                             sc.BINDINGS), "identity")
    diagnostics, source = controls(pins, cases, raw)
    origin = root/"native416_ac1101_dual_stream_comparison_v329_20261213"
    schedule = pinned(pins, origin/"SCHEDULE.csv", SCHEDULE)
    check((origin/"ac1101_v329_comparison__none.mp4").samefile(reviewed["ac1101"]["review_file"]),
          "title version mismatch")
    narratives = root/"no_bgm_editions_v182_ac0915_exhaustive_native416_20260824"/"manifests"
    series = pinned(pins, narratives/"PRODUCTION_MANIFEST.json", SOURCE_PLAN)
    layers = pinned(pins, narratives/"EVENT_MANIFESTS.json", EVENTS)["ac0915_007"]["layers"]
    clips = sorted(layers, key=lambda x: x["event_start_frame"])
    check(series["complete_presentation_aliases"]["ac0915_021"] == "ac0915_007"
          and [(x["event_start_frame"], x["frame_policy"]["consumed_source_frames"],
                x["source"]["sha256"]) for x in clips] ==
          [(0, 200, raw["main:2292"]["raw_sha256"]), (200, 40, raw["main:2293"]["raw_sha256"])],
          "alias or loop transition mismatch")
    chapters = {x["event"]: x for x in proofs["ac0915"]["chapters"]}
    check("ac0915_021" not in chapters and chapters["ac0915_007"]["start_frame"] == 2271
          and chapters["ac0915_007"]["end_frame_exclusive"] == 2511, "wrong alias disposition")
    mat = proofs["ac4001"]
    combined = []
    for x in mat["sources"]:
        history.link(pins, Path(x["path"]), x["sha256"])
        combined.extend(material.frame_hashes(Path(x["path"]), x["frames"]))
    check(len(combined) == 1219 and combined == material.frame_hashes(Path(reviewed["ac4001"]["review_file"]), 1219),
          "material sequence not exact")
    original = root/"no_bgm_editions_v126_ac1104_exhaustive_authoritative_20260824"/"_event_clean_visuals"
    manifest = pinned(pins, original/"ac1104_016"/"render_manifest.json", RENDER)
    background = manifest["source_composition_contract"]["clips"][2]
    replay = pinned(pins, root/"native416_overlay_cadence_v346_20261213"/"CHAPTERS.csv", REPLAY)
    chapter, = [x for x in replay if x["event"] == "ac1104_016"]
    for x in cases:
        f = x["family"]
        if f == "ac1101":
            slot, = [c for c in schedule if c["event"] == x["event"] and c["identity"] == x["identity"]]
            check((int(slot["first"]), int(slot["end"]), x["source_frames"]) == (0, 60, 150), "title")
            action = "AUTHORED_TITLE_PREFIX_ONLY"
        elif f == "ac0915":
            check(x["source_only"] == 11 and x["parent_loop"] == x["requested"] == 200
                  and x["identity"] == "main:2292", "Magius seam")
            action = "200_THEN_SEPARATE_LP_40_ALIAS_ONCE"
        elif f == "ac4001":
            slot, = [c for c in mat["evidence"]["half_open_intervals"] if c["name"] == x["source"]]
            check(slot["source_only_tail_frames"] == 10 and x["exceeds_parent"]
                  and slot["material"][1]-slot["material"][0] == 250, "material tail lost")
            action = "MATERIAL_CONTAINS_FULL_250_NOT_SESSION"
        else:
            check(x["past_eof"] == 18 and x["parent_loop"] == 121 and x["requested"] == 23
                  and background["source_frame_contract"] == "short_loop_asset_presented_once_then_final_frame_held"
                  and background["source_sha256"] == raw[x["identity"]]["mp4_sha256"]
                  and int(chapter["first"]) == 3428 and int(chapter["different"]) == 68, "revival clock")
            action = "HOLD_DECODER_EOF_AND_OVERLAY_CADENCE"
        x["assessment"] = action
    return cases, diagnostics, source


def audit(root):
    pins = {}
    rows = collect(root, pins)
    current, diagnostics, source = validate_cases(root, pins, rows)
    summary = dict(checked=len(rows), groups=len({x["family"] for x in rows}),
                   identities=len({x["identity"] for x in rows}), shorter_layout=sum(x["source_only"] > 0 for x in rows),
                   past_eof=sum(x["past_eof"] > 0 for x in rows), review=Counter(x["assessment"] for x in current),
                   scope="No-remap Movie request indices only, not engine playback beyond EOF or approved footage.",
                   review_changed=False, approval=False)
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(
                dict(pins=pins, main=source, instructions={hex(a): d for (a, _), d in CODE.items()})),
            "SITES.csv": history.csv_bytes([{k: v for k, v in x.items() if k != "assessment"} for x in rows]),
            "CURRENT.csv": history.csv_bytes(current), "TAILS.csv": history.csv_bytes(diagnostics)}


if __name__ == "__main__":
    index.hosts.story.cli.run_cli(__doc__, OUT, audit)
