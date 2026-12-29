#!/usr/bin/env bash
# Run inside the home Sprite, from this folder, after filling in sar.env (see README.md).
set -euo pipefail
cd "$(dirname "$0")"
[ -f sar.env ] || { echo "Create sar.env first (see README.md)"; exit 1; }
chmod 600 sar.env
printf '%s\n' '#!/usr/bin/env bash' 'cd "$(dirname "$0")"' 'set -a; . ./sar.env; set +a' 'exec python3 server.py' > run.sh
sprite-env services create sar --cmd bash --args "$PWD/run.sh" --http-port 8080
