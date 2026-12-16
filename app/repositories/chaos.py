"""Dev-only failure switches, stored in Postgres so the API and the worker see the same state."""

FLAGS = ("geo_a_down", "geo_b_down", "email_fail")


def get_flags(conn) -> dict[str, bool]:
    rows = conn.execute("SELECT name, enabled FROM chaos_flags").fetchall()
    flags = {name: False for name in FLAGS}
    flags.update({r["name"]: r["enabled"] for r in rows if r["name"] in flags})
    return flags


def set_flags(conn, changes: dict[str, bool]) -> dict[str, bool]:
    for name, enabled in changes.items():
        conn.execute(
            "INSERT INTO chaos_flags (name, enabled) VALUES (%s, %s) "
            "ON CONFLICT (name) DO UPDATE SET enabled = EXCLUDED.enabled",
            (name, enabled),
        )
    return get_flags(conn)
