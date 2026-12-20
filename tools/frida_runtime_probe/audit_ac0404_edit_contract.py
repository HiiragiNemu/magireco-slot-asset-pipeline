"""Audit one ac0404 editorial timeline, without asserting a game exit or writing media."""
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from . import audit_ac0404_picture_evidence as picture
from .audit_final_media_history import check, sha

parent, fam, geo = picture.parent, picture.fam, picture.geo
OUT = "ac0404_edit_contract_v468_20261216"
V467 = "4B78A627432AE3DF6DF2DA9C3A14E44D878E44D2CBAD327268E7965801F64B82"
REGISTRY = "AAF5A6A3826F9412F0DC21974E993135FBA28D4783FA527E9D0FC3FE76F38DE0"
TERMS = "02A13073B787CBB151A08D061E1081F116A5890716079A698B60FD2F94CB044C"
S = 48000 // 30
ENTRY, BRIDGE = "ac0404_001", "ac0404_011"
A, B = "ac0404_002", "ac0404_003"


def ceil_frame(samples):
    return (samples + S - 1) // S


def source_frames(root, pins, layers, sources, events, effect):
    db = geo.pinned(pins, root/"native416_source_bindings_v308_20261212"/"ALL_SOURCES.csv", parent.sc.BINDINGS)
    db = geo.keyed([z for z in db if z["owner"] == fam.F], "identity")
    packs = geo.duo.overlay.containers(pins)
    seq, frames = {}, {}
    for z in sources:
        if not z["event"]:
            continue
        key = z["identity"]
        _, _, ids, stats = fam.base.decode_one(packs, db[key])
        check(stats["sha_pairs"] == z["frame_pairs"] and len(ids) == int(z["frames"]), "picture drift")
        seq[key] = ids
    by = fam.sel.grouped(layers)
    for z in events:
        e, n = z["event"], int(z["frames"])
        path = picture.active(by[e], "BODY", n)
        ids = [seq[key][offset] for key, offset in path]
        check(sha("".join(ids).encode()) == z["body_sequence"], "parent vs picture drift")
        if e == picture.LAST:
            overlay = picture.active(by[e], "OVERLAY", n)
            check(len(effect) == n and all(i == int(o["frame"]) and
                  (o["body"], int(o["body_frame"])) == path[i] and
                  (o["overlay"], int(o["overlay_frame"])) == overlay[i]
                  for i, o in enumerate(effect)), "effect path drift")
            ids = ["rgb:"+o["rgb_sha256"] for o in effect]
        frames[e] = ids
    check(len(seq) == 30 and len(frames) == 16, "body coverage")
    return frames


def partition(audio):
    included, excluded = [], []
    for z in audio:
        if z["bus"] == "BGM":
            check(z["slot"] == "50" and z["policy"] == "EXCLUDE_BGM", "unconfirmed BGM route")
            excluded.append(z)
        else:
            check(z["policy"] == "CHECK_VOICE_OR_SE" and
                  z["slot"] in {"VOICE": {"8", "9", "10"}, "SE": {"3", "4"}}.get(z["bus"], ()),
                  "unexpected retained route")
            included.append(z)
    check(len(geo.keyed(audio, "request")) == 39 and len(included) == 36 and
          {(z["parent"], z["request"]) for z in excluded} == {("631", "226"), ("632", "227"), ("633", "228")}
          and {(z["parent"], z["request"]) for z in included if z["parent"] != z["request"]} ==
          {("631", "419"), ("632", "422"), ("633", "424")}, "sibling request coverage")
    return included, excluded


def decode(pins, tracks):
    waves, proofs = {}, []
    for z in tracks:
        q, path, n = z["request"], Path(z["path"]), int(z["samples"])
        pcm = fam.base.ogg.exact(path, z["sha256"], n)
        pins[str(path)] = z["sha256"]
        check(sha(pcm) == z["pcm_sha256"] and np.isfinite(pcm).all() and
              len(pcm) == n == int(z["end"])-int(z["start"]), "audio bounds")
        proofs.append(parent.rumor.card.base.prior.vorbis.independent_decode(q, path, n, pcm))
        waves[q] = pcm
    check(len({z["pcm_sha256"] for z in proofs}) == 36, "duplicate retained track")
    return waves, proofs


def text_source(pins, name, digest):
    path = Path(__file__).resolve().parent/name
    data = path.read_bytes()
    check(sha(data.replace(b"\r\n", b"\n")) == digest, "text authority drift")
    pins[str(path)] = sha(data)
    return json.loads(data)


