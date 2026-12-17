from __future__ import annotations

import sqlite3
import uuid

import pytest
import yaml
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from engineer_wiki_web.authorization import (
    AuthorizationDenied,
    AuthorizationStore,
    Principal,
)
from engineer_wiki_web.local_auth import LocalAuthStore
from engineer_wiki_web.main import app
from engineer_wiki_web.run_store import RunStore


def _create_user(store: RunStore, username: str, *, is_admin: bool = False) -> str:
    user_id = "user_" + uuid.uuid4().hex
    now = "2026-12-14T00:00:00.000Z"
    with store._transaction() as connection:
        connection.execute(
            """INSERT INTO users
               (user_id,username,username_key,display_name,password_hash,is_admin,enabled,
                created_at,updated_at)
               VALUES (?,?,?,?,?,?,1,?,?)""",
            (user_id, username, username.casefold(), username,
             PasswordHasher().hash("correct horse battery staple"),
             int(is_admin), now, now),
        )
    return user_id


def test_schema_v9_adds_authorization_tables_and_preserves_auth_data(tmp_path):
    database = tmp_path / "runs.sqlite3"
    store = RunStore(database)
    auth = LocalAuthStore(store)
    admin = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA foreign_keys=OFF")
        for table in ("auth_login_rate_limits", "initial_import_requests", "release_events", "knowledge_base_heads",
                      "snapshot_visibility_manifests", "snapshot_dependency_manifests", "snapshots",
                      "principal_kb_roles", "raw_source_grants",
                      "principal_permissions", "audit_events"):
            connection.execute(f"DROP TABLE {table}")
        connection.execute("PRAGMA user_version=8")

    reopened = RunStore(database)
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 15
        assert connection.execute(
            "SELECT COUNT(*) FROM users WHERE user_id=?", (admin["user_id"],)
        ).fetchone()[0] == 1
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert {"principal_kb_roles", "raw_source_grants",
                "principal_permissions", "audit_events"} <= tables
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
    assert reopened is not None


def test_principal_is_server_derived_from_authenticated_user():
    principal = Principal.from_user({
        "user_id": "user_" + "a" * 32,
        "display_name": "Alice",
        "is_admin": True,
    })
    assert principal.principal_id == "principal_" + "a" * 32
    assert principal.subject == "user_" + "a" * 32
    assert principal.issuer == "engineer-wiki-local"
    assert principal.is_system_admin is True


