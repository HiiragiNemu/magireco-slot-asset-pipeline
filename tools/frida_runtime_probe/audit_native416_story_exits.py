"""Check the eight first-watch stories against newly indexed stop-only ending cards."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np

from . import audit_ac5102_audio_scope as audio
from .audit_final_media_history import check, sha

geo, base, cmd = audio.geo, audio.base, audio.commands
OUT = "native416_story_exits_v458_20261216"
V427 = "B446478912DD0ADBE09E154A5D6E9EBD6AA82AE1CCF4E4DC99FA61CB9119DF43"
V438 = "1F78C771E9B167E13354DDE7EE70A918E90E7BCAA9C727129125511D696A8F7B"
V450 = "8F1F3160D81C78534A8230131EBD9D408AE65F1DD8082A10E1B1EF2C3B5E7D98"
DELIVERY = "manual_review_native416_authoritative_longforms/DELIVERY_v450_31groups_20261215"
SEVEN = "no_bgm_editions_v438_native416_story_clocks_20261214"
EIGHT = "native416_ac7108_story_review_v427_20261214"
LANGS = {"ja": "JP", "none": "NONE", "zh": "ZH"}


def stop_slots(commands):
    ordered = sorted(commands, key=lambda x: int(x["sound_order"]))
    check([x["sound_order"] for x in ordered] == ["0", "1"] and
          {x["request"] for x in ordered} == {"68", "75"}, "unexpected ending command count")
    stops = {}
    for z in ordered:
        slots = tuple(map(int, z["nominal_slots_1"].split("|")))
        check((z["operation"], slots) == {"68": ("STOP_CHANNEL", (3,)),
                                          "75": ("STOP_MASK", (8, 9, 10, 22, 23, 24))}[z["request"]] and
              z["delay_ms"] == z["raw_w1"] == "0", "changed stop operands")
        stops.update({slot: z["request"] for slot in slots})
    return stops, ";".join(x["request"] for x in ordered)


def margin(track, chapter):
    frame = track["first"] if "first" in track else track["local_frame"]
    check(track["event"] == chapter["event"] and frame >= 0 and
          track["sample"] == (chapter["start_frame"]+frame)*1600 and
          track["samples"] > 0 and track["end_sample"] == track["sample"]+track["samples"],
          "source clock mismatch")
    distance = chapter["end_frame_exclusive"]*1600-track["end_sample"]
    check(distance >= 0, "active source beyond edited boundary")
    return distance


def boundary(pcm, end, rate=48000):
    check(pcm.ndim == 2 and pcm.shape[1] == 2 and end >= 2*rate and end <= len(pcm) < end+1024 and
          np.isfinite(pcm).all() and pcm[:end-2*rate].any(), "empty or invalid decode")
    check(not pcm[end-2*rate:end].any(), "nonzero ending guard or card")
    return sha(pcm[:end])


def media_checks(pins, proof, group, delivery):
    editions = geo.keyed(proof["media"], "edition")
    check(set(editions) == set(LANGS) and len(delivery) == 3, "edition count")
    targets = geo.keyed(delivery, "版本")
    result = []
    for lang, item in editions.items():
        link = targets[LANGS[lang]]
        src, dst = Path(item["path"]), Path(link["交付路径"])
        check(src == Path(link["原始路径"]) and dst.samefile(src) and link["方式"] == "hardlink" and
              link["SHA256"] == item["sha256"] and item["automatic_qa"] == link["自动检查"] == "PASSED" and
              item["human_status"] == link["人工状态"] == "HUMAN_PLAYBACK_REQUIRED" and
              link["投稿"] == "DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES" and
              item["frame_count"] == proof["frames"] == int(link["帧数"]) and
              (item["width"], item["height"], item["frame_rate"], item["audio_sample_rate"],
               item["audio_channels"], item["audio_profile"]) == (416, 232, "30/1", 48000, 2, "no_bgm"),
              "delivery drift")
        audio.history.link(pins, dst, item["sha256"])
        raw = subprocess.check_output([*base.action.effects.cz.old.FF, "-xerror", "-i", str(dst), "-map",
                                       "0:a:0", "-f", "f32le", "-"], timeout=90)
        pcm = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
        end = 1600*proof["frames"]
        digest = boundary(pcm, end)
        result.append(dict(group=group, owner=proof["family"], edition=lang, sha256=item["sha256"], path=str(dst),
                           samples=end, ignored_codec_padding=len(pcm)-end, pcm_sha256=digest,
                           silent_guard_and_card_samples=96000, human_approved=False))
    check(len({z["pcm_sha256"] for z in result}) == 1, "unequal delivered audio")
    return result


def track_check(pins, track, chapter, stops, mapping, event_commands):
    slots, requests = mapping
    sid = int(track["sid"] if "sid" in track else track["sound_id"])
    req = int(track["request"])
    slot = cmd.channels.validate_leaf(requests, slots, req, req, 0, sid)
    check(slot in stops and track["bus"] == {3: "SE", 8: "VOICE"}[slot], "unbound sound bus")
    if slot == 3:
        op, = event_commands[chapter["event"]]
        check(op["operation"] == "PLAY" and op["request"] == str(req) and op["sound_id"] == str(sid)
              and op["delay_ms"] == "0" and track["sample"] == chapter["start_frame"]*1600,
              "different event sound")
    gap = margin(track, chapter)
    path = Path(track["path"])
    check(path.name == f"snd_{sid:05d}_bank{slot:02d}_ogg_{slots[sid][1]:05d}.ogg", "source identity")
    pcm = base.ogg.exact(path, track["sha256"], track["samples"])
    pins[str(path)] = track["sha256"]
    digest = sha(pcm)
    check(digest == track.get("pcm", track.get("pcm_sha256")), "different source samples")
    return dict(event=track["event"], request=req, sound_id=sid, slot=slot, bus=track["bus"],
                ending_operand=stops[slot], start=track["sample"], end=track["end_sample"],
                until_next_boundary=gap, source_sha256=track["sha256"], pcm_sha256=digest)


def story(pins, proof, card, event_commands, mapping, delivery):
    owner = card["family"]
    chapters = proof["chapters"]
    one, two, end = chapters
    check(proof["family"] == owner and proof["strict_no_bgm"] and not proof["runtime_exact"] and
          not proof["human_approved"] and not proof["publishable"] and
          one["start_frame"] == 0 and one["end_frame_exclusive"] == two["start_frame"] and
          two["end_frame_exclusive"] == end["start_frame"] == proof["frames"]-30 and
          end["end_frame_exclusive"] == proof["frames"] and end["event"] == card["event"] and
          all(c["event"].split("_")[0] == card["dispatcher"] for c in chapters) and
          len({c["event"] for c in chapters}) == 3 and card["selector_visits"].endswith(":19:5"),
          "unexpected story cut")
    stops, order = stop_slots(event_commands[card["event"]])
    check(card["requests"] == order and card["schedule_proven"] == "False", "changed control source")
    grouped = audio.sel.grouped(proof["tracks"] if "tracks" in proof else proof["audio_events"])
    check(set(grouped) == {one["event"], two["event"]}, "unaccounted chapter or card source")
    tracks, gaps = [], []
    for chapter in (one, two):
        records = [track_check(pins, x, chapter, stops, mapping, event_commands) for x in grouped[chapter["event"]]]
        check(sum(z["bus"] == "SE" for z in records) == 1 and len(records) > 1, "missing audio")
        gaps.append(min(x["until_next_boundary"] for x in records))
        tracks.extend(records)
    hashes = {m["sha256"] for m in proof["media"]}
    matches = [z for z in delivery if z["SHA256"] in hashes]
    group, = {z["组号"] for z in matches}
    outputs = media_checks(pins, proof, group, matches)
    return dict(group=group, family=owner, dispatch=card["dispatcher"], card=card["event"],
                selector=card["selector_visits"], order=order, tracks=len(tracks), min_gap_1=gaps[0], min_gap_2=gaps[1],
                card_frame=end["start_frame"], card_sample=end["start_frame"]*1600, runtime_verified=False,
                finding="NO_ACTIVE_SELECTED_TRACK_AT_EDITED_CARD"), tracks, outputs


def build(root):
    pins = {}
    stop, commands = geo.readback(root, pins, cmd.OUT, audio.V454, ["STOP_WITHOUT_PLAY.csv", "COMMANDS.csv"])
    selected = [x for x in stop if x["status"] == "FIRST_WATCH"]
    _, slots, requests, _ = cmd.tables(root, pins)
    sources = [f"ac710{i}/PRODUCTION_VERIFICATION.json" for i in range(1, 8)]
    proofs = geo.readback(root, pins, SEVEN, V438, sources)
    proofs.extend(geo.readback(root, pins, EIGHT, V427, ["PRODUCTION_VERIFICATION.json"]))
    cards = geo.keyed(selected, "family")
    check(set(cards) == {p["family"] for p in proofs} and len(cards) == len(proofs) == 8, "story membership")
    delivery = geo.pinned(pins, root/DELIVERY/"02_全部67个版本.csv", V450)
    grouped = audio.sel.grouped(commands)
    stories, tracks, media = [], [], []
    for proof in proofs:
        record, lines, files = story(pins, proof, cards[proof["family"]], grouped, (slots, requests), delivery)
        stories.append(record)
        tracks.extend(lines)
        media.extend(files)
    check(len(media) == len({z["sha256"] for z in media}) == 24 and
          Counter(z["bus"] for z in tracks) == {"VOICE": 65, "SE": 16}, "different delivery scope")
    summary = dict(groups=[x["group"] for x in stories], files=len(media), tracks=Counter(z["bus"] for z in tracks),
                   shortest_chapter_gap=min(x["min_gap_1"] for x in stories),
                   shortest_card_gap=min(x["min_gap_2"] for x in stories), nonzero_last_two_seconds=0,
                   scope="Edited timelines only. Neither game exit timing nor player order inferred.",
                   render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(summary, pins, STORIES=stories, TRACKS=tracks, OUTPUTS=media)


def run(root, mode):
    docs = build(root)
    cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
