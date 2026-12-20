"""Reconcile ac5102 caption hosts, actual voice calls, and sources without a selected site."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import audit_ac5102_audio_scope as audio
from .audit_final_media_history import check, sha

geo, base, history = audio.geo, audio.base, audio.history
sel, cmd = audio.sel, audio.commands
OUT = "ac5102_unplaced_sources_v456_20261216"
V455 = "91112DBDBBF7E1D997189FCB9C8FE4E9CD1F516AE97C776A6723BE07AEED536C"
CAT = "2760AAB1E4CC58DB5BD2130F12CCDD2B07A5D26F0084BA2C7413F0EFA63F2980"
TIMES = "FAA4DFF7ECAFA0901E5C35412DB2E83E0E6C63425B81E0AE86DF25A1EEA50932"
CHUNKS = "45D0263EFA0B32A2A6F7E153F5C21B501F810EB36F98A7891D0F436F4C1F380E"
DEPS = "BCBE3F5770CF851217D8B1C4A09BB012F768044AF49BCBB76789AB0E4A5F49B6"
RAW4346 = "882844DD51937B0592FF3C2038D1D6A7EC1BAE1C71EF957BBF300632DE229DB9"
BLANK = "空白のテキストレイヤー"
EMPTY = ("ac5102_158", "cap5102_magiatc_san_025")


def index(rows, a="event", b="host"):
    pairs = {(z[a], z[b]): z for z in rows}
    check(len(pairs) == len(rows), "duplicate caption site")
    return pairs


def resolve(host, timing, callback, site):
    # In this snapshot *even the voiced captions* have the placeholder in the text export.
    name = host["host"]
    frame = int(host["start"])
    check(host["address"] == timing["gdb_record_offset_hex"] and
          timing["timeline_confidence"] == "exact_gdb_frame_only" and
          timing["display_text"] == timing["srt_text"] == BLANK and not timing["sound_request_id"] and
          float(timing["start_frame"]) == frame and float(timing["end_frame"]) == frame+29 and
          json.loads(host["fields"]) == [frame, frame+29]*3+[-1] and host["frames"] == "30",
          f"caption clock drift {name}")
    if callback is None:
        check((host["event"], name) == EMPTY and frame == 1 and host["calls"] == "0" and
              host["layers"] == "0" and site is None, f"unexplained callback gap {name}")
        return "PLACEHOLDER_NO_LOCAL_VOICE"
    check(host["calls"] == "1" and callback["function_name"] == "reqSound" and
          callback["exec_frame"] == "0" and callback["sound_request_match_count"] == "1" and
          site is not None and callback["sound_request_id"] == site["request"] and
          callback["sound_resource_id"] == site["sound_id"] and site["host_sha256"] == host["sha256"] and
          site["address"] == host["address"] and site["parent_frame"] == host["start"] and
          site["key_offset"] == host["key_offset"] and int(site["start_sample"]) == 1600*frame,
          f"voice binding drift {name}")
    return "BOUND_REQUEST_NOT_TRANSCRIPT"


def captions(pins, catalog, chunks, hosts, callbacks, sites):
    def cap(z):
        return z["z2d_name"].startswith("cap5102_")

    cats = geo.keyed(list(filter(cap, geo.pinned(pins, catalog/"subtitle_z2d_catalog.csv", CAT))), "z2d_name")
    times = index([x for x in geo.pinned(pins, catalog/"subtitle_event_timeline.csv", TIMES)
                   if x["event_root"] == sel.F and cap(x)], "event_name", "z2d_name")
    calls = geo.keyed(list(filter(cap, callbacks)), "z2d_name")
    names = geo.keyed([x for x in chunks if x["name"] in cats], "name")
    hs = index([h for h in hosts if h["family"] == sel.F and h["host"].startswith("cap5102_")])
    voice = index([x for x in sites if x["origin"] == "primary" and x["bus"] == "VOICE"])
    check(len(hs) == 303 and set(times) == set(hs) and set(hs)-{EMPTY} == set(voice) and
          len(cats) == 78 and set(cats) == set(names) == {k[1] for k in hs} and
          set(calls) == set(cats)-{EMPTY[1]}, "incomplete caption population")
    out = []
    for (event, name), host in sorted(hs.items()):
        cat, ref, call = cats[name], names[name], calls.get(name)
        meta = ("z2d_index", "z2d_offset", "z2d_size")
        check(cat["display_text"] == BLANK and cat["glyph_dependency_count"] == "0" and
              cat["sound_request_match_count"] == "0" and not cat["sound_request_id"] and
              tuple(cat[k] for k in meta) == (ref["chunk_index"], ref["offset"], ref["size"]) and
              (call is None or all(call[k] == cat[k] for k in meta)), f"catalog identity drift {name}")
        file = catalog/"materialized"/name/(name+".z2d")
        history.link(pins, file, host["sha256"])
        check(file.stat().st_size == int(cat["z2d_size"]), "host length drift")
        site = voice.get((event, name))
        result = resolve(host, times[event, name], call, site)
        out.append(dict(event=event, host=name, z2d_index=cat["z2d_index"], bytes=cat["z2d_size"],
                        host_sha256=host["sha256"], address=host["address"], key_offset=host["key_offset"],
                        frame=host["start"], end_exclusive=int(host["start"])+30,
                        request=site["request"] if site else "", sound_id=site["sound_id"] if site else "",
                        ogg_sha256=site["sha256"] if site else "", status=result))
    return out


def check_unused(callbacks, components, sites, requests):
    check(not any(x["sound_request_id"] == "4346" or x["sound_resource_id"] == "18204" for x in callbacks)
          and not any("4346" in (x["parent_request_id"], x["leaf_request_id"]) or x["leaf_sound_code"] == "18204"
                      for x in components)
          and not any("4346" in (x["parent_request"], x["request"]) or x["sound_id"] == "18204" for x in sites)
          and [k for k, words in requests.items() for w in words if 4346 in w[20:22]] == [4346],
          "new reference to 4346/18204: recheck placement")


def unplaced_audio(root, folder, pins, callbacks, components, sites, all_sites):
    _, slots, requests, labels = cmd.tables(root, pins)
    check_unused(callbacks, components, sites+all_sites, requests)
    check(slots[18204] == (3883, 2624, 8) and labels[4346].startswith("18204_"), "different raw request")
    path = folder/"audio_assets/audio/ogg_raw/snd_18204_bank08_ogg_02624.ogg"
    history.link(pins, path, RAW4346)
    return [dict(request=4346, sound_id=18204, label=labels[4346], path=str(path), sha256=RAW4346,
                 callbacks_checked=len(callbacks), components_checked=len(components),
                 v445_checked=len(all_sites), v452_checked=len(sites), status="UNPLACED_DO_NOT_INFER_BY_NUMBER")]


def prep(events, sites, sources, caps):
    grouped = sel.grouped(sites)
    byreq = geo.keyed(sources, "request")
    byevent = sel.grouped(caps)
    out = []
    for ev in events:
        if ev["column"] != "2" or ev["requests"] != "1":
            continue
        event = ev["event"]
        site, = grouped[event]
        src = byreq[site["request"]]
        check(site["origin"] == "event" and site["bus"] == "SE" and site["sha256"] == src["sha256"]
              and "通常準備" in src["label"], "extra preparation cue")
        out.append(dict(event=event, request=site["request"], sound_id=site["sound_id"], label=src["label"],
                        caption_hosts=len(byevent.get(event, [])), sha256=site["sha256"]))
    check(len(out) == 10 and [(x["event"], x["request"]) for x in out if x["caption_hosts"]]
          == [(EMPTY[0], "1581")], "preparation population changed")
    return out


def no_edge(info, chunks, deps, layers):
    key, name = info["identity"], info["source"]
    check(not any(x["name"] == name or x["filename"] == name+".z2d" for x in chunks) and
          not any(name in (x["dgm_name"], x["official_name"]) or
                  x["package"]+":"+x["package_index"] == key for x in deps) and
          not any(x["source"] == key or x["name"] == name for x in layers),
          f"new edge: {name}")


def unplaced_images(root, folder, pins, chunks, native, layers):
    deps = geo.pinned(pins, folder/"z2d_dgm_event_map_v4/z2d_dgm_dependencies.csv", DEPS)
    bound = geo.pinned(pins, root/"native416_source_bindings_v308_20261212/ALL_SOURCES.csv", base.sc.BINDINGS)
    missing, = geo.readback(root, pins, "native416_archive_index_v345_20261213", sel.binding.prior.V345,
                            ["NO_DIRECT_MAIN.csv"])
    records = geo.keyed([x for x in bound if x["owner"] == sel.F], "identity")
    absent = geo.keyed([x for x in missing if x["owner"] == sel.F], "identity")
    unplaced = geo.keyed([x for x in native if x["references"] == "0"], "identity")
    check(set(absent) == set(unplaced) == {"patch:187", "patch:245"}, "unplaced images changed")
    out, contrast = [], []
    for identity, info in sorted(unplaced.items()):
        record = records[identity]
        no_edge(info, chunks, deps, layers)
        check(record["raw_sha256"] == info["dgm_sha256"] and record["visual_sha256"] == info["visual_sha256"] and
              record["name"] == info["source"] == absent[identity]["name"] and
              record["frames"] == info["frames"] == info["nonzero_alpha_frames"] and info["shared_frames"] == "0" and
              all(record[k] == "[]" for k in ("hosts", "type3", "linked_picture_candidates", "same_usm")),
              "unplaced image has new binding or reuse")
        history.link(pins, Path(record["path"]), record["mp4_sha256"])
        out.append(dict(identity=identity, name=info["source"], frames=info["frames"],
                        visual_sha256=info["visual_sha256"], path=record["path"], sha256=record["mp4_sha256"],
                        status="NO_OBSERVED_SITE_KEEP_SEPARATE"))
        count = Counter((x["host"], x["source"], x["name"], int(x["end"])-int(x["first"]))
                        for x in layers if (x["host"] == "ac5102_3on_01_S_c002b" if identity == "patch:187"
                                            else x["host"].endswith("_uwa_ef_bg_lp")))
        for (host, src, name, length), n in sorted(count.items()):
            check(any(z["z2d_name"] == host and z["package"]+":"+z["package_index"] == src and
                      z["official_name"] == name for z in deps), f"missing comparison edge {host}")
            contrast.append(dict(not_a_match_for=identity, observed_host=host, observed_source=src,
                                 name=name, frames=length, placements=n))
    check(len(contrast) == 12 and sum(x["placements"] for x in contrast) == 32, "comparison population drift")
    return out, contrast


def build(root):
    pins = {}
    folder = root.parent/"magireco_bili_fulltest_20260603"
    events, sites, layers, native = geo.readback(root, pins, sel.OUT, audio.prompts.V452,
                                                ["EVENTS.csv", "SOUNDS.csv", "FIRST_CYCLE_LAYERS.csv",
                                                 "NATIVE_SOURCES.csv"])
    sources, = geo.readback(root, pins, audio.OUT, V455, ["SOURCES.csv"])
    hosts, = geo.readback(root, pins, base.sc.OUT, base.action.cz.V320, ["HOSTS.csv"])
    six = base.ogg.prior.six
    summary, = geo.readback(root, pins, six.COVER, six.V342, ["SUMMARY.json"])
    all_sites, = geo.readback(root, pins, sel.binding.prior.OUT, sel.binding.V445, ["AUDIO_SITES.csv"])
    direct = geo.pinned(pins, root/"native416_direct_callbacks_v288_20261212/DIRECT.json", base.sc.DIRECT)
    callbacks, components = [geo.pinned(pins, Path(x["path"]), x["sha256"])
                             for x in (direct["inputs"]["callbacks"], summary["inputs"]["components"])]
    chunks = geo.pinned(pins, folder/"subtitle_z2d_audit/z2d_name_chunk_map.csv", CHUNKS)
    caps = captions(pins, folder/"subtitle_z2d_catalog", chunks, hosts, callbacks, sites)
    preparation = prep(events, sites, sources, caps)
    sound = unplaced_audio(root, folder, pins, callbacks, components, sites, all_sites)
    missing, observed = unplaced_images(root, folder, pins, chunks, native, layers)
    scope = Counter(x["status"] for x in caps)
    external_voice = sum(x["origin"] == "event" and x["bus"] == "VOICE" for x in sites)
    check(external_voice == 10 and sum(x["bus"] == "VOICE" for x in sites) == 312, "event voice coverage")
    report = dict(family=sel.F, sites=len(caps), distinct_hosts=len({x["host"] for x in caps}),
                  caption_status=scope, additional_event_voice_sites=external_voice,
                  preparations_without_local_voice=len(preparation), missing_visual_frames=sum(
                      int(x["frames"]) for x in missing), unplaced_visuals=len(missing), unplaced_request=4346,
                  boundary="Local placements only. No implicit transcript, global silence or unreachable-asset claim.",
                  render_allowed=False, upload=False, human_approved=False)
    return base.policy.outputs(report, pins, CAPTIONS=caps, PREPARATIONS=preparation,
                               UNPLACED_AUDIO=sound, UNPLACED_IMAGES=missing, CONTRAST=observed)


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
