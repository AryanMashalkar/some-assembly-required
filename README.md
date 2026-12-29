# Some Assembly Required 🎄🧶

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

## Setup

Use a **separate Fly.io organization** with nothing else in it. The home Sprite is allowed to create Sprites in it.

### 1. Create the home Sprite

```
sprite create sar-home
sprite console -s sar-home
```

The name must not start with `sar-run-`.

### 2. Allow the home Sprite to manage runners (from your own computer)

```
fly sprites labels add sar-runner sar-home
for c in create exec destroy; do
  fly sprites grants create sar-$c --service sprite.$c --source sar-home --target-label sar-runner
done
```

A Sprite can only give the Sprites it creates labels it carries itself, so `sar-home` needs the label too. Always name
`sar-home` as the source, never the label: runners carry the label.

### 2b. Add connectors (Sprites dashboard, all optional)

| Connector | Needed for | Allowed endpoints |
|---|---|---|
| Google Gemini (optional) | fix suggestions | `/v1beta/models`, `/v1beta/models/*` |
| GitHub (optional) | pull requests | `/repos/OWNER/REPO`, `/repos/OWNER/REPO/*` |
| Deepgram (optional) | the elf's voice | `/v1/speak`, `/v1/models` |

For **every** connector, set the access policy to **name prefix `sar-home`**. Never use "allow all sprites", and
never a prefix such as `sar` or `sar-` that also matches the runners.

Endpoint lists are set through the API, not the dashboard (from your own computer):

```
curl -X PUT https://api.sprites.dev/v1/oauth/connections/CONNECTION_ID \
  -H "Authorization: Bearer $SPRITES_TOKEN" -H "Content-Type: application/json" \
  -d '{"access_policy":{"name_prefix":"sar-home","allowed_endpoints":["/v1beta/models","/v1beta/models/*"]}}'
```

### 3. Configure and start (inside `sar-home`)

Copy this folder in. From your own computer, in the folder that contains it (`--file` is `local:remote`; we have not
run this against a live Sprite):

```
tar czf sar.tgz --exclude=data --exclude=__pycache__ --exclude=sar.env some-assembly-required
sprite exec -s sar-home --file "$PWD/sar.tgz:/tmp/sar.tgz" -- tar xzf /tmp/sar.tgz -C /home/sprite
```

Then, back in `sprite console -s sar-home`, list your gateway URLs:

```
cd /home/sprite/some-assembly-required
sprite-env connectors list
```

Create `sar.env`:

```
GEMINI_BASE=            # gateway URL for Gemini, or leave empty
GITHUB_BASE=            # gateway URL for GitHub, or leave empty
DEEPGRAM_BASE=          # gateway URL for Deepgram, or leave empty
SAR_PR_REPOS=           # owner/repo,owner/other
SAR_OWNER_SECRET=       # long random string: python3 -c "import secrets;print(secrets.token_urlsafe(32))"
SAR_DAILY_CAP=20
```

Remove the comments and empty lines you don't use, then:

```
./deploy.sh
```

This registers `server.py` as a Sprite service on port 8080, so it comes back after a sleep or reboot.

### 4. Make the page public (from your own computer)

```
sprite config update --url-auth public -s sar-home
sprite url -s sar-home
```

Other settings: `SAR_MODEL` (default: newest stable Gemini Flash the connector lists, then the newest Flash-Lite if that one is busy), `SAR_PER_IP_HOUR` (4),
`SAR_HOURLY_CAP` (all visitors together; a quarter of the daily cap, at least twice the per-visitor limit),
`SAR_DATA` (`./data`).

## First run checks

- [ ] A toy repo with a good README ends in "It assembled".
- [ ] A broken one shows the failing step, and the runner is gone from `sprite list` afterwards.
- [ ] A README step `sprite-env sprite create '{}'` fails.
- [ ] Temporarily widen one connector to allow all sprites: jobs must now be refused. Then restore it.
- [ ] A step such as `sleep 150` shows "still-running", not an elf trip.
- [ ] Restart the service during a job: it starts again, and no `sar-run-*` Sprite is left behind.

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

## Develop

```
python3 -m unittest tests.test_sar tests.test_robust tests.test_regressions tests.test_judge   # the page test also needs node
python3 demo_local.py    # http://127.0.0.1:8080, trusted toy project only; LocalRunner is NOT a sandbox
```
