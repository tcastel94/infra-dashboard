# CLAUDE.md — InfraDash

Dashboard du **homelab perso** (homelab, NAS Unraid, clawhost). Rien à voir avec Carglass ni J.Prod Consulting :
ne jamais mélanger ces contextes. Doc complète et exploitation : `README.md`.

## Sessions cloud (Claude Code sur le web) : les machines sont injoignables

Le code tourne normalement **sur le homelab** (`192.168.2.4`, utilisateur `jeff`). Dans un conteneur cloud :

| Collecteur | Comportement dans le cloud |
|---|---|
| NAS (`nas.py`, SSH root `192.168.2.3`) | Timeout SSH 6 s (`ssh.py`) → données vides |
| clawhost (`claw.py`, sondes `192.168.2.5`) | Pas de réponse → données vides |
| Homelab (`homelab.py`) | **Piège : données FAUSSES, pas absentes.** `/proc`, `/sys` et `ss` sont lus en local, donc ce sont ceux du conteneur cloud. cAdvisor (`127.0.0.1:8081`) et VictoriaMetrics (`127.0.0.1:8428`) échouent. |
| Réseau / LAN (`network.py`, `lan.py`) | Le /24 balayé est fixé sur `192.168.2.0/24` : rien ne répond |
| Vulnérabilités (`vulns.py`) | Inventaire vide ou faux → analyse sans valeur. Les appels OSV.dev / GitHub / endoflife.date passent par le proxy et peuvent être refusés. |
| Routeur (`wifi.py`, SSH `192.168.2.1:2211`) | Pas de réponse → « non configuré » (sans `router.json`) ou « à confirmer » |
| Switch (`switch.py`, SNMP `192.168.2.2`) | Pas de réponse → « non configuré » sans `switch.json`, sinon « injoignable » |

Règles en session cloud :
- **Ne jamais interpréter les valeurs** affichées (CPU, RAM, conteneurs, ports, notes, alertes) : elles ne décrivent pas l'infra réelle.
- Ne pas « corriger » un collecteur parce qu'il échoue dans le cloud : c'est attendu.
- La validation fonctionnelle se fait **sur le homelab**, par l'utilisateur, après un pull de la branche.

## Vérifications faisables sans réseau

```bash
# Syntaxe Python (Python 3 standard, aucune dépendance pip)
python3 -m py_compile server.py infradash/*.py tools/exec-setup.py && find . -name __pycache__ -type d -prune -exec rm -rf {} +

# Syntaxe JavaScript de l'interface
for f in static/js/*.js static/neuf/js/*.js; do node --check "$f" || echo "ÉCHEC $f"; done

# Syntaxe des scripts shell (+ shellcheck s'il est installé)
for f in run.sh install-autostart.sh tools/clawhost-ro-setup.sh tools/vendor-three.sh; do bash -n "$f" || echo "ÉCHEC $f"; done

# Menu : 4 pages, chaque vue rangée une seule fois
node tools/test-nav.js

# Nouvelle interface (/neuf/) : traduction des données, câbles, adresses
node tools/test-neuf.mjs && python3 -I tools/test-neuf.py

# Règles de veille, opérateur de nuit et créneaux de maintenance : exemples écrits à la main, ni machine ni IA contactée
python3 -I tools/test-watch.py && python3 -I tools/test-night.py && python3 -I tools/test-maint.py && python3 -I tools/test-agenda.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-remedy.py && python3 -I tools/test-pilot.py && python3 -I tools/test-flowmap.py && python3 -I tools/test-wifi.py && python3 -I tools/test-widget.py && python3 -I tools/test-switch.py && python3 -I tools/test-cablage.py && python3 -I tools/test-tempo.py && python3 -I tools/test-todo.py && python3 -I tools/test-distro.py && python3 -I tools/test-lan.py
```

Le banc de l'IA (`tools/night-bench.py`) interroge l'Ollama du NAS : il ne tourne que sur le homelab, jamais dans le cloud.

Les fonctions pures (grammaire de `remedy.py`, barèmes de `scores.py`, parseurs de `procfs.py`…) se testent sur des sorties
d'exemple écrites à la main, sans contacter de machine.

## Lancer l'interface dans le cloud (contrôle visuel uniquement)

```bash
INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py
```

- `INFRADASH_STAGING=1` : aucune écriture dans VictoriaMetrics, pas d'IA Ollama (GPU), aucune notification Unraid.
- `INFRADASH_HOST=127.0.0.1` : le port 7070 n'est pas exposé sur toutes les interfaces.
- Ouvrir `http://127.0.0.1:7070` (Playwright préinstallé) : il renvoie vers `/neuf/` ; l'ancienne interface est sur `/ancien/`, la vue iPad sur `/kiosk`. Le contrôle d'en-tête `Host` accepte les IP et `localhost`.
- L'écran est « dégradé » : on vérifie la mise en page et l'absence d'erreur JS, pas les valeurs.
- Vue « Flux live » avec un jeu d'exemple (chiffres écrits à la main, aucune machine contactée) : `http://127.0.0.1:7070/ancien/?demo=calme#flows`, ou `?demo=sature` ; focus sur une pièce : `http://127.0.0.1:7070/ancien/?demo=calme#flows/lan4`.
- Contrôle visuel de « Flux live » (serveur de test lancé, session cloud seulement, jamais sur le homelab) : `node tools/visu-flux.js <dossier hors dépôt>` ; la dernière ligne doit dire « N contrôles passés. », sans aucune ligne « ÉCHEC ».
- Contrôle visuel de la carte « Switch » (mêmes contraintes) : `node tools/visu-switch.js <dossier hors dépôt>` ; dernière ligne « N contrôles passés. », sans aucune ligne « ÉCHEC ».
- Contrôle visuel de la nouvelle interface (mêmes contraintes, plusieurs minutes) : `node tools/visu-neuf.js <dossier hors dépôt>` ; dernière ligne « N contrôles passés. ». `SEUL="<mot>"` n'en rejoue qu'une partie.
- Arrêter le serveur et ne rien committer de `data/` ni `logs/` (déjà dans `.gitignore`).

