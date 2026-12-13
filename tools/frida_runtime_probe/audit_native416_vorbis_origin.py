"""Audit the original two Vorbis setups. Re-page only in memory; never change a source packet."""
import argparse
from collections import Counter
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac0906_overlay_tails as prior
from . import build_ac0914_rumor_review as previous
from .audit_final_media_history import check, sha

geo, history, sc = prior.geo, prior.history, prior.sc
OUT = "native416_vorbis_origin_v436_20261214"
V435 = "24EB76D332C2601DDEE8A8FDA9A42498970349E28FB273C3FD0B8E8C186CC3A6"
V417 = "BA4F816881046E572C814573F020CBBF3BA636085E29ABAED2CDC08191BCD9AC"
SETUPS = {1: "201BA1BF4D47CCBB8329FC45E2C2D0B5D8E3C1DC3CFCA7E01B76FA55D19AE719",
          2: "18E97F411EB4E3566D6686986E50D7C9CA40CE89CBFD4F9BB20B2B9E763A2754"}


def crc_byte(i):
    x = i << 24
    for _ in range(8):
        x = ((x << 1) ^ (0x04C11DB7 if x & 0x80000000 else 0)) & 0xFFFFFFFF
    return x


CRC = tuple(map(crc_byte, range(256)))


def crc(blob):
    value = 0
    for byte in blob:
        value = ((value << 8) & 0xFFFFFFFF) ^ CRC[(value >> 24) ^ byte]
    return value


def page(serial, index, flags, eos, lace, payload):
    check(0 < len(lace) <= 255 and sum(lace) == len(payload), "invalid lacing")
    b = struct.pack("<4sBBqIIIB", b"OggS", 0, flags, eos, serial, index, 0, len(lace))+lace+payload
    return b[:22]+struct.pack("<I", crc(b))+b[26:]


def unwrap(raw):
    off, pages, serial = 0, [], None
    while off < len(raw):
        check(off+27 <= len(raw) and raw[off:off+5] == b"OggS\0", "bad Ogg header")
        flags, granule, sn, idx, checksum, count = struct.unpack_from("<BqIIIB", raw, off+5)
        start = off+27+count
        lace = raw[off+27:start]
        end = start+sum(lace)
        if not pages:
            serial = sn
        check(start <= end <= len(raw) and serial == sn and idx == len(pages)
              and flags == (2 if not idx else 4 if end == len(raw) else 0)
              and count and lace[-1] != 255 and granule >= 0, "unsupported continuation or page sequence")
        check(crc(raw[off:off+22]+bytes(4)+raw[off+26:end]) == checksum, "bad Ogg CRC")
        items, j = [], start
        for size in lace:
            start += size
            if size < 255:
                check(start > j, "empty Vorbis packet")
                items.append(raw[j:start])
                j = start
        pages.append((off, granule, items))
        off = end
    check(len(pages) >= 3 and pages[0][1] == pages[1][1] == 0 and len(pages[0][2]) == 1 and
          len(pages[1][2]) == 2, "unexpected Vorbis headers")
    return serial, pages


def modes(headers):
    ident, comment, setup = headers
    check(len(ident) == 30 and ident[:11] == b"\x01vorbis"+bytes(4)
          and struct.unpack_from("<I", ident, 12)[0] == 48000 and ident[-2:] == b"\xb8\x01"
          and comment.startswith(b"\x03vorbis") and setup.startswith(b"\x05vorbis")
          and sha(setup) == SETUPS.get(ident[11]), "different Vorbis setup")
    # Strictly for the SHA-bound headers above, not a generic Vorbis decoder:
    # count-1 (6), two modes (1+16+16+8 each), framing (1), zero padding.
    tail = int.from_bytes(setup[-12:], "little") >> 5
    check(tail & 63 == 1 and tail >> 88 == 1, "mode count or framing")
    flags = []
    for i in range(2):
        v = tail >> (6+i*41) & ((1 << 41)-1)
        check((v >> 1) & 0xffffffff == 0 and v >> 33 == i, "wrong mapping")
        flags.append(v & 1)
    check(flags == [0, 1], "changed block flags")
    return ident[11], tuple(1 << ((ident[-2] >> (4*k)) & 15) for k in flags)


