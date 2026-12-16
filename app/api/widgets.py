"""Owner API: widget CRUD and the embed snippet. Every route needs a tenant API key."""
from fastapi import APIRouter, Depends, Query, Response

from app.schemas import EmbedOut, WidgetCreate, WidgetOut, WidgetUpdate
from app.security import require_tenant
from app.services import widgets as service

router = APIRouter(prefix="/api/widgets", tags=["widgets (owner)"])


@router.post("", status_code=201, response_model=WidgetOut)
def create_widget(body: WidgetCreate, tenant: dict = Depends(require_tenant)):
    return service.create(tenant, body)


@router.get("", response_model=list[WidgetOut])
def list_widgets(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    tenant: dict = Depends(require_tenant),
):
    return service.list_(tenant, limit, offset)


@router.get("/{widget_id}", response_model=WidgetOut)
def get_widget(widget_id: str, tenant: dict = Depends(require_tenant)):
    return service.get(tenant, widget_id)


@router.patch("/{widget_id}", response_model=WidgetOut)
def update_widget(widget_id: str, body: WidgetUpdate, tenant: dict = Depends(require_tenant)):
    return service.update(tenant, widget_id, body)


@router.delete("/{widget_id}", status_code=204)
def delete_widget(widget_id: str, tenant: dict = Depends(require_tenant)):
    service.delete(tenant, widget_id)
    return Response(status_code=204)


@router.get("/{widget_id}/embed", response_model=EmbedOut)
def get_embed(widget_id: str, tenant: dict = Depends(require_tenant)):
    return service.embed(tenant, widget_id)
