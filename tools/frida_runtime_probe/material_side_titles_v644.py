"""Two silent vertical material reels using existing local previews, no story or trigger claim."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import material_desk_v640 as old
from . import slot_plate_event_bounds_v643 as intervals

w, v, base, check, index = old.w, old.v, old.base, old.check, old.m.index
PINS = {**intervals.PINS, 618: old.t.PINS[618],
        643: (intervals.OUT, "4F100CFE9426A88834111BBE89236C44B018AC7094B0F98BF4915279B68FF42D")}
TABLE = "记录/传闻副屏来源"
ANCHORS = "记录/传闻副屏定位"
LEDGER = "记录/传闻副屏去向"
QA = "记录/传闻副屏验片"
SIZE = "192x320"
META = {
    "M175": ("ac1201+ac1202+ac1203+ac1205+ac1206+ac6002", 38, 3846,
             "传闻与天音姐妹【竖屏待机与标题】",
             "从绝交阶梯和口寄神社开始，看猫头鹰、记忆博物馆和万年樱的副屏，再看天音姐妹。白、红、烟花三种标题可按时间点对照。"),
    "M176": ("ac1204", 26, 2339, "孤身一人的尽头【副屏待机与转场】",
             "把同一场景的待机变化放在一起。相同画面只看一次，最后是两段各半秒的转场层；单看很暗，保留原样。"),
}
FAMILIES = set("+".join(x[0] for x in META.values()).split("+"))


def stem(k):
    family, _, _, title, _ = META[k]
    return k+"_"+title+"_"+family.split("+")[0]+("等" if "+" in family else "")


def order():
    # Match the editorial colour order of the horizontal title collection M145.
    # These are named inventory entries, not an arithmetic CRI lookup or selector order.
    result = defaultdict(list)

    def chapter(key, label, *names):
        result[key].append((label, names))

    for f, title, first, pattern in [
        ("ac1201", "绝交阶梯", "taiki", "taiki_{}"),
        ("ac1202", "口寄神社", "002_c01", "002_c02_{}"),
        ("ac1203", "猫头鹰", "001", "0{:02d}_title_{}"),
        ("ac1205", "记忆博物馆", "taiki", "taitoru_{}"),
    ]:
        sub = f+"_sub_"
        chapter("M175", title+" · 待机", sub+first)
        for i, (color, caption) in enumerate([("wht", "白"), ("red", "红"), ("hnb", "烟花")], 2):
            name = sub+(pattern.format(i, color) if f == "ac1203" else pattern.format(color))
            chapter("M175", title+" · "+caption, name, name+"_LP")
    chapter("M175", "万年樱 · 底层", "ac1206_sub_01_LP")
    chapter("M175", "万年樱 · 标题", "ac1206_sub_tx_title", "ac1206_sub_tx_title_LP")
    name = "ac6002_at_hat_battle_amane_title"
    chapter("M175", "天音姐妹 · 开场", name+"_sub_lev")
    for suffix, caption in (("", "白"), ("_red", "红"), ("_hanabi", "烟花")):
        panel = name+suffix+"_sub"
        chapter("M175", "天音姐妹 · "+caption, panel, panel+"_lp")
    for i, code in enumerate(("001", "002_003_004", "005", "006", "007", "008", "009",
                              "010", "011", "012", "014", "015", "016"), 1):
        name = "ac1204_sub_taiki_"+code
        parts = (name,) if code in {"001", "014"} else (name, name+"_LP")
        chapter("M176", f"待机变化 {i:02}", *parts)
    chapter("M176", "暗转层", "ac1204_sub_EF_fade")
    chapter("M176", "白色转场层", "ac1204_sub_EF_fade_wht")
    return result


def gate(x, group, sites, held):
    owner = x["owner"]
    check(owner in META[group][0].split("+") and x["name"].startswith(owner+"_") and x["dims"] == SIZE
          and x["status"] == "CHECK_CONTEXT" and x["identity"] == x["canonical"] and x["audio"] == "ABSENT"
          and not x["prior"] and not x["restriction"] and x["hash_binding"] == "MEASURED"
          and x["approved"] == x["event_credit"] == "False" and x["serifu"] == "no" and not x["failure"]
          and x["named_hits"] == "1" and x["hosts"] and not w.z.restriction(
              owner, [x["hosts"]] + [y["family"] for y in sites], held), "not independent material")
    check(int(x["pictures"]) > 1 or (x["name"] == "ac1204_sub_EF_fade" and x["frames"] == "15"
          and x["pictures"] == "1"), "unaccounted still")
    base.require_schedulable(owner)
    for y in sites:
        check(y["size"] == SIZE and y["name"] == x["name"] and y["host"] == x["hosts"]
              and y["family"] == owner and y["source_sha256"] == x["source_sha256"]
              and y["caller_held"] == "False" and y["source_frames"] == x["frames"]
              and y["layout"] == x["frames"] and y["role"] == "primary"
              and y["calls"] == y["past_cut"] == y["past_parent"] == "0", "subdisplay site")


def plan(root):
    src = base.captions.Sources(root, PINS)
    pending = index([x for x in src.rows(642, "OTHER_QUEUE") if x["size"] == SIZE and
                     x["owner"] in FAMILIES], "identity")
    selected = index([x for x in src.rows(633, "OTHER") if x["identity"] in pending], "name")
    held = index(src.rows(640, base.HOLDS), "family")
    positions = defaultdict(list)
    for row in src.rows(643, "POSITIONS"):
        if row["size"] == SIZE:
            positions[row["identity"]].append(row)
    check(len(pending) == len(selected) == 66 and len(positions) == 34 and
          sum(map(len, positions.values())) == 170, "changed queue")
    seen = {w.z.key(x) for x in src.rows(640, base.CUTS)}
    check(len(seen) == 2956, "old catalogue")
    hashes = {x["source_sha256"] for x in src.rows(640, base.CUTS)}
    panels = {x["sequence"] for x in src.rows(640, old.PANEL_INDEX)}
    chapters, edits = [], []
    for group, items in order().items():
        pos = count = 0
        for label, names in items:
            chapters.append(dict(group=group, first=pos, heading=label, stamp=v.stamp(pos)))
            for name in names:
                x = selected[name]
                key = x["identity"]
                sites = positions.get(key, [])
                gate(x, group, sites, held)
                check(pending[key]["check"] == ("CHECK_EVENT_LAYER" if sites else "CHECK_OTHER_PARENT")
                      and w.z.key(x) not in seen and x["source_sha256"] not in hashes
                      and x["frame_sequence"] not in panels, "duplicated or stale material")
                length = int(x["frames"])
                edits.append(dict(group=group, heading=label, name=name, identity=key, frames=length,
                                  start_frame=pos, end_exclusive=pos+length, path=x["path"], sha256=x["source_sha256"],
                                  dims=SIZE, audio=x["audio"], sequence=x["frame_sequence"], payload=x["payload_sequence"],
                                  extra=x["extra"], host=x["hosts"], layer_sites=len(sites),
                                  evidence="NAMED_AND_PLACED" if sites else "NAMED_HOST_ONLY",
                                  event_credit=False, standalone_story=False, approved=False))
                hashes.add(x["source_sha256"])
                seen.add(w.z.key(x))
                pos += length
                count += 1
        check((count, pos) == META[group][1:3], (group, count, pos))
    by_id = index(edits, "identity")
    check(len(seen) == 3020 and len({x["extra"] for x in edits}) == 1, "same codec configuration")
    decisions = []
    for key, x in pending.items():
        dest = key
        if key not in by_id:
            dest = x["peer"]
            check((key, dest) in {("main:2864", "main:2865"), ("main:2870", "main:2845")} and
                  x["check"] == "REFERENCE_ONLY", "unknown alias")
            alias = selected[x["name"]]
            v.check(Path(alias["path"]), by_id[dest]["sha256"])
            check(alias["source_sha256"] == by_id[dest]["sha256"] and
                  alias["frame_sequence"] == by_id[dest]["sequence"], "alias hash")
        y = by_id[dest]
        decisions.append(dict(identity=key, name=x["name"], owner=x["owner"], size=SIZE, frames=x["frames"],
                              before=x["check"], action="SHOWN" if dest == key else "IDENTICAL_MP4",
                              canonical=dest, group=y["group"], first=y["start_frame"], source_sha256=y["sha256"],
                              events=x["events"], event_credit=False, new_approval=False))
    check(Counter(x["action"] for x in decisions) == {"SHOWN": 64, "IDENTICAL_MP4": 2}, "delta")
    return src, edits, {TABLE: edits, ANCHORS: chapters, LEDGER: decisions}


def produce(stage, parts, write):
    products = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for key in META:
            batch = [x for x in parts if x["group"] == key]
            scans = dict(zip((x["identity"] for x in batch), pool.map(w.source_images, batch), strict=True))
            path = stage/"MATERIAL"/(stem(key)+".mp4")
            if write:
                v.remux(path, batch)
            item = w.verify_media(path, batch, scans)
            print(key, item["frames"], item["sha256"], flush=True)
            products.append(item)
    return products
