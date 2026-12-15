from engineer_wiki_web.models import KnowledgeBase
from engineer_wiki_web.production_inputs import job_input_revision_set_id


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


def test_revision_set_binds_raw_content_and_source_identity():
    manifest = {"snapshot_id": "a" * 64}

    baseline = job_input_revision_set_id(_knowledge_base(), manifest)
    changed_location = job_input_revision_set_id(
        _knowledge_base("raw/source-b"), manifest
    )
    changed_revision = job_input_revision_set_id(
        _knowledge_base(), {"snapshot_id": "b" * 64}
    )

    assert len(baseline) == 64
    assert changed_location != baseline
    assert changed_revision != baseline
