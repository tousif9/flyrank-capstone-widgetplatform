"""The notification side effect: background job, retries, alert, idempotency, and no effect on the response."""
from app import worker
from app.services import notifications
from tests.conftest import A, B, OPERATOR, rows


def test_job_sends_the_email_once(client, make_widget, submit, monkeypatch):
    sent = []
    monkeypatch.setattr(notifications, "send", lambda msg: sent.append(msg))
    r = submit(make_widget()["id"])
    assert worker.run_due() == 1
    assert len(sent) == 1 and sent[0]["To"] == "owner@alpha.test"
    assert rows("SELECT notified_at IS NOT NULL AS done FROM submissions WHERE id = %s", r.json()["id"])[0]["done"]
    # Run the same job again (as a retry would): nothing is sent twice.
    notifications.notify_owner({"submission_id": r.json()["id"]})
    assert len(sent) == 1


def test_failing_email_never_blocks_the_submission(client, make_widget, submit):
    client.put("/api/dev/chaos", json={"email_fail": True}, headers=OPERATOR)
    r = submit(make_widget()["id"])
    assert r.status_code == 201
    assert rows("SELECT count(*) AS n FROM submissions WHERE id = %s", r.json()["id"])[0]["n"] == 1
    worker.run_due()  # backoff is 0 in tests, so all attempts run now
    [job] = rows("SELECT status, attempts, last_error FROM jobs")
    assert job["status"] == "failed" and job["attempts"] == 4 and "EmailFailed" in job["last_error"]
    # The failure alert reaches the right owner, and only them.
    alerts = client.get("/api/alerts", headers=A).json()
    assert len(alerts) == 1 and alerts[0]["kind"] == "job_failed"
    assert client.get("/api/alerts", headers=B).json() == []


def test_email_recovers_on_a_later_attempt(client, make_widget, submit, monkeypatch):
    calls = []

    def flaky(msg):
        calls.append(msg)
        if len(calls) < 3:
            raise notifications.EmailFailed("SMTP timeout")

    monkeypatch.setattr(notifications, "send", flaky)
    submit(make_widget()["id"])
    worker.run_due()
    [job] = rows("SELECT status, attempts FROM jobs")
    assert job == {"status": "done", "attempts": 3}
    assert rows("SELECT count(*) AS n FROM alerts")[0]["n"] == 0


def test_backoff_grows():
    assert [worker.backoff(n) for n in (1, 2, 3)] == [0, 0, 0]  # tests use 0; the formula doubles:
    from app.config import get_settings
    s = get_settings()
    original, s.job_backoff_seconds = s.job_backoff_seconds, 2.0
    try:
        assert [worker.backoff(n) for n in (1, 2, 3)] == [2.0, 4.0, 8.0]
    finally:
        s.job_backoff_seconds = original