def pages(pins, tracks, captions, clocks):
    speakers = text_source(pins, "speaker_display_registry_v1.json", REGISTRY)["speakers"]
    terms = text_source(pins, "translations/ac0914_rumor_review_v435.json", TERMS)["pages"]
    check(any(z["request"] == "8332" and "マギアチャレンジ" in z["text"] and
              "Magia挑战" in z["zh"] for z in terms), "missing terminology")
    info = geo.keyed(captions, "host")
    voices = geo.keyed([z for z in tracks if z["bus"] == "VOICE"], "request")
    check(set(info) == set(geo.keyed(clocks, "host")) and len(info) == 22, "caption coverage")
    out = []
    for row in clocks:
        h, e = row["host"], row["event"]
        c = info[h]
        first, q = int(row["first"]), row["request"]
        check(c["request"] == q and c["event"] == e and c["start_frame"] == row["first"] and
              c["key_end_exclusive"] == row["authored_end"], "caption clock")
        if c["source"] == "PLACEHOLDER":
            check(h == fam.PREFIX+"yac_008" and not (q or c["ja_candidate"] or c["zh_candidate"]), "new line")
            continue
        if not q:
            check(h == fam.PREFIX+"yac_010" and c["source"] == "TEXT_NO_NEW_SOUND" and first == 70,
                  "missing voice")
            q = "3046"
        v = voices[q]
        end = ceil_frame(int(v["end"]))
        if row["request"]:
            check(v["host"] == h and int(v["start"]) == first*S and int(row["voice_end_exclusive"]) == end
                  and v["end"] == c["end_sample"], "voice and page mismatch")
        if h == fam.PREFIX+"yac_009":
            check(q == "3046" and first < 70 < end, "continuation split")
            end = 70
        speaker = h.removeprefix(fam.PREFIX).split("_")[0]
        check(speaker == v["label"].split("_")[1] and e == v["event"] and first < end <= int(row["frames"]),
              "wrong speaker or page interval")
        zh = "到Magia挑战的时间了！" if q == "3057" else c["zh_candidate"]
        check(c["ja_candidate"] and zh, "blank page")
        out.append(dict(event=e, host=h, request=q, starts_voice=bool(row["request"]), source=c["source"],
                        first=first, end=end, key_end=int(row["authored_end"]), lane=int(v["slot"])-8,
                        speaker=speaker, ja_name=speakers[speaker]["ja"], zh_name=speakers[speaker]["zh"],
                        ja=c["ja_candidate"], zh=zh, human_approved=False))
    for q, v in voices.items():
        lines = [z for z in out if z["request"] == q]
        check(lines and sum(z["starts_voice"] for z in lines) == 1 and
              lines[0]["first"]*S == int(v["start"]) and lines[-1]["end"] == ceil_frame(int(v["end"])) and
              all(a["end"] == b["first"] for a, b in zip(lines, lines[1:])), "incomplete voice pages")
    check(len(voices) == 20 and len(out) == 21 and sum(z["source"] == "REQUEST_LABEL_DRAFT" for z in out) == 6,
          "unexpected voice count")
    return out


def overlaps(e, tracks, waves):
    rows = []
    for a, b in combinations(tracks, 2):
        t = max(int(z["start"]) for z in (a, b))
        end = min(int(z["end"]) for z in (a, b))
        if end <= t:
            continue
        check(a["slot"] != b["slot"], "unresolved same-slot overlap")
        x, y = [waves[z["request"]][t-int(z["start"]):end-int(z["start"])] for z in (a, b)]
        rows.append(dict(event=e, a=a["request"], b=b["request"], two_voices=a["bus"] == b["bus"] == "VOICE",
                         first=t, end=end, samples=end-t, **fam.audio.compare(x, y)))
    return rows

def destination(event, frame):
    """Collapse a shared suffix then two copies of one cycle, never to an omitted frame."""
    if event == A and frame >= 97:
        event = B
    if event == B and 120 <= frame < 146:
        frame = 107 + (frame-107) % 13
    return event, frame


