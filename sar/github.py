"""Open the verified fix as a pull request, through the GitHub Sprites connector."""
import base64, json, os, secrets, urllib.parse, urllib.request
from . import readme as R

def open_pr(repo_url, n, old_code, new_code, path):
    base = os.environ["GITHUB_BASE"].rstrip("/")
    repo = repo_url.removeprefix("https://github.com/")

    def call(method, path, body=None):
        req = urllib.request.Request(f"{base}/repos/{repo}{path}", json.dumps(body).encode() if body else None,
                                     {"Content-Type": "application/json", "Accept": "application/vnd.github+json"},
                                     method=method)
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    default = call("GET", "")["default_branch"]
    readme = call("GET", "/contents/" + urllib.parse.quote(path))  # the file that was tested
    text = base64.b64decode(readme["content"]).decode()
    crlf = "\r\n" in text
    fixed = R.rewrite(text.replace("\r\n", "\n"), n, old_code, new_code)
    if fixed is None:
        raise ValueError("the README changed since it was tested")
    if crlf:
        fixed = fixed.replace("\n", "\r\n")
    branch = "some-assembly-" + secrets.token_hex(3)
    sha = call("GET", f"/git/ref/heads/{default}")["object"]["sha"]
    call("POST", "/git/refs", {"ref": "refs/heads/" + branch, "sha": sha})
    call("PUT", "/contents/" + readme["path"], {
        "message": "Fix a README step that fails on a clean machine", "branch": branch, "sha": readme["sha"],
        "content": base64.b64encode(fixed.encode()).decode()})
    return call("POST", "/pulls", {
        "title": "Fix a README step that fails on a clean machine", "head": branch, "base": default,
        "body": "An elf pasted the README into a brand-new machine. One step broke; this change got past it on a "
                "second clean machine. Please read it before merging."})["html_url"]
