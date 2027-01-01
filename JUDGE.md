# For judges: 60 seconds

**What it does.** Give the elf a GitHub link. It follows the README on a brand-new computer, shows where it breaks, gets a
fix from Gemini, and proves that fix on a second brand-new computer. In that sweater.

**See it in 5 seconds.** [Watch a real run](https://sar-home-capd7.sprites.app/#replay). It is a recording of our latest
broken-then-fixed run: real commands, real output, no queue, no limit.

**Run it yourself (30 seconds).**
1. Open <https://sar-home-capd7.sprites.app>. No sign-in.
2. Paste `https://github.com/AryanMashalkar/wobbly-toy` (our own project, broken on purpose) and press "Assemble it".
3. Watch it break, then get a proven fix. Our last six test runs took between 24 and 42 seconds. It takes longer when Gemini is busy.

Limits: 4 jobs an hour per visitor, 8 an hour and 20 a day for everyone together. If you hit one, the elf says when to come
back and offers the recording.

**Why Sprites.**
- A stranger's README runs real commands, so every attempt gets its own new Sprite, deleted afterwards.
- It takes a checkpoint before every step. If a step fails within a minute, it rewinds to just before it and tries again, so a network
  hiccup is not reported as a broken README.
- The elf's own Sprite sleeps when idle. A schedule wakes it each morning to re-check its owner's projects.

**Connector, and no keys.** Gemini is reached through a Sprites connector, so Fly.io holds the key.
[Check it live](https://sar-home-capd7.sprites.app/proof): one click makes a real Sprite, has it ask for our Gemini connector
(it gets a 403), makes a mess, restores a checkpoint and deletes the Sprite. At most one every 10 minutes for everyone;
in between, you see the last one.

**A real fix.** Nextcloud Calendar's README listed two test commands that no longer exist. Our pull request,
[nextcloud/calendar#9554](https://github.com/nextcloud/calendar/pull/9554), was merged on Dec 30, 2026. One test command was
executed on a single test file; the composer one was verified by reading. It was found and drafted with Claude Code while
testing this project, not by the web page.

**Real runs.** We picked 12 public projects and really ran them on January 1, 2027, in one go. None was called broken, and
only 4 ran to the end.

| Project | Verdict | Time | Why | |
|---|---|---|---|---|
| superfly/sprites-connectors | Needs you | 2 s | The first step has a `<name>` to fill in. | [run](https://sar-home-capd7.sprites.app/#951554181f672d99) |
| superfly/flyctl | Can't judge | 3 s | `fly auth signup` waits for a person. | [run](https://sar-home-capd7.sprites.app/#34e26eb2f873c870) |
| pinecone-io/pinecone-python-client | Still running | 131 s | `uv sync` was still installing at our 2-minute limit. | [run](https://sar-home-capd7.sprites.app/#d9e79f725522e885) |
| box/box-python-sdk | No steps to follow | 6 s | We found no shell steps to run. | [run](https://sar-home-capd7.sprites.app/#0d6747df81119bbb) |
| workos/workos-python | Assembled | 14 s |  | [run](https://sar-home-capd7.sprites.app/#c4dc37a27b9997c7) |
| deepgram/deepgram-python-sdk | Needs environment | 37 s | Install steps passed; the tests want Docker. | [run](https://sar-home-capd7.sprites.app/#be953b6a1cfacfdf) |
| nextcloud/calendar | Needs environment | 7 s | The tests want composer. | [run](https://sar-home-capd7.sprites.app/#6da9ea44f7c0e40c) |
| psf/requests | Assembled | 12 s |  | [run](https://sar-home-capd7.sprites.app/#f9a0e55ba0b149b4) |
| chalk/chalk | Assembled | 28 s |  | [run](https://sar-home-capd7.sprites.app/#d54b640351b20b66) |
| axios/axios | Assembled | 28 s |  | [run](https://sar-home-capd7.sprites.app/#dde23b265804bdfe) |
| pallets/click | Can't judge | 10 s | The example needs click, and we found no install step to run first. | [run](https://sar-home-capd7.sprites.app/#a18e4087185c362c) |
| tj/commander.js | Can't judge | 9 s | The example fails on purpose, to show the error. | [run](https://sar-home-capd7.sprites.app/#cd5c35c3bb47e951) |

**Honest limits.**
- Runners have open internet access while a job lasts. The caps limit abuse; they do not prevent it.
- A hostile README can print anything and exit 0. "Assembled" means the steps ran, not that the project is good or safe.
- The key count on the proof page is a self-report. The code is `proof` in [server.py](server.py).
- Fly.io's private network: runners are refused at `sar-home`'s addresses, but so is `sar-home` itself. That shows the door is
  shut, not that it can tell who is knocking. The connector's 403 is the stronger test.
- Verdicts are cautious. "Needs environment" means Docker, a tool, a version or an account the elf lacks. Calling that
  "broken" would blame a README that is fine.
- It is best at READMEs whose steps run on their own. Many don't: see the table.
