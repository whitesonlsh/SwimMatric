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
    """Restore SQLite database and uploads from a SwimMatric backup ZIP."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        if "swimmatric.db" not in names:
            raise ValueError("无效的备份文件：缺少 swimmatric.db")

        # Validate SQLite header
        db_data = zf.read("swimmatric.db")
        if not db_data.startswith(b"SQLite format 3\x00"):
            raise ValueError("无效的 SQLite 数据库文件")

        # Save safety copy of current DB first
        if DB_PATH.exists():
            safety = DATA_DIR / f"swimmatric_before_restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
            shutil.copy2(DB_PATH, safety)

        engine.dispose()
        # Clean WAL/SHM sidecar files before replacing
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(DB_PATH) + suffix)
            if sidecar.exists():
                sidecar.unlink(missing_ok=True)

        DB_PATH.write_bytes(db_data)

        restored_uploads = 0
        for name in names:
            if name.startswith("uploads/") and not name.endswith("/"):
                rel = name[len("uploads/"):]
                target = (UPLOADS_DIR / rel).resolve()
                if str(target).startswith(str(UPLOADS_DIR.resolve())):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zf.read(name))
                    restored_uploads += 1

    return {"restored": True, "uploads_restored": restored_uploads}
