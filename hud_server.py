import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from config import HUD_FILE, HUD_HOST, HUD_PORT

SHARED_STATE = {
    "persona": "jarvis",
    "state": "idle",
    "caption": "Standing by...",
}

_WINDOW = None


def set_hud_state(state: str, caption: str = "", persona: str | None = None) -> None:
    SHARED_STATE["state"] = state
    SHARED_STATE["caption"] = caption
    if persona in ("jarvis", "friday"):
        SHARED_STATE["persona"] = persona
    if _WINDOW is not None:
        try:
            payload = json.dumps(SHARED_STATE)
            _WINDOW.evaluate_js(f"if (window.updateHud) updateHud({payload});")
        except Exception:
            pass


class _HudHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path.startswith("/api/status"):
            raw = json.dumps(SHARED_STATE).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if HUD_FILE.exists():
            html = HUD_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        else:
            self.send_response(404)
            self.end_headers()


def start_hud_server_background() -> None:
    server = ThreadingHTTPServer((HUD_HOST, HUD_PORT), _HudHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()


def launch_desktop_hud(assistant_worker) -> None:
    """Opens the HUD HTML automatically in a native on-screen desktop window."""
    global _WINDOW
    start_hud_server_background()
    try:
        import webview

        _WINDOW = webview.create_window(
            "S.A.M. HUD",
            url=HUD_FILE.resolve().as_uri(),
            width=440,
            height=460,
            resizable=True,
            on_top=True,
        )

        def _on_loaded():
            threading.Thread(target=assistant_worker, daemon=True).start()

        webview.start(_on_loaded)
    except Exception as exc:
        print(f"[HUD] Native window fallback ({exc}); running assistant loop.")
        assistant_worker()