"""Runs the six acceptance probes from the capstone brief against a running system and prints PASS/FAIL.

    docker compose up --build -d
    docker compose exec -T api python -m app.seed
    docker compose exec -T api python scripts/probes.py

Needs the seeded demo widgets, CHAOS_ENABLED=true and the worker running. Settings via env:
BASE_URL (default http://localhost:8000), OPERATOR_TOKEN, SEED_KEY_ALPHA, MAILPIT_URL, CUSTOMER_SITE_URL.
"""
import os
import sys
import time
import uuid

import httpx

BASE = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
OWNER = {"Authorization": "Bearer " + os.environ.get("SEED_KEY_ALPHA", "wk_demo_alpha_0000000000000000")}
OPERATOR = {"Authorization": "Bearer " + os.environ.get("OPERATOR_TOKEN", "dev-operator-token")}
SITE = "http://localhost:5500"
results: list[tuple[str, bool, str]] = []
http = httpx.Client(base_url=BASE, timeout=10)


def check(name: str, ok: bool, detail: str) -> bool:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    return ok


def post(widget_id: str, fields: dict, **extra) -> httpx.Response:
    return http.post("/submissions", json={"widget_id": widget_id, "fields": fields} | extra,
                     headers={"Origin": SITE, "Idempotency-Key": uuid.uuid4().hex})


def find(widget_id: str, submission_id: str) -> dict | None:
    items = http.get(f"/api/submissions?widget_id={widget_id}&limit=50", headers=OWNER).json()["items"]
    return next((i for i in items if i["id"] == submission_id), None)


def chaos(**flags) -> None:
    http.put("/api/dev/chaos", json=flags, headers=OPERATOR).raise_for_status()


def tag() -> str:
    return uuid.uuid4().hex[:6]


