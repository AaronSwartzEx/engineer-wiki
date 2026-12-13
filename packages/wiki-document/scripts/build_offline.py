from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import sysconfig
import tomllib
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    argument_parser = argparse.ArgumentParser(
        description="Build a platform-specific offline wheelhouse for Engineer Wiki Document."
    )
    argument_parser.add_argument(
        "--output",
        type=Path,
        default=project_root / "dist" / "offline",
        help="Output directory (default: dist/offline).",
    )
    args = argument_parser.parse_args()
    output = args.output.resolve()
    wheelhouse = output / "wheelhouse"
    wheelhouse.mkdir(parents=True, exist_ok=True)

    # A rebuild must not leave wheels from an older version or another platform.
    for item in wheelhouse.iterdir():
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()

    with (project_root / "pyproject.toml").open("rb") as stream:
        package_version = tomllib.load(stream)["project"]["version"]

    command = [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        "--wheel-dir",
        str(wheelhouse),
        str(project_root),
    ]
    print("Building runtime wheels for the current Python/platform...")
    subprocess.run(command, check=True)

    wheels = sorted(wheelhouse.glob("*.whl"))
    if not wheels:
        raise RuntimeError("pip wheel completed without producing any wheels")

    manifest = {
        "schema_version": 1,
        "package": "engineer-wiki-document",
        "package_version": package_version,
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_abi": sys.implementation.cache_tag,
        "platform": sysconfig.get_platform(),
        "machine": platform.machine(),
        "wheels": [
            {"filename": wheel.name, "size": wheel.stat().st_size, "sha256": sha256(wheel)}
            for wheel in wheels
        ],
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    install_guide = f"""# Offline installation

Use the same operating system, CPU architecture and Python major/minor version
recorded in manifest.json.

Run the install command from this directory (the directory containing wheelhouse):

    python -m pip install --no-index --find-links=wheelhouse engineer-wiki-document

Windows PowerShell:

    py -3.{sys.version_info.minor} -m pip install --no-index --find-links=wheelhouse engineer-wiki-document
"""
    (output / "INSTALL.md").write_text(install_guide, encoding="utf-8")
    print(f"Offline bundle created: {output}")
    print(f"Wheel count: {len(wheels)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
