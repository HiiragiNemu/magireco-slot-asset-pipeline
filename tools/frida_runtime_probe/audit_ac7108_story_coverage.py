"""Bind ac7108 -> ac7109 parent keys and silent repeated picture spans for a review-only edit."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

import numpy as np

from . import audit_ac7108_story_alias as alias
from . import audit_native416_story_digest as digest
from . import audit_ac5101_card_dispatch as card
from . import screen_native416_bgm_residue as bg
from .audit_final_media_history import check, sha

geo, history, audit, proj, sc = card.geo, card.history, card.audit, card.proj, card.sc
OUT = "ac7108_story_coverage_v426_20261214"
V338 = "D2FEEA78CA1CABD86E34512FE84AA021049DCF186776A630C09E529702273BFE"
V339 = "76BDEA6B4BDA9DC5FCE7E6229E1D1E05001A150B1824054CF319D7435CA57607"
V341 = "8E400072421ED477B1C54FCC1BFE12368934DD5BF3FC774FAA596A2AE497A24B"
EVENTS = tuple(alias.TABLE)
SIZES = (2009, 1973, 30)
N, SPF = sum(SIZES), 1600


def route_grid(routes):
    cells = [(int(x["row_index"]), int(x["selector_raw"]), x["scene_name"]) for x in routes]
    expected = [(i, 0, EVENTS[int(i >= 10)]) for i in range(20)]+[(19, 5, EVENTS[2])]
    check(cells == expected and all(x["kind"] == "187" and x["base_name"] == "ac7108"
        and x["code_ascii_le"] == alias.TABLE[x["scene_name"]][0] for x in routes), "route scope")
    return ["|".join(f"{i}:{j}" for i, j, e in cells if e == event) for event in EVENTS]


def parent_cue(host, site, cb, text, voice, offset):
    k = site["key"]
    a, b = int(voice["parent_first"]), int(voice["parent_end"])
    req = voice["request"]
    check(offset == 0 and k["fields"] == [a, b-1, a, a+29, a, a+29, -1] and k["flags"] == [0, 1, 0]
          and site["scene_frames"] == 30 and not site["loop_frame"] and 0 < a < b <= 450
          and cb["exec_frame"] == voice["child_callback"] == "0" and int(voice["predicted_sample"]) == a*SPF
          and host == text["z2d_name"] == cb["z2d_name"] == voice["host"] == site["host"]
          and voice["event"] == site["event"] and voice["cut"] == site["cut"]
          and voice["code"] == cb["sound_code_name"] == text["sound_request_code_name"]
          and text["sound_request_match_count"] == cb["sound_request_match_count"] == "1"
          and text["speaker_code"] == voice["code"].split("_")[2]
          and voice["text_ja"] == text["display_text_lines"]
          and voice["bus"] == "VOICE" and text["sound_request_id"] == cb["sound_request_id"] == req,
          "unresolved or changed parent caption")
    return dict(host=host, speaker=text["speaker_code"], text=voice["text_ja"],
                parent_first=a, parent_end=b, host_sha256=site["host_sha256"], key_offset=k["offset"])


def extract(packed, address, digest_value):
    a = int(address, 16)
    raw = packed[a:a+8+struct.unpack_from("<I", packed, a+4)[0]]
    check(sha(raw) == digest_value, "different parent cut")
    return raw


def calibrate(root, pins, packed, slots, routes, controls):
    # Recheck 80 sibling keys, including the 11 non-speaking captions. Not target observation.
    check(history.csv_bytes(alias.controls(root, pins, routes)) == history.csv_bytes(controls), "control drift")
    cuts, hosts = geo.readback(root, pins, sc.OUT, card.cz.V320, ["CUTS.csv", "HOSTS.csv"])
    observed = geo.keyed(controls, "host")
    report = []
    for c in cuts:
        if c["family"] not in digest.FAMILIES[:-1]:
            continue
        e, n = c["event"], int(c["cut_frames"])
        raw = extract(packed, c["address"], c["sha256"])
        hh = geo.keyed([x for x in hosts if x["event"] == e], "host")
        tree = proj.hierarchy(raw, c["cut"], n, slots, hh, story=True)
        count = 0
        for slot, order, h, node, res in tree:
            if n == 2550:
                item = observed.pop(h["host"])
                check(item["event"] == e and item["source"] == h["sha256"] and
                      all(h[k] == item[k] for k in ("fields", "flags")) and item["callbacks"] == h["calls"],
                      "sibling keys differ")
                count += 1
        report.append(dict(event=e, tree_nodes=len(tree), runtime_control_nodes=count,
                           cut_sha256=c["sha256"], msr_parent_frame=449 if n == 2550 else None))
    check(not observed and len(report) == 21 and sum(x["runtime_control_nodes"] for x in report) == 80
          and sum(x["msr_parent_frame"] is not None for x in report) == 14, "incomplete controls")
    return report


def schedule(root, pins, scenes, sites, movies, voices, controls):
    binary, _ = geo.native(root, pins)
    data, states, names = geo.archives(root, pins, binary)
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", sc.DIRECT)
    def table(k):
        ref = direct["inputs"][k]
        return geo.pinned(pins, Path(ref["path"]), ref["sha256"])
    project = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                         "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    fresh, _ = proj.gdp.build_report(binary=binary, apk=Path(direct["apk"]))
    check(project == fresh, "project geometry")
    slots = {tuple(x["hash_words"]): x for x in project["project"]["layers"]}
    routes = table("routes")
    baseline = calibrate(root, pins, data["gdb"], slots, routes, controls)
    cells = route_grid([x for x in routes if x["kind"] == "187"])
    texts = geo.pinned(pins, root.parent/"magireco_bili_fulltest_20260603/subtitle_z2d_catalog/subtitle_z2d_catalog.csv",
                       alias.CAPTIONS)
    subtitles, callbacks = [geo.keyed([x for x in table if x["z2d_name"].startswith("cap7109_")], "z2d_name")
                            for table in (texts, table("callbacks"))]
    lines = geo.keyed(voices, "host")
    pictures = geo.keyed(movies, "name")
    check([x["event"] for x in scenes] == list(EVENTS) and len(sites) == 13 and
          len(lines) == 10 and len(pictures) == 7, "incomplete family")
    sections, captions, proof = [], {}, []
    pos = 0
    for c, length, row_list in zip(scenes, SIZES, cells, strict=True):
        e, n, cut = c["event"], int(c["frames"]), c["cut"]
        check((c["code"], cut, n) == alias.TABLE[e][:3] and c["instance_offset"] == "0", "bad alias")
        raw = extract(data["gdb"], c["cut_offset"], c["cut_sha256"])
        by_name = geo.keyed([x for x in sites if x["event"] == e], "host")
        hh = {name: dict(host=name, key_offset=x["key"]["offset"], fields=json.dumps(x["key"]["fields"]),
                         flags=json.dumps(x["key"]["flags"])) for name, x in by_name.items()}
        tree = proj.hierarchy(raw, cut, n, slots, hh, story=True)
        children = {z[0]: z for z in sc.site_rows(raw, names, data["z2d"], data["z2d_add"], states, {})}
        requests = []
        for slot, order, h, nd, resource in tree:
            name = h["host"]
            site = by_name.pop(name)
            _, chunk, pics, head, digest_value, delta, key, status, special = children.pop(name)
            tr = proj.tr.parent._node_transform(nd, instance_offset_frames=0)
            check(status == "STRUCTURAL_KEY" and not special and delta == 0 and
                  digest_value == site["host_sha256"] and key == site["key"] and cut == site["cut"]
                  and tr["enabled"] == 1 and tr["scale"] == [1, 1] and tr["translation"] == tr["anchor_offset"] == [0, 0]
                  and tr["opacity"] == dict(mode="static", value=1) and slot["stored_opacity"] == 1
                  and slot["render_buffer_target"] == 0 and tr["rotation_degrees"] == dict(mode="static", value=0),
                  "different host placement")
            cue = None
            if slot["index"] == 1:
                view = [slot["effective_viewport"][k] for k in ("left", "top", "width", "height")]
                _, _, origin = proj.viewport_origin(view, tr["translation"])
                loop = 1500 if n == 2550 else 0
                seq = card.cz.br.movie_clock(key["fields"], key["flags"], n, loop, n)
                check(len(pics) == (3 if loop else 1) and head["scene_frame_count"] == n
                      and head["scene_loop_frame"] == loop and seq == list(range(n))
                      and b"reqSound" not in chunk, "movie timing")
                for pic in pics:
                    res = pic["movie_resource"]
                    x = pictures.pop(res["movie_name"].removesuffix(".dgm"))
                    check(proj.rectangle(pic, origin)[1] == [0, 0, 416, 232] and pic["effective_renderer_state"] == 1
                          and pic["opacity"] == 1 and x["event"] == e and x["host"] == name
                          and (res["start_frame"], res["end_frame_inclusive"]+1, res["time_remap_frame"], res["movie_flag"])
                          == (int(x["start"]), int(x["end"]), 134217727, 0), "movie geometry or range")
            else:
                cb, v = callbacks.pop(name), lines.pop(name)
                cue = str(sc.cb.base.callback_id(chunk, cb))
                check(slot["index"] == 39 and not pics and cue == v["request"] and
                      chunk.count(b"\x08reqSound\x00") == 1 and cue not in captions, "unexpected voice")
                entry = parent_cue(name, site, cb, subtitles.pop(name), v, int(c["instance_offset"]))
                captions[cue] = dict(**entry, cut_sha256=c["cut_sha256"], scene_sha256=c["scene_sha256"])
                requests.append(int(cue))
            proof.append(dict(event=e, cut=cut, slot=slot["index"], order=order, host=name, resource=resource,
                              sha256=digest_value, motion=key, request=cue))
        check(not by_name and not children and requests == alias.TABLE[e][3], "unexpected request set")
        sections.append(dict(event=e, cut=cut, key=c["code"], selectors=row_list, source_frames=n,
                             start_frame=pos, end_frame_exclusive=pos+length, parent_start=0, kept=length,
                             removed=n-length, cut_sha256=c["cut_sha256"], msr_frame=449 if n == 2550 else None,
                             expected_requests=requests, event_commands=c["event_requests"]))
        pos += length
    check(not lines and not subtitles and not callbacks and not pictures and pos == N and
          sections[-1]["event_commands"] == "75;68", "unassigned resource or bad stop")
    return binary, sections, captions, proof, baseline


def mix(binary, pins, sections, voices, beds, captions):
    codes = {int(x["sound_id"]) for x in voices+beds}
    build, buses = bg.read_sound_divide_values(binary, codes)
    check(build == "a1aceffc5be1f2380cdcd9af4d8f9764ac2bf40b" and len(buses) == len(codes) == 12, "bus drift")
    uncut = np.zeros((digest.FRAMES*SPF, 2), dtype="<f4")
    segments, cursor = [], 0
    rows, codecs = [], []
    for ch in sections:
        e, a, b = ch["event"], ch["start_frame"], ch["end_frame_exclusive"]
        full = uncut[cursor:cursor+ch["source_frames"]*SPF]
        segments.append(full[:(b-a)*SPF])
        cursor += len(full)
        tracks = [x for x in beds+voices if x["event"] == e]
        requests = ([ch["event_commands"]] if b-a > 30 else [])+list(map(str, ch["expected_requests"]))
        check([x["request"] for x in tracks] == requests, "unexpected audio track")
        last_voice_end = 0
        for x in tracks:
            req, sid = x["request"], int(x["sound_id"])
            voice = req in captions
            bus = "VOICE" if voice else "SE"
            check(bg.VOLUME_BUS[buses[sid]] == x["bus"] == bus, "wrong sound role")
            path = Path(x["path"])
            history.link(pins, path, x["sha256"])
            count = sc.cb.base.ogg_samples(path.read_bytes())
            wave, delta = alias.fx.source_wave(path, count)
            check(count == int(x["samples" if voice else "samples_48000"]) and not delta
                  and np.isfinite(wave).all() and wave.shape == (count, 2), "changed EOS")
            info = card.base.prior.vorbis.independent_decode(req, path, count, wave)
            codecs.append(info)
            parent = captions[req] if voice else {}
            t = parent.get("parent_first", 0)
            if voice:
                check(sha(wave) == x["pcm_sha256"] and 0 < t*SPF+count <= 450*SPF, "voice crosses opening")
            else:
                check(x["start_ms"] == "0" and count == 2403841 and x["event_key"] == ch["key"], "SE time")
            start = (a+t)*SPF
            check(start+count <= b*SPF, "unresolved cut through sound")
            overlap = max(0, last_voice_end-start) if voice else 0
            if voice:
                last_voice_end = start+count
            rows.append(dict(event=e, request=req, bus=bus, sound_id=sid, path=str(path), sha256=x["sha256"],
                             frame=a+t, local_frame=t, sample=start, samples=count, end_sample=start+count,
                             overlaps_prior_voice_samples=overlap, pcm_sha256=sha(wave),
                             caption_first=a+t if voice else None, caption_end=a+parent["parent_end"] if voice else None,
                             speaker=parent.get("speaker"), text=parent.get("text"), host=parent.get("host"),
                             key_offset=parent.get("key_offset"), host_sha256=parent.get("host_sha256"),
                             cut_sha256=ch["cut_sha256"], scene_sha256=parent.get("scene_sha256")))
            full[t*SPF:t*SPF+count] += wave
    check(cursor == len(uncut) and len(rows) == 12 and [(x["request"], x["overlaps_prior_voice_samples"]) for x in rows
          if x["overlaps_prior_voice_samples"]] == [("9170", 4801)], "voice overlap drift")
    peak = float(np.abs(uncut).max())
    check(np.isfinite(uncut).all() and peak > 0, "bad mix")
    gain = min(.8/peak, 1.)
    uncut *= gain
    pcm = np.concatenate(segments)
    check(len(pcm) == N*SPF and np.abs(pcm).max() <= .80001 and
          np.count_nonzero(uncut) == np.count_nonzero(pcm), "clipping or removed sound")
    return pcm, uncut, rows, codecs, dict(raw_peak=peak, gain=gain, pcm_sha256=sha(pcm), full_pcm_sha256=sha(uncut))


def prune(keys, reference, pcm, end_sample, caption_end):
    """Omit only a second copy with zero samples and no request/caption extending into it."""
    check(len(keys) == 2550 and pcm.shape == (2550*SPF, 2), "wrong source grid")
    tail = digest.exact_tail(keys[450:1500], keys[1500:])
    length = tail["length"]
    start = 2550-length
    check(0 < length < 1050 and tail["distinct"] > 1 and start == reference
          and not tail["other_equal"] and 0 < end_sample <= start*SPF and 0 < caption_end <= start,
          "unbound or unsafe repeated span")
    first = digest.audio_window(pcm, (start-1050)*SPF, 1500*SPF)
    second = digest.audio_window(pcm, start*SPF, 2550*SPF)
    check(second["nonzero_samples"] == 0 and np.array_equal(pcm[start*SPF:], np.zeros_like(pcm[start*SPF:])),
          "sound in second pass")
    return dict(length=length, original=start-1050, duplicate=start, distinct=tail["distinct"],
                kept_audio_end=end_sample, first_window=first, second_window=second)


def pictures(root, pins, chapters, tracks, movies, uncut):
    sources, windows, past = geo.readback(root, pins, digest.OUT, V339, ["SOURCES.csv", "WINDOWS.csv", "SUMMARY.json"])
    previous = geo.keyed([x for x in sources if x["family"] == "ac7108"], "identity")
    ranges = geo.keyed([x for x in windows if x["family"] == "ac7108"], "event")
    _, db, packs = audit.sources(root, pins)
    check(past["other_exact_runs_ge_30"] == 0 and len(previous) == len(movies) == 7 and
          set(previous) == {k for k, z in db.items() if z["owner"] == "ac7109"}, "source scope")
    film = np.empty((N, 416*232*3//2), np.uint8)
    intervals, full_keys, kept, proof = [], [], [], []
    for ch in chapters:
        e, a, b = ch["event"], ch["start_frame"], ch["end_frame_exclusive"]
        names = [x for x in movies if x["event"] == e]
        keys = []
        for x in names:
            identity = x["identity"]
            ref, asset = previous.pop(identity), db[identity]
            i, j = int(x["start"]), int(x["end"])
            check(len(keys) == i < j and ref["event"] == e and int(ref["first"]) == len(full_keys)+i and
                  asset["name"] == x["name"] == ref["name"] and ref["raw_sha256"] == asset["raw_sha256"] ==
                  x["raw_sha256"] and ref["frames"] == asset["frames"] == str(j-i), "source binding")
            data, _, opaque, sound = audit.original(asset, packs)
            check(opaque == j-i and sound == 0, "needs composition or embedded audio control")
            # v339 measured package orientation, not the vertically corrected presentation.
            check(sha(audit.legacy.flip(data, 416, 232)) == ref["yuv_sha256"], "v339 raw YUV changed")
            use = min(a+j, b)-(a+i)
            check(0 < use <= len(data), "whole source lost")
            film[a+i:a+i+use] = data[:use]
            keys.extend(sha(t) for t in data)
            intervals.append(dict(event=e, name=x["name"], identity=identity, source_frames=j-i, kept=use,
                                  raw_sha256=x["raw_sha256"], full_yuv_sha256=sha(data), retained_sha256=sha(data[:use]),
                                  start_frame=a+i, end_frame_exclusive=a+i+use, opaque=opaque, embedded_packets=sound))
            del data
        check(len(keys) == ch["source_frames"], "incomplete visual pass")
        if len(keys) == 2550:
            track = [t for t in tracks if t["event"] == e]
            end = max(t["end_sample"] for t in track)-a*SPF
            text_end = max(t["caption_end"] for t in track if t["caption_end"])-a
            check(end <= (b-a)*SPF and text_end <= b-a, "cue crosses trim")
            full = uncut[len(full_keys)*SPF:(len(full_keys)+2550)*SPF]
            report = prune(keys, b-a, full, end, text_end)
            window = ranges.pop(e)
            check([int(window[k])-len(full_keys) for k in ("first", "second")] ==
                  [report["original"], report["duplicate"]] and int(window["length"]) == report["length"],
                  "changed comparison interval")
            proof.append(dict(event=e, **report))
        full_keys.extend(keys)
        kept.extend(keys[:b-a])
    check(not previous and not ranges and len(full_keys) == 5130 and len(kept) == N
          and set(kept) == set(full_keys) and len(alias.repeated_runs(full_keys)) == 2
          and not alias.repeated_runs(kept) and all(sha(x) == k for x, k in zip(film, kept, strict=True)),
          "lost picture or remaining duplicate run")
    return film, intervals, proof


def templates(root, pins, binary=None):
    prev, = geo.readback(root, pins, "native416_bgm_screen_v341_20261213", V341, ["BGM_SCREEN.json"])
    refs = prev["music"]
    check(set(map(int, refs)) == bg.IDS and not prev["flagged"] and
          all(prev["positive_control"][k]["score"] >= .85 for k in ("551", "552")), "bad screen controls")
    if binary is not None:
        _, values = bg.read_sound_divide_values(binary, bg.IDS)
        check(all(bg.VOLUME_BUS[values[sid]] == "BGM" for sid in bg.IDS), "not a BGM reference")
    results = {}
    for k, ref in refs.items():
        path = Path(ref["path"])
        history.link(pins, path, ref["sha256"])
        results[int(k)] = bg.reduce_audio(bg.audio(path))[:bg.SEGMENT].astype("<f8").tobytes()
    return results


def screen(pcm, refs):
    scores = bg.find_references(bg.reduce_audio(pcm), refs)
    check(set(map(int, scores)) == bg.IDS and all(x["score"] < bg.THRESHOLD for x in scores.values()),
          "known BGM template found")
    return scores


def build(root):
    pins = {}
    # Replay the alias and event request proofs directly, including the measured overlap.
    fresh = alias.audit(root)
    history.link(pins, root/alias.OUT/"SHA256SUMS.txt", V338)
    check(sha("".join(f"{sha(v)}  {k}\n" for k, v in sorted(fresh.items())).encode()) == V338, "v338 changed")
    scenes, sites, movies, voices, beds, controls = geo.readback(root, pins, alias.OUT, V338,
        ["SCENES.csv", "SITES.json", "MOVIES.csv", "VOICES.csv", "BEDS.csv", "CONTROLS.csv"])
    binary, chapters, cues, tree, siblings = schedule(root, pins, scenes, sites, movies, voices, controls)
    pcm, uncut, tracks, codecs, levels = mix(binary, pins, chapters, voices, beds, cues)
    film, spans, proof = pictures(root, pins, chapters, tracks, movies, uncut)
    scores = screen(pcm, templates(root, pins, binary))
    summary = dict(dispatch="ac7108", asset_owner="ac7109", selectors=21, chapters=3, controls=14,
                   static_parent_keys=len(cues), parent_call_signs=2, signal_frame=449,
                   sources=len(spans), source_frames=5130, repeated_suffixes=[x["length"] for x in proof],
                   retained_frames=N, seconds=N/30, video_sha256=sha(film), **levels, voice=10, se=2, bgm=0,
                   overlap_samples=4801, template_scores=scores, caption_clock="parent_visible_span",
                   runtime_exact=False, observed_exit=False, mix="editorial: play each resolved recording to EOS",
                   pending="Actual @MSR receiver, in-game SE/VOICE stops, subtitle reading and scene seams",
                   human_approved=False, upload=False)
    out = card.cz.br.speech.previous.policy.outputs(summary, pins, CHAPTERS=chapters, LAYERS=tree, CONTROLS=siblings,
                                                     SPANS=spans, TRACKS=tracks, DECODE=codecs, TRIMS=proof)
    return out, film, pcm, chapters, tracks, spans, summary


def examine(root):
    return build(root)[0]


def run(root, mode):
    folder, out = root/OUT, examine(root)
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "different results")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
