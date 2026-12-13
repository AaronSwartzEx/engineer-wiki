#!/usr/bin/env python3
"""Build a complete, platform-specific offline bundle for Engineer Wiki Skills."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build Skills plus the shared DOCX Parser and all runtime wheels."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "dist" / "wiki-skills-offline",
        help="Output directory (default: dist/wiki-skills-offline).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace the output directory if it already exists.",
    )
    args = parser.parse_args()
    output = args.output.expanduser().resolve()

    if output.exists():
        if not args.force:
            parser.error(f"输出目录已存在；确认后使用 --force 重建：{output}")
        shutil.rmtree(output)
    output.mkdir(parents=True)

    parser_builder = REPO_ROOT / "packages" / "wiki-document" / "scripts" / "build_offline.py"
    if not parser_builder.is_file():
        parser.error(f"找不到共享 Parser 离线构建脚本：{parser_builder}")

    # The Parser builder creates output/wheelhouse and a platform/Python manifest.
    subprocess.run(
        [sys.executable, str(parser_builder), "--output", str(output)],
        check=True,
    )

    packaged_skills = output / "packages" / "wiki-skills"
    packaged_skills.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        PACKAGE_ROOT,
        packaged_skills,
        ignore=shutil.ignore_patterns(
            "__pycache__",
            ".pytest_cache",
            "*.py[cod]",
            "dist",
            "tests",
            "build_offline.py",
            "verify_offline_install.py",
        ),
    )

    guide = """# Engineer Wiki Skills - Offline Bundle

This bundle contains the five Engineer Wiki Skills, the aggregate llm-wiki
entry, the shared engineer-wiki-document wheel, and all runtime dependencies.

Use the same operating system, CPU architecture and Python major/minor version
recorded in manifest.json.

Install everything in one command from this directory:

    python packages/wiki-skills/scripts/install.py --target <agent-skills-directory> --offline

The installer copies the Skills and installs the shared DOCX Parser from the
local wheelhouse using pip --no-index. No GitHub, PyPI, or other network access
is required.

The target path is the Skills directory used by the Agent host. The installer
does not guess a host-specific path. Existing managed directories are not
overwritten unless --force is explicitly supplied.
"""
    (output / "INSTALL.md").write_text(guide, encoding="utf-8")
    print(f"Engineer Wiki Skills offline bundle created: {output}")
    print(f"Wheelhouse: {output / 'wheelhouse'}")
    print(f"Skills: {packaged_skills}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
