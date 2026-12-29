import io, json, os, pathlib, sys, unittest, urllib.error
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
        self.assertEqual(len(self.used), 1)

    def test_lite_when_flash_is_busy(self):
        self.assertEqual(self.ask(("gemini-3.10-flash",)), "gemini-3.5-flash-lite")

    def test_both_busy_is_an_error(self):
        with self.assertRaises(OSError):
            self.ask(("gemini-3.10-flash", "gemini-3.5-flash-lite"))

    def test_a_chosen_model_is_the_only_one(self):
        with self.assertRaises(OSError):
            self.ask(("mine",), SAR_MODEL="mine")
        self.assertEqual(self.used, ["mine"])

if __name__ == "__main__":
    unittest.main()
