"""Turn a README into the ordered shell steps a newcomer on Linux would paste."""
import re
from dataclasses import dataclass

SHELL = {"bash", "sh", "shell", "console", "zsh", "shellsession"}
TRANSCRIPT = {"console", "shellsession"}
# What an untagged block must start with to count as commands and not as sample output.
COMMANDS = set("""git npm npx pnpm yarn bun node deno pip pip3 pipx python python3 uv poetry pytest cargo rustup go make
cmake docker docker-compose cd mkdir touch cp mv rm ln ls cat echo chmod pwd curl wget tar unzip apt apt-get sudo export
source . set env sh bash gh fly flyctl sprite ruby gem bundle rails java mvn gradle dotnet php composer terraform
kubectl""".split())
OTHER_OS = re.compile(r"\b(mac ?os|os ?x|mac|windows|powershell|homebrew|winget|chocolatey)\b", re.I)
LINUX = re.compile(r"\b(linux|ubuntu|debian|unix|wsl)\b", re.I)
OTHER_OS_COMMAND = re.compile(r"^\s*(\$ )?(sudo )?(brew|port|winget|choco|scoop|iwr|irm|Set-ExecutionPolicy)\s|^\s*(\$env:|PS[ >])", re.M)
# Our runners are Ubuntu.
OTHER_DISTRO = re.compile(r"\b(fedora|alpine|arch|manjaro|nixos|nix|void|gentoo|open ?suse|centos|rhel|red ?hat|freebsd|openbsd|"
                          r"netbsd|termux|exherbo|funtoo)\b", re.I)
UBUNTU = re.compile(r"\b(ubuntu|debian|apt)\b", re.I)
OTHER_DISTRO_COMMAND = re.compile(r"^\s*(\$ )?(sudo )?(dnf|yum|pacman|yay|paru|apk|zypper|emerge|xbps-install|nix-env|nix|guix|eopkg|pkg|"
                                  r"pkgin|pkg_add|cave) ", re.M)
# We type into bash. The same step for another shell is not for us.
OTHER_SHELL_COMMAND = re.compile(r"--(zsh|fish|nushell|powershell)\b|\.zshrc\b|config\.fish\b|\|\s*source\s*$", re.M)
OTHER_SHELL = re.compile(r"(for |in |with )?(zsh|fish|nushell|elvish|xonsh|tcsh)( shell)?", re.I)
# An install command written inside a sentence, such as `pip install black`.
INLINE_INSTALL = re.compile(r"(?<!`)`((?:pip3?|pipx|uv tool|npm|cargo|gem) install (?:-{1,2}[\w-]+ )*([@\w./-]+)(?:\[[\w,-]+\])?)`(?!`)")
INSTALL = re.compile(r"\binstall(ation|ing)?\b", re.I)
# "python hello.py": the file may be one the README shows and expects the reader to save.
RUNS_FILE = re.compile(r"^[ \t]*(?:python3?|node|ruby|php|perl|deno run|bun run|bun|go run|tsx|ts-node|Rscript)[ \t]+"
                       r"([\w-][\w.-]*\.(\w+))(?![\w./-])", re.M)
SOURCE = {"py": {"python", "py", "python3"}, "js": {"javascript", "js", "node"}, "mjs": {"javascript", "js", "mjs"},
          "ts": {"typescript", "ts"}, "rb": {"ruby", "rb"}, "php": {"php"}, "pl": {"perl"}, "go": {"go", "golang"}, "r": {"r"}}
# Headings that name one way of installing among several.
METHOD = re.compile(r"((install(ation|ing)?|run(ning)?|set ?up|build(ing)?)\s+)?((with|using|via|from|through|on)\s+)?"
                    r"(npm|npx|yarn|pnpm|bun|pip|pipx|poetry|uv|conda|cargo|apt|docker([ -]compose)?|source|"
                    r"(pre-?built )?binar(y|ies))(\s+\(.*\))?|(option|method)\s+\w+\b.*|on\s+(ubuntu|debian|linux)(\s+linux)?(\s+\(.*\))?", re.I)
