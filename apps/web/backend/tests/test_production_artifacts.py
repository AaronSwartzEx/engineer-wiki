from pathlib import Path
from types import SimpleNamespace

from engineer_wiki_web.models import KnowledgeBase
from engineer_wiki_web.production_artifacts import (
    build_candidate_manifests,
    find_dependency_reductions,
)
from engineer_wiki_web.snapshot_service import SnapshotError


class _Service:
    POLICY_VERSION = "visibility-v1"

    @staticmethod
    def _raw_source_config_digest(source):
        return "sha256:" + ("1" if source.id == "source-a" else "2") * 64


def _kb():
    return KnowledgeBase.model_validate({
        "knowledge_base_id": "demo",
        "display_name": "Demo Wiki",
        "path": "knowledge/wiki",
        "raw_sources": [{
            "id": "source-a",
            "adapter": "filesystem",
            "location": "raw/source-a",
        }],
    })


def _raw_catalog():
    return SimpleNamespace(
        sources={
            "source-a": SimpleNamespace(
                source_id="source-a",
                adapter="filesystem",
                revision="sha256:" + "b" * 64,
                files={},
                git_repositories={},
            )
        }
    )


def test_candidate_keeps_raw_dependencies_and_quarantines_new_unreferenced_files(tmp_path):
    existing = tmp_path / "overview.md"
    existing.write_text("# Updated overview\n", encoding="utf-8")
    new_page = tmp_path / "new.md"
    new_page.write_text("# New page without evidence\n", encoding="utf-8")
    old_revision = "sha256:" + "f" * 64
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "overview.md",
            "classification": "raw_derived",
            "raw_source_ids": ["source-a"],
            "evidence_source_ids": ["source-a"],
            "evidence_refs": [{
                "source_id": "source-a",
                "revision_id": old_revision,
                "locator": "filesystem.line_range(src/readme.md#L1-L2)",
            }],
            "revision_refs": [{
                "source_id": "source-a",
                "revision_id": old_revision,
            }],
        }],
    }
    base_manifest = {
        "files": [{"path": "overview.md", "sha256": "a" * 64}],
    }
    inventory = {
        "overview.md": (existing, "b" * 64),
        "new.md": (new_page, "c" * 64),
    }

    dependency, visibility, evidence_set_id = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest, inventory,
        "sha256:" + "d" * 64, _raw_catalog(),
    )

    by_path = {item["path"]: item for item in dependency["path_dependencies"]}
    assert by_path["overview.md"]["classification"] == "raw_derived"
    assert by_path["overview.md"]["raw_source_ids"] == ["source-a"]
    assert by_path["overview.md"]["evidence_refs"][0]["revision_id"] == old_revision
    assert by_path["new.md"]["classification"] == "unknown"
    assert dependency["unknown_paths"] == ["new.md"]
    assert dependency["raw_source_ids"] == ["source-a"]
    assert dependency["candidate_evidence_revision_set_id"] == evidence_set_id
    assert dependency["candidate_evidence_revision_set"] == [{
        "source_id": "source-a",
        "adapter": "filesystem",
        "revision": old_revision,
        "catalog_manifest_sha256": None,
        "catalog_failure_code": "REVISION_UNAVAILABLE",
    }]
    assert evidence_set_id.startswith("sha256:")
    assert visibility["visibility_mode"] == "quarantined"


def test_modified_declared_non_raw_file_is_not_implicitly_declassified(tmp_path):
    page = tmp_path / "overview.md"
    page.write_text("# Changed content\n", encoding="utf-8")
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "overview.md",
            "classification": "declared_non_raw",
            "raw_source_ids": [],
            "evidence_source_ids": [],
            "evidence_refs": [],
            "revision_refs": [],
        }],
    }
    base_manifest = {"files": [{"path": "overview.md", "sha256": "a" * 64}]}

    dependency, visibility, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"overview.md": (page, "b" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
    )

    assert dependency["unknown_paths"] == ["overview.md"]
    assert dependency["path_dependencies"][0]["classification"] == "unknown"
    assert visibility["visibility_mode"] == "quarantined"


