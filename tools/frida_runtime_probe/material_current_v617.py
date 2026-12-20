"""Stable single material review directory. Correct only the 385-clip U202 clock."""
import argparse
import json
from pathlib import Path
import uuid

from . import material_comparison_v616 as audit
from . import material_review_v614 as w
from . import material_supplement_v613 as v

PIN = "B6704701C808198E1DA967F4481ED8C6858EEE95F505796EE4D10CCDC7187D97"
OUT = w.OUT.parent / "00_纯素材复看"
OLD = "E1D30643E5819685F95767A1F6949C489078C7FF3B6DA704AB50BE0C9ED8AC53"


def packets(path):
    data = json.loads(v.run("ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,time_base,duration_ts,extradata_hash:"
                            "packet=pts,dts,duration,flags,data_hash", "-show_data_hash", "SHA256", "-of", "json", path))
    track, = data["streams"]
    v.require(track["codec_type"] == "video" and track["time_base"] == "1/15360", "U202 timebase")
    return track, data["packets"]


def check_clock(before, after):
    v.require(len(before) == len(after) > 0 and before[0]["dts"] == -1536, "timeline mismatch")
    v.grid([z["pts"] for z in after], len(after))
    for n, (a, b) in enumerate(zip(before, after, strict=True)):
        v.require(a["data_hash"] == b["data_hash"] and a["flags"] == b["flags"], "payload drift")
        v.require(b["duration"] == 512 and b["dts"] == (n-3)*512 and
                  b["pts"]-b["dts"] == a["pts"]-a["dts"], "reordering changed")


def retime(src, dst, create, parts, expected):
    v.check(src, OLD)
    track, before = packets(src)
    v.require(len(before) == 4861 and track["duration_ts"] == 2486919 and len(parts) == 385, "baseline")
    v.require([i for i, t in enumerate(before) if "K" in t["flags"]] ==
              [int(part["first"]) for part in parts], "wrong cut")
    if create:
        # Keep each packet's presentation delay; do not round already shifted PTS.
        v.run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", src, "-map", "0:v:0", "-an",
              "-c:v", "copy", "-bsf:v", "setts=pts=(N-3)*512+PTS-DTS:dts=(N-3)*512:duration=512",
              "-movie_timescale", "15360", "-video_track_timescale", "15360", "-movflags", "+faststart", "-n", dst)
    updated, after = packets(dst)
    check_clock(before, after)
    v.require(track["extradata_hash"] == updated["extradata_hash"] and updated["duration_ts"] == 4861*512, "stream")
    clip_data = [(x["name"], int(x["frames"]), x["source_sha256"], x["frame_sequence"]) for x in parts]
    result, _ = audit.probe(("U202", "v617", dst, v.sha(dst), clip_data))
    v.require(result["frame_sequence"] == expected and not result["max_abs_start_error_ticks"], "frame drift")
    return result["sha256"]


def inputs(root):
    folder, shelf = root / audit.OUT, root / w.OUT
    for p, pin in [(folder, PIN), (shelf, audit.PIN)]:
        for name, h in v.read_manifest(v.check(p / "SHA256SUMS.txt", pin)).items():
            v.check(p / name, h)
    data = json.loads((folder / "SUMMARY.json").read_bytes())
    v.require(data["shelf_grid_exceptions"] == {"U202": 124.5443} and not data["decoded_repeats"]
              and not data["identical_products"], "prior crosscheck changed")
    entries = audit.csv_rows(shelf / "分P名与简介.csv")
    catalog = {x["id"]: x for x in audit.csv_rows(folder / "PRODUCTS.csv") if x["batch"] != "old13"}
    slices = [x for x in audit.csv_rows(folder / "SEGMENTS.csv") if x["id"] == "U202"]
    v.require(len(entries) == len(catalog) == 82 and len(slices) == 385, "inventory")
    return entries, catalog, slices


def stage_links(folder, entries, catalog, parts, create):
    for x in entries:
        name = x["文件名"]
        tag = name.partition("_")[0]
        item = catalog[tag]
        src, dst = Path(item["file"]), folder / "MATERIAL" / name
        v.require(src.name == name and src.is_absolute() and src.parent.name == "MATERIAL" and
                  x["SHA256"] == item["sha256"], name)
        x["上一入口"] = str(src)
        if tag == "U202":
            x["SHA256"] = retime(src, dst, create, parts, item["frame_sequence"])
            x["方法"] = "clock_only_stream_copy"
            x["批次"] = "v612 上批 · v617 仅校正时钟"
        else:
            if create:
                dst.hardlink_to(src)
            v.require(dst.samefile(src), name)
            x["方法"] = "hardlink"
        v.check(dst, x["SHA256"])
    v.require(len({x["SHA256"] for x in entries}) == 82, "duplicate MP4")
    v.require({p.name for p in (folder / "MATERIAL").iterdir()} == {x["文件名"] for x in entries}, "media inventory")