OR = re.compile(r"(or|alternatively)\b", re.I)
# Steps that wait for a person. There is nobody at our keyboard.
INTERACTIVE = re.compile(
    r"(?:^|;|&&|\bthen|\bdo)[ \t]*(?:read|select)(?![\w.=/-])(?![^\n]*<)|"
    r"(?:^|;|&&)[ \t]*(?:sudo )?(?:(?:gh|fly|flyctl) auth (?:login|signup)|(?:docker|npm|sprite|fly|flyctl) login|aws configure|"
    r"(?:vi|vim|nano|emacs) |npm init[ \t]*$)", re.M)
DOCKER = re.compile(r"(?:^|[;&|(])[ \t]*(?:sudo )?(?:docker|docker-compose|podman)(?![\w.=/])", re.M)
# Blanks a human must fill in. We report these instead of guessing. HTML tags are not blanks.
PLACEHOLDERS = (
    re.compile(r"<(?!(?:div|span|br|hr|html|head|body|h[1-6]|ul|ol|li|table|tr|td|th|script|style|svg|pre|em|strong)>)"
               r"[A-Za-z](?:[\w .\-/]*[\w.\-/])?>", re.I),
    re.compile(r"\byour[_-][\w-]+|\bsk-\.\.\.|xxxx|/path/to\b", re.I),
    re.compile(r"(?<![\w$'\"{])\{[a-z]+(?:[_ -][a-z]+)+\}"),
    re.compile(r"(?<![\w${])(YOUR_?)?USER_?NAME\b(?!=)"),
    re.compile(r"^(?!\s*(echo|printf)\b).*(?<![^\s=\"'])\.\.\.(?![^\s\"'])"),
)
FENCE = re.compile(r"^([ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?)(`{3,}|~{3,})[ \t]*([^`]*)$")

@dataclass
class Step:
    n: int
    heading: str
    code: str
    needs_human: bool = False
    src: tuple = ()  # README line number of each line in code
    indent: str = ""
    transcript: bool = False
    cant_judge: bool = False  # waits for a person
    skip: str = ""  # why this step is left out
    saves: tuple = ()  # (name, text) of a file the README shows above and this step runs
    installs: bool = False  # in an installation section

def _blocks(lines):
    """Yield (headings, label, lang, indent, [(line number, text)]) for every fenced block a reader can see."""
    heads, label, fence, comment = {}, "", None, False
    for i, line in enumerate(lines):
        if fence:
            indent, mark, lang, body = fence
            s = line.strip()
            if s.startswith(mark) and not s.strip(mark[0]):
                yield dict(heads), label, lang, indent, body
                fence, label = None, ""
            else:
                body.append((i, line[min(len(indent), len(line) - len(line.lstrip())):].rstrip()))
            continue
        if comment:
            if "-->" not in line:
                continue
            line, comment = line.split("-->", 1)[1], False
        line = re.sub(r"<!--.*?-->", "", line)
        if "<!--" in re.sub(r"(`+)[^`]*\1", "", line):
            line, comment = line[:line.find("<!--")], True
        m = FENCE.match(line)
        h = re.match(r"(#{1,6})\s+(.+)$", line)
        if m:
            lang = (m.group(3).split() or [""])[0].strip("{}.").lower()
            fence = (" " * len(m.group(1)), m.group(2), lang, [])
        elif h:
            level = len(h.group(1))
            heads = {k: v for k, v in heads.items() if k < level}
            heads[level], label = h.group(2).strip(), ""
        elif line.strip():
            label = line.strip()

