# Run your own elf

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

Other settings: `SAR_MODEL` (default: the newest stable Gemini Flash and Flash-Lite the connector lists, both asked at once), `SAR_PER_IP_HOUR` (4),
`SAR_HOURLY_CAP` (all visitors together; a quarter of the daily cap, at least twice the per-visitor limit),
`SAR_DATA` (`./data`).

## First run checks

- [ ] A toy repo with a good README ends in "It assembled".
- [ ] A broken one shows the failing step, and the runner is gone from `sprite list` afterwards.
- [ ] A README step `sprite-env sprite create '{}'` fails.
- [ ] Temporarily widen one connector to allow all sprites: jobs must now be refused. Then restore it.
- [ ] A step such as `sleep 150` shows "still-running", not an elf trip.
- [ ] Restart the service during a job: it starts again, and no `sar-run-*` Sprite is left behind.

## Daily rounds

Set `SAR_WATCH=owner/project,owner/other` in `sar.env` before `./deploy.sh`. It adds a Sprite automation that runs
`rounds.py` at 03:30 UTC, waking the Sprite if needed. Each project is checked at most once in 20 hours. These checks
do not count against the visitors' daily cap, and only a program on the home Sprite can start them.

## Develop

```
python3 -m unittest discover -s tests -t .   # one page test also needs node
python3 demo_local.py    # http://127.0.0.1:8080, trusted toy project only; LocalRunner is NOT a sandbox
```
