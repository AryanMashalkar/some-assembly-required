"""Assemble a project from its README; if it breaks, fix it and prove the fix on a second clean machine."""
import difflib, re, shlex, subprocess
from . import elf, readme as R, repair

REPO = re.compile(r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?")

def check_url(url):
    m = REPO.fullmatch(url.strip())
    if not m or set(m.group(2)) <= {"."}:
        raise ValueError("Give me a link like https://github.com/owner/project")
    return f"https://github.com/{m.group(1)}/{m.group(2)}"

def _not_the_readmes_fault(cmd, out):
    """No Docker here, or a program asked a question nobody can answer."""
    if "EOFError: EOF when reading a line" in out:
        return True
    return bool(R.DOCKER.search(cmd) and re.search(
        r"(docker|docker-compose|podman): (command )?not found|Cannot connect to the Docker daemon|docker daemon socket", out))

EXAMPLES = re.compile(r"\b(usage|using|examples?|benchmarks?|how to use|quick ?start|features?|options?|commands?)\b", re.I)
BARE_APT = re.compile(r"^([ \t]*)(?=(?:apt|apt-get|dpkg)[ \t]+(?:-\S+[ \t]+)*(?:install|update|upgrade|-i)\b)", re.M)

def own_names(source):
    """What the project's own command or module is probably called."""
    name = re.sub(r"\.git$", "", source.rstrip("/")).rsplit("/", 1)[-1].lower()
    return {n for n in (name, name.replace("-", "_"), re.sub(r"[-_.](cli|py|js|rs)$", "", name)) if n}

def _untestable(step, cmd, out, tool, installed):
    """Why a failure of the project's own command says nothing about the README. Empty if it does."""
    names = "|".join(re.escape(t) for t in tool)
    missing = re.search(rf"(?:^|[\s:])({names}): (?:command )?not found|No module named '({names})'", out, re.I)
    if missing:
        name = missing.group(1) or missing.group(2)
        return "" if installed else f"This step needs {name} itself, and I found no install step I could run first. Not tested."
    if R.uses(cmd, tool) and not step.installs:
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

def attempt(source, runner_factory, overrides=None, on_step=lambda r: None):
    """One clean machine: clone, then paste each step until one breaks."""
    runner = runner_factory()
    try:
        code, out = runner.run(f"git clone --depth 1 {shlex.quote(source)} \"$HOME/project\"\ncd \"$HOME/project\"")
        if code:
            return {"status": "no-clone", "output": out, "results": [], "readme": ""}
        # Prefer README.md over README-zh.md and friends. First line of output is the file's name.
        code, text = runner.run('cd "$HOME/project"\nf=$(ls | grep -ixm1 "readme\\.md" || ls | grep -im1 "^readme")\n'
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
                rc, out = runner.run("set -o pipefail\n" + full if s.n in (overrides or {}) else full)
                # Exit 124 is our timeout. The process is gone, so later steps cannot be judged.
                state = "ok" if rc == 0 else "still-running" if rc == 124 else "broken"
                if state == "broken" and _not_the_readmes_fault(cmd, out):
                    state = "cant-judge"
                why = _untestable(s, cmd, out, tool, installed) if state == "broken" and s.n not in (overrides or {}) else ""
                if why:
                    state, note = "cant-judge", why + "\n"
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
        return {"status": status, "results": results, "readme": text, "readme_path": path}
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
                break
            fixes = {bad["n"]: new}
            last = attempt(source, runner_factory, overrides=fixes)  # a second, untouched machine
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
            print("could not try a fix:", repr(e))  # still report what broke
            break
        state = {r["n"]: r["state"] for r in last["results"]}.get(bad["n"])
        if state == "ok":
            report["fix"] = {"step": bad["n"], "code": new, "verified": repair.is_repair(bad["code"], new, first["readme"]),
                             "then": last["status"], "diff": patch(first["readme"], bad["n"], bad["code"], new)}
            break
        if not last["results"]:
            break
    return report
