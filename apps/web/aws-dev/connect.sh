#!/usr/bin/env bash
# macOS development only. Use a dedicated SSH profile with a pinned host key.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${KINO_POS_CLIENT:?Cognito public client ID required}"
: "${KINO_POS_STORE:?Development store UUID required}"
: "${KINO_ELECTRON:?Path to the Electron executable required}"
: "${KINO_SSH_CONFIG:?Dedicated SSH configuration required}"
test -x "$KINO_ELECTRON"
test -f dist/aws-pos/aws-dev/index.html
profile=$(mktemp -d /tmp/kino-pos.XXXXXXXX)
export KINO_POS_SOCKET="$profile/core"
ssh -F "$KINO_SSH_CONFIG" -o StrictHostKeyChecking=yes -o BatchMode=yes \
  -o ExitOnForwardFailure=yes -N -L "$KINO_POS_SOCKET:127.0.0.1:8000" kino-dev &
tunnel=$!
cleanup() {
  kill "$tunnel" 2>/dev/null || true
  wait "$tunnel" || true
  rm -rf -- "$profile"
}
trap cleanup EXIT
for ((i=0; i<60; i++)); do
  kill -0 "$tunnel" || exit 1
  [[ -S "$KINO_POS_SOCKET" ]] && break
  sleep 0.2
done
curl --noproxy '*' --unix-socket "$KINO_POS_SOCKET" --max-time 6 -fsS http://localhost/health/ready >/dev/null
"$KINO_ELECTRON" "$PWD/aws-dev/main.cjs"
