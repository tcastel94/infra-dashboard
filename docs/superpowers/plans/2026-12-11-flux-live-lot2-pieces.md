# Flux live, lot 2 : pièces et appareils — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** remplacer l'îlot provisoire « Appareils du réseau local » et l'ancien schéma « Réseau local » de la vue « Flux live » (`#flows`) par des **îlots en relief** (une pièce ou une famille d'appareils chacun) qui s'ouvrent comme une machine (**focus pièce**), avec le champ « Pièce » saisi dans « Réseau local » et l'enregistrement par appareil qui servira à la frise.

**Architecture:** le registre des appareils (`lan.py`) gagne un champ `room` et une fonction `roster()` qui donne la liste des appareils à ranger. `flowmap.islets()` (pure) compose au plus six îlots aux identifiants fixes `lan1` … `lan6`. `flowmap.build()` attribue chaque échange d'un serveur avec une adresse du réseau local à **un appareil**, donc à un îlot, et publie la liste `devices`. Le moteur de dessin (`CX`, `Circuit`, `CX.Iso`) place les îlots sur six emplacements fixes, les prend comme pairs dans un focus machine et gagne un focus pièce. `vm.flowmap_series` écrit des séries par appareil, et rien par îlot.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans framework ni bibliothèque nouvelle, tests = `tools/test-flowmap.py` lancé par `python3 -I` ; contrôle visuel par `tools/visu-flux.js` (Playwright, session cloud seulement).

**Spec:** `docs/superpowers/specs/2026-12-11-flux-live-circuit-design.md` (validée par l'utilisateur le 2026-12-11), lot 2 du § 7 : § 5.1, 5.3, 5.7, 5.9, 6.2, 6.3, 6.4, 10, 11 et 12. Maquette de référence pour l'allure et le code de dessin des pièces : `docs/superpowers/specs/2026-12-11-flux-live-maquette/` (`iso.js`, `data.js`, `main.js`, `index.html`).

**Périmètre :** ce plan couvre le **lot 2 seulement**. Hors de ce plan, donc à ne pas faire : calques latence et destinations, série « pertes d'un ping », ligne de diagnostic (lot 3) ; frise, route d'historique, suppression du graphique temps réel `#ch-net-live` (lot 4) ; répartition du DNS par appareil ; `nf_conntrack_acct` ; alignement de la carte d'accueil sur le circuit.

## Arbitrages du plan (ce que la spec laissait ouvert)

1. **Identifiants d'îlot fixes** `lan1` … `lan6` (un par emplacement) ; l'adresse d'un focus pièce est `#flows/lanN`. Ce qu'un emplacement contient ne change que quand l'utilisateur range ses appareils (spec § 6.3). Coût si c'est un mauvais choix : un lien `#flows/lan3` gardé en favori peut désigner une autre pièce après un rangement.
2. **Six pièces et des appareils sans pièce** : la spec ne dit pas où vont ces derniers. On applique la troisième règle de fusion : cinq pièces + « Le reste de la maison ». Aucun appareil n'est laissé hors de la carte.
3. **Deux écritures d'une pièce qui ne diffèrent que par la casse** (« Salon », « salon ») forment une seule pièce.
4. **Adresse du réseau local qu'aucun appareil connu ne porte** : son trafic n'est dessiné vers aucun îlot ; il reste dans « Non attribué » du serveur. Aucun îlot n'est créé ni déplacé par du trafic. (Le lot 1 l'additionnait dans l'îlot unique.)
5. **Un appareil vu en train d'échanger est présent**, même si l'inventaire le dit absent.
6. **Étiquette `dir` en plus** sur la série « débit d'un appareil avec un serveur » (la spec liste appareil, serveur, protocole, estimé) : sans elle, la frise du lot 4 ne saurait pas dans quel sens faire circuler les paquets d'un îlot.
7. **Dalles d'îlot toutes de la même teinte neutre** `#D7DBE2` : aucune ne se lit comme une couleur de protocole (spec § 10).
8. **Plus de 8 appareils dans une pièce ouverte** : les appareils de même icône sont regroupés en un objet (« Prises ×3 ») ; s'il reste plus de 8 objets, on garde les 8 les plus bavards parmi les présents, à place tenue. Lecture de la spec § 5.3, à confirmer à l'œil.
9. **Classement** (point laissé ouvert au lot 1) : une application dont le principal destinataire est un serveur injoignable garde sa ligne (son débit est mesuré sur sa propre machine), mais son trajet pointe vers son pair joignable le plus fort, ou n'a pas de destinataire.

## Global Constraints

- Règles de `CLAUDE.md`, mot pour mot : « Lecture seule par défaut : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur n'est passée à un shell. » Ce lot n'ajoute et ne modifie **aucune commande** : dans `lan.py`, seuls le registre (`set_meta`, `publish`) et des fonctions de lecture changent ; les sondes (`ping`, scan, sondage de ports) ne sont pas touchées. `nas.py`, `homelab.py`, `ssh.py`, `netscan.py`, `remedy.py`, `agenda.py`, `pilot.py`, `tgbot.py`, `maint.py` ne sont pas modifiés.
- **Aucune route HTTP nouvelle.** La route existante `POST /api/lan/device` accepte `room` en plus ; « Toute route d'écriture (`POST`) exige l'en-tête `X-InfraDash: 1` » reste vrai sans changement (`server.py:282`).
- **Le champ `room`** : texte libre, **32 caractères au plus**, nettoyé comme le nom (`lan._clean`). Il n'est jamais passé à un shell : il est stocké, affiché échappé, et sert de clé de regroupement. Il ne figure dans aucune étiquette VictoriaMetrics.
- « Sans dépendance : Python 3 standard uniquement (pas de pip), ECharts embarqué dans `static/vendor` » ; aucune bibliothèque JavaScript ajoutée.
- **Ne pas modifier** : `model.build_topology` et `derived.topology` (qui garde son nœud `pc` et sa liste `clients`) ; la classe `Topology` et la fonction `backupPipe` de `static/js/flows.js` ; `static/js/today.js`. Les séries existantes (`flow_bytes`, `container_net_bytes`, `ping_ms`, et les `fm_*` du lot 1) gardent leur nom et leurs étiquettes.
- **Honnêteté des chiffres** (spec § 6.2) : un chiffre porte « ≈ » et son trait est en tirets dès qu'une part de son calcul est estimée ; un total qui mélange mesuré et estimé est estimé ; ce qui n'est pas mesuré n'a pas de chiffre, un libellé le dit. Un appareil n'est **jamais** « au repos » : présent sans échange vu, il est « rien vers les serveurs ».
- **Affichage calme** (correctif du 2026-12-11) : la place dit qui c'est, seuls les hauteurs et les chiffres bougent. L'emplacement d'un îlot, la place d'un pair et la place d'un appareil dans une pièce ouverte ne dépendent jamais du débit ni de la présence de l'instant. Tout choix « des plus bavards » passe par `CX.steady` ; les seuils de `CALM` (`static/js/circuit.js`) ne changent pas.
- Valeurs fixées par la spec : **six îlots au plus** ; **huit objets au plus** dans une pièce ouverte ; appareils sans pièce gardés s'ils ont été vus dans les dernières **24 h** (86 400 s) ; cinq pièces + « Le reste de la maison » au-delà de six ; 8 lignes au plus dans un focus machine ; mise en page empilée sous 980 px, scène à défilement horizontal sous 700 px.
- Libellés exacts : « Sans pièce », « Le reste de la maison », « 3/4 présents » (présents / total), « rien vers les serveurs », « hors ligne », « direct vers Internet · non mesuré », « Wi-Fi · », « filaire · », « Appareils présents », « Débit avec les serveurs », « Filaire / Wi-Fi », « Temps de réponse moyen », « Appareils », « Parle avec », « Aller plus loin », « Réseau local », « Pièce », « Clique une machine ou une pièce pour l'ouvrir », « ← Vue d'ensemble ». Note d'une pièce, mot pour mot : « Les débits précédés de « ≈ » sont estimés. Ce que ces appareils envoient directement vers Internet n'est pas mesuré : ça passe par le routeur, sans traverser tes serveurs. Les requêtes DNS ne sont pas réparties par appareil. » Tutoiement partout.
- Code, commentaires, interface et doc en **français**.
- JavaScript : `circuit.js` et `circuit-iso.js` n'ajoutent toujours que **deux noms globaux**, `CX` et `Circuit` ; tout le reste vit dans la fonction englobante du fichier. CSS : tout nouveau sélecteur de la vue commence par `.fl-` ou `#fl-` ; dans la fiche d'un appareil, par `#dv-`.
- « `data/` contient l'inventaire réseau réel (MAC, IP, ports, journal d'audit) : ne jamais le versionner » ; rien de `data/` ni `logs/` au dépôt. Les jeux d'exemple ne contiennent **ni adresse IP ni adresse MAC** : identifiants d'appareil inventés (`ex-…`), noms inventés. Les captures d'écran vont hors du dépôt.
- Les tests n'écrivent rien dans `data/`, ne dépendent ni de l'heure réelle ni du réseau, ne contactent ni machine ni IA. Conséquence : `lan.set_meta` (qui écrit le registre et le journal) n'est **pas** appelée par un test ; on teste les fonctions pures qu'elle utilise.
- `INFRADASH_STAGING=1` : aucune écriture dans VictoriaMetrics. Session cloud : les machines sont injoignables ; on vérifie la mise en page et l'absence d'erreur, **jamais les valeurs**. La validation fonctionnelle se fait sur le homelab, par l'utilisateur.
- **Non-régression** : les sept tests `test-watch`, `test-night`, `test-maint`, `test-agenda`, `test-tgbot`, `test-remedy`, `test-pilot` restent verts sans être modifiés. Le nombre de tests de `tools/test-flowmap.py` ne baisse à aucune tâche.
- Branche `claude/clever-turing-fofzeh`, aucune pull request. Chaque commit se termine par les deux lignes d'attribution données dans la consigne de la tâche. Aucun nom de modèle ailleurs.

