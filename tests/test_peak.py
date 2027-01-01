"""Rewinding before blaming, the sweater's memory, the recording, the live proof and the rate limit."""
import json, os, shutil, tempfile, time, unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SAR_DATA", tempfile.mkdtemp())
import server
from sar import core, elf, runners
from tests.test_sar import fixture

def fence(code):
    return "```sh\n" + code + "\n```\n"

class Rewinder(runners.LocalRunner):
    """A local stand-in with real copies for checkpoints. The world outside (self.net) is not rewound, as in life."""
    works = True
    def __init__(self):
        super().__init__()
        self.net = tempfile.mkdtemp()
        self.facts = {"ready_secs": 1.5}

    def run(self, code, timeout=120, keep=4000):
        return super().run(f"NET={self.net}\n" + code, timeout, keep)

    def save(self):
        copy = tempfile.mkdtemp() + "/c"
        shutil.copytree(self.home, copy, symlinks=True)
        return copy

    def rewind(self, copy, wait=20):
        if not self.works:
            return None
        shutil.rmtree(self.home)
        shutil.copytree(copy, self.home, symlinks=True)
        return 2.5

class Stuck(Rewinder):
    works = False

def attempt(text, runner=Rewinder):
    return core.attempt(fixture("# T\n## Install\n" + text), runner)

FLAKY = "touch half-done\n[ -e $NET/up ] || { touch $NET/up; echo network down; exit 1; }\n[ ! -e leftover ]"

class Rewind(unittest.TestCase):
    def test_a_hiccup_is_not_blamed_on_the_readme(self):
        r = attempt(fence(FLAKY) + fence("echo next"))
        self.assertEqual(r["status"], "assembled")
        self.assertEqual(r["results"][0]["rewound"], {"secs": 2.5, "worked": True})
        self.assertIn("It failed once", r["results"][0]["output"])

    def test_a_real_break_fails_twice_and_keeps_the_first_error(self):
        r = attempt(fence("echo $((RANDOM)) >/dev/null; cat missing-file"))
        self.assertEqual(r["status"], "broken")
        self.assertEqual(r["results"][0]["rewound"]["worked"], False)
        self.assertIn("missing-file", r["results"][0]["output"])
        self.assertIn("It failed again", r["results"][0]["output"])

    def test_the_second_try_starts_from_before_the_step(self):
        r = attempt(fence("mkdir made-once && cat missing-file"))
        self.assertNotIn("File exists", r["results"][0]["output"])

    def test_no_rewind_no_claim(self):
        r = attempt(fence(FLAKY), Stuck)
        self.assertEqual(r["status"], "broken")
        self.assertNotIn("rewound", r["results"][0])
        self.assertNotIn("rewound", r["results"][0]["output"])

    def test_after_a_rewind_later_breaks_are_not_blamed(self):
        r = attempt(fence(FLAKY) + fence("cat missing-file"))
        self.assertEqual([x["state"] for x in r["results"]], ["ok", "cant-judge"])

    def test_my_own_preparation_is_done_again_after_a_rewind(self):
        uv = ("if [ ! -e newer ]; then echo Required uv version; exit 1; fi\n"
              "[ -e $NET/up ] || { touch $NET/up; echo network down; exit 1; }")
        with mock.patch.object(core, "NEWER_UV", "touch newer"):
            r = attempt(fence(uv))
        self.assertEqual(r["status"], "assembled", r["results"])
        with mock.patch.object(core, "NEWER_UV", "[ ! -e $NET/once ] && touch $NET/once newer"):
            r = attempt(fence(uv))
        self.assertEqual(r["status"], "cant-judge", r["results"])

    def test_losing_the_computer_keeps_the_first_failure(self):
        class Dropped(Rewinder):
            def rewind(self, copy, wait=20):
                self.gone = True
                return 2.5
            def run(self, *a, **k):
                if getattr(self, "gone", False):
                    raise OSError("dropped")
                return super().run(*a, **k)
        r = attempt(fence("cat missing-file"), Dropped)
        self.assertEqual(r["status"], "broken")
        self.assertIn("missing-file", r["results"][0]["output"])
        self.assertIn("lost contact", r["results"][0]["output"])

class RunnerRewind(unittest.TestCase):
    def runner(self):
        r = runners.SpriteRunner.__new__(runners.SpriteRunner)
        r.name = "sar-run-x"
        return r

    def test_checkpoint_id_comes_from_the_last_entry(self):
        r = self.runner()
        said = '{"checkpoints":[{"local_id":"v1"},{"local_id":"v2"}],"type":"checkpoint"}'
        with mock.patch.object(r, "_exec", return_value={"exit_status": 0, "stdout": said}, create=True):
            self.assertEqual(r.save(), "v2")
        with mock.patch.object(r, "_exec", side_effect=OSError("no"), create=True):
            self.assertIsNone(r.save())

    def test_rewound_only_when_the_marker_is_gone(self):
        r = self.runner()
        for status, came_back in ((0, True), (1, False)):
            with mock.patch.object(r, "_exec", return_value={"exit_status": 1, "stdout": ""}, create=True), \
                    mock.patch.object(runners, "sprite_env", return_value={"exit_status": status}):
                self.assertEqual(r.rewind("v1", wait=0.5) is not None, came_back)

    def test_reach_tells_refused_from_answered(self):
        for out, said in (("000 56", "refused"), ("000 6", "no such address"), ("200 0", "answered 200"), ("", "failed, curl ?")):
            self.assertEqual(runners.reach(["http://x/"], lambda c: out), [said])

