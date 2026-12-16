
## Démarrage et dépannage

### Démarrer RemoteDev42

```bash
cd /goinfre/$USER/remote-dev-42
./start.sh
```

Le script démarre trois sessions tmux :

- remote42-ts : démon Tailscale
- remote42-api : serveur HTTP Python
- remote42-serve : relais TCP Tailscale Serve

### Authentifier Tailscale

Si Fedora affiche NeedsLogin :

```bash
./tailscale_1.106.6_amd64/tailscale \
  --socket=./state/tailscaled.sock up
```

Ouvrir le lien d'authentification affiché, puis relancer :

```bash
./start.sh
```

### Consulter les logs

```bash
tail -f logs/tailscaled.log
tail -f logs/api.log
tail -f logs/serve.log
```

### Vérifier les sessions

```bash
tmux ls
```

Pour consulter une session :

```bash
tmux attach -t remote42-api
```

Pour quitter sans arrêter le processus :

Ctrl+B puis D.

### Arrêter RemoteDev42

```bash
./stop.sh
```

Le token, le workspace et l'état Tailscale sont conservés.

### Vérifier l'API depuis le Mac

```bash
export TAILSCALE_IP="IP_TAILSCALE_FEDORA"
export TOKEN="TOKEN_API"

curl -i \
  -H "Authorization: Bearer $TOKEN" \
  "http://$TAILSCALE_IP:8765/health"
```

Une réponse HTTP 200 indique que l'API est opérationnelle.

### Fichiers et sécurité

Les fichiers manipulés par l'API sont limités à `workspace/`.

Le token, l'état Tailscale, les logs et les données de travail ne doivent jamais être publiés sur GitHub.
