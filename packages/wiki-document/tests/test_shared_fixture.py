from __future__ import annotations

import json
from pathlib import Path

from engineer_wiki_document import PARSER_VERSION, parse_document_path


ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "fixtures" / "engineering-wiki-sample"
DOCX = FIXTURE / "raw" / "docs" / "startup-design.docx"
EXPECTED = FIXTURE / "expected" / "document-parser-contract.json"


def test_parser_matches_the_monorepo_shared_docx_contract():
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    actual = parse_document_path(DOCX)

    assert actual["parser"] == expected["parser"] == "engineer-wiki-document"
    assert actual["parser_version"] == expected["parser_version"] == PARSER_VERSION == "1.0.0"
    assert actual["source"] == expected["source"]
    assert actual["blocks"] == expected["blocks"]
