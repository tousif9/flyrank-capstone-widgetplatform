# Embeddable Widget & Lead-Capture Platform

[![CI](https://github.com/tousif9/flyrank-capstone-widgetplatform/actions/workflows/ci.yml/badge.svg)](https://github.com/tousif9/flyrank-capstone-widgetplatform/actions/workflows/ci.yml)

FlyRank Backend Track capstone. A customer creates a widget (signup form, contact form or call-to-action) through an authenticated API, pastes **one `<script>` tag** into any website, and every submission comes back through a hardened public API: CORS-aware, size-limited, validated, rate-limited, spam-filtered, enriched with location through a provider fallback chain, stored per tenant, and shown in a dashboard. A background worker emails the owner about each lead, and if email breaks, nothing else does.

Python 3.12 · FastAPI · PostgreSQL 16 · Docker Compose · vanilla JS widget (Shadow DOM) · pytest · GitHub Actions. $0, no keys needed.

![The demo customer site on localhost:5500: an inline signup widget and a popover contact widget showing server-side validation errors](docs/customer-site.png)

| Doc | What's in it |
| --- | --- |
| [DESIGN.md](DESIGN.md) | The one-page design: data model, embed flow, request paths, non-goals |
| [EVIDENCE.md](EVIDENCE.md) | One pasted proof per requirement (curl transcripts, test names, CI run) |
| [BUILDLOG.md](BUILDLOG.md) | How AI was used, where it was wrong, what changed |
| [capstone.yaml](capstone.yaml) | Run / seed / test commands and the endpoints to probe |

## Run it

Needs Docker Desktop (or Docker Engine with Compose v2). Nothing else: no accounts, no API keys.

```bash
git clone https://github.com/tousif9/flyrank-capstone-widgetplatform
cd flyrank-capstone-widgetplatform

docker compose up --build -d --wait               # 1. run: Postgres, API, worker, Mailpit, customer site
docker compose exec -T api python -m app.seed      # 2. seed: 2 tenants, 3 widgets, two weeks of demo leads
```

Then open:

| URL | What |
| --- | --- |
| http://localhost:5500 | **The customer site**, a different origin with two embedded widgets. Submit the forms. |
| http://localhost:8000/dashboard | **Owner dashboard**. Paste the key `wk_demo_alpha_0000000000000000`. |
| http://localhost:8000/docs | Interactive API docs (OpenAPI) |
| http://localhost:8025 | **Mailpit**: the notification emails the worker sends |

Prove it works:

```bash
docker compose exec -T api python scripts/probes.py   # the 6 acceptance probes from the brief, PASS/FAIL
docker compose exec -T api pytest -q                   # 53 tests against a separate widgets_test database
docker compose down -v                                 # stop and delete the data
```

Demo credentials (local only, created by the seed):

| Who | Key | Widgets |
| --- | --- | --- |
| Tenant **Alpha Coffee Roasters** | `wk_demo_alpha_0000000000000000` | `wgt_demo_signup` (inline), `wgt_demo_contact` (popover) |
| Tenant **Beta Ltd** (to test isolation) | `wk_demo_beta_00000000000000000` | `wgt_beta_waitlist` |
| Operator (chaos switches) | `dev-operator-token` | n/a |

## Architecture

```text
 WIDGET OWNER (tenant)                CUSTOMER WEBSITE (any origin)              WEBSITE VISITOR
 Authorization: Bearer wk_...         <script src=".../widget.js?id=wgt_x">      fills the form
        |                                     |                                        |
        v                                     v                                        v
 +---------------------+   +------------------------------------------+   +-------------------------------+
 | /api/widgets  CRUD  |   | GET /widget.js            max-age=300    |   | OPTIONS /submissions  (CORS)  |
 | /api/.../embed      |   | GET /static/widget.<hash>.js  1 year,    |   | POST    /submissions          |
 | /api/submissions    |   |                           immutable      |   |  16 KB limit ......... 413    |
 | /api/stats          |   | GET /widgets/{id}/config  max-age=60+ETag|   |  JSON + schema ... 400/415/422|
 | /api/alerts         |   |      CORS: *  (public, read-only)        |   |  rate limit IP+widget  429    |
 | no CORS headers     |   +------------------------------------------+   |  widget active? ...... 404    |
 +---------------------+                     ^                            |  origin allowed? ..... 403    |
        |   every query: WHERE tenant_id      |                            |  rate limit widget ... 429    |
        |                                     |                            |  honeypot / links -> dropped  |
        |                                     |                            |  fields vs widget .... 422    |
        |                                     |                            |  Idempotency-Key replay 200   |
        |                                     |                            |  geo: A -> B -> none          |
        |                                     |                            |  ONE TRANSACTION:             |
        |                                     |                            |   insert submission           |
        |                                     |                            |   + enqueue notify job  201   |
        |                                     |                            +---------------+---------------+
        v                                     |                                            v
 +--------------------------------------------------------------------------------------------------------+
 | PostgreSQL: tenants · widgets · submissions · spam_events · jobs · alerts · chaos_flags (SQL migrations) |
 +--------------------------------------------------------------------------------------------------------+
                                              ^
                                              | SELECT ... FOR UPDATE SKIP LOCKED
                                   +----------+-----------+        SMTP        +-----------+
                                   | WORKER (own process) |------------------>| Mailpit   |
                                   | retries 2s,4s,8s     |                    +-----------+
                                   | 4th failure -> alert |
                                   +----------------------+
```

Code is layered: `app/api/*` (HTTP: parse, status codes) → `app/services/*` (rules: validation, limits, spam, geo chain, jobs) → `app/repositories/*` (all SQL). Nothing in `services` knows about HTTP; nothing outside `repositories` writes SQL.

## The three request paths

### 1. Owner API (authenticated, tenant-isolated)

Every route needs `Authorization: Bearer <tenant API key>`. Keys look like `wk_live_...`; only their SHA-256 hash is stored. A widget that belongs to another tenant answers **404**, the same as one that doesn't exist, so ids never leak across tenants.

| Method | Path | Body / query | Success |
| --- | --- | --- | --- |
| `POST` | `/api/widgets` | `{type, title, description?, fields?, button_text?, display?, allowed_origins?, is_active?}` | `201` widget + `embed_snippet` |
| `GET` | `/api/widgets` | `?limit=50&offset=0` | `200` list |
| `GET` | `/api/widgets/{id}` | | `200` |
| `PATCH` | `/api/widgets/{id}` | any subset of the create fields except `type` | `200` |
| `DELETE` | `/api/widgets/{id}` | | `204` |
| `GET` | `/api/widgets/{id}/embed` | | `200 {widget_id, snippet, script_url}` |
| `GET` | `/api/submissions` | `?widget_id=&limit=50&before=<cursor>` | `200 {items, next_before}` |
| `GET` | `/api/stats` | `?days=14&widget_id=` | `200` totals, by day, by widget, by country, spam, geo coverage, recent alerts |
| `GET` | `/api/alerts` | | `200` failed side effects for this tenant |

Widget `type` is `signup`, `contact` or `cta`; leaving out `fields` gives sensible defaults for the type. A field is `{name, label, type: text|email|textarea|tel, required, max_length, placeholder}`. `display` is `{mode: inline|popover, theme_color: "#rrggbb", success_message}`. `allowed_origins` (e.g. `["https://shop.example"]`) locks a widget to those sites; empty means any site.

```bash
curl -X POST http://localhost:8000/api/widgets \
  -H "Authorization: Bearer wk_demo_alpha_0000000000000000" -H "Content-Type: application/json" \
  -d '{"type":"signup","title":"Launch list","button_text":"Notify me"}'
# -> 201 {"id":"wgt_c355aisxnasj", ..., "embed_snippet":"<script src=\"http://localhost:8000/widget.js?id=wgt_c355aisxnasj\" async></script>"}
```

### 2. Delivery (public, cached)

| Path | Cache-Control | Why |
| --- | --- | --- |
| `GET /widget.js?id=…` (435 B loader) | `public, max-age=300` | The only file that points at the current bundle, so it must refresh within 5 minutes of a release |
| `GET /static/widget.<sha256-12>.js` (6.2 KB, minified) | `public, max-age=31536000, immutable` | The URL contains a hash of the content: a new release is a new URL, so it can be cached forever |
| `GET /widgets/{id}/config` (~0.5 KB JSON) | `public, max-age=60` + `ETag` → `304` | Owner edits show within a minute; repeat loads cost no body |

Several widgets on one page download the bundle once. The widget renders inside a Shadow DOM (the host page's CSS can't break it) and sets text only with `textContent` (a widget title can't inject HTML into a customer's site).

### 3. Public submission API (CORS, hardened)

`POST /submissions` with `Content-Type: application/json`, an optional `Idempotency-Key` header (the widget sends one per submit and reuses it on retry), and:

```json
{ "widget_id": "wgt_demo_signup", "fields": { "email": "nur.aisyah@example.com", "name": "Nur Aisyah" }, "website": "" }
```

| Result | Status | Body |
| --- | --- | --- |
| Stored | `201` | `{"status":"received","id":"…","replayed":false}` |
| Same `Idempotency-Key` again | `200` | same id, `"replayed": true` (nothing new stored, no second email) |
| Honeypot filled / link-stuffed | `201` | looks like success on purpose; nothing stored, counted in `spam_events` |
| Not JSON / broken JSON | `415` / `400` | `{"error":{"code","message"}}` |
| Wrong shape, unknown or invalid fields | `422` | `{"error":{"code":"validation_error","message","details":[{field,message}]}}` |
| Body over 16 KB | `413` | `payload_too_large` |
| Unknown or inactive widget | `404` | |
| Origin not in `allowed_origins` | `403` | `origin_not_allowed` |
| Too many requests | `429` + `Retry-After` | `rate_limited` |

Every error has the same JSON shape, and no input (however strange) produces a 500. `OPTIONS` preflights on public paths get `204` with `Access-Control-Allow-Origin: *`, `Allow-Methods: GET, POST, OPTIONS`, `Allow-Headers: Content-Type, Idempotency-Key` and `Max-Age: 600`. The owner API sends **no** CORS headers, so a script on another site can't call it.

## How each production concern is handled

| Concern | Implementation | Where |
| --- | --- | --- |
| **Rate limiting** | Token buckets: 5 burst / 30 per min per IP+widget, and 60 burst / 300 per min per widget (catches floods from many IPs). A blocked visitor waits ~2 s; other visitors and widgets are unaffected. | `services/ratelimit.py` |
| **Spam** | Honeypot field `website` (hidden off-screen, `tabindex=-1`, `aria-hidden`) + a heuristic: more than 2 links across the fields. Bots get a normal-looking `201`. | `services/spam.py` |
| **Validation** | Pydantic for the envelope (`extra="forbid"`), then the widget's own field rules: unknown fields, required, email/tel formats, max lengths, control characters stripped. | `schemas.py`, `services/field_validation.py` |
| **Geo enrichment** | Ordered chain from `GEO_PROVIDERS`: `ip-api,ipapi` (real, free, no key) or `mock-a,mock-b` (deterministic, the default). 1.5 s timeout each, any error tries the next, all failing stores the row without geo. The raw IP is never stored. | `services/geo.py` |
| **Safe side effect** | The submission and its `notify_owner` job are written in **one transaction** (outbox pattern). A separate worker sends the email: 4 attempts with backoff 2 s, 4 s, 8 s, then an `ERROR ALERT` log line plus an `alerts` row the owner sees. The HTTP response never waits for email. | `worker.py`, `services/notifications.py` |
| **Idempotency** | `Idempotency-Key` + a unique index `(widget_id, idempotency_key)` (a race between two retries is resolved by the database); `jobs.unique_key` stops double-queueing; `submissions.notified_at` stops double-sending when a job is retried. | `services/submissions.py`, `repositories/jobs.py` |
| **Tenant isolation** | `tenant_id` on every customer row and in every owner query; other tenants' ids answer 404. | `repositories/*` |
| **Secrets** | Env only (`.env` is git-ignored; `.env.example` has placeholders). API keys hashed with SHA-256; keys, Authorization headers and lead details are never logged (the console email backend logs only recipient and subject). | `config.py`, `security.py` |
| **Persistence** | SQL migrations in `migrations/`, applied once each under a Postgres advisory lock (the API and worker can start together). Indexes lead with `tenant_id` / `widget_id` + `created_at`. | `migrate.py` |

## Chaos switches (for the probes)

Dev-only, enabled by `CHAOS_ENABLED=true` (the compose default), guarded by the operator token, stored in Postgres so the API and worker share them:

```bash
curl -X PUT http://localhost:8000/api/dev/chaos -H "Authorization: Bearer dev-operator-token" \
  -H "Content-Type: application/json" -d '{"geo_a_down": true, "geo_b_down": false, "email_fail": false}'
```

`geo_a_down` / `geo_b_down` force the first / second provider in the chain to fail; `email_fail` makes every email send throw. With `CHAOS_ENABLED=false` the route answers 404 and the switches are ignored.

## Configuration

All settings are environment variables; [.env.example](.env.example) lists every one with a safe placeholder. The ones you're most likely to change:

| Variable | Default (compose) | Meaning |
| --- | --- | --- |
| `GEO_PROVIDERS` | `mock-a,mock-b` | Provider chain, in order. `ip-api,ipapi` uses the real free APIs. |
| `GEO_DEV_IP` | `8.8.8.8` | Local requests come from private IPs with no location; this public IP is looked up instead. |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Goes into embed snippets and the config's `submit_url`. |
| `TRUST_PROXY` | `false` | Use `X-Forwarded-For` for the client IP only behind your own proxy (otherwise anyone could pick their IP and dodge rate limits). |
| `RATE_*` | see above | Bucket sizes and refill rates. |
| `EMAIL_BACKEND` | `smtp` (Mailpit) | `console` logs instead of sending. |
| `JOB_BACKOFF_SECONDS` | `2` | First retry delay; doubles each attempt. |

### Running without Docker

Needs Python 3.12+ and a Postgres 16 you can reach.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # then set DATABASE_URL
python -m app.seed
uvicorn app.main:app --port 8000                         # terminal 1
python -m app.worker                                     # terminal 2
python -m http.server 5500 --directory customer-site     # terminal 3
TEST_DATABASE_URL=postgresql://.../widgets_test pytest   # tests refuse any database not named *_test
```

## Tests and CI

53 tests in `tests/` run against a real Postgres database that is wiped before each test. They cover auth and tenant isolation, CRUD and validation, cache headers and 304s, CORS preflight, malformed, oversized and odd payloads (none may produce a 500), rate limits with a fake clock, both spam controls, the geo chain with mocks and with provider errors, real provider response parsing via `httpx.MockTransport`, job retries, backoff, alerts and idempotent sending, and the dashboard maths.

[GitHub Actions](.github/workflows/ci.yml) runs two jobs on every push: the suite against a Postgres service, and the full `docker compose up` → seed → `scripts/probes.py` → in-container tests on a clean runner. That second job is the "a stranger can run it" check.

## Shared capstone requirements

| # | Requirement | How it is met |
| --- | --- | --- |
| 1 | Layered architecture | `api` → `services` → `repositories`; HTTP, rules and SQL never mix |
| 2 | Validation at the boundary | Size, content type, JSON, schema and per-widget field rules before any business logic; clean 4xx JSON, never 500 |
| 3 | ≥1 background job | `notify_owner` on a Postgres queue, separate worker process, retries with backoff, failure alert |
| 4 | Real persistence | SQL migrations, indexes for every list/aggregate query, `tenant_id` on every row and query |
| 5 | Idempotency | Submission `Idempotency-Key` + unique index; job `unique_key`; `notified_at` guard on sending |
| 6 | Secrets clean | Env only, `.env` ignored, keys hashed, nothing secret or personal logged |
| 7 | Cost tracked if AI is used | The product makes no AI calls, so there is no AI cost to track |

## Limitations (honest)

- **Rate-limit buckets live in one API process.** Restarting resets them, and two API replicas would each allow the full rate. With more than one instance they belong in Redis.
- **Client IP is the TCP peer.** Behind a real proxy, set `TRUST_PROXY=true`; without one, every Docker-host request shares the gateway IP, so local testing sees one "visitor".
- **The honeypot and link heuristic stop simple bots only.** A targeted bot that reads the form will skip the hidden field. The next step would be a proof-of-work or CAPTCHA challenge (a stretch goal not built here).
- **Real geo providers are rate-limited** (ip-api ~45/min, ipapi.co ~1,000/day) and there is no geo cache yet, so heavy real traffic would exhaust them; a short IP→location cache is the obvious addition.
- **The config cache is 60 s,** so an owner's edit can take up to a minute to appear on live sites (by design, trading freshness for load).
- **Emails that fail all 4 attempts are not resent automatically.** They are alerted and listed in `/api/alerts`; there is no "retry failed jobs" endpoint yet.
- **Single region, no real CDN, no hosting:** as the brief allows, "CDN behaviour" is expressed through cache headers and tested locally.

## Project layout

```text
app/
  api/            HTTP routes: widgets, delivery, public (submissions), dashboard, dev (chaos)
  services/       rules: submissions pipeline, rate limits, spam, field validation, geo chain, delivery, email
  repositories/   all SQL: tenants, widgets, submissions, jobs, stats, chaos
  static/         widget.js (bundle source) and dashboard.html
  main.py  worker.py  migrate.py  seed.py  config.py  db.py  security.py  errors.py  schemas.py  middleware.py
migrations/       001_init.sql
customer-site/    the second-origin demo page
scripts/probes.py the six acceptance probes
tests/            pytest suite
docker/initdb.sql creates widgets_test on first boot
```

## License

MIT, see [LICENSE](LICENSE).