def test_unique_content_move_inherits_base_raw_dependency(tmp_path):
    moved = tmp_path / "moved.md"
    moved.write_text("# Same content\n", encoding="utf-8")
    revision = "sha256:" + "f" * 64
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "old.md",
            "classification": "raw_derived",
            "raw_source_ids": ["source-a"],
            "evidence_source_ids": ["source-a"],
            "evidence_refs": [{
                "source_id": "source-a",
                "revision_id": revision,
                "locator": "filesystem.line_range(src/readme.md#L1-L2)",
            }],
            "revision_refs": [{
                "source_id": "source-a",
                "revision_id": revision,
            }],
        }],
    }
    base_manifest = {"files": [{"path": "old.md", "sha256": "a" * 64}]}

    dependency, _, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"moved.md": (moved, "a" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
    )

    assert dependency["path_dependencies"][0]["classification"] == "raw_derived"
    assert dependency["file_lineage"][0]["base_path"] == "old.md"
    assert dependency["file_lineage"][0]["relation"] == "moved"


def test_candidate_manifest_preserves_docx_evidence_metadata_and_revision_catalog_digest(tmp_path):
    page = tmp_path / "overview.md"
    revision = "sha256:" + "b" * 64
    file_sha256 = "c" * 64
    page.write_text(
        "# Overview\n\nA design requirement. [^doc]\n\n"
        f"[^doc]: source=source-a; revision={revision}; "
        "locator=document.block(specs/power.docx#paragraph:1); "
        f"file_sha256={file_sha256}; parser_version=1.0.0; kind=design-intent\n",
        encoding="utf-8",
    )
    base_dependency = {"snapshot_id": "sha256:" + "a" * 64, "path_dependencies": []}
    base_manifest = {"files": []}

    dependency, _, evidence_set_id = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"overview.md": (page, "d" * 64)},
        "sha256:" + "e" * 64, _raw_catalog(),
    )

    reference = dependency["path_dependencies"][0]["evidence_refs"][0]
    assert reference["file_sha256"] == file_sha256
    assert reference["parser_version"] == "1.0.0"
    assert reference["kind"] == "design-intent"
    record = dependency["candidate_evidence_revision_set"][0]
    assert record["catalog_manifest_sha256"].startswith("sha256:")
    assert dependency["candidate_evidence_revision_set_id"] == evidence_set_id


def test_explicit_reimport_can_classify_a_modified_non_raw_page(tmp_path):
    page = tmp_path / "overview.md"
    page.write_text("# Human edited overview\n", encoding="utf-8")
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "overview.md",
            "classification": "declared_non_raw",
            "raw_source_ids": [],
            "evidence_source_ids": [],
            "evidence_refs": [],
            "revision_refs": [],
        }],
    }
    base_manifest = {"files": [{"path": "overview.md", "sha256": "a" * 64}]}

    dependency, visibility, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"overview.md": (page, "b" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
        file_classifications={"overview.md": []},
    )

    assert dependency["unknown_paths"] == []
    assert dependency["path_dependencies"][0]["classification"] == "declared_non_raw"
    assert visibility["visibility_mode"] == "kb_readers"


def test_explicit_reimport_classification_cannot_reduce_inherited_raw_dependencies(tmp_path):
    page = tmp_path / "overview.md"
    page.write_text("# Edited page with inherited Raw dependency\n", encoding="utf-8")
    revision = "sha256:" + "f" * 64
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "overview.md",
            "classification": "raw_derived",
            "raw_source_ids": ["source-a"],
            "evidence_source_ids": ["source-a"],
            "evidence_refs": [{
                "source_id": "source-a",
                "revision_id": revision,
                "locator": "filesystem.line_range(src/readme.md#L1-L2)",
            }],
            "revision_refs": [{"source_id": "source-a", "revision_id": revision}],
        }],
    }
    base_manifest = {"files": [{"path": "overview.md", "sha256": "a" * 64}]}

    dependency, visibility, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"overview.md": (page, "b" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
        file_classifications={"overview.md": []},
    )

    assert dependency["path_dependencies"][0]["classification"] == "raw_derived"
    assert dependency["path_dependencies"][0]["raw_source_ids"] == ["source-a"]
    assert dependency["raw_source_ids"] == ["source-a"]
    assert visibility["visibility_mode"] == "source_intersection"


