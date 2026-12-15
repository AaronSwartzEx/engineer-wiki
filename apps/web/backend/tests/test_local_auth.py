import hashlib
import sqlite3

import pytest
from fastapi.testclient import TestClient

from engineer_wiki_web.authorization import Principal
from engineer_wiki_web.local_auth import (
    AuthenticationError,
    LocalAuthStore,
    LoginRateLimited,
)
from engineer_wiki_web.main import app
from engineer_wiki_web.run_store import RunStore


def _store(tmp_path):
    return RunStore(tmp_path / "runs.sqlite3")


def _admin(tmp_path):
    auth = LocalAuthStore(_store(tmp_path))
    user = auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    return auth, user


def test_schema_v9_adds_authz_tables_and_preserves_existing_data(tmp_path):
    database = tmp_path / "runs.sqlite3"
    store = RunStore(database)
    store.create_chat("demo", "a" * 64)

    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 13
        assert "visibility_manifest_id" in {
            row[1] for row in connection.execute("PRAGMA table_info(chat_sessions)")
        }
        assert {"wiki_snapshot_id", "visibility_manifest_id"} <= {
            row[1] for row in connection.execute("PRAGMA table_info(runs)")
        }
        before = connection.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0]
        assert before == 1
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert {"users", "auth_sessions", "auth_login_attempts",
                "principal_kb_roles", "raw_source_grants",
                "principal_permissions", "audit_events"} <= tables
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()

    reopened = RunStore(database)
    assert reopened.list_chats("demo")


def test_schema_v7_upgrade_adds_auth_and_authz_tables_and_preserves_jobs(tmp_path):
    database = tmp_path / "runs.sqlite3"
    store = RunStore(database)
    chat = store.create_chat("demo", "a" * 64)
    with sqlite3.connect(database) as connection:
        connection.execute("DROP TABLE auth_sessions")
        connection.execute("DROP TABLE auth_login_attempts")
        connection.execute("DROP TABLE principal_permissions")
        connection.execute("DROP TABLE raw_source_grants")
        connection.execute("DROP TABLE principal_kb_roles")
        connection.execute("DROP TABLE audit_events")
        connection.execute("DROP TABLE users")
        connection.execute("DROP TABLE initial_import_requests")
        connection.execute("DROP TABLE release_events")
        connection.execute("DROP TABLE knowledge_base_heads")
        connection.execute("DROP TABLE snapshot_visibility_manifests")
        connection.execute("DROP TABLE snapshot_dependency_manifests")
        connection.execute("DROP TABLE snapshots")
        connection.execute("PRAGMA user_version=7")

    upgraded = RunStore(database)
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 12
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert {"production_jobs", "job_attempts", "users", "auth_sessions",
                "principal_kb_roles", "raw_source_grants", "audit_events"} <= tables
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
    assert upgraded.get_chat(chat["chat_id"])["snapshot_id"] == "a" * 64


def test_create_user_creates_regular_account_without_implicit_access(tmp_path):
    auth, admin_user = _admin(tmp_path)
    admin = Principal.from_user(admin_user)
    user = auth.create_user(
        "wiki.reader",
        "reader account password",
        actor_principal_id=admin.principal_id,
        reason="Create reader test account",
        display_name="Wiki Reader",
    )

    assert user["username"] == "wiki.reader"
    assert user["display_name"] == "Wiki Reader"
    assert user["is_admin"] is False
    session = auth.authenticate("wiki.reader", "reader account password", "test-client")
    assert session.user["user_id"] == user["user_id"]
    with sqlite3.connect(auth.run_store.database_path) as connection:
        roles = connection.execute(
            "SELECT COUNT(*) FROM principal_kb_roles WHERE user_id=?",
            (user["user_id"],),
        ).fetchone()[0]
        raw_grants = connection.execute(
            "SELECT COUNT(*) FROM raw_source_grants WHERE principal_id=?",
            ("principal_" + user["user_id"].removeprefix("user_"),),
        ).fetchone()[0]
    assert roles == 0
    assert raw_grants == 0
    with sqlite3.connect(auth.run_store.database_path) as connection:
        audit = connection.execute(
            "SELECT action,actor_principal_id FROM audit_events WHERE target_id=?",
            (user["user_id"],),
        ).fetchone()
    assert audit == ("user.create", admin.principal_id)


def test_bootstrap_creates_only_one_admin_and_stores_argon2id_hash(tmp_path):
    auth, user = _admin(tmp_path)
    assert user["username"] == "wiki.admin"
    assert user["is_admin"] is True

    with sqlite3.connect(auth.run_store.database_path) as connection:
        row = connection.execute(
            "SELECT password_hash FROM users WHERE user_id=?", (user["user_id"],)
        ).fetchone()
        assert row[0].startswith("$argon2id$")
        assert "correct horse battery staple" not in row[0]

    with pytest.raises(AuthenticationError, match="管理员已初始化"):
        auth.create_initial_admin("another.admin", "another correct horse battery staple")


