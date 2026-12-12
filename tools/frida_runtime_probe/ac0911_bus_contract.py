"""Versioned no-BGM readback gate for ac0911; no review promotion."""
BASE = "C3F7FF2E2FD0356747F713A5EB8740034A4E739AECFA494F82D430475E25CC92"
SCREEN = "F3D09BCBA8E782F6C51FB202976B113241229FDA085B6AF6E3FFE2515F432522"
SCHEMA = "native416_ac0911_bus_revision_v1"
WITHDRAWN_ROUTES = frozenset({
    "D2CCA9EEC3D37A7D4747B20E86F125A5FABE4F9FC875695A374D2BB342D8B477",
    "6B852C2293FFE1A1F0BA5E03774A68FC836528103FA11E214E34244AB32F473F",
    "8E837D76C6F73189CBB3173505D0D4A90BD55BD30732D03BBC0DB7B415C764C5",
    "1D4C474C17FB3368A60321001CAA16572FD7FE09740E26A7AE8A530C3308403F",
    "2BD5720A6634619C5E43F4E3A2410F8658C33ADB67306026C576DDDD62326D9A",
    "AD93CBEDDDD7E9BFF19A708B0EA176E923064D550CABB057EE2C1AE6266D8098",
})


def reject_legacy_audio(media):
    """Reject v35/v75 rows 003/005 for mixing, not for read-only inspection."""
    for row in media.values():
        if any(str(row.get(field, "")).upper() in WITHDRAWN_ROUTES
               for field in ("sha256", "declared_sha256")):
            raise RuntimeError("withdrawn ac0911 route includes BGM 551/552; use v276 source rebuild")


REPAIRS = {
    6: ("ac0911_009", 1899200, (419, 8040, 226), (1005, 26042, 551)),
    8: ("ac0911_010", 3531200, (422, 8041, 227), (1008, 26043, 552)),
}


def validate(prior, revised):
    trace = revised["mix"]
    qa = trace["window_qa"]
    rows = trace["cues"]
    if not (revised["schema"] == SCHEMA and revised["family"] == "ac0911" and
            revised["source_evidence"]["sha256"] == BASE and
            revised["supersedes"] == "ac0911_exhaustive_native416_v265" and
            prior["chapters"] == revised["chapters"] and trace["gain"] == prior["mix"]["gain"] and
            trace["prior_pcm_sha256"] == prior["mix"]["pcm_sha256"] != trace["pcm_sha256"] and
            trace["route_screen"]["sha256"] == SCREEN and
            [(r["request"], r["sound_id"], r["bus"]) for r in trace["excluded_bgm"]] ==
            [(226, 551, "BGM"), (227, 552, "BGM")] and
            len(trace["overrides"]) == 2 and
            [r for r in rows if r["chapter"] not in REPAIRS] ==
            [r for r in prior["mix"]["cues"] if r["chapter"] not in REPAIRS] and
            [q["chapter"] for q in qa] == [6, 8] and len(rows) == len(prior["mix"]["cues"])+2 and
            all(revised["checks"][k]["h264_sha256"] == prior["checks"][k]["h264_sha256"] and
                revised["checks"][k]["aac_sha256"] != prior["checks"][k]["aac_sha256"]
                for k in ("none", "ja", "zh"))):
        raise ValueError("unscoped ac0911 replacement")
    for result in qa:
        chapter = result["chapter"]
        event, start, requests, sids = REPAIRS[chapter]
        kept = [cue for cue in rows if cue["chapter"] == chapter]
        if not (prior["chapters"][chapter-1]["event"] == event and
                [(c["request_id"], c["sound_id"], c["bus"], c["destination_sample"]) for c in kept] ==
                [(requests[0], sids[0], "SE", start), (requests[1], sids[1], "VOICE", start+16000)] and
                kept[1]["basis"] == "event_global_exact_parent_scene_and_motion_key" and
                kept[0]["basis"] == "official_event_audio_component_event_global_start" and
                all(len(c["source"]["sha256"]) == 64 for c in kept) and
                result["removed_sound"] == sids[2] and result["old_bgm_cosine"] > .95 and
                abs(result["new_bgm_cosine"]) < .08 and result["tail_peak"] < .0001 and
                result["mix_cosine"] > .98):
            raise ValueError(f"ac0911 chapter {chapter} failed bus or audio verification")


V276 = "21D96368C9AE5D4A066FD223165BFF8280E4CE9941A04D6E6516264884B0B051"
CLOCKS = "F429CA9E84D1FA6BD607D3449C0C4023A1AC1BD5DCB734206BA72B1D403A31BA"
GRID_SCHEMA = "native416_ac0911_exact_voice_grid_v1"


def check_grid_pair(event, pair, qa):
    start = event["chapter_start_sample"]
    if not (len(pair) == len(event["audio"]) == len(qa) == 2 and
            [q["bus"] for q in pair] == ["SE", "VOICE"] and
            [q["parent_sample"] for q in event["audio"]] == [0, event["start_frame"]*1600]):
        raise ValueError("missing or reordered audio")
    for cue, ref, score in zip(pair, event["audio"], qa, strict=True):
        if not (cue["bus"] == ref["bus"] and cue["request_id"] == ref["request"] == score["request"] and
                cue["sound_id"] == ref["sound"] == score["sound"] and
                cue["destination_sample"] == start+ref["parent_sample"] and
                len(cue["source"]["sha256"]) == 64 and cue["samples"] > 0 and
                score["lag"] == 0 and .12 < score["cosine"] <= 1.00001):
            raise ValueError("wrong source or event clock")


def validate_grid(prior, revised, clocks):
    old, mix = prior["mix"], revised["mix"]
    qa = mix["window_qa"]
    events = {x["event"]: x for x in clocks["events"]}
    if not (revised["schema"] == GRID_SCHEMA and prior["schema"] == SCHEMA and
            revised["source_evidence"]["sha256"] == V276 and
            revised["supersedes"] == "ac0911_exhaustive_native416_v276" and
            prior["family"] == revised["family"] == "ac0911" and
            prior["chapters"] == revised["chapters"] and len(revised["chapters"]) == 17 and
            mix["prior_pcm_sha256"] == old["pcm_sha256"] != mix["pcm_sha256"] and
            mix["clock_report"]["sha256"] == CLOCKS and mix["route_screen"]["sha256"] == SCREEN and
            all(mix[k] == old[k] for k in ("gain", "route_screen", "excluded_bgm", "overrides")) and
            len(mix["cues"]) == 37 and len(events) == len(qa) == 12 and
            set(events) == {s["event"] for s in qa} and
            all(prior["checks"][k]["h264_sha256"] == revised["checks"][k]["h264_sha256"] and
                prior["checks"][k]["aac_sha256"] != revised["checks"][k]["aac_sha256"]
                for k in ("none", "ja", "zh"))):
        raise ValueError("wrong ac0911 voice repair scope")
    for n, chapter in enumerate(prior["chapters"], 1):
        name = chapter["event"]
        pair = [c for c in mix["cues"] if c["chapter"] == n]
        if name not in events or n in REPAIRS:
            if pair != [c for c in old["cues"] if c["chapter"] == n]:
                raise ValueError("untouched chapter changed")
        if name in events:
            row, = (s for s in qa if s["event"] == name)
            check_grid_pair(events[name], pair, row["audio"])
