"""SQL for widgets. Every owner-facing query is scoped by tenant_id: isolation lives here, not in the UI."""
from psycopg.types.json import Jsonb

COLUMNS = ("id, tenant_id, type, title, description, fields, button_text, display, "
           "allowed_origins, is_active, created_at, updated_at")


def insert(conn, tenant_id, widget_id: str, w: dict) -> dict:
    return conn.execute(
        f"""INSERT INTO widgets (id, tenant_id, type, title, description, fields, button_text,
                                 display, allowed_origins, is_active)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {COLUMNS}""",
        (widget_id, tenant_id, w["type"], w["title"], w["description"], Jsonb(w["fields"]),
         w["button_text"], Jsonb(w["display"]), w["allowed_origins"], w["is_active"]),
    ).fetchone()


def list_for_tenant(conn, tenant_id, limit: int, offset: int) -> list[dict]:
    return conn.execute(
        f"SELECT {COLUMNS} FROM widgets WHERE tenant_id = %s ORDER BY created_at DESC, id LIMIT %s OFFSET %s",
        (tenant_id, limit, offset),
    ).fetchall()


def get_for_tenant(conn, tenant_id, widget_id: str) -> dict | None:
    return conn.execute(
        f"SELECT {COLUMNS} FROM widgets WHERE tenant_id = %s AND id = %s", (tenant_id, widget_id)
    ).fetchone()


UPDATABLE = {"title", "description", "fields", "button_text", "display", "allowed_origins", "is_active"}
JSON_COLUMNS = {"fields", "display"}


def update_for_tenant(conn, tenant_id, widget_id: str, changes: dict) -> dict | None:
    cols = [c for c in changes if c in UPDATABLE]  # column names come from this fixed set only
    sets = ", ".join(f"{c} = %s" for c in cols)
    values = [Jsonb(changes[c]) if c in JSON_COLUMNS else changes[c] for c in cols]
    return conn.execute(
        f"UPDATE widgets SET {sets}, updated_at = now() WHERE tenant_id = %s AND id = %s RETURNING {COLUMNS}",
        (*values, tenant_id, widget_id),
    ).fetchone()


def delete_for_tenant(conn, tenant_id, widget_id: str) -> bool:
    cur = conn.execute("DELETE FROM widgets WHERE tenant_id = %s AND id = %s", (tenant_id, widget_id))
    return cur.rowcount == 1


def get_active_public(conn, widget_id: str) -> dict | None:
    """The public path has no tenant: it may only ever see active widgets, by public id."""
    return conn.execute(
        f"SELECT {COLUMNS} FROM widgets WHERE id = %s AND is_active", (widget_id,)
    ).fetchone()


def upsert_fixed(conn, tenant_id, widget_id: str, w: dict) -> None:
    """Seed helper: create or reset a widget with a known id."""
    conn.execute(
        """INSERT INTO widgets (id, tenant_id, type, title, description, fields, button_text, display,
                               allowed_origins, is_active)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, true)
           ON CONFLICT (id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id, type = EXCLUDED.type,
               title = EXCLUDED.title, description = EXCLUDED.description, fields = EXCLUDED.fields,
               button_text = EXCLUDED.button_text, display = EXCLUDED.display,
               allowed_origins = EXCLUDED.allowed_origins, is_active = true, updated_at = now()""",
        (widget_id, tenant_id, w["type"], w["title"], w["description"], Jsonb(w["fields"]),
         w["button_text"], Jsonb(w["display"]), w["allowed_origins"]),
    )