def test_roles_are_kb_scoped_and_system_admin_does_not_imply_raw_read(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    auth = LocalAuthStore(store)
    admin_user = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    reader_id = _create_user(store, "wiki.reader")
    admin = Principal.from_user(admin_user)
    reader = Principal.from_user({
        "user_id": reader_id, "display_name": "wiki.reader", "is_admin": False
    })
    acl = AuthorizationStore(store)

    acl.grant_role(admin, reader_id, "kb-one", "reader", "Initial reader access")
    assert acl.has_kb_permission(reader, "kb-one", "kb.read")
    assert not acl.has_kb_permission(reader, "kb-two", "kb.read")
    assert not acl.has_raw_read(admin, "kb-one", "private-source")
    assert not acl.has_raw_read(reader, "kb-one", "private-source")

    acl.grant_raw_read(admin, reader_id, "kb-one", "private-source", "Approved source access")
    assert acl.has_raw_read(reader, "kb-one", "private-source")
    assert not acl.has_raw_read(reader, "kb-two", "private-source")
    assert not acl.has_kb_permission(reader, "kb-one", "kb.declassify")

    assert acl.revoke_raw_read(admin, reader_id, "kb-one", "private-source", "Access no longer required")
    assert not acl.has_raw_read(reader, "kb-one", "private-source")


def test_special_permissions_require_explicit_grant_and_reason(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    auth = LocalAuthStore(store)
    admin_user = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    target_id = _create_user(store, "wiki.reviewer")
    admin = Principal.from_user(admin_user)
    reviewer = Principal.from_user({
        "user_id": target_id, "display_name": "wiki.reviewer", "is_admin": False
    })
    acl = AuthorizationStore(store)
    acl.grant_role(admin, target_id, "kb-one", "reviewer")
    assert not acl.has_kb_permission(reviewer, "kb-one", "kb.dependency.reduce")

    with pytest.raises(ValueError, match="必须填写原因"):
        acl.grant_special_permission(admin, target_id, "kb-one", "kb.declassify", "")
    acl.grant_special_permission(admin, target_id, "kb-one", "kb.declassify", "Approved declassification duty")
    assert acl.has_kb_permission(reviewer, "kb-one", "kb.declassify")
    assert acl.revoke_special_permission(admin, target_id, "kb-one", "kb.declassify", "Duty ended")
    assert not acl.has_kb_permission(reviewer, "kb-one", "kb.declassify")


def test_non_admin_cannot_manage_roles_or_raw_grants(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    auth = LocalAuthStore(store)
    admin_user = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    producer_id = _create_user(store, "wiki.producer")
    target_id = _create_user(store, "wiki.target")
    producer = Principal.from_user({
        "user_id": producer_id, "display_name": "wiki.producer", "is_admin": False
    })
    acl = AuthorizationStore(store)
    acl.grant_role(Principal.from_user(admin_user), producer_id, "kb-one", "producer")

    with pytest.raises(AuthorizationDenied):
        acl.grant_role(producer, target_id, "kb-one", "reader")
    with pytest.raises(AuthorizationDenied):
        acl.grant_raw_read(producer, target_id, "kb-one", "source", "Attempted unauthorized grant")


def test_authorization_mutations_are_audited_without_credentials(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    auth = LocalAuthStore(store)
    admin_user = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    target_id = _create_user(store, "wiki.reader")
    acl = AuthorizationStore(store)
    acl.grant_role(Principal.from_user(admin_user), target_id, "kb-one", "reader", "Ticket 123")
    events = acl.list_audit_events()
    assert len(events) == 1
    assert events[0]["action"] == "kb.role.grant"
    assert events[0]["reason"] == "Ticket 123"
    assert events[0]["metadata"]["role"] == "reader"
    assert "password" not in events[0]["metadata_json"].lower()


def test_admin_role_and_raw_grant_http_apis_require_login_csrf_and_allowlist(tmp_path, monkeypatch):
    import engineer_wiki_web.settings as settings_module

    monkeypatch.setattr(settings_module, "PROJECT_ROOT", tmp_path)
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "schema_version": 1,
        "workspace_root": ".",
        "knowledge_bases": [{
            "knowledge_base_id": "demo",
            "display_name": "Demo",
            "path": "knowledge/wiki",
            "raw_sources": [{
                "id": "rain", "adapter": "filesystem", "location": "raw/rain"
            }],
        }],
    }), encoding="utf-8")
    store = RunStore.for_workspace(tmp_path)
    auth = LocalAuthStore(store)
    admin_user = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    target_id = _create_user(store, "wiki.target")
    client = TestClient(app, base_url="https://testserver")

    denied = client.get("/api/v1/auth/principal")
    assert denied.status_code == 401

    origin = {"Origin": "https://testserver"}
    login = client.post("/api/v1/auth/login", headers=origin, json={
        "username": "wiki.admin", "password": "correct horse battery staple"
    })
    assert login.status_code == 200
    csrf = client.cookies.get("__Host-ewauth-csrf")
    headers = {**origin, "X-CSRF-Token": csrf}

    principal_response = client.get("/api/v1/auth/principal?knowledge_base_id=demo")
    assert principal_response.status_code == 200
    assert principal_response.json()["principal"]["subject"] == admin_user["user_id"]

    role = client.put(
        f"/api/v1/admin/knowledge-bases/demo/principals/{target_id}/roles",
        headers=headers, json={"role": "reader", "reason": "Reader onboarding"},
    )
    assert role.status_code == 200
    grant = client.put(
        f"/api/v1/admin/knowledge-bases/demo/principals/{target_id}/raw-sources/rain",
        headers=headers, json={"reason": "Approved Raw access"},
    )
    assert grant.status_code == 200
    unknown = client.put(
        f"/api/v1/admin/knowledge-bases/demo/principals/{target_id}/raw-sources/not-listed",
        headers=headers, json={"reason": "Attempt to grant unknown source"},
    )
    assert unknown.status_code == 404
    assert client.get("/api/v1/admin/audit-events").status_code == 200

    with sqlite3.connect(store.database_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM raw_source_grants WHERE raw_source_id='rain' AND revoked_at IS NULL"
        ).fetchone()[0] == 1
