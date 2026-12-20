"""Compare the 36 ac5001 outcomes on the normal viewport. No claim of a live callSign receipt."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import struct
import subprocess

import numpy as np

from . import audit_ac5001_flying_coverage as fly
from .audit_final_media_history import check, sha

geo, base, history, edit, proj = fly.geo, fly.base, fly.history, fly.edit, fly.proj
delivery = fly.binding.prior.delivery
sound = delivery.guide.story.audit.story
OUT = "ac5001_flying_edit_v448_20261215"
V447 = "F2175FA8EC0E4AACB775D2EF4CCC06246EA7BA73023EE44DBE33BB8757057840"
TITLE_SHA = "33E057D5AE818A353E992695EDA25D425B2D4DFA3AE70CF0E860EA996CD35E30"
TITLE = "ac5101_attack_tittle"
SIGNAL = "ac5101_1G_lev_callsign"
VOICE = "cap5001_magiat_title_iro_001"
END, FIRST_CYCLE, LAST_CYCLE, SPF = 430, 211, 331, 1600
# Start, duration, loop, source, number of movies. Host names retain the game's spelling.
COMMON = {fly.LP: (130, 300, 0, 53, 1), SIGNAL: (0, 200, 0, None, 0),
          "ac5101_2G_BG": (181, 30, 0, 127, 1), "ac5101_2G_BG_LP": (211, 120, 1, 128, 1),
          TITLE: (0, 75, 0, 143, 1), VOICE: (33, 30, 0, None, 0)}


def viewport(root, pins):
    doc = geo.pinned(pins, root/"gfdirection_project_viewport_authority_v167_20260824"/
                     "GFDIRECTION_PROJECT_VIEWPORT_AUTHORITY.json", geo.duo.GDP)
    slots = {x["index"]: x for x in doc["project"]["layers"]}
    for k, bounds in [(5, (128, 0, 1024, 576)), (22, (0, 0, 1280, 1024)), (41, (0, 0, 1280, 1024))]:
        s = slots[k]
        check(s["render_buffer_target"] == 0 and s["render_buffer_available"] and s["stored_opacity"] == 1 and
              tuple(s["effective_viewport"][i] for i in ("left", "top", "width", "height")) == bounds,
              "unexpected viewport")


def check_pictures(key, chunk, pics, header, width, height):
    if not pics:
        return
    proj.dispatch.resources(chunk, header, pics)
    for pic in pics:
        check(pic["position"] == pic["pivot"] == [width/2, height/2] and
              pic["position_z"] == pic["pivot_z"] == pic["rotation"] == pic["authored_blend_enum"] == 0 and
              pic["final_scale"] == pic["scale_z"] == pic["effective_renderer_state"] == pic["opacity"] == 1
              and pic["scale"] == [1, 1] and (pic["layer_width"], pic["layer_height"]) == (width, height),
              "non-identity movie")
        if len(pics) == 1:
            check(pic["movie_media_reference"] == pic["authored_layer_reference"] == key+".dgm" and
                  pic["start_frame"] == 0 and pic["end_frame_inclusive"]+1 == header["scene_frame_count"],
                  "different background or title reference")


def instance(raw, name, meta, spec, site, copied):
    start, duration, loop, index, count = spec
    key, chunk, pics, header, digest, delay, motion, status, special = site
    width, height = (1280, 1024) if name in (TITLE, VOICE) else (1024, 576)
    label = name+".z2d"+("_copy" if copied else "")
    node = proj.nodes.parse_node(raw, label, allow_keyed_float=True)
    proj.dispatch.validate_node(node, raw, meta)
    transform = proj.tr.parent._node_transform(node, instance_offset_frames=0)
    check(transform == dict(enabled=1, translation=[0, 0], rotation_degrees=dict(mode="static", value=0),
                            scale=[1, 1], opacity=dict(mode="static", value=1), anchor_offset=[0, 0]),
          "parent transform changed")
    check(name == key and sha(chunk) == digest == meta.get("sha256", meta.get("z2d_sha256")) and not special
          and status == "STRUCTURAL_KEY" and delay == 0 and len(pics) == count and
          (header["frame_rate"], header["scene_start_frame"], header["scene_frame_count"],
           header["scene_end_frame_inclusive"], header["scene_loop_frame"], header["canvas_width"],
           header["canvas_height"]) == (30, 0, duration, duration-1, 0, width, height), "different host")
    check_pictures(key, chunk, pics, header, width, height)
    if key == SIGNAL:
        signal = struct.pack("<II", 0, 0xC0F83A25)+b"\x08callSign\0\x01\x03\x04@CT1"
        check(chunk.count(b"callSign") == 1 and chunk.startswith(signal, 248), "signal changed")
    fields, flags = json.loads(meta["fields"]), json.loads(meta["flags"])
    check(fields == motion["fields"] == [start, start+duration-1]*3+[-1] and
          flags == motion["flags"] == [0, 2, loop], "clock mismatch")
    ticks = base.action.cz.br.movie_clock(fields, flags, duration, 0, END)
    check(ticks == [(i-start) % duration if start <= i and (loop or i < start+duration) else None
                    for i in range(END)], "loop mismatch")
    return dict(host=name, instance=label, z2d_sha256=digest, start=start, length=duration,
                loop=loop, frames=sum(x is not None for x in ticks), source=f"patch:{index}" if index else "",
                movies=count, slot=22 if name == TITLE else 41 if name == VOICE else 5,
                callback="@CT1" if name == SIGNAL else "2833" if name == VOICE else "",
                callback_parent_frame=start if name in (SIGNAL, VOICE) else "", receiver_observed=False)


def parents(root, pins, binary, maps, db):
    packed, states, names = geo.archives(root, pins, binary)
    source, = geo.readback(root, pins, base.sc.OUT, base.action.cz.V320, ["HOSTS.csv"])
    extra, = geo.readback(root, pins, fly.binding.OUT, fly.V446, ["INSTANCES.csv"])
    alias, = fly.local(extra)
    check(alias["slot"] == "36" and alias["host"] == fly.LP and alias["binding"] == "RESOURCE_SLOT"
          and alias["event"] == "ac5001_007", "LP instance")
    proof, cache, common = [], {}, {}
    for row in maps:
        event, focus = row["event"], row["flying"]
        p = int(row["address"], 16)
        raw = packed["gdb"][p:p+8+struct.unpack_from("<I", packed["gdb"], p+4)[0]]
        check(sha(raw) == row["cut_sha256"], "different cut")
        entries = geo.keyed([z for z in source if z["event"] == event], "host")
        sites = list(base.sc.site_rows(raw, names, packed["z2d"], packed["z2d_add"], states, cache))
        by_name = {z[0]: z for z in sites}
        check(len(by_name) == len(sites) and set(entries) == set(by_name), "unexpected site")
        if event == alias["event"]:
            check(fly.LP not in entries and alias["cut_sha256"] == row["cut_sha256"], "unproven LP")
            entries[fly.LP], by_name[fly.LP] = alias, common[fly.LP]
        spec = dict(COMMON, **{focus: (0, 200, 0, None, 4)})
        check(set(entries) == set(spec) and entries[focus]["sha256"] == row["z2d_sha256"], "wrong tree")
        for name, cfg in spec.items():
            if name in COMMON:
                check(common.setdefault(name, by_name[name])[4] == by_name[name][4], "shared host varies")
            data = instance(raw, name, entries[name], cfg, by_name[name], entries[name] is alias)
            if data["source"] and name != TITLE:
                check(db[data["source"]]["name"] == name, "source name")
            proof.append(dict(row=row["row"], event=event, **data))
    return proof, common[VOICE][1]


def centers(dim, origin, extent, target, texels):
    """Exact pixel-center coordinates, with nearest texel sampling as an editorial convention."""
    check(min(dim, extent, target, texels) > 0 and 0 <= origin <= target-extent, "rectangle")
    return (2*dim*origin+(2*np.arange(dim)+1)*extent)*texels//(2*dim*target)


def title(packs):
    _, offsets = packs["patch"]
    a, b = geo.duo.overlay.media.cri.slice_bounds(offsets, 143)
    y, alpha, _, stat = base.action.effects.planes(
        packs, dict(identity="patch:143", offset=a, size=b-a, frames=75, width=512, height=416), TITLE_SHA)
    check(not stat["ignored_sfa_packets"] and np.all(alpha[:71] == 255) and
          np.all((alpha[71:] > 0) & (alpha[71:] < 255)), "unexpected title audio or matte")
    buf = subprocess.check_output([*base.rumor.food.rev.cz.old.FF, "-xerror", "-f", "rawvideo", "-pix_fmt",
                                   "yuv420p", "-s", "512x416", "-i", "pipe:0", "-pix_fmt", "rgb24",
                                   "-f", "rawvideo", "-"], input=y.tobytes(), timeout=45)
    rgb = np.frombuffer(buf, np.uint8).reshape(75, 416, 512, 3)
    xs, ys = centers(416, 128, 1024, 1280, 512), centers(232, 0, 576, 1024, 416)
    return (np.ascontiguousarray(rgb[:, ys[:, None], xs[None, :]]),
            np.ascontiguousarray(alpha.reshape(75, 416, 512)[:, ys[:, None], xs[None, :]])), stat


def plate(db, packs, maps):
    sources, masks, variants, bg, alpha = fly.decode(db, packs)
    projected, stat = title(packs)
    banner, banner_alpha = projected
    sources.append(stat)
    yuv = {}
    for index in (53, 127, 128):
        frames, a, _, stat = base.decode_one(packs, db[f"patch:{index}"])
        check(np.all(a == 255) and not stat["ignored_sfa_packets"] and
              len(frames) == COMMON[db[f"patch:{index}"]["name"]][1], "incomplete backdrop")
        sources.append(stat)
        yuv[index] = frames
    # First opaque host, then flight above the light plate, then transition and one dark cycle.
    check(np.all(alpha[:91] == 255) and np.all((alpha[91:102] > 0) & (alpha[91:102] < 255))
          and not np.any(alpha[102:]), "flight matte boundary")
    common_tail = geo.duo.source_over(edit.rgb(yuv[53][24:35]), bg[91:102], alpha[91:102])
    tail = np.concatenate((edit.yuv(common_tail), yuv[53][35:51], yuv[127], yuv[128], yuv[128][:99]))
    prefix = edit.yuv(banner[:71])
    alpha_hash = sha(np.ascontiguousarray(alpha[:102]))
    mid = np.empty((len(maps), 83, prefix.shape[1]), np.uint8)
    for i, row in enumerate(maps):
        merged = bg.copy()
        for col in ("flower", "attribute", "person"):
            k = row[col]
            np.copyto(merged[:100], variants[k], where=(masks[k] != 0)[..., None])
        check(sha((sha(merged[:102])+alpha_hash).encode()) == row["foreground_signature"]
              and np.array_equal(merged[91:], bg[91:]), "different foreground")
        # The title fully conceals f63-70. In f71-74 its fade reveals the original flower.
        merged[8:12] = geo.duo.source_over(merged[8:12], banner[71:75], banner_alpha[71:75])
        mid[i] = edit.yuv(merged[8:91])
    common = np.concatenate((prefix, mid[0], tail))
    check(len(common) == END and np.array_equal(common[LAST_CYCLE:], common[FIRST_CYCLE:310]),
          "not a partial second cycle")
    stats = [{k: x[k] for k in ("identity", "frames", "width", "height", "offset", "size",
                                "sha256", "sha_pairs", "alpha_min", "alpha_max")} for x in sources]
    return common, mid, stats


def partitions(stamps):
    """Segment the common clock when the equivalence classes change, not at every new image."""
    check(len(stamps) and len(stamps[0]) and all(len(s) == len(stamps[0]) for s in stamps), "ragged clock")
    spans, last = [], None
    for i, column in enumerate(zip(*stamps, strict=True)):
        groups = defaultdict(list)
        for k, value in enumerate(column):
            groups[value].append(k)
        key = tuple(tuple(v) for v in groups.values())
        if key != last:
            spans.append((i, i+1, key))
        else:
            spans[-1] = spans[-1][0], i+1, key
        last = key
    return spans


def compact(stamps, cycle, repeat):
    """Keep one full run then append only new intervals. Index every original sample clock."""
    n = len(stamps[0])
    check(0 <= cycle < repeat <= n and n-repeat <= repeat-cycle and
          all(x[repeat:] == x[cycle:cycle+n-repeat] for x in stamps), "unproved repeat")
    spans = partitions(stamps)
    check(all(len(g) == 1 for a, b, g in spans if b > cycle), "variant in loop")
    timeline = [(0, tick) for tick in range(repeat)]
    index = np.full((len(stamps), n), -1, np.int32)
    for a, b, groups in spans:
        for rows in groups:
            donor = rows[0]
            if donor:
                continue
            index[list(rows), a:min(b, repeat)] = np.arange(a, min(b, repeat))
    pieces = []
    for k in range(1, len(stamps)):
        for a, b, groups in spans:
            for rows in groups:
                if rows[0] != k:
                    continue
                start = len(timeline)
                timeline.extend((k, tick) for tick in range(a, b))
                index[list(rows), a:b] = np.arange(start, start+b-a)
                if pieces and pieces[-1]["row"] == k and pieces[-1]["end"] == a:
                    pieces[-1]["end"] = b
                else:
                    pieces.append(dict(row=k, first=a, end=b, offset=start))
    index[:, repeat:] = index[:, cycle:cycle+n-repeat]
    symbols = [stamps[k][t] for k, t in timeline]
    check(len(symbols) == sum(len(set(z)) for z in zip(*(x[:repeat] for x in stamps), strict=True)) and
          set(index.ravel()) == set(range(len(symbols))) and
          all([symbols[j] for j in idx] == s for idx, s in zip(index, stamps, strict=True)), "bad reconstruction")
    return spans, pieces, timeline, index


def schedule(common, mid, maps):
    fixed = [sha(f) for f in common]
    stamps = [fixed[:71]+[sha(f) for f in alt]+fixed[154:] for alt in mid]
    check(stamps[0] == fixed and len(set(map(tuple, stamps))) == 36, "collapsed outcomes")
    # Entire title, light plate, second background and all possible overlaps removed.
    # Distinguishability must still hold on the uncontested opaque interval alone.
    cores = [sha("".join(t[75:130]).encode()) for t in stamps]
    check(len(set(cores)) == 36, "dependent on the order of overlapping layers")
    spans, pieces, timeline, index = compact(stamps, FIRST_CYCLE, LAST_CYCLE)
    check([(a, b) for a, b, g in spans if len(g) > 1] and
          all(71 <= a < b <= 134 for a, b, g in spans if len(g) > 1), "unexpected visible differences")
    ranges = [dict(first=a, end=b, groups=len(groups), selectors=json.dumps(groups)) for a, b, groups in spans]
    distinct = [dict(row=row["row"], event=row["event"], flower=row["flower"], person=row["person"],
                     attribute=row["attribute"], yuv_order_sha256=sha("".join(hashes).encode()),
                     core_75_130_sha256=cores[int(row["row"])],
                     catalog_index=json.dumps(idx.tolist(), separators=(",", ":")))
                for row, idx, hashes in zip(maps, index, stamps, strict=True)]
    reel = np.stack([common[t] if not k else mid[k, t-71] for k, t in timeline])
    check(np.array_equal(reel[:LAST_CYCLE], common[:LAST_CYCLE]), "primary changed")
    return ranges, pieces, distinct, reel


def mix(root, pins, binary, maps, raw):
    audio, = geo.readback(root, pins, fly.binding.prior.OUT, fly.binding.V445, ["AUDIO_SITES.csv"])
    audio = fly.local(audio)
    events = {x["event"]: x["cut_sha256"] for x in maps}
    fly.verify_audio(audio, events)
    direct, components, oggs = base.ogg.scope(root, pins)
    se = geo.keyed(fly.local(components), "event")
    calls = geo.keyed(fly.local(direct["callbacks"]), "event")
    link = direct["inputs"]["callbacks"]
    cb, = [x for x in geo.pinned(pins, Path(link["path"]), link["sha256"]) if x["z2d_name"] == VOICE]
    check(base.sc.cb.base.callback_id(raw, cb) == 2833 and sha(raw) == direct["chunks"][VOICE]["sha256"] and
          set(se) == set(events) == set(calls), "unbound sound call")
    for row in maps:
        q, v = se[row["event"]], calls[row["event"]]
        check(q["event_key"] == row["event_key"] and q["parent_request"] == q["request"] == "1512" and
              q["start_ms"] == "0" and q["ogg_name"] == "snd_06970_bank03_ogg_09383.ogg" and
              v["host"] == VOICE and v["type3_sha256"] == row["cut_sha256"] and v["request"] == "2833"
              and v["predicted_frame"] == 33, "different entry or request")
    voice = direct["sources"]["2833"]
    check(voice["code"] == cb["sound_code_name"] == "15591_iro_UT_タイトルコール_マギアアタック", "different voice")
    _, values = sound.bg.read_sound_divide_values(binary, {15591, 6970})
    total = np.zeros((LAST_CYCLE*SPF, 2), "<f4")
    records = []
    for req, sid, ref in [("1512", 6970, oggs["snd_06970_bank03_ogg_09383.ogg"]), ("2833", 15591, voice)]:
        sites = [x for x in audio if x["request"] == req]
        path, bus = Path(ref["path"]), sound.bg.VOLUME_BUS[values[sid]]
        check(all(x["sha256"] == ref["sha256"] and int(x["sound_id"]) == sid and x["bus"] == bus and
                  x["cut_sha256"] == events[x["event"]] and int(x["parent_frames"]) == END and
                  (x["clock"], x["parent_frame"], x["host"]) == (("parent_frame", "33", VOICE)
                   if req == "2833" else ("event_ms", "", "")) for x in sites), "cue drift")
        history.link(pins, path, ref["sha256"])
        x = sites[0]
        start, n = int(x["start_sample"]), int(x["samples"])
        wave = base.ogg.exact(path, ref["sha256"], n)
        check(start+n <= len(total) and np.isfinite(wave).all(), "sound truncation")
        total[start:start+n] += wave
        records.append(dict(request=req, sound_id=sid, bus=bus, sha256=ref["sha256"], origin=x["clock"],
                            start=start, samples=n, end=start+n, pcm_sha256=sha(wave), occurrences=len(sites)))
    peak = float(np.max(np.abs(total)))
    check(peak > 0, "silent primary")
    gain = np.float32(min(1, .78/peak))
    scaled = total * gain
    refs = sound.templates(root, pins, binary=binary)
    audit = dict(peak=peak, samples_over_full_scale=int(np.sum(np.max(np.abs(total), axis=1) > 1)),
                 gain=float(gain), frames=LAST_CYCLE, samples=len(scaled), pcm_sha256=sha(scaled),
                 known_music_screen=sound.screen(scaled, refs))
    return audit, records, scaled


def build(root):
    pins = {}
    maps, = geo.readback(root, pins, fly.OUT, V447, ["SELECTORS.csv"])
    check([int(x["row"]) for x in maps] == list(range(36)) and len({x["event"] for x in maps}) == 36,
          "selector grid")
    binary, _ = geo.native(root, pins)
    proj.native(binary)
    proj.tr.float_clock(binary)
    viewport(root, pins)
    _, db, packs = base.render_inputs(root, pins)
    parents_table, raw = parents(root, pins, binary, maps, db)
    info, cues, pcm = mix(root, pins, binary, maps, raw)
    common, mid, sources = plate(db, packs, maps)
    ranges, pieces, distinct, reel = schedule(common, mid, maps)
    summary = dict(family=fly.F, selectors=len(distinct), parent_instances=len(parents_table), frames_each=END,
                   mode="Conditional default traversal; assume slots 5 and 22 active. @CT1 key at 0, not a cut.",
                   unaffected_core=dict(first=75, end=130, selectors=36),
                   projection="nearest pixel centers, 128,0 + 1024x576 of 1280x1024 on 416x232; not a GPU capture",
                   sound=info, default_projected_signatures=len({x["yuv_order_sha256"] for x in distinct}),
                   first_run_frames=LAST_CYCLE, repeat_frames=END-LAST_CYCLE, alternative_intervals=len(pieces),
                   alternative_frames=len(reel)-LAST_CYCLE, catalog_frames=len(reel), yuv_sha256=sha(reel),
                   coverage="Each of 36 x 430 frame clocks reconstructed by SHA; partial LP cycle folded.",
                   boundaries=["Active slots, optional draw vector and @CT1 receiver not observed",
                               "Index entries are comparisons, not cuts to concatenate as a watchable film",
                               "No unobserved transition to ac5101 or in-game caption assumed"],
                   render_allowed=False, upload=False, human_approved=False)
    docs = base.policy.outputs(summary, pins, PARENTS=parents_table, SOURCES=sources, SOUND=cues,
                               PARTITIONS=ranges, ALTERNATES=pieces, SELECTOR_MAP=distinct)
    return docs, reel, pcm


def run(root, mode):
    docs, reel, pcm = build(root)
    delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), "36 selectors", len(reel), "catalog frames", len(pcm), "samples")
    print(docs["ALTERNATES.csv"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
