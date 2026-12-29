"""Preview the page without Fly: runs the test fixture with the NOT-a-sandbox LocalRunner."""
from http.server import ThreadingHTTPServer
import server
from sar import core, elf, runners
from tests.test_sar import DOC, fixture

toy = fixture(DOC)
core.check_url = lambda url: toy          # whatever you type, the trusted toy project is used
runners.default_runner = runners.LocalRunner
elf.ask = lambda prompt: '{"code": "./hello.sh"}'
ThreadingHTTPServer(("127.0.0.1", 8080), server.H).serve_forever()
