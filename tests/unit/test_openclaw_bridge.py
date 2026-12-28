from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ops.scripts.openclaw_bridge as bridge


class OpenClawBridgeTests(unittest.TestCase):
    def test_direct_cli_imports_without_pythonpath(self) -> None:
        root = Path(__file__).resolve().parents[2]
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        result = subprocess.run(
            [sys.executable, str(root / "infrastructure/ops/scripts/openclaw_bridge.py"), "--help"],
            cwd=root, env=env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_redaction_removes_secrets(self) -> None:
        text = 'Authorization: Bearer abcdefghijklmnop access_token="token-value-123" api_secret: verysecretvalue'
        redacted = bridge.redact_text(text)
        self.assertNotIn("abcdefghijklmnop", redacted)
        self.assertNotIn("token-value-123", redacted)
        self.assertNotIn("verysecretvalue", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_refuse_is_read_only_and_non_ok(self) -> None:
        result = bridge.command_refuse(argparse.Namespace(request=["place", "order"]))
        self.assertFalse(result["ok"])
        self.assertFalse(result["safety"]["mutations_allowed"])
        self.assertIn("read-only", result["reason"])

    def test_hermes_reads_skill_registry_without_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "intelligence" / "agents" / "proposals" / "hermes_skills" / "skill-one"
            skill_dir.mkdir(parents=True)
            (skill_dir / "skill.json").write_text(json.dumps({
                "id": "skill-one",
                "title": "Skill One",
                "status": "PROPOSED",
                "risk_level": "LOW",
            }), encoding="utf-8")
            with mock.patch.object(bridge, "REPO_ROOT", root):
                result = bridge.command_hermes(argparse.Namespace())
            self.assertTrue(result["ok"])
            self.assertEqual(result["proposed_skills"][0]["id"], "skill-one")

    def test_status_uses_get_only_fetches(self) -> None:
        calls = []

        def fake_fetch(path: str, timeout: float = 2.0):
            calls.append(path)
            return {"path": path}

        with mock.patch.object(bridge, "fetch_json", side_effect=fake_fetch):
            result = bridge.command_status(argparse.Namespace())
        self.assertTrue(result["ok"])
        self.assertIn("/internal/health", calls)
        self.assertIn("/internal/latency", calls)
        self.assertFalse(result["safety"]["kill_switch_access"])

    def test_review_notes_write_only_under_openclaw_reviews_and_redact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(bridge, "REPO_ROOT", root), mock.patch.object(bridge, "REVIEW_ROOT", root / "intelligence" / "openclaw" / "reviews"):
                result = bridge.command_review(argparse.Namespace(
                    title="Session observation",
                    body='Observed latency. access_token="secret-token-value"',
                    source="test",
                    decision="OBSERVATION",
                    tags=["latency", "paper"],
                ))
            self.assertTrue(result["ok"])
            created = result["created"]
            md_path = Path(created["markdown_path"])
            json_path = Path(created["json_path"])
            self.assertTrue(str(md_path).startswith(str(root / "intelligence" / "openclaw" / "reviews")))
            self.assertTrue(md_path.exists())
            self.assertTrue(json_path.exists())
            self.assertNotIn("secret-token-value", md_path.read_text(encoding="utf-8"))
            self.assertIn("[REDACTED]", json_path.read_text(encoding="utf-8"))

    def test_reviews_lists_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = root / "intelligence" / "openclaw" / "reviews" / "20260512"
            notes.mkdir(parents=True)
            (notes / "note.md").write_text("# Note\n", encoding="utf-8")
            with mock.patch.object(bridge, "REVIEW_ROOT", root / "intelligence" / "openclaw" / "reviews"):
                result = bridge.command_reviews(argparse.Namespace(limit=5))
            self.assertTrue(result["ok"])
            self.assertEqual(len(result["reviews"]), 1)

    def test_skill_status_updates_skill_and_writes_review_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "intelligence" / "agents" / "proposals" / "hermes_skills" / "skill-one"
            skill_dir.mkdir(parents=True)
            (skill_dir / "skill.json").write_text(json.dumps({
                "id": "skill-one",
                "title": "Skill One",
                "status": "PROPOSED",
                "risk_level": "LOW",
            }), encoding="utf-8")
            (skill_dir / "SKILL_PROPOSAL.md").write_text("# Skill One\n", encoding="utf-8")
            with mock.patch.object(bridge, "REPO_ROOT", root), mock.patch.object(bridge, "REVIEW_ROOT", root / "intelligence" / "openclaw" / "reviews"):
                result = bridge.command_skill_status(argparse.Namespace(
                    id="skill-one",
                    status="REVIEWED",
                    reason='Operator approved the review. api_secret: verysecretvalue',
                    source="test-openclaw",
                    tags=["approval"],
                ))
            self.assertTrue(result["ok"])
            self.assertEqual(result["old_status"], "PROPOSED")
            self.assertEqual(result["new_status"], "REVIEWED")
            self.assertFalse(result["runtime_import"])
            updated = json.loads((skill_dir / "skill.json").read_text(encoding="utf-8"))
            self.assertEqual(updated["status"], "REVIEWED")
            review_note = Path(result["review_note"]["markdown_path"])
            self.assertTrue(review_note.exists())
            text = review_note.read_text(encoding="utf-8")
            self.assertIn("skill-one", text)
            self.assertNotIn("verysecretvalue", text)
            self.assertIn("[REDACTED]", text)

    def test_skill_status_missing_skill_is_non_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(bridge, "REPO_ROOT", root):
                result = bridge.command_skill_status(argparse.Namespace(
                    id="missing-skill",
                    status="REJECTED",
                    reason="not useful",
                    source="test",
                    tags=[],
                ))
            self.assertFalse(result["ok"])
            self.assertIn("not found", result["reason"])


if __name__ == "__main__":
    unittest.main()
