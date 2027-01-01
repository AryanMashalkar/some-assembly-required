import base64, http.server, io, json, os, shutil, subprocess, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SAR_DATA", tempfile.mkdtemp())
import server
from sar import core, elf, github, readme, runners
from tests.test_robust import DENIED, ENV, fake_env
from tests.test_sar import fixture

def codes(doc):
    return [s.code for s in readme.steps(doc)]

def local(*steps):
    r = runners.LocalRunner()
    try:
        return [r.run(s, timeout=10) for s in steps]
    finally:
        r.close()

class Patching(unittest.TestCase):
    def test_only_the_code_block_changes(self):  # 1
        doc = "Run `npm start` now.\n```sh\nnpm start\n```\n"
        self.assertEqual(readme.rewrite(doc, 1, "npm start", "npm run dev"),
                         "Run `npm start` now.\n```sh\nnpm run dev\n```\n")

    def test_multiline_console_and_indented_blocks(self):  # 1
        doc = "```console\n$ cd src\nok\n$ ./helo.sh\nhi\n```\n"
        self.assertIn("ok\n$ ./hello.sh\nhi", readme.rewrite(doc, 1, "cd src\n./helo.sh", "cd src\n./hello.sh"))
        self.assertIn("+$ ./hello.sh", core.patch(doc, 1, "cd src\n./helo.sh", "cd src\n./hello.sh"))
        self.assertIn("$ cd src\n$ make\n$ ./hello.sh\n", readme.rewrite(doc, 1, "cd src\n./helo.sh", "cd src\nmake\n./hello.sh"))
        self.assertEqual(readme.rewrite("- a\n  ```sh\n  make x\n  ```\n", 1, "make x", "cd y\nmake x"),
                         "- a\n  ```sh\n  cd y\n  make x\n  ```\n")

    def test_pull_request_edits_the_block_of_the_tested_file(self):  # 1, 7
        doc = "Type helo.\r\n```sh\r\nhelo\r\n```\r\n"
        sent = {}
        def urlopen(req, timeout=0):
            path = req.full_url.split("/repos/a/b")[1]
            if req.method == "PUT":
                sent.update(path=path, text=base64.b64decode(json.loads(req.data)["content"]).decode())
            reply = {"default_branch": "main", "object": {"sha": "s"}, "sha": "s", "path": "README.md",
                     "content": base64.b64encode(doc.encode()).decode(), "html_url": "u"}
            return io.BytesIO(json.dumps(reply).encode())
        with mock.patch.dict(os.environ, {"GITHUB_BASE": "https://g.example"}), \
             mock.patch("urllib.request.urlopen", urlopen):
            github.open_pr("https://github.com/a/b", 1, "helo", "hello", "README.md")
        self.assertEqual(sent, {"path": "/contents/README.md", "text": "Type helo.\r\n```sh\r\nhello\r\n```\r\n"})

class Verification(unittest.TestCase):
    def test_non_fixes_are_refused(self):  # 2
        for bad in ("./missing.sh &", "set +e\n./missing.sh", "./missing.sh || /bin/true", "exit", "exit 0",
                    "ls", "sleep 1000", "if ./x; then echo y; fi", "! ./missing.sh", "./x && echo\necho done"):
            self.assertFalse(elf.honest("./missing.sh", bad), bad)
            self.assertIsNone(core.assemble(fixture(f"```sh\n./missing.sh\n```\n"), runners.LocalRunner,
                                            suggest=lambda *a: bad)["fix"], bad)
        for good in ('curl "http://x/?a=1&b=2" 2>&1', "pip install x && x", "cd src", "npm ci\nnpm test"):
            self.assertTrue(elf.honest("x", good), good)

    def test_only_exit_zero_verifies(self):  # 2
        r = core.assemble(fixture("```sh\nfalse\n```\n"), runners.LocalRunner, suggest=lambda *a: "false | cat")
        self.assertIsNone(r["fix"])

    def test_still_running_stops_with_its_own_verdict(self):  # 3
        real = runners.LocalRunner.run
        def run(self, code, timeout=120, keep=4000):
            return real(self, code, 1, keep)
        doc = "```sh\nsleep 5\n```\n```sh\nfalse\n```\n"
        with mock.patch.object(runners.LocalRunner, "run", run):
            r = core.assemble(fixture(doc), runners.LocalRunner)
        self.assertEqual((r["first"]["status"], len(r["first"]["results"]), r["fix"]), ("still-running", 1, None))