def main() -> int:
    chaos(geo_a_down=False, geo_b_down=False, email_fail=False)

    # PROBE 1: valid cross-origin submission -> 2xx, stored, visible in the dashboard API
    pre = http.options("/submissions", headers={"Origin": SITE, "Access-Control-Request-Method": "POST",
                                                "Access-Control-Request-Headers": "content-type,idempotency-key"})
    email = f"probe1-{tag()}@example.com"
    r = post("wgt_demo_signup", {"email": email, "name": "Probe One"})
    row = find("wgt_demo_signup", r.json().get("id", "")) if r.status_code == 201 else None
    check("Probe 1  valid cross-origin submission",
          pre.status_code == 204 and r.status_code == 201 and r.headers.get("access-control-allow-origin") == "*"
          and row is not None and row["data"]["email"] == email,
          f"preflight {pre.status_code}, POST {r.status_code}, ACAO={r.headers.get('access-control-allow-origin')}, "
          f"in dashboard={row is not None}")
    site_url = os.environ.get("CUSTOMER_SITE_URL")
    if site_url:
        page = httpx.get(site_url, timeout=5)
        check("Probe 1b customer site on a second origin embeds the snippet",
              page.status_code == 200 and "localhost:8000/widget.js?id=wgt_demo_signup" in page.text,
              f"GET {site_url} -> {page.status_code}")

    # PROBE 2: malformed and oversized payloads -> clean 4xx JSON, never 500
    bad = http.post("/submissions", content=b'{"widget_id": "wgt_demo_signup", "fields": ',
                    headers={"Content-Type": "application/json", "Origin": SITE})
    big = post("wgt_demo_signup", {"email": "x@example.com", "name": "A" * 20_000})
    check("Probe 2  malformed + oversized payloads",
          bad.status_code == 400 and big.status_code == 413
          and bad.json()["error"]["code"] == "invalid_json" and big.json()["error"]["code"] == "payload_too_large",
          f"malformed -> {bad.status_code} {bad.json()['error']['code']}, oversized -> {big.status_code} {big.json()['error']['code']}")

    # PROBE 3: burst -> 429s appear; a normal request right after still succeeds
    codes = [post("wgt_demo_contact", {"name": "Burst", "email": f"burst{i}@example.com", "message": "flood"}).status_code
             for i in range(15)]
    limited = [c for c in codes if c == 429]
    other = post("wgt_beta_waitlist", {"email": f"normal-{tag()}@example.com"})
    retry_after = 0
    last = http.post("/submissions", json={"widget_id": "wgt_demo_contact", "fields": {}}, headers={"Origin": SITE})
    if last.status_code == 429:
        retry_after = int(last.headers.get("retry-after", "2"))
    time.sleep(retry_after + 0.2)
    same = post("wgt_demo_contact", {"name": "Normal", "email": f"normal-{tag()}@example.com", "message": "hi"})
    check("Probe 3  burst -> 429, service stays up",
          len(limited) > 0 and other.status_code == 201 and same.status_code == 201,
          f"burst codes {codes}; another widget right after -> {other.status_code}; "
          f"same widget after Retry-After {retry_after}s -> {same.status_code}")

    # PROBE 4: provider A down -> B enriches; both down -> stored without geo
    chaos(geo_a_down=True)
    rb = post("wgt_demo_signup", {"email": f"geo-b-{tag()}@example.com"})
    row_b = find("wgt_demo_signup", rb.json()["id"])
    chaos(geo_b_down=True)
    rn = post("wgt_demo_signup", {"email": f"geo-none-{tag()}@example.com"})
    row_n = find("wgt_demo_signup", rn.json()["id"])
    chaos(geo_a_down=False, geo_b_down=False)
    providers = [p.strip() for p in os.environ.get("GEO_PROVIDERS", "mock-a,mock-b").split(",")]
    check("Probe 4  geo fallback chain",
          rb.status_code == 201 and row_b and row_b["geo_provider"] == providers[1] and row_b["country"]
          and rn.status_code == 201 and row_n and row_n["geo_provider"] is None and row_n["country"] is None,
          f"A down -> {rb.status_code}, enriched by {row_b and row_b['geo_provider']} ({row_b and row_b['country']}); "
          f"both down -> {rn.status_code}, geo={row_n and row_n['country']}")

    # PROBE 5: side effect forced to throw -> submission still succeeds and is stored; the job alerts.
    # First let the worker send the emails already queued above, so only this probe's job is affected.
    for _ in range(30):
        if all((find("wgt_demo_signup", x.json()["id"]) or {}).get("notified_at") for x in (rb, rn)):
            break
        time.sleep(1)
    chaos(email_fail=True)
    alerts_before = len(http.get("/api/alerts", headers=OWNER).json())
    r5 = post("wgt_demo_signup", {"email": f"email-fails-{tag()}@example.com"})
    stored = find("wgt_demo_signup", r5.json()["id"]) is not None
    alerted = False
    for _ in range(60):  # 4 attempts with backoff 2 s, 4 s, 8 s: about 15 s
        if len(http.get("/api/alerts", headers=OWNER).json()) > alerts_before:
            alerted = True
            break
        time.sleep(1)
    chaos(email_fail=False)
    check("Probe 5  failing email does not block the submission",
          r5.status_code == 201 and stored and alerted,
          f"POST -> {r5.status_code}, stored={stored}, job retried then alerted={alerted}")

    # PROBE 6: honeypot filled like a bot -> silently dropped
    stats_before = http.get("/api/stats?days=1", headers=OWNER).json()["spam_blocked"]
    bot_email = f"bot-{tag()}@spam.example"
    r6 = post("wgt_demo_signup", {"email": bot_email}, website="http://cheap-pills.example")
    items = http.get("/api/submissions?widget_id=wgt_demo_signup&limit=200", headers=OWNER).json()["items"]
    stats_after = http.get("/api/stats?days=1", headers=OWNER).json()["spam_blocked"]
    check("Probe 6  honeypot",
          r6.status_code == 201 and all(i["data"].get("email") != bot_email for i in items) and stats_after == stats_before + 1,
          f"POST -> {r6.status_code} (looks like success to the bot), stored=False, spam_blocked {stats_before} -> {stats_after}")

    mailpit = os.environ.get("MAILPIT_URL")
    if mailpit:
        found = False
        for _ in range(20):
            msgs = httpx.get(f"{mailpit}/api/v1/search", params={"query": "Get the weekly roast notes"}, timeout=5).json()
            if msgs.get("messages_count", 0) > 0:
                found = True
                break
            time.sleep(1)
        check("Extra    notification email delivered to Mailpit", found, f"Mailpit messages found={found}")

    passed = sum(ok for _, ok, _ in results)
    print(f"\n{passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