**Contrôles communs** (cités par les tâches) :

```bash
# C1 — Python
python3 -m py_compile server.py infradash/*.py tools/exec-setup.py && find . -name __pycache__ -type d -prune -exec rm -rf {} + && python3 -I tools/test-flowmap.py
# C2 — JavaScript
for f in static/js/*.js tools/visu-flux.js; do node --check "$f" || echo "ÉCHEC $f"; done
# C3 — non-régression
python3 -I tools/test-watch.py && python3 -I tools/test-night.py && python3 -I tools/test-maint.py && python3 -I tools/test-agenda.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-remedy.py && python3 -I tools/test-pilot.py
# C4 — contrôle visuel (session cloud seulement). Vérifier d'abord que le port 7070 est libre, puis, ligne par ligne :
INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py >/dev/null 2>&1 &
SRV=$!
until curl -fsS http://127.0.0.1:7070/api/health >/dev/null 2>&1; do sleep 1; done
node tools/visu-flux.js <dossier hors dépôt>     # dernière ligne : « N contrôles passés. », aucune ligne « ÉCHEC »
kill "$SRV"                                       # n'arrêter que ce processus ; vérifier ensuite que 7070 ne répond plus
```

## Review Focus

1. **Registre vide, partiel ou abîmé** (aucun appareil connu ; appareil sans nom, sans icône, sans `last_seen`, sans adresse ; `room` qui n'est pas un texte ; deux appareils qui portent la même adresse ; entrée qui n'est pas un dictionnaire) → `islets` et `build` ne lèvent jamais d'exception, la carte garde ses 8 machines avec zéro îlot, et l'écran « en attente de mesures » s'affiche sans îlot ni erreur. Tâches 1, 2, 3 et 5.
2. **Un chiffre d'appareil lu comme une mesure, ou un silence lu comme un repos** (débit d'un conteneur du NAS partagé entre deux appareils ; appareil présent sans échange vu ; îlot dont un seul flux est estimé) → « ≈ » sur la part de chaque appareil ; « rien vers les serveurs », jamais « au repos » ni « 0 o/s » ; îlot estimé. Tâches 3, 5 et 7.
3. **Un nom de pièce ou d'appareil hostile ou extrême** (`a<b>&"c`, 32 caractères pleins, espaces seuls, casse différente, pièce nommée comme une famille ou « Sans pièce ») → stocké nettoyé, affiché tel quel sans créer d'élément HTML, jamais dans une commande, absent des étiquettes VictoriaMetrics. Tâches 1, 2, 4 et 7.
4. **Le rangement change pendant qu'on regarde** (l'utilisateur range un appareil alors qu'un focus pièce est ouvert ; l'îlot ouvert disparaît ; `#flows/lan5` alors qu'il n'existe que trois îlots ; l'ancien lien `#flows/lan` ; `#flows/lan7`) → retour à la vue d'ensemble, sans erreur et sans reste d'une autre pièce à l'écran. Tâches 5, 7 et 8.
5. **Un écran qui s'agite ou qui déborde** (six îlots et leurs étiquettes à 1280 px ; pièce de plus de 8 appareils ; appareils dont le débit oscille autour de zéro ; fenêtre de 420 px) → aucune étiquette n'en recouvre une autre, aucun appareil ni îlot ne change de place d'un relevé à l'autre, un groupe « ×3 » ne se fait pas et ne se défait pas selon le débit, pas de débordement horizontal de la page. Tâches 5, 6 et 7.

## Fichiers

| Fichier | Rôle dans ce lot |
|---|---|
| `infradash/lan.py` | Champ `room` du registre ; `clean_room`, `roster()` (appareils à ranger, absents rangés compris) |
| `server.py` | `room` ajouté à la liste des champs acceptés par `POST /api/lan/device` |
| `infradash/flowmap.py` | `islets()` (composition, pure) ; appareils, flux et pistes par îlot dans `build` ; `inputs()` lit `roster()` |
| `infradash/vm.py` | Séries par appareil ; pistes d'îlot additionnées (rien par îlot) |
| `tools/test-flowmap.py` | Tests du registre, de la composition, de la carte, des séries ; jeux d'exemple avec appareils |
| `static/demo/flowmap-calme.json`, `flowmap-sature.json` | Régénérés par `python3 -I tools/test-flowmap.py --demo` |
| `static/js/circuit.js` | Modèle : nœuds d'îlot, appareils, voisinage ; modèle d'une pièce ouverte (`CX.roomSlots`) |
| `static/js/circuit-iso.js` | Six emplacements et leurs pistes ; dalle avec appareils ; îlots dans un focus machine ; focus pièce |
| `static/js/views.js`, `static/css/flows.css`, `static/index.html` | Boutons, bandeau, adresses, fiche d'une pièce ; retrait de l'ancien mode et de « Clients du NAS » |
| `static/js/lan.js` | Champ « Pièce » de la fiche d'un appareil |
| `static/js/flows.js` | Retrait de la classe `Galaxy` (plus utilisée) |
| `tools/visu-flux.js` | Contrôles visuels adaptés et nouveaux (îlots, focus pièce, adresses) |
| `README.md`, `CLAUDE.md` | Section datée du lot 2 ; phrases du lot 1 devenues fausses corrigées |

---

### Task 1: registre — champ « Pièce », sa saisie, liste des appareils à ranger

**Files:** modifier `infradash/lan.py` (`set_meta` l. 85-117, `publish` l. 445-502), `server.py:315`, `static/js/lan.js` (`openDevice` l. 135-181, `saveDevice` l. 182-193), `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: `lan._clean(s, n)`, `lan._REG`, `lan._lock`, `slow.lan_inventory`.
- Produces:
  - `lan.ROOM_MAX = 32` ; `lan.clean_room(s) -> str` = `_clean(s, ROOM_MAX)`.
  - `lan.set_meta` accepte le champ `"room"` : `r["room"] = clean_room(fields["room"])` (chaîne vide = sans pièce).
  - chaque appareil de `slow.lan_inventory.devices` porte `"room": str` (chaîne vide si aucune).
  - `server.py` : la liste des champs acceptés devient `("name", "icon", "cat", "note", "trusted", "conn", "room")`.
  - `lan._roster(inventory, reg) -> list[dict]`, **pure** et tolérante (entrée qui n'est pas une liste ou un dictionnaire : ignorée), et `lan.roster() -> list[dict]` qui lui passe `slow.lan_inventory.devices` et une copie de `_REG` prise sous `_lock`. Un élément par appareil, trié par `mac` :
    `{"mac": str, "ip": str | None, "name": str, "icon": str, "cat": str, "room": str, "alive": bool, "infra": str | None, "conn": "wired" | "wifi" | "", "ms": float | None, "last_seen": float | None}`.
    - appareil de l'inventaire : champs recopiés ; `conn` = `link.type` s'il vaut `wired` ou `wifi`, sinon `""` ; `ms` = `rtt.avg` si c'est un nombre, sinon `None`.
    - appareil du registre **rangé dans une pièce mais absent de l'inventaire** (éteint depuis longtemps : `publish()` ne parcourt que la table ARP et le scan) : `ip None`, `alive False`, `infra None`, `ms None`, `name` = `name` du registre, à défaut `hostname`, à défaut « Appareil inconnu », `icon` = celle du registre ou `"unknown"`, `cat` = celle du registre ou « Autres », `conn` = celle du registre ou `""`, `last_seen` = celui du registre. Sans cela une pièce afficherait « 3/3 présents » au lieu de « 3/4 ».
  - fiche d'un appareil (`#lan`) : sous le champ « Famille » (`#dv-cat`), un champ `<input id="dv-room" maxlength="32" list="dv-rooms">` d'étiquette « Pièce », avec `<datalist id="dv-rooms">` des pièces déjà saisies (valeurs distinctes de `room` dans l'inventaire, triées), et l'aide « Range l'appareil dans une pièce : elle apparaît dans Flux live. Vide = sans pièce. » ; `saveDevice` envoie `room`.

