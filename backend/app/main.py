"""FastAPI application entrypoint for ResolveAI."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import get_config
from backend.app.database import db_session, init_db
from backend.app.errors import register_exception_handlers
from backend.app.routes import admin, auth, governance, knowledge, requests, system
from backend.app.services.seed import seed_defaults
from sample_app.data.seed_sample_db import reset_sample_app_defaults


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = get_config()
    init_db(cfg.db_path)
    with db_session(cfg.db_path) as session:
        seed_defaults(session)
    if not (cfg.sample_app_dir / "data" / "collections.db").exists():
        reset_sample_app_defaults()
    yield


app = FastAPI(
    title="ResolveAI — Autonomous Product & Engineering Agent",
    version="0.2.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

cfg = get_config()

app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(requests.router)
app.include_router(governance.router)
app.include_router(knowledge.router)
app.include_router(system.router)
