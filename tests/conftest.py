"""Test setup: a real Postgres database (widgets_test), wiped before every test.

Settings are fixed here, before the app is imported: chaos switches on, mock geo providers,
console email, no retry delay, and X-Forwarded-For trusted so each test can choose its client IP.
"""
import os

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql://widgets:widgets@localhost:5432/widgets_test")
if not TEST_DB.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against {TEST_DB}: the database name must end in _test")

os.environ.update({
    "DATABASE_URL": TEST_DB,
    "PUBLIC_BASE_URL": "http://localhost:8000",
    "CHAOS_ENABLED": "true",
    "OPERATOR_TOKEN": "test-operator-token",
    "GEO_PROVIDERS": "mock-a,mock-b",
    "GEO_DEV_IP": "",
    "TRUST_PROXY": "true",
    "EMAIL_BACKEND": "console",
    "JOB_BACKOFF_SECONDS": "0",
    "RATE_IP_WIDGET_BURST": "5",
    "RATE_IP_WIDGET_PER_MIN": "30",
    "RATE_WIDGET_BURST": "60",
    "RATE_WIDGET_PER_MIN": "300",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.db import close_pool, transaction  # noqa: E402
from app.main import app  # noqa: E402
from app.migrate import migrate  # noqa: E402
from app.repositories import tenants as tenants_repo  # noqa: E402
from app.security import hash_api_key  # noqa: E402
from app.services.ratelimit import limiter  # noqa: E402

KEY_A = "wk_test_alpha_key_000000000000"
KEY_B = "wk_test_beta_key_0000000000000"
OPERATOR = {"Authorization": "Bearer test-operator-token"}
SITE = "http://customer.test:5500"


@pytest.fixture(scope="session")
def client():
    migrate()
    with TestClient(app) as c:
        yield c
    close_pool()


@pytest.fixture(autouse=True)
def clean_db(client):
    with transaction() as conn:
        conn.execute("TRUNCATE tenants, widgets, submissions, spam_events, jobs, alerts RESTART IDENTITY CASCADE")
        conn.execute("UPDATE chaos_flags SET enabled = false")
        tenants_repo.upsert(conn, "Alpha", "owner@alpha.test", hash_api_key(KEY_A))
        tenants_repo.upsert(conn, "Beta", "owner@beta.test", hash_api_key(KEY_B))
    limiter.reset()
    yield


def auth(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


A = auth(KEY_A)
B = auth(KEY_B)


@pytest.fixture
def make_widget(client):
    def make(key=KEY_A, **overrides) -> dict:
        body = {"type": "contact", "title": "Talk to us"} | overrides
        r = client.post("/api/widgets", json=body, headers=auth(key))
        assert r.status_code == 201, r.text
        return r.json()
    return make


def contact_fields(**overrides) -> dict:
    return {"name": "Aisha Rahman", "email": "aisha@example.com", "message": "Hello!"} | overrides


@pytest.fixture
def submit(client):
    def post(widget_id: str, fields: dict | None = None, *, ip="203.0.113.10", origin=SITE, key=None, **extra):
        headers = {"X-Forwarded-For": ip, "Origin": origin}
        if key:
            headers["Idempotency-Key"] = key
        body = {"widget_id": widget_id, "fields": fields if fields is not None else contact_fields()} | extra
        return client.post("/submissions", json=body, headers=headers)
    return post


def rows(sql: str, *params) -> list[dict]:
    with transaction() as conn:
        return conn.execute(sql, params).fetchall()
