"""Read-only audio/caption tests for the two native 416 edit decisions. No media outputs."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import uuid

import numpy as np

from . import material_supplement_v613 as v

PINS = {
    601: ("ac2202_native416_decisions_v601_20261216", "3D3EEC756B7E3E3155828A3D60DB6A1BDC00A5EEA8BD904641B18F8FC762F500"),
    602: ("ac2202_caption_trial_v602_20261216", "841EDCCAB248F391654E9D24889734F0E44170D7F5E5FD7A689C9D1B2EF7C822"),
    608: ("ac4907_mami_edits_v608_20261217", "197CD19BB5A243EC72D3C85B488CA2477EB0391EBA4B109E9662C06B2942AC95"),
}
OUT = "native416_edl_mix_audit_v615_20261220"
SAMPLES_PER_FRAME = 1600


def load(root, n):
    folder, digest = PINS[n]
    directory = root / folder
    hashes = v.read_manifest(v.check(directory / "SHA256SUMS.txt", digest))

    def resolve(name):
        return v.check(directory / name, hashes[name])

    def rows(name):
        with resolve(name + ".csv").open(encoding="utf-8-sig", newline="") as s:
            return list(csv.DictReader(s))

    return resolve, rows


def srt_stamp(frame):
    ms = frame * 1000 // 30
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"


def check_srt(text, pages, lang):
    lines = []
    for i, row in enumerate(pages, start=1):
        a, b = int(row["first"]), int(row["end"])
        v.require(a < b and row[lang].strip() and row["human_approved"] == "False", "caption range")
        lines.extend([str(i), f"{srt_stamp(a)} --> {srt_stamp(b)}", row[lang], ""])
    v.require(text.replace("\r\n", "\n").strip() == "\n".join(lines).strip(), f"SRT drift {lang}")


def decode(p, h, pcm_hash, frames):
    v.check(p, h)
    streams = json.loads(v.run("ffprobe", "-v", "error", "-show_entries",
                               "stream=codec_type,sample_rate,channels", "-of", "json", p))["streams"]
    v.require(streams == [dict(codec_type="audio", sample_rate="48000", channels=2)], p)
    pcm = v.run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", p,
                "-map", "0:a:0", "-f", "f32le", "-")
    v.require(hashlib.sha256(pcm).hexdigest().upper() == pcm_hash and len(pcm) == frames*8, "PCM binding")
    arr = np.frombuffer(pcm, "<f4").reshape((-1, 2))
    v.require(np.isfinite(arr).all(), "non-finite sample")
    return arr


def measure(samples):
    if not len(samples):
        return 0.0
    return float(np.max(np.abs(samples)))


def peak_gain(peak):
    return min(1.0, 0.8 / peak) if peak else 1.0


def page_delta(speech, effects):
    voice = float(np.mean(np.square(speech, dtype=np.float64)))
    se = float(np.mean(np.square(effects, dtype=np.float64)))
    v.require(voice > 0, "silent dialogue page")
    return round(10 * math.log10(se / voice), 3) if se else None


def audit(root, family):
    is_kuroe = family == "ac2202"
    v.require(is_kuroe or family == "ac4907", family)
    src, rows = load(root, 601 if is_kuroe else 608)
    text_src, pages_provider = load(root, 602 if is_kuroe else 608)
    meta = json.loads(src("SUMMARY.json").read_bytes())
    v.require(meta["render_allowed"] is False and meta["human_approved"] is False, "decision changed")
    samples = meta["samples"]
    v.require(samples == meta["frames"]*SAMPLES_PER_FRAME, "sample budget")
    paths = {h: Path(p) for p, h in json.loads(src("INPUTS.json").read_bytes()).items()}
    chapters = {row["event"]: row for row in rows("DECISIONS" if is_kuroe else "CHAPTERS")}
    cues = rows("AUDIO" if is_kuroe else "TRACK")
    pages = pages_provider("PAGES")
    for lang in ("ja", "zh"):
        check_srt(text_src(f"{family}_416_EDL_ONLY__{lang}.srt").read_text("utf-8-sig"), pages, lang)
    buses = {k: np.zeros((samples, 2), dtype=np.float64) for k in ("VOICE", "SE")}
    requests = {}
    cuts = []
    for row in cues:
        bus = row.get("role", row.get("bus"))
        event, req = row["event"], row["request"]
        v.require(bus in buses and row["plays"] == "1" and req not in requests, (bus, req))
        item = chapters[event]
        v.require(item["actual_exit_known"] == "False", "live exit now known")
        start = int(row["global_start"] if is_kuroe else row["first"])
        end = int(row["global_end"] if is_kuroe else row["end"])
        first = int(item["first"])*SAMPLES_PER_FRAME
        boundary = first + int(item["parent_frames"] if is_kuroe else item["parent"])*SAMPLES_PER_FRAME
        v.require(0 <= first <= start < end <= int(item["end"])*SAMPLES_PER_FRAME <= samples, "cue outside trial")
        path = Path(row["path"]) if is_kuroe else paths[row["sha256"]]
        source = decode(path, row["sha256"], row["pcm"], end-start)
        buses[bus][start:end] += source
        requests[req] = dict(start=start, end=end, bus=bus, sha=row["sha256"], event=event)
        tail = source[max(0, boundary-start):]
        cuts.append(dict(event=event, request=req, bus=bus, path=str(path), sha256=row["sha256"],
                         float_pcm_sha256=row["pcm"], first_sample=start, end_exclusive=end, peak=round(measure(source), 7),
                         nominal_parent_end_sample=boundary, beyond_parent=len(tail), beyond_parent_peak=round(measure(tail), 7),
                         trial_omitted_samples=0))
    inspected = []
    last = {}
    prev = 0
    for page in pages:
        req = page["request"]
        voice = requests[req]
        first, end = int(page["first"])*SAMPLES_PER_FRAME, int(page["end"])*SAMPLES_PER_FRAME
        v.require(voice["bus"] == "VOICE" and voice["event"] == page["event"]
                  and page.get("audio_sha256", page.get("sha256")) == voice["sha"], "caption origin")
        v.require(prev <= first and last.get(req, voice["start"]) == first < end <= voice["end"], "caption gap")
        v.require(first == voice["start"] + int(page["source_first"])*SAMPLES_PER_FRAME
                  and end == voice["start"] + int(page["source_end"])*SAMPLES_PER_FRAME, "caption offset")
        delta = page_delta(buses["VOICE"][first:end], buses["SE"][first:end])
        inspected.append(dict(event=page["event"], request=req, first_frame=first//1600, end_frame=end//1600,
                              zh=page["zh"], ja=page["ja"], se_minus_voice_rms_db=delta,
                              check_by_ear=delta is not None and delta > 0, human_approved=False))
        last[req] = prev = end
    v.require(set(last) == {k for k, x in requests.items() if x["bus"] == "VOICE"}, "missing voice")
    mix = buses["VOICE"] + buses["SE"]
    gain = peak_gain(measure(mix))
    limited = mix*gain
    v.require(measure(limited) <= 0.80000001, "gain")
    return dict(family=family, pages=inspected, measured_cues=cuts, samples=samples, fps=30,
                raw_mix_peak=round(measure(mix), 7), raw_above_full_scale_channel_values=int((np.abs(mix)>1).sum()),
                v20_float_trial_gain=round(gain, 9), trial_peak=round(measure(limited), 7),
                trial_above_full_scale_channel_values=int((np.abs(limited)>1).sum()),
                blind_tail_loss_if_cut_at_parent=sum(x["beyond_parent"] for x in cuts),
                render_allowed=False, human_approved=False, full_route=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    results = [audit(root, f) for f in ("ac2202", "ac4907")]
    evidence = dict(schema="float_audio_edit_review/v615", input_pins=PINS, results=results, media_changed=False,
                    scope="Unreleased edits only. Nominal tail risk and relative energy are not evidence of live cuts, "
                          "inaudibility, subtitle completeness, original bus gain or clipping in a released MP4.")
    for item in results:
        print(item["family"], item["raw_mix_peak"], item["raw_above_full_scale_channel_values"],
              item["v20_float_trial_gain"], [x["se_minus_voice_rms_db"] for x in item["pages"]])
    target = root / OUT
    if args.write:
        v.require(not target.exists(), target)
        tmp = target.with_name(".v615-" + uuid.uuid4().hex)
        tmp.mkdir()
        (tmp / "SUMMARY.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", "utf-8")
        v.save_rows(tmp / "PAGES.csv", [x for item in results for x in item["pages"]])
        v.save_rows(tmp / "CUES.csv", [x for item in results for x in item["measured_cues"]])
        sums = [f"{v.sha(p)}  {p.name}" for p in sorted(tmp.iterdir())]
        (tmp / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", "utf-8")
        v.require(not target.exists(), target)
        tmp.rename(target)
    if target.is_dir():
        hashes = v.read_manifest(target / "SHA256SUMS.txt")
        v.require(set(hashes) == {"SUMMARY.json", "PAGES.csv", "CUES.csv"}, "evidence inventory")
        for file, digest in hashes.items():
            v.check(target / file, digest)
        v.require(json.loads((target / "SUMMARY.json").read_bytes()) == json.loads(json.dumps(evidence)), "drift")
        print("PASS", v.sha(target / "SHA256SUMS.txt"))


if __name__ == "__main__":
    main()
