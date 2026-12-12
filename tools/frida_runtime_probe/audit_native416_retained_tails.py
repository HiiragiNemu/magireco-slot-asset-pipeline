"""v350: isolate excluded audio endpoints and compare them to actual v23 chapter tails.

Never infer removal from silence, duration alone or frame hashes. This audit
does not change or approve media, and does not add BGM to any product.
"""
from collections import Counter
from pathlib import Path
import subprocess

from elftools.elf.elffile import ELFFile
import numpy as np

from . import audit_native416_player_loops as parent
from . import report_final_media_history as history
from .audit_final_media_history import check, sha
from .audit_native416_shared_endings import pinned

OUT = "native416_retained_tails_v350_20261213"
SUMS = "4BC69CB1323F7680D06C5B2B3516A9321A984E2226B693D8DEB27B8D3ED012C9"
BUS = "DE2C9614B979A523ADF398F92B01DD264D9E7BA33A6F0ABF861C7135A3862228"
EVENTS = ("ac1103_006", "ac1103_013")
SPF = 1600
cd = parent.cadence


def signal_tail(pcm, first, end, retained_ms):
    at = first*SPF + retained_ms*48
    stop = end*SPF
    check(0 <= first*SPF < at < stop <= len(pcm) and pcm.shape[1:] == (2,), "PCM bounds")
    samples = pcm[at:stop]
    active = np.flatnonzero(np.any(samples, axis=1))
    return dict(tail_samples=len(samples), leading_zero_samples=int(active[0]) if len(active) else len(samples),
                nonzero_samples=len(active), last_nonzero=int(active[-1]) if len(active) else None,
                max_abs_s16=int(np.max(np.abs(samples.astype(np.int32)))), tail_pcm_sha256=sha(samples.tobytes()))


def endpoint(row):
    keys = ("video_ms", "audio_end_ms", "text_end_ms", "content_end_ms")
    video, sound, text, content = (int(row[k]) for k in keys)
    check(min(video, sound, text) >= 0 and content >= max(video, sound, text), "negative or clipped endpoint")
    return content - max(video, sound, text)


def audio_key(x):
    return str(x["request_id"]), int(x["start_ms"]), int(x["duration_ms"]), x["path"]


def partition(rows, old, new, table):
    expected = []
    for x in rows:
        sound_id = int(x["sound_id"])
        check(0 <= sound_id < len(table), "out-of-range sound ID")
        value = table[sound_id]
        check(value in (0, 1, 2) and value == x["volume_kind_value"]
              and x["volume_bus"] == ("BGM", "SE", "VOICE")[value]
              and x["strict_no_bgm_disposition"] == ("NOT_BGM_BUS" if value else "EXCLUDE_AS_BGM_BUS"),
              "volume table disagreement")
        expected.append((str(x["request_id"]), int(x["start_ms"]), int(x["duration_ms"]), x["ogg_path"]))
    dropped = [x for x in rows if x["volume_bus"] == "BGM"]
    check(len(dropped) == 1 and (str(dropped[0]["request_id"]), dropped[0]["sound_id"]) == ("229", 554),
          "different excluded bus cue")
    retained = [a for a, x in zip(expected, rows, strict=True) if x["volume_bus"] != "BGM"]
    check(Counter(map(audio_key, old)) == Counter(expected) and
          Counter(map(audio_key, new)) == Counter(retained), "unexpected audio identity, timing or count")
    return dropped[0]


def source_tail(layers, first_pass, end):
    """Check coverage of each source and the concurrent mix of layer indices separately."""
    seen, seen_combinations, result = set(), set(), []
    for t in range(end):
        combination = []
        for layer in layers:
            role, start, n = layer["role"], int(layer["plan_first"]), int(layer["source_frames"])
            stop = int(layer["authored_end"]) if role == "background" else end
            check(start == int(layer["authored_first"]) and n == int(layer["authored_end"])-start
                  and layer["identity"], "unexpected crop or source shift")
            idx = parent.edit_tick(t, start, stop, n, role)
            if idx is not None:
                combination.append((layer["identity"], idx))
        check(combination, "uncovered time")
        if t < first_pass:
            seen.update(combination)
            seen_combinations.add(tuple(combination))
        else:
            result.append(dict(frame=t, all_seen_in_first_pass=set(combination) <= seen,
                               combination_seen_in_first_pass=tuple(combination) in seen_combinations,
                               stack=";".join(f"{k}@{i}" for k, i in combination)))
    return result


