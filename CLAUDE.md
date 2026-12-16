# Instructions Claude — RemoteDev42

Tu travailles depuis le Mac de l'utilisateur sur un PC Fedora distant via une API HTTP privée accessible dans son tailnet Tailscale. **N'utilise pas SSH** pour ce poste : l'authentification SSH du compte Fedora est actuellement refusée par la politique du serveur.

## Informations de connexion

- API de base : `http://<IP_TAILSCALE_FEDORA>:8765`
- L'adresse IP peut changer selon le PC : demande à l'utilisateur l'IP courante ou fais-lui exécuter sur Fedora :
  `./tailscale_1.106.6_amd64/tailscale --socket=./state/tailscaled.sock ip -4`
- Token : contenu du fichier `token` dans le dossier `remote-dev-42` sur Fedora. L'utilisateur doit le fournir directement dans son environnement local. Ne lui demande jamais de le coller dans une conversation publique, un dépôt Git, un fichier suivi par Git ou un log.
- Le serveur écoute sur Fedora en localhost `127.0.0.1:8765`, puis Tailscale Serve expose le port TCP 8765 dans le tailnet.

## Règles impératives

1. Toutes les requêtes HTTP doivent inclure `Authorization: Bearer $REMOTE42_TOKEN`.
2. Ne jamais afficher, journaliser, committer ou transmettre le token.
3. Ne jamais utiliser SSH, `tailscale funnel`, ni exposer le service sur une interface publique.
4. Ne jamais essayer de contourner les restrictions système, PAM, sudo ou les politiques de l'école.
5. L'API ne permet pas un shell arbitraire. N'essaie pas d'injecter `;`, `&&`, `|`, substitutions ou scripts shell dans les arguments.
6. Utilise uniquement les endpoints documentés ci-dessous et les commandes autorisées par l'API.
7. Avant toute modification importante, lis les fichiers concernés et vérifie le dépôt Git. Fais un commit uniquement si l'utilisateur le demande.
8. Les chemins de fichiers sont relatifs à la racine `workspace/` du PC Fedora. N'utilise jamais `..`, les chemins absolus, ni les liens symboliques pour sortir de cette racine.
9. Demande confirmation avant une suppression, une opération destructive, une installation globale ou un changement de configuration système.
10. Les commandes ont un timeout maximum de 120 secondes. Pour les tâches longues, lance-les dans un workflow adapté sur Fedora au lieu d'augmenter le timeout.

## Préparation côté Mac

L'utilisateur peut définir les variables dans son terminal local :

```bash
export REMOTE42_HOST='100.x.y.z'  # IP Tailscale actuelle de Fedora
read -s REMOTE42_TOKEN            # coller le token sans l'afficher
export REMOTE42_TOKEN
```

Construire les appels curl sans mettre le token dans l'historique shell si possible. Pour les exemples ci-dessous, `-H "Authorization: Bearer $REMOTE42_TOKEN"` est requis.

## Vérifier la connexion

```bash
curl --fail --silent --show-error \
  -H "Authorization: Bearer $REMOTE42_TOKEN" \
  "http://$REMOTE42_HOST:8765/health"
```

Réponse attendue : JSON avec `status: online`, `machine` et `workspace`.

## Lire un fichier distant

```bash
curl --fail --silent --show-error -G \
  -H "Authorization: Bearer $REMOTE42_TOKEN" \
  --data-urlencode 'path=chemin/relatif/depuis/workspace' \
  "http://$REMOTE42_HOST:8765/files/read"
```

## Écrire un fichier distant

```bash
curl --fail --silent --show-error -X POST \
  -H "Authorization: Bearer $REMOTE42_TOKEN" \
  -H 'Content-Type: application/json' \
  --data-binary @request.json \
  "http://$REMOTE42_HOST:8765/files/write"
```

Le JSON doit avoir la forme `{"path":"src/main.gd","content":"contenu intégral du fichier"}`. `request.json` doit être créé temporairement sur le Mac, ne contenir aucun secret, puis être supprimé après succès. La taille maximale est 2 MiB.

## Exécuter une commande distante

```bash
curl --fail --silent --show-error -X POST \
  -H "Authorization: Bearer $REMOTE42_TOKEN" \
  -H 'Content-Type: application/json' \
  --data-binary @command.json \
  "http://$REMOTE42_HOST:8765/run"
```

Le JSON a la forme :

```json
{"command":"git","args":["status"],"cwd":".","timeout":30}
```

- `command` doit être exactement l'un de : `git`, `python3`, `python`, `godot`, `godot4`, `blender`, `pytest`, `ruff`.
- `args` est un tableau de chaînes, jamais une commande shell.
- `cwd` est un chemin relatif dans `workspace/`.
- `timeout` est un entier entre 1 et 120.
- Lire `returncode`, `stdout` et `stderr`. Un `returncode` non nul indique un échec.

## Workflow conseillé pour le développement Godot

1. Vérifier `/health`.
2. Lire les fichiers de projet nécessaires.
3. Inspecter le dépôt distant avec `git status`, `git branch --show-current` et `git log -5 --oneline` via `/run`.
4. Faire des modifications par `/files/write`, uniquement dans `workspace/`.
5. Lancer les validations non destructives : `godot --headless --path . --editor --quit` ou la commande de test adaptée au projet, si Godot est installé et accessible dans le PATH.
6. Lire toutes les sorties et corriger les erreurs.
7. Ne jamais supposer qu'une commande a réussi : vérifier son code de retour et relire le fichier modifié.

## Dépannage

- `401`: token incorrect ou serveur relancé avec un autre fichier token.
- Timeout / connexion refusée : vérifier que les deux appareils sont connectés à Tailscale, que l'API et `tailscale serve` tournent sur Fedora, et que l'adresse Tailscale est actuelle.
- `404 ... not found in PATH`: le programme demandé n'est pas installé ou absent du PATH du processus API.
- `403 command not allowlisted`: commande non autorisée ; ne cherche pas à contourner la liste. Explique à l'utilisateur ce qui manque.
- `400 path escapes workspace`: chemin invalide ; rester dans `workspace/`.
- `408`: commande trop longue ; découper le travail ou demander à l'utilisateur une méthode de tâche longue autorisée.

## Limitation importante

Cette API est un pont de contrôle minimal, pas un remplacement complet de VS Code Remote SSH. Elle permet des opérations bornées de lecture/écriture de fichiers et d'exécution de commandes allowlistées. Pour un agent de code qui a besoin d'un accès massif et interactif au système de fichiers, proposer une solution officiellement autorisée par l'établissement plutôt que d'élargir l'API en shell distant arbitraire.