def audit_aliases(frames, audible_until, caption_until):
    retained, skipped = {}, []
    for e, ids in frames.items():
        keep = []
        for f, source in enumerate(ids):
            dest, i = destination(e, f)
            if (e, f) == (dest, i):
                keep.append(f)
                continue
            check(0 <= i < len(frames[dest]) and destination(dest, i) == (dest, i) and
                  source == frames[dest][i], "different picture or alias chain")
            for event, pos in ((e, f), (dest, i)):
                check(pos*S >= audible_until[event] and pos >= caption_until[event], "live media in trim")
            skipped.append(dict(event=e, frame=f, kept_event=dest, kept_frame=i, planes=source))
        check(keep and keep[0] == 0 and keep[:ceil_frame(audible_until[e])] ==
              list(range(min(len(ids), ceil_frame(audible_until[e])))), "cut moved audio")
        retained[e] = keep
    return retained, skipped


def extension(event, frames, hold, layers):
    if not hold:
        return []
    start = {ENTRY: 79, BRIDGE: 40}.get(event)
    check(start is not None and layers and all(z["role"] == "BODY" and
          int(z["child_frames"]) == frames and int(z["loop"]) == start for z in layers),
          "unverified extension")
    check(sum(int(z["first"]) == start and int(z["end"]) == frames for z in layers) == 1,
          "missing loop plate")
    return parent.film.frames(0, frames, start, 1, frames+hold)[frames:]


def audio_key(tracks, waves, frame):
    """Zero-padded isolated stereo slices; exact silence is independent of packet boundaries."""
    slices = []
    for z in tracks:
        start = int(z["start"])
        a = max(frame*S, start)
        b = min((frame+1)*S, int(z["end"]))
        if a < b:
            pcm = waves[z["request"]][a-start:b-start]
            if pcm.any():
                block = np.zeros((S, 2), dtype="<f4")
                block[a-frame*S:b-frame*S] = pcm
                block[block == 0] = 0
                slices.append(sha(block))
    return sha("".join(sorted(slices)).encode())


def edit(frames, tracks, cues, waves, layers):
    by_track, by_page = fam.sel.grouped(tracks), fam.sel.grouped(cues)
    eos = {e: max(int(z["end"]) for z in group) for e, group in by_track.items()}
    text_end = {e: max(z["end"] for z in group) for e, group in by_page.items()}
    keep, aliases = audit_aliases(frames, eos, text_end)
    chapters, outputs, pages_out, joints, timeline = [], [], [], [], []
    for e, ids in frames.items():
        first = len(timeline)
        take = keep[e]
        n = len(ids)
        hold = max(0, ceil_frame(eos[e])-n)
        check(not hold or len(take) == n, "trim inside extension")
        length = len(take)+hold
        local = by_track[e]
        joints.extend(overlaps(e, local, waves))
        for z in local:
            q, t, end = z["request"], int(z["start"]), int(z["end"])
            check(0 <= t < n*S and end <= length*S and int(z["parent_frames"]) == n and
                  len(waves[q]) == end-t, "truncated track")
            tail = waves[q][max(0, n*S-t):]
            outputs.append(dict(event=e, request=q, parent=z["parent"], slot=z["slot"], bus=z["bus"],
                                start=first*S+t, end=first*S+end, tail_samples=len(tail),
                                tail_peak=float(np.abs(tail).max()) if len(tail) else 0,
                                tail_nonzero=int(np.any(tail != 0, axis=1).sum()),
                                pcm_sha256=z["pcm_sha256"], file_sha256=z["sha256"]))
        for z in by_page[e]:
            check(0 <= z["first"] < z["end"] <= len(take), "trimmed subtitle")
            pages_out.append(dict(**z, edit_first=first+z["first"], edit_end=first+z["end"]))
        extra = extension(e, n, hold, layers[e])
        for j, t in enumerate(take+extra):
            # Compare a multiset of isolated PCM slices, not a phase-cancelling mix.
            shown = [z for z in by_page[e] if z["first"] <= j < z["end"]]
            check(len({z["lane"] for z in shown}) == len(shown), "colliding captions")
            text = sorted((z["lane"], z["speaker"], z["ja"], z["zh"]) for z in shown)
            timeline.append(dict(frame=first+j, event=e, source_frame=t, editorial_hold=j >= len(take),
                                 picture=ids[t], audio=audio_key(local, waves, j),
                                 pages=sha(json.dumps(text).encode()), lanes=len(shown)))
        chapters.append(dict(event=e, source_frames=n, first=first, end=first+length,
                             omitted=n-len(take), editorial_hold=hold, end_sample=first*S+eos[e],
                             slack=length*S-eos[e], pages=len(by_page[e]), tracks=len(local)))
    index = {(z["event"], z["source_frame"]): z["frame"] for z in timeline if not z["editorial_hold"]}
    for z in aliases:
        z["kept_edit_frame"] = index[z["kept_event"], z["kept_frame"]]
    return chapters, outputs, pages_out, joints, timeline, aliases


