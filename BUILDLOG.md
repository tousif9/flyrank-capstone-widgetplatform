# Build log: AI usage

The brief asks for an honest record of where AI helped, where it was wrong, and what changed. This is that record.

## How AI was used

I built this capstone with an AI assistant (Claude) as a pair programmer. Working from the brief, it wrote the first version of most of the code, the tests, the probe script, the CI workflow and the docs. It also ran everything against a real Postgres 16 and a headless Chrome browser in its workspace. Every claim in [EVIDENCE.md](EVIDENCE.md) comes from a real run: local transcripts, and a GitHub Actions run that boots the system with `docker compose` on a clean machine.

Because the AI wrote so much of the code, the checks below are what I rely on rather than trust:

- **Tests that can fail.** The suite was checked by deliberately breaking three protections (the tenant filter in the widget query, the honeypot check, the rate limit) and confirming the tests went red: 5 failures. Then the code was restored and the suite went green again (see "Mutation check" below).
- **The probes.** `scripts/probes.py` encodes the brief's six acceptance probes and runs in CI after `docker compose up`.
- **Reading the code path by path.** The layer split (api → services → repositories) keeps each piece small enough to explain.

The product itself makes **no AI calls**, so there is no per-call AI cost to track (shared requirement 7).

## Where the AI was wrong, and what changed

| # | What happened | How it was caught | What changed |
| --- | --- | --- | --- |
| 1 | **Dashboard numbers didn't add up.** Per-day counts used whole UTC calendar days, while per-country and per-widget counts used a rolling `now() - 14 days`. With the same `days=14`, countries summed to 68 and days to 66. | Comparing the totals from `/api/stats` by hand | One shared window expression (`SINCE`: midnight UTC, `days - 1` days ago) used by every stat. The totals now agree for 1, 7, 14 and 30 days, and a test checks it. |
| 2 | **The first fix for #1 was itself broken.** It spliced `" + SINCE + "` into triple-quoted SQL strings, where it stays literal text instead of joining the strings. | Reading the diff before running it | Turned those queries into f-strings with `{SINCE}`. |
| 3 | **CI failed on a check that used `curl -I`.** FastAPI's GET routes answer `HEAD` with `405`, and CDNs, link checkers and uptime monitors use HEAD. | The first GitHub Actions run (everything else passed) | `/widget.js`, the bundle, `/widgets/{id}/config` and `/health` accept `HEAD`, with a test. |
| 4 | **Probe 5 hit more than its own job.** The `email_fail` switch is global, so jobs queued moments earlier by Probes 3–4 also failed (4 alerts instead of 1). The behaviour is realistic, but the evidence was confusing. | Counting alerts after a probe run | The probe now waits until the earlier submissions show `notified_at` before flipping the switch. One alert per run. |
| 5 | **Timestamps came back in the server's local time zone** (`+08:00`), not UTC. | Reading API output | The connection pool sets `timezone=UTC` for every session. |
| 6 | **Validation errors for query parameters said "The request body is invalid."** | Testing `?days=0` | The message is now "The request is invalid." |
| 7 | **The spam module had a needless docstring-formatting trick** (`__doc__ % HONEYPOT_FIELD`) and an unused import. | Reading the file | Replaced with a plain comment. |
| 8 | **Duplicated log prefix** "geo: geo: mock-a answered" (the logger name already says `geo`). | Reading logs | Removed the prefix from the messages. |
| 9 | **An evidence transcript first showed a 429 instead of the spam result.** The link-spam example reused the widget whose bucket the flood test had just emptied, and an earlier attempt stored a genuine row with a spam-looking address. | Reading the transcript before pasting it | Recaptured with fresh bot addresses after the bucket refilled. The 429 was the rate limiter working, not a spam bug. |
| 10 | **The dev environment could not pull Docker images** (Docker Hub was blocked there), so `docker compose up` could not be tested locally. | `docker pull` failed | Everything was tested against a local Postgres 16, and the Compose path is proven by the CI job instead: build, `--wait` until healthy, seed, probes, tests. |

## Decisions worth explaining

- **Geo enrichment runs inside the request, but email does not.** The brief's flow enriches before storing, so lookups have short timeouts (1.5 s each) and can only make a row poorer, never fail it. Email is a side effect, so it goes through the outbox: the job row is written in the same transaction as the submission, and the worker sends it later.
- **Postgres as the job queue** (`FOR UPDATE SKIP LOCKED`) instead of Redis/Celery: one less service, and the job is created atomically with the data it is about.
- **Mock geo providers are the default.** The brief asks for deterministic fallback proofs. Setting `GEO_PROVIDERS=ip-api,ipapi` switches to the real free APIs, and the parsers for both are unit-tested against recorded response shapes.
- **Honeypot hits return `201`.** A distinct error would teach the bot which field to skip.
- **Another tenant's widget answers `404`, not `403`.** A 403 would confirm that the id exists.

## Mutation check

Three protections were removed on purpose and the suite was run:

```text
FAILED tests/test_dashboard.py::test_stats_and_listing - assert (5 == 4)
FAILED tests/test_dashboard.py::test_tenant_b_sees_none_of_tenant_a_submissions
FAILED tests/test_protection.py::test_burst_gets_429_and_legitimate_traffic_keeps_flowing
FAILED tests/test_protection.py::test_honeypot_is_silently_dropped - assert 1...
FAILED tests/test_widgets.py::test_tenant_b_cannot_see_or_touch_tenant_a_widgets
5 failed, 47 passed
```

With the code restored: `52 passed` (53 after the HEAD test was added).