def audit(root):
    pins = {}
    directory = root/parent.OUT
    sums = directory/"SHA256SUMS.txt"
    history.link(pins, sums, SUMS)
    refs = {s[66:]: s[:64] for s in sums.read_text("ascii").splitlines()}
    def prior(name):
        return pinned(pins, directory/name, refs[name])
    files, layers, holds = prior("INPUTS.json")["files"], prior("LAYERS.csv"), prior("HOLD_FILES.csv")
    chapters = prior("CHAPTERS.csv")
    check(len(chapters) == 32 and {x["event"] for x in chapters if endpoint(x)} == set(EVENTS),
          "other inherited endpoint")
    archived = parent.index.keyed(pinned(pins, root/cd.OUT/"CHAPTERS.csv", parent.spans.REPLAY), "event")
    hub = root/"manual_review_native416_authoritative_longforms"
    check((hub/"CURRENT_REVIEW").samefile(hub/"releases"/parent.index.release.fix.RELEASE), "hub changed")
    current = parent.index.keyed([x for x in holds if x["family"] == "ac1103"], "edition")
    check(set(current) == {"none", "ja", "zh"}, "missing edition")
    pcm = None
    for x in current.values():
        path = Path(x["path"])
        history.link(pins, path, x["sha256"])
        data = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-nostdin", "-i", str(path),
                                        "-map", "0:a:0", "-f", "s16le", "-"], timeout=90)
        check(pcm is None or data == pcm, "different edition PCM")
        pcm = data
    samples = np.frombuffer(pcm, "<i2").reshape(-1, 2)
    check(3114*SPF <= len(samples) < 3114*SPF+1024, "unexpected decoder length")
    frames = cd.frames(cd.media.decode(Path(current["none"]["path"]), fmt="yuv420p"), 3114)
    hashes = Counter(sha(x) for x in frames)
    base = root/cd.OLD["ac1103"]/"_batch_inputs/events"
    manifests = {e: pinned(pins, base/(e+".json"), files[str(base/(e+".json"))]) for e in EVENTS}
    bus_ref = manifests[EVENTS[1]]["strict_no_bgm_sound_bus_correction"]["ida_audit"]
    check(bus_ref["sha256"] == BUS, "different IDA target")
    bus = pinned(pins, Path(bus_ref["path"]), BUS)
    authority = bus["ida_authority"]
    binary, = [Path(k) for k, v in files.items() if v == parent.loops.EXPECTED_SLOT_SHA256]
    history.link(pins, binary, authority["binary"]["sha256"])
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        symbol, = elf.get_section_by_name(".dynsym").get_symbol_by_name("SOUND_DIVIDE_TBL")
        check(symbol["st_value"] == int(authority["sound_divide_table"]["base_ea"], 16)
              and symbol["st_size"] == 43209 and authority["volume_kind_mapping"] ==
              {"0": "BGM", "1": "SE", "2": "VOICE"}, "unexpected sound table")
        stream.seek(next(elf.address_offsets(symbol["st_value"], symbol["st_size"])))
        table = stream.read(symbol["st_size"])
    results, schedules, audio = [], [], []
    for row in chapters:
        e = row["event"]
        if e not in EVENTS:
            continue
        m, entry = manifests[e], archived[e]
        first, end = int(entry["first"]), int(entry["end"])
        check(sha(frames[first:end].tobytes()) == entry["delivered_yuv"], "chapter boundary drift")
        source = [x for x in bus["rows"] if x["event"] == e]
        old_path, = {Path(x["manifest_path"]) for x in source}
        digest, = {x["manifest_sha256"] for x in source}
        old = pinned(pins, old_path, digest)
        removed = partition(source, old["audio"], m["audio"], table)
        for x in source:
            history.link(pins, Path(x["ogg_path"]), x["ogg_sha256"])
            audio.append({k: x[k] for k in ("event", "request_id", "sound_id", "start_ms", "duration_ms",
                                            "ogg_sha256", "volume_kind_value", "volume_bus", "strict_no_bgm_disposition")})
        provenance = m["timing_repair_provenance"]
        ref = provenance["timing_authority"]
        route = pinned(pins, Path(ref["path"]), ref["sha256"])["events"][e]
        bgm_end = removed["start_ms"]+removed["duration_ms"]
        retained = max(int(x["start_ms"])+int(x["duration_ms"]) for x in m["audio"])
        movie_layers = [v for v in layers if v["event"] == e]
        full_pass = max(int(v["authored_end"]) for v in movie_layers)
        check(not any(int(q["request_differences"]) or int(q["undecided_eof"]) for q in movie_layers)
              and provenance["render_frame_count_preserved_after_bgm_exclusion"] is True
              and route["excluded_bgm_request_id"] == "229" and m["event"] == old["event"] == e
              and old["render_frame_count"] == route["archive_frame_count"] == end-first == int(row["render"])
              and old["timeline_content_end_ms"] == m["timeline_content_end_ms"] == bgm_end
              and (bgm_end*30+999)//1000 == end-first and retained == int(row["audio_end_ms"])
              and route["parent_cut"]["cut_end_frame"] + 1 == int(row["cut"])
              and full_pass == cd.render.frame_at_ms(int(row["video_ms"]), "30/1") < end-first
              and max(retained, int(row["text_end_ms"]))*30 < 1000*full_pass, "endpoint attribution")
        tail = source_tail(movie_layers, full_pass, end-first)
        for point in tail:
            global_frame = point["frame"] + first
            key = sha(frames[global_frame])
            schedules.append(dict(event=e, film_frame=global_frame, **point,
                                  yuv_sha256=key, film_occurrences=hashes[key]))
        results.append(dict(event=e, cut_frames=row["cut"], full_source_pass=full_pass,
                            retained_end_ms=retained, subtitle_end_ms=row["text_end_ms"],
                            excluded_end_ms=bgm_end, render_frames=end-first,
                            legacy_tail=len(tail), first_global_frame=first+full_pass, end_global_frame=end,
                            **signal_tail(samples, first, end, retained)))
    check(len(results) == 2 and len(audio) == 14 and len(schedules) == 42, "wrong audit scope")
    summary = dict(chapters_checked=len(chapters), explained_endpoints=len(results), checked_bus_rows=len(audio),
                   excluded_bgm=2, retained=12, held_edition_count=len(current), pcm_sha256=sha(pcm),
                   decoded_samples_per_channel=len(samples), in_grid_samples=3114*SPF, inspected_tail_frames=len(schedules),
                   already_seen_single_layers=sum(x["all_seen_in_first_pass"] for x in schedules),
                   new_layer_combinations=sum(not x["combination_seen_in_first_pass"] for x in schedules),
                   unique_none_in_film=sum(x["film_occurrences"] == 1 for x in schedules),
                   timeline_admission="HOLD_REBUILD_FROM_NATIVE_ENDPOINTS", media_changed=False, approved=False,
                   scope="No automatic trims. A new combination of already seen loop samples is not a new movie. "
                         "PCM windows use the original 30fps grid, not AAC decoder padding. Bus audit covers two events.")
    return {"SUMMARY.json": history.json_bytes(summary), "INPUTS.json": history.json_bytes(pins),
            "AUDIO.csv": history.csv_bytes(audio), "ENDPOINTS.csv": history.csv_bytes(results),
            "LAYERS.csv": history.csv_bytes(schedules)}


if __name__ == "__main__":
    parent.index.hosts.story.cli.run_cli(__doc__, OUT, audit)
