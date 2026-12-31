"""Web front door. The page is public; opening a pull request needs the owner's secret."""
import hmac, json, os, re, secrets, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from sar import core, github, runners, voice

HERE = Path(__file__).parent
DATA = Path(os.environ.get("SAR_DATA", HERE / "data"))
DATA.mkdir(parents=True, exist_ok=True)
DAILY_CAP = int(os.environ.get("SAR_DAILY_CAP", "60"))   # every job costs real compute
PER_IP_HOUR = int(os.environ.get("SAR_PER_IP_HOUR", "4"))
# Holds even if the client address is missing or forged: no burst can use up the whole day.
HOURLY_CAP = int(os.environ.get("SAR_HOURLY_CAP") or max(2 * PER_IP_HOUR, DAILY_CAP // 4))
pool = ThreadPoolExecutor(2)
lock = threading.Lock()
slow = threading.Lock()  # one PR or voice clip at a time
WATCH = [core.check_url("https://github.com/" + r.strip()) for r in os.environ.get("SAR_WATCH", "").split(",") if r.strip()]
BADGES = DATA / "badges.state"      # the last verdict on each project
ROUNDS = DATA / "rounds.state"      # the last checks of each watched project
ROUNDS_KEY = DATA / "rounds.key"    # only someone on this machine can read it, so only the schedule can start a round
seen = []  # (time, ip)

def save(job):
    tmp = DATA / (job["id"] + ".tmp")
    tmp.write_text(json.dumps(job))
    tmp.replace(DATA / (job["id"] + ".json"))

def load(jid):
    if not jid.isalnum() or len(jid) > 32:
        return None
    p = DATA / (jid + ".json")
    return json.loads(p.read_text()) if p.exists() else None

def work(job):
    job.update(state="assembling", live=[], tries=job.get("tries", 0) + 1); save(job)
    def on_step(r):
        job["live"].append(r); save(job)
    try:
        job["report"] = core.assemble(job["repo"], runners.default_runner, on_step=on_step)
        job["report"]["first"].pop("readme", None)
        job.update(state="done", voice=bool(os.environ.get("DEEPGRAM_BASE")))
    except Exception as e:
        print("job failed", job["id"], repr(e))
        job["state"] = "elf-tripped"
    save(job)
    if job["state"] == "done":
        note_badge(job)
    if job.get("rounds"):
        note_round(job)

def badges():
    return json.loads(BADGES.read_text()) if BADGES.exists() else {}

def note_badge(job):
    with lock:
        all_ = badges()
        all_[job["repo"].lower()] = job["report"]["first"]["status"]
        tmp = BADGES.with_suffix(".part")
        tmp.write_text(json.dumps(all_))
        tmp.replace(BADGES)

def badge(repo):
    """Green only if the last run assembled. Anything else is grey: a badge is praise, never a pillory."""
    good = badges().get(repo.lower()) == "assembled"
    text, color, w = ("assembled by the elf \u2713", "#1f7a43", 146) if good else ("not assembled yet", "#6b6459", 122)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{62 + w}" height="22" role="img" aria-label="README: {text}">'
            f'<rect width="{62 + w}" height="22" rx="4" fill="#a80f2b"/><path d="M62 0h{w - 4}a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4H62z" fill="{color}"/>'
            f'<path d="M62 0v22" stroke="#ffb81c" stroke-width="2" stroke-dasharray="3 2"/>'
            f'<g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11" text-anchor="middle">'
            f'<text x="31" y="15">README</text><text x="{62 + w / 2}" y="15">{text}</text></g></svg>').encode()

def rounds():
    return json.loads(ROUNDS.read_text()) if ROUNDS.exists() else {}

def note_round(job):
    """Remember how a scheduled check ended. The page shows the last one and what it was before."""
    report = job.get("report") or {}
    fix = report.get("fix") or {}
    entry = {"at": job["at"], "id": job["id"], "status": report["first"]["status"] if report else job["state"],
             "fix": "proven" if fix.get("verified") else "suggested" if fix else None}
    with lock:
        all_ = rounds()
        all_[job["repo"]] = ([entry] + all_.get(job["repo"], []))[:14]
        tmp = ROUNDS.with_suffix(".part")
        tmp.write_text(json.dumps(all_))
        tmp.replace(ROUNDS)

def start_rounds():
    """Check every watched project that has had no finished check in the last 20 hours."""
    now, started = time.time(), []
    done = rounds()
    for repo in WATCH:
        last = next((e["at"] for e in done.get(repo, []) if e["status"] != "elf-tripped"), 0)
        if now - last > 72000:
            job = {"id": secrets.token_hex(8), "repo": repo, "state": "queued", "live": [], "at": now, "rounds": True}
            save(job)
            pool.submit(work, job)
            started.append(job["id"])
    return started

SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL", re.I)
SECRET_VALUE = re.compile(r"AIza[\w-]{20}|\bsk-[\w-]{16}|gh[pousr]_\w{20}|github_pat_|\bFlyV1 |\bfo1_|\bfm2_|xox[bp]-|AKIA[A-Z0-9]{12}")
proved = {"at": 0}

def proof():
    """Counts and connector names only: never a value, never the name of a setting that looks secret."""
    with slow:
        if time.time() - proved["at"] > 60:
            env = {k: v for k, v in os.environ.items() if v}
            found = sum(bool(SECRET_NAME.search(k) or SECRET_VALUE.search(v)) for k, v in env.items())
            try:
                r = subprocess.run(["sprite-env", "connectors", "list"], capture_output=True, timeout=20)
                names = sorted(str(c.get("display_name") or c.get("name") or "unnamed")[:60]
                               for c in json.loads(r.stdout)["connections"])
            except (OSError, ValueError, KeyError, AttributeError, subprocess.SubprocessError):
                names = None  # say "unknown" rather than guess
            proved.update(at=time.time(), body={
                "api_keys_in_environment": found, "settings_checked": len(env), "active_connectors": names,
                "gemini": "through a Sprites connector: Fly.io holds the key and this Sprite never sees it"
                          if "/v1/gateway/" in os.environ.get("GEMINI_BASE", "") else "not through a connector",
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "what_this_is": "This server counting its own settings that look like keys or tokens. It is a self-report; "
                                "the code is server.py, function proof."})
        return proved["body"]

def submit(url, ip):
    repo = core.check_url(url)
    now = time.time()
    with lock:
        seen[:] = [(t, i) for t, i in seen if now - t < 86400]
        hour = [i for t, i in seen if now - t < 3600]
        if len(seen) >= DAILY_CAP or len(hour) >= HOURLY_CAP or (ip and hour.count(ip) >= PER_IP_HOUR):
            raise PermissionError("The elf is on a cocoa break. Try again later.")
        seen.append((now, ip))
    job = {"id": secrets.token_hex(8), "repo": repo, "state": "queued", "live": [], "at": now}
    save(job)
    pool.submit(work, job)
    return job["id"]

def recover():
    """After a restart: count today's jobs against the cap again, and resume unfinished ones."""
    now = time.time()
    for p in sorted(DATA.glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            job = json.loads(p.read_text())
            if now - job["at"] < 86400 and not job.get("rounds"):
                seen.append((job["at"], ""))
            if job["state"] not in ("queued", "assembling"):
                continue
            if job.get("tries", 0) >= 2:  # do not crash-loop on one bad box
                job["state"] = "elf-tripped"
                save(job)
            else:
                pool.submit(work, job)
        except (ValueError, KeyError, OSError) as e:
            print("skipping", p.name, e)

def janitor():
    while True:
        try:
            runners.sweep()
        except Exception as e:
            print("sweep failed", repr(e))
        time.sleep(900)

class H(BaseHTTPRequestHandler):
    timeout = 30

    def reply(self, code, body, ctype="application/json", cache=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if cache:
            self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/":
            return self.reply(200, (HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
        if path.startswith("/badge/") and path.endswith(".svg"):
            try:
                repo = core.check_url("https://github.com/" + path[7:-4])
            except ValueError:
                return self.reply(404, {"error": "not found"})
            return self.reply(200, badge(repo), "image/svg+xml; charset=utf-8", "no-cache, max-age=0")
        if path == "/proof":
            return self.reply(200, proof(), cache="no-store")
        if path == "/rounds":
            done = rounds()
            return self.reply(200, {"repos": [{"repo": r, "checks": done.get(r, [])} for r in WATCH]})
        if path.startswith("/jobs/") and path.endswith("/voice"):
            return self.voice(path[6:-6])
        if path.startswith("/jobs/"):
            job = load(path[6:])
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
                # No header means no per-visitor limit: the socket address is the proxy, shared by everyone.
                ip = self.headers.get("Fly-Client-IP", "")[:64]
                return self.reply(202, {"id": submit(str(body.get("repo", "")), ip)})
            if self.path == "/rounds":
                if not hmac.compare_digest(str(body.get("key", "")).encode(), ROUNDS_KEY.read_text().encode()):
                    return self.reply(403, {"error": "The elf does its rounds on its own schedule."})
                return self.reply(202, {"ids": start_rounds()})
            if self.path == "/pr":
                return self.pr(body)
            self.reply(404, {"error": "not found"})
        except ValueError as e:
            self.reply(400, {"error": str(e)})
        except PermissionError as e:
            self.reply(429, {"error": str(e)})

    def voice(self, jid):
        job = load(jid)
        if not job or job["state"] != "done" or not os.environ.get("DEEPGRAM_BASE"):
            return self.reply(404, {"error": "no voice for that"})
        clip = DATA / (jid + ".mp3")
        try:
            with slow:  # generated once per job, then cached
                if not clip.exists():
                    audio = voice.speak(voice.verdict(job["report"]))
                    tmp = clip.with_suffix(".part")
                    tmp.write_bytes(audio)
                    tmp.replace(clip)
        except OSError as e:
            print("voice failed", e)
            return self.reply(502, {"error": "The elf has lost its voice."})
        self.reply(200, clip.read_bytes(), "audio/mpeg")

    def pr(self, body):
        secret = os.environ.get("SAR_OWNER_SECRET", "")
        allowed = os.environ.get("SAR_PR_REPOS", "").split(",")
        if not secret or not hmac.compare_digest(str(body.get("secret", "")).encode(), secret.encode()):
            return self.reply(403, {"error": "Only the owner of this elf can send pull requests."})
        job = load(str(body.get("id", "")))
        fix = job and job.get("report", {}).get("fix")
        allowed = {a.strip().lower() for a in allowed}
        if not fix or not fix.get("verified") or job["repo"].removeprefix("https://github.com/").lower() not in allowed:
            return self.reply(403, {"error": "No verified fix, or that project has not invited the elf."})
        old = next(r["code"] for r in job["report"]["first"]["results"] if r["n"] == fix["step"])
        with slow:
            job = load(job["id"])
            if not job.get("pr"):  # a double click must not open two
                try:
                    path = job["report"]["first"]["readme_path"]
                    job["pr"] = github.open_pr(job["repo"], fix["step"], old, fix["code"], path)
                except (OSError, KeyError) as e:
                    print("pr failed", e)
                    return self.reply(502, {"error": "GitHub said no. Check the connector's access."})
                save(job)
        self.reply(200, {"url": job["pr"]})

def make_key():
    fd = os.open(ROUNDS_KEY, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_hex(24))

if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)  # or errors never reach the service log
    make_key()
    try:
        runners.sweep()  # before any job starts: every sar-run- Sprite is a leftover
    except Exception as e:
        print("sweep failed", repr(e))
    recover()
    threading.Thread(target=janitor, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
