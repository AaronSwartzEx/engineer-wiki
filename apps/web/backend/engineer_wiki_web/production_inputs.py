from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .models import KnowledgeBase


_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def job_input_revision_set_id(
    knowledge_base: KnowledgeBase,
    raw_catalog_manifest: dict[str, Any],
    workspace_root: Path,
) -> str:
    """Bind the captured Raw revisions to the exact configured source identities.

    A Worker must rebuild the Raw Catalog from the same configuration and compare
    this ID before materializing any source content.
    """
    raw_snapshot_id = raw_catalog_manifest.get("snapshot_id")
    if not isinstance(raw_snapshot_id, str) or not _HASH_RE.fullmatch(raw_snapshot_id):
        raise ValueError("Raw Catalog Snapshot ID 无效")

    sources = [
        {
            "id": source.id,
            "adapter": source.adapter,
            "location": source.location,
            "ref": source.ref,
        }
        for source in sorted(knowledge_base.raw_sources, key=lambda item: item.id)
    ]
    payload = {
        "contract_version": 1,
        "knowledge_base_id": knowledge_base.knowledge_base_id,
        "knowledge_base_path": knowledge_base.path,
        "raw_catalog_snapshot_id": raw_snapshot_id,
        "workspace_root": workspace_root.resolve(strict=True).as_posix(),
        "sources": sources,
    }
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
