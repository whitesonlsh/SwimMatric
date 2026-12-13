import argparse
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import uvicorn

from backend.main import SERVER_BUILD_ID, app as fastapi_app


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_running_swimmatric_info(port: int):
    """Return /api/health JSON if SwimMatric is already serving on localhost:<port>, else None."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/health", method="GET")
        with opener.open(req, timeout=0.8) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if data.get("app") == "SwimMatric":
                    return data
    except Exception:
        return None
    return None


def stop_stale_swimmatric(port: int, old_pid=None) -> bool:
    """Gracefully stop an outdated SwimMatric server running on `port` so the latest build takes over."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/system/shutdown", data=b"", method="POST")
        with opener.open(req, timeout=1.2):
            pass
    except Exception:
        # Old versions before /api/system/shutdown: fall back to stopping by PID if available
        if old_pid and isinstance(old_pid, int) and old_pid != os.getpid():
            try:
                os.kill(old_pid, signal.SIGTERM)
            except Exception:
                pass
        elif platform.system() == "Windows":
            # Locate listener PID via netstat for older server instances that didn't expose pid/shutdown
            try:
                out = subprocess.check_output(
                    ["netstat", "-ano", "-p", "TCP"], text=True, stderr=subprocess.DEVNULL
                )
                for line in out.splitlines():
                    if f":{port} " in line and "LISTENING" in line:
                        pid_s = line.strip().split()[-1]
                        if pid_s.isdigit() and int(pid_s) != os.getpid():
                            subprocess.run(
                                ["taskkill", "/PID", pid_s, "/F"],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                            break
            except Exception:
                pass

    for _ in range(25):
        if is_port_free("0.0.0.0", port):
            return True
        time.sleep(0.2)
    return is_port_free("0.0.0.0", port)


def is_port_free(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def find_free_port(host: str, start_port: int, max_tries: int = 20) -> int:
    for p in range(start_port, start_port + max_tries):
        if is_port_free(host, p):
            return p
    return start_port


def main():
    parser = argparse.ArgumentParser(description="SwimMatric — 开源游泳比赛编排管理系统")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址 (默认 0.0.0.0 支持局域网访问)")
    parser.add_argument("--port", type=int, default=8000, help="端口 (默认 8000)")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--restart", action="store_true", help="强制重启已在运行的 SwimMatric 服务")
    args = parser.parse_args()

    # 1. If SwimMatric is already running on this port:
    #    - Same build_id & no --restart -> open browser directly
    #    - Outdated build_id (or --restart) -> automatically stop stale instance and launch the new version!
    running = get_running_swimmatric_info(args.port)
    if running:
        running_build = running.get("build_id")
        if not args.restart and running_build and running_build == SERVER_BUILD_ID:
            local_url = f"http://127.0.0.1:{args.port}/?v={SERVER_BUILD_ID}"
            print("=" * 60)
            print(f"  SwimMatric 最新版已在运行中 (http://127.0.0.1:{args.port})")
            print("  正在打开浏览器界面...")
            print("=" * 60)
            if not args.no_browser:
                webbrowser.open(local_url)
            return
        print("=" * 60)
        print("  检测到旧版本 SwimMatric 仍在后台运行，正在自动切换至最新版本...")
        print("=" * 60)
        stop_stale_swimmatric(args.port, old_pid=running.get("pid"))

    # 2. If port is occupied by another program, automatically pick the next free port
    port = args.port
    if not is_port_free(args.host, port):
        new_port = find_free_port(args.host, port + 1)
        print(f"[提示] 端口 {port} 已被占用，切换至端口 {new_port}")
        port = new_port

    local_url = f"http://127.0.0.1:{port}"
    browser_url = f"{local_url}/?v={SERVER_BUILD_ID}"
    lan_ip = get_lan_ip()
    launcher_hint = (
        "SwimMatric.exe"
        if getattr(sys, "frozen", False) and platform.system() == "Windows"
        else ("start.bat" if platform.system() == "Windows" else "./start.sh")
    )
    print("=" * 60)
    print(f"  SwimMatric — 开源游泳比赛编排管理系统 (build {SERVER_BUILD_ID})")
    print(f"  本机访问:   {local_url}")
    print(f"  局域网访问: http://{lan_ip}:{port}")
    print(f"  关闭浏览器后服务仍在运行，再次运行 {launcher_hint} 可重新打开；")
    print("  关闭本窗口或按 Ctrl+C 停止服务。")
    print("=" * 60)

    if not args.no_browser:
        def _open():
            time.sleep(1.2)
            webbrowser.open(browser_url)
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(fastapi_app, host=args.host, port=port, reload=False)


if __name__ == "__main__":
    main()
