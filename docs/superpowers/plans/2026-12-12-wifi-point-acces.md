# Point d'accès Wi-Fi de chaque appareil — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** montrer, pour chaque appareil en Wi-Fi, s'il est accroché à la box (routeur ASUS) ou au répéteur (nœud AiMesh), dans « Réseau local » et dans le focus d'une pièce de « Flux live ».

**Architecture:** un nouveau collecteur `infradash/wifi.py` lit une fois par minute, par SSH avec une clé dédiée et une
commande imposée côté routeur, la liste des clients AiMesh (`/tmp/clientlist.json`) et l'adresse MAC du routeur ; un
lecteur pur (`parse`) en tire « client → nœud, bande, signal ». `lan.publish()` s'en sert comme source de liaison
(après le réglage manuel) et ajoute à chaque appareil un champ `ap`, que `lan.roster()` puis `flowmap` transmettent
réduit au nom du nœud. L'interface lit `ap` ; aucune route nouvelle, rien dans VictoriaMetrics.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans bibliothèque nouvelle ; tests `tools/test-wifi.py`
(nouveau) et `tools/test-flowmap.py`, lancés par `python3 -I` ; contrôle visuel `tools/visu-flux.js` (Playwright,
session cloud seulement).

**Spec:** `docs/superpowers/specs/2026-12-12-wifi-point-acces-design.md` (validée par l'utilisateur le 2026-12-12, avec
son accord explicite pour le nouvel accès SSH en lecture seule au routeur).

## Arbitrages du plan (ce que la spec laissait ouvert)

1. **Lecteur pur, collecte à part** : `wifi.parse(texte)` ne lit ni réseau, ni fichier, ni horloge ; `wifi.run()` seul
   touche au fichier de réglage, à la clé et au SSH. Même découpage que `flowmap.build` / `flowmap.inputs`.
2. **Champ `ap` de l'inventaire** (`slow.lan_inventory`) : `None` (pas en Wi-Fi, ou routeur non configuré) ;
   `{"node": "Répéteur", "band": "5 GHz", "rssi": -62, "t": 1765540000.0}` (connu ; `band`, `rssi` peuvent valoir `None`) ;
   `{"node": None}` (routeur configuré, mais relevé trop vieux, routeur injoignable ou appareil absent du relevé :
   « à confirmer »). Dans `lan.roster()` et la carte des flux, `ap` devient une chaîne : le nom du nœud, `"?"` (à
   confirmer) ou `""`.
3. **`slow.wifi`** publié pour le navigateur : `{"t", "status", "error", "nodes"}`, `status` ∈ `"off"` (non configuré),
   `"ok"`, `"error"` ; `nodes` = `[{"label": "Box", "wifi": 12, "wired": 3}, …]`, sans adresse MAC.
4. **Mise en service sans restriction impossible** : si l'interface du routeur refuse la ligne `command="…"`, la doc dit
   de retirer la clé et de revenir vers moi ; jamais de clé administrateur sans commande imposée.

## Global Constraints

