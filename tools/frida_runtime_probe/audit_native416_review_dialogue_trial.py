"""External trial captions for existing, hash-bound NONE editions. Never render or replace movies."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_review_burn_coverage as coverage
from . import audit_native416_review_voice_sidecars as trial
from .audit_final_media_history import check, sha

geo, fam, stages, pg = trial.geo, trial.fam, trial.stages, trial.pg
burns, audio = trial.dwell.burns, coverage.audio
V546 = "AA241203651A011F2E58BFF3C540791BD80C70E285BAE58A6598CE370F48DC28"
V549 = "9DC8A84CA4D89DA5391924EA35C738976CE57E6913B438DB745A0801A13D3366"
OUT = "native416_review_dialogue_trial_v550_20261216"


def replicated(windows):
    """The six color takes have distinct mixes but a common recorded tail underneath."""
    rows = [w for w in windows if w["group"] == "37" and w["kind"] == "TAIL"]
    check(len(rows) == len({t["ordinal"] for t in rows}) == 6 and
          {t["request"] for t in rows} == {"2845"} and
          len({(t["sha256"], t["end_active"], t["end_strong"], t["rms"]) for t in rows}) == 1 and
          all(float(t["cosine"]) >= .70 and .27 <= float(t["gain"]) <= .30 and
              abs(float(t["alternative_gain"])) < .003 for t in rows), "uncorroborated color takes")
    return {(z["group"], z["ordinal"]) for z in rows}


def propose(w, prior_end, cap, repeated):
    """Return a trial end only. No earlier start and no new page or wording."""
    kind = w["kind"]
    check(kind in ("TAIL", "GAP", "LEAD"), "invalid region")
    if kind == "LEAD":
        return prior_end, "KEEP_ONSET"
    a, b = int(w["first_sample"]), int(w["stop_sample"])
    check(a == prior_end*1600 and a < b and cap >= prior_end, "window origin")
    if kind == "GAP":
        check(b == cap*1600, "not an internal gap")
    if int(w["strong"]) < 5:
        return prior_end, "BELOW_50MS"
    if float(w["cosine"]) < .90 and not (kind == "TAIL" and repeated):
        return prior_end, "LOW_SEPARATION"
    if kind == "GAP":
        if int(w["active"])*2 < int(w["blocks"]) or int(w["first_active"]) > 1:
            return prior_end, "PAUSE"
        return cap, "BRIDGE_SAME_TAKE"
    check(0 < int(w["end_strong"]) <= int(w["end_active"]) <= int(w["blocks"]) and
          a+int(w["end_active"])*480 <= b, "invalid last block")
    if a+int(w["end_strong"])*480 > cap*1600:
        return prior_end, "STRONG_AT_BOUNDARY"
    end = (a+int(w["end_active"])*480+1599)//1600
    return min(end, cap), "TAIL_TO_LIMIT" if end > cap else "TAIL_TO_ACTIVITY"


def decisions(windows, coverage_rows, pages, voices):
    repeated = replicated(windows)
    by_voice = {(v["group"], v["ordinal"]): v for v in voices}
    by_page = {(t["group"], int(t["page"])): t for t in pages}
    check(len(by_voice) == len(voices) == 183 and len(by_page) == len(pages) == 244, "receipt count")
    result, changes = [], {}
    for w, c in zip(windows, coverage_rows, strict=True):
        group, kind = w["group"], w["kind"]
        check(all(w[k] == c[k] for k in ("group", "event", "request", "ordinal", "page", "active", "strong"))
              and (w["first_sample"], w["stop_sample"], kind) == (c["start"], c["stop"], c["region"]),
              "wrong window")
        voice_key = group, w["ordinal"]
        voice = by_voice[voice_key]
        page = int(w["page"])-(kind == "GAP")
        key = group, page
        now, following = by_page[key], by_page.get((group, page+1))
        check(all(w[k] == voice[k] == now[k] for k in ("ordinal", "event", "request"))
              and voice["sha256"] == w["sha256"], "wrong placement")
        if kind == "GAP":
            check(following and following["ordinal"] == w["ordinal"] and
                  int(following["part"]) == int(now["part"])+1, "other speaker or recording")
        old, cap = int(now["end"]), int(voice["chapter_end"])
        if following:
            cap = min(cap, int(following["first"]))
        end, action = propose(w, old, cap, voice_key in repeated)
        if end != old:
            check(key not in changes and old < end <= cap, "unsafe extension")
            changes[key] = end
        result.append(dict(group=group, page=page, event=w["event"], request=w["request"],
                           ordinal=w["ordinal"], region=kind, first=now["first"], previous_end=old, end=end,
                           cap=cap, other_pages=c["other_pages"], strong=w["strong"], active=w["active"],
                           cosine=w["cosine"], decision=action, extra_frames=end-old))
    return result, changes


def track_for(track, placements, lang, n, changes):
    prior_end = 0
    candidate, intervals = [], []
    for z, p in zip(track, placements, strict=True):
        key = z["group"], int(z["page"])
        check(all(z[k] == p[k] for k in ("group", "page", "first", "end")) and z["edition"] == lang
              and key[1] == len(candidate)+1 and int(z["lost"]) == 0
              and sha(z["text"].encode()) == p[lang+"_sha256"], "page drift")
        a, b = int(z["first"]), changes.get(key, int(z["end"]))
        check(prior_end <= a < int(z["end"]) <= b <= n, "overlap or trim")
        candidate.append(dict(start_ms=trial.ms(a), end_ms=trial.ms(b), text=z["text"]))
        prior_end = b
        intervals.append((a, b))
    return candidate, intervals


def check_srt(tmp, track, candidate, intervals, n, style, fonts):
    """Compare every frame against the original v480 glyph for its page, not a set of unique masks."""
    profile = [dict(z, size=int(z["size"])) for z in track]
    ref = pg.probe(tmp, profile, style, fonts, 0)
    check([sha(x) for x in ref] == [z["mask_sha256"] for z in track], "font or source drift")
    src = tmp/"probe.srt"
    pg.sr.write_srt(src, candidate)
    check(pg.sr.parse_srt(src) == candidate, "text round trip")
    vf = pg.filter_spec(style, profile[0]["size"], fonts[profile[0]["font_dir"]], 0)
    args = [*burns.FF, "-f", "lavfi", "-i", "color=color=gray:s=416x232:r=30", "-frames:v", str(n),
            "-vf", vf+",extractplanes=y,crop=416:80:0:152", "-fps_mode", "passthrough",
            "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    with burns.pipe(subprocess.Popen(args, cwd=tmp, stdout=subprocess.PIPE,
                                      stdin=subprocess.DEVNULL)) as stream:
        page = 0
        for i in range(0, n, 80):
            chunk = burns.read(stream, min(80, n-i), 1)[:, 0]
            for f, frame in enumerate(chunk, i):
                while page < len(intervals) and f >= intervals[page][1]:
                    page += 1
                if page < len(intervals) and f >= intervals[page][0]:
                    check(np.array_equal(frame, ref[page, 152:]), f"unexpected page on frame {f}")
                else:
                    check(frame.max() == frame.min(), f"unexpected caption on frame {f}")
    return src.read_bytes()


def guide(bindings, changes):
    lines = ["# 日中字幕对照试校 · 仅供播放", "",
             "先打开下表中对应的 NONE 长片，将同组 __zh.srt 或 __ja.srt 拖进播放器。只选一种字幕、延迟设为零。",
             "不要叠到 ZH 或 JP 烧录版上。关掉外挂即恢复原片；比较时打开同组旧烧录版。无需重新下载视频。",
             "04、22 沿用 v546；其余仅试延长尾字或让同一录音的两个字幕页相接。判断以听感为准，并非官方逐字时码。",
             "优先听 11 的 00:08.500、12 的 00:04.400、39 的 00:14.233、40 的 01:46.900。",
             "37 六种演出使用同一录音，可先听第一处。没有生成新视频，也未批准投稿。", "",
             "| 组 | 中文字幕 | 日文字幕 | 对应 NONE 原片 |", "|---|---|---|---|"]
    for k in sorted({int(z["group"]) for z in bindings}):
        zh, ja = [next(z for z in bindings if int(z["group"]) == k and z["edition"] == lang)
                  for lang in ("zh", "ja")]
        check(zh["use_with_none"] == ja["use_with_none"], "different NONE versions")
        lines.append(f'| {k:02d} | {zh["srt"]} | {ja["srt"]} | `{zh["use_with_none"]}` |')
    lines.extend(["", "## 逐处对照（分:秒；旧→试校）", "", "| 组 | 页 | 请求 | 起点 | 终点 |", "|---|---|---|---|---|"])

    def clock(f):
        minutes, frames = divmod(int(f), 1800)
        return f"{minutes:02d}:{frames/30:06.3f}"

    for z in sorted(changes, key=lambda x: (int(x["group"]), int(x["page"]))):
        lines.append(f'| {int(z["group"]):02d} | {z["page"]} | {z["request"]} | '
                     f'{clock(z["previous_first"])} → {clock(z["first"])} | '
                     f'{clock(z["previous_end"])} → {clock(z["end"])} |')
    return ("\n".join(lines)+"\n").encode("utf-8-sig")


def build(root):
    pins = {}
    files, proof = geo.readback(root, pins, coverage.OUT, V549, ["FILES.csv", "WINDOWS.csv"])
    pages, voices = audio.binding(root, pins, "PAGES.csv", "VOICES.csv")
    windows, = geo.readback(root, pins, audio.OUT, coverage.V548, ["WINDOWS.csv"])
    source, = geo.readback(root, pins, pg.OUT, burns.V480, ["PAGES.csv"])
    bindings, amended = geo.readback(root, pins, trial.OUT, V546, ["BINDINGS.csv", "CHANGES.csv"])
    style, fonts = pg.resources(root, pins)
    actions, changes = decisions(windows, proof, pages, voices)
    groups = sorted({int(k) for k, _ in changes})
    check(groups == [9, 10, 11, 12, 14, 15, 36, 37, 39, 40] and len(changes) == 39, "trial scope")
    carry, docs = {}, {}
    for t in bindings:
        path = root/trial.OUT/t["srt"]
        geo.history.link(pins, path, t["sha256"])
        geo.history.link(pins, Path(t["use_with_none"]), t["none_sha256"])
        check(t["group"] in ("4", "22") and Path(t["srt"]).name == t["srt"], "carry scope")
        carry[Path(t["srt"])] = path
    for z in actions:
        if z["extra_frames"]:
            amended.append(dict(group=z["group"], event=z["event"], request=z["request"], page=z["page"],
                                previous_first=z["first"], previous_end=z["previous_end"], first=z["first"],
                                end=z["end"], start_ms=trial.ms(int(z["first"])), end_ms=trial.ms(z["end"]),
                                word_change=False, audio_change=False))
    for k in groups:
        group = str(k)
        movie, = [v for v in files if v["group"] == group and v["edition"] == "none"]
        path, n = Path(movie["delivery"]), int(movie["frames"])
        geo.history.link(pins, path, movie["sha256"])
        placements = [z for z in pages if z["group"] == group]
        reference = None
        for lang in trial.dwell.LANG:
            track = [z for z in source if z["group"] == group and z["edition"] == lang]
            candidate, intervals = track_for(track, placements, lang, n, changes)
            check(reference is None or reference == intervals, "different edition clocks")
            reference = intervals
            family, = {z["family"] for z in track}
            key = f"{k:02d}_{family}__{lang}.srt"
            with TemporaryDirectory() as tmp:
                docs[key] = check_srt(Path(tmp), track, candidate, intervals, n, style, fonts)
            bindings.append(dict(group=group, edition=lang, srt=key, sha256=sha(docs[key]), pages=len(track),
                                 use_with_none=str(path), none_sha256=movie["sha256"], checked_frames=n,
                                 changed_media=False, upload=False, human_approved=False))
    check(len(carry) == 4 and len(docs) == 20 and len(amended) == 44, "incomplete trial")
    summary = dict(groups=len(groups)+2, new_groups=len(groups), sidecars=len(bindings), hardlinks=len(carry),
                   language_pairs=len(amended), new_pairs=len(changes), decisions=dict(Counter(
                       z["decision"] for z in actions)), new_frames_checked=sum(int(z["checked_frames"])
                       for z in bindings if int(z["group"]) in groups),
                   human_approved=False, render_allowed=False, media_changed=False, upload=False,
                   scope="Editorial dwell trial over existing NONE only; no word inference or game timing claim.")
    out = stages.policy.outputs(summary, pins, DECISIONS=actions, CHANGES=amended, BINDINGS=bindings)
    docs["00_先看这里.md"] = guide(bindings, amended)
    out.update(docs)
    digests = {k: sha(v) for k, v in docs.items()}
    digests.update({k.name: pins[str(v)] for k, v in carry.items()})
    out["SHA256SUMS.txt"] += "".join(f"{h}  {k}\n" for k, h in sorted(digests.items())).encode()
    return out, carry


def run(root, mode):
    docs, carry = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, carry, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
