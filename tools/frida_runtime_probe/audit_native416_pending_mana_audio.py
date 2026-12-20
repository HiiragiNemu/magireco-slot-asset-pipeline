"""Audit embedded audio on the pending native416 sources, never add it to a soundtrack."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import struct
import subprocess

import numpy as np

from . import audit_ac5101_transformations as tr
from . import audit_native416_effect_overlap as overlap
from .audit_final_media_history import check, sha

geo, fam, matrix = overlap.geo, overlap.fam, overlap.matrix
OUT = "native416_pending_mana_audio_v500_20261216"
V495 = "509BA9E421B2CBFACA6C55EA26FCB69AAA47B5E0E9212E5C5EFD2ED7EF66708F"
OFF = "CRIMANA_AUDIO_TRACK_OFF"


def atoms(data):
    """The bound MP4s use ordinary 32-bit box sizes. Reject other layouts, never string-search mdat."""
    i = 0
    while i < len(data):
        check(i+8 <= len(data), "truncated MP4 header")
        size, tag = struct.unpack_from(">I4s", data, i)
        check(size >= 8 and i+size <= len(data), "invalid MP4 extent")
        yield tag, data[i+8:i+size]
        i += size


def one(data, kind):
    result = [p for k, p in atoms(data) if k == kind]
    check(len(result) == 1, "missing or repeated MP4 atom: "+repr(kind))
    return result[0]


def presentation(table, count, origin, step):
    """Require one presentation sample at each tick, after B-frame reordering and the media edit."""
    data = one(table, b"ctts")
    check(len(data) >= 8 and data[0] == 0 and
          8+8*struct.unpack_from(">I", data, 4)[0] == len(data), "composition table")
    offsets = []
    for n, delta in struct.iter_unpack(">II", data[8:]):
        check(0 < n <= count-len(offsets), "composition run size")
        offsets.extend([delta]*n)
    pts = sorted(i*step+d-origin for i, d in enumerate(offsets))
    check(len(pts) == count and all(t == i*step for i, t in enumerate(pts)), "non-contiguous picture clock")


def track_info(trak, frames):
    mdia = one(trak, b"mdia")
    track = bytes(one(mdia, b"hdlr")[8:12])
    header = one(mdia, b"mdhd")
    check(len(header) >= 20 and header[0] == 0, "media timescale layout")
    rate, duration = struct.unpack_from(">II", header, 12)
    table = one(one(mdia, b"minf"), b"stbl")
    descriptions = one(table, b"stsd")
    check(len(descriptions) >= 16 and struct.unpack_from(">I", descriptions, 4)[0] == 1, "track count")
    (codec, body), = atoms(descriptions[8:])
    time = one(table, b"stts")
    n, = struct.unpack_from(">I", time, 4)
    check(n > 0 and len(time) == 8+8*n, "time table")
    pairs = list(struct.iter_unpack(">II", time[8:]))
    count, = struct.unpack_from(">I", one(table, b"stsz"), 8)
    span = sum(k*t for k, t in pairs)
    check(sum(k for k, _ in pairs) == count and all(k > 0 and t > 0 for k, t in pairs), "media clock mismatch")
    edit = one(one(trak, b"edts"), b"elst")
    check(len(edit) == 20 and struct.unpack_from(">II", edit) == (0, 1), "multiple edits")
    ms, origin, speed = struct.unpack_from(">IiI", edit, 8)
    check(speed == 65536 and abs(ms*30-frames*1000) < 30, "edit rate or span")
    if track == b"vide":
        check(codec == b"avc1" and struct.unpack_from(">HH", body, 24) == (416, 232)
              and count == frames and rate == 15360 and all(t*30 == rate for k, t in pairs)
              and duration-span in (0, 512, 1024), "native picture")
        presentation(table, count, origin, rate//30)
    else:
        check(track == b"soun" and codec == b"alac" and rate == 48000 and origin == 0 and duration == span and
              struct.unpack_from(">H", body, 16)[0] == 2, "unexpected other track")
    return track, duration, count, duration-span


def mp4(data, frames, has_sound):
    movie = one(memoryview(data), b"moov")
    check(struct.unpack_from(">I", one(movie, b"mvhd"), 12)[0] == 1000, "movie timescale")
    tracks = [track_info(t, frames) for k, t in atoms(movie) if k == b"trak"]
    check(Counter(x[0] for x in tracks) == Counter([b"vide"]+([b"soun"] if has_sound else [])),
          "unexpected MP4 track set")
    check(all((count == frames if tag == b"vide" else length == frames*1600)
              for tag, length, count, _ in tracks), "source duration mismatch")
    return next(extra//512 for tag, _, _, extra in tracks if tag == b"vide")


def packets(blob, frames):
    cursor = 0
    clocks, ended = defaultdict(list), set()
    while cursor < len(blob):
        h = blob[cursor:cursor+32]
        kind = h[:4]
        size = int.from_bytes(h[4:8], "big")+8
        check(len(h) == 32 and (kind == b"CRID" if not cursor else kind in (b"@SFV", b"@ALP", b"@SFA"))
              and h[9] == 24 and 32+int.from_bytes(h[10:12], "big") <= size <= len(blob)-cursor
              and kind not in ended, "bad CRI chunk or extent")
        if h[15] == 0:
            clocks[kind].append(struct.unpack_from(">II", h, 16))
        elif h[15] == 2 and blob.startswith(b"#CONTENTS END", cursor+32):
            ended.add(kind)
        cursor += size
    expected = [(i*999//10, 3000) for i in range(frames)]
    check(frames > 0 and clocks[b"@SFV"] == clocks[b"@ALP"] == expected
          and {b"@SFV", b"@ALP"} <= ended, "picture/alpha clock mismatch")
    sound = clocks.get(b"@SFA", [])
    check((not sound and b"@SFA" not in ended) or (sound and b"@SFA" in ended and
          sound == [(max(0, i-1)*100, 2997) for i in range(len(sound))]), "audio clock mismatch")
    return len(sound)


def verify_samples(raw, external, n):
    check(len(raw) == n*8 and raw == external, "embedded PCM mismatch")
    wave = np.frombuffer(raw, "<i4").reshape(n, 2)
    positions = np.flatnonzero(wave.any(axis=1))
    return dict(pcm_sha256=sha(raw), samples=n, nonzero=len(positions),
                first=int(positions[0]) if len(positions) else None,
                end=int(positions[-1])+1 if len(positions) else None)


def measure(pair):
    row, blob = pair
    fmt = ["-map", "0:a:0", "-c:a", "pcm_s32le", "-f", "s32le", "-"]
    pre = [*tr.cz.old.FF, "-xerror", "-i"]
    src = subprocess.check_output(pre+["pipe:0"]+fmt, input=blob, timeout=60)
    old = subprocess.check_output(pre+[row["path"]]+fmt, timeout=60)
    return dict(identity=row["identity"], owner=row["owner"], name=row["name"],
                **verify_samples(src, old, row["frames"]*1600), use_embedded=False)


def inventory(root, pins):
    _, db, packs = tr.audit.sources(root, pins)
    subset, = geo.readback(root, pins, matrix.OUT, overlap.tail.V493, ["SOURCES.csv"])
    scope = geo.keyed(subset, "identity")
    sources, audible = [], []
    with ExitStack() as stack:
        streams = {key: stack.enter_context(p.open("rb")) for key, (p, off) in packs.items()}
        for z in sorted((db[k] for k in scope), key=lambda x: int(x["global_index"])):
            ident = z["identity"]
            q = scope[ident]
            check(all(q[k] == z[k] for k in ("name", "owner", "mp4_sha256", "visual_sha256"))
                  and q["source_frames"] == z["frames"], "pending source drift")
            pack = ident.split(":")[0]
            raw = tr.audit.silent.raw(streams[pack], packs[pack][1], pack, z)
            frames = int(z["frames"])
            count = packets(raw, frames)
            check(not count or count == frames+(1 if ident == "patch:1268" else 2), "unknown SFA layout")
            file = Path(z["path"])
            buf = file.read_bytes()
            check(sha(buf) == z["mp4_sha256"], "changed preview: "+ident)
            pins[str(file)] = z["mp4_sha256"]
            extra = mp4(buf, frames, bool(count))
            row = dict(identity=ident, owner=q["owner"], name=q["name"], frames=frames,
                container=str(packs[pack][0]), offset=z["offset"], size=z["size"], raw_sha256=z["raw_sha256"],
                path=str(file), mp4_sha256=z["mp4_sha256"], color_sha256=z["color_sha256"],
                alpha_sha256=z["alpha_sha256"], events=q["events"], refs=q["refs"], sfa_packets=count,
                mdhd_excess_ticks_30fps=extra, use_embedded=False)
            sources.append(row)
            if count:
                audible.append((row, raw))
    with ThreadPoolExecutor(max_workers=5) as pool:
        tracks = list(pool.map(measure, audible))
    return sources, tracks


def build(root):
    pins = {}
    refs = geo.pinned(pins, root/tr.sc.COVER/"SUMMARY.json", tr.sc.BASE)["inputs"]
    binary = Path(refs["binary"]["path"])
    geo.history.link(pins, binary, geo.duo.abi.GAME)
    off = tr.audio_off(root, pins, binary)
    check(off == OFF, "no automatic selection or mixing from file audio")
    sources, tracks = inventory(root, pins)
    by_id = geo.keyed(tracks, "identity")
    old, = geo.readback(root, pins, matrix.old.OUT, matrix.V492, ["AUDIO.csv"])
    for z in old:
        row = by_id[z["identity"]]
        check(z["sha256_s32"] == row["pcm_sha256"] and int(z["samples"]) == row["samples"] and
              int(z["nonzero"]) == row["nonzero"], "legacy comparison")
    kuroe, = geo.readback(root, pins, overlap.OUT, V495, ["SUMMARY.json"])
    strongest = kuroe["kuroe_top"]
    layers, = geo.readback(root, pins, matrix.SCENE, matrix.V320, ["LAYERS.csv"])
    bindings, = geo.readback(root, pins, overlap.SLOTS, overlap.V459, ["BINDINGS.csv"])
    prompt = "ac2201_006"
    sound = [s for s in bindings if s["event"] == prompt]
    check(strongest["event"] == prompt and strongest["request"] == "8055" and not strongest["same_pcm"]
          and [(z["first"], z["end"]) for z in layers if z["identity"] == "main:3170"] == [("9", "189")]
          and {(s["bus"], s["request"], s["projected"], s["blocked"]) for s in sound} ==
          {("VOICE", "8055", "16000", "False"), ("SE", "1270", "0", "False")}, "Kuroe source assignment")
    users = defaultdict(list)
    for row in sources:
        if row["identity"] in by_id:
            for e in filter(None, row["events"].split("|")):
                users[e].append(row["identity"])
    roster, linked = [], fam.stages.sel.grouped(bindings)
    for event, ids in sorted(users.items()):
        check(event in linked or event in {row["event"] for row in layers}, "missing layer owner")
        cues = linked[event]
        roster.append(dict(event=event, embedded="|".join(ids),
            nonzero="|".join(i for i in ids if by_id[i]["nonzero"]), playback_policy=off,
            independent="|".join(s["bus"]+":"+s["request"]+"@"+(s["projected"] or "UNBOUND")
                                 for s in cues if s["bus"] != "BGM"),
            excluded_bgm="|".join(s["request"] for s in cues if s["bus"] == "BGM"),
            blocked="|".join(s["request"] for s in cues if s["bus"] != "BGM" and s["blocked"] == "True"),
            restore_file_audio=False, render_allowed=False))
    nonzero = [z for z in tracks if z["nonzero"]]
    check((len(sources), len(tracks), len(nonzero), by_id["main:3170"]["nonzero"]) == (1794, 84, 35, 286004)
          and not by_id["patch:1268"]["nonzero"] and by_id["patch:1268"]["samples"] == 2224000,
          "pending embedded audio population")
    summary = dict(source_count=len(sources), frames=sum(z["frames"] for z in sources),
        mdhd_excess_frames=Counter(str(z["mdhd_excess_ticks_30fps"]) for z in sources),
        embedded=len(tracks), pcm_equal=len(tracks), samples=sum(z["samples"] for z in tracks),
        silent=len(tracks)-len(nonzero), nonzero=len(nonzero), distinct_nonzero=len({z["pcm_sha256"] for z in nonzero}),
        nonzero_by_owner=Counter(z["owner"] for z in nonzero), events=len(roster),
        events_with_nonzero=sum(bool(z["nonzero"]) for z in roster), policy=off,
        unreferenced=[z["identity"] for z in sources if z["sfa_packets"] and not z["events"]],
        render_allowed=False, human_approved=False, upload=False,
        scope="Direct setup in the verified player image. Do not mix the embedded tracks, including main:3170. "
              "Static independent requests are not a measured gain, stop, runtime output or review approval.")
    return fam.stages.policy.outputs(summary, pins, SOURCES=sources, AUDIO=tracks, EVENTS=roster, KUROE=sound)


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