def test_explicit_non_raw_declaration_cannot_clear_an_unknown_base_page(tmp_path):
    page = tmp_path / "unknown.md"
    page.write_text("# Still unknown\n", encoding="utf-8")
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "unknown.md",
            "classification": "unknown",
            "raw_source_ids": [],
            "evidence_source_ids": [],
            "evidence_refs": [],
            "revision_refs": [],
        }],
    }
    base_manifest = {"files": [{"path": "unknown.md", "sha256": "a" * 64}]}

    dependency, visibility, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"unknown.md": (page, "b" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
        file_classifications={"unknown.md": []},
    )

    assert dependency["unknown_paths"] == ["unknown.md"]
    assert visibility["visibility_mode"] == "quarantined"


def test_explicit_raw_classification_requires_evidence_for_each_declared_source(tmp_path):
    page = tmp_path / "new.md"
    page.write_text("# Declared Raw but missing Evidence\n", encoding="utf-8")
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [],
    }
    base_manifest = {"files": []}

    try:
        build_candidate_manifests(
            _Service(), _kb(), base_dependency, base_manifest,
            {"new.md": (page, "b" * 64)},
            "sha256:" + "d" * 64, _raw_catalog(),
            file_classifications={"new.md": ["source-a"]},
        )
    except SnapshotError as error:
        assert error.code == "CANDIDATE_CLASSIFICATION_INVALID"
    else:
        raise AssertionError("Raw classification without per-page Evidence must be rejected")


def test_raw_dependency_lineage_follows_a_moved_page():
    base = {
        "raw_source_ids": ["source-a"],
        "path_dependencies": [{
            "path": "old/overview.md",
            "raw_source_ids": ["source-a"],
        }],
    }
    candidate = {
        "raw_source_ids": ["source-a"],
        "path_dependencies": [{
            "path": "new/overview.md",
            "raw_source_ids": ["source-a"],
        }],
        "file_lineage": [{
            "path": "new/overview.md",
            "base_path": "old/overview.md",
            "relation": "moved",
        }],
    }

    assert find_dependency_reductions(base, candidate) == []


def test_raw_dependency_lineage_does_not_hide_a_deleted_base_page():
    base = {
        "raw_source_ids": ["source-a"],
        "path_dependencies": [{
            "path": "old/overview.md",
            "raw_source_ids": ["source-a"],
        }],
    }
    candidate = {
        "raw_source_ids": ["source-a"],
        "path_dependencies": [{
            "path": "unrelated.md",
            "raw_source_ids": ["source-a"],
        }],
        "file_lineage": [{
            "path": "unrelated.md",
            "base_path": "another-page.md",
            "relation": "copied",
        }],
    }

    assert find_dependency_reductions(base, candidate) == ["old/overview.md"]


def test_modified_moved_page_inherits_raw_dependencies_from_retained_evidence(tmp_path):
    revision = "sha256:" + "b" * 64
    locator = "filesystem.line_range(src/readme.md#L1-L2)"
    page = tmp_path / "new" / "overview.md"
    page.parent.mkdir(parents=True)
    page.write_text(
        "# Renamed and edited page\n\n"
        "The page keeps its original source reference.\n\n"
        f"[^doc]: source=source-a; revision={revision}; locator={locator}\n",
        encoding="utf-8",
    )
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "raw_source_ids": ["source-a"],
        "path_dependencies": [{
            "path": "old/overview.md",
            "classification": "raw_derived",
            "raw_source_ids": ["source-a"],
            "evidence_source_ids": ["source-a"],
            "evidence_refs": [{
                "source_id": "source-a",
                "revision_id": revision,
                "locator": locator,
            }],
            "revision_refs": [{"source_id": "source-a", "revision_id": revision}],
        }],
    }
    base_manifest = {"files": [{"path": "old/overview.md", "sha256": "a" * 64}]}

    dependency, _, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"new/overview.md": (page, "c" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
    )

    assert dependency["path_dependencies"][0]["raw_source_ids"] == ["source-a"]
    assert dependency["file_lineage"][0]["path"] == "new/overview.md"
    assert dependency["file_lineage"][0]["base_path"] == "old/overview.md"
    assert dependency["file_lineage"][0]["relation"] == "moved"
    assert find_dependency_reductions(base_dependency, dependency) == []