def job(repo="https://github.com/a/b", status="assembled", fix=None, at=1, jid="a1"):
    return {"id": jid, "repo": repo, "state": "done", "at": at, "report": {"first": {"status": status, "results": []}, "fix": fix}}

class Memory(unittest.TestCase):
    def setUp(self):
        server.live_tries.clear()
        d = Path(tempfile.mkdtemp())
        for name, file in (("DATA", d), ("SWEATER", d / "s.state"), ("REPLAY", d / "r.state"), ("LIVE", d / "l.state")):
            p = mock.patch.object(server, name, file)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(server, "WATCH", ["https://github.com/me/mine"])
        p.start()
        self.addCleanup(p.stop)

    def test_first_start_knits_old_runs_once(self):
        for i, s in enumerate(("broken", "assembled", "needs-env", "no-steps")):
            server.save(job(status=s, at=i, jid=f"j{i}"))
        server.cast_on()
        server.cast_on()
        y = server.sweater()
        self.assertEqual((y["runs"], y["latest"]), (4, ["broken", "assembled", "needs-env", "other"]))
        server.stitch(job(status="broken"))
        self.assertEqual(server.sweater()["counts"]["broken"], 2)
        self.assertNotIn("github", json.dumps(server.sweater()))

    def test_only_our_own_proven_runs_are_replayed(self):
        mine, proven = "https://github.com/me/mine", {"verified": True}
        server.note_replay(job(status="broken", fix=proven))
        server.note_replay(job(mine, "broken", {"verified": False}))
        server.note_replay(job(mine, "broken"))
        self.assertFalse(server.REPLAY.exists())
        server.note_replay(job(mine, "broken", proven, at=5, jid="new"))
        server.note_replay(job(mine, "broken", proven, at=2, jid="old"))
        self.assertEqual(server.read(server.REPLAY, None)["id"], "new")

    def test_live_proof_makes_one_computer_and_then_rests(self):
        with mock.patch.object(runners, "demonstrate", return_value={"connectors_refused": 1}) as made, \
                mock.patch.object(runners, "home_addresses", return_value=[]):
            self.assertTrue(server.live_proof()["fresh"])
            self.assertFalse(server.live_proof()["fresh"])
        self.assertEqual(made.call_count, 1)

    def test_a_failed_live_proof_counts_too(self):
        for error in (RuntimeError("sar-run-secret"), KeyError("sar-run-secret")):
            server.live_tries.clear()
            with mock.patch.object(runners, "demonstrate", side_effect=error) as made:
                for _ in range(5):
                    with self.assertRaises(OSError) as e:
                        server.live_proof()
                    self.assertNotIn("secret", str(e.exception))
            self.assertEqual(made.call_count, 1)

    def test_nobody_queues_for_the_live_proof(self):
        with server.showing, mock.patch.object(runners, "demonstrate") as made:
            with self.assertRaises(OSError):
                server.live_proof()
            server.write(server.LIVE, {"at": 1})
            self.assertFalse(server.live_proof()["fresh"])
        made.assert_not_called()

    def test_an_unreadable_sweater_is_knitted_again_from_the_jobs(self):
        for i in range(3):
            server.save(job(status="broken", at=i, jid=f"j{i}"))
        server.SWEATER.write_text("[\"bro")
        server.stitch(job(status="broken", jid="j2"))
        self.assertEqual(server.sweater()["counts"]["broken"], 3)
        self.assertTrue(server.SWEATER.with_suffix(".bad").exists())

    def test_one_bad_note_does_not_cost_the_others(self):
        server.SWEATER.write_text("")
        mine = "https://github.com/me/mine"
        report = {"first": {"status": "broken", "results": []}, "fix": {"verified": True}}
        with mock.patch.object(server.core, "assemble", return_value=report), \
                mock.patch.object(server, "note_badge", side_effect=OSError("disk"), __name__="note_badge"):
            server.work({"id": "j1", "repo": mine, "at": 5})
        self.assertEqual(server.load("j1")["state"], "done")
        self.assertEqual(server.sweater()["runs"], 1)
        self.assertEqual(server.read(server.REPLAY, None)["id"], "j1")

class Limit(unittest.TestCase):
    def test_our_own_recorded_runs_use_up_nobodys_turn(self):
        d = Path(tempfile.mkdtemp())
        with mock.patch.object(server, "DATA", d), mock.patch.object(server, "seen", []) as seen, \
                mock.patch.object(server, "scoreboard", return_value={"runs": [{"id": "ours"}]}):
            for jid in ("ours", "theirs"):
                server.save(job(at=time.time() - 60, jid=jid))
            server.recover()
            self.assertEqual(len(seen), 1)

    def test_says_whose_limit_and_when(self):
        now = time.time()
        for seen, says in (([(now - 600, "me")] * 4, "your 4 jobs"), ([(now - 600, str(i)) for i in range(server.HOURLY_CAP)], "Everyone together"),
                           ([(now - 7200, str(i)) for i in range(server.DAILY_CAP)], "for today")):
            with mock.patch.object(server, "seen", seen), self.assertRaises(PermissionError) as e:
                server.submit("https://github.com/a/b", "me")
            self.assertIn(says, str(e.exception))
            self.assertRegex(str(e.exception), r"about (50 minutes|22 hours)\.")

if __name__ == "__main__":
    unittest.main()
