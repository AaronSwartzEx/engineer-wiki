# Review Center

## Scope

The Review Center is the human review surface for immutable Wiki Candidates. It is not a general-purpose approval workflow. Production remains responsible for creating a new Candidate; Review Center is responsible for inspecting, deciding, publishing, and tracing that Candidate.

## Views

- **Candidate review** lists candidates for the selected Knowledge Base. The status filter covers pending review, approved, changes requested, rejected, stale, and all.
- **Candidate detail** binds the base Snapshot, base Release Sequence, candidate Snapshot, Dependency Manifest, Visibility Manifest, and the four required reports.
- **Release history** lists append-only initial import, publish, and rollback events. A release linked to a Candidate opens that Candidate's immutable review decisions and reports.

## Evidence presentation

Each Source Verification finding displays its path, exact Raw Source ID, immutable Revision, Locator, verification status, failure code, and diagnostic reason.

Where the Candidate Markdown still contains the corresponding Evidence footnote, the service resolves that footnote back to the body line(s) that cite it and returns a bounded statement excerpt. This gives the reviewer the specific Wiki statement under review without reading Raw content through an untrusted client path. The server performs this enrichment only after Candidate visibility and Raw grants have been checked. If the statement cannot be resolved, the UI keeps the path / Revision / Locator and does not invent a claim.

A non-critical Evidence Waiver is available only for REVISION_UNAVAILABLE. The reviewer must explicitly classify the finding as non_critical and provide a per-finding reason. RAW_ACCESS_DENIED, RETRYABLE_ERROR, CONTRADICTED, unknown, critical, and unclassified findings remain blocking. A Waiver does not mark Evidence verified or broaden the Snapshot visibility scope.

AI Review blocker / major findings block approval. Minor / info findings must be individually acknowledged. Server-side approval validation remains authoritative.

## Decisions and publication

- approve, reject, and request_changes each require a reason.
- Review decisions are append-only and bind the original Candidate, frozen reports, base Snapshot, base Release Sequence, Dependency Manifest, and Visibility Manifest.
- A changed Candidate is not edited in place. A new production task must create a new Candidate and rerun validation before review.
- Approval and publication are separate operations. Publishing requires kb.publish, the matching Approval, the unchanged base Snapshot and Release Sequence, and prepared indexes.
- The release list is append-only. Rollback is represented by a new Release event rather than rewriting an earlier event.

## API contract reused by the UI

- GET /api/v1/knowledge-bases/{knowledge_base_id}/candidates
- GET /api/v1/candidates/{candidate_id}
- POST /api/v1/candidates/{candidate_id}/review-decisions
- POST /api/v1/candidates/{candidate_id}/publish
- GET /api/v1/knowledge-bases/{knowledge_base_id}/releases

All writes use the existing authenticated session and CSRF protection. The UI does not infer permissions from browser identity; every read and write is checked again by the backend.

## Current implementation boundary

The first UI slice supports candidate inspection, report and Evidence coverage display, per-finding non-critical Evidence Waivers, AI finding acknowledgements, decision history, separate publication, and release-to-candidate navigation. It does not create a new Ingest / Update job from the Review Center; after request_changes, production is initiated through the existing production entry point and the original Candidate remains immutable.
