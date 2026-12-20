"""Distinguish parent-bound native416 glyph text, empty pages and sound labels, without rendering."""
import argparse
from collections import Counter
from pathlib import Path

from . import audit_ac0404_subtitle_layout as layout
from .audit_final_media_history import check, sha

geo, fam, gap = layout.geo, layout.fam, layout.gap
OUT = "native416_caption_origins_v472_20261216"
V320 = "98471737118648D1548099B7599E5C4BCD93FDD22DA79BD40E497B705D8CC436"
V451 = "7CE08E3DD9F32CE36C30509A92176C44BFCF382C27C77F7E4211CACF2D92E346"
CALLS = "D7C830302197CFEB88679E6E32E5F5C70D1F01E1D9E766ED735ABCD4A538AFD3"
V471 = "B51BE14D4FE29C4DCEF8DA0320B8F2ACE5C5BDFD8650BD7AF87C9D1303CC81D3"
REGISTRY = "native416_draw_inventory_v451_20261215"
EMPTY = "<"+gap.BLANK+">"


def clean(text):
    return " ".join(text.split())


def field(raw, label):
    """Only supported for this bound caption subset. Keep punctuation and original spacing."""
    expected = int(bool(label))
    head, sep, tail = raw.partition(b"reqSound")
    check(raw.count(b"reqSound") == expected and bool(sep) == bool(label), "callback presence")
    if label:
        data = label.encode()
        check(0 < len(data) < 256 and tail.startswith(b"\0\1\3"+bytes([len(data)])+data), "sound label drift")
    key = bytes([48, 0, 0, expected, 0])
    check(head.count(key) == 1, "ambiguous text marker")
    start = head.index(key)+len(key)
    value, zero, rest = head[start:].partition(b"\0")
    check(value and zero and rest, "unterminated text field")
    return value.decode("utf-8"), start


def assess(raw, cat, label):
    text, offset = field(raw, label)
    observed = clean(text)
    old = cat["display_text"]
    dep = cat["glyph_characters_unique"]
    n = int(cat["glyph_dependency_count"])
    check(n == len(dep) and (text == EMPTY) == (n == 0), "ambiguous glyph evidence")
    if n:
        check(set(observed.replace(" ", "")) == set("".join(dep.split())), "character set mismatch")
        if old == text:
            kind = "EXACT"
        elif clean(old) == observed:
            kind = "SPACE_ONLY"
        elif not label and not old and observed == "……":
            kind = "OMITTED_ELLIPSIS"
        elif label and old == label.split("_")[-1].removesuffix("-"):
            kind = "LABEL_OVERRIDES_GLYPHS"
        else:
            kind = "TEXT_DIFFERENCE"
    elif old != gap.BLANK:
        check(label and old == label.split("_")[-1].removesuffix("-"), "unexplained zero-glyph text")
        kind = "LABEL_IN_CATALOG"
    else:
        kind = "LABEL_ONLY" if label else "EMPTY_NO_CALL"
    return dict(origin=kind, glyphs=n, field_offset=offset, text=text if n else "", catalog=old,
                label=label, open_suffix=label.endswith("-"), glyph_text=bool(n),
                needs_wording_evidence=bool(label) and not n,
                use_catalog_as_verbatim=kind == "EXACT")


def inputs(root, pins):
    families, hosts = geo.readback(root, pins, "native416_scene_clocks_v320_20261213", V320,
                                   ["FAMILIES.csv", "HOSTS.csv"])
    scope, ready = geo.readback(root, pins, REGISTRY, V451, ["FAMILY_SCOPE.csv", "FIRST_WATCH.csv"])
    index = geo.keyed(scope, "family")
    check(len(index) == 116 and set(index) == set(geo.keyed(families, "family")) and
          len(hosts) == 14244, "scope drift")
    bound = [dict(family=z["family"], event=z["event"], host=z["host"], sha256=z["sha256"],
                  source="V320", clock="EVENT_LOCAL", role=z["role"], status=z["status"], first=z["start"],
                  key_offset=z["key_offset"], calls=z["calls"], request="") for z in hosts if z["host"].startswith("cap")]
    # Group 39 used the 7109 hosts in the 7108 scenes; this link was not present in the v320 table.
    link, = [z for z in ready if z["group"] == "39" and z["family"] == "ac7109"]
    doc = geo.pinned(pins, Path(link["evidence_path"]), link["evidence_sha256"])
    pages = geo.keyed(doc["captions"]["pages"], "request")
    check(len(pages) == 10 and not any(z["family"] == link["family"] for z in bound), "unexpected 7109 scope")
    for t in doc["audio_events"]:
        if t["bus"] != "VOICE":
            continue
        p = pages[t["request"]]
        check(t["host_sha256"] == p["host_sha256"] and p["event"] == t["event"] and
              p["recording_sha256"] == t["sha256"] and p["start_frame"] == t["caption_first"] == t["frame"],
              "missing chapter evidence")
        bound.append(dict(family=link["family"], event=t["event"], host=t["host"], sha256=t["host_sha256"],
                          source="V427", clock="EDIT_GLOBAL", role="chapter", status="BOUND_PAGE",
                          first=str(t["frame"]), key_offset=str(t["key_offset"]), calls="1", request=t["request"]))
    check(len(bound) == 2994, "incomplete site collection")
    folder = root.parent/"magireco_bili_fulltest_20260603"/"subtitle_z2d_catalog"
    catalog = geo.keyed(geo.pinned(pins, folder/"subtitle_z2d_catalog.csv", gap.CATALOG), "z2d_name")
    calls = geo.pinned(pins, root/"z2d_audio_timeline_v2"/"z2d_sound_callbacks.csv", CALLS)
    return index, bound, catalog, fam.sel.grouped(calls, "z2d_name"), folder


