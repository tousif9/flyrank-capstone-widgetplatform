"""Geo enrichment and its fallback chain. Mocks make it deterministic; real provider parsing uses httpx mocks."""
import httpx
import pytest

from app.services import geo
from tests.conftest import OPERATOR, rows


def chaos(client, **flags):
    r = client.put("/api/dev/chaos", json=flags, headers=OPERATOR)
    assert r.status_code == 200, r.text


def stored_geo(response) -> dict:
    return rows("SELECT country, city, geo_provider FROM submissions WHERE id = %s", response.json()["id"])[0]


def test_provider_a_answers_first(client, make_widget, submit):
    r = submit(make_widget()["id"], ip="8.8.8.8")
    assert stored_geo(r)["geo_provider"] == "mock-a"


def test_a_down_means_b_answers(client, make_widget, submit):
    chaos(client, geo_a_down=True)
    r = submit(make_widget()["id"], ip="8.8.8.8")
    assert r.status_code == 201
    g = stored_geo(r)
    assert g["geo_provider"] == "mock-b" and g["country"]


def test_all_down_still_stores_without_geo(client, make_widget, submit):
    chaos(client, geo_a_down=True, geo_b_down=True)
    r = submit(make_widget()["id"], ip="8.8.8.8")
    assert r.status_code == 201
    assert stored_geo(r) == {"country": None, "city": None, "geo_provider": None}


def test_chaos_switches_need_the_operator_token(client):
    assert client.put("/api/dev/chaos", json={"geo_a_down": True}).status_code == 401
    assert client.put("/api/dev/chaos", json={"geo_a_down": True},
                      headers={"Authorization": "Bearer wk_test_alpha_key_000000000000"}).status_code == 401


def test_private_ips_are_not_looked_up_without_a_dev_ip():
    assert geo.lookup_ip("127.0.0.1") is None and geo.lookup_ip("10.0.0.5") is None
    assert geo.lookup_ip("not-an-ip") is None and geo.lookup_ip("8.8.8.8") == "8.8.8.8"


def _client_for(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_real_provider_parsing():
    ok_a = _client_for(lambda req: httpx.Response(200, json={
        "status": "success", "country": "Malaysia", "countryCode": "MY", "city": "Kuching"}))
    assert geo.IpApi().lookup("1.2.3.4", ok_a) == geo.Geo("Malaysia", "MY", "Kuching", "ip-api")
    ok_b = _client_for(lambda req: httpx.Response(200, json={"country_name": "Bangladesh", "country_code": "BD", "city": "Dhaka"}))
    assert geo.IpapiCo().lookup("1.2.3.4", ok_b).country == "Bangladesh"
    with pytest.raises(geo.ProviderDown):
        geo.IpApi().lookup("1.2.3.4", _client_for(lambda req: httpx.Response(200, json={"status": "fail", "message": "quota"})))
    with pytest.raises(httpx.HTTPStatusError):
        geo.IpapiCo().lookup("1.2.3.4", _client_for(lambda req: httpx.Response(429, json={})))


class Broken:
    def __init__(self, name, exc):
        self.name, self.exc = name, exc

    def lookup(self, ip, client):
        raise self.exc


@pytest.mark.parametrize("exc", [httpx.ConnectTimeout("slow"), ValueError("bad json"), KeyError("country")])
def test_any_provider_error_falls_through_to_the_next(exc):
    providers = [Broken("a", exc), geo.Mock("mock-b")]
    assert geo.enrich("8.8.8.8", providers=providers).provider == "mock-b"
    assert geo.enrich("8.8.8.8", providers=[Broken("a", exc), Broken("b", exc)]) is None
