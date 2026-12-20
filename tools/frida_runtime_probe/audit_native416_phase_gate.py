"""Replay the three historical verification commands without publishing, overwriting or rendering."""
import argparse
from collections import Counter
import contextlib
import io
import json
from pathlib import Path

from . import audit_native416_paint_rocket_readback as replay
from . import audit_native416_news_hold_scope as news
from . import build_ac7205_exhaustive_authoritative_longform as headlines
from . import build_ac7206_exhaustive_authoritative_longform as paint
from . import build_ac7210_exhaustive_authoritative_longform as rocket
from . import build_audio_base_masters as masters
from . import composition_contract as contract
from . import legacy_phase_readback as archive
from . import render_event_manifest as renderer
from .audit_final_media_history import check, sha

geo, fam, audit = replay.geo, replay.fam, replay.audit
OUT = "native416_phase_gate_v577_20261216"
V574 = "22F84BAC7E4343F560EBE091B16C647587B5386E99EA1E0255F989716401E104"
V576 = "BB7B5380F28ED9EF1C8ABD571F69584C03F49F37E5FA1B73FC02A52DE4AF8AEB"
HISTORY = {
    "ac7205": (headlines, "no_bgm_editions_v150_ac7205_exhaustive_native416_authoritative_20260824"),
    "ac7206": (paint, "no_bgm_editions_v137r1_ac7206_exhaustive_authoritative_20260824"),
    "ac7210": (rocket, "no_bgm_editions_v143r1_ac7210_exhaustive_native416_authoritative_20260824"),
}
SCREEN = "HOLD_LEGACY_SCREEN"


def affected(chapters, windows):
    events = [row["event"] for row in chapters if int(row["different"])]
    events += [row["event"] for row in windows if int(row["inside"])]
    check(set(events) == contract.PHASE_EVENTS and len(events) == 13, "phase scope drift")
    return set(events)


def expect_rejection(action, exc, expected):
    try:
        action()
    except exc as error:
        check(expected in str(error), f"unexpected reason: {error}")
        return
    raise ValueError(f"unblocked legacy path: {expected}")


def verify_event(event, path, manifest, scope):
    check(event == manifest["event"] == path.stem, "renamed event")
    screen = False
    try:
        contract.reject_legacy_screen_inputs(manifest)
    except RuntimeError as err:
        check(SCREEN in str(err), "unknown prior exclusion")
        screen = True
    reason = SCREEN if screen else contract.PHASE_HOLD if event in scope else ""
    if reason:
        # Exercise only the preflight paths. No output location or clean visual is supplied.
        expect_rejection(lambda: contract.require_resolved_movie_clock(manifest), RuntimeError, reason)
        for clean in (True, False):
            args = argparse.Namespace(manifest=path, clean_visual_only=clean)
            expect_rejection(lambda: renderer._main(args, []), SystemExit, reason)
        expect_rejection(lambda: masters._load_clean_visual_binding(
            manifest=manifest, manifest_path=path, event=event, clean_visual=None), RuntimeError, reason)
    else:
        contract.require_resolved_movie_clock(manifest)
    return dict(event=event, screen=screen, phase=event in scope,
                preflight=reason or "UNCHANGED_NOT_CERTIFIED", path=str(path))


def technical(root, code, module, pins):
    receipt = root / "PRODUCTION_VERIFICATION.json"
    before = receipt.stat().st_mtime_ns
    digest = geo.history.link(pins, receipt, archive.ARCHIVES[code][0])
    for action in (lambda: module.build_inputs(None), lambda: module.load_existing_inputs(None),
                   lambda: module.render(None, {})):
        expect_rejection(action, ValueError, contract.PHASE_HOLD)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = module.main(["--verify-existing-production", "--production-root", str(root)])
    report = json.loads(buf.getvalue())
    check(not rc and report["family"] == code and report["status"] == archive.STATUS
          and report["archive_sha256"] == digest == sha(receipt.read_bytes())
          and before == receipt.stat().st_mtime_ns and report["render_allowed"] is False
          and report["human_approved"] is False and report["upload"] is False, "archive status drift")
    folder = Path(report["media"][0]["path"]).parent.parent
    for name, binding in zip(("manifests/family_editions_manifest.json", "qa/automated_qa.json"),
                             archive.ARCHIVES[code][1:], strict=True):
        geo.history.link(pins, folder/name, binding)
    for row in report["media"]:
        check(Path(row["path"]).parent == folder/"video", "edition outside family")
        pins[row["path"]] = row["sha256"]  # just hashed by the CLI and compared with pinned receipt
    return [dict(family=code, status=report["status"], receipt_sha256=digest, **row)
            for row in report["media"]]


def build(root):
    pins = {}
    chapters, = geo.readback(root, pins, news.OUT, V574, ["CHAPTERS.csv"])
    windows, = geo.readback(root, pins, replay.mapping.OUT, replay.V575, ["WINDOWS.csv"])
    reviewed, = geo.readback(root, pins, replay.OUT, V576, ["FILES.csv"])
    scope = affected(chapters, windows)
    news_refs, = geo.readback(root, pins, *news.clocks.V440, ["INPUTS.json"])
    first, = geo.readback(root, pins, audit.draft.hub.OUT, audit.draft.V483, ["FIRST_WATCH.csv"])
    refs = {"ac7205": news_refs}
    for item in first:
        if item["group"] in ("7", "8") and item["family"] not in refs:
            _, doc = audit.audio.prior_mix(item, pins)
            refs[item["family"]] = doc["mix"]["sources"]
    events, files = [], []
    for code, (module, directory) in HISTORY.items():
        paths = {Path(p): h for p, h in refs[code].items()
                 if Path(p).parent.name == "events" and Path(p).stem.startswith(code+"_")}
        check(len(paths) == len(module.EDITORIAL_ORDER) and {p.stem for p in paths} == set(module.EDITORIAL_ORDER),
              "legacy chapter set changed")
        for path, digest in sorted(paths.items()):
            manifest = geo.pinned(pins, path, digest)
            events.append(dict(verify_event(path.stem, path, manifest, scope), sha256=digest))
        files.extend(technical(root/directory, code, module, pins))
    reasons = Counter(z["preflight"] for z in events)
    check(reasons == {contract.PHASE_HOLD: 11, SCREEN: 10, "UNCHANGED_NOT_CERTIFIED": 19}
          and sum(z["screen"] and z["phase"] for z in events) == 2, "wrong exclusion delta")
    check(len(files) == len({row["sha256"] for row in files}) == 9
          and len(reviewed) == 6 and not {x["sha256"] for x in files} & {x["sha256"] for x in reviewed},
          "do not identify the old encodes with the current review")
    summary = dict(events=len(events), phase=len(scope), prior_screen=reasons[SCREEN],
                   additional=reasons[contract.PHASE_HOLD], both=2, unchanged_not_certified=19,
                   by_reason=dict(reasons), archives=3, read_only_files=len(files), current_files_replaced=0,
                   render_allowed=False, human_approved=False, upload=False,
                   scope="Legacy build, replay and clean visual reuse only. Not a new delivery or timing ruling.")
    return fam.stages.policy.outputs(summary, pins, EVENTS=events, ARCHIVES=files)


def run(root, mode):
    docs = build(root)
    fam.cmd.delivery.publish(root/OUT, docs, {}, mode)
    print(mode, sha(docs["SHA256SUMS.txt"]), docs["SUMMARY.json"].decode("utf-8-sig"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
