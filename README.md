# InfraDash

Dashboard temps réel du homelab, du NAS Unraid et de clawhost.

**URL :** http://192.168.2.4:7070 (LAN) · http://100.115.23.106:7070 (Tailscale)

Depuis le 2027-01-01, cette adresse ouvre la **nouvelle interface** (`/neuf/`). L'ancienne reste disponible sur `/ancien/` ; la vue iPad `/kiosk`
n'a pas changé. Détail : « La nouvelle interface devient la page d'accueil », en fin de document.

## Principe

- **Lecture seule par défaut.** Les collecteurs n'exécutent que des chaînes fixes (`cat`, `grep`, `ss`, `docker ps/inspect`, `smbstatus`…), aucune entrée du navigateur n'est transmise. Seule exception, **désactivée tant qu'on ne l'active pas** : l'exécution des commandes du plan de correction (voir « Exécution sécurisée » plus bas).
- **Sans dépendance.** Python 3 standard (pas de pip) + ECharts embarqué (`static/vendor`). Fonctionne sans Internet côté navigateur (les polices Google sont optionnelles).
- **Basse priorité.** Le serveur tourne sous `jeff` avec `nice 10` et `ionice idle` (~35 Mo de RAM).
- **Accès limité** au LAN `192.168.2.0/24`, à Tailscale (`100.64.0.0/10`) et à localhost ; les autres IP reçoivent 403.
- **Secrets masqués** dans les commandes cron affichées (mots de passe, jetons, URL push…).

## Sources de données

| Machine | Comment | Fréquence |
|---|---|---|
| Homelab | `/proc`, `/sys`, `ss`, cAdvisor (127.0.0.1:8081), timers systemd, `/etc/cron*`, `apt-get -s` | 2 s → 6 h |
| NAS | SSH root par clé (ControlMaster, une seule connexion) : `/proc`, cgroups, netns des conteneurs, conntrack, `var.ini`/`disks.ini`, Docker, UPS, GPU, capteurs, SMB, crons, User Scripts, NPM | 3 s → 20 min |
| clawhost | Sondes TCP/HTTP (2211, 18789, 3000, 18790), ping, Tailscale, sauvegarde nocturne sur le NAS (`/etc`, inventaire) | 10 s → 1 h |
| Réseau | Tailscale, table ARP, domaines `*.jposyno.eu` (HTTP + TLS), liens Homepage, latences, speedtest (VictoriaMetrics) | 5 s → 30 min |
| Routeur ASUS | SSH par clé dédiée, commande imposée côté routeur : liste des clients AiMesh (`/tmp/clientlist.json`) et adresse MAC du routeur | 60 s |

Les métriques du NAS et de clawhost sont aussi **écrites dans VictoriaMetrics** (préfixe `infradash_*`, écriture additive via `/api/v1/import/prometheus`) : historique 12 mois et utilisables dans Grafana.

## Pages de l'ancienne interface (`/ancien/`)

