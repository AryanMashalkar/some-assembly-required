"""Assemble a project from its README; if it breaks, fix it and prove the fix on a second clean machine."""
import difflib, re, shlex, subprocess, time
from . import elf, readme as R, repair

REPO = re.compile(r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?")

def check_url(url):
    m = REPO.fullmatch(url.strip())
    if not m or set(m.group(2)) <= {"."}:
        raise ValueError("Give me a link like https://github.com/owner/project")
    return f"https://github.com/{m.group(1)}/{m.group(2)}"

def _not_the_readmes_fault(cmd, out):
    """No Docker here, or a program asked a question nobody can answer."""
    if "EOFError: EOF when reading a line" in out or "Detected unsettled top-level await" in out or re.search(r"/dev/tty\b|not a (tty|terminal)\b|not a TTY", out):
        return True
    return bool(R.DOCKER.search(cmd) and re.search(
        r"(docker|docker-compose|podman): (command )?not found|Cannot connect to the Docker daemon|docker daemon socket", out))

RUNTIMES = ("go cargo rustc java javac mvn gradle ruby bundle gem rake php composer dotnet swift mix elixir erl ghc stack cabal "
            "poetry pdm hatch conda mamba pnpm yarn bun deno flutter dart kubectl helm terraform aws gcloud az fly flyctl "
            "psql mysql redis-cli mongod ffmpeg").split()
KEY = r"\b(?:\w*api[_ -]?key|\w*(?:access|auth|secret)[_ -]?(?:token|key)|\w+_TOKEN|client[_ ](?:id|secret)|credentials)\b"
NEEDS_KEY = re.compile(rf"{KEY}[^\n]{{0,60}}\b(?:not set|not provided|not found|missing|required|must be (?:set|provided)|is empty|invalid)\b|"
                       rf"\b(?:missing|no|set|provide|invalid|requires?|KeyError:)[^\n]{{0,30}}{KEY}", re.I)
NEEDS_VERSION = re.compile(r"Required uv version[^\n]*|[^\n]*requires a different Python[^\n]*|[^\n]*Unsupported engine[^\n]*|"
                           r"[^\n]*The engine \"\w+\" is incompatible[^\n]*|go\.mod requires go >=[^\n]*|"
                           r"[^\n]*requires rustc [\d.]+ or newer[^\n]*")

def _needs_env(out):
    """What this computer lacks, when a step failed for that and not for a mistake in the README. Empty if neither."""
    if re.search(r"(docker|docker-compose|podman)'?: (command )?not found|No such file or directory: '(docker|podman)'|"
                 r"Cannot connect to the Docker daemon|docker daemon socket|DOCKER_HOST", out):
        return "This step needs Docker, which my computer doesn't have."
    lost = re.search(r"(?:^|[\s:'])([\w.+-]+)'?: command not found|No such file or directory: '([\w.+-]+)'", out, re.M)
    if lost and (lost.group(1) or lost.group(2)) in RUNTIMES:
        return f"This step needs {lost.group(1) or lost.group(2)}, which my computer doesn't have."
    version = NEEDS_VERSION.search(out)
    if version:
        return f"This step needs another version of a tool than my computer has: {version.group(0).strip()[:160]}"
    if NEEDS_KEY.search(out):
        return "This step needs a key or an account with an outside service, and I don't have one."
    return ""

EXAMPLES = re.compile(r"\b(usage|using|examples?|benchmarks?|how to use|quick ?start|features?|options?|commands?)\b", re.I)
BARE_APT = re.compile(r"^([ \t]*)(?=(?:apt|apt-get|dpkg)[ \t]+(?:-\S+[ \t]+)*(?:install|update|upgrade|-i)\b)", re.M)

def own_names(source):
    """What the project's own command or module is probably called."""
    name = re.sub(r"\.git$", "", source.rstrip("/")).rsplit("/", 1)[-1].lower()
    return {n for n in (name, name.replace("-", "_"), re.sub(r"[-_.](cli|py|js|rs)$", "", name)) if n}

LOST = re.compile(r"(?:^|[\s:'])([\w.+-]+)'?: command not found", re.M)
DECLARED = "pyproject.toml setup.cfg setup.py package.json Cargo.toml"

def _is_own_command(runner, name):
    """Does the project itself declare a command of this name? httpie also installs one called https."""
    return runner.run(f"cd \"$HOME/project\" && grep -sqE '^[[:space:]\"]*{re.escape(name)}[\" ]*[=:]|"
                      f"name = \"{re.escape(name)}\"' {DECLARED}")[0] == 0

def _other_way(step, cmd, out, more):
    """An install command for a package manager this computer lacks, when the README offers other ways."""
    plugin = re.fullmatch(r"\s*cargo (\w+) \S+\s*", cmd)
    if step.installs and more and plugin and f"no such command: `{plugin.group(1)}`" in out:
        return f"Skipped: cargo {plugin.group(1)} is not on this computer, and the README has other ways to install."
    lost = LOST.search(out)
    if step.installs and more and lost and lost.group(1) not in R.COMMANDS and re.fullmatch(
            rf"\s*(sudo )?{re.escape(lost.group(1))} (install|add|get|-\w+) [^\n]*", cmd):
        return f"Skipped: there is no {lost.group(1)} on this computer, and the README has other ways to install."
    return ""

def _missing(tool, out):
    """The name of the project's own command or module, if that is what was not found."""
    names = "|".join(re.escape(t) for t in tool)
    m = re.search(rf"(?:^|[\s:])({names}): (?:command )?not found|No module named '({names})'", out, re.I)
    return m and (m.group(1) or m.group(2))

def _too_small(out):
    return "JavaScript heap out of memory" in out

def _shown(out, text):
    """The README shows this very error: it demonstrates one, for example a helpful message."""
    return any(len(l) > 20 and re.match(r"error\b", l, re.I) and l in text for l in map(str.strip, out.splitlines()))

def _foreign_command(runner, name):
    """A Node project that installs no command, so one with its name comes from another package."""
    return runner.run('cd "$HOME/project" && [ -f package.json ] && ! grep -q \'"bin"\' package.json')[0] == 0

def _untestable(step, cmd, out, tool, installed, text=""):
    """Why a failure of the project's own command says nothing about the README. Empty if it does."""
    name = _missing(tool, out)
    if name:
        return "" if installed else f"This step needs {name} itself, and I found no install step I could run first. Not tested."
    if re.search(r"self-dependencies are not permitted|Refusing to install package with name", out):
        return "This adds the project to a project of your own, and I am standing inside the project itself. Not tested."
    if _too_small(out):
        return "This step ran out of memory on my small computer, which says nothing about the README. Not tested."
    if _shown(out, text):
        return "The README shows this same error, so it looks like part of the example. Not tested."
    if re.search(r"--target[ =]\S*musl", cmd) and re.search(r"musl-gcc|exit status: 77|C compiler cannot create", out):
        return "This step builds for another platform and needs a compiler I don't have. Not tested."
    lost = re.search(r"(?:gpg: can't open|dpkg: error: cannot access archive) '([^']+)': No such file", out)
    if lost and lost.group(1) in cmd and not re.search(r"\b(wget|curl)\b", cmd):
        return f"This step uses {lost.group(1)}, a file you download yourself. Not tested."
    example = EXAMPLES.search(step.heading)
    for f in re.findall(r"(?<!<)<[ \t]*([\w./-]+)", cmd):
        if (example or R.DOCKER.search(cmd)) and f"{f}: No such file or directory" in out:
            return f"This step reads {f}, a file of your own. Not tested."
    if R.uses(cmd, tool) and not step.installs or R.borrows(cmd, tool):
        return "This looks like an example of using the tool, with files or commands of your own. Not tested."
    return ""

def _prepare(step, cmd):
    """What a person does without being told: save the file shown above, and use sudo for apt."""
    notes, before = [], ""
    if step.saves:
        name, text = step.saves
        q = shlex.quote(name)
        before = f"[ -e {q} ] || printf %s {shlex.quote(text)} > {q}\n"
        notes.append(f"(If {name} was missing, I first saved the example shown above under that name.)")
    sudo = BARE_APT.sub(r"\1sudo ", cmd)
    if sudo != cmd:
        notes.append("(I ran apt with sudo.)")
    return before + sudo, "".join(n + "\n" for n in notes)

NEWER_UV = ('curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; '
            'export PATH="$HOME/.local/bin:$PATH"; hash -r; uv --version')

def attempt(source, runner_factory, overrides=None, on_step=lambda r: None):
    """One clean machine: clone, then paste each step until one breaks."""
    began = time.monotonic()
    runner = runner_factory()
    save, rewind, rewound = getattr(runner, "save", None), getattr(runner, "rewind", None), False
    try:
        code, out = runner.run(f"git clone --depth 1 {shlex.quote(source)} \"$HOME/project\"\ncd \"$HOME/project\"")
        if code:
            return {"status": "no-clone", "output": out, "results": [], "readme": ""}
        # Prefer README.md over README-zh.md and friends. First line of output is the file's name.
        code, text = runner.run('cd "$HOME/project"\nf=$(ls | grep -ixm1 "readme\\.md" || ls | grep -im1 "^readme" || :)\n'
                                'for d in .github docs; do [ -n "$f" ] || f=$(ls -d $d/* 2>/dev/null | grep -im1 "/readme\\.md$" || :); done\n'
                                'printf "%s\\n" "$f"\nhead -c 40000 "$f"', keep=41000)
        path, _, text = text.partition("\n")
        if code or not text.strip():
            return {"status": "no-readme", "output": text, "results": [], "readme": ""}
        tool, installed = own_names(source), False
        steps, results, status = R.steps(text, tool=tool), [], "assembled"
        if any("apt" in s.code for s in steps) and hasattr(runner, "answer_apt"):
            runner.answer_apt()
        for s in steps:
            cmd = (overrides or {}).get(s.n, s.code)
            r = {"n": s.n, "heading": s.heading, "code": cmd}
            if s.skip:
                r.update(state="skipped", output=s.skip)
            elif s.needs_human and s.n not in (overrides or {}):
                r.update(state="needs-you", output="This step has a blank for you to fill in, so I stopped here.")
                status = "needs-you"
            elif s.cant_judge and s.n not in (overrides or {}):
                r.update(state="cant-judge", output="This step waits for a person to type, so I can't judge it.")
                status = "cant-judge"
            else:
                # A suggested fix must not lose a failure inside a pipe.
                full, note = _prepare(s, cmd)
                saved = save() if save and s.n not in (overrides or {}) else None
                started, prepared = time.monotonic(), []
                rc, out = runner.run("set -o pipefail\n" + full if s.n in (overrides or {}) else full)
                hint = R.inline_install(text, tool) if rc and not installed and _missing(tool, out) else None
                if hint and runner.run(hint)[0] == 0:  # the README says it in a sentence, not in a block
                    installed = True
                    prepared.append(hint)
                    note += f"(The README says {hint}, so I ran that first.)\n"
                    rc, out = runner.run(full)
                lost = LOST.search(out) if rc and not installed else None
                if lost and lost.group(1) not in R.COMMANDS | tool and _is_own_command(runner, lost.group(1)):
                    tool.add(lost.group(1))
                other = _other_way(s, cmd, out, installed or any(
                    x.installs and not x.skip for x in steps[steps.index(s) + 1:])) if rc and s.n not in (overrides or {}) else ""
                if other:
                    r.update(state="skipped", output=other)
                    results.append(r)
                    on_step(r)
                    continue
                # Exit 124 is our timeout. The process is gone, so later steps cannot be judged.
                if rc and "Required uv version" in out and s.n not in (overrides or {}):
                    # A newcomer who installs uv today gets the newest one. Mine is older, so I do the same.
                    if runner.run(NEWER_UV)[0] == 0:
                        prepared.append(NEWER_UV)
                        note += "(This project wants a newer uv than mine, so I installed the newest one first.)\n"
                        rc, out = runner.run(full)
                state = "ok" if rc == 0 else "still-running" if rc == 124 else "broken"
                lacks = _needs_env(out) if state == "broken" and s.n not in (overrides or {}) else ""
                if lacks:
                    state, note = "needs-env", note + lacks + " That is not the README's mistake. Not tested.\n"
                if state == "broken" and _not_the_readmes_fault(cmd, out):
                    state = "cant-judge"
                why = _untestable(s, cmd, out, tool, installed, text) if state == "broken" and s.n not in (overrides or {}) else ""
                own = _missing(own_names(source), out) if state == "broken" and not why and s.n not in (overrides or {}) else ""
                if own and "command not found" in out and _foreign_command(runner, own):
                    why = f"This project installs no {own} command, so it comes from another package. Not tested."
                if why:
                    state, note = "cant-judge", why + "\n"
                r["secs"] = round(time.monotonic() - started, 1)
                if state == "broken" and rewound:
                    state, note = "cant-judge", "I had to rewind this computer earlier, so I won't blame this step on the README.\n"
                # Before blaming a README: put the computer back to just before the step, and try it once more.
                if state == "broken" and saved and r["secs"] < 60:
                    back = rewind(saved)
                    # The rewind undid my own preparation too. Without it the second try would be unfair.
                    try:
                        if back and not all(runner.run(p)[0] == 0 for p in prepared):
                            state, note = "cant-judge", "I rewound this computer and could not prepare it again, so I won't blame the README.\n"
                        elif back:
                            again, said = runner.run(full)
                            r["rewound"] = {"secs": back, "worked": again == 0}
                            if again == 0:
                                rc, out, state, rewound = again, said, "ok", True
                                note += "(It failed once. I rewound the computer to just before this step, and then it worked.)\n"
                            else:
                                note += f"(I rewound the computer to just before this step in {back} s and tried again. It failed again.)\n"
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:  # what we already saw still stands
                        print("lost the computer on the second try:", repr(e)[:200])
                        note += "(I rewound the computer to try again, but lost contact with it. This is from the first try.)\n"
                installed = installed or (s.installs and state == "ok")
                r.update(state=state, output=note + out[-1500:], exit=rc)
                if state != "ok":
                    status = r["state"]
            results.append(r)
            on_step(r)
            if status != "assembled":
                break
        if not steps:
            status = "no-steps"
        return {"status": status, "results": results, "readme": text, "readme_path": path,
                "machine": getattr(runner, "facts", {}), "secs": round(time.monotonic() - began, 1)}
    finally:
        runner.close()

def patch(text, n, old, new):
    fixed = R.rewrite(text, n, old, new)
    if fixed is None:
        return None
    return "".join(difflib.unified_diff(text.splitlines(True), fixed.splitlines(True), "a/README.md", "b/README.md"))

def assemble(source, runner_factory, suggest=elf.suggest, on_step=lambda r: None, tries=2):
    first = attempt(source, runner_factory, on_step=on_step)
    report = {"first": first, "fix": None}
    if first["status"] != "broken":
        return report
    bad, fixes, last = first["results"][-1], {}, first
    for _ in range(tries):
        try:
            new = suggest(first["readme"], bad["code"], last["results"][-1]["output"])
            if not new or new == bad["code"] or not elf.honest(bad["code"], new):
                report["no_fix"] = "none"
                continue
            fixes = {bad["n"]: new}
            last = attempt(source, runner_factory, overrides=fixes)  # a second, untouched machine
        except elf.NoAnswer:
            report["no_fix"] = "slow"
            break
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
            print("could not try a fix:", repr(e))  # still report what broke
            break
        state = {r["n"]: r["state"] for r in last["results"]}.get(bad["n"])
        if state == "ok":
            report["fix"] = {"step": bad["n"], "code": new, "verified": repair.is_repair(bad["code"], new, first["readme"]),
                             "then": last["status"], "secs": last.get("secs"), "machine": last.get("machine"), "diff": patch(first["readme"], bad["n"], bad["code"], new)}
            break
        if not last["results"]:
            break
    return report
