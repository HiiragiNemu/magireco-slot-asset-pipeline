"""Audit ac0404 visible glyphs vs label-only fallbacks; transcribe only the 13 untested requests."""
import argparse
import csv
import json
from pathlib import Path

from . import transcribe_ac0404_bound_voices as prior

check = prior.check
FAMILY = "ac0404"
V464 = "AFAE63E976BD9F7303503B397114C16AA56A8111D0DE2041E71C528EF2CA90B5"
OUT = "ac0404_voice_gap_v470_20261216"
V469 = "3CDDFE1E26B59BC4E88140A7B5E6F75846B43A9AD3DAB7EC664913376129D423"
V445 = "B0562C20429E07EBEE1E5232A5F167D3747352621FB0214CE201939D9F03E1BE"
CATALOG = "2760AAB1E4CC58DB5BD2130F12CCDD2B07A5D26F0084BA2C7413F0EFA63F2980"
BLANK = "空白のテキストレイヤー"
GAPS = {"3048", "3049", "3050", "3051", "3052", "3057"}


def pin(pins, path, digest):
    check(prior.digest(path) == digest, "file drift: "+str(path))
    pins[str(path)] = digest
    return path


def keyed(rows):
    by_host = {z["host"]: z for z in rows}
    check(len(by_host) == len(rows), "nonunique host")
    return by_host


def bound(root, pins, digest, *files):
    sums = pin(pins, root/"SHA256SUMS.txt", digest).read_text("ascii").splitlines()
    return [prior.table(root, f, sums) for f in files]


def classify(raw, text, count, label):
    """The string after reqSound is a sound label, not evidence that caption glyphs were drawn."""
    call = raw.find(b"reqSound")
    check(raw.count(b"reqSound") == int(bool(label)), "unexpected call count")
    if label:
        check(raw.find(label.encode()) == call+12, "callback label drift")
    head = raw[:call] if label else raw
    pos = head.find(text.encode())
    if count:
        check(pos >= 0 and BLANK.encode() not in head and text != BLANK, "no independent glyph text")
        return "GLYPH_TEXT", pos
    check(("<"+BLANK+">").encode() in head and bool(label), "missing placeholder")
    if text == BLANK:
        return "EMPTY_LAYER", -1
    check(text == label.split("_")[-1].removesuffix("-") and pos < 0, "unknown catalog inference")
    return "LABEL_IN_CATALOG", -1


def inspect_sources(root, pins):
    cues, = bound(root/prior.EDIT, pins, prior.V468, "CUES.csv")
    audio, pages = bound(root/"ac0404_family_scope_v464_20261216", pins, V464, "AUDIO.csv", "CAPTIONS.csv")
    sites, = bound(root/"native416_pending_sound_clocks_v445_20261215", pins, V445, "AUDIO_SITES.csv")
    folder = root.parent/"magireco_bili_fulltest_20260603"/"subtitle_z2d_catalog"
    catalog = pin(pins, folder/"subtitle_z2d_catalog.csv", CATALOG)
    refs = keyed(pages)
    voices = {z["request"]: z for z in audio if z["bus"] == "VOICE"}
    check(len(cues) == 21 and len(voices) == 20 and {z["request"] for z in cues} == set(voices), "pages")
    by_host = keyed([z for z in sites if z["family"] == FAMILY and z["bus"] == "VOICE"])
    peers = [z for z in sites if z["family"] != FAMILY and z["request"] in voices and z["bus"] == "VOICE"]
    check({(z["event"], z["request"]) for z in peers} == {("ac0402_015", "3446"), ("ac0402_015", "3946")}
          and len(peers) == 2, "changed external speech coverage")
    names = {z["host"] for z in cues+peers}
    with catalog.open(encoding="utf-8-sig", newline="") as fp:
        selected = [z for z in csv.DictReader(fp) if z["z2d_name"] in names]
    cats = {z["z2d_name"]: z for z in selected}
    check(len(selected) == len(cats) == len(names), "catalog ambiguity")
    out = []
    for z in cues+peers:
        h, q = z["host"], z["request"]
        peer = z["event"] == "ac0402_015"
        first = peer or z["starts_voice"] == "True"
        v, c = voices[q], cats[h]
        site = z if peer else by_host.get(h)
        if first:
            check(site and site["host"] == h and site["request"] == q and site["event"] == z["event"] and
                  site["sha256"] == v["sha256"] and site["samples"] == v["samples"] and
                  site["sound_id"] == v["label"].split("_")[0], "not identical audio")
        else:
            check(site is None and q == "3046" and not refs[h]["request"], "unexpected callback")
        digest = site["host_sha256"] if peer else refs[h]["host_sha256"]
        path = folder/"materialized"/h/(h+".z2d")
        raw = pin(pins, path, digest).read_bytes()
        check(not site or site["host_sha256"] == digest, "host drift")
        glyphs = int(c["glyph_dependency_count"])
        label = v["label"] if first else ""
        kind, offset = classify(raw, c["display_text"], glyphs, label)
        if not peer:
            check(int(refs[h]["glyph_count"]) == glyphs and
                  (kind == "EMPTY_LAYER") == (z["source"] == "REQUEST_LABEL_DRAFT"), "page provenance")
            check(z["ja"] == (label.split("_")[-1] if kind == "EMPTY_LAYER" else c["display_text"]), "input text")
        out.append(dict(event=z["event"], host=h, request=q, label=label, glyphs=glyphs,
                        catalog=c["display_text"], origin=kind, text_offset=offset, peer=peer,
                        sha256=v["sha256"], host_sha256=digest, starts_voice=first))
    check({z["request"] for z in out if z["origin"] == "LABEL_IN_CATALOG"} == GAPS, "label-only set")
    return out, voices


def inputs(root):
    data = prior.inputs(root)
    pins = {}
    sums = pin(pins, root/prior.OUT/"SHA256SUMS.txt", V469).read_text("ascii")
    check(sums[64:] == "  DRAFT.json\n", "old receipt")
    old = json.loads(pin(pins, root/prior.OUT/"DRAFT.json", sums[:64]).read_bytes())
    prior.validate(old, data)
    evidence, voices = inspect_sources(root, pins)
    additional = {}
    for q, v in voices.items():
        if q in data["sources"]:
            check(v["sha256"] == data["sources"][q]["sha256"], "old audio drift")
            continue
        pin(pins, Path(v["path"]), v["sha256"])
        additional[q] = dict(event=v["event"], path=v["path"], sha256=v["sha256"],
                             samples=int(v["samples"]), host=v["host"])
    check(len(additional) == 13 and len({v["sha256"] for v in voices.values()}) == 20, "repeated check")
    return dict(data, sources=additional, pages=evidence, pins=pins, previous=V469)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    base = args.root.resolve(strict=True)
    prior.publish(inputs(base), base/OUT, args.mode)
