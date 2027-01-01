"""Where steps run. SpriteRunner is the real one; LocalRunner exists for tests only.

Runner Sprites execute untrusted README code: they get no secrets, and must be refused by every connector.
"""
import json, os, re, secrets, shlex, shutil, subprocess, tempfile, threading, time
from pathlib import Path

PREFIX = "sar-run-"
MARK = "__SAR_EXIT_"
# The service grants cover Sprites with this label. sar-home must carry it too: a Sprite can only give its own labels.
LABEL = "sar-runner"
# One empty file per runner that may exist: a Sprite cannot list Sprites, so sweep() reads these after a crash.
LEDGER = Path(os.environ.get("SAR_DATA", Path(__file__).resolve().parent.parent / "data")) / "runners"

# A person pasting blocks keeps one shell: carry variables, functions, aliases and the directory between steps.
PRELUDE = r"""sar_base=" $(compgen -v | tr '\n' ' ') "
shopt -s expand_aliases
PS1='$ '
[ -f "$HOME/.sar_state" ] && . "$HOME/.sar_state"
sar_save() {
  set +eu
  local IFS=$' \t\n' sar_v
  {
    for sar_v in $(compgen -v); do
      case "$sar_v" in sar_*|BASH*|PIPESTATUS|FUNCNAME|PS1|_) continue;; esac
      case "$sar_base" in *" $sar_v "*) continue;; esac
      declare -p "$sar_v"
    done
    export -p; declare -f; alias -p; printf 'cd %q\n' "$PWD"
  } > "$HOME/.sar_state" 2>/dev/null
}
trap sar_save EXIT
set -e
"""
# ~/.bashrc returns early in a script; a person's terminal is interactive, so drop that guard.
BASHRC = re.compile(r"^([ \t]*)(?:source|\.)[ \t]+(?:~|\$HOME|\"\$HOME\")/\.bashrc(?=[ \t]*(?:$|;|&&))", re.M)
LOAD_BASHRC = (r"""set +e; . <(sed -e '/case \$- in/,/esac/d' -e '/\$-.*return/d' -e '/PS1.*return/d' """
               r""""$HOME/.bashrc"); set -e""")

def wrap(code, timeout, mark, keep=4000):
    """One step as a script: restore cwd/env, run, save them, print the tail of the output and the exit code.

    Output goes to a file so a background process cannot hold the request open, and a chatty
    step cannot push our exit marker out of the response.
    """
    script = PRELUDE + BASHRC.sub(lambda m: m.group(1) + LOAD_BASHRC, code)
    body = script.replace("'", "'\\''")
    return (
        f"timeout -k 10 {int(timeout)} bash -c '{body}' > \"$HOME/.sar_out\" 2>&1 < /dev/null\n"
        "sar_rc=$?\n"
        f'tail -c {int(keep)} "$HOME/.sar_out"\n'
        f'echo "{mark}$sar_rc"\n'
    )

def parse(raw, mark):
    """Read the exit code from our own marker.

    Control bytes are dropped: the output is shown on a page.
    """
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", raw.decode("utf-8", "replace"))
    found = list(re.finditer(re.escape(mark) + r"(\d+)", text))
    if not found:  # our own script did not finish: the machine's fault, not the README's
        raise RuntimeError("no exit marker from the runner: " + text[-500:])
    return int(found[-1].group(1)), text[: found[-1].start()]

def _mark():
    return MARK + secrets.token_hex(6) + "__"  # a README cannot guess it and fake a pass

class LocalRunner:
    """NOT a sandbox. Only for trusted test fixtures."""
    def __init__(self):
        self.home = tempfile.mkdtemp(prefix="sar-local-")

    def run(self, code, timeout=120, keep=4000):
        env = {"PATH": os.environ["PATH"], "HOME": self.home}
        mark = _mark()
        p = subprocess.run(["bash", "-s"], input=wrap(code, timeout, mark, keep).encode(), capture_output=True,
                           cwd=self.home, env=env, timeout=timeout + 30)
        return parse(p.stdout + p.stderr, mark)

    def close(self):
        shutil.rmtree(self.home, ignore_errors=True)

class NotFound(OSError):
    pass

class NoCapacity(OSError):
    pass

