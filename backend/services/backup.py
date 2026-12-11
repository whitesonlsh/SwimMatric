import io
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from backend.database import DATA_DIR, DB_PATH, UPLOADS_DIR, engine


def create_backup_zip_bytes() -> bytes:
    """Create a consistent hot-backup ZIP containing the SQLite DB snapshot + uploads folder."""
    buf = io.BytesIO()
    tmp_db = DATA_DIR / f"_backup_tmp_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.db"
    try:
        # Use SQLite online backup API for WAL-safe snapshot
        src = sqlite3.connect(str(DB_PATH))
        dst = sqlite3.connect(str(tmp_db))
        with dst:
            src.backup(dst)
        dst.close()
        src.close()

        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="swimmatric.db")
            if UPLOADS_DIR.exists():
                for fp in UPLOADS_DIR.rglob("*"):
                    if fp.is_file():
                        zf.write(fp, arcname=f"uploads/{fp.relative_to(UPLOADS_DIR).as_posix()}")
    finally:
        if tmp_db.exists():
            tmp_db.unlink(missing_ok=True)
    return buf.getvalue()


def restore_backup_zip_bytes(zip_bytes: bytes) -> dict:
    """Restore SQLite database and uploads from a SwimMatric backup ZIP (Windows WAL lock-safe)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        if "swimmatric.db" not in names:
            raise ValueError("无效的备份文件：缺少 swimmatric.db")

        # Validate SQLite header
        db_data = zf.read("swimmatric.db")
        if not db_data.startswith(b"SQLite format 3\x00"):
            raise ValueError("无效的 SQLite 数据库文件")

        ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        # Save safety snapshot of current DB via online backup API first
        if DB_PATH.exists():
            safety = DATA_DIR / f"swimmatric_before_restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
            src_cur = sqlite3.connect(str(DB_PATH), timeout=30)
            dst_safe = sqlite3.connect(str(safety))
            try:
                with dst_safe:
                    src_cur.backup(dst_safe)
            finally:
                dst_safe.close()
                src_cur.close()

        # Restore atomically via SQLite online backup API so Windows open WAL/SHM handles never fail with WinError 32
        tmp_src = DATA_DIR / f"_restore_tmp_{ts_tag}.db"
        try:
            tmp_src.write_bytes(db_data)
            engine.dispose()
            src_new = sqlite3.connect(str(tmp_src))
            dst_live = sqlite3.connect(str(DB_PATH), timeout=30)
            try:
                with dst_live:
                    src_new.backup(dst_live)
            finally:
                dst_live.close()
                src_new.close()
            engine.dispose()
        finally:
            if tmp_src.exists():
                tmp_src.unlink(missing_ok=True)

        uploads_root = UPLOADS_DIR.resolve()
        restored_uploads = 0
        for name in names:
            if name.startswith("uploads/") and not name.endswith("/"):
                rel = name[len("uploads/"):]
                target = (UPLOADS_DIR / rel).resolve()
                if target.is_relative_to(uploads_root):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zf.read(name))
                    restored_uploads += 1

    return {"restored": True, "uploads_restored": restored_uploads}
