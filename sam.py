from datetime import datetime
import io
import re
import threading
import time
import wave
import numpy as np
import requests
import sounddevice as sd

try:
    import winsound
except Exception:
    winsound = None

from config import (
    OLLAMA_URL, CHAT_MODEL, OLLAMA_NUM_THREAD, OLLAMA_NUM_CTX,
    OLLAMA_KEEP_ALIVE, MIC_THRESHOLD, WAKE_WORD
)
from persona import (
    greeting_line, random_sarcasm, get_joke, get_trivia, get_riddle
)
from system_monitor import (
    run_diagnostic, check_thermal_guard, get_battery_info, list_open_windows_or_apps
)
from vision import analyze_image
from memory_vault import append_memory, get_recent_memory, last_topic_summary, search_vault_and_files
from voice_lock import verify_voice
from hud_server import launch_desktop_hud, set_hud_state, show_hud, hide_hud

CURRENT_PERSONA = "jarvis"
BARGE_IN_AUDIO: np.ndarray | None = None


def play_wake_chime() -> None:
    """Plays a crisp sci-fi activation chime when 'Hey Sam' is detected."""
    if winsound is None:
        return
    try:
        winsound.Beep(740, 85)
        winsound.Beep(1110, 130)
    except Exception:
        pass


def _create_sapi_voice():
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        return win32com.client.Dispatch("SAPI.SpVoice")
    except Exception:
        return None


def speak_interruptible(text: str, sr: int = 16000) -> bool:
    """
    Speaks text via Windows SAPI while monitoring the mic.
    If you speak over S.A.M., stops speech immediately and stores your interrupting audio in BARGE_IN_AUDIO.
    Returns True if interrupted by your voice, False if finished normally.
    """
    global BARGE_IN_AUDIO
    BARGE_IN_AUDIO = None
    set_hud_state("speak", text, CURRENT_PERSONA)
    print(f"S.A.M.: {text}")

    voice = _create_sapi_voice()
    if voice is None:
        # Fallback if SAPI COM is unavailable
        try:
            import pyttsx3
            eng = pyttsx3.init()
            eng.say(text)
            eng.runAndWait()
        except Exception:
            pass
        return False

    # SAPI flags: 1 = SVSFlagsAsync, 2 = SVSFPurgeBeforeSpeak
    voice.Speak(text, 1 | 2)
    # Brief grace period so speaker output doesn't self-trigger on the first 0.35s
    time.sleep(0.35)

    barge_threshold = max(MIC_THRESHOLD * 2.4, 0.022)
    block_samples = int(0.12 * sr)
    loud_chunks = 0
    captured_blocks: list[np.ndarray] = []

    try:
        with sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=block_samples) as stream:
            while voice.Status.RunningState == 2:  # 2 = SRSEIsSpeaking
                chunk, _ = stream.read(block_samples)
                mono = np.squeeze(chunk)
                rms = float(np.sqrt(np.mean(np.square(mono)))) if mono.size else 0.0
                if rms > barge_threshold:
                    loud_chunks += 1
                    captured_blocks.append(mono.copy())
                    if loud_chunks >= 2:
                        # Interrupt speech immediately!
                        voice.Speak("", 1 | 2)
                        print("[INTERRUPTED] Listening to you...")
                        set_hud_state("listen", "Listening...", CURRENT_PERSONA)
                        # Record the rest of your interrupting phrase (up to 4.2s, stopping after 1.1s silence)
                        silent_blocks = 0
                        max_blocks = int(4.2 / 0.12)
                        for _ in range(max_blocks):
                            more, _ = stream.read(block_samples)
                            m_mono = np.squeeze(more)
                            captured_blocks.append(m_mono.copy())
                            m_rms = float(np.sqrt(np.mean(np.square(m_mono)))) if m_mono.size else 0.0
                            if m_rms < max(MIC_THRESHOLD, 0.008):
                                silent_blocks += 1
                                if silent_blocks >= 9:
                                    break
                            else:
                                silent_blocks = 0
                        BARGE_IN_AUDIO = np.concatenate(captured_blocks)
                        return True
                else:
                    loud_chunks = 0
                    captured_blocks.clear()
    except Exception:
        voice.WaitUntilDone(-1)

    return False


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


def record_smart_phrase(max_seconds: float = 6.5, silence_timeout: float = 1.2, sr: int = 16000) -> np.ndarray:
    """Listens until you speak and stops automatically 1.2s after you finish."""
    block_dur = 0.12
    block_samples = int(block_dur * sr)
    threshold = max(MIC_THRESHOLD, 0.008)
    blocks: list[np.ndarray] = []
    heard_speech = False
    silent_blocks = 0
    max_blocks = int(max_seconds / block_dur)
    silence_limit = int(silence_timeout / block_dur)

    with sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=block_samples) as stream:
        for _ in range(max_blocks):
            chunk, _ = stream.read(block_samples)
            mono = np.squeeze(chunk)
            blocks.append(mono.copy())
            rms = float(np.sqrt(np.mean(np.square(mono)))) if mono.size else 0.0
            if rms >= threshold:
                heard_speech = True
                silent_blocks = 0
            elif heard_speech:
                silent_blocks += 1
                if silent_blocks >= silence_limit:
                    break

    return np.concatenate(blocks) if blocks else np.array([], dtype=np.float32)


