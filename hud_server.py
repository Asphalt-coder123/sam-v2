import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from config import HUD_FILE, HUD_HOST, HUD_PORT
from system_monitor import run_diagnostic

SHARED_STATE = {
    "persona": "jarvis",
    "state": "idle",
    "caption": "",
}

def set_hud_state(state: str, caption: str = "", persona: str | None = None) -> None:
    SHARED_STATE["state"] = state
    SHARED_STATE["caption"] = caption
    if persona in ("jarvis", "friday"):
        SHARED_STATE["persona"] = persona

class _HudHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path.startswith("/api/status"):
            diag = run_diagnostic(SHARED_STATE["persona"])
            payload = {
                **diag,
                "persona": SHARED_STATE["persona"],
                "state": SHARED_STATE["state"],
                "caption": SHARED_STATE["caption"],
            }
            raw = json.dumps(payload).encode("utf-8")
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