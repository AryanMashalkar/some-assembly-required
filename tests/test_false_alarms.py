"""READMEs that were called broken although a person would have got through, and real breaks that must stay broken."""
import os, shutil, unittest

from sar import core, readme, runners
from tests.test_sar import fixture

FILE = """# T
## Example
```python
import sys
print("hi", sys.argv[1])
```

```
$ python3 hello.py --count=3
hi --count=3
```
"""
LATE = """# Mytool
## Usage
""" + "```sh\nmytool 'sleep 0.3'\n```\n" * 20 + """## Installation
### On Fedora
```sh
dnf install mytool
```
### On Alpine Linux
```
apk add mytool
```
### On Ubuntu
```sh
mkdir -p "$HOME/bin"
printf '#!/bin/sh\\n%s\\n' 'BODY' > "$HOME/bin/mytool"
chmod +x "$HOME/bin/mytool"
export PATH="$HOME/bin:$PATH"
```
"""

def attempt(doc, name="mytool"):
    src = fixture(doc)
    dst = os.path.join(os.path.dirname(src), os.path.basename(src) + "-x", name)
    os.makedirs(os.path.dirname(dst))
    shutil.move(src, dst)
    return core.attempt(dst, runners.LocalRunner)

def states(r):
    return [s["state"] for s in r["results"]]

class ShownFile(unittest.TestCase):
    def test_file_shown_above_is_saved(self):
        r = attempt(FILE)
        self.assertEqual(r["status"], "assembled", r["results"])
        self.assertIn("hi --count=3", r["results"][0]["output"])
        self.assertIn("I first saved the example", r["results"][0]["output"])

    def test_file_nobody_shows_is_still_broken(self):
        self.assertEqual(attempt("# T\n```sh\npython3 hello.py\n```\n")["status"], "broken")
        elsewhere = FILE.replace("\n```\n$ python3", "\n## Other\n```\n$ python3")
        self.assertEqual(attempt(elsewhere)["status"], "broken")

    def test_two_candidates_are_not_guessed(self):
        two = FILE.replace("```python", "```python\nprint(1)\n```\n```python", 1)
        self.assertEqual(readme.steps(two)[0].saves, ())
        named = two.replace("```python\nimport", "Save as `hello.py`:\n```python\nimport")
        self.assertIn("sys.argv", readme.steps(named)[0].saves[1])

    def test_paths_and_the_repos_own_file_are_left_alone(self):
        self.assertEqual(readme.steps(FILE.replace("hello.py", "../hello.py"))[0].saves, ())
        full, _ = core._prepare(readme.steps(FILE)[0], "true")
        r = runners.LocalRunner()
        self.addCleanup(r.close)
        self.assertEqual(r.run("echo mine > hello.py\n" + full + "\ncat hello.py"), (0, "mine\n"))

class OwnTool(unittest.TestCase):
    def test_install_runs_first_even_past_the_limit(self):
        r = attempt(LATE.replace("BODY", "true"))
        self.assertEqual(r["status"], "assembled", r["results"])
        self.assertEqual((r["results"][0]["heading"], r["results"][1]["code"]), ("On Ubuntu", "mytool 'sleep 0.3'"))
        self.assertEqual(len(r["results"]), 15)

    def test_no_install_step_means_not_tested(self):
        r = attempt(LATE.split("## Installation")[0])
        self.assertEqual((r["status"], len(r["results"])), ("cant-judge", 1))
        self.assertIn("Not tested", r["results"][0]["output"])
        r = attempt("# T\n```sh\npython3 -c 'import mytool'\n```\n")
        self.assertEqual(r["status"], "cant-judge")

    def test_failing_example_means_not_tested(self):
        r = attempt(LATE.replace("BODY", "echo no such file; exit 2"))
        self.assertEqual((r["status"], states(r)), ("cant-judge", ["ok", "cant-judge"]))

    def test_install_that_does_not_deliver_is_broken(self):
        r = attempt(LATE.replace("$HOME/bin/mytool", "$HOME/bin/other"))
        self.assertEqual((r["status"], states(r)), ("broken", ["ok", "broken"]))

    def test_failing_install_and_other_commands_are_broken(self):
        self.assertEqual(attempt(LATE.replace("chmod +x", "chmod +x /nope"))["status"], "broken")
        self.assertEqual(attempt("# T\n## Usage\n```sh\nothertool x\n```\n")["status"], "broken")
        self.assertEqual(attempt("# T\n```sh\npython3 -c 'import absent_mod'\n```\n")["status"], "broken")

    def test_one_way_to_install_is_followed(self):
        doc = "# T\n## Installation\n" + "".join(f"### {h}\n```sh\n{c}\n```\n" for h, c in (
            ("On Ubuntu", "apt install x\n```\n\nAlternatively, download it:\n```sh\nsudo dpkg -i x.deb"), ("On Debian Linux", "apt install x"), ("With cargo (Linux, macOS)", "cargo install x")))
        self.assertEqual([bool(s.skip) for s in readme.steps(doc)], [False, True, True, True])

    def test_order_is_kept_without_the_tool(self):
        self.assertEqual([s.n for s in readme.steps(LATE, limit=None)], list(range(1, 22)))

    def test_a_fix_finds_its_step_past_the_limit(self):
        new = readme.rewrite(LATE, 21, readme.steps(LATE, limit=None)[20].code, "echo fixed")
        self.assertIn("echo fixed", new)

class Apt(unittest.TestCase):
    def test_bare_apt_gets_sudo(self):
        s = readme.Step(1, "", "")
        for cmd, want in (("apt install x", "sudo apt install x"), ("  apt-get -y install x", "  sudo apt-get -y install x"),
                          ("sudo apt install x", "sudo apt install x"), ("echo apt install", "echo apt install"),
                          ("dpkg -i a.deb", "sudo dpkg -i a.deb")):
            self.assertEqual(core._prepare(s, cmd)[0], want)

if __name__ == "__main__":
    unittest.main()
