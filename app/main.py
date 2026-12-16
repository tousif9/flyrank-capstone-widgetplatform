"""App factory: wires middleware, error handlers and the three request paths together."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import dashboard, delivery, dev, public, widgets
from app.db import close_pool
from app.errors import install_error_handlers
from app.middleware import PublicCORSMiddleware
from app.migrate import migrate

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    migrate()
    yield
    close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="Widget & Lead-Capture Platform", version="1.0.0", lifespan=lifespan)
    install_error_handlers(app)
    app.add_middleware(PublicCORSMiddleware)
    app.include_router(public.router)
    app.include_router(delivery.router)
    app.include_router(widgets.router)
    app.include_router(dashboard.router)
    app.include_router(dev.router)

    @app.get("/", include_in_schema=False)
    def index():
        return {"name": "Widget & Lead-Capture Platform", "docs": "/docs", "dashboard": "/dashboard", "health": "/health"}

    @app.api_route("/health", methods=["GET", "HEAD"], tags=["ops"])  # uptime monitors often use HEAD
    def health():
        return {"status": "ok"}

    return app


app = create_app()
