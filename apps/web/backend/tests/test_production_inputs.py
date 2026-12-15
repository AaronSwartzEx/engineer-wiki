from engineer_wiki_web.models import KnowledgeBase
from engineer_wiki_web.production_inputs import job_input_revision_set_id
from pathlib import Path


def _knowledge_base(location="raw/source-a"):
    return KnowledgeBase.model_validate({
        "knowledge_base_id": "demo",
        "display_name": "Demo Wiki",
        "path": "knowledge/wiki",
        "raw_sources": [{
            "id": "source-a",
            "adapter": "filesystem",
            "location": location,
        }],
    })


def test_revision_set_binds_raw_content_and_source_identity(tmp_path):
    manifest = {"snapshot_id": "a" * 64}

    baseline = job_input_revision_set_id(_knowledge_base(), manifest, tmp_path)
    changed_location = job_input_revision_set_id(
        _knowledge_base("raw/source-b"), manifest, tmp_path
    )
    changed_revision = job_input_revision_set_id(
        _knowledge_base(), {"snapshot_id": "b" * 64}, tmp_path
    )

    assert len(baseline) == 64
    assert changed_location != baseline
    assert changed_revision != baseline



def test_revision_set_binds_workspace_root(tmp_path):
    manifest = {"snapshot_id": "a" * 64}
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first_root.mkdir()
    second_root.mkdir()

    first = job_input_revision_set_id(_knowledge_base(), manifest, first_root)
    second = job_input_revision_set_id(_knowledge_base(), manifest, second_root)

    assert first != second


def test_revision_set_binds_knowledge_base_path(tmp_path):
    manifest = {"snapshot_id": "a" * 64}
    original = _knowledge_base()
    changed = KnowledgeBase.model_validate({
        "knowledge_base_id": "demo",
        "display_name": "Demo Wiki",
        "path": "knowledge/renamed",
        "raw_sources": [{
            "id": "source-a",
            "adapter": "filesystem",
            "location": "raw/source-a",
        }],
    })

    assert job_input_revision_set_id(original, manifest, tmp_path) != (
        job_input_revision_set_id(changed, manifest, tmp_path)
    )
