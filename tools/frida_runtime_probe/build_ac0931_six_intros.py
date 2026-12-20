"""Assemble the six bounded ac0931 alternatives into one no-BGM review group, never six standalone clips."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac0931_six_intros as six
from . import audit_native416_secondary_mix_replay as audio
from . import repair_ac7210_source_revision as rocket
from . import transcribe_ac0931_bound_voices as listening
from .audit_final_media_history import check, file_sha256, sha
from .numbered_story_policy import require_schedulable

geo, history, audit = six.geo, six.history, six.audit
watch, grid, legacy, top = rocket.watch, rocket.grid, rocket.legacy, rocket.top
OUT = "native416_ac0931_six_intros_v414_20261213"
NAME = "REVIEW_v414_26groups.m3u8"
TITLE = "六则传闻战导入合集_ac0931"
FILES = {k: TITLE+"__"+k+".mp4" for k in top.LANG}
V413 = "1689E21C68CE15AD1F8BB52B8FDE3538921223B57528BE955E8C1140D28155A5"
DRAFT = "F14AB83B8EC63DABE3DCFB69E460065C6AC08203630EA1F99448E4F167D32A3A"
TEXT = six.TOOL/"translations/ac0931_uwasa_intros_review_v414.json"
TEXT_SHA = "3685C83FF1ECD3CEE64E7A9175BC4CF9C2A9A16D11440B78667F66FCFF6EF9EA"
ACCEPTED = six.TOOL/"verified_voice_subtitle_overrides.json"
JP_SHA = "9A3A384477B315CFF1B1AAA3C5CD43CE6F68E1DFF8831DACAB63CC0DE0A9FFA8"
REQUESTS = ("8358", "8357", "8355", "8354", "8356", "8359")
HUMAN, STOP = "HUMAN_PLAYBACK_REQUIRED", "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES"
# Constant CRF 16 lost subtle transitions in two chapters of the uncaptioned stream.
OPTIONS = ["-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
           "-x264-params", "zones=538,629,q=6/785,831,q=5/1138,1259,q=6/1696,1754,q=5/1798,1889,q=6/"
           "2412,2519,q=6/3032,3149,q=6/3217,3238,q=5/3710,3779,q=6", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movie_timescale", "48000", "-video_track_timescale",
           "15360", "-movflags", "+faststart"]


def windows(plan, accepted, chapters, tracks):
    """Quantize once, using the exact parent clock plus recording-local dialogue windows."""
    check(plan["status"] == "DRAFT_NOT_OWNER_APPROVED" and plan["listening_drafts"] == ["8358", "8354"]
          and plan["clock"] == "milliseconds_relative_to_recording_not_event" and
          set(plan["pages"]) == set(REQUESTS) and tuple(x["request"] for x in chapters) == REQUESTS,
          "missing or reordered requests")
    cues, pages = {"ja": [], "zh": []}, []
    for i, chapter in enumerate(chapters):
        event, req = chapter["event"], chapter["request"]
        a, b = int(chapter["first"]), int(chapter["end"])
        voice, = [x for x in tracks if x["request"] == req]
        check(i*630 == a and b == a+630 and voice["event"] == event and voice["bus"] == "VOICE"
              and int(voice["local_frame"]) == 1 and int(voice["global_frame"]) == a+1, "unbound voice")
        draft = req in plan["listening_drafts"]
        script = plan["pages"][req]
        if not draft:
            original = accepted[req]["cues"]
            check([x[2].replace("\n", "") for x in script] ==
                  [x["text"].replace(" ", "") for x in original], "curated text drift")
        anchor = int(voice["global_frame"])
        prev = anchor
        for j, (on, off, ja, zh) in enumerate(script):
            start, end = (anchor + grid.alpha.first_visible(t) for t in (on, off))
            check(0 <= on < off and prev <= start < end <= a+six.CUT and
                  all(1 <= len(s.split("\n")) <= 2 and all(0 < len(line) <= 20 for line in s.split("\n"))
                      for s in (ja, zh)) and ("環さん" not in ja or "环同学" in zh), "caption overlap or text")
            for lang, text in (("ja", ja), ("zh", zh)):
                cues[lang].append(dict(start_ms=start*1000//30, end_ms=end*1000//30, text=text))
            pages.append(dict(event=event, request=req, recording_sha256=voice["sha256"], voice_frame=anchor,
                              start_frame=start, end_frame_exclusive=end, ja=ja, zh=zh,
                              prior=None if draft else original[j], listening_draft=draft,
                              start_ms_relative=on, end_ms_relative=off, approved=False))
            prev = end
    check(len(pages) == 35 and sum(x["listening_draft"] for x in pages) == 13, "coverage")
    return cues, pages


def prepare(root, pins, folder, write, chapters, tracks):
    accepted = geo.pinned(pins, ACCEPTED, JP_SHA)["accepted"]
    plan = geo.pinned(pins, TEXT, TEXT_SHA)
    draft = geo.pinned(pins, root/listening.OUT/"DRAFT.json", DRAFT)
    check(not draft["approved"] and not draft["set_game_clock"] and
          {k: x["sha256"] for k, x in draft["inputs"]["sources"].items()} ==
          {x["request"]: x["sha256"] for x in tracks if x["request"] in plan["listening_drafts"]},
          "listening inputs changed")
    phrases = geo.pinned(pins, six.TOOL/"translations/ac7101_ac7107_event_archives_zh_dialogue_v1.json",
                         "C46A8C1F7C030B6E8DF074A2CD5C173EB595846854334696F460C12B07910094")
    check(all(any((x["ja"], x["zh"]) == (ja, zh) for x in phrases["translations"])
              for _, _, ja, zh in plan["pages"]["8354"][:5]), "terminology drift")
    cues, pages = windows(plan, accepted, chapters, tracks)
    font = Path("C:/Windows/Fonts/msyh.ttc")
    history.link(pins, font, "D79C55E68B1131EEA0CC1C47BE4F572D964F28C682E143DB2AD09C1E4CB07A3F")
    style = geo.pinned(pins, six.TOOL/"subtitle_layout_profiles/project_approved_zh_video_subtitle_layout_416x232_v1.json",
                       "8F21374546B27361AB88DD8D61E646B60FE976B6E95FE0C94413E7646817B943")
    # The short reply at 72.23 s fell below the glyph floor in both languages at
    # the pending 15-point layout. Change this review only, not the shared profile.
    style = dict(style, font_size=18)
    filters, sidecars = {}, {}
    for lang, text in cues.items():
        path = folder/f"ac0931__{lang}.srt"
        if write:
            grid.cap.assert_srt_round_trip(path, text)
        check(not path.is_symlink() and grid.exits.parse_srt(path) == text, "altered captions")
        sidecars[path.name] = file_sha256(path)
        vf = grid.cap.subtitle_filter(style, srt_path=path.name, fonts_dir=font.parent.as_posix().replace(":", "\\:"))
        filters[lang] = "settb=1/30000,setpts=N*1000+1,"+vf+",settb=1/30,setpts=N"
    return cues, filters, dict(pages=pages, sidecars=sidecars, approved=False, windows="editorial_on_voice_clock",
                               review_layout=style)


def master(root, pins, chapters, tracks, baseline):
    _, db, packs = audit.sources(root, pins)
    film = np.empty((six.N, legacy.Y*3//2), np.uint8)
    records = []
    for i, ch in enumerate(chapters):
        clip, keys, sfa = six.picture(ch, db, packs)
        a, b = int(ch["first"]), int(ch["end"])
        check(i*630 == a and b == a+630 and sha(clip) == ch["decoded_sha256"] and
              sha("".join(keys).encode()) == ch["pairs_sha256"] and sfa == int(ch["raw_audio_packets"]),
              "wrong source or sequence")
        film[a:b] = clip
        records.append(dict(**ch, start_frame=a, end_frame_exclusive=b, authored_cut_end=a+six.CUT))
    # Only feed the source fields to the mixer. The derived signal bounds and hashes
    # must be recomputed, not replayed from the prior receipt.
    fields = ("event", "request", "sound_id", "bus", "local_frame", "global_frame", "samples", "path", "sha256")
    pcm, rows, mix = six.mix_audio([{k: x[k] for k in fields} for x in tracks], pins)
    check(baseline["old_material_omitted"] == ["ac0931_004"] and not baseline["max_shared_picture_pairs"] and
          history.csv_bytes(rows) == (root/six.OUT/"TRACKS.csv").read_bytes() and
          len(rows) == 12 and all(baseline[k] == v for k, v in mix.items()), "audio drift")
    return film, pcm, records


def fidelity(film, expected, decoded, chapters):
    checks = {}
    for x in chapters:
        i, j = x["start_frame"], x["end_frame_exclusive"]
        stats = audit.fidelity.compare(expected[i:j], decoded[i:j])
        lost = audit.lost(film[i:j], decoded[i:j], i)
        print(x["event"], stats["mean"], stats["ambiguous"], stats["collapsed"], lost[:12], flush=True)
        check(not lost and stats["visible"] > 60 and stats["ambiguous"] == stats["collapsed"] == 0 and
              stats["mean"] < .6 and stats["peak"] < 1.3 and stats["yuv_mean"] < 1.6, f"drift at {i}: {stats}")
        if i:
            edge = audit.fidelity.compare(expected[i-1:i+1], decoded[i-1:i+1])
            check(not edge["collapsed"] and not edge["ambiguous"], "chapter seam")
            stats["seam"] = edge
        checks[x["event"]] = stats
    check(len(checks) == 6, "missing chapter check")
    return checks


def edition(dest, create, root, film, expected, cues, lang, pcm, chapters, sound):
    path = dest/FILES[lang]
    if create:
        cmd = [*rocket.READ, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(sound),
               "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-vf", "setsar=1", *OPTIONS, str(path)]
        subprocess.run(cmd, input=memoryview(expected).cast("B"), check=True, timeout=160)
    check(path.is_file() and not path.is_symlink() and path.resolve().parent == dest.resolve(), "wrong media path")
    qa = legacy.dual.probe(path, six.N)
    row = dict(edition=lang, path=str(root/OUT/path.name), sha256=qa.pop("sha256"), **qa.pop("media"),
               bytes=path.stat().st_size, human_status=HUMAN, automatic_qa="PASSED",
               audio_profile="no_bgm", publish_status=STOP)
    decoded = legacy.decode(path, six.N)
    wave = six.limit.audio(path)
    qa.update(audio_similarity=six.limit.similarity(pcm, wave, chapters), peak=float(np.abs(wave).max()),
              source=sha(expected), decoded=sha(decoded), fidelity=fidelity(film, expected, decoded, chapters))
    check(qa["peak"] < 1 and qa["audio_similarity"] > .98 and row["duration_seconds"] == 126, "mix quality")
    if lang in cues:
        signals = grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(decoded),
                                      cues[lang], "ac0931", lang)
        check(not signals["weak"], "weak subtitle edge")
        qa["signals"] = signals
    return row, qa


def append_group(queue, held, revisions, replacement, evidence, digest):
    check(replacement["edition"] == "zh" and replacement["audio_profile"] == "no_bgm" and
          replacement["human_status"] == HUMAN and replacement["publish_status"] == STOP and
          replacement["automatic_qa"] == "PASSED" and replacement["frame_count"] == six.N, "review only")
    row = dict(group=36, review_group_id="ac0931_native416_v414", family=six.FAMILY, title=TITLE,
               content_type="gameplay_effect", event_container_count=6, unique_complete_presentation_count=6,
               edition="zh", primary_review=True, evidence_path=str(evidence), evidence_sha256=digest,
               review_file=replacement["path"], source_file=replacement["path"], link_mode="index_only",
               samefile=True, fps=replacement["frame_rate"])
    for k in queue[0].keys()-row.keys():
        row[k] = replacement[k]
    amended = []
    for x in queue:
        if x["group"] == 7:
            check(x["family"] == "ac7206", "wrong label")
            x = dict(x, title="阿莉娜绘画演出（双入口与六种画面，计数玩法另列）_ac7206")
        amended.append(x)
    rows = [*amended, row]
    exclude = {x["sha256"] for x in held} | {x["old_sha256"] for x in revisions}
    check(len(held) == 30 and {int(x["group"]) for x in held} == watch.HOLD and
          len({x["sha256"] for x in rows}) == len({x["family"] for x in rows}) == 26 and
          [x["group"] for x in rows] == sorted(set(range(1, 37))-watch.HOLD) and
          sum(int(x["frame_count"]) for x in rows) == 78676 and
          all(x["sha256"] not in exclude and not watch.gate.history_hold(x["sha256"]) and
              x["human_status"] == HUMAN and x["automatic_qa"] == "PASSED" and x["publish_status"] == STOP and
              x["audio_profile"] == ("silent" if x["edition"] == "material" else "no_bgm") for x in rows),
          "queue drift")
    return rows


def inventory(families, rows, held):
    by_family = geo.keyed(rows, "family")
    withdrawn = {x["family"] for x in held}
    old = {x["family"] for x in families if x["state"] == HUMAN}
    check(len(families) == len(geo.keyed(families, "family")) == 116 and
          old == (set(by_family)-{six.FAMILY}) | withdrawn and not withdrawn.intersection(by_family)
          and six.FAMILY in by_family and len(old) == 35, "incorrect baseline")
    items = []
    for x in families:
        f = x["family"]
        new = by_family.get(f)
        if f == six.FAMILY:
            check(x["state"] == "AUDIENCE_CODE_AUDIT", "already assigned or blocked")
        state = "FIRST_WATCH" if new else "HOLD" if f in withdrawn else x["state"]
        items.append(dict(family=f, baseline=x["state"], status=state, path=new["review_file"] if new else "",
                          sha256=new["sha256"] if new else "", human_approved=False, publish=False))
    counts = Counter(x["status"] for x in items)
    check(counts == dict(FIRST_WATCH=26, HOLD=10, CLASSIFICATION_PENDING=19, AUDIENCE_CODE_AUDIT=56,
                         QUARANTINED=5), "changed coverage")
    return items, counts


def build(root, dest, create):
    if create:
        require_schedulable("ac0931")
    pins = {}
    first, held, revisions, previous = audit.signed(root, pins, rocket.OUT, audio.V409,
        "FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "SUMMARY.json")
    queue = [dict(x, group=int(x["group"])) for x in first]
    playlist = root/watch.hub.HUB/rocket.NAME
    history.link(pins, playlist, previous["sha256"])
    check(watch.hub.playlist(queue) == playlist.read_bytes(), "previous queue")
    for q in queue:
        history.link(pins, Path(q["review_file"]), q["sha256"])
        history.link(pins, Path(q["evidence_path"]), q["evidence_sha256"])
    families, = geo.readback(root, pins, six.COVER, six.V342, ["FAMILIES.csv"])
    chapters, tracks, baseline = geo.readback(root, pins, six.OUT, V413, ["CHAPTERS.csv","TRACKS.csv","SUMMARY.json"])
    film, pcm, records = master(root, pins, chapters, tracks, baseline)
    media, checks, pictures = [], {}, {}
    with TemporaryDirectory(dir=dest.parent if dest and create else root, prefix="uwasa_tmp_") as td:
        folder = dest if dest is not None else Path(td)
        cues, filters, captions = prepare(root, pins, folder, create or dest is None, chapters, tracks)
        sound = Path(td)/"mix.f32le"
        if create:
            pcm.tofile(sound)
            check(file_sha256(sound) == baseline["pcm_sha256"], "mix changed")
        for lang in top.LANG:
            expected = rocket.render(film, filters.get(lang), folder)
            pictures[lang] = sha(expected)
            if dest is not None:
                row, checks[lang] = edition(dest, create, root, film, expected, cues, lang, pcm, records, sound)
                media.append(row)
            elif lang in cues:
                grid.compare_pixels(rocket.band(film), rocket.band(expected), rocket.band(expected),
                                    cues[lang], "ac0931", lang)
            del expected
    check(len(set(pictures.values())) == 3, "language alias")
    if dest is None:
        print("preflight", pictures, len(pins), flush=True)
        return
    check(len({x["sha256"] for x in media}) == 3 and len({x["aac"] for x in checks.values()}) == 1 and
          len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          checks["ja"]["signals"]["visible"] == checks["zh"]["signals"]["visible"], "edition drift")
    proof = history.json_bytes(dict(schema="native416_ac0931_v414", family=six.FAMILY, content_type="gameplay_effect",
        status="AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED", human_approved=False, publishable=False,
        source_media_modified=False, runtime_exact=False, audio_profile="no_bgm", strict_no_bgm=True,
        source_evidence=dict(path=str(root/six.OUT/"SHA256SUMS.txt"), sha256=V413),
        script_lf_sha256=sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), media=media, checks=checks,
        frames=six.N, source_frames=six.N, held=0, chapters=records, captions=captions, options=OPTIONS,
        mix=baseline, audio_events=tracks, scope="Six alternative gameplay intros, including original file tails",
        encoder=subprocess.check_output(["ffmpeg", "-version"]).decode().splitlines()[0]))
    rows = append_group(queue, held, revisions, media[-1], root/OUT/"PRODUCTION_VERIFICATION.json", sha(proof))
    items, counts = inventory(families, rows, held)
    data = watch.hub.playlist(rows)
    summary = dict(review_groups=len(rows), playlist=str(root/watch.hub.HUB/NAME), sha256=sha(data),
                   total_frames=78676, seconds=78676/30, languages=Counter(q["edition"] for q in rows),
                   added_from_v409=[36], label_only=[7], prior_files_changed=0, native416_families=counts,
                   changed_from_v23=previous["changed_from_v23"], held_groups=sorted(watch.HOLD),
                   separate_pending_effect_audit=[6], approved=False, upload=False)
    out = legacy.br.speech.previous.policy.outputs(summary, pins, FIRST_WATCH=rows, HOLDS=held, REVISIONS=revisions,
                                                    FAMILY_SCOPE=items, EDITIONS=media)
    out["PRODUCTION_VERIFICATION.json"] = proof
    hashes = {k: sha(v) for k, v in out.items() if k != "SHA256SUMS.txt"}
    hashes.update({FILES[x["edition"]]: x["sha256"] for x in media})
    hashes.update(captions["sidecars"])
    out["SHA256SUMS.txt"] = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode("utf8")
    if create:
        history.save(dest, out)
    check(set(p.name for p in dest.iterdir()) == set(hashes) | {"SHA256SUMS.txt"} and
          all(file_sha256(dest/k) == v for k, v in hashes.items()) and
          all((dest/k).read_bytes() == v for k, v in out.items()), "altered artifacts")
    print("sums", sha(out["SHA256SUMS.txt"]), "playlist", sha(data))
    return rows, data


def run(root, mode):
    if mode == "save":
        require_schedulable("ac0931")
    dest, hub = root/OUT, root/watch.hub.HUB
    check(hub.resolve(strict=True).parent == root and (hub/"CURRENT_REVIEW").resolve(strict=True) ==
          (hub/"releases"/watch.hub.RELEASE).resolve(strict=True), "unexpected hub")
    if mode == "preflight":
        return build(root, None, False)
    path = hub/NAME
    check(mode in ("save", "verify"), "mode")
    if mode == "save" and not dest.exists():
        check(not path.exists(), "unexpected playlist")
        with TemporaryDirectory(dir=root, prefix="uwasa_revision_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            queue, data = build(root, stage, True)
            check(not dest.exists(), "concurrent release")
            stage.rename(dest)
    else:
        check(dest.resolve(strict=True).parent == root and not dest.is_symlink(), "wrong output")
        queue, data = build(root, dest, False)
    check(all(file_sha256(Path(x["review_file"])) == x["sha256"] and
              file_sha256(Path(x["evidence_path"])) == x["evidence_sha256"] for x in queue), "index changed")
    if mode == "save":
        watch.publish(path, data)
    check(not path.is_symlink() and path.read_bytes() == data, "playlist changed")
    print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
