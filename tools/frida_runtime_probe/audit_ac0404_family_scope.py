"""Audit the 28 family-meeting selector rows without turning them into a 28-clip edit."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

import numpy as np

from . import audit_native416_selector_stages as stages
from . import audit_ac5102_unplaced_sources as caps
from . import audit_ac5102_stage_overlaps as siblings
from .audit_final_media_history import check, sha

geo, sc, cmd, prev, sel = stages.geo, stages.sc, stages.cmd, stages.prior, stages.sel
base, audio = sel.base, prev.audio
OUT = "ac0404_family_scope_v464_20261216"
F = "ac0404"
ENTRY, INSERT = "ac0404_001", "ac0404_011"
PREFIX = "cap0404_family_"
# Source keys are subtitle hosts, not event numbers. JP from the evidence, ZH is a draft.
ZH = {
    "yac_001": "我有件事要跟大家说。", "yac_002": "是件很重要的事。",
    "yac_003": "今晚就吃汉堡肉吧！", "fer_004": "太好了！",
    "yac_005": "晚饭我订了披萨！", "tur_006": "好呀好呀！",
    "yac_007": "我们一起去吃寿司吧！", "fer_008": "耶！", "tur_008_01": "耶！",
    "yac_009": "现在的神滨有些不对劲。", "yac_010": "大家也都小心点。",
    "yac_011": "今天是积分加赠日。", "yac_012": "今天积分翻倍哦。",
    "yac_013": "今天是三倍积分日哦。", "yac_014": "今天是五倍积分日哦。",
    "yac_015": "今天是十倍积分日。", "yac_016": "打起精神来，出发吧！",
    "yac_017": "去调整屋吧！", "yac_018": "魔法挑战时间到了！",
    "yac_019": "中大奖了！", "yac_020": "去参加新年首卖吧！",
}


def paired_routes(grid, events):
    check(len(grid) == 28 and {int(x["row"]) for x in grid} == set(range(28)), "incomplete selector")
    results = sel.grouped(grid, "col_4")
    check(set(results) == set(events)-{ENTRY, INSERT} and len(results) == 14, "results vs events")
    out = []
    for result, pair in results.items():
        check(len(pair) == 2 and {x["col_2"] for x in pair} == {"", INSERT}, "missing or duplicated insert")
        for z in pair:
            check(z["kind"] == "19" and z["col_1"] == ENTRY and not any(z[f"col_{i}"] for i in (0, 3, 5, 6, 7, 8))
                  and z["active_3"] == (z["col_2"] or ENTRY) and z["active_4"] == result
                  and z["ticks_between"] == "UNKNOWN", "unexplained selector state")
        direct, via = sorted(pair, key=lambda x: x["col_2"])
        out.append(dict(result=result, entry=ENTRY, optional=INSERT, direct_row=int(direct["row"]),
                        optional_row=int(via["row"]), observed_duration=False))
    return sorted(out, key=lambda x: x["direct_row"])


def containment(query, sequences):
    # Compare ordered colour+alpha frames, not MP4/container identity or the first frame.
    check(bool(query), "empty source")
    return [(name, i) for name, ids in sorted(sequences.items()) for i, frame in enumerate(ids)
            if frame == query[0] and ids[i:i+len(query)] == query]


def embedded_stream(data):
    chunks, ticks = [], []
    offset = 0
    while offset < len(data):
        header = data[offset:offset+32]
        end = offset+8+int.from_bytes(header[4:8], "big")
        pad = int.from_bytes(header[10:12], "big")
        check(len(header) == 32 and header[9] == 24 and offset+32+pad <= end <= len(data), "packet bounds")
        if header[:4] == b"@SFA" and header[15] == 0:
            check(int.from_bytes(header[20:24], "big") == 2997, "unexpected SFA clock")
            ticks.append(int.from_bytes(header[16:20], "big"))
            chunks.append(data[offset+32:end-pad])
        offset = end
    raw = b"".join(chunks)
    check(ticks == [0, *range(0, 9600, 100)] and len(raw) == 171306 and
          raw.startswith(bytes.fromhex("8000011c031204020000bb80000251c001f40400")) and
          raw[282:288] == b"(c)CRI" and raw[-18:] == bytes.fromhex("8001000e")+bytes(14),
          "unexpected ADX envelope")
    return raw


def detect(x, y):
    """Lag of y in x; normalize by the entire energy, not a short matching edge."""
    n = 1 << (len(x)+len(y)-1).bit_length()
    power = np.dot(x, x)*np.dot(y, y)
    check(np.isfinite(power) and power > 0, "missing reference energy")
    z = np.fft.irfft(np.fft.rfft(x, n)*np.fft.rfft(y[::-1], n), n)
    scores = z[:len(x)+len(y)-1]/np.sqrt(power)
    i = int(np.argmax(abs(scores)))
    return round(float(scores[i]), 6), i+1-len(y)


def screen(raw, wave):
    proc = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "adx", "-i", "pipe:0",
                           "-f", "f32le", "-"], input=raw, capture_output=True, timeout=15, check=True)
    data = np.frombuffer(proc.stdout, "<f4").reshape(-1, 2)
    check(not proc.stderr and data.shape == (152000, 2) and np.array_equal(data[:, 0], data[:, 1]),
          "unexpected embedded channels")
    x = data[:, 0].astype(float)
    return {q: detect(x, pcm.astype(float).mean(axis=1)) for q, pcm in wave.items()}


def embedded(packs, db, plates, wave, sounds):
    # All four embedded streams stay excluded. Correlation is a diagnostic, not a bus assignment.
    lookup = {z["event"]: z for z in sounds if z["bus"] == "VOICE" and z["slot"] == "8"}
    memo, report = {}, []
    active = [x for x in plates if x["sfa_packets"]]
    check({x["identity"] for x in active} == {"main:452", "main:454", "main:456", "main:458"} and
          all(x["sfa_packets"] == 97 for x in active), "unexpected SFA sites")
    for x in active:
        ref = db[x["identity"]]
        with packs["main"][0].open("rb") as stream:
            stream.seek(int(ref["offset"]))
            data = stream.read(int(ref["size"]))
        check(sha(data) == x["raw_sha256"], "changed embedded source")
        raw = embedded_stream(data)
        key = sha(raw)
        if key not in memo:
            memo[key] = screen(raw, wave)
        scores = memo[key]
        first, second = sorted(scores, key=lambda q: abs(scores[q][0]), reverse=True)[:2]
        scheduled = lookup[x["event"]]
        q = scheduled["request"]
        check(scores[first][0] > .85 and abs(scores[second][0]) < .2 and first in {"3049", "3051"},
              "ambiguous embedded recording")
        report.append(dict(identity=x["identity"], event=x["event"], embedded_sha256=key,
                           callback=q, strongest=first, peak=scores[first][0], lag_samples=scores[first][1],
                           runner_up=second, runner_score=scores[second][0], scheduled_peak=scores[q][0],
                           conflicts=first != q, callback_sample=scheduled["start"], tested=len(scores),
                           disposition="EXCLUDE_EMBEDDED_NOT_PROOF_OF_PLAYBACK"))
    check(len(memo) == 2 and {x["event"] for x in report if x["conflicts"]} == {F+"_006", F+"_008"},
          "embedded recording groups changed")
    return report


def pictures(pins, db, layers):
    names = {x["identity"]: x for x in layers if x["source"].startswith(F+"_")}
    check(len(names) == sum(x["source"].startswith(F+"_") for x in layers) == 30
          and names.keys() <= db.keys() and len(db) == 33, "body source population")
    check(set(db)-names.keys() == {"main:445", "main:447", "main:449"}, "unplaced keys")
    packs = geo.duo.overlay.containers(pins)
    out, placed, loose = {}, {}, {}
    for key, x in sorted(db.items()):
        host = names.get(key)
        if host:
            check(host["source"] == x["name"] and host["width"] == "416" and host["height"] == "232"
                  and host["source_frames"] == host["layout_frames"] == x["frames"] and
                  host["status"] == "STRUCTURAL_KEY" and json.loads(x["hosts"]) == [host["host"]]
                  and json.loads(x["type3"]) == ["19:"+host["event"]], "event edge drift")
        else:
            check(not json.loads(x["hosts"]) and not json.loads(x["type3"]), "new parent edge")
        _, _, ids, stats = base.decode_one(packs, x)
        check(len(ids) == int(x["frames"]), "unexpected frame length")
        (placed if host else loose)[key] = ids
        out[key] = dict(identity=key, source=x["name"], event=host["event"] if host else "",
                        frame_pairs=stats["sha_pairs"], raw_sha256=x["raw_sha256"], frames=len(ids),
                        different_frames=len(set(ids)), contained_in="", new_frame_positions="",
                        sfa_packets=stats["ignored_sfa_packets"],
                        state="BOUND" if host else "UNPLACED_NOT_A_NEW_EVENT")
    known = set().union(*placed.values())
    for key, ids in loose.items():
        out[key].update(contained_in=json.dumps(containment(ids, placed)),
                        new_frame_positions=sum(i not in known for i in ids))
    check(placed["main:444"] == placed["main:446"] != placed["main:448"]
          and len({out[k]["raw_sha256"] for k in loose}) == 1, "picture variants changed")
    return list(out.values()), packs


def sound_policy(x):
    if x["bus"] == "BGM":
        check((x["parent"], x["request"], x["slot"], x["projected"]) in {
            ("631", "226", "50", "96800"), ("632", "227", "50", "144800"),
            ("633", "228", "50", "144800")}, "new BGM site")
        return "EXCLUDE_BGM"
    check(x["blocked"] == "False" and x["projected"] == x["nominal"] and
          ((x["bus"] == "VOICE" and x["slot"] in {"8", "9", "10"}) or
           (x["bus"] == "SE" and x["slot"] in {"3", "4"})), "unexpected audio route")
    return "CHECK_VOICE_OR_SE"


def inspect_audio(root, pins, bindings, sites, commands, labels):
    clocks, = geo.readback(root, pins, base.ogg.OUT, cmd.delivery.guide.story.audit.V436, ["CLOCKS.csv"])
    clocks = geo.keyed(clocks, "sha256")
    plays = geo.keyed([z for z in commands if z["operation"] == "PLAY"], "ref20")
    stops = [z for z in commands if z["operation"] == "STOP_MASK"]
    check(len(stops) == 15 and len(commands) == len(plays)+len(stops) and
          {z["event"] for z in stops} == {x["event"] for x in bindings}-{ENTRY} and
          all(z["request"] == "75" and z["nominal_slots_1"] == "8|9|10|22|23|24"
              and z["delay_ms"] == "0" for z in stops), "stop is not a global sound cut")
    check({x["request"] for x in bindings if x["origin"] == "event"} == plays.keys() and
          len(bindings) == len(sites) == len({x["request"] for x in bindings}) == 39, "request population")
    wave, out = {}, []
    for z in bindings:
        q, digest, n = z["request"], z["source_sha256"], int(z["length"])
        site, clock = sites[q], clocks[digest]
        check(site["sha256"] == digest and site["event"] == z["event"] and site["bus"] == z["bus"] and
              site["host"] == z["host"] and site["samples"] == clock["eos"] == z["length"] and
              site["sound_id"] == z["sound_id"] and clock["channels"] == ("1" if z["bus"] == "VOICE" else "2"),
              f"site or original channel count drift: {q}")
        policy = sound_policy(z)
        if z["origin"] == "event":
            play = plays[q]
            check(play["event"] == z["event"] and play["request"] == z["parent"] and
                  play["nominal_slots_1"] == z["slot"] and play["bus"] == z["bus"] and
                  play["sound_id"] == z["sound_id"] and play["delay_ms"] == z["delay"], "command drift")
        else:
            check(z["origin"] == "primary" and z["bus"] == "VOICE" and site["clock"] == "parent_frame"
                  and int(z["projected"]) == int(site["parent_frame"])*1600, "missing parent")
        path = Path(clock["path"])
        pcm = base.ogg.exact(path, digest, n)
        pins[str(path)] = digest
        wave[q] = pcm
        start = int(z["projected"])
        boundary = int(z["parent_frames"])*1600-start
        check(boundary > 0, "sound beyond cut")
        over = max(0, n-boundary)
        tail = audio.metrics(pcm[boundary:])[0] if over else {}
        out.append(dict(event=z["event"], request=q, parent=z["parent"], host=z["host"], bus=z["bus"],
                        policy=policy, slot=z["slot"], original_channels=clock["channels"],
                        start=start, samples=n, end=start+n,
                        parent_frames=z["parent_frames"], label=labels[q]["code_name"], path=str(path),
                        sha256=digest, pcm_sha256=sha(pcm), past_parent=over,
                        tail_samples_ge_minus80=tail.get("samples_above_floor", 0),
                        tail_10ms_ge_minus48=tail.get("blocks_ge_minus48", 0),
                        tail_last_ge_minus80=tail.get("last_above_floor", "")))
    check(Counter(x["bus"] for x in out) == {"VOICE": 20, "SE": 16, "BGM": 3} and
          {x["request"]: x["past_parent"] for x in out if x["bus"] != "BGM" and x["past_parent"]}
          == {"620": 48629, "630": 32001}, "unexpected recording tails")
    return wave, out


def caption_source(key, text, label):
    if not label:
        check((key == "yac_008" and text == caps.BLANK) or
              (key == "yac_010" and text == "みんなも気を付けて"), "unexplained missing speech")
        return ("PLACEHOLDER", "") if text == caps.BLANK else ("TEXT_NO_NEW_SOUND", text)
    parts = label.split("_", 3)
    check(len(parts) == 4 and key.startswith(parts[1]+"_"), "speaker drift")
    if text != caps.BLANK:
        return "CATALOG", text
    check(parts[3] and not parts[3].endswith("-"), "truncated label")
    return "REQUEST_LABEL_DRAFT", parts[3]


def captions(root, pins, hosts, calls, sites, sounds):
    def within(z):
        return z["z2d_name"].startswith("cap0404_")

    folder = root.parent/"magireco_bili_fulltest_20260603"/"subtitle_z2d_catalog"
    cats = geo.keyed(list(filter(within, geo.pinned(pins, folder/"subtitle_z2d_catalog.csv", caps.CAT))), "z2d_name")
    timings = caps.index([x for x in geo.pinned(pins, folder/"subtitle_event_timeline.csv", caps.TIMES)
                          if x["event_root"] == F], "event_name", "z2d_name")
    calls = geo.keyed(list(filter(within, calls)), "z2d_name")
    hs = caps.index([h for h in hosts if h["host"].startswith("cap")])
    voice = geo.keyed([z for z in sounds if z["bus"] == "VOICE"], "host")
    check(timings.keys() == hs.keys() and len(hs) == len(cats) == 22 and
          {name for _, name in hs} == cats.keys() and calls.keys() == voice.keys() and
          set(cats) == {PREFIX+k for k in set(ZH) | {"yac_008"}}, "caption sites")
    out = []
    for (event, name), host in sorted(hs.items()):
        cat, t, call = cats[name], timings[event, name], calls.get(name)
        geo.history.link(pins, folder/"materialized"/name/(name+".z2d"), host["sha256"])
        start, last = json.loads(host["fields"])[:2]
        check(host["status"] == "STRUCTURAL_KEY" and host["cut_offset"] == host["layout_delta"] == "0" and
              start == int(host["start"]) == float(t["start_frame"]) and last == float(t["end_frame"]) and
              host["address"] == t["gdb_record_offset_hex"] and t["timeline_confidence"] == "exact_gdb_frame_only"
              and t["display_text"] == cat["display_text"] and int(host["calls"]) == int(bool(call)),
              "caption timing drift")
        row = voice.get(name, {})
        if call:
            req = row["request"]
            site = sites[req]
            check(call["function_name"] == "reqSound" and call["exec_frame"] == "0" and
                  call["sound_request_match_count"] == "1" and call["sound_request_id"] == req and
                  call["sound_resource_id"] == site["sound_id"] and call["sound_code_name"] == row["label"]
                  and all(cat[k] == call[k] for k in ("z2d_index", "z2d_offset", "z2d_size")) and
                  row["event"] == event and site["host_sha256"] == host["sha256"] and row["start"] == start*1600
                  and site["address"] == host["address"] and site["key_offset"] == host["key_offset"],
                  "unbound voice callback")
        k = name.removeprefix(PREFIX)
        source, jp = caption_source(k, cat["display_text"], row.get("label"))
        check(bool(jp) == (k in ZH) and jp in cat["text_candidates"].split(" || ") + [cat["display_text"], ""],
              "caption evidence mismatch")
        out.append(dict(event=event, host=name, address=host["address"], key_offset=host["key_offset"],
                        host_sha256=host["sha256"], start_frame=start, key_end_exclusive=last+1,
                        past_cut_frames=max(0, last+1-int(host["cut_frames"])), request=row.get("request", ""),
                        end_sample=row.get("end", ""), source=source, glyph_count=cat["glyph_dependency_count"],
                        ja_candidate=jp, zh_candidate=ZH.get(k, ""), human_approved=False))
    check({x["host"]: x["past_cut_frames"] for x in out if x["past_cut_frames"]} == {PREFIX+"yac_002": 30},
          "unexpected caption tail")
    return out


def companions(lines, sounds, wave):
    by_name = geo.keyed(lines, "host")
    a, b = [sounds[q] for q in ("3946", "3446")]
    check(a["event"] == b["event"] == F+"_004" and a["start"] == b["start"] == 105600 and
          {a["slot"], b["slot"]} == {"9", "10"} and a["pcm_sha256"] != b["pcm_sha256"]
          and by_name[a["host"]]["ja_candidate"] == by_name[b["host"]]["ja_candidate"] == "いぇい",
          "expected two voices, not a duplicate")
    n = min(a["samples"], b["samples"])
    overlap = audio.compare(wave["3946"][:n], wave["3446"][:n])
    sentence, text = sounds["3046"], by_name[PREFIX+"yac_010"]
    delta = text["start_frame"]*1600-sentence["start"]
    check(sentence["event"] == text["event"] == F+"_005" and not text["request"] and
          0 < delta == 102400 < sentence["samples"], "text outside 3046")
    return dict(response_004=overlap, text_005_offset_in_3046=delta,
                text_005_scope="Overlaps the recording. No second request; not a phoneme alignment.")


def build(root):
    pins = {}
    grid, = geo.readback(root, pins, stages.OUT, siblings.V462, ["GRID.csv"])
    bindings, = geo.readback(root, pins, prev.slots.OUT, prev.V459, ["BINDINGS.csv"])
    events, hosts, layers = geo.readback(root, pins, sc.OUT, base.action.cz.V320,
                                        ["EVENTS.csv", "HOSTS.csv", "LAYERS.csv"])
    sites, = geo.readback(root, pins, sel.binding.prior.OUT, sel.binding.V445, ["AUDIO_SITES.csv"])
    commands, = geo.readback(root, pins, cmd.OUT, prev.audio.V454, ["COMMANDS.csv"])

    def family(items):
        return [x for x in items if x["family"] == F]

    cases = paired_routes(family(grid), geo.keyed(family(events), "event"))
    db = geo.pinned(pins, root/"native416_source_bindings_v308_20261212"/"ALL_SOURCES.csv", sc.BINDINGS)
    db = geo.keyed([x for x in db if x["name"].startswith(F+"_")], "identity")
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212"/"DIRECT.json", sc.DIRECT)
    refs = direct["inputs"]
    labels, calls = [geo.pinned(pins, Path(refs[k]["path"]), refs[k]["sha256"]) for k in ("requests", "callbacks")]
    sites = geo.keyed(family(sites), "request")
    labels = geo.keyed([x for x in labels if x["request_id"] in sites], "request_id")
    wave, sounds = inspect_audio(root, pins, family(bindings), sites, family(commands), labels)
    lines = captions(root, pins, family(hosts), calls, sites, sounds)
    comparisons = companions(lines, geo.keyed(sounds, "request"), wave)
    plates, packs = pictures(pins, db, family(layers))
    rejected = embedded(packs, db, plates, wave, sounds)
    shared = [z for z in family(layers) if not z["source"].startswith(F+"_")]
    check(len(shared) == 4 and all(z["event"] == F+"_015" and z["host"] == "ac8040_premia_EF"
                                  for z in shared) and
          {z["source"] for z in shared if not z["identity"]} ==
          {"ac8040_premia_EF_add", "ac8040_premia_EF_add_LP"}, "check new extra layers")
    summary = dict(family=F, grid_rows=28, paired_results=len(cases), events=16, sources=len(plates),
                   decoded_frames=sum(x["frames"] for x in plates), distinct_sequences=len({x["frame_pairs"] for x in plates}),
                   unplaced={x["identity"]: x["new_frame_positions"] for x in plates if not x["event"]},
                   audio=dict(Counter(x["bus"] for x in sounds)), excluded_embedded=len(rejected),
                   conflicts=[x["event"] for x in rejected if x["conflicts"]],
                   retained_pcm=len({x["pcm_sha256"] for x in sounds if x["bus"] != "BGM"}),
                   captions=dict(Counter(x["source"] for x in lines)), **comparisons,
                   blockers=["Selector intervals and exit policy unknown; SE tails and caption hold.",
                             "Resolve unplaced LP sources, 015 extra layers and body loop.",
                             "Verify caption wording, end times and dialogue mix before rendering."],
                   render_allowed=False, human_approved=False, upload=False)
    return stages.policy.outputs(summary, pins, RESULTS=cases, SOURCES=plates, SHARED=shared, AUDIO=sounds,
                                 CAPTIONS=lines, EXCLUDED_EMBEDDED=rejected)


def run(root, mode):
    docs = build(root)
    stages.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