def _commands(lang, body):
    """The (line number, command) pairs a person would type from one block, and whether it is a transcript."""
    meaningful = [t.strip() for _, t in body if t.strip() and not t.strip().startswith("#")]
    if meaningful and re.match(r"> [a-z]", meaningful[0]) and lang not in TRANSCRIPT:  # "> " as the prompt
        body = [(i, re.sub(r"^(\s*)> ", r"\1$ ", t)) for i, t in body]
        meaningful = [re.sub(r"^> ", "$ ", t) for t in meaningful]
    prompted = any(t.startswith("$ ") for t in meaningful)
    if not meaningful or (lang in TRANSCRIPT and not prompted):
        return [], False
    if prompted and (lang in TRANSCRIPT or meaningful[0].startswith("$ ")):
        out, cont, end = [], False, None
        for i, line in body:
            s = line.lstrip()
            if end:  # inside a heredoc everything is typed, even lines starting with "$ "
                text = s[2:] if s.startswith("> ") else line
                if text.strip() == end:
                    end = None
            elif s.startswith("$ "):
                text = s[2:]
            elif cont:
                text = s[2:] if s.startswith("> ") else s
            else:
                continue
            out.append((i, text))
            cont = text.endswith("\\")
            here = re.search(r"(?<!<)<<(?!<)-?\s*[\"']?(\w+)", text)
            end = end or (here and here.group(1))
        return out, True
    if not lang:
        words = meaningful[0].split()
        known = words[0] in COMMANDS or words[0].startswith("./") or re.match(r"[A-Z_][A-Z0-9_]*=", words[0])
        if not known or words[1:2] in (["ERR!"], ["WARN"]):
            return [], False
    out = [(i, t) for i, t in body if not re.fullmatch(r"\s*v?\d+(\.\d+)+\s*", t)]  # a bare version is sample output
    while out and not out[0][1].strip():
        out.pop(0)
    while out and not out[-1][1].strip():
        out.pop()
    if not out:
        return [], False
    out[0] = (out[0][0], out[0][1].lstrip())
    return out, False

def _generic(line, m):
    """List<String> is a type, not a blank."""
    return (line[m.start() - 1:m.start()].isalnum()
            and re.fullmatch(r"<([A-Z]|[A-Z][a-z]\w*|int|str|string|number|bool|boolean)>", m.group()) is not None)

def _needs_human(code):
    return any(not (m.group().startswith("<") and _generic(line, m))
               for line in code.split("\n") if not line.lstrip().startswith("#")
               for p in PLACEHOLDERS for m in p.finditer(line))

def _plain(text):
    return re.sub(r"<[^>]*>|[*_`:]|[^\w\s()./-]", " ", text).strip(" .-")

def _method(heads, label):
    """(where, name) if this block sits under a heading or label that names one way to install."""
    name = OR.sub("", _plain(label), count=1).strip()
    if METHOD.fullmatch(name):
        return tuple(sorted(heads.items())), name
    for level in sorted(heads, reverse=True):
        name = _plain(heads[level])
        if level > 1 and METHOD.fullmatch(name):
            return tuple(sorted((k, v) for k, v in heads.items() if k < level)), name
    return None

def _choose(found):
    """Alternative ways to install are not a sequence: follow one (not Docker if possible), mark the rest."""
    groups = {}
    for step, method, _, _ in found:
        if method:
            groups.setdefault(method[0], {}).setdefault(method[1], []).append(step)
    for names in groups.values():
        if len(names) > 1:
            pick = next((n for n in names if "docker" not in n.lower()), next(iter(names)))
            for name, others in names.items():
                if name != pick:
                    for step in others:
                        step.skip = f"Skipped: another way to do this. I followed \"{pick}\"."
    for (_, _, _, before), (step, method, label, heads) in zip(found, found[1:]):
        # "Or:" / "Alternatively," right after another block of the same section
        named = METHOD.fullmatch(OR.sub("", _plain(label), count=1).strip())  # then the groups above decided
        if (not method or not named or len(groups[method[0]]) == 1) and OR.match(_plain(label)) and heads == before:
            step.skip = "Skipped: an alternative to the step before."

