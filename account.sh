#!/usr/bin/env bash
set -euo pipefail
# ---------------------------------------------------------------------------
# account.sh — manage Turtle WoW accounts (tw_logon database)
#
# Usage:
#   ./account.sh add       <username> <password> [rank]
#   ./account.sh delete    <username>
#   ./account.sh password  <username> <new_password>
#   ./account.sh rank      <username> <level>        # 0=player 1=observer 2=mod 3=dev 4=admin
#   ./account.sh lock      <username>
#   ./account.sh unlock    <username>
#   ./account.sh ban       <username>
#   ./account.sh unban     <username>
#   ./account.sh list      [pattern]                  # optional LIKE pattern
#   ./account.sh info      <username>
# ---------------------------------------------------------------------------

DB_NAME="tw_logon"

MYSQL_CMD="mysql"
if command -v mariadb >/dev/null 2>&1; then
    MYSQL_CMD="mariadb"
fi

sql() {
    sudo "$MYSQL_CMD" "$DB_NAME" -e "$1"
}

sql_silent() {
    sudo "$MYSQL_CMD" "$DB_NAME" -sNe "$1"
}

# vMaNGOS stores SHA1(upper(user):upper(pass)) in account.sha_pass_hash
make_hash() {
    local user="${1^^}"   # uppercase
    local pass="${2^^}"
    echo -n "${user}:${pass}" | sha1sum | awk '{print toupper($1)}'
}

usage() {
    echo "Usage: $0 {add|delete|password|rank|lock|unlock|ban|unban|list|info} [args...]"
    echo ""
    echo "  add       <user> <pass> [rank]      Create account (rank default: 0)"
    echo "  delete    <user>                     Delete account"
    echo "  password  <user> <new_pass>          Change password"
    echo "  rank      <user> <0-6>               Set rank (0=player 1=observer 2=mod 3=dev 4=admin 5=sigmachad 6=console)"
    echo "  lock      <user>                     Lock account (IP-lock)"
    echo "  unlock    <user>                     Unlock account"
    echo "  ban       <user>                     Ban account"
    echo "  unban     <user>                     Unban account"
    echo "  list      [pattern]                  List accounts (optional SQL LIKE pattern)"
    echo "  info      <user>                     Show account details"
    exit 1
}

account_exists() {
    local count
    count=$(sql_silent "SELECT COUNT(*) FROM account WHERE username = UPPER('$1');")
    [[ "$count" -gt 0 ]]
}

# ---------------------------------------------------------------------------

cmd_add() {
    local user="${1:?Username required}"
    local pass="${2:?Password required}"
    local rank="${3:-0}"

    if account_exists "$user"; then
        echo "[ERROR] Account '${user}' already exists."
        exit 1
    fi

    local hash
    hash=$(make_hash "$user" "$pass")

    sql "INSERT INTO account (username, sha_pass_hash, rank) VALUES (UPPER('$user'), '$hash', $rank);"
    echo "[OK] Account '${user}' created (rank=$rank)."
}

cmd_delete() {
    local user="${1:?Username required}"

    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi

    read -rp "Delete account '${user}' — are you sure? [y/N] " confirm
    if [[ "${confirm,,}" != "y" ]]; then
        echo "Cancelled."
        exit 0
    fi

    local id
    id=$(sql_silent "SELECT id FROM account WHERE username = UPPER('$user');")
    sql "DELETE FROM account WHERE id = $id;"
    echo "[OK] Account '${user}' deleted."
}

cmd_password() {
    local user="${1:?Username required}"
    local pass="${2:?New password required}"

    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi

    local hash
    hash=$(make_hash "$user" "$pass")
    sql "UPDATE account SET sha_pass_hash = '$hash', v = NULL, s = NULL, sessionkey = NULL WHERE username = UPPER('$user');"
    echo "[OK] Password updated for '${user}'."
}

cmd_rank() {
    local user="${1:?Username required}"
    local rank="${2:?Rank required (0-6)}"

    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi

    sql "UPDATE account SET rank = $rank WHERE username = UPPER('$user');"
    echo "[OK] '${user}' rank set to $rank."
}

cmd_lock() {
    local user="${1:?Username required}"
    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi
    sql "UPDATE account SET locked = 1 WHERE username = UPPER('$user');"
    echo "[OK] Account '${user}' locked."
}

cmd_unlock() {
    local user="${1:?Username required}"
    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi
    sql "UPDATE account SET locked = 0 WHERE username = UPPER('$user');"
    echo "[OK] Account '${user}' unlocked."
}

cmd_ban() {
    local user="${1:?Username required}"
    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi
    sql "UPDATE account SET banned = 1 WHERE username = UPPER('$user');"
    echo "[OK] Account '${user}' banned."
}

cmd_unban() {
    local user="${1:?Username required}"
    if ! account_exists "$user"; then
        echo "[ERROR] Account '${user}' not found."
        exit 1
    fi
    sql "UPDATE account SET banned = 0 WHERE username = UPPER('$user');"
    echo "[OK] Account '${user}' unbanned."
}

cmd_list() {
    local pattern="${1:-}"
    if [[ -n "$pattern" ]]; then
        sql "SELECT id, username, rank, locked, banned, last_login FROM account WHERE username LIKE UPPER('$pattern') ORDER BY username;"
    else
        sql "SELECT id, username, rank, locked, banned, last_login FROM account ORDER BY username;"
    fi
}

cmd_info() {
    local user="${1:?Username required}"
    sql "SELECT id, username, rank, locked, banned, last_login, last_ip, online, expansion FROM account WHERE username = UPPER('$user');"
}

# ---------------------------------------------------------------------------

[[ $# -lt 1 ]] && usage

ACTION="$1"; shift
case "$ACTION" in
    add)       cmd_add "$@" ;;
    delete)    cmd_delete "$@" ;;
    password)  cmd_password "$@" ;;
    rank)      cmd_rank "$@" ;;
    lock)      cmd_lock "$@" ;;
    unlock)    cmd_unlock "$@" ;;
    ban)       cmd_ban "$@" ;;
    unban)     cmd_unban "$@" ;;
    list)      cmd_list "$@" ;;
    info)      cmd_info "$@" ;;
    *)         usage ;;
esac