def collect(root, pins):
    scope, bound, catalog, calls, folder = inputs(root, pins)
    pages = []
    for h, entries in sorted(fam.sel.grouped(bound, "host").items()):
        z = catalog[h]
        check(len(calls[h]) <= 1 and all(t["calls"] == str(len(calls[h])) for t in entries),
              "callback count drift")
        c = calls[h][0] if calls[h] else None
        label = c["sound_code_name"] if c else ""
        q = c["sound_request_id"] if c else ""
        if c:
            check(c["sound_request_match_count"] == "1" and c["function_name"] == "reqSound" and
                  c["exec_frame"] == c["callback_index"] == "0" and q.isdigit() and
                  label.split("_")[0] == c["sound_resource_id"] and
                  all(c[k] == z[k] for k in ("z2d_offset", "z2d_size", "z2d_index")), "unbound request")
        path = folder/"materialized"/h/(h+".z2d")
        raw = path.read_bytes()
        digest = sha(raw)
        check(len(raw) == int(z["z2d_size"]) and all(t["sha256"] == digest and t["request"] in ("", q)
              for t in entries), "host binding changed")
        pins[str(path)] = digest
        info = assess(raw, z, label)
        pages.append(dict(host=h, sha256=digest, request=q, sites=len(entries),
                          families="|".join(sorted({t["family"] for t in entries})), **info))
        for t in entries:
            t.update(request=q, origin=info["origin"], inventory=scope[t["family"]]["status"],
                     timing_permission=False, render_allowed=False)
    return pages, bound, scope


def build(root):
    pins = {}
    pages, bound, scope = collect(root, pins)
    local, = geo.readback(root, pins, layout.OUT, V471, ["HOSTS.csv"])
    hosts = geo.keyed(pages, "host")
    for p in local:
        z = hosts[p["host"]]
        check(p["host_sha256"] == z["sha256"] and p["label"] == z["label"] and
              int(p["glyphs"]) == z["glyphs"] and p["catalog"] == z["catalog"] and
              (p["origin"] == "GLYPH_TEXT") == z["glyph_text"], "v471 disagreement")
    grouped = fam.sel.grouped(bound, "family")
    families = []
    for name, f in sorted(scope.items()):
        group = grouped[name]
        families.append(dict(family=name, inventory=f["status"], hosts=len({z["host"] for z in group}),
                             sites=len(group), unkeyed=sum(z["status"] == "NO_KEY" for z in group),
                             labels=sum(hosts[z["host"]]["needs_wording_evidence"] for z in group),
                             misleading_catalog=sum(z["origin"] == "LABEL_IN_CATALOG" for z in group),
                             scope="BOUND_SITES_ONLY" if group else "NO_CAP_SITE_IN_SCOPE_NOT_PROOF_OF_ABSENCE"))
    special = [z for z in bound if z["origin"] in {"LABEL_IN_CATALOG", "LABEL_OVERRIDES_GLYPHS",
               "OMITTED_ELLIPSIS", "TEXT_DIFFERENCE"}]
    flagged = [z for z in special if z["inventory"].startswith("FIRST_WATCH")]
    check({(t["event"], t["request"]) for t in flagged} == {("ac0908_007", "3506"), ("ac0911_010", "8041")}
          and len(flagged) == 2, "unexpected active comparison")
    kinds = Counter(z["origin"] for z in pages)
    check(len(pages) == 2109 and kinds["LABEL_IN_CATALOG"] == 37 and
          sum(z["glyph_text"] for z in pages) == 1642 and sum(z["needs_wording_evidence"] for z in pages) == 445
          and sum(z["status"] == "NO_KEY" for z in bound) == 4, "inventory drift")
    summary = dict(families=len(families), families_with_sites=sum(bool(z["sites"]) for z in families),
                   hosts=len(pages), occurrences=len(bound), origin=dict(kinds), comparisons=len(special),
                   request_labels=sum(bool(z["request"]) for z in pages),
                   no_glyph_open_suffixes=sum(not z["glyph_text"] and z["open_suffix"] for z in pages),
                   label_in_catalog_open_suffixes=sum(z["origin"] == "LABEL_IN_CATALOG" and z["open_suffix"]
                                                     for z in pages),
                   first_watch_comparisons=len(flagged), render_allowed=False, human_approved=False, upload=False,
                   scope="All v320 cap-prefixed host sites plus group 39's v427 bridge. Not all loose captions, "
                         "non-cap titles or dynamic overlays. Exact text field is not observed display or approval.")
    return fam.stages.policy.outputs(summary, pins, PAGES=pages, SITES=bound, FAMILIES=families, DIFFERENCES=special)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
