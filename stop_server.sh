#!/usr/bin/env bash
set -euo pipefail

SESSION="turtlewow"

if ! tmux has-session -t "$SESSION" 2>/dev/null; then
    echo "[INFO] No tmux session '$SESSION' found — server is not running."
    exit 0
fi

echo "[INFO] Sending graceful shutdown to mangosd..."
# The right pane of the "server" window is mangosd — send ".server shutdown 5"
MANGOSD_PANE="${SESSION}:server.1"
tmux send-keys -t "$MANGOSD_PANE" ".server shutdown 5" C-m

echo "[INFO] Waiting for mangosd to shut down (up to 15s)..."
for i in $(seq 1 15); do
    # Check if the pane's shell is back (mangosd exited) by looking for a prompt
    if ! tmux capture-pane -t "$MANGOSD_PANE" -p 2>/dev/null | grep -q "mangos>"; then
        # Once the server shutdown text disappears or pane is gone, we're likely done
        sleep 1
    fi
    sleep 1
done

echo "[INFO] Stopping realmd..."
REALMD_PANE="${SESSION}:server.0"
tmux send-keys -t "$REALMD_PANE" C-c
sleep 2

echo "[INFO] Killing tmux session '$SESSION'..."
tmux kill-session -t "$SESSION" 2>/dev/null || true

echo "[OK] Server stopped and tmux session destroyed."