def test_every_copy_of_a_raw_derived_page_must_keep_its_dependencies():
    base = {
        "raw_source_ids": ["source-a"],
        "path_dependencies": [{
            "path": "overview.md",
            "raw_source_ids": ["source-a"],
        }],
    }
    candidate = {
        "raw_source_ids": ["source-a"],
        "path_dependencies": [
            {"path": "overview.md", "raw_source_ids": ["source-a"]},
            {"path": "copies/overview.md", "raw_source_ids": []},
        ],
        "file_lineage": [
            {"path": "overview.md", "base_path": "overview.md", "relation": "same_path_unchanged"},
            {"path": "copies/overview.md", "base_path": "overview.md", "relation": "copied"},
        ],
    }

    assert find_dependency_reductions(base, candidate) == ["overview.md"]


def test_declared_non_raw_classification_follows_an_identical_move(tmp_path):
    page = tmp_path / "new" / "overview.md"
    page.parent.mkdir(parents=True)
    page.write_text("# Public engineering overview\n", encoding="utf-8")
    digest = "c" * 64
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "path_dependencies": [{
            "path": "old/overview.md",
            "classification": "declared_non_raw",
            "raw_source_ids": [],
            "evidence_source_ids": [],
            "evidence_refs": [],
            "revision_refs": [],
        }],
    }
    base_manifest = {"files": [{"path": "old/overview.md", "sha256": digest}]}

    dependency, visibility, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"new/overview.md": (page, digest)},
        "sha256:" + "d" * 64, _raw_catalog(),
    )

    assert dependency["path_dependencies"][0]["classification"] == "declared_non_raw"
    assert dependency["unknown_paths"] == []
    assert dependency["file_lineage"][0]["relation"] == "moved"
    assert visibility["visibility_mode"] == "kb_readers"


def test_merged_page_inherits_the_union_of_all_raw_base_lineages(tmp_path):
    revision = "sha256:" + "b" * 64
    locator_a = "filesystem.line_range(src/a.md#L1-L2)"
    locator_b = "filesystem.line_range(src/b.md#L1-L2)"
    page = tmp_path / "merged.md"
    page.write_text(
        "# Merged engineering page\n\n"
        f"[^a]: source=source-a; revision={revision}; locator={locator_a}\n"
        f"[^b]: source=source-a; revision={revision}; locator={locator_b}\n",
        encoding="utf-8",
    )
    base_dependency = {
        "snapshot_id": "sha256:" + "a" * 64,
        "raw_source_ids": ["source-a"],
        "path_dependencies": [
            {
                "path": "old/a.md",
                "classification": "raw_derived",
                "raw_source_ids": ["source-a"],
                "evidence_source_ids": ["source-a"],
                "evidence_refs": [{
                    "source_id": "source-a", "revision_id": revision, "locator": locator_a,
                }],
                "revision_refs": [{"source_id": "source-a", "revision_id": revision}],
            },
            {
                "path": "old/b.md",
                "classification": "raw_derived",
                "raw_source_ids": ["source-a"],
                "evidence_source_ids": ["source-a"],
                "evidence_refs": [{
                    "source_id": "source-a", "revision_id": revision, "locator": locator_b,
                }],
                "revision_refs": [{"source_id": "source-a", "revision_id": revision}],
            },
        ],
    }
    base_manifest = {
        "files": [
            {"path": "old/a.md", "sha256": "a" * 64},
            {"path": "old/b.md", "sha256": "b" * 64},
        ],
    }

    dependency, _, _ = build_candidate_manifests(
        _Service(), _kb(), base_dependency, base_manifest,
        {"merged.md": (page, "c" * 64)},
        "sha256:" + "d" * 64, _raw_catalog(),
    )

    assert dependency["path_dependencies"][0]["raw_source_ids"] == ["source-a"]
    ancestors = {item["base_path"] for item in dependency["file_lineage"]}
    assert ancestors == {"old/a.md", "old/b.md"}
    assert find_dependency_reductions(base_dependency, dependency) == []
