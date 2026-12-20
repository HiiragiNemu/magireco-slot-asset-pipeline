"""v613: inventory and lossless catalogues of existing silent, native videos only.

The selector is evidence of membership, NOT a timeline. Nothing here authorizes
audience rendering. Input receipts, original MP4s and prior collections are read-only.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

from .numbered_story_policy import require_schedulable

PINS = {
    308: ("native416_source_bindings_v308_20261212", "A600596FF06D9633FDBC2C2D378A69D32864233DDD159AF6F80A5B622A47BF72"),
    452: ("ac5102_selection_audit_v452_20261216", "9D2F2779A6B13DFFEF3417B852C2B9A82B357FD363EC555A2AF0D004B1B78777"),
    493: ("native416_pending_source_matrix_v493_20261216", "894E75CF810599414CB086D1957C591E4658BEE282F8729108C84A509F0C9E6A"),
    610: ("native416_review_priority_v610_20261217", "0F6A8EFC192CA59E89D6220A4AEE8A319280F42991D86D7FEADCD9B94E365DFD"),
    612: ("B站重投准备_v612_20261217", "38A7AAADB44666A1F45A3EF53CF71EFBB2601F56E6D42586F5FF66D496A95169"),
}
OUT = Path("manual_review_native416_authoritative_longforms/01_纯素材增量_v613_20261220")
TITLES = {
    "ac0916": "八位魔法少女的变身与定格动作",
    "ac5102": "从拉杆到第三停【瞄准与逆押演出】",
    "ac2101": "环彩羽的瞄准演出【四种变化】",
    "ac0905": "魔法阵逐级变化【两套演出】",
    "ac4906": "Magius 徽记与五组角色演出【补遗】",
    "ac4909": "灯花与瀑布【引导与结果演出】",
    "ac0504": "放映机、暗转与胜利特效",
    "ac7211": "战斗标题【白色、红色与烟花】",
}
COUNTS = dict(zip(TITLES, (24, 124, 8, 22, 20, 30, 28, 6), strict=True))
EXTRA = "SHA256:010ae00d17a36eb95a7dde74179112b5de08ffe07cda062446e09dc2799745a2"
EXCLUDED = {"ac0931", "ac6003", "ac6004", "ac6005", "ac0921", "ac4901", "ac7204"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest().upper()


def check(path, expected):
    require(sha(path) == expected, f"Hash mismatch: {path}")
    return path


def read_manifest(path):
    return {name: h for h, name in (s.split("  ", 1) for s in path.read_text("utf-8-sig").splitlines() if s)}


def tables(root):
    indices = {}
    for version, (directory, pin) in PINS.items():
        indices[version] = read_manifest(check(root / directory / "SHA256SUMS.txt", pin))

    def resolve(version, name):
        return check(root / PINS[version][0] / name, indices[version][name])

    def rows(version, name):
        with resolve(version, name + ".csv").open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    old = rows(612, "记录/停用包装_31项仅索引")
    posted = rows(612, "记录/纯素材来源对照_1220项")
    proofs = json.loads(resolve(612, "记录/核对回执.json").read_bytes())["原始证据"]
    prior = defaultdict(list)
    for row in old:
        p = Path(row["本地原文件"]).with_name("material_collection_manifest.json")
        entry = json.loads(check(p, proofs[str(p)]).read_bytes())
        require(entry["output_sha256"] == row["文件SHA256"] and entry["technical_qa_status"] == "passed", p)
        for part in entry["sources"]:
            prior[part["source_sha256"]].append(row["标题"])
    skip = {q["源文件SHA256"]: q["编号"] for q in posted}
    require((len(old), len(prior), len(skip)) == (31, 451, 1220) and prior.keys().isdisjoint(skip), "v612 counts")
    return rows, prior, skip


def scope(family, status):
    require_schedulable(family)
    require(family in TITLES and family not in EXCLUDED, family)
    require(status in ("AUDIENCE_CODE_AUDIT", "CLASSIFICATION_PENDING"), f"{family}: {status}")


def reason(x, skip, event_order):
    if x["mp4_sha256"] in skip:
        return "ALREADY_CATALOGUED:" + skip[x["mp4_sha256"]]
    if x["owner"] == "ac7211" and not x["name"].startswith("ac7211_title_"):
        return "NOT_TITLE_CARD_ORIGIN_UNVERIFIED"
    if not x["events"]:
        return "NO_PLACEMENT"
    if not set(x["events"].split("|")).intersection(event_order):
        return "CROSS_FAMILY_ONLY"
    return ""


def ranks(family, clips):
    # Explicit browsing orders: these are alternatives, not successive game states.
    if family == "ac0916":
        roles = "iroha yatiyo turuno sana ferisia kuroe homura madoka".split()
        def role(x):
            name = x["name"]
            return roles.index(name.split("_")[2]), 0 if "_hensin_" in name else 2 if "_lp" in name else 1
        require(len(set(map(role, clips))) == 24, "missing a transformation, pose or hold")
        return sorted(clips, key=role)
    if family == "ac0905":
        keys = [a.replace("*", size) for size in "SL" for a in
                "SU0_* SU0_*_lp SU0_SU1_* SU1_* SU1_*_lp SU2_* SU2_*_lp SU0_SU3_* SU1_SU3_* SU2_SU3_* SU3_*".split()]
        prefix = "ac0905_"
    elif family == "ac2101":
        keys = [size + end for size in ("S", "M", "L", "kakutei") for end in ("", "_LP")]
        prefix = "ac2101_cz1_iroha_nerae_"
    elif family in ("ac4906", "ac4909"):
        roles = "amanes mifuyu uwatsuru tokanemu holymami".split()
        if family == "ac4906":
            prefix = "ac4906_at_magius_zen_"
            keys = "wht_3on wht_3off red_lev red_lev_LP red_1on red_1on_LP red_2on red_2on_LP red_3on red_3off".split()
            keys += ["hat_" + name + end for name in roles for end in ("", "_LP")]
        else:
            prefix = "ac4909_AT_majo_yudo_"
            keys = "donyu donyu_02_LP toka_donyu toka_donyu_02 toka_donyu_02_LP waterfall_LP".split()
            states = "chara 1on_S 1on_M 1on_L 3on_uwanose 3on_hatten 3on_win".split() + ["3on_" + s for s in roles]
            keys += [name + end for name in states for end in ("", "_LP")]
    elif family == "ac7211":
        prefix = "ac7211_title_"
        keys = [color + suffix for color in ("wht", "red", "hanabi") for suffix in ("_02_nml_01", "_04_nml_02_LP")]
    else:
        require(family in ("ac0504", "ac5102"), family)
        return sorted(clips, key=lambda x: (x["event_rank"], x["first"], x["order"], x["name"].lower()))
    require({prefix + k for k in keys} == {x["name"] for x in clips}, family)
    return sorted(clips, key=lambda x: keys.index(x["name"].removeprefix(prefix)))


def plan(root):
    rows, prior, skip = tables(root)
    status = {x["family"]: x["status"] for x in rows(610, "FAMILY_SCOPE")}
    names = {x["identity"]: x for x in rows(308, "ALL_SOURCES")}
    orders = defaultdict(dict)
    for row in rows(493, "SELECTORS"):
        e = orders[row["family"]]
        for pair in row["assignments"].split("|"):
            event = pair.partition(":")[2]
            if event:
                e.setdefault(event, (len(e), row["row"]))
    by_event = {(x["event"], source) for x in rows(493, "EVENTS") for source in x["sources"].split("|")}
    placements = defaultdict(list)
    for x in rows(452, "FIRST_CYCLE_LAYERS"):
        if (x["width"], x["height"]) == ("416", "232"):
            placements[x["source"], x["event"]].append(x)
    native = {x["identity"]: x for x in rows(452, "NATIVE_SOURCES")}
    groups, held = defaultdict(list), []
    for row in rows(493, "SOURCES"):
        f, key = row["owner"], row["identity"]
        if f not in TITLES:
            continue
        scope(f, status[f])
        current = names[key]
        require(all(row[k] == current[k] for k in ("name", "owner", "mp4_sha256", "visual_sha256"))
                and current["frames"] == row["source_frames"], key)
        h = row["mp4_sha256"]
        x = dict(owner=f, identity=key, name=row["name"], events=row["events"], frames=int(current["frames"]),
                 mp4_sha256=h, visual_sha256=row["visual_sha256"], alpha_sha256=current["alpha_sha256"],
                 path=current["path"], legacy="|".join(prior.get(h, [])))
        why = reason(x, skip, orders[f])
        if why:
            held.append(dict(x, reason=why))
            continue
        evt = min(set(row["events"].split("|")).intersection(orders[f]), key=orders[f].get)
        require((evt, key) in by_event and evt.startswith(f + "_"), (evt, key))
        rank, selector = orders[f][evt]
        x.update(example_event=evt, event_rank=rank, selector_row=selector, first=0, order=0)
        if f == "ac5102":
            original = native[key]
            require(original["visual_sha256"] == row["visual_sha256"] and evt in original["events"].split("|"), key)
            layer = min(placements[key, evt], key=lambda z: (int(z["first"]), int(z["order"])))
            require(layer["visual_sha256"] == x["visual_sha256"] and layer["name"] == x["name"], key)
            x.update(first=int(layer["first"]), order=int(layer["order"]))
        groups[f].append(x)
    require({f: len(a) for f, a in groups.items()} == COUNTS, "source coverage changed")
    ordered = [x for f in TITLES for x in ranks(f, groups[f])]
    require(len({x["identity"] for x in ordered}) == len(ordered), "duplicate identity")
    return ordered, held


def run(*cmd):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(result.returncode == 0 and not result.stderr,
            (cmd[-1], result.returncode, result.stderr.decode(errors="replace")[:700]))
    return result.stdout


def audio_silent(p):
    data = run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", p,
               "-map", "0:a:0", "-f", "s32le", "-")
    require(data and not any(data), f"Embedded audio is not confirmed silent: {p}")


def grid(pts, frames):
    require(sorted(pts) == list(range(0, frames * 512, 512)), "missing, shifted or repeated timestamp")


def probe(path, count, source_hash=None, size=(416, 232), extra=EXTRA):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest().upper()
    if source_hash:
        require(digest == source_hash, f"source changed: {path}")
    meta = json.loads(run("ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,width,height,nb_frames,pix_fmt,r_frame_rate,"
                          "time_base,extradata_hash,start_pts:packet=pts,stream_index,pos,size,flags",
                          "-show_data_hash", "SHA256", "-of", "json", path))
    streams = meta["streams"]
    track_types = [s["codec_type"] for s in streams]
    if source_hash and track_types == ["video", "audio"]:
        audio_silent(path)
    else:
        require(track_types == ["video"], f"unexpected track: {path}")
    v = streams[0]
    required = dict(codec_name="h264", width=size[0], height=size[1], nb_frames=str(count), pix_fmt="yuv420p",
                    r_frame_rate="30/1", time_base="1/15360", start_pts=0)
    if extra is not None:
        required["extradata_hash"] = extra
    require(all(v.get(k) == val for k, val in required.items()), (str(path), v))
    packets = [t for t in meta["packets"] if t["stream_index"] == 0]
    pts = [int(t["pts"]) for t in packets]
    grid(pts, count)
    require("K" in packets[0]["flags"], f"not independently decodable: {path}")
    payload = []
    for t in packets:
        off, size = int(t["pos"]), int(t["size"])
        require(0 <= off < off + size <= len(raw), path)
        payload.append(hashlib.sha256(raw[off:off+size]).digest())
    lines = run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path, "-map", "0:v:0",
                "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-").splitlines()
    frames = [bytes.fromhex(line.rsplit(b",", 1)[1].strip().decode()) for line in lines if line and not line.startswith(b"#")]
    require(len(frames) == count and all(len(h) == 32 for h in frames), f"decode count: {path}")
    return dict(sha256=digest, frame_sequence=chain(frames), payload_sequence=chain(payload), extra=v["extradata_hash"],
                source_audio="zero" if len(streams) == 2 else "absent", pts=pts, images=frames, packets=payload)


def chain(seq):
    return hashlib.sha256(b"".join(seq)).hexdigest().upper()


def inspect(x):
    return probe(Path(x["path"]), x["frames"], x["mp4_sha256"])


def dedup(clips, scans):
    first = {}
    counts = Counter()
    for x in clips:
        scan = scans[x["identity"]]
        for k in ("frame_sequence", "payload_sequence", "source_audio"):
            x[k] = scan[k]
        other = first.setdefault(scan["frame_sequence"], x)
        x["canonical"] = other["identity"]
        x["alias"] = other is not x
        x["alpha_distinct"] = x["alpha_sha256"] != other["alpha_sha256"]
        if x["alias"]:
            x.update(start_frame=other["start_frame"], end_exclusive=other["end_exclusive"], file=other["file"])
        else:
            f = x["owner"]
            x.update(start_frame=counts[f], end_exclusive=counts[f] + x["frames"],
                     file=f"M{101 + list(TITLES).index(f):03d}_{TITLES[f]}_{f}.mp4")
            counts[f] += x["frames"]
    return dict(counts)


def scan(clips):
    with ThreadPoolExecutor(max_workers=5) as pool:
        scans = dict(zip((x["identity"] for x in clips), pool.map(inspect, clips), strict=True))
    totals = dedup(clips, scans)
    require(set(totals) == set(TITLES), "empty product")
    return scans, totals


def cuts(clips):
    lines = ["ffconcat version 1.0"]
    for x in clips:
        path = Path(x["path"]).as_posix()
        require(not any(c in path for c in "'\r\n"), path)
        # Round cumulative boundaries, not clip durations, to avoid sub-frame drift.
        us = lambda frame: (frame * 1000000 + 15) // 30
        delta = us(x["end_exclusive"]) - us(x["start_frame"])
        lines += [f"file '{path}'", f"duration {delta // 1000000}.{delta % 1000000:06}"]
    return "\n".join(lines) + "\n"


def remux(path, clips):
    require(not path.exists(), path)
    scratch = Path("A:/")
    with tempfile.TemporaryDirectory(dir=scratch if scratch.is_dir() else None) as tmp:
        spec = Path(tmp) / "sources.ffconcat"
        spec.write_text(cuts(clips), encoding="utf-8")
        run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-f", "concat", "-safe", "0",
            "-auto_convert", "0", "-i", spec, "-map", "0:v:0", "-an", "-c:v", "copy", "-bsf:v",
            "setts=pts=round(PTS/512)*512:dts=(N-3)*512:duration=512",
            "-video_track_timescale", "15360", "-movflags", "+faststart", "-n", path)


def verify_cuts(out, parts, scans):
    cursor = 0
    for x in parts:
        a, b = x["start_frame"], x["end_exclusive"]
        src = scans[x["identity"]]
        require(a == cursor and b == a + x["frames"], "non-contiguous range")
        require(out["packets"][a:b] == src["packets"], f"modified video payload: {x['name']}")
        require(out["pts"][a:b] == [p + a*512 for p in src["pts"]], f"presentation shift: {x['name']}")
        require(out["images"][a:b] == src["images"], f"changed picture: {x['name']}")
        cursor = b
    require(len(out["images"]) == cursor, "trailing frames")


def products(folder, clips, scans, build):
    result = []
    for f, title in TITLES.items():
        parts = [x for x in clips if x["owner"] == f and not x["alias"]]
        path = folder / "MATERIAL" / parts[0]["file"]
        if build:
            remux(path, parts)
        total = parts[-1]["end_exclusive"]
        out = probe(path, total)
        verify_cuts(out, parts, scans)
        result.append(dict(family=f, title=title, file=path.name, frames=total, seconds=round(total/30, 3),
                           cuts=len(parts), new_vs_old_catalogs=sum(not x["legacy"] for x in parts),
                           sha256=out["sha256"], frame_sequence=out["frame_sequence"],
                           payload_sequence=out["payload_sequence"], width=416, height=232, fps=30,
                           audio="absent", classification="material_only", qa="PASS", human_approved=False,
                           publish=False, audience_event_coverage=False))
    require(len(set(x["frame_sequence"] for x in result)) == len(TITLES), "duplicate product")
    return result


NOTES = {
    "ac0916": "彩羽、八千代、鹤乃、纱奈、菲莉希亚、黑江、焰和圆。每人从变身看到最后的定格。",
    "ac5102": "同一位角色，拉杆和停下时的动作有什么不同？这里把瞄准、逆押和提示底图拆开看。",
    "ac2101": "彩羽举起弩，比较三档变化以及确定演出，各放一遍停留动作。",
    "ac0905": "魔法阵从出现到逐级变化。把两套尺寸的图案放在一起，方便比较跳级前后的差别。",
    "ac4906": "接着第一辑的白色徽记，补上两种收尾、红色变化，以及五组角色的登场和停留。",
    "ac4909": "看灯花与瀑布画面如何切换，再看不同结果。五段和上一集完全一样的停留动作不再重放。",
    "ac0504": "从放映机启动、暗转到 WIN 字样和闪光。开头一小段是暗转图层，并非播放器黑屏。",
    "ac7211": "战斗开始前的三种标题效果，每种都保留入场和停留。这里只收标题，不含后续动画。",
}


def stamp(n):
    ms = round(n * 1000 / 30)
    return f"{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}"


def save_rows(path, data):
    with path.open("x", encoding="utf-8-sig", newline="") as s:
        writer = csv.DictWriter(s, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)


def previous(root):
    rows, _, _ = tables(root)
    records = rows(612, "纯素材63条_命名与复看")
    require(len(records) == len({row["SHA256"] for row in records}) == 63, "previous batch")
    for item in records:
        check(Path(item["此处路径"]), item["SHA256"])
    return records


def manifest_data(clips, held, items):
    unique = [x for x in clips if not x["alias"]]
    require(len({x["frame_sequence"] for x in unique}) == len(unique), "sequence conflict")
    return dict(schema="native416_silent_material_supplement/1", scope="catalogue_only",
                sources_considered=len(clips)+len(held), matched=len(clips), distinct_sequences=len(unique),
                aliases=len(clips)-len(unique), held=dict(Counter(x["reason"] for x in held)),
                absent_in_old_index_and_v612=sum(not x["legacy"] for x in unique),
                total_frames=sum(p["frames"] for p in items), duration=stamp(sum(p["frames"] for p in items)),
                source_audio=dict(Counter(x["source_audio"] for x in clips)), sources=clips,
                excluded=held, inventory=items, evidence=PINS, human_approved=False, publish=False,
                source_preserved=True, original_game_timing_claim=False, prior_uploaded_status_checked=False,
                verification="all input file hashes, AVC packets, presentation timestamps, decoded YUV frames, no audio")


def documents(root, folder, data, prev):
    items, clips = data["inventory"], data["sources"]
    meta = folder / "记录"
    meta.mkdir()
    save_rows(meta / "索引.csv", items)
    save_rows(meta / "逐段来源与区间.csv", clips)
    save_rows(meta / "相同画面映射.csv", [x for x in clips if x["alias"]])
    save_rows(meta / "未再收录.csv", data["excluded"])
    (meta / "MANIFEST.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
    new_paths = ["MATERIAL/" + p["file"] for p in items]
    old_paths = [Path(row["此处路径"]).as_posix() for row in prev]
    require(not {p["sha256"] for p in items}.intersection(row["SHA256"] for row in prev), "old output reused")
    for name, paths in (("01_仅新增8组", new_paths), ("02_新增8组与上批63组", new_paths + old_paths)):
        (folder / (name + ".m3u8")).write_text("#EXTM3U\n" + "\n".join(paths) + "\n", "utf-8")

    handout = ["【标题】", "魔法纪录 街机版 动画整合 纯素材 补遗｜变身、瞄准与机台演出", "", "【简介】",
               "菲莉希亚举起锤子之前，变身动作到底有多长？这次把八位魔法少女的变身和定格按角色排在了一起。"
               "接下来是瞄准、逆押、魔法阵，以及 Magius 徽记和瀑布的几种变化。最后还有放映机和战斗标题。", "",
               "本辑是无声素材集，保留机台原有的 416×232 画面。入场和停留分开看，反复播放的部分只收一轮。"
               "有些画面平时要盖在别的画面上，单看会很暗。各段按主题编排，和实际游玩顺序不同。", "",
               "纯素材第一辑：BV1Qf3R66EW4", "带原声与中文字幕的演出：BV13bKN6nEsd", "",
               "【分P名与简介】"]
    guide = ["# SLOT 纯素材补遗 · 待人工复看", "",
             f"[新增 8 组](MATERIAL/) · {data['duration']} · [只播新增](01_仅新增8组.m3u8) · "
             "[接着看上批 63 组](02_新增8组与上批63组.m3u8) · [投稿文案](投稿文案.txt)", "",
             "原生 416×232、30 帧、无音轨。只重封装原有彩色视频，不重做游戏画面。"
             "这是素材，不是剧情或实机录像。复看后可作为纯素材续辑单独分 P，勿混入中文剧情稿。"
             "不替换第一辑、上批或旧来源；未查询新的投稿状态，未自动上传。", "",
             "|文件|时长|独立画段|其中旧包装与 v612 未收|", "|---|---:|---:|---:|"]
    part_rows = []
    for p, rel in zip(items, new_paths, strict=True):
        stem, f = Path(rel).stem, p["family"]
        handout += ["", stem, NOTES[f]]
        guide.append(f"|[{stem}]({rel.replace(' ', '%20')})|{stamp(p['frames'])}|{p['cuts']}|{p['new_vs_old_catalogs']}|")
        part_rows.append({"建议分P名": stem, "分P简介": NOTES[f], "文件名": p["file"],
                          "绝对路径": str(root / OUT / "MATERIAL" / p["file"]), "时长": stamp(p["frames"]),
                          "技术检查": "通过", "人工状态": "待复看", "建议": "独立纯素材补遗，复看后决定", "SHA256": p["sha256"]})
    save_rows(folder / "分P名与简介.csv", part_rows)
    ferisia = next(x for x in clips if x["identity"] == "main:2302")
    guide += ["", "## 建议先看", "",
              f"- M101 {stamp(ferisia['start_frame'])}–{stamp(ferisia['end_exclusive'])}：菲莉希亚变身 340 帧。"
              "旧集只有她的定格与停留。M102 比旧索引多 51 段。尚无位置的两段不参与。",
              "- M105 和 M106 共用的五段循环只放在 M105。M107 两种暗转彩色帧相同，透明度不同，保留各自源记录。",
              "- M108 只取 6 段机台标题，其余 33 段暂不认定为原创。未收录项还包括已在 U144 的 6 段、"
              "无位置 6 段、仅跨系列引用 2 段。", "",
              "## 计数与回退", "",
              "来源数按完整彩色帧序列去重，不按文件名计；部分相同的短帧、透明层差异和历史投稿内容不据此认定相同。"
              "“旧包装”指停用的 31 条清单，含 451 个不同的源哈希。v612 对照范围为 1220 个源哈希。"
              "事件列只表示引用，不是播放脚本。开始帧计入，结束帧不计入。", "",
              "[逐段来源](记录/逐段来源与区间.csv) · [映射](记录/相同画面映射.csv) · [未再收录](记录/未再收录.csv) · "
              "[完整核验](记录/MANIFEST.json)", "",
              "上一版仍在原处。回退只需改回 v612 的复看入口，不涉及改动媒体或恢复文件。"]
    (folder / "00_先看这里.md").write_text("\n".join(guide) + "\n", "utf-8")
    (folder / "投稿文案.txt").write_text("\n".join(handout) + "\n", "utf-8")
    lines = [f"{sha(p)}  {p.relative_to(folder).as_posix()}" for p in sorted(folder.rglob("*")) if p.is_file()]
    (folder / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", "utf-8")


def verify_tree(folder, data, prev):
    sums = read_manifest(folder / "SHA256SUMS.txt")
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    require(set(sums) | {"SHA256SUMS.txt"} == files, "unlisted file")
    for name, digest in sums.items():
        check(folder / name, digest)
    require(json.loads((folder / "记录/MANIFEST.json").read_bytes()) == json.loads(json.dumps(data)), "lineage")
    mp4s = ["MATERIAL/" + p["file"] for p in data["inventory"]]
    require({x for x in files if x.lower().endswith(".mp4")} == set(mp4s), "unlisted media")
    for playlist, expected in (("01_仅新增8组", mp4s), ("02_新增8组与上批63组", mp4s + [Path(x["此处路径"]).as_posix() for x in prev])):
        lines = (folder / (playlist + ".m3u8")).read_text("utf-8").splitlines()
        require(lines == ["#EXTM3U"] + expected, playlist)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", choices=("plan", "build", "verify"), default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root / OUT
    build = args.mode == "build"
    if build:
        require(not target.exists() and target.parent.is_dir(), target)
    clips, held = plan(root)
    prev = previous(root)
    scans, totals = scan(clips)
    print("counts", totals, "unique", sum(not x["alias"] for x in clips), "held", len(held), flush=True)
    if args.mode == "plan":
        return
    folder = target.with_name(".v613-" + uuid.uuid4().hex) if build else target
    if build:
        (folder / "MATERIAL").mkdir(parents=True)
    items = products(folder, clips, scans, build)
    for x in clips:
        check(Path(x["path"]), x["mp4_sha256"])
    data = manifest_data(clips, held, items)
    if build:
        documents(root, folder, data, prev)
    verify_tree(folder, data, prev)
    if build:
        require(not target.exists(), "publication collision")
        folder.rename(target)
        verify_tree(target, data, prev)
    print(args.mode, "PASS", data["total_frames"], data["duration"], sha(target / "SHA256SUMS.txt"), target)


if __name__ == "__main__":
    main()
