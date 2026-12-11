import argparse
import json
import platform
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
import uvicorn

from backend.main import app as fastapi_app


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def is_swimmatric_running(port: int) -> bool:
    """Check if SwimMatric is already serving on localhost:<port> (bypassing any system proxy)."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/health", method="GET")
        with opener.open(req, timeout=0.8) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                return data.get("app") == "SwimMatric"
    except Exception:
        return False
    return False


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
    args = parser.parse_args()

    # 1. If SwimMatric is already running on this port, simply open the browser and exit cleanly
    if is_swimmatric_running(args.port):
        local_url = f"http://127.0.0.1:{args.port}"
        print("=" * 60)
        print(f"  SwimMatric 已在运行中 ({local_url})")
        print("  正在打开浏览器界面...")
        print("=" * 60)
        if not args.no_browser:
            webbrowser.open(local_url)
        return

    # 2. If port is occupied by another program, automatically pick the next free port
    port = args.port
    if not is_port_free(args.host, port):
        new_port = find_free_port(args.host, port + 1)
        print(f"[提示] 端口 {port} 已被占用，切换至端口 {new_port}")
        port = new_port

    local_url = f"http://127.0.0.1:{port}"
    lan_ip = get_lan_ip()
    launcher_hint = (
        "SwimMatric.exe"
        if getattr(sys, "frozen", False) and platform.system() == "Windows"
        else ("start.bat" if platform.system() == "Windows" else "./start.sh")
    )
    print("=" * 60)
    print("  SwimMatric — 开源游泳比赛编排管理系统")
    print(f"  本机访问:   {local_url}")
    print(f"  局域网访问: http://{lan_ip}:{port}")
    print(f"  关闭浏览器后服务仍在运行，再次运行 {launcher_hint} 可重新打开；")
    print("  关闭本窗口或按 Ctrl+C 停止服务。")
    print("=" * 60)

    if not args.no_browser:
        def _open():
            time.sleep(1.2)
            webbrowser.open(local_url)
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(fastapi_app, host=args.host, port=port, reload=False)


if __name__ == "__main__":
    main()