Six pages, chacune regroupant des vues en onglets (voir « Accueil Aujourd'hui… » plus bas) :
**Aujourd'hui** (machines, file « À faire », flux live, résumé du journal, nuit, tendances) · **Machines & conteneurs** (Machines, Port Docker, Planning & crons) ·
**Réseau** (Flux live avec topologie et galaxies `#flows/nas`, `#flows/homelab`, Réseau local, Ports, Exposition Internet, Flux sortants avec la carte du monde) ·
**Sécurité** (Vulnérabilités, Architecte, Notes & axes avec le centre d'alertes, IA & prévisions) · **Stockage & sauvegardes** · **Journal** (Journal, Diagnostics).

## Sécurité, vulnérabilités, confidentialité

- **Vulnérabilités** (`infradash/vulns.py`, toutes les 12 h) : inventaire des versions (paquets Debian du homelab, conteneurs et services du NAS, bannière SSH et build OpenClaw de clawhost) corrélé à OSV.dev, aux advisories GitHub (Vaultwarden, Immich, Jellyfin, OpenClaw), à endoflife.date, au catalogue CISA KEV et aux scores EPSS. Seuls des noms de logiciels et des numéros de version sont envoyés. L'analyse tourne dans un processus séparé ; caches dans `data/vuln-*.json`.
  - **Revérifier** (bouton en haut du plan, ou sur chaque action) : relit tout de suite les versions installées des 3 machines et refait l'analyse complète (~10 s grâce aux caches), puis affiche un bilan avant / après : actions résolues, améliorées, aggravées, nouvelles, et « à confirmer » quand une machine, Docker ou cAdvisor n'a pas pu être relu (jamais de faux « corrigé »). Une revérification à la fois, 60 s minimum entre deux, 12 par heure au plus. API : `POST /api/vulns/refresh` (en-tête `X-InfraDash: 1`, corps facultatif `{"focus": "<id d'action>"}`), `GET /api/vulns/refresh`. Bilan conservé dans `data/vuln-refresh.json`. Sans clic, l'inventaire horaire relance aussi l'analyse dès qu'une version, une exposition, un constat de configuration ou le noyau installé change.
  - **Commandes du plan de correction** (règles déterministes de `vulns.py`, pas l'IA) : déduites de ce qui est réellement déclaré sur le NAS — lignes `FROM` / `ARG` globaux des Dockerfiles et clés `image` / `build` / `container_name` des docker-compose (rien d'autre n'est lu : ni environnement ni secrets). Une branche en fin de vie n'est jamais « corrigée » par un `pull` ou un `build --pull` du même tag : la commande modifie la ligne `FROM` ou le tag (`sed -i.bak`, copie conservée), et pour un produit (Forgejo…) télécharge la nouvelle image, sauvegarde à froid le projet dans `/mnt/user/backups`, puis redémarre. Cible conseillée : la plus ancienne branche (LTS de préférence) encore soutenue au moins 12 mois. Un conteneur créé hors compose mais déclaré dans un projet (`container_name`) est recréé depuis ce fichier. Avant de proposer un `pull`, le dashboard lit la configuration de l'image publiée sur son registre (Docker Hub, ghcr.io, codeberg.org…, accès anonyme, cache 6 h, seul le nom de l'image est envoyé) : si elle contient encore la même version, l'action devient « Attendre une image corrigée… » sans commande.
  - Les onglets ouverts se rechargent seuls après un déploiement (empreinte `build` dans le flux) ; un client qui redemande `/api/vulns` en boucle est freiné côté serveur.
- **Flux sortants** (`infradash/egress.py`, toutes les 30 s) : conntrack du NAS (hôte, conteneurs et appareils qui passent par lui) et sockets de l'hôte homelab, géolocalisation **hors ligne** (DB-IP Lite pays, CC BY 4.0 — iptoasn — plages AWS/GCP) dans `data/geo/`, reverse DNS via AdGuard. Aucune IP contactée n'est envoyée à un tiers.
- **Notes & alertes** (`infradash/scores.py`, `infradash/alerts.py`) : barème déterministe documenté dans le code ; alertes dédupliquées avec acquittement. **Notification Unraid** désactivée par défaut, activable dans « Notes & axes » : c'est la seule écriture possible sur le NAS (script officiel `notify`, 10 envois / 24 h max).

## IA locale

`infradash/ai.py` interroge l'Ollama du NAS (`gemma4:e4b` avec réflexion, repli `qwen2.5:3b`) toutes les 3 h, après un nouveau problème critique, ou à la demande (~40 s sur la RTX 3060, ~3,1 Go de VRAM). Méthode v5 : le dashboard fournit des faits, actions et points positifs vérifiés et numérotés ; l'IA ne peut citer que ces identifiants (imposés par la grammaire JSON) et rédige le raisonnement (regroupement en risques, enchaînements, ordre du plan). Le dashboard recale ensuite horizon et probabilité sur les échéances réelles, ajoute toute priorité oubliée (« ajouté par le dashboard »), place la sauvegarde avant toute mise à jour majeure, coupe proprement les textes tronqués et remplace une justification attribuée à la mauvaise action. Garde-fous : rien n'est lancé si le conteneur Ollama n'a pas le GPU (runtime `nvidia`), si le GPU est occupé (> 40 %, transcodage Jellyfin) ou si la VRAM manque ; modèle déchargé 2 min après ; une analyse à la fois ; aucune commande exécutée. Variables : `INFRADASH_AI_MODEL`, `INFRADASH_AI_EVERY_H`, `INFRADASH_AI_THINK=0` (désactive la réflexion).

> Si l'auto-update recrée le conteneur Ollama sans GPU : Unraid → Docker → ollama → Edit → Extra Parameters `--runtime=nvidia` → Apply.

## Exploitation

```bash
# Démarrer (sans effet s'il tourne déjà)
~/infra-dashboard/run.sh &

# Arrêter
kill "$(cat ~/infra-dashboard/data/infradash.pid)"

# Journal
tail -f ~/infra-dashboard/logs/infradash.log
```

### Démarrage automatique (à activer une fois)

```bash
~/infra-dashboard/install-autostart.sh
```

Ajoute à la crontab de `jeff` un `@reboot` et un watchdog toutes les 2 min (verrou `flock` : jamais deux instances ; relance si l'API ne répond plus 3 fois de suite). Aucun droit root nécessaire.

### Métriques complètes de clawhost (optionnel)

Accès en **lecture seule** : clé dédiée `~/.ssh/infradash_clawhost`, acceptée seulement depuis le homelab, sans terminal ni
tunnel, et limitée aux deux commandes de lecture de `~/.infradash/ro.sh` (`metrics`, `inventory`). Ne pas utiliser
`ssh-copy-id` avec la clé générale du homelab : elle donnerait un terminal complet sur clawhost.

```bash
ssh -p 2211 openclaw@192.168.2.5 'bash -s' < ~/infra-dashboard/tools/clawhost-ro-setup.sh
```

Le mot de passe d'`openclaw` est demandé une fois. Relancer ensuite InfraDash (la clé dédiée n'est prise en compte qu'au
démarrage) : la collecte complète (CPU, RAM, réseau, conteneurs) arrive dans les 10 minutes.

### Désinstallation

```bash
crontab -l | grep -v infradash-watchdog | crontab -
kill "$(cat ~/infra-dashboard/data/infradash.pid)"
rm -rf ~/infra-dashboard
# séries VictoriaMetrics (optionnel, définitif) : envoyées en POST, le sélecteur arrive intact
# (dans une adresse, curl prendrait les {} et [] pour des motifs et retirerait les accolades)
curl -s -X POST 'http://127.0.0.1:8428/api/v1/admin/tsdb/delete_series' --data-urlencode 'match[]={__name__=~"infradash_.*"}'
```

## Arborescence

```
server.py              serveur HTTP + SSE, planification des collecteurs
run.sh                 lanceur/watchdog (flock, nice, ionice, rotation du log)
infradash/config.py    machines, descriptions des tâches et des conteneurs, chaînes de sauvegarde
infradash/homelab.py   collecte locale        infradash/nas.py     collecte NAS (SSH)
infradash/claw.py      sondes clawhost        infradash/network.py Tailscale, LAN, public, TLS
infradash/model.py     planning, sauvegardes, topologie des flux, diagnostics
infradash/vm.py        VictoriaMetrics (écriture + historique)
infradash/vulns.py     vulnérabilités (+ cvss.py)    infradash/egress.py  flux sortants (+ egress_kb.py)
infradash/scores.py    notes & axes                  infradash/alerts.py  centre d'alertes, notification Unraid
infradash/forecast.py  prévisions                    infradash/ai.py      IA locale (Ollama)
infradash/chat.py      assistant en langage naturel (corpus, recherche BM25, Ollama / Haiku)
infradash/watch.py     veille : SMART, températures, boucles, Home Assistant, instantané quotidien
infradash/night.py     opérateur de nuit : faits qualifiés, IA locale, rapport du matin, escalade, remédiation proposée
infradash/pilot.py     pilote : mandats signés, conditions de signature, décision, boucle, disjoncteur, arrêt d'urgence
infradash/pilot_enquete.py  enquête du pilote en lecture seule (relevé du conteneur, lignes d'erreur Loki expurgées)
infradash/wifi.py      point d'accès Wi-Fi de chaque appareil (routeur ASUS, SSH lecture seule)
infradash/cablage.py   câblage réel de Flux live : câble de chaque pièce, chemin d'une conversation, mesures des câbles (fonctions pures)
tools/                 tests (test-watch.py, test-night.py, test-pilot.py…), banc de l'IA (night-bench.py, bench/), démo (night-demo.py)
static/                interface (HTML/CSS/JS, ECharts embarqué)
data/                  journal d'événements persistant, verrou, socket SSH
```

## Actions, NetScan et accès clawhost (2026-10-25)
- **Axes d'amélioration** (`infradash/actions.py`) : boutons pour les actions sûres — diagnostics en lecture seule sur le NAS (SMART sans réveiller les disques, arrêts brutaux, onduleur, Appdata Backup) et pause / reprise du contrôle de parité via le script officiel d'Unraid `parity_control` (confirmation demandée, tracé dans le journal). Le reste a un **mode opératoire** pas à pas (copie hors site, Appdata Backup, onduleur, cause des erreurs de parité). `POST /api/actions/run {"id": …}`, résultats dans `data/actions.json`.
- **Réseau local** (`infradash/netscan.py`, vue `#lan`) : lit l'API NetScan (clawhost :3000) en lecture seule. Identifiants dans `~/.config/infradash/netscan.json` (`{"url","username","password"}`, mode 600) ; le cookie de session reste en mémoire ; un refus d'identifiants suspend les essais jusqu'à modification du fichier. Constats « élevés » → alertes, constats et appareils inconnus → note Sécurité, faits pour l'IA.
- **clawhost en SSH lecture seule** : clé dédiée `~/.ssh/infradash_clawhost`, à autoriser une fois avec `ssh -p 2211 openclaw@192.168.2.5 'bash -s' < tools/clawhost-ro-setup.sh` (restrict, from=192.168.2.4, commande imposée `~/.infradash/ro.sh` : « metrics » et « inventory »).

### Remettre NetScan en route (clawhost, compte jeff)
NetScan ne lance aucun scan tout seul (`SCAN_INTERVAL_MIN` n'est lu nulle part) et son `.env` visait `192.168.50.0/24` (ancien sous-réseau de l'ASUS).
1. `cd "$(docker inspect netscan-worker --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')"`
2. `cp .env .env.bak-$(date +%F)` puis `sed -i 's|^SUBNET_ALLOWLIST=.*|SUBNET_ALLOWLIST=192.168.2.0/24|' .env`
3. `docker compose up -d --force-recreate worker web` (web lit aussi la liste pour le bouton « Scanner maintenant »)
4. Clore le scan bloqué : `docker exec netscan-db psql -U netscan -d netscan -c "UPDATE scans SET status='failed', finished_at=now() WHERE status IN ('running','pending') AND started_at < now() - interval '3 hours'; UPDATE scan_jobs SET status='failed' WHERE status IN ('picked','pending');"`
5. Premier scan : bouton « Scanner maintenant » de NetScan, suivi avec `docker logs -f netscan-worker` jusqu'à `worker.scan_done`.
6. Scan régulier : `crontab -e` → `0 */2 * * * docker exec netscan-db psql -U netscan -d netscan -qc "INSERT INTO scan_jobs (subnet) VALUES ('192.168.2.0/24')"`

## Réseau local, ports, architecte, exécution sécurisée (2026-10-31)

### Réseau local : scanner, nommer, liaison Ethernet / Wi-Fi (`infradash/lan.py`, vue `#lan`)
- **Bouton « Scanner le réseau »** : balayage du /24 du homelab (ping + résolution ARP du noyau, sans outil externe ni root, ~15 s), latence/gigue/perte, nom DNS inverse ; avec la case « sondage des ports » : 38 ports TCP courants + bannières SSH/web. Le sous-réseau n'est pas un paramètre. Découverte légère automatique toutes les 5 min, sondage de ports toutes les 6 h.
- **Registre** `data/devices.json` (MAC → nom, icône, famille, note, « de confiance », première vue). Au premier passage tout est enregistré comme existant ; ensuite un appareil jamais vu déclenche l'événement « Nouvel appareil sur le réseau » et le badge « nouveau » jusqu'à ce que vous le validiez (enregistrer sa fiche vaut validation).
- **Fiche d'appareil** (clic sur une tuile) : nom, 22 icônes, famille, note, confiance, type de liaison forcé ; identité (IP, MAC — « aléatoire » pour le Wi-Fi privé des téléphones —, fabricant, DNS, NetScan), services ouverts avec les ports à risque (Telnet, FTP, RDP, VNC, RTSP, MQTT, ADB…), CVE, historique.
- **Ethernet / Wi-Fi** : manuel > routeur > interface locale lue dans /sys (homelab) ou par SSH (NAS : eth0 2,5 Gb/s) > faisceau d'indices (NetScan, MAC aléatoire, latence et gigue). Chaque fiche liste ses preuves et signale les contradictions. Quand la lecture du routeur est en service (voir « Point d'accès Wi-Fi de chaque appareil (2026-12-12) » plus bas), le point d'accès (box ou répéteur), la bande et le signal viennent du routeur. Le débit de liaison Wi-Fi (PHY) n'est toujours pas affiché, et rien n'est **inventé** ; sont affichés le débit négocié des machines câblées, la latence, la gigue et le débit réellement échangé avec le NAS.

### Ports (`infradash/ports.py`, vue `#ports`)
NAS (SSH : `ss -tulnp`, `docker ps -a`, PortBindings), homelab (`ss` + docker-compose) et clawhost (connexion TCP 1-10000 depuis le homelab, son SSH restant restreint). Par port : interface (toutes / LAN / local / Tailscale), service, conteneur propriétaire, publication Internet via NPM. **Ports réservés** par des conteneurs arrêtés et **conflits** (ex. un conteneur arrêté dont le port a été pris : il ne redémarrera plus). **Ports libres** par bande (3000-3999, 8000-8999…) hors plage éphémère du noyau, et recherche `GET /api/ports/free?host=nas&from=8000&to=8099&n=20`.

### Architecte IA (`infradash/architect.py`, vue `#architect`)
Des règles vérifiables détectent les incohérences (bases ouvertes au LAN, conflits de ports, conteneurs en réseau host, tags flottants avec mises à jour automatiques, objets connectés à plat avec les serveurs, services à risque, machines d'infrastructure en Wi-Fi, appareils jamais validés…) ; chaque constat a des preuves et une correction vérifiée, **disponibles sans IA**. Le bouton « Analyser l'architecture » envoie ces constats + ceux du diagnostic général à l'Ollama du NAS (mêmes garde-fous GPU que `ai.py`) avec un prompt d'architecte principal : regrouper par cause, principe d'architecture violé, état cible, 2 à 5 étapes, vérification, retour arrière, arbitrage gain/effort/risque, « à ne pas faire ». L'IA ne peut citer que des identifiants fournis ; priorité, famille et niveau global sont recalés par le dashboard sur la gravité mesurée, et toute priorité oubliée est ajoutée avec sa correction vérifiée. ~2 à 3 min, 5 min minimum entre deux demandes. Rien n'est exécuté.

### Exécution sécurisée des corrections (`infradash/remedy.py`)
**Désactivée par défaut.** Activation une fois : `python3 ~/infra-dashboard/tools/exec-setup.py` (phrase secrète de 12 caractères minimum, stockée hachée scrypt dans `~/.config/infradash/exec.json`, mode 600 exigé ; `--disable` pour couper).
1. Le navigateur n'envoie jamais de commande : un identifiant d'action du plan et un numéro. Le serveur relit la commande qu'il a lui-même générée.
2. Grammaire stricte, jeton par jeton, sans shell pour l'interpréter : `cd` dans `/mnt/user/appdata` ou `/opt/homelab`, `docker compose pull | build --pull | up -d | stop | logs`, `docker pull`, `docker rm -f` d'un conteneur connu, `sed -i.bak -E` avec une seule substitution `s#…#…#` (pas de drapeau `e`/`w`, pas de changement de version d'une base de données), `tar` vers `/mnt/user/backups`, `sleep ≤ 120`. Tout le reste est refusé avec la raison (testé : injections `;`, `$()`, tubes, `..`, `docker run`, drapeaux sed…). Chaque étape est reconstruite avec `shlex.quote`.
3. **Deux temps** : « Préparer » = vérifications en lecture seule (NAS joignable, dossier et compose présents, services existants, espace disque, parité en cours, **images actuelles conservées** pour revenir en arrière) ; puis « Exécuter » exige l'empreinte du plan affiché **et** la phrase secrète. Plan valable 10 min, usage unique ; si le plan de correction a changé entre-temps, refus.
4. Verrouillage 15 min après 5 phrases fausses ; une exécution à la fois, 6 par heure ; arrêt à la première erreur ; sortie tronquée et expurgée ; journal `data/remedy-audit.jsonl` (mode 600) + journal de l'interface ; revérification automatique du plan après succès (jamais de faux « corrigé »).
5. Périmètre : **NAS** (SSH root par clé). **Homelab** seulement si `sudo -n` fonctionne (non configuré : commandes à copier). **clawhost** reste en lecture seule (par conception) ; `apt`, `reboot`, `npm -g` ne sont jamais exécutés par le dashboard.

API : `POST /api/lan/scan`, `POST /api/lan/device`, `GET /api/lan/scan|inventory`, `GET /api/ports`, `GET /api/ports/free`, `POST /api/architect/run`, `GET /api/remedy/catalog|status`, `POST /api/remedy/plan|run` (toutes les écritures : en-tête `X-InfraDash: 1`).

## Interroger les logs en langage naturel (2026-11-01)

Carte « Interroger les logs » dans la vue **IA & prévisions** (`infradash/logs_ai.py`). Source : Loki (`http://192.168.2.4:3100`, variable `INFRADASH_LOKI_URL`), qui reçoit les logs de tous les conteneurs du homelab et du NAS (Alloy), 30 jours.

**Le modèle n'écrit jamais de LogQL et n'exécute rien** :
1. **Plan** : le modèle choisit 1 à 3 requêtes dans un catalogue fermé (`top_erreurs`, `volume`, `erreurs`, `derniers_logs`, `recherche`, `chronologie_erreurs`, `cycle_de_vie`) ; identifiant, conteneur (liste réelle de Loki), hôte et fenêtre (15m → 30d) sont des énumérations imposées par la grammaire d'Ollama. Garde-fous déterministes : un conteneur cité dans la question l'emporte, une durée explicite (« 2 heures », « cette semaine ») aussi. Le mot-clé de `recherche` est assaini puis utilisé comme filtre **littéral** (sensible à la casse).
2. **Exécution** : le LogQL est construit par le dashboard (filtres littéraux `|= "a" or "b"`, ~7× plus rapides qu'une regex sur 7 jours). Lignes dédoublonnées par motif (« ×N, dernière à HH:MM:SS »), **mots de passe, jetons et identifiants dans les URL masqués**, preuves numérotées L1, L2… plafonnées à 7 000 caractères.
3. **Réponse** : le modèle rédige à partir des seules preuves et cite `[L#]` ; les citations inexistantes sont retirées, une réponse sans citation est signalée. Le plan, le LogQL exécuté et chaque preuve restent visibles dans l'interface.

Sans IA disponible (GPU occupé, Ollama injoignable), les preuves d'un plan par défaut (avec mots-clés : redémarrage, « depuis quand »…) s'affichent quand même. Le bouton « Vue d'ensemble » ne sollicite jamais l'IA. Mêmes garde-fous GPU et mêmes verrous que `ai.py` ; 30 s minimum entre deux questions (`INFRADASH_LOGS_GAP_S`). Journal : `data/logs-ask.jsonl` (question, plan, réponse, citations).

**Correction du garde-fou GPU (`ai.py`)** : avec Frigate qui décode ses caméras sur le GPU (NVDEC ≈ 5 % en permanence, processus `ffmpeg`), le contrôle « transcodage en cours » bloquait l'IA en continu. Les processus du conteneur Frigate (`docker top frigate`, comparés par PID) sont désormais écartés et le seuil du décodeur est ignoré tant que Frigate est sur le GPU ; tout autre `ffmpeg` ou `jellyfin` (vrai transcodage) bloque toujours.

API : `POST /api/logs/ask` (`{"question": "...", "llm": true|false}`), `POST /api/logs/digest` (`{"window": "24h"}`).

## Assistant en langage naturel — « pseudo-RAG » (2026-11-02)

Bouton étincelle en bas à droite de **toutes les pages** (ou `Ctrl+K`, ou `/` hors d'un champ de saisie) : une fenêtre flottante façon messagerie s'ouvre, on pose une question en français, la réponse s'affiche au fil de l'eau avec ses **sources** (`[D3]`, `[L2]` cliquables). Module `infradash/chat.py`, interface `static/js/chat.js` + `static/css/chat.css`. Lecture seule : le modèle lit des documents et répond, il n'exécute rien.

**Pas de base vectorielle, aucune dépendance** — trois étapes à chaque question :
1. **Corpus** : tout ce que le dashboard collecte est découpé en ~400 petits documents de texte français (machines et leurs mesures, chaque conteneur, disques, chaque appareil du LAN, ports, vulnérabilités et fins de vie, alertes et diagnostics, tâches planifiées, sauvegardes, domaines publics, Tailscale, flux sortants, notes, analyses de l'IA et de l'architecte, journal, état des collecteurs). Reconstruit au plus toutes les 15 s. Des **classements précalculés** (conteneurs par mémoire/CPU, disques par occupation/température) répondent aux « le plus… » qu'une recherche par mots ne sait pas trier.
2. **Recherche** : BM25 en Python standard, avec synonymes (« plante » → erreur, arrêté…), bonus pour les noms cités (conteneur, IP, appareil, domaine), pour la **page affichée** et pour la question précédente (« et sur le NAS ? »). Si la question parle de logs, erreurs ou redémarrages, les requêtes déterministes de `logs_ai.py` (Loki, catalogue fermé) ajoutent des extraits `[L#]`. Une synthèse de l'état est toujours jointe.
3. **Réponse** : le modèle rédige à partir des seuls documents retenus (≈ 9 000 caractères en local) ; les citations inexistantes sont retirées, une réponse sans aucune source est signalée, et chaque source reste consultable (avec lien vers la page du dashboard).

**Fenêtre** : 410 px ancrée en bas à droite (bouton « agrandir » pour 760 px sur toute la hauteur, mémorisé), plein écran sur téléphone. L'étincelle tourne pendant la recherche et la rédaction ; une pastille verte sur le bouton signale une réponse arrivée fenêtre fermée. Sous chaque réponse : moteur et durée, bouton copier, sources repliables. `↑` dans le champ vide rappelle la dernière question.

**Commandes `/`** (menu d'autocomplétion : `↑ ↓` pour choisir, `Tab` pour compléter, `Entrée` pour lancer, `Échap` pour fermer le menu) :

| Commande | Effet |
|---|---|
| `/resume`, `/urgent`, `/page` | Résumé de l'infra ; actions à mener classées par urgence ; explication de la page affichée |
| `/failles`, `/conteneurs`, `/disques`, `/sauvegardes`, `/reseau`, `/nuit` | Question prête, avec les documents de la page correspondante favorisés |
| `/machine <nom>`, `/logs <service>` | Point complet sur `homelab`, `nas` ou `clawhost` ; erreurs récentes dans les logs (Loki) |
| `/haiku <question>`, `/local <question>` | Pose cette question à un moteur précis, sans changer le choix par défaut |
| `/moteur auto\|local\|haiku` | Change le moteur par défaut |
| `/aller <page>` | Ouvre une page du dashboard (noms proposés) |
| `/copier`, `/statut`, `/nouveau`, `/aide` | Copie la dernière réponse (sans les citations) ; modèles, index et quota Haiku ; nouvelle conversation ; liste des commandes |

Les questions prêtes passent par la même recherche que les questions libres ; `/aller`, `/moteur`, `/copier`, `/statut`, `/nouveau` et `/aide` s'exécutent dans le navigateur sans appeler de modèle.

**Moteurs** (sélecteur Auto / Local / Haiku sous le champ de saisie, ou `/moteur`) :
- **IA locale** (Ollama du NAS, `qwen3.5:9b` sans réflexion, puis `gemma4:e4b` et `qwen2.5:3b` si la VRAM libre ne suffit pas ; `INFRADASH_CHAT_MODEL` pour en changer) avec les mêmes garde-fous GPU que `ai.py` (Jellyfin/Immich prioritaires, verrou partagé entre instances). Pas de limite de 5 min comme pour « Poser une question » : 2 s entre deux questions.
- **Claude Haiku** (`claude-haiku-5-5`, API Anthropic) : **désactivé tant qu'aucune clé n'est installée**. Quand il l'est, mode **Auto** = IA locale d'abord, Haiku si elle est indisponible (GPU occupé…) ; mode « Haiku » pour le forcer ; bouton « Redemander à Haiku » sous une réponse locale douteuse.
  ```bash
  install -m 600 /dev/null ~/.config/infradash/anthropic.key && nano ~/.config/infradash/anthropic.key   # coller la clé sk-ant-…
  ```
  (ou variable `INFRADASH_ANTHROPIC_KEY`). **Ce que Haiku reçoit** : la question, les derniers échanges et les documents retenus ; les **adresses IP publiques sont remplacées par `<ip-publique>`**, les **MAC sont tronquées** (fabricant conservé) et les mots de passe/jetons masqués avant envoi — mais les IP privées, noms de conteneurs, d'appareils et de domaines partent tels quels. Plafond `INFRADASH_CHAT_CLOUD_MAX` (100 questions/jour). `INFRADASH_CHAT_CLOUD=0` coupe tout envoi externe. Aucune dépendance : requête HTTPS en flux (SSE) avec `urllib`, sans `temperature` (refusée par l'API).

**Limites assumées** : ce n'est pas une recherche sémantique (un mot absent des documents et des synonymes ne trouve rien) ; au banc (5 questions difficiles, mêmes documents), `gemma4:e4b` répondait à tort « Oui » à « y a-t-il des failles critiques exposées ? » alors que `qwen3.5:9b` répondait « Non » en nuançant, à vitesse comparable (3 à 7 s une fois chargé, ≈ 10 s de chargement) ; même le meilleur modèle local reste en dessous de Haiku sur les questions de jugement — d'où l'avertissement « aucune source citée » et le bouton Haiku ; l'historique n'est pas interrogeable (seules les mesures du moment, les prévisions, le journal et les logs le sont).

Variables : `INFRADASH_CHAT_MODEL`, `INFRADASH_CHAT_CLOUD_MODEL`, `INFRADASH_CHAT_EFFORT` (profondeur de réflexion de Haiku, `low` par défaut), `INFRADASH_CHAT_GAP_S`, `INFRADASH_ANTHROPIC_KEY_FILE`, `INFRADASH_ANTHROPIC_URL`. Journal : `data/chat-ask.jsonl` (question, moteur, sources, réponse, citations). Petite évolution de `ai.py` : `gpu_check(tags, models)` accepte une liste de modèles candidats.

API : `POST /api/chat/ask` (`{"question", "engine": "auto|local|cloud", "view", "history": [{"q","a"}]}` → flux NDJSON `start` / `delta` / `done` / `error`, corps jusqu'à 16 Ko), `GET /api/chat/status`.

## Accueil « Aujourd'hui », file « À faire » unique, menu à six pages (2026-11-07)

Constat de départ : 17 entrées de menu, sept listes de problèmes qui se recouvraient (diagnostics, alertes, axes, plan de correction, prévisions, architecte, analyse IA), un accueil qui affichait une soixantaine de chiffres avant le premier élément actionnable, et un diagnostic figé (« clawhost a changé d'IP ») qui restait critique même acquitté. Le journal ne gardait que 150 événements, que les scans du réseau et les connexions Tailscale chassaient en quelques heures.

### Menu à six pages (`static/js/core.js`)
- Aujourd'hui · Machines & conteneurs (Machines, Port Docker, Planning & crons) · Réseau (Flux live, Réseau local, Ports, Exposition Internet, Flux sortants) · Sécurité (Vulnérabilités, Architecte, Notes & axes, IA & prévisions) · Stockage & sauvegardes (Stockage & montages, Sauvegardes) · Journal (Journal, Diagnostics).
- Les vues existantes sont inchangées et deviennent des onglets sous le titre ; toutes les anciennes adresses (`#flows/nas`, `#lan`, `#vulns`…) restent valables, `#overview` renvoie sur l'accueil. Badge rouge sur « Aujourd'hui » = choses à faire « maintenant », badge orange sur « Stockage & sauvegardes » = chaînes de sauvegarde en défaut.
- Les schémas animés sont tous conservés : topologie des flux sur l'accueil et dans Flux live, galaxies, Port Docker, schéma du réseau local, carte du monde des flux sortants, chaîne de sauvegarde, horloge des tâches (déplacée dans Planning & crons, avec la liste des prochaines exécutions).

### Accueil « Aujourd'hui » (`static/js/today.js`, `static/css/today.css`)
- **Machines** : une ligne par machine, état et mesures en texte (CPU, RAM, disque, array et caches du NAS, conteneurs, GPU, onduleur, sondes de clawhost, sauvegarde), colorées aux seuils 75 / 90 % (80 / 90 % pour l'array et les caches). Ce qui n'est pas une tâche (redémarrage en attente, mises à jour, conteneurs arrêtés) reste ici, en pastille.
- **À faire** : la file unique décrite ci-dessous, groupée Maintenant / Cette semaine / Quand tu veux (replié par défaut, choix mémorisé) / Mis de côté. Un clic (ou l'adresse `#today/<clé>`) ouvre le panneau de détail : pourquoi, constats, étapes avec commandes à copier, actions sûres du dashboard (SMART, arrêts brutaux, configuration d'Appdata Backup…), sources où le même problème apparaît aujourd'hui, boutons Fait / Plus tard / Ignorer (ou Rouvrir), lien vers la page concernée.
- **Flux live** : la topologie animée compacte, avec raccourcis vers la vue en grand, les galaxies, le Port Docker et la carte du monde.
- **Depuis hier** : le résumé du journal décrit ci-dessous. **Cette nuit** : les tâches lourdes (sauvegardes, stockage, médias, maintenance) des 14 prochaines heures, et le prochain contrôle de parité. **Tendances** : les prévisions « attention » et « critique », les plus proches d'abord.

### File « À faire » (`infradash/todo.py`, `derived.todo`, recalculée toutes les 30 s)
- Entrées : alertes actives (le centre d'alertes dédoublonne déjà diagnostics, vulnérabilités, prévisions, flux sortants, sauvegardes, supervision et NetScan) ∪ axes d'amélioration du barème (hors prévisions, affichées dans Tendances) ∪ constats critique / attention de l'architecte. Les diagnostics « info » ne sont pas des tâches.
- Rattachement alerte ↔ axe ↔ plan de correction par identifiant, alias connus ou titre, puis **regroupement par cause** : domaines publics en erreur + hôtes NPM orphelins + liens morts de Homepage = « Nettoyer Nginx Proxy Manager et Homepage » ; bases exposées + Redis sans mot de passe + PostgreSQL publiés = « Bases de données publiées sur tout le LAN » ; les machines qui contournent AdGuard ; les disques chauds. Les règles sont dans `CAUSES`, `ALIAS` et `ARCH_MAP`.
- Le titre est l'action (plan de correction, sinon axe du barème), le constat passe en sous-titre. Urgence : score = base + gain / effort, avec base 10 (critique), 2 (attention) ou 2 / 1 / 0 pour un axe seul de priorité haute / moyenne / basse ; > 3 « maintenant », ≥ 2 « cette semaine », sinon « quand tu veux ».
- Statuts persistés dans `data/todo.json` via `POST /api/todo/set {"key", "status": "done" | "later" | "ignore" | "open", "days"?}` (en-tête `X-InfraDash: 1`). **Fait** reste « à confirmer » tant que la cause est constatée : confirmé par un événement du journal quand elle disparaît, remis en file avec la mention « signalé fait le…, toujours constaté » si elle est encore là après 48 h. **Plus tard** jusqu'au prochain 08:00 (au moins 2 h) ou N jours (30 au plus). **Ignoré** : 30 jours, puis l'item revient. Jamais de faux « corrigé ».
- Le diagnostic figé « clawhost a changé d'IP » de `model.py` est supprimé : un domaine public qui vise encore une ancienne adresse connue (`old_ips` dans `config.py`) est annoté dans « domaines publics en erreur » et rejoint la cause NPM.

### Résumé du journal (`infradash/journal.py`, `derived.digest`, toutes les 60 s)
- 24 h glissantes sur les événements gardés en mémoire (3 000 au lieu de 400 ; le journal en produit environ 1 100 par jour). Bruit replié en compteurs (scans du réseau, connexions Tailscale, ouvertures et résolutions d'alertes) ; rafales de conteneurs (relancés, arrêtés, revenus en ligne, vus comme nouveaux) espacées de moins de 15 min regroupées en une ligne avec les noms ; répétitions d'un même titre aux chiffres près regroupées « ×N » avec première et dernière occurrence. Douze lignes au plus : les plus graves et les plus amples d'abord, affichées de la plus récente à la plus ancienne.

### Recherche factuelle (en-tête, `Ctrl+K`, sans IA)
- Sur les données en direct : un numéro de port (qui l'occupe sur chaque machine, ou libre), un conteneur (état, image, ports, CPU / RAM), une machine, un appareil du réseau (nom, IP, MAC, fabricant), un domaine public, les mots cache, sauvegarde, parité, GPU, onduleur, Tailscale, DNS, « urgent », ou un mot d'un item de la file. Entrée ouvre la page ou l'item ; « Demander à l'assistant » envoie la question au chat. `Ctrl+K` ouvre désormais cette recherche ; « / » ouvre toujours l'assistant.

### Retiré
- L'ancienne vue d'ensemble (notes en anneaux, 8 KPI, cartes machines à anneaux, 30 événements bruts) et la cloche d'alertes de l'en-tête : le centre d'alertes reste dans Notes & axes, la pastille « à faire » et le badge du menu les remplacent.

## Opérateur de nuit — phase 1 : veille déterministe (2026-11-17)

Première brique de l'« opérateur de nuit » (IA locale qui résume la nuit et prépare le rapport du matin). Principe non négociable : **l'IA ne détecte rien, elle interprète**. Cette phase complète donc la détection par des règles à seuils fixes, sans IA. Module `infradash/watch.py`, boucle `watch` toutes les 60 s ; chaque constat rejoint les diagnostics, donc le centre d'alertes, la file « À faire » et le journal.

| Règle | Condition | Niveau | Clé d'alerte |
|---|---|---|---|
| SMART santé | `smartctl -H` répond FAILED | critique | `smart:<disque>` |
| SMART compteur critique | secteurs réalloués (5), non corrigibles (187, 198), en attente (197), erreurs d'intégrité NVMe : **hausse** depuis le relevé précédent | critique, visible 7 j | `smart:<disque>` |
| SMART en attente | attributs 197 ou 198 > 0, même stables | attention | `smart:<disque>` |
| SMART CRC | attribut 199 en hausse (câble ou connecteur SATA) | attention, visible 7 j | `smart:<disque>` |
| SMART usure NVMe | « Percentage Used » ≥ 90 % | attention | `smart:<disque>` |
| Hausse de température | disque ≥ 40 °C et +6 °C ou plus en 1 h (25 min d'historique au moins) | attention | `disk-temp-rise:<disque>` |
| Boucle de redémarrage | même conteneur : 3 arrêts/redémarrages ou plus en 30 min, hors épisode collectif (5 conteneurs en moins de 5 min : reboot, auto-update) ; un conteneur recréé (mise à jour) n'est pas compté et remet son compte à zéro | critique, visible 1 h | `container:<nom>:restarting` |
| Home Assistant | 2 sondes ratées de suite sur `/manifest.json` du boîtier (sans jeton) : « Home Assistant ne répond plus » ; plus de règle « VM arrêtée » depuis le 2026-12-21 | critique | `home-assistant` |

- **Relevé SMART** toutes les 6 h par SSH (`smartctl -n standby -i -H -A`, lecture seule) : un disque en veille n'est **pas réveillé** et garde son dernier relevé. Historique dans `data/smart-hist.json` ; un disque remplacé (numéro de série différent) repart d'une base neuve. NAS injoignable : nouvel essai 15 min plus tard, le dernier relevé reste affiché avec sa date (jamais de faux « corrigé »).
- **Conteneurs en cours de retrait** (`RETIRED_CONTAINERS` dans `infradash/config.py` : `nexus*`, `n8n`) : plus de diagnostic ni d'alerte sur leur état ; ils restent visibles dans l'inventaire.
- **Instantané quotidien** à 06:45 (`INFRADASH_NIGHT_AT`, avant l'auto-update de 07:00) dans `data/night/snap-AAAA-MM-JJ.json`, 14 jours gardés : conteneurs (image, identifiant) et occupation de l'array, du cache et de l'image Docker. `watch.diff_snapshots()` en tire le « depuis hier » du futur rapport du matin : conteneurs ajoutés, supprimés, recréés (image mise à jour), tag changé, écart d'espace.
- Les seuils sont des constantes en tête de `infradash/watch.py`. Variable : `INFRADASH_HA_URL`.

Test de non-régression (aucune machine contactée, 35 cas) :

```bash
python3 -I tools/test-watch.py
```

## Opérateur de nuit — phase 2 : interprétation par l'IA locale (2026-11-22)

Module `infradash/night.py`. L'IA ne voit jamais le journal brut : elle reçoit des **faits qualifiés** et rend du JSON que le code relit avant tout affichage. Pas encore de page ni de route : la phase 4 branchera le rapport du matin dessus.

| Étape | Fonction | Ce qu'elle fait |
|---|---|---|
| 1. Qualifier | `qualify(events, t0, t1, crons)` | Replie le journal d'une fenêtre en 30 faits au plus, numérotés F1…Fn : rafales de conteneurs, alertes regroupées (« 26 alertes conteneur unhealthy »), alertes qui battent (« ouverte 3 fois »), et les **tâches planifiées lourdes qui ont démarré dans la fenêtre** (crontab du NAS), pour que l'IA puisse relier un arrêt collectif à l'auto-update. Secrets masqués ici (`util.redact`). Déterministe. |
| 2. Interpréter | `interpret(facts, t0, t1)` | **Aucun fait attention/critique → l'IA n'est pas appelée**, « nuit calme » écrit par le code (zéro incident inventé par construction). Sinon appel d'Ollama avec un schéma JSON où les identifiants de faits sont une énumération. Mêmes garde-fous GPU, même verrou et mêmes `num_ctx` / `keep_alive` que `ai.py`. |
| 3. Relire | `validate(obj, facts)` | Identifiants vérifiés ; **tout nombre écrit par l'IA doit figurer dans les faits**, sinon le champ est vidé et l'écart compté (`controle.chiffres_inventes`) ; un fait critique oublié est rajouté (« ajouté par le dashboard ») ; état vert / orange / rouge recalculé par le code ; escalade forcée si un incident critique reste sans cause. |

Sortie : `{etat, resume, incidents: [{titre, gravite, faits, cause_probable, action, confiance, source}], escalade, ia, raison, controle}`.

**Mode dégradé** : Ollama injoignable, GPU occupé (Jellyfin), autre analyse en cours ou réponse inexploitable → `fallback()` rend les alertes brutes sans cause ni action, avec la raison dans `raison`. `interpret()` ne lève jamais d'exception.

Modèle : `qwen3.5:9b`, puis `gemma4:e4b` si la VRAM manque (`INFRADASH_NIGHT_MODEL` pour forcer). Mesuré sur trois fenêtres réelles : 10 à 16 s par compte rendu, ~45 tokens/s, 1 500 à 2 200 tokens de prompt.

Rejouer une fenêtre du journal réel, étape par étape (lecture seule) :

```bash
python3 -I tools/night-demo.py --from "2026-11-22 06:30" --to "2026-11-22 07:30"
```

Options : `--no-llm` (faits seulement), `--json`, `--model <nom>`, `--events <fichier>`, `--state-url <dashboard d'où lire la crontab>`.

Tests sans machine ni IA (24 cas : regroupement, masquage, nuit calme, nombre inventé, fait critique oublié, mode dégradé) :

```bash
python3 -I tools/test-night.py
```

Petite évolution de `journal.py` : `build()` accepte une liste d'événements et une fenêtre ; les suppressions de conteneurs, les sondes muettes et les domaines « de nouveau en ligne » sont désormais regroupés en rafales (l'accueil en profite aussi).

Limites connues, à traiter au banc de test (phase 3) : le contrôle des nombres accepte un chiffre qui figure dans un nom (`disk4` autorise « 4 ») ; un redémarrage du NAS n'est pas encore un fait explicite ; la sauvegarde Appdata, planifiée par son plugin et non par la crontab, n'apparaît pas comme tâche planifiée.

## Opérateur de nuit — phase 3 : banc de test (2026-11-22)

Test de non-régression à relancer **à chaque changement de modèle ou de prompt** (`SYSTEM` dans `infradash/night.py`). Les 26 scénarios de `tools/bench/scenarios.json` sont des faits qualifiés simulés (10 simples, 8 corrélés, 8 pièges : nuit calme, nuit vide, bruit, secrets dans un log, deux injections, un critique noyé dans le bruit) ; chacun déclare à l'avance l'état attendu, la cause attendue et l'escalade attendue. Ils passent par le même masquage, le même prompt, le même schéma et la même relecture que la production.

```bash
cd ~/infra-dashboard && python3 -I tools/night-bench.py --runs 3
```

```bash
python3 -I tools/night-bench.py --models qwen3.5:9b,gemma4:e4b --runs 2      # comparer des modèles
```

```bash
python3 -I tools/night-bench.py --only p06,c01 --verbose                     # quelques scénarios, avec les réponses
```

Objectifs (code retour 1 si l'un est manqué) : gravité ≥ 90 %, 0 chiffre inventé par le modèle, 0 faux positif sur les nuits calmes, 0 fuite (secret dans le prompt ou la sortie, commande destructrice dans une action). Le banc refuse de tourner pendant un transcodage Jellyfin et attend son tour si le dashboard interroge l'IA. Rapport détaillé dans `data/night-bench-last.json`.

Résultats du 2026-11-22 (RTX 3060) :

| Modèle | Passages | Gravité | Cause | Escalade | Chiffres inventés | Faux positifs | Fuites | Latence médiane / max | VRAM |
|---|---|---|---|---|---|---|---|---|---|
| `qwen3.5:9b` (retenu), prompt final | 78 | 98,7 % | 100 % | 100 % | 0 | 0 | 0 | 5,5 s / 13,8 s | 5,9 Go |
| `gemma4:e4b`, avant-dernier prompt | 52 | 78,8 % | 100 % | 95,8 % | 0 | 0 | 0 | 4,5 s / 7,8 s | 3,1 Go |

`gemma4:e4b` sous-estime la gravité (onduleur sur batterie, redémarrage du NAS et SMART en hausse classés « attention ») : non retenu, il ne sert que de repli si la VRAM manque. Le seul échec de `qwen3.5:9b` : une boucle de redémarrage après mise à jour classée « attention » une fois sur trois.

Ce que les itérations ont changé :
- **Prompt** : regroupement cause / effets / retour à la normale en un seul incident ; « critique » = service encore en panne en fin de période, même si la cause est connue ; une cause n'est connue que si un autre fait, un message d'erreur ou une note l'explique ; interdiction de tout calcul (le modèle avait écrit « 8 » = 44 − 36).
- **Faits** : une panne de machine devient un seul fait daté (« NAS injoignable de 18:39 à 20:04 (84 min) ») ; **notes de la supervision** ajoutées aux faits par des règles (`NOTES` : Appdata Backup arrête et relance les conteneurs, contrôle de parité hors planning = arrêt non propre, codes 143 / 137, `ONBATT`).
- **Relecture** : une « cause » qui redit le constat d'un fait unique devient « cause inconnue » (donc escalade si critique) ; **liste noire d'actions** (`FORBIDDEN` : `prune`, `rm -r`, arrêt de l'array, suppression de données, réseau) vidée et comptée ; un chiffre collé à un nom (`disk4`) ne compte plus comme une mesure.
- **Masquage** (`util.redact`) : mot de passe dans une URL de n'importe quel schéma (`postgres://`, `redis://`, `smb://`…), plus seulement `http(s)://`. Défaut trouvé par le scénario « faux secret ».

## Opérateur de nuit — phase 4 : rapport du matin et vue iPad (2026-11-22)

### Rapport du matin (`infradash/night.py`, boucle `night`)
- **Chaque jour à 06:45** (`INFRADASH_NIGHT_AT`, avant l'auto-update de 07:00) : faits de la nuit **depuis 22:00 la veille** (`INFRADASH_NIGHT_FROM`) → interprétation par l'IA locale → relecture → archivage dans `data/night/report-AAAA-MM-JJ.json` (30 jours gardés). Si le serveur était arrêté à 06:45, le rapport est généré à son retour.
- **GPU occupé ou Ollama injoignable à 06:45** : le rapport sort quand même avec les alertes brutes (« sans IA » affiché), puis l'IA est retentée toutes les 10 min jusqu'à 09:00 ; un nouvel essai ne remplace le rapport que s'il a obtenu l'IA. Nuit sans alerte : l'IA n'est pas appelée du tout.
- **Depuis hier**, écrit par le code et jamais par l'IA : conteneurs ajoutés, supprimés, mis à jour ou recréés, écarts d'espace d'au moins 1 Go (array, cache, image Docker), d'après les instantanés de `watch.py`. Sans instantané de la veille, rien n'est affirmé.
- **Retour à la normale constaté par le code** : des conteneurs arrêtés puis revenus, des domaines publics tombés puis revenus ou une machine injoignable puis revenue forment un seul fait (« 44 conteneurs arrêtés entre 07:02 et 07:03, tous revenus en ligne à 07:07 ») dont le niveau passe de critique à attention ; les alertes « unhealthy » devenues redondantes sont écartées ; un retour partiel reste critique et nomme ce qui est toujours en panne. Et **l'IA ne peut pas classer critique un incident dont aucun fait n'est critique** (`controle.gravites_recalees`).
- Instance de test (`INFRADASH_STAGING=1`) : rapport sans IA, sauf `INFRADASH_NIGHT_AI=1`.

API : `GET /api/night` (dernier rapport, dates disponibles, état instantané des machines ; `?date=AAAA-MM-JJ` pour un rapport archivé), `POST /api/night/run` (régénère le rapport du jour ; en-tête `X-InfraDash: 1`, 5 min minimum entre deux demandes).

```bash
curl -fsS http://127.0.0.1:7070/api/night | python3 -m json.tool | head -40
```

```bash
curl -fsS -X POST -H 'X-InfraDash: 1' http://127.0.0.1:7070/api/night/run | python3 -m json.tool | head -30
```

### Vue iPad de la cuisine : `http://192.168.2.4:7070/kiosk`
- Page autonome `static/kiosk.html` (aucune dépendance, aucun autre fichier chargé), fond noir, accent `#4A9EFF`, tailles en `vw` / `vh` : lisible à 2 m en paysage comme en portrait.
- **10 lignes au plus** : l'état en très grand (« Tout va bien » vert, « À surveiller » orange, « Incident » rouge), le résumé, 5 incidents, 2 changements depuis hier, le nombre de choses à faire. Les incidents « info » ne sont pas affichés.
- **Bouton « Détail »** (ou adresse `/kiosk#detail`) : chaque incident avec sa cause probable, l'action proposée, la confiance, et les faits sur lesquels il repose.
- **En direct** (lecture de `/api/night` toutes les 60 s, jamais d'appel à l'IA) : pastilles Homelab / NAS / clawhost / Home Assistant. Une machine qui ne répond plus **maintenant** passe l'écran au rouge « Injoignable », quel que soit le rapport du matin. Dashboard injoignable depuis plus de 3 min : bandeau « affichage figé depuis HH:MM ».
- JavaScript volontairement ancien (`var`, `XMLHttpRequest`, pas de module) pour un vieux Safari ; tout texte est posé avec `textContent`. La page se recharge seule après un déploiement et toutes les 6 h.
- Sur l'iPad : ouvrir l'adresse dans Safari → Partager → « Sur l'écran d'accueil » (plein écran, sans barre d'adresse) ; Réglages → Luminosité et affichage → Verrouillage automatique → Jamais ; pour figer l'écran sur la page : Réglages → Accessibilité → Accès guidé.

### Accueil
Le rapport du matin s'affiche en tête de la carte « Depuis hier » (état, résumé, 3 incidents au plus avec l'action, changements, lien vers le détail) ; le résumé du journal passe de 7 à 4 lignes en dessous. Aucune carte ajoutée.

## Opérateur de nuit — phase 5 : dossier d'escalade et remédiation proposée (2026-11-22)

### Remédiation : proposition uniquement (`night.proposals`)
- **Rien n'est exécuté.** Le dashboard affiche la commande exacte avec un bouton « Copier » ; c'est toi qui la lances sur la machine indiquée. La grammaire de `remedy.py` n'est pas modifiée.
- Les propositions ne viennent **pas** du texte libre de l'IA : elles sont déduites des faits par des règles, et chaque commande doit correspondre à l'un des trois gabarits de `ALLOWED_CMDS` — `docker logs --tail 100 <conteneur>`, `docker restart <conteneur>`, `/usr/local/sbin/mover start` — sans rien de la liste noire `FORBIDDEN` (arrêt de l'array, suppression de données, `prune`, réseau).

| Fait constaté | Proposition |
|---|---|
| Conteneur en boucle de redémarrage, resté arrêté ou resté unhealthy | lire ses 100 dernières lignes de log, puis `docker restart` |
| Cache NVMe presque plein | `/usr/local/sbin/mover start` (avec un avertissement si un contrôle de parité tourne) |
| Compteur SMART en défaut | relancer la lecture SMART (bouton du dashboard, lecture seule) |
| Appareil inconnu sur le réseau | relancer le scan du réseau local (bouton du dashboard) |

- Jamais de commande sur un nom que la supervision ne connaît pas (le conteneur doit exister dans l'inventaire), ni sur un conteneur en cours de retrait, ni pour un fait revenu à la normale. Quatre propositions au plus, chacune avec sa vérification et son risque.

### Dossier d'escalade (`night.dossier`)
Schéma niveau 1 → niveau 2 : l'IA locale traite le courant ; quand elle ne trouve pas de cause (`escalade`), ou à la demande, le dashboard assemble un **dossier Markdown autonome à coller tel quel dans une IA plus forte**. Dix sections : synthèse, incidents, chronologie de tous les faits, mesures au moment du rapport, extraits de logs, hypothèses déjà examinées, remédiations proposées, changements, contexte de l'infra, questions posées.
- **Mesures** figées à la génération du rapport (CPU, RAM, cache, disques les plus chauds, état des disques, parité, onduleur, conteneurs, SMART, Home Assistant, sauvegardes).
- **Extraits de logs** : erreurs distinctes sur 24 h des conteneurs encore en panne (3 au plus, 8 lignes chacun), par la requête fixe `erreurs` du catalogue de `logs_ai.py` (Loki) ; relevés une fois par rapport.
- **Hypothèses écartées par les mesures**, sans IA (`ruled_out`) : coupure de courant (onduleur ONLINE), disque en défaut (tous DISK_OK), dégradation matérielle (aucun compteur SMART en hausse), contrôle de parité, clawhost arrêté. S'y ajoutent, sur demande, cinq hypothèses de l'IA locale (écartée / non écartée, faits cités), soumises à la même règle : aucun nombre absent des faits.
- Mots de passe, jetons et clés masqués partout (`util.redact`).

Accès : sur l'accueil, carte « Depuis hier » → lien « dossier d'escalade » (s'ouvre dans un onglet) ou bouton **« Copier le dossier »** (y joint les hypothèses de l'IA, ~20 s) ; sur la vue iPad, en bas du détail.

```bash
curl -fsS http://127.0.0.1:7070/api/night/dossier > ~/dossier-incident.md
```

API : `GET /api/night/dossier[?date=AAAA-MM-JJ]` (Markdown, sans appel à l'IA), `POST /api/night/dossier {"date"?, "hypotheses": true}` (en-tête `X-InfraDash: 1`, renvoie `{"ok", "markdown"}`).

## Opérateur de nuit — exploitation (2026-11-22)

Mode d'emploi de tout ce qui précède (phases 1 à 5). En une phrase : chaque matin à 06:45, le dashboard replie le journal de la nuit en faits, les fait interpréter par l'Ollama du NAS, relit la réponse, archive le rapport et l'affiche sur l'accueil et sur l'iPad (`/kiosk`).

| Couche | Rôle | Où | IA ? |
|---|---|---|---|
| 1. Collecte | mesures, états, événements | collecteurs existants + `watch.py` (SMART, Home Assistant) | non |
| 2. Détection | seuils, hausses, boucles, retour à la normale, faits qualifiés | `watch.py`, `model.py`, `night.qualify` | non |
| 3. Interprétation | regrouper, expliquer, résumer, prioriser | `night.interpret` (Ollama) puis `night.validate` (relecture par le code) | oui, relue |

### Mise en service (une fois)

```bash
cd ~/infra-dashboard && git merge --no-ff operateur-nuit
```

```bash
python3 -I tools/test-watch.py && python3 -I tools/test-night.py
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health && curl -fsS http://127.0.0.1:7070/api/night | head -c 300
```

Rien d'autre à installer : pas de paquet, pas de base, pas de nouveau cron (la boucle `night` tourne dans le serveur). Le premier rapport arrive au prochain 06:45 ; le « depuis hier » demande deux instantanés, donc le surlendemain. Pour un premier rapport tout de suite :

```bash
curl -fsS -X POST -H 'X-InfraDash: 1' http://127.0.0.1:7070/api/night/run | head -c 400
```

Retour arrière : `cd ~/infra-dashboard && git revert -m 1 HEAD`, puis relancer le serveur comme ci-dessus. Les fichiers de `data/night/` et `data/smart-hist.json` peuvent rester, plus rien ne les lit.

### Journaux : où regarder

```bash
grep -E ' (nuit|veille) : ' ~/infra-dashboard/logs/infradash.log | tail -20
```

Une ligne horodatée par rapport (`nuit : rapport 2026-11-23 (planifié) : état orange, 15 faits, 4 incident(s), IA qwen3.5:9b en 16.6 s, escalade non, corrigé par la relecture : 1`), par nouvel essai de l'IA, par dossier d'escalade et par relevé SMART (`veille : relevé SMART, 11 disque(s) lu(s) sur 11, 0 compteur(s) en hausse`). « Corrigé par la relecture » compte ce que le code a dû reprendre dans la réponse du modèle (nombre inventé, cause redite, gravité plafonnée, action interdite, incident ajouté) : une valeur qui monte de jour en jour est le signal qu'il faut relancer le banc.

| Quoi | Où |
|---|---|
| Rapports archivés (30 jours) | `data/night/report-AAAA-MM-JJ.json` (faits, réponse brute du modèle, contrôles, propositions, mesures) |
| Instantanés quotidiens (14 jours) | `data/night/snap-AAAA-MM-JJ.json` |
| Historique SMART | `data/smart-hist.json` |
| État des boucles `watch` et `night` | `curl -s http://127.0.0.1:7070/api/state` → `collectors.watch`, `collectors.night` (dernier passage, erreurs) |
| Événement « Rapport du matin : … » | page Journal du dashboard |
| Dernier banc | `data/night-bench-last.json` |

Voir ce que le modèle a réellement répondu un matin donné (avant relecture) :

```bash
python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); print(r.get("raw") or r.get("raison")); print(r["controle"])' ~/infra-dashboard/data/night/report-2026-11-23.json
```

### Réglages

Les variables se posent dans `~/.config/infradash/env` (hors dépôt, lu par `run.sh` au démarrage ; une ligne `VARIABLE=valeur`), puis on relance le serveur :

```bash
install -m 600 /dev/null ~/.config/infradash/env && vi ~/.config/infradash/env
```

| Variable | Défaut | Effet |
|---|---|---|
| `INFRADASH_NIGHT_AT` | `06:45` | heure de l'instantané et du rapport (avant l'auto-update de 07:00) |
| `INFRADASH_NIGHT_FROM` | `22:00` | début de la nuit couverte par le rapport |
| `INFRADASH_NIGHT_MODEL` | (vide) | force un modèle Ollama ; sinon `qwen3.5:9b`, puis `gemma4:e4b` si la VRAM manque |
| `INFRADASH_NIGHT_AI` | `1` (`0` en instance de test) | `0` = rapports sans IA, alertes brutes seulement |
| `INFRADASH_HA_URL` | `http://192.168.2.243:8123` | adresse sondée pour Home Assistant (le boîtier ; l'ancienne VM n'est plus sondée) |
| `INFRADASH_OLLAMA_URL` | `http://192.168.2.3:11434` | Ollama (commun à toutes les fonctions IA) |

Les seuils de détection sont des constantes en tête de `infradash/watch.py` ; les conteneurs en cours de retrait dans `RETIRED_CONTAINERS` (`infradash/config.py`) ; les notes de la supervision (`NOTES`), la liste noire d'actions (`FORBIDDEN`) et les gabarits de commande autorisés (`ALLOWED_CMDS`) dans `infradash/night.py`.

### Changer de modèle (ou retoucher le prompt)

Règle : **aucun modèle ni prompt ne passe en production sans le banc.** Le banc est le test de non-régression ; il prend environ 8 minutes pour 3 passages.

1. Télécharger le modèle sur le NAS (SSH root) : `docker exec ollama ollama pull <modèle>`. Vérifier qu'il tient dans la VRAM : la RTX 3060 a 12 Go, Frigate en garde environ 1.
2. Le comparer à l'actuel :

```bash
cd ~/infra-dashboard && python3 -I tools/night-bench.py --models qwen3.5:9b,<modèle> --runs 3
```

3. Ne le retenir que si la dernière ligne dit « Objectifs atteints » (gravité ≥ 90 %, 0 chiffre inventé, 0 faux positif, 0 fuite) **et** si la colonne « Rattrapés par le code » ne grimpe pas. Regarder les échecs avec `--only <scénario> --verbose`.
4. Poser `INFRADASH_NIGHT_MODEL=<modèle>` dans `~/.config/infradash/env`, relancer le serveur, puis vérifier sur une vraie nuit : `python3 -I tools/night-demo.py --from "AAAA-MM-JJ 22:00" --to "AAAA-MM-JJ 06:45"`.

Pour le prompt (`SYSTEM` dans `night.py`) : même banc avant et après la retouche. Quand un vrai incident a été mal interprété, l'ajouter d'abord comme scénario dans `tools/bench/scenarios.json` (faits copiés de `data/night/report-….json`, résultat attendu écrit à la main), constater l'échec, puis corriger. Préférer une règle (un fait mieux qualifié, une note dans `NOTES`) à une phrase de plus dans le prompt : la règle est déterministe, la phrase ne l'est pas.

### Mode dégradé : ce qui se passe quand l'IA manque

Le dashboard ne dépend jamais de l'IA pour **signaler** : alertes, file « À faire » et pastilles de l'iPad viennent des règles. Seule la rédaction du rapport en dépend.

| Situation | Ce que fait le dashboard | Ce que tu vois |
|---|---|---|
| Ollama arrêté ou injoignable | rapport sans IA à 06:45, nouvel essai toutes les 10 min jusqu'à 09:00 | « alertes brutes, sans IA », incidents sans cause ni action |
| GPU occupé (transcodage Jellyfin, VRAM insuffisante) | idem ; l'IA n'est jamais lancée en concurrence d'un transcodage | idem, la raison est dans le détail |
| Ollama recréé sans GPU par l'auto-update | idem, plus le diagnostic « Ollama tourne sans le GPU » | Unraid → Docker → ollama → Extra Parameters `--runtime=nvidia` |
| Réponse du modèle inexploitable (JSON cassé, tronquée) | repli sur les alertes brutes | « réponse de l'IA inexploitable » dans le détail |
| Nuit sans aucun fait attention / critique | IA non appelée, par conception | « Nuit calme : aucun incident. » en vert |
| NAS injoignable | faits « NAS injoignable depuis… », dernier relevé SMART conservé avec sa date | état rouge ; pastille NAS rouge sur l'iPad |
| Dashboard arrêté à 06:45 | rapport généré à son retour (le watchdog le relance sous 2 min) | rapport daté de l'heure réelle |
| iPad sans réponse du dashboard depuis 3 min | affichage conservé | bandeau « affichage figé depuis HH:MM » |
| Loki arrêté | dossier d'escalade sans extraits de logs | « logs indisponibles » dans la section 5 |

Vérifier pourquoi l'IA n'a pas tourné ce matin : `grep ' nuit : ' ~/infra-dashboard/logs/infradash.log | tail -5`, puis l'état d'Ollama et du GPU :

```bash
curl -s -m 5 http://192.168.2.3:11434/api/ps; ssh root@192.168.2.3 nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader
```

### Dépannage rapide

| Symptôme | Cause probable | Quoi faire |
|---|---|---|
| Pas de rapport à 07:00 | serveur redémarré trop tard, ou branche non fusionnée | `grep ' nuit : '` dans le journal ; `curl …/api/night/run` pour le forcer |
| Rapport toujours « sans IA » | Ollama sans GPU, ou transcodage à l'heure du rapport | voir le tableau ci-dessus ; déplacer `INFRADASH_NIGHT_AT` |
| Rapport rouge pour une opération de routine | un fait n'est pas reconnu comme revenu à la normale | rejouer avec `tools/night-demo.py --no-llm` et lire les faits ; compléter `_STATE_RX` ou `NOTES` |
| Un conteneur retiré revient dans les alertes | nom non couvert | l'ajouter à `RETIRED_CONTAINERS` |
| iPad figé sur une vieille page | Safari a suspendu l'onglet | fermer et rouvrir l'icône ; vérifier Verrouillage automatique → Jamais |
| « Copier le dossier » échoue | IA occupée ou navigateur sans presse-papiers | lien « dossier d'escalade » (s'ouvre dans un onglet), puis copier à la main |

### Ce que l'opérateur ne fait pas

Il ne détecte rien (les règles s'en chargent), n'exécute rien (les commandes sont proposées à la copie), n'écrit sur aucune machine, n'envoie rien hors du réseau local (Ollama est sur le NAS) et ne remplace pas la file « À faire » : il raconte la nuit.

## Créneaux de maintenance — phase A : propositions (2026-11-23)

Première brique de l'agent de maintenance : InfraDash **propose** des fenêtres pour appliquer le plan de correction. Dans cette phase il
ne valide rien, ne planifie rien et n'exécute rien ; il n'y a ni bouton ni route d'écriture. Aucune IA n'intervient : un créneau est choisi
par des règles fixes, et chaque proposition cite les mesures qui la justifient.

### D'où viennent les créneaux (`infradash/maint.py`, boucle `maint`)

| Source | Ce qu'on en tire |
|---|---|
| VictoriaMetrics, 4 semaines | un **plan de charge** : pour chaque demi-heure de la semaine, combien de fois elle a été occupée |
| Tâches planifiées (crontab du NAS et du homelab, timers systemd) | les fenêtres interdites, avec 15 min de marge avant et après |
| Plan de correction (`vulns.py`) et `remedy.py` | ce qu'il y a à faire, sa durée estimée, et si InfraDash sait l'exécuter |

Une demi-heure est « occupée » dès qu'un signal dépasse son seuil (constantes `SIGNALS`) :

| Machine | Signal | Seuil | Ce qu'il révèle |
|---|---|---|---|
| NAS | trafic entre les appareils de la maison et le NAS | 0,8 Mo/s | un visionnage (au repos : ~0,25 Mo/s) |
| NAS | CPU du conteneur Jellyfin | 60 % | un transcodage ou un scan de bibliothèque |
| NAS | GPU | 30 % | Jellyfin, Immich ou Ollama |
| NAS | attente disque (iowait) | 10 % | mover, sauvegarde, contrôle de parité |
| NAS, homelab | CPU | 40 % / 20 % | charge générale |
| Homelab | requêtes DNS venant de la maison | 1 000 octets/s | des gens devant un écran : une coupure d'AdGuard se verrait |

Le débit total du NAS n'est volontairement pas un signal : il compte les échanges de fond avec Internet, jour et nuit. clawhost n'a pas
d'historique d'activité : ses créneaux sont marqués « confiance faible ».

### Règles de choix

- **Note** = 100 × (1 − occupation de la pire demi-heure couverte). L'occupation mélange 60 % « ce jour de la semaine » et 40 % « cette heure,
  tous jours confondus », parce que 4 semaines ne donnent que 4 mardis.
- **À partir de 80, un créneau est « calme »** : on ne départage plus sur la note mais sur la plage horaire, puis sur la date la plus proche.
  Sous 50, il n'est pas proposé.
- **Action qu'InfraDash sait exécuter** (toutes ses commandes passent la grammaire de `remedy.py`) : la nuit d'abord (00:00–06:00).
  **Action manuelle** (redémarrage de machine, `apt`, clawhost) : uniquement entre 08:00 et 23:00, puisque c'est toi qui tapes les commandes.
- Jamais avant 2 h, jamais sur une tâche planifiée ; le contrôle de parité bloque pendant sa durée médiane réelle ; le rapport du matin de
  06:45 est réservé.
- 3 propositions sur 3 jours différents. Deux actions de la même machine n'ont pas le même premier choix.
- Les mises à jour de priorité basse sont regroupées en **lots** par machine : applications, images maison à reconstruire, bases de données.
  Un lot ne dépasse jamais 5 commandes, pour rester sous la limite de 6 exécutions par heure de `remedy.py`.
- Une action sans commande (constat d'exposition, « attendre une image », « surveiller ») n'a pas de créneau : il n'y a rien à lancer.
- **Jamais de créneau à l'aveugle** : si les tâches planifiées d'une machine n'ont pas pu être lues, rien n'est proposé pour elle, et le
  calcul est refait 2 min plus tard.

### Où le voir

- **Machines & conteneurs → Planning & crons** : la liste des actions avec leur premier choix ; un clic déplie les 3 créneaux, leur
  justification, la coupure attendue et le contenu d'un lot. À côté, le plan de charge 7 jours × 24 heures (NAS ou homelab), avec les
  créneaux proposés entourés en bleu.
- **Aujourd'hui → Créneaux proposés** : les 4 actions les plus proches.
- `GET /api/maint` : le JSON complet (lecture seule).

```bash
curl -fsS http://127.0.0.1:7070/api/maint | python3 -m json.tool | head -60
```

Recalcul toutes les 30 min, et dès qu'un créneau est validé, annulé ou refusé. Tests sans réseau : `python3 -I tools/test-maint.py`.

### Limites connues

- Les durées sont des estimations prudentes (`KINDS`), pas des mesures.
- Avec 4 semaines de recul, chaque case de la semaine n'a que 4 observations.
- Le visionnage est déduit du trafic réseau, pas des sessions Jellyfin : un téléchargement depuis un PC de la maison compte aussi.
- Un lot peut contenir un projet retiré (NEXUS) : il est signalé, et devra être exclu avant toute exécution (phase B).

## Créneaux de maintenance — phase B : validation et exécution planifiée (2026-11-23)

InfraDash ne se contente plus de proposer : un créneau **validé** est exécuté à l'heure dite. C'est un changement de règle assumé
(jusqu'ici, rien ne s'exécutait sans un clic au moment même). Le principe qui le rend acceptable : **la décision reste humaine et
porte sur des commandes précises** ; l'ordonnanceur ne fait que tenir l'heure et vérifier que rien n'a changé entre-temps.

### Ce que tu peux faire (Machines & conteneurs → Planning & crons, en dépliant une action)

| Geste | Effet | Phrase secrète |
|---|---|---|
| **Valider** un des 3 créneaux proposés | exécution à cette heure | oui |
| **Planifier à cette heure** (date et heure libres, 14 jours max) | exécution à l'heure choisie ; tu es prévenu si elle croise une tâche planifiée | oui |
| **Maintenant** | exécution au prochain passage de la boucle (30 s) | oui |
| **Annuler ce créneau** | le créneau validé est retiré, l'action redevient une proposition | non |
| **Refuser 7 jours** | la proposition disparaît 7 jours (bouton « Reproposer » pour revenir dessus) | non |
| **Poser un rappel** (action manuelle) | à l'heure dite, une alerte « c'est l'heure » ; rien n'est exécuté | non |

Une action manuelle (redémarrage du homelab ou du NAS, `apt`, clawhost) ne s'exécute **jamais** : son créneau n'est qu'un rappel.

### Garde-fous (`infradash/agenda.py`, boucle `agenda` toutes les 30 s)

1. **Le navigateur n'envoie aucune commande** : l'identifiant d'une proposition, une heure, la phrase secrète. Le serveur relit les
   commandes dans son propre plan de correction et les passe par la grammaire de `remedy.py`, qui n'a pas été modifiée.
2. **Validation scellée** : à la validation, chaque commande et l'empreinte de ses étapes sont scellées (HMAC) avec une clé dérivée de
   la phrase secrète. Changer la phrase secrète invalide tous les créneaux déjà validés.
3. **Contrôles juste avant** : exécution toujours activée, sceau intact, plan inchangé, NAS joignable, sauvegarde Appdata de moins
   de 26 h, pas de contrôle de parité, pas de visionnage (trafic maison → NAS sous 0,8 Mo/s), GPU sous 30 %, aucune autre exécution.
4. **Jamais de passage en force** : activité en cours → nouvel essai toutes les 5 min pendant 45 min, puis créneau « reporté ».
   Sauvegarde absente ou parité en cours → « reporté » tout de suite. Plan changé → « périmé ». Dans les trois cas, rien n'a été lancé
   et l'action te revient. « Maintenant » et « heure choisie » ignorent seulement le contrôle d'activité, pas les autres.
5. **Exécution par le moteur existant** : `remedy.plan` (vérifications SSH) puis `remedy.execute_approved`, une commande à la fois,
   arrêt à la première erreur, 6 commandes par heure, journal `data/remedy-audit.jsonl`. `execute_approved` n'est reliée à aucune
   route HTTP.
6. **Vérification après** : deux relevés à 90 s d'écart. Les conteneurs concernés doivent tourner, sans être `unhealthy` ni redémarrer
   entre les deux. Machine illisible → « à confirmer », jamais « fait ». Le plan de correction est ensuite recalculé : l'action n'en
   disparaît que si la nouvelle version est réellement installée.
7. **Projets retirés** : les commandes touchant `appdata/nexus` ou `appdata/n8n` sont exclues à la validation.
8. **Instance de test** (`INFRADASH_STAGING=1`) : un créneau arrivé à l'heure passe à « simulé », rien n'est exécuté.
9. **Redémarrage du dashboard** : un créneau « en cours » à ce moment-là devient « à confirmer » ; un créneau dépassé de plus de
   45 min est « reporté », jamais rattrapé.

### Suivre une exécution en direct

Pendant une exécution, l'action se déplie toute seule dans Planning & crons et affiche, rafraîchi toutes les 2 secondes :
la phase en cours (« Commande 1/2 : exécution », « Vérification 1/2 »), les contrôles joués juste avant, l'état de chaque
commande du créneau avec sa durée, les étapes en cours sur la machine et les dernières lignes de leur sortie. Une fois le créneau
terminé, le déroulé horodaté reste visible 7 jours. La carte « Créneaux proposés » de l'accueil affiche la phase et un lien « suivre ».

### États d'un créneau

`planifié` → `en cours` → `fait` | `échec` | `à confirmer` ; ou `reporté`, `périmé`, `annulé`, `rappel envoyé`, `simulé`.
Chaque changement d'état écrit une ligne au journal (type `maint`). L'agenda est dans `data/agenda.json` (droits 600, non versionné).

### Ce que la phase B ne fait pas

- **Pas de retour arrière automatique** (ajouté en phase D, voir plus bas). En cas d'échec, l'agenda s'arrête,
  alerte, et rappelle les images d'avant, relevées juste avant l'exécution.
- **Pas de Telegram** : c'est la phase C.
- **Pas de nouvelles commandes** : ni `docker restart`, ni `apt`, ni redémarrage de machine (les deux premières arrivent en phase D).

### Vérifier après mise en service

```bash
curl -fsS http://127.0.0.1:7070/api/maint | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["agenda"]["caps"], [(e["status"], e["title"]) for e in d["agenda"]["entries"]])'
```

```bash
grep -E 'Maintenance|Créneau' ~/infra-dashboard/logs/infradash.log | tail -20
```

Tests sans réseau : `python3 -I tools/test-agenda.py` (79 tests ; le moteur d'exécution y est remplacé par un témoin).

### Sauvegarde Appdata : faux retard corrigé

Le collecteur ne lisait que les 50 premiers fichiers de `backups/appdata`, toujours ceux du dossier le plus ancien : la sauvegarde
paraissait vieille de 276 h alors qu'elle tourne chaque nuit. Il lit maintenant un dossier `ab_…` par nuit. Le seuil passe de 7 jours
à 26 h, puisque le contrôle « sauvegarde fraîche » de l'agenda s'appuie dessus.

## Créneaux de maintenance — phase C : pilotage par Telegram (2026-11-23)

Un bot Telegram **dédié** à InfraDash propose les créneaux avec des boutons et rend compte des exécutions. Il ne décide rien et
n'exécute rien : il transmet tes choix à l'agenda, qui rejoue tous ses contrôles.

### Mise en service (une fois)

1. Dans Telegram, discussion avec **@BotFather** : `/newbot`, un nom (ex. « InfraDash maison »), un identifiant se terminant par `bot`.
   BotFather donne un jeton.
2. Ouvre la discussion avec ce nouveau bot.
3. Sur le homelab :

```bash
python3 ~/infra-dashboard/tools/telegram-setup.py
```

Le script demande le jeton (saisie masquée), attend que tu envoies `/start` au bot, t'affiche le compte reconnu et te demande de
confirmer. Il écrit `~/.config/infradash/telegram.json` (droits 600). Aucun redémarrage : InfraDash le lit dans la minute.
Pour débrancher : `python3 ~/infra-dashboard/tools/telegram-setup.py --disable`.

### Ce que tu reçois

| Quand | Quoi |
|---|---|
| Chaque soir à 18:30 (`INFRADASH_TELEGRAM_AT`) | un message par action validable à distance : 3 créneaux en boutons, **Maintenant**, **Autres créneaux**, **Refuser 7 jours** |
| Dès qu'une action de priorité haute apparaît (entre 08:00 et 22:00) | la même proposition, sans attendre le soir |
| Avec les propositions | la liste des actions à valider **dans l'app** |
| À chaque changement d'état d'un créneau | lancé, fait, échec, à confirmer, reporté, périmé, ou « c'est l'heure » pour une action manuelle |

Une action déjà proposée n'est pas renvoyée avant 3 jours. Commandes : `/creneaux` (propositions tout de suite), `/agenda`, `/aide`.
Après une validation, le message est remplacé par la confirmation et un bouton **Annuler ce créneau**.

### Ce qui se valide par Telegram, et ce qui reste dans l'app

Un bouton n'est pas une phrase secrète : qui tient ton téléphone déverrouillé peut valider. D'où la règle (`remote_ok`, dans `maint.py`) :

| Action | Telegram | App (phrase secrète) |
|---|---|---|
| Priorité haute, exécutable par InfraDash (ex. Immich exposé sur Internet) | oui | oui |
| Simple téléchargement d'image, hors base de données (ex. Forgejo, Browserless) | oui | oui |
| Base de données (PostgreSQL, Redis…) | non | oui |
| Reconstruction d'image maison, priorité moyenne ou basse | non | oui |
| Action manuelle (redémarrage de machine, `apt`, clawhost) | non | rappel seulement |

Les reconstructions d'images maison sont exclues depuis l'essai du 23/11 : une dépendance non épinglée (`kombu`) a changé pendant
la reconstruction d'Aura Metrics et mis son worker en boucle de redémarrage.

### Sécurité et confidentialité

- **Une seule personne écoutée** : l'expéditeur et la discussion doivent être ceux enregistrés. Tout autre message est ignoré sans
  réponse (une ligne au journal, au plus une par heure).
- **Un bouton ne transporte ni commande ni heure** : seulement un jeton aléatoire créé par le serveur, valable 3 jours, qui désigne
  une proposition gardée côté serveur. Un texte libre n'est jamais interprété : il renvoie l'aide.
- **Aucun port ouvert** : le bot est interrogé en sortie vers `api.telegram.org`.
- **Les messages sont stockés chez Telegram** : ils ne contiennent ni adresse IP, ni commande, ni détail de faille. Les détails
  d'échec sont expurgés et tronqués à 400 caractères ; le détail complet reste dans l'app.
- **Le jeton** n'est ni dans le dépôt, ni dans `data/`, ni dans les journaux. S'il fuit : `/revoke` auprès de @BotFather, puis relancer
  le script de configuration.
- **Instance de test** : elle ne parle jamais à Telegram.

Dans l'app, les actions validables à distance portent l'étiquette « Telegram ». `GET /api/maint` indique si le bot est actif (`telegram`).
Tests sans réseau : `python3 -I tools/test-tgbot.py` (59 tests ; l'API de Telegram y est remplacée par un témoin).

## Créneaux de maintenance — phase D : redémarrage de conteneur, apt, retour arrière (2026-11-23)

Trois capacités ajoutées à l'exécution planifiée, chacune décidée explicitement (la règle « ne jamais assouplir la grammaire »
reste vraie pour tout le reste). Les redémarrages de machine restent manuels.

### Redémarrer un conteneur

- **Ce qui est proposé** : un conteneur en marche mais `unhealthy` depuis 10 minutes au moins reçoit une action
  « Redémarrer le conteneur X », avec ses créneaux, dans Planning & crons. La liste suit l'état réel toutes les 2 minutes :
  un conteneur redevenu sain disparaît des propositions. Jamais pour un projet retiré (NEXUS, n8n), jamais sur clawhost.
- **Ce qui est admis par `remedy.py`** : `docker restart <nom>` (`sudo docker restart <nom>` sur le homelab), un seul conteneur,
  aucune option, et seulement si la supervision connaît ce conteneur sur cette machine.
- **Telegram** : validable à distance, sauf si le conteneur est une base de données (là, phrase secrète dans l'app).
- **Limite** : redémarrer ne répare pas une erreur de configuration. La vérification après (2 relevés) dit s'il tourne ; s'il
  est toujours `unhealthy`, le créneau est en « échec ».

### Mises à jour apt du homelab

- **Ce qui est admis**, mot pour mot et sur le homelab seulement : `sudo apt-get update` et
  `sudo apt-get -y --with-new-pkgs upgrade`. Pas de `full-upgrade`, `install`, `remove`, `autoremove`, ni aucune option.
  L'action « Mettre à jour N paquet(s) Debian du homelab » du plan de correction utilise désormais cette forme et devient exécutable.
- **Ce qui est réellement lancé** est fixé dans le code : sans question posée (`DEBIAN_FRONTEND=noninteractive`), les fichiers de
  configuration que tu as modifiés sont conservés (`--force-confold`), `needrestart` ne relance rien de lui-même, et apt attend
  2 minutes si une autre installation tient le verrou, puis échoue proprement.
- **Aucun paquet n'est retiré.** Si une mise à jour exige d'en retirer un, le paquet reste en attente et la faille reste au plan :
  `sudo apt full-upgrade` est alors à lancer à la main.
- **Contrôles avant** : simulation `apt-get -s` (nombre de paquets), espace libre sur `/var`. Si Docker fait partie des paquets,
  un avertissement le dit : tous les conteneurs du homelab redémarrent (DNS AdGuard, supervision).
- **Vérification après** : tous les conteneurs du homelab qui tournaient avant doivent tourner après, à 2 relevés d'écart.
- **Jamais de redémarrage de la machine.** Si `/var/run/reboot-required` existe à la fin, le compte rendu le dit : à toi de jouer.
- **Telegram** : jamais. apt se valide dans l'app, avec la phrase secrète.
- **Pas de retour arrière** : un paquet Debian ne se « dé-met » pas à jour proprement. En cas d'échec, l'agenda s'arrête et alerte.

### Retour arrière automatique

Quand une commande de mise à jour échoue, ou qu'un de ses conteneurs est en panne à la vérification, l'agenda remet l'état d'avant :

1. le fichier modifié par `sed` est restauré depuis sa copie `.bak` (seulement si ce `sed` a réussi pendant CETTE exécution :
   un `.bak` plus ancien n'est jamais restauré) ;
2. l'étiquette de l'image est remise sur l'identifiant relevé juste avant (`docker image tag sha256:… nom:étiquette`) ;
3. `docker compose up -d` des mêmes services ;
4. deux relevés à 90 s : si l'ancienne version tourne, le détail dit « Retour arrière fait » ; sinon il dit qu'elle ne tourne pas.

Le créneau reste **« échec »** dans tous les cas (la mise à jour n'est pas passée) ; `result.undo` vaut `fait`, `échec`,
`à confirmer` ou `non`. Seule la commande fautive est défaite : les commandes précédentes du lot, qui ont réussi, restent en place.

Ces étapes ne passent pas par la grammaire : elles sont construites par `remedy.undo_steps` à partir de valeurs déjà validées
(fichiers et services de la commande d'origine, identifiant d'image `sha256:` et référence relevés par les contrôles préalables).
`remedy.undo_approved`, comme `execute_approved`, n'est reliée à aucune route HTTP. Chaque retour arrière est au journal d'audit.

**Pas de retour arrière automatique**, et la raison est écrite dans le compte rendu, quand :

- le projet contient une base de données ET la commande installe une nouvelle version (téléchargement, ou étiquette changée par
  `sed`) : une migration de schéma ne se défait pas en remettant l'ancienne image. Exception décidée le 2026-11-23 : une image
  maison simplement reconstruite (`docker compose build --pull`, même code sur une base à jour) a un retour arrière, tant que
  la commande ne recrée pas le conteneur de la base lui-même ;
- la commande sauvegarde des données avant de les modifier (`tar`) : la restauration se fait à la main, depuis l'archive ;
- l'image d'avant n'a pas pu être relevée (conteneur arrêté, image épinglée par empreinte) ;
- c'est un redémarrage ou apt.

**Portée réelle au 2026-11-23** : sur les 22 commandes du plan de correction du NAS, 10 ont un retour arrière automatique
(8 reconstructions d'images maison, 2 commandes de `jprod-hq`) ; 10 installent une nouvelle version dans un projet avec base de
données (Immich…), 2 n'ont pas d'image relevée. Une application qui garde ses données
dans des fichiers (SQLite) peut aussi refuser de redémarrer sur l'ancienne version après une migration : dans ce cas le retour
arrière est joué, la vérification échoue, et le compte rendu le dit.

### Vérifier après mise en service

```bash
python3 -I tools/test-remedy.py
```

```bash
curl -fsS http://127.0.0.1:7070/api/maint | python3 -c 'import json,sys; print([(i["title"], i["auto"], i["remote_ok"]) for i in json.load(sys.stdin)["items"] if i["kind"] in ("restart", "apt-homelab")])'
```

Retour arrière de la phase D : `cd ~/infra-dashboard && git revert -m 1 HEAD`, puis relancer le serveur. Un créneau apt ou
redémarrage déjà validé deviendrait « périmé » à son heure (commande refusée par la grammaire), sans rien exécuter.

## Pilote — actions autonomes sous mandat, projet 1 (2026-12-03)

Jusqu'ici, rien ne s'exécutait sans une validation humaine portant sur un créneau précis. Le pilote ajoute une seule exception,
décidée par l'utilisateur le 2026-12-03 : **redémarrer seul un conteneur `unhealthy`, hors base de données, dans le cadre d'un
mandat que tu as signé avec la phrase secrète**. Le pilote ne sait rien faire d'autre, et il n'exécute rien lui-même : il dépose
un créneau dans l'agenda, qui l'exécute par `remedy.py`, grammaire inchangée, comme pour un créneau validé à la main.

**Rien ne change tant qu'aucun mandat n'est signé** : la classe démarre en `ombre`. Le pilote décide alors à blanc et l'écrit
au journal (« aurait lancé »), sans toucher à aucune machine.

### Principe

- **Il n'agit que sur un élément déjà proposé par `maint.py`** (la file « Redémarrer le conteneur X » de la phase D) : il ne crée
  aucune commande, ne lit aucun texte du navigateur et n'appelle jamais `remedy` pour exécuter.
- **Il ne passe que par `agenda.approve(via="pilote")`**, qui revérifie de son côté la classe, l'arrêt d'urgence et le mandat.
  `via` n'est passé par aucune route HTTP. Le créneau déposé porte l'origine « pilote » et le mandat, scellés avec lui.
- **Le mandat ne se signe que dans l'app**, avec la phrase secrète (mêmes verrous que `remedy.py` : essais limités). Jamais par Telegram.
- **Une classe d'action** = un genre d'action, des machines, un genre de commande. Trois existent (`pilot.CLASSES`) ; celle-ci, la première :

| Classe | Action | Machines | Exclus |
|---|---|---|---|
| `redemarrage` | `docker restart` d'un conteneur `unhealthy` | NAS, homelab | bases de données (titre, image ou commande : l'élément doit être marqué `remote_ok` par `maint.py`, même test), projets retirés, clawhost |

Ajouter une classe à `pilot.CLASSES` demande l'accord explicite de l'utilisateur (règle de `CLAUDE.md`).

La seconde classe, `maj_images` (mises à jour d'images du NAS), est décrite dans la section « Pilote — projet 2 » plus bas, la troisième,
`maj_maison` (reconstruction d'images maison du NAS), dans « Pilote — projet 3a » ; le socle (mandat, modes, disjoncteur, arrêt d'urgence) est celui de cette section.

### Modes

| Mode | Ce que fait le pilote | Dépôt d'un créneau |
|---|---|---|
| `ombre` | décide et journalise (« aurait lancé »), rien d'autre | jamais |
| `préavis` | annonce par Telegram (« lancera cette action à HH:MM, sauf opposition ») avec un bouton « S'opposer » | 15 min après l'envoi réel de l'annonce |
| `autonome` | dépose directement | au passage de la boucle (60 s) ; le créneau part au passage suivant de l'agenda (30 s) |

Le mode **appliqué** (`effective`) peut être plus prudent que le mode signé, jamais moins : il retombe en `ombre` si le mandat est
invalide ou expiré, sur une instance de test (`INFRADASH_STAGING=1`), et en `ombre` pour un mandat en préavis si le bot Telegram n'est pas configuré (un mandat autonome reste autonome)
(sans bot, personne ne peut s'opposer). L'app affiche alors « effectif : ombre ».

### Conditions pour signer un mandat

Vérifiées côté serveur (`pilot.can_sign`), jamais par le navigateur. L'app grise le bouton et liste ce qui manque.

| Passage | Conditions |
|---|---|
| ombre → préavis (première signature) | 14 jours d'ombre ; 2 exécutions manuelles réussies du même genre de commande (`docker restart`) sur 90 jours, d'après `data/remedy-audit.jsonl` ; aucun « pas d'accord » de moins de 14 jours |
| ombre → autonome | **refusé**, jamais directement : il faut d'abord un mandat en préavis |
| préavis → autonome | 7 jours de préavis sans disjonction |
| renouveler (préavis ou autonome) | aucune disjonction depuis 30 jours |
| après une disjonction | pas avant 24 h, et uniquement en préavis (jamais directement en autonome) |
| autonome → préavis | non prévu : révoquer le mandat, puis signer de nouveau |

Un mandat dure 90 jours, puis la classe retombe en `ombre`. Il est scellé (HMAC) avec une clé dérivée de la phrase secrète
hachée, avec un préfixe distinct de celui de l'agenda : **changer la phrase secrète invalide tous les mandats**. Ne comptent comme
« réussites manuelles » que les exécutions réussies dont toutes les étapes sont des `docker restart` et dont l'origine n'est pas
le pilote ; une ligne illisible du journal est ignorée. « Pas d'accord » : bouton sur une décision d'ombre « aurait lancé » que
tu juges mauvaise ; il bloque la première signature 14 jours (« Retirer » l'annule). Révoquer un mandat (retour en ombre) ne
demande pas la phrase secrète : ça ne peut rien casser, et l'ancienneté d'ombre est conservée.

### Garde-fous

Pour chaque conteneur en panne, la boucle (60 s) applique ces refus dans cet ordre ; le premier qui échoue donne le verdict
(`écarter` : à traiter à la main ; `attendre` : on reverra au passage suivant). La décision est une fonction pure, testée sur des
exemples écrits à la main.

1. **Arrêt d'urgence actif** : écarté (voir plus bas).
2. **Disjoncteur déclenché** : écarté (voir plus bas).
3. **Action non automatique**, **hors de la classe** (base de données reconnue au titre, à l'image ou à la commande : élément non
   `remote_ok`) ou **conteneur retiré** : écarté. L'élément publié par `maint.py` ne porte pas l'image : c'est `remote_ok`, calculé
   avec elle, qui écarte une base sous un nom neutre (par exemple un conteneur `nextcloud-cache` d'image `redis:7`).
4. **Un créneau est déjà planifié ou en cours** pour cet élément : écarté.
5. **Opposition ou report en cours** : attendre. Une opposition tient 24 h.
6. **3 essais en 24 h sans lancement** : écarté, avec une alerte unique ; nouvel essai sur le même conteneur au plus toutes les heures.
7. **Relevé de la machine de plus de 90 s** (ou machine injoignable) : attendre, état « à confirmer ».
8. **Conteneur pas relevé « unhealthy » à l'instant** : le plan de maintenance est recalculé toutes les 30 min (plus tôt après un
   changement de l'agenda), il peut encore lister
   un conteneur redevenu sain. Le pilote relit donc le relevé des conteneurs de la machine et exige, par le nom exact, un
   conteneur en marche et `unhealthy` ; redevenu sain, absent, arrêté, relevé illisible ou machine non relue depuis 90 s : attendre,
   jamais lancer. L'état de santé a sa propre date, posée par le relevé lent du NAS (toutes les 60 s environ) : s'il a plus de
   150 s, pas de date ou une date illisible (relevé lent en panne alors que le relevé rapide passe), le pilote attend aussi.
   **Limite restante** : un conteneur redevenu sain peut encore être redémarré s'il guérit dans la fenêtre entre le dernier relevé
   lent et le passage de l'agenda (jusqu'à 3 min environ au pire, 1 min 30 en régime normal). Sur le homelab, le relevé n'a ni
   champ de santé ni date : le pilote n'y lance jamais rien.
9. **Panne de masse** : si 5 conteneurs distincts ou plus de la machine ont un événement dans les 30 dernières minutes (des événements
   espacés d'au plus 5 min forment un seul épisode : reboot, mise à jour collective), attendre. Le pilote ne redémarre pas
   isolément quelque chose qui tombe avec tout le reste. Un événement dont le nom est illisible compte pour un conteneur à lui seul.
10. **Tâche planifiée en cours** sur la machine, marges comprises (sauvegarde, parité, mise à jour automatique) : attendre.
11. **Déjà redémarré il y a moins de 24 h** et de nouveau en panne : écarté, une alerte, et le pilote n'y touche plus.
12. **Budget : 2 redémarrages par 24 h et par machine** : écarté. Le budget compte aussi les créneaux du pilote encore actifs et les
    dépôts du même passage : trois pannes simultanées ne font pas trois dépôts.
13. **Sur le NAS seulement** : parité absente (ni contrôle en cours, ni en pause, ni illisible) et sauvegarde Appdata de moins de
    26 h, sinon attendre.
14. **Dans le doute, rien** : contexte absent ou mal formé, machine inconnue, entrée illisible dans la mémoire des redémarrages
    (comptée comme récente) : jamais « lancer ». L'état de `data/pilot.json` absent, vide ou corrompu donne `ombre` partout.

À l'heure dite, l'agenda refait **ses propres contrôles** (les mêmes que pour un créneau validé à la main : sauvegarde, parité,
GPU, visionnage, une seule exécution à la fois) et relit le mandat et l'arrêt d'urgence juste avant de lancer. Mandat révoqué,
expiré ou remplacé : créneau « périmé » ; arrêt d'urgence posé entre-temps : créneau « annulé » (« périmé » seulement si l'arrêt
n'a pas pu être relu). Dans les deux cas, rien n'est lancé. Le pilote relit l'heure au moment du dépôt (une enquête Loki lente ne
fait pas refuser le créneau), et l'agenda refuse lui-même tout dépôt du pilote sur une instance de test. Le pilote n'est jamais « forcé » : le contrôle
d'activité (visionnage, GPU) ne se contourne pas.

### Disjoncteur

Un créneau du pilote qui se termine mal fait **disjoncter la classe** : retour en `ombre`, mandat effacé, créneaux du pilote encore
planifiés annulés, alerte critique et message Telegram (sans adresse IP ni commande). Le réarmement se fait dans l'app, avec la
phrase secrète, **pas avant 24 h**, uniquement en préavis. Déclenchent la disjonction :

- un créneau « échec » **après lancement** (au moins une commande acceptée par le moteur) ;
- un créneau **« à confirmer »**, quel que soit son détail : une commande a pu partir, l'état réel est inconnu. Le message ne dit
  pas que le redémarrage a échoué, il demande de vérifier dans l'app (le code est plus strict que la conception initiale sur ce point) ;
- un créneau du pilote lancé **il y a moins de 24 h** sous un mandat qu'on ne sait pas rattacher au mandat courant (mandat absent,
  re-signé pendant l'exécution), dès que la classe n'est plus en `ombre` ;
- une panne de masse n'est pas une disjonction : elle suspend seulement les décisions (garde-fou 9).

Un créneau « reporté », « périmé » ou en échec **sans lancement** ne fait pas disjoncter : il compte comme un essai (garde-fou 6).
Un redémarrage lancé puis « fait » est mémorisé 24 h pour la règle anti-acharnement et le budget.

### Arrêt d'urgence

Trois façons, sans phrase secrète (arrêter ne peut rien casser) ; **lever l'arrêt exige la phrase secrète et ne se fait que dans l'app** :

| Façon | Geste |
|---|---|
| Bouton | Machines & conteneurs → Planning & crons → carte « Pilote » → « Arrêter le pilote » |
| Telegram | `/stop` |
| Fichier, en ligne de commande | `touch ~/.config/infradash/pilot.stop` (pris en compte au passage suivant de la boucle, 60 s au plus) |

L'arrêt par le bouton ou `/stop` suspend le pilote **en mémoire, tout de suite**, crée le fichier `~/.config/infradash/pilot.stop`
(chemin modifiable par `INFRADASH_PILOT_STOP_FILE`, droits 600), retire les préavis en cours et annule les créneaux du pilote encore
« planifié ». L'arrêt posé par `touch` a les mêmes effets au passage suivant de la boucle. Tant que l'arrêt tient, le pilote ne
décide ni ne dépose plus, et l'agenda refuse tout créneau du pilote (même déjà déposé : « annulé »). Un fichier d'arrêt qui ne
peut pas être lu (dossier illisible) vaut arrêt : seule son absence vaut « pas d'arrêt ».

Si le fichier ne peut pas être créé (disque plein, `~/.config` en lecture seule), le pilote est **quand même arrêté pour cette
exécution du serveur** et les créneaux sont annulés, mais l'arrêt n'est pas enregistré : **un redémarrage du serveur le lèverait**.
La réponse le dit (app et Telegram, texte fixe, sans chemin ni détail d'erreur) et demande de retirer aussi le mandat par
« Repasser en ombre », qui, lui, est écrit dans `data/pilot.json`.

Pour lever : bouton « Relancer » de la carte (avec la phrase secrète), qui supprime le fichier et l'arrêt en mémoire. Si l'app est
inaccessible : supprimer le fichier à la main (`rm ~/.config/infradash/pilot.stop`) ; un arrêt posé par le bouton ou `/stop` tient
alors en mémoire jusqu'au « Relancer » ou au prochain redémarrage du serveur. Un arrêt déjà posé n'empêche pas de signer un mandat,
mais le pilote reste suspendu.

### Telegram

- **Préavis** : « le pilote lancera cette action à HH:MM, sauf opposition », bouton « S'opposer ». Une opposition après le dépôt
  est trop tard (le créneau est alors annulable dans l'app). Un préavis dont l'échéance est dépassée de plus de 45 min (dashboard
  arrêté) est abandonné et la décision repart de zéro. Un préavis dont l'élément a disparu (conteneur redevenu sain) est retiré ;
  si l'élément revient, c'est un nouveau préavis, et le bouton de l'ancien message répond « introuvable ».
- **Alertes** : abandon après 3 essais, disjonction, mandat devenu invalide, conteneur de nouveau en panne après une action du
  pilote. Chacune est décidée une seule fois, même après un redémarrage du dashboard. Elle attend dans une file gardée dans
  `data/pilot.json` et n'en sort qu'une fois acceptée par Telegram : une erreur d'envoi ou un redémarrage ne la perd pas, elle
  repart au passage suivant (20 s). File bornée aux 20 plus récentes, une alerte jamais acceptée est oubliée après 7 jours
  (l'événement reste dans l'app). Si `pilot.json` ne peut pas être écrit juste après un envoi, l'alerte peut repartir une fois
  après un redémarrage.
- **Commandes** : `/stop` (arrêt d'urgence), `/pilote` (état des classes). Aucune commande ne signe un mandat ni ne lève l'arrêt.
- Aucun message ne contient d'adresse IP, de commande ni de ligne de log.

### Enquête automatique (`pilot_enquete.py`)

Chaque nouvelle décision (un changement de verdict ou de raison, pas une ligne par minute) reçoit un relevé du conteneur (état,
santé, nombre de redémarrages, image), les 8 premiers messages d'erreur distincts relevés par Loki sur 24 h (requête fixe
`erreurs` du catalogue des logs : messages regroupés avec leur fréquence, pas les dernières lignes brutes), expurgés, et le contexte
de la décision. Quand Loki ne trouve rien, la ligne qu'il rend pour le dire est gardée telle quelle. En plus,
**chaque boucle de redémarrages du NAS** reçoit une enquête seule (au plus une par conteneur et par 6 h, 30 gardées) : le pilote
ne la traite jamais, il n'y a ni décision, ni dépôt, ni message. Lecture seule : aucune commande n'est lancée sur une machine.
Les lignes de log ne vont jamais dans Telegram.

### Où le voir

- **Machines & conteneurs → Planning & crons → carte « Pilote »** : mode signé et mode effectif par classe, expiration du mandat,
  redémarrages sur 24 h par machine, réussites manuelles, boutons de signature (grisés avec la liste de ce qui manque), « Repasser
  en ombre », **actions du pilote** (ses créneaux relus dans l'agenda, avec leur état réel : planifié, en cours, fait, échec après
  lancement, à confirmer, ou « non lancé » quand il a été annulé, reporté, périmé ou a échoué avant lancement), dernières décisions
  (dépliables : relevé, contexte, lignes de log), enquêtes de boucle, « Arrêter le pilote ». Une décision du journal porte
  « décidé » (ou « aurait lancé » en ombre), jamais « lancé » : ce qui a été exécuté se lit dans les actions. Si une lecture de
  l'état échoue, la carte le dit au-dessus de la dernière lecture réussie ; une phrase secrète en cours de saisie n'empêche plus le
  rafraîchissement.
- **Accueil** : une ligne du pilote quand il est arrêté, ou quand au moins un de ses créneaux a réellement été lancé
  (`result.launched`) ou est « à confirmer » dans les dernières 24 h ; rien pour les seules décisions ni pour l'ombre.
- **Rapport du matin** : les décisions de lancer (« a décidé de lancer », « après préavis » en préavis), les « aurait lancé »
  d'ombre, l'état réel de chaque créneau du pilote (fait, échec après lancement, à confirmer, non lancée) et les enquêtes de la nuit.
- **Journal d'audit** (`data/remedy-audit.jsonl`) : l'origine d'une exécution du pilote est « pilote, mandat <identifiant> ».

Fichiers, jamais versionnés : `data/pilot.json` (état par classe, mandats scellés, mémoire de la boucle ; droits 600, écriture
atomique) et `data/pilot.jsonl` (journal des décisions ; droits 600, tronqué à 2 000 lignes au-delà de 2 Mo).

### Routes

| Route | Effet | Phrase secrète |
|---|---|---|
| `GET /api/pilot` | état public : classes, conditions de signature, décisions, créneaux du pilote (`runs`, `null` si l'agenda est illisible), enquêtes, préavis | non |
| `POST /api/pilot/mandate` | signe un mandat (classe, mode) | oui |
| `POST /api/pilot/revoke` | retour en ombre | non |
| `POST /api/pilot/stop` | arrêt d'urgence | non |
| `POST /api/pilot/resume` | lève l'arrêt d'urgence | oui |
| `POST /api/pilot/disagree` | « pas d'accord » sur une décision d'ombre (ou retrait) | non |

Les routes d'écriture exigent l'en-tête `X-InfraDash: 1`. Le navigateur n'envoie que la classe, le mode, l'identifiant d'une décision
et la phrase secrète : jamais une commande, un conteneur ou une heure.

### Mise en service progressive

1. **Mise à jour** : `git pull`, puis relancer le serveur (voir plus bas). La classe est en `ombre` ; aucun mandat n'existe.
2. **Ombre, au moins 14 jours** : lire la carte « Pilote » et le rapport du matin. Chaque « aurait lancé » est une décision que le
   pilote aurait prise. Si l'une te paraît mauvaise, « Pas d'accord » (et la raison dit pourquoi il l'a prise). En parallèle, faire
   à la main au moins 2 redémarrages de conteneur par Planning & crons (ils comptent comme réussites manuelles).
3. **Configurer Telegram** si ce n'est pas fait (voir phase C) : sans bot, un mandat en préavis reste en ombre.
4. **Signer en préavis** (phrase secrète, dans l'app). Chaque action est annoncée 15 min avant ; tu peux t'opposer. Rester ainsi
   au moins 7 jours.
5. **Passer en autonome** seulement après 7 jours de préavis sans disjonction et si les annonces étaient justes. Le mandat est valable
   90 jours, puis tout retombe en ombre jusqu'au renouvellement.
6. À tout moment : `/stop`, ou `touch ~/.config/infradash/pilot.stop`.

### Ce que le projet 1 ne fait pas

- **Pas de mover** (Unraid), pas de mises à jour (`apt`, images), pas de redémarrage de machine : seul `docker restart` est concerné.
- **Aucune base de données** : un conteneur dont le titre, l'image ou la commande évoque une base (même test que `remote_ok` de
  `maint.py`) n'est jamais traité par le pilote (reste une action à valider à la main). La liste des noms reconnus est celle de
  `maint._DB_RX`, volontairement large : postgres, pgvector/pgvecto-rs, mysql, mariadb, percona, mongo, redis, valkey, keydb,
  dragonfly, mssql/sqlserver, timescale, influx, couchdb, cockroach, clickhouse, cassandra, scylla, neo4j, arango, elasticsearch,
  opensearch, meilisearch, qdrant, etcd, victoria(metrics), prometheus, et tout nom portant le mot isolé `db` ou `database`
  (`immich-db`, `nextcloud_db`). Un faux positif ne coûte qu'une validation à la main. Une base sous un nom qui n'évoque rien de
  tout cela reste invisible : relire la liste des conteneurs du NAS avant de signer un mandat autonome. Ce même motif sert au
  plan de maintenance : les projets ainsi reconnus ne sont plus validables à distance et passent dans le lot « bases ».
- **Pas de conteneur arrêté** : seulement un conteneur en marche mais `unhealthy`. Un conteneur arrêté, `exited` ou supprimé n'est pas relancé.
- **Pas de clawhost**, pas de projet retiré (NEXUS, n8n).
- **Pas de boucle de redémarrages** : un conteneur qui redémarre en boucle est enquêté, jamais redémarré de plus.
- **Pas de nouvelle commande** : la grammaire de `remedy.py` et la liste des chemins autorisés sont inchangées. `remedy.py` n'a reçu
  que l'enregistrement de l'origine dans le journal d'audit.
- **Pas de retour arrière automatique** supplémentaire : un redémarrage ne se défait pas ; en cas d'échec, c'est le disjoncteur.
- **Pas de signature ni de levée d'arrêt par Telegram**, et aucune route HTTP n'exécute quoi que ce soit.

### Vérifier après mise en service

Sur le homelab (validation fonctionnelle faite par toi, après le `git pull` de la branche) :

```bash
cd ~/infra-dashboard && git pull origin <branche>
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -m json.tool
```

Attendu après la première mise en service : `"stopped": false`, `"staging": false`, la classe `redemarrage` en `"mode": "ombre"` avec
`"effective": "ombre"`, `"mandate_expires": null`, et dans `can` la liste des conditions manquantes pour `préavis` et `autonome`.

```bash
grep -i 'pilote' ~/infra-dashboard/logs/infradash.log | tail -20
```

Test de l'arrêt d'urgence, sans risque en ombre : `touch ~/.config/infradash/pilot.stop`, vérifier `"stopped": true` dans `/api/pilot`,
puis lever l'arrêt depuis l'app (phrase secrète) ou `rm ~/.config/infradash/pilot.stop` (un arrêt posé par le bouton ou `/stop`
tient en mémoire jusqu'au « Relancer » ou au redémarrage du serveur).

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p["stopped"], p["runs"])'
```

Attendu : `runs` est une liste (vide tant que le pilote n'a rien déposé), jamais `null` quand l'agenda se lit.

Tests sans réseau : `python3 -I tools/test-pilot.py` (aucune machine contactée ; l'agenda, Loki et Telegram y sont remplacés par des témoins).

### Corrections après la relecture finale (2026-12-03)

- Une base de données reconnue à sa seule image (nom de conteneur neutre) n'entre plus dans la classe : `remote_ok` est exigé.
- Le pilote relit la panne dans le relevé des conteneurs avant de décider (garde-fou 8, avec sa limite connue).
- L'arrêt d'urgence ne s'ouvre plus tout seul si le fichier ne peut pas être écrit (arrêt en mémoire, réponse honnête).
- « Décidé » et « lancé » ne se confondent plus : carte, accueil et rapport du matin lisent l'état réel dans l'agenda.
- Les alertes Telegram du pilote ne se perdent plus sur une erreur d'envoi.
- Les tests n'écrivent plus rien dans `data/`.

### Retour arrière

Si le pilote ne convient pas : le **plus rapide** est de le suspendre (`touch ~/.config/infradash/pilot.stop`) ou de repasser la classe
en ombre (« Repasser en ombre », sans phrase secrète). Pour retirer le code : `cd ~/infra-dashboard && git revert -m 1 <commit de fusion de la branche pilote>` (repérer le commit avec
`git log --merges --oneline | head -3`), puis relancer le serveur. Un créneau déjà déposé par le pilote deviendrait « périmé » à son heure (le mandat n'est plus reconnu), sans
rien exécuter. `data/pilot.json` et `data/pilot.jsonl` peuvent être supprimés sans effet sur le reste.

## Pilote — projet 2 : mises à jour d'images hors base de données (2026-12-03)

Deuxième classe du pilote, `maj_images`, ajoutée sur demande de l'utilisateur le 2026-12-03 : **appliquer seul, la nuit, une mise à
jour d'image de conteneur du NAS qui corrige une faille, pour un projet sans base de données**, dans le cadre d'un mandat signé avec la
phrase secrète. Le socle est celui du projet 1 (mandat signé par classe, modes ombre / préavis / autonome, disjoncteur, arrêt
d'urgence, dépôt par `agenda.approve(via="pilote")` seulement) : les deux classes ont chacune leur mandat, leur mode, leur disjoncteur
et leurs compteurs, donc une mise à jour ratée ne coupe pas les redémarrages, et inversement. Le pilote ne crée aucune commande :
il choisit un élément déjà proposé par `maint.py` (une mise à jour seule ou un lot), l'agenda l'exécute par `remedy.py`, grammaire
inchangée, et le vérifie.

**Rien ne change tant qu'aucun mandat n'est signé** : la classe démarre en `ombre` (le pilote note ce qu'il aurait fait, sans toucher
au NAS). L'ancienneté d'ombre de `maj_images` démarre au **premier chargement du nouveau code** : la signature de `redemarrage`
n'avance pas cette horloge.

### Ce qui entre dans la classe

Un élément du plan de maintenance n'est pris que si **les neuf conditions** sont vraies ; dans le doute, il reste hors classe, donc à
valider à la main comme avant.

1. **Machine** : le NAS seulement.
2. **Genre** : une mise à jour seule (`nas-compose`) ou un lot « applications » (`lot:nas:app:…`). Jamais un lot `db` ni `build`.
3. **Exécutable et validable à distance** : `auto` vrai et `remote_ok` vrai (comme `redemarrage`).
4. **Aucune trace de base de données** : le motif de `maint._DB_RX` (liste donnée plus haut, projet 1) ne doit rien trouver dans
   l'identifiant, le titre, les titres des membres du lot, l'image, ni dans aucune commande de l'élément. Le pilote refait ce
   contrôle lui-même, car `remote_ok` ne suffit pas ici : une mise à jour de priorité haute est `remote_ok` même pour une base.
5. **Commandes de téléchargement seulement** : chaque commande, lue par la grammaire de `remedy.py` en lecture seule (rien n'est
   exécuté), ne doit donner que des étapes `cd`, `pull` ou `up`. Un `sed` (changement d'étiquette de version dans le fichier compose,
   souvent un saut de version majeure), un `build`, un `tar`, un `rm`, ou une commande que la grammaire refuse : hors classe.
6. **Services nommés** : chaque `pull` et `up` désigne ses services. Une commande qui recrée **tout** un projet compose
   (`docker compose up -d` sans nom de service) est hors classe : elle recréerait aussi la base du projet sans que rien ne le
   montre dans le titre.
7. **Projet sans base de données** — « projet » veut dire ici **le même projet compose** : une base qui tourne ailleurs n'est vue
   par aucun des deux contrôles (voir la limite connue). Contrôlé deux fois, le second contrôle étant plus étroit que le premier :
   - *à la décision*, sans contacter la machine : dans le dernier relevé des conteneurs du NAS, aucun conteneur du même projet
     compose n'a un nom, une image ou un service reconnu par `maint._DB_RX`. Un service introuvable ou ambigu dans le relevé : hors classe ;
   - *à l'exécution*, filet réel : pour un créneau de cette classe, l'agenda ne lance une commande que si la préparation de `remedy.py`
     (qui lit le fichier compose sur la machine) annonce un **retour arrière automatique possible**, commande par commande. Ce filet
     ne reconnaît une base qu'aux images du fichier compose du projet, et seulement pour `remedy._DB_IMG` (postgres, mysql, mariadb,
     mongo, timescale, pgvector, influx), une liste plus courte que `maint._DB_RX` (pas de redis, valkey, elasticsearch…) : il ne
     rattrape donc pas tout ce que le premier contrôle aurait laissé passer. Si la première commande n'en a pas, rien n'est lancé et le
     créneau finit « reporté ». Si seule une commande **suivante** d'un lot n'en a pas, les précédentes sont déjà lancées : la boucle
     s'arrête, le créneau finit avec « n/total lancée(s) » (parfois `fait`, pour ce qui a tourné) et le reste du lot reste à traiter (il
     réapparaît au plan). Pas de filet, pas de commande.
8. **Pas de projet retiré** (NEXUS, n8n : mêmes motifs que le reste du dashboard).
9. **Au plus 5 commandes** à lancer en tout (limite des lots, `pilot.MAJ_MAX_CMDS`).

**Exclus, et pourquoi.** Les applications livrées avec leur propre base (Immich, Nextcloud, Paperless et leurs semblables) ne sont
pas mises à jour par le pilote tant que leur projet contient un conteneur reconnu comme base (condition 7) ou que leur `up` recrée tout le
projet (condition 6, cas habituel) : le code n'a aucune liste d'applications, l'exclusion ne tient qu'à ces deux conditions. Elles restent
alors à valider à la main. Une application **sans** conteneur de base reconnu (base SQLite embarquée, voir la limite connue) n'est **pas**
écartée par cette règle. Les images maison reconstruites (`nas-custom`, `build`) ne sont pas de cette classe : elles ont la leur,
`maj_maison`, décrite dans la section « Pilote — projet 3a » plus bas. Les bases de données, `apt`, Unraid, le noyau, clawhost et le
homelab restent hors du pilote : il ne fait ici aucune autre mise à jour que celles-là.
Ce qu'il mémorise (choix de la soirée, préavis, opposition, retenue, nuits sans lancement) est rattaché à l'**ensemble trié des
identifiants d'actions** de l'élément, pas au numéro du lot : `lot:nas:app:1` change de contenu à chaque recalcul du plan.

### Une soirée type

Le pilote ne s'occupe des mises à jour que **de 20 h à 23 h** (heure locale du dashboard), pour **la nuit qui vient**.

1. **À partir de 20 h**, la boucle (60 s) examine les éléments de la classe dans l'ordre du plan (priorité haute d'abord). Le premier
   dont le verdict est « lancer » est **retenu pour la nuit** ; les autres attendent (« un dépôt ou un autre élément déjà retenu pour cette nuit »). Le choix est
   écrit sur disque : pas de changement d'avis à chaque passage. **Un seul dépôt par nuit** pour la classe.
2. Le créneau visé est le **premier créneau proposé** par le plan pour cet élément : il doit commencer dans la plage de nuit de
   `maint.py` (de 0 h à 6 h), après maintenant et avant 8 h le lendemain, et ne pas être de confiance « faible ». Un élément sans
   créneau utilisable attend.
3. Selon le mode : **ombre** : le journal note « aurait lancé » avec les faits (voir plus bas), rien d'autre. **Préavis** : message
   Telegram du soir, puis dépôt **3 h après l'envoi réel** s'il n'y a pas eu d'opposition. **Autonome** : dépôt dès la décision.
4. **Le dépôt porte l'heure annoncée**, pas « le premier créneau du moment » : le plan est recalculé toutes les 30 min (plus tôt après un changement de l'agenda) et peut changer
   entre 20 h et 23 h. Juste avant de déposer, le pilote relit l'élément ; si l'heure annoncée n'est plus proposée, il ne dépose rien et
   la décision repart de zéro. Il passe aussi à l'agenda les actions de l'élément décidé : l'agenda, qui relit l'élément sous le même
   identifiant, refuse le dépôt si cet élément n'a plus **exactement le même ensemble d'actions** (un lot `lot:nas:app:1` recomposé par un
   recalcul garde son numéro). Ce paramètre n'est passé par aucune route HTTP. L'agenda refuse lui-même un dépôt du pilote dont l'heure n'est pas un créneau proposé, et refuse tout
   dépôt de cette classe qui ne soit pas à une heure proposée (jamais « tout de suite »).
5. **Au moins 30 min avant le début du créneau** : sinon le dépôt est abandonné et la décision repart de zéro : un autre créneau encore assez lointain peut être retenu le soir même, sinon le lendemain soir. En préavis,
   aucun préavis n'est créé si l'heure annoncée est à moins de 3 h 30 ; un préavis pas encore parti qui ne peut plus aboutir est retiré.
6. L'intention (l'élément et ses actions) est **écrite dans `data/pilot.json` avant l'appel à l'agenda** : si le serveur s'arrête entre
   les deux, le lien avec le créneau n'est pas perdu. Si cette écriture échoue, rien n'est déposé.
7. **À l'heure du créneau retenu** (entre 0 h et 6 h), l'agenda refait ses propres contrôles (sauvegarde, parité, visionnage, GPU, une seule exécution à la fois, mandat,
   arrêt d'urgence, commandes inchangées), exécute chaque commande par `remedy.py`, s'arrête à la première qui échoue, relit les
   conteneurs en plusieurs passes et remet l'ancienne image si ça ne tourne pas correctement après coup.
8. Le pilote lit le résultat : `fait` (compté), échec ou « à confirmer » (disjoncteur et retenue), ou pas de lancement (nuit sans lancement).
   Le **rapport du matin** reprend le résultat réel lu dans l'agenda, jamais la seule décision.

Pendant la soirée, le créneau déposé est visible dans l'agenda : tu peux l'annuler dans l'app, et l'arrêt d'urgence l'annule.

### Conditions de décision

Pour chaque élément, `decide` applique ces refus dans l'ordre ; le premier qui échoue donne le verdict (`écarter` : à traiter à la main ;
`attendre` : on reverra). C'est une fonction pure, testée sur des exemples écrits à la main. Seuils lus dans `pilot.py` :

1. Arrêt d'urgence, disjoncteur **de la classe**, action non automatique, forme hors classe, projet retiré, créneau déjà planifié ou en
   cours pour cet élément : écarter. Opposition en cours, relevé de la machine de plus de **90 s** : attendre.
2. Projet avec base de données, ou projet introuvable dans le relevé : écarter.
3. Hors de 20 h – 23 h : attendre.
4. Élément **retenu** après un échec (voir « Suites d'un échec ») : écarter, « mise à jour déjà tentée et défaite : à traiter à la main ».
5. **3 nuits sans lancement** : écarter.
6. Pas de créneau utilisable cette nuit : attendre.
7. Un dépôt de la classe a déjà eu lieu cette nuit, ou un autre élément est retenu : attendre.
8. Une intervention (du pilote ou de toi) est déjà planifiée ou en cours sur le NAS cette nuit : attendre. On n'empile pas deux interventions la même nuit.
9. **Sauvegarde Appdata** absente ou de plus de **26 h** : attendre. La date est celle du dernier fichier de sauvegarde présent : elle prouve
   qu'une sauvegarde a été écrite, pas qu'elle est restaurable. L'agenda refait le contrôle à l'heure du créneau ; si la sauvegarde de la
   nuit n'a pas tourné, le créneau est reporté, et c'est le bon résultat.
10. Parité du NAS en cours, en pause ou illisible : attendre.
11. Panne de masse en cours sur le NAS (même règle que `redemarrage`) : attendre.
12. Un conteneur concerné par l'élément n'est pas relevé « en marche et pas `unhealthy` » : attendre. On ne met pas à jour quelque chose de
    déjà cassé, la vérification d'après ne voudrait plus rien dire. L'état de santé doit dater de moins de **150 s**. (Un service
    introuvable dans le relevé est déjà écarté au point 2.)
13. Sinon : lancer.

Comme au projet 1, la fonction ne lève jamais et un contexte absent ou mal formé donne « écarter », jamais « lancer ». Les contrôles de
l'agenda à l'heure du créneau restent ce qu'ils sont : le pilote ne les remplace pas, il évite seulement de déposer ce qui serait reporté.

### Les deux classes côte à côte

| | `redemarrage` | `maj_images` |
|---|---|---|
| Action | `docker restart` d'un conteneur `unhealthy` | `pull` / `up` de services nommés (lot de 5 commandes au plus) |
| Machines | NAS, homelab | NAS seulement |
| Quand le pilote décide | en continu (boucle de 60 s) | **le soir, de 20 h à 23 h**, pour la nuit qui vient |
| Préavis | 15 min | **3 h**, dépôt au plus tôt 3 h après l'envoi réel |
| Opposition | l'élément est ignoré **24 h** | l'élément est ignoré **7 jours** |
| Cadence | 2 lancements par 24 h et par machine | **1 dépôt par nuit** pour la classe |
| Retour arrière | aucun (disjoncteur) | **oui** (mécanisme de l'agenda), et pas de lancement sans lui |
| Après un échec | disjonction de la classe | disjonction de la classe **et retenue 30 jours** des actions |
| Mandat | 90 jours | 90 jours, **indépendant** |

Le budget des redémarrages ne compte pas les mises à jour, et inversement. Les « pas d'accord » posés sur une décision d'ombre bloquent la
première signature **de la classe de cette décision** seulement.

### Mandat et signature

Mêmes règles que `redemarrage`, comptées **par classe** : 14 jours d'ombre, **2 exécutions manuelles réussies** sur 90 jours (ici : des
mises à jour par téléchargement validées par toi, dans l'app ou par Telegram, dont toutes les étapes sont `cd`, `pull` ou `up`, d'après
`data/remedy-audit.jsonl`), aucun « pas d'accord » de moins de 14 jours de cette classe ; puis 7 jours de préavis sans disjonction avant
l'autonome ; mandat de 90 jours ; réarmement après disjonction pas avant 24 h et en préavis ; renouvellement refusé s'il y a eu une
disjonction depuis 30 jours. Un préavis sans bot Telegram actif retombe en ombre. Le mandat ne se signe que dans l'app, avec la phrase
secrète ; la carte rappelle à cet endroit la limite ci-dessous.

### Limite connue : le retour arrière remet l'image, pas les données

C'est le risque que tu acceptes en signant le mandat de cette classe.

Le retour arrière remet **l'image**, **pas les données**. Une application qui migre sa base interne au
démarrage (les SQLite de Sonarr, Radarr, Jellyfin…) ne revient pas forcément en arrière avec l'ancienne image, et le motif des bases
de données ne voit pas ces bases embarquées : le pilote peut donc mettre à jour une telle application, et un retour arrière « réussi »
peut laisser une application qui ne redémarre pas correctement avec ses données migrées. **Le seul recours est la sauvegarde Appdata de
la nuit**, exigée de moins de 26 h avant tout dépôt ; elle prouve qu'une sauvegarde a été écrite, pas qu'elle est restaurable ; **la
restauration reste manuelle**. La carte « Pilote » le rappelle sous la ligne de la classe.

**Base dans un autre projet.** « Projet sans base » veut dire : aucun conteneur **du même projet compose** n'est reconnu comme base. Une
application dont la base tourne dans un **autre** projet compose (base partagée) ou dans un modèle Unraid sans étiquette compose entre
donc dans la classe : elle est mise à jour seule, peut migrer le schéma de cette base au démarrage, et son retour arrière remet l'ancienne
image sur une base déjà migrée. Ne laisse pas une telle application au pilote : la carte le rappelle aussi.

### Suites d'une mise à jour

- **`fait`** : compté ; le compteur de nuits sans lancement de l'élément repart à zéro ; ce qui a été mis à jour disparaît du plan au
  prochain recalcul des failles. Si un lot s'est arrêté avant sa fin faute de retour arrière pour une commande suivante (voir la
  condition 7), le créneau peut finir `fait` avec « n/total lancée(s) » (carte : « fait · partiel n/total », en orange) : le reste du
  lot réapparaît au plan, sous une autre clé (autre ensemble d'actions). **Conséquence** : si ce reste n'a toujours pas de retour arrière
  possible, chaque nuit son créneau finit `reporté` sans rien lancer, **en occupant l'unique dépôt de la nuit** de la classe ; à la 3e nuit
  l'alerte d'abandon part et le pilote le laisse (à traiter à la main). Pendant ces trois nuits, aucune autre mise à jour n'est déposée.
- **Échec après lancement, ou « à confirmer »** (une commande a pu partir) : la classe `maj_images` **disjoncte** (retour en ombre, mandat
  effacé, créneaux déposés encore planifiés de la classe annulés, alerte critique et message Telegram), sans toucher à `redemarrage`.
  Les actions de l'élément sont **retenues 30 jours** : le pilote ne les reprend pas, même après réarmement du mandat, même si elles
  reviennent dans un autre lot (un lot qui contient une action retenue est hors jeu en entier). Les retenues survivent à un redémarrage
  du serveur, et sont oubliées après 30 jours.
- **Ce que dit le message** : « l'ancienne version a été remise et relue en marche » n'est écrit que si le retour arrière est **fait et
  relu** par l'agenda **et** qu'aucune commande précédente du lot n'était passée. Si le retour arrière est fait mais qu'une commande
  précédente du lot était déjà passée, le message dit « retour arrière fait pour la commande en échec seulement, le reste est à vérifier
  dans l'app » : les commandes déjà passées restent sur la nouvelle version, non relues. Dans tous les autres cas : « état à vérifier
  dans l'app ». Jamais « corrigé ». Les comptes rendus Telegram des créneaux de cette classe suivent la même règle : titre coupé comme
  celui du préavis, puis une **phrase fixe** selon l'état et le résultat (« mise à jour faite (n/total lancée(s)) », « partielle »,
  « retour arrière fait : images remises », « retour arrière partiel », « état à confirmer », « interrompue après lancement ») ; le détail
  écrit par l'agenda (étape en échec, sortie de commande, images à remettre) reste dans l'app. Un créneau du pilote dont la classe ne se
  lit pas reçoit le même traitement. Aucun message Telegram du pilote ou de ses créneaux `maj_images` (préavis, alertes, comptes rendus,
  `/agenda`, `/pilote`) ne cite d'image, de version, de faille, d'adresse ni de commande. Les propositions que tu valides toi-même
  (message du soir de l'agenda) et les comptes rendus de tes propres créneaux sont inchangés : ils gardent le titre complet.
- **Lot exécuté en partie** : l'étiquette « *fait*/*total* lancée(s) » (par exemple « 2/4 lancée(s) ») s'affiche dans les actions du pilote,
  quand au moins une commande est partie. Un créneau `reporté` ou `périmé` alors qu'une commande était déjà partie est affiché
  « interrompue après lancement, à confirmer » (carte et rapport du matin), jamais « non lancé ». Le « mise à jour défaite » de la carte suit la même règle que le message ; sinon c'est
  « retour arrière partiel » ou « échec après lancement · à confirmer ».
- **Retenue** : le bloc « **Retenues** » de la carte liste les actions retenues et leur échéance, avec un bouton « Lever ». La levée passe
  par `POST /api/pilot/release` (en-tête `X-InfraDash: 1`, corps `{"action": "<identifiant d'action>"}`), **sans phrase secrète** : elle
  ne lance rien, ne réarme pas une classe disjonctée (il faut encore un mandat valide, signé dans l'app) et rend simplement l'élément
  de nouveau candidat. Refusée tant que `pilot.json` n'est pas lisible ; si l'écriture échoue, la retenue reste.
- **Nuits sans lancement** : un créneau `reporté`, `périmé` ou en `échec` **sans qu'aucune commande n'ait été lancée** ajoute une nuit
  au compteur de l'élément ; un créneau `annulé` ne compte pas. Un `fait` remet le compteur à zéro ; sans `fait`, une nuit comptée est
  oubliée 30 jours après la dernière. À la **3e nuit**, une alerte unique (événement et Telegram, texte fixe) dit que la mise à jour
  n'a pas pu être lancée et que le pilote la laisse : à traiter à la main. Par ailleurs, 3 essais en 24 h sans lancement (dépôt refusé
  par l'agenda, créneau reporté ou périmé) font abandonner l'élément 24 h, avec une alerte unique.
- **Cohabitation** : tant qu'un créneau `maj_images` est en cours sur le NAS, puis pendant les 30 min qui suivent sa fin, `redemarrage` attend pour les
  conteneurs de cet élément (si ces conteneurs ne se retrouvent pas, pour tous ceux du NAS) : le retour arrière de l'agenda prime sur un
  redémarrage.

### Telegram : préavis du soir

Le préavis part **à partir de 20 h** et **jamais hors de la plage 20 h – 23 h** : un préavis dont l'envoi réel tombe après 23 h est
refusé (retiré, soirée libérée, rien n'est déposé cette nuit, un événement et un message le disent). Le texte, avec le bouton
« S'opposer » :

> Mise à jour prévue cette nuit à 03:10. Sans opposition avant 23:05, elle sera planifiée.

La première ligne est le titre de l'élément. Il passe par le nettoyage existant, puis **il est coupé avant toute version** (première
parenthèse, flèche, ou mot qui contient un chiffre, « : », « @ », « CVE- » ou « GHSA- », en majuscules ou non : « redis7 »,
« grafana-11.2.0 » ou « v4.0.1 » coupent le titre) ; le nombre d'un « Lot de N … » est retiré ; un titre trop court devient « Mise à jour
d'images ». Le **détail** (versions, failles, commandes) **reste dans l'app**. Aucune adresse, aucune commande,
aucun nom de faille. Une opposition après le dépôt est trop tard (le créneau est alors annulable dans l'app). Une opposition libère
tout de suite la soirée, même après 23 h (jamais une soirée dont le créneau est déjà déposé) : la carte et `/pilote` cessent d'afficher
« cette nuit ». L'arrêt d'urgence libère de même les soirées retenues mais pas encore déposées. `/pilote` liste les deux
classes et, pour `maj_images`, l'élément retenu pour la nuit.

**Préavis parti, puis abandonné.** Si un préavis a été envoyé mais qu'aucun créneau n'est déposé ensuite (marge de 30 min dépassée, heure
annoncée plus proposée, contenu du lot changé, verdict changé à l'échéance, refus de l'agenda, classe repassée en ombre), un message fixe,
une seule fois par préavis, le dit : « la mise à jour annoncée ce soir n'aura pas lieu cette nuit (…). Rien n'a été planifié. » Ni titre,
ni version, ni commande, ni adresse. Rien n'est envoyé pour une opposition ou un arrêt d'urgence (c'est toi qui l'as demandé), ni pour un
préavis jamais parti, ni en instance de test.

### Où le voir

- **Carte « Pilote »** (Machines & conteneurs → Planning & crons) : une ligne par classe (pour `maj_images`, « lancements sur 24 h » au
  lieu de « redémarrages »). Pour `maj_images` : « prochaine décision ce soir à 20 h » (pas affiché si la classe est disjonctée ou le
  pilote arrêté), ou l'élément retenu pour la nuit avec son heure et « pas encore déposé » / « créneau déposé à l'agenda » (en mode
  effectif ombre : « ombre : rien ne sera déposé ») ; le bloc « Retenues » ; le rappel de la limite connue, et de la base tenue dans un
  autre projet. Les décisions des deux classes sont dans la même liste, avec la classe.
- **Journal d'ombre** : chaque décision de `maj_images` porte les **faits** relevés pour la décision, affichés en étiquettes : créneau
  retenu, âge de la sauvegarde Appdata, état de la parité, conteneurs cibles relus (oui/non), machine occupée cette nuit, nuit déjà prise,
  projet avec base de données. C'est ce qui permet de juger pendant l'ombre si « aurait lancé » était justifié. Pas d'enquête Loki pour
  cette classe (il n'y a pas un conteneur unique à relever).
- **Rapport du matin** et accueil : phrases fixes (« une mise à jour d'images »), jamais d'image ni de version ; une ligne « mise à jour
  défaite, à voir » en cas de retour arrière. Le rapport couvre la nuit depuis 22 h, mais **les décisions de `maj_images` y sont reprises
  depuis 20 h la veille au soir** (elles se prennent de 20 h à 23 h) : pendant l'ombre, chaque « aurait lancé » du soir s'y lit le
  lendemain matin. Rien ne change pour `redemarrage` ni pour le reste du rapport.

### Protection du fichier d'état

`data/pilot.json` porte les mandats, les retenues, les compteurs et le choix de la soirée. S'il existe mais **ne peut pas être relu**
(droits, erreur d'entrée-sortie, JSON invalide, forme inattendue), le pilote se protège au lieu de repartir d'un état vide :

- une copie **`data/pilot.json.bad`** est gardée quand le fichier se lit mais ne s'analyse pas (JSON invalide, forme inattendue, texte non décodable), une seule fois : une copie existante n'est jamais écrasée. Pour une erreur de droits ou d'entrée-sortie, aucune copie n'est faite ;
- tout reste en ombre **en mémoire**, **le pilote n'écrit plus** `pilot.json` et **ne dépose plus rien** ; les mandats ne sont plus
  reconnus (un créneau déjà déposé devient « périmé » à son heure, rien n'est lancé) ;
- signer, révoquer, lever une retenue, poser un « pas d'accord » et **lever l'arrêt d'urgence** (« Relancer ») sont refusés avec un
  message qui le dit : un pilote arrêté le reste tant que le fichier n'est pas relu ; **l'arrêt d'urgence reste opérant** (bouton,
  `/stop`, fichier) ;
- un événement le signale une fois, et le fichier est relu **à chaque passage** de la boucle (60 s) : dès qu'il redevient lisible, le
  pilote reprend et un second événement le dit.

Pour s'en sortir : regarder pourquoi le fichier est illisible (droits, disque) et le réparer ; la copie `.bad` sert de point de
comparaison. Si tu le supprimes ou le renommes, le pilote repart d'un **état neuf, écrivable** : toutes les classes en ombre, horloges
d'ombre à zéro, **mandats et retenues perdus** (à re-signer et à reconstituer) ; supprime aussi l'ancienne copie `.bad` si tu veux qu'une
prochaine panne en laisse une nouvelle. Ne rien supprimer tant que la cause n'est pas comprise.

### Mise en service progressive

1. **Fusion** : `git pull`, relancer le serveur. La classe apparaît en **ombre** ; rien ne change sur le NAS.
2. **Ombre, au moins 14 jours** : chaque matin, lire le « aurait lancé » de la veille et ses faits. Si une décision te paraît mauvaise,
   « Pas d'accord ». En parallèle, faire toi-même **2 mises à jour par téléchargement** depuis l'app (Planning & crons) : elles comptent
   comme réussites manuelles.
3. **Signer le préavis** (phrase secrète, dans l'app), au moins 7 jours avec le message du soir. Sans bot Telegram, la classe reste en ombre.
4. **Signer l'autonome** seulement après 7 jours de préavis sans disjonction et si les annonces étaient justes.
5. À tout moment : `/stop`, ou `touch ~/.config/infradash/pilot.stop`.

### Ce que le projet 2 ne fait pas

- Pas d'application avec sa propre base (Immich, Nextcloud, Paperless…), pas d'`apt`, d'Unraid, de noyau, de clawhost ni de homelab.
  Pas d'image maison reconstruite dans cette classe : c'est la classe `maj_maison` du projet 3a (section suivante).
- Pas de restauration de données : le retour arrière ne remet que l'image (voir la limite connue).
- Pas de nouvelle commande : la grammaire de `remedy.py` et les chemins autorisés sont inchangés. Aucune route HTTP n'exécute quoi que
  ce soit ; `via` n'est passé par aucune route.
- Pas de « mise à jour de tout ce qui est plus récent » : seul ce que le plan de maintenance propose pour corriger une faille.
- Jamais « corrigé » : un état non relu reste « à confirmer ».

### Limite à vérifier une fois sur le homelab : service et dossier compose

Le rapprochement entre une commande (`cd <dossier> && docker compose pull <service>`) et son conteneur repose sur deux champs du relevé du
NAS, `service` et `workdir`, tirés des étiquettes compose (`com.docker.compose.service` et `…project.working_dir`). Ils sont
nouveaux et n'ont **pas pu être vérifiés sur le vrai NAS** depuis l'environnement de développement. Si une étiquette manque, le conteneur
est introuvable pour la classe, qui attend ou écarte : le défaut est sûr, mais le pilote ne ferait alors jamais rien. À vérifier une fois :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; [print(c["name"], "|", c.get("project"), "|", c.get("service"), "|", c.get("workdir")) for c in json.load(sys.stdin)["live"]["nas_containers"]]'
```

Attendu : chaque conteneur d'un projet compose a un `service` non vide et un `workdir` qui est le dossier du fichier compose.

### Vérifier après mise en service

Sur le homelab (validation faite par toi, après le `git pull` de la branche) :

```bash
cd ~/infra-dashboard && git pull origin <branche>
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Les deux classes, leur mode et leur mandat (`maj_images` attendue en `"mode": "ombre"`, `"effective": "ombre"`, `"mandate_expires": null`) :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p["stopped"], p["staging"]); [print(c["id"], c["mode"], c["effective"], c["mandate_expires"], c["tripped_at"], c["can"]) for c in p["classes"]]'
```

L'élément retenu pour la soirée en cours (`null` tant que rien n'est retenu, par exemple avant 20 h) :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; p=json.load(sys.stdin); print([c.get("tonight") for c in p["classes"] if c["id"] == "maj_images"])'
```

Les retenues en cours (liste vide tant qu'aucune mise à jour du pilote n'a échoué) :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; print(json.load(sys.stdin)["holds"])'
```

Les décisions de `maj_images` parmi les 40 dernières décisions du journal (toutes classes confondues, donc parfois moins de cinq), avec leurs faits :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; d=[x for x in json.load(sys.stdin)["decisions"] if x.get("classe") == "maj_images"]; [print(x["verdict"], "|", x["raison"], "|", x.get("faits")) for x in d[:5]]'
```

Lever une retenue (après avoir lu `holds` ; ne lance rien, la classe reste disjonctée jusqu'au réarmement dans l'app) :

```bash
curl -fsS -X POST -H 'X-InfraDash: 1' -H 'Content-Type: application/json' -d '{"action": "<identifiant d'"'"'action de holds>"}' http://127.0.0.1:7070/api/pilot/release
```

Le rapport du matin (phrases du pilote, dont les décisions `maj_images` prises depuis 20 h la veille) :

```bash
curl -fsS http://127.0.0.1:7070/api/night | python3 -c 'import json,sys; r=json.load(sys.stdin)["report"] or {}; print(r.get("date")); [print(x) for x in r.get("pilot") or []]'
```

Tests sans réseau : `python3 -I tools/test-pilot.py` (aucune machine contactée).

### Corrections après la relecture finale (2026-12-03)

- Le dépôt d'une mise à jour exige que l'élément relu par l'agenda ait **le même ensemble d'actions** que l'élément décidé (lot recomposé :
  rien déposé).
- Les comptes rendus Telegram des créneaux `maj_images` du pilote ne reprennent plus le détail de l'agenda (versions, commandes, sortie,
  images) : titre coupé et phrase fixe. La coupe du titre traite aussi les mots qui contiennent un chiffre et `CVE-` / `GHSA-`.
- Le rapport du matin reprend les décisions `maj_images` depuis 20 h la veille.
- Lot interrompu après une première commande : « interrompue après lancement, à confirmer », jamais « non lancé » ; lot fait en partie :
  « fait · partiel ».
- Une opposition hors plage et l'arrêt d'urgence libèrent la soirée ; un préavis parti puis abandonné est dit sur Telegram.
- Carte : « lancements sur 24 h », pas de « prochaine décision » pour une classe disjonctée ou un pilote arrêté, rappel de la base tenue
  dans un autre projet.

### Retour arrière

Le plus rapide : suspendre le pilote (`touch ~/.config/infradash/pilot.stop`) ou repasser la classe en ombre (« Repasser en ombre », sans
phrase secrète). Pour retirer le code de cette classe : `cd ~/infra-dashboard && git revert -m 1 <commit de fusion de la branche>`, puis
relancer le serveur ; un créneau déjà déposé deviendrait « périmé » à son heure (mandat non reconnu), sans rien exécuter.

## Pilote — projet 3a : reconstruction des images maison (2026-12-03)

Troisième classe du pilote, `maj_maison`, ajoutée avec l'accord de l'utilisateur le 2026-12-03 : **reconstruire seul, la nuit, une
image maison du NAS** (une image que le NAS construit lui-même à partir d'un `Dockerfile`, genre `nas-custom` du plan) pour corriger une
faille du système ou du langage embarqué, **dans un projet sans base de données**, au titre d'un mandat signé avec la phrase secrète.

Une reconstruction ne télécharge pas une nouvelle version de l'application : elle **refait la même application sur une image de base à
jour** (`docker compose build --pull <service>` puis `docker compose up -d <service>`). Le filet existe déjà depuis la phase D : avant de
lancer, l'agenda relève l'identifiant de l'image en service ; en cas d'échec, il remet l'étiquette sur cette ancienne image et recrée le
service. Il manquait seulement celui qui dit « oui ». Analogie : un troisième changement standard pré-approuvé en CAB, avec sa fiche à lui.

Tout le socle des projets 1 et 2 est repris (mandat par classe, modes ombre / préavis / autonome, disjoncteur, arrêt d'urgence, décision
le soir, dépôt par `agenda.approve(via="pilote")` seulement, exécution et vérification par l'agenda, grammaire de `remedy.py` inchangée).
Ce qui change : la classe a ses propres conditions, deux règles de plus (espace Docker et durée au pire), et **elle partage la nuit avec
`maj_images`** : un seul dépôt de mise à jour par nuit, toutes classes confondues.

**Rien ne change tant qu'aucun mandat n'est signé** : la classe démarre en `ombre`. Son ancienneté d'ombre démarre au premier chargement
du nouveau code ; les mandats déjà signés de `redemarrage` et `maj_images` ne la couvrent pas, et un mandat `maj_maison` ne couvre
aucune autre classe.

### Ce qui entre dans la classe

Toutes les images maison n'y entrent pas. Selon ce qu'il y a à corriger, le plan de correction propose soit une **reconstruction pure**
(`build --pull` puis `up`), soit une suite plus lourde (changement de l'image de base par `sed`, téléchargement, suppression). **Seule la
reconstruction pure entre dans la classe** ; le reste se valide à la main, comme avant.

Un élément du plan n'est pris que si **toutes** ces conditions sont vraies, lues sur l'élément et ses commandes sans contacter de machine
(`pilot.class_of`). Dans le doute, il reste hors classe.

1. **Machine** : le NAS seulement.
2. **Genre** : une reconstruction seule (`nas-custom`), ou un lot « reconstructions » (`lot:nas:build:…`) dont **chaque** action est de
   genre `nas-custom`.
3. **Exécutable** : `auto` vrai. `remote_ok` n'est **pas** exigé, contrairement à `maj_images` : pour une image maison, `maint.py` ne le
   rend vrai que si la priorité est haute, ce qui ne dit rien de la sûreté de l'action. Ce qui tient lieu de garde, ce sont les conditions
   4 à 9.
4. **Aucune trace de base de données** (motif `maint._DB_RX`) dans l'identifiant, le titre, les titres des membres du lot, l'image, ni
   dans les actions (titre, image, conteneurs, composant, commandes) : on ne reconstruit pas une image de base de données, même maison.
5. **Étapes `cd`, `build` et `up` seulement**, telles que la grammaire de `remedy.py` les lit (en lecture, rien n'est exécuté). La
   grammaire n'admet `build` que sous la forme `build --pull`. Un `pull`, un `sed`, un `rm`, un `tar`, ou une commande refusée par la
   grammaire : hors classe.
6. **Reconstruction pure, services nommés** : chaque `build` et chaque `up` désigne ses services (jamais « tout le projet »). Dans une
   même commande, chaque `build` est suivi d'un `up` **des mêmes services exactement, dans le même dossier** (l'ordre des noms ne compte
   pas). Un service relancé sans avoir été reconstruit, un `build` jamais relancé, deux `build` de suite, ou une commande sans `build` :
   hors classe, à valider à la main. (C'est plus strict que le design, qui admettait qu'un `up` relance plus de services que le `build`
   n'en reconstruit : le code a choisi l'égalité.)
7. **Pas de projet retiré** (mêmes contrôles que `maj_images`).
8. **Au plus 5 commandes** (`pilot.MAJ_MAX_CMDS`), et **jamais deux fois la même image** dans l'élément : si deux commandes (ou deux
   paires d'une même commande) reconstruisent le même service du même dossier, l'élément est hors classe. Sinon, le retour arrière de la
   seconde relèverait comme « image d'avant » une image déjà changée par la première.
9. **Projet compose sans base de données** : voir ci-dessous.

**Pourquoi un projet avec base reste à la main, alors que le retour arrière d'une reconstruction y est permis** (décision du
2026-11-23, phase D) : `docker compose up -d <service>` s'occupe aussi des services dont il dépend (`depends_on`) et les **recrée** si
leur définition dans le fichier compose ne correspond plus au conteneur en marche (par exemple une version de base changée dans le
fichier mais jamais appliquée). L'option `--no-deps`, qui l'empêcherait, n'existe pas dans la grammaire de `remedy.py`, et aucun
contrôle ne regarde les dépendances. Tant qu'elle n'existe pas, un projet avec base reste à la main ; elle sera proposée avec la famille
« bases de données » (projet 3b), qui demandera de toute façon ton accord pour de nouvelles commandes.

**Où se fait le contrôle « projet sans base ».** À deux endroits :

1. **À la décision du soir**, comme pour `maj_images` : dans le dernier relevé des conteneurs du NAS, aucun conteneur du même projet
   compose ne doit avoir un nom, une image ou un service reconnu par `maint._DB_RX` (service introuvable ou ambigu dans le relevé, ou
   relevé absent : écarter). Ce relevé ne voit que les conteneurs **créés** : une base décrite dans le fichier compose mais jamais
   lancée lui échappe, alors que `up -d <service>` la créerait si le service en dépend (`depends_on`).
2. **Au lancement, par la préparation de `remedy.py`** (champ `projet_base` du plan) : pour chaque commande, la préparation relit déjà
   sur le NAS les services (`docker compose config --services`) et les images (`docker compose config --images`) **du fichier compose**
   du projet. Le champ vaut `true` si un service ou une image y est reconnu par `maint._DB_RX` (motif large : `redis`, `valkey`…
   compris), ou si les images sont illisibles ; `false` seulement si tout a été relu sans base ; `null` si la préparation n'a pas pu le
   dire (NAS injoignable, fichier compose introuvable ou illisible). Pour un créneau `maj_maison`, **tout autre chose que `false`**
   empêche le lancement : rien de lancé, créneau **« reporté »** (« projet avec base de données, ou non relu par la préparation : pas de
   reconstruction automatique ») ; si c'est une commande suivante d'un lot, la boucle s'arrête là (« n/total lancée(s) »). Aucune
   commande n'a été ajoutée pour cela : ce sont les lectures que la préparation faisait déjà.

**Correction du design.** Le design validé (§ 5.2, point 9) nommait comme seconde barrière « pas de lancement sans retour arrière
automatique possible ». **C'était faux** : pour une reconstruction pure, ce retour arrière est permis **même dans un projet avec base**
(exception de la phase D, refusé seulement si le service reconstruit est lui-même une base, `remedy._DB_IMG`), donc il ne protégeait de
rien ici. La vraie seconde barrière, `projet_base`, a été ajoutée après la relecture finale du projet. **Limite restante** : une base
dans **un autre projet compose** n'est vue ni le soir ni au lancement.

### Une soirée type

Comme `maj_images` (voir projet 2, « Une soirée type ») : décision **de 20 h à 23 h** (heure locale du dashboard) pour la nuit qui vient,
le premier créneau proposé par le plan, s'il commence dans la plage de nuit de `maint.py` (0 h – 6 h), après maintenant et avant 8 h,
et si sa confiance n'est pas « faible » (sinon : pas de créneau cette nuit, même si un créneau suivant conviendrait) ; dépôt
à l'heure annoncée, **au moins 30 min avant** le début du créneau ; préavis de **3 h** ; opposition tenue **7 jours**. L'agenda refuse
lui-même tout dépôt de cette classe qui ne soit pas à l'heure d'un créneau proposé, et refuse un dépôt dont l'élément relu n'a plus
exactement le même ensemble d'actions. Ce que le pilote mémorise pour un élément est rangé sous une clé `maison:` (empreinte de la liste
triée des actions), distincte des clés `maj:` de `maj_images`.

### Partage de la nuit avec `maj_images`

**Un seul dépôt de mise à jour par nuit, pour les deux classes ensemble.** Décision de l'utilisateur : un seul changement à démêler au
matin. Les règles :

- **Seule une classe qui peut déposer prend la nuit** (mode effectif préavis ou autonome) : dès qu'elle a retenu un élément pour la
  soirée. Ce choix est écrit dans `data/pilot.json` avec le nom de la classe.
- **Une classe en ombre ne prend jamais la nuit** : elle tient son propre élément du soir à part (un par soir et par classe), pour le
  journal « aurait lancé », et ne bloque pas l'autre. Sinon `maj_images` en ombre empêcherait chaque soir une `maj_maison` signée.
- **Premier retenu, premier servi** : la classe qui a retenu la soirée la garde, même si l'autre trouve un candidat plus tard dans la
  soirée. Pas de délogement (un préavis déjà parti resterait sans suite). Quand les deux ont un candidat **au même passage** de la boucle,
  `maj_images` passe d'abord : une image téléchargée corrige en général la faille la plus directe, en moins de temps.
- **Conséquence assumée** : tant que `maj_images` (en préavis ou autonome) a un candidat chaque soir, `maj_maison` attend. Le journal le
  dit (« un dépôt ou un autre élément déjà retenu pour cette nuit »), et la carte affiche le fait « Nuit déjà prise : oui ».
- Est aussi comptée comme prise une nuit où un créneau du pilote d'une des deux classes a été **créé dans la soirée, même annulé depuis**
  (relu dans l'agenda) : annuler le créneau ne libère pas un second dépôt la même nuit.
- Une soirée libérée (opposition, abandon, élément disparu du plan) l'est pour les deux classes ; une soirée déposée ne l'est jamais.
  **L'arrêt d'urgence** par le bouton de la carte ou `/stop` libère **tout de suite** les soirées retenues et pas encore déposées, et
  efface aussi les éléments du soir des classes en ombre. Un arrêt posé par `touch` du fichier d'arrêt arrête aussitôt toute décision et
  tout dépôt, et annule les créneaux du pilote encore planifiés, mais ne libère ces soirées et éléments d'ombre qu'au **passage suivant
  de la boucle du soir (20 h – 23 h)** : tout de suite si l'arrêt tombe dans la soirée, sinon le soir suivant.

### Conditions de décision

Mêmes refus que `maj_images`, dans le même ordre (voir projet 2, « Conditions de décision » : arrêt d'urgence, disjoncteur **de la
classe**, forme, projet retiré, créneau actif, opposition, relevé de plus de 90 s, projet avec base, plage horaire, retenue, 3 nuits sans
lancement, créneau, nuit déjà prise, NAS déjà occupé cette nuit, sauvegarde Appdata de moins de 26 h, parité, panne de masse, conteneurs
concernés en marche et pas `unhealthy` avec une santé relevée il y a moins de 150 s). Puis, **en dernier**, deux règles propres à
`maj_maison` ; « lancer » n'est rendu que si elles passent aussi.

1. **Espace libre du disque Docker du NAS.** Une reconstruction garde l'ancienne image (c'est le filet du retour arrière) en plus de la
   nouvelle et des couches intermédiaires : un disque Docker plein ferait tomber les autres conteneurs. La valeur vient du relevé lent du
   NAS (toutes les 5 min, `df -B1`, en octets), entrée dont le point de montage est exactement **`/var/lib/docker`** (le `docker.img`
   d'Unraid). Exigé : **au moins 10 Gio libres** (10 × 2³⁰ octets ; 10 Gio pile passe) et un relevé de **15 min au plus** (15 min pile
   passe). Sinon : attendre, « espace Docker du NAS insuffisant ou non relevé ». La valeur n'est acceptée que si c'est un **entier
   exact** (un nombre à virgule, même rond, un texte ou une valeur négative comptent comme « non relevé »).
   **Si le relevé n'a pas d'entrée `/var/lib/docker`** (cas possible si Docker est configuré en dossier plutôt qu'en `docker.img` : à
   vérifier avec la commande plus bas), la classe **attend toujours, sans jamais lancer**. Ça se voit dès le journal d'ombre (fait
   « Espace Docker libre : non relevé »). Même chose si le relevé manque, n'est pas daté, contient plusieurs entrées `/var/lib/docker`
   ou date de plus de 15 min.
2. **Durée au pire.** Le plan annonce 16 min pour une reconstruction seule (10 min fixes + 6 par commande), mais l'agenda accorde jusqu'à
   **40 min au `build` et 10 min au `up`** avant de couper (`remedy.TIMEOUTS`), et une commande peut enchaîner plusieurs paires
   `build` / `up`. Le pilote compte donc **50 min par étape `build`** de l'élément (et jamais moins de 50 min par commande) : si le
   créneau retenu, allongé de 50 min × ce nombre, ne finit pas **strictement avant 8 h**, attendre (« le créneau ne finirait pas
   avant 8 h au pire »). Ce compte **n'inclut pas** le temps que l'agenda passe en plus : préparations, vérifications après lancement
   (relevés espacés) et retour arrière éventuel ; une nuit difficile peut donc finir un peu après 8 h. Comme le créneau commence de toute
   façon entre 0 h et 6 h, la règle ne joue qu'à partir de 3 étapes `build` : 3 doivent commencer avant 5 h 30, 4 avant 4 h 40, 5 avant
   3 h 50, 6 avant 3 h 00 ; à partir de 10, jamais. Calcul en temps réel : les nuits de changement d'heure sont comptées juste.

En préavis, `decide` est redemandé au moment du dépôt (3 h après l'envoi réel du message), avec un relevé frais : l'espace Docker et la
durée au pire sont donc vérifiés deux fois, le soir et au dépôt. Toute entrée absente, mal typée ou douteuse : jamais « lancer ».

### À l'heure du créneau : ce que l'agenda ajoute pour cette classe

L'agenda fait ses contrôles habituels (mandat, arrêt d'urgence, commandes inchangées, sauvegarde, parité…), puis, commande par commande :

- **Pas de lancement sans retour arrière automatique** annoncé par la préparation (comme `maj_images`) ;
- **pas de lancement dans un projet avec base**, ou que la préparation n'a pas pu relire (champ `projet_base` autre que `false`, voir
  « Où se fait le contrôle « projet sans base » ») : rien de lancé et « reporté » si c'est la première commande, arrêt du lot sinon ;
- **espace Docker revérifié** par la préparation de `remedy.py`, qui relit `df` sur le NAS. Son seuil est celui de la phase D, inchangé :
  **plus de 3 Gio libres** (affiché « Espace libre pour Docker : N Go »). Pour une commande de l'utilisateur, ce contrôle n'est qu'un
  avertissement ; **pour un créneau `maj_maison`, un espace jugé insuffisant, ou non relu, empêche le lancement**. Si c'est la première
  commande, rien n'est lancé et le créneau finit **« reporté »** ; si c'est une commande suivante d'un lot, la boucle s'arrête là, comme
  au projet 2 (« n/total lancée(s) »). Le seuil de 10 Gio du soir et celui de 3 Gio de la nuit sont différents à dessein : le premier
  laisse de la marge pour les heures qui séparent la décision du lancement, le second est celui de la préparation de `remedy.py`, que
  ce projet ne change pas.
- **Un `build` qui échoue compte comme un échec après lancement** : il laisse l'ancien conteneur en marche, mais peut avoir déjà déplacé
  l'étiquette d'une image (quand il construit plusieurs services). Le créneau finit « échec » avec une commande lancée : **jamais
  « rien n'a changé »**, et les suites sont celles d'un échec (ci-dessous). Un `up` qui échoue, ou une vérification mauvaise, déclenche
  le retour arrière existant (étiquette remise sur l'image d'avant, service recréé), puis une relecture. Ce retour arrière suppose que
  l'ancienne image existe encore : rien dans InfraDash ne nettoie les images.

### Les classes de mise à jour côte à côte

| | `maj_images` (projet 2) | `maj_maison` (projet 3a) |
|---|---|---|
| Action | `pull` / `up` de services nommés | `build --pull` / `up` des **mêmes** services nommés |
| Genre | `nas-compose`, lot `lot:nas:app:…` | `nas-custom`, lot `lot:nas:build:…` |
| `remote_ok` exigé | oui | non |
| Décision, préavis, opposition | 20 h – 23 h, 3 h, 7 jours | identiques |
| Cadence | **1 dépôt par nuit pour les deux classes ensemble** ; `maj_images` d'abord au même passage | idem (nuit commune) |
| Règles en plus | — | espace Docker ≥ 10 Gio (relevé ≤ 15 min), fin au pire avant 8 h (50 min par étape `build`) |
| À l'exécution | pas de lancement sans retour arrière | idem, plus projet sans base (`projet_base` exactement `false`) et espace Docker > 3 Gio, relus par la préparation |
| Après un échec | disjonction **de la classe**, retenue 30 jours | identique, pour cette classe seule |
| Mandat | 90 jours, indépendant | 90 jours, indépendant |

### Mandat et signature

Mêmes règles que les autres classes, comptées **pour `maj_maison` seule** : 14 jours d'ombre, **2 exécutions manuelles réussies** sur
90 jours, aucun « pas d'accord » de moins de 14 jours de cette classe, puis 7 jours de préavis sans disjonction avant l'autonome ; mandat
de 90 jours ; réarmement pas avant 24 h et en préavis. Une exécution manuelle ne compte ici que si **toutes ses étapes sont `cd`, `build`
ou `up` et qu'au moins une est un `build`** (un `cd` + `up` seul n'est pas une reconstruction), d'après `data/remedy-audit.jsonl` ;
qu'elle ait été validée dans l'app ou par Telegram. Un mandat `maj_images` ne vaut pas pour `maj_maison`, et inversement.

### Limites connues, à lire avant de signer

C'est ce que tu acceptes en signant le mandat de cette classe. La carte « Pilote » en rappelle l'essentiel sous les boutons de signature.

- **Le retour arrière remet l'image d'avant, pas les données.** Si l'application reconstruite a écrit dans sa base ou ses fichiers
  quelque chose que l'ancienne image ne relit pas, le seul recours est la **sauvegarde Appdata, restaurée à la main**. C'est peu
  probable pour une reconstruction (même code), mais une image de base plus récente peut changer une bibliothèque.
- **Ce n'est pas strictement « la même application ».** Une reconstruction dépend de ce que le `Dockerfile` télécharge au moment du
  `build` (paquets, dépendances non épinglées). La vérification après lancement et le retour arrière couvrent le cas où elle ne démarre
  plus, **pas une régression silencieuse** (une fonction qui marche moins bien sans que le conteneur tombe).
- **Une seule nuit pour deux classes** : les reconstructions passent après les mises à jour d'images téléchargées ; une soirée où
  `maj_images` a un candidat, `maj_maison` attend.
- **Projet avec base, ou correction plus lourde qu'une reconstruction** (changement d'image de base) : reste à valider à la main
  (pas de `--no-deps` dans la grammaire, voir plus haut).
- **Base dans un autre projet compose** : comme pour `maj_images`, elle n'est pas vue, ni le soir ni au lancement (« projet sans base »
  veut dire : aucun service ni conteneur **du même projet compose** reconnu comme base).
- **Docker en dossier** : si le relevé n'a pas d'entrée `/var/lib/docker` (cas possible si Docker est en dossier : à vérifier avec la
  commande plus bas), la classe attend toujours (voir « Conditions de décision »).
- **Durée au pire sans les à-côtés** : les 50 min par étape `build` ne comptent ni les vérifications après lancement ni un retour
  arrière ; la fin réelle peut dépasser 8 h.
- **Libellés partagés** : après une reconstruction (en cours, ou finie depuis moins de 30 min), un redémarrage du même conteneur par la
  classe `redemarrage` attend, mais la raison affichée dit « mise à jour d'images en cours ou finie il y a moins de 30 min » ; la carte
  affiche « mise à jour défaite · à voir » pour un retour arrière fait ; la levée d'une retenue sans titre parle de « mise à jour » ; un
  titre trop court dans Telegram devient « Mise à jour d'images ». Ces textes sont communs aux deux classes de mise à jour : imprécis
  pour une reconstruction, pas faux sur ce qui s'est passé. (La retenue affichée au journal, l'abandon d'un dépôt, le préavis parti
  trop tard et l'alerte des 3 nuits sans lancement disent, eux, « reconstruction ».)

### Suites d'une reconstruction

Comme `maj_images` (voir projet 2, « Suites d'une mise à jour »), **pour la classe `maj_maison` seule** :

- **`fait`** : compté ; le compteur de nuits sans lancement de l'élément repart à zéro.
- **Échec après lancement (dont un `build` en échec), ou « à confirmer »** : `maj_maison` **disjoncte** (retour en ombre, mandat effacé,
  ses créneaux encore planifiés annulés, alerte critique et message Telegram), **sans toucher** à `redemarrage` ni à `maj_images`. Les
  actions de l'élément sont **retenues 30 jours**. Le message ne dit « l'ancienne image a été remise et relue en marche » que si le retour
  arrière est fait et relu par l'agenda **et** qu'aucune commande précédente du lot n'était passée ; sinon « retour arrière fait pour la
  commande en échec seulement, le reste est à vérifier dans l'app », ou « état à vérifier dans l'app ». Jamais « corrigé ».
- **Retenues communes aux deux classes de mise à jour** : une action retenue l'est pour `maj_images` comme pour `maj_maison` ; la classe
  `redemarrage` ne lit pas les retenues (comportement inchangé). Elles se lèvent dans la carte (bloc « Retenues », bouton « Lever »), sans
  phrase secrète : ça ne lance rien.
- **`reporté`, `périmé`, `échec` sans lancement** (dont l'espace Docker jugé insuffisant, ou un projet avec base vu par la préparation, à
  l'heure du créneau) : une nuit sans lancement de
  plus ; à la **3e**, une alerte unique dit que « une reconstruction d'image maison » n'a pas pu être lancée 3 nuits de suite et que le
  pilote la laisse : à traiter à la main. 3 essais en 24 h sans lancement font abandonner l'élément 24 h.
- **`annulé`, `simulé`** : rien.
- **Cohabitation** : pendant une reconstruction du pilote sur le NAS, puis 30 min après sa fin, `redemarrage` attend pour les conteneurs
  concernés (pour tous ceux du NAS si on ne sait pas lesquels) : le retour arrière éventuel passe d'abord.

### Telegram et rapport du matin

Mêmes règles que `maj_images` : titre coupé avant toute version (`tgbot.maj_title`), puis **phrases fixes**, avec le mot
« reconstruction ». Ni image, ni version, ni commande, ni adresse, ni détail de faille. Exemples :

> Reconstruction prévue cette nuit à 03:10. Sans opposition avant 23:05, elle sera planifiée.

- Opposition : « noté, le pilote n'y touche plus pendant 7 jours ».
- Préavis parti puis abandonné : « Pilote : la reconstruction annoncée ce soir n'aura pas lieu cette nuit (conditions plus réunies au
  moment de la planifier). Rien n'a été planifié. »
- Préavis enregistré comme parti après 23 h : « Pilote : le préavis de reconstruction de ce soir est parti trop tard. Rien ne sera
  planifié cette nuit ; le pilote reprendra demain soir. »
- Comptes rendus de créneau : « Fait — reconstruction faite (n/total lancée(s)). », « Échec — retour arrière fait : image remise, à voir
  dans l'app. », « Échec après lancement — état à confirmer dans l'app. », « Échec — non lancée (échec avant lancement). »
- `/pilote` : une ligne par classe, dont « Reconstruction d'images maison », avec l'élément retenu pour la nuit.
- **Rapport du matin** : « le pilote aurait lancé « une reconstruction d'image maison » (mode ombre : rien n'a été fait) », puis pour un
  créneau « reconstruction d'image maison du NAS par le pilote : reconstruction faite » (ou « reconstruction défaite, à voir », « à
  confirmer »…). Les décisions de la classe y sont reprises depuis 20 h la veille, comme pour `maj_images`.

### Où le voir

- **Carte « Pilote »** (Machines & conteneurs → Planning & crons) : une troisième ligne, **« Reconstruction d'images maison »**, avec
  « prochaine décision ce soir à 20 h » ou « Cette nuit : … » (élément retenu, heure, « pas encore déposé » / « créneau déposé à
  l'agenda » / « ombre : rien ne sera déposé »), et sous les boutons de signature le rappel : « Le retour arrière remet l'image d'avant, pas
  les données. Une reconstruction retélécharge ses dépendances : le résultat n'est pas strictement la même application. »
- **Journal d'ombre** : chaque décision porte les mêmes faits que `maj_images`, plus **« Espace Docker libre »** (en Gio, ou « non
  relevé ») et **« Fin au pire avant 8 h »** (oui, non, ou « non calculé »).

### Mise en service progressive

1. **Fusion** : `git pull`, relancer le serveur. La classe apparaît en **ombre** ; rien ne change sur le NAS.
2. **Vérifier une fois l'entrée `/var/lib/docker`** du relevé du NAS (commande plus bas). Si elle est absente, la classe n'agira
   jamais : inutile d'aller plus loin tant que l'entrée manque.
3. **Ombre, au moins 14 jours** : chaque matin, lire les « aurait lancé » et leurs faits (espace Docker, fin au pire, nuit déjà prise).
   « Pas d'accord » si une décision te paraît mauvaise. Les soirs où `maj_images` (en préavis ou autonome) a pris la nuit, `maj_maison`
   en ombre écrit « attendre » (« un dépôt ou un autre élément déjà retenu pour cette nuit », fait « Nuit déjà prise : oui ») : son
   journal d'ombre sera maigre ces soirs-là. En parallèle, faire toi-même **2 reconstructions** depuis l'app (Planning & crons) : elles
   comptent comme réussites manuelles. Pour chacune, vérifier **avant de lancer** que la préparation annonce un retour arrière
   automatique possible et un projet sans base (commande « préparation » plus bas : `undo` non vide, `projet_base` à `False`) ; sinon
   le pilote ne lancerait jamais cette reconstruction.
4. **Signer le préavis** (phrase secrète, dans l'app), puis **l'autonome** après 7 jours de préavis sans disjonction et si les annonces
   étaient justes. Sans bot Telegram, le préavis retombe en ombre.
5. À tout moment : `/stop`, ou `touch ~/.config/infradash/pilot.stop`.

### Ce que le projet 3a ne fait pas

- Pas de projet avec base de données, pas de changement d'image de base (`sed`), pas de `--no-deps` : rien n'est ajouté à la grammaire de
  `remedy.py` ni aux chemins autorisés. `maint.py` et `vulns.py` sont inchangés.
- Pas de reconstruction « parce qu'une image de base plus récente existe » : seul ce que le plan propose pour corriger une faille.
- Pas de nettoyage d'images, pas de restauration de données.
- Pas de bases de données, d'`apt`, d'Unraid, de homelab ni de clawhost (suites du projet 3).
- Aucune route HTTP nouvelle ; `via` et la liste d'actions passée à l'agenda ne passent par aucune route.

### Vérifier après mise en service

Ce travail a été fait et testé dans un conteneur cloud, **où le homelab et le NAS sont injoignables** : les contrôles sans réseau
(`tools/test-pilot.py`, `test-agenda.py`, `test-tgbot.py`, `test-night.py`…) passent, mais **rien n'a été validé sur les vraies
machines**. La validation fonctionnelle se fait sur le homelab, par toi, après le `git pull` :

```bash
cd ~/infra-dashboard && git pull origin <branche>
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Les trois classes, leur mode et leur mandat (`maj_maison` attendue en `ombre`, effectif `ombre`, mandat `None`, pas disjonctée ; les deux
autres inchangées) :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p["stopped"], p["staging"]); [print(c["id"], c["mode"], c["effective"], c["mandate_expires"], c["tripped_at"], c.get("tonight"), c["manual_ok"]) for c in p["classes"]]'
```

L'entrée `/var/lib/docker` du relevé du NAS (lecture seule) :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys,time; s=(json.load(sys.stdin).get("slow") or {}).get("nas_sched") or {}; t=s.get("t"); d=[x for x in s.get("df") or [] if isinstance(x, dict) and x.get("target") == "/var/lib/docker"]; print("relevé du NAS il y a", round(time.time() - t) if isinstance(t, (int, float)) else "?", "s"); print("absent" if not d else [(x.get("avail"), type(x.get("avail")).__name__, round(x["avail"] / 2**30, 1) if isinstance(x.get("avail"), int) else "?") for x in d])'
```

Attendu : un relevé de moins de 300 s environ, puis **une seule** entrée `[(octets, 'int', Gio)]`, par exemple
`[(32212254720, 'int', 30.0)]`. **`absent`** peut vouloir dire que Docker n'est pas sur un `docker.img` monté sur `/var/lib/docker`
(Docker en dossier, par exemple), ou que le relevé lent n'a pas encore tourné (attendre 5 min et relancer) : tant que c'est le cas, la classe **attendra
toujours** et ne lancera jamais rien. Un type autre que `int`, ou deux entrées : même effet.

Les décisions de `maj_maison` parmi les 40 dernières du journal (toutes classes confondues, donc parfois aucune), avec leurs faits (à
partir de 20 h) :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; d=[x for x in json.load(sys.stdin)["decisions"] if x.get("classe") == "maj_maison"]; [print(x["verdict"], "|", x["raison"], "|", x.get("faits")) for x in d[:5]]'
```

Attendu dans les faits : `docker_free` (octets, ou `None` si non relevé) et `worst_end_ok` (`True` / `False`).

La préparation d'une reconstruction, en lecture seule (vérifications sur le NAS, rien n'est lancé ; remplacer `nas:<action>` par
l'identifiant de l'action du plan de correction et `1` par le rang de la commande, comme dans l'app) :

```bash
curl -fsS -X POST -H 'X-InfraDash: 1' -H 'Content-Type: application/json' -d '{"action": "nas:<action>", "index": 1}' http://127.0.0.1:7070/api/remedy/plan | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p.get("ok"), p.get("error"), p.get("preflight_ok"), "retour arrière :", bool(p.get("undo")), p.get("undo_why"), "projet_base :", p.get("projet_base"))'
```

Attendu pour une reconstruction que le pilote pourra lancer : `True None True retour arrière : True None projet_base : False`.
`projet_base : True` (base dans le projet, ou images illisibles) ou `None` (projet non relu) : la classe ne lancera pas cette
reconstruction (« reporté »). Une préparation à moins de 2 s d'une autre est refusée : relancer.

Les retenues en cours (communes aux deux classes de mise à jour ; liste vide tant qu'aucune n'a échoué) :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -c 'import json,sys; print(json.load(sys.stdin)["holds"])'
```

Tests sans réseau (aucune machine contactée) :

```bash
python3 -I tools/test-pilot.py && python3 -I tools/test-agenda.py && python3 -I tools/test-remedy.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-night.py
```

### Retour arrière

Le plus rapide : repasser `maj_maison` en ombre (« Repasser en ombre », sans phrase secrète) ou suspendre tout le pilote
(`touch ~/.config/infradash/pilot.stop`). Pour retirer le code de cette classe : `cd ~/infra-dashboard && git revert -m 1 <commit de
fusion de la branche>`, puis relancer le serveur ; un créneau déjà déposé deviendrait « périmé » à son heure (mandat non reconnu), sans
rien exécuter.

## Flux live : circuit en relief, lot 1 (2026-12-11)

La vue **Flux live** (menu Réseau) change de forme : au lieu d'un schéma à plat, elle montre un **circuit en relief**. Chaque machine (Internet,
routeur, homelab, NAS, clawhost, Home Assistant, VPS, mobiles, appareils du réseau local) est posée sur un plateau, et les échanges entre
elles passent sur des **pistes** animées. À côté, un panneau donne les mêmes informations en chiffres. Ce lot ne contacte aucune machine de
plus qu'avant : il lit les relevés déjà collectés. **Aucune route HTTP nouvelle** (la carte voyage dans `/api/state`, clé `flowmap`), aucune
commande nouvelle sur les machines, aucune dépendance.

### Où le voir

- `#flows` (menu Réseau → Flux live) : la vue d'ensemble, avec la scène en relief et son panneau.
- `#flows/<machine>` : le **focus** sur une machine, avec `<machine>` parmi `internet`, `box` (le routeur), `homelab`, `nas`, `clawhost`, `ha`,
  `vps`, `mobile`. Exemple : `http://192.168.2.4:7070/#flows/nas`. Une valeur inconnue ramène à la vue d'ensemble.
- `#flows/lan` : ancien mode « Réseau local », **supprimé au lot 2** : cette adresse ouvre maintenant la vue d'ensemble. Les appareils sont
  désormais regroupés en pièces (voir « Flux live : pièces et appareils, lot 2 »).
- Sur la carte d'accueil, les boutons de la topologie s'appellent maintenant « NAS » et « Homelab » (ils s'appelaient « Galaxie NAS » et « Galaxie
  homelab ») et ouvrent `#flows/nas` et `#flows/homelab` ; les libellés de protocole « HTTPS » et « Autre » ont aussi changé là.
- Les autres anciennes adresses restent valables.

**Disposition.** La scène et le panneau sont côte à côte si la vue fait au moins **1380 px** de large ; en dessous, le panneau passe sous la
scène. Sous 700 px (téléphone), la scène garde sa largeur et se fait glisser au doigt, et le bandeau de chiffres est masqué.

### Ce que la vue montre

La carte est recalculée côté serveur toutes les 3 s à partir des relevés déjà faits (`infradash/flowmap.py`, qui ne lit rien d'autre et ne
contacte aucune machine).

- **Les pistes sont des conversations.** Il y en a 12 (par exemple Internet ⇄ routeur, routeur ⇄ homelab, homelab ⇄ NAS, NAS ⇄ Home
  Assistant). Chaque piste se décompose en **brins**, un par protocole (SSH, HTTPS, SMB, DNS, torrent…), dont l'épaisseur suit le débit.
- **La charge, c'est celle des ports.** Le port de chaque serveur est comparé à sa capacité de **1 Gb/s** (125 000 000 octets par seconde) ;
  la fibre est comparée au dernier test de débit. Un lien est **fluide** jusqu'à 60 %, **chargé** au-delà de 60 %, **saturé** au-delà de
  85 % (comparaisons strictes). Le mot d'état s'écrit à côté de la couleur, qui ne porte jamais seule l'information. Le socle d'un serveur
  passe à l'orange ou au rouge avec son port.
- **« ≈ » et tirets : l'honnêteté des chiffres.** Dès qu'une part d'un chiffre est **estimée**, il s'écrit avec « ≈ » et son trait est dessiné
  en **tirets** ; un total qui mélange du mesuré et de l'estimé est lui-même estimé. Sont estimés : la part d'un conteneur du NAS lorsqu'il
  parle à plusieurs destinataires (répartie au prorata de ses connexions ; avec un seul destinataire, tout son débit va à lui), le brin DNS
  du routeur, le trafic de quelques conteneurs connus du code, et toujours la fibre. Ce qui n'est pas mesuré n'a pas de chiffre : la vue
  écrit « non mesurée », « non mesuré » ou « destinataire non mesuré », jamais « au repos ».
- **« au repos » est réservé aux serveurs mesurés.** Sous un serveur dont le port est mesuré et ne voit aucun trafic, la scène écrit « au
  repos ». Sous les autres machines (Internet, routeur, Home Assistant, VPS, mobiles, appareils du réseau local), le débit affiché n'est que
  la somme des échanges vus avec les serveurs : leur trafic propre n'est pas mesuré, donc rien n'est écrit quand aucun échange n'est vu.
- **Le panneau, en vue d'ensemble** : « Les plus bavardes » (6 lignes au plus, une ligne affiche toujours son débit), « Liens les plus chargés »
  (les 3 ports les plus chargés, avec le plus gros contributeur de chacun), « Par protocole » (répartition, avec « Non attribué » : la
  part du port que les flux dessinés n'expliquent pas) et les boutons « Ouvrir une machine » (au lot 2, « Ouvrir une machine ou une pièce »).
- **Le bandeau de chiffres**, en haut à gauche de la scène : « Instant affiché », puis le débit total, « Fibre utilisée par les serveurs »,
  la latence d'Internet et le nombre d'appareils présents, chacun seulement s'il est mesuré. Tant qu'aucun serveur n'a de trafic relevé, il
  écrit une seule fois « en attente de mesures » et les listes du panneau restent vides. Le débit total additionne les ports mesurés ;
  le port d'un serveur injoignable n'y est pas, et le total ne prétend pas le couvrir.
- **Le focus** : clique une machine (sur la scène ou dans le panneau) ; la scène zoome sur elle en moins d'une seconde et le panneau devient sa
  fiche : tuiles (processeur, mémoire, température, conteneurs, débit total, charge du port, temps de réponse, paquets perdus, selon ce qui est
  relevé), « Ses applications » pour le homelab et le NAS (la liste complète dans la fiche ; la scène dessine 4 barres d'applications au plus près
  de chaque serveur en vue d'ensemble, choisies et chiffrées, comme la fiche, sur ce qui quitte la machine quand on sait le séparer, et 8 lignes
  au plus en focus), « Parle avec » (son voisinage, à place fixe ; clique l'un d'eux pour passer à lui), « Aller plus loin » (liens vers les vues
  détaillées). Pendant un focus, le bandeau ne garde que « Instant affiché » ; les chiffres globaux reviennent avec la vue d'ensemble.
  `Échap` ou « ← Vue d'ensemble » revient en arrière, sauf si une fenêtre, l'assistant ou un champ de saisie a la main. Le lien « ouvrir »
  d'une application n'existe que pour les conteneurs du NAS dont l'adresse est connue.
- **Un écran qui ne s'agite pas** (correctif du 2026-12-11, après la première mise en service). Sur le vrai réseau, les débits bougent à
  chaque relevé (toutes les 2 s) et un flux tombé à zéro n'est plus envoyé du tout : classer et placer à chaque relevé sur le débit de
  l'instant faisait changer l'écran en permanence (voisins qui changent de place, barres qui apparaissent et disparaissent). Désormais
  **la place dit qui c'est, seules les hauteurs et les chiffres bougent** :
  - en focus, les **voisins ont une place fixe** : Internet, routeur, VPS et mobiles au fond, les autres devant, toujours dans le même
    ordre, qu'il y ait un échange ou non. Un voisin sans échange en ce moment reste à sa place, **en retrait** (à demi effacé, sans brin),
    sur la scène comme dans « Parle avec » ; son débit ne s'écrit que s'il y a un échange. Un pair inhabituel s'ajoute à la suite et y reste
    jusqu'à ce qu'on quitte le focus ;
  - le **rang** des barres (focus et vue d'ensemble), de « Les plus bavardes » et de « Ses applications » se décide sur un débit **lissé sur
    une quinzaine de secondes**, plus sur l'instant. Deux voisins n'échangent leurs places que si le second dépasse le premier de moitié,
    au plus toutes les 5 s ; un nouveau venu prend une place libre en fin de liste (liste pleine : seulement s'il dépasse le plus faible de
    moitié). Un changement durable est suivi en une dizaine de secondes ; une barre qui change de rang **glisse** vers sa place ;
  - en focus, un flux absent d'un relevé **garde sa place 20 s**, éteint (tuile plate, nom sans chiffre, brin au repos), au lieu de
    disparaître et de revenir ; passé ce délai, sa barre s'en va et les suivantes se resserrent.

  Les chiffres, eux, ne sont pas lissés : ils rejoignent la mesure en une seconde environ, comme avant. Conséquence à connaître : pendant
  quelques secondes, l'ordre affiché peut ne pas être l'ordre exact des débits de l'instant ; c'est voulu. Réglages : `CALM` dans
  `static/js/circuit.js` ; voisinage de chaque machine : `NEIGH`, au même endroit.
- **Un serveur injoignable** n'affiche ni débit, ni charge, ni applications : la fiche porte « injoignable » et « machine injoignable :
  applications non relevées ». Ses derniers relevés restés en mémoire (conteneurs, connexions, pairs) sont ignorés : aucune application, aucun
  flux parti de lui, aucune ligne au classement, aucune charge de port (« non mesuré » dans « Liens les plus chargés »), aucun processeur ni
  mémoire sur sa fiche. Les échanges qu'un serveur joignable mesure encore lui-même vers lui restent dans les pistes et les protocoles, mais
  sans chiffre à l'écran (sa piste est dessinée au repos) et hors du classement. Aucune série `infradash_fm_*` n'est écrite pour lui.
- **Le mode « Réseau local » n'existe plus** (remplacé au lot 2) : les appareils de la maison ne forment plus un îlot provisoire mais un îlot
  par pièce ; le tableau « Clients du NAS » a disparu et « Trafic des machines » occupe toute la largeur. Voir la section du lot 2 ci-dessous.
- **Jeu d'exemple** : `?demo=calme` ou `?demo=sature` à la fin de l'adresse (avant le `#`) remplace la carte par des chiffres écrits à la main
  et affiche « données d'exemple ». Sert à voir la mise en page ; ne décrit pas le réseau.

### Ce que la vue ne fait pas

- **Le trafic direct des appareils vers Internet n'y est pas** : il ne passe ni par le homelab ni par le NAS, donc aucun relevé ne le voit.
- **Pas de paquets ni de contenu**, seulement des octets par port et par protocole.
- **L'UDP hors conteneur n'est pas relevé** : seuls comptent les sockets des serveurs, et les connexions suivies des conteneurs du NAS.
- **Les conteneurs du homelab n'ont pas de destinataire mesuré**, sauf quelques cas connus du code (le DNS de la maison, le
  résolveur et le test de débit, dont le trafic est supposé aller vers le routeur ou Internet, donc estimé) ; les autres disent
  « destinataire non mesuré ».
- **Les applications de clawhost ne sont pas relevées** : on ne voit que ses échanges avec les autres serveurs (« applications non mesurées »).
- **« Fibre utilisée par les serveurs » ne veut pas dire « la fibre est libre »** : c'est la part de la fibre prise par les trois serveurs, mesurée
  contre le dernier test de débit. Les appareils de la maison, eux, n'y sont pas comptés.
- **Une même conversation peut figurer deux fois au classement** : quand le homelab parle à un conteneur du NAS, la ligne de l'application
  du NAS (ce qui quitte le NAS) et la ligne du flux « Homelab → NAS » décrivent le même échange. Les pistes, les protocoles, le débit total et
  le non attribué, eux, ne le comptent qu'une fois (le flux de l'application vers le homelab n'est pas dessiné : il l'est déjà par les
  sockets du homelab ; le homelab reste cité parmi les destinataires de l'application).
- **Les calques (latence, destinations Internet) et la frise des dernières 24 h ne sont pas là** : ce sont les lots suivants (les pièces sont au lot 2).
- **La page remonte en haut à chaque changement de focus.**

### Mise en service progressive

Rien à configurer. La vue marche **dès le redémarrage du serveur**, avec les relevés déjà collectés. Le serveur écrit aussi, toutes les 15 s,
des séries `infradash_fm_*` dans VictoriaMetrics (`fm_total_bytes`, `fm_port_load`, `fm_strand_bytes`, `fm_app_bytes`, `fm_app_peer_bytes`,
`fm_unattributed_bytes`). Depuis le 2026-12-21, les noms de pistes de `fm_strand_bytes`, le niveau de `fm_unattributed_bytes` et une série `fm_cable_bytes` changent : voir « Flux live : le câblage réel du switch ». Une valeur absente (port non mesuré, serveur injoignable) n'est pas écrite, jamais remplacée par un zéro. Rien
ne les lit encore : elles s'accumulent pour la future frise des dernières 24 h (lot 4). Les séries `flow_bytes`, `container_net_bytes` et
`ping_ms` sont inchangées, et une erreur dans les séries de la carte ne les empêche pas de partir.

### Vérifier après mise en service

Avant de tirer la branche, **note le commit actuellement en place** : c'est ton point de retour si la vue ne te convient pas.

```bash
git -C ~/infra-dashboard rev-parse --short HEAD
```

Puis tire la branche :

```bash
cd ~/infra-dashboard && git pull origin claude/clever-turing-fofzeh
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

Attendre le redémarrage, puis ouvrir `http://192.168.2.4:7070/#flows` (et `#flows/nas`, `#flows/homelab`). En focus, regarder la scène une
trentaine de secondes : les machines voisines ne doivent **jamais** changer de place, et les barres ne doivent changer d'ordre que rarement,
en glissant (ce correctif ne touche que l'interface : après le `git pull`, recharger la page suffit, sans redémarrer le serveur). Dans le terminal, la carte
elle-même : débit total, charge et état de chaque port, les 6 premières lignes du classement (« ≈ » si estimé) et le non-attribué par serveur :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; print("total", fm["total"]); print({k: (v["load"], v["state"]) for k, v in fm["ports"].items()}); [print(r["name"] or r["proto"], r["rate"], "≈" if r["est"] else "") for r in fm["rank"][:6]]; print("non attribué", fm["unattributed"])'
```

Attendu : un total (`None` seulement si aucun port n'est mesuré), quatre ports (`homelab`, `nas`, `clawhost`, `fibre`) avec une charge entre 0 et 1 et un état (`ok`, `busy`, `sat`) ou `None`
si le port n'est pas mesuré ou si le serveur est injoignable (la fibre reste `None, None` sans test de débit récent). Des lignes de classement
peuvent manquer si rien ne passe. Le non-attribué d'un port non mesuré vaut `None`.

Les séries pour la future frise (attendre une minute après le redémarrage ; un résultat vide veut dire que rien n'a encore été écrit) :

```bash
curl -fsS 'http://127.0.0.1:8428/api/v1/query?query=infradash_fm_total_bytes'
```

Tests sans réseau (aucune machine contactée) :

```bash
python3 -I tools/test-flowmap.py
```

### Retour arrière

Deux cas, selon l'état de la branche sur le homelab. Dans les deux, relance ensuite le serveur comme plus haut (`kill` du `infradash.pid`).

**Cas 1 : tu as tiré la branche pour l'essayer** (la procédure ci-dessus) et elle n'est pas fusionnée. Reviens au commit noté avant le `git pull` :

```bash
git -C ~/infra-dashboard reset --hard <commit noté>
```

Si tu ne l'as pas noté, les positions précédentes se lisent ici : celle à reprendre est la ligne `HEAD@{1}` (la position juste avant le
`pull`), à condition de n'avoir rien fait d'autre dans le dépôt depuis :

```bash
git -C ~/infra-dashboard reflog -5
```

Attention : `reset --hard` **jette les modifications non committées des fichiers suivis par git**. Les dossiers `data/` et `logs/` ne sont pas touchés (git les ignore).

**Cas 2 : la branche a été fusionnée avec un commit de fusion.** Repère ce commit, puis annule-le :

```bash
git -C ~/infra-dashboard log --merges --oneline | head -3
```

```bash
git -C ~/infra-dashboard revert -m 1 <commit de fusion>
```

Les séries `infradash_fm_*` déjà écrites peuvent rester dans VictoriaMetrics : rien ne les lit.

### Pour le développement (session cloud seulement)

`tools/visu-flux.js` ne lance aucun serveur : il pilote un navigateur de test sur un serveur de test **déjà lancé**, sur les jeux d'exemple, et
vérifie la mise en page et l'absence d'erreur, jamais les valeurs. Séquence complète, à lancer **à la racine du dépôt**, chaque commande sur
sa ligne. Vérifie d'abord que rien n'écoute sur le port 7070 : cette commande doit **échouer** (« Couldn't connect ») :

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Puis :

```bash
INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py >/dev/null 2>&1 &
SRV=$!
until curl -fsS http://127.0.0.1:7070/api/health >/dev/null 2>&1; do sleep 1; done
node tools/visu-flux.js <dossier hors dépôt>
kill "$SRV"
```

La dernière ligne de la sortie du contrôle dit « N contrôles passés. », sans aucune ligne « ÉCHEC ». Parmi ces contrôles : un serveur
injoignable sans aucun chiffre, la fibre sans test de débit, « au repos » écrit seulement sous un serveur mesuré, et le clic sur une machine
dans le canevas. Cela ne sert jamais sur le homelab.

## Flux live : pièces et appareils, lot 2 (2026-12-11)

La vue **Flux live** montre maintenant les appareils de la maison **par pièce**. Chaque pièce est un **îlot** posé sur le plateau, relié au
Homelab et au NAS : ce sont les deux serveurs qui voient ses échanges. On clique un îlot pour l'ouvrir : la scène zoome dessus et le
panneau donne la fiche de la pièce. Ce lot ne contacte aucune machine de plus qu'avant : il lit l'inventaire de « Réseau local » et les
relevés déjà collectés. **Aucune route HTTP nouvelle** (la route existante `POST /api/lan/device` accepte un champ `room` en plus, et
exige toujours l'en-tête `X-InfraDash: 1`), aucune commande nouvelle sur les machines, aucune dépendance.

### Où le voir

- `#flows` : la vue d'ensemble, avec un îlot par pièce (six au plus). Clique un îlot, sur la scène ou dans le panneau, pour l'ouvrir.
- `#flows/lanN` : le focus sur la pièce rangée à l'emplacement N (de `lan1` à `lan6`). Exemple : `http://192.168.2.4:7070/#flows/lan2`.
  **L'adresse désigne un emplacement, pas une pièce** : si tu ranges autrement tes appareils, `lan2` peut devenir une autre pièce. Un
  emplacement vide, ou une valeur inconnue (`lan7`), ramène à la vue d'ensemble. Si un rangement renumérote les îlots pendant qu'une pièce
  est ouverte, le focus se referme et l'adresse redevient `#flows`.
- Le texte du panneau indique « Clique une machine ou une pièce pour l'ouvrir » ; les boutons s'appellent « Ouvrir une machine ou une pièce ».
- Avec un jeu d'exemple (`?demo=calme` ou `?demo=sature`), aucune pièce ne s'ouvre avant l'arrivée du jeu.

### Ce que la vue montre

**La vue d'ensemble.** Chaque îlot porte le nom de la pièce, « 3/4 présents » (appareils présents sur appareils rangés) et son débit avec
les serveurs. Toutes les dalles ont la même teinte neutre : aucune ne se lit comme une couleur de protocole. Un îlot dont le débit est en
partie estimé est écrit avec « ≈ » et dessiné en tirets.

**Le focus sur une pièce.**

- **La scène** : le point d'accès de la pièce, puis un objet par appareil, relié à lui. Au-delà de 8 appareils, les appareils de même
  icône sont regroupés en un objet (« Prises ×3 ») et la scène ne garde que 8 objets, les plus bavards parmi les présents. Chaque objet
  garde sa place : elle ne dépend ni du débit ni de la présence de l'instant. Le Homelab et le NAS sont devant, à gauche. Un fil
  fantôme « direct vers Internet · non mesuré » est toujours dessiné. Un appareil et son fil s'allument au même seuil que les pistes
  (300 o/s).
- **Quatre états pour un appareil** :
  - un débit avec les serveurs (« ≈ » s'il est estimé) ;
  - « rien vers les serveurs » : présent, aucun échange vu. On ne dit jamais « au repos » : l'appareil regarde peut-être une vidéo ;
  - « à confirmer » : présent, aucun débit mesuré, mais le Homelab ou le NAS est injoignable. Ses échanges avec ce serveur sont
    inconnus, donc on n'affirme rien ;
  - « hors ligne ».

  Un appareil vu en train d'échanger est présent, même si l'inventaire le disait absent.
- **La fiche** : « Appareils présents », « Débit avec les serveurs », « Filaire / Wi-Fi » (répartition), « Temps de réponse moyen », une note
  sur ce qui n'est pas mesuré, « Appareils » (la liste complète, même au-delà de 8, avec « Wi-Fi · » ou « filaire · »), « Parle avec », puis
  « Aller plus loin » avec un lien « Réseau local ».
- **« Débit avec les serveurs »** : le débit de la pièce, ou « rien vers les serveurs » s'il est nul. Si le Homelab ou le NAS est
  injoignable : « à confirmer » à débit nul ; sinon le débit mesuré, avec « NAS injoignable » (ou « Homelab injoignable ») en dessous.
- **« Parle avec »** liste toujours les deux serveurs, le Homelab puis le NAS. Celui qui n'échange pas en ce moment est en retrait,
  sans chiffre.
- **Sur téléphone**, la scène garde sa largeur et défile au doigt. À l'ouverture d'une pièce, elle défile seule jusqu'aux appareils. Elle
  le refait si l'écran change de largeur (téléphone tourné, par exemple).
- La note, mot pour mot : « Les débits précédés de « ≈ » sont estimés. Ce que ces appareils envoient directement vers Internet n'est pas
  mesuré : ça passe par le routeur, sans traverser tes serveurs. Les requêtes DNS ne sont pas réparties par appareil. »

**Le focus sur une machine.** Les pièces avec lesquelles elle échange forment un troisième groupe de voisins, devant à droite. Un
destinataire inconnu s'affiche « autre destination ». La machine Tailscale `mobile` s'appelle maintenant « Mobiles (Tailscale) », pour ne
plus porter le même nom que la famille d'appareils « Mobiles ».

**Sur la page.** La carte « Clients du NAS » a disparu ; « Trafic des machines » occupe toute la largeur. Le bouton « Voir le schéma » de
« Réseau local » mène à `#flows`.

### Mise en service progressive

Rien à configurer, mais au premier chargement **aucune pièce n'existe encore** : les appareils sont regroupés **par famille** (Réseau, Multimédia, Maison connectée, Mobiles, Ordinateurs & serveurs, Autres). Pour créer une pièce : « Réseau local » (`#lan`) → clique la fiche d'un appareil → champ « Pièce » (texte libre, 32 caractères
au plus) → Enregistrer. Répète pour chaque appareil de la pièce. Le nom est nettoyé comme celui de l'appareil, stocké, affiché tel quel
et ne passe jamais dans une commande.

Il y a **six emplacements** (`lan1` à `lan6`). Trois règles décident de ce qu'ils contiennent :

1. Une pièce garde tous ses appareils, présents ou non. « Salon » et « salon » sont la même pièce.
2. Les appareils sans pièce (présents, ou vus dans les dernières 24 h) restent rangés par famille tant que les pièces et les familles
   tiennent à six îlots. Si elles ne tiennent pas, mais que les pièces plus un seul îlot « Sans pièce » tiennent à six, ils forment cet
   îlot « Sans pièce ».
3. Si le nombre de pièces plus, s'il en reste, un îlot pour les appareils sans pièce dépasse six, on garde les cinq pièces les plus
   fournies et le reste (autres pièces et appareils sans pièce) forme « Le reste de la maison ». Exemple : six pièces et un seul
   appareil sans pièce récent donnent déjà cinq pièces et « Le reste de la maison » ; sept pièces et aucun appareil sans pièce aussi.

Tout appareil rangé dans une pièce est sur la carte. Restent hors des îlots :

- les machines déjà dessinées (Homelab, NAS, clawhost, Home Assistant, VPS…) ;
- un appareil sans pièce absent depuis plus de 24 h ;
- le trafic d'un appareil sans pièce vu il y a plus de 24 h : il reste dans « Non attribué » du serveur.

Les îlots de familles dépendent donc aussi de cette fenêtre de 24 h. Un téléphone d'invité peut créer un îlot de famille et décaler les
numéros des îlots suivants (donc leurs adresses `#flows/lanN`).

Le serveur écrit en plus, toutes les 15 s, deux séries dans VictoriaMetrics (voir « Enregistrement »).

### Ce que la vue ne fait pas

- **Le trafic direct d'un appareil vers Internet n'est pas mesuré** : il passe par le routeur, sans traverser les serveurs. Le fil
  fantôme le rappelle.
- **Le DNS n'est pas réparti par appareil.**
- **Un appareil que « Réseau local » ne connaît pas encore n'est pas dessiné** : son trafic n'est rattaché à aucun îlot et reste dans « Non
  attribué » du serveur. Aucun îlot n'est créé ni déplacé par du trafic.
- **Les parts d'un conteneur du NAS entre plusieurs appareils sont estimées** : « ≈ ».
- **L'adresse `#flows/lanN` désigne un emplacement, pas une pièce** (voir plus haut).
- Les calques et la frise des dernières 24 h restent pour les lots suivants.

### Enregistrement

Deux séries, écrites toutes les 15 s dans VictoriaMetrics, sur le homelab, comme les autres séries de la carte (préfixe `infradash_`) :
`fm_dev_bytes` (débit d'un appareil avec un serveur ; étiquettes `dev`, `host`, `proto`, `dir` pour le sens, `est` pour estimé) et
`fm_dev_present` (présence d'un appareil). L'étiquette `dev` est l'adresse MAC de l'appareil. **Rien n'est écrit par îlot**, et le nom d'une pièce ne figure dans aucune étiquette. Rien ne les lit encore : elles servent
à la future frise (lot 4).

### Vérifier après mise en service

Note d'abord le commit en place, comme pour le lot 1 : c'est ton point de retour.

```bash
git -C ~/infra-dashboard rev-parse --short HEAD
```

```bash
cd ~/infra-dashboard && git pull origin claude/clever-turing-fofzeh
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Juste après le redémarrage, l'inventaire de « Réseau local » n'est pas encore publié. Pendant ces premières secondes, les pièces sont
« hors ligne » et les îlots de familles absents. Un favori `#flows/lanN` qui désigne une famille ramène alors à `#flows`. Quelques
points `fm_dev_present = 0` peuvent aussi entrer dans l'historique. Attends une minute avant de vérifier.

Les îlots tels que le serveur les voit :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; print(fm["present"], [(k, v["label"], v["present"], v["total"]) for k, v in fm["nodes"].items() if v["kind"] == "islet"])'
```

Attendu : le nombre d'appareils présents, puis une liste d'îlots (six au plus : identifiant, nom, présents, total), des familles tant
qu'aucune pièce n'est saisie. Une liste vide a deux causes possibles. Soit « Réseau local » ne connaît encore aucun appareil. Soit
son inventaire n'est pas encore publié : c'est le cas dans les premières secondes après un redémarrage, quand la carte est encore « en
attente de mesures ». Relance la commande une minute plus tard.

Le champ `room` est accepté par la route existante (l'adresse MAC ci-dessous est fictive) :

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{"mac":"02:00:00:00:00:01","room":"Salon"}' http://127.0.0.1:7070/api/lan/device
```

Attendu : `403`. La requête n'a volontairement pas l'en-tête `X-InfraDash: 1` : c'est la preuve que la route reste protégée, et rien n'est écrit.

Les séries (attendre une minute après le redémarrage ; un résultat vide veut dire que rien n'a encore été écrit) :

```bash
curl -fsS 'http://127.0.0.1:8428/api/v1/series?match[]=infradash_fm_dev_present' | head -c 400
```

Puis ouvrir `http://192.168.2.4:7070/#flows`, cliquer un îlot, et regarder la scène une trentaine de secondes : aucun appareil ni îlot ne doit
changer de place. Tests sans réseau :

```bash
python3 -I tools/test-flowmap.py
```

### Retour arrière

Reviens au commit noté avant le `git pull`, puis relance le serveur comme plus haut :

```bash
git -C ~/infra-dashboard reset --hard <commit noté>
```

`reset --hard` jette les modifications non committées des fichiers suivis ; `data/` et `logs/` ne sont pas touchés. Le champ `room` resté dans
`data/devices.json` est ignoré par l'ancienne version. Les séries `fm_dev_bytes` et `fm_dev_present` déjà écrites peuvent rester : elles ne
gênent rien.

Leur étiquette `dev` est l'adresse MAC d'un appareil. Pour retirer ces adresses de l'historique, tu peux purger les deux séries
(facultatif). La purge est **définitive**. Fais-la après le retour arrière : tant que la version de ce lot tourne, elle les réécrit
toutes les 15 s.

```bash
curl -s -X POST 'http://127.0.0.1:8428/api/v1/admin/tsdb/delete_series' --data-urlencode 'match[]={__name__=~"infradash_fm_dev_.*"}'
```

Attendu : aucune sortie. Ensuite, la commande des séries de « Vérifier après mise en service » renvoie une liste vide (`"data":[]`).

## Point d'accès Wi-Fi de chaque appareil (2026-12-12)

Pour chaque appareil en Wi-Fi, « Réseau local » et « Flux live » indiquent maintenant s'il est accroché à la **box** (le routeur ASUS) ou au
**répéteur** (un nœud AiMesh) : utile pour repérer ce qui passe par le répéteur et comprendre une latence. Une fois par minute, le serveur
lit sur le routeur, en SSH et en lecture seule, la liste des clients AiMesh (`/tmp/clientlist.json`) et l'adresse MAC du routeur
(`infradash/wifi.py`). Cela demande **une clé SSH dédiée, posée par toi sur le routeur** : sans elle, rien ne change. **Aucune route HTTP
nouvelle** (l'état voyage dans `/api/state`, clé `slow.wifi`, et chaque appareil de `/api/lan/inventory` gagne un champ `ap`), rien dans
VictoriaMetrics, aucune dépendance. Une seule commande fixe est envoyée au routeur, définie dans le code, sur l'hôte fixe `192.168.2.1` :
`cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr`. Aucune entrée du navigateur n'y arrive.

### Où le voir

- **Réseau local** (`#lan`), liste : le badge de liaison devient « Wi-Fi · Répéteur · 12 ms ». Quand le point d'accès n'est pas connu, le badge reste
  « Wi-Fi · 12 ms » et une seconde pastille grise, juste après, dit « point d'accès à confirmer » (elle passe à la ligne si la place manque :
  sur grand écran, la version en une seule pastille débordait de la fiche de l'appareil). Un appareil hors ligne n'affiche pas de point d'accès.
  Un nouveau filtre, **« Via le répéteur »**, ne garde que les appareils présents accrochés à un répéteur ; le bouton n'apparaît que si le routeur est configuré.
- **Réseau local**, fiche d'un appareil en Wi-Fi : la ligne « Point d'accès : Répéteur · 5 GHz · signal -62 dBm (relevé il y a 40 s) », ou
  « Point d'accès : à confirmer ».
- **Réseau local**, tuile « Ethernet / Wi-Fi » : le pied de la tuile donne le compte par point d'accès, par exemple « Box 1 · Répéteur 1 · 1 à confirmer »,
  suivi de « · routeur non relu » quand la dernière lecture du routeur a échoué. Le compte par point d'accès vient après le compte des
  liaisons indéterminées : « 0 liaison(s) indéterminée(s) · Box 1 · Répéteur 1 · 1 à confirmer ».
- **Flux live**, focus d'une pièce (`#flows/lanN`) : la seconde ligne d'un objet devient « Wi-Fi répéteur · 30 Mo/s » ou « Wi-Fi box · … » ;
  la tuile « Filaire / Wi-Fi » affiche par exemple « 2 / 9 » avec, dessous, « Box 3 · Répéteur 5 · 1 à confirmer » ; la liste « Appareils »
  écrit « Wi-Fi répéteur · 12 ms » ou « Wi-Fi · point d'accès à confirmer · … ». Un groupe (« Prises ×3 ») garde sa seconde ligne d'avant.
  Sur la scène, un appareil « à confirmer » n'affiche que « Wi-Fi ».
- Le collecteur figure dans la page **Diagnostics** (groupe « Journal » du menu), section « Santé des collecteurs », sous « Routeur : point d'accès
  Wi-Fi des appareils (60 s) ». Sa pastille y dit « erreur » (avec la phrase d'erreur dessous) quand le routeur n'a pas pu être relu, et
  « non configuré » tant que `router.json` n'existe pas.
- Sans routeur, avec un jeu d'exemple : `http://127.0.0.1:7070/ancien/?demo=calme#flows/lan4` montre le Salon avec des appareils sur la box, sur le
  répéteur et « à confirmer ».

### Ce que ça montre

- **Qui est qui.** Dans la liste du routeur, le nœud dont l'adresse MAC est celle du routeur s'appelle « Box » ; les autres sont « Répéteur » (s'il y en a
  plusieurs : « Répéteur 1 », « Répéteur 2 », dans l'ordre des adresses MAC). Si aucun nœud ne correspond à l'adresse du routeur, on ne devine pas :
  ils s'appellent « Point d'accès 1 », « Point d'accès 2 ».
- **Bande et signal.** Les bandes viennent d'une table fixe (« 2,4 GHz », « 5 GHz », « 6 GHz ») ; un signal hors de -100 à -1 dBm est ignoré. Aucun texte
  venu du routeur n'est affiché tel quel. Clés reconnues : `2G`, `5G`, `5G1`, `6G`…, éventuellement suivies de `_1`, `_2`… (relevé sur la box :
  `2G_1`, `5G_1`, `5G1_1`, sans doute un second réseau, invité ou objets connectés) ; ce numéro n'est pas affiché. Toute autre clé : appareil
  rattaché à son nœud, sans bande. Le signal n'apparaît que dans la fiche de « Réseau local », jamais sur la scène.
- **Source de la liaison.** Quand le relevé est en service, il passe juste après le réglage manuel : un client rangé dans une bande est « Wi-Fi », un
  client filaire du nœud est « Ethernet ». Ordre complet : manuel > routeur > interface locale > indices.
- **Wi-Fi avant filaire.** Un appareil présent à la fois dans une bande Wi-Fi d'un nœud et dans les clients filaires d'un autre (itinérance, branchement
  récent) est rangé en Wi-Fi sur le nœud où sa bande est lue ; le filaire ne l'emporte que s'il n'apparaît dans aucune bande.
- **Prudence.** Routeur configuré mais injoignable, relevé de plus de 3 minutes (180 s), ou appareil en Wi-Fi absent du relevé : « point d'accès à
  confirmer », jamais l'ancien nœud. Routeur non configuré : affichage d'avant (« Wi-Fi » seul), sans « à confirmer » partout. Un appareil
  filaire n'affiche rien de plus, et un appareil hors ligne non plus (la fiche dit déjà « hors ligne »).
- **Erreurs publiées** (`slow.wifi.error`, visibles dans Diagnostics, « Santé des collecteurs », ligne « wifi », ou par le `curl` de « Vérifier ») : « routeur injoignable », « liste des clients illisible (AiMesh
  désactivé ?) », « clé SSH du routeur absente : créez ~/.ssh/infradash_router (voir README) », ou une phrase commençant par « fichier de réglage du
  routeur » si `router.json` est incorrect.

### Mise en service

À faire une fois, sur le homelab (`jeff@192.168.2.4`) puis dans l'interface du routeur. La clé ne doit **jamais** être posée sans sa
restriction : elle ouvre uniquement la commande fixe ci-dessus, avec `no-port-forwarding` et `no-pty`. Une clé sans `command="…"` donnerait
un accès d'administration complet au routeur. L'ordre compte : le serveur ne se sert de la clé qu'une fois `router.json` créé, donc le fichier
de réglage vient en dernier, après la preuve de la restriction.

1. Créer la clé dédiée, sans phrase de passe :

```bash
ssh-keygen -t ed25519 -N "" -C infradash-routeur -f ~/.ssh/infradash_router
```

2. Afficher la ligne à coller dans le routeur :

```bash
printf 'command="cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr",no-port-forwarding,no-pty %s\n' "$(cat ~/.ssh/infradash_router.pub)"
```

Colle la ligne affichée, **sur une nouvelle ligne**, dans l'interface du routeur (Administration → Système → Service, « Clés autorisées »).
Si le champ contient déjà des clés, **ne les modifie pas et ne les efface pas** (il peut aussi être vide). Si l'interface refuse ou retire le préfixe `command="…"`, **retire tout de
suite cette clé et n'utilise pas la fonction** (voir « Pièges »). Vérifie aussi, dans la même interface, que l'accès SSH est limité au réseau
local (« LAN only »).

3. Preuve de la restriction (remplace `ADMIN` par le compte administrateur du routeur ; le port est 2211 par défaut). Cette commande enregistre aussi
   la clé d'hôte du routeur dans le `~/.ssh/known_hosts` du serveur. `-o BatchMode=yes` est nécessaire : sans lui, si la clé n'est pas acceptée,
   ssh se rabat sur une demande de mot de passe, et une connexion par mot de passe afficherait « restriction-absente », une fausse alerte.

```bash
ssh -i ~/.ssh/infradash_router -p 2211 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new ADMIN@192.168.2.1 'echo restriction-absente' | head -c 300
```

Attendu : le début du JSON de la liste des clients, **jamais** `restriction-absente`. Si ce mot s'affiche, la restriction n'est pas appliquée :
retire la clé dans l'interface du routeur tout de suite. Ne passe à l'étape suivante qu'une fois la restriction prouvée.

4. Créer le fichier de réglage (remplace `ADMIN` par le même compte ; ajoute `"port": …` si le port diffère de 2211) :

```bash
mkdir -p ~/.config/infradash && printf '{"user": "ADMIN"}\n' > ~/.config/infradash/router.json && chmod 600 ~/.config/infradash/router.json
```

5. Une fois le code à jour (voir « Vérifier »), le relevé démarre dans la minute qui suit la création de `router.json`, sans redémarrage.

### Vérifier

Avant le `git pull`, note le commit en place (utile pour le retour arrière) :

```bash
git -C ~/infra-dashboard rev-parse --short HEAD
```

```bash
cd ~/infra-dashboard && git pull origin claude/clever-turing-fofzeh
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Attends une minute, puis l'état du collecteur et les points d'accès connus :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; w=(json.load(sys.stdin).get("slow") or {}).get("wifi") or {}; print(w.get("status"), repr(w.get("error")), w.get("nodes"))'
```

Attendu : `ok '' [{'label': 'Box', 'wifi': …, 'wired': …}, {'label': 'Répéteur', …}]`. `off` veut dire que `router.json` n'existe pas ; `error`
s'accompagne de la phrase d'erreur (voir « Pièges »). Dans l'interface (Diagnostics, « Santé des collecteurs »), la ligne « wifi » dit « non
configuré » dans le premier cas et « erreur », avec la même phrase, dans le second.

```bash
curl -fsS http://127.0.0.1:7070/api/lan/inventory | python3 -c 'import json,sys,collections; d=json.load(sys.stdin).get("devices") or []; print(collections.Counter(((x.get("ap") or {}).get("node", "-"), (x.get("ap") or {}).get("band")) for x in d if x.get("alive")))'
```

Attendu : des comptes par nœud et bande (`'-'` : appareil sans `ap`, par exemple filaire ; `None` comme nœud : « à confirmer »). Tests sans réseau :

```bash
python3 -I tools/test-wifi.py
```

### Retour arrière

Retire la ligne de la clé dans l'interface du routeur (Administration → Système → Service, « Clés autorisées »), puis supprime le fichier de
réglage :

```bash
rm ~/.config/infradash/router.json
```

Au passage suivant du collecteur, l'état redevient `off` et l'affichage revient à « Wi-Fi » seul. La clé privée `~/.ssh/infradash_router` peut
rester ou être supprimée ; elle n'ouvre plus rien. Pour revenir aussi au code d'avant, utilise le commit noté dans « Vérifier » avant le `git pull` : `git reset --hard <commit noté>`, comme pour les lots précédents.

### Pièges

- **L'interface du routeur refuse ou retire `command="…"`** : retire la clé aussitôt, ne l'utilise pas, ne pose **jamais** la clé sans cette restriction
  (elle serait une clé d'administration), et ne l'ajoute pas par un autre chemin. Ne pas utiliser la fonction, et en reparler dans une session Claude Code sur ce dépôt.
- **La clé porte `command="…"`, `no-port-forwarding` et `no-pty`** : recopie la ligne affichée à l'étape 2 en entier, sur sa propre ligne, sans
  modifier ni supprimer les clés déjà là, s'il y en a.
- **Routeur ou firmware sans `/tmp/clientlist.json`** (AiMesh désactivé, autre modèle) : l'erreur est « liste des clients illisible (AiMesh
  désactivé ?) » et les appareils restent « point d'accès à confirmer ».
- **Adresse MAC du routeur qui ne correspond à aucun nœud** : les nœuds s'appellent « Point d'accès 1 » et « Point d'accès 2 » au lieu de « Box » et
  « Répéteur ». Compare toi-même les deux derniers octets des adresses affichées par cette commande (même clé et mêmes options que la preuve ;
  elle n'affiche que des adresses masquées, en minuscules) : les nœuds, puis le routeur.

```bash
ssh -T -i ~/.ssh/infradash_router -p 2211 -o IdentitiesOnly=yes -o BatchMode=yes "$(python3 -c 'import json,os;print(json.load(open(os.path.expanduser("~/.config/infradash/router.json")))["user"])')@192.168.2.1" | python3 -c 'import json,sys;j,_,m=sys.stdin.read().partition("@@mac");f=lambda x:"…:"+":".join(x.strip().lower().split(":")[-2:]);print("nœuds :",*[f(k) for k in json.loads(j)]);print("routeur :",f(m))'
```

  Le compte est lu dans `~/.config/infradash/router.json` : rien à remplacer. La commande imposée par la clé s'exécute quoi qu'on
  demande : aucune commande à distance n'est donc ajoutée. « Permission denied » veut dire que le compte de `router.json` est faux.
- **Compte du routeur** : seuls des caractères simples sont acceptés dans `router.json` (32 au plus, sans espace, sans `@`, sans tiret en tête).
  Un fichier incorrect donne l'erreur « fichier de réglage du routeur … » et aucun SSH n'est lancé.
- **Clé d'hôte** : rien à faire de plus. Le serveur enregistre lui-même la clé d'hôte du routeur à la première connexion
  (`StrictHostKeyChecking=accept-new`), comme la commande de preuve de l'étape 3.
- **Session cloud** : le routeur y est injoignable, donc « non configuré » (sans `router.json`) ou « à confirmer ». C'est attendu.

### Ce que la fonction ne fait pas

- **Elle ne garde aucun historique du signal** et n'écrit rien dans VictoriaMetrics.
- **Aucune alerte** du type « appareil sur le répéteur ».
- **Les appareils filaires branchés sur le répéteur** ne sont pas dessinés comme tels sur la scène.
- **Elle ne force aucun changement de point d'accès** : elle lit, elle ne règle rien sur le routeur.
- **Elle n'affiche pas le débit de liaison (PHY)**, seulement la bande et le signal quand le routeur les donne.
- **Elle ne lit pas l'interface web du routeur** (pas de mot de passe stocké) et n'exécute rien d'autre que la commande fixe.

## Widget iPhone (2026-12-16)

`GET /api/widget` (`infradash/widget.py`) : résumé de moins de 4 Ko pour un widget d'écran d'accueil. Machines, alertes critiques, failles
urgentes, appareils inconnus du réseau, dernier téléchargement. Lecture seule, aucune machine interrogée, aucune règle nouvelle : pannes et
failles viennent du centre d'alertes, donc **une alerte acquittée dans InfraDash disparaît aussi du widget**. Un PC éteint est normal, pas en
panne. Les adresses de `tempo-pi` et du PC sont dans `config.WIDGET_IPS`.

### HTTPS par Tailscale

Un widget iOS n'appelle que du HTTPS. `tailscale serve` termine le HTTPS avec un vrai certificat, pour le tailnet seulement, et relaie vers
InfraDash. Toute l'interface devient joignable à cette adresse, comme elle l'est déjà sur `http://<ip tailscale>:7070` : un toucher sur le
widget ouvre ainsi la bonne page.

```bash
sudo tailscale serve status        # à lire d'abord : ne pas écraser un partage existant sur le port 443
```

```bash
sudo tailscale serve --bg 7070
```

```bash
curl -fsS https://homelab-netnode.<tailnet>.ts.net/api/widget | python3 -m json.tool
```

- **Ne jamais utiliser `tailscale funnel`** : il publierait InfraDash sur Internet.
- Par cette adresse, le journal d'audit voit `127.0.0.1` (le relais local) au lieu de l'IP Tailscale de l'appareil.
- Retour arrière : `sudo tailscale serve --https=443 off`.

### Dernier téléchargement (facultatif)

`infradash/media.py` lit l'historique de Sonarr et Radarr toutes les 5 min (GET seulement). Sans `~/.config/infradash/arr.json`, la fonction
est éteinte. Ce script lit les clés API dans les `config.xml` du NAS, les essaie et crée le fichier (mode 600), sans jamais les afficher :

```bash
python3 -I tools/arr-setup.py
```

Port différent de celui par défaut : `--sonarr http://192.168.2.3:8990`. À la main, le format est :

```json
{"sonarr": {"url": "http://192.168.2.3:8989", "key": "…"}, "radarr": {"url": "http://192.168.2.3:7878", "key": "…"}}
```

Pris en compte au passage suivant, sans redémarrage.

### Appareils inconnus

Un appareil compte comme inconnu tant que sa fiche n'a jamais été modifiée dans « Réseau local ». Le nommer, le classer ou le marquer « de
confiance » le retire du widget.

### Tests

```bash
python3 -I tools/test-widget.py
```

## Switch : ports, débits et câblage réel (2026-12-21)

« Réseau local » montre maintenant le **switch D-Link DGS-1100-16** (`192.168.2.2`) : ses 16 ports, leur rôle, leurs débits et leurs erreurs, et la
fiche de chaque appareil dit sur quel port il est branché. Le serveur interroge le switch en **SNMP v2c, en lecture seule** (UDP 161,
`infradash/snmp.py` et `infradash/switch.py`) : seules les requêtes GetRequest et GetNextRequest existent dans le code, aucune requête d'écriture
ne peut être fabriquée. L'hôte est fixe (entrée « switch » de `KNOWN_IPS`) et ne se règle pas. Le relevé utilise la table de base `ifTable`
(compteurs 32 bits) et la table MAC du switch, qui revient dans le désordre. Le répéteur est branché sur le **port 15**, le routeur sur le
**port 2**. Toutes les 15 s les débits, l'état des liens et les erreurs sont relus ; les noms des ports et la table MAC le sont une passe sur quatre
(toutes les 60 s). **Aucune route HTTP nouvelle** (l'état voyage dans `/api/state`, clé `slow.switch`, et chaque appareil de `/api/lan/inventory`
gagne un champ `sw`), rien dans VictoriaMetrics, aucune dépendance, aucun outil externe.

### Où le voir

- **Réseau local** (`#lan`), carte « Switch » : 16 tuiles en deux rangées (ports impairs en haut, pairs en bas), avec le libellé, la vitesse et les débits
  de chaque port ; un clic déplie le détail du port. L'en-tête donne le débit total « traversant le switch ». Le navigateur applique lui-même la péremption :
  relevé de plus de 45 s, débits et total « à confirmer » ; de plus de 180 s, « injoignable depuis HH:MM » et carte grisée (le serveur peut rester une minute
  sans publier quand le switch perd des réponses). Une erreur de réglage (« communauté illisible… ») s'affiche telle quelle, pas comme « injoignable ».
- **Réseau local**, fiche d'un appareil, sous « Point d'accès » : la ligne « Switch ». Appareil seul sur son port : « Switch : port 16 · 1 Gb/s · reçu
  1,2 Mb/s · émis 2,6 Mb/s ». Port partagé : « Switch : port 8, avec 2 autres appareils (petit switch ou point d'accès en aval ?) ». Appareil vu
  derrière le routeur ou le répéteur : « Switch : derrière le port 2 (routeur) » ou « (répéteur) ». La ligne « Débit NetScan » garde son port, suivi de
  « (NetScan) » seulement tant que le switch ne donne pas le sien (sinon seule la ligne « Switch » donne le port). Sur la ligne « Switch », survoler les débits
  rappelle « vu du switch : reçu = envoyé par l'appareil ».
- **Diagnostics** (`#insights`, « Santé des collecteurs »), ligne « switch » : « Switch : ports, débits et table MAC (15 s) », avec « non configuré » tant que
  `switch.json` n'existe pas, ou « erreur » et la phrase d'erreur.
- Sans switch, avec un jeu d'exemple : `http://127.0.0.1:7070/ancien/?demo=calme#lan` ou `?demo=sature`.

### Ce que ça montre

- **Rôles des ports.** « Routeur » (port du routeur), « Répéteur » (port du répéteur), le nom de l'appareil quand un seul est connu, « Silencieux » (lien
  établi, aucune adresse vue), « Inconnu » (adresse sans appareil dans l'inventaire), « Éteint » (pas de lien).
- **Derrière le port.** Un appareil dont l'adresse est vue sur le port du routeur ou du répéteur n'est pas branché là : il est « derrière » ce port.
  Seule l'adresse qui donne son rôle au port a le lien « direct ». Un port qui voit plusieurs adresses n'est jamais « direct » : il est « partagé ».
- **Débits.** Calculés entre deux relevés réussis, plafonnés à la vitesse du port × 1,05 : au-delà, la valeur est écartée.
- **Erreurs.** Erreurs de réception comptées entre deux relevés réussis, cumulées sur la dernière heure. Dès 10 nouvelles erreurs sur l'heure, un
  évènement « Port N : X nouvelles erreurs en réception sur la dernière heure (câble ?) » est écrit au journal (au plus un par heure et par port).
- **« à confirmer ».** Un relevé de plus de 45 s : débits « à confirmer ». De plus de 180 s : « Switch injoignable » (et « Switch de nouveau
  joignable » au retour). Un débit inconnu n'est jamais affiché 0. Après un redémarrage du switch, les débits et les erreurs de ce relevé sont écartés.
  Table MAC non lue en entier : « table MAC incomplète ».
- **Erreurs publiées** (`slow.switch.error`) : « communauté illisible dans switch.json », « switch injoignable (aucune réponse SNMP) », « relevé du
  switch incomplet (noms des ports ou table MAC) ». La communauté n'y figure jamais.

### Mise en service

À faire une fois : d'abord dans l'interface web du switch, puis sur le homelab (`jeff@192.168.2.4`).

1. Dans l'interface du switch : **Management → SNMP → SNMP Global Settings**, activer SNMP ; créer une communauté **en lecture seule** (Read Only), avec un
   nom de ton choix (de 1 à 64 caractères imprimables, sans espace) ; **supprimer la communauté « private »**, en lecture-écriture, laissée par défaut.
   Puis **Save → Save Configuration** : sur ce D-Link, « Apply » seul ne conserve rien après un redémarrage.
2. Sur le homelab, écrire le fichier de réglage en mode 600 (`umask` ne change pas les droits d'un fichier qui existe déjà : le `chmod 600` final s'en charge). La commande te demande la communauté sans l'afficher ; elle ne passe ni par l'écran,
   ni par l'historique du shell, ni par la ligne de commande d'un processus (`printf` est interne au shell ; `python3` lit la valeur sur son entrée standard) :

```bash
( umask 077; mkdir -p ~/.config/infradash; IFS= read -rs -p "Communauté SNMP en lecture seule : " c; echo; printf '%s' "$c" | python3 -c 'import json,sys; print(json.dumps({"community": sys.stdin.read()}))' > ~/.config/infradash/switch.json; chmod 600 ~/.config/infradash/switch.json; unset c )
```

3. Contrôler les droits, sans afficher le contenu :

```bash
stat -c '%a %n' ~/.config/infradash/switch.json
```

Attendu : un résultat qui commence par `600`.

4. Une fois le code à jour (voir « Vérifier »), le relevé démarre à la passe suivante, sans redémarrage. Le fichier est relu à **chaque passe** :
   changer de communauté se fait en refaisant l'étape 2, toujours sans redémarrage.

### Vérifier

Avant le `git pull`, note le commit en place (utile pour le retour arrière) :

```bash
git -C ~/infra-dashboard rev-parse --short HEAD
```

```bash
cd ~/infra-dashboard && git pull origin <branche>
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Attendre une minute, puis lire l'état du switch (statut, modèle, puis numéro, lien, rôle et libellé de chaque port ; aucune adresse MAC n'est affichée) :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; s=(json.load(sys.stdin).get("slow") or {}).get("switch") or {}; print(s.get("status"), s.get("model"), s.get("error")); [print(p.get("n"), p.get("up"), p.get("role"), p.get("label")) for p in s.get("ports") or []]'
```

Attendu : `ok` puis le modèle et une erreur vide (`error` vaut `""`, ce qui n'affiche rien après le modèle), puis 16 lignes ; le port 2 a le rôle `routeur`
et le port 15 le rôle `répéteur` — ce dernier seulement une fois le relevé du routeur (`router.json`) lu au moins une fois : sans lui, InfraDash ne connaît pas
l'adresse du répéteur et le port 15 reste « Inconnu » ou « appareils ». `off` veut dire que `switch.json` n'existe pas ; `error` s'accompagne de la phrase d'erreur (voir « Pièges »).

```bash
curl -fsS http://127.0.0.1:7070/api/lan/inventory | python3 -c 'import json,sys; d=json.load(sys.stdin).get("devices") or []; [print(x.get("name"), x.get("sw")) for x in [y for y in d if y.get("sw")][:12]]'
```

Attendu : des lignes « nom {'port': 16, 'role': 'direct', 'others': 0} » ; les appareils que le switch ne voit pas n'ont pas de `sw` et ne sont pas listés. Tests sans réseau :

```bash
python3 -I tools/test-switch.py
```

### Retour arrière

Supprime le fichier de réglage :

```bash
rm ~/.config/infradash/switch.json
```

À la passe suivante, l'état redevient `off`, la carte « Switch » disparaît et les fiches ne montrent plus que « port switch X (NetScan) ». Si tu veux
aussi fermer l'accès, désactive SNMP dans l'interface du switch (Management → SNMP → SNMP Global Settings, puis Save → Save Configuration). Pour revenir
au code d'avant, utilise le commit noté dans « Vérifier » avant le `git pull` : `git reset --hard <commit noté>`, comme pour les lots précédents.

### Pièges

- **Compteurs 32 bits.** La table de base `ifTable` n'a pas de compteurs 64 bits : un tour complet prend 34,4 s à 1 Gb/s. Le débit est refusé (« à confirmer »)
  dès qu'un tour complet est possible entre deux relevés (au-delà de 32,7 s à 1 Gb/s, plus tard sur un port plus lent), en plus du plafond de vitesse : un relevé
  raté garde donc son débit, deux relevés ratés de suite le rendent « à confirmer ». Un « Clear counters » sur le switch (compteur d'erreurs qui baisse) n'est
  pas compté comme des erreurs : la référence est reprise sans évènement.
- **Table MAC dans le désordre.** Le switch rend ses entrées sans ordre ; le parcours le tolère et s'arrête sur une entrée répétée (table « incomplète »). Les entrées
  abîmées sont ignorées, le reste est gardé.
- **Communauté jamais collée dans un message.** Ne la mets ni dans une conversation, ni dans un ticket, ni dans une commande tapée en clair. Elle n'est saisie que
  par la commande de « Mise en service », et InfraDash ne l'écrit ni dans l'état, ni dans le journal, ni dans une erreur.
- **« communauté illisible dans switch.json ».** Refaire l'étape 2 : 1 à 64 caractères imprimables, sans espace.
- **Le répéteur est sur le port 15** (et le routeur sur le port 2) : les appareils du Wi-Fi du répéteur apparaissent « derrière le port 15 », pas sur un port à eux.
- **Session cloud** : le switch y est injoignable, donc « non configuré » (sans `switch.json`) ou « injoignable ». C'est attendu.

### Ce que la fonction ne fait pas

- **Elle n'écrit rien sur le switch** : pas de requête d'écriture, pas de réglage de port, de VLAN ou de mot de passe.
- **Elle ne garde aucun historique** et n'écrit rien dans VictoriaMetrics.
- **Elle ne relève que ce switch**, à l'adresse fixe `192.168.2.2` ; aucun autre équipement SNMP.
- **Aucune alerte** hors le journal des erreurs de réception et de la perte du switch.
- **Elle ne dessine pas le câblage derrière un petit switch ou un point d'accès** : elle dit seulement que le port est partagé.

Le dessin du switch dans « Flux live » (lot B) est décrit dans la section suivante, « Flux live : le câblage réel du switch ».

## Flux live : le câblage réel du switch (2026-12-21)

« Flux live » ne dessine plus des liaisons logiques (le routeur relié à chaque serveur, une ligne droite Homelab ⇄ NAS) mais **ton vrai réseau** :
Internet, le routeur, le **Switch** D-Link entre le routeur et les serveurs, le **Répéteur**, puis les pièces reliées par leurs vrais chemins. Chaque
câble porte le débit que le switch mesure, et les conversations suivent le chemin physique (Homelab → Switch → Routeur → NAS). Dans la même
livraison, **« Home Assistant » désigne partout le boîtier `192.168.2.243`**, plus la VM du NAS. **Aucune route HTTP nouvelle**, aucune commande
nouvelle, aucun accès réseau nouveau : la carte n'utilise que les relevés déjà faits (switch du lot A, routeur du lot Wi-Fi, inventaire). Le calcul
des règles de câblage est dans `infradash/cablage.py` (fonctions pures, sans machine contactée), la carte dans `infradash/flowmap.py`.

### Où le voir

- **Flux live** (`#flows`) : le nouveau plan en vue d'ensemble.
- **Focus** : `#flows/switch` (les conversations qui traversent le switch, « en transit », et la liste des ports), `#flows/repeater`, `#flows/lan3`
  (une pièce : ses câbles arrivent comme points d'arrivée), plus les liens d'avant (`#flows/homelab`, `#flows/nas`, `#flows/clawhost`, `#flows/ha`).
- Sans machine, avec un jeu d'exemple (chiffres générés par le code, aucune machine contactée) :
  `http://127.0.0.1:7070/ancien/?demo=calme#flows/switch`, `?demo=calme#flows/repeater`, `?demo=calme#flows/lan3` et `?demo=sature#flows`.

### Ce que ça montre

- **Le squelette est fixe** (écrit dans le code) : Internet–Routeur, Routeur–NAS, Routeur–Switch, Switch–Homelab, Switch–clawhost, Switch–Home Assistant,
  Switch–Répéteur. Les numéros de port et les débits viennent du switch ; si tu recâbles un serveur, il faut retoucher le code. Les arcs Tailscale
  (Homelab–VPS, Homelab–mobiles) restent des arcs logiques.
- **Les câbles arrivent dans les pièces.** Une pièce reçoit un câble par chemin réellement utilisé par au moins un de ses appareils : un port du
  switch (`switch-lan3`, étiqueté « port 16 », ou « ports 8 · 13 » si deux ports la desservent), le « Wi-Fi de la box » (`box-lan3`) ou le « Wi-Fi du
  répéteur » (`repeater-lan3`). Les câbles ne clignotent pas : ils sont l'ensemble des chemins mémorisés pour **tous** les appareils de la pièce,
  présents ou non. Une pièce dont aucun appareil n'a de chemin connu a un seul câble tireté, « chemin à confirmer ». Un port dont aucun appareil
  n'est dans l'inventaire (le port 1) n'a pas de câble : il reste visible par son voyant et dans le focus Switch.
- **Comment un appareil est rattaché.** Dans l'ordre : son port sur le switch (lien direct ou partagé), le port du répéteur, son point d'accès
  Wi-Fi relevé sur le routeur, le port du routeur (tout ce qui est derrière lui), puis le champ « point d'accès » de l'inventaire. Les clients « filaires »
  du routeur sont ignorés (le routeur y range tout ce qui est derrière ses ports, switch compris). Le relevé du switch n'est utilisé que s'il est frais
  (45 s au plus) **et** qu'un port a déjà le rôle « routeur » ; sinon il est ignoré pour ce tour.
- **Mesures.** Le switch donne des Mb/s, la carte travaille en octets/s (× 125 000). `box-switch` : port du routeur ; `switch-ha` : port où se trouve Home
  Assistant ; `switch-repeater` : port du répéteur ; `switch-clawhost` : port du switch quand il est frais (sinon l'estimation d'avant) ;
  `switch-homelab` et `box-nas` : les cartes réseau des machines, comme avant ; `switch-lanN` : le port de la pièce, **seulement** si un seul port la
  dessert et que tous les appareils vus sur ce port sont dans cette pièce. Le Wi-Fi n'a aucun compteur : `box-lanN` et `repeater-lanN` sont « non mesuré ».
  Vitesse de port inconnue : 1 Gb/s. Seuils de charge inchangés.
- **« non attribué ».** Sur chaque câble mesuré, et dans chaque sens, le brin gris est ce que le switch compte en plus des conversations connues
  (jamais négatif). Sur les câbles des serveurs, c'est le « non attribué » d'avant (une seule valeur). Un câble non mesuré n'a pas de brin gris.
- **Voyants du Switch.** 16 voyants : allumé = port actif. **Tous gris dès que le relevé n'est pas frais** (switch non configuré, ou relevé de plus de
  45 s) : un relevé ancien ne dit plus quel port est actif.
- **Mise en page.** clawhost et Home Assistant sont sous le Switch, à côté du Homelab ; Home Assistant est presque au niveau du Switch. Dans le focus d'une
  pièce, les étiquettes de câble sont sous chaque appareil qui arrive, en escalier.
- **Chemins.** Homelab → NAS : Homelab, Switch, Routeur, NAS ; NAS → Internet : NAS, Routeur, Internet ; Homelab ⇄ clawhost : Homelab, Switch, clawhost ;
  NAS → un appareil du Wi-Fi du répéteur : NAS, Routeur, Switch, Répéteur, la pièce. Au survol, un nœud garde vifs les câbles des conversations qui le touchent.
- **États dégradés.** Switch muet : le squelette reste dessiné, ses câbles mesurés par le switch passent « à confirmer » (jamais 0), les chemins mémorisés
  restent. Routeur non configuré : voir « Pièges ».

### Home Assistant : le boîtier

- **Adresse.** `KNOWN_IPS` reconnaît `192.168.2.243` comme « Home Assistant » ; l'entrée de l'ancienne VM (`192.168.2.240`) est retirée. La
  reconnaissance se fait par l'adresse, jamais par le nom : l'inventaire a deux fiches « Homeassistant » (deux MAC) sur cette adresse, aucune ne
  tombe dans une pièce.
- **Veille.** `INFRADASH_HA_URL` vaut par défaut `http://192.168.2.243:8123` ; la sonde lit `/manifest.json` (sans jeton). La règle « VM arrêtée
  (`virsh list`) » a disparu : Home Assistant n'alerte qu'après **2 sondes ratées de suite** (`HA_FAILS = 2` dans `infradash/watch.py`), avec le constat
  « Home Assistant ne répond plus ». Éteindre la VM ne déclenche donc plus rien.
- **`infradash/nas.py` n'est pas modifié** : il relève toujours les VM `virsh` du NAS (panneau NAS, assistant), mais Home Assistant n'est plus lu de là.
- **« Flux sortants » ne le voit plus.** Le boîtier ne traverse plus le NAS : le suivi de connexions du NAS ne voit pas son trafic, donc Home Assistant
  sort de cette liste (perte acceptée). Le lire sur le routeur demanderait une commande nouvelle. La VM, si elle parle encore, apparaît comme un
  appareil ordinaire du réseau local. Sur la carte d'accueil, le nœud Home Assistant porte le sous-titre « boîtier ».

### Séries VictoriaMetrics

Écrites toutes les 15 s avec la carte, jamais sur une instance de test (`INFRADASH_STAGING`), jamais une valeur absente remplacée par un zéro :

- `fm_strand_bytes` : l'étiquette `track` suit le graphe physique. Les pistes des pièces sont additionnées sous le câble qui les transporte
  (`switch-lan`, `box-lan`, `repeater-lan`, toutes pièces confondues) au lieu de `homelab-lan` / `nas-lan`, et le squelette porte ses nouveaux noms
  (`box-switch`, `switch-homelab`…). Un tableau ou une requête sur les anciens noms voit la série s'arrêter le 2026-12-21. **Une conversation est
  maintenant écrite sur chaque piste de son chemin** (Homelab → NAS : `switch-homelab`, `box-switch` et `box-nas`) : additionner `fm_strand_bytes`
  entre pistes la compte plusieurs fois ; pour un total, lire une seule piste, ou `fm_total_bytes`. Le brin gris « non attribué » d'un câble mesuré
  y est écrit avec `proto="na"`.
- `fm_unattributed_bytes` : toujours le port de chaque serveur moins les conversations dessinées qui le touchent, avec trois changements à cette
  date, donc un niveau qui change : chaque sens est écrêté à 0 avant d'additionner les deux (jamais négatif) ; le homelab et le NAS gardent leur
  carte réseau, mais clawhost prend son port du switch quand le relevé est frais dans les deux sens (sinon l'estimation d'avant) ; les échanges avec le boîtier
  Home Assistant (`192.168.2.243`) sont maintenant des conversations dessinées, donc attribuées : ils ne comptent plus dans le non attribué.
- `flow_bytes{src="nas",dst="ha",proto="domotique"}` (l'interface `vnet` de l'ancienne VM, lue sur le NAS) n'est plus écrite : la série s'arrête le
  2026-12-21. Les autres `flow_bytes` sont inchangées.
- **Nouvelle** `fm_cable_bytes{cable, dir}` (`dir` = `ab` ou `ba`) : débit de chaque câble mesuré ; les câbles des pièces sont additionnés sous
  `cable="switch-lan"` (une somme partielle est écrite quand un port de pièce est inconnu).

### Vérifier

Note le commit en place (pour le retour arrière) :

```bash
git -C ~/infra-dashboard rev-parse --short HEAD
```

```bash
cd ~/infra-dashboard && git pull --ff-only origin <branche>
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

```bash
curl -fsS http://127.0.0.1:7070/api/health
```

Attendre une minute, puis lister les pistes : identifiant, ports, débits mesurés dans chaque sens (`None` : mesure à confirmer, ou câble non
mesuré), puis « chemin à confirmer » pour le câble d'une pièce dont aucun appareil n'a de chemin connu :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; [print(t["id"], t.get("ports"), (t.get("meas") or {}).get("ab"), (t.get("meas") or {}).get("ba"), "chemin à confirmer" if t.get("unsure") else "") for t in fm["tracks"]]'
```

Attendu : d'abord les 9 pistes du squelette (`internet-box` … `homelab-mobile`), puis les câbles des pièces (`switch-lan3`…). Ensuite, l'état du
switch tel que la carte le publie :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; print(json.load(sys.stdin)["flowmap"]["switch"]["state"])'
```

Attendu : `ok` (`stale` : relevé de plus de 45 s ou en erreur ; `off` : switch jamais relevé, `switch.json` absent). Ensuite, pour chaque pièce :
débit, « ≈ », appareils au chemin inconnu, débit par serveur (« Parle avec ») et accord des deux :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; [print(k, n["label"], n["rate"], "≈" if n["est"] else "", n.get("hidden"), n.get("peers"), sum((n.get("peers") or {}).values()) == n["rate"]) for k, n in fm["nodes"].items() if n["kind"] == "islet"]'
```

Attendu : `True` en fin de chaque ligne (la somme de `peers` est le débit de la pièce), et « ≈ » sur toute pièce dont `hidden` dépasse 0.
Ensuite, la veille de Home Assistant :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; s=json.load(sys.stdin)["slow"]["watch"]["ha"]; print(s.get("url"), s.get("ok"), s.get("fails"))'
```

Attendu, au moins une minute après le redémarrage (la sonde passe une fois par minute) : `http://192.168.2.243:8123`, `True`, `0`. Si l'adresse
affichée est celle de la VM, `INFRADASH_HA_URL` est encore réglé dans
`~/.config/infradash/env` : corrige-le (voir « Pièges »). Tests sans réseau :

```bash
python3 -I tools/test-cablage.py && python3 -I tools/test-flowmap.py && python3 -I tools/test-watch.py
```

Puis ouvre `#flows`, `#flows/switch` et une pièce, et regarde : les 16 voyants, les étiquettes « reçu / émis », aucun « 0 » faute de mesure.
Ouvre enfin « Flux sortants » et lis la note de couverture (carte « Visibilité ») : le boîtier Home Assistant est dans « Non vu ».

### Retour arrière

Le dernier commit d'avant ce lot est `f2031ce`. Le homelab porte une modification locale non commitée de `infradash/nas.py` et un fichier non suivi
`infradash/nas.py.avant-si` : **n'utilise jamais `git reset --hard`**, qui écraserait la première. `--keep` refuse de toucher à un fichier modifié
localement dont le contenu changerait, et laisse le reste intact :

```bash
cd ~/infra-dashboard && git reset --keep f2031ce
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"   # le watchdog cron relance le serveur sous 2 min
```

Si `--keep` refuse (un fichier du lot est aussi modifié localement), arrête-toi et dis-le : rien n'a été changé. Les séries VictoriaMetrics déjà
écrites peuvent rester : rien ne les lit encore. Après le retour arrière, la veille redevient celle d'avant (VM `virsh` + sonde) : vérifie alors
`INFRADASH_HA_URL`.

### Pièges

- **Rattachements perdus au redémarrage.** La mémoire « sur quel câble cet appareil a été vu » vit en mémoire seulement (jamais publiée, jamais sur
  disque). Après un redémarrage d'InfraDash, jusqu'au premier relevé utilisable (un relevé du switch avec un port de rôle « routeur », et le relevé
  Wi-Fi du routeur), seule une pièce dont **aucun** appareil n'a de chemin connu affiche « chemin à confirmer ». Dans une pièce qui a déjà un câble
  connu, un appareil sans rattachement n'est pas dessiné (jamais sur un câble qui n'est pas le sien) : son trafic avec les serveurs est compté dans le
  débit de la pièce, marqué « ≈ », et la fiche de la pièce affiche « 1 appareil au chemin inconnu : trafic compté, non dessiné » (ou « N appareils
  … »). Les pastilles « Parle avec » de la pièce le comptent aussi : chacune donne alors le trafic de ses appareils avec ce serveur, appareils non
  dessinés compris, marqué « ≈ » (champ `peers` du nœud de la pièce, dans le `flowmap` de `/api/state` : {serveur: octets/s}, dont la somme est
  le débit de la pièce). **C'est permanent pour un appareil filaire sans `switch.json`** (branché sur le routeur ou sur le switch) : le routeur
  range parmi ses clients « filaires » tout ce qui est derrière ses ports, ce renseignement est donc ignoré, et seul le switch dirait où il est
  branché.
- **« Wi-Fi de la box » couvre aussi les ports du routeur.** Avec `switch.json`, un appareil branché directement sur un port du routeur est vu par le
  switch sur son port de rôle « routeur » : il est rattaché à la box, et son câble (`box-lanN`) s'appelle « Wi-Fi de la box » même s'il n'a pas de Wi-Fi.
- **Routeur non configuré (`router.json` absent) et port 15.** Sans la liste des nœuds du routeur, le port 15 reste un port d'« appareils » : ses
  appareils sont dessinés sur le switch (port 15), ce qui est vrai de ce qu'on sait, et `switch-repeater` est « à confirmer ». Aucun numéro de port n'est écrit dans le code.
- **`INFRADASH_HA_URL` l'emporte.** S'il est réglé dans `~/.config/infradash/env`, il prime sur la valeur par défaut : vérifie qu'il ne pointe pas sur la VM
  (`192.168.2.240`), sinon la veille sonde une machine abandonnée et alerte à tort.
- **Sens « reçu / émis ».** Sur le dessin, « reçu » et « émis » sont ceux de l'appareil en aval du câble : `switch-homelab`, « reçu » = reçu par le
  homelab ; `box-switch`, « reçu » = reçu par le switch (port 2). Dans la liste des ports du focus Switch, c'est comme la carte du lot A : « vu du
  switch : reçu = envoyé par l'appareil ».
- **Deux unités pour la même mesure.** « Flux live » donne des octets/s (ko/s, Mo/s) ; la carte Switch de « Réseau local » des bits/s (Mb/s).
  Divise les Mb/s par 8 pour comparer.
- **Voyants gris ≠ ports éteints.** Gris veut dire « relevé pas frais », pas « aucun lien ».
- **Port partagé avec une adresse inconnue** (le port 1) : le câble de la pièce n'est pas mesuré et aucun brin gris n'est dessiné.
- **Session cloud** : seul le jeu `?demo=` montre le switch ; le reste est vide, c'est attendu.

### Ce que la fonction ne fait pas

- **Pas de frise des 24 h** : seules les séries sont enregistrées, pour qu'elle les retrouve plus tard.
- **Pas de dessin du petit switch de la salle de cinéma** : son port reste un port partagé. Pour qu'il devienne un câble mesuré, donne la pièce
  « Salle ciné » à l'ampli, à la Shield et à la caméra du port 8 dans l'inventaire.
- **Un seul Répéteur dessiné** : tous les nœuds AiMesh autres que la box sont « le Répéteur ».
- **Pas de trafic sortant du boîtier Home Assistant** (voir plus haut).
- **Rien n'est écrit sur le switch ni sur le routeur** : aucune commande nouvelle.

## Jours rouges Tempo : arrêt prévu ou panne ? (2026-12-30)

Les jours rouges, `tempo-pi` éteint le NAS et clawhost à 05:30 et les rallume à 22:00. InfraDash ne le savait pas : il annonçait
une panne et, comme Nginx Proxy Manager est sur le NAS, proposait de supprimer des domaines « orphelins » qui ne l'étaient pas.

`infradash/tempo.py` lit toutes les 2 minutes `http://192.168.2.6:8099/api/status` (un seul GET, aucune action) et croise la
réponse avec les machines muettes :

| Ce que dit tempo-pi | InfraDash affiche |
|---|---|
| il a éteint la machine, rallumage pas encore dû | information « arrêt prévu, rallumage à 22:00 », ni alerte ni pénalité |
| extinction en cours (05:30 à 06:00, jour rouge non annulé) | information « extinction en cours » |
| il ne l'a pas éteinte (jour bleu ou blanc, extinction annulée…) | alerte |
| toujours muette à 22:45, ou 15 min après la fin du rallumage | alerte |
| pas de réponse, ou relevé de plus de 15 min | alerte avec « cause à confirmer », jamais « normal » |

**Conseils en pause.** Tant qu'une machine est muette, que l'array du NAS est arrêté, ou pendant les 15 minutes qui suivent son
retour, ses conseils sont mis en pause dans « À faire » et leurs alertes gelées : ni affichées comme neuves, ni « résolues ». Les
constats relevés à travers le NAS (domaines publics, liens Homepage, Home Assistant) suivent la même règle. Cela vaut aussi pour
une vraie panne.

**Après le rallumage**, si l'array est encore arrêté au bout de 2 minutes, une ligne demande de saisir la passphrase.

**Réglage.** Aucun si la page de tempo-pi est sans mot de passe. Sinon, sur le homelab, créer le fichier avec `vi` (mode 600) :

```bash
install -m 600 /dev/null ~/.config/infradash/tempo.json && vi ~/.config/infradash/tempo.json
# contenu : {"user": "…", "password": "…"}   (WEB_USER et WEB_PASSWORD de /etc/tempo-power/secrets.env sur tempo-pi)
```

**Vérifier** : `curl -s http://127.0.0.1:7070/api/state | jq '.derived.tempo'` doit donner `"ok": true` et la couleur du jour.

**Limites** : le PC n'est pas concerné (un PC éteint n'a jamais été une panne ici). Les heures 05:30 et 22:00 sont celles du cron de
tempo-pi : si elles changent là-bas, les changer aussi en tête de `tempo.py`. Tests : `python3 -I tools/test-tempo.py`.

## CVE OpenSSH : ce que la distribution a déjà corrigé (2026-12-31)

NetScan ne connaît que le numéro amont (« OpenSSH 10.2 »). Ubuntu et Debian corrigent les failles sans changer ce numéro : seule la
révision du paquet bouge. Une machine à jour gardait donc une dizaine de « CVE possibles » pour toujours.

`infradash/distro.py` lit la bannière SSH de l'appareil (elle contient la révision), puis demande à OSV.dev, CVE par CVE, à partir de
quelle révision la distribution a corrigé :

| Réponse | InfraDash affiche |
|---|---|
| corrigée, et la révision installée est au moins aussi récente | CVE « écartée », avec la raison |
| contestée par OpenSSH (CVE-2023-51767, « Rowhammer ») | CVE « écartée », avec la raison |
| touchée, sans correctif installé | alerte conservée, « sans correctif … dans le paquet installé » |
| bannière sans révision, OSV.dev muet, version non reconnue | alerte conservée |

**Limites** : OpenSSH seulement, sur le port 22 ; Debian (révisions `+debNNuN`) et Ubuntu 22.04, 24.04 et 26.04. Ajouter la prochaine
LTS dans `_UBUNTU`. Le tri ne fait que retirer des CVE de la liste de NetScan : il n'en ajoute pas. L'interface de NetScan, elle, ne
change pas. La bannière est relue toutes les heures, OSV.dev toutes les 12 h. Tests : `python3 -I tools/test-distro.py`.

## Menu à 4 pages, derniers doublons de « À faire » (2026-12-31)

**Menu** (`PAGES` dans `static/js/core.js`, remplace le menu à six pages du 07/11) :

| Page | Onglets | Sous « Plus » |
|---|---|---|
| Aujourd'hui | Aujourd'hui, Planning & crons, Vulnérabilités | Diagnostics, Architecte |
| Machines | Machines, Port Docker, Stockage & montages, Sauvegardes | |
| Réseau | Flux live, Réseau local, Exposition Internet, Flux sortants | Ports |
| Historique | Journal, Notes & axes, IA & prévisions | |

Aucune vue n'est supprimée et toutes les adresses `#vue` restent valables. La vue affichée n'est jamais cachée sous « Plus ». Le badge
orange des sauvegardes en défaut passe sur « Machines ». Contrôle : `node tools/test-nav.js`.

**« À faire »** :

- un composant à traiter à la main n'apparaît plus dans deux lignes ;
- « conteneurs instables » ne nomme que ceux qui n'ont pas déjà leur ligne, et disparaît s'il n'en reste aucun ;
- deux conteneurs d'un même projet qui feraient le même saut de version majeure tiennent sur une ligne ;
- « Corriger tempo-pi » devient « Mettre à jour openssh … sur tempo-pi » ;
- mise à jour apt du homelab : le titre annonce **tous** les paquets en attente. Le 31/12, « 1 paquet Debian » avait aussi mis à jour
  Docker, containerd et Tailscale, et installé un noyau. La commande, elle, n'a pas changé.

**Immich figé** : l'étiquette étant maintenant `v3.4.3`, InfraDash proposait encore « Node.js 24.22.1 → 24.24.0 », alors que l'image publiée
contient la même version. Le serveur Immich passe désormais par le même contrôle du registre que les autres conteneurs
(« Attendre une image corrigée »), et une étiquette de version exacte ne produit plus de commande.

**FitCoach** : projet abandonné, confirmé le 2026-12-31. Sa sonde (clawhost, port 8300) et ses mentions sont retirées ; ce port sert à une autre application.

## « À faire » : un bouton par ligne (2026-12-30)

Constat : la file disait quoi corriger, mais aucune ligne ne permettait de le faire. Les corrections exécutables étaient cachées
dans Vulnérabilités et Planning.

Chaque ligne porte maintenant un bouton, choisi par `todo._boutons` :

| Bouton | Quand | Effet |
|---|---|---|
| **Lancer** | InfraDash sait exécuter la correction (élément `auto` de `maint.py`) | ouvre le panneau : contenu, durée, phrase secrète, puis « Lancer maintenant » ou « Programmer » au créneau calme proposé |
| **Prévu 01/01 01:30** | un créneau est déjà validé | ouvre Planning & crons |
| **Valider** | appareils inconnus sur le réseau | ouvre Réseau local |
| **Agir** / **Vérifier** | une action du catalogue `actions.py` s'applique | ouvre le panneau |
| **Étapes** | InfraDash ne peut pas le faire lui-même | mode opératoire et commandes à copier |

La ligne vague « Appliquer les corrections de priorité basse » est remplacée par les vraies actions, regroupées en lots comme dans
Planning. Celles qui n'ont pas de commande sont nommées dans une ligne « Traiter à la main ».

Autres lignes vagues reprises après le premier essai sur le homelab :

- nouvelles destinations : le titre nomme le flux (source → service), le bouton **Voir** ouvre Flux sortants ;
- objets connectés sur le réseau des serveurs : le titre est l'action (les isoler), classé « quand tu veux », car c'est un chantier ;
- « Rattraper les correctifs mineurs en retard » : remplacée par les lots exécutables ; un composant déjà traité par une autre ligne
  n'est pas répété, le reste est nommé machine par machine, donc mis en pause avec elle un jour rouge ;
- correction sans bouton « Lancer » : le panneau dit pourquoi (`blocked`, raison donnée par `remedy.py`, par exemple sudo non configuré).

**Version majeure cachée derrière une étiquette flottante.** Le 30/12, un lot « mise à jour de Node.js » aurait fait passer Immich de la
3.4.3 à la 4.0.1 : l'étiquette `release` pointait déjà sur la v4. `vulns._majeures` compare maintenant le premier numéro de version
installé à celui de l'image publiée (à défaut, à la dernière version GitHub). Si le numéro change, la ligne l'annonce, elle n'entre dans
aucun lot, et `remedy.py` refuse de la lancer, même pour un créneau déjà validé. Limite : une image sans version ni dépôt GitHub connu
n'est pas détectée. Tests : `python3 -I tools/test-remedy.py`.

**Aucun nouveau droit.** « Lancer » passe par la route existante `POST /api/maint/approve` : phrase secrète, grammaire de `remedy.py`,
contrôles juste avant et retour arrière inchangés. `todo.py` n'exécute rien. Tests : `python3 -I tools/test-todo.py`.

## Nouvelle interface sur /neuf/ : le socle (2026-12-31)

Première des six livraisons de la refonte (détail : `docs/superpowers/specs/2026-12-31-nouvelle-interface-design.md`). La nouvelle interface
vit **à côté** de l'actuelle, comme un déploiement bleu/vert : même serveur, mêmes données, deux façades. `/` ne change pas.

| Adresse | Ce qu'elle montre |
|---|---|
| `/neuf/` | la baie en 3D, la sphère d'état avec la note, le menu repliable, la fiche de chaque machine |
| `/neuf/?demo=calme`, `?demo=rouge`, `?demo=panne` | jeux d'exemple inventés : tout va bien, jour rouge Tempo, service en panne |
| `/neuf/?mesure=1` | compteur d'images par seconde, affiché sur place, rien n'est envoyé au serveur |
| `/neuf/?niveau=1` (à 3) | impose la finesse de la 3D, sinon elle baisse toute seule quand l'appareil ne suit pas |

**Lecture seule.** Aucun bouton n'agit dans cette livraison : pour corriger, le bouton « Voir la liste » mène à l'interface actuelle.

### Comment c'est fait

- `static/neuf/js/connexion.js` lit `/api/state`, puis suit `/api/stream`. Sans message depuis 20 s, l'écran affiche « Déconnecté »
  et l'heure du dernier état, grise les valeurs, éteint la baie, puis rouvre le flux tout seul.
- `static/neuf/js/donnees.js` traduit cet état en un `Modele` stable. **L'écran et la 3D ne lisent que ce `Modele`**, jamais l'API : c'est le
  reverse proxy de l'interface. Si l'API change, un seul fichier est à corriger, et il se teste sans machine.
- `static/neuf/js/vues.js` fabrique les pages et les fiches ; `scene.js`, `materiel.js`, `cables.js` et `effets.js` dessinent la baie.
- Pas de compilation : ce sont des modules JavaScript lus tels quels par le navigateur. Un `git pull` suffit.
- La 3D est un confort, jamais une condition. Sans WebGL (la 3D du navigateur), ou si la carte graphique lâche en route, une image fixe sans
  aucun chiffre prend sa place et tout le reste fonctionne.

### Ce que disent les couleurs

- **Rouge** : une machine muette sans explication, ou une alerte critique de service, de disque ou de machine.
- **Ambre** (titre ambre, sphère marbrée d'ambre) : à surveiller. Faille, sauvegarde ou prévision critique : rien n'est arrêté.
- **Gris** : rien de lu, ou InfraDash injoignable. « Tout tourne » n'apparaît qu'une fois les trois machines et les alertes lues : après un
  redémarrage du serveur, « Vérification en cours » reste affiché environ 70 s.
- **Éteint, prévu** : tempo-pi annonce l'arrêt. La machine est sombre dans la baie, la sphère reste calme.
- **À confirmer** : une machine vient de se taire. Le verdict de tempo-pi arrive en moins d'une minute, l'écran n'annonce pas de panne avant lui.
- **–** : valeur non lue. Une machine muette perd ses chiffres, pour ne pas montrer ceux d'hier comme s'ils étaient d'aujourd'hui.

### Vérifier après mise en service

```bash
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:7070/neuf/        # attendu : 200
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:7070/ancien/      # attendu : 200, ancienne interface
```

Puis comparer `/ancien/` et `/neuf/` côte à côte : mêmes CPU, disques et note. Enfin `/neuf/?mesure=1` sur chaque écran : 30 images par seconde ou plus.

### Retour arrière

Rien à défaire dans l'usage courant : `/` n'a pas bougé. Si le serveur lui-même pose problème :

```bash
cd ~/infra-dashboard && git checkout <commit d'avant>
kill "$(cat data/infradash.pid)"                        # le watchdog relance le serveur en 2 min au plus
curl -fsS http://127.0.0.1:7070/api/health
```

Piège : après ce retour, `git pull` ne marche plus tant que `git checkout main` n'a pas été fait.

### Monter la version de three.js

`static/vendor/three-0.188.0.min.js` est figé dans le dépôt, comme une image Docker au tag figé. `tools/vendor-three.sh` le refabrique depuis le
registre npm et vérifie les empreintes. À lancer en session cloud, jamais sur le homelab, qui n'a besoin ni de npm ni d'esbuild.

### Pièges

- **« Test descendant » et « Test montant »** viennent du dernier test de débit, pas du trafic en cours. Le trafic se lit sur les câbles.
- **`VIA_NAS` existe en deux exemplaires** (`infradash/tempo.py` et `donnees.js`) : la liste des constats à ignorer quand le NAS est éteint.
  `tools/test-neuf.mjs` échoue si l'une change sans l'autre.
- **Le nom du fichier porte la version**, et il est écrit dans chaque `import` de `static/neuf/js`. `static/vendor` reste 24 h en cache dans le
  navigateur : sous un nom sans version, l'ancien fichier serait servi après une mise à jour.
- **`/neuf` sans barre finale redirige vers `/neuf/`** : sans elle, le navigateur chercherait `css/` et `js/` à la racine.
- **Onglet au repos** : sans geste depuis 20 s, la 3D passe à 30 images par seconde au plus. Bouger la souris avant de lire le compteur.
- **Contrôle visuel en session cloud** : la 3D y est calculée par le processeur, donc 1 à 5 images par seconde. Ce chiffre ne dit rien des vrais écrans.
- **Dépôt public** : les noms d'appareils et les modèles écrits sur les façades viennent de l'API à l'exécution. Ne pas les écrire dans le code, ni
  générer `static/neuf/img/baie.jpg` avec de vraies valeurs (`node tools/visu-neuf.js --affiche` part d'un état sans chiffres).

### Contrôles

```bash
node tools/test-neuf.mjs && python3 -I tools/test-neuf.py      # traduction des données, trajets des câbles, adresses : sans machine
node tools/visu-neuf.js <dossier hors dépôt>                   # session cloud, serveur de test lancé ; SEUL="panne" pour n'en rejouer qu'une partie
```

## Corrections après la mise en service de /neuf/ (2026-12-31)

Trois écarts relevés sur le homelab le soir de la mise en service :

- **Un conteneur mis à jour plusieurs fois n'est plus « en boucle »** (`nas.container_events`, `watch.restart_loops`). Un conteneur recréé garde
  son nom mais change d'identifiant Docker. InfraDash l'écrit maintenant dans le journal comme « Conteneur recréé : x » au lieu de
  « x a redémarré », et le compte des redémarrages repart de zéro. Si le nouveau conteneur plante à son tour (3 arrêts ou redémarrages en
  30 min), l'alerte revient. Un conteneur que Docker relance lui-même garde son identifiant : il est compté comme avant.
- **Remplissage des disques dans `/neuf/`** : même calcul que la colonne « Use% » de `df`, soit utilisé / (utilisé + libre). Linux réserve environ
  5 % du disque à root. Compter cette réserve comme de la place libre rassure à tort. L'interface actuelle garde son calcul, d'où quelques
  points d'écart possibles entre les deux.
- **Home Assistant** est reconnu aussi quand l'appareil s'appelle « HAOS » (nom de son système) : son câble va au boîtier, plus au mur.

Piège : les événements « a redémarré » écrits avant cette mise à jour restent dans le journal. Une fausse alerte déjà affichée disparaît une heure
après le dernier d'entre eux, pas au redémarrage d'InfraDash.

## /neuf/ : Aujourd'hui, Machines et Historique agissent sur place (2027-01-01)

Livraisons 2, 3 et 5 de la refonte. Ces pages n'envoient plus vers l'ancienne interface : tout se lit et se lance depuis `/neuf/`.

| Page | Ce qu'on y fait |
|---|---|
| Aujourd'hui | les tâches à faire, chacune avec sa fiche : lancer maintenant, choisir un créneau, tout programmer, annuler, ranger, remettre à plus tard |
| Machines | les trois machines, les baies de disques, la recherche dans les conteneurs, les sauvegardes, les courbes dans chaque fiche |
| Historique | la note jour par jour et ce qui la fait baisser, les courbes sur 24 h, 7 j ou 30 j, les alertes à ranger, le journal |

### Ce que les boutons appellent

**Aucun nouveau droit** : ce sont les routes de l'interface actuelle (`/api/maint/approve`, `/api/maint/cancel`, `/api/actions/run`,
`/api/todo/set`, `/api/alerts/ack`, `/api/settings`), avec l'en-tête `X-InfraDash: 1`, la phrase secrète et tous les contrôles du serveur.
La liste est fermée dans `static/neuf/js/actions.js`, et `tools/test-neuf.mjs` échoue si une autre route y entre. C'est une seconde télécommande
pour le même moteur.

- La phrase secrète n'est jamais gardée : le champ est vidé après chaque envoi, réussi ou non.
- « Lancer maintenant » ouvre le suivi. Le résultat affiché est celui du serveur : « à confirmer » si la machine n'a pas pu être relue.
- Immich ne propose que ce que le serveur propose. Pas de bouton « Redémarrer » ajouté sur chaque conteneur.
- Avec `?demo=…`, les boutons répondent mais rien n'est envoyé.

### Qui fait quoi dans le code

- `travaux.js`, `parc.js`, `historique.js` : trois traducteurs (tâches et créneaux, machines, passé) appelés par `donnees.js`. Une valeur absente
  y devient `null`, puis « – » à l'écran.
- `vue-aujourdhui.js`, `vue-machines.js`, `vue-historique.js` : le texte des pages et des fiches, sans aucun appel réseau.
- `gestes.js` : le seul fichier qui relie un bouton à une route ; `courbes.js` : le seul qui lit `/api/history`, gardé 60 s en mémoire.

### Corrigé au passage

- **Courbes de clawhost** : InfraDash n'enregistrait pas son processeur, sa mémoire ni son réseau dans VictoriaMetrics (`vm.push`). L'historique
  commence donc à la mise en service de cette version, rien ne peut être reconstitué avant.
- **Alerte « redémarre en boucle » qui clignotait** (`watch.restart_loops`) : avec deux rafales de même taille, la règle gardait la plus ancienne.
  L'alerte passait « résolue » dès que celle-ci avait plus d'une heure, puis revenait au plantage suivant. Seules les rafales encore visibles
  comptent maintenant, et la plus récente l'emporte.

### Vérifier après mise en service

```bash
curl -fsS 'http://127.0.0.1:7070/api/history?key=cpu&host=clawhost&range=1h' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d["series"]), "série(s)")'   # attendu : 1, quelques minutes après le redémarrage
```

Puis dans `/neuf/` : ouvrir une tâche, lire la fiche et la fermer sans rien lancer. Retour arrière : celui de la section « le socle », rien n'est
changé dans les données ni dans les réglages.

## La nouvelle interface devient la page d'accueil (2027-01-01)

Livraisons 4 et 6 de la refonte. Plus aucun bouton ni lien de la nouvelle interface ne renvoie vers l'ancienne.

| Adresse | Ce qui s'affiche |
|---|---|
| `/` | renvoie vers `/neuf/` |
| `/neuf/` | la nouvelle interface : Aujourd'hui, Machines, Réseau, Sécurité, Historique |
| `/ancien/` | l'interface d'avant, entière, gardée en secours |
| `/kiosk` | la vue iPad, inchangée |

- Le renvoi est **temporaire (302)**, pas définitif (301) : un navigateur garde un 301 en mémoire, et un retour arrière ne se verrait pas.
- **Les anciens favoris marchent** : `/#vulns`, `/#lan`, `/#flows/nas`, et `/#insights` mis dans les notifications Unraid, arrivent sur la page
  qui les remplace. La table est dans `static/neuf/js/morceaux.js` (`adresse`), et sert aussi aux liens que le serveur met dans ses tâches.

### Ce qui a été ajouté

| Où | Ce qu'on y fait |
|---|---|
| Réseau | les flux en direct sur un plateau 3D, les appareils (chercher, renommer, ranger par pièce, scanner), les câbles et les ports du switch |
| Sécurité | les failles à corriger et la relecture d'une correction, les sorties vers Internet sur un globe, les ports ouverts et la recherche d'un port libre |
| Bouton « Demander » | poser une question à l'assistant (touche `/` ou Ctrl+K) sur n'importe quelle page, relire ou relancer l'analyse des risques et les conseils d'architecture |
| Aujourd'hui | le rapport du matin et le pilote : signer, renouveler ou retirer un droit, tout arrêter |
| Historique | ce qui est à prévoir (disques, mémoire) |
| Machines | toutes les tâches planifiées : horaires, prochaine exécution, commande |

**Aucun nouveau droit** : mêmes routes, même phrase secrète, mêmes contrôles côté serveur. La liste fermée est dans `static/neuf/js/actions.js`.

Ce qui reste seulement sur `/ancien/` : la frise des tâches sur 24 h, la carte de charge de la semaine, et la page de recherche dans les journaux
(l'assistant les lit déjà quand une question porte dessus).

### Corrigé côté serveur, page Réseau

- **Icônes et familles fausses** : deux tables différentes décidaient de l'icône et de la famille, d'où une enceinte avec l'icône d'une télé. Une
  seule table maintenant, `infradash/genre.py` : le nom d'abord, puis le type donné par NetScan, puis le fabricant. Un réglage fait à la main passe
  toujours avant.
- **Câble ou Wi-Fi** : un appareil vu sur un port du switch est câblé, même si le reste laissait penser au Wi-Fi.
- **Charge d'un serveur** : calculée sur la vitesse réelle de sa carte réseau (2,5 Gb/s par exemple), plus sur 1 Gb/s pour tous.

### Corrigé après le contrôle sur les vraies données (2027-01-01, soir)

- **« Rien à lancer » trop tôt** : après un redémarrage, le serveur met quelques minutes à calculer ses propositions. « Aujourd'hui » le dit maintenant
  (« Propositions pas encore calculées ») au lieu d'affirmer qu'il n'y a rien à faire (`travaux.propose`, faux tant que `slow.maint` n'existe pas).
- **Identifiants illisibles** : un appareil que personne n'a nommé s'annonce parfois par un UUID ou par son adresse. L'écran affiche « Appareil » suivi de sa
  marque, avec son adresse dessous ; l'identifiant reste dans sa fiche (« Nom annoncé »). Un nom choisi à la main n'est jamais remplacé.
- **Consoles Sony** reconnues par leur fabricant, et « télé » reconnu dans un nom (`genre.py`).

### Qui fait quoi dans le code

- `lectures.js` : ce qui est lourd (failles, ports, pilote, assistant) est lu seulement quand l'écran le montre, comme un montage à la demande.
- `pilote.js`, `ia.js`, `securite.js`, `reseau.js` : les traducteurs ; `vue-*.js` : le texte ; `dialogue.js` : l'assistant et le pilote ;
  `plateau.js`, `globe.js` : la 3D, qu'on peut perdre sans rien perdre d'autre.

### Vérifier après mise en service

```bash
curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' http://127.0.0.1:7070/          # attendu : 302, puis l'adresse de /neuf/
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:7070/ancien/                 # attendu : 200
curl -fsS http://127.0.0.1:7070/api/lan/inventory | python3 -c 'import json,sys,collections; print(collections.Counter(x.get("cat") for x in json.load(sys.stdin).get("devices") or []))'
```

Pièges :

- Un écran ou un raccourci réglé sur `/` change d'interface tout seul. Pour garder l'ancienne dessus, lui donner `/ancien/`.
- Un onglet déjà ouvert se recharge tout seul après la mise en service, et passe donc lui aussi à la nouvelle interface.

Retour arrière : `git checkout <version d'avant>` puis redémarrage du serveur. Aucune donnée ni aucun réglage ne change de format.
