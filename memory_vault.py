import json
from datetime import datetime
from config import DATA_DIR, VAULT_DIR, BASE_DIR

MEMORY_PATH = DATA_DIR / "chat_memory.json"

def ensure_storage() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    welcome_note = VAULT_DIR / "welcome.md"
    if not welcome_note.exists():
        welcome_note.write_text(
            "# S.A.M. Local Vault\n\nAdd markdown (.md) or text (.txt) notes here for offline recall.\n",
            encoding="utf-8",
        )

def append_memory(role: str, text: str) -> None:
    ensure_storage()
    history = []
    if MEMORY_PATH.exists():
        try:
            history = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            history = []
    history.append({
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "role": role,
        "text": text.strip(),
    })
    history = history[-100:]
    MEMORY_PATH.write_text(json.dumps(history, indent=2), encoding="utf-8")

def get_recent_memory(limit: int = 8) -> list[dict]:
    if not MEMORY_PATH.exists():
        return []
    try:
        history = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
        return history[-limit:]
    except Exception:
        return []

def last_topic_summary() -> str:
    recent = get_recent_memory(limit=6)
    if not recent:
        return "No prior conversation history recorded yet."
    parts = [f"{item.get('role', 'user')}: {item.get('text', '')}" for item in recent[-4:]]
    return " | ".join(parts)

def search_vault_and_files(query: str, max_hits: int = 5) -> list[tuple[str, str]]:
    ensure_storage()
    tokens = [t.lower() for t in query.split() if len(t) > 2]
    hits: list[tuple[str, str]] = []
    search_roots = [VAULT_DIR, BASE_DIR]
    allowed_ext = {".md", ".txt", ".py", ".json", ".log"}

    for root in search_roots:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if "legacy_v1" in path.parts or "__pycache__" in path.parts or ".git" in path.parts:
                continue
            if path.suffix.lower() not in allowed_ext:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            low = content.lower()
            score = sum(1 for tok in tokens if tok in low or tok in path.name.lower())
            if score > 0:
                snippet = content.strip().replace("\n", " ")[:220]
                hits.append((str(path.relative_to(BASE_DIR)), snippet))
            if len(hits) >= max_hits:
                return hits
    return hits