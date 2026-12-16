
#!/usr/bin/env bash
set -Eeuo pipefail

USER_NAME="${USER:-$(id -un)}"
BASE="${GOINFRE_ROOT:-/goinfre/$USER_NAME}"
PROJECT="$BASE/remote-dev-42"

TAILSCALE_VERSION="1.106.6"
ARCHIVE="tailscale_${TAILSCALE_VERSION}_amd64.tgz"
BIN_DIR="$PROJECT/tailscale_${TAILSCALE_VERSION}_amd64"

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

echo "=================================="
echo "      RemoteDev42 setup"
echo "=================================="

if [[ "$(uname -m)" != "x86_64" ]]; then
    echo "ERROR: ce setup nécessite Linux x86_64."
    exit 1
fi

for required in python3 git tmux; do
    if ! command -v "$required" >/dev/null 2>&1; then
        echo "ERROR: $required est requis."
        exit 1
    fi
done

if [[ ! -d "$BASE" ]]; then
    echo "ERROR: dossier inexistant : $BASE"
    exit 1
fi

if [[ ! -w "$BASE" ]]; then
    echo "ERROR: dossier non accessible en écriture : $BASE"
    exit 1
fi

mkdir -p \
    "$PROJECT" \
    "$PROJECT/state" \
    "$PROJECT/tmp" \
    "$PROJECT/logs" \
    "$PROJECT/workspace"

# --------------------------------------------------
# 1. COPIE DES FICHIERS VERSIONNÉS
# --------------------------------------------------

FILES=(
    server.py
    setup.sh
    start.sh
    stop.sh
    README.md
    CLAUDE.md
    .gitignore
    monitor.py
)

echo
echo "Copie des fichiers du projet..."

for file in "${FILES[@]}"; do
    if [[ ! -f "$SOURCE_DIR/$file" ]]; then
        echo "ERROR: fichier absent du dépôt : $file"
        exit 1
    fi

    if [[ "$SOURCE_DIR/$file" != "$PROJECT/$file" ]]; then
        cp "$SOURCE_DIR/$file" "$PROJECT/$file"
    fi
done

# --------------------------------------------------
# 2. PERMISSIONS
# --------------------------------------------------

chmod 700 "$PROJECT"
chmod 700 "$PROJECT/state"
chmod 700 "$PROJECT/workspace"
chmod 700 "$PROJECT/logs"
chmod 700 "$PROJECT/tmp"

chmod 700 \
    "$PROJECT/setup.sh" \
    "$PROJECT/start.sh" \
    "$PROJECT/stop.sh"

# --------------------------------------------------
# 3. TAILSCALE
# --------------------------------------------------

if [[ ! -x "$BIN_DIR/tailscaled" || ! -x "$BIN_DIR/tailscale" ]]; then
    for required in curl tar; do
        if ! command -v "$required" >/dev/null 2>&1; then
            echo "ERROR: $required est requis pour installer Tailscale."
            exit 1
        fi
    done

    echo
    echo "Téléchargement de Tailscale $TAILSCALE_VERSION..."

    curl -fL --retry 3 \
        "https://pkgs.tailscale.com/stable/$ARCHIVE" \
        -o "$PROJECT/tmp/$ARCHIVE"

    tar -xzf "$PROJECT/tmp/$ARCHIVE" -C "$PROJECT"

    rm -f "$PROJECT/tmp/$ARCHIVE"
fi

# --------------------------------------------------
# 4. TOKEN
# --------------------------------------------------

if [[ ! -s "$PROJECT/token" ]]; then
    echo
    echo "Création du token API..."

    (
        umask 077
        python3 -c 'import secrets; print(secrets.token_urlsafe(32))' \
            > "$PROJECT/token"
    )
fi

chmod 600 "$PROJECT/token"

# --------------------------------------------------
# 5. VÉRIFICATIONS
# --------------------------------------------------

echo
echo "Vérification des fichiers..."

for file in server.py start.sh stop.sh token; do
    if [[ ! -s "$PROJECT/$file" ]]; then
        echo "ERROR: fichier absent ou vide : $PROJECT/$file"
        exit 1
    fi
done

"$PROJECT/tailscale_${TAILSCALE_VERSION}_amd64/tailscale" version

echo
echo "=================================="
echo "      Installation terminée"
echo "=================================="
echo
echo "Projet : $PROJECT"
echo "Token  : $PROJECT/token"
echo "État Tailscale : $PROJECT/state"
echo
echo "Pour démarrer :"
echo "cd '$PROJECT' && ./start.sh"
echo
echo "Pour authentifier Tailscale si nécessaire :"
echo "\"$BIN_DIR/tailscale\" --socket=\"$PROJECT/state/tailscaled.sock\" up"
echo
echo "Le token et l'état Tailscale existants ont été conservés."
