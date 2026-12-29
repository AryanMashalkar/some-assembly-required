#!/usr/bin/env bash
# Run inside the home Sprite, from this folder, after filling in sar.env (see DEPLOY.md).
set -euo pipefail
cd "$(dirname "$0")"
[ -f sar.env ] || { echo "Create sar.env first (see DEPLOY.md)"; exit 1; }
chmod 600 sar.env
printf '%s\n' '#!/usr/bin/env bash' 'cd "$(dirname "$0")"' 'set -a; . ./sar.env; set +a' 'exec python3 server.py' > run.sh
sprite-env services create sar --cmd bash --args "$PWD/run.sh" --http-port 8080
# The elf's daily rounds of the projects in SAR_WATCH, 03:30 UTC. The schedule wakes this Sprite if it is asleep.
if grep -q '^SAR_WATCH=.' sar.env; then
  sprite-env automation create sar-rounds --cron '30 3 * * *' --exec --timeout 1800 --after sleep_if_woken -- /usr/bin/env python3 "$PWD/rounds.py"
fi