- `CLAUDE.md`, mot pour mot : « **Lecture seule par défaut** : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur n'est passée à un shell. » Une seule chaîne nouvelle, `wifi.CMD` = `cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr` ; hôte fixe `192.168.2.1` (l'adresse de `KNOWN_IPS` dont la clé est `"box"`), jamais un paramètre. `remedy.py`, `agenda.py`, `pilot.py`, `tgbot.py`, `maint.py`, `ssh.py`, `nas.py`, `netscan.py` ne sont pas modifiés.
- **Aucune route HTTP nouvelle**, aucune route existante modifiée.
- « **Sans dépendance** : Python 3 standard uniquement (pas de pip) ».
- « **Jamais de faux « corrigé »** » : routeur configuré mais non relu depuis plus de `FRESH_S = 180` s → « point d'accès à confirmer », jamais l'ancien nœud.
- « Secrets : rien dans le dépôt » : `~/.config/infradash/router.json` et `~/.ssh/infradash_router` restent hors dépôt ; rien de `data/` ni `logs/` n'est commité.
- Exemples de test : adresses MAC fictives `02:00:00:00:00:NN` (ou en majuscules pour les tests de casse), adresses IP de documentation `192.0.2.x` ; aucune adresse réelle.
- La carte des flux ne contient ni adresse IP ni adresse MAC : `ap` y est un nom de nœud produit par le code.
- Aucun texte venu du routeur n'est affiché tel quel : noms de nœuds produits par le code, bandes prises dans une table fixe, signal entier.
- Textes exacts : `"Box"`, `"Répéteur"`, `"Répéteur 1"`, `"Répéteur 2"`, `"Point d'accès 1"`, `"2,4 GHz"`, `"5 GHz"`, `"6 GHz"`, `"point d'accès à confirmer"`, `"Point d'accès : "`, `"Via le répéteur"`, `"à confirmer"`.
- Code, commentaires, interface et doc en français. Nouvelle section datée dans `README.md`.
- Chaque commit se termine par les deux lignes :
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01QJG7oyP1eemGcdohMWGG5p`
- Contrôles (depuis `/home/user/infra-dashboard`) :
  - C1 : `python3 -m py_compile server.py infradash/*.py tools/exec-setup.py && find . -name __pycache__ -type d -prune -exec rm -rf {} + && python3 -I tools/test-flowmap.py && python3 -I tools/test-wifi.py`
  - C2 : `for f in static/js/*.js tools/visu-flux.js; do node --check "$f" || echo "ÉCHEC $f"; done`
  - C3 : `python3 -I tools/test-watch.py && python3 -I tools/test-night.py && python3 -I tools/test-maint.py && python3 -I tools/test-agenda.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-remedy.py && python3 -I tools/test-pilot.py`
  - C4 (tâches d'interface) : port 7070 libre, `INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py &` puis `SRV=$!`, `node tools/visu-flux.js <dossier hors dépôt>` (dernière ligne « N contrôles passés. », aucune ligne « ÉCHEC »), puis `kill "$SRV"`.

## Review Focus

1. **Compte du routeur piégé** dans `router.json` (`"-oProxyCommand=…"`, espace, `@`, vide, 33 caractères) : refusé, aucun SSH lancé (Tâche 2).
2. **Appareil en cours d'itinérance** : même MAC sous deux nœuds, ou à la fois dans une bande et dans `wired_mac` : une seule entrée, toujours la même (Tâche 1).
3. **Casse et séparateurs des MAC** : `AA:BB:…` côté routeur contre `aa:bb:…` dans l'inventaire : rattachés quand même (Tâche 1).
4. **Routeur qui tombe après un bon relevé** : point d'accès gardé 180 s au plus, puis « à confirmer » ; jamais « Répéteur » figé (Tâches 2 et 3).
5. **Seconde ligne plus longue** (« Wi-Fi répéteur · ≈ 4,6 Mo/s ») à 420 px : aucune étiquette d'objet n'en recouvre une autre, pas de débordement (Tâche 5).

---

### Task 1: lecteur pur de la liste des clients AiMesh

**Files:**
- Create: `infradash/wifi.py` (en-tête, constantes, `parse`)
- Create: `tools/test-wifi.py`
- Modify: `CLAUDE.md` (ligne « Règles de veille… » des vérifications : ajouter `&& python3 -I tools/test-wifi.py`)

**Interfaces:**
- Produces: `wifi.parse(text) -> dict` = `{"ok": bool, "nodes": [{"mac": str, "label": str, "wifi": int, "wired": int}], "clients": {mac: {"node": str, "band": str | None, "rssi": int | None, "wired": bool}}}` ; constantes `HOST`, `CMD`, `SEP = "@@mac"`, `MAX_CLIENTS = 500`, `BANDS` (table fixe).

- [ ] **Step 1: écrire `tools/test-wifi.py`** sur le modèle de `tools/test-flowmap.py` (en-tête `@author : Jeff Pomponne`, `check(name, cond)` qui sort en 1 au premier échec, dernière ligne `print(f"{NB[0]} tests passés.")`). Exemples écrits à la main, MAC fictives. Tests (noms indicatifs, assertions exactes) :

```python
BOX, REP = "02:00:00:00:00:01", "02:00:00:00:00:02"
J = lambda d: json.dumps(d)
txt = lambda d, mac=BOX: J(d) + "\n@@mac\n" + mac + "\n"
nominal = {BOX: {"2G": {"02:00:00:00:00:10": {"ip": "192.0.2.10", "rssi": "-48"}},
                 "5G": {"02:00:00:00:00:11": {"ip": "192.0.2.11", "rssi": "-60"}},
                 "wired_mac": {"02:00:00:00:00:12": {"ip": "192.0.2.12"}}},
           REP: {"5G": {"02:00:00:00:00:20": {"ip": "192.0.2.20", "rssi": "-71"}}}}
r = wifi.parse(txt(nominal))
check("nominal : lu", r["ok"] is True)
check("nominal : box et répéteur", [(n["mac"], n["label"]) for n in r["nodes"]] == [(BOX, "Box"), (REP, "Répéteur")])
check("nominal : comptes par nœud", [(n["wifi"], n["wired"]) for n in r["nodes"]] == [(2, 1), (1, 0)])
check("nominal : client 2,4 GHz", r["clients"]["02:00:00:00:00:10"] == {"node": "Box", "band": "2,4 GHz", "rssi": -48, "wired": False})
check("nominal : client du répéteur", r["clients"]["02:00:00:00:00:20"] == {"node": "Répéteur", "band": "5 GHz", "rssi": -71, "wired": False})
check("nominal : filaire", r["clients"]["02:00:00:00:00:12"] == {"node": "Box", "band": None, "rssi": None, "wired": True})
```
  Et, chacun avec son exemple :
  - bandes : `5G1`, `5G2` → `"5 GHz"` ; `6G` → `"6 GHz"` ; clé inconnue `"60G"` dont la valeur est un dictionnaire de clients → client gardé, `band` `None` ;
  - casse : nœuds, clients et `lan_hwaddr` en majuscules → clés en minuscules, `"Box"` trouvé (Review Focus 3) ;
  - itinérance : même client sous `BOX` (`5G`) et `REP` (`2G`) → une seule entrée, celle du nœud de plus petite MAC ; même client dans `5G` et `wired_mac` d'un nœud → l'entrée Wi-Fi (Review Focus 2) ;
  - deux répéteurs → `"Répéteur 1"`, `"Répéteur 2"` dans l'ordre des MAC ;
  - `lan_hwaddr` absent (pas de ligne `@@mac`), vide ou ne correspondant à aucun nœud → `"Point d'accès 1"`, `"Point d'accès 2"` dans l'ordre des MAC ;
  - un seul nœud, la box → `"Box"` ; nœud sans client `{}` → listé, comptes `(0, 0)` ;
  - `rssi` : `"-36"` → `-36` ; `"0"`, `"5"`, `"-101"`, `"abc"`, absent → `None` ;
  - MAC invalide (nœud ou client) → ignorée ; valeur de client qui n'est pas un dictionnaire → client gardé, `rssi` `None` ;
  - texte vide, `None`, JSON abîmé, JSON qui est une liste → `{"ok": False, "nodes": [], "clients": {}}`, sans exception ;
  - plus de `MAX_CLIENTS` clients → 500 gardés exactement.

- [ ] **Step 2: lancer** `python3 -I tools/test-wifi.py` — attendu : échec à l'import de `infradash.wifi`.

- [ ] **Step 3: écrire `infradash/wifi.py`** : docstring d'en-tête en français (rôle, lecture seule, fichier de réglage, clé, commande imposée, intégration `loop("wifi", 60, wifi.run)` et état `slow.wifi`), `HOST` tiré de `KNOWN_IPS` (clé `"box"`), `CMD`, `SEP`, `MAX_CLIENTS`, et `parse(text)`. Règles : partie avant la ligne `@@mac` = JSON, première ligne non vide après = MAC du routeur ; MAC acceptée si, en minuscules, elle vérifie `^[0-9a-f]{2}(:[0-9a-f]{2}){5}$` ; nœuds parcourus dans l'ordre des MAC, dans un nœud les bandes dans l'ordre de leurs clés puis `wired_mac` en dernier, première occurrence d'un client gardée ; bandes : `^2G$` → `"2,4 GHz"`, `^5G\d*$` → `"5 GHz"`, `^6G\d*$` → `"6 GHz"` (sans tenir compte de la casse) ; `rssi` entier de -100 à -1. Jamais d'exception.

- [ ] **Step 4: lancer** `python3 -I tools/test-wifi.py` — attendu : dernière ligne « N tests passés. ».

- [ ] **Step 5: commit** (`infradash/wifi.py`, `tools/test-wifi.py`, `CLAUDE.md`) : « Wi-Fi : lecteur de la liste des clients AiMesh ».

### Task 2: collecte par SSH et état publié

**Files:**
- Modify: `infradash/wifi.py` (réglage, `run`, `snapshot`)
- Modify: `server.py` (import, `loop("wifi", 60, wifi.run, initial_delay=10)`)
- Modify: `static/js/views.js` (libellé du collecteur, à côté de `"nas.conntrack"` : `"wifi": "Routeur : point d'accès Wi-Fi des appareils (60 s)"`)
- Test: `tools/test-wifi.py`

**Interfaces:**
- Consumes: `wifi.parse` (Tâche 1) ; `ssh.SSH(user, host, port, key)` et sa méthode `run(command, timeout) -> str | None`, attribut `last_error`.
- Produces: `wifi.CFG_FILE` (`INFRADASH_ROUTER_FILE` ou `~/.config/infradash/router.json`), `wifi.RO_KEY` (`INFRADASH_ROUTER_KEY` ou `~/.ssh/infradash_router`), `DEFAULT_PORT = 2211`, `FRESH_S = 180` ; `wifi.load_cfg() -> (dict | None, str | None)` = `({"user": str, "port": int}, None)`, `(None, None)` si le fichier n'existe pas, `(None, "message")` sinon ; `wifi.run() -> None` ; `wifi.snapshot(now=None) -> {"configured": bool, "fresh": bool, "t": float | None, "clients": dict}` ; état `STATE` `slow.wifi` = `{"t": float | None, "status": "off" | "ok" | "error", "error": str, "nodes": [{"label", "wifi", "wired"}]}`.

- [ ] **Step 1: ajouter les tests** dans `tools/test-wifi.py`. Le test pointe `wifi.CFG_FILE` et `wifi.RO_KEY` vers des fichiers d'un dossier temporaire (`tempfile.mkdtemp()`), et remplace `wifi.SSH` par une classe factice qui note ses créations et renvoie un texte fixé (ou `None` avec `last_error = "timeout"`). Assertions :
  - `router.json` absent → `load_cfg() == (None, None)` ; après `run()`, `slow.wifi["status"] == "off"`, aucun SSH créé, `snapshot()["configured"] is False` ;
  - `{"user": "admin"}` → `({"user": "admin", "port": 2211}, None)` ; `{"user": "admin", "port": 22}` → port 22 ;
  - comptes refusés, aucun SSH créé, `status == "error"` (Review Focus 1) : `"-oProxyCommand=x"`, `"ad min"`, `"a@b"`, `""`, `"a" * 33`, `123`, clé absente ; port `"22"`, `True`, `0`, `70000` ; JSON abîmé ; JSON qui n'est pas un objet ;
  - clé `RO_KEY` absente → `status == "error"`, message contenant `"infradash_router"`, aucun SSH créé ;
  - relevé nominal (texte de la Tâche 1) → `slow.wifi == {"t": <t>, "status": "ok", "error": "", "nodes": [{"label": "Box", "wifi": 2, "wired": 1}, {"label": "Répéteur", "wifi": 1, "wired": 0}]}` ; aucune MAC dans `slow.wifi` ; le SSH factice a reçu exactement `wifi.CMD` et l'hôte `"192.168.2.1"` ;
  - fraîcheur : `snapshot(now=t + 179)["fresh"] is True`, `snapshot(now=t + 181)["fresh"] is False` (Review Focus 4) ;
  - puis SSH factice qui renvoie `None` → `status == "error"`, `error` commence par `"routeur injoignable"`, `slow.wifi["t"]` = date du dernier bon relevé, `snapshot()["clients"]` inchangé (c'est la fraîcheur qui le périme) ;
  - texte illisible (vide) → `status == "error"`, `error == "liste des clients illisible (AiMesh désactivé ?)"` ;
  - deux `run()` de suite avec le même réglage → un seul SSH créé ; port changé dans `router.json` → un nouveau.

- [ ] **Step 2: lancer** `python3 -I tools/test-wifi.py` — attendu : ÉCHEC sur `load_cfg`.

- [ ] **Step 3: écrire** dans `infradash/wifi.py` : `load_cfg()` (compte valide si `^[A-Za-z0-9_][A-Za-z0-9._-]{0,31}$` : jamais de « - » en tête, car le compte finit dans l'argument `compte@hôte` de `ssh` ; port entier 1–65535, booléen refusé), `run()` (réglage → clé → `SSH` mis en cache par `(compte, port)` avec `key=RO_KEY` → `run(CMD, timeout=15)` → `parse` → état module protégé par un verrou + `STATE.set("slow", "wifi", …)`), `snapshot(now=None)`. `run()` ne lève jamais d'exception ; il ne fait rien de plus en instance de test (lecture seule).

- [ ] **Step 4: brancher** `server.py` (import dans la liste `from infradash import (…)`, boucle juste après `loop("netscan", …)`) et le libellé du collecteur dans `static/js/views.js`.

- [ ] **Step 5: lancer** C1 et C2 — attendu : « N tests passés. » pour les deux suites, aucun « ÉCHEC ».

- [ ] **Step 6: commit** : « Wi-Fi : relevé du routeur par SSH, une fois par minute ».

### Task 3: rattachement aux appareils et à la carte des flux

**Files:**
- Modify: `infradash/lan.py` (docstring, `classify_link`, `_ap_field`, `publish`, `_roster`)
- Modify: `infradash/flowmap.py` (docstring, `_device`, appareils publiés par `build`)
- Modify: `tools/test-flowmap.py` (gabarit `dev`, contrôles existants, `maison_calme`), `static/demo/flowmap-calme.json`, `static/demo/flowmap-sature.json` (réécrits par `--demo`)
- Test: `tools/test-wifi.py`, `tools/test-flowmap.py`

**Interfaces:**
- Consumes: `wifi.snapshot()` (Tâche 2) ; fiche client `{"node", "band", "rssi", "wired"}` (Tâche 1).
- Produces: `lan.classify_link(d, rtt, ov, host_link=None, ap=None)` ; `lan._ap_field(link_type, rec, snap) -> dict | None` ; champ `ap` de chaque appareil de `slow.lan_inventory` (arbitrage 2) ; clé `"ap"` (chaîne) dans chaque élément de `lan._roster(...)` et dans chaque appareil de `flowmap.build(...)["devices"]`.

- [ ] **Step 1: tests** dans `tools/test-wifi.py` (import de `infradash.lan`) :
  - `classify_link({"mac": "02:00:00:00:00:10"}, None, None, ap={"node": "Répéteur", "band": "5 GHz", "rssi": -62, "wired": False})` → `type == "wifi"`, `source == "routeur"`, `confidence == "forte"`, `evidence == ["routeur : client Wi-Fi de Répéteur (5 GHz)"]` ; sans bande : `"routeur : client Wi-Fi de Répéteur"` ; `wired: True` → `type == "wired"`, `evidence == ["routeur : branché par câble sur Box"]` ;
  - le réglage manuel gagne : `ov="wired"` avec une fiche Wi-Fi → `type == "wired"`, `source == "manuel"` ;
  - `host_link={"type": "wired", "speed_mbps": 2500, "iface": "eth0"}` avec une fiche filaire → `source == "routeur"`, `speed_mbps == 2500` ;
  - `ap=None` → comportement inchangé (`source` vaut `"indices"` pour une MAC aléatoire) ;
  - `_ap_field("wifi", rec_rep, snap_ok)` → `{"node": "Répéteur", "band": "5 GHz", "rssi": -62, "t": snap_ok["t"]}` ; `_ap_field("wired", rec_rep, snap_ok)` → `None` ; `_ap_field("wifi", None, {"configured": True, …})` → `{"node": None}` ; `_ap_field("wifi", None, {"configured": False, …})` → `None` ; `_ap_field("wifi", rec_filaire, snap_ok)` → `{"node": None}`.

  Dans `tools/test-flowmap.py` : gabarit `dev(..., ap="")` ; le contrôle « entrées abîmées » attend `"ap": ""` en plus ; nouveaux contrôles `_roster` : `ap` `{"node": "Répéteur", …}` → `"Répéteur"`, `{"node": None}` → `"?"`, `None` ou absent → `""`, appareil du registre seul → `""` ; le contrôle « appareil : clés publiées, sans adresse » attend `"ap"` en plus ; `flowmap.build` recopie `ap` (`"Répéteur"`, `"?"`), et donne `""` pour `ap` non chaîne ou de plus de 32 caractères.

- [ ] **Step 2: lancer** C1 — attendu : ÉCHEC sur `classify_link` (paramètre `ap` inconnu).

- [ ] **Step 3: implémenter** dans `lan.py` : la source « routeur » juste après le réglage manuel (vitesse reprise de `host_link` comme pour le manuel), `_ap_field` (règles de l'arbitrage 2 ; une fiche filaire ne donne jamais de nœud à un appareil classé Wi-Fi), `publish()` (`wifi.snapshot()` une fois par passage ; fiche cherchée par MAC seulement si `fresh` ; `"ap"` ajouté à chaque appareil), `_roster` (`ap` : nom du nœud si chaîne non vide, `"?"` si dictionnaire à `node` `None`, sinon `""`), docstring (« Liaison : manuel > routeur > interface locale > indices »). `lan.py` importe `wifi` ; `wifi.py` n'importe jamais `lan`. Dans `flowmap.py` : `_device` et les appareils de `build` portent `ap` ; docstring.

- [ ] **Step 4: jeu d'exemple** : dans `maison_calme()`, Salon : `ap="Box"` pour l'ampoule d'angle, l'ampoule du plafond et l'enceinte ; `ap="Répéteur"` pour les trois prises, le thermostat et l'ordinateur portable ; `ap="?"` pour la tablette ; rien ailleurs (`maison_sature()` reste sans `ap`, comme un routeur non configuré). Réécrire les jeux : `python3 -I tools/test-flowmap.py --demo`.

- [ ] **Step 5: lancer** C1 et C3 — attendu : « N tests passés. » partout ; `git diff --stat static/demo` ne montre que les deux jeux.

- [ ] **Step 6: commit** : « Wi-Fi : point d'accès dans l'inventaire et la carte des flux ».

### Task 4: « Réseau local » : badge, fiche, filtre, tuile

**Files:**
- Modify: `static/js/lan.js` (`linkTag`, `lanFilter`, tuile « Ethernet / Wi-Fi », fiche `openDevice`)
- Modify: `static/index.html` (bouton du filtre, après « Wi-Fi » : `<button data-f="rep">Via le répéteur</button>`)

**Interfaces:**
- Consumes: champ `ap` de l'inventaire (arbitrage 2), `slow.wifi` (Tâche 2) ; `ago(ts)` et `nf0` de `core.js`.
- Produces: rien pour les tâches suivantes.

- [ ] **Step 1: badge** (`linkTag`) : appareil Wi-Fi au point d'accès connu → `Wi-Fi · Répéteur · 12 ms` (le nœud après « Wi-Fi ») ; sinon inchangé.

- [ ] **Step 2: fiche** : sous la ligne « source : … · confiance … », pour un appareil Wi-Fi : `Point d'accès : Répéteur · 5 GHz · signal -62 dBm (relevé il y a 40 s)` (bande, signal et date seulement s'ils sont connus ; signal par `nf0`, relevé par `ago(ap.t)`), ou `Point d'accès : à confirmer` si `ap.node` est `null`. Note du bas (`lk.type === "wifi" || "unknown"`) : « Le débit de liaison Wi-Fi (PHY) n'est connu que du routeur : InfraDash ne l'invente pas. », suivie, seulement quand `ap` vaut `null`, de « Le point d'accès et le signal s'affichent une fois le relevé du routeur en service (README). »

- [ ] **Step 3: filtre** `rep` : appareils en ligne dont `ap.node` commence par « Répéteur ».

- [ ] **Step 4: tuile** « Ethernet / Wi-Fi » : sous-ligne `N liaison(s) indéterminée(s)` suivie, pour les appareils en ligne, du compte par point d'accès dans l'ordre « Box », puis les autres noms (`localeCompare(…, "fr")`), puis `N à confirmer` (exemple : `2 liaison(s) indéterminée(s) · Box 5 · Répéteur 4 · 1 à confirmer`) ; ` · routeur non relu` en plus si `slow.wifi.status === "error"`.

- [ ] **Step 5: contrôle visuel** (session cloud, hors dépôt) : serveur de test lancé (C4, sans `visu-flux.js`), script Playwright dans le dossier de travail de la session qui remplace `S.slow.lan_inventory` par quatre appareils fictifs (MAC `02:00:00:00:00:0N`, IP `192.0.2.N` : un Wi-Fi « Box », un Wi-Fi « Répéteur » avec bande et signal, un Wi-Fi « à confirmer », un filaire), `S.slow.wifi = {status: "ok", …}`, relance le rendu de « Réseau local », vérifie les textes des étapes 1 à 4, le filtre « Via le répéteur » (un seul appareil), aucune erreur JavaScript, `scrollWidth <= innerWidth` à 1500 et 420 px ; captures de la liste et de la fiche « Répéteur » à 1500 et 420 px, chemins dans le rapport. Puis `kill "$SRV"`.

- [ ] **Step 6: lancer** C2 — attendu : aucun « ÉCHEC ».

- [ ] **Step 7: commit** : « Wi-Fi : point d'accès dans Réseau local ».

### Task 5: « Flux live » : seconde ligne, liste et tuile de la pièce

**Files:**
- Modify: `static/js/circuit.js` (`CX.apWord`, `CX.linkWord`, exportés avec `devState`)
- Modify: `static/js/circuit-iso.js` (`slotSub`)
- Modify: `static/js/views.js` (`flDevUpd`, `flRoomTiles`, `FL_CONN` retiré s'il ne sert plus)
- Modify: `tools/visu-flux.js`

**Interfaces:**
- Consumes: clé `ap` des appareils de la carte (Tâche 3) ; jeu « calme » réécrit (Tâche 3, étape 4).
- Produces: `CX.apWord(ap) -> string` (`"Répéteur"` → `"répéteur"`, `"Box"` → `"box"`, `"Point d'accès 2"` → `"point d'accès 2"` ; `""`, `"?"`, non-chaîne → `""`) ; `CX.linkWord(d) -> string` (Wi-Fi : `"Wi-Fi"` suivi d'une espace et de `apWord` s'il n'est pas vide ; filaire : `"filaire"` ; sinon `""`).

- [ ] **Step 1: contrôles** dans `tools/visu-flux.js` (contrôle « focus pièce » du Salon, jeu « calme ») : l'expression qui exige une liaison devient `/^(Wi-Fi( [^·]+)?|filaire) · /` ; nouvelles assertions : la seconde ligne de l'objet « Ordinateur portable » commence par `Wi-Fi répéteur · `, celle de « Enceinte » par `Wi-Fi box · `, celle de « Tablette » par `Wi-Fi · ` ; les groupes (« Prises ×3 », « Ampoules ×2 ») gardent leur seconde ligne d'aujourd'hui ; dans la fiche, la tuile « Filaire / Wi-Fi » vaut `2 / 9` avec la sous-ligne `Box 3 · Répéteur 5 · 1 à confirmer` ; la ligne « Tablette » de la liste « Appareils » contient `point d'accès à confirmer`, la ligne « Ordinateur portable » commence par `Wi-Fi répéteur`. Jeu « sature » (sans `ap`) : aucune ligne ne contient « répéteur », « box » ni « à confirmer » au titre du point d'accès, et la tuile n'a pas de sous-ligne de points d'accès. Les contrôles d'étiquettes (`roomLabels`) et de largeur existants couvrent le Review Focus 5 à 420 px.

- [ ] **Step 2: lancer** C4 — attendu : ÉCHEC sur la seconde ligne de l'ordinateur portable.

- [ ] **Step 3: implémenter** `CX.apWord` et `CX.linkWord` (commentaire en français), `slotSub` (objet d'un seul appareil : `CX.linkWord(d)` à la place de la liaison actuelle ; « ? » n'ajoute rien sur la scène), `flDevUpd` (seconde ligne : `CX.linkWord(d)`, puis `point d'accès à confirmer` si `d.conn === "wifi"` et `d.ap === "?"`, puis le temps de réponse), `flRoomTiles` (sous-ligne de la tuile « Filaire / Wi-Fi », 5ᵉ élément de `flTileHtml` : mêmes règles de compte et d'ordre que la tuile de « Réseau local », sur les appareils Wi-Fi de la pièce ; aucune sous-ligne si aucun n'a de point d'accès connu ni « ? »).

- [ ] **Step 4: lancer** C2 puis C4 — attendu : « N contrôles passés. », aucune ligne « ÉCHEC » ; regarder les captures `piece-salon-420.png` et `piece-salon-1500.png` (étiquettes lisibles, rien ne déborde).

- [ ] **Step 5: commit** : « Wi-Fi : point d'accès dans le focus d'une pièce ».

### Task 6: documentation et contrôle complet

**Files:**
- Modify: `README.md` (tableau « Sources de données », puce « Ethernet / Wi-Fi » de la page Réseau local, nouvelle section `## Point d'accès Wi-Fi de chaque appareil (2026-12-12)`)
- Modify: `CLAUDE.md` (tableau « Sessions cloud » : ligne `Routeur (wifi.py, SSH 192.168.2.1:2211) | Pas de réponse → « non configuré » (sans router.json) ou « à confirmer »`)

**Interfaces:**
- Consumes: tout ce qui précède.

- [ ] **Step 1: README, tableau** : ligne `| Routeur ASUS | SSH par clé dédiée, commande imposée côté routeur : liste des clients AiMesh (`/tmp/clientlist.json`) et adresse MAC du routeur | 60 s |`. Puce « Ethernet / Wi-Fi » : ordre « manuel > routeur > interface locale > indices » et point d'accès, bande, signal quand le relevé du routeur est en service.

- [ ] **Step 2: README, section datée** : « Où le voir » (badge, fiche, filtre « Via le répéteur », tuile ; focus d'une pièce) ; « Ce que ça montre » (règles d'affichage et de prudence de la spec, mot pour mot sur le fond) ; « Mise en service », une commande par bloc `bash` :
  1. `ssh-keygen -t ed25519 -N "" -C infradash-routeur -f ~/.ssh/infradash_router`
  2. `printf 'command="cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr",no-port-forwarding,no-pty %s\n' "$(cat ~/.ssh/infradash_router.pub)"` puis coller la ligne affichée, **sur une nouvelle ligne**, dans l'interface du routeur (Administration → Système → Service, « Clés autorisées »), sans toucher aux clés déjà là (NetScan s'en sert) ;
  3. `mkdir -p ~/.config/infradash && printf '{"user": "ADMIN"}\n' > ~/.config/infradash/router.json && chmod 600 ~/.config/infradash/router.json` (remplacer `ADMIN` par le compte administrateur du routeur) ;
  4. preuve de la restriction : `ssh -i ~/.ssh/infradash_router -p 2211 -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new ADMIN@192.168.2.1 'echo restriction-absente' | head -c 300` doit afficher le début du JSON, jamais `restriction-absente` (sinon : retirer la clé tout de suite dans l'interface du routeur).
  « Vérifier » (les `curl` de `slow.wifi` par `/api/state` et de `ap` par `/api/lan/inventory`) ; « Retour arrière » (retirer la clé dans l'interface du routeur, `rm ~/.config/infradash/router.json` ; l'affichage revient à « Wi-Fi ») ; « Pièges » (interface du routeur qui refuse ou retire `command="…"` : ne jamais poser la clé sans restriction ; routeur ou firmware sans `/tmp/clientlist.json` → « liste des clients illisible » ; MAC du routeur qui ne correspond à aucun nœud → « Point d'accès 1 / 2 » au lieu de « Box / Répéteur » : envoyer la sortie de la commande de l'étape 4, adresses masquées) ; « Ce que la fonction ne fait pas » (hors périmètre de la spec).

- [ ] **Step 3: lancer** C1, C2, C3, `bash -n run.sh install-autostart.sh tools/clawhost-ro-setup.sh`, puis C4 — attendu : tout passe, arbre propre après `git status --short` (seuls les fichiers de la tâche).

- [ ] **Step 4: commit** : « Wi-Fi : documentation du point d'accès de chaque appareil ».
