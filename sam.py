from datetime import datetime
import re
import threading
import time
import numpy as np
import requests
import sounddevice as sd
import pyttsx3

from config import (
    OLLAMA_URL, CHAT_MODEL, OLLAMA_NUM_THREAD, OLLAMA_NUM_CTX,
    OLLAMA_KEEP_ALIVE, MIC_THRESHOLD, WAKE_WORD
)
from persona import (
    boot_line, greeting_line, random_sarcasm, get_joke, get_trivia, get_riddle
)
from system_monitor import (
    run_diagnostic, check_thermal_guard, get_battery_info, list_open_windows_or_apps
)
from vision import analyze_image
from memory_vault import append_memory, get_recent_memory, last_topic_summary, search_vault_and_files
from voice_lock import verify_voice
from hud_server import start_hud_server_background, set_hud_state

tts_engine = pyttsx3.init()
tts_lock = threading.Lock()
CURRENT_PERSONA = "jarvis"

def speak(text: str) -> None:
    set_hud_state("speak", text, CURRENT_PERSONA)
    print(f"S.A.M.: {text}")
    with tts_lock:
        try:
            tts_engine.say(text)
            tts_engine.runAndWait()
        except Exception:
            pass
    set_hud_state("idle", "", CURRENT_PERSONA)

def prewarm_models() -> None:
    def _worker():
        for model in (CHAT_MODEL, "qwen2.5vl:3b"):
            try:
                requests.post(
                    f"{OLLAMA_URL}/api/generate",
                    json={
                        "model": model,
                        "prompt": "hi",
                        "stream": False,
                        "keep_alive": OLLAMA_KEEP_ALIVE,
                        "options": {"num_thread": OLLAMA_NUM_THREAD, "num_ctx": OLLAMA_NUM_CTX},
                    },
                    timeout=30,
                )
            except Exception:
                pass
    threading.Thread(target=_worker, daemon=True).start()

def record_phrase(seconds: float = 4.0, sr: int = 16000) -> np.ndarray:
    audio = sd.rec(int(seconds * sr), samplerate=sr, channels=1, dtype="float32")
    sd.wait()
    return np.squeeze(audio)

def transcribe_speech(audio: np.ndarray, sr: int = 16000) -> str:
    rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
    if rms < MIC_THRESHOLD:
        return ""
    try:
        import speech_recognition as sr_lib
        import io, wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
            wf.writeframes(pcm)
        buf.seek(0)
        rec = sr_lib.Recognizer()
        with sr_lib.AudioFile(buf) as source:
            data = rec.record(source)
        return rec.recognize_google(data).strip()
    except Exception:
        return ""

def ask_ollama_chat(user_text: str, low_power: bool = False) -> str:
    recent = get_recent_memory(limit=6)
    vault_hits = search_vault_and_files(user_text, max_hits=3)
    context_lines = []
    if vault_hits:
        context_lines.append("Relevant local files/vault notes:")
        for rel, snip in vault_hits:
            context_lines.append(f"- [{rel}]: {snip}")

    honorific = "sir" if CURRENT_PERSONA == "jarvis" else "boss"
    style_note = (
        f"You are S.A.M. in {CURRENT_PERSONA.upper()} mode. Address the user as '{honorific}'. "
        f"Use dry British wit and occasional mild sarcasm when appropriate. Keep replies concise and helpful."
    )
    messages = [{"role": "system", "content": style_note}]
    if context_lines:
        messages.append({"role": "system", "content": "\n".join(context_lines)})
    for m in recent:
        if m.get("role") in ("user", "assistant") and m.get("text"):
            messages.append({"role": m["role"], "content": m["text"]})
    messages.append({"role": "user", "content": user_text})

    payload = {
        "model": CHAT_MODEL,
        "messages": messages,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "num_thread": 1 if low_power else OLLAMA_NUM_THREAD,
            "num_ctx": OLLAMA_NUM_CTX,
        },
    }
    try:
        r = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=60)
        r.raise_for_status()
        return (r.json().get("message") or {}).get("content", "").strip() or f"Nothing to report, {honorific}."
    except Exception as exc:
        return f"Local model unavailable, {honorific}: {exc}"

