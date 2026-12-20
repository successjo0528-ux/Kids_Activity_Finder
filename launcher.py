# -*- coding: utf-8 -*-
"""
Kids Activity Finder - 데스크톱 단독 앱 런처 (v4.0)
- 내장 스레드 HTTP 서버 즉시 구동 (0.5초 내 팝업)
- 백그라운드 데몬 스레드에서 최신 데이터 자동 크롤링 (/api/status 연동)
- Edge 전용 프로필(--user-data-dir) 단독 앱 창 실행 및 창 닫힘 시 자동 종료
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
sys.path.insert(0, BASE_DIR)

from crawler_runner import run_all_crawlers

_CRAWL_STATE = {
    "crawling": True,
    "completed": False,
    "count": 0,
    "error": "",
}
_STATE_LOCK = threading.Lock()


class CustomHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/status":
            with _STATE_LOCK:
                body = json.dumps(_CRAWL_STATE, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def log_message(self, format, *args):
        pass


def find_free_port() -> int:
    """충돌 없는 로컬 포트 자동 할당"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _background_crawl():
    try:
        cnt = run_all_crawlers(parallel=True)
        with _STATE_LOCK:
            _CRAWL_STATE["crawling"] = False
            _CRAWL_STATE["completed"] = True
            _CRAWL_STATE["count"] = cnt
    except Exception as e:
        with _STATE_LOCK:
            _CRAWL_STATE["crawling"] = False
            _CRAWL_STATE["completed"] = True
            _CRAWL_STATE["error"] = str(e)


def launch_app_window(url: str):
    """Windows Edge 브라우저를 전용 프로필 단독 앱 창으로 실행하고 프로세스 핸들 반환"""
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]
    edge_exe = next((p for p in edge_paths if os.path.exists(p)), None)

    if edge_exe:
        profile_dir = os.path.join(tempfile.gettempdir(), "kids_activity_finder_edge_app")
        os.makedirs(profile_dir, exist_ok=True)
        return subprocess.Popen([
            edge_exe,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1260,860",
            "--no-first-run",
            "--no-default-browser-check",
        ])

    webbrowser.open(url)
    return None


def main(skip_crawl: bool = False):
    port = find_free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), CustomHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    if skip_crawl:
        with _STATE_LOCK:
            _CRAWL_STATE["crawling"] = False
            _CRAWL_STATE["completed"] = True
    else:
        crawl_thread = threading.Thread(target=_background_crawl, daemon=True)
        crawl_thread.start()

    app_url = f"http://127.0.0.1:{port}/index.html"
    proc = launch_app_window(app_url)

    try:
        if proc is not None:
            proc.wait()
        else:
            print(f"[Kids Activity Finder] Browser opened: {app_url}")
            print("Press Ctrl+C to stop local server.")
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
