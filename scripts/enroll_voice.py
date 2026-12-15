import numpy as np
import sounddevice as sd
from voice_lock import enroll_voice_sample

def main():
    sr = 16000
    print("Voice Lock Enrollment — speak 3 short phrases when prompted.")
    for idx in range(1, 4):
        input(f"Press Enter and speak sample #{idx} (e.g., 'Hey Sam, run a diagnostic')...")
        audio = sd.rec(int(3.0 * sr), samplerate=sr, channels=1, dtype="float32")
        sd.wait()
        ok = enroll_voice_sample(np.squeeze(audio), sr)
        print("Sample recorded." if ok else "Could not capture clear voice; try again.")
    print("Enrollment complete.")

if __name__ == "__main__":
    main()