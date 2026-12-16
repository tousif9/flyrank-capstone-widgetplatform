"""Abuse protection: rate limits and spam controls."""
from app.services.ratelimit import RateLimiter, limiter
from tests.conftest import contact_fields, rows


def test_burst_gets_429_and_legitimate_traffic_keeps_flowing(client, make_widget, submit):
    w, other = make_widget(), make_widget(type="signup", title="Newsletter")
    codes = [submit(w["id"], contact_fields(email=f"b{i}@example.com"), ip="198.51.100.7").status_code for i in range(12)]
    assert codes[:5] == [201] * 5 and set(codes[5:]) == {429}
    limited = submit(w["id"], ip="198.51.100.7")
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) >= 1
    assert limited.json()["error"]["code"] == "rate_limited"
    # The service stays up for everyone else, straight away:
    assert submit(w["id"], ip="198.51.100.8").status_code == 201            # another visitor, same widget
    assert submit(other["id"], {"email": "ok@example.com"}, ip="198.51.100.7").status_code == 201  # same visitor, other widget
    assert client.get("/health").status_code == 200


def test_per_widget_limit_caps_a_distributed_flood(client, make_widget, submit, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "rate_widget_burst", 3)
    w = make_widget()
    codes = [submit(w["id"], ip=f"198.51.100.{i}").status_code for i in range(6)]  # 6 different IPs
    assert codes == [201, 201, 201, 429, 429, 429]


def test_bucket_refills_over_time():
    now = [0.0]
    rl = RateLimiter(clock=lambda: now[0])
    assert [rl.hit("k", 2, 60) for _ in range(3)] == [0, 0, 1.0]  # 1 token/s: the 3rd waits 1 s
    now[0] = 1.0
    assert rl.hit("k", 2, 60) == 0


def test_honeypot_is_silently_dropped(client, make_widget, submit):
    w = make_widget()
    r = submit(w["id"], website="http://cheap-pills.example")
    assert r.status_code == 201 and r.json()["status"] == "received"  # the bot is told nothing
    assert rows("SELECT count(*) AS n FROM submissions")[0]["n"] == 0
    assert rows("SELECT reason FROM spam_events") == [{"reason": "honeypot"}]
    assert rows("SELECT count(*) AS n FROM jobs")[0]["n"] == 0


def test_link_stuffing_is_dropped(client, make_widget, submit):
    w = make_widget()
    r = submit(w["id"], contact_fields(message="buy http://a.example http://b.example www.c.example"))
    assert r.status_code == 201
    assert rows("SELECT reason FROM spam_events") == [{"reason": "too_many_links"}]
    one_link = submit(w["id"], contact_fields(message="my site: https://me.example"), ip="203.0.113.99")
    assert one_link.status_code == 201
    assert rows("SELECT count(*) AS n FROM submissions")[0]["n"] == 1


def test_limiter_is_reset_between_tests():
    assert limiter.hit("fresh", 1, 1) == 0
