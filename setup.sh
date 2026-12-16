#!/usr/bin/env bash
set -euo pipefail

# RemoteDev42 bootstrap. Default target is /goinfre/$USER; override with GOINFRE_ROOT.
USER_NAME="${USER:-$(id -un)}"
BASE="${GOINFRE_ROOT:-/goinfre/$USER_NAME}"
PROJECT="$BASE/remote-dev-42"
TAILSCALE_VERSION="1.106.6"
ARCHIVE="tailscale_${TAILSCALE_VERSION}_amd64.tgz"
SOCKET="$PROJECT/state/tailscaled.sock"
BIN_DIR="$PROJECT/tailscale_${TAILSCALE_VERSION}_amd64"

for required in python3 git tmux; do
  command -v "$required" >/dev/null || { echo "ERROR: $required is required and is not in PATH." >&2; exit 1; }
done

if [[ ! -d "$BASE" ]]; then
  echo "ERROR: $BASE does not exist. Set GOINFRE_ROOT to a writable persistent/work directory." >&2
  exit 1
fi
if [[ ! -w "$BASE" ]]; then
  echo "ERROR: $BASE is not writable by $(id -un)." >&2
  exit 1
fi

mkdir -p "$PROJECT" "$PROJECT/state" "$PROJECT/tmp" "$PROJECT/workspace"
SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
for file in server.py setup.sh README.md CLAUDE.md; do
  if [[ "$SOURCE_DIR/$file" != "$PROJECT/$file" ]]; then
    cp "$SOURCE_DIR/$file" "$PROJECT/$file"
  fi
done
chmod 700 "$PROJECT" "$PROJECT/state"

if [[ ! -x "$BIN_DIR/tailscaled" || ! -x "$BIN_DIR/tailscale" ]]; then
  command -v curl >/dev/null || { echo "curl is required" >&2; exit 1; }
  command -v tar >/dev/null || { echo "tar is required" >&2; exit 1; }
  echo "Downloading Tailscale $TAILSCALE_VERSION (static userspace binaries)..."
  curl -fL --retry 3 "https://pkgs.tailscale.com/stable/$ARCHIVE" -o "$PROJECT/$ARCHIVE"
  tar -xzf "$PROJECT/$ARCHIVE" -C "$PROJECT"
fi

if [[ ! -s "$PROJECT/token" ]]; then
  python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$PROJECT/token"
  chmod 600 "$PROJECT/token"
fi

cat > "$PROJECT/start.sh" <<'START'
#!/usr/bin/env bash
set -euo pipefail
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
TS_DIR="$BASE_DIR/tailscale_1.106.6_amd64"
SOCKET="$BASE_DIR/state/tailscaled.sock"
TS="$TS_DIR/tailscale"
DAEMON="$TS_DIR/tailscaled"

if [[ ! -x "$TS" || ! -x "$DAEMON" ]]; then echo "Tailscale binaries missing; rerun setup.sh" >&2; exit 1; fi

# Start userspace Tailscale daemon if it is not already reachable.
if ! "$TS" --socket="$SOCKET" status >/dev/null 2>&1; then
  if command -v tmux >/dev/null; then
    tmux has-session -t remote42-ts 2>/dev/null || tmux new-session -d -s remote42-ts \
      "$DAEMON --tun=userspace-networking --socks5-server=127.0.0.1:1055 --state=$BASE_DIR/state/tailscaled.state --socket=$SOCKET"
  else
    echo "tmux unavailable: start tailscaled in a separate terminal with the command in README.md" >&2
    exit 1
  fi
  for _ in $(seq 1 30); do
    "$TS" --socket="$SOCKET" status >/dev/null 2>&1 && break
    sleep 1
  done
fi

if ! "$TS" --socket="$SOCKET" status >/dev/null 2>&1; then
  echo "Tailscale daemon did not become ready. See: tmux attach -t remote42-ts" >&2
  exit 1
fi

# Start the API server in tmux.
tmux has-session -t remote42-api 2>/dev/null || tmux new-session -d -s remote42-api \
  "cd '$BASE_DIR' && REMOTE_WORKSPACE='$BASE_DIR/workspace' REMOTE_TOKEN_FILE='$BASE_DIR/token' python3 server.py"

# Tailscale Serve is a foreground command; keep it in its own tmux session.
tmux has-session -t remote42-serve 2>/dev/null || tmux new-session -d -s remote42-serve \
  "$TS --socket='$SOCKET' serve --tcp=8765 tcp://127.0.0.1:8765"

sleep 1
echo "RemoteDev42 started."
echo "Tailscale status:"
"$TS" --socket="$SOCKET" status || true
CURRENT_IP=$("$TS" --socket="$SOCKET" ip -4 2>/dev/null | head -n 1 || true)
echo "API: http://${CURRENT_IP:-<TAILSCALE_IP>}:8765"
echo "Token file: $BASE_DIR/token"
echo "Read token with: cat '$BASE_DIR/token'"
echo "Logs: tmux attach -t remote42-ts | remote42-api | remote42-serve"
START
chmod 700 "$PROJECT/start.sh"

cat > "$PROJECT/stop.sh" <<'STOP'
#!/usr/bin/env bash
set -euo pipefail
for session in remote42-serve remote42-api remote42-ts; do
  tmux has-session -t "$session" 2>/dev/null && tmux kill-session -t "$session" || true
done
echo "RemoteDev42 sessions stopped. Tailscale state files were retained."
STOP
chmod 700 "$PROJECT/stop.sh"

cat > "$PROJECT/.gitignore" <<'GIT'
token
state/
tmp/
tailscale_*.tgz
tailscale_*/
__pycache__/
*.pyc
GIT

# Create a local git repo if not already present.
if [[ ! -d "$PROJECT/.git" ]]; then
  git -C "$PROJECT" init -q
fi
git -C "$PROJECT" add README.md CLAUDE.md server.py setup.sh start.sh stop.sh .gitignore
git -C "$PROJECT" -c user.name='RemoteDev42 Setup' -c user.email='local@remote-dev42.invalid' commit -qm 'Initial RemoteDev42 bootstrap' || true

echo
echo "Installed in: $PROJECT"
echo "Next: cd '$PROJECT' && ./start.sh"
echo "If Tailscale asks for login: $BIN_DIR/tailscale --socket='$SOCKET' up"
echo "API token is stored in: $PROJECT/token"