def handle_command(raw_text: str) -> str:
    global CURRENT_PERSONA
    text = raw_text.strip()
    low = text.lower()
    honorific = "sir" if CURRENT_PERSONA == "jarvis" else "boss"

    thermal_status, thermal_msg = check_thermal_guard(CURRENT_PERSONA)
    low_power = thermal_status in ("warm", "critical")
    if thermal_msg:
        speak(thermal_msg)
    if thermal_status == "critical" and any(k in low for k in ("diagnostic", "scan", "holding", "screen", "summarise", "summarize")):
        return f"Heavy tasks are paused due to high temperature, {honorific}."

    if "friday" in low and ("mode" in low or "switch" in low):
        CURRENT_PERSONA = "friday"
        return "Switched to F.R.I.D.A.Y. interface, boss."
    if "jarvis" in low and ("mode" in low or "switch" in low):
        CURRENT_PERSONA = "jarvis"
        return "Switched to J.A.R.V.I.S. butler persona, sir."

    if "diagnostic" in low or "suit check" in low or "health report" in low:
        return run_diagnostic(CURRENT_PERSONA)["spoken"]

    if "greet" in low or "welcome" in low or "status" in low:
        batt = get_battery_info()
        return greeting_line(CURRENT_PERSONA, datetime.now().hour, batt.get("percent"), "38")

    if "what am i holding" in low or "lab scan" in low or "scan an object" in low or "scan the object" in low:
        return analyze_image(
            "Identify the object held up in front of the camera and read any visible text clearly. Keep it concise.",
            mode="camera",
            low_power=low_power,
        )

    if "what's on my screen" in low or "whats on my screen" in low or "describe the screen" in low:
        return analyze_image(
            "Describe what is currently visible on the computer screen concisely.",
            mode="screen",
            low_power=low_power,
        )

    if "summar" in low and ("desktop" in low or "open" in low or "window" in low):
        wins = list_open_windows_or_apps()
        return f"Currently open windows and apps, {honorific}: " + ", ".join(wins[:8])

    if "joke" in low:
        return get_joke()
    if "trivia" in low:
        return get_trivia()
    if "riddle" in low:
        return get_riddle()
    if "mood" in low:
        return f"Checking in, {honorific}—how are spirits holding up today? I am operating at steady efficiency."
    if "what did we talk about" in low or "last chat" in low or "memory" in low:
        return f"Recent memory, {honorific}: {last_topic_summary()}"
    if low.startswith("find file ") or low.startswith("search vault ") or ("file " in low and "find" in low):
        hits = search_vault_and_files(text)
        if not hits:
            return f"No matching files found in your vault or workspace, {honorific}."
        summary = "; ".join(f"{p} ({s[:80]})" for p, s in hits[:3])
        return f"Found matching files, {honorific}: {summary}"

    if re.search(r"\b(silly|oops|mistake|forgot|broke it)\b", low):
        sarc = random_sarcasm(CURRENT_PERSONA)
        reply = ask_ollama_chat(text, low_power=low_power)
        return f"{sarc} {reply}"

    return ask_ollama_chat(text, low_power=low_power)

def main() -> None:
    start_hud_server_background()
    prewarm_models()
    diag = run_diagnostic(CURRENT_PERSONA)
    speak(boot_line(CURRENT_PERSONA, f"CPU {diag['cpu_percent']}%, RAM {diag['ram_percent']}%, Battery {diag['battery']}"))
    print(f"[STANDBY] Listening silently for '{WAKE_WORD}'... (Ctrl+C to exit)")

    while True:
        try:
            set_hud_state("idle", "Standing by...", CURRENT_PERSONA)
            audio = record_phrase(seconds=3.0)
            heard = transcribe_speech(audio)
            if WAKE_WORD in heard.lower():
                ok_voice, sim = verify_voice(audio)
                if not ok_voice:
                    print(f"[VOICE LOCK] Rejected voice sample (similarity={sim}).")
                    continue
                set_hud_state("listen", "Listening...", CURRENT_PERSONA)
                cmd_audio = record_phrase(seconds=4.5)
                ok_cmd, _ = verify_voice(cmd_audio)
                if not ok_cmd:
                    speak("Voice lock mismatch. Command ignored.")
                    continue
                user_text = transcribe_speech(cmd_audio)
                if not user_text:
                    continue
                print(f"You (heard): {user_text}")
                append_memory("user", user_text)
                set_hud_state("think", "Thinking...", CURRENT_PERSONA)
                answer = handle_command(user_text)
                append_memory("assistant", answer)
                speak(answer)
        except KeyboardInterrupt:
            print("\nShutting down S.A.M. cleanly.")
            break
        except Exception as exc:
            print(f"[Loop error] {exc}")
            time.sleep(0.5)

if __name__ == "__main__":
    main()