def sprite_env(*args, timeout=60):
    """Run the Sprite's own CLI, which needs no token: service grants decide what it may do.

    Returns its JSON; when it streams, the last line, which holds the result.
    """
    try:
        p = subprocess.run(["sprite-env", *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise OSError(f"sprite-env {args[0]} did not answer in {timeout}s") from None
    if p.returncode:
        err = p.stderr.decode("utf-8", "replace")
        kind = NotFound if '"code":"not_found"' in err else NoCapacity if "status=402" in err or '"code":"rate_limited"' in err else OSError
        raise kind(f"sprite-env {' '.join(args[:2])}: {err[:500]}")
    return json.loads(p.stdout.splitlines()[-1])

def create(name, wait=60):
    """Create one runner. A plan allows few Sprites, and one being deleted still counts for a moment, so wait for room.
    Creating several in a row is also limited, and that passes in seconds."""
    end = time.monotonic() + wait
    while True:
        try:
            return sprite_env("sprite", "create", json.dumps({"name": name, "labels": [LABEL], "start": True}),
                              timeout=180)["sprite"]
        except NoCapacity:
            if time.monotonic() > end:
                raise
            time.sleep(3)

def keep_awake():
    """Hold the home Sprite up while a job runs (Sprites Tasks API). Does nothing elsewhere."""
    sock = "/.sprite/api.sock"
    if not os.path.exists(sock):
        return
    for method, path, data in (("POST", "", {"name": "sar", "expire": "10m"}), ("PUT", "/sar", {"expire": "10m"})):
        subprocess.run(["curl", "-s", "-m", "5", "--unix-socket", sock, "-X", method, "-H",
                        "Content-Type: application/json", "-d", json.dumps(data), "http://sprite/v1/tasks" + path],
                       capture_output=True)

def forbidden_urls():
    """Requests that succeed from this Sprite and must fail from a runner."""
    urls = []
    env = os.environ.get
    if env("GEMINI_BASE"):
        urls.append(env("GEMINI_BASE").rstrip("/") + "/v1beta/models")
    if env("DEEPGRAM_BASE"):
        urls.append(env("DEEPGRAM_BASE").rstrip("/") + "/v1/models")
    repo = env("SAR_PR_REPOS", "").split(",")[0].strip()
    if env("GITHUB_BASE") and repo:
        urls.append(env("GITHUB_BASE").rstrip("/") + "/repos/" + repo)
    return urls

# What a connector's access policy answers when it turns a Sprite away. Any other 401 or 403 proves nothing:
# it can come from the API behind the gateway, or from the gateway refusing every Sprite, ours included.
DENIED = re.compile(r'\{"error":\s*"sprite name must start with [^"]*"\} 403')

class SpriteRunner:
    """A brand-new Sprite per attempt, destroyed afterwards."""
    active = set()  # names this process owns; sweep() deletes the others in the ledger
    lock = threading.Lock()

    def __init__(self):
        self.name = PREFIX + secrets.token_hex(5)
        self.facts = {}  # what was measured on this machine, for the page
        start = time.monotonic()
        with self.lock:
            self.active.add(self.name)
        try:
            keep_awake()
            LEDGER.mkdir(parents=True, exist_ok=True)
            (LEDGER / self.name).touch()
            made = create(self.name)
            if made["name"] != self.name or made["labels"] != [LABEL]:
                raise RuntimeError(f"asked for {self.name}, got {made['name']} with labels {made['labels']}")
            self.facts["created_secs"] = round(time.monotonic() - start, 2)
            self._check_no_grants()
            self.facts["service_grants"] = 0
            self._check_isolated()
            self.facts["ready_secs"] = round(time.monotonic() - start, 2)
        except BaseException:
            self.close()
            raise

    def _exec(self, *argv, timeout):
        # streamed: without that, Fly drops a request that stays quiet for long
        r = sprite_env("sprite", "exec", self.name, "--timeout-ms", str(timeout * 1000), "--", *argv,
                       timeout=timeout + 30)
        if "exit_status" not in r:
            raise OSError(f"the runner did not finish: {json.dumps(r)[-500:]}")
        return r

    def _check_no_grants(self):
        """Fail closed: a runner that holds a service grant could control other Sprites."""
        r = self._exec("sprite-env", "discover", timeout=30)
        if r["exit_status"] or json.loads(r["stdout"])["service_grants"] != []:
            raise RuntimeError("runner is not isolated: it holds service grants; grants must name sar-home as source")

    def _check_isolated(self):
        """Fail closed: never run a stranger's code on a machine that can use our connectors."""
        urls = forbidden_urls()
        if not urls:
            return
        # one line per connector: the end of the reply, then its status
        script = "\n".join(f"curl -s -m 20 -w ' %{{http_code}}' {shlex.quote(u)} | tr -d '\\r\\n' | tail -c 300; echo"
                           for u in urls)
        rc, out = self.run(script, timeout=90)
        replies = out.splitlines()
        if rc or len(replies) != len(urls) or not all(DENIED.fullmatch(r) for r in replies):
            codes = [r[-3:] for r in replies]  # not the bodies: they may hold connector data
            raise RuntimeError(f"runner is not isolated from connectors (got {codes}); check access policies")
        self.facts["connectors_refused"] = len(urls)  # every one answered 403, or we would not be here

    def save(self):
        """Checkpoint this machine. Returns the checkpoint's id, or None: a run can do without."""
        try:
            r = self._exec("sprite-env", "checkpoint", "create", timeout=20)
        except (OSError, ValueError) as e:
            print("no checkpoint", repr(e)[:200])
            return None
        found = re.findall(r'"local_id":\s*"(\w+)"', r["stdout"])
        return found[-1] if found and not r["exit_status"] else None

    def rewind(self, checkpoint, wait=12):
        """Restore a checkpoint. Returns the seconds it took, or None if the machine did not come back as it was.

        A file made just before must be gone afterwards: that is how we know it went back in time.
        """
        start = time.monotonic()
        try:
            self._exec("touch", "/tmp/.sar_after", timeout=10)
            # The restore takes this very connection down, so its own exit code means nothing.
            self._exec("sprite-env", "checkpoint", "restore", checkpoint, timeout=10)
        except (OSError, ValueError):
            pass
        while time.monotonic() - start < wait:
            try:
                r = sprite_env("sprite", "exec", self.name, "--timeout-ms", "1500", "--", "test", "!", "-e",
                               "/tmp/.sar_after", timeout=1.5)
                if r.get("exit_status") == 0:
                    return round(time.monotonic() - start, 1)
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        return None

    def run(self, code, timeout=120, keep=4000):
        keep_awake()
        mark = _mark()
        r = self._exec("bash", "-c", wrap(code, timeout, mark, keep), timeout=timeout + 30)
        return parse(r["stdout"].encode(), mark)

    def answer_apt(self):
        """A person has package lists and presses Y. Best effort: if it fails, the README's own step shows why."""
        self.run("echo 'APT::Get::Assume-Yes \"true\";' | sudo tee /etc/apt/apt.conf.d/90sar >/dev/null\n"
                 "sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq")

    def close(self):
        self.facts["deleted"] = destroy(self.name)  # if this fails, the next sweep retries
        with self.lock:
            self.active.discard(self.name)

def destroy(name):
    """Delete one runner and its ledger entry. False if it may still exist."""
    try:
        sprite_env("sprite", "destroy", name)
    except NotFound:
        pass
    except OSError as e:
        print("could not delete", name, e)
        return False
    (LEDGER / name).unlink(missing_ok=True)
    return True

def sweep():
    """Delete the runners this machine left behind in a crash or a sleep."""
    names = sorted(p.name for p in LEDGER.glob(PREFIX + "*"))
    with SpriteRunner.lock:
        stale = [n for n in names if n not in SpriteRunner.active]
    return [n for n in stale if destroy(n)]

def home_addresses():
    """Where this Sprite's own web server lives on Fly's private network."""
    name = os.environ.get("SPRITE_NAME", "")
    return [f"http://{service}--{name}--default.sprite.internal/" for service in ("sar", "http")] if name else []

CURL = {"6": "no such address", "7": "refused", "28": "no answer", "52": "refused", "56": "refused"}

def reach(urls, run):
    """Try each address once. Says what happened in words; only an HTTP status counts as reached."""
    said = []
    for u in urls:
        out = run(f"curl -s -m 6 -o /dev/null -w '%{{http_code}} %{{exitcode}}' {shlex.quote(u)} || :").split()
        code, why = (out + ["000", "?"])[:2] if len(out) < 2 else out[-2:]
        said.append("answered " + code if code != "000" else CURL.get(why, "failed, curl " + why))
    return said

def demonstrate():
    """One real runner, made for showing: what it may reach, and whether a checkpoint brings it back. Then it is deleted."""
    runner = SpriteRunner()
    try:
        facts = runner.facts
        facts["runner"] = runner.name
        facts["home_over_private_network"] = reach(home_addresses(), lambda c: runner.run(c, timeout=15)[1])
        runner.run("echo clean > ~/box")
        start = time.monotonic()
        saved = runner.save()
        facts["checkpoint_secs"] = round(time.monotonic() - start, 2) if saved else None
        runner.run("rm ~/box; echo oops > ~/mess")
        facts["restore_secs"] = runner.rewind(saved) if saved else None
        facts["restore_undid_the_mess"] = bool(facts["restore_secs"]) and \
            runner.run('[ "$(cat ~/box)" = clean ] && [ ! -e ~/mess ]')[0] == 0
        return facts
    finally:
        runner.close()

def default_runner():
    return SpriteRunner()
