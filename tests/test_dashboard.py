"""Owner dashboard: stats add up, paging works, tenants stay isolated."""
from tests.conftest import A, B, contact_fields


def test_stats_and_listing(client, make_widget, submit):
    w = make_widget()
    other = make_widget(type="signup", title="Newsletter")
    for i in range(3):
        submit(w["id"], contact_fields(email=f"a{i}@example.com"), ip=f"8.8.4.{i}")
    submit(other["id"], {"email": "n@example.com"}, ip="1.1.1.1")
    submit(w["id"], website="bot")  # spam
    s = client.get("/api/stats?days=7", headers=A).json()
    assert s["total_submissions"] == 4 and s["spam_blocked"] == 1
    assert sum(d["count"] for d in s["by_day"]) == 4 and len(s["by_day"]) == 7
    assert sum(c["count"] for c in s["by_country"]) == 4
    assert {x["widget_id"]: x["count"] for x in s["by_widget"]} == {w["id"]: 3, other["id"]: 1}
    page = client.get("/api/submissions?limit=3", headers=A).json()
    assert len(page["items"]) == 3 and page["next_before"]
    rest = client.get("/api/submissions", params={"limit": 3, "before": page["next_before"]}, headers=A).json()
    assert len(rest["items"]) == 1 and rest["next_before"] is None
    only = client.get(f"/api/submissions?widget_id={other['id']}", headers=A).json()["items"]
    assert [x["data"]["email"] for x in only] == ["n@example.com"]


def test_tenant_b_sees_none_of_tenant_a_submissions(client, make_widget, submit):
    w = make_widget()
    submit(w["id"])
    assert client.get("/api/submissions", headers=B).json()["items"] == []
    assert client.get("/api/stats", headers=B).json()["total_submissions"] == 0
    assert client.get(f"/api/submissions?widget_id={w['id']}", headers=B).status_code == 404
    assert client.get(f"/api/stats?widget_id={w['id']}", headers=B).status_code == 404


def test_dashboard_page_and_auth(client):
    assert client.get("/dashboard").status_code == 200
    assert client.get("/api/stats").status_code == 401
    assert client.get("/api/stats?days=0", headers=A).status_code == 422
