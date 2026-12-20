import contextlib
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.frida_runtime_probe import audit_native416_phase_gate as gate

archive, contract = gate.archive, gate.contract


class PhaseBlockTest(unittest.TestCase):
    def test_exact_and_nested_event_only(self):
        for name in contract.PHASE_EVENTS:
            for doc in ({"event": name}, {"event": "other", "composition_plan": {"event": name.upper()+" "}}):
                with self.assertRaisesRegex(RuntimeError, contract.PHASE_HOLD):
                    contract.require_resolved_movie_clock(doc)
                contract.composition_contract_projection(doc)
        for name in ("ac7205_007", "ac7205_015", "ac7210_001", "ac7206_0010", "ac7206_008"):
            contract.require_resolved_movie_clock({"event": name})

    def test_exact_evidence_set(self):
        records = [dict(event=e, different="1") for e in contract.PHASE_EVENTS]
        self.assertEqual(contract.PHASE_EVENTS, gate.affected(records, []))
        for bad in (records[:-1], records+records[:1], records+[dict(event="ac7205_007", different="1")]):
            with self.assertRaisesRegex(ValueError, "scope drift"):
                gate.affected(bad, [])

    def test_cli_short_circuit(self):
        for module, _ in gate.HISTORY.values():
            with patch.object(module, "verify_production", return_value={"status": archive.STATUS}) as read, \
                    patch.object(module, "build_inputs") as build, patch.object(module, "load_existing_inputs") as reuse:
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(0, module.main(["--verify-existing-production", "--production-root", ".",
                                                     "--reuse-inputs"]))
                self.assertEqual(archive.STATUS, json.loads(out.getvalue())["status"])
                read.assert_called_once_with(Path.cwd(), "ffprobe")
                build.assert_not_called()
                reuse.assert_not_called()
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    module.main(["--render", "--verify-existing-production", "--production-root", "."])

    def test_reject_rebuild_before_io(self):
        for module, _ in gate.HISTORY.values():
            for action, args in ((module.build_inputs, (None,)), (module.load_existing_inputs, (None,)),
                                 (module.render, (None, {})), (module.main, ([],))):
                with self.assertRaisesRegex(ValueError, contract.PHASE_HOLD):
                    action(*args)

    def test_reject_lookalike_media_or_regenerated_receipt(self):
        media = [dict(edition=name, sha256=name*32, frame_count=766, width=416, height=232, frame_rate="30/1",
                      video_codec="h264", audio_codec="aac", audio_sample_rate=48000, audio_channels=2)
                 for name in ("none", "ja", "zh")]
        with TemporaryDirectory() as work:
            folder = Path(work)/"family"
            paths = [folder.parent/"PRODUCTION_VERIFICATION.json",
                     folder/"manifests/family_editions_manifest.json", folder/"qa/automated_qa.json"]
            for p in paths:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({"media": media}), encoding="utf-8")
            hashes = tuple(hashlib.sha256(p.read_bytes()).hexdigest().upper() for p in paths)
            with patch.dict(archive.ARCHIVES, {"test": hashes}):
                report = archive.archive_receipt(folder, "test", media)
                self.assertFalse(any(report[k] for k in ("render_allowed", "human_approved", "upload")))
                for wrong in (media[::-1], media[:-1], [dict(media[0], sha256="0"*64), *media[1:]]):
                    with self.assertRaisesRegex(ValueError, "not bound"):
                        archive.archive_receipt(folder, "test", wrong)
                for p in paths:
                    raw = p.read_bytes()
                    p.write_bytes(raw+b" ")
                    with self.assertRaisesRegex(ValueError, "evidence changed"):
                        archive.archive_receipt(folder, "test", media)
                    p.write_bytes(raw)


if __name__ == "__main__":
    unittest.main()
