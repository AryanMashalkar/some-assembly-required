# Some Assembly Required 🧝

[![README assembled by the elf](https://sar-home-capd7.sprites.app/badge/AryanMashalkar/some-assembly-required.svg)](https://sar-home-capd7.sprites.app/)

Your README worked on your laptop in March. This elf tries it on a computer that has never met you.

Hand it a GitHub link. It gets a brand-new Fly Sprite, pastes your README step by step, and stops where it falls apart.
Then Gemini suggests a fix, and the elf proves that fix on a *second* brand-new Sprite before showing you. In a sweater.

**Try it, no sign-in:** <https://sar-home-capd7.sprites.app>

- **[Watch a real run](https://sar-home-capd7.sprites.app/#replay):** broken, fixed, proven. It is a recording, so it is instant and never runs out.
- **Run it yourself:** paste <https://github.com/AryanMashalkar/wobbly-toy>, our own project with a deliberate mistake.
- **[Check its pockets](https://sar-home-capd7.sprites.app/proof):** no API keys inside, and a live test of what a runner is refused.
- **Judging?** [JUDGE.md](JUDGE.md) takes a minute.

**It has already been useful once.** While testing on well-known projects we found that Nextcloud Calendar's README told
developers to run two commands that no longer exist. Our fix, [nextcloud/calendar#9554](https://github.com/nextcloud/calendar/pull/9554),
was merged on Dec 30, 2026. One test command was executed on a single test file; the composer one was verified by reading.
It was found and drafted with Claude Code while testing, not by the web page.

Built for Fly.io Hack-mas 2026. Python standard library only, no build step.

## What happens to your README

```
 your link ──> home Sprite ──> runner Sprite #1          clone, then run each step
               (the elf)         checkpoint before every step
                  │              broke? rewind to just before it, try once more
                  │              still broken? now it is the README's problem
                  │
                  ├──> Gemini, through a Sprites connector    suggests the smallest fix
                  │
                  └──> runner Sprite #2          never touched before: the fix has to work here
```

1. **A new computer per attempt.** A runner is a Sprite that exists for one README and is then deleted. In our last test
   it was ready for a stranger's code in about 2 seconds, checks included.
2. **Rewind before blaming.** Networks hiccup. Before the elf calls a step broken, it restores the checkpoint taken just
   before that step and tries again. Normally only a step that fails twice counts; if the
   second try could not happen, the run says nothing about a rewind.
3. **Not every failure is the README's fault.** No Docker here, no Go, no key for your service? That is "needs
   environment", not "broken".
4. **A fix has to earn it.** Gemini's answer is streamed, checked for cheating (`|| true` is not a repair), and run on the
   second Sprite. Anything less is labelled "suggestion, unproven".
5. **It lives there.** The home Sprite sleeps when nobody needs it. A schedule wakes it each morning to re-check its
   owner's projects.
6. **The sweater remembers.** Every finished run is knitted in for good: a neat row if it assembled, an ugly patch if it
   broke, a grey tag if it needed a tool we don't have. Never whose it was.

## Badge

When a README assembles, the page gives you a badge for it: `https://sar-home-capd7.sprites.app/badge/OWNER/PROJECT.svg`.
It shows the last run, and is grey, never red, for anything else.

## Run the tests

They need Python 3 and git, and use no Fly.io account. From the project folder:

```bash
python3 -m unittest discover -s tests -t .
```

`python3 preview_local.py` shows the page at <http://127.0.0.1:8099> with made-up jobs.

To run your own elf, see [DEPLOY.md](DEPLOY.md).

## Safety, honestly

README code is **untrusted** and really runs. The protections:

- Runners get no secrets, environment variables or files from the home Sprite, and are deleted after each attempt.
- Connectors are deny-by-default and granted to `sar-home` only. This is the real boundary.
- Before running anything, each runner tries your connectors. If one answers, the job is refused. This is a
  backstop: it only tries the connectors the home Sprite knows about.
- Runners hold no service grants, so they cannot create or control Sprites. Each one is checked before it is used.
  They get no network policy: a Sprite cannot set one on the Sprites it creates.

What can still go wrong:

- **Runners have open internet access** for as long as a job lasts. Someone could use them to send spam, scan hosts or
  mine coins, under your account. The caps limit how much, not whether. Make the URL public only for as long as you
  need, and read Fly.io's terms.
- **If the home Sprite is compromised**, the attacker can use whatever its connectors allow: create Sprites with
  any name (the grant's label does not limit `create`, so this costs money and could create one that matches
  `sar-home`); run code in and delete Sprites labelled `sar-runner`; and spend Gemini quota.
- **A fix is text suggested by a model that read an untrusted README.** Read the diff before you use it.
- A job link is unguessable but not private: anyone who has it sees the output.

## Cost

A job uses up to 3 runners (1 test, 2 fix attempts), two jobs run at a time, and each step is cut off after 120
seconds. The worst case is about 30 minutes per runner. `SAR_DAILY_CAP` is the main brake (code default 60; the
example uses 20). Two things are outside it: the morning checks, and the live test on the proof page (one Sprite for a few
seconds, at most one every 10 minutes and 40 a day). Check the Sprites dashboard after the first day.

## Limits

- A step that fails is tried once more after a rewind, unless it ran for a minute or longer.
- The code also holds two unfinished extras that are switched off and that the page does not offer.
- Public GitHub repositories only. Shell blocks only, first 40,000 characters of the README, first 15 steps.
- A step with a blank such as `<your key>` stops the run rather than guessing.
- A step still running after 120 seconds (a dev server, or also a very slow install) stops the run with its own
  "still running" verdict. It is not called broken, and later steps are not tried.
- "Verified" means the step, visibly repaired, exited 0 on a clean machine: every original command still runs, with
  at most small path, name or flag corrections, plus recognised setup (install, `cd`, `mkdir`, `export`) before it.
  Any other suggestion that exits 0 is shown as "suggestion, unproven". It does not mean
  the project works: a small name correction can still pick the wrong file or package, so read the diff.
- A step that needs Docker, a language or tool this computer lacks, another version of one, or a key for an outside
  service is "needs environment". That is not the README's mistake, so it is not called broken.
- Steps that wait for typing (`read`, logins, editors) are "can't judge", and stop the run. Detection is by pattern; a script that prompts on its own may still show as broken.
- Where the README offers alternatives (npm, Docker, from source, "Or:"), one is followed and the rest are marked
  skipped. Recognised by heading or label wording only.
- Blocks under macOS or Windows headings, and blocks using `brew` or `winget`, are skipped. Parsing is heuristic.
- The per-visitor limit relies on the `Fly-Client-IP` header, which we have not confirmed Sprite URLs set or protect.
  Without the header there is no per-visitor limit. If visitors can forge it, they can dodge that limit; the hourly
  cap then stops a burst, but someone persistent can still use up the day's cap.
