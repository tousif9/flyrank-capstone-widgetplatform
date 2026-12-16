"""Owner dashboard: submissions and stats, always for the calling tenant only."""
from datetime import datetime

from app.db import get_pool
from app.errors import AppError
from app.repositories import stats as repo
from app.repositories import widgets as widgets_repo


def _own_widget(conn, tenant: dict, widget_id: str | None) -> None:
    if widget_id and widgets_repo.get_for_tenant(conn, tenant["id"], widget_id) is None:
        raise AppError(404, "not_found", f"Widget {widget_id} not found.")


def submissions(tenant: dict, *, widget_id: str | None, limit: int, before: datetime | None) -> dict:
    with get_pool().connection() as conn:
        _own_widget(conn, tenant, widget_id)
        rows = repo.list_submissions(conn, tenant["id"], widget_id=widget_id, limit=limit, before=before)
    for r in rows:
        r["id"] = str(r["id"])
    next_before = rows[-1]["created_at"].isoformat() if len(rows) == limit else None
    return {"items": rows, "next_before": next_before}


def stats(tenant: dict, *, days: int, widget_id: str | None) -> dict:
    with get_pool().connection() as conn:
        _own_widget(conn, tenant, widget_id)
        daily = repo.by_day(conn, tenant["id"], days=days, widget_id=widget_id)
        countries = repo.by_country(conn, tenant["id"], days=days, widget_id=widget_id)
        widgets = repo.by_widget(conn, tenant["id"], days=days)
        spam = repo.spam_by_reason(conn, tenant["id"], days=days, widget_id=widget_id)
        alerts = repo.list_alerts(conn, tenant["id"], limit=5)
    total = sum(d["count"] for d in daily)
    located = sum(c["count"] for c in countries if c["country"] != "Unknown")
    if widget_id:
        widgets = [w for w in widgets if w["widget_id"] == widget_id]
    return {
        "range_days": days,
        "widget_id": widget_id,
        "total_submissions": total,
        "spam_blocked": sum(s["count"] for s in spam),
        "spam_by_reason": spam,
        "geo_coverage": round(located / total, 3) if total else None,
        "by_day": [{"date": d["date"].isoformat(), "count": d["count"]} for d in daily],
        "by_widget": widgets,
        "by_country": countries,
        "recent_alerts": alerts,
    }


def alerts(tenant: dict) -> list[dict]:
    with get_pool().connection() as conn:
        return repo.list_alerts(conn, tenant["id"])
