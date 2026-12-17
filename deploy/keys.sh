#!/bin/sh
# Write a .env with two fresh keys, for docker compose.
#
#   sh deploy/keys.sh
#
# Refuses to overwrite an existing .env, because the agent key is in your
# MCP client's config and regenerating it silently would leave the client
# holding a key the farm no longer knows.
#
# The keys are generated and checked before anything is written. An
# earlier version trusted `command -v python`, which on Windows finds the
# Microsoft Store stub: it prints an advert to stderr, produces nothing,
# and exits cleanly, so the script wrote a .env with two empty keys and
# said it had worked. A key this file cannot prove it generated is worse
# than no file at all.

set -eu

cd "$(dirname "$0")/.."

if [ -f .env ]; then
    echo ".env exists. Delete it first if you really want new keys."
    echo "Changing them means updating your MCP client config too."
    exit 1
fi

# The first one that actually runs, not the first one on PATH.
PY=""
for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if [ "$("$candidate" -c 'print("ok")' 2>/dev/null)" = "ok" ]; then
            PY="$candidate"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "No working python found. Tried python3, python and py."
    echo "The keys are 32 random characters; any generator will do:"
    echo "  AGRIBENCH_AGENT_KEY=agent-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    echo "  AGRIBENCH_ADMIN_KEY=admin-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    echo "Write those two lines into .env yourself and run compose again."
    exit 1
fi

new_key() {
    "$PY" -c 'import secrets; print(secrets.token_urlsafe(24))'
}

AGENT="agent-$(new_key)"
ADMIN="admin-$(new_key)"

# 24 random bytes is 32 characters of base64url, so anything much shorter
# than that means the generator gave us nothing and we must not write it.
for key in "$AGENT" "$ADMIN"; do
    if [ "${#key}" -lt 30 ]; then
        echo "$PY produced no key. Nothing written."
        exit 1
    fi
done

if [ "$AGENT" = "$ADMIN" ]; then
    echo "both keys came out the same. Nothing written."
    exit 1
fi

printf 'AGRIBENCH_AGENT_KEY=%s\nAGRIBENCH_ADMIN_KEY=%s\n' "$AGENT" "$ADMIN" > .env
chmod 600 .env

echo "wrote .env with two fresh keys."
echo "The agent key goes in your MCP client. The admin key is yours."
echo "Neither is printed here; read them with:  cat .env"
