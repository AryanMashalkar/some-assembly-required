import io, json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SAR_DATA", tempfile.mkdtemp())
import server
from sar import core, elf, runners, voice
from tests.test_sar import DOC, fixture

ENV = {"DEEPGRAM_BASE": "https://d.example", "GEMINI_BASE": "https://g.example"}

DENIED = b"{\"error\":\"sprite name must start with 'sar-home'\"} 403\n"

def fake_env(calls, codes=DENIED * 2, grants=(), labels=("sar-runner",), gone=()):
    """Stands in for sprite-env, with the replies a real Sprite gave."""
    def sprite_env(*args, timeout=0):
        calls.append(args)
        if args[1] == "create":
            return {"sprite": {"name": json.loads(args[2])["name"], "labels": list(labels)}}
        if args[1] == "destroy":
            if args[2] in gone:
                raise runners.NotFound("not_found")
            return {"name": args[2], "status": "deleting"}
        if args[-1] == "discover":
            return {"exit_status": 0, "stdout": json.dumps({"service_grants": list(grants)}), "stderr": ""}
        mark = args[-1].rsplit('echo "', 1)[1].split("$")[0]
        return {"exit_status": 0, "stdout": codes.decode() + mark + "0\n", "stderr": ""}
    return sprite_env

class Exec(unittest.TestCase):
    def test_background_process_and_noise(self):
        r = runners.LocalRunner()
        rc, out = r.run("sleep 30 &\nhead -c 100000 /dev/zero | tr '\\0' a\necho end", timeout=10)
        self.assertEqual(rc, 0)
        self.assertTrue(out.endswith("end\n"))
        self.assertEqual(len(out), 4000)

    def test_fake_marker_is_ignored(self):
        self.assertEqual(runners.LocalRunner().run("echo __SAR_EXIT_0__0; false")[0], 1)

    def test_long_readme_steps_are_seen(self):
        doc = "# T\n" + "words\n" * 1500 + "```sh\nfalse\n```\n"
        self.assertEqual(core.attempt(fixture(doc), runners.LocalRunner)["status"], "broken")

@mock.patch.dict(os.environ, ENV)
class Sprites(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(runners, "LEDGER", Path(d.name) / "runners")
        self.ledger = p.start()
        self.addCleanup(p.stop)

    def test_runner_is_checked_and_deleted(self):
        calls = []
        with mock.patch.object(runners, "sprite_env", fake_env(calls)):
            r = runners.SpriteRunner()
            self.assertIn(r.name, runners.SpriteRunner.active)
            self.assertTrue((self.ledger / r.name).exists())
            r.close()
        self.assertEqual([c[1] for c in calls], ["create", "exec", "exec", "destroy"])
        self.assertEqual(json.loads(calls[0][2]), {"name": r.name, "labels": ["sar-runner"], "start": True})
        self.assertNotIn(r.name, runners.SpriteRunner.active)
        self.assertFalse((self.ledger / r.name).exists())

    def refused(self, message, **kw):
        calls = []
        with mock.patch.object(runners, "sprite_env", fake_env(calls, **kw)):
            with self.assertRaisesRegex(RuntimeError, message):
                runners.SpriteRunner()
        self.assertEqual(calls[-1][1], "destroy")
        self.assertFalse(runners.SpriteRunner.active)

    def test_runner_with_connector_access_is_refused(self):
        self.refused("not isolated", codes=b"{} 200\n" + DENIED)

    def test_runner_with_grants_or_wrong_labels_is_refused(self):
        self.refused("holds service grants", grants=[{"service_name": "sprite.create"}])
        self.refused("got sar-run-", labels=())

    def test_sweep_spares_live_runners_and_retries_failures(self):
        self.ledger.mkdir(parents=True)
        for n in ("sar-run-old", "sar-run-gone", "sar-run-live", "sar-home"):
            (self.ledger / n).touch()
        env = fake_env([], gone=("sar-run-gone",))
        with mock.patch.object(runners.SpriteRunner, "active", {"sar-run-live"}):
            with mock.patch.object(runners, "sprite_env", side_effect=OSError("down")):
                self.assertEqual(runners.sweep(), [])
            with mock.patch.object(runners, "sprite_env", env):
                self.assertEqual(runners.sweep(), ["sar-run-gone", "sar-run-old"])
        self.assertEqual(sorted(p.name for p in self.ledger.iterdir()), ["sar-home", "sar-run-live"])

    def test_create_waits_for_room(self):
        made = {"sprite": {"name": "sar-run-x", "labels": ["sar-runner"]}}
        full = runners.NoCapacity("limited to 3 sprites")
        with mock.patch.object(runners.time, "sleep"):
            with mock.patch.object(runners, "sprite_env", side_effect=[full, full, made]):
                self.assertEqual(runners.create("sar-run-x"), made["sprite"])
            with mock.patch.object(runners, "sprite_env", side_effect=full):
                with self.assertRaises(runners.NoCapacity):
                    runners.create("sar-run-x", wait=-1)

    def test_streamed_reply_is_its_last_line(self):
        out = b'{"type":"exec_status"}\n{"type":"stdout","data":"a"}\n{"type":"exec","exit_status":3,"stdout":"a"}\n'
        with mock.patch.object(runners.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, out, b"")):
            self.assertEqual(runners.sprite_env("sprite", "exec", "x")["exit_status"], 3)

    def test_sprite_env_failures_are_infrastructure_errors(self):
        done = subprocess.CompletedProcess
        for result, kind in ((done([], 1, b"", b'body={"error":{"code":"not_found"}}'), runners.NotFound),
                             (done([], 1, b"", b'body={"error":{"code":"forbidden"}}'), OSError),
                             (done([], 1, b"", b'status=402 body={"error":{}}' + b" " * 900), runners.NoCapacity),
                             (done([], 1, b"", b'status=429 body={"error":{"code":"rate_limited"}}'), runners.NoCapacity),
                             (subprocess.TimeoutExpired("x", 1), OSError)):
            with mock.patch.object(runners.subprocess, "run", side_effect=[result]):
                with self.assertRaises(kind):
                    runners.sprite_env("sprite", "exec", "x")

