from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="engineer-wiki-document-offline-") as temp:
        root = Path(temp)
        bundle = root / "bundle"
        subprocess.run(
            [
                sys.executable,
                str(project_root / "scripts" / "build_offline.py"),
                "--output",
                str(bundle),
            ],
            cwd=project_root,
            check=True,
        )

        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = (
            environment / "Scripts" / "python.exe"
            if os.name == "nt"
            else environment / "bin" / "python"
        )
        subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--no-index",
                "--find-links",
                str(bundle / "wheelhouse"),
                "engineer-wiki-document",
            ],
            check=True,
        )
        subprocess.run(
            [str(python), "-m", "engineer_wiki_document", "--help"],
            check=True,
        )
        smoke_test = (
            "from io import BytesIO; "
            "from docx import Document; "
            "from engineer_wiki_document import parse_document_bytes; "
            "document = Document(); "
            "document.add_paragraph('offline smoke test'); "
            "stream = BytesIO(); "
            "document.save(stream); "
            "parsed = parse_document_bytes(stream.getvalue(), 'offline.docx'); "
            "assert parsed['blocks'][0]['text'] == 'offline smoke test'"
        )
        subprocess.run([str(python), "-c", smoke_test], check=True)
        subprocess.run(
            [str(python), "-m", "pip", "check"],
            check=True,
        )
    print("Offline wheelhouse installation and DOCX parsing verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
