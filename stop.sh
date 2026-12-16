
#!/usr/bin/env bash
set -Eeuo pipefail

SESSIONS=(
    remote42-serve
    remote42-api
    remote42-ts
)

echo "Arrêt de RemoteDev42..."

for session in "${SESSIONS[@]}"; do
    if tmux has-session -t "$session" 2>/dev/null; then
        tmux kill-session -t "$session"
        echo "Arrêté : $session"
    else
        echo "Déjà arrêté : $session"
    fi
done

echo
echo "RemoteDev42 arrêté."
echo "Le token, le workspace et l'état Tailscale sont conservés."