## Validation sur le homelab (à donner à l'utilisateur)

```bash
cd ~/infra-dashboard && git pull origin <branche>
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Puis fournir les `curl` ciblés sur les routes `/api/...` concernées par la modification.

## Règles du projet (à respecter dans toute modification)

- **Lecture seule par défaut** : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du
  navigateur n'est passée à un shell. Ne jamais assouplir la grammaire de `remedy.py` ni la liste des chemins autorisés.
  Seuls ajouts, décidés par l'utilisateur le 2026-11-23 (phase D) : `docker restart` d'un conteneur connu, et sur le homelab
  `apt-get update` / `apt-get -y --with-new-pkgs upgrade` mot pour mot. Tout autre ajout demande son accord explicite.
- **Retour arrière** (`remedy.undo_steps`) : étapes construites par le code à partir de valeurs relevées et revalidées, jamais à
  partir d'un texte ; pour un projet avec base de données, seulement une image maison reconstruite (`build --pull` seul), jamais une nouvelle version téléchargée. `remedy.undo_approved` ne doit être reliée à aucune route HTTP.
- **Exécution planifiée** (`agenda.py`) : seul un créneau validé par l'utilisateur avec la phrase secrète s'exécute, **ou un créneau déposé par le pilote (`pilot.py`) au titre d'un mandat signé avec la phrase secrète, pour une classe listée dans `pilot.CLASSES` (décision de l'utilisateur du 2026-12-03)**, par `remedy.py` et
  sa grammaire inchangée. `remedy.execute_approved` ne doit être reliée à aucune route HTTP. Une instance de test n'exécute rien.
- **Pilote** (`pilot.py`) : il n'agit que sur un élément déjà proposé par `maint.py`, ne passe que par `agenda.approve(via="pilote")`, et n'appelle jamais `remedy` pour exécuter. `via` n'est passé par aucune route HTTP. Ajouter une classe à `pilot.CLASSES` demande l'accord explicite de l'utilisateur. Classes en service : `redemarrage` (2026-12-03), `maj_images` (accord de l'utilisateur du 2026-12-03 : mises à jour par `pull` / `up` de services nommés, NAS, projets sans base de données) et `maj_maison` (accord de l'utilisateur du 2026-12-03 : reconstruction pure `build --pull` / `up` de services nommés, NAS, projets sans base de données). Un mandat ne se signe et un arrêt ne se lève que dans l'app.
- **Switch** (`snmp.py`, `switch.py`) : SNMP v2c GetRequest et GetNextRequest seulement, aucune SetRequest fabricable (accord de l'utilisateur du 2026-12-21 pour cet accès en lecture seule) ; communauté dans `~/.config/infradash/switch.json`, jamais affichée, publiée ni journalisée.
- **Jours rouges Tempo** (`tempo.py`) : un seul GET sur `/api/status` de tempo-pi, jamais une route d'action. Une machine muette n'est « prévue » que si tempo-pi le dit ; s'il ne répond pas, l'état est « à confirmer » et l'alerte reste.
- **Telegram** (`tgbot.py`) : ne valide que les actions `remote_ok`, pour le seul `chat_id` configuré, et `/stop`, qui arrête le pilote. Aucun message ne doit contenir
  d'adresse IP, de commande ni de détail de faille ; le jeton (`~/.config/infradash/telegram.json`) ne va ni au dépôt ni aux journaux.
- **Sans dépendance** : Python 3 standard uniquement (pas de pip), ECharts et three.js embarqués dans `static/vendor` (three.js refabriqué par `tools/vendor-three.sh`, jamais sur le homelab).
- **Nouvelle interface** (`static/neuf`) : l'écran et la 3D ne lisent que le `Modele` fabriqué par `donnees.js`, jamais l'API ; valeur absente = `null` puis « – », jamais 0 ; tout texte de l'API passe par `esc()` ; sans WebGL, tout reste utilisable.
- **Dépôt public** : aucun nom de personne, de pièce ou d'appareil, ni adresse IP ou MAC, dans le code ou les jeux d'exemple de la nouvelle interface.
- Toute route d'écriture (`POST`) exige l'en-tête `X-InfraDash: 1`.
- **Jamais de faux « corrigé »** : si une machine n'a pas pu être relue, l'état est « à confirmer ».
- Secrets : rien dans le dépôt (`exec.json`, `netscan.json`, `arr.json`, clés, `.env`) ; les commandes cron affichées sont expurgées.
- `data/` contient l'inventaire réseau réel (MAC, IP, ports, journal d'audit) : ne jamais le versionner.
- Code, commentaires, interface et doc en **français**. Toute nouvelle fonctionnalité est documentée dans `README.md`
  (section datée, comme les précédentes).
