"""Run by the Sprite's own schedule (see deploy.sh): wake up, check the owner's projects, wait until that is done."""
import json, os, sys, time, urllib.request
from pathlib import Path

BASE = "http://localhost:" + os.environ.get("PORT", "8080")
DATA = Path(os.environ.get("SAR_DATA", Path(__file__).parent / "data"))

def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def main():
    for wait in (0, 2, 5, 10):  # the service may still be waking up
        time.sleep(wait)
        try:
            ids = call("/rounds", {"key": (DATA / "rounds.key").read_text()})["ids"]
            break
        except OSError as e:
            print("not up yet", repr(e))
    else:
        return 1
    print("checking", ids or "nothing: all checked in the last 20 hours")
    end = time.time() + 1500
    while ids and time.time() < end:
        time.sleep(5)
        ids = [i for i in ids if call("/jobs/" + i)["state"] not in ("done", "elf-tripped")]
    return 1 if ids else 0

if __name__ == "__main__":
    sys.exit(main())
