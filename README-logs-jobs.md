## Logs et tâches en arrière-plan

Le serveur journalise les opérations API dans `logs/commands.jsonl`.
Les tâches sont stockées dans `logs/jobs/<id>.json` et leurs sorties dans
`logs/jobs/<id>.log`.

Sur Fedora, lancer le tableau de bord :

```bash
python3 monitor.py
```

`Ctrl+C` ferme uniquement le tableau de bord. Le serveur et les tâches continuent.

Lancer une tâche longue depuis le Mac :

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"command":"python3","args":["build.py"],"cwd":"."}' \
  "http://$TAILSCALE_IP:8765/jobs"
```

Lister les tâches : `GET /jobs`
Consulter une tâche : `GET /jobs/ID`
Lire ses sorties : `GET /jobs/ID/logs`
Arrêter une tâche : `POST /jobs/ID/stop`

Les dossiers `logs/`, `workspace/`, `state/` et le fichier `token` sont locaux et
ne doivent jamais être versionnés.
