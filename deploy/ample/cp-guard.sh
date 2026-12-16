#!/bin/sh
# CoinPilot release guard. Runs every minute from a systemd timer on the Ample server.
# Healthy release  -> marked .cp_healthy.
# Unhealthy 3 checks in a row on a release that was never healthy -> roll back to the previous
# release (only if that one was marked healthy), using the unit file Ample saved before activating.
# Deployment path and service name live in the server environment, not in git.
if [ -f "${CP_GUARD_ENV:-/var/lib/coinpilot/guard.env}" ]; then
  # shellcheck disable=SC1091
  . "${CP_GUARD_ENV:-/var/lib/coinpilot/guard.env}"
fi
D=${CP_GUARD_DEPLOY_DIR:-}
SVC=${CP_GUARD_SERVICE:-}
if [ -z "$D" ] || [ -z "$SVC" ]; then
  echo "cp-guard: set CP_GUARD_DEPLOY_DIR and CP_GUARD_SERVICE" >&2
  exit 0
fi
LOG=/var/lib/coinpilot/guard.log
F=/var/lib/coinpilot/guard.fails
CUR=$(readlink -f "$D/current") || exit 0
PORT=${CP_GUARD_PORT:-3002}
if curl -fsS -m 8 -o /dev/null "http://127.0.0.1:${PORT}/api/health"; then
  [ -f "$CUR/.cp_healthy" ] || { touch "$CUR/.cp_healthy"; echo "$(date -u +%FT%TZ) ok $(basename "$CUR")" >> "$LOG"; }
  echo 0 > "$F"; exit 0
fi
n=$(( $(cat "$F" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$F"
[ "$n" -ge 3 ] || exit 0
[ -f "$CUR/.cp_healthy" ] && { echo "$(date -u +%FT%TZ) down $(basename "$CUR") (was healthy before, not rolling back)" >> "$LOG"; echo 0 > "$F"; exit 0; }
PREV=$(cat "$CUR/.ample-previous-current" 2>/dev/null)
if [ -n "$PREV" ] && [ -f "$PREV/.cp_healthy" ] && [ -f "$CUR/.ample-previous.service" ]; then
  cp "$CUR/.ample-previous.service" /etc/systemd/system/$SVC.service
  ln -sfn "$PREV" "$D/current.cpg" && mv -T "$D/current.cpg" "$D/current"
  systemctl daemon-reload && systemctl restart $SVC
  echo "$(date -u +%FT%TZ) rollback $(basename "$CUR") -> $(basename "$PREV")" >> "$LOG"
else
  echo "$(date -u +%FT%TZ) down $(basename "$CUR"), no healthy previous release to roll back to" >> "$LOG"
fi
echo 0 > "$F"
