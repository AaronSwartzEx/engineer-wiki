from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from engineer_wiki_web.authorization import AuthorizationStore, Principal
from engineer_wiki_web.local_auth import LocalAuthStore
from engineer_wiki_web.run_store import RunStore


def authenticated_client(
    workspace: Path,
    *,
    username: str = "wiki.admin",
    password: str = "correct horse battery staple",
    role: str | None = "reader",
    raw_access: bool = True,
    base_url: str = "https://testserver",
) -> TestClient:
    """Create a test account, grant access to configured KBs, and log in."""
    store = RunStore.for_workspace(workspace)
    auth = LocalAuthStore(store)
    with store._connection() as connection:
        admin_row = connection.execute(
            "SELECT user_id,username,display_name,is_admin FROM users "
            "WHERE is_admin=1 AND enabled=1 ORDER BY created_at LIMIT 1"
        ).fetchone()
    if admin_row is None:
        admin_user = auth.create_initial_admin("wiki.admin", password)
    else:
        admin_user = dict(admin_row)
    admin = Principal.from_user(admin_user)

    with store._connection() as connection:
        existing = connection.execute(
            "SELECT user_id,username,display_name,is_admin FROM users WHERE username_key=?",
            (username.casefold(),),
        ).fetchone()
    if existing is not None:
        user = dict(existing)
    elif username == admin_user["username"]:
        user = admin_user
    else:
        user = auth.create_user(
            username,
            password,
            actor_principal_id=admin.principal_id,
            reason="Automated test fixture account",
            display_name=username,
        )

    config_path = workspace / "config.yaml"
    config = {}
    if config_path.is_file():
        try:
            config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            config = {}
    acl = AuthorizationStore(store)
    for kb in config.get("knowledge_bases", []) if isinstance(config, dict) else []:
        if not isinstance(kb, dict) or not isinstance(kb.get("knowledge_base_id"), str):
            continue
        kb_id = kb["knowledge_base_id"]
        acl.grant_special_permission(
            admin, admin_user["user_id"], kb_id, "kb.declassify",
            "Automated test fixture import authorization",
        )
        for source in kb.get("raw_sources", []):
            if isinstance(source, dict) and isinstance(source.get("id"), str):
                acl.grant_raw_read(
                    admin, admin_user["user_id"], kb_id, source["id"],
                    "Automated test fixture import authorization",
                )
        if role is not None:
            acl.grant_role(admin, user["user_id"], kb_id, role, "Automated test fixture")
        if raw_access:
            for source in kb.get("raw_sources", []):
                if isinstance(source, dict) and isinstance(source.get("id"), str):
                    acl.grant_raw_read(
                        admin, user["user_id"], kb_id, source["id"],
                        "Automated test fixture Raw access",
                    )

    # Protected API tests use the same publication boundary as production:
    # create one explicit, immutable initial Head for each valid test KB.
    from engineer_wiki_web.models import KnowledgeBase
    from engineer_wiki_web.snapshot_service import (
        InitialImportRequest, SnapshotError, SnapshotService,
    )
    import uuid

    snapshot_service = SnapshotService(store, workspace)
    for kb_config in config.get("knowledge_bases", []) if isinstance(config, dict) else []:
        try:
            knowledge_base = KnowledgeBase.model_validate(kb_config)
            source_root = workspace / knowledge_base.path
            source_root.mkdir(parents=True, exist_ok=True)
            if not any(
                item.is_file() and item.suffix.lower() == ".md"
                for item in source_root.rglob("*")
                if ".git" not in item.relative_to(source_root).parts
            ):
                (source_root / "index.md").write_text("# Test Wiki\n", encoding="utf-8")
            classifications = {
                item.relative_to(source_root).as_posix(): []
                for item in source_root.rglob("*")
                if item.is_file() and ".git" not in item.relative_to(source_root).parts
            }
            snapshot_service.import_initial(
                knowledge_base,
                admin,
                InitialImportRequest(
                    contract_version="1",
                    idempotency_key="test-import-" + knowledge_base.knowledge_base_id + "-" + uuid.uuid4().hex,
                    reason="Create immutable Head for API test fixture",
                    file_classifications=classifications,
                ),
            )
        except SnapshotError as error:
            if error.code not in {"KB_ALREADY_IMPORTED", "IMPORT_LINT_BLOCKED", "IMPORT_EMPTY_WIKI", "IMPORT_INVENTORY_BLOCKED", "IMPORT_PATH_UNSAFE", "IMPORT_SOURCE_UNAVAILABLE"}:
                raise

    client = TestClient(__import__("engineer_wiki_web.main", fromlist=["app"]).app, base_url=base_url)
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": base_url.rstrip("/")},
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("__Host-ewauth-csrf") or client.cookies.get("ewauth_csrf_dev")
    original_request = client.request

    def request_with_csrf(method, url, *args, **kwargs):
        if method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("Origin", base_url.rstrip("/"))
            if csrf:
                headers.setdefault("X-CSRF-Token", csrf)
            kwargs["headers"] = headers
        return original_request(method, url, *args, **kwargs)

    client.request = request_with_csrf
    client._test_store = store
    client._test_user = user
    client._test_principal = Principal.from_user(user)
    client._test_authorization = acl
    return client
