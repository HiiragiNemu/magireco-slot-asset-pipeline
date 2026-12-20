"""Separate SMZ header, stored prefix, hashreq nominal length and packed OGG EOS."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import struct
from zipfile import ZipFile

from . import audit_native416_audio_sources as pkg
from . import audit_native416_stage_slot_exits as previous
from . import audit_native416_vorbis_origin as vor
from .audit_final_media_history import check, sha

geo, fam, cat, cmd = previous.geo, previous.fam, previous.cat, previous.fade.cmd
OUT = "native416_bank_clock_comparison_v596_20261216"
V269 = ("native416_package_audio_v269_20261212",
        "11EDF56A8111A5E278E5E9C8D4CFB6C2FB58BCD6E3F2A7088DDB16F50AF0DACE")
MAP = "3DE630B4DBE1CD9D9E8478704886E65D71359793F70277AC78E6FD7F1FC1A732"
OFFSETS = "EAB5C3DE37CBCB8AD437106AC319EAB67D7DB5A65457177195D15B4D4ADA7F82"
BANK = "AFBA721F0677DB90945711484D807C224250EDFA7E2945C4D1049B36777B501C"
PROFILE = (0, 1, 3, 4, 5, 6, 7, 8, 9, 18, 19, 21, 22, 23)


def header(fields, size):
    length, stride, count, _, _, flags, _, _ = fields
    channels = flags & 0xFFFF
    check((stride, channels) in {(380, 1), (764, 2)} and length and length % (2*channels) == 0,
          "unsupported SMZ unit")
    computed = 32+(stride+4)*count
    check(size == min(computed, 16384) and count, "SMZ storage limit")
    return length//(2*channels), channels, computed


def headers(pins, prior):
    bank = Path(prior["smz"])
    names = geo.pinned(pins, Path(prior["smz_map"]), MAP)
    check(len(names) == 9752, "SMZ map size")
    addr = bank.with_name("smz_add.bin")
    buf = addr.read_bytes()
    check(sha(buf) == OFFSETS, "SMZ offset digest")
    pins[str(addr)] = OFFSETS
    offsets = pkg.offsets(buf, len(names), bank.stat().st_size)
    hashes, result = hashlib.sha256(), {}
    with bank.open("rb") as stream:
        for i, z in enumerate(sorted(names, key=lambda a: int(a["chunk_index"]))):
            size = offsets[i+1]-offsets[i]
            name = z["name_key"]+".smz"
            check(name not in result and int(z["chunk_index"]) == i and int(z["size"]) == size and
                  offsets[i] == int(z["offset"]) == stream.tell(), "SMZ row identity")
            chunk = stream.read(size)
            hashes.update(chunk)
            fields = struct.unpack_from("<8I", chunk)
            check(len(chunk) == size and fields == tuple(int(z[f"field{k}"]) for k in range(8)),
                  "SMZ indexed header")
            frames, channels, computed = header(fields, size)
            result[name] = dict(smz_index=i, smz_offset=offsets[i], smz_stored=size,
                                header_bytes=computed, smz_frames=frames, channels=channels,
                                loop0=fields[6], loop1=fields[7], smz_hash=sha(chunk))
    check(hashes.hexdigest().upper() == BANK, "SMZ bank changed")
    pins[str(bank)] = BANK
    return result


def self_plays(requests, labels, index):
    refs = {}
    for parent, items in requests.items():
        if len(items) != 1:
            continue
        w, = items
        if w[2] != 1 or w[20] != parent or (w[18] & 255) != 2:
            continue
        label = labels[str(parent)]
        number = re.match(r"^([0-9]+)", label["code_name"])
        name = struct.pack("<8I", *w[10:18]).decode("ascii")
        check(number and int(number[1]) in index and name == label["first_smz_media"] and
              w[21] == 0xffffffff, "unexpected standalone request")
        refs[parent] = (int(number[1]), name, tuple(w[i] for i in PROFILE))
    return refs


def bind_ogg(archive, prior, index, slots, offset_data):
    info = archive.getinfo("assets/ogg.bin")
    bounds = pkg.offsets(offset_data, len(index)+1, info.file_size)
    stream, chunks = hashlib.sha256(), {}
    with archive.open(info) as file:
        for i, (start, end) in enumerate(zip(bounds[:-1], bounds[1:], strict=True)):
            buf = file.read(end-start)
            stream.update(buf)
            check(len(buf) == end-start, "short OGG range")
            samples = pkg.ogg_samples(buf)
            base = 27+buf[26]
            check(buf[base:base+7] == b"\x01vorbis" and buf[base+11] in (1, 2), "unsupported Vorbis")
            chunks[i] = dict(ogg_index=i, ogg_offset=start, size=len(buf), samples=samples,
                             ogg_channels=buf[base+11], digest=sha(buf))
    check(len(chunks) == prior["chunks_scanned"] and stream.hexdigest().upper() == prior["ogg_bin_sha256"],
          "OGG bank changed")
    return {sid: dict(**chunks[i], ogg=name, physical=slots[sid][2]) for sid, (i, name) in index.items()}


def classify(same_slot, difference, shared):
    if not same_slot:
        check(shared, "unexplained slot mismatch")
        return "PREFIX_COLLISION_WRONG_SLOT"
    if abs(difference) > 96:
        return "LENGTH_OUTLIER"
    return "ALIGNED_SHARED_PREFIX" if shared else "ALIGNED"


def compare(root, pins):
    prior, = geo.readback(root, pins, *V269, ["PACKAGE_AUDIO_AUDIT.json"])
    bank = headers(pins, prior)
    _, _, _, _, _, _, labels, _ = cat.load(root, pins)
    apk, slots, requests, _ = cmd.tables(root, pins)
    check(apk == Path(prior["apk"]), "different package")
    with ZipFile(apk) as arc:
        data = {n: arc.read("assets/"+n) for n in pkg.SOUND_ASSETS}
        check({k: sha(v) for k, v in data.items()} == pkg.SOUND_ASSETS, "request bank mismatch")
        cmd.verify_hashes(data["zg_snd_hashreq_tbl.bin"], list(labels.values()), requests)
        pkg.sequence(data["zg_snd_request_tbl.bin"])
        index = pkg.identities(data["sound_id.dat"])
        oggs = bind_ogg(arc, prior, index, slots, data["ogg_add.bin"])
    refs = self_plays(requests, labels, index)
    duplicate = Counter(sid for sid, name, _ in refs.values() if name in bank)
    rows, skipped = {}, []
    for rid, (sid, name, profile) in sorted(refs.items()):
        slot = profile[0]+1
        record = oggs[sid]
        if name not in bank:
            skipped.append(dict(request=rid, sound=sid, smz=name, reason="NO_SMZ_HEADER"))
            continue
        h = bank[name]
        diff = h["smz_frames"]-record["samples"]
        nominal = int(labels[str(rid)]["duration_ms_u32"])
        check(0 <= h["smz_frames"]-nominal*48 <= 48, "header vs hashreq")
        same = slot == record["physical"]
        control = (profile == refs[2132][2] and record["physical"] == 3 and
                   h["channels"] == record["ogg_channels"] == 2 and not (h["loop0"] or h["loop1"]))
        rows[rid] = dict(request=rid, sound=sid, slot=slot, smz=name, **h, **record,
                         nominal_ms=nominal, delta_frames=diff, profile_2132=control,
                         prefix_count=duplicate[sid], join=classify(same, diff, duplicate[sid] > 1))
    check(len(rows) == 9909 and {z["request"] for z in skipped} == set(range(32, 38)), "self PLAY coverage")
    return rows, skipped, bank, prior


def scope(root, pins, records):
    sounds, = geo.readback(root, pins, cat.OUT, previous.review.V591, ["PLAY.csv"])
    subs = geo.pinned(pins, root/"z2d_audio_timeline_v2/z2d_sound_callbacks.csv", previous.marker.CHILD)
    direct, child = Counter(), Counter()
    for z in sounds:
        rid = int(z["leaf"])
        leaf = records[rid]
        check((leaf["sound"], leaf["ogg"], leaf["digest"], leaf["samples"]) ==
              (int(z["sound"]), z["ogg"], z["sha256"], int(z["samples"])) and
              leaf["slot"] == leaf["physical"], "wrong event file")
        direct[rid] += 1
    for z in subs:
        rid = int(z["sound_request_id"])
        leaf = records[rid]
        check((leaf["sound"], leaf["ogg"], leaf["smz"], leaf["nominal_ms"]) ==
              (int(z["sound_resource_id"]), z["ogg_name"], z["smz_media"], int(z["sound_duration_ms"]))
              and leaf["slot"] == leaf["physical"] and z["sound_request_match_count"] == "1",
              "wrong callback file")
        child[rid] += 1
    return direct, child


def build(root):
    pins = {}
    rows, skipped, bank, prior = compare(root, pins)
    direct, child = scope(root, pins, rows)
    classifications, controls = Counter(), Counter()
    hits = []
    for rid, z in rows.items():
        classifications[z["join"]] += 1
        if z["profile_2132"]:
            controls[z["delta_frames"]] += 1
        if z["join"] != "ALIGNED" or z["channels"] != z["ogg_channels"] or rid == 1942:
            hits.append(dict(**z, event_uses=direct[rid], callback_uses=child[rid],
                             timing_authority=False))
    capped = sum(z["smz_stored"] < z["header_bytes"] for z in bank.values())
    check(capped == 7956 and controls == {-1: 1043, -2: 47, 324320: 1}, "control population")
    check(classifications == {"PREFIX_COLLISION_WRONG_SLOT": 12, "ALIGNED_SHARED_PREFIX": 12,
                              "ALIGNED": 9883, "LENGTH_OUTLIER": 2}, "clock outliers changed")
    check({n for n, z in rows.items() if z["join"] == "LENGTH_OUTLIER"} == {285, 2132}
          and not direct[285] and direct[2132] == 1 and not (child[285] or child[2132]), "exposure")
    check(rows[2132]["smz_hash"] == prior["records"]["2132"]["smz_sha256"] and
          rows[2132]["digest"] == prior["records"]["2132"]["packed"]["sha256"] and
          rows[1942]["ogg"] == cat.REJECTED, "identity disagreement")
    summary = dict(mapped_smz=len(bank), capped=capped, ogg_chunks=prior["chunks_scanned"],
                   mapped_ogg=9951, joined=len(rows), unmapped_smz=len(skipped), classes=classifications,
                   controls_2132=controls, references=sum(direct.values()), callback_refs=sum(child.values()),
                   unique_referenced=len(direct.keys() | child.keys()), media_changed=False,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Nominal duration is a hashreq table field, not a stop. Header length is not decoded "
                         "audio. Pack identity checks on event and child sheets are not scheduling evidence.")
    return fam.stages.policy.outputs(summary, pins, DIAGNOSTICS=hits, NO_HEADER=skipped,
                                     CONTROLS=[dict(delta_frames=k, count=n) for k, n in sorted(controls.items())])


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
