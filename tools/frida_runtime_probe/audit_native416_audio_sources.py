"""Independent package and request-table audit of the native-416 event leaves."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import struct
import tempfile
from zipfile import ZipFile

from .audit_ac0101_native416_evidence import check, keyed, load, ogg_samples, rows
from .build_native416_authoritative_longform_review_hub import file_sha256, write_json

REQ = "7CD2ACA5EF10C11B799B33ADED62.smz"
SOUND_ASSETS = {
    "zg_snd_request_tbl.bin": "0CDDEBFD9AF8DF233F221D8D42E92839ED46899C7307007C8B0E72044C827513",
    "zg_snd_hashreq_tbl.bin": "95AEB82629A4624CA8798F5CF79A416D2422AADC3ACE345DE18148ADF6D000FD",
    "sound_id.dat": "04FAEDAA622C492B6F4E793C3F1DD848C3AD7DF1BC819E43B668539EEABCCA64",
    "ogg_add.bin": "0D416717B47FC424306D987412FA1CF47A1647B99A6513EC1D37081F5234C759",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest().upper()


def offsets(blob, count, size):
    check(len(blob) == (count+1)*4, "wrong offset table size")
    entries = struct.unpack(f"<{count+1}I", blob)
    check(entries[0] == 0 and entries[-1] == size and
          all(a < b for a, b in zip(entries, entries[1:])), "bad bank boundaries")
    return entries


def identities(raw):
    check(len(raw) >= 19 and (len(raw)-7) % 12 == 0, "bad sound_id size")
    by_id = {}
    chunks = set()
    for pos in range(7, len(raw), 12):
        sid, chunk, _, bank = struct.unpack_from("<HHiH", raw, pos)
        check(sid not in by_id and chunk not in chunks, "duplicate sound or chunk")
        by_id[sid] = (chunk, f"snd_{sid:05d}_bank{bank:02d}_ogg_{chunk:05d}.ogg")
        chunks.add(chunk)
    return by_id


def sequence(raw):
    out = []
    for pos, ref, delay in ((0x668E0, 2132, 0), (0x66940, 225, 14520)):
        fields = struct.unpack_from("<24I", raw, pos)
        check(fields[3] == delay and fields[20:22] == (ref, ref), "sequence changed")
        name = raw[pos+40:pos+72].decode("ascii")
        out.append(dict(offset=pos, ref=ref, ms=delay, smz=name))
    check(out[0]["smz"] == REQ and raw[0x6663C+40:0x6663C+72] == REQ.encode("ascii")
          and raw[0x665F4:].startswith(b"9515_") and raw[0x6682C:].startswith(b"9521_seq_"),
          "wrong WIN request")
    return out


def audit(root, ledger):
    summary = load(ledger/"SUMMARY.json")
    for line in (ledger/"SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        expected, name = line.split("  ", 1)
        check(Path(name).name == name and file_sha256(ledger/name) == expected, "ledger drift")
    inputs = summary["inputs"]
    requests = Path(inputs["requests"]["path"])
    check(file_sha256(requests) == inputs["requests"]["sha256"], "request table mismatch")
    apk = requests.parents[1]/"split_InstallTimePack.apk"
    smz_dir = root.parent/"magireco_installed_pull_20260603/data_user_0/files/assetpacks/OnDemandPack01/31/31/assets"
    bank = smz_dir/"smz.bin"
    table = smz_dir/"smz_add.bin"
    mapping = requests.parent/"smz_name_chunk_map.csv"
    check(file_sha256(mapping) == "3DE630B4DBE1CD9D9E8478704886E65D71359793F70277AC78E6FD7F1FC1A732"
          and file_sha256(table) == "EAB5C3DE37CBCB8AD437106AC319EAB67D7DB5A65457177195D15B4D4ADA7F82",
          "unexpected SMZ map")
    smz = keyed(rows(mapping), "name_key")
    starts = offsets(table.read_bytes(), len(smz), bank.stat().st_size)
    hashes = keyed(rows(requests), "request_id")
    leaves = rows(ledger/"EVENT_COMPONENTS.csv")
    oggs = load(ledger/"OGG_SOURCES.json")
    records, near, matched = {}, [], {}
    ogg_stream = hashlib.sha256()
    with ZipFile(apk) as arc:
        data = {n: arc.read("assets/"+n) for n in SOUND_ASSETS}
        check({n: sha(x) for n, x in data.items()} == SOUND_ASSETS, "Slot audio metadata drift")
        bindings = identities(data["sound_id.dat"])
        bounds = offsets(data["ogg_add.bin"], len(bindings)+1, arc.getinfo("assets/ogg.bin").file_size)
        seq = sequence(data["zg_snd_request_tbl.bin"])
        target = {bindings[int(e["sound_id"])][0] for e in leaves}
        with arc.open("assets/ogg.bin") as stream:
            for i, (start, end) in enumerate(zip(bounds, bounds[1:])):
                raw = stream.read(end-start)
                ogg_stream.update(raw)
                check(len(raw) == end-start, "short OGG slice")
                count = ogg_samples(raw)
                if abs(count - 824001) <= 96:
                    near.append(i)
                if i in target:
                    matched[i] = dict(offset=start, size=end-start, samples=count, sha256=sha(raw))
    raw = data["zg_snd_hashreq_tbl.bin"]
    with bank.open("rb") as stream:
        for e in leaves:
            rid = int(e["request"])
            request = hashes[str(rid)]
            sid = int(e["sound_id"])
            idx, name = bindings[sid]
            ogg = matched[idx]
            check(name == e["ogg_name"] and ogg["sha256"] == oggs[name]["sha256"]
                  and ogg["samples"] == oggs[name]["samples_48000"], "loose/packed audio differs")
            hash_id, duration, _ = struct.unpack_from("<QII", raw, 64+rid*16)
            check(hash_id == int(request["hash_value_hex"], 16)
                  and duration == int(e["duration_ms"]) == int(request["duration_ms_u32"])
                  and re.match(rf"^0*{sid}(?:\D|$)", request["code_name"]), f"leaf request mismatch: {rid}")
            if rid in records:
                check(records[rid]["sound"] == sid and records[rid]["bus"] == e["bus"], "aliased request")
                continue
            row = smz[request["first_smz_media"].removesuffix(".smz")]
            n = int(row["chunk_index"])
            lo, hi = starts[n:n+2]
            stream.seek(lo)
            chunk = stream.read(hi-lo)
            hdr = struct.unpack_from("<8I", chunk)
            check(len(chunk) == int(row["size"]) and int(row["offset"]) == lo and
                  hdr == tuple(int(row[f"field{i}"]) for i in range(8)), "SMZ header mismatch")
            channels = {380: 1, 764: 2}[hdr[1]]
            # Corroboration only: header-derived duration is not a playable tail.
            estimate = hdr[0] / (2 * channels)
            check(channels == hdr[5] and abs(estimate-duration*48) < 48, "SMZ duration conflict")
            records[rid] = dict(sound=sid, request_ms=duration, bus=e["bus"], ogg=name,
                                ogg_index=idx, packed=ogg, smz_index=n, smz_sha256=sha(chunk),
                                smz_estimated_samples=estimate,
                                duration_delta_samples=estimate-ogg["samples"])
    counts = Counter(e["request"] for e in leaves)
    outliers = sorted(rid for rid, x in records.items() if abs(x["duration_delta_samples"]) > 96)
    check(len(records) == len(matched) == len(oggs) == summary["distinct_oggs"] == 858
          and len(leaves) == summary["event_components"] == 4425, "incomplete event join")
    check(outliers == [2132] and records[2132]["sound"] == 9515 and records[2132]["bus"] == "SE"
          and records[225]["bus"] == "BGM" and records[2132]["smz_estimated_samples"] == 824001
          and records[2132]["packed"]["samples"] == 499681 and not near,
          "re-assess duration mismatch before proceeding")
    return dict(schema="native416_package_sound_audit_v1", status="EVIDENCE_ONLY",
                production_allowed=False, ledger=str(ledger), ledger_sha256=file_sha256(ledger/"SUMMARY.json"),
                apk=str(apk), asset_digests=SOUND_ASSETS, smz=str(bank), smz_map=str(mapping),
                ogg_bin_sha256=ogg_stream.hexdigest().upper(), chunks_scanned=len(bounds)-1,
                components=sum(counts.values()), distinct_requests=len(records), duration_outliers=outliers,
                ac6002_016=dict(sequence=seq, match_within_2ms=near, status="BLOCK_DURATION",
                    next_action="validate actual bus playback source and stop; never pad or stretch to 17166 ms"),
                records={str(k): v for k, v in sorted(records.items())})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--ledger", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    report = audit(args.root, args.ledger)
    if args.out:
        check(not args.out.exists(), "immutable evidence already present")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".audio-origins-") as tmp:
            out = Path(tmp)/"PACKAGE_AUDIO_AUDIT.json"
            write_json(out, report)
            check(load(out) == report, "report drift")
            (Path(tmp)/"SHA256SUMS.txt").write_text(f"{file_sha256(out)}  {out.name}\n", encoding="ascii")
            Path(tmp).rename(args.out)
    print(f"PASS_EVIDENCE_ONLY chunks={report['chunks_scanned']} leaves={report['components']} "
          f"requests={report['distinct_requests']} outliers={report['duration_outliers']}")
