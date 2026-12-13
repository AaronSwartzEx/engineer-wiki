#!/usr/bin/env python3
"""Verify that the Skills-only installer deploys the parser and runs offline."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
SKILL_NAMES = (
    "wiki-init",
    "wiki-ingest",
    "wiki-query",
    "wiki-deepquery",
    "wiki-update",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a complete offline Engineer Wiki Skills bundle.")
    parser.add_argument("--bundle", type=Path, required=True, help="Built offline bundle directory.")
    args = parser.parse_args()
    bundle = args.bundle.expanduser().resolve()
    installer = bundle / "packages" / "wiki-skills" / "scripts" / "install.py"
    if not installer.is_file():
        parser.error(f"离线包缺少 Skills 安装器：{installer}")

    with tempfile.TemporaryDirectory(prefix="engineer-wiki-skills-offline-") as temp:
        root = Path(temp)
        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = (
            environment / "Scripts" / "python.exe"
            if os.name == "nt"
            else environment / "bin" / "python"
        )
        target = root / "agent-skills"

        subprocess.run(
            [str(python), str(installer), "--target", str(target), "--offline"],
            check=True,
        )

        for name in ("llm-wiki", *SKILL_NAMES):
            skill_manifest = target / name / "SKILL.md"
            if not skill_manifest.is_file():
                raise RuntimeError(f"安装后缺少 Skill Manifest：{skill_manifest}")
        for name in ("wiki-ingest", "wiki-update"):
            validator = target / name / "scripts" / "validate.py"
            if not validator.is_file():
                raise RuntimeError(f"安装后缺少候选校验器：{validator}")

        subprocess.run([str(python), "-m", "engineer_wiki_document", "--help"], check=True)

        docx_path = root / "offline-fixture.docx"
        create_docx = (
            "import sys; from docx import Document; "
            "d=Document(); d.add_paragraph('offline paragraph'); "
            "t=d.add_table(rows=1, cols=1); t.cell(0,0).text='offline table cell'; "
            "d.save(sys.argv[1])"
        )
        subprocess.run([str(python), "-c", create_docx, str(docx_path)], check=True)
        parsed = subprocess.run(
            [str(python), "-m", "engineer_wiki_document", "parse", str(docx_path)],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        result = json.loads(parsed.stdout)
        locators = {block["locator"] for block in result["blocks"]}
        if "paragraph:1" not in locators or "table:1/row:1/cell:1" not in locators:
            raise RuntimeError(f"离线 DOCX 解析缺少预期 Locator：{sorted(locators)}")

        fixture = PACKAGE_ROOT / "tests" / "fixtures" / "wiki-lint" / "valid"
        validator = target / "wiki-ingest" / "scripts" / "validate.py"
        lint = subprocess.run(
            [str(python), str(validator), str(fixture), "--json"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        lint_report = json.loads(lint.stdout)
        if lint_report["deterministic_status"] != "PASS":
            raise RuntimeError(f"已安装 Skill 的 Validator 未通过：{lint_report}")

        subprocess.run([str(python), "-m", "pip", "check"], check=True)

    print("Offline Skills installation, shared Parser, DOCX locators and Validator verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
