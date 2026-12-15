import ctypes
from ctypes import wintypes
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from config import HUD_FILE, HUD_HOST, HUD_PORT

SHARED_STATE = {
    "persona": "jarvis",
    "state": "idle",
    "caption": "",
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
            _WINDOW.evaluate_js(f"if (window.updateHud) window.updateHud({payload});")
        except Exception:
            pass


def _attach_behind_windows_on_desktop(title: str = "S.A.M. HUD") -> None:
    """Moves the HUD window onto the Windows desktop WorkerW layer behind open windows."""
    try:
        user32 = ctypes.windll.user32
        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        progman = user32.FindWindowW("Progman", None)
        if not progman:
            return

        # Spawn WorkerW behind icons on Windows 10/11
        result = ctypes.c_ulonglong(0)
        user32.SendMessageTimeoutW(progman, 0x052C, 0x0000000D, 0x00000001, 0x0000, 1000, ctypes.byref(result))

        workerw_target = 0

        @EnumWindowsProc
        def _enum_cb(hwnd, lparam):
            nonlocal workerw_target
            shelldll = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
            if shelldll:
                workerw_target = user32.FindWindowExW(0, hwnd, "WorkerW", None)
                return False
            return True

        user32.EnumWindows(_enum_cb, 0)
        parent_hwnd = workerw_target if workerw_target else progman

        hud_hwnd = 0
        for _ in range(40):
            hud_hwnd = user32.FindWindowW(None, title)
            if hud_hwnd:
                break
            time.sleep(0.1)

        if not hud_hwnd:
            return

        # Strip window frame/titlebar/taskbar clutter so it sits cleanly on desktop
        GWL_STYLE = -16
        GWL_EXSTYLE = -20
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000
        WS_SYSMENU = 0x00080000
        WS_POPUP = 0x80000000
        WS_CHILD = 0x40000000
        WS_EX_APPWINDOW = 0x00040000
        WS_EX_TOOLWINDOW = 0x00000080

        style = user32.GetWindowLongPtrW(hud_hwnd, GWL_STYLE)
        style = (style & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU | WS_POPUP)) | WS_CHILD
        user32.SetWindowLongPtrW(hud_hwnd, GWL_STYLE, style)

        ex_style = user32.GetWindowLongPtrW(hud_hwnd, GWL_EXSTYLE)
        ex_style = (ex_style & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW
        user32.SetWindowLongPtrW(hud_hwnd, GWL_EXSTYLE, ex_style)

        user32.SetParent(hud_hwnd, parent_hwnd)

        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_SHOWWINDOW = 0x0040
        user32.SetWindowPos(hud_hwnd, 0, 0, 0, screen_w, screen_h, SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW)
    except Exception as exc:
        print(f"[HUD] Desktop layer attach skipped ({exc})")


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
    global _WINDOW
    start_hud_server_background()
    try:
        import webview

        _WINDOW = webview.create_window(
            "S.A.M. HUD",
            url=HUD_FILE.resolve().as_uri(),
            frameless=True,
            easy_drag=False,
        )

        def _on_loaded():
            threading.Thread(target=_attach_behind_windows_on_desktop, daemon=True).start()
            threading.Thread(target=assistant_worker, daemon=True).start()

        webview.start(_on_loaded)
    except Exception as exc:
        print(f"[HUD] Native window fallback ({exc}); running assistant loop.")
        assistant_worker()