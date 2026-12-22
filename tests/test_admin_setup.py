"""admin.setup_database without a server: alembic and psycopg are faked."""

import types

import pytest

from pipeline import admin


class FakeCursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConn:
    def __init__(self, version_row):
        self.version_row, self.statements = version_row, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        self.statements.append(query)
        text = query if isinstance(query, str) else ""
        if "pg_roles" in text:
            return FakeCursor(None)
        if "alembic_version" in text:
            return FakeCursor(self.version_row)
        return FakeCursor(None)


@pytest.fixture
def fake_server(monkeypatch):
    def install(version_row):
        conn = FakeConn(version_row)
        psycopg = pytest.importorskip("psycopg")
        monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)
        monkeypatch.setattr(admin.subprocess, "run",
                            lambda *a, **k: types.SimpleNamespace(returncode=0, stderr="", stdout=""))
        return conn
    return install


def test_setup_reports_the_migration_it_applied(fake_server):
    fake_server(("20261220_0007",))
    done = admin.setup_database("postgresql://admin@db/autoimmune", "autoimmune_app", "x" * 16)
    assert done == {"migration": "20261220_0007", "runtime_login": "autoimmune_app", "login": "created"}


def test_an_empty_migration_record_is_a_clear_error(fake_server):
    """Regression: an alembic_version without a row made setup-db fail with
    "TypeError: 'NoneType' object is not subscriptable" after granting; it now names the problem."""
    fake_server(None)
    with pytest.raises(RuntimeError, match="alembic_version holds no revision"):
        admin.setup_database("postgresql://admin@db/autoimmune", "autoimmune_app", "x" * 16)

