# Design: Embeddable Widget & Lead-Capture Platform

**Problem.** A customer wants a signup or contact form on a website they control, without building a backend. They paste one `<script>` tag; the form appears; every submission lands in their dashboard. The hard part is not the form, it is that the submission endpoint is public: any browser, any origin, any bot can call it. The backend must stay correct and up whatever the internet sends.

## Three actors, three request paths

| Actor | Path | Auth | Properties |
| --- | --- | --- | --- |
| Widget owner (tenant) | `/api/*` widget CRUD, embed snippet, dashboard | `Authorization: Bearer <tenant API key>` | Tenant-isolated in every SQL query |
| Customer website | `GET /widget.js?id=…` → `GET /static/widget.<hash>.js` → `GET /widgets/{id}/config` | Public | Cached, small, CORS `*` |
| Website visitor | `OPTIONS` + `POST /submissions` | Public | CORS, size limit, validation, rate limit, spam check, geo enrichment, background email |

## Data model (PostgreSQL, SQL migrations in `migrations/`)

- **tenants** `id uuid PK, name, email, api_key_hash UNIQUE, created_at`. Keys are shown once and stored only as SHA-256 hashes.
- **widgets** `id text PK ('wgt_…' public id), tenant_id FK, type ('signup'|'contact'|'cta'), title, description, fields jsonb, button_text, display jsonb, allowed_origins text[], is_active, created_at, updated_at`. Index `(tenant_id, created_at)`.
- **submissions** `id uuid PK, widget_id FK, tenant_id FK, data jsonb, origin, idempotency_key, country, country_code, city, geo_provider, notified_at, created_at`. Unique `(widget_id, idempotency_key)`; indexes `(tenant_id, created_at)`, `(widget_id, created_at)`. `tenant_id` is copied from the widget so dashboard queries never need a join to stay isolated. The raw IP is used for enrichment and rate limiting, then dropped, never stored.
- **spam_events** `widget_id, tenant_id, reason, created_at`: blocked bots are counted, not stored.
- **jobs** `kind, payload jsonb, status ('queued'|'running'|'done'|'failed'), attempts, max_attempts, run_at, last_error, unique_key UNIQUE`. Index `(status, run_at)`. A Postgres-backed queue: `SELECT … FOR UPDATE SKIP LOCKED`.
- **alerts** `kind, message, ref, created_at`: written when a job fails for good.
- **chaos_flags** `name PK, enabled`: dev-only switches (`geo_a_down`, `geo_b_down`, `email_fail`) shared by the API and the worker.

## The embed flow

1. Owner: `POST /api/widgets` → `GET /api/widgets/{id}/embed` returns `<script src="{BASE}/widget.js?id=wgt_…" async></script>`.
2. Browser loads `/widget.js` (a 1 KB loader, `max-age=300`). It loads the bundle `/static/widget.<content-hash>.js` (`max-age=31536000, immutable`; a new release has a new hash, so a new URL).
3. The bundle fetches `/widgets/{id}/config` (`max-age=60` + ETag) and renders the form in a Shadow DOM next to the script tag, with a hidden honeypot input.
4. Submit: `POST /submissions` with JSON `{widget_id, fields, website}` and an `Idempotency-Key` header (one UUID per submit, reused on retry). The JSON content type triggers a CORS preflight, which the API answers.

## Submission pipeline (order matters: cheap checks first)

`size ≤ 16 KB (413)` → `JSON + schema (400/415/422)` → `widget exists & active (404)` → `origin allowed (403)` → `rate limit per IP+widget and per widget (429 + Retry-After)` → `spam: honeypot / link heuristic → counted, silently "accepted"` → `fields valid for this widget (422)` → `idempotency replay? (200, nothing new)` → `geo: provider A → provider B → none` → **one transaction:** `insert submission + enqueue notify job` → `201`. The worker sends the email later: 4 attempts with backoff, then an alert. Email failure never touches the response.

## Layers

`app/api/*` (HTTP: parse, status codes) → `app/services/*` (rules: validation, rate limits, spam, geo chain, jobs) → `app/repositories/*` (all SQL, every query takes `tenant_id`). `app/worker.py` runs the job loop in its own process.

## Non-goals

- **No form builder UI or visual theming.** Widgets are created through the API; the rendered widget is deliberately plain. The grade lives in the backend.
- No real CDN, domain or hosting: "CDN behaviour" is the cache headers. No multi-instance rate limiting (buckets live in one API process; Redis would be the next step).