- [ ] **Step 1 : tests.** Dans `tools/test-flowmap.py`, section « registre : pièce » (`from infradash import lan` : l'import ne fait que lire le registre) :
  - `lan.clean_room("  Salon\t") == "Salon"` ; `lan.clean_room(None) == ""` ; `lan.clean_room(12) == "12"` ; `len(lan.clean_room("x" * 40)) == 32` ; `"<" not in lan.clean_room('a<b>&"c')` et `">"` non plus ;
  - `_roster` sur un inventaire de deux appareils (l'un avec `link: {"type": "wifi"}` et `rtt: {"avg": 4.2}`, l'autre avec `link: {"type": "unknown"}` et `rtt: None`) et un registre de quatre entrées (les deux mêmes, une troisième rangée dans « Cave » de nom « Congélateur » et `last_seen` 500.0, une quatrième sans pièce) → 3 éléments ; le premier a `conn == "wifi"` et `ms == 4.2`, le deuxième `conn == ""` et `ms is None`, le troisième `alive is False`, `ip is None`, `room == "Cave"`, `name == "Congélateur"`, `last_seen == 500.0` ; la quatrième entrée est absente ;
  - `lan._roster([], {}) == []` ; `lan._roster(None, None) == []` ; `lan._roster(["x", {"mac": "aa"}], {"bb": "y"})` ne lève pas.
- [ ] **Step 2 :** `python3 -I tools/test-flowmap.py` → échec (`clean_room` absent).
- [ ] **Step 3 :** écrire `ROOM_MAX`, `clean_room`, `_roster`, `roster` ; brancher `room` dans `set_meta`, `publish` et `server.py`. `git diff` ne doit montrer aucune ligne contenant `subprocess`, `ping` ou `ssh`.
- [ ] **Step 4 :** fiche : champ, liste de propositions, envoi. Le texte est écrit avec `esc()` comme les autres champs.
- [ ] **Step 5 :** C1, C2 et C3 passent. Serveur de test lancé (comme en C4), vérifier la route sans rien écrire (adresse MAC inconnue du registre) :

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{"mac":"02:00:00:00:00:01","room":"Salon"}' http://127.0.0.1:7070/api/lan/device
# attendu : 403
curl -s -X POST -H 'X-InfraDash: 1' -H 'Content-Type: application/json' -d '{"mac":"02:00:00:00:00:01","room":"Salon"}' http://127.0.0.1:7070/api/lan/device
# attendu : {"ok": false, "error": "appareil inconnu : lancez d'abord un scan"}
```

  Si la vue `#lan` de la session cloud liste un appareil, ouvrir sa fiche avec Playwright et capturer le champ « Pièce » ; sinon l'écrire dans le compte rendu (la saisie se valide sur le homelab).
- [ ] **Step 6 :** commit « Réseau local : champ « Pièce » d'un appareil ».

### Task 2: composition des îlots (fonction pure)

**Files:** modifier `infradash/flowmap.py`, `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: le format d'un élément de `lan.roster()` (tâche 1).
- Produces, dans `flowmap.py` :
  - `ISLET_MAX = 6` ; `ISLET_RECENT = 86400` ; `MACHINES = ("nas", "homelab", "clawhost", "ha", "box")` (valeurs de `infra` déjà dessinées comme machines) ; `FAMILIES = ("Réseau", "Multimédia", "Maison connectée", "Mobiles", "Ordinateurs & serveurs", "Autres")` (copie de `lan.CATS` : `flowmap` reste un module pur, il n'importe pas `lan`).
  - `islets(devices, now) -> list[dict]`, **pure**, sans exception quelle que soit l'entrée. Au plus 6 éléments `{"id": "lan1" … "lan6", "label": str, "group": "room" | "family" | "none" | "rest", "devices": [appareil, …]}`, les appareils d'un îlot triés par nom (sans tenir compte de la casse) puis identifiant.
  - appareil normalisé : `{"id", "ip", "name", "icon", "cat", "room", "alive", "infra", "conn", "ms"}`. `id` = `mac` (texte non vide exigé, sinon l'entrée est ignorée ; en cas de doublon, la première gagne) ; `name` texte non vide, sinon « Appareil inconnu » ; `icon` texte, sinon `"unknown"` ; `cat` dans `FAMILIES`, sinon « Autres » ; `room` texte sans espaces de bord, sinon `""` ; `alive` vrai seulement pour `True` ; `conn` dans `("wired", "wifi")`, sinon `""` ; `ms` nombre ou `None`.

  Règles (spec § 6.3, arbitrages 2 et 3) :
  - un appareil dont `infra` est dans `MACHINES` n'entre dans aucun îlot, même rangé dans une pièce ; `infra == "pc"` est un appareil comme les autres ;
  - **pièce** : tous les appareils qui portent ce `room`, présents ou non, quel que soit `last_seen`. Deux écritures égales à la casse près sont la même pièce ; le libellé est la plus petite des écritures dans l'ordre des chaînes ;
  - **sans pièce** : gardé s'il est `alive`, ou si `now - last_seen <= ISLET_RECENT` (`last_seen` ou `now` absent : seuls les `alive` restent) ; regroupés par famille, familles vides ignorées ;
  - ordre des pièces : alphabétique, sans tenir compte de la casse ni des accents (`unicodedata.normalize("NFKD", …)`), l'écriture brute départage ; ordre des familles : celui de `FAMILIES` ;
  - emplacements, avec `R` pièces, `F` familles non vides, `U` = « il reste des appareils sans pièce » :
    - `R + (1 si U) <= 6` et `R + F <= 6` → les pièces, puis les familles (libellé = nom de la famille, `group "family"`) ;
    - `R + (1 si U) <= 6` et `R + F > 6` → les pièces, puis un seul îlot « Sans pièce » (`group "none"`) avec tous les appareils sans pièce ;
    - `R + (1 si U) > 6` → les **cinq** pièces qui comptent le plus d'appareils rangés (à égalité, l'ordre alphabétique), placées par ordre alphabétique, puis « Le reste de la maison » (`group "rest"`) : les appareils des autres pièces et les appareils sans pièce gardés ;
  - les identifiants suivent l'ordre obtenu : `lan1`, `lan2`… Aucun appareil : `[]`.

- [ ] **Step 1 : tests.** Fabrique `dev = lambda mac, name, room="", cat="Autres", ip=None, alive=True, icon="unknown", infra=None, conn="", ms=None, last_seen=None: {...}` et `NOW = 1_000_000.0`. Contrôles (un par ligne, sur `[(i["id"], i["label"], i["group"], [d["id"] for d in i["devices"]]) for i in islets(...)]`) :
  - **pièce** : deux appareils dans « Salon », l'un `alive`, l'autre non avec `last_seen = NOW - 10 * 86400` → un seul îlot `("lan1", "Salon", "room", …)` avec les deux ;
  - **famille** : deux appareils sans pièce, `alive`, familles « Mobiles » et « Multimédia » → `lan1` « Multimédia », `lan2` « Mobiles » (`group "family"`) ;
  - **24 h** : sans pièce et non `alive`, `last_seen = NOW - 86400` → gardé ; `NOW - 86401` → absent ; `last_seen None` → absent ;
  - **machines exclues** : un appareil par valeur de `MACHINES`, chacun rangé dans « Salon » → `[]` ; avec `infra="pc"` → présent ;
  - **fusion 1** : pièces « Salon », « bureau », « Écurie » + familles « Réseau », « Mobiles », « Autres » → 6 îlots, libellés dans l'ordre `bureau, Écurie, Salon, Réseau, Mobiles, Autres` ;
  - **fusion 2** : les mêmes 3 pièces + 4 familles → 4 îlots, le dernier `("lan4", "Sans pièce", "none", …)` avec tous les appareils sans pièce ;
  - **fusion 3** : 7 pièces `A` (1 appareil), `B` (3), `C` (2), `D` (2), `E` (1), `F` (1), `G` (4) + 1 appareil sans pièce → libellés `A, B, C, D, G, Le reste de la maison` ; le dernier (`group "rest"`) contient les appareils de `E`, de `F` et l'appareil sans pièce ;
  - **six pièces et un appareil sans pièce** → 5 pièces + « Le reste de la maison » ; **six pièces, rien d'autre** → les 6 pièces ;
  - **l'ordre ne dépend pas de la présence** : inverser `alive` sur tous les appareils rangés, ou mélanger la liste d'entrée, ne change ni les identifiants, ni les libellés, ni la composition ;
  - **casse** : « Salon » et « salon » → un seul îlot de libellé « Salon » ;
  - **noms extrêmes** : `room="   "` → traité comme sans pièce ; une pièce nommée « Autres » à côté de la famille « Autres » → deux îlots distincts (`group "room"` puis `"family"`), sans exception ; une pièce nommée `a<b>&"c` → libellé rendu tel quel ;
  - **robustesse** : `islets(None, None) == []` ; `islets(["x", 3, {"mac": 3}, {"mac": "a", "room": 5, "cat": 7, "last_seen": "hier"}], "x")` ne lève pas ;
  - `list(flowmap.FAMILIES) == lan.CATS`.
- [ ] **Step 2 :** lancer le test → échec (`islets` absent).
- [ ] **Step 3 :** écrire les constantes, la normalisation et `islets`.
- [ ] **Step 4 :** C1 et C3 passent.
- [ ] **Step 5 :** commit « Flux live : composition des îlots (pièces, familles, fusions) ».

### Task 3: carte des flux — appareils et flux par îlot

**Files:** modifier `infradash/flowmap.py` (`_nas_conns` l. 169-192, `_apps` l. 233-278, `_rank` l. 322-345, `build` l. 381-fin), `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: `islets(devices, now)` (tâche 2) ; `inp["devices"]` au format de `lan.roster()` (tâche 1) ; `inp["t"]` comme `now`.
- Produces: `build(inp)` reste pure et sans exception. **Quand `inp` contient la clé `devices`** (une liste, même vide ; toute autre valeur vaut liste vide), la carte prend sa nouvelle forme ; **sans cette clé, la sortie du lot 1 est inchangée** (ancien chemin, retiré à la tâche 8 ; `inputs()` ne fournit pas encore la clé). Nouvelle forme :
  - `nodes` : les 8 machines (plus de `lan`) et, par îlot, `"lanN": {"label", "kind": "islet", "group", "up": None, "rate", "est", "present", "total"}` ; `present` et `total` comptent ses appareils ;
  - `tracks` : les 10 pistes fixes (celles du lot 1 moins `homelab-lan` et `nas-lan`), puis, par îlot et dans l'ordre des îlots, `homelab-lanN` et `nas-lanN` ;
  - `flows` : identifiants `h:{serveur}>lanN:{proto}` (mesuré), `l:homelab>lanN:tailscale`, `a:nas:{application}>lanN:{proto}` ;
  - `apps[].peers[].node` vaut `lanN` pour un îlot ;
  - `devices` : `[{"id", "name", "icon", "cat", "room", "islet", "present", "conn", "ms", "rate", "est", "links": [{"host", "proto", "app", "ab", "ba", "rate", "est"}]}]`, dans l'ordre des îlots puis de leurs appareils. `ab` = du serveur vers l'appareil. Aucune adresse IP dans la sortie ;
  - `present` : entier, somme des `present` des îlots.

  Règles :
  - **adresse → appareil** : parmi les appareils rangés dans un îlot qui ont une `ip` ; si deux portent la même adresse, celui qui est `alive`, puis le plus petit identifiant. Une adresse que `node_of` classe `"lan"` et qu'aucun appareil ne porte devient `"autre"` : aucun flux dessiné (arbitrage 4) ;
  - **sockets des serveurs** (homelab, NAS) : les octets par port de chaque pair du réseau local vont à son appareil (lien mesuré, `app None`) ; l'îlot reçoit la somme de ses appareils par protocole ;
  - **Tailscale du PC** : l'arête `homelab → pc` de la topologie va à l'appareil dont `infra == "pc"` (lien `proto "tailscale"`) ; sans cet appareil, elle n'est pas dessinée ;
  - **applications du NAS** : `_nas_conns` garde l'appareil du pair (clé `(pair, protocole)` où `pair` est un nœud ou un appareil). Part de chaque clé = débit du conteneur × ses connexions ÷ toutes les connexions du conteneur (règle du lot 1). Le lien d'un **appareil** est estimé dès que le conteneur a plus d'une clé ; la part d'un **îlot** (pair de l'application, flux, piste) est estimée dès que le conteneur a plus d'un couple `(nœud, protocole)` une fois les appareils regroupés par îlot. Un conteneur qui n'échange qu'avec deux appareils du même îlot, par un seul protocole, donne donc un flux d'îlot **mesuré** et deux liens d'appareil **estimés** ;
  - un lien de débit nul n'est pas gardé ; liens d'un appareil triés par débit décroissant, puis serveur, protocole, application ;
  - appareil : `rate` = somme de ses liens, `est` = l'un d'eux est estimé, `present` = `alive` ou `rate > 0` (arbitrage 5) ;
  - îlot : `rate` = somme des flux qui y aboutissent, `est` = l'un d'eux est estimé ; un îlot n'a pas de capacité : sa piste hérite de la charge du port de son serveur (règle du lot 1, inchangée) ;
  - serveur injoignable : comme au lot 1, ses relevés sont ignorés ; les appareils restent listés ;
  - `_rank` (arbitrage 9) : le destinataire d'une ligne d'application est son pair le plus fort **hors** `voisins` et hors serveurs injoignables (`off`) ; s'il n'en reste aucun, `b` et `proto` valent `None`.

- [ ] **Step 1 : tests.** Ajouter `D3, D4 = "192.168.2.52", "192.168.2.53"` et la situation de base de cette tâche :

```python
def maison(**plus):
    """Deux serveurs joignables, cinq appareils : Salon (télé, téléphone), Bureau (PC, prise éteinte), une enceinte sans pièce."""
    inp = {"t": NOW, "homelab": {"cpu": 1}, "nas": {"cpu": 1},
           "topology": {"nodes": {}, "edges": [up("homelab", 1000, 1000), up("nas", 1000, 1000)]},
           "devices": [dev("ex-tv", "Télé", "Salon", "Multimédia", D1, icon="tv", conn="wired", ms=1.5),
                       dev("ex-tel", "Téléphone", "Salon", "Mobiles", D2, icon="phone", conn="wifi"),
                       dev("ex-pc", "PC fixe", "Bureau", "Ordinateurs & serveurs", D3, icon="pc", infra="pc"),
                       dev("ex-prise", "Prise", "Bureau", "Maison connectée", alive=False, icon="plug"),
                       dev("ex-enceinte", "Enceinte", "", "Multimédia", D4, icon="speaker")]}
    inp.update(plus)
    return inp
```

  Îlots attendus : `lan1` « Bureau », `lan2` « Salon », `lan3` « Multimédia ». Contrôles :
  - **forme** : `"lan" not in fm["nodes"]` ; `len(fm["nodes"]) == 11` ; `[t["id"] for t in fm["tracks"]][10:] == ["homelab-lan1", "nas-lan1", "homelab-lan2", "nas-lan2", "homelab-lan3", "nas-lan3"]` ; `fm["nodes"]["lan1"]` a `present == 1`, `total == 2`, `group == "room"` ; `fm["present"] == 4` ;
  - **sockets** : avec `nas_peers={D1: peer({445: [100.0, 10.0]}), D2: peer({445: [50.0, 5.0]})}` → un flux `h:nas>lan2:smb` de `ab == 150`, `ba == 15`, `est False` ; l'appareil `ex-tv` a `links == [{"host": "nas", "proto": "smb", "app": None, "ab": 100, "ba": 10, "rate": 110, "est": False}]` ; la piste `nas-lan2` a `rate == 165` ; le nœud `lan2` a `rate == 165` et `est False` ;
  - **adresse inconnue** : ajouter `"192.168.2.99": peer({445: [900.0, 0.0]})` à `nas_peers` → mêmes flux, aucune exception, aucun flux dont `b == "lan"` ou `b == "autre"` ;
  - **application du NAS, un seul îlot** : `nas_containers=[cont("jellyfin", 300, 900, "172.18.0.5")]`, `conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, D2, "172.18.0.5", 443, "172.18.0.5")]` → un seul flux `a:nas:jellyfin>lan2:…`, `rate == 1200`, `est False` ; `ex-tv` a un lien `app == "jellyfin"`, `ab == 675`, `ba == 225`, `est True` ; `ex-tel` : `ab == 225`, `ba == 75`, `est True` ; le pair de l'application est `{"node": "lan2", …, "rate": 1200, "est": False}` ;
  - **application du NAS, un îlot et Internet** : remplacer la seconde ligne par `ct(1, PUB1, "172.18.0.5", 443, "172.18.0.5")` → flux vers `lan2` et vers `internet`, tous deux `est True` ; nœud `lan2` `est True` ;
  - **Tailscale du PC** : `topology.edges` + `ts("pc", 40, 60)` → flux `l:homelab>lan1:tailscale` de `rate == 100` et un lien `proto == "tailscale"` sur `ex-pc` ; sans l'appareil `ex-pc` dans `devices` → aucun flux `tailscale` vers un îlot ;
  - **présence** : `ex-prise` (`alive False`) reçoit l'adresse `"192.168.2.54"` et le NAS a un pair à cette adresse → `present True` et `lan1` passe à `present == 2` ; sans échange, `ex-enceinte` a `rate == 0`, `links == []`, `present True` ;
  - **même adresse** : deux appareils en `D1`, l'un `alive`, l'autre non → les liens vont à celui qui est `alive` ;
  - **NAS injoignable** : `maison(nas={"down": True}, nas_peers=…)` → aucun flux partant du NAS ; `len(fm["devices"]) == 5` ;
  - **aucune adresse dans la carte** : `json.dumps(build(maison(...)))` ne contient ni motif `\d+\.\d+\.\d+\.\d+` ni motif `([0-9a-f]{2}:){5}` ;
  - **robustesse** : `build({"devices": "x"})`, `build({"devices": [None, 3, {"mac": "a", "ip": 7}], "nas_peers": {D1: "x"}})` → pas d'exception, 8 nœuds de machines, `devices` est une liste ;
  - **ancien chemin intact** : `"lan" in build(base())["nodes"]` et les jeux d'exemple sont toujours à jour (le test le vérifie déjà sans `--demo`) ;
  - **classement** : conteneur du NAS dont les connexions vont surtout à clawhost et un peu à Internet, clawhost injoignable → la ligne de l'application a `b == "internet"` ; seulement vers clawhost → `b is None`.
- [ ] **Step 2 :** lancer le test → échec.
- [ ] **Step 3 :** écrire le nouveau chemin de `build` (résolution adresse → appareil, flux et liens, pistes d'îlot, nœuds, `devices`, `present`), adapter `_nas_conns` et `_apps`, corriger `_rank`. Mettre à jour l'en-tête du module (nœuds, pistes, appareils).
- [ ] **Step 4 :** C1 et C3 passent ; `git status --short` ne montre aucun fichier de `static/demo/` modifié.
- [ ] **Step 5 :** commit « Flux live : la carte des flux descend jusqu'aux appareils ».

### Task 4: enregistrement par appareil

**Files:** modifier `infradash/vm.py` (`flowmap_series` l. 43-84), `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: la carte de la tâche 3 (`tracks`, `apps[].peers`, `devices[].links`, `devices[].present`).
- Produces: `vm.flowmap_series(fm)` reste pure, `[]` pour une carte absente, et sans exception. En plus du lot 1 :
  - une piste dont `b` est un îlot (`lan1` … `lan6`) n'est pas écrite sous son nom : ses brins sont **additionnés** sous `track = "<a>-lan"` (`homelab-lan`, `nas-lan`, les noms du lot 1), par protocole et par sens ; `est = "1"` si l'un des brins additionnés est estimé ;
  - `fm_app_peer_bytes` : un pair `lanN` est écrit `peer = "lan"`, valeurs additionnées par (machine, application, protocole) ;
  - `fm_dev_bytes{dev, host, proto, dir, est}` : par appareil, les liens additionnés par (serveur, protocole) ; `dir = "ab"` du serveur vers l'appareil, `"ba"` le retour ; valeur écrite seulement si elle est > 0 ; `est = "1"` si l'un des liens additionnés est estimé ;
  - `fm_dev_present{dev}` : `1` ou `0`, pour chaque appareil de la carte ;
  - `dev` = l'identifiant de l'appareil (son adresse MAC sur le homelab). **Aucune étiquette** ne contient un identifiant d'îlot ni un nom de pièce (spec § 6.4 : rien par îlot).

