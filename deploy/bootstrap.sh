#!/bin/sh
# Set up AgriBench on a fresh Debian or Ubuntu VM. Run it with sudo, from
# inside a clone of the repository:
#
#   sudo sh deploy/bootstrap.sh
#
# It creates the service user, generates the two key files if they are
# not already there, installs both units and starts them. Running it
# again is safe: existing keys are left alone, so a second run after a
# `git pull` just restarts the services on the new code.
#
# What it deliberately does NOT do: install Tailscale, open any port, or
# touch the firewall. The farm and the bridge both listen on localhost
# only. See DEPLOY.md.

set -eu

APP=/opt/agribench
USER_NAME=agribench
CONF=/etc/agribench
PYTHON=/usr/bin/python3

say() { printf '\n== %s\n' "$1"; }
die() { printf 'bootstrap: %s\n' "$1" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run this with sudo"
[ -f run.py ] || die "run this from inside the clone, where run.py is"
[ -f deploy/agribench.service ] || die "deploy/ is missing: is this the repo?"

SRC=$(pwd)
command -v "$PYTHON" >/dev/null 2>&1 || die "$PYTHON not found. apt-get install python3"

say "python"
"$PYTHON" --version

# --------------------------------------------------------------- the user
say "service user"
if id "$USER_NAME" >/dev/null 2>&1; then
    echo "$USER_NAME exists"
else
    useradd --system --create-home --home-dir "$APP" "$USER_NAME"
    echo "created $USER_NAME"
fi

# ---------------------------------------------------------------- the code
say "code in $APP"
if [ "$SRC" != "$APP" ]; then
    mkdir -p "$APP"
    # -a keeps the git metadata, so `git pull` works in place afterwards.
    cp -a "$SRC"/. "$APP"/
    echo "copied $SRC -> $APP"
else
    echo "already in place"
fi
mkdir -p "$APP/runs" "$APP/data"
chown -R "$USER_NAME:$USER_NAME" "$APP"

# ---------------------------------------------------------------- the keys
# The environment wins over everything in the config, and these two files
# are the environment. Generated once and kept, because a 24/7 farm
# reboots and a new agent key every time would lock out a bridge that
# was working yesterday.
say "keys in $CONF"
mkdir -p "$CONF"
if [ -f "$CONF/farm.env" ]; then
    echo "farm.env exists, leaving it alone"
else
    AGENT_KEY="agent-$("$PYTHON" -c 'import secrets;print(secrets.token_urlsafe(24))')"
    ADMIN_KEY="admin-$("$PYTHON" -c 'import secrets;print(secrets.token_urlsafe(24))')"
    printf 'AGRIBENCH_AGENT_KEY=%s\nAGRIBENCH_ADMIN_KEY=%s\n' \
        "$AGENT_KEY" "$ADMIN_KEY" > "$CONF/farm.env"
    echo "generated farm.env"
fi
# The bridge gets the agent key alone. Two files rather than one, because
# the bridge must never be able to approve a loan.
grep '^AGRIBENCH_AGENT_KEY=' "$CONF/farm.env" > "$CONF/agent.env"
# systemd reads an EnvironmentFile as root before it drops privileges, so
# the service user never needs to open these at all.
chown root:root "$CONF/farm.env" "$CONF/agent.env"
chmod 600 "$CONF/farm.env" "$CONF/agent.env"

# ------------------------------------------------------------- smoke test
# A game year on a virtual clock, before anything is installed as a
# service. If this fails the server would have failed too, and finding
# out here is cheaper than finding out from journalctl.
say "smoke test: one game year, headless"
su -s /bin/sh "$USER_NAME" -c "cd $APP && $PYTHON run.py headless 7 1" \
    | tail -n 6

# -------------------------------------------------------------- the units
say "services"
cp "$APP/deploy/agribench.service" "$APP/deploy/agribench-mcp.service" \
   /etc/systemd/system/
systemctl daemon-reload
systemctl enable agribench agribench-mcp
systemctl restart agribench
# The bridge reads its tool list from the farm at startup, so give the
# farm a moment to bind before starting it. Requires= handles ordering,
# not readiness.
sleep 3
systemctl restart agribench-mcp
sleep 2

say "state"
# journalctl rather than a bare "failed": the reason is the useful part,
# and the alternative is the owner finding out from an agent's first move.
for unit in agribench agribench-mcp; do
    if ! systemctl is-active --quiet "$unit"; then
        printf '\n%s did not start. Its last words:\n' "$unit"
        journalctl -u "$unit" -n 15 --no-pager || true
    fi
done

systemctl is-active agribench   >/dev/null && echo "farm:   running" || echo "farm:   NOT running"
systemctl is-active agribench-mcp >/dev/null && echo "bridge: running" || echo "bridge: NOT running"

if command -v curl >/dev/null 2>&1; then
    echo "health: $(curl -s --max-time 5 http://127.0.0.1:8900/health || echo unreachable)"
fi

say "the agent key, for your MCP client"
grep '^AGRIBENCH_AGENT_KEY=' "$CONF/farm.env" | cut -d= -f2-

cat <<'NEXT'

Next:

  1. Install Tailscale and join your tailnet:
         curl -fsSL https://tailscale.com/install.sh | sh
         sudo tailscale up --ssh
  2. Publish the bridge to the tailnet only:
         sudo tailscale serve --bg --https=443 localhost:8900
  3. Point your MCP client at https://<this-host>.<tailnet>.ts.net/mcp
     with the agent key above.

Watch it:  journalctl -u agribench -f
Report:    sudo -u agribench python3 /opt/agribench/run.py report 7
NEXT
