import hashlib
import os
import threading
import time
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend.database import UPLOADS_DIR, engine, get_bundle_dir, init_db
from backend.routers import entries, exports, heats, meets, results

init_db()

APP_VERSION = "1.1.0"
FRONTEND_DIST = get_bundle_dir() / "frontend" / "dist"


def compute_build_id() -> str:
    """Compute a fast fingerprint of the current frontend dist + backend code on disk."""
    h = hashlib.sha256()
    h.update(APP_VERSION.encode("utf-8"))
    idx_file = FRONTEND_DIST / "index.html"
    if idx_file.is_file():
        h.update(idx_file.read_bytes())
        h.update(str(idx_file.stat().st_mtime_ns).encode("utf-8"))
    backend_dir = Path(__file__).resolve().parent
    if backend_dir.is_dir():
        for pyf in sorted(backend_dir.rglob("*.py")):
            try:
                st = pyf.stat()
                h.update(f"{pyf.name}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
            except OSError:
                pass
    return h.hexdigest()[:12]


SERVER_BUILD_ID = compute_build_id()

app = FastAPI(
    title="SwimMatric — 开源游泳比赛编排管理系统",
    version=APP_VERSION,
    description="Open-source swimming meet scheduling, seeding, manual timing, bulletins, standings & certificates.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _cache_control_middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/assets/"):
        # Vite fingerprints /assets/* filenames on every build — safe to cache immutably
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        # Never allow browsers to serve stale index.html or stale API responses after updates/restarts
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


app.include_router(meets.router)
app.include_router(entries.router)
app.include_router(heats.router)
app.include_router(results.router)
app.include_router(exports.router)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": "SwimMatric",
        "version": APP_VERSION,
        "build_id": SERVER_BUILD_ID,
        "pid": os.getpid(),
    }


@app.post("/api/system/shutdown")
def local_shutdown(request: Request):
    """Allow local launcher (run.py) to gracefully replace an outdated running server after updates."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, "仅允许本机触发服务重启")

    def _exit_soon():
        time.sleep(0.15)
        try:
            engine.dispose()
        except Exception:
            pass
        os._exit(0)

    threading.Thread(target=_exit_soon, daemon=True).start()
    return {"shutting_down": True, "pid": os.getpid()}


@app.get("/api/uploads/{filename}")
def serve_upload(filename: str):
    base_dir = UPLOADS_DIR.resolve()
    fp = (UPLOADS_DIR / filename).resolve()
    if not fp.is_relative_to(base_dir) or not fp.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(fp)


# Serve built frontend SPA when present (supports both source checkout and PyInstaller bundle)
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "API route not found")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file() and candidate.name != "index.html":
            return FileResponse(candidate)
        index_path = FRONTEND_DIST / "index.html"
        return HTMLResponse(
            content=index_path.read_text(encoding="utf-8"),
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
