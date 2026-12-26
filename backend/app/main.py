import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import ROOT_DIR
from app.db import get_session_factory, init_db
from app.pii_masker import PiiLogFilter
from app.routers import chat as chat_router
from app.routers import eval as eval_router
from app.routers import ops as ops_router
from app.seed import seed_demo_data_if_empty


logging.getLogger().addFilter(PiiLogFilter())


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        await seed_demo_data_if_empty(session)
    yield


app = FastAPI(title="Dellivery NDR Rescue", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(eval_router.router)
app.include_router(ops_router.router)
app.include_router(chat_router.router)


@app.get("/health")
@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "dellivery-ndr-rescue"}


# Serve built React SPA without intercepting /api/*, /docs, /openapi.json, or /health
frontend_dist = ROOT_DIR / "frontend" / "dist"
if frontend_dist.exists():
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith(("api/", "docs", "redoc", "openapi.json", "health")):
            raise HTTPException(status_code=404, detail="Not Found")
        target = frontend_dist / full_path
        if full_path and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(frontend_dist / "index.html"))
