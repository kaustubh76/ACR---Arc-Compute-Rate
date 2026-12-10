#!/bin/bash
# Keep Proof-of-Print running on this Mac: the hourly producer and the Walrus
# worker, each restarted if it exits, with the Mac held awake while this runs.
#
#   scripts/proof_soak.sh start     # detaches; logs in ~/.acr-proof/logs/
#   scripts/proof_soak.sh status
#   scripts/proof_soak.sh stop
#
# Both children run under `env -i`, so nothing from your shell (and no repo
# .env) reaches them: keys come only from the private env file. caffeinate -s
# holds only on AC power, so keep the Mac plugged in with the lid open.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROOF_HOME="${PROOF_HOME:-$HOME/.acr-proof}"
ENV_FILE="$PROOF_HOME/env"
SPOOL="$PROOF_HOME/spool"
LOGS="$PROOF_HOME/logs"
PIDFILE="$PROOF_HOME/soak.pid"
CLEAN_PATH="$HOME/.local/bin:$HOME/.foundry/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"

supervise() {  # name, then the script and its args
  local name="$1"; shift
  while true; do
    echo "$(date -u +%FT%TZ) start $name" >> "$LOGS/soak.log"
    (cd "$ROOT" && env -i HOME="$HOME" PATH="$CLEAN_PATH" uv run python "$@" \
        --env-file "$ENV_FILE" --spool "$SPOOL") >> "$LOGS/$name.log" 2>&1
    code=$?
    echo "$(date -u +%FT%TZ) $name exited $code" >> "$LOGS/soak.log"
    # 4 = Morse refused authorization: restarting cannot fix that, so wait long.
    if [ "$code" -eq 4 ]; then sleep 900; else sleep 30; fi
  done
}

case "${1:-}" in
  start)
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
      echo "already running (pid $(cat "$PIDFILE"))"; exit 0
    fi
    mkdir -p "$LOGS"
    nohup "$0" run >> "$LOGS/soak.log" 2>&1 &
    echo $! > "$PIDFILE"
    echo "soak started (pid $!); logs in $LOGS"
    ;;
  run)
    caffeinate -dimsu -w $$ &
    supervise producer scripts/proof_press.py --loop &
    supervise worker scripts/walrus_worker.py --loop &
    wait
    ;;
  stop)
    if [ -f "$PIDFILE" ]; then
      pid="$(cat "$PIDFILE")"
      pkill -P "$pid" 2>/dev/null   # the supervise loops and caffeinate
      pkill -f "scripts/proof_press.py --loop --env-file $ENV_FILE" 2>/dev/null
      pkill -f "scripts/walrus_worker.py --loop --env-file $ENV_FILE" 2>/dev/null
      kill "$pid" 2>/dev/null; rm -f "$PIDFILE"; echo "soak stopped"
    else
      echo "not running"
    fi
    ;;
  status)
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
      echo "running (pid $(cat "$PIDFILE"))"
    else
      echo "not running"
    fi
    tail -n 5 "$LOGS/soak.log" 2>/dev/null
    ;;
  *)
    echo "usage: $0 start|status|stop"; exit 2 ;;
esac
