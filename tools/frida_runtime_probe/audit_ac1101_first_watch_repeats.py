"""Audit ac1101 first-watch repeats at source RGB, physical stereo PCM and page granularity."""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations
from pathlib import Path

import numpy as np

from . import audit_native416_first_watch_burns as burns
from . import audit_native416_vorbis_origin as ogg
from . import audit_native416_event_commands as commands
from . import repair_ac1101_dual_stream as alpha
from . import repair_ac1103_shared_entries as pairs
from . import repair_native416_limiter_clock as limiter
from .audit_final_media_history import check, sha

geo, fam, pg = burns.geo, burns.fam, burns.pg
OUT = "ac1101_first_watch_repeats_v482_20261216"
V329 = "FC2C60AF0BA07D3E7DDC4BBE12DE942CE2367D9389AA127162269C7D076FBC55"
V454 = "5156303F0E376DAC6004535C5156B150E7D412CFB1EFC68481D910CF4EC27286"
V481 = "D913DAEE5CB8F1C2C375C6DBE8C586173502D8C2F65570A0B5B499234A52CF15"
SPF = 1600
INTRO = ("ac1101_001", "ac1101_008", "ac1101_009", "ac1101_010")
EXACT = ((77, 461, 133), (287, 671, 97))


def routes(events, chapters):
    seq = defaultdict(dict)
    for z in events:
        if z["family"] != "ac1101":
            continue
        for item in z["selector_visits"].split("|"):
            key, route, at = map(int, item.split(":"))
            check(key == 53 and at not in seq[route], "slot repeated")
            seq[route][at] = z["event"]
    order = {z["event"]: i for i, z in enumerate(chapters)}
    check(sorted(seq) == list(range(31)) and len(order) == len(chapters) == 13, "route count")
    result = []
    for i, slots in sorted(seq.items()):
        path = [slots[j] for j in sorted(slots)]
        idx = [order[e] for e in path]
        check(idx == sorted(set(idx)), "route order")
        result.append(dict(route=i, selectors="|".join(map(str, sorted(slots))), events="|".join(path),
                           chapters="|".join(str(j+1) for j in idx), native_session=False))
    check({s for z in result for s in z["events"].split("|")} == set(order) and
          len({z["events"] for z in result}) == 31, "branch coverage")
    return result