def coverage(results, chapters):
    check([z["event"] for z in chapters] == [ENTRY, BRIDGE]+[z["result"] for z in results],
          "first occurrence order")
    by = geo.keyed(chapters, "event")
    out = []
    for z in results:
        check(z["entry"] == ENTRY and z["optional"] == BRIDGE, "unexpected entry")
        for field, optional in (("direct_row", False), ("optional_row", True)):
            path = [ENTRY]+([BRIDGE] if optional else [])+[z["result"]]
            out.append(dict(row=int(z[field]), events="|".join(path),
                            chapter_starts="|".join(str(by[e]["first"]) for e in path),
                            single_session=False))
    check(sorted(z["row"] for z in out) == list(range(28)), "incomplete selector table")
    return sorted(out, key=lambda z: z["row"])


def build(root):
    pins = {}
    src, events, effect = geo.readback(root, pins, picture.OUT, V467,
                                       ["SOURCES.csv", "EVENTS.csv", "EFFECT.csv"])
    cuts, layers, clocks = geo.readback(root, pins, parent.OUT, picture.V466,
                                        ["CUTS.csv", "LAYERS.csv", "CAPTION_CLOCKS.csv"])
    audio, caps, results = geo.readback(root, pins, fam.OUT, parent.prior.V464,
                                        ["AUDIO.csv", "CAPTIONS.csv", "RESULTS.csv"])
    check([(z["event"], z["frames"]) for z in cuts] == [(z["event"], z["frames"]) for z in events],
          "changed cuts")
    tracks, excluded = partition(audio)
    cues = pages(pins, tracks, caps, clocks)
    frames = source_frames(root, pins, layers, src, events, effect)
    waves, proofs = decode(pins, tracks)
    chapters, outputs, timed, joints, timeline, aliases = edit(frames, tracks, cues, waves, fam.sel.grouped(layers))
    selectors = coverage(results, chapters)
    check(Counter(z["event"] for z in aliases) == {A: 53, B: 26} and len(timeline) == 2285 and
          {z["event"]: z["editorial_hold"] for z in chapters if z["editorial_hold"]} == {ENTRY: 31, BRIDGE: 21},
          "unexpected editorial change")
    check({z["request"]: z["tail_samples"] for z in outputs if z["tail_samples"]} ==
          {"620": 48629, "630": 32001} and all(z["slack"] >= 0 for z in chapters), "tail mismatch")
    pairs = [z for z in joints if z["two_voices"]]
    check(sorted(z["samples"] for z in pairs) == [234, 234, 2329, 4462, 43647] and
          max(z["lanes"] for z in timeline) == 3, "missing dialogue")
    runs = parent.rumor.story.alias.repeated_runs([(z["picture"], z["audio"], z["pages"]) for z in timeline], 12)
    check(not runs, f"unresolved duplicate candidates: {runs[:3]}")
    summary = dict(selector_rows=len(selectors), outcomes=len(results), chapters=len(chapters),
                   single_pass_frames=sum(map(len, frames.values())), omitted_frames=len(aliases),
                   editorial_holds=sum(z["editorial_hold"] for z in chapters), frames=len(timeline),
                   samples=len(timeline)*S, voice_pairs=len(pairs), voice_tracks=20, se_tracks=16,
                   separate_decodes=len(proofs), excluded_bgm=len(excluded), pages=len(timed), drafts_from_labels=6,
                   residual_12_frame_matches=len(runs), runtime_exit_verified=False,
                   scope="Editorial hypothesis. Ordered by first selector, not a single session. Two bounded "
                         "loop extensions protect SE through source EOS; not observed waits. Comparison uses bound "
                         "picture identities, isolated PCM slices and both draft languages, not rendered AV.",
                   render_allowed=False, human_approved=False, upload=False)
    return fam.stages.policy.outputs(summary, pins, CHAPTERS=chapters, SELECTORS=selectors, CUES=timed,
                                     TRACKS=outputs, OVERLAPS=joints, DECODE=proofs, EXCLUDED_BGM=excluded,
                                     TIMELINE=timeline, ALIASES=aliases)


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
