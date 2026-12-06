#!/bin/zsh -f
# Start, stop or restart an isolated T3 server for zero-model tests: its own base
# dir and HOME, a loopback port, Workflows on, and no provider CLI on PATH, so no
# thread can reach a model. A real T3 home is never touched.
#
#   PA_ISO_BASE_DIR  base dir of the isolated server (default /tmp/pa-iso-t3)
#   PA_ISO_PORT      loopback port (default 3999)
#   T3_BIN           the t3 binary (default: `t3` on PATH, else ~/.local/bin/t3)
#
# Usage: iso-t3.sh start|stop|restart|clean
set -euo pipefail

BASE=${PA_ISO_BASE_DIR:-/tmp/pa-iso-t3}
PORT=${PA_ISO_PORT:-3999}
T3=${T3_BIN:-$(command -v t3 || print -r -- $HOME/.local/bin/t3)}
PIDFILE=$BASE/serve.pid
MARKER=$BASE/.pa-iso

[[ $BASE == /* ]] || { print -u2 "PA_ISO_BASE_DIR must be an absolute path"; exit 2; }
BASE=${BASE:A}
for real in ${T3CODE_HOME:-} $HOME/.t3; do
  [[ -n $real && $BASE == ${real:A} ]] && { print -u2 "refusing to use the real T3 home $real"; exit 2; }
done
# Only a directory this script created (it holds the marker) or an empty one is used.
if [[ -d $BASE && ! -f $MARKER && -n $(ls -A "$BASE" 2>/dev/null) ]]; then
  print -u2 "$BASE exists and was not created by $0; choose another PA_ISO_BASE_DIR"; exit 2
fi

# The pid in PIDFILE, only if it is still the server this script started for BASE.
own_pid() {
  [[ -f $PIDFILE ]] || return 1
  local pid=$(<$PIDFILE)
  kill -0 "$pid" 2>/dev/null || return 1
  [[ $(ps -o command= -p "$pid" 2>/dev/null) == *"--base-dir $BASE"* ]] || return 1
  print -r -- $pid
}

start() {
  local pid
  if pid=$(own_pid); then
    print "already running: pid $pid"; return 0
  fi
  [[ -x $T3 ]] || { print -u2 "no t3 binary at $T3; set T3_BIN"; return 1; }
  if lsof -nP -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1; then
    print -u2 "port $PORT is in use by another process"; return 1
  fi
  mkdir -p "$BASE/userdata" "$BASE/workflows" "$BASE/home" "$BASE/tmp"
  : > "$MARKER"
  [[ -f $BASE/userdata/settings.json ]] || print '{"workflowsEnabled": true}' > "$BASE/userdata/settings.json"
  env -i HOME="$BASE/home" PATH=/usr/bin:/bin TMPDIR="$BASE/tmp/" T3CODE_HOME="$BASE" \
    T3CODE_TELEMETRY_ENABLED=false \
    "$T3" serve --host 127.0.0.1 --port "$PORT" --no-browser --base-dir "$BASE" "$BASE/home" \
    >>"$BASE/serve.log" 2>&1 &
  print $! > "$PIDFILE"
  for _ in {1..120}; do
    if curl -fsS -o /dev/null --max-time 2 "http://127.0.0.1:$PORT/" 2>/dev/null; then
      print "started: pid $(<$PIDFILE) port $PORT base $BASE"; return 0
    fi
    kill -0 "$(<$PIDFILE)" 2>/dev/null || { print -u2 "server exited; see $BASE/serve.log"; return 1; }
    sleep 0.5
  done
  print -u2 "server did not answer on $PORT within 60s"; return 1
}

stop() {
  local pid
  if pid=$(own_pid); then
    kill -TERM "$pid"
    for _ in {1..40}; do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
    kill -0 "$pid" 2>/dev/null && kill -KILL "$pid"
  fi
  rm -f "$PIDFILE"
  print "stopped"
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  clean)
    stop
    if [[ -f $MARKER ]]; then rm -rf "$BASE"; print "removed $BASE"; else print "nothing to remove at $BASE"; fi ;;
  *) print -u2 "usage: $0 start|stop|restart|clean"; exit 2 ;;
esac
