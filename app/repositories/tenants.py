"""SQL for tenants. Keys are looked up by their hash; the raw key never reaches the database."""


def get_by_key_hash(conn, key_hash: str) -> dict | None:
    return conn.execute(
        "SELECT id, name, email, created_at FROM tenants WHERE api_key_hash = %s", (key_hash,)
    ).fetchone()


def upsert(conn, name: str, email: str, key_hash: str) -> dict:
    return conn.execute(
        """INSERT INTO tenants (name, email, api_key_hash) VALUES (%s, %s, %s)
           ON CONFLICT (api_key_hash) DO UPDATE SET name = EXCLUDED.name, email = EXCLUDED.email
           RETURNING id, name, email, created_at""",
        (name, email, key_hash),
    ).fetchone()


def get(conn, tenant_id) -> dict | None:
    return conn.execute("SELECT id, name, email FROM tenants WHERE id = %s", (tenant_id,)).fetchone()
