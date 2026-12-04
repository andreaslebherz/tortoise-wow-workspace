#!/usr/bin/env bash
# Installs the staged party-finder build and proves it on the running server, without a client.
#   1. `.server shutdown 5` in tmux turtlewow:server.1, waits for mangosd to exit
#   2. backs up server/bin/mangosd (mangosd.bak-20261129) and installs server/bin/mangosd.new
#   3. starts mangosd in the same pane, waits for the party finder to report "on"
#   4. runs `.bot run party selftest <map>` for RFC (389), SFK (33), Frostmane Hollow (822)
#   5. prints the PASS/FAIL lines from the server log
# Run it only while nobody is logged in.
set -euo pipefail

BIN=~/tortoise-wow/server/bin
LOGS=~/tortoise-wow/server/logs
PANE=turtlewow:server.1

STAGED=1
[[ -x "$BIN/mangosd.new" ]] || { STAGED=0; echo "no staged build at $BIN/mangosd.new: restarting the installed one"; }
PID=$(ps aux | grep '[.]/mangosd' | awk '{print $2}' | head -1 || true)

if [[ -n "$PID" ]]; then
    echo "=== shutting down mangosd (pid $PID) ==="
    tmux send-keys -t "$PANE" ".server shutdown 5" Enter
    for i in $(seq 1 90); do
        kill -0 "$PID" 2>/dev/null || { echo "exited after ${i}s"; break; }
        sleep 1
    done
    if kill -0 "$PID" 2>/dev/null; then
        echo "mangosd still running after 90 s, stopping here"; exit 1
    fi
fi

if [[ "$STAGED" == 1 ]]; then
    echo "=== installing the new binary ==="
    [[ -e "$BIN/mangosd.bak-20261129" ]] || cp "$BIN/mangosd" "$BIN/mangosd.bak-20261129"
    mv "$BIN/mangosd.new" "$BIN/mangosd"
fi

echo "=== starting mangosd ==="
BEFORE=$(ls -1 "$LOGS"/server_*.log | tail -1)
tmux send-keys -t "$PANE" "./mangosd -c ../etc/mangosd.conf" Enter
LOG=""
for i in $(seq 1 180); do
    NEWEST=$(ls -1 "$LOGS"/server_*.log | tail -1)
    if [[ "$NEWEST" != "$BEFORE" ]]; then LOG="$NEWEST"; fi
    if [[ -n "$LOG" ]] && grep -q "party finder: on" "$LOG"; then
        echo "party finder on after ${i}s ($LOG)"; break
    fi
    sleep 1
done
[[ -n "$LOG" ]] && grep -q "party finder: on" "$LOG" || { echo "no 'party finder: on' within 180 s; check the pane"; exit 1; }

# The pool needs a moment to log its bots in before there are free bots to group.
echo "=== waiting 60 s for the bot pool ==="
sleep 60
for MAP in 389 33 822; do
    echo "=== selftest map $MAP ==="
    tmux send-keys -t "$PANE" ".bot run party selftest $MAP" Enter
    sleep 6
done
echo
echo "=== results ==="
grep -E "party finder: (selftest|on)" "$LOG" | cut -c12-
echo
grep -cE "party finder: selftest FAIL" "$LOG" | xargs -I{} echo "FAIL lines: {}"
echo "errors.log new lines mentioning party finder:"
grep -i "party finder\|PartyFinder" ~/tortoise-wow/server/logs/errors.log | tail -5 || true