def test_password_policy_rejects_short_password(tmp_path):
    auth = LocalAuthStore(_store(tmp_path))
    with pytest.raises(ValueError, match="至少需要"):
        auth.create_initial_admin("wiki.admin", "short")


def test_authentication_creates_hashed_opaque_session_and_revoke(tmp_path):
    auth, user = _admin(tmp_path)
    session = auth.authenticate("WIKI.ADMIN", "correct horse battery staple", "127.0.0.1")

    assert session.user["user_id"] == user["user_id"]
    assert auth.get_session(session.session_token)["user_id"] == user["user_id"]

    with sqlite3.connect(auth.run_store.database_path) as connection:
        row = connection.execute(
            "SELECT token_hash FROM auth_sessions WHERE user_id=?", (user["user_id"],)
        ).fetchone()
        assert row[0] == hashlib.sha256(session.session_token.encode()).hexdigest()
        assert session.session_token not in row[0]
        assert session.csrf_token not in row[0]

    auth.revoke_session(session.session_token)
    assert auth.get_session(session.session_token) is None


def test_unknown_user_and_wrong_password_have_same_public_error(tmp_path):
    auth, _ = _admin(tmp_path)
    with pytest.raises(AuthenticationError, match="用户名或密码错误"):
        auth.authenticate("missing.user", "wrong password", "127.0.0.1")
    with pytest.raises(AuthenticationError, match="用户名或密码错误"):
        auth.authenticate("wiki.admin", "wrong password", "127.0.0.1")


def test_login_attempts_are_rate_limited(tmp_path):
    auth, _ = _admin(tmp_path)
    for _ in range(10):
        with pytest.raises(AuthenticationError):
            auth.authenticate("wiki.admin", "incorrect password", "127.0.0.1")
    with pytest.raises(LoginRateLimited):
        auth.authenticate("wiki.admin", "correct horse battery staple", "127.0.0.1")


def test_auth_session_expires_after_idle_timeout(tmp_path):
    auth, _ = _admin(tmp_path)
    session = auth.authenticate("wiki.admin", "correct horse battery staple", "127.0.0.1")
    with sqlite3.connect(auth.run_store.database_path) as connection:
        connection.execute(
            "UPDATE auth_sessions SET idle_expires_at='2000-01-01T00:00:00.000Z' WHERE token_hash=?",
            (hashlib.sha256(session.session_token.encode()).hexdigest(),),
        )
    assert auth.get_session(session.session_token) is None


def test_auth_http_login_session_and_csrf_protected_logout(tmp_path, monkeypatch):
    from test_api import _write_search_config

    _write_search_config(tmp_path, monkeypatch)
    LocalAuthStore(RunStore.for_workspace(tmp_path)).create_initial_admin(
        "wiki.admin", "correct horse battery staple"
    )
    client = TestClient(app, base_url="https://testserver")

    origin = {"Origin": "https://testserver"}
    failed = client.post("/api/v1/auth/login", headers=origin, json={
        "username": "wiki.admin", "password": "wrong password"
    })
    assert failed.status_code == 401
    assert failed.json()["detail"]["code"] == "INVALID_CREDENTIALS"

    logged_in = client.post("/api/v1/auth/login", headers=origin, json={
        "username": "wiki.admin", "password": "correct horse battery staple"
    })
    assert logged_in.status_code == 200
    assert logged_in.headers["cache-control"] == "no-store"
    assert logged_in.json()["user"]["username"] == "wiki.admin"
    assert client.cookies.get("__Host-ewauth")
    assert client.cookies.get("__Host-ewauth-csrf")
    assert "httponly" in logged_in.headers["set-cookie"].lower()
    assert "secure" in logged_in.headers["set-cookie"].lower()
    assert "samesite=lax" in logged_in.headers["set-cookie"].lower()

    current = client.get("/api/v1/auth/session")
    assert current.status_code == 200
    assert current.json()["authenticated"] is True

    no_origin = client.post("/api/v1/auth/logout")
    assert no_origin.status_code == 403
    denied = client.post("/api/v1/auth/logout", headers=origin)
    assert denied.status_code == 403
    csrf = client.cookies.get("__Host-ewauth-csrf")
    logged_out = client.post("/api/v1/auth/logout", headers={**origin, "X-CSRF-Token": csrf})
    assert logged_out.status_code == 200
    assert client.get("/api/v1/auth/session").json()["authenticated"] is False
