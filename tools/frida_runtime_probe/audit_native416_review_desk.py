"""Build a read-only offline review desk for v483. No new video or review tree."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import quote

from . import audit_native416_trim_audio as trim
from .audit_final_media_history import check, sha

geo, fam, mapping = trim.geo, trim.fam, trim.mapping
trial, hub = trim.audio.trial, trim.audit.draft
OUT = "native416_review_desk_v581_20261216"
PAGE = "00_打开复看.html"
HUB = "manual_review_native416_authoritative_longforms"
ENTRY = "00_长片复看台_v581.html"
TEMPLATE = Path(__file__).with_name("native416_review_desk.html")
V550 = "B97BFAA89E42934159CD6FB19BD1356EB372710F6F362AB79182CFF577E11E4E"
V580 = "FD46E9F67BE4204CACB6F8AEEA76C391474406608862636DF653DFF3B9A7F4FA"
BLOCKED = {"ac0921", "ac6003", "ac6004", "ac6005", "ac7204"}
LANG = {"zh": "ZH", "ja": "JP", "none": "NONE", "material": "MATERIAL"}


def data_html(template, content):
    token = "@@PLAYBACK_INDEX@@"
    check(template.count(token) == 1, "template drift")
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return template.replace(token, data).encode("utf-8")


def media_link(root, folder, path):
    check(folder.parent.parent == root and folder.resolve(strict=True) == folder
          and path.is_relative_to(folder) and ".." not in path.parts and path.resolve(strict=True) == path
          and path.is_file() and path.suffix == ".mp4", "invalid review file")
    return "../"+quote(path.relative_to(root).as_posix(), safe="/")


def group_identity(ready, scope, holds, blocked):
    accepted = {z["sha256"] for z in ready}
    check(len(accepted) == len(ready) == 30 and len(scope) == 116 and
          len({s["family"] for s in scope}) == 116 and
          {s["family"] for s in scope if s["status"] == "QUARANTINED"} == blocked and
          {s["family"] for s in scope if s["status"] == "HOLD"} == {h["family"] for h in holds} and
          all(s["human_approved"] == s["publish"] == "False" for s in scope), "family status changed")
    visible = [s for s in scope if s["status"].startswith("FIRST_WATCH")]
    check(len(visible) == 32 and {z["sha256"] for z in visible} == accepted and
          not accepted.intersection(h["sha256"] for h in holds), "wrong primary scope")
    return {z["group"]: sorted(s["family"] for s in visible if s["sha256"] == z["sha256"]) for z in ready}


def inventory(root, pins):
    summary, ready, entries, holds, scope = geo.readback(root, pins, hub.hub.OUT, hub.V483, [
        "SUMMARY.json", "FIRST_WATCH.csv", "GROUPS_BY_EDITION.csv", "HOLDS.csv", "FAMILY_SCOPE.csv"])
    folder = Path(summary["delivery"])
    check(set(summary["quarantine"]) == BLOCKED and not summary["upload"] and not summary["human_approved"]
          and folder == root/HUB/"DELIVERY_v483_30groups_20261216",
          "unexpected release")
    for name, digest in summary["index_sha256"].items():
        geo.history.link(pins, folder/name, digest)
    index = geo.history.read(folder/"02_全部64个版本.csv")
    order = geo.history.read(folder/"01_按组查找.csv")
    listed = [folder/p for p in (folder/"00_每组只看一次.m3u8").read_text("utf-8-sig").splitlines()
              if p and not p.startswith("#")]
    allowed = geo.keyed([z for z in entries if z["status"] == "FIRST_WATCH"], "sha256")
    families = group_identity(ready, scope, holds, BLOCKED)
    check(len(listed) == len(ready) == len(order) == 30 and len(allowed) == len(index) == 64 and
          len(holds) == 33 and allowed.keys().isdisjoint(z["sha256"] for z in holds) and
          {Path(z["交付路径"]) for z in index} == set(folder.rglob("*.mp4")), "queue size or coverage")
    result, files = {}, []
    for z, row, primary in zip(ready, order, listed, strict=True):
        g = z["group"]
        check(g not in result and row["组号"] == g.zfill(2) and row["标题"] == z["title"]
              and row["状态"] == "待人工验收" and z["audio_profile"] in ("no_bgm", "silent")
              and z["family"] in families[g] and z["human_status"] == "HUMAN_PLAYBACK_REQUIRED"
              and z["publish_status"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
              and (z["width"], z["height"], z["fps"]) == ("416", "232", "30/1"), "wrong primary")
        item = dict(group=g.zfill(2), title=z["title"], kind=row["类别"], families=families[g],
                    frames=int(z["frame_count"]), duration=row["时长"], default=z["edition"],
                    media={}, tracks={}, points=[])
        for record in [v for v in index if v["组号"] == row["组号"]]:
            path = Path(record["交付路径"])
            digest = record["SHA256"]
            ref = allowed.pop(digest)
            lang = ref["edition"]
            first = z["edition"] == lang
            check(ref["group"] == g and ref["family"] == z["family"] and ref["approved"] == ref["upload"] == "False"
                  and record["人工状态"] == z["human_status"] and record["投稿"] == z["publish_status"]
                  and record["方式"] == "hardlink" and record["自动检查"] == z["automatic_qa"] == "PASSED"
                  and record["分辨率"] == "416x232" and record["帧数"] == ref["frames"] == z["frame_count"]
                  and record["首看"] == ref["primary"] == str(first) and record["版本"] == LANG[lang]
                  and LANG[lang] == path.relative_to(folder).parts[0] and Path(row[LANG[lang]]) == path
                  and Path(ref["path"]) == Path(record["原始路径"]) and path.samefile(ref["path"])
                  and not any(code in str(path).lower() for code in BLOCKED)
                  and not any(k in str(path).lower() for k in ("superseded", "with_bgm", "quarantine"))
                  and lang not in item["media"], "edition changed")
            if first:
                check(primary == Path(row["首看"]) == path and z["sha256"] == digest, "wrong default")
            link = media_link(root, folder, path)
            geo.history.link(pins, path, digest)
            item["media"][lang] = dict(src=link, hash=digest)
            files.append(dict(group=g, edition=lang, path=str(path), sha256=digest, relative_url=link,
                              frames=item["frames"], primary=first, human_approved=False, upload=False))
        check(z["edition"] in item["media"] and set(item["media"]) in
              ({"zh", "ja", "none"}, {"none"}, {"material"}), "wrong language set")
        result[g] = item
    check(not allowed and sum(z["frames"] for z in result.values()) == 125881, "incomplete playlist")
    return result, files


def captions(root, pins, items, files):
    bindings, changes = geo.readback(root, pins, trial.OUT, V550, ["BINDINGS.csv", "CHANGES.csv"])
    pages, = geo.readback(root, pins, trial.pg.OUT, trial.burns.V480, ["PAGES.csv"])
    updated = {(q["group"], q["page"]): q for q in changes}
    check(len(updated) == len(changes) == 44, "unexpected changes")
    for z in bindings:
        g, lang = z["group"], z["edition"]
        group, path = items[g], root/trial.OUT/z["srt"]
        none, = [v for v in files if v["group"] == g and v["edition"] == "none"]
        check(lang in ("zh", "ja") and lang not in group["tracks"] and z["none_sha256"] == none["sha256"]
              and z["use_with_none"] == none["path"] and path.parent == root/trial.OUT and path.suffix == ".srt"
              and int(z["checked_frames"]) == group["frames"] and
              z["human_approved"] == z["changed_media"] == z["upload"] == "False", "paired file changed")
        geo.history.link(pins, path, z["sha256"])
        prior = [p for p in pages if p["group"] == g and p["edition"] == lang]
        track = []
        for j, (original, cue) in enumerate(zip(prior, trial.pg.sr.parse_srt(path), strict=True), 1):
            delta = updated.get((g, str(j)))
            point = delta or original
            a, b = int(point["first"]), int(point["end"])
            check(original["page"] == str(j) and int(original["lost"]) == 0 and
                  (not track or track[-1][1] <= a) and 0 <= a < b <= group["frames"] and
                  cue == dict(start_ms=trial.trial.ms(a), end_ms=trial.trial.ms(b), text=original["text"]),
                  "page text, timing or order drift")
            if delta:
                check(delta["previous_first"] == original["first"] and delta["previous_end"] == original["end"]
                      and delta["audio_change"] == delta["word_change"] == "False", "unbound amendment")
            track.append([a, b, cue["text"]])
        check(len(track) == int(z["pages"]), "page count")
        group["tracks"][lang] = track
    for z in items.values():
        t = z["tracks"]
        if t:
            check(set(t) == {"ja", "zh"} and [q[:2] for q in t["ja"]] == [q[:2] for q in t["zh"]],
                  "edition shift")
    for (g, page), z in updated.items():
        a, b = int(z["first"]), int(z["end"])
        check(items[g]["tracks"]["zh"][int(page)-1][:2] == [a, b], "uncovered edit")
        prior_a, prior_b = int(z["previous_first"]), int(z["previous_end"])
        seek = a if a != prior_a else min(b, prior_b)
        items[g]["points"].append(dict(kind="text", event=z["event"], request=z["request"], page=int(page),
                                       first=a, end=b, oldStart=prior_a, oldEnd=prior_b, frame=seek))
    check(sum(len(t["tracks"]) for t in items.values()) == 24 and
          sum(len(t["tracks"].get("zh", [])) for t in items.values()) == 171, "trial coverage")


def picture_points(root, pins, items):
    windows, = geo.readback(root, pins, mapping.OUT, trim.exits.cycles.replay.V575, ["WINDOWS.csv"])
    edits, = geo.readback(root, pins, trim.exits.OUT, trim.V579, ["EDITS.csv"])
    tails, = geo.readback(root, pins, trim.OUT, V580, ["TRIMS.csv"])
    check(len(tails) == 6 and all(q["stream_copy_allowed"] == "False" for q in tails), "editing is out of scope")
    for w in windows:
        g = w["group"]
        q, = [t for t in edits if t["event"] == w["event"]]
        a, b = int(w["before"]), int(w["stop"])
        check(q["group"] == g and q["playback_proven"] == "False" and 0 < a < b <= items[g]["frames"]
              and b+int(q["edit"])-int(q["cut"]) == int(w["end"]), "clock drift")
        items[g]["points"].append(dict(kind="hold", event=q["event"], frame=a, first=a, end=b,
                                       different=int(w["inside"]), dialogue=int(w["inside_voice"]),
                                       tail=int(w["end"])-b, editNext=q["edit_next"], successors=q["options"]))
    check(len(windows) == 4 and sum(int(w["inside"]) for w in windows) == 146, "unexpected hold set")


def build(root):
    pins = {}
    groups, files = inventory(root, pins)
    captions(root, pins, groups, files)
    picture_points(root, pins, groups)
    model = list(groups.values())
    for item in model:
        item["points"].sort(key=lambda x: x["frame"])
    totals = Counter(p["kind"] for g in model for p in g["points"])
    check(totals == {"hold": 4, "text": 44}, "not all points included")
    summary = dict(groups=len(model), editions=len(files), first_frames=125881, holds=totals["hold"],
                   caption_changes=totals["text"], trial_groups=sum(bool(z["tracks"]) for z in model),
                   render_allowed=False, human_approved=False, upload=False, media_changed=False,
                   scope="Offline playback index only; four hold checks and 44 caption trials. No new encodes.")
    docs = fam.stages.policy.outputs(summary, pins, FILES=files)
    docs[PAGE] = data_html(TEMPLATE.read_text("utf-8"), model)
    del docs["SHA256SUMS.txt"]
    docs["SHA256SUMS.txt"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(docs.items())).encode()
    return docs


def run(root, mode):
    docs = build(root)
    home = root/HUB
    entry, source = home/ENTRY, root/OUT/PAGE
    check(home.resolve(strict=True) == home and not home.is_symlink(), "unexpected review home")
    if mode == "verify" and entry.is_file() and source.is_file() and not entry.samefile(source):
        # v610 keeps the user's bookmark, not the historical page inode. Verify both releases;
        # the historical save path must still refuse to take the bookmark back.
        from . import build_native416_review_priority as priority
        priority.run(root, "verify")
        entry = source
    if entry.exists() or entry.is_symlink():
        check(not entry.is_symlink() and source.is_file() and entry.samefile(source), "existing review page differs")
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    # Both locations are exactly one level below root: the same relative URLs work from either.
    if mode == "save" and not entry.exists():
        entry.hardlink_to(source)
    if mode != "dry-run":
        check(entry.samefile(source) and entry.read_bytes() == docs[PAGE], "desk link is not current")
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
