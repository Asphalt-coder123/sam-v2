import random

JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I told my laptop it needed a break, and it promptly went to sleep. Rather dramatic, if you ask me.",
    "Why was the computer cold? It left its Windows open."
]

TRIVIA = [
    ("Which planet in our solar system has the most moons?", "Saturn, with over a hundred confirmed moons."),
    ("What language was Python named after?", "Monty Python's Flying Circus—not the snake."),
    ("What is the fastest land animal?", "The cheetah, capable of bursts over 100 km/h.")
]

RIDDLES = [
    ("I speak without a mouth and hear without ears. I have no body, but I come alive with wind. What am I?", "An echo."),
    ("The more you take away from me, the bigger I get. What am I?", "A hole."),
    ("What has keys that open no locks, space but no room, and you can enter without a door?", "A keyboard.")
]

SARCASM_LINES = [
    "Splendid execution, sir. Truly groundbreaking.",
    "Oh, brilliant idea, boss. Shall I write that down in crayon?",
    "I see we are choosing the scenic route to logic today, sir."
]

def greeting_line(persona: str = "jarvis", hour: int = 16, battery_pct: int | None = None, temp_c: str = "38") -> str:
    honorific = "sir" if persona == "jarvis" else "boss"
    if hour < 12:
        period = "Good morning"
    elif hour < 17:
        period = "Good afternoon"
    else:
        period = "Good evening"

    batt_part = f" Battery is at {battery_pct}%." if battery_pct is not None else ""
    if persona == "jarvis":
        return f"{period}, {honorific}. Welcome back. It's {temp_c} degrees in Doha, as usual.{batt_part}"
    return f"{period}, {honorific}. Doha is sitting at {temp_c} degrees as usual.{batt_part} Ready when you are."

def boot_line(persona: str = "jarvis", status_summary: str = "CPU nominal, Ollama warm, vault indexed") -> str:
    honorific = "sir" if persona == "jarvis" else "boss"
    if persona == "jarvis":
        return f"Good evening, {honorific}. All systems online. Status: {status_summary}."
    return f"All systems online, {honorific}. Status: {status_summary}."

def random_sarcasm(persona: str = "jarvis") -> str:
    line = random.choice(SARCASM_LINES)
    if persona == "friday":
        return line.replace(", sir", ", boss")
    return line

def get_joke() -> str:
    return random.choice(JOKES)

def get_trivia() -> str:
    q, a = random.choice(TRIVIA)
    return f"{q} Answer: {a}"

def get_riddle() -> str:
    r, a = random.choice(RIDDLES)
    return f"Riddle: {r} ... Answer: {a}"