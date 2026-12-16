"""Widget delivery: loader, versioned bundle, cached config."""
import re

from tests.conftest import A


def test_loader_is_short_lived_and_points_at_a_versioned_bundle(client):
    r = client.get("/widget.js?id=wgt_anything")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/javascript")
    assert r.headers["cache-control"] == "public, max-age=300"
    assert re.search(r"/static/widget\.[0-9a-f]{12}\.js", r.text)


def test_bundle_is_immutable_and_only_the_current_version_exists(client):
    url = re.search(r"/static/widget\.[0-9a-f]{12}\.js", client.get("/widget.js").text).group(0)
    r = client.get(url)
    assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "WidgetPlatform" in r.text and len(r.content) < 8000  # minified
    assert client.get("/static/widget.000000000000.js").status_code == 404


def test_config_is_small_cached_public_and_revalidates(client, make_widget):
    w = make_widget(allowed_origins=["https://shop.example"])
    r = client.get(f"/widgets/{w['id']}/config", headers={"Origin": "https://shop.example"})
    assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=60"
    assert r.headers["access-control-allow-origin"] == "*"
    body = r.json()
    assert body["submit_url"] == "http://localhost:8000/submissions"
    assert "tenant_id" not in body and "allowed_origins" not in body and len(r.content) < 1500
    again = client.get(f"/widgets/{w['id']}/config", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304 and again.content == b""


def test_config_changes_after_an_edit_and_hides_inactive_widgets(client, make_widget):
    w = make_widget()
    etag = client.get(f"/widgets/{w['id']}/config").headers["etag"]
    client.patch(f"/api/widgets/{w['id']}", json={"title": "New title"}, headers=A)
    assert client.get(f"/widgets/{w['id']}/config").headers["etag"] != etag
    client.patch(f"/api/widgets/{w['id']}", json={"is_active": False}, headers=A)
    r = client.get(f"/widgets/{w['id']}/config")
    assert r.status_code == 404 and r.headers["cache-control"] == "no-store"


def test_head_requests_work_like_get_without_a_body(client, make_widget):
    w = make_widget()
    for path in ("/health", "/widget.js?id=x", f"/widgets/{w['id']}/config"):
        r = client.head(path)
        assert r.status_code == 200 and r.content == b"", path
    assert client.head("/widget.js").headers["cache-control"] == "public, max-age=300"
