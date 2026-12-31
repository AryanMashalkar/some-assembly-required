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

class PopularShapes(unittest.TestCase):
    """Shapes seen in well-known READMEs that once got a false "broken"."""
    def codes(self, doc, tool=("toy",)):
        return [s.code for s in readme.steps(doc, tool=tool)]

    def why(self, heading, code, out, installed=False):
        step = readme.Step(1, heading, code)
        return core._untestable(step, code, out, {"toy"}, installed)

    def test_other_package_managers_and_shells_are_left_out(self):
        doc = "# T\n## Install\n" + "".join(f"```sh\n{c}\n```\n\n" for c in (
            "sudo port install toy", "guix install toy", "sudo pkg install toy", "source <(toy --zsh)", "toy --fish | source",
            'eval "$(toy --bash)"', "cargo install toy"))
        self.assertEqual(self.codes(doc), ['eval "$(toy --bash)"', "cargo install toy"])

    def test_bash_wins_over_zsh_labels(self):
        doc = "# T\n## Setup\nzsh:\n```sh\necho z\n```\n\nbash:\n```sh\necho b\n```\n"
        self.assertEqual(self.codes(doc), ["echo b"])

    def test_braces_are_a_blank_but_shell_braces_are_not(self):
        self.assertTrue(readme._needs_human("toy {source_file_or_directory}"))
        for code in ("mkdir -p a/{b,c}", "echo ${HOME}", "awk '{print one}' f", "curl -d '{\"a b\": 1}' x"):
            self.assertFalse(readme._needs_human(code), code)

    def test_no_verdict_on_what_we_cannot_try(self):
        self.assertTrue(self.why("Installation", 'uv add "toy[all]"', "error: ... self-dependencies are not permitted without"))
        self.assertTrue(self.why("Example: x", "docker run toy < in.json", "bash: in.json: No such file or directory"))

    def test_no_verdict_on_shapes_from_the_second_round(self):
        for code, out in (("npm run build", "FATAL ERROR: Reached heap limit - JavaScript heap out of memory"),
                          ("cargo build --target x86_64-unknown-linux-musl", "configure failed, got: exit status: 77"),
                          ("sudo dpkg -i toy_9.deb", "dpkg: error: cannot access archive 'toy_9.deb': No such file or directory"),
                          ("gpg --verify SUMS.sig SUMS", "gpg: can't open 'SUMS.sig': No such file or directory")):
            self.assertTrue(self.why("Building", code, out, True), code)
        shown = "error: unknown option '--fits'"
        step = readme.Step(1, "Start", "node split.js --fits a")
        self.assertTrue(core._untestable(step, step.code, shown + "\n", {"toy"}, True, "```\n" + shown + "\n```"))
        self.assertFalse(core._untestable(step, step.code, shown + "\n", {"toy"}, True, "nothing alike"))
        self.assertTrue(core._not_the_readmes_fault("npm init x", "Warning: Detected unsettled top-level await at file:///x"))

    def test_missing_environment_is_not_the_readmes_mistake(self):
        for out in ("FileNotFoundError: [Errno 2] No such file or directory: 'docker'", "bash: line 19: poetry: command not found",
                    "error: Required uv version `>=0.13.0` does not match the running version `0.12.23`.",
                    "KeyError: 'PINECONE_API_KEY'", "Error: DEEPGRAM_API_KEY is not set", "go.mod requires go >= 1.99 (running go 1.24)"):
            self.assertTrue(core._needs_env(out), out)
        for out in ("Could not open requirements file: 'requirement.txt'", "bash: npm: command not found", "bash: toy: command not found",
                    "No such file or directory: 'config.json'", 'npm error Missing script: "test"', "SyntaxError: invalid syntax"):
            self.assertFalse(core._needs_env(out), out)

    def test_angle_bracket_prompt(self):
        self.assertEqual(self.codes("# T\n## Search\n```bash\n> toy netfl\nSoftware/x.py\n```\n"), ["toy netfl"])

    def test_real_mistakes_are_still_broken(self):
        self.assertFalse(self.why("Install", "wget x.io/toy_8.deb\nsudo dpkg -i toy_9.deb",
                                  "dpkg: error: cannot access archive 'toy_9.deb': No such file or directory"))
        self.assertFalse(self.why("Build", "cargo build", "configure failed, got: exit status: 77", True))
        self.assertFalse(self.why("Install", "pip install -r requirement.txt", "Could not open requirements file"))
        self.assertFalse(self.why("Install", "psql < schema.sql", "bash: schema.sql: No such file or directory"))
        self.assertFalse(self.why("Usage", "npm run biuld", "npm error Missing script: biuld", True))
        self.assertFalse(self.why("Examples", "npm start", "bash: npm: command not found"))

    def test_a_missing_package_manager_is_skipped_only_if_there_is_another_way(self):
        one = "```sh\nsudo pkgman install toy\n```\n"
        doc = "# T\n## Install\n" + one + "\nText\n\n```sh\necho installed\n```\n"
        r = attempt(doc)
        self.assertEqual((r["status"], [x["state"] for x in r["results"]]), ("assembled", ["skipped", "ok"]))
        self.assertEqual(attempt("# T\n## Install\n" + one)["status"], "broken")

    def test_a_missing_cargo_plugin_is_another_way(self):
        s, out = readme.Step(1, "Installation", "", installs=True), "error: no such command: `binstall`"
        self.assertTrue(core._other_way(s, "cargo binstall toy", out, True))
        self.assertFalse(core._other_way(s, "cargo binstall toy", out, False))
        self.assertFalse(core._other_way(s, "cargo instal toy", "error: no such command: `instal`", False))

    def test_second_command_of_the_project(self):
        class Fake:
            def run(self, code):
                self.code = code
                return 0, ""
        fake = Fake()
        self.assertTrue(core._is_own_command(fake, "toys"))
        self.assertIn("toys", fake.code)

    def test_running_the_tool_without_installing_it(self):
        self.assertTrue(self.why("Installation", "uvx toy@1.2.3 check  # all files", "Found 2082 errors."))
        self.assertFalse(readme.borrows("npx create-toy app\nnpx toy", {"toy"}))

    def test_readme_in_docs(self):
        import pathlib, subprocess, tempfile
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "docs").mkdir()
            (pathlib.Path(d) / "docs" / "README.md").write_text("# T\n## Install\n```sh\necho hi\n```\n")
            for a in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
                subprocess.run(["git", *a], cwd=d, check=True)
            r = core.attempt(d, runners.LocalRunner)
        self.assertEqual((r["status"], r["readme_path"]), ("assembled", "docs/README.md"))

    def test_a_version_printed_in_a_block_is_not_a_command(self):
        self.assertEqual(self.codes("# T\n## Build\n```sh\ncargo build\n./toy --version\n0.1.3\n```\n"), ["cargo build\n./toy --version"])

    def test_needs_a_terminal(self):
        self.assertTrue(core._not_the_readmes_fault("ls | toy", "failed to open /dev/tty\n"))

    def test_install_written_in_a_sentence(self):
        doc = "It can be installed by running `pip install toy`. Or `pip install other`."
        self.assertEqual(readme.inline_install(doc, {"toy"}), "pip install toy")
        self.assertIsNone(readme.inline_install("`pip install toy; rm x` `pip install other`", {"toy"}))

if __name__ == "__main__":
    unittest.main()
