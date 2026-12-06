"""油墨研磨配色台 FastAPI 入口。"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import auth_session, color_lab, dispatch_desk, kettle_ops, lot_board, report_routes, viscosity_desk, wash_gate
from backend.sqlite_boot import get_database

STATIC_ROOT = Path(os.environ.get("INKGRIND_STATIC", Path(__file__).resolve().parents[1] / "frontend"))

app = FastAPI(
    title="油墨研磨配色台",
    description="看板式研磨批次与色样比对调度",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_session.router)
app.include_router(lot_board.router)
app.include_router(kettle_ops.router)
app.include_router(color_lab.router)
app.include_router(viscosity_desk.router)
app.include_router(dispatch_desk.router)
app.include_router(wash_gate.router)
app.include_router(report_routes.router)


@app.on_event("startup")
def _startup() -> None:
    get_database()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "inkgrind"}


@app.get("/api/rules")
def rules_catalog() -> dict[str, object]:
    from backend.domain_rules import catalog_as_dicts

    return {"rules": catalog_as_dicts()}



@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_ROOT / "index.html")


if STATIC_ROOT.exists():
    app.mount("/assets", StaticFiles(directory=STATIC_ROOT / "assets"), name="assets")
    app.mount("/views", StaticFiles(directory=STATIC_ROOT / "views"), name="views")