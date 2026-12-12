import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools.frida_runtime_probe import (
    build_native416_authoritative_longform_review_hub as hub,
)


def media_probe(frame_count=300):
    return {
        "duration_seconds": frame_count / 30,
        "frame_count": frame_count,
        "width": 416,
        "height": 232,
        "frame_rate": "30/1",
        "video_codec": "h264",
        "audio_codec": "aac",
        "audio_sample_rate": 48000,
        "audio_channels": 2,
        "probe_sha256": "A" * 64,
    }


class Native416ReviewHubTests(unittest.TestCase):
    def make_plan(self, root: Path, *, family="ac1101"):
        media = []
        for edition in hub.EDITIONS:
            source = root / f"{family}__{edition}.mp4"
            source.write_bytes((edition * 20).encode("ascii"))
            media.append(
                {
                    "edition": edition,
                    "path": str(source),
                    "sha256": hub.file_sha256(source),
                    **media_probe(),
                }
            )
        evidence = root / "PRODUCTION_VERIFICATION.json"
        evidence.write_text(
            json.dumps(
                {
                    "status": "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
                    "media": media,
                }
            ),
            encoding="utf-8",
        )
        hub_root = root / "hub"
        return {
            "schema": hub.SCHEMA,
            "release_id": "authority_test_v1",
            "hub_root": str(hub_root),
            "expected_previous_current_target": str(root / "previous"),
            "expected_group_count": 1,
            "expected_edition_file_count": 3,
            "groups": [
                {
                    "review_group_id": f"{family}_exhaustive",
                    "family": family,
                    "title": f"测试完整合集_{family}",
                    "content_type": "story",
                    "event_container_count": 5,
                    "unique_complete_presentation_count": 4,
                    "evidence": {
                        "kind": "production_verification_media",
                        "path": str(evidence),
                        "sha256": hub.file_sha256(evidence),
                    },
                    "media": media,
                }
            ],
        }

    def test_safe_filename_and_forbidden_title_characters(self):
        self.assertEqual(hub.safe_filename("完整合集_ac1101", "zh"), "完整合集_ac1101__zh.mp4")
        self.assertEqual(hub.safe_filename("资料合集_ac7118", "material"), "资料合集_ac7118.mp4")
        with self.assertRaises(hub.ReviewHubError):
            hub.safe_filename("bad/name_ac1101", "zh")

    def test_v11_revision_replaces_only_six_clock_repairs_with_pinned_base(self):
        folder = Path(hub.__file__).parent / "series_proposals"
        base = hub.read_plan(folder / "native416_authoritative_longform_review_hub_v10_20261212.json")
        plan = hub.read_plan(folder / "native416_authoritative_longform_review_hub_v11_20261212.json")
        self.assertEqual([x["family"] for x, y in zip(base["groups"], plan["groups"]) if x != y],
                         list(hub.REPAIRED_CHAPTERS))
        self.assertEqual(len(plan["groups"]), 33)
        self.assertEqual(len({x["sha256"] for g in plan["groups"] for x in g["media"]}), 77)
        self.assertFalse(any("v102_ac0908" in x["path"] or "v252_ac0005" in x["path"]
                             for g in plan["groups"] for x in g["media"]))

    def test_revision_requires_known_sibling_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base.json"
            rev = Path(tmp) / "revision.json"
            hub.write_json(base, self.make_plan(Path(tmp)))
            hub.write_json(rev, {"schema": hub.SCHEMA, "release_id": "test_update",
                                 "base_plan": {"filename": base.name, "sha256": hub.file_sha256(base)},
                                 "replace_groups": [{"family": "ac0002"}]})
            with self.assertRaisesRegex(hub.ReviewHubError, "unknown replacement"):
                hub.read_plan(rev)
            base.write_bytes(b"{}")
            with self.assertRaisesRegex(hub.ReviewHubError, "base plan mismatch"):
                hub.read_plan(rev)

    def test_media_contract_rejects_non_native_canvas(self):
        expected = media_probe()
        actual = dict(expected, width=512)
        with self.assertRaisesRegex(hub.ReviewHubError, "width"):
            hub.validate_media_contract(expected, actual, "fixture")

    def test_plan_rejects_quarantined_family(self):
        self.assertFalse(hub.excluded("Temp/tmp1807b441/PRODUCTION_VERIFICATION.json"))
        for label in ("P16", "new_p17_v2", "P18修订", "v252_ac0005", "v216_ac0917"):
            self.assertTrue(hub.excluded(label))
        with tempfile.TemporaryDirectory() as tmp:
            plan = self.make_plan(Path(tmp), family="ac6003")
            with self.assertRaisesRegex(hub.ReviewHubError, "quarantined"):
                hub.validate_plan(plan)

    def test_bad_duration_or_negative_timing_gate(self):
        for duration in (float("nan"), 9, 0):
            probe = dict(media_probe(), duration_seconds=duration)
            with self.assertRaisesRegex(hub.ReviewHubError, "duration_seconds"):
                hub.validate_media_contract(probe, probe, "fixture")
        with tempfile.TemporaryDirectory() as tmp:
            plan = self.make_plan(Path(tmp))
            group = plan["groups"][0]
            binding = group["evidence"]
            path = Path(binding["path"])
            payload = json.loads(path.read_text(encoding="utf-8"))
            for key, value in (("child_local_only_timing_leak_count", 1),
                               ("blocked_p16_p17_p18_leak_count", 1),
                               ("strict_no_bgm", False)):
                hub.write_json(path, {**payload, key: value})
                binding["sha256"] = hub.file_sha256(path)
                with self.assertRaisesRegex(hub.ReviewHubError, "unsafe timing or audio"):
                    hub.validate_plan(plan)

    @mock.patch.object(hub, "probe_media", return_value=media_probe())
    def test_reject_duplicate_media_and_with_bgm(self, _probe):
        with tempfile.TemporaryDirectory() as tmp:
            plan = self.make_plan(Path(tmp))
            group = plan["groups"][0]
            group["audio_profile"] = "with_bgm"
            with self.assertRaisesRegex(hub.ReviewHubError, "audio profile"):
                hub.validate_plan(plan)
            group["audio_profile"] = "no_bgm"
            group["media"][1] = dict(group["media"][0], edition="ja")
            binding = group["evidence"]
            path = Path(binding["path"])
            hub.write_json(path, {"status": "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
                                  "media": group["media"]})
            binding["sha256"] = hub.file_sha256(path)
            with self.assertRaisesRegex(hub.ReviewHubError, "duplicate review media"):
                hub.validate_plan(plan)

    def test_silent_scene_is_not_proof_of_no_event_sound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = self.make_plan(root, family="ac0005")
            group = plan["groups"][0]
            group["media"] = group["media"][:1]
            path = root / "components.csv"
            path.write_text("root,leaf_request_id,start_ms,leaf_sound_code,event_key\n"
                            "ac0005,679,0,2300,*LcFELU7\n", encoding="utf-8")
            plan["singleton_component_audit"] = {"path": str(path), "sha256": hub.file_sha256(path)}
            with self.assertRaisesRegex(hub.ReviewHubError, "ac0005 title SE"):
                hub.validate_plan(plan)
            group["evidence"]["kind"] = "title_se_revision"
            hub._check_singletons(plan, [group])
            path.write_bytes(b"root\n")
            with self.assertRaisesRegex(hub.ReviewHubError, "digest mismatch"):
                hub.validate_plan(plan)

    @mock.patch.object(hub, "probe_media", side_effect=lambda *_args, **_kwargs: media_probe())
    def test_none_only_and_material_singletons_are_valid(self, _probe):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for family, edition, content_type in (
                ("ac7002", "none", "story"),
                ("ac7118", "material", "material"),
            ):
                source = root / f"{family}__{edition}.mp4"
                source.write_bytes(family.encode("ascii"))
                media = {
                    "edition": edition,
                    "path": str(source),
                    "sha256": hub.file_sha256(source),
                    **media_probe(),
                }
                evidence = root / f"{family}_verification.json"
                evidence.write_text(
                    json.dumps(
                        {
                            "status": "AUTOMATED_QA_PASSED_HUMAN_PLAYBACK_REQUIRED",
                            "media": [media],
                        }
                    ),
                    encoding="utf-8",
                )
                plan = {
                    "schema": hub.SCHEMA,
                    "release_id": f"authority_{family}_test",
                    "hub_root": str(root / "hub"),
                    "expected_previous_current_target": str(root / "previous"),
                    "expected_group_count": 1,
                    "expected_edition_file_count": 1,
                    "groups": [
                        {
                            "review_group_id": f"{family}_exhaustive",
                            "family": family,
                            "title": f"完整合集_{family}",
                            "content_type": content_type,
                            "audio_profile": "silent" if edition == "material" else "no_bgm",
                            "event_container_count": 1,
                            "unique_complete_presentation_count": 1,
                            "evidence": {
                                "kind": "production_verification_media",
                                "path": str(evidence),
                                "sha256": hub.file_sha256(evidence),
                            },
                            "media": [media],
                        }
                    ],
                }
                validated = hub.validate_plan(plan)
                expected_relative = (
                    f"MATERIAL/完整合集_{family}.mp4"
                    if edition == "material"
                    else f"NONE/story/完整合集_{family}__none.mp4"
                )
                self.assertEqual(validated[0]["media"][0]["relative_path"], expected_relative)

    @mock.patch.object(hub, "probe_media", side_effect=lambda *_args, **_kwargs: media_probe())
    def test_dry_run_validates_without_creating_hub(self, _probe):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = self.make_plan(root)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            result = hub.build(plan_path, dry_run=True, publish_current_link=False)
            self.assertEqual(result["status"], "PASS_DRY_RUN")
            self.assertFalse(Path(plan["hub_root"]).exists())

    @mock.patch.object(hub, "probe_media", side_effect=lambda *_args, **_kwargs: media_probe())
    def test_exhaustive_longform_verification_binds_plan_and_outputs(self, _probe):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            product = root / "ac7101"
            video = product / "video"
            manifests = product / "manifests"
            video.mkdir(parents=True)
            manifests.mkdir()
            production_plan = root / "production_plan.json"
            production_plan.write_text("{}\n", encoding="utf-8")
            media = []
            outputs = []
            for edition in hub.EDITIONS:
                source = video / f"ac7101__{edition}.mp4"
                source.write_bytes((edition * 20).encode("ascii"))
                row = {
                    "edition": edition,
                    "path": str(source),
                    "sha256": hub.file_sha256(source),
                    **media_probe(),
                }
                media.append(row)
                outputs.append(
                    {
                        "edition": edition,
                        "relative_path": f"video/{source.name}",
                        "sha256": row["sha256"],
                        "media_qa": {
                            "probe": {
                                "streams": [
                                    {
                                        "codec_type": "video",
                                        "nb_read_frames": "300",
                                        "width": 416,
                                        "height": 232,
                                        "r_frame_rate": "30/1",
                                        "codec_name": "h264",
                                    },
                                    {
                                        "codec_type": "audio",
                                        "codec_name": "aac",
                                        "sample_rate": "48000",
                                        "channels": 2,
                                    },
                                ]
                            }
                        },
                    }
                )
            evidence = manifests / "VERIFICATION_RECORD.json"
            evidence.write_text(
                json.dumps(
                    {
                        "result": "PASS_HUMAN_PLAYBACK_REQUIRED",
                        "plan_path": str(production_plan),
                        "plan_file_sha256": hub.file_sha256(production_plan),
                        "outputs": outputs,
                    }
                ),
                encoding="utf-8",
            )
            plan = {
                "schema": hub.SCHEMA,
                "release_id": "authority_test_v2",
                "hub_root": str(root / "hub"),
                "expected_previous_current_target": str(root / "previous"),
                "expected_group_count": 1,
                "expected_edition_file_count": 3,
                "groups": [
                    {
                        "review_group_id": "ac7101_exhaustive",
                        "family": "ac7101",
                        "title": "测试完整合集_ac7101",
                        "content_type": "story",
                        "event_container_count": 3,
                        "unique_complete_presentation_count": 3,
                        "evidence": {
                            "kind": "exhaustive_unique_longform_verification",
                            "path": str(evidence),
                            "sha256": hub.file_sha256(evidence),
                        },
                        "media": media,
                    }
                ],
            }
            with self.assertRaisesRegex(hub.ReviewHubError, "retired longform"):
                hub.validate_plan(plan)
            plan["groups"][0].update(family="ac0998", review_group_id="ac0998_exhaustive",
                                     title="测试完整合集_ac0998")
            self.assertEqual(hub.validate_plan(plan)[0]["family"], "ac0998")

    @mock.patch.object(hub, "probe_media", side_effect=lambda *_args, **_kwargs: media_probe(frame_count=5515))
    def test_editorial_authority_accepts_duplicate_free_triple_edition_group(self, _probe):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = []
            for edition in hub.EDITIONS:
                source = root / f"ac0911__{edition}.mp4"
                source.write_bytes((edition * 20).encode("ascii"))
                media.append({
                    "edition": edition,
                    "path": str(source),
                    "sha256": hub.file_sha256(source),
                    **media_probe(frame_count=5515),
                })
            authority = root / "authority.json"
            authority.write_text(json.dumps({
                "status": "PRODUCTION_READY_HUMAN_PLAYBACK_REQUIRED_AFTER_RENDER",
                "event_container_count": 17,
                "canonical_presentation_count": 17,
                "canvas": [416, 232],
                "frame_rate": 30,
                "total_frames": 5515,
                "exact_duplicate_surplus_count": 0,
                "strict_no_bgm": {"excluded_sound_ids": [551, 552, 553]},
            }), encoding="utf-8")
            plan = {
                "schema": hub.SCHEMA,
                "release_id": "authority_ac0911_test",
                "hub_root": str(root / "hub"),
                "expected_previous_current_target": str(root / "previous"),
                "expected_group_count": 1,
                "expected_edition_file_count": 3,
                "groups": [{
                    "review_group_id": "ac0911_exhaustive",
                    "family": "ac0911",
                    "title": "全部分支完整合集_ac0911",
                    "content_type": "story",
                    "event_container_count": 17,
                    "unique_complete_presentation_count": 17,
                    "evidence": {
                        "kind": "editorial_exhaustive_authority_with_media",
                        "path": str(authority),
                        "sha256": hub.file_sha256(authority),
                    },
                    "media": media,
                }],
            }
            with self.assertRaisesRegex(hub.ReviewHubError, "retired longform"):
                hub.validate_plan(plan)
            plan["groups"][0].update(family="ac0999", review_group_id="ac0999_exhaustive",
                                     title="测试完整合集_ac0999")
            self.assertEqual(hub.validate_plan(plan)[0]["family"], "ac0999")

    @mock.patch.object(hub, "probe_media", side_effect=lambda *_args, **_kwargs: media_probe())
    def test_build_publishes_three_hardlinks_and_metadata(self, _probe):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = self.make_plan(root)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            result = hub.build(plan_path, dry_run=False, publish_current_link=False)
            release = Path(result["release_root"])
            self.assertTrue((release / "READY").is_file())
            index = json.loads((release / "HUMAN_REVIEW_INDEX.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index), 3)
            self.assertEqual([x["edition"] for x in index if x["primary_review"]], ["zh"])
            self.assertTrue((release / "ONE_PER_GROUP.csv").is_file())
            for row in index:
                self.assertTrue(os.path.samefile(row["source_file"], row["review_file"]))
            record = json.loads((release / "VERIFICATION_RECORD.json").read_text(encoding="utf-8"))
            self.assertEqual(record["source_target_samefile_count"], 3)
            self.assertEqual(record["p16_p17_p18_leak_count"], 0)


if __name__ == "__main__":
    unittest.main()
