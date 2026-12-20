"""M151: a material-only comparison from verified local MP4s, not an event schedule."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np

from . import audit_native416_pending_mana_audio as mana
from . import slot_desk_v630 as desk

v, m, base, check, s = desk.v, desk.m, desk.base, desk.check, desk.s
PINS = {n: desk.PINS[n] for n in (308, 320, 493, 500, 618)}
PINS[630] = (desk.OUT.as_posix(), "C05F1893B6C8E5F224BE3D63A8803A873652DF8CBAC5C5BED53DE15214403209")
KEY = "M151"
TITLE = "从机会到胜利【字样、星光与 END 尾卡】"
STEM = KEY+"_"+TITLE+"_ac8005等"
FAMILY = "ac8005+ac7118"
DESC = ("先看 CC 和 CHANCE 各自怎样弹出，再看它们配上红、蓝星光的样子。接着是「発展」「調整屋」"
        "「激アツ」、魔法挑战和金色 WIN。片尾收一张角色资料的粉色 END 卡。")
CHAPTERS = (
    (1777, "CC · 单层", "ac8005_no_bg_cc"), (1764, "CC · 红色星光", "ac8005_ef_cc"),
    (1779, "CHANCE · 单层", "ac8005_no_bg_chance"), (1766, "CHANCE · 蓝色星光", "ac8005_ef_chance"),
    (1785, "发展", "ac8005_no_bg_hat"), (1789, "调整屋", "ac8005_no_bg_zen"),
    (1783, "激热", "ac8005_no_bg_gekiatu"), (1781, "魔法挑战", "ac8005_no_bg_cz"),
    (1787, "胜利", "ac8005_no_bg_win"), (1352, "角色资料 · END", "ac7118_at_ch_profile_end"))
LOOPS = {1778:1777, 1780:1779, 1782:1781, 1784:1783, 1786:1785, 1788:1787, 1790:1789}
REFERENCES = {1765:1764, 1767:1766, 1354:1352, 1355:1354, **LOOPS}
INCLUDED = {i for i, _, _ in CHAPTERS}
SEC = "记录/提示与尾卡"
JUMP = "记录/提示与尾卡定位"
EVENTS = ("ac0102_001", "ac0102_002", "ac0102_009", "ac0202_001", "ac4908_014")
REASON = {"ac0102": "抓娃娃机蓝红入口分开；缺完整对白请求清单，不作为背景循环。",
          "ac0202": "购物镜头114帧，父切点180帧。剩余66帧的持留或循环未证实。",
          "ac4908": "驾驶镜头与追加图层、第二轨、停止条件相关；不复用M112/U207作为单独剧情。"}


def context(src):
    # A missing local cue is not evidence that a shot is a free-standing silent material.
    inventory = src.rows(630, "记录/素材与场景待判")
    silent = [x for x in inventory if x["voice"] == x["se"] == "0"]
    check(len(silent) == 10 and {x["events"] for x in silent} == set(EVENTS)
          and all(x["context"] == "NO_LOCAL_VOICE_OR_SE" for x in silent), "scope")
    data = m.index(src.rows(630, "记录/事件条件2966项"), "event")
    selected, rows = set(), []
    for event, total, frames in zip(EVENTS, (9,9,9,22,36), (45,45,45,114,240), strict=True):
        info = data[event]
        family = info["family"]
        primary = s.one(src.rows(320,"CUTS"), event=event, role="primary")
        pieces = [x for x in silent if x["events"] == event]
        check(sum(int(z["frames"]) for z in pieces) == frames and
              info["timing_approved"] == info["render_allowed"] == "False", "silent film?")
        for x in pieces:
            v.check(Path(x["path"]),x["mp4_sha256"])
            z = s.one(src.rows(320, "LAYERS"), event=event, identity=x["identity"])
            check(x["name"] == z["source"] and x["frames"] == z["source_frames"] and not x["catalogue_id"],
                  "source mismatch")
        if event == "ac0202_001":
            check(int(primary["cut_frames"])-frames == 66 and info["condition"] == "CLOCK", event)
        if event == "ac4908_014":
            check(info["issue"] == "OVERLAY|SECONDARY|STOP" and info["in_material"] == "2", event)
        if family == "ac0102":
            check(info["condition"] == "NO_COMPLETE_CUE_SET", event)
        evidence = []
        for z in src.rows(493,"SELECTORS"):
            if z["family"] != family:
                continue
            cells = [x.split(":") for x in z["assignments"].split("|")]
            if event not in (e for _,e in cells):
                continue
            pos, = [k for k,e in cells if e == event]
            neighbours = [e for _,e in cells if e != event and int(data[e]["voice"]) > 0]
            check(neighbours and z["render_allowed"] == "False", "unproved silent branch")
            if family == "ac0102":
                expected = ["ac0102_008","ac0102_009"] if event.endswith("_009") else ["ac0102_001","ac0102_002"]
                check([e for _,e in cells][:2] == expected, "crossed crane entries")
            selected.add((family,z["row"]))
            evidence.append(z["row"]+":"+pos)
            rows.append(dict(event=event, selector_row=z["row"], position=pos, assignments=z["assignments"],
                             voice_neighbours="|".join(neighbours), sources="|".join(p["identity"] for p in pieces),
                             primary_frames=primary["cut_frames"], primary_hash=primary["sha256"],
                             reason=REASON[family], standalone=False, production=False))
        check(len(evidence) == total and set(evidence) == set(info["selectors"].split("|")), event)
    check(len(selected) == 76 and len(rows) == 85, "overlapping event visits")
    return rows


def gate(x, raw, held):
    k = x["identity"]
    base.require_schedulable(x["owner"])
    check(x["owner"] in ("ac7118","ac8005") and x["owner"] not in held and not x["events"]
          and not x["catalogue_id"] and x["material_state"] == "OUTSIDE_PENDING_MATRIX"
          and x["embedded"] == "NOT_AUDITED" and x["story_credit"] == x["render_allowed"] == "False",
          "material scope")
    check(all(x[field] == raw[field] for field in ("name", "frames", "identity", "owner", "alpha_sha256",
                                                  "visual_sha256", "mp4_sha256", "path"))
          and raw["disposition"] == x["source_decision"] and not raw["selected_event"]
          and not json.loads(raw["type3"]) and not json.loads(raw["same_usm_selected"])
          and raw["recovered_parent"] == "False" and Path(x["path"]).stem == x["name"], k)
    check(json.loads(raw["hosts"]) == (["ac7118_at_ch_profile_end_uichan"] if k=="patch:1355" else []),
          "unexpected placement")
    check(json.loads(raw["same_usm"]) == {"patch:1764":["ac8005_ef_cc_lp"],
          "patch:1765":["ac8005_ef_cc"]}.get(k, []), "unexpected alias")


def variants(k, frames, other, exact):
    ref = REFERENCES[k]
    check(bool(exact) == (k == 1765), "unconfirmed duplicate")
    if k == 1765:
        check(np.array_equal(frames, other), "different image")
        return "EXACT_ALIAS", 0.0
    if k == 1767:
        # Keep distinct files; their matching title and similar moving background need not be viewed twice.
        rho = float(np.corrcoef(frames[::2,::2,::2].flatten(),other[::2,::2,::2].flatten())[0,1])
        check(.96 < rho < 1 and not np.array_equal(frames, other), "CHANCE motion")
        return "ALT_SPARKLE_RETAIN_SOURCE", round(rho,6)
    if k == 1354:
        def letters(movie):
            y = np.where(movie[0,50:185,125:285] < 218)[0]
            check(len(y)>0, "missing END")
            return int(y.min())+50, int(y.max())+50
        check((letters(other),letters(frames)) == ((100,133),(132,165)), "END layout")
        return "END_VERTICAL_OFFSET_PX", 32.0
    change = float(np.abs(frames.astype("i2")-frames[0]).mean((1,2)).max())
    check(change < 1.0 and (ref == 1354 or len(frames)==len(other)==75), "unexpected motion in hold")
    return "STILL_HOLD_NOT_ALIAS", round(change,6)


def plan(root):
    src = base.captions.Sources(root,PINS)
    old = src.rows(630,base.SOURCES)
    outside = [z for z in old if z["material_state"] == "OUTSIDE_PENDING_MATRIX"]
    unplaced = {int(x["identity"].split(":")[1]): x for x in outside if
                x["source_decision"] != "NAMED_EDGE_ONLY_NOT_A_TIMELINE"}
    check(len(outside) == 393 and len(unplaced) == 21 and set(unplaced) == INCLUDED | set(REFERENCES)
          and not INCLUDED & REFERENCES.keys(), "check all out-of-matrix records")
    check(not ({x["identity"] for x in src.rows(500, "SOURCES")} &
               {x["identity"] for x in unplaced.values()}), "overlap with earlier matrix")
    plane = s.prior.audit.plane
    packs, db = plane.geo.pictures(root,{})
    held = {x["family"] for x in src.rows(630,base.HOLDS)} | s.prior.desk.ledger.BANNED
    known = {(int(x["frames"]),x["frame_sequence"]) for x in src.rows(630,base.CUTS)
             if x["dims"]=="416x232/yuv420p"}
    historic = {db[x["identity"]]["color_sha256"] for x in old if x["catalogue_id"]}

    def audit(i):
        x = unplaced[i]
        k = f"patch:{i}"
        raw = db[k]
        gate(x,raw,held)
        check(x["identity"] == k and raw["color_sha256"] not in historic, "prior color")
        n = int(x["frames"])
        scan = v.inspect(dict(x,frames=n))
        drift = mana.mp4(Path(x["path"]).read_bytes(),n,False)
        check((n,scan["frame_sequence"]) not in known and scan["source_audio"]=="absent", k)
        _, stats = plane.inspect(packs,dict(raw,sfa_packets=0))
        check(stats["sha256"] == raw["raw_sha256"] and stats["ignored_sfa_packets"] == 0
              and stats["blank"] == 0 and stats["frames"] == n and
              (stats["partial"] if i>=1777 else stats["opaque"]) == n, "unexpected plane")
        return dict(x, **{k:stats[k] for k in ("pairs","sha_pairs","alpha_min","alpha_max","opaque","partial")},
                    raw_sha256=raw["raw_sha256"], embedded_packets=0, frame_sequence=scan["frame_sequence"],
                    mdhd_excess_ticks=drift), scan, desk.md.gray(x)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip(unplaced,pool.map(audit,unplaced),strict=True))
    for field in ("raw_sha256","sha_pairs","frame_sequence","mp4_sha256"):
        check(len({z[0][field] for z in results.values()})==20, field)
    decisions, parts, scans, jumps, cursor = [], [], {}, [], 0
    for i, (x, scan, gray) in results.items():
        ref = REFERENCES.get(i)
        reason, measure = "MATERIAL", ""
        if ref:
            other = results[ref]
            exact = all(x[field] == other[0][field] for field in
                        ("raw_sha256","sha_pairs","mp4_sha256","frame_sequence"))
            reason, measure = variants(i,gray,other[2],exact)
        decisions.append(dict(x, action=reason, ref=f"patch:{ref}" if ref else "",
                              measurement=measure, group=KEY if i in INCLUDED else "", event_credit=False))
        scans[x["identity"]] = scan
    for i, label, name in CHAPTERS:
        x = unplaced[i]
        n = int(x["frames"])
        check(name == x["name"] and n == (90 if i == 1352 else 75), name)
        parts.append(dict(x, frames=n, start_frame=cursor, end_exclusive=cursor+n,
                          sequence=scans[x["identity"]]["frame_sequence"], chapter=label))
        jumps.append(dict(heading=label, start=cursor, stamp=v.stamp(cursor)))
        cursor += n
    check(cursor==765 and Counter(x["action"] for x in decisions) ==
          dict(MATERIAL=10, EXACT_ALIAS=1, STILL_HOLD_NOT_ALIAS=8, ALT_SPARKLE_RETAIN_SOURCE=1,
               END_VERTICAL_OFFSET_PX=1), "triage")
    return src, scans, parts, {SEC: decisions, JUMP: jumps, "记录/无本段调用的路线": context(src)}
