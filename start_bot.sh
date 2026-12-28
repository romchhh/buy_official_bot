#!/bin/bash
# Usage: ./start_bot.sh {start|stop|restart|status}
# Default: start (background via nohup)

set -u

BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BOT_DIR" || exit 1

PID_FILE="$BOT_DIR/bot.pid"
LOG_FILE="$BOT_DIR/bot.log"
MAIN_PY="$BOT_DIR/main.py"

if [ -f "$BOT_DIR/.venv/bin/activate" ]; then
  # shellcheck source=/dev/null
  source "$BOT_DIR/.venv/bin/activate"
elif [ -f "$BOT_DIR/myenv/bin/activate" ]; then
  # shellcheck source=/dev/null
  source "$BOT_DIR/myenv/bin/activate"
elif [ -f "$BOT_DIR/venv/bin/activate" ]; then
  # shellcheck source=/dev/null
  source "$BOT_DIR/venv/bin/activate"
fi

if [ -x /usr/local/bin/python3 ]; then
  PYTHON_BIN="/usr/local/bin/python3"
else
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

_pid_alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

_read_pid() {
  if [ -f "$PID_FILE" ]; then
    tr -d '[:space:]' < "$PID_FILE"
  fi
}

_find_bot_pids() {
  local pid cwd
  {
    pgrep -f "$MAIN_PY" 2>/dev/null || true
    pgrep -f "python3 main.py" 2>/dev/null || true
    pgrep -f "python main.py" 2>/dev/null || true
  } | awk 'NF && !seen[$1]++' | while IFS= read -r pid; do
    cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')"
    if [ "$cwd" = "$BOT_DIR" ]; then
      echo "$pid"
    fi
  done
}

is_running() {
  local pid
  pid="$(_read_pid)"
  if _pid_alive "$pid"; then
    return 0
  fi
  # Fallback: process exists but pid file is missing/stale
  local found
  found="$(_find_bot_pids)"
  [ -n "$found" ]
}

start_bot() {
  if is_running; then
    local pid
    pid="$(_read_pid)"
    if ! _pid_alive "$pid"; then
      pid="$(_find_bot_pids | awk 'NR==1{print; exit}')"
    fi
    echo "Bot already running (PID ${pid:-?})"
    return 0
  fi

  if [ ! -f "$MAIN_PY" ]; then
    echo "ERROR: $MAIN_PY not found"
    return 1
  fi

  nohup "$PYTHON_BIN" "$MAIN_PY" >> "$LOG_FILE" 2>&1 &
  local pid=$!
  echo "$pid" > "$PID_FILE"
  sleep 0.5
  if _pid_alive "$pid"; then
    echo "Bot started (PID $pid)"
    echo "Log: $LOG_FILE"
  else
    echo "ERROR: bot failed to start — check $LOG_FILE"
    rm -f "$PID_FILE"
    return 1
  fi
}

stop_bot() {
  local pids=()
  local pid
  pid="$(_read_pid)"
  if _pid_alive "$pid"; then
    pids+=("$pid")
  fi

  local found
  found="$(_find_bot_pids)"
  if [ -n "$found" ]; then
    while IFS= read -r p; do
      [ -n "$p" ] || continue
      local already=0
      for x in "${pids[@]:-}"; do
        [ "$x" = "$p" ] && already=1 && break
      done
      [ "$already" -eq 0 ] && pids+=("$p")
    done <<< "$found"
  fi

  if [ "${#pids[@]}" -eq 0 ]; then
    echo "Bot is not running"
    rm -f "$PID_FILE"
    return 0
  fi

  echo "Stopping bot (PID ${pids[*]})…"
  for p in "${pids[@]}"; do
    kill "$p" 2>/dev/null || true
  done

  local i=0
  while [ "$i" -lt 20 ]; do
    local alive=0
    for p in "${pids[@]}"; do
      _pid_alive "$p" && alive=1 && break
    done
    [ "$alive" -eq 0 ] && break
    sleep 0.25
    i=$((i + 1))
  done

  for p in "${pids[@]}"; do
    if _pid_alive "$p"; then
      echo "Force kill PID $p"
      kill -9 "$p" 2>/dev/null || true
    fi
  done

  rm -f "$PID_FILE"
  echo "Bot stopped"
}

restart_bot() {
  stop_bot
  sleep 1
  start_bot
}

status_bot() {
  local pid
  pid="$(_read_pid)"
  if _pid_alive "$pid"; then
    echo "Bot is running (PID $pid)"
    return 0
  fi
  local found
  found="$(_find_bot_pids)"
  if [ -n "$found" ]; then
    echo "Bot is running without pid file (PID $found)"
    return 0
  fi
  echo "Bot is not running"
  return 1
}

cmd="${1:-start}"
case "$cmd" in
  start)   start_bot ;;
  stop)    stop_bot ;;
  restart) restart_bot ;;
  status)  status_bot ;;
  *)
    echo "Usage: $0 {start|stop|restart|status}"
    exit 1
    ;;
esac
