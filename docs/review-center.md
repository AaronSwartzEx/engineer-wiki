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

## Request changes and a new review round

A `request_changes` decision does not mutate or reopen the original Candidate. Its immutable decision, reason, report bindings, Evidence classifications, and AI acknowledgements remain attached to that Candidate.

From the original Candidate detail, a reviewer with `kb.produce` can create a new `update` Production Job. The form carries the latest request-changes reason into the production goal and defaults the selected paths to the original Candidate's changed files. The server pins the new Job to the then-current Published Head and current Raw Revision Set; the rejected Candidate Snapshot is never used as a writable workspace or new baseline.

When the Worker delivers the new Candidate, Review Center selects it and starts a separate review. Its Candidate ID, Job ID, base Snapshot, reports, and review history are independent. The previous Candidate remains visible under the all-status filter with its original decision.

The UI polls the Job only while a Production Worker is reported available. If no Worker is online, the Job remains queued and the reviewer can refresh its status after starting a Worker.

## Reader-to-audit navigation

For a page rendered from a published Snapshot, Reader looks up the Release event that originally published that Snapshot. When the Release references a Candidate, Reader displays the Release sequence and a link to that Candidate's Review Center record.

The link carries the Candidate ID and current Wiki page path. Review Center opens that immutable Candidate and highlights Source Verification findings for the same page. Candidate detail also lists Release events that explicitly reference that Candidate, allowing the reviewer to continue from the published page to its Evidence Source / Revision / Locator, frozen reports, decision history, and Release event. Candidate detail remains protected by the backend `kb.review` permission; the Reader link does not grant access.

A Snapshot created only by initial import has no Candidate review chain and therefore does not display a Candidate audit link. A later rollback still resolves to the original publish event for the restored Snapshot.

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

The Review Center supports candidate inspection, report and Evidence coverage display, per-finding non-critical Evidence Waivers, AI finding acknowledgements, decision history, separate publication, and release-to-candidate navigation. After `request_changes`, a reviewer with `kb.produce` can create a new Update Job directly from the original Candidate detail. The new Candidate is independent and re-enters the full validation / review flow; the original Candidate and its decision history remain immutable.
