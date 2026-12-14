# Web Authorization Runtime (Phase 2)

## Account provisioning

- Initialize the first administrator with `engineer-wiki-admin`.
- Create regular local accounts with `engineer-wiki-user --username <username> [--display-name <name>]`. The command prompts for the password twice and prints the new `user_id`.
- Grant the account a Knowledge Base role and any required Raw Source grants through the authenticated `/api/v1/admin/knowledge-bases/{knowledge_base_id}/principals/{user_id}/roles` and `/raw-sources/{raw_source_id}` endpoints. Creating an account does not implicitly grant access.

## Enforced in this change

- Browser access to the Knowledge Base catalog and all Reader, Search, Graph, page, asset, Chat, Query Run, and DeepQuery Run APIs requires a valid local account session.
- A Knowledge Base is listed only when the authenticated Principal currently has `kb.read`. Direct requests are checked again at the API boundary; hiding a Knowledge Base in the UI is not an authorization control.
- Query and Chat ownership is bound to the server-derived `principal_id`, not the legacy browser identity cookie. The existing owner foreign-key registry stores Principal IDs with a null browser-token hash; cookie lookup can never resolve them. Knowing another user's Chat / Run / Evidence ID does not grant access.
- Mutating authenticated API calls require the session CSRF token and same-origin validation.
- `kb.read` does not imply `raw.read`. DeepQuery readiness and creation require grants for every Raw Source configured for that Knowledge Base. Evidence previews check the cited Source grant; DeepQuery Run and session results check the complete Source set bound to each Run.
- Query and DeepQuery Workers resolve the persisted Run owner back to an enabled local Principal. They recheck current KB / Raw grants and the current configuration during execution checkpoints. A revoked grant or changed Raw allow-list stops the Worker. Legacy browser-owned queued Runs do not acquire a Principal implicitly and fail closed.

## Deliberate boundary of this PR

The current Web Reader still reads the configured Wiki directory directly. The runtime does **not yet** have the production Head, immutable Snapshot Dependency Manifest, or Snapshot Visibility Manifest read path described in the architecture contracts. Therefore this change cannot determine whether an individual existing Wiki Snapshot contains Raw-derived content, nor can it enforce the documented `source_intersection` / `kb_readers` visibility policy for that content.

Until the Head + Dependency / Visibility Manifest implementation in the release work (#7 and #8) is complete, `kb.read` is the effective access boundary for the configured Wiki directory. Do not interpret a Reader grant as proof that Raw-derived Wiki content has been declassified. The Candidate / Review / Publish artifact APIs are also not implemented by this PR, so their authorization remains part of the subsequent production-release work.

## Follow-up acceptance

1. A published Snapshot must be resolved with its immutable `snapshot_id` and `visibility_manifest_id`.
2. Unknown or quarantined classification must fail closed for Reader, Search, Graph, Query, Citation, Diff, reports, and exports.
3. Under `source_intersection`, a Reader must hold `kb.read` and `raw.read` for every Raw Source in that Snapshot's dependency manifest.
4. A `kb_readers` visibility scope must be backed by an explicit `kb.declassify` approval bound to the exact Visibility Manifest.
5. Historical Run / Candidate / Evidence references must be checked against their pinned manifests and the Principal's current grants; revoked grants must not be restored by historical approvals.