def record_fixed(seconds: float = 2.6, sr: int = 16000) -> np.ndarray:
    audio = sd.rec(int(seconds * sr), samplerate=sr, channels=1, dtype="float32")
    sd.wait()
    return np.squeeze(audio)


def transcribe_speech(audio: np.ndarray, sr: int = 16000, verbose: bool = False) -> str:
    rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
    gate = max(MIC_THRESHOLD * 0.7, 0.0025)
    if rms < gate:
        return ""
    try:
        import speech_recognition as sr_lib
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
            wf.writeframes(pcm)
        buf.seek(0)
        rec = sr_lib.Recognizer()
        rec.energy_threshold = 150
        rec.dynamic_energy_threshold = False
        with sr_lib.AudioFile(buf) as source:
            data = rec.record(source)
        text = rec.recognize_google(data).strip()
        if verbose and text:
            print(f"[HEARD] {text} (rms={rms:.5f})")
        return text
    except sr_lib.UnknownValueError:
        if verbose:
            print(f"[STANDBY] Speech unclear (rms={rms:.5f})")
        return ""
    except Exception as exc:
        print(f"[STT ERROR] {type(exc).__name__}: {exc}")
        return ""


def _is_wake_match(heard: str) -> bool:
    low = re.sub(r"[^a-z\s]", "", heard.lower()).strip()
    if not low:
        return False
    wake = re.sub(r"[^a-z\s]", "", WAKE_WORD.lower()).strip()
    if wake in low:
        return True
    variants = {
        "hey sam", "hey sum", "hey some", "a sam", "hi sam",
        "hey san", "hey s.a.m", "sheesham", "fashion", "hey fam", "hey slam"
    }
    if any(v in low for v in variants):
        return True
    words = low.split()
    return any(w.endswith("sam") or w.endswith("sham") for w in words)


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
        f"Use dry British wit and keep spoken replies concise (1 to 3 sentences) so they sound natural aloud."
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
        speak_interruptible(thermal_msg)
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

    if any(p in low for p in ("what's on my screen", "whats on my screen", "describe the screen", "what am i looking at", "look at my screen", "see my screen", "read my screen")):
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
        return f"Checking in, {honorific}ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Âhow are spirits holding up today? I am operating at steady efficiency."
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


def assistant_loop() -> None:
    global BARGE_IN_AUDIO
    prewarm_models()
    hide_hud()
    print(f"[STANDBY] Silent standby active. Say '{WAKE_WORD}' to summon S.A.M. (Ctrl+C to exit)")

    active_session = False
    idle_turns = 0

    while True:
        try:
            if not active_session:
                audio = record_fixed(seconds=3.2)
                heard = transcribe_speech(audio, verbose=True)
                if _is_wake_match(heard):
                    ok_voice, sim = verify_voice(audio)
                    if not ok_voice:
                        print(f"[VOICE LOCK] Rejected voice sample (similarity={sim}).")
                        continue

                    # Wake sequence: Chime -> Pop up HUD -> Greet -> Enter Listening mode
                    play_wake_chime()
                    show_hud()
                    active_session = True
                    idle_turns = 0
                    speak_interruptible(greeting_line(CURRENT_PERSONA))
            else:
                if BARGE_IN_AUDIO is not None and BARGE_IN_AUDIO.size > 0:
                    cmd_audio = BARGE_IN_AUDIO
                    BARGE_IN_AUDIO = None
                else:
                    set_hud_state("listen", "Listening...", CURRENT_PERSONA)
                    cmd_audio = record_smart_phrase(max_seconds=6.5, silence_timeout=1.2)

                user_text = transcribe_speech(cmd_audio)
                if not user_text:
                    idle_turns += 1
                    if idle_turns >= 3:
                        # Return to silent standby if nothing is said for 3 cycles
                        active_session = False
                        set_hud_state("idle", "Standing by...", CURRENT_PERSONA)
                        hide_hud()
                        print(f"[STANDBY] Back to silent standby. Say '{WAKE_WORD}' anytime.")
                    continue

                idle_turns = 0
                ok_cmd, _ = verify_voice(cmd_audio)
                if not ok_cmd:
                    speak_interruptible("Voice lock mismatch. Command ignored.")
                    continue

                print(f"You: {user_text}")
                low_cmd = user_text.lower()
                if any(phrase in low_cmd for phrase in ("go to sleep", "standby", "goodbye", "dismiss", "close hud")):
                    speak_interruptible("Standing by, sir." if CURRENT_PERSONA == "jarvis" else "Standing by, boss.")
                    active_session = False
                    set_hud_state("idle", "Standing by...", CURRENT_PERSONA)
                    hide_hud()
                    continue

                append_memory("user", user_text)
                set_hud_state("think", "Thinking...", CURRENT_PERSONA)
                answer = handle_command(user_text)
                append_memory("assistant", answer)
                speak_interruptible(answer)

        except KeyboardInterrupt:
            print("\nShutting down S.A.M. cleanly.")
            break
        except Exception as exc:
            print(f"[Loop error] {exc}")
            time.sleep(0.4)


def main() -> None:
    launch_desktop_hud(assistant_loop)


if __name__ == "__main__":
    main()