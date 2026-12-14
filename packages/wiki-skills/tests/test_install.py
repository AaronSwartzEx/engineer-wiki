from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
INSTALLER_PATH = ROOT / "scripts" / "install.py"
SPEC = importlib.util.spec_from_file_location("engineer_wiki_skills_install", INSTALLER_PATH)
assert SPEC and SPEC.loader
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def test_online_install_copies_aggregate_and_independent_skills(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "agent-skills"
            with patch.object(installer.subprocess, "run") as run:
                self.assertEqual(installer.main(["--target", str(target)]), 0)

            run.assert_called_once()
            command = run.call_args.args[0]
            self.assertIn(str(installer.BUNDLE_ROOT / "packages" / "wiki-document"), command)
            for name in ("llm-wiki", *installer.SKILL_NAMES):
                self.assertTrue((target / name / "SKILL.md").is_file())

    def test_existing_skill_is_not_overwritten_without_force(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "agent-skills"
            (target / "wiki-query").mkdir(parents=True)
            marker = target / "wiki-query" / "custom.md"
            marker.write_text("keep me", encoding="utf-8")
            with patch.object(installer.subprocess, "run") as run:
                with self.assertRaises(SystemExit):
                    installer.main(["--target", str(target)])
            run.assert_not_called()
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep me")

    def test_offline_install_uses_only_the_bundled_wheelhouse(self):
        with tempfile.TemporaryDirectory() as temp:
            bundle = Path(temp)
            wheelhouse = bundle / "wheelhouse"
            wheelhouse.mkdir()
            (wheelhouse / "engineer_wiki_document-0.1.0-py3-none-any.whl").write_bytes(b"wheel")
            target = bundle / "agent-skills"
            with patch.object(installer, "BUNDLE_ROOT", bundle):
                with patch.object(installer.subprocess, "run") as run:
                    self.assertEqual(
                        installer.main(["--target", str(target), "--offline"]),
                        0,
                    )
            command = run.call_args.args[0]
            self.assertIn("--no-index", command)
            self.assertIn("--find-links", command)
            self.assertIn(str(wheelhouse), command)
            self.assertEqual(command[-1], "engineer-wiki-document")


if __name__ == "__main__":
    unittest.main()
