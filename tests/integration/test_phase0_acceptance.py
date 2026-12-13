from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from engineer_wiki_document import PARSER_VERSION, parse_document_path
from engineer_wiki_web.deepquery_snapshot import build_raw_catalog, materialize_raw_file
from engineer_wiki_web.deepquery_view import (
    prepare_deepquery_view,
    set_tree_readonly,
    set_tree_writable,
    write_deepquery_manifest,
)
from engineer_wiki_web.deepquery_worker import DeepQueryAnswer, verify_deepquery_citations
from engineer_wiki_web.graph import build_graph
from engineer_wiki_web.models import KnowledgeBase
from engineer_wiki_web.reader import load_snapshot_data
from engineer_wiki_web.search import search_snapshot
from engineer_wiki_web.skill_discovery import discover_skills


ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / ".baseline"
WIKI_REPO = BASELINE / "engineer-llm-wiki"
DOCUMENT_SKILL_REPO = BASELINE / "engineer-wiki-document-skill"
DOCUMENT_WORKER_REPO = BASELINE / "engineer-wiki-document-worker"
FIXTURE = ROOT / "tests" / "fixtures" / "engineering-wiki-sample"
RAW_REVISION = "sha256:2ce88416cee42c393abe8d8c913361e56e3cdeb2ed8e02eb83830018922b9a0d"
DOCX_SHA256 = "c4435a85346871a7540f4bac85d4f69c3c5be01fb9a49010e48154603f044565"


def _workspace(tmp_path: Path) -> tuple[Path, KnowledgeBase]:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    shutil.copytree(FIXTURE / "wiki", workspace / "wiki")
    shutil.copytree(FIXTURE / "raw", workspace / "raw")
    knowledge_base = KnowledgeBase(
        knowledge_base_id="engineering-sample",
        display_name="Engineering Sample",
        path="wiki",
        raw_sources=[{
            "id": "engineering-sample",
            "adapter": "filesystem",
            "location": "raw",
        }],
    )
    return workspace, knowledge_base


