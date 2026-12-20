"""Check every decoded picture in the unified material shelf and historical 13P.
Read only MP4s, never substitute filename or scene recognition for source labels.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import uuid

from . import material_review_v614 as w
from . import material_supplement_v613 as v

PIN = "98F85CEA60C366D8BD56C1F869E277616604337D8972A618C68F61295F686D2B"
OUT = "material_crosscheck_v616_20261220"


def csv_rows(p):
    with p.open(encoding="utf-8-sig", newline="") as s:
        return list(csv.DictReader(s))


def inventory(root):
    folder = root / w.OUT
    sums = v.read_manifest(v.check(folder / "SHA256SUMS.txt", PIN))
    data = json.loads(v.check(folder / "记录/SUMMARY.json", sums["记录/SUMMARY.json"]).read_bytes())
    inputs = v.read_manifest(v.check(root / v.OUT / "SHA256SUMS.txt", w.PIN))
    first = json.loads(v.check(root / v.OUT / "记录/MANIFEST.json", inputs["记录/MANIFEST.json"]).read_bytes())
    new = defaultdict(list)
    for x in first["sources"]:
        if not x["alias"]:
            new[x["file"]].append((x["name"], x["frames"], x["mp4_sha256"], x["frame_sequence"]))
    for x in csv_rows(v.check(folder / "记录/逐段复核表.csv", sums["记录/逐段复核表.csv"])):
        new[x["file"]].append((x["name"], int(x["frames"]), x["identity"], x["frame_sequence"]))
    load, _, _ = v.tables(root)
    previous = load(612, "记录/已发纯素材_13P")
    before = {x["编号"]: x for x in load(612, "纯素材63条_命名与复看")}
    sources = defaultdict(set)
    for s in load(612, "记录/纯素材来源对照_1220项"):
        sources[s["编号"]].add(s["源文件SHA256"])
    proofs = json.loads((root / v.PINS[612][0] / "记录/核对回执.json").read_bytes())["原始证据"]

    def legacy(p, tag):
        m = json.loads(v.check(p, proofs[str(p)]).read_bytes())
        parts = []
        for s in m.get("source_timeline") or m["sources"]:
            h = s.get("source_sha256") or s["sha256"]
            count = s.get("video_frames") or s.get("frames") or round(s["duration_ms"] * 30/1000)
            parts.append((s.get("official_name") or s["name"], int(count), h, ""))
        v.require(len(parts) == len(sources[tag]) and {x[2] for x in parts} == sources[tag], tag)
        return parts

    jobs = []
    for row in data["records"]:
        name = row["文件名"]
        tag = name.partition("_")[0]
        parts = new[name] if name in new else legacy(Path(before[tag]["素材清单"]), tag)
        jobs.append((tag, row["批次"].split()[0], folder / "MATERIAL" / name, row["SHA256"], parts))
    for row in previous:
        tag = row["本地编号"]
        jobs.append((tag, "old13", Path(row["标题对应本地视频"]), row["本地视频SHA256"], legacy(Path(row["清单"]), tag)))
    v.require(len(jobs) == len({x[0] for x in jobs}) == 95, "product IDs")
    return jobs


def probe(job):
    key, batch, path, digest, parts = job
    v.check(path, digest)
    result = json.loads(v.run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=codec_name,width,height,nb_frames,pix_fmt,time_base,r_frame_rate,duration_ts:"
                              "packet=pts", "-of", "json", path))
    s = result["streams"][0]
    pts = sorted(int(p["pts"]) for p in result["packets"])
    n = int(s["nb_frames"])
    v.require(n == len(set(pts)) == len(pts) == sum(x[1] for x in parts) and pts[0] == 0, (key, n, len(pts)))
    v.require(s["time_base"] == "1/15360" and s["r_frame_rate"] == "30/1" and s["codec_name"] == "h264", path)
    ticks = int(s["duration_ts"])
    err = max(abs(p - i*512) for i, p in enumerate(pts))
    raw = v.run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", path, "-map", "0:v:0",
                "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-")
    frames = [bytes.fromhex(z.rsplit(b",", 1)[1].strip().decode()) for z in raw.splitlines() if z and not z.startswith(b"#")]
    v.require(len(frames) == n, (key, "decode count"))
    dims = f"{s['width']}x{s['height']}/{s['pix_fmt']}"
    product = dict(id=key, batch=batch, file=str(path), sha256=digest, dims=dims, frames=n, clips=len(parts),
                   frame_sequence=v.chain(frames), max_abs_start_error_ticks=err, duration_delta_ticks=ticks-512*n,
                   duration_ticks=ticks, max_abs_start_error_ms=round(err/15.36, 4))
    segments = []
    at = 0
    for name, count, h, expected in parts:
        seq = v.chain(frames[at:at+count])
        v.require(not expected or expected == seq, f"source sequence mismatch: {key}/{name}")
        segments.append(dict(id=key, batch=batch, name=name, source_sha256=h, first=at, frames=count,
                             dims=dims, frame_sequence=seq))
        at += count
    return product, segments


def shared(entries):
    groups = defaultdict(list)
    for x in entries:
        groups[x["dims"], x["frames"], x["frame_sequence"]].append(x)
    return [items for items in groups.values() if len(items) > 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    jobs = inventory(root)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(probe, jobs))
    products = [x for x, _ in results]
    segments = [x for _, seq in results for x in seq]
    current = [x for x in products if x["batch"] != "old13"]
    current_parts = [x for x in segments if x["batch"] != "old13"]
    repeats = shared(segments)
    v.require(len(segments) == len({x["source_sha256"] for x in segments}) == 1538, "coverage")
    summary = dict(source_manifest=PIN, products=len(current), prior_reference=len(products)-len(current),
                   compare_segments=len(segments), segments=len(current_parts),
                   batches=dict(Counter(x["batch"] for x in segments)), identical_products=shared(products),
                   decoded_repeats=repeats, shelf_repeat_groups=len(shared(current_parts)),
                   shelf_exact_product_repeats=len(shared(current)),
                   shelf_frames=sum(x["frames"] for x in current),
                   shelf_container_seconds=round(sum(x["duration_ticks"] for x in current)/15360, 6),
                   shelf_grid_exceptions={x["id"]: x["max_abs_start_error_ms"] for x in current
                                          if x["max_abs_start_error_ticks"] >= 512},
                   scope="Whole rendered color sequences per declared clip boundary and native dimensions. "
                         "Not a semantic, alpha or partial-overlap test. Old 13 are local references only.")
    print({k: val for k, val in summary.items() if not isinstance(val, list)})
    print("repeat groups", len(repeats), "all-product repeats", len(summary["identical_products"]))
    for group in repeats[:8]:
        print([(x["id"], x["name"]) for x in group[:4]])
    dest = root / OUT
    if args.write:
        v.require(not dest.exists(), dest)
        temp = dest.with_name(".v616-" + uuid.uuid4().hex)
        temp.mkdir()
        (temp / "SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8")
        v.save_rows(temp / "PRODUCTS.csv", products)
        v.save_rows(temp / "SEGMENTS.csv", segments)
        manifest = [f"{v.sha(p)}  {p.name}" for p in sorted(temp.iterdir())]
        (temp / "SHA256SUMS.txt").write_text("\n".join(manifest) + "\n", "utf-8")
        v.require(not dest.exists(), dest)
        temp.rename(dest)
    if dest.exists():
        for path, digest in v.read_manifest(dest / "SHA256SUMS.txt").items():
            v.check(dest / path, digest)
        v.require(json.loads((dest / "SUMMARY.json").read_bytes()) == summary, "evidence drift")
        for name, actual in (("PRODUCTS", products), ("SEGMENTS", segments)):
            v.require(csv_rows(dest / (name + ".csv")) == [{k: str(t) for k, t in x.items()} for x in actual], name)
        print("PASS", v.sha(dest / "SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
