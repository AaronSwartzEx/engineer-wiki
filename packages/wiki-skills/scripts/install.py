#!/usr/bin/env python3
"""Install the Engineer Wiki Skills bundle and its shared DOCX parser."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_NAMES = (
    "wiki-init",
    "wiki-ingest",
    "wiki-query",
    "wiki-deepquery",
    "wiki-update",
)

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ROOT = Path(__file__).resolve().parents[3]


def _remove_managed_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def _copy_aggregate_skill(target: Path) -> None:
    destination = target / "llm-wiki"
    destination.mkdir(parents=True)
    for name in ("SKILL.md", "README.md", "LICENSE"):
        shutil.copy2(PACKAGE_ROOT / name, destination / name)
    shutil.copytree(PACKAGE_ROOT / "docs", destination / "docs")
    shutil.copytree(PACKAGE_ROOT / "skills", destination / "skills")


def install(target: Path, offline: bool = False, force: bool = False) -> None:
    target = target.expanduser().resolve()
    destinations = [target / "llm-wiki", *(target / name for name in SKILL_NAMES)]
    existing = [path for path in destinations if path.exists() or path.is_symlink()]
    if existing and not force:
        names = ", ".join(str(path) for path in existing)
        raise FileExistsError(
            "受管 Skill 目录已存在；为避免覆盖人工修改，请先备份，或显式传入 --force："
            + names
        )

    if offline:
        wheelhouse = BUNDLE_ROOT / "wheelhouse"
        if not wheelhouse.is_dir() or not any(wheelhouse.glob("*.whl")):
            raise FileNotFoundError(
                f"离线 wheelhouse 不存在或没有 Wheel：{wheelhouse}。"
                "请使用完整的 Engineer Wiki Skills 离线包。"
            )
        pip_command = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            "--no-index",
            "--find-links",
            str(wheelhouse),
            "engineer-wiki-document",
        ]
    else:
        parser_source = BUNDLE_ROOT / "packages" / "wiki-document"
        if not (parser_source / "pyproject.toml").is_file():
            raise FileNotFoundError(
                f"找不到 Monorepo Parser 源码：{parser_source}。"
                "如果使用离线包，请添加 --offline。"
            )
        pip_command = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            str(parser_source),
        ]

    # Install the shared parser first. If dependency installation fails, do not
    # leave a partially installed set of Agent Skills.
    subprocess.run(pip_command, check=True)

    target.mkdir(parents=True, exist_ok=True)
    for path in existing:
        _remove_managed_path(path)

    _copy_aggregate_skill(target)
    for name in SKILL_NAMES:
        shutil.copytree(PACKAGE_ROOT / "skills" / name, target / name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Install the five independently discoverable Engineer Wiki Skills "
            "and the shared DOCX Parser into the current Python environment."
        )
    )
    parser.add_argument(
        "--target",
        type=Path,
        required=True,
        help="Agent host's Skills directory; the installer does not guess host-specific paths.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Install the Parser only from the wheelhouse bundled beside this installer.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace only the managed llm-wiki and wiki-* directories in --target.",
    )
    args = parser.parse_args(argv)
    try:
        install(args.target, offline=args.offline, force=args.force)
    except (FileExistsError, FileNotFoundError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print("Engineer Wiki Skills installed:")
    print("  llm-wiki (aggregate entry)")
    for name in SKILL_NAMES:
        print(f"  {name}")
    print("Shared DOCX Parser installed into:", sys.executable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
