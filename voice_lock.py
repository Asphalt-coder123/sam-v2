import json
import numpy as np
from config import DATA_DIR

PROFILE_PATH = DATA_DIR / "voice_profile.json"

def extract_voice_signature(audio: np.ndarray, sample_rate: int = 16000) -> list[float]:
    samples = np.asarray(audio, dtype=np.float32).flatten()
    if samples.size < sample_rate // 4:
        return []
    peak = float(np.max(np.abs(samples)))
    if peak > 1e-5:
        samples = samples[np.abs(samples) > peak * 0.08]
    if samples.size < 512:
        return []
    spec = np.abs(np.fft.rfft(samples))
    freqs = np.fft.rfftfreq(samples.size, d=1.0 / sample_rate)
    edges = np.geomspace(85.0, 3400.0, 17)
    feats = []
    for i in range(16):
        mask = (freqs >= edges[i]) & (freqs < edges[i + 1])
        val = float(np.mean(spec[mask])) if np.any(mask) else 0.0
        feats.append(val)
    arr = np.array(feats, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 1e-9:
        arr = arr / norm
    return [round(float(x), 6) for x in arr]

def enroll_voice_sample(audio: np.ndarray, sample_rate: int = 16000) -> bool:
    sig = extract_voice_signature(audio, sample_rate)
    if not sig:
        return False
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    existing = {"samples": []}
    if PROFILE_PATH.exists():
        try:
            existing = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {"samples": []}
    samples = existing.get("samples", [])
    samples.append(sig)
    existing["samples"] = samples[-10:]
    PROFILE_PATH.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return True

def verify_voice(audio: np.ndarray, sample_rate: int = 16000, min_similarity: float = 0.72) -> tuple[bool, float]:
    if not PROFILE_PATH.exists():
        return True, 1.0
    try:
        data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        samples = data.get("samples", [])
    except Exception:
        return True, 1.0
    if not samples:
        return True, 1.0

    probe = extract_voice_signature(audio, sample_rate)
    if not probe:
        return False, 0.0
    p_vec = np.array(probe, dtype=np.float32)
    best = 0.0
    for s in samples:
        s_vec = np.array(s, dtype=np.float32)
        denom = float(np.linalg.norm(p_vec) * np.linalg.norm(s_vec))
        if denom > 1e-9:
            sim = float(np.dot(p_vec, s_vec) / denom)
            if sim > best:
                best = sim
    return (best >= min_similarity), round(best, 3)