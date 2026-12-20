"""Reconcile deliverable groups, source identities, preview aliases and pending placement.

Pinned local records, no rendering or submission. An accessible preview of an effect
does not satisfy the parent event, and a matching MP4 does not prove matching alpha.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import subprocess

from . import slot_shared_effect_windows_v641 as fx
from . import slot_evidence_ledger_v620 as policy

check, index = fx.check, fx.w.m.index
OUT = "slot_delivery_balance_v642_20261220"
PINS = {k: fx.PINS[k] for k in (320, 632, 633, 640)}
PINS.update({
    308: policy.PINS[308], 612: policy.PINS[612],
    635: ("slot_material_sound_v635_20261220", "E4A727988618CF2FFDF663B5B4C0ED6806FF48EB70C533C3C5827C00DEF04A39"),
    637: fx.desk.t.PINS[637],
    639: (fx.q.OUT, "0445A7BFDB166274A66DCD0449036855EE0E1B4E92957E18A9706DEBD918F251"),
    641: (fx.OUT, "929E7348671D0E13B3CBAEBA40B2E09D279553BE67D09CA87CC8C2DD00C67109"),
})


def partitions(cuts, catalog, legacy):
    """Intervals are per output, half-open. Do not mix up M144 and U144."""
    groups = defaultdict(list)
    by_name = index(cuts, "name")
    index(cuts, "source_sha256")
    seen = set()
    for x in cuts:
        key = x["id"]
        check((key in legacy) != (key in catalog) and (key in legacy) == (x["batch"] == "old13"), key)
        signature = x["dims"], int(x["frames"]), x["frame_sequence"]
        check(signature not in seen and len(signature[2]) == 64, "repeated whole picture sequence")
        seen.add(signature)
        groups[key].append(x)
    check(groups.keys() == catalog.keys() | legacy.keys(), "orphan group")
    for key, items in groups.items():
        end = 0
        for item in sorted(items, key=lambda x: int(x["first"])):
            check(end == int(item["first"]) and int(item["frames"]) > 0, "discontinuous " + key)
            check(item["dims"].split("/")[0] == (catalog.get(key) or legacy[key])["dimensions"], "resize")
            end += int(item["frames"])
        check(end == int((catalog.get(key) or legacy[key])["frames"]), "group length " + key)
    return by_name, groups


def material_groups(src, products):
    old = {}
    for x in src.rows(612, "记录/已发纯素材_13P"):
        path = fx.v.check(Path(x["标题对应本地视频"]), x["本地视频SHA256"])
        data = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries",
            "stream=codec_type,codec_name,avg_frame_rate,nb_frames,width,height", "-of", "json", str(path)]))
        stream, = data["streams"]
        check(stream["codec_name"] == "h264" and stream["codec_type"] == "video", "historical material")
        key = x["本地编号"]
        check(key not in old, key)
        old[key] = dict(path=str(path), sha256=x["本地视频SHA256"], title=x["旧标题"],
                        frames=stream["nb_frames"], rate=stream["avg_frame_rate"], reference=x["BV链接"],
                        dimensions=f"{stream['width']}x{stream['height']}", parts=int(x["素材数"]))
    current = index([x for x in products if x["category"] == "material"], "group")
    by_name, grouped = partitions(src.rows(640, "记录/全部素材段含第一辑"), current, old)
    check(len(current) == 137 and len(old) == 13 and len(by_name) == 2956, "material totals")
    audit = []
    for key, item in {**current, **old}.items():
        legacy = key in old
        parts = len(grouped[key])
        check(not legacy or item["parts"] == parts, "legacy chapter count")
        audit.append(dict(group=key, collection="FIRST_REFERENCE" if legacy else "SECOND_CURRENT",
                          title=item["title"], path=item["path"], sha256=item["sha256"],
                          dimensions=item["dimensions"], frames=item["frames"], segments=parts,
                          historical_rate=item.get("rate", ""), prior_link=item.get("reference", ""),
                          record=item.get("human_record", "旧稿分P名对应；不是线上文件哈希"),
                          new_approval=False, auto_publish=False))
    index(audit, "sha256")
    return by_name, audit


def catalog(products, blocked):
    groups = defaultdict(list)
    index(products, "sha256")
    for x in products:
        key = x["group"]
        check(x["technical_qa"] == "PASS" and x["auto_upload"] == "False", "distribution")
        check(not (set(re.findall(r"ac\d{4}", x["family"] + " " + x["title"])) & blocked),
              "restricted " + key)
        groups[key].append(x)
    result = []
    for key, items in groups.items():
        ref = items[0]
        cat = ref["category"]
        labels = index(items, "edition")
        if cat == "material":
            check(labels.keys() == {"material"} and
                  not re.search(r"__(none|ja|jp|zh)(?:\.|$)", Path(ref["path"]).name, re.I), "material split")
        else:
            check(cat in {"story", "gameplay_effect"} and labels.keys() == {"zh", "ja", "none"}
                  and ref["dimensions"].replace("×", "x") == "416x232", "missing edition")
        check(all(all(x[k] == ref[k] for k in ("category", "family", "frames", "dimensions")) for x in items),
              "inconsistent editions")
        result.append(dict(group=key, kind="trial" if key == "S01" else cat, family=ref["family"],
                           title=labels.get("zh", ref)["title"], frames=int(ref["frames"]),
                           dimensions=ref["dimensions"], files=len(items),
                           paths=json.dumps({k: x["path"] for k, x in labels.items()}, ensure_ascii=False),
                           sha256=json.dumps({k: x["sha256"] for k, x in labels.items()}),
                           human_by_edition=json.dumps({k: x["human_record"] for k, x in labels.items()},
                                                       ensure_ascii=False), new_approval=False, auto_publish=False))
    return result


def same_preview(a, b):
    check(a["frames"] == b["frames"] and a["dims"] == b["dims"], "alias geometry")
    if a["source_sha256"] and a["source_sha256"] == b["source_sha256"]:
        return "IDENTICAL_MP4"
    check(a["frame_sequence"] and a["frame_sequence"] == b["frame_sequence"] and
          a["audio"] in ("ABSENT", "ZERO"), "alias not proven")
    return "PICTURE_ONLY"


def alias_map(rows, cuts, named):
    buckets = defaultdict(list)
    result = {}
    for x in rows.values():
        if x["source_sha256"]:
            buckets[x["source_sha256"]].append(x)
    for items in buckets.values():
        # Prefer an actual cut or an existing display target, never a raw event suffix.
        def rank(x):
            return (x["name"] not in cuts, x["identity"] not in named,
                    x["status"].startswith("MATCH"), int(x["index"]))
        best = min(items, key=rank)
        for x in items:
            other = best
            if x["status"].startswith("MATCH"):
                other = rows[x["canonical"]]
                check(not other["status"].startswith("MATCH"), "alias chain")
            if x != other:
                result[x["identity"]] = (other["identity"], same_preview(x, other))
    check(not any(y[0] in result for y in result.values()), "nested preview mapping")
    return result


def layer_checks(src, native, sites):
    raw = index(src.rows(308, "ALL_SOURCES"), "identity")
    check(raw.keys() == native.keys(), "416 scope")
    for key, x in native.items():
        check(all(x[k] == raw[key][k] for k in ("name", "frames", "mp4_sha256", "alpha_sha256",
                                                  "visual_sha256", "path")), key)
    report = []
    for info in src.doc(308, "SUMMARY")["alpha_collisions"]:
        cases = [x for x in raw.values() if x["mp4_sha256"] == info["mp4"]]
        check(set(info["names"]) == {x["name"] for x in cases}
              and len({x["color_sha256"] for x in cases}) == 1
              and len({x["alpha_sha256"] for x in cases}) == 2, "changed opacity records")
        for case in cases:
            k = case["identity"]
            report.append(dict(identity=k, name=case["name"], preview_sha256=info["mp4"],
                               alpha_sha256=case["alpha_sha256"], color_sha256=case["color_sha256"],
                               raw_sha256=case["raw_sha256"], different_frames=info["different_frames"],
                               different_pixels=info["different_pixels"], preview_group=native[k]["catalogue_id"],
                               positions="|".join(sorted(sites[k])), merge_layers=False, render=False))
    check(len(report) == 12, "alpha scope")
    return report


def views(src, rows):
    pairs, panel = {}, {}
    for item in src.rows(637, "PAIRS"):
        for role, digest in (("base", "intro_sha256"), ("loop", "loop_sha256")):
            k = item[role]
            check(k not in pairs and rows[k]["source_sha256"] == item[digest], "pair index")
            pairs[k] = item["group"] + ":" + role
    for item in src.rows(640, "记录/仅供对照的界面层"):
        k = item["identity"]
        check(k not in panel and rows[k]["source_sha256"] == item["sha256"] and item["standalone"] == "False",
              "panel index")
        panel[k] = item["kind"]
    check(len(pairs) == 618 and len(panel) == 92 and pairs.keys().isdisjoint(panel), "panels")
    return pairs, panel


def sources(src, cuts, blocked):
    rows = index(src.rows(633, "INDEX"), "identity")
    names = index(list(rows.values()), "name")
    native = index(src.rows(640, "记录/原生416来源"), "identity")
    check(len(rows) == 7801 and cuts.keys() <= names.keys() and
          native.keys() == {k for k, x in rows.items() if x["dims"] == "416x232"}, "scope")
    other = index(src.rows(640, "记录/原生尺寸去向") + src.rows(640, "记录/界面与光效去向"), "identity")
    special = index(src.rows(640, "记录/提示与尾卡") + src.rows(640, "记录/其余未定位"), "identity")
    context = index(src.rows(632, "FILES"), "identity")
    audio = index(src.rows(635, "TRACKS"), "identity")
    sites = defaultdict(set)
    for layer in src.rows(320, "LAYERS"):
        if layer["identity"]:
            sites[layer["identity"]].add(layer["event"])
    pairs, panel = views(src, rows)
    opacity = layer_checks(src, native, sites)
    aliases = alias_map(rows, cuts, sites)
    targets = {}
    entries, pending = [], []
    for k, x in rows.items():
        cut = cuts.get(x["name"])
        if cut:
            check(x["source_sha256"] == cut["source_sha256"] and x["frames"] == cut["frames"] and
                  x["dims"] == cut["dims"].split("/")[0] and x["frame_sequence"] == cut["frame_sequence"],
                  "source mismatch")
            if cut["batch"] != "old13":
                check(not x["restriction"] and x["owner"] not in blocked and x["dims"] != "512x288",
                      "held material " + k)
            targets[k] = cut
        if k in other:
            y = other[k]
            check(y["source_sha256"] == x["source_sha256"] and y["sequence"] == x["frame_sequence"]
                  and (y["disposition"] == "SHOWN") == bool(cut), "decision mismatch")
        if k in context:
            check(x["source_sha256"] == context[k]["sha256"] and not cut, "event source")
        if k in audio:
            check(x["source_sha256"] == audio[k]["sha256"] and int(audio[k]["nonzero"]) > 0
                  and audio[k]["silent_material"] == "False" and not cut, "audio")
    for k, x in rows.items():
        canonical, relation = aliases.get(k, (k, ""))
        dest = targets.get(canonical)
        same_file = relation == "IDENTICAL_MP4"
        alpha_state = ""
        if k in native and relation:
            alpha_state = ("SAME" if native[k]["alpha_sha256"] == native[canonical]["alpha_sha256"]
                           else "DISTINCT_RETAIN_BOTH")
        upstream = native.get(k, {}).get("material_state", "")
        if upstream in ("IN_MATERIAL", "REFERENCE_ONLY"):
            check(dest and dest["id"] == native[k]["catalogue_id"], "lost prior mapping")
        status = x["status"]
        if k in targets:
            role = "FIRST_REFERENCE" if dest["batch"] == "old13" else "CURRENT_MATERIAL"
        elif k in pairs or k in panel:
            role = "COMPARISON_ONLY" if k in pairs else "INTERFACE_ONLY"
        elif k in native:
            role = "PREVIEW_LINK_ONLY" if dest else "416_" + upstream
        elif k in other:
            role = "OTHER_" + other[k]["disposition"]
        else:
            role = status
        record = dict(identity=k, owner=x["owner"], name=x["name"], size=x["dims"], frames=x["frames"],
                      path=x["path"], source_sha256=x["source_sha256"], binding=x["hash_binding"],
                      disposition=role, owner_limit=x["restriction"], prior_state=upstream or status,
                      cut_id=targets.get(k, {}).get("id", ""), preview_target=canonical if relation else "",
                      relation=relation, alpha=alpha_state, identical_preview_bytes=same_file, merge_sources=False,
                      target_cut=dest["id"] if dest else "", target_start=dest["first"] if dest else "",
                      pair=pairs.get(k, ""), panel=panel.get(k, ""), named_in_320=len(sites.get(k, ())),
                      special=special.get(k, {}).get("action") or special.get(k, {}).get("v630_action", ""),
                      context=context.get(k, {}).get("action", ""), sound=audio.get(k, {}).get("disposition", ""),
                      event_credit=False, new_approval=False, render=False)
        entries.append(record)
        if x["hash_binding"] == "MEASURED" and k not in other:
            reason = {"CHECK_CONTEXT": "CHECK_EVENT_LAYER" if sites.get(k) else "CHECK_OTHER_PARENT",
                      "NO_DIRECT_EDGE": "NO_DIRECT_EDGE", "CHECK_AUDIO": "NONZERO_AUDIO",
                      "MATCH_OTHER_PICTURE": "REFERENCE_ONLY", "MATCH_PRIOR_PICTURE": "REFERENCE_ONLY"}[status]
            pending.append(dict(identity=k, owner=x["owner"], name=x["name"], size=x["dims"], frames=x["frames"],
                                check=reason, evidence=record["sound"] or record["relation"],
                                peer=record["preview_target"], linked=record["target_cut"],
                                events="|".join(sorted(sites.get(k, ()))), render=False))
    check(len(other) == 1493 and len(pending) == 1084 and len(audio) == 33 and len(context) == 799, "queues")
    return entries, opacity, pending


def guard_events(src):
    events = index(src.rows(640, "记录/事件条件2966项"), "event")
    families = index(src.rows(640, "记录/系列116项"), "family")
    check(len(events) == 2966 and len(families) == 116 and
          all(x["render_allowed"] == x["timing_approved"] == "False" for x in events.values()), "event gates")
    main = [x for x in src.rows(639, "TAILS") if x["model"] != "projected"]
    effects = index(src.rows(641, "WINDOWS"), "event")
    risks = index(src.rows(641, "RECHECK"), "event")
    check(len(main) == len({(x["event"], x["request"]) for x in main}) == 266 and
          len(effects) == 48 and {x["event"] for x in main} <= events.keys(), "checks")
    signals = defaultdict(Counter)
    for x in main:
        if int(x["parent_nonzero"]) > 0:
            signals[x["event"]][x["bus"]] += 1
    out = []
    for k in sorted(events.keys() | effects.keys()):
        event = events.get(k, {})
        host = effects.get(k, {})
        out.append(dict(event=k, scope="EVENT_MATRIX" if event else "OTHER_EFFECT_SITE",
                        condition=event.get("condition", ""), issue=event.get("issue", ""),
                        voice_past_parent=signals[k]["VOICE"], se_past_parent=signals[k]["SE"],
                        layer_key=host.get("host", ""), evidence=host.get("evidence", ""),
                        blocker=risks.get(k, {}).get("constraint", ""), render=False, approved=False))
    return out, Counter(x["disposition"] for x in families.values())


def run(root, mode):
    src = fx.w.base.captions.Sources(root, PINS)
    holds = src.rows(640, "暂缓与隔离")
    check(len(holds) == 16 and {x["family"] for x in holds if x["status"] == "QUARANTINED"}
          == policy.QUARANTINE, "hold scope")
    blocked = policy.BANNED | {x["family"] for x in holds}
    products = src.rows(640, "复看文件")
    groups = catalog(products, blocked)
    cuts, material = material_groups(src, products)
    entries, opacity, pending = sources(src, cuts, blocked)
    aliases = [x for x in entries if x["relation"]]
    events, families = guard_events(src)
    segments = Counter()
    for item in material:
        segments[item["collection"]] += item["segments"]
    stats = dict(version=642, pins=PINS, groups=len(groups), files=len(products),
                 kind=Counter(x["kind"] for x in groups), one_pass=sum(x["frames"] for x in groups),
                 material=Counter(x["collection"] for x in material),
                 material_segments=segments,
                 identities=len(entries), source_sha256_rows=sum(bool(x["source_sha256"]) for x in entries),
                 unique_known_mp4=len({x["source_sha256"] for x in entries if x["source_sha256"]}),
                 by_disposition=Counter(x["disposition"] for x in entries),
                 alias=Counter(x["relation"] for x in aliases), comparison_overlaps=sum(
                     bool(x["cut_id"] and x["pair"]) for x in entries),
                 opacity_groups=len({x["preview_sha256"] for x in opacity}),
                 other_dimensions_remaining=Counter(x["check"] for x in pending), family_baseline=families,
                 events=Counter(x["scope"] for x in events),
                 signals={key: sum(x[key] for x in events) for key in ("voice_past_parent", "se_past_parent")},
                 story_416_first=True, material_required=True, silent_single_file=True,
                 with_bgm=False, exhausted=False, render=False, uploaded=False, human_approval_added=False)
    check(stats["kind"] == {"story": 4, "gameplay_effect": 4, "trial": 1, "material": 137}
          and stats["one_pass"] == 318141 and stats["files"] == 164 and stats["comparison_overlaps"] == 298
          and stats["source_sha256_rows"] == 6685 and stats["unique_known_mp4"] == 6307
          and stats["events"] == {"EVENT_MATRIX": 2966, "OTHER_EFFECT_SITE": 5}
          and segments == {"FIRST_REFERENCE": 129, "SECOND_CURRENT": 2827}
          and stats["alias"] == {"IDENTICAL_MP4": 378, "PICTURE_ONLY": 2}
          and stats["signals"] == {"voice_past_parent": 39, "se_past_parent": 170}, "reconcile")
    fx.w.z.publish(root, OUT, mode, stats, {"GROUPS": groups, "MATERIAL": material, "SOURCES": entries,
                                           "PREVIEW_ALIASES": aliases, "OPACITY": opacity,
                                           "OTHER_QUEUE": pending, "EVENT_CHECKS": events})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = cli.parse_args()
    run(args.root.resolve(strict=True), args.mode)
