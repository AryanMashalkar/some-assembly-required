"""May a suggestion that passed be called "verified"? Only if it is visibly the same step, repaired.

A positive rule: every original command is still run, in order, with at most small path, name or flag
corrections, and the only additions are recognised setup commands before them. Everything else is unproven.
"""
import re
from .readme import COMMANDS

TOKEN = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*"|&&|\|\||[;&|<>()]+|(?:\\.|[^\s'";&|<>()])+""")
OPERATOR = set(";&|<>()")
# Words that change what an exit code means.
CONTROL = set("if then else elif fi while until for do done case esac select function coproc time ! { } "
              "exit return trap eval set shopt alias unalias builtin command exec enable".split())
ADDABLE_FLAGS = {"-y", "--yes", "--user", "--break-system-packages", "--legacy-peer-deps"}
HOLLOW_FLAGS = {"--help", "--version", "--dry-run", "--ignore-errors", "--if-present", "--exit-zero"}
SETUP = re.compile(
    r"(sudo )?(apt|apt-get) (-\S+ )*(update|install)\b|(sudo )?(pip3?|pipx) install\b|python3? -m (pip install|venv)\b|"
    r"(sudo )?npm (ci|install|i)\b|(yarn|pnpm|bundle|composer) install\b|(cargo|gem|go) install\b|go mod download\b|"
    r"uv (sync|venv|pip install)\b|corepack enable\b|(source|\.) \S*bin/activate$|cd [^-\s]\S*$|mkdir (-p )?[^-\s]|"
    r"chmod \+x \S")
# Variables that can turn a later command into a no-op.
RISKY_VAR = re.compile(r"SHELLOPTS|BASHOPTS|BASH_ENV|PROMPT_COMMAND|PS4|PATH|PIP_\w+|(?i:npm_config)\w*|\w*(FLAGS|OPTS|OPTIONS)")

def commands(code):
    """Token lists, one per command (split at newlines and &&). None if it is not plain enough to read."""
    out = []
    for line in code.replace("\\\n", " ").split("\n"):
        if TOKEN.sub("", line).strip():  # an unclosed quote or a trailing backslash
            return None
        current = []
        for t in TOKEN.findall(line) + ["&&"]:
            if t.startswith("#"):
                break
            if t == "&&":
                if current:
                    out.append(current)
                current = []
            elif t in (";", "||", "&") or t in CONTROL:
                return None
            else:
                current.append(t)
        if current and current not in out[-1:]:
            out.append(current)
    return out

def _distance(a, b):
    """Edits between two words; swapping neighbours counts as one."""
    d = {(i, -1): i + 1 for i in range(-1, len(a))} | {(-1, j): j + 1 for j in range(-1, len(b))}
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (x != y))
            if i and j and x == b[j - 1] and a[i - 1] == y:
                d[i, j] = min(d[i, j], d[i - 2, j - 2] + 1)
    return d[len(a) - 1, len(b) - 1]

def _close(a, b):
    n = _distance(a, b)
    return n <= 2 and n * 3 <= max(len(a), len(b))

def _word(a, b, program):
    if a == b:
        return True
    if not (a.startswith("-") or program or set(a + b) & set("./")):
        return False  # plain words are subcommands and names: install is not uninstall
    if any(c in a + b for c in "$`'\"") or set(a + b) & OPERATOR or a.isdigit():
        return False
    if a.startswith("-") or b.startswith("-"):
        return a.startswith("--") and b.startswith("--") and b not in HOLLOW_FLAGS and _close(a, b)
    a, b = a.removeprefix("./"), b.removeprefix("./")
    if a == b:
        return True
    name = b.rsplit("/", 1)[-1]
    if name in ("true", "false", "help", "version", ":") or (program and name in ("test", "echo", "ls")):
        return False
    if program and a in COMMANDS:  # a real program may only gain a version: python -> python3
        return b.startswith(a) and b[len(a):].isdigit()
    if "://" in a + b and a.split("/")[:3] != b.split("/")[:3]:
        return False  # a download from another host is not a spelling correction
    moved = "/" in a + b and "://" not in a + b and a.rsplit("/", 1)[-1] == name
    return moved or _close(a, b)

def _same(old, new):
    if new[:1] == ["sudo"] and old[:1] != ["sudo"]:
        new = new[1:]
    extra = ADDABLE_FLAGS | ({"-p"} if old[0] == "mkdir" else set())
    new = [t for t in new if t in old or t not in extra]
    return len(old) == len(new) and all(_word(a, b, i == 0) for i, (a, b) in enumerate(zip(old, new)))

def _setup(cmd, named):
    if any(set(t) <= OPERATOR or "$(" in t or "`" in t for t in cmd):
        return False
    if cmd[0] == "export":
        pairs = [re.fullmatch(r"([A-Za-z_]\w*)=.*", t) for t in cmd[1:]]
        # A quoted value arrives as its own token: NAME= "a b"
        pairs = [p for p, t in zip(pairs, cmd[1:]) if t[0] not in "'\""]
        return bool(pairs) and all(p and not RISKY_VAR.fullmatch(p.group(1)) for p in pairs)
    if not SETUP.match(" ".join(cmd)):
        return False
    if cmd[0] == "cd":
        target = cmd[1]
        return not target.startswith(("/", "~")) and ".." not in target and "$" not in target and target in named
    words = cmd[1:] if cmd[0] == "sudo" else cmd
    verbs = [i for i, t in enumerate(words) if t in ("install", "i", "ci", "add")]
    # Anything installed must already be named in the README, or an injected one could add its own package.
    return not verbs or all(t in named or t in ADDABLE_FLAGS | {".", "-r", "-e", "-U", "-q", "--upgrade"}
                            for t in words[verbs[0] + 1:])

def is_repair(old, new, readme=""):
    named = set(re.findall(r"[\w@.+-]+(?:/[\w@.+-]+)*", readme)) | set(re.findall(r"[\w@.+-]+(?:/[\w@.+-]+)*", old))
    named |= {w.rstrip(".") for w in named}
    before, after = commands(old), commands(new)
    if not before or not after or before == after:
        return False
    i, last = 0, False
    for cmd in after:
        last = i < len(before) and _same(before[i], cmd)
        if last:
            i += 1
        elif not _setup(cmd, named):
            return False
    return i == len(before) and last  # nothing may follow the original commands
