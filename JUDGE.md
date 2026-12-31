# For judges: 60 seconds

**What it does.** Give the elf a GitHub link. It follows the README on a brand-new computer, shows where it breaks, gets
a fix from Gemini, and proves that fix on a second brand-new computer. In that sweater.

**Try it (30 seconds of your time).**
1. Open <https://sar-home-capd7.sprites.app>
2. Paste `https://github.com/AryanMashalkar/wobbly-toy` (our own project, broken on purpose) and press "Assemble it".
3. Watch it break, then get a proven fix. This took 32 seconds on 30 December. It takes longer when Gemini is busy.

Limits: 4 jobs an hour per visitor, 8 an hour and 20 a day for everyone together.

**A real fix.** While testing on well-known projects, we found that Nextcloud Calendar's README listed two test commands
that no longer exist. Our pull request, [nextcloud/calendar#9554](https://github.com/nextcloud/calendar/pull/9554), was
merged on 30 December 2026. The mistake was found and the fix drafted with Claude Code, not by the elf's web page. We ran the
corrected `npm` command on one test file, and checked the `composer` command only by reading `composer.json`.

**Why Sprites.** Each job runs a stranger's code, so each attempt gets its own new Sprite, deleted afterwards. The
elf's own Sprite sleeps when idle, and a schedule wakes it each morning to re-check its owner's projects.

**No keys on the computer.** Gemini is reached through a Sprites connector: Fly.io holds the key. See
<https://sar-home-capd7.sprites.app/proof>, which counts settings that look like keys and names the active connectors. It is
a self-report: the code is `proof` in [server.py](server.py).

**Honest limits.**
- Runners have open internet access while a job lasts. The caps limit abuse; they do not prevent it.
- A hostile README can print anything and exit 0. "Assembled" means the steps ran, not that the project is good or safe.
- Private network: on 1 January 2027 a runner tried `sar-home`'s two service addresses on Fly.io's private network
  and was refused at both. That was one test, not a guarantee.
- Verdicts are cautious. "Needs environment" means Docker, a tool, a version or an account my computer lacks. It exists
  because calling that "broken" would blame a README that is fine.
