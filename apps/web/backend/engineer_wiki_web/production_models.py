from __future__ import annotations

import re
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    operation: Literal["ingest", "update"]
    request: ProductionJobInput

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        if not _KEY_RE.fullmatch(value):
            raise ValueError("idempotency_key 仅允许字母、数字、点、下划线、冒号和连字符")
        return value
