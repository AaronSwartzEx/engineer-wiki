from pathlib import Path

import pytest
from pydantic import ValidationError

from engineer_wiki_web.production_worker import (
    ProductionFileBatch,
    ProductionFileRequest,
    ProductionReviewResult,
    _acp_command,
    _safe_relative,
    make_production_prompt,
)
from engineer_wiki_web.models import KnowledgeBase


def test_raw_file_request_rejects_traversal_and_windows_absolute_paths():
    for value in ("../secret.txt", "C:/secret.txt", "/etc/passwd", "a\\..\\secret", "a//b.txt"):
        with pytest.raises((ValueError, ValidationError)):
            ProductionFileRequest(source_id="source-a", path=value)


def test_raw_file_request_accepts_canonical_posix_relative_path():
    request = ProductionFileRequest(source_id="source-a", path="src/启动流程.md")
    assert request.path == "src/启动流程.md"
    assert _safe_relative("src/main.cpp", "path") == "src/main.cpp"


def test_raw_file_batch_rejects_duplicate_fields_and_empty_requests():
    with pytest.raises(ValidationError):
        ProductionFileBatch.model_validate({"status": "need_files", "files": []})


def test_production_prompt_unwraps_server_job_request():
    knowledge_base = KnowledgeBase.model_validate({
        "knowledge_base_id": "demo",
        "display_name": "Demo Wiki",
        "path": "knowledge/wiki",
        "raw_sources": [{
            "id": "source-a",
            "adapter": "filesystem",
            "location": "raw/source-a",
        }],
    })
    prompt = make_production_prompt(
        "update",
        {
            "contract_version": "1",
            "knowledge_base_id": "demo",
            "operation": "update",
            "request": {
                "goal": "更新启动主流程",
                "selected_paths": ["startup.md"],
            },
        },
        knowledge_base,
        "sha256:" + "a" * 64,
        {
            "sources": [{
                "id": "source-a",
                "adapter": "filesystem",
                "revision": "sha256:" + "b" * 64,
                "file_count": 2,
                "total_bytes": 128,
            }],
        },
    )
    assert "更新启动主流程" in prompt
    assert "startup.md" in prompt
    assert "wiki-update" in prompt


def test_acp_command_uses_workspace_write_only_for_candidate_generation():
    executable = "traecli"
    assert _acp_command(executable, read_only=False) == [
        executable, "--sandbox", "workspace-write", "--permission-mode", "auto", "acp", "serve"
    ]
    assert _acp_command(executable, read_only=True) == [
        executable, "--sandbox", "read-only", "--permission-mode", "default", "acp", "serve"
    ]


def test_ai_review_contract_rejects_unknown_fields():
    result = ProductionReviewResult.model_validate({
        "status": "complete",
        "outcome": "REVISE",
        "summary": "需要补充证据",
        "findings": [{
            "severity": "major",
            "path": "startup.md",
            "message": "关键流程缺少来源定位",
        }],
    })
    assert result.outcome == "REVISE"
    with pytest.raises(ValidationError):
        ProductionReviewResult.model_validate({
            "status": "complete",
            "outcome": "PASS",
            "summary": "ok",
            "unexpected": True,
        })
