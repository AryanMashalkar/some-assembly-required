"""Look at page.html with made-up jobs. Nothing is cloned, run or sent anywhere.

    python preview_local.py            then open http://127.0.0.1:8099

Type one of these as the project (https://github.com/demo/NAME):
  assembled  broken  fixed  needs-you  cant-judge  still-running  no-steps  no-readme  no-clone
  error  queued  slow  hostile  long
Extras: suggestion (unproven fix), half-fixed (fix works, a later step breaks), cocoa (over the limit).
Pull request form: the owner secret here is "demo", and only "fixed" is invited.
Voice: "assembled", "fixed" and "slow" play a hum; "cant-judge" has a button whose clip fails.
"""
import io, json, math, re, secrets, struct, sys, time, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
PORT = 8099
REPO = re.compile(r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?")  # as in sar/core.py
EVIL = '<img src=x onerror="document.title=\'pwned\'"><script>document.title="pwned"</script><b>bold?</b> &amp; "quotes"'
jobs = {}  # id -> (job as submitted, plan)

def step(n, heading, code, state="ok", output="", exit=0):
    """One row, shaped like the ones core.attempt makes. Only steps that ran have an exit code."""
    r = {"n": n, "heading": heading, "code": code, "state": state, "output": output}
    if state not in ("skipped", "needs-you") and exit is not None:
        r["exit"] = exit
    return r

CLONE = step(1, "Get the code", "git clone https://github.com/demo/toy\ncd toy", output="Cloning into 'toy'...\n")
VENV = step(2, "Make an environment", "python3 -m venv .venv\n. .venv/bin/activate")
PIP = step(3, "Install", "pip install -r requirements.txt",
           output="Collecting tinsel\n  Downloading tinsel-1.2.0-py3-none-any.whl\nSuccessfully installed tinsel-1.2.0\n")
OTHER = step(4, "Or use Docker", "docker compose up", "skipped", 'Skipped: another way to do this. I followed "Install".')
RUN = step(5, "Run it", "python -m toy --hello", output="Hello from the toy box.\n")
BAD = step(3, "Install", "pip install -r requirments.txt", "broken",
           "ERROR: Could not open requirements file: [Errno 2] No such file or directory: 'requirments.txt'\n", 1)
DIFF = """--- a/README.md
+++ b/README.md
@@ -12,5 +12,5 @@
 ## Install

 ```
-pip install -r requirments.txt
+pip install -r requirements.txt
 ```
"""

def done(status, rows=(), fix=None, voice=False, **extra):
    first = {"status": status, "results": list(rows), "readme_path": "README.md", **extra}
    if status in ("no-clone", "no-readme"):
        first.pop("readme_path")
        first.setdefault("output", "")
    return {"state": "done", "report": {"first": first, "fix": fix}, "voice": voice}

def fix(code="pip install -r requirements.txt", verified=True, then="assembled", diff=DIFF, n=3):
    return {"step": n, "code": code, "verified": verified, "then": then, "diff": diff}

def plan(name):
    """(seconds queued, seconds per step, rows, seconds after the last row, how it ends)"""
    good = [CLONE, VENV, PIP, OTHER, RUN]
    bad = [CLONE, VENV, BAD]
    if name == "broken":
        return 1.5, 1.6, bad, 4, done("broken", bad)
    if name == "fixed":
        return 1.5, 1.6, bad, 6, done("broken", bad, fix(), voice=True)
    if name == "suggestion":
        new = "pip install tinsel"
        return 1.5, 1.6, bad, 6, done("broken", bad, fix(new, False, diff=None))
    if name == "half-fixed":
        return 1.5, 1.6, bad, 6, done("broken", bad, fix(then="broken"))
    if name == "needs-you":
        rows = [CLONE, VENV, PIP, step(4, "Add your key", "export TOY_KEY=<your key>", "needs-you",
                                       "This step has a blank for you to fill in, so I stopped here.")]
        return 1.5, 1.6, rows, 1, done("needs-you", rows)
    if name == "cant-judge":
        rows = [CLONE, VENV, PIP, step(4, "Usage", "toy convert my-photo.png", "cant-judge",
                "This looks like an example of using the tool, with files or commands of your own. Not tested.\n"
                "toy: my-photo.png: No such file\n", 1)]
        return 1.5, 1.6, rows, 1, done("cant-judge", rows, voice=True)
    if name == "still-running":
        rows = [CLONE, VENV, PIP, step(4, "Start the server", "python -m toy serve", "still-running",
                                       "Serving on http://127.0.0.1:5000\n", 124)]
        return 1.5, 1.6, rows, 1, done("still-running", rows)
    if name == "no-steps":
        return 1.5, 1.6, [], 2, done("no-steps")
    if name == "no-readme":
        return 1.5, 1.6, [], 2, done("no-readme")
    if name == "no-clone":
        return 1.5, 1.6, [], 2, done("no-clone", output="fatal: could not read Username for 'https://github.com'\n")
    if name == "error":
        return 1.5, 1.6, [CLONE, VENV], 2, {"state": "elf-tripped"}
    if name == "queued":
        return 10 ** 9, 1, [], 0, {}
    if name == "slow":
        return 8, 9, good, 9, done("assembled", good, voice=True)
    if name == "hostile":
        rows = [step(1, EVIL, EVIL, output=EVIL * 4), step(2, EVIL, EVIL, "skipped", EVIL),
                step(3, "javascript:alert(1)", EVIL, "broken", EVIL + "\u202e reversed \x1b[31mred\x1b[0m \x07", 1)]
        return 1, 1.2, rows, 2, done("broken", rows, fix(EVIL, diff="--- a\n+++ b\n-" + EVIL + "\n+" + EVIL + "\n"))
    if name == "long":
        wide = "pip install " + " ".join(f"package-with-a-rather-long-name-{i}" for i in range(14))
        rows = [step(i, f"Step with a heading that goes on for much longer than anybody would like, part {i}", wide,
                     "skipped" if i in (4, 9) else "ok",
                     "Skipped: an alternative to the step before." if i in (4, 9) else ("x" * 400 + "\n") + "line of output\n" * 70)
                for i in range(1, 15)]
        rows.append(step(15, "The very last step", wide, "broken", "E" * 700 + "\nmake: *** [all] Error 2\n", 2))
        return 1, .7, rows, 2, done("broken", rows)
    return 1.5, 1.6, good, 1, done("assembled", good, voice=True)

def view(jid):
    """The job file as server.py would have it at this moment."""
    if jid not in jobs:
        return None
    base, (queued, each, rows, after, end) = jobs[jid]
    t = time.time() - base["at"] - queued
    if t < 0:
        return base
    n = min(len(rows), int(t / each))
    if t < len(rows) * each + after:
        return {**base, "state": "assembling", "live": rows[:n], "tries": 1}
    return {**base, "live": rows, "tries": 1, **end, **({"pr": base["pr"]} if "pr" in base else {})}

def hum():
    """A short made-up tune in place of the spoken verdict."""
    out, rate = io.BytesIO(), 16000
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        for f in (330, 330, 330, 0, 330, 330, 330, 0, 330, 392, 262, 294, 330):
            w.writeframes(b"".join(struct.pack("<h", int(5000 * math.sin(6.283 * f * i / rate) * (1 - i / 3200)))
                                   for i in range(3200)))
    return out.getvalue()

class H(BaseHTTPRequestHandler):
    timeout = 30

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/":
            return self.reply(200, (HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
        if path.startswith("/badge/"):
            import server
            server.badges = lambda: {"https://github.com/demo/assembled": "assembled"}
            return self.reply(200, server.badge("https://github.com/" + path[7:-4]), "image/svg+xml")
        if path == "/rounds":
            import time
            now = time.time()
            return self.reply(200, {"repos": [
                {"repo": "https://github.com/demo/fixed", "checks": [{"at": now - 9000, "id": "x1", "status": "broken", "fix": "proven"}, {"at": now - 95400, "id": "x0", "status": "assembled", "fix": None}]},
                {"repo": "https://github.com/demo/assembled", "checks": [{"at": now - 9000, "id": "x2", "status": "assembled", "fix": None}]}]})
        if path.startswith("/jobs/") and path.endswith("/voice"):
            job = view(path[6:-6])
            if not job or not job.get("voice"):
                return self.reply(404, {"error": "no voice for that"})
            if job["repo"].endswith("/cant-judge"):
                return self.reply(502, {"error": "The elf has lost its voice."})
            return self.reply(200, hum(), "audio/wav")
        if path.startswith("/jobs/"):
            job = view(path[6:])
            return self.reply(200, job) if job else self.reply(404, {"error": "no such job"})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 2000 or "application/json" not in self.headers.get("Content-Type", ""):
                return self.reply(400, {"error": "bad request"})
            body = json.loads(self.rfile.read(n))
            if not isinstance(body, dict):
                return self.reply(400, {"error": "bad request"})
            if self.path == "/jobs":
                m = REPO.fullmatch(str(body.get("repo", "")).strip())
                if not m or set(m.group(2)) <= {"."}:
                    raise ValueError("Give me a link like https://github.com/owner/project")
                if m.group(2) == "cocoa":
                    raise PermissionError("Cocoa break. That was your 4 jobs for this hour, and I can take another in about 12 minutes.")
                job = {"id": secrets.token_hex(8), "repo": f"https://github.com/{m.group(1)}/{m.group(2)}",
                       "state": "queued", "live": [], "at": time.time()}
                jobs[job["id"]] = (job, plan(m.group(2)))
                return self.reply(202, {"id": job["id"]})
            if self.path == "/pr":
                return self.pr(body)
            self.reply(404, {"error": "not found"})
        except ValueError as e:
            self.reply(400, {"error": str(e)})
        except PermissionError as e:
            self.reply(429, {"error": str(e)})

    def pr(self, body):
        if body.get("secret") != "demo":
            return self.reply(403, {"error": "Only the owner of this elf can send pull requests."})
        job = view(str(body.get("id", "")))
        fixed = job and (job.get("report") or {}).get("fix")
        name = job["repo"].rsplit("/", 1)[-1] if job else ""
        if not fixed or not fixed["verified"] or name not in ("fixed", "hostile"):
            return self.reply(403, {"error": "No verified fix, or that project has not invited the elf."})
        url = "javascript:alert(1)//" + EVIL if name == "hostile" else job["repo"] + "/pull/1"
        jobs[job["id"]][0]["pr"] = url
        self.reply(200, {"url": url})

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    print(f"Made-up jobs only: http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
