# RemoteDev42 — poste de développement Fedora piloté depuis Mac

Ce dépôt contient le bootstrap reproductible d'un petit serveur HTTP privé, exposé uniquement dans le tailnet Tailscale. Il est conçu pour un compte Fedora sans sudo.

## Architecture

- `tailscaled` tourne en mode userspace, avec son état et son socket dans le dossier du projet.
- `server.py` écoute uniquement sur `127.0.0.1:8765`.
- Tailscale Serve relaie le port TCP `8765` vers le serveur HTTP local.
- Un jeton Bearer aléatoire protège l'API.
- Les commandes distantes sont limitées à une liste autorisée et exécutées sans shell (`subprocess`, jamais `shell=True`).
- Les fichiers manipulés par l'API sont confinés à `workspace/`.

## Installation sur Fedora

Prérequis utilisateur : `python3`, `curl`, `tar`, `git`, `tmux`. Aucun `sudo` n'est utilisé.

Le dépôt doit être disponible localement (clone Git ou archive), puis :

```bash
chmod +x setup.sh
./setup.sh
```

Par défaut, le projet est installé dans `/goinfre/$USER/remote-dev-42`. Si le chemin diffère :

```bash
GOINFRE_ROOT=/chemin/accessible ./setup.sh
```

Le script télécharge les binaires statiques Tailscale 1.106.6 pour Linux amd64 si nécessaire, crée l'arborescence, le token, les scripts de démarrage et initialise un dépôt Git local.

## Première connexion Tailscale

Démarrer les services :

```bash
cd /goinfre/$USER/remote-dev-42
./start.sh
```

Si l'appareil n'est pas encore authentifié, lancer la commande `tailscale up` indiquée par `setup.sh` dans un autre terminal. Ouvrir le lien d'authentification affiché, puis relancer `./start.sh`.

Afficher l'adresse Tailscale actuelle :

```bash
./tailscale_1.106.6_amd64/tailscale --socket=./state/tailscaled.sock ip -4
```

Afficher le token (ne jamais le committer ni le partager) :

```bash
cat token
```

Les sessions tmux sont `remote42-ts`, `remote42-api`, `remote42-serve`. Pour les inspecter :

```bash
tmux attach -t remote42-api
```

Détacher tmux sans arrêter le processus : `Ctrl+B`, puis `D`.

Arrêt :

```bash
./stop.sh
```

## API

Remplacer `TAILSCALE_IP` par l'adresse IPv4 actuelle de Fedora et `TOKEN` par le contenu du fichier `token`.

Santé :

```bash
curl -H "Authorization: Bearer $TOKEN" http://TAILSCALE_IP:8765/health
```

Lire un fichier dans le workspace :

```bash
curl -G -H "Authorization: Bearer $TOKEN" \
  --data-urlencode 'path=README.md' \
  http://TAILSCALE_IP:8765/files/read
```

Écrire un fichier :

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"path":"hello.py","content":"print(\"hello\")\n"}' \
  http://TAILSCALE_IP:8765/files/write
```

Exécuter une commande autorisée :

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"command":"git","args":["status"],"cwd":"."}' \
  http://TAILSCALE_IP:8765/run
```

Commandes autorisées : `git`, `python3`, `python`, `godot`, `godot4`, `blender`, `pytest`, `ruff`. Le binaire doit aussi être présent dans le `PATH` du processus serveur. Timeout maximum : 120 secondes. Sorties limitées à 30 000 caractères.

## Sécurité et limites

- N'ajoutez jamais d'endpoint qui exécute une chaîne shell arbitraire.
- Le token est un secret équivalent à un mot de passe. Gardez `token` hors de Git.
- L'API est destinée à un usage personnel dans le tailnet. Ne faites pas de `tailscale funnel` et ne l'exposez pas à Internet.
- Le serveur ne donne pas un terminal interactif complet. Il offre lecture/écriture de fichiers et exécution d'une liste restreinte de programmes.
- `workspace/` est la racine autorisée par défaut. Ne changez `REMOTE_WORKSPACE` que si vous comprenez les conséquences.
- Le script ne contourne pas les règles d'administration de 42. Si l'école interdit les services persistants ou certains ports, demandez son autorisation.
- En mode userspace, la connectivité dépend de Tailscale et peut passer par un relais DERP.

## Persistance

Le dossier `/goinfre` peut être nettoyé par l'établissement. Gardez ce dépôt sur un hébergement Git privé ou dans une sauvegarde personnelle. Le dépôt ne contient volontairement ni token, ni état Tailscale, ni clé privée.
