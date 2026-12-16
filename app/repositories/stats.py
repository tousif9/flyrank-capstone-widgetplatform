"""Dashboard SQL: aggregation queries, every one filtered by tenant_id first (it leads every index).

Every stat uses the same window: whole UTC days, today included, so the numbers always add up.
"""

# Start of the window: midnight UTC, (days - 1) days before today.
SINCE = "(((now() AT TIME ZONE 'UTC')::date - (%(days)s - 1))::timestamp AT TIME ZONE 'UTC')"

SUB_COLUMNS = ("id, widget_id, data, origin, country, country_code, city, geo_provider, "
               "notified_at, created_at")


def list_submissions(conn, tenant_id, *, widget_id: str | None, limit: int, before) -> list[dict]:
    return conn.execute(
        f"""SELECT {SUB_COLUMNS} FROM submissions
            WHERE tenant_id = %(t)s
              AND (%(w)s::text IS NULL OR widget_id = %(w)s)
              AND (%(b)s::timestamptz IS NULL OR created_at < %(b)s)
            ORDER BY created_at DESC LIMIT %(n)s""",
        {"t": tenant_id, "w": widget_id, "b": before, "n": limit},
    ).fetchall()


def by_day(conn, tenant_id, *, days: int, widget_id: str | None) -> list[dict]:
    # generate_series fills the days with no submissions, so the chart has no gaps.
    return conn.execute(
        """SELECT d::date AS date, count(s.id) AS count
           FROM generate_series((now() AT TIME ZONE 'UTC')::date - (%(days)s - 1), (now() AT TIME ZONE 'UTC')::date,
                                interval '1 day') AS d
           LEFT JOIN submissions s
             ON s.tenant_id = %(t)s AND (%(w)s::text IS NULL OR s.widget_id = %(w)s)
            AND (s.created_at AT TIME ZONE 'UTC')::date = d::date
           GROUP BY d ORDER BY d""",
        {"t": tenant_id, "w": widget_id, "days": days},
    ).fetchall()


def by_widget(conn, tenant_id, *, days: int) -> list[dict]:
    return conn.execute(
        f"""SELECT w.id AS widget_id, w.title, w.type, w.is_active,
                  count(s.id) AS count, max(s.created_at) AS last_submission_at
           FROM widgets w
           LEFT JOIN submissions s ON s.widget_id = w.id AND s.created_at >= {SINCE}
           WHERE w.tenant_id = %(t)s
           GROUP BY w.id ORDER BY count DESC, w.created_at""",
        {"t": tenant_id, "days": days},
    ).fetchall()


def by_country(conn, tenant_id, *, days: int, widget_id: str | None) -> list[dict]:
    return conn.execute(
        f"""SELECT coalesce(country, 'Unknown') AS country, country_code, count(*) AS count
           FROM submissions
           WHERE tenant_id = %(t)s AND created_at >= {SINCE}
             AND (%(w)s::text IS NULL OR widget_id = %(w)s)
           GROUP BY 1, 2 ORDER BY count DESC, 1""",
        {"t": tenant_id, "w": widget_id, "days": days},
    ).fetchall()


def spam_by_reason(conn, tenant_id, *, days: int, widget_id: str | None) -> list[dict]:
    return conn.execute(
        f"""SELECT reason, count(*) AS count FROM spam_events
           WHERE tenant_id = %(t)s AND created_at >= {SINCE}
             AND (%(w)s::text IS NULL OR widget_id = %(w)s)
           GROUP BY reason ORDER BY count DESC""",
        {"t": tenant_id, "w": widget_id, "days": days},
    ).fetchall()


def list_alerts(conn, tenant_id, limit: int = 50) -> list[dict]:
    return conn.execute(
        "SELECT id, kind, message, ref, created_at FROM alerts WHERE tenant_id = %s ORDER BY created_at DESC LIMIT %s",
        (tenant_id, limit),
    ).fetchall()
