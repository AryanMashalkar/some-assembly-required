import io, json, os, pathlib, sys, time, unittest, urllib.error
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from sar import elf

LISTED = {"models": [{"name": "models/" + n, "supportedGenerationMethods": ["generateContent"]} for n in (
    "gemini-2.5-flash", "gemini-3.10-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash-tts",
    "gemini-3-flash-preview", "gemini-3.1-flash-lite")]}

class Fallback(unittest.TestCase):
    def ask(self, busy, **env):
        self.used = []
        def urlopen(req, timeout):
            if isinstance(req, str):
                return io.BytesIO(json.dumps(LISTED).encode())
            model = req.full_url.split("/")[-1].split(":")[0]
            self.used.append(model)
            if model in busy:
                raise urllib.error.HTTPError(req.full_url, 503, "busy", {}, None)
            return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": model}]}}]}).encode())
        with mock.patch.dict(os.environ, {"GEMINI_BASE": "http://gw", "SAR_MODEL": "", **env}), \
                mock.patch("urllib.request.urlopen", urlopen):
            return elf.ask("hi")

    def test_newest_flash_first(self):
        self.assertEqual(self.ask(()), "gemini-3.10-flash")

    def test_lite_when_flash_is_busy(self):
        self.assertEqual(self.ask(("gemini-3.10-flash",)), "gemini-3.5-flash-lite")

    def test_both_busy_is_an_error(self):
        with self.assertRaises(OSError):
            self.ask(("gemini-3.10-flash", "gemini-3.5-flash-lite"))

    def test_a_chosen_model_is_the_only_one(self):
        with self.assertRaises(OSError):
            self.ask(("mine",), SAR_MODEL="mine")
        self.assertEqual(self.used, ["mine"])

class Race(unittest.TestCase):
    def race(self, *calls, head=0.3):
        with mock.patch.object(elf, "HEAD_START", head):
            t = time.monotonic()
            return elf._race(calls), time.monotonic() - t

    def slow(self, text, s):
        return lambda: (time.sleep(s), text)[1]

    def test_better_model_wins_inside_its_head_start(self):
        self.assertEqual(self.race(self.slow("good", 0.1), lambda: "quick")[0], "good")

    def test_quick_answer_is_taken_after_the_head_start(self):
        text, took = self.race(self.slow("good", 3), lambda: "quick")
        self.assertEqual(text, "quick")
        self.assertLess(took, 1.5)

    def test_failure_of_the_better_model_does_not_wait(self):
        def fail():
            raise OSError("busy")
        text, took = self.race(fail, lambda: "quick", head=5)
        self.assertEqual(text, "quick")
        self.assertLess(took, 2)

if __name__ == "__main__":
    unittest.main()