def readback(folder, entries, receipt):
    sums = v.read_manifest(folder / "SHA256SUMS.txt")
    v.require(set(sums) | {"SHA256SUMS.txt"} ==
              {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}, "file inventory")
    for p, digest in sums.items():
        v.check(folder / p, digest)
    v.require(json.loads((folder / "记录/核对结果.json").read_bytes()) == receipt, "receipt")
    v.require(audit.csv_rows(folder / "分P名与简介.csv") == entries, "rows")
    for name, seq in (("01_本轮19组", entries[:19]), ("02_上批63组", entries[19:]), ("03_全82组", entries)):
        text = (folder / (name + ".m3u8")).read_text("utf-8").splitlines()
        v.require(text == ["#EXTM3U"] + ["MATERIAL/" + x["文件名"] for x in seq], name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root / OUT
    entries, catalog, parts = inputs(root)
    stage = target
    if args.write:
        v.require(not target.exists(), target)
        stage = target.with_name(".v617-" + uuid.uuid4().hex)
        (stage / "MATERIAL").mkdir(parents=True)
    stage_links(stage, entries, catalog, parts, args.write)
    edited, = [x for x in entries if x["方法"] != "hardlink"]
    receipt = dict(version=617, prior_manifest=audit.PIN, comparison_manifest=PIN, groups=82,
                   current_supplement=19, prior_groups=63, media_hardlinks=81, changed_clock="U202",
                   old_sha256=OLD, new_sha256=edited["SHA256"], frame_sequence=catalog["U202"]["frame_sequence"],
                   unchanged_avc_packets=4861, unchanged_decoded_frames=4861, cuts=385, timebase="1/15360",
                   delta_ticks_before=-1913, delta_ticks_after=0, first_pts_max_error_ticks_after=0,
                   human_approved=False, posted=False)
    if args.write:
        meta = stage / "记录"
        meta.mkdir()
        (meta / "核对结果.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", "utf-8")
        v.save_rows(stage / "分P名与简介.csv", entries)
        for name in ["01_本轮19组.m3u8", "02_上批63组.m3u8", "03_全82组.m3u8", "本轮19组投稿文案.txt",
                     "记录/旧包装31项去向.csv", "记录/逐段复核表.csv"]:
            (stage / name).hardlink_to(root / w.OUT / name)
        guide = (root / w.OUT / "00_先看这里.md").read_text("utf-8")
        intro = ("**本目录为当前入口。** 先看 M101–M119；如已看过上一批，只需另外核对 "
                 f"[U202](MATERIAL/{edited['文件名']})。385 段副屏动作、4,861 帧全部保留，"
                 "仅校正累计约 0.125 秒的时钟偏差。旧版不用再看。\n\n"
                 "上批和本轮共 1,409 段，与第一辑本地对照 129 段一起核对，无整段同画幅逐帧完全重复。"
                 "未排除局部共用、不同剪法或不同尺寸的相似画面。不等同于平台首发。"
                 "[核对结果](记录/核对结果.json) · [逐段比对](../../material_crosscheck_v616_20261220/SEGMENTS.csv)\n\n")
        guide = guide.replace("先看 [本轮", intro + "先看 [本轮", 1)
        guide = guide.replace("U 系列沿用原片", "U 系列（U202 除外）沿用原片")
        guide = guide.replace("回退：重新打开原 v612 或 v613；两处原入口均未覆盖。", "回退：v614 仍保留原 U202；无需修改源文件。")
        (stage / "00_先看这里.md").write_text(guide, encoding="utf-8")
        sums = [f"{v.sha(p)}  {p.relative_to(stage).as_posix()}" for p in sorted(stage.rglob("*")) if p.is_file()]
        (stage / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", "utf-8")
        readback(stage, entries, receipt)
        v.require(not target.exists(), target)
        stage.rename(target)
    readback(target, entries, receipt)
    print("PASS", v.sha(target / "SHA256SUMS.txt"), receipt["new_sha256"], target)


if __name__ == "__main__":
    main()
