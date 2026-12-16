from __future__ import annotations

import re
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class ProductionJobModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProductionJobInput(ProductionJobModel):
    goal: str = Field(min_length=1, max_length=4000)
    selected_paths: list[str] = Field(default_factory=list, max_length=500)

    @field_validator("selected_paths")
    @classmethod
    def validate_selected_paths(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("selected_paths 不能包含重复路径")
        for value in values:
            path = PurePosixPath(value)
            windows_path = PureWindowsPath(value)
            if (
                not value
                or value in {".", ".."}
                or "\x00" in value
                or "\\" in value
                or path.is_absolute()
                or windows_path.is_absolute()
                or bool(windows_path.drive)
                or any(part in {"", ".", ".."} for part in path.parts)
            ):
                raise ValueError("selected_paths 必须是安全的相对路径")
        return values


class ProductionJobCreateRequest(ProductionJobModel):
    """Public intent for an Ingest / Update job; server-side revisions are pinned separately."""

    contract_version: Literal["1"]
    idempotency_key: str = Field(min_length=1, max_length=128)
    knowledge_base_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    operation: Literal["ingest", "update", "import"]
    request: ProductionJobInput
    expected_base_snapshot_id: str | None = Field(default=None, min_length=1, max_length=128)
    expected_base_release_sequence: int | None = Field(default=None, ge=1)
    expected_raw_revisions: dict[str, str] | None = Field(default=None, max_length=50)

    @field_validator("expected_raw_revisions")
    @classmethod
    def validate_expected_raw_revisions(cls, values: dict[str, str] | None) -> dict[str, str] | None:
        if values is None:
            return None
        for source_id, revision in values.items():
            if not _KEY_RE.fullmatch(source_id):
                raise ValueError("expected_raw_revisions 包含无效 Raw Source ID")
            if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64}|sha256:[0-9a-f]{64})", revision):
                raise ValueError(f"expected_raw_revisions 包含无效 Revision：{source_id}")
        return values

    @model_validator(mode="after")
    def validate_expected_base_pair(self):
        if (self.expected_base_snapshot_id is None) != (self.expected_base_release_sequence is None):
            raise ValueError(
                "expected_base_snapshot_id 和 expected_base_release_sequence 必须同时提供"
            )
        if self.expected_raw_revisions is not None and self.expected_base_snapshot_id is None:
            raise ValueError(
                "expected_raw_revisions 必须同时提供 Published Head 前置条件"
            )
        return self

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        if not _KEY_RE.fullmatch(value):
            raise ValueError("idempotency_key 仅允许字母、数字、点、下划线、冒号和连字符")
        return value


class ReimportRequest(ProductionJobModel):
    """Explicitly freeze the current Markdown workspace as a reviewable Candidate."""

    contract_version: Literal["1"]
    idempotency_key: str = Field(min_length=8, max_length=128)
    reason: str = Field(min_length=1, max_length=1000)
    file_classifications: dict[str, list[str]] = Field(default_factory=dict, max_length=50_000)

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        if not _KEY_RE.fullmatch(value):
            raise ValueError("idempotency_key 仅允许字母、数字、点、下划线、冒号和连字符")
        return value

    @field_validator("file_classifications")
    @classmethod
    def validate_file_classifications(cls, values: dict[str, list[str]]) -> dict[str, list[str]]:
        for path_value, source_ids in values.items():
            path = PurePosixPath(path_value)
            windows_path = PureWindowsPath(path_value)
            if (
                not path_value
                or path_value in {".", ".."}
                or "\x00" in path_value
                or "\\" in path_value
                or path.is_absolute()
                or windows_path.is_absolute()
                or bool(windows_path.drive)
                or path.as_posix() != path_value
                or any(part in {"", ".", ".."} for part in path.parts)
            ):
                raise ValueError("file_classifications 必须使用规范、安全的相对路径")
            if len(source_ids) != len(set(source_ids)):
                raise ValueError(f"文件分类包含重复 Raw Source：{path_value}")
            if any(
                not isinstance(source_id, str)
                or not re.fullmatch(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$", source_id)
                for source_id in source_ids
            ):
                raise ValueError(f"文件分类包含无效 Raw Source ID：{path_value}")
        return values

class ProductionJobRetryRequest(ProductionJobModel):
    """Idempotent request to create a new Attempt after Supervisor confirmation."""

    idempotency_key: str = Field(min_length=8, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        if not _KEY_RE.fullmatch(value):
            raise ValueError("idempotency_key 仅允许字母、数字、点、下划线、冒号和连字符")
        return value
