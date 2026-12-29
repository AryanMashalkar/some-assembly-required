import os, subprocess, tempfile, unittest
from sar import core, readme, runners

DOC = """# Toy
## Install
```bash
cd src
export GREETING=hi
```
## Run
```console
$ ./helo.sh
hi
```
```python
print("not a shell step")
```
"""

def fixture(doc):
    d = tempfile.mkdtemp()
    os.makedirs(d + "/src")
    with open(d + "/src/hello.sh", "w") as f:
        f.write('#!/bin/sh\necho "$GREETING"\n')
    os.chmod(d + "/src/hello.sh", 0o755)
    with open(d + "/README.md", "w") as f:
        f.write(doc)
    for c in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", d, *c], check=True)
    return d

class T(unittest.TestCase):
    def test_steps(self):
        s = readme.steps(DOC)
        self.assertEqual([x.code for x in s], ["cd src\nexport GREETING=hi", "./helo.sh"])
        self.assertTrue(readme.steps("```sh\nexport KEY=<your key>\n```")[0].needs_human)

    def test_break_fix_verify(self):
        made = []
        def factory():
            made.append(runners.LocalRunner()); return made[-1]
        r = core.assemble(fixture(DOC), factory, suggest=lambda *a: "./hello.sh")
        self.assertEqual(r["first"]["status"], "broken")
        self.assertTrue(r["fix"]["verified"])
        self.assertEqual(r["fix"]["then"], "assembled")
        self.assertIn("+$ ./hello.sh", r["fix"]["diff"])
        self.assertEqual(len(made), 2)  # fix proven on a second machine

    def test_bad_fix_is_not_verified(self):
        r = core.assemble(fixture(DOC), runners.LocalRunner, suggest=lambda *a: "false")
        self.assertIsNone(r["fix"])

    def test_timeout_and_quotes(self):
        r = runners.LocalRunner()
        self.assertEqual(r.run("sleep 5", timeout=1)[0], 124)
        self.assertEqual(r.run("echo 'it works'"), (0, "it works\n"))

    def test_url(self):
        self.assertEqual(core.check_url("https://github.com/a/b.git"), "https://github.com/a/b")
        for bad in ("https://github.com/a/b; rm -rf /", "file:///etc", "https://github.com/a/.."):
            with self.assertRaises(ValueError):
                core.check_url(bad)

if __name__ == "__main__":
    unittest.main()
