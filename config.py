from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent
VAULT_DIR = BASE_DIR / "vault"
DATA_DIR = BASE_DIR / "data"
HUD_FILE = BASE_DIR / "hud" / "sam_hud.html"

OLLAMA_URL = os.getenv("SAM_OLLAMA_URL", "http://127.0.0.1:11434")
CHAT_MODEL = os.getenv("SAM_CHAT_MODEL", "qwen2.5:1.5b")
VISION_CANDIDATES = ("qwen2.5vl:3b", "moondream:latest", "qwen2.5vl", "moondream")

OLLAMA_NUM_THREAD = int(os.getenv("SAM_NUM_THREAD", "2"))
OLLAMA_NUM_CTX = int(os.getenv("SAM_NUM_CTX", "2048"))
OLLAMA_KEEP_ALIVE = os.getenv("SAM_KEEP_ALIVE", "45m")

THERMAL_WARN_C = float(os.getenv("SAM_THERMAL_WARN_C", "78.0"))
THERMAL_CRITICAL_C = float(os.getenv("SAM_THERMAL_CRITICAL_C", "88.0"))

DEFAULT_CITY = os.getenv("SAM_CITY", "Doha")
MIC_THRESHOLD = float(os.getenv("SAM_MIC_THRESHOLD", "0.0045"))
WAKE_WORD = os.getenv("SAM_WAKE_WORD", "hey sam")

HUD_HOST = "127.0.0.1"
HUD_PORT = int(os.getenv("SAM_HUD_PORT", "8765"))