class Elf(unittest.TestCase):
    def test_hiding_the_error_is_not_a_fix(self):
        for bad in ("true", "echo done", "npm test || true", "# nothing\n:"):
            with mock.patch.object(elf, "ask", return_value=json.dumps({"code": bad})):
                self.assertIsNone(elf.suggest("r", "s", "o"), bad)
        with mock.patch.object(elf, "ask", return_value='{"code": "pip install x && x"}'):
            self.assertEqual(elf.suggest("r", "s", "o"), "pip install x && x")

    def test_gemini_down_still_reports_the_break(self):
        with mock.patch.object(elf, "ask", side_effect=OSError("down")), mock.patch.object(elf, "CAP", 0):
            r = core.assemble(fixture(DOC), runners.LocalRunner)
        self.assertEqual((r["first"]["status"], r["fix"], r["no_fix"]), ("broken", None, "slow"))

    def test_one_busy_moment_is_retried(self):
        with mock.patch.object(elf, "ask", side_effect=[OSError("busy"), '{"code": "pip install x"}']), \
                mock.patch.object(elf, "RETRY_AFTER", 0):
            self.assertEqual(elf.suggest("r", "s", "o"), "pip install x")

    def test_a_silent_model_is_given_up_on(self):
        with mock.patch.object(elf, "CAP", 0.2), self.assertRaises(TimeoutError):
            elf._race([lambda: server.time.sleep(2)])

class Proof(unittest.TestCase):
    def test_counts_keys_and_never_shows_them(self):
        listed = json.dumps({"connections": [{"display_name": "Google Gemini", "gateway_base_url": "http://secret-id"}]}).encode()
        for env, count in (({"GEMINI_BASE": "http://sprite.internal/v1/gateway/gemini/abc"}, 0),
                           ({"MY_API_KEY": "hunter2"}, 1), ({"PLAIN": "ghp_" + "a" * 30}, 1)):
            with mock.patch.dict(server.os.environ, env, clear=True), mock.patch.object(server, "proved", {"at": 0}), \
                    mock.patch.object(server.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, listed, b"")):
                body = server.proof()
            self.assertEqual((body["api_keys_in_environment"], body["active_connectors"]), (count, ["Google Gemini"]))
            for hidden in ("hunter2", "ghp_", "MY_API_KEY", "abc", "secret-id"):
                self.assertNotIn(hidden, json.dumps(body))

class Restart(unittest.TestCase):
    def test_unfinished_jobs_resume_and_loops_stop(self):
        data = server.Path(tempfile.mkdtemp())
        with mock.patch.object(server, "DATA", data), mock.patch.object(server, "seen", []), \
             mock.patch.object(server.pool, "submit") as submit:
            server.save({"id": "a", "state": "assembling", "tries": 1, "at": server.time.time(), "live": []})
            server.save({"id": "b", "state": "assembling", "tries": 2, "at": 0, "live": []})
            server.recover()
            self.assertEqual([c.args[1]["id"] for c in submit.call_args_list], ["a"])
            self.assertEqual(server.load("b")["state"], "elf-tripped")
            self.assertEqual(len(server.seen), 1)

class Voice(unittest.TestCase):
    def test_verdict_never_quotes_the_repo(self):
        report = {"first": {"status": "broken", "results": [{"n": 2, "output": "SECRET"}]}, "fix": {}}
        self.assertNotIn("SECRET", voice.verdict(report))
        self.assertIn("Step 2", voice.verdict(report))

    @mock.patch.dict(os.environ, {"DEEPGRAM_BASE": "https://d.example/x/"})
    def test_request(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"mp3")) as o:
            self.assertEqual(voice.speak("hi"), b"mp3")
        req = o.call_args.args[0]
        self.assertEqual(req.full_url, "https://d.example/x/v1/speak?model=aura-2-thalia-en")
        self.assertEqual(json.loads(req.data), {"text": "hi"})

if __name__ == "__main__":
    unittest.main()
