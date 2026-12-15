import base64
import time
import cv2
import numpy as np
import requests
from PIL import ImageGrab
from config import BASE_DIR, OLLAMA_URL, VISION_CANDIDATES, OLLAMA_NUM_THREAD, OLLAMA_NUM_CTX, OLLAMA_KEEP_ALIVE

LAST_FRAME_PATH = BASE_DIR / "last_cam_frame.jpg"

def _available_ollama_models() -> list[str]:
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=4)
        r.raise_for_status()
        models = r.json().get("models", [])
        return [m.get("name", "") for m in models if m.get("name")]
    except Exception:
        return []

def pick_vision_model() -> str:
    installed = _available_ollama_models()
    for cand in VISION_CANDIDATES:
        for inst in installed:
            if inst == cand or inst.startswith(cand + ":") or cand in inst:
                return inst
    return "qwen2.5vl:3b"

def capture_camera_jpeg(warmup_frames: int = 15) -> tuple[bytes | None, str | None]:
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if hasattr(cv2, "CAP_DSHOW") else cv2.VideoCapture(0)
    if not cap or not cap.isOpened():
        if cap:
            cap.release()
        return None, "Could not access the webcam."

    frame = None
    for _ in range(max(1, warmup_frames)):
        ok, img = cap.read()
        if ok and img is not None:
            frame = img
        time.sleep(0.03)
    cap.release()

    if frame is None:
        return None, "Webcam returned an empty frame."

    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        return None, "Failed to encode webcam frame."

    jpg_bytes = buf.tobytes()
    try:
        LAST_FRAME_PATH.write_bytes(jpg_bytes)
    except Exception:
        pass
    return jpg_bytes, None

def capture_screen_jpeg() -> tuple[bytes | None, str | None]:
    try:
        img = ImageGrab.grab()
        img = img.convert("RGB")
        img.thumbnail((1280, 720))
        arr = np.array(img)
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok:
            return None, "Failed to encode screen capture."
        return buf.tobytes(), None
    except Exception as exc:
        return None, f"Screen capture error: {exc}"

def analyze_image(prompt: str, mode: str = "camera", low_power: bool = False) -> str:
    img_bytes, err = capture_screen_jpeg() if mode == "screen" else capture_camera_jpeg(warmup_frames=15)
    if err or not img_bytes:
        return err or "Unable to capture image."

    model = pick_vision_model()
    threads = 1 if low_power else OLLAMA_NUM_THREAD
    b64 = base64.b64encode(img_bytes).decode("ascii")

    payload = {
        "model": model,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "num_thread": threads,
            "num_ctx": OLLAMA_NUM_CTX,
        },
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            }
        ],
    }

    try:
        resp = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=90)
        resp.raise_for_status()
        data = resp.json()
        msg = (data.get("message") or {}).get("content", "").strip()
        return msg or "I looked, sir, but could not make out clear details."
    except Exception as exc:
        return f"Vision request failed ({model}): {exc}"