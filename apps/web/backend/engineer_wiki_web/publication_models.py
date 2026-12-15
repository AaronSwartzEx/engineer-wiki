from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
_FINDING_RE = re.compile(r"^finding_[0-9a-f]{64}$")
_RELEASE_RE = re.compile(r"^release_[0-9a-f]{32}$")
_APPROVAL_RE = re.compile(r"^approval_[0-9a-f]{32}$")
_SNAPSHOT_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")


class PublicationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EvidenceClassification(PublicationModel):
    finding_id: str = Field(pattern=_FINDING_RE.pattern)
    criticality: Literal["critical", "non_critical", "unclassified"]


class EvidenceWaiver(PublicationModel):
    finding_id: str = Field(pattern=_FINDING_RE.pattern)
    reason: str = Field(min_length=1, max_length=2000)


class ReviewDecisionRequest(PublicationModel):
    contract_version: Literal["1"]
    idempotency_key: str = Field(min_length=8, max_length=128, pattern=_KEY_RE.pattern)
    decision: Literal["approve", "reject", "request_changes"]
    reason: str = Field(min_length=1, max_length=4000)
    target_visibility_scope: Literal["source_intersection", "kb_readers"] | None = None
    evidence_classifications: list[EvidenceClassification] = Field(default_factory=list, max_length=1000)
    waivers: list[EvidenceWaiver] = Field(default_factory=list, max_length=1000)
    ai_review_acknowledgements: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("ai_review_acknowledgements")
    @classmethod
    def validate_ai_review_acknowledgements(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("ai_review_acknowledgements 不能包含重复 ID")
        if any(not re.fullmatch(r"ai_finding_[0-9a-f]{64}", value) for value in values):
            raise ValueError("AI Review Finding ID 格式无效")
        return values

    @model_validator(mode="after")
    def validate_decision_payload(self):
        if self.decision != "approve" and (
            self.evidence_classifications or self.waivers or self.ai_review_acknowledgements
            or self.target_visibility_scope is not None
        ):
            raise ValueError("只有 approve 决策可以提交 Evidence 分类、Waiver 或可见性范围")
        finding_ids = [item.finding_id for item in self.evidence_classifications]
        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("evidence_classifications 不能包含重复 Finding")
        waiver_ids = [item.finding_id for item in self.waivers]
        if len(waiver_ids) != len(set(waiver_ids)):
            raise ValueError("waivers 不能包含重复 Finding")
        return self


class PublishRequest(PublicationModel):
    contract_version: Literal["1"]
    idempotency_key: str = Field(min_length=8, max_length=128, pattern=_KEY_RE.pattern)
    approval_id: str = Field(pattern=_APPROVAL_RE.pattern)
    expected_current_snapshot_id: str = Field(pattern=_SNAPSHOT_RE.pattern)
    expected_current_release_sequence: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000)


class RollbackRequest(PublicationModel):
    contract_version: Literal["1"]
    idempotency_key: str = Field(min_length=8, max_length=128, pattern=_KEY_RE.pattern)
    rollback_target_release_id: str = Field(pattern=_RELEASE_RE.pattern)
    expected_current_snapshot_id: str = Field(pattern=_SNAPSHOT_RE.pattern)
    expected_current_release_sequence: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000)