- [ ] **Step 1 : tests**, sur `s = vm.flowmap_series(flowmap.build(maison(nas_peers=…, nas_containers=…, conntrack=…)))` (entrées de la tâche 3) :
  - aucune valeur d'étiquette ne correspond à `lan[1-6]` (expression `(^|-)lan[1-6]$`) ni ne vaut « Salon » ou « Bureau » ;
  - la somme des `fm_strand_bytes` de `track == "nas-lan"` égale la somme des `ab + ba` des pistes `nas-lanN` de la carte ;
  - la somme des `fm_dev_bytes` égale la somme des `rate` des appareils ; pour `ex-tv`, `host "nas"`, `proto "smb"` : `dir "ab"` vaut 100, `dir "ba"` vaut 10, `est "0"` ;
  - `fm_dev_present` : autant de séries que d'appareils, valeurs dans `{0, 1}`, `ex-prise` vaut 0 ;
  - une carte de l'ancien chemin (`build(base())`) donne exactement les mêmes séries qu'avant cette tâche (les tests du lot 1 restent tels quels) ;
  - `vm.flowmap_series({"devices": "x", "tracks": [{"b": "lan1", "strands": "y"}]})` et une carte dont `devices` contient `None`, `3` et `{"links": "z"}` → pas d'exception.
