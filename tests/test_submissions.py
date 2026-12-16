"""The public submission endpoint: CORS, validation, size limits, idempotency, storage."""
import pytest

from tests.conftest import A, SITE, contact_fields, rows


def test_preflight_is_answered_for_public_paths_only(client):
    r = client.options("/submissions", headers={
        "Origin": SITE, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,idempotency-key"})
    assert r.status_code == 204
    assert r.headers["access-control-allow-origin"] == "*"
    assert "POST" in r.headers["access-control-allow-methods"]
    assert "Idempotency-Key" in r.headers["access-control-allow-headers"]
    admin = client.options("/api/widgets", headers={"Origin": SITE, "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in admin.headers


def test_valid_cross_origin_submission_is_stored_for_the_right_tenant(client, make_widget, submit):
    w = make_widget()
    r = submit(w["id"])
    assert r.status_code == 201 and r.json()["status"] == "received"
    assert r.headers["access-control-allow-origin"] == "*"
    [row] = rows("SELECT s.data, s.origin, t.name FROM submissions s JOIN tenants t ON t.id = s.tenant_id WHERE s.id = %s",
                 r.json()["id"])
    assert row["data"] == contact_fields() and row["origin"] == SITE and row["name"] == "Alpha"
    assert rows("SELECT kind, status FROM jobs") == [{"kind": "notify_owner", "status": "queued"}]


def test_fields_are_cleaned(client, make_widget, submit):
    w = make_widget()
    r = submit(w["id"], contact_fields(name="  Aisha \n  Rahman\x00 ", message="line one\nline two"))
    [row] = rows("SELECT data FROM submissions WHERE id = %s", r.json()["id"])
    assert row["data"]["name"] == "Aisha Rahman" and row["data"]["message"] == "line one\nline two"


@pytest.mark.parametrize("raw, ctype, status, code", [
    (b'{"widget_id": "wgt_x", "fields": ', "application/json", 400, "invalid_json"),
    (b"\xff\xfe not utf8", "application/json", 400, "invalid_json"),
    (b"widget_id=wgt_x", "application/x-www-form-urlencoded", 415, "unsupported_media_type"),
    (b"[1, 2, 3]", "application/json", 422, "validation_error"),
    (b"null", "application/json", 422, "validation_error"),
    (b'{"widget_id": 5, "fields": ["a"], "admin": true}', "application/json", 422, "validation_error"),
    (b'{"widget_id": "wgt_ok", "fields": {"a": {"nested": 1}}}', "application/json", 422, "validation_error"),
    (b'{"widget_id": "../../etc/passwd", "fields": {}}', "application/json", 422, "validation_error"),
])
def test_malformed_payloads_get_clean_4xx_json(client, raw, ctype, status, code):
    r = client.post("/submissions", content=raw, headers={"Content-Type": ctype, "Origin": SITE})
    assert r.status_code == status and r.json()["error"]["code"] == code


def test_oversized_payload_is_413(client, make_widget, submit):
    w = make_widget()
    r = submit(w["id"], contact_fields(message="A" * 20_000))
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"
    assert rows("SELECT count(*) AS n FROM submissions")[0]["n"] == 0


def test_field_rules_from_the_widget_definition(client, make_widget, submit):
    w = make_widget()
    r = submit(w["id"], {"email": "not-an-email", "phone": "123"})
    assert r.status_code == 422
    details = {d["field"]: d["message"] for d in r.json()["error"]["details"]}
    assert set(details) == {"phone", "name", "email", "message"}
    long = submit(w["id"], contact_fields(name="x" * 101), ip="203.0.113.11")
    assert long.status_code == 422


def test_unknown_inactive_and_foreign_origin_widgets(client, make_widget, submit):
    assert submit("wgt_doesnotexist").status_code == 404
    w = make_widget()
    client.patch(f"/api/widgets/{w['id']}", json={"is_active": False}, headers=A)
    assert submit(w["id"]).status_code == 404
    locked = make_widget(allowed_origins=["https://shop.example"])
    assert submit(locked["id"], origin="https://evil.example").status_code == 403
    assert submit(locked["id"], origin="https://shop.example").status_code == 201


def test_idempotency_key_stores_a_retried_submission_once(client, make_widget, submit):
    w = make_widget()
    first = submit(w["id"], key="retry-key-0001")
    second = submit(w["id"], key="retry-key-0001")
    assert first.status_code == 201 and second.status_code == 200
    assert second.json() == {"status": "received", "id": first.json()["id"], "replayed": True}
    assert rows("SELECT count(*) AS n FROM submissions")[0]["n"] == 1
    assert rows("SELECT count(*) AS n FROM jobs")[0]["n"] == 1
    assert submit(w["id"], key="bad key!").status_code == 422


@pytest.mark.parametrize("payload", [
    {"widget_id": "wgt_" + "a" * 40, "fields": {}},
    {"widget_id": "wgt_x", "fields": {"k" * 33: "v"}},
    {"widget_id": "wgt_x", "fields": {f"f{i}": "v" for i in range(25)}},
    {"widget_id": "wgt_x", "fields": {"email": "😀" * 50}},
    {"widget_id": "wgt_x", "fields": {}, "website": "x" * 600},
])
def test_odd_inputs_never_cause_a_500(client, payload):
    r = client.post("/submissions", json=payload, headers={"Origin": SITE, "X-Forwarded-For": "198.51.100.1"})
    assert 400 <= r.status_code < 500 and "error" in r.json()
