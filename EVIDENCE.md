# Evidence

One proof per requirement box in Section 6 of the brief. All output below is pasted from real runs, not retyped.

- **Local transcripts:** recorded on 16 December 2026 against a freshly migrated and seeded database (`python -m app.seed`), with the API on `:8000`, the worker running, the customer site on `:5500`, `GEO_PROVIDERS=mock-a,mock-b` and `GEO_DEV_IP=8.8.8.8`. Long JSON bodies are shortened with `...` where marked.
- **Automated proof:** `pytest -v` (53 tests) and `scripts/probes.py` (the six acceptance probes), both also run by [GitHub Actions on a clean runner](https://github.com/tousif9/flyrank-capstone-widgetplatform/actions/runs/49739090790), after `docker compose up`.

## Acceptance probes on a clean machine (GitHub Actions)

[CI job: docker compose up + seed + acceptance probes](https://github.com/tousif9/flyrank-capstone-widgetplatform/actions/runs/49739090790/job/153223200804)

```text
[PASS] Probe 1  valid cross-origin submission: preflight 204, POST 201, ACAO=*, in dashboard=True
[PASS] Probe 1b customer site on a second origin embeds the snippet: GET http://customer-site:5500 -> 200
[PASS] Probe 2  malformed + oversized payloads: malformed -> 400 invalid_json, oversized -> 413 payload_too_large
[PASS] Probe 3  burst -> 429, service stays up: burst codes [201, 201, 201, 201, 201, 429, 429, 429, 429, 429, 429, 429, 429, 429, 429]; another widget right after -> 201; same widget after Retry-After 2s -> 201
[PASS] Probe 4  geo fallback chain: A down -> 201, enriched by mock-b (Germany); both down -> 201, geo=None
[PASS] Probe 5  failing email does not block the submission: POST -> 201, stored=True, job retried then alerted=True
[PASS] Probe 6  honeypot: POST -> 201 (looks like success to the bot), stored=False, spam_blocked 0 -> 1
[PASS] Extra    notification email delivered to Mailpit: Mailpit messages found=True
8/8 probes passed
```

---

## Widget management

### ☑ Authenticated CRUD endpoints; requests without valid auth are rejected

```text
$ curl -s -w "  (HTTP %{http_code})" http://localhost:8000/api/widgets
{"error":{"code":"unauthorized","message":"Missing API key. Send: Authorization: Bearer <your key>."}}  (HTTP 401)

$ curl -s -w "  (HTTP %{http_code})" http://localhost:8000/api/widgets -H "Authorization: Bearer wk_live_wrong"
{"error":{"code":"unauthorized","message":"Invalid API key."}}  (HTTP 401)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/api/widgets -H "Authorization: Bearer wk_demo_alpha_0000000000000000" -H 'Content-Type: application/json' -d '{"type":"signup","title":"Launch list","button_text":"Notify me"}'
{"id":"wgt_c355aisxnasj","type":"signup","title":"Launch list","description":"","fields":[{"name":"email","label":"Email","type":"email","required":true,"max_length":254,"placeholder":""},{"name":"name","label":"Name","type":"text","required":false,"max_length":100,"placeholder":""}],"button_text":"Notify me","display":{"mode":"inline","theme_color":"#0f766e","success_message":"Thanks! We got your details."},"allowed_origins":[],"is_active":true,"embed_snippet":"<script src=\"http://localhost:8000/widget.js?id=wgt_c355aisxnasj\" async></script>","created_at":"2026-12-16T06:53:47.967614Z","updated_at":"2026-12-16T06:53:47.967614Z"}  (HTTP 201)
```

```text
$ curl -s -H "Authorization: Bearer wk_demo_alpha_0000000000000000" http://localhost:8000/api/widgets | python3 -c "import sys,json; print([w['id'] for w in json.load(sys.stdin)])"
['wgt_c355aisxnasj', 'wgt_demo_contact', 'wgt_demo_signup']

$ curl -s -w '  (HTTP %{http_code})' -X PATCH http://localhost:8000/api/widgets/wgt_c355aisxnasj -H "Authorization: Bearer wk_demo_alpha_0000000000000000" -H 'Content-Type: application/json' -d '{"title":"Launch list (Dec)"}' | cut -c1-110
{"id":"wgt_c355aisxnasj","type":"signup","title":"Launch list (Dec)","description":"","fields":[{"name":"email

$ curl -s -w '  (HTTP %{http_code})' -X PATCH http://localhost:8000/api/widgets/wgt_c355aisxnasj -H "Authorization: Bearer wk_demo_alpha_0000000000000000" -H 'Content-Type: application/json' -d '{"type":"poll","title":""}'
{"error":{"code":"validation_error","message":"The request is invalid.","details":[{"field":"title","message":"String should have at least 1 character"},{"field":"type","message":"Extra inputs are not permitted"}]}}  (HTTP 422)

$ curl -s -o /dev/null -w 'DELETE -> HTTP %{http_code}' -X DELETE http://localhost:8000/api/widgets/wgt_c355aisxnasj -H "Authorization: Bearer wk_demo_alpha_0000000000000000"
DELETE -> HTTP 204
```

Tests:
```text
tests/test_widgets.py::test_requests_without_a_valid_key_are_rejected PASSED
tests/test_widgets.py::test_crud_happy_path PASSED
tests/test_widgets.py::test_invalid_widget_bodies_get_422_with_details PASSED
tests/test_widgets.py::test_patch_rules PASSED
```

### ☑ Multi-tenant isolation: tenant A cannot read or modify tenant B's widgets or submissions

Beta's key against Alpha's widget `wgt_demo_signup`:

```text
$ curl -s -w '  (HTTP %{http_code})' http://localhost:8000/api/widgets/wgt_demo_signup -H "Authorization: Bearer wk_demo_beta_00000000000000000"
{"error":{"code":"not_found","message":"Widget wgt_demo_signup not found."}}  (HTTP 404)

$ curl -s -w '  (HTTP %{http_code})' -X PATCH http://localhost:8000/api/widgets/wgt_demo_signup -H "Authorization: Bearer wk_demo_beta_00000000000000000" -H 'Content-Type: application/json' -d '{"title":"pwned"}'
{"error":{"code":"not_found","message":"Widget wgt_demo_signup not found."}}  (HTTP 404)

$ curl -s -w '  (HTTP %{http_code})' -X DELETE http://localhost:8000/api/widgets/wgt_demo_signup -H "Authorization: Bearer wk_demo_beta_00000000000000000"
{"error":{"code":"not_found","message":"Widget wgt_demo_signup not found."}}  (HTTP 404)

$ curl -s -w '  (HTTP %{http_code})' 'http://localhost:8000/api/submissions?widget_id=wgt_demo_signup' -H "Authorization: Bearer wk_demo_beta_00000000000000000"
{"error":{"code":"not_found","message":"Widget wgt_demo_signup not found."}}  (HTTP 404)

$ curl -s -H "Authorization: Bearer wk_demo_beta_00000000000000000" http://localhost:8000/api/submissions?limit=200 | python3 -c "import sys,json; print('widgets in Beta results:', sorted({i['widget_id'] for i in json.load(sys.stdin)['items']}))"
widgets in Beta results: ['wgt_beta_waitlist']

$ curl -s -H "Authorization: Bearer wk_demo_alpha_0000000000000000" http://localhost:8000/api/widgets/wgt_demo_signup | python3 -c "import sys,json; print('title still:', json.load(sys.stdin)['title'])"
title still: Get the weekly roast notes
```

Tests:
```text
tests/test_dashboard.py::test_tenant_b_sees_none_of_tenant_a_submissions PASSED
tests/test_jobs.py::test_failing_email_never_blocks_the_submission PASSED
tests/test_widgets.py::test_tenant_b_cannot_see_or_touch_tenant_a_widgets PASSED
```
(The last one also checks that a failure alert reaches only the tenant who owns the submission.)

## Widget delivery

### ☑ Embed snippet generated per widget
### ☑ Public config endpoint: small payload, correct HTTP cache headers
### ☑ Widget JavaScript served as a versioned bundle (new version = new URL)

```text
$ curl -s -H "Authorization: Bearer wk_demo_alpha_0000000000000000" http://localhost:8000/api/widgets/wgt_demo_signup/embed
{"widget_id":"wgt_demo_signup","snippet":"<script src=\"http://localhost:8000/widget.js?id=wgt_demo_signup\" async></script>","script_url":"http://localhost:8000/widget.js?id=wgt_demo_signup"}

$ curl -s -i 'http://localhost:8000/widgets/wgt_demo_signup/config' -H 'Origin: http://localhost:5500' | grep -iE '^HTTP|^cache-control|^etag|^content-length|^access-control-allow-origin|^\{'
HTTP/1.1 200 OK
cache-control: public, max-age=60
etag: "a55018b641c21b7e"
content-length: 536
access-control-allow-origin: *
{"id":"wgt_demo_signup","type":"signup","title":"Get the weekly roast notes","description":"One short email every Friday. Unsubscribe any time.","fields":[{"name":"email","label":"Email","type":"email","required":true,"max_length":254,"placeholder":""},{"name":"name","label":"Name","type":"text","required":false,"max_length":100,"placeholder":""}],"button_text":"Subscribe","display":{"mode":"inline","theme_color":"#0f766e","success_message":"You're in! Check your inbox on Friday."},"submit_url":"http://localhost:8000/submissions"}

$ curl -s -o /dev/null -w 'If-None-Match -> HTTP %{http_code}, %{size_download} bytes' http://localhost:8000/widgets/wgt_demo_signup/config -H "If-None-Match: $(curl -s -i http://localhost:8000/widgets/wgt_demo_signup/config | grep -i ^etag | cut -d' ' -f2 | tr -d '\r')"
If-None-Match -> HTTP 304, 0 bytes

$ curl -s -i 'http://localhost:8000/widget.js?id=wgt_demo_signup' | grep -iE '^HTTP|^cache-control|^content-length'; curl -s 'http://localhost:8000/widget.js?id=wgt_demo_signup' | grep -o 'http://localhost:8000/static/widget[.][0-9a-f]*[.]js'
HTTP/1.1 200 OK
cache-control: public, max-age=300
content-length: 435
http://localhost:8000/static/widget.3d0201686b4e.js

$ BUNDLE=$(curl -s 'http://localhost:8000/widget.js?id=wgt_demo_signup' | grep -o '/static/widget[.][0-9a-f]*[.]js'); curl -s -i http://localhost:8000$BUNDLE | grep -iE '^HTTP|^cache-control|^content-length'
HTTP/1.1 200 OK
cache-control: public, max-age=31536000, immutable
content-length: 6200

$ curl -s -w '  (HTTP %{http_code})' http://localhost:8000/static/widget.000000000000.js
{"error":{"code":"not_found","message":"Unknown bundle version."}}  (HTTP 404)
```

The config is 536 bytes with `max-age=60` and an ETag (a repeat request with `If-None-Match` gets a 304 and 0 bytes). The loader is 435 bytes with `max-age=300`. The bundle URL contains the first 12 hex characters of the SHA-256 of its minified content (6,200 bytes, from 8,168 bytes of source), so it is cached for a year as `immutable` and any change gives a new URL; old versions 404.

Tests:
```text
tests/test_delivery.py::test_loader_is_short_lived_and_points_at_a_versioned_bundle PASSED
tests/test_delivery.py::test_bundle_is_immutable_and_only_the_current_version_exists PASSED
tests/test_delivery.py::test_config_is_small_cached_public_and_revalidates PASSED
tests/test_delivery.py::test_config_changes_after_an_edit_and_hides_inactive_widgets PASSED
tests/test_delivery.py::test_head_requests_work_like_get_without_a_body PASSED
tests/test_widgets.py::test_embed_snippet PASSED
```

### ☑ The widget renders on a page served from a different origin than the API

Headless Chrome on the customer site (`http://localhost:5500`), loading from the API (`http://localhost:8000`):

```text
page origin: http://localhost:5500
widgets mounted: ['wgt_demo_signup (shadow DOM)', 'wgt_demo_contact (shadow DOM)']
requests to the API origin (http://localhost:8000):
    GET http://localhost:8000/widget.js?id=wgt_demo_signup
    GET http://localhost:8000/widget.js?id=wgt_demo_contact
    GET http://localhost:8000/static/widget.3d0201686b4e.js
    GET http://localhost:8000/widgets/wgt_demo_signup/config
    GET http://localhost:8000/widgets/wgt_demo_contact/config
browser POST /submissions -> 201, Access-Control-Allow-Origin: *, body {'status': 'received', 'id': 'c5c4203a-3c2e-4fe3-a3cc-b1336d8b9bb3', 'replayed': False}
message shown to the visitor: You're in! Check your inbox on Friday.

$ psql ... -c "select data->>'email', origin, geo_provider from submissions where data->>'email'='rizal.ahmad@example.com';"
 rizal.ahmad@example.com | http://localhost:5500 | mock-a
```

Two widgets, one bundle download. Screenshot (the popover widget after a bad submission, showing the server's 422 messages per field):

![customer site](docs/customer-site.png)

## Public submission API

### ☑ Cross-origin submissions work: CORS headers correct, preflight (OPTIONS) handled

```text
$ curl -s -i -X OPTIONS http://localhost:8000/submissions -H 'Origin: http://localhost:5500' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: content-type,idempotency-key' | grep -iE '^HTTP|^access-control'
HTTP/1.1 204 No Content
access-control-allow-origin: *
access-control-allow-methods: GET, POST, OPTIONS
access-control-allow-headers: Content-Type, Idempotency-Key
access-control-expose-headers: Retry-After, ETag
access-control-max-age: 600

$ curl -s -i -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -H 'Idempotency-Key: 6f1c2a90-evidence-0001' -d '{"widget_id":"wgt_demo_signup","fields":{"email":"nur.aisyah@example.com","name":"Nur Aisyah"}}' | grep -iE '^HTTP|^access-control-allow-origin|^\{'
HTTP/1.1 201 Created
access-control-allow-origin: *
{"status":"received","id":"674fdba7-bacb-46b4-bb1f-f2c2c9989ba3","replayed":false}

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -H 'Idempotency-Key: 6f1c2a90-evidence-0001' -d '{"widget_id":"wgt_demo_signup","fields":{"email":"nur.aisyah@example.com","name":"Nur Aisyah"}}'
{"status":"received","id":"674fdba7-bacb-46b4-bb1f-f2c2c9989ba3","replayed":true}  (HTTP 200)

$ curl -s -i -X OPTIONS http://localhost:8000/api/widgets -H 'Origin: http://localhost:5500' -H 'Access-Control-Request-Method: GET' | grep -iE '^HTTP|^access-control' || echo '(no Access-Control-* headers: the owner API is not callable from other origins)'
HTTP/1.1 405 Method Not Allowed
```

The owner API answers the cross-origin preflight with `405` and **no** `Access-Control-*` headers, so browsers block it: only the public paths are open to other origins.

Tests:
```text
tests/test_submissions.py::test_preflight_is_answered_for_public_paths_only PASSED
tests/test_submissions.py::test_valid_cross_origin_submission_is_stored_for_the_right_tenant PASSED
tests/test_submissions.py::test_unknown_inactive_and_foreign_origin_widgets PASSED
```

### ☑ All input validated; malformed and oversized payloads rejected with 4xx and JSON errors

```text
$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id": "wgt_demo_signup", "fields": '
{"error":{"code":"invalid_json","message":"The request body is not valid JSON."}}  (HTTP 400)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" --data-binary @/tmp/big.json   # 20 KB body
{"error":{"code":"payload_too_large","message":"The request body is larger than 16 KB."}}  (HTTP 413)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H 'Content-Type: text/plain' -d 'hello'
{"error":{"code":"unsupported_media_type","message":"Send the body as application/json."}}  (HTTP 415)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id": 5, "fields": ["a"], "admin": true}'
{"error":{"code":"validation_error","message":"The request body is invalid.","details":[{"field":"widget_id","message":"Input should be a valid string"},{"field":"fields","message":"Input should be a valid dictionary"},{"field":"admin","message":"Extra inputs are not permitted"}]}}  (HTTP 422)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_contact","fields":{"email":"not-an-email","phone":"123"}}'
{"error":{"code":"validation_error","message":"Some fields are invalid.","details":[{"field":"phone","message":"This widget has no such field."},{"field":"name","message":"Name is required."},{"field":"email","message":"Email is not a valid email address."},{"field":"message","message":"Message is required."}]}}  (HTTP 422)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_nope","fields":{}}'
{"error":{"code":"not_found","message":"Widget not found or not active."}}  (HTTP 404)
```

Tests (every case must be a 4xx with the JSON error shape, never a 500):
```text
tests/test_submissions.py::test_fields_are_cleaned PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": "wgt_x", "fields": -application/json-400-invalid_json] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[\xff\xfe not utf8-application/json-400-invalid_json] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[widget_id=wgt_x-application/x-www-form-urlencoded-415-unsupported_media_type] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[[1, 2, 3]-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[null-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": 5, "fields": ["a"], "admin": true}-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": "wgt_ok", "fields": {"a": {"nested": 1}}}-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": "../../etc/passwd", "fields": {}}-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_oversized_payload_is_413 PASSED
tests/test_submissions.py::test_field_rules_from_the_widget_definition PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload0] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload1] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload2] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload3] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload4] PASSED
```

### ☑ Valid submissions stored safely, linked to the right widget and tenant

```text
$ curl -s -H "Authorization: Bearer wk_demo_alpha_0000000000000000" 'http://localhost:8000/api/submissions?widget_id=wgt_demo_signup&limit=1' | python3 -m json.tool
{
    "items": [
        {
            "id": "674fdba7-bacb-46b4-bb1f-f2c2c9989ba3",
            "widget_id": "wgt_demo_signup",
            "data": {
                "name": "Nur Aisyah",
                "email": "nur.aisyah@example.com"
            },
            "origin": "http://localhost:5500",
            "country": "Germany",
            "country_code": "DE",
            "city": "Berlin",
            "geo_provider": "mock-a",
            "notified_at": null,
            "created_at": "2026-12-16T06:53:48.316985+00:00"
        }
    ],
    "next_before": "2026-12-16T06:53:48.316985+00:00"
}

$ psql -h localhost -p 5433 -U postgres widgets -c "select s.id, s.widget_id, t.name as tenant, s.origin, s.country, s.geo_provider from submissions s join tenants t on t.id = s.tenant_id where s.id = '674fdba7-bacb-46b4-bb1f-f2c2c9989ba3';"
                  id                  |    widget_id    |        tenant         |        origin         | country | geo_provider 
--------------------------------------+-----------------+-----------------------+-----------------------+---------+--------------
 674fdba7-bacb-46b4-bb1f-f2c2c9989ba3 | wgt_demo_signup | Alpha Coffee Roasters | http://localhost:5500 | Germany | mock-a
(1 row)
```

The idempotent replay of the same submission (`replayed: true`, HTTP 200) is shown in the CORS section above: the database holds it once.

Tests:
```text
tests/test_submissions.py::test_valid_cross_origin_submission_is_stored_for_the_right_tenant PASSED
tests/test_submissions.py::test_idempotency_key_stores_a_retried_submission_once PASSED
```

## Abuse protection

### ☑ Rate limiting per IP and per widget returns 429 under a burst, and the API keeps serving legitimate traffic

```text
$ for i in $(seq 1 10); do curl -s -o /dev/null -w '%{http_code} ' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_contact","fields":{"name":"Flood","email":"flood@example.com","message":"spam spam"}}'; done
201 201 201 201 201 429 429 429 429 429 

$ curl -s -i -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_contact","fields":{"name":"Flood","email":"flood@example.com","message":"spam"}}' | grep -iE '^HTTP|^retry-after|^\{'
HTTP/1.1 429 Too Many Requests
retry-after: 2
{"error":{"code":"rate_limited","message":"Too many submissions. Try again in 2 s."}}

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_beta_waitlist","fields":{"email":"real.person@example.com"}}'   # another widget, right after
{"status":"received","id":"f3276fa9-1646-44dc-82ec-fefcba4576cb","replayed":false}  (HTTP 201)

$ curl -s -w '  (HTTP %{http_code})' http://localhost:8000/health
{"status":"ok"}  (HTTP 200)

$ sleep 2; curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_contact","fields":{"name":"Lee","email":"lee@example.com","message":"Do you ship to Sibu?"}}'   # same widget after Retry-After
{"status":"received","id":"02154d0f-9ac3-4380-9df8-0ec997929ffb","replayed":false}  (HTTP 201)
```

Tests:
```text
tests/test_protection.py::test_burst_gets_429_and_legitimate_traffic_keeps_flowing PASSED
tests/test_protection.py::test_per_widget_limit_caps_a_distributed_flood PASSED
tests/test_protection.py::test_bucket_refills_over_time PASSED
```

### ☑ At least one spam-prevention technique demonstrably blocks a spam submission

Two: the honeypot field and a link-stuffing heuristic. Both answer like a success so a bot learns nothing.

```text
$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_signup","fields":{"email":"honeypot-bot@bots.example"},"website":"http://cheap-pills.example"}'   # honeypot filled
{"status":"received","id":"45ff9a98-27c7-4986-a3ac-5c54d8b9f212","replayed":false}  (HTTP 201)

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_contact","fields":{"name":"SEO King","email":"link-bot@bots.example","message":"cheap http://a.example http://b.example www.c.example"}}'   # link stuffing
{"status":"received","id":"969bd52c-0e3b-444b-9bd2-d40c9e3f872b","replayed":false}  (HTTP 201)

$ psql -h localhost -p 5433 -U postgres widgets -c "select count(*) as stored_rows_from_these_bots from submissions where data->>'email' in ('honeypot-bot@bots.example', 'link-bot@bots.example');"
 stored_rows_from_these_bots 
-----------------------------
                           0
(1 row)

$ curl -s -H 'Authorization: Bearer wk_demo_alpha_0000000000000000' 'http://localhost:8000/api/stats?days=1' | python3 -c "import sys,json; d=json.load(sys.stdin); print('Alpha spam_blocked today:', d['spam_blocked'], d['spam_by_reason'])"
Alpha spam_blocked today: 3 [{'reason': 'too_many_links', 'count': 2}, {'reason': 'honeypot', 'count': 1}]
```

Tests:
```text
tests/test_protection.py::test_honeypot_is_silently_dropped PASSED
tests/test_protection.py::test_link_stuffing_is_dropped PASSED
```

## Enrichment and safe side effects

### ☑ Provider A down → provider B answers → submission enriched
### ☑ All providers down → submission still succeeds (without geo)

```text
$ curl -s -X PUT http://localhost:8000/api/dev/chaos -H "Authorization: Bearer dev-operator-token" -H 'Content-Type: application/json' -d '{"geo_a_down":true}'
{"geo_a_down":true,"geo_b_down":false,"email_fail":false}

$ curl -s -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_signup","fields":{"email":"geo.b@example.com"}}'
{"status":"received","id":"d3af0809-fccd-402c-bf63-e1e5f80d0bd2","replayed":false}

$ curl -s -X PUT http://localhost:8000/api/dev/chaos -H "Authorization: Bearer dev-operator-token" -H 'Content-Type: application/json' -d '{"geo_b_down":true}'
{"geo_a_down":true,"geo_b_down":true,"email_fail":false}

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_signup","fields":{"email":"no.geo@example.com"}}'
{"status":"received","id":"e8984b48-1843-4308-829e-3ab936597990","replayed":false}  (HTTP 201)

$ curl -s -X PUT http://localhost:8000/api/dev/chaos -H "Authorization: Bearer dev-operator-token" -H 'Content-Type: application/json' -d '{"geo_a_down":false,"geo_b_down":false}'
{"geo_a_down":false,"geo_b_down":false,"email_fail":false}

$ psql -h localhost -p 5433 -U postgres widgets -c "select data->>'email' as email, country, city, geo_provider from submissions where data->>'email' in ('nur.aisyah@example.com','geo.b@example.com','no.geo@example.com') order by created_at;"
         email          | country |  city  | geo_provider 
------------------------+---------+--------+--------------
 nur.aisyah@example.com | Germany | Berlin | mock-a
 geo.b@example.com      | Germany | Berlin | mock-b
 no.geo@example.com     |         |        | 
(3 rows)

$ grep -E 'geo: ' /tmp/cap.log | tail -4 | cut -c25-
INFO geo: mock-b answered
WARNING geo: mock-a failed (ProviderDown), trying next provider
WARNING geo: mock-b failed (ProviderDown), trying next provider
WARNING geo: all providers failed, storing without location
```

Tests (mocks for determinism, plus real-provider parsing and error handling through `httpx.MockTransport`):
```text
tests/test_enrichment.py::test_provider_a_answers_first PASSED
tests/test_enrichment.py::test_a_down_means_b_answers PASSED
tests/test_enrichment.py::test_all_down_still_stores_without_geo PASSED
tests/test_enrichment.py::test_chaos_switches_need_the_operator_token PASSED
tests/test_enrichment.py::test_real_provider_parsing PASSED
tests/test_enrichment.py::test_any_provider_error_falls_through_to_the_next[exc0] PASSED
tests/test_enrichment.py::test_any_provider_error_falls_through_to_the_next[exc1] PASSED
tests/test_enrichment.py::test_any_provider_error_falls_through_to_the_next[exc2] PASSED
```

### ☑ A failing confirmation email / webhook does not prevent the submission from being stored

```text
$ curl -s -X PUT http://localhost:8000/api/dev/chaos -H "Authorization: Bearer dev-operator-token" -H 'Content-Type: application/json' -d '{"email_fail":true}'
{"geo_a_down":false,"geo_b_down":false,"email_fail":true}

$ curl -s -w '  (HTTP %{http_code})' -X POST http://localhost:8000/submissions -H "Content-Type: application/json" -H "Origin: http://localhost:5500" -d '{"widget_id":"wgt_demo_signup","fields":{"email":"email.breaks@example.com"}}'
{"status":"received","id":"01c0e051-6a14-4a1c-9c1a-3e67e654cf82","replayed":false}  (HTTP 201)

$ psql -h localhost -p 5433 -U postgres widgets -tc "select 'stored:', data->>'email' from submissions where data->>'email'='email.breaks@example.com';"
 stored:  | email.breaks@example.com

$ sleep 17; grep -E 'worker: (job|ALERT)' /tmp/worker.log | grep -v done | tail -4 | cut -c25-
WARNING worker: job notify_owner #12 attempt 1/4 failed (EmailFailed: email provider unavailable (chaos switch email_fail is on)), retry in 2 s
WARNING worker: job notify_owner #12 attempt 2/4 failed (EmailFailed: email provider unavailable (chaos switch email_fail is on)), retry in 4 s
WARNING worker: job notify_owner #12 attempt 3/4 failed (EmailFailed: email provider unavailable (chaos switch email_fail is on)), retry in 8 s
ERROR worker: ALERT Job notify_owner #12 failed after 4 attempts: EmailFailed: email provider unavailable (chaos switch email_fail is on)

$ curl -s -H "Authorization: Bearer wk_demo_alpha_0000000000000000" http://localhost:8000/api/alerts | python3 -m json.tool
[
    {
        "id": 1,
        "kind": "job_failed",
        "message": "Job notify_owner #12 failed after 4 attempts: EmailFailed: email provider unavailable (chaos switch email_fail is on)",
        "ref": "job:12",
        "created_at": "2026-12-16T06:54:22.751874+00:00"
    }
]

$ curl -s -X PUT http://localhost:8000/api/dev/chaos -H "Authorization: Bearer dev-operator-token" -H 'Content-Type: application/json' -d '{"email_fail":false}'
{"geo_a_down":false,"geo_b_down":false,"email_fail":false}
```

The response came back `201` immediately; the worker then tried 4 times (backoff 2 s, 4 s, 8 s) and raised the alert. In the dashboard screenshot below the row shows "Email sent: not yet".

Tests:
```text
tests/test_jobs.py::test_job_sends_the_email_once PASSED
tests/test_jobs.py::test_failing_email_never_blocks_the_submission PASSED
tests/test_jobs.py::test_email_recovers_on_a_later_attempt PASSED
tests/test_jobs.py::test_backoff_grows PASSED
```

## Documentation

### ☑ README with architecture diagram, setup instructions and API documentation; required files present

- [README.md](README.md): what it does, ASCII architecture diagram, run + seed steps, full API tables, configuration, limitations
- [capstone.yaml](capstone.yaml) · [EVIDENCE.md](EVIDENCE.md) · [BUILDLOG.md](BUILDLOG.md) · [.env.example](.env.example) · [DESIGN.md](DESIGN.md) · [LICENSE](LICENSE)
- Interactive OpenAPI docs at `/docs` when running

Owner dashboard with the seeded data plus the runs above:

![dashboard](docs/dashboard.png)

## Full test run

```text
$ TEST_DATABASE_URL=postgresql://.../widgets_test pytest -v
tests/test_dashboard.py::test_stats_and_listing PASSED
tests/test_dashboard.py::test_tenant_b_sees_none_of_tenant_a_submissions PASSED
tests/test_dashboard.py::test_dashboard_page_and_auth PASSED
tests/test_delivery.py::test_loader_is_short_lived_and_points_at_a_versioned_bundle PASSED
tests/test_delivery.py::test_bundle_is_immutable_and_only_the_current_version_exists PASSED
tests/test_delivery.py::test_config_is_small_cached_public_and_revalidates PASSED
tests/test_delivery.py::test_config_changes_after_an_edit_and_hides_inactive_widgets PASSED
tests/test_delivery.py::test_head_requests_work_like_get_without_a_body PASSED
tests/test_enrichment.py::test_provider_a_answers_first PASSED
tests/test_enrichment.py::test_a_down_means_b_answers PASSED
tests/test_enrichment.py::test_all_down_still_stores_without_geo PASSED
tests/test_enrichment.py::test_chaos_switches_need_the_operator_token PASSED
tests/test_enrichment.py::test_private_ips_are_not_looked_up_without_a_dev_ip PASSED
tests/test_enrichment.py::test_real_provider_parsing PASSED
tests/test_enrichment.py::test_any_provider_error_falls_through_to_the_next[exc0] PASSED
tests/test_enrichment.py::test_any_provider_error_falls_through_to_the_next[exc1] PASSED
tests/test_enrichment.py::test_any_provider_error_falls_through_to_the_next[exc2] PASSED
tests/test_jobs.py::test_job_sends_the_email_once PASSED
tests/test_jobs.py::test_failing_email_never_blocks_the_submission PASSED
tests/test_jobs.py::test_email_recovers_on_a_later_attempt PASSED
tests/test_jobs.py::test_backoff_grows PASSED
tests/test_protection.py::test_burst_gets_429_and_legitimate_traffic_keeps_flowing PASSED
tests/test_protection.py::test_per_widget_limit_caps_a_distributed_flood PASSED
tests/test_protection.py::test_bucket_refills_over_time PASSED
tests/test_protection.py::test_honeypot_is_silently_dropped PASSED
tests/test_protection.py::test_link_stuffing_is_dropped PASSED
tests/test_protection.py::test_limiter_is_reset_between_tests PASSED
tests/test_submissions.py::test_preflight_is_answered_for_public_paths_only PASSED
tests/test_submissions.py::test_valid_cross_origin_submission_is_stored_for_the_right_tenant PASSED
tests/test_submissions.py::test_fields_are_cleaned PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": "wgt_x", "fields": -application/json-400-invalid_json] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[\xff\xfe not utf8-application/json-400-invalid_json] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[widget_id=wgt_x-application/x-www-form-urlencoded-415-unsupported_media_type] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[[1, 2, 3]-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[null-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": 5, "fields": ["a"], "admin": true}-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": "wgt_ok", "fields": {"a": {"nested": 1}}}-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_malformed_payloads_get_clean_4xx_json[{"widget_id": "../../etc/passwd", "fields": {}}-application/json-422-validation_error] PASSED
tests/test_submissions.py::test_oversized_payload_is_413 PASSED
tests/test_submissions.py::test_field_rules_from_the_widget_definition PASSED
tests/test_submissions.py::test_unknown_inactive_and_foreign_origin_widgets PASSED
tests/test_submissions.py::test_idempotency_key_stores_a_retried_submission_once PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload0] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload1] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload2] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload3] PASSED
tests/test_submissions.py::test_odd_inputs_never_cause_a_500[payload4] PASSED
tests/test_widgets.py::test_requests_without_a_valid_key_are_rejected PASSED
tests/test_widgets.py::test_crud_happy_path PASSED
tests/test_widgets.py::test_embed_snippet PASSED
tests/test_widgets.py::test_invalid_widget_bodies_get_422_with_details PASSED
tests/test_widgets.py::test_patch_rules PASSED
tests/test_widgets.py::test_tenant_b_cannot_see_or_touch_tenant_a_widgets PASSED
============================== 53 passed in 2.88s ==============================
```
