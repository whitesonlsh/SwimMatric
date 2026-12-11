from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.database import UPLOADS_DIR, get_bundle_dir, init_db
from backend.routers import entries, exports, heats, meets, results

init_db()

app = FastAPI(
    title="SwimMatric — 开源游泳比赛编排管理系统",
    version="1.0.1",
    description="Open-source swimming meet scheduling, seeding, manual timing, bulletins, standings & certificates.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(meets.router)
app.include_router(entries.router)
app.include_router(heats.router)
app.include_router(results.router)
app.include_router(exports.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "app": "SwimMatric", "version": "1.0.1"}


@app.get("/api/uploads/{filename}")
def serve_upload(filename: str):
    base_dir = UPLOADS_DIR.resolve()
    fp = (UPLOADS_DIR / filename).resolve()
    if not fp.is_relative_to(base_dir) or not fp.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(fp)


# Serve built frontend SPA when present (supports both source checkout and PyInstaller bundle)
FRONTEND_DIST = get_bundle_dir() / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "API route not found")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