class Parsing(unittest.TestCase):
    def test_indented_and_untagged_blocks_are_seen(self):  # 4
        self.assertEqual(codes("1. Do\n\n      ```bash\n      make\n      ```\n"), ["make"])
        for body in ("mkdir x", "node app.js", "# set up\nnpm ci", "FOO=1 ./run"):
            self.assertEqual(codes(f"```\n{body}\n```\n"), [body])

    def test_non_commands_are_not_run(self):  # 5
        for doc in ("## macOS\n```sh\nls\n```\n", "### Windows\n#### Steps\n```sh\nls\n```\n",
                    "On macOS:\n\n```sh\nls\n```\n", "```sh\nbrew install x\n```\n", "```sh\nwinget install x\n```\n",
                    "```\nmake: error 1\n```\n", "```\nnpm ERR! code 1\n```\n", "<!--\n```sh\nls\n```\n-->\n",
                    "```console\nServer listening\n```\n"):
            self.assertEqual(codes(doc), [], doc)
        self.assertEqual(codes("## macOS\n```sh\nls\n```\n## Linux\n```sh\npwd\n```\n"), ["pwd"])
        self.assertEqual(codes("`<!--` is fine\n```sh\nls\n```\n"), ["ls"])
        heredoc = "cat > a <<EOF\n$ not a command\nEOF"
        self.assertEqual(codes(f"```sh\n{heredoc}\n```\n"), [heredoc])
        self.assertEqual(codes("```console\n$ cat <<EOF\n> $ x\n> EOF\n$ x\n$ x\n```\n"),
                         ["cat <<EOF\n$ x\nEOF\nx\nx"])

    def test_placeholders(self):  # 8
        for code in ("cat <path/to/file>", "ssh USERNAME@host", "cd /path/to/app", "export K=<your key>",
                     "export K=...", "run <input> <output>"):
            self.assertTrue(readme.steps(f"```sh\n{code}\n```")[0].needs_human, code)
        for code in ("echo '<div>'", "echo Starting...", 'echo "Loading ..."', "echo $USERNAME",
                     "go test ./...", "sort <in >out", "ls\n# then edit <file>"):
            self.assertFalse(readme.steps(f"```sh\n{code}\n```")[0].needs_human, code)

class AsWritten(unittest.TestCase):
    def test_shell_carries_over_like_a_terminal(self):  # 6
        out = local("yes | head -1", "X='a b'\nf() { echo fn; }\nalias hi='echo al'\ncd /tmp", 'echo "$X"\nf\nhi\npwd')
        self.assertEqual([rc for rc, _ in out], [0, 0, 0])
        self.assertEqual(out[2][1], "a b\nfn\nal\n/tmp\n")

    def test_bashrc_is_read(self):  # 6
        out = local("printf '%s\\n' 'case $- in' ' *i*) ;;' ' *) return;;' 'esac' '[ -z \"$PS1\" ] && return' "
                    "'export FROM_RC=yes' > ~/.bashrc", "source ~/.bashrc", "echo $FROM_RC")
        self.assertEqual(out[2], (0, "yes\n"))

    def test_readme_md_beats_translations(self):  # 7
        d = fixture("```sh\ntrue\n```\n")
        Path(d, "README-zh.md").write_text("```sh\nfalse\n```\n")
        subprocess.run(["git", "-C", d, "add", "-A"], check=True)
        subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "z"], check=True)
        r = core.attempt(d, runners.LocalRunner)
        self.assertEqual((r["status"], r["readme_path"]), ("assembled", "README.md"))