- [ ] **Step 2 :** lancer le test → échec.
- [ ] **Step 3 :** compléter `flowmap_series`. `vm.push` et la garde d'instance de test (`server.py:112-113`) ne changent pas.
- [ ] **Step 4 :** C1 et C3 passent.
- [ ] **Step 5 :** commit « Flux live : enregistrement par appareil, rien par îlot ».

### Task 5: bascule — la vue d'ensemble dessine les îlots

**Files:** modifier `infradash/flowmap.py` (`inputs` l. 366-378), `tools/test-flowmap.py` (jeux d'exemple), `static/js/circuit.js` (`DRAW`, `TRACKS`, `model`, `NEIGH`, `setFocus`, `stats`), `static/js/circuit-iso.js` (`GP`, `ROUTE`, `PILL_T`, `LABEL_OFF`, `islet`, `sub2`, `anchors`, `pick`), `static/js/views.js` (l. 52-56, 66, 98-100, 190, 306), `tools/visu-flux.js` ; régénérer `static/demo/flowmap-calme.json` et `flowmap-sature.json`.

**Interfaces:**
- Consumes: la carte de la tâche 3 ; `lan.roster()` (tâche 1) ; le dessin des pièces de la maquette (`iso.js:93-128` `GAD` et `gadget`, `iso.js:130-142` `roomDraw`).
- Produces:
  - `flowmap.inputs()` ajoute `"devices": lan.roster()` (import de `lan` **dans** la fonction, pour que le module reste pur à l'import). À partir d'ici le serveur publie toujours la nouvelle forme.
  - Jeux d'exemple : `DEMOS = {"calme": maison_calme, "sature": maison_sature}`, deux situations qui ajoutent des appareils inventés (`ex-…`, adresses `192.168.2.x` en entrée seulement) à `base()` et à `sature()` :
    - `maison_calme` : **six îlots** (pièces « Bureau », « Chambre », « Salle de cinéma », « Salon » ; familles « Maison connectée » et « Mobiles ») ; « Salon » compte **11 appareils** dont 3 prises (`plug`) et 2 ampoules (`bulb`), un appareil hors ligne et au moins deux appareils qui échangent avec le NAS (un par `nas_peers`, un par `conntrack`) ; « Chambre » est entièrement hors ligne ; le PC fixe (`infra="pc"`) est dans « Bureau » ;
    - `maison_sature` : **trois îlots** (2 pièces, dont une nommée `a<b>&"c`, et 5 familles non vides, donc « Sans pièce ») ; un appareil nommé `<i>x</i>`.
  - `circuit.js` :
    - `DRAW` et `LABELS` perdent `lan` ; `TRACKS` (repli sans carte) = les 10 pistes fixes ; `CX.isIslet(id)` = `/^lan[1-6]$/.test(id)` ;
    - `model()` ajoute, pour chaque nœud d'îlot de la carte, dans l'ordre `lan1` … `lan6` : `M.nodes[id]` avec `kind: "room"`, `col: "#D7DBE2"`, `group`, `present`, `total`, et `devs` = ses appareils (ceux de `fm.devices` dont `islet === id`, dans l'ordre reçu), chacun avec un débit affiché lissé (`shown`) comme les nœuds ; `M.rooms` = identifiants d'îlot dans l'ordre ; `M.devices[id]` ;
    - `CX.neigh(fm, id) -> string[]` remplace la lecture directe de `NEIGH` (y compris dans `views.js`) : le voisinage fixe d'une machine, sans `lan`, suivi pour `homelab` et `nas` des îlots de la carte dans l'ordre ; pour un îlot : `["homelab", "nas"]` ;
    - `stats()` gagne `rooms` (identifiants d'îlot dessinés) et `labels` (`{id: [x, y, largeur, hauteur]}` en pixels du canevas, le rectangle de l'étiquette de chaque nœud de la vue d'ensemble, relevé au dessin).
  - `circuit-iso.js` :
    - **six emplacements fixes**, `lan1` … `lan6`, lus de gauche à droite à l'écran ; l'emplacement d'un îlot est celui de son identifiant, qu'il y ait deux îlots ou six (les autres restent vides) ; pour chacun, les tracés `homelab-lanN` et `nas-lanN`. Positions, échelle des dalles et tracés sont laissés au constructeur (spec § 10 ; la maquette en place quatre : `[4.5, 13.6]`, `[8.5, 13.4]`, `[13.4, 10.6]`, `[16.0, 7.3]`), sous quatre conditions vérifiées : aucun tracé ne traverse une machine ni une dalle ; deux tracés ne se longent pas (ils peuvent se croiser) ; à 1280 px et 1500 px aucune étiquette n'en recouvre une autre ; les machines du lot 1 ne bougent pas ;
    - **dalle** : la dalle à deux murets existante (`islet`), teinte neutre, avec ses appareils posés dessus — au plus 6 objets, les 6 premiers de `devs`, à place fixe ; un appareil hors ligne est dessiné estompé (opacité 0,32, comme la maquette) ; une pièce sans aucun appareil présent est estompée en entier ;
    - objet dessiné selon l'icône du registre :

      | Icône | Dessin de la maquette |
      |---|---|
      | `tv`, `pc`, `laptop`, `tablet`, `phone` | la forme du même nom |
      | `watch` | `phone`, plus petit |
      | `speaker`, `camera`, `printer`, `plug`, `thermo`, `bulb` | la forme du même nom |
      | `gamepad` | `console` |
      | `server`, `nas`, `router`, `wifi`, `lock`, `home`, `cloud`, `claw`, `unknown`, toute autre valeur | `boitier` (boîtier neutre) |

    - **étiquette** : le libellé de l'îlot, puis « 3/4 présents » suivi de ` · ≈ 1,2 Mo/s` s'il échange avec un serveur (« ≈ » seulement si estimé) ; rien d'autre, et pas de seconde ligne en attente de mesures ;
    - un îlot se survole et se clique comme une machine.
  - `views.js` :
    - `flowAddr()` : une machine → son focus ; `lan` **ou un identifiant d'îlot** → l'ancien mode « Réseau local », qui reste en place jusqu'à la tâche 7 (le focus pièce) ; le reste → vue d'ensemble ;
    - `#fl-nodes` : les 8 machines, puis un bouton par îlot de la carte (libellé de la carte, écrit avec `esc()`) ;
    - bandeau : « Appareils présents » lit `fm.present` ;
    - `FL_HINT.over` = « Clique une machine ou une pièce pour l'ouvrir ».
  - focus machine : les îlots de `CX.neigh` s'ajoutent aux pairs de devant ; leur mise en place soignée est l'objet de la tâche 6.

- [ ] **Step 1 :** écrire `maison_calme` et `maison_sature`, brancher `DEMOS`, ajouter au test : `len(islets)` vaut 6 puis 3 ; « Sans pièce » est le dernier îlot de `maison_sature` ; les deux cartes ne contiennent ni adresse IP ni adresse MAC ; `python3 -I tools/test-flowmap.py --demo` régénère les deux fichiers, puis le test sans option passe.
- [ ] **Step 2 :** brancher `inputs()`. C1 et C3 passent.
- [ ] **Step 3 : contrôles visuels d'abord.** Dans `tools/visu-flux.js` : adapter les contrôles qui comptaient l'îlot unique (l. 86-95 : 22 pistes pour « calme » ; l. 119 : 14 boutons ; l. 412 ; l. 521-541 et 563-593 : le voisin `lan` devient `lan1`) et ajouter :
  - « six îlots : chacun à son emplacement, aucune étiquette n'en recouvre une autre » à 1500 et 1280 px (les rectangles de `stats().labels` ne se chevauchent pas deux à deux ; `stats().rooms` vaut `lan1` … `lan6`) ; captures `ensemble-1500`, `ensemble-1280` ;
  - « relevés changeants : les îlots et leurs appareils ne changent pas de place » (avec l'aide `churn` : présence et débits modifiés à chaque relevé, `stats().at` des îlots identique du premier au dernier) ;
  - « jeu « sature » : trois îlots dont « Sans pièce », noms hostiles inertes » (aucun élément `<i>` ni `<b>` créé dans le panneau, libellé affiché tel quel) ; capture `sature-ensemble-1500` ;
  - « sans jeu d'exemple : aucun îlot, « en attente de mesures », aucune erreur » ;
  - « clic sur un îlot : le mode « Réseau local » s'ouvre » (comportement provisoire).
  Lancer C4 → les nouveaux contrôles échouent.
- [ ] **Step 4 :** écrire le modèle (`circuit.js`), le dessin (`circuit-iso.js`) et le panneau (`views.js`).
- [ ] **Step 5 :** C2 puis C4 passent. Ouvrir les captures `ensemble-1500`, `ensemble-1280`, `sature-ensemble-1500`, `calme-800` et `calme-420` et vérifier à l'œil les quatre conditions des emplacements ; corriger et relancer si besoin.
- [ ] **Step 6 :** commit « Flux live : les appareils en îlots sur la vue d'ensemble ».

### Task 6: focus machine — les îlots parmi les pairs

**Files:** modifier `static/js/circuit.js` (`focusModel`), `static/js/circuit-iso.js` (`peerPos`, `buildFocus`, `drawFocus`), `static/js/views.js` (`flPeers`), `tools/visu-flux.js`.

**Interfaces:**
- Consumes: `CX.neigh(fm, id)`, `M.rooms`, les nœuds d'îlot (tâche 5) ; `focusModel(M, id, st, now)` et `CX.steady` (correctif du 2026-12-11).
- Produces:
  - `focusModel` renvoie en plus `rooms` : les îlots voisins, dans l'ordre `lan1` … `lan6` ; ils ne sont plus dans `left` ni `right`. Le plafond de 8 lignes ne change pas ;
  - dans le focus du Homelab ou du NAS, les îlots forment un **troisième groupe** de pairs, à part des machines : chacun dessiné en petite dalle avec son libellé, à une place fixe donnée par son numéro (l'îlot `lan4` est toujours à la quatrième place, même s'il n'y a que quatre îlots) ; un îlot sans échange avec la machine est en retrait (opacité 0,5), comme un pair calme ;
  - cliquer un îlot dans un focus ouvre ce que la vue d'ensemble ouvre pour lui (le mode provisoire à cette tâche, le focus pièce après la tâche 7) ;
  - « Parle avec » : une pastille par îlot voisin, à la suite des machines, avec la classe `fl-quiet` et le titre « aucun échange en ce moment » sans échange.

- [ ] **Step 1 : contrôles visuels.** Dans `tools/visu-flux.js` :
  - étendre « relevés changeants : le focus garde ses pairs à leur place et ses barres dans l'ordre » aux six îlots (jeu « calme », focus Homelab puis NAS) ;
  - « focus Homelab avec six îlots : aucune étiquette de pair n'en recouvre une autre » à 1500, 1280 et 1000 px (exposer dans `stats().labels` les rectangles des étiquettes du focus) ; captures `focus-homelab-ilots-1500`, `-1280`, `-1000` ;
  - « Parle avec : les îlots après les machines, les calmes en retrait ».
  Lancer C4 → échec.
- [ ] **Step 2 :** écrire le troisième groupe (modèle, places, dessin, pastilles).
- [ ] **Step 3 :** C2 puis C4 passent ; relire les trois captures et `focus-nas-420` (pas de débordement, pas d'îlot coupé).
- [ ] **Step 4 :** commit « Flux live : les pièces parmi les pairs d'une machine ».

### Task 7: focus pièce

**Files:** modifier `static/js/circuit.js` (`setFocus`, `setData`, modèle d'une pièce), `static/js/circuit-iso.js` (dessin d'une pièce ouverte), `static/js/views.js` (`flowAddr`, `applyFlowAddr`, fiche d'une pièce), `static/css/flows.css`, `static/index.html` (bloc de la fiche si le balisage actuel ne suffit pas), `tools/visu-flux.js`.

**Interfaces:**
- Consumes: `M.nodes[lanN].devs`, `M.devices`, les pistes `homelab-lanN` et `nas-lanN` (tâche 5) ; `CX.steady`, `CX.steadyState` ; le focus pièce de la maquette (`iso.js:331` `slotX`, `iso.js:355-360` `hub`, `iso.js:361-416` ; panneau `main.js:112-127`, `152-156`, `177-184`).
- Produces:
  - `CX.devState(d) -> "rate" | "quiet" | "off"` : `"off"` si l'appareil n'est pas présent ; `"rate"` si son débit est > 0 ; sinon `"quiet"`. Textes : le débit (« ≈ » seulement si estimé), « rien vers les serveurs », « hors ligne » ;
  - `CX.roomSlots(devs, st, now) -> [{key, label, icon, n, devs, present, rate, est, proto}]`, **au plus 8 objets** :
    - 8 appareils ou moins : un objet par appareil (`key "d:" + id`), dans l'ordre reçu (par nom) ;
    - plus de 8 : les appareils de même icône forment un objet (`key "g:" + icône`, libellé « Prises ×3 » d'après la table ci-dessous) ; une icône portée par un seul appareil reste cet appareil ; objets triés par libellé ;
    - s'il reste plus de 8 objets : `CX.steady(st, …, now, { max: 8 })`, les objets qui ont un appareil présent passant devant à égalité ;
    - `present` = nombre d'appareils présents de l'objet, `rate` = leur somme, `est` = l'un est estimé, `proto` = protocole du lien le plus fort (`null` sans lien) ;
    - pluriels : `server` « Serveurs », `nas` « NAS », `pc` « PC », `laptop` « Portables », `phone` « Téléphones », `tablet` « Tablettes », `watch` « Montres », `tv` « Télés », `speaker` « Enceintes », `camera` « Caméras », `printer` « Imprimantes », `bulb` « Ampoules », `plug` « Prises », `thermo` « Thermostats », `gamepad` « Consoles », `router` « Routeurs », `wifi` « Bornes Wi-Fi », `lock` « Serrures », `home` « Box domotiques », `cloud` « Services en ligne », `claw` « Mini-PC », toute autre valeur « Appareils » ;
  - `Circuit.setFocus("lanN")` est accepté quand l'îlot existe dans la carte ; `stats().slots` = les `key` des objets dessinés, dans l'ordre ;
  - **dessin** : le point d'accès de la pièce à la place de la machine ouverte ; chaque objet en grand à sa place (`slotX` de la maquette), relié au point d'accès par un fil : allumé à la couleur du protocole et parcouru de paquets quand il échange, éteint sinon, estompé (0,32) s'il est hors ligne ; sous chaque objet, son nom puis son état, précédé de « Wi-Fi · » ou « filaire · » quand la liaison est connue ; pour un groupe : « 2/3 présents » puis le débit ou « rien vers les serveurs », ou « hors ligne » si aucun n'est présent. Les deux pairs `homelab` et `nas`, à place fixe, reliés au point d'accès par les brins de leur piste ; un pair sans échange est en retrait ; cliquer un pair ouvre son focus. Un fil fantôme part du point d'accès vers le fond, avec la pastille « direct vers Internet · non mesuré », toujours visible. Les appareils ne sont pas cliquables ;
  - **adresses** : `#flows/lanN` ouvre le focus de l'îlot s'il existe ; s'il n'existe pas (ou plus : l'utilisateur a rangé ses appareils), retour à la vue d'ensemble et adresse réécrite en `#flows`. `Échap` et « ← Vue d'ensemble » referment. Un clic sur un îlot (canevas, bouton, pastille « Parle avec ») ouvre désormais son focus, plus le mode provisoire ;
  - **fiche de la pièce** (panneau) : son libellé ; tuiles « Appareils présents » (`3/4`), « Débit avec les serveurs » (débit, « ≈ » si estimé ; « rien vers les serveurs » à zéro), « Filaire / Wi-Fi » (`2 / 5`, tuile absente si aucune liaison n'est connue), « Temps de réponse moyen » (moyenne des `ms` des appareils présents qui en ont un ; tuile absente sinon) ; la note mot pour mot (Global Constraints) ; « Appareils » : la liste **complète**, par nom, une ligne par appareil (nom, liaison, état), ligne estompée si hors ligne, mise à jour sans reconstruire la liste (`syncList`) ; « Parle avec » : Homelab et NAS ; « Aller plus loin » : « Réseau local » → `#lan`. Tout texte venu de la carte passe par `esc()`.

- [ ] **Step 1 : contrôles visuels.** Dans `tools/visu-flux.js` :
  - « focus pièce (1500, 1280, 800 px) : clic sur l'îlot, adresse `#flows/lan4`, appareils, trois états, fil fantôme, fiche » : le panneau contient « rien vers les serveurs », « hors ligne », un débit, la note, « Réseau local » ; jamais « au repos » ; captures `piece-salon-<largeur>` ;
  - « pièce de plus de 8 appareils : « Prises ×3 » et « Ampoules ×2 », liste complète dans la fiche » (`stats().slots` contient `g:plug` et `g:bulb`, a 8 éléments au plus ; la liste de la fiche a 11 lignes) ;
  - « `CX.roomSlots` : 8 appareils sans regroupement, 9 avec ; plus de 8 objets : huit gardés, à place tenue » (fonction appelée dans la page sur des listes écrites à la main) ;
  - « relevés changeants : dans une pièce ouverte, aucun objet ne change de place et aucun groupe ne se défait » (`churn` sur les débits et la présence, `stats().slots` identique) ;
  - « pièce entièrement hors ligne (« Chambre ») : tout est estompé, « hors ligne » partout, 0/N présents » ; capture `piece-chambre-1500` ;
  - « jeu « sature » : pièce et appareil aux noms hostiles, texte inerte » ;
  - « adresses : `#flows/lan2` chargée directement ; `#flows/lan6` sans sixième îlot (jeu « sature ») et `#flows/lan7` → vue d'ensemble ; l'îlot ouvert disparaît de la carte → vue d'ensemble » (remplacer la carte par une carte à deux îlots pendant que `lan4` est ouvert) ;
  - « focus pièce à 420 px et animations réduites : aucune erreur, pas de débordement » ; capture `piece-salon-420` ;
  - remplacer le contrôle provisoire « clic sur un îlot : le mode « Réseau local » s'ouvre » par l'ouverture du focus.
  Lancer C4 → échec.
- [ ] **Step 2 :** écrire `devState`, `roomSlots`, le modèle et le dessin de la pièce.
- [ ] **Step 3 :** écrire les adresses et la fiche.
- [ ] **Step 4 :** C2 puis C4 passent ; relire les captures `piece-salon-1500`, `piece-salon-1280`, `piece-salon-420`, `piece-chambre-1500` : aucun nom ne recouvre son voisin, le fil fantôme et sa pastille sont lisibles, les pairs sont à leur place.
- [ ] **Step 5 :** commit « Flux live : une pièce s'ouvre comme une machine ».

### Task 8: retrait de l'ancien mode « Réseau local », de « Clients du NAS » et de l'ancien chemin

**Files:** modifier `infradash/flowmap.py` (`NODES`, `TRACKS`, `LABELS`, `KINDS`, `inputs`, `build`), `tools/test-flowmap.py`, `static/js/views.js` (l. 66-80, 84-91, 346-370), `static/js/flows.js` (classe `Galaxy`, l. 347-488), `static/index.html` (`#fl-lan` l. 142-143, carte « Clients du NAS » l. 146, bouton `#ns-schema` l. 337), `static/css/flows.css` (`.fl-lan` l. 86, 120-121), `tools/visu-flux.js` (l. 300-313, 621-635, 721-729).

**Interfaces:**
- Consumes: tout ce qui précède ; plus rien ne doit lire le nœud `lan`.
- Produces:
  - `flowmap` : `NODES` = les 8 machines, `TRACKS` = les 10 pistes fixes, `lan` retiré de `LABELS` et `KINDS` ; `build` n'a plus qu'un chemin : une clé `devices` absente vaut liste vide ; `inputs()` ne calcule plus `lan_present`. `node_of` rend toujours `"lan"` pour une adresse du réseau local (c'est `build` qui la résout) ;
  - vue : plus de mode « Réseau local » (`FLOW_LAN`, `FLOW_VIEW.lan`, `FL_HINT.lan`, `#fl-lan`, `.fl-lan`), plus de `galaxyData`, de `LAN_FLAG`, ni des fonctions `lanDevices` et `lanBad` de `views.js` si plus rien ne les appelle (`window.lanDevices` de `lan.js` est une autre fonction : la garder) ; classe `Galaxy` supprimée ; carte « Clients du NAS » (`#flow-clients`) supprimée avec son code ;
  - `#flows/lan` ouvre la **vue d'ensemble** (adresse réécrite en `#flows`) ; le bouton « Voir le schéma » de « Réseau local » mène à `#flows` ;
  - `lan.js:140` (« Débit avec le NAS » de la fiche d'un appareil, lu dans `S.topology.clients`) et le graphique `#ch-net-live` restent.

- [ ] **Step 1 : tests.** Dans `tools/test-flowmap.py`, réécrire chaque contrôle du lot 1 qui lisait le nœud `lan`, une piste `homelab-lan` / `nas-lan` ou un flux `…>lan:…` sur une situation avec appareils (même règle vérifiée, identifiant `lanN`) ; « 9 nœuds, 12 pistes » devient « 8 machines + îlots, 10 pistes + 2 par îlot » ; `build({})` et `build(None)` → 8 nœuds, 10 pistes, `devices == []`, `present == 0`. Aucun contrôle n'est supprimé sans équivalent : le nombre affiché sur la dernière ligne ne baisse pas. Lancer → échec.
- [ ] **Step 2 :** retirer l'ancien chemin de `flowmap.py`. C1 et C3 passent ; les jeux d'exemple sont toujours à jour.
- [ ] **Step 3 : contrôles visuels.** Supprimer le contrôle « mode « Réseau local » » ; « adresses chargées directement » : `#flows/lan` → vue d'ensemble, adresse `#flows` ; « réseau local : « Voir le schéma » » → vue d'ensemble ; ajouter « plus de carte « Clients du NAS » ni de schéma « Réseau local » dans la page ».
- [ ] **Step 4 :** retirer le code de la vue. Vérifier qu'il ne reste rien :

```bash
grep -rn "Galaxy\|galaxyData\|fl-lan\|flow-clients\|FLOW_LAN\|LAN_FLAG" static/ server.py infradash/ tools/visu-flux.js
# attendu : aucune ligne
```

- [ ] **Step 5 :** C2 puis C4 passent ; l'accueil et « Sauvegardes » se chargent toujours sans erreur (contrôles existants).
- [ ] **Step 6 :** commit « Flux live : retrait de l'ancien schéma « Réseau local » et de « Clients du NAS » ».

### Task 9: documentation et contrôle complet

**Files:** modifier `README.md` (nouvelle section après « Flux live : circuit en relief, lot 1 (2026-12-11) », l. 1817), `CLAUDE.md` (paragraphe « Lancer l'interface dans le cloud »).

**Interfaces:**
- Consumes: le comportement livré par les tâches 1 à 8.
- Produces: la section « Flux live : pièces et appareils, lot 2 (2026-12-11) », à la forme des précédentes (spec § 12).

- [ ] **Step 1 :** écrire la section :
  - **où le voir** : `#flows`, un îlot par pièce, clic pour l'ouvrir, `#flows/lanN` ;
  - **mise en service progressive** : au premier chargement, les appareils sont regroupés par famille ; pour créer une pièce : « Réseau local » → fiche d'un appareil → « Pièce » → Enregistrer ; les six emplacements et les trois règles de fusion, en mots simples ;
  - **ce que la vue ne fait pas** : le trafic direct d'un appareil vers Internet n'est pas mesuré ; le DNS n'est pas réparti par appareil ; un appareil que « Réseau local » ne connaît pas encore n'est pas dessiné, son trafic reste dans « Non attribué » ; les parts d'un conteneur du NAS entre appareils sont estimées (« ≈ ») ; l'adresse `#flows/lanN` désigne un emplacement, pas une pièce ;
  - **enregistrement** : séries `fm_dev_bytes` et `fm_dev_present` (étiquette `dev` = adresse MAC), rien par îlot ; elles restent dans VictoriaMetrics, sur le homelab ;
  - **ce qui a disparu** : le schéma « Réseau local » de Flux live, le tableau « Clients du NAS », `#flows/lan` (ouvre la vue d'ensemble) ;
  - **vérifier après mise en service** (bloc par commande) : `git pull`, redémarrage, santé, puis

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; print(fm["present"], [(k, v["label"], v["present"], v["total"]) for k, v in fm["nodes"].items() if v["kind"] == "islet"])'
```

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{"mac":"02:00:00:00:00:01","room":"Salon"}' http://127.0.0.1:7070/api/lan/device
```

```bash
curl -fsS 'http://127.0.0.1:8428/api/v1/series?match[]=fm_dev_present' | head -c 400
```

    avec ce que chacune doit afficher (une liste d'îlots ; `403` ; des séries après une minute) ;
  - **retour arrière** : revenir au commit précédent ; le champ `room` resté dans `data/devices.json` est ignoré par l'ancienne version ; les séries ajoutées peuvent rester.
- [ ] **Step 2 :** dans la section du lot 1, corriger les phrases devenues fausses (îlot provisoire « Appareils du réseau local », mode « Réseau local » conservé, tableau « Clients du NAS » sous la scène) par un renvoi à la section du lot 2. Dans `CLAUDE.md`, compléter la ligne de la vue « Flux live » avec un exemple de focus pièce (`http://127.0.0.1:7070/?demo=calme#flows/lan4`). La commande de vérification de `CLAUDE.md` ne change pas (`test-flowmap.py` y est déjà).
- [ ] **Step 3 : contrôle complet.** C1, C2, C3, C4, `bash -n run.sh install-autostart.sh tools/clawhost-ro-setup.sh` ; relire toutes les captures du dossier de C4 ; `git status --short` vide après commit ; port 7070 libre.
- [ ] **Step 4 :** commit « Flux live, lot 2 : documentation ».

---

## Lots suivants

- **Lot 3 — calques** latence et destinations Internet, ligne de diagnostic du § 5.6.
- **Lot 4 — frise** : lecture de l'historique (dont `fm_dev_bytes` et `fm_dev_present`, regroupés avec le rangement du jour), tête de lecture, relecture ; le graphique temps réel `#ch-net-live` disparaît.
