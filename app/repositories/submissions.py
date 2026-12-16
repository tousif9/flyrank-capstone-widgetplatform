"""SQL for submissions and spam events."""
from psycopg.types.json import Jsonb


def find_by_idempotency_key(conn, widget_id: str, key: str) -> dict | None:
    return conn.execute(
        "SELECT id, created_at FROM submissions WHERE widget_id = %s AND idempotency_key = %s",
        (widget_id, key),
    ).fetchone()


def insert(conn, *, widget: dict, data: dict, origin, idempotency_key, geo) -> dict:
    return conn.execute(
        """INSERT INTO submissions (widget_id, tenant_id, data, origin, idempotency_key,
                                    country, country_code, city, geo_provider)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
        (widget["id"], widget["tenant_id"], Jsonb(data), origin, idempotency_key,
         geo.country if geo else None, geo.country_code if geo else None,
         geo.city if geo else None, geo.provider if geo else None),
    ).fetchone()


def record_spam(conn, widget: dict, reason: str) -> None:
    conn.execute(
        "INSERT INTO spam_events (widget_id, tenant_id, reason) VALUES (%s, %s, %s)",
        (widget["id"], widget["tenant_id"], reason),
    )


def get_for_notification(conn, submission_id) -> dict | None:
    return conn.execute(
        """SELECT s.id, s.data, s.notified_at, s.created_at, s.country, s.city,
                  w.id AS widget_id, w.title AS widget_title, t.id AS tenant_id, t.email AS owner_email
           FROM submissions s JOIN widgets w ON w.id = s.widget_id JOIN tenants t ON t.id = s.tenant_id
           WHERE s.id = %s""",
        (submission_id,),
    ).fetchone()


def mark_notified(conn, submission_id) -> None:
    conn.execute("UPDATE submissions SET notified_at = now() WHERE id = %s AND notified_at IS NULL", (submission_id,))


def insert_seed(conn, *, widget_id: str, tenant_id, data: dict, key: str, place, created_at) -> None:
    """Seed helper: a historical submission, already notified (so the worker sends nothing for it)."""
    conn.execute(
        """INSERT INTO submissions (widget_id, tenant_id, data, origin, idempotency_key, country,
                                    country_code, city, geo_provider, notified_at, created_at)
           VALUES (%s, %s, %s, 'http://localhost:5500', %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (widget_id, idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING""",
        (widget_id, tenant_id, Jsonb(data), key, place[0] if place else None, place[1] if place else None,
         place[2] if place else None, "seed" if place else None, created_at, created_at),
    )