def decode(v):
    with Path(v["pack"]).open("rb") as stream:
        stream.seek(int(v["offset"]))
        raw = stream.read(int(v["size"]))
    check(sha(raw) == v["raw_sha256"], "slice drift")
    n, h, w = [int(v[field]) for field in ("frames", "height", "width")]
    read = alpha.overlay.media.decode
    rgb = np.frombuffer(read(raw, fmt="rgb24"), "u1").reshape(n, h, w, 3)[:, ::-1]
    y = np.frombuffer(read(raw, "0:v:1", "yuv420p"), "u1").reshape(n, h*w*3//2)[:, :h*w]
    check(sha(y.tobytes()) == v["raw_y_sha256"] and int(y.min()) == int(v["alpha_min"])
          and int(y.max()) == int(v["alpha_max"]), "alpha drift")
    return rgb, y.reshape(n, h, w)[:, ::-1]


def pictures(sources, schedule, chapters, path):
    """Reuse the actual v329 compositor and require every chapter and the whole digest to match."""
    by_id = geo.keyed(sources, "identity")
    check(len(by_id) == 35 and len(schedule) == 51, "layer scope")
    decoded = np.frombuffer(alpha.overlay.media.decode(path), "u1").reshape(alpha.FRAMES, 232, 416)
    cache, remaining, total, hashes, error = {}, Counter(z["identity"] for z in schedule), hashlib.sha256(), [], []

    def fetch(row):
        key = row["identity"]
        if key not in cache:
            cache[key] = decode(by_id[key])
        remaining[key] -= 1
        check(by_id[key]["source"] == row["name"] and remaining[key] >= 0, "source drift")
        return cache[key] if remaining[key] else cache.pop(key)

    for chapter in chapters:
        rows = [dict(z, first=int(z["first"]), end=int(z["end"]), global_first=int(z["global_first"]))
                for z in schedule if z["event"] == chapter["event"]]
        frame = np.empty((int(chapter["prior_frames"]), 232, 416, 3), "u1")
        proof = alpha.compose(frame, rows, fetch, {})
        check({k: str(v) for k, v in proof.items()} == chapter, "changed chapter")
        for a in range(0, len(frame), 30):
            b = len(hashes)+a
            x = frame[a:a+30].astype("f4")
            y = x[..., 0]*.299+x[..., 1]*.587+x[..., 2]*.114
            error.extend(abs(y-decoded[b:b+len(x)]).mean((1, 2)).tolist())
        total.update(frame)
        hashes.extend(sha(x) for x in frame)
    check(total.hexdigest().upper() == alpha.REPLAY_SHA and not cache and not any(remaining.values()) and
          max(error) < 6 and len(hashes) == alpha.FRAMES, "picture replay")
    return hashes, max(error)


def samples(mix, pins, ops):
    check(len(mix["excluded"]) == 2 and all(z["disposition"] == "EXCLUDE_BGM" and
          z["request"] == "229" for z in mix["excluded"]), "bus exclusion")
    commands_by_event = {(z["event"], z["ref20"]): z for z in ops if z["family"] == "ac1101"
                         and z["operation"] == "PLAY"}
    check(len(commands_by_event) == 22, "play count")
    for item in mix["excluded"]:
        row = commands_by_event.pop((item["event"], item["request"]))
        check(row["bus"] == "BGM" and row["nominal_slots_1"] == "50", "BGM command")
    spans = geo.keyed(mix["chapters"], "event")
    waves, ledger = {}, []
    buf = np.zeros((alpha.FRAMES*SPF, 2), "<f4")
    for z in mix["cues"]:
        digest, q, e = z["sha256"], z["request"], z["unit"]
        source = z["source"]
        check(mix["sources"][source] == digest and z["bus"] in ("VOICE", "SE"), "audio source")
        if digest not in waves:
            waves[digest] = ogg.exact(Path(source), digest, z["granule"])
            pins[source] = digest
        wave = waves[digest]
        a, n = z["destination_sample"], z["samples"]
        check(n <= len(wave) == z["granule"] and not np.any(wave[n:]) and
              a == spans[e]["start_frame"]*SPF+z["start_sample"] and
              a+n <= spans[e]["end_frame_exclusive"]*SPF, "audio scope")
        if z["bus"] == "SE":
            op = commands_by_event.pop((e, q))
            check(int(op["sound_id"]) == z["sound_id"] and op["bus"] == "SE" and
                  int(op["delay_ms"])*48 == z["start_sample"], "SE timing")
        buf[a:a+n] += wave[:n]
        nz = np.flatnonzero(np.any(wave[:n] != 0, axis=1))
        ledger.append(dict(event=e, request=q, sound=z["sound_id"], bus=z["bus"], start=a, end=a+n,
                           local=z["start_sample"], samples=n, source_sha256=digest, pcm_sha256=sha(wave),
                           nonzero_end=a+int(nz[-1])+1 if len(nz) else a, silent=not len(nz)))
    buf *= mix["gain"]
    check(not commands_by_event and len(waves) == 37 and sha(buf) == mix["pcm_sha256"] and
          Counter(z["bus"] for z in ledger) == {"VOICE": 29, "SE": 20} and
          [z["request"] for z in ledger if z["silent"]] == ["1039", "1039"], "mix drift")
    return buf, ledger


def tags(pages, report, calls):
    texts = [[] for _ in range(alpha.FRAMES)]
    links = []
    expected = {(z["event"], z["request"]) for z in calls if z["bus"] == "VOICE"}
    for i, z in enumerate(report["captions"]["page_windows"], 1):
        a, b = z["start"], z["end"]
        check(z["page"] == i and 0 <= a < b <= len(texts), "bad page")
        if z["requests"]:
            expected.remove((z["event"], z["requests"]))
        lines = {}
        for lang in pg.LANG:
            page, = [v for v in pages if v["group"] == "6" and v["edition"] == lang and int(v["page"]) == i]
            check((a, b) == (int(page["first"]), int(page["end"])), "caption interval drift")
            lines[lang] = page["text"]
        for t in range(a, b):
            texts[t].append((lines["ja"], lines["zh"]))
        links.append(dict(page=i, event=z["event"], request=z["requests"], first=a, end=b, **lines))
    check(not expected and len(links) == 31, "missing voice")
    return list(map(tuple, texts)), links


def title_voices(calls):
    # Independent title effects differ by colour. Compare isolated recordings, not their sums.
    voices = [z for z in calls if z["event"] in INTRO and z["bus"] == "VOICE" and z["local"] == 30*SPF]
    check([z["event"] for z in voices] == list(INTRO) and
          [z["request"] for z in voices] == ["8369", "8369", "8373", "8373"], "title request drift")
    for field in ("source_sha256", "pcm_sha256"):
        a, b, c, d = [z[field] for z in voices]
        check(a == b != c == d, "voice variants lost")


def split_matches(keys, starts):
    """Separate cross-chapter recurrence from a single frozen frame with many matching diagonals."""
    ids = np.searchsorted(starts, np.arange(len(keys)), side="right")-1
    repeated = []
    for match in pairs.all_runs(keys):
        left, right, count = [match[k] for k in ("left", "right", "frames")]
        if count < 12:
            continue
        if ids[left] != ids[right]:
            check(ids[left] == ids[left+count-1] and ids[right] == ids[right+count-1], "spans chapters")
            repeated.append((left, right, count))
    return repeated


def repeat_records(keys, chapters, decoded):
    starts = [z["start_frame"] for z in chapters]
    matches = split_matches(keys, starts)
    check(tuple(matches) == EXACT, "cross-chapter signature drift")
    out = []
    for a, b, n in matches:
        i, j = [int(np.searchsorted(starts, t, side="right"))-1 for t in (a, b)]
        x, y = [decoded[t*SPF:(t+n)*SPF].astype("f8") for t in (a, b)]
        score = float(np.sum(x*y)/np.sqrt(np.sum(x*x)*np.sum(y*y)))
        check(score > .99 and a-starts[i] == b-starts[j] == 77, "AAC or local start")
        out.append(dict(first=chapters[i]["event"], second=chapters[j]["event"], left=a, right=b,
                        frames=n, end_left=a+n, end_right=b+n, local=77, aac_cosine=round(score, 9)))
    return out

def build(root):
    pins = {}
    first, edition = geo.readback(root, pins, pg.screen.origin.REGISTRY, pg.screen.origin.V451,
                                  ["FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv"])
    watch, = [z for z in first if z["group"] == "6"]
    records = geo.keyed([z for z in edition if z["group"] == "6"], "edition")
    report = geo.pinned(pins, Path(watch["evidence_path"]), watch["evidence_sha256"])
    ref = report["source_evidence"]
    source = geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    prior, chapters, schedule, sources, unbound, effects = geo.readback(root, pins, alpha.OUT, V329,
        ["SUMMARY.json", "CHAPTERS.csv", "SCHEDULE.csv", "SOURCES.csv", "UNBOUND.csv", "UNRESOLVED_SOUNDS.csv"])
    events, ops = geo.readback(root, pins, commands.OUT, V454, ["EVENTS.csv", "COMMANDS.csv"])
    pages, = geo.readback(root, pins, pg.OUT, burns.V480, ["PAGES.csv"])
    totals, = geo.readback(root, pins, burns.OUT, V481, ["TRACKS.csv"])
    check(report["family"] == source["family"] == "ac1101" and report["alpha"]["replay"] == alpha.REPLAY_SHA
          and report["human_approved"] is False and not source["publication_approved"] and source["strict_no_bgm"]
          and not source["child_local_only_timing_leak_count"] and not source["blocked_p16_p17_p18_leak_count"],
          "scope drift")
    for item in report["media"]:
        l, path = item["edition"], Path(item["path"])
        check(records[l]["sha256"] == item["sha256"] and records[l]["path"] == str(path)
              and records[l]["status"] == "FIRST_WATCH", "old delivery mismatch")
        geo.history.link(pins, path, item["sha256"])
        check(alpha.cap.stream_sha(path, "a:0") == source["checks"]["none"]["aac_sha256"]
              == report["checks"][l]["aac"] == prior["prior_aac_sha256"], "AAC drift")
    none = Path(records["none"]["path"])
    check(set(records) == {"none", *pg.LANG} and none.samefile(alpha.path_at(root/alpha.OUT, "none"))
          and len([t for t in totals if t["group"] == "6" and int(t["pages"]) == 31 and
                   int(t["active"]) == 1825 and int(t["max_residual"]) == 0]) == 2, "wrong base")
    mix = source["mix"]
    paths = routes(events, mix["chapters"])
    for z, cue in zip(chapters, mix["chapters"], strict=True):
        check(z["event"] == cue["event"] and int(z["prior_frames"]) ==
              cue["end_frame_exclusive"]-cue["start_frame"], "chapter extent")
    hashes, worst = pictures(sources, schedule, chapters, none)
    buf, calls = samples(mix, pins, ops)
    text, links = tags(pages, report, calls)
    keys = [(rgb, sha(buf[i*SPF:(i+1)*SPF]), text[i]) for i, rgb in enumerate(hashes)]
    decoded = limiter.audio(none)
    check(len(buf) <= len(decoded) < len(buf)+1024, "AAC extent")
    repeated = repeat_records(keys, mix["chapters"], decoded)
    check([z["event"] for z in chapters[:4]] == list(INTRO), "opening order")
    contrasts = []
    for x, y in combinations(mix["chapters"][:4], 2):
        a, b = x["start_frame"], y["start_frame"]
        n = min(x["end_frame_exclusive"]-a, y["end_frame_exclusive"]-b)
        eq = [pg.screen.intervals(np.array([keys[a+i][j] == keys[b+i][j] for i in range(n)]))
              for j in (0, 1, 2)]
        check(eq[0] == [(60, n)] and eq[2] == [(0, n)], "title or caption drift")
        contrasts.append(dict(first=x["event"], second=y["event"], frames=n,
                              picture=eq[0], pcm=eq[1], text=eq[2]))
    title_voices(calls)
    frozen = [dict(first=a, end=b, frames=b-a) for a, b in pg.screen.intervals(
        np.array([not x[2] and not buf[i*SPF:(i+1)*SPF].any() and
                  (i == 0 or x[0] == keys[i-1][0]) for i, x in enumerate(keys)])) if b-a >= 12]
    check(frozen == [dict(first=1524, end=1558, frames=34)] and not decoded[1524*SPF:1558*SPF].any(),
          "silent tail drift")
    frames = [dict(frame=i, rgb=z[0], pcm=z[1], text=sha(repr(z[2]).encode()), pages=len(z[2]))
              for i, z in enumerate(keys)]
    check(len(unbound) == 10 and {z["request"] for z in effects} == {"947", "1040"}, "open items")
    summary = dict(group=6, family="ac1101", frames=len(frames), events=len(chapters), routes=len(paths),
                   prior_sha256={k: z["sha256"] for k, z in records.items()}, action="WITHDRAW_FIRST_WATCH",
                   distinct_frame_tuples=len(set(keys)), cross_chapter_frames=sum(z["frames"] for z in repeated),
                   editorial_silent_tail=frozen, aac_sha256=prior["prior_aac_sha256"], pcm=mix["pcm_sha256"],
                   worst_luma_mae=round(worst, 6), unresolved_effects=[947, 1040], missing_add_slots=10,
                   human_approved=False, upload=False, render_allowed=False,
                   scope="Two maximal exact RGB, PCM and bilingual page runs >=12 frames across chapters. "
                         "The AAC similarities are decoded corroboration, not bit-identical video claims. "
                         "Do not sum self-overlapping freeze windows or discard alternate title voices.")
    return fam.stages.policy.outputs(summary, pins, REPEATS=repeated, CONTRASTS=contrasts, ROUTES=paths,
                                     FRAMES=frames, CALLS=calls, PAGES=links)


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
