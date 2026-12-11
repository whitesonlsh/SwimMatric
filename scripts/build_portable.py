"""
Cross-platform PyInstaller portable bundle builder for SwimMatric.

Produces a self-contained directory + zip/tar.gz archive in `release/` that runs on
any clean Windows / macOS / Linux machine with zero Python or Node.js installed.
"""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist"
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"
RELEASE_DIR = ROOT / "release"

HIDDEN_IMPORTS = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "sqlalchemy.dialects.sqlite",
    "multipart",
    "python_multipart",
    "openpyxl",
    "xlrd",
    "docx",
    "PIL",
]

# Exclude heavy unrelated scientific/GUI/dev libraries (important when building inside Anaconda!)
EXCLUDE_MODULES = [
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "pyarrow",
    "numba",
    "dask",
    "sklearn",
    "torch",
    "tensorflow",
    "cv2",
    "h5py",
    "bokeh",
    "tkinter",
    "_tkinter",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "IPython",
    "jupyter",
    "jupyter_client",
    "jupyter_core",
    "notebook",
    "traitlets",
    "spyder",
    "sphinx",
    "pytest",
    "pluggy",
    "win32com",
    "pythoncom",
    "pywintypes",
    "cryptography",
    "botocore",
    "boto3",
]


def run_step(cmd, cwd=ROOT):
    print(f"[build] Running: {' '.join(str(c) for c in cmd)}")
    subprocess.run(cmd, cwd=str(cwd), check=True)


def build_frontend():
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm not found in PATH; install Node.js or pass --skip-frontend if frontend/dist is already built.")
    if not (FRONTEND_DIR / "node_modules").exists():
        run_step([npm, "ci" if (FRONTEND_DIR / "package-lock.json").exists() else "install"], cwd=FRONTEND_DIR)
    run_step([npm, "run", "build"], cwd=FRONTEND_DIR)


def build_pyinstaller():
    if not FRONTEND_DIST.exists() or not (FRONTEND_DIST / "index.html").exists():
        raise RuntimeError("frontend/dist/index.html missing. Build the frontend first.")

    for d in (BUILD_DIR, DIST_DIR):
        if d.exists():
            shutil.rmtree(d)

    add_data = f"{FRONTEND_DIST}{os.pathsep}frontend/dist"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "SwimMatric",
        "--add-data",
        add_data,
        "--collect-submodules",
        "backend",
    ]
    for hi in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", hi])
    for ex in EXCLUDE_MODULES:
        cmd.extend(["--exclude-module", ex])
    cmd.append(str(ROOT / "run.py"))
    run_step(cmd, cwd=ROOT)


def package_release(version: str) -> Path:
    bundle_dir = DIST_DIR / "SwimMatric"
    if not bundle_dir.exists():
        raise RuntimeError(f"Expected PyInstaller output at {bundle_dir}")

    # Copy user manual and license into portable bundle root
    for doc_name in ("使用说明.md", "LICENSE", "README.md"):
        src = ROOT / doc_name
        if src.exists():
            shutil.copy2(src, bundle_dir / doc_name)

    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    os_tag = {
        "Windows": "windows",
        "Darwin": "macos",
        "Linux": "linux",
    }.get(platform.system(), platform.system().lower())
    arch = platform.machine().lower()
    if arch in ("amd64", "x86_64"):
        arch = "x64"

    archive_name = f"SwimMatric-{version}-{os_tag}-{arch}.zip"
    archive_path = RELEASE_DIR / archive_name
    if archive_path.exists():
        archive_path.unlink()

    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fp in sorted(bundle_dir.rglob("*")):
            if fp.is_file():
                arc = Path("SwimMatric") / fp.relative_to(bundle_dir)
                zf.write(fp, arcname=arc.as_posix())

    size_mb = archive_path.stat().st_size / (1024 * 1024)
    print(f"[build] Created portable release archive: {archive_path} ({size_mb:.1f} MB)")
    return archive_path


def main():
    parser = argparse.ArgumentParser(description="Build standalone portable SwimMatric package.")
    parser.add_argument("--version", default="v1.0.1", help="Release version tag (default: v1.0.1)")
    parser.add_argument("--skip-frontend", action="store_true", help="Reuse existing frontend/dist")
    args = parser.parse_args()

    if not args.skip_frontend:
        build_frontend()
    build_pyinstaller()
    package_release(args.version)


if __name__ == "__main__":
    main()
