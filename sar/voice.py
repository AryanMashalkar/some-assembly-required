"""The elf reads its verdict aloud: Deepgram text-to-speech through a Sprites connector."""
import json, os, urllib.request

LINES = {"assembled": "It assembled. I am as surprised as you are.",
         "broken": "Some assembly failed.",
         "still-running": "One step just keeps running, so I had to stop there.",
         "needs-you": "The instructions want something only you have.",
         "cant-judge": "There is a step I cannot try from here, so I will not judge it.",
         "no-steps": "I found no steps to follow. Just vibes.",
         "no-readme": "No read me. Bold.",
         "no-clone": "I could not open that box."}

def verdict(report):
    """Fixed sentences only: nothing from the repository reaches the speech service."""
    first = report["first"]
    text = LINES.get(first["status"], "I am confused, and this sweater itches.")
    if first["status"] == "broken":
        text += f" Step {first['results'][-1]['n']} came apart in my hands."
    fix = report.get("fix")
    if fix and fix.get("verified"):
        text += " I darned it, and checked it on a second brand new computer."
    elif fix:
        text += " I have a suggestion, but it is unproven."
    return text

def speak(text):
    base = os.environ["DEEPGRAM_BASE"].rstrip("/")
    req = urllib.request.Request(base + "/v1/speak?model=aura-2-thalia-en", json.dumps({"text": text}).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(2_000_000)
