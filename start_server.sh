#!/usr/bin/env bash
set -euo pipefail

SESSION="turtlewow"
SERVER_BIN="$HOME/tortoise-wow/server/bin"
SERVER_ETC="$HOME/tortoise-wow/server/etc"

# ---- Pre-flight checks -------------------------------------------------------

# 1. tmux
if ! command -v tmux >/dev/null 2>&1; then
    echo "[INFO] Installing tmux..."
    sudo apt-get update && sudo apt-get install -y tmux
fi

# 2. MariaDB
if ! mariadb-admin ping --silent >/dev/null 2>&1; then
    echo "[INFO] Starting MariaDB..."
    sudo service mariadb start
    for _ in $(seq 1 15); do
        mariadb-admin ping --silent >/dev/null 2>&1 && break
        sleep 1
    done
    if ! mariadb-admin ping --silent >/dev/null 2>&1; then
        echo "[ERROR] MariaDB failed to start." >&2
        exit 1
    fi
fi
echo "[OK] MariaDB is running."

# 3. Windows Ollama (non-fatal)
WIN_HOST=$(ip route | awk '/default/ {print $3}')
OLLAMA_URL="http://${WIN_HOST}:11434"
if curl -sf --max-time 2 "${OLLAMA_URL}/api/tags" >/dev/null 2>&1; then
    echo "[OK] Windows Ollama reachable at ${OLLAMA_URL}"
else
    echo "[WARN] Windows Ollama not reachable at ${OLLAMA_URL} (start Ollama on Windows if using LLM bots)"
fi

# ---- Session ------------------------------------------------------------------

# If already running, just re-attach
if tmux has-session -t "$SESSION" 2>/dev/null; then
    echo "[INFO] Session '$SESSION' already exists — attaching."
    exec tmux attach-session -t "$SESSION"
fi

# Create session: server window (realmd | mangosd), ops window
REALMD_PANE=$(tmux new-session -d -s "$SESSION" -n "server" -c "$SERVER_BIN" -P -F "#{pane_id}")
MANGOSD_PANE=$(tmux split-window -h -t "$REALMD_PANE" -c "$SERVER_BIN" -P -F "#{pane_id}")
OPS_PANE=$(tmux new-window -t "$SESSION" -n "ops" -c "$HOME/tortoise-wow" -P -F "#{pane_id}")

tmux set-option -t "$SESSION" mouse on
tmux set-option -t "$SESSION" history-limit 50000

# Launch daemons
tmux send-keys -t "$REALMD_PANE" "./realmd -c ../etc/realmd.conf" C-m
tmux send-keys -t "$MANGOSD_PANE" "sleep 2 && ./mangosd -c ../etc/mangosd.conf" C-m

# Prepare ops window
tmux send-keys -t "$OPS_PANE" "export OLLAMA_URL='${OLLAMA_URL}'; echo \"OLLAMA_URL=\$OLLAMA_URL\"" C-m

# Focus mangosd and attach
tmux select-window -t "${SESSION}:server"
tmux select-pane -t "$MANGOSD_PANE"
exec tmux attach-session -t "$SESSION"
