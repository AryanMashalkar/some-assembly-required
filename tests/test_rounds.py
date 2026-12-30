import json, pathlib, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import server

REPO = "https://github.com/me/mine"

class Rounds(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = pathlib.Path(d.name)
        self.queued = []
        for k, v in dict(DATA=self.dir, ROUNDS=self.dir / "rounds.state", BADGES=self.dir / "badges.state", ROUNDS_KEY=self.dir / "rounds.key", WATCH=[REPO],
                         seen=[], pool=mock.Mock(submit=lambda f, job: self.queued.append(job))).items():
            p = mock.patch.object(server, k, v)
            p.start()
            self.addCleanup(p.stop)

    def finish(self, status, fix=None):
        report = {"first": {"status": status, "results": [], "readme": "x"}, "fix": fix}
        with mock.patch.object(server.core, "assemble", return_value=report):
            server.work(self.queued.pop())

    def test_once_a_day_and_not_counted_against_visitors(self):
        self.assertEqual(len(server.start_rounds()), 1)
        self.finish("broken", {"verified": True})
        self.assertEqual(server.rounds()[REPO][0]["fix"], "proven")
        self.assertEqual(server.start_rounds(), [])
        server.recover()
        self.assertEqual(server.seen, [])

    def test_a_tripped_round_is_tried_again(self):
        server.start_rounds()
        with mock.patch.object(server.core, "assemble", side_effect=RuntimeError), mock.patch("builtins.print"):
            server.work(self.queued.pop())
        self.assertEqual(server.rounds()[REPO][0]["status"], "elf-tripped")
        self.assertEqual(len(server.start_rounds()), 1)

    def test_badge_is_green_only_after_it_assembled(self):
        self.assertIn(b"not assembled yet", server.badge(REPO))
        for status, text in (("assembled", b"assembled by the elf"), ("broken", b"not assembled yet")):
            server.submit(REPO, "")
            self.finish(status)
            self.assertIn(text, server.badge(REPO.upper().replace("HTTPS://GITHUB.COM", "https://github.com")))

    def test_a_visitor_job_is_not_a_round(self):
        server.submit(REPO, "")
        self.finish("assembled")
        self.assertEqual(server.rounds(), {})

    def test_strangers_cannot_start_a_round(self):
        server.make_key()
        web = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{web.server_port}"
        def post(body):
            r = urllib.request.Request(url + "/rounds", json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(r, timeout=5) as a:
                return json.load(a)
        with mock.patch.object(server.H, "log_message"):
            for body in ({}, {"key": ""}, {"key": "guess"}, {"key": None}):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    post(body)
                self.assertEqual(e.exception.code, 403)
                e.exception.close()
            for path in ("/rounds.key", "/jobs/rounds.key", "/data/rounds.key"):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(url + path, timeout=5)
                e.exception.close()
            self.assertEqual(self.queued, [])
            self.assertEqual(len(post({"key": server.ROUNDS_KEY.read_text()})["ids"]), 1)
            with urllib.request.urlopen(url + "/rounds", timeout=5) as a:
                self.assertEqual(json.load(a), {"repos": [{"repo": REPO, "checks": []}]})

if __name__ == "__main__":
    unittest.main()
