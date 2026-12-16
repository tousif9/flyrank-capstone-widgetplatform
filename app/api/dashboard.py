"""Owner dashboard API (+ a small HTML page that calls it)."""
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from app.security import require_tenant
from app.services import dashboard as service

router = APIRouter(tags=["dashboard (owner)"])
PAGE = Path(__file__).resolve().parent.parent / "static" / "dashboard.html"


@router.get("/api/submissions")
def list_submissions(
    widget_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    before: datetime | None = Query(None, description="Cursor: pass next_before from the previous page"),
    tenant: dict = Depends(require_tenant),
):
    return service.submissions(tenant, widget_id=widget_id, limit=limit, before=before)


@router.get("/api/stats")
def get_stats(
    days: int = Query(14, ge=1, le=90),
    widget_id: str | None = Query(None),
    tenant: dict = Depends(require_tenant),
):
    return service.stats(tenant, days=days, widget_id=widget_id)


@router.get("/api/alerts")
def list_alerts(tenant: dict = Depends(require_tenant)):
    return service.alerts(tenant)


@router.get("/dashboard", include_in_schema=False)
def dashboard_page():
    return FileResponse(PAGE, media_type="text/html", headers={"Cache-Control": "no-store"})
