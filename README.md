# Some Assembly Required 🎄🧶

[![README assembled by the elf](https://sar-home-capd7.sprites.app/badge/AryanMashalkar/some-assembly-required.svg)](https://sar-home-capd7.sprites.app/)

A tacky-sweater elf that pastes your README into a brand-new computer, step by step, and tells you where it
falls apart. If a step breaks, Gemini suggests a change, the elf proves it on a second clean computer, and the
owner can open a pull request with it.

Built for Fly.io Hack-mas: a personal agent on a [Sprite](https://docs.fly.io/sprites) using Sprites connectors.
Python standard library only.

**Try it:** <https://sar-home-capd7.sprites.app> (up to 20 jobs a day in total). For a README with a deliberate mistake, paste
<https://github.com/AryanMashalkar/wobbly-toy>.

> **Status:** runs live on Fly.io Sprites, with Gemini through a Sprites connector. Pull requests and the voice are
> built but not switched on there, and have not been tried against the real services.

## How it works

1. The **home Sprite** serves the page and keeps job files in `data/`.
2. For each job it creates a throwaway **runner Sprite** named `sar-run-…`, clones your public repo, and runs up to
   15 shell blocks from the README, one by one. Then it deletes the runner.
3. Gemini (optional) suggests a fix for the first broken step. A second new runner tries it.
4. Deepgram (optional) reads the verdict aloud.
5. The owner, with a secret, can open a pull request on repositories listed in `SAR_PR_REPOS`.
6. Every morning a schedule wakes the home Sprite, and the elf checks its owner's own projects again (`SAR_WATCH`).
   The page shows the result under "My morning rounds", and says so when a README has just broken.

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
  backstop: it only tries the paths listed above.
- Runners hold no service grants, so they cannot create or control Sprites. Each one is checked before it is used.
  They get no network policy: a Sprite cannot set one on the Sprites it creates.

What can still go wrong:

- **Runners have open internet access** for as long as a job lasts. Someone could use them to send spam, scan hosts or
  mine coins, under your account. The caps limit how much, not whether. Make the URL public only for as long as you
  need, and read Fly.io's terms.
- **If the home Sprite is compromised**, the attacker can use whatever its connectors allow: create Sprites with
  any name (the grant's label does not limit `create`, so this costs money and could create one that matches
  `sar-home`); run code in and delete Sprites labelled `sar-runner`; spend Gemini and Deepgram
  quota; and write to the listed GitHub repositories, including their default branch if the connector's grant permits.
  Protect that branch.
- **A pull request carries text suggested by a model that read an untrusted README.** Read the diff before pressing
  the button, and again on GitHub.
- A job link is unguessable but not private: anyone who has it sees the output.

## Cost

A job uses up to 3 runners (1 test, 2 fix attempts), two jobs run at a time, and each step is cut off after 120
seconds. The worst case is about 30 minutes per runner. `SAR_DAILY_CAP` is the main brake (code default 60; the
example uses 20). Check the Sprites dashboard after the first day.

## Limits

- Public GitHub repositories only. Shell blocks only, first 40,000 characters of the README, first 15 steps.
- A step with a blank such as `<your key>` stops the run rather than guessing.
- A step still running after 120 seconds (a dev server, or also a very slow install) stops the run with its own
  "still running" verdict. It is not called broken, and later steps are not tried.
- "Verified" means the step, visibly repaired, exited 0 on a clean machine: every original command still runs, with
  at most small path, name or flag corrections, plus recognised setup (install, `cd`, `mkdir`, `export`) before it.
  Any other suggestion that exits 0 is shown as "suggestion, unproven", with no pull request button. It does not mean
  the project works: a small name correction can still pick the wrong file or package, so read the diff.
- Steps that wait for typing (`read`, logins, editors) or need a Docker that is not there are "can't judge", and
  stop the run. Detection is by pattern; a script that prompts on its own may still show as broken.
- Where the README offers alternatives (npm, Docker, from source, "Or:"), one is followed and the rest are marked
  skipped. Recognised by heading or label wording only.
- Blocks under macOS or Windows headings, and blocks using `brew` or `winget`, are skipped. Parsing is heuristic.
- The per-visitor limit relies on the `Fly-Client-IP` header, which we have not confirmed Sprite URLs set or protect.
  Without the header there is no per-visitor limit. If visitors can forge it, they can dodge that limit; the hourly
  cap then stops a burst, but someone persistent can still use up the day's cap.
- The pull request needs the connector's account to be able to push to the repository (no forks).
