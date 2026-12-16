"""Widget management: auth, CRUD, validation, embed snippet and tenant isolation."""
from tests.conftest import A, B


def test_requests_without_a_valid_key_are_rejected(client):
    assert client.get("/api/widgets").status_code == 401
    assert client.get("/api/widgets", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.get("/api/widgets", headers={"Authorization": "Basic abc"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert r.headers["www-authenticate"] == "Bearer"


def test_crud_happy_path(client, make_widget):
    w = make_widget(type="signup", title="Newsletter")
    assert w["id"].startswith("wgt_") and [f["name"] for f in w["fields"]] == ["email", "name"]  # type defaults
    assert client.get(f"/api/widgets/{w['id']}", headers=A).json()["title"] == "Newsletter"
    r = client.patch(f"/api/widgets/{w['id']}", json={"title": "Weekly tips", "display": {"mode": "popover"}}, headers=A)
    assert r.status_code == 200 and r.json()["title"] == "Weekly tips" and r.json()["display"]["mode"] == "popover"
    assert [x["id"] for x in client.get("/api/widgets", headers=A).json()] == [w["id"]]
    assert client.delete(f"/api/widgets/{w['id']}", headers=A).status_code == 204
    assert client.get(f"/api/widgets/{w['id']}", headers=A).status_code == 404


def test_embed_snippet(client, make_widget):
    w = make_widget()
    r = client.get(f"/api/widgets/{w['id']}/embed", headers=A).json()
    assert r["snippet"] == f'<script src="http://localhost:8000/widget.js?id={w["id"]}" async></script>'
    assert w["embed_snippet"] == r["snippet"]


def test_invalid_widget_bodies_get_422_with_details(client):
    r = client.post("/api/widgets", headers=A, json={
        "type": "poll", "title": "", "admin": True, "allowed_origins": ["https://x.com/path"],
        "fields": [{"name": "Email Address", "label": "x"}]})
    assert r.status_code == 422
    fields = {d["field"] for d in r.json()["error"]["details"]}
    assert {"type", "title", "admin", "allowed_origins"} <= fields
    dup = [{"name": "email", "label": "a"}, {"name": "email", "label": "b"}]
    assert client.post("/api/widgets", headers=A, json={"type": "signup", "title": "x", "fields": dup}).status_code == 422
    trap = [{"name": "website", "label": "Website"}]
    assert client.post("/api/widgets", headers=A, json={"type": "signup", "title": "x", "fields": trap}).status_code == 422
    assert client.post("/api/widgets", headers=A, content=b"{oops", ).status_code == 400


def test_patch_rules(client, make_widget):
    w = make_widget()
    assert client.patch(f"/api/widgets/{w['id']}", json={}, headers=A).status_code == 422
    assert client.patch(f"/api/widgets/{w['id']}", json={"title": None}, headers=A).status_code == 422


def test_tenant_b_cannot_see_or_touch_tenant_a_widgets(client, make_widget):
    w = make_widget()
    wid = w["id"]
    assert client.get(f"/api/widgets/{wid}", headers=B).status_code == 404
    assert client.patch(f"/api/widgets/{wid}", json={"title": "pwned"}, headers=B).status_code == 404
    assert client.delete(f"/api/widgets/{wid}", headers=B).status_code == 404
    assert client.get(f"/api/widgets/{wid}/embed", headers=B).status_code == 404
    assert client.get("/api/widgets", headers=B).json() == []
    assert client.get(f"/api/widgets/{wid}", headers=A).json()["title"] == "Talk to us"  # untouched