def test_wiki_validator_and_web_reader_search_graph_share_the_same_wiki(tmp_path):
    workspace, knowledge_base = _workspace(tmp_path)
    validator = WIKI_REPO / "skills" / "wiki-lint" / "scripts" / "validate.py"
    completed = subprocess.run(
        [sys.executable, str(validator), str(workspace / "wiki"), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    report = json.loads(completed.stdout)
    assert report["deterministic_status"] == "PASS"
    assert report["evidence_checked"] == 2
    # Structural PASS deliberately does not claim that historical Raw content was reopened.
    assert report["evidence_content_status"] == "NOT_CHECKED"
    assert report["evidence_content_unverified"] == 2

    snapshot = load_snapshot_data(knowledge_base, workspace, use_cache=False)
    assert snapshot["page_count"] == 2
    assert snapshot["warning_count"] == 0
    startup_page = next(
        page for page in snapshot["page_details"].values()
        if page["path"] == "architecture/startup.md"
    )
    assert "Maintainer note (manual)" in startup_page["markdown"]

    search = search_snapshot(
        knowledge_base, workspace, snapshot, query="500 ms",
    )
    assert search["total"] == 1
    assert search["results"][0]["path"] == "architecture/startup.md"
    assert "500 ms" in search["results"][0]["snippet"]

    graph = build_graph(knowledge_base, snapshot)
    assert {node["path"] for node in graph["nodes"]} == {
        "index.md", "architecture/startup.md",
    }
    assert graph["edges"], "The explicit index.md -> startup.md link must be represented."


def test_skill_cli_and_web_worker_parser_outputs_match():
    docx = FIXTURE / "raw" / "docs" / "startup-design.docx"
    worker_api_result = parse_document_path(docx)
    assert worker_api_result["parser_version"] == PARSER_VERSION == "1.0.0"
    assert worker_api_result["source"]["sha256"] == DOCX_SHA256

    skill_parser_target = BASELINE / "parser-skill"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(skill_parser_target)
    completed = subprocess.run(
        [
            sys.executable, "-m", "engineer_wiki_document",
            "parse", str(docx),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    skill_cli_result = json.loads(completed.stdout)

    # Skill CLI (current package baseline) and Web Worker API (the exact
    # commit pinned by the old Web pyproject.toml) must emit the same contract.
    assert skill_cli_result == worker_api_result
    blocks = {block["locator"]: block for block in worker_api_result["blocks"]}
    expected = {
        "paragraph:1": ("paragraph", "Startup Design"),
        "paragraph:2": (
            "paragraph",
            "The startup sequence waits for service readiness.",
        ),
        "table:1/row:1/cell:1": ("table_cell", "Parameter"),
        "table:1/row:1/cell:2": ("table_cell", "Timeout is 500 ms"),
        "section:1/header/paragraph:1": (
            "header", "Engineering Specification",
        ),
    }
    for locator, (kind, text) in expected.items():
        assert locator in blocks
        assert blocks[locator]["kind"] == kind
        assert blocks[locator]["text"] == text


def test_web_worker_materializes_and_verifies_docx_evidence(tmp_path):
    workspace, knowledge_base = _workspace(tmp_path)
    catalog = build_raw_catalog(
        knowledge_base, workspace, tmp_path / "catalog",
    )
    source_id = "engineering-sample"
    assert catalog.sources[source_id].revision == RAW_REVISION

    raw_view = tmp_path / "raw-view"
    manifest = prepare_deepquery_view(catalog, raw_view)
    set_tree_writable(raw_view)
    try:
        loaded = materialize_raw_file(
            catalog, source_id, "docs/startup-design.docx", raw_view,
        )
        source = next(item for item in manifest["sources"] if item["id"] == source_id)
        source["files"].append(loaded)
        write_deepquery_manifest(raw_view, manifest)
        set_tree_readonly(raw_view)

        revision = source["revision"]
        locators = [
            "paragraph:1",
            "paragraph:2",
            "table:1/row:1/cell:2",
            "section:1/header/paragraph:1",
        ]
        answer = DeepQueryAnswer.validate_answer({
            "outcome": "PASS",
            "answer": "The shared design document confirms the startup behavior and timeout.",
            "citations": [
                {
                    "source_id": source_id,
                    "revision": revision,
                    "path": "docs/startup-design.docx",
                    "locator": locator,
                }
                for locator in locators
            ],
        })
        verified = verify_deepquery_citations(answer, manifest, raw_view)

        assert [item["locator"] for item in verified] == locators
        assert all(item["verified"] is True for item in verified)
        assert all(item["file_sha256"] == DOCX_SHA256 for item in verified)
        assert all(item["parser_version"] == PARSER_VERSION for item in verified)
        by_locator = {item["locator"]: item for item in verified}
        assert by_locator["table:1/row:1/cell:2"]["document_kind"] == "table_cell"
        assert "Timeout is 500 ms" in "\n".join(
            by_locator["table:1/row:1/cell:2"]["preview_lines"]
        )
        assert by_locator["section:1/header/paragraph:1"]["document_kind"] == "header"
    finally:
        if raw_view.exists():
            set_tree_writable(raw_view)


def test_legacy_trae_skill_discovery_conflict_and_upgrade_fingerprint(tmp_path):
    installed_root = tmp_path / "home" / ".trae-cn" / "skills"
    for name in ("wiki-query", "wiki-deepquery"):
        source = WIKI_REPO / "skills" / name
        destination = installed_root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination)

    home = installed_root.parents[1]
    initial = discover_skills(home)
    initial_by_name = {item["name"]: item for item in initial["skills"]}
    assert initial["agent_load_state"] == "unknown"
    assert initial_by_name["wiki-query"]["status"] == "available"
    assert initial_by_name["wiki-deepquery"]["status"] == "available"
    original_fingerprint = initial_by_name["wiki-query"]["fingerprint"]

    duplicate_root = home / ".trae" / "skills"
    shutil.copytree(installed_root, duplicate_root)
    duplicate_skill = duplicate_root / "wiki-query" / "SKILL.md"
    duplicate_content = duplicate_skill.read_text(encoding="utf-8")
    duplicate_skill.write_text(
        duplicate_content.replace(
            "description:", "description: conflicting",
            1,
        ),
        encoding="utf-8",
    )
    conflict = discover_skills(home)
    conflict_by_name = {item["name"]: item for item in conflict["skills"]}
    assert conflict_by_name["wiki-query"]["status"] == "conflict"
    assert conflict_by_name["wiki-query"]["fingerprint"] is None

    shutil.rmtree(home / ".trae")
    installed_skill = installed_root / "wiki-query" / "SKILL.md"
    installed_skill.write_text(
        installed_skill.read_text(encoding="utf-8") + "\n<!-- simulated upgrade -->\n",
        encoding="utf-8",
    )
    upgraded = discover_skills(home)
    upgraded_by_name = {item["name"]: item for item in upgraded["skills"]}
    assert upgraded_by_name["wiki-query"]["status"] == "available"
    assert upgraded_by_name["wiki-query"]["fingerprint"] != original_fingerprint
    # Discovery proves file availability and version drift, not ACP Agent load state.
    assert upgraded["agent_load_state"] == "unknown"
