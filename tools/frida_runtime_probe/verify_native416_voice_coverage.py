"""Reconcile all current review-family direct callback rows against primary AAC."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from functools import lru_cache
from pathlib import Path
import tempfile

import numpy as np

from .audit_ac0101_native416_evidence import check, load, rows
from .audit_native416_review_voice_grid import MANIFESTS
from .audit_native416_shutter_stops import isolate
from .build_ac0005_title_audio_revision import audio, verified
from .build_native416_authoritative_longform_review_hub import read_plan, write_json, file_sha256
from .measure_native416_overlap_audio import match_position

PLAN = Path(__file__).parent/"series_proposals/native416_authoritative_longform_review_hub_v17_20261212.json"
EXTERNAL = {
    "ac0915": "D5465F8EC2E98B1EDF48E2CBE153A671B51D8377CC5D499352E49E1D3E06D835",
    "ac4902": "9CA86AA52D056A3B285B7683127109747998E455D2647E7FBBEF9B304F8B4585",
    "ac4901": "31A11329D05D1F2FCF852175A1E83EDD825B5319908256CD61E45E2ACC0A1D93",
    "ac6007": "952A172BEEEB496C23D6DC35C35808F724141B904882DDE6E16E51482D1F18CF",
    "ac7101": "D076CB99C33917CA2456D0D3624EBB74BD92E42072D1C07538589B22E7FAD472",
    "ac7102": "F448B1D656AF7E4E4E7968315797E03C66EDBA60A35F4FCA87FD84F8CA6F4B4E",
    "ac7103": "ADF749B37F47D978B6DC37D6E43AA1C23529C5304E864C61BF1205546D01FAC3",
    "ac7104": "EAAB99F1B4F2C6768CF5E50FF60D0E04EC56D0359E6A7D6F1FEDD43B2244DA5F",
    "ac7105": "5BA133C470E7CEEC8EFFC3B698C3C77A01EF09193FA0D03E50DD6BDC4E7B61F4",
    "ac7106": "5C6F933D45E206019D22B5DD96D839D59A2E696828F2E25B44DB35CBF436C376",
    "ac7107": "93000BA78A5BB0AFF415CB7E9726BF23D598ADE2A4C61F91F4A98AFAA50F2580",
}


def cuts(group, evidence, read):
    family = group["family"]
    aliases = {}
    if family in {"ac0915", "ac4902"}:
        original = evidence
        while "source_evidence" in original:
            prior = verified(original["source_evidence"])
            original = load(prior)
        data = read(prior.parent/"manifests/PRODUCTION_MANIFEST.json", EXTERNAL[family])
        aliases = data["complete_presentation_aliases"]
    if family.startswith("ac71"):
        folder = verified(evidence["source_evidence"]).parent
        m = read(folder/"RELEASE_MANIFEST.json", EXTERNAL[family])
        seq = evidence["sample_boundaries"]
        return [(item["event"], a, b) for item, a, b in
                zip(m["source_editions"]["zh"], seq[:-1], seq[1:], strict=True)], {}
    if family in {"ac4901", "ac6007"}:
        folder = Path(group["evidence"]["path"]).parent
        evidence = read(folder/"manifests/PRODUCTION_MANIFEST.json", EXTERNAL[family])
    return [(v.get("event", v.get("cut")), v["start_frame"]*1600, v["end_frame_exclusive"]*1600)
            for v in evidence["chapters"]], aliases


def isolate_bear(target, request, event, doc, refs):
    cues = doc["event_manifests"][event]["retained_audio"]
    pos, = [c["start_ms"]*48 for c in cues if str(c["request_id"]) == request]
    voice = refs[request]
    columns = [voice]
    for cue in cues:
        k = str(cue["request_id"])
        offset = cue["start_ms"]*48-pos
        if k == request or offset >= len(voice):
            continue
        data = refs[k]
        a, b = max(0, offset), min(len(voice), offset+len(data))
        if a < b:
            vector = np.zeros_like(voice)
            vector[a:b] = data[a-offset:b-offset]
            columns.append(vector)
    check(len(columns) >= 2, "expected concurrent sound")
    return isolate([*columns, target[pos:pos+len(voice)]])


def build(root):
    inputs = {}

    def read(path, sha):
        inputs[str(path)] = sha
        return load(verified(dict(path=str(path), sha256=sha)))

    plan = read_plan(verified(dict(path=str(PLAN), sha256="996888E3F471658290D019DD2D74D658A22DE450DE513EE34E9EE5711F96A083")))
    release = root/"manual_review_native416_authoritative_longforms/releases"/plan["release_id"]
    index = read(release/"HUMAN_REVIEW_INDEX.json", "431478983DF717A2CF0993554B33FA92771F0CD95653211FFD06C4434A8602AF")
    direct = read(root/"native416_direct_callbacks_v288_20261212/DIRECT.json",
                  "67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985")
    previous = read(root/"native416_review_voice_grid_v289_20261212/VOICE_GRID.json",
                    "87D1434C8A3196BFA4DA07BC3D7405CC74C63BE9808CDB5BE55804B7B5A11CF2")
    old, = [load(verified(dict(path=k, sha256=v))) for k, v in previous["inputs"].items()
            if k.endswith("HUMAN_REVIEW_INDEX.json")]
    check([(x["family"], x["sha256"]) for x in old if x["family"] != "ac0908"] ==
          [(x["family"], x["sha256"]) for x in index if x["family"] != "ac0908"], "non-premia revision")
    current = [v for v in direct["callbacks"] if v["review_state"] == "HUMAN_PLAYBACK_REQUIRED"]

    @lru_cache(maxsize=12)
    def wave(req):
        return audio(verified(direct["sources"][req]))

    report = []
    for group in plan["groups"]:
        family = group["family"]
        events = [v for v in current if v["family"] == family]
        if not events:
            continue
        primary, = [v for v in index if v["family"] == family and v["primary_review"]]
        check(primary["edition"] == "zh" and primary["sha256"] == next(
            m["sha256"] for m in group["media"] if m["edition"] == "zh"), "primary changed")
        if family in MANIFESTS:
            inherited = [v for v in previous["review"] if v["family"] == family]
            check(Counter((v["event"], v["request"]) for v in events)
                  == Counter((v["event"], v["request"]) for v in inherited), "v289 coverage drift")
            for v in inherited:
                report.append(dict(v, canonical=v["event"], via="v289", alias=False))
            continue
        evidence = load(verified(group["evidence"]))
        chapters, aliases = cuts(group, evidence, read)
        track = audio(verified(dict(path=primary["review_file"], sha256=primary["sha256"])))
        if family == "ac6007":
            doc = read(Path(group["evidence"]["path"]).parent/"manifests/PRODUCTION_MANIFEST.json", EXTERNAL[family])
            bear = load(verified(doc["authority"]))
            oggs = read(root/"native416_review_coverage_v286_20261212/OGG_SOURCES.json",
                        "9CF7BD8914D3D7441D6030A9D5892F0A231477B7799C563A755BD04A928DA378")
        for v in events:
            name, req = v["event"], v["request"]
            canonical = aliases.get(name, name)
            if canonical != name:
                check(any(q["event"] == canonical and q["request"] == req and
                          q["predicted_frame"] == v["predicted_frame"] for q in events), "different voice alias")
            spans = [(a, b) for n, a, b in chapters if n == canonical]
            check(len(spans) == (18 if name == "ac4901_091" else 1), "missing or ambiguous chapter")
            for a, b in spans:
                pos = a + v["predicted_frame"]*1600
                clip = wave(req)[:b-pos]
                check(a <= pos < b and len(clip) > 0, "source outside cut")
                fit = match_position(clip, track, pos, 1536)
                check(fit and abs(fit["lag"]) <= 270, "weak or unbound voice clock")
                out = dict(family=family, event=name, request=req, host=v["host"], canonical=canonical,
                           via="v17", alias=name != canonical, predicted_frame=v["predicted_frame"],
                           release_sec=round(pos/48000, 6), state="GRID_MATCH", lag_samples=fit["lag"],
                           cosine=fit["cosine"])
                if fit["cosine"] < .2:
                    check(family == "ac6007" and req == "4094", "unresolved voice requires isolation")
                    refs = {}
                    for cue in bear["event_manifests"][name]["retained_audio"]:
                        key = str(cue["request_id"])
                        refs[key] = (wave(key) if key in direct["sources"]
                                     else audio(verified(oggs[cue["ogg_name"]])))
                    fitted = isolate_bear(track[a:b], req, name, bear, refs)
                    check(fitted["cosine"] >= .2 and fitted["gain"] >= .1, "weak concurrent voice")
                    out.update(state="SEPARATED_MATCH", partial_cosine=fitted["cosine"], gain=fitted["gain"])
                report.append(out)
        del track
    wave.cache_clear()
    counts = dict(Counter(x["state"] for x in report))
    played = [x for x in report if "cosine" in x]
    check(len(current) == 409 and len(report) == 426 and len(played) == 419
          and sum(v["alias"] for v in played) == 17 and
          all((v.get("partial_cosine") or v["cosine"]) >= .2 for v in played), "callback coverage drift")
    return dict(schema="native416_review_voice_coverage_v1", inputs=inputs, summary=dict(
        callbacks=len(current), families=len({x["family"] for x in report}), counts=counts,
        matched_with_alias=len(played), distinct_locations=sum(not v["alias"] for v in played),
        alias_refs=sum(v["alias"] for v in played)), checks=report, approved=False,
        scope="Direct event Z2D voice only; ZH AAC against OGG, aliases count once. Not proof of lip sync, "
              "semantic correctness, subtitles or non-direct, runtime-only and event-component requests.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(args.root)
    print(report["summary"])
    if args.out:
        check(not args.out.exists(), "preserve immutable report")
        with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".voice-") as temp:
            path = Path(temp)
            write_json(path/"CHECKS.json", report)
            check(load(path/"CHECKS.json") == report, "JSON drift")
            with (path/"CHECKS.csv").open("w", encoding="utf-8-sig", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for x in report["checks"] for k in x)))
                writer.writeheader()
                writer.writerows(report["checks"])
            check(len(rows(path/"CHECKS.csv")) == len(report["checks"]), "CSV drift")
            sums = "".join(f"{file_sha256(p)}  {p.name}\n" for p in sorted(path.iterdir()))
            (path/"SHA256SUMS.txt").write_text(sums, encoding="ascii")
            print(sums)
            path.rename(args.out)


if __name__ == "__main__":
    main()