def _shown_file(code, shown, heads):
    """The file this command runs, if the same section showed its text and nobody else's could be meant."""
    m = RUNS_FILE.search(code)
    if not m or m.group(2).lower() not in SOURCE:
        return ()
    texts = [(label, text) for h, label, lang, text in shown if h == heads and lang in SOURCE[m.group(2).lower()]]
    named = [t for label, t in texts if m.group(1) in label]
    texts = named or [t for _, t in texts]
    return (m.group(1), texts[0]) if len(texts) == 1 else ()

def inline_install(readme, tool):
    """The command a sentence of the README gives for installing this very tool, or None."""
    return next((m.group(1) for m in INLINE_INSTALL.finditer(readme) if m.group(2).lower() in tool), None)

def uses(code, tool):
    """Does a line of this step start with the project's own command?"""
    return any(re.match(r"\s*" + re.escape(t) + r"(?![\w./-])", line) for line in code.split("\n") for t in tool)

def borrows(code, tool):
    """Does a line run the project's own tool without installing it, as in "uvx ruff check"?"""
    return any(re.search(r"(?m)^\s*(?:uvx|npx|bunx|pipx run|pnpm dlx|uv tool run)\s+(?:-\S+\s+)*" + re.escape(t) + r"(?:@[\w.^~-]+)?(?=\s+\w)", code)
               for t in tool)

def steps(readme, limit=15, tool=()):
    """In README order, except that installation goes before the first use of the project's own command."""
    out, found, shown = [], [], []
    for heads, label, lang, indent, body in _blocks(readme.replace("\r\n", "\n").split("\n")):
        if lang and lang not in SHELL:
            shown.append((heads, label, lang, "\n".join(t for _, t in body) + "\n"))
            continue
        context = [v for k, v in heads.items() if k > 1]
        if len(label) < 80 and (label.endswith(":") or label.startswith("**") or "<summary>" in label):
            context.append(label)
        if any(OTHER_OS.search(c) and not LINUX.search(c) for c in context):
            continue
        if any(OTHER_DISTRO.search(c) and not UBUNTU.search(c) for c in context):
            continue
        pairs, transcript = _commands(lang, body)
        code = "\n".join(t for _, t in pairs)
        if not code or OTHER_OS_COMMAND.search(code) or OTHER_DISTRO_COMMAND.search(code):
            continue
        if OTHER_SHELL_COMMAND.search(code) or any(OTHER_SHELL.fullmatch(_plain(c)) for c in (*context, label)):
            continue
        heading = heads[max(heads)] if heads else ""
        out.append(Step(len(out) + 1, heading, code, _needs_human(code), tuple(i for i, _ in pairs), indent, transcript,
                        "<<" not in code and bool(INTERACTIVE.search(code)), saves=_shown_file(code, shown, heads),
                        installs=any(INSTALL.search(v) for k, v in heads.items() if k > 1)))
        found.append((out[-1], _method(heads, label), label, heads))
    _choose(found)  # before cutting off, so every alternative is seen
    first = next((i for i, s in enumerate(out) if uses(s.code, tool) and not s.installs), None)
    if first is not None:
        late = [s for s in out[first:] if s.installs]
        out = out[:first] + late + [s for s in out[first:] if not s.installs]
    return out[:limit]

def rewrite(readme, n, old, new):
    """Put new commands into step n's own block, never anywhere else. None if that step is no longer there."""
    step = next((s for s in steps(readme, limit=None) if s.n == n and s.code == old), None)
    if not step or new == old:
        return None
    lines = readme.split("\n")
    before, after = old.split("\n"), new.split("\n")
    if len(before) == len(after):  # keep prompts, indentation and sample output
        for i, a, b in zip(step.src, before, after):
            if a != b:
                lines[i] = (lines[i][:lines[i].rfind(a)] if a else step.indent) + b
    else:
        typed, cont = [], False
        for line in after:
            typed.append(step.indent + ("$ " if step.transcript and not cont else "") + line)
            cont = line.endswith("\\")
        lines[step.src[0]:step.src[-1] + 1] = typed
    return "\n".join(lines)