def clock(pages, sizes):
    seq, ends = [], []
    for _, granule, packets in pages[2:]:
        for packet in packets:
            check(packet and not packet[0] & 1, "non-audio packet")
            seq.append(packet[0])
        ends.append((len(seq)-1, granule))
    blocks = [sizes[(x >> 1) & 1] for x in seq]
    check(len(seq) >= 3 and blocks[0] == 256 and sizes == (256, 2048), "unproven initial window")
    ticks = [0]
    for j, (flag, n) in enumerate(zip(seq, blocks, strict=True)):
        if n == sizes[1]:
            check(bool(flag & 4) == (blocks[j-1] == n)
                  and (j == len(seq)-1 or bool(flag & 8) == (blocks[j+1] == n)), "invalid block transition")
        if j:
            ticks.append(ticks[-1]+(blocks[j-1]+n)//4)
    check(all(ticks[j] == g for j, g in ends[:-1]), "page clock not zero-origin")
    end = ends[-1][1]
    check(ticks[-2] < end <= ticks[-1], "outside last overlap")
    return dict(pages=len(pages), packets=len(seq), first_overlap=ticks[1], available=ticks[-1],
                trim=ticks[-1]-end, eos=end)


def repage(raw, serial, pages, timing):
    check(len(pages) == 3, "only single audio pages")
    offset, eos, packets = pages[2]
    check(2 < len(packets) <= 255 and all(0 < len(q) < 255 for q in packets), "unexpected short packet")
    def emit(start, items, granule, flags):
        return page(serial, start, flags, granule, bytes(map(len, items)), b"".join(items))
    # Force one finite, non-terminal overlap boundary, unchanged EOS and packet bytes.
    alt = raw[:offset]+emit(2, packets[:2], timing["first_overlap"], 0)+emit(3, packets[2:], eos, 4)
    sn, again = unwrap(alt)
    check(serial == sn and [p for _, _, xs in pages for p in xs] == [p for _, _, xs in again for p in xs]
          and clock(again, (256, 2048)) == dict(timing, pages=4), "repage changed audio")
    return alt


def decode(data, *opts):
    cp = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", *opts, "-f", "ogg", "-i", "pipe:0",
                         "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-f", "f32le", "-"],
                        input=data, capture_output=True, timeout=20, check=True)
    check(not cp.stderr and len(cp.stdout) and len(cp.stdout) % 8 == 0, "decode failure")
    arr = np.frombuffer(cp.stdout, "<f4").reshape(-1, 2)
    check(np.isfinite(arr).all(), "bad samples")
    return arr


def recover(raw, timing, serial, pages):
    alt = repage(raw, serial, pages, timing)
    ordinary = decode(raw)
    full = decode(raw, "-flags2", "+skip_manual")
    primary = decode(alt)
    second = decode(alt, "-c:a", "libvorbis")
    n = timing["eos"]
    delta = len(ordinary)-n
    check(len(full) == 128+timing["available"] and len(primary) == len(second) == n
          and delta == (-128 if timing["trim"]+128 <= 1024 else timing["trim"])
          and np.array_equal(primary, full[128:128+n]) and np.array_equal(primary[:min(n, len(ordinary))], ordinary[:n]),
          "unexpected skip, alignment or EOS")
    difference = float(np.max(np.abs(primary-second)))
    check(difference < 1e-5, "different decoder output")
    changed = primary[len(ordinary):] if delta < 0 else ordinary[n:]
    proof = dict(demux_delta=delta, corrected_samples=n, affected_peak=float(np.abs(changed).max()),
                 same_prefix=min(len(ordinary), n), ordinary_pcm=sha(ordinary), corrected_pcm=sha(primary),
                 repaged_sha256=sha(alt), libvorbis_pcm=sha(second), max_difference=difference)
    return primary, proof


def exact(path, digest, n):
    raw = path.read_bytes()
    check(sha(raw) == digest, "source mismatch")
    serial, pages = unwrap(raw)
    _, sizes = modes(pages[0][2]+pages[1][2])
    timing = clock(pages, sizes)
    check(n == timing["eos"], "granule mismatch")
    if len(pages) == 3:
        return recover(raw, timing, serial, pages)[0]
    wave = decode(raw)
    check(len(wave) == n, "not full length")
    return wave


def scope(root, pins):
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    components, oggs = geo.readback(root, pins, prior.six.COVER, prior.six.V342,
                                   ["EVENT_COMPONENTS.csv", "OGG_SOURCES.json"])
    check(set(direct["sources"]) == {x["request"] for x in direct["callbacks"]}
          and set(oggs) == {x["ogg_name"] for x in components}, "orphan recording")
    return direct, components, oggs