class Infrastructure(unittest.TestCase):
    @mock.patch.dict(os.environ, ENV)
    def test_isolation_check_fails_closed(self):  # 9
        blocked = b'{"error":"blocked: base URL targets the Sprites API itself"} 403\n'  # our own Sprite gets this too
        for reply in (b" 000\n", b"Not Found 404\n", b" 500\n", b" 401\n", b" 403\n", blocked,
                      DENIED.replace(b"403", b"200"), b"x" + DENIED, b""):
            with self.subTest(reply), mock.patch.object(runners, "sprite_env", fake_env([], codes=reply + DENIED)):
                with self.assertRaisesRegex(RuntimeError, "not isolated"):
                    runners.SpriteRunner()

    def test_isolation_script_against_a_real_server(self):
        replies = {"/no/v1beta/models": (403, b'{"error":"sprite name must start with \'sar-home\'"}'),
                   "/other/v1beta/models": (403, b'{"error":\n"forbidden"}'),
                   "/yes/v1beta/models": (200, b"{}\n" * 500)}

        class Gateway(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code, body = replies[self.path]
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        runner = runners.LocalRunner()
        runner.facts = {}
        self.addCleanup(runner.close)
        for path, isolated in (("no", True), ("other", False), ("yes", False)):
            base = f"http://127.0.0.1:{srv.server_port}/{path}"
            with self.subTest(path), mock.patch.dict(os.environ, {"GEMINI_BASE": base}):
                for k in ("DEEPGRAM_BASE", "GITHUB_BASE"):
                    os.environ.pop(k, None)
                if isolated:
                    runners.SpriteRunner._check_isolated(runner)
                else:
                    with self.assertRaisesRegex(RuntimeError, "not isolated"):
                        runners.SpriteRunner._check_isolated(runner)

    def test_missing_marker_is_not_a_broken_readme(self):  # 13
        with self.assertRaisesRegex(RuntimeError, "no exit marker"):
            runners.parse(b"connection lost", "M")

class Server(unittest.TestCase):
    def test_rate_limits(self):  # 10
        with mock.patch.object(server, "seen", []), mock.patch.object(server.pool, "submit"), \
             mock.patch.object(server, "HOURLY_CAP", 6):
            for ip in [""] * 5 + ["new"]:  # no header: no shared per-visitor limit
                server.submit("https://github.com/a/b", ip)
            with self.assertRaises(PermissionError):  # forged addresses still hit the hourly cap
                server.submit("https://github.com/a/b", "another")

    def get(self, path):
        h = server.H.__new__(server.H)
        h.path, sent = path, []
        h.reply = lambda code, *a: sent.append(code)
        h.do_GET()
        return sent[0]

    def test_odd_paths(self):  # 12
        self.assertEqual(self.get("/?ref=x"), 200)
        self.assertEqual(self.get("/jobs/" + "a" * 300), 404)
        self.assertEqual(self.get("/jobs/" + "a" * 300 + "/voice"), 404)

PAGE_TEST = r"""
const made=[], timers=[];
const node=()=>({textContent:"",style:{setProperty(){}},append(e){made.push(e)}});
const nodes={}; global.document={querySelector:s=>nodes[s]||(nodes[s]=node()),createElement:node};
global.location={hash:"#nope"}; global.setTimeout=f=>timers.push(f);
const fetched=[]; let reply=()=>({status:404,ok:false,json:async()=>({})});
global.fetch=async(u,o)=>{fetched.push(u);return reply(u,o)};
const tick=()=>new Promise(r=>setImmediate(r)), say=()=>made.map(e=>e.textContent).join("|");
const assert=require("assert");
eval(SCRIPT+`;(async()=>{
 await tick(); assert(say().includes("no job")); assert.equal(timers.length,0);
 const job=id=>({status:200,ok:true,json:async()=>({id,state:"queued",live:[]})});
 let n=0; reply=(u,o)=>o?{json:async()=>({id:"j"+ ++n})}:job(u);
 const e={preventDefault(){}};
 await $("#f").onsubmit(e); await tick(); await $("#f").onsubmit(e); await tick();
 assert(say().includes("Waiting in line"));
 fetched.length=0; timers.splice(0).forEach(f=>f()); await tick();
 assert.deepEqual(fetched,["/jobs/j2"]);
 reply=()=>{throw new Error("offline")};
 for(let i=0;i<20&&timers.length;i++){timers.shift()();await tick()}
 assert.equal(timers.length,0); assert(say().includes("lost touch"));
})().catch(x=>{console.error(x);process.exit(1)})`);
"""

@unittest.skipUnless(shutil.which("node"), "needs node")
class Page(unittest.TestCase):
    def test_polling(self):  # 11
        script = (server.HERE / "page.html").read_text().split("<script>")[1].split("</script>")[0]
        p = subprocess.run(["node", "-e", f"const SCRIPT={json.dumps(script)};{PAGE_TEST}"],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)

if __name__ == "__main__":
    unittest.main()