def build(root):
    pins = {}
    d, parts, oggs = scope(root, pins)
    sources = {}
    for x in [*d["sources"].values(), *oggs.values()]:
        path, digest = Path(x["path"]), x["sha256"]
        item = path, int(x.get("samples", x.get("samples_48000")))
        check(path.is_absolute() and not path.is_symlink() and sources.setdefault(digest, item) == item, "alias drift")
    check(len(sources) == len({x[0] for x in sources.values()}) == 2406, "recording count")
    ledger, short = [], {}
    for digest, (path, n) in sorted(sources.items()):
        raw = path.read_bytes()
        check(sha(raw) == digest, "stale recording")
        sn, pages = unwrap(raw)
        channels, sizes = modes(pages[0][2]+pages[1][2])
        timing = clock(pages, sizes)
        check(timing["eos"] == n, "unexpected granule")
        row = dict(sha256=digest, path=str(path), channels=channels, **timing)
        ledger.append(row)
        if len(pages) == 3:
            _, info = recover(raw, timing, sn, pages)
            short[digest] = dict(**row, **info)
    check(len(short) == 78 and sum(x["demux_delta"] == -128 for x in short.values()) == 74,
          "changed short page scope")
    sites = []
    for scope_name, rows in (("callback", d["callbacks"]), ("event", parts)):
        for x in rows:
            src = d["sources"][x["request"]] if scope_name == "callback" else oggs[x["ogg_name"]]
            if src["sha256"] in short:
                sites.append(dict(scope=scope_name, family=x["family"], event=x["event"], bus=x["bus"],
                                  request=x["request"], sha256=src["sha256"], host=x.get("host", ""),
                                  unit="frame" if scope_name == "callback" else "ms",
                                  start=x.get("predicted_frame", x.get("start_ms")),
                                  decoder_delta=short[src["sha256"]]["demux_delta"]))
    check(set(short) == {x["sha256"] for x in sites}, "missing use site")
    prior_rows, = geo.readback(root, pins, prior.OUT, V417, ["AUDIO.csv"])
    picked = [x for x in prior_rows if x["sha256"] in short]
    check([x["request"] for x in picked] == ["8227"]*4 and all(
        int(x["first_pts"]) == 128 and int(x["decoded_samples"]) == 14401 and
        x["pcm_sha256"] == short[x["sha256"]]["ordinary_pcm"] for x in picked), "ac0906 source drift")
    watch, = geo.readback(root, pins, previous.OUT, V435, ["FIRST_WATCH.csv"])
    active = geo.keyed(watch, "family")
    screened = []
    for x in sites:
        family = x["family"]
        if family not in active:
            continue
        q = active[family]
        receipt = geo.pinned(pins, Path(q["evidence_path"]), q["evidence_sha256"])
        check(any(j["sha256"] == q["sha256"] for j in receipt["media"]), "receipt changed")
        history.link(pins, Path(q["review_file"]), q["sha256"])
        if family == "ac1101":
            ref = receipt["source_evidence"]
            old = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
            match, = [t for t in old["mix"]["cues"] if t["unit"] == x["event"] and t["request"] == x["request"]]
            check(match["policy"] == "full" and match["sha256"] == x["sha256"]
                  and match["samples"] == short[x["sha256"]]["eos"] and match["decoder_delta"] == -128,
                  "legacy treatment changed")
            status = "ALREADY_CORRECTED_IN_SOURCE_MIX"
        elif family == "ac7210":
            check(x["event"] not in {c["event"] for c in receipt["chapters"]}, "new chapter")
            status = "NOT_IN_REVIEW_EDIT"
        else:
            check(family in ("ac7101", "ac7102", "ac7107") and x["event"] in
                  {c["event"] for c in receipt["edit"]}, "unknown review use")
            status = "RECHECK_ARCHIVE_MIX"
        screened.append(dict(group=q["group"], **x, status=status))
    counts = Counter(x["status"] for x in screened)
    check(counts == dict(ALREADY_CORRECTED_IN_SOURCE_MIX=2, NOT_IN_REVIEW_EDIT=1, RECHECK_ARCHIVE_MIX=3),
          "unexpected review intersection")
    summary = dict(files=len(ledger), pages=sum(x["pages"] for x in ledger), packets=sum(x["packets"] for x in ledger),
                   audio_page_one=len(short), ordinary_short=74, ordinary_long=4,
                   decoder_worst=max(x["max_difference"] for x in short.values()), uses=len(sites),
                   by_source=Counter(x["scope"] for x in sites), by_bus=Counter(x["bus"] for x in sites),
                   ac0906_request_8227_samples=14529, review=counts, device_behavior_verified=False,
                   domain="v288 direct and v342 event sources; not every asset or product",
                   changed_originals=False, human_approved=False, upload=False)
    return prior.six.audit.legacy.br.speech.previous.policy.outputs(
        summary, pins, CLOCKS=ledger, CORRECTIONS=list(short.values()), USES=sites, REVIEW=screened)


def run(root, mode):
    out, target = build(root), root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="ogg_origin_") as td:
            stage = Path(td)/OUT
            stage.mkdir()
            history.save(stage, out)
            stage.rename(target)
    if mode != "preflight":
        check(target.resolve(strict=True) == target and set(target.iterdir()) == {target/k for k in out} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == b for k, b in out.items()),
              "audit differs")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
