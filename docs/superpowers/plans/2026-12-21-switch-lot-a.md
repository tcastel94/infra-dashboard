# Switch D-Link, lot A (relevé SNMP et carte « Switch ») — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** relever le switch DGS-1100-16 en SNMP v2c (lecture seule) toutes les 15 s et montrer ses 16 ports, leur rôle, leurs
débits et leurs erreurs dans « Réseau local », avec le port de chaque appareil sur sa fiche.

**Architecture:** `infradash/snmp.py` (nouveau) code et décode les messages SNMP v2c (GetRequest et GetNextRequest
seulement) et parcourt une table en tolérant le désordre ; il ne sait rien du switch. `infradash/switch.py` (nouveau) lit
le switch par `snmp.py`, calcule débits, erreurs, rôles des ports et lien de chaque appareil, publie `STATE slow.switch` et
offre `snapshot()` à `lan.publish`, qui ajoute un champ `sw` à chaque appareil. L'interface lit ces deux états ; aucune
route nouvelle, rien dans VictoriaMetrics.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans bibliothèque nouvelle ; tests `tools/test-switch.py`
(nouveau) lancé par `python3 -I` ; contrôle visuel `tools/visu-switch.js` (nouveau, Playwright, session cloud seulement).

**Spec:** `docs/superpowers/specs/2026-12-21-switch-cablage-design.md`, lot A (§ 6). Validée par l'utilisateur le
2026-12-21, avec son accord explicite pour le nouvel accès SNMP v2c en lecture seule (UDP 161) du homelab vers le switch.

## Arbitrages du plan (ce que la spec laissait ouvert)

1. **Deux fichiers** : `snmp.py` (protocole, générique, testable seul) et `switch.py` (métier du switch). Même logique que
   `wifi.parse` / `wifi.run` : le pur d'un côté, le réseau de l'autre.
2. **Rôles et liens calculés par `switch.py`**, qui lit `STATE slow.lan_inventory` et `wifi.node_macs()` ; `lan.py` lit
   seulement `switch.snapshot()`. `switch.py` n'importe pas `lan` (pas d'import circulaire).
3. **Relevé rapide par colonnes** : un parcours GetNext par colonne (`ifOperStatus`, `ifInOctets`, `ifOutOctets`,
   `ifInErrors`), environ 70 petites requêtes en 0,2 s. Une seule grosse GetRequest risquerait le refus « tooBig »
   selon le nombre de valeurs que le firmware accepte par requête.
4. **Port éteint** : `role` `None`, `label` « Éteint », débits `None`, `macs` `[]`.
5. **La MAC qui donne son rôle au port** (MAC du routeur sur le port routeur, MAC de nœud du répéteur sur le port
   répéteur) a le lien « direct » ; les autres MAC de ce port ont « routeur » ou « répéteur ».
6. **Libellé du port calculé côté serveur** (`label`), échappé par l'interface comme tout texte.
7. **Erreurs** : écart compté entre deux relevés réussis, modulo 2³², sauf au premier relevé et après un redémarrage
   du switch (un compteur d'erreurs ne fait pas deux tours en un intervalle).
8. **Parcours arrêté sur un OID répété** : table marquée incomplète (le switch tourne en rond, des entrées manquent
   peut-être).
9. **Contrôle visuel** : `tools/visu-switch.js`, sur le modèle de `tools/visu-flux.js`.

## Global Constraints

- `CLAUDE.md`, mot pour mot : « **Lecture seule par défaut** : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur n'est passée à un shell. » SNMP : GetRequest (`0xA0`) et GetNextRequest (`0xA1`) seulement ; aucune SetRequest (`0xA3`) ne peut être fabriquée. Hôte fixe `192.168.2.2` (entrée `KNOWN_IPS` dont la clé est `"switch"`), port UDP 161, jamais un paramètre. `remedy.py`, `agenda.py`, `pilot.py`, `tgbot.py`, `maint.py`, `ssh.py`, `nas.py`, `netscan.py`, `flowmap.py` ne sont pas modifiés.
- **Aucune route HTTP nouvelle**, aucune route existante modifiée.
- « **Sans dépendance** : Python 3 standard uniquement (pas de pip) » ; aucun outil externe (`snmpwalk` interdit en production).
- « **Jamais de faux « corrigé »** » : un débit inconnu vaut `None` et s'affiche « à confirmer », jamais 0. Relevé plus vieux que `STALE_S = 45` s : débits `None` ; plus vieux que `DOWN_S = 180` s : « injoignable ».
- Secrets : `~/.config/infradash/switch.json` reste hors dépôt. La communauté n'apparaît que dans les datagrammes envoyés au switch : ni dans `STATE`, ni dans le journal, ni dans un message d'erreur, ni dans un `print`. Rien de `data/` ni `logs/` n'est commité.
- Exemples de test : MAC fictives `02:00:00:00:00:NN`, adresses IP de documentation `192.0.2.x`, communauté d'exemple `"exemple"` ; aucune valeur réelle.
- Valeurs exactes : `FAST_S = 15`, `SLOW_EVERY = 4`, `STALE_S = 45`, `DOWN_S = 180`, `ERR_WINDOW_S = 3600`, `ERR_JOURNAL_MIN = 10`, plafond de débit = vitesse du port × `1.05`, `WALK_MAX_ROWS = 2048`, `WALK_MAX_S = 5.0`, délai `2.0` s et `1` nouvelle tentative par requête, communauté de 1 à 64 caractères dans `0x21`–`0x7E`.
- Textes exacts : `"communauté illisible dans switch.json"`, `"switch injoignable (aucune réponse SNMP)"`, `"relevé du switch incomplet (noms des ports ou table MAC)"`, `"Switch injoignable"`, `"Switch de nouveau joignable"`, `"Port N : X nouvelles erreurs en réception sur la dernière heure (câble ?)"`, `"Routeur"`, `"Répéteur"`, `"Éteint"`, `"Silencieux"`, `"Inconnu"`, `"à confirmer"`, `"table MAC incomplète"`, `"traversant le switch"`, `"Switch : ports, débits et table MAC (15 s)"`, `"(NetScan)"`.
- Code, commentaires, interface et doc en français. Nouvelle section datée dans `README.md`.
- Chaque commit se termine par les deux lignes :
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01QJG7oyP1eemGcdohMWGG5p`
- Contrôles (depuis `/home/user/infra-dashboard`) :
  - C1 : `python3 -m py_compile server.py infradash/*.py tools/exec-setup.py && find . -name __pycache__ -type d -prune -exec rm -rf {} + && python3 -I tools/test-switch.py && python3 -I tools/test-wifi.py && python3 -I tools/test-flowmap.py`
  - C2 : `for f in static/js/*.js tools/visu-flux.js tools/visu-switch.js; do [ -f "$f" ] && { node --check "$f" || echo "ÉCHEC $f"; }; done`
  - C3 : `python3 -I tools/test-watch.py && python3 -I tools/test-night.py && python3 -I tools/test-maint.py && python3 -I tools/test-agenda.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-remedy.py && python3 -I tools/test-pilot.py`
  - C4 (tâches d'interface) : port 7070 libre, `INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py &` puis `SRV=$!`, `node tools/visu-switch.js <dossier hors dépôt>` et `node tools/visu-flux.js <dossier hors dépôt>` (dernière ligne « N contrôles passés. », aucune ligne « ÉCHEC »), puis `kill "$SRV"`.
- Les tests ne touchent pas `data/` : `STATE.event` est remplacé par une fonction qui note ses appels dans une liste.

## Review Focus

1. **Communauté inhabituelle** dans `switch.json` (`"p@ss!#1"`, 64 caractères) : acceptée ; 65 caractères, espace, vide, nombre : refusée. Dans tous les cas, elle n'apparaît dans aucun état publié, aucun évènement, aucun message (Tâche 3).
2. **Switch qui redémarre entre deux relevés** (`sysUpTime` diminue, compteurs repartis de zéro) : débits « à confirmer » et erreurs non comptées pour ce relevé, normal au suivant ; jamais un pic de 4 Gb/s (Tâches 2 et 3).
3. **Datagramme parasite** (autre identifiant de requête, trame tronquée, étiquette de PDU inattendue) : ignoré ; la requête attend la bonne réponse ou rend `None` au délai (Tâche 1).
4. **Démarrage d'InfraDash** : inventaire pas encore publié, Wi-Fi jamais lu. Pas d'exception, aucun port « routeur » ni « répéteur » inventé, et un port à plusieurs adresses ne donne jamais « direct » (Tâche 2).
5. **Table MAC abîmée** : adresse sur le port du pont 0, port du pont inconnu, index de 5 ou 8 nombres, nombre > 255 : entrée ignorée, le reste gardé (Tâche 2).

---

### Task 1: protocole SNMP v2c (`snmp.py`)

**Files:**
- Create: `infradash/snmp.py`
- Create: `tools/test-switch.py`
- Modify: `CLAUDE.md` (ligne « Règles de veille… » des vérifications : ajouter `&& python3 -I tools/test-switch.py`)

**Interfaces:**
- Produces : constantes `NO_SUCH_OBJECT = "noSuchObject"`, `NO_SUCH_INSTANCE = "noSuchInstance"`, `END_OF_MIB = "endOfMibView"` (des `str` : une OCTET STRING décodée est un `bytes`, pas de confusion possible) ; `_PDU = {"get": 0xA0, "next": 0xA1}` (seule table d'étiquettes de requête) ;
  `encode_request(kind: str, community: str, oids: list[tuple[int, ...]], request_id: int) -> bytes` (`ValueError` si `kind` n'est pas une clé de `_PDU`) ;
  `decode_response(data: bytes) -> dict | None` = `{"request_id": int, "error_status": int, "error_index": int, "varbinds": [(tuple, valeur)]}` ; valeur : `int` (INTEGER signé, Counter32, Gauge32, TimeTicks, Counter64), `bytes` (OCTET STRING), `str` « a.b.c.d » (IpAddress), `tuple` (OID), `None` (NULL ou type inconnu), ou l'une des trois constantes d'exception ; `None` si la trame n'est pas un GetResponse (`0xA2`) SNMP v2c (version 1) lisible ; ne lève jamais d'exception ;
  `udp_query(host: str, community: str, port: int = 161, timeout: float = 2.0, retries: int = 1) -> Callable[[str, list[tuple]], dict | None]` ;
  `get(query, oids: list[tuple]) -> dict[tuple, valeur] | None` ;
  `walk(query, root: tuple, max_rows: int = 2048, max_s: float = 5.0, clock=time.monotonic) -> tuple[list[tuple[tuple, valeur]], bool]` (lignes dans l'ordre d'arrivée, complet oui/non).

- [ ] **Step 1: écrire `tools/test-switch.py`** sur le modèle de `tools/test-wifi.py` (en-tête `@author : Jeff Pomponne`, `check(name, cond)` qui sort en 1 au premier échec, dernière ligne `print(f"{NB[0]} tests passés.")`). Le fichier définit un petit codeur de test `tlv(tag, contenu)` pour fabriquer des réponses, et un **agent simulé** `FakeAgent(table: dict[tuple, valeur], order: list[tuple] | None = None)` dont la méthode `query(kind, oids)` répond comme un switch : `"get"` → valeur ou `NO_SUCH_INSTANCE` ; `"next"` → l'OID suivant dans l'ordre croissant, ou, si `order` est donné, l'élément qui suit dans `order` (la racine donne `order[0]`, le dernier donne le premier OID hors de la table) ; au-delà de tout → `END_OF_MIB`. Tests :

```python
REQ = bytes.fromhex("30 29 02 01 01 04 06 70 75 62 6c 69 63 a1 1c 02 02 04 d2 02 01 00 02 01 00 30 10 30 0e 06 0a 2b 06 01 02 01 11 04 03 01 02 05 00")
check("requête GetNext : octets exacts", snmp.encode_request("next", "public", [(1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 2)], 1234) == REQ)
check("requête Get : étiquette 0xA0", snmp.encode_request("get", "public", [(1, 3, 6, 1, 2, 1, 1, 3, 0)], 7)[13] == 0xA0)
check("aucune autre requête possible", set(snmp._PDU.values()) == {0xA0, 0xA1})
src = open(snmp.__file__, encoding="utf-8").read().lower()
check("aucune SetRequest dans le module", "0xa3" not in src and "\\xa3" not in src)
# OID à grands sous-identifiants (octet de MAC 236, valeur 2³²-1), en aller-retour par une réponse fabriquée
```
  Et, chacun avec son exemple :
  - `encode_request("set", …)`, `("bulk", …)`, `("", …)` → `ValueError` ;
  - OID `(1,3,6,1,2,1,17,4,3,1,2,2,0,0,0,0,236)` codé `06 11 2b 06 01 02 01 11 04 03 01 02 02 00 00 00 00 81 6c` ; `(1,3,4294967295)` codé `06 06 2b 8f ff ff ff 7f` (vérifiés en décodant une réponse qui les contient) ;
  - décodage : Counter32 `41 05 00 ff ff ff ff` → `4294967295` ; INTEGER `02 01 ff` → `-1` ; TimeTicks, Gauge32, Counter64 (`46 09 00 ff…ff` → `2**64-1`), IpAddress `40 04 c0 00 02 01` → `"192.0.2.1"`, OCTET STRING → `bytes`, NULL → `None`, `80 00` / `81 00` / `82 00` → les trois constantes ; longueur en forme longue (`81 xx`, `82 xx xx`) ;
  - trames refusées (`None`, sans exception) : vide, tronquée à chaque longueur de 1 à `len(trame) - 1`, longueur indéfinie `80`, version 0 (SNMP v1), étiquette de PDU `0xA0` ou `0xA3` à la place de `0xA2`, octets au hasard (200 tirages, graine fixe) ;
  - `walk` sur un `FakeAgent` ordonné de 16 lignes → 16 lignes, complet ; s'arrête à la sortie de la racine et sur `END_OF_MIB` (complet) ;
  - **motif réel du switch** (spec § 2) : 43 MAC `02:00:00:00:00:01` à `…:2b` (rang i = i-ième MAC par ordre croissant), `order` = les MAC aux rangs `11 24 14 29 19 34 20 12 6 39 21 30 25 42 31 9 13 32 40 1 10 15 17 28 2 16 36 4 5 37 38 22 27 23 3 26 8 7 33 41 43 35 18` → 43 lignes, dans cet ordre, complet ;
  - boucle (l'agent renvoie un OID déjà vu) → s'arrête, incomplet ; plafond 2048 lignes (agent sans fin) → incomplet ; plafond de temps (`clock` simulée qui avance de 1 s par appel, `max_s=5.0`) → incomplet ; `query` qui rend `None` → incomplet ; `error_status` non nul → incomplet ;
  - `get` : valeurs rendues par OID ; `None` si `query` rend `None` ;
  - `udp_query` contre un faux agent UDP lancé par le test sur `127.0.0.1` (port libre, fil séparé) : réponse correcte → décodée ; le faux agent envoie d'abord un datagramme avec un autre identifiant de requête, puis la bonne réponse → seule la bonne est rendue (Review Focus 3) ; faux agent muet, `timeout=0.2`, `retries=1` → `None` en moins de 1 s, deux datagrammes reçus par le faux agent ; trame tronquée puis rien → `None`.

- [ ] **Step 2: lancer** `python3 -I tools/test-switch.py` — attendu : échec à l'import de `infradash.snmp`.

- [ ] **Step 3: écrire `infradash/snmp.py`** : docstring d'en-tête en français (rôle, lecture seule : seules GetRequest et GetNextRequest existent, pourquoi aucune SetRequest ne peut sortir). La valeur de l'étiquette SetRequest n'est écrite nulle part dans le module, pas même en commentaire : le test la cherche dans tout le fichier. Codage BER : entier minimal en complément à deux, longueurs courtes et longues (jusqu'à 4 octets), OID en base 128 (premier octet `40 × a + b`). `udp_query` : identifiant de requête tiré par `random.SystemRandom().randint(1, 2**31 - 1)`, un socket UDP par appel, lecture jusqu'à la bonne réponse ou au délai, `OSError` → `None`. `walk` suit la chaîne de la spec (§ 6.1) : chaque GetNext repart du dernier OID reçu ; on garde toute réponse sous la racine même hors d'ordre ; arrêt sur sortie de racine ou `END_OF_MIB` (complet), sur OID répété, réponse absente, erreur ou plafond (incomplet).

- [ ] **Step 4: lancer** `python3 -I tools/test-switch.py` — attendu : « N tests passés. » ; puis C1.

- [ ] **Step 5: commit** (`infradash/snmp.py`, `tools/test-switch.py`, `CLAUDE.md`) : « Switch : client SNMP v2c en lecture seule (Get et GetNext) ».

### Task 2: calculs purs du switch (`switch.py`, partie sans réseau)

**Files:**
- Create: `infradash/switch.py` (en-tête, constantes, fonctions pures)
- Modify: `infradash/config.py` (`KNOWN_IPS` : `"192.168.2.2": ("switch", "Switch D-Link")`)
- Test: `tools/test-switch.py`

**Interfaces:**
- Consumes : rien du réseau.
- Produces : `HOST` (`KNOWN_IPS` clé `"switch"`), `PORT = 161`, `CFG_FILE` (`INFRADASH_SWITCH_FILE` ou `~/.config/infradash/switch.json`), les constantes des Global Constraints, les OID `SYS_DESCR (1,3,6,1,2,1,1,1,0)`, `SYS_UPTIME (1,3,6,1,2,1,1,3,0)`, `IF_DESCR (…2,2,1,2)`, `IF_SPEED (…2,2,1,5)`, `IF_OPER (…2,2,1,8)`, `IF_IN (…2,2,1,10)`, `IF_IN_ERR (…2,2,1,14)`, `IF_OUT (…2,2,1,16)` (préfixe `1,3,6,1,2,1`), `BASE_PORT (1,3,6,1,2,1,17,1,4,1,2)`, `FDB_PORT (1,3,6,1,2,1,17,4,3,1,2)`, `QFDB_PORT (1,3,6,1,2,1,17,7,1,2,2,1,2)` ;
  `load_cfg() -> tuple[dict | None, str | None]` = `({"community": str}, None)`, `(None, None)` sans fichier, `(None, "communauté illisible dans switch.json")` sinon ;
  `port_number(descr: str, ifindex: int) -> int` ;
  `rate_mbps(prev: int | None, cur: int | None, dt: float, speed_mbps: int | None, rebooted: bool) -> float | None` (arrondi à 3 décimales) ;
  `fdb_map(rows: list[tuple[tuple, int]], root: tuple, index_len: int, base: dict[int, int], numbers: dict[int, int]) -> dict[str, int]` (MAC → numéro de port affiché ; `index_len` 6 pour `FDB_PORT`, 7 pour `QFDB_PORT` dont le premier nombre est le numéro de FDB) ;
  `context(inventory: list | None, nodes: dict | None) -> dict` = `{"router": set, "repeaters": set, "machines": set, "known": set, "names": {mac: {"name": str, "room": str}}}` ;
  `port_roles(port_macs: dict[int, list[str]], up: dict[int, bool], ctx: dict) -> dict[int, str | None]` ;
  `device_links(port_macs, roles, ctx) -> dict[str, dict]` = `{mac: {"port": int, "role": "direct" | "partagé" | "routeur" | "répéteur", "others": int}}` ;
  `port_label(role: str | None, macs: list[str], ctx: dict) -> str` ;
  `clean_descr(v) -> str` (`sysDescr` : `bytes` ou `str` → caractères imprimables, espaces réduits, 64 caractères au plus).

- [ ] **Step 1: ajouter les tests** (le test pointe `switch.CFG_FILE` vers un dossier `tempfile.mkdtemp()`) :
  - `load_cfg` : absent → `(None, None)` ; `{"community": "exemple"}`, `"p@ss!#1"`, `"a" * 64` → acceptés ; `"a" * 65`, `"ex emple"`, `""`, `"é"`, `123`, clé absente, JSON abîmé, JSON liste → `(None, "communauté illisible dans switch.json")`, et le message ne contient jamais la valeur (Review Focus 1) ;
  - `port_number("D-Link Corporation DGS-1100-16 HW B1 firmware 1.00 Port 15", 15) == 15` ; `port_number("Port 3 ", 9) == 3` ; `port_number("CPU", 50) == 50` ;
  - `rate_mbps(1_000_000, 1_000_000 + 1_875_000, 15.0, 1000, False) == 1.0` ; tour de compteur `(2**32 - 1_000, 1_874_000, 15.0, 1000, False) == 1.0` ; `prev None` → `None` ; `rebooted True` → `None` (Review Focus 2) ; `dt 46` → `None` ; `dt 0` → `None` ; résultat > 1050 Mb/s sur un port 1000 → `None` ; vitesse `None` ou `0` → pas de plafond ;
  - `fdb_map` : MAC `02:00:00:00:00:0a` (index `2.0.0.0.0.10`) sur le port du pont 7, `base {7: 7}`, `numbers {7: 7}` → `{"02:00:00:00:00:0a": 7}` ; Q-BRIDGE (index `1.2.0.0.0.0.10`, `index_len=7`) → même résultat ; port du pont 0, port du pont absent de `base`, index de 5 ou 8 nombres, nombre 256 → entrées ignorées, les autres gardées (Review Focus 5) ;
  - `context` : appareil `infra == "box"` → `router` ; nœuds `{M1: "Box", M2: "Répéteur", M3: "Point d'accès 1"}` → `M1` dans `router`, `M2` dans `repeaters`, `M3` nulle part ; `infra` `nas`, `homelab`, `clawhost`, `ha` → `machines` ; `pc` → pas une machine ; `known True` → `known` ; `inventory None` et `nodes None` → ensembles vides, sans exception (Review Focus 4) ;
  - `port_roles`, priorité : port avec la MAC du routeur et une machine → `"routeur"` ; nœud répéteur + appareils → `"répéteur"` ; machine + adresse inconnue → `"machine"` ; appareils connus → `"appareils"` ; seulement des inconnues → `"inconnu"` ; actif sans MAC → `"silencieux"` ; éteint → `None` ;
  - `device_links` : MAC du routeur sur son port → `"direct"` ; NAS sur le port routeur → `"routeur"` ; client sur le port répéteur → `"répéteur"` ; seule MAC d'un port → `"direct"`, `others 0` ; trois MAC sur un port « appareils » → `"partagé"`, `others 2` ; contexte vide et 14 MAC sur un port → toutes `"partagé"`, aucune `"direct"` (Review Focus 4) ;
  - `port_label` : `"Routeur"`, `"Répéteur"`, `"Éteint"` (`None`), `"Silencieux"` ; machine → son nom d'inventaire ; un appareil connu → son nom ; trois appareils de la même pièce → `"Salle de cinéma · 3"` ; pièces différentes → `"3 appareils"` ; une inconnue → `"Inconnu"`, deux → `"2 adresses inconnues"` ; libellé coupé à 32 caractères ;
  - `clean_descr(b"DGS-1100-16\x00\x07  Gigabit\r\n")` → `"DGS-1100-16 Gigabit"` ; 200 caractères → 64.

- [ ] **Step 2: lancer** `python3 -I tools/test-switch.py` — attendu : ÉCHEC à l'import de `infradash.switch`.

- [ ] **Step 3: écrire** l'en-tête de `infradash/switch.py` (rôle, lecture seule, hôte fixe, réglage hors dépôt, communauté jamais affichée, intégration `loop("switch", 15, switch.run)` et état `slow.switch`) et les fonctions pures ci-dessus. `port_number` : nombre final de `descr` (`(\d+)\s*$`, de 1 à 999), sinon `ifindex`. Priorité des rôles : routeur, répéteur, machine, appareils, inconnu, silencieux. Ajouter l'entrée `KNOWN_IPS` (sans autre effet : `netscan._merge_lan` ne garde que les `infra` de sa table `_INFRA`).

- [ ] **Step 4: lancer** `python3 -I tools/test-switch.py` puis C1 et C3.

- [ ] **Step 5: commit** (`infradash/switch.py`, `infradash/config.py`, `tools/test-switch.py`) : « Switch : débits, table MAC, rôles des ports (calculs purs) ».

### Task 3: collecte, état publié et journal

**Files:**
- Modify: `infradash/switch.py` (`read_fast`, `read_slow`, `Tracker`, `run`, `snapshot`)
- Modify: `infradash/wifi.py` (MAC de nœud gardées en mémoire, `node_macs()`)
- Modify: `server.py` (import, `loop("switch", 15, switch.run, initial_delay=11)` juste après la boucle `wifi`)
- Test: `tools/test-switch.py`, `tools/test-wifi.py`

**Interfaces:**
- Consumes : `snmp.udp_query`, `snmp.get`, `snmp.walk` (Tâche 1) ; fonctions pures de la Tâche 2 ; `STATE.get("slow", "lan_inventory")` ; `wifi.node_macs()`.
- Produces :
  `wifi.node_macs() -> dict[str, str]` (MAC de nœud → libellé `"Box"`, `"Répéteur"`, `"Répéteur 2"`, `"Point d'accès 1"`… ; copie ; remplacée à chaque bon relevé, jamais vidée tant qu'InfraDash tourne, même sans `router.json`) ;
  `switch.read_fast(query) -> dict | None` = `{"uptime": int, "oper": {ifindex: int}, "in": {…}, "out": {…}, "errs": {…}}` ; commence par la GetRequest de `SYS_UPTIME` et rend `None` aussitôt si elle échoue ; `None` aussi si une colonne revient vide ;
  `switch.read_slow(query) -> dict | None` = `{"model": str, "ifdescr": {ifindex: str}, "speed": {ifindex: int}, "base": {port_du_pont: ifindex}, "fdb": {mac: port_affiché}, "fdb_complete": bool}` ; `QFDB_PORT` seulement si `FDB_PORT` revient vide ; `None` si `ifDescr` ou `base` revient vide ;
  `switch.Tracker().update(fast, slow, mono: float, wall: float, ctx: dict) -> tuple[dict, list[tuple[str, str, str]]]` = (valeur de `slow.switch`, évènements `(niveau, titre, détail)`) ;
  `switch.run() -> None` (ne lève jamais d'exception) ; `switch.snapshot(now=None) -> {"configured": bool, "fresh": bool, "t": float | None, "links": dict}` (`fresh` : `t` connu et `0 <= now - t <= STALE_S`) ;
  `STATE slow.switch` = `{"t": float | None, "status": "off" | "ok" | "error", "error": str, "model": str, "fdb_complete": bool, "total_mbps": float | None, "ports": [{"n", "up", "speed_mbps", "rx_mbps", "tx_mbps", "errors_total", "errors_hour", "errors_since", "role", "label", "macs"}]}` ; ports triés par `n` ; `status "off"` → `ports []`, `t None`.

- [ ] **Step 1: ajouter les tests.** Dans `tools/test-wifi.py` : après le relevé nominal, `wifi.node_macs() == {BOX: "Box", REP: "Répéteur"}` ; après suppression de `router.json` puis `run()`, toujours la même valeur. Dans `tools/test-switch.py`, avec un `FakeAgent` qui décrit un switch de 16 ports (MAC fictives, la table MAC dans le désordre) et des horloges simulées :
  - `read_fast` / `read_slow` sur le faux switch → valeurs attendues ; `sysUpTime` absent → `read_fast` rend `None` après une seule requête ;
  - ports publiés : seulement les interfaces atteintes par `base` (`dot1dBasePortIfIndex`) ; une 17e interface « CPU » présente dans `ifTable` mais absente de `base` n'apparaît pas ; 16 ports publiés, numérotés par `port_number` ;
  - `Tracker` : premier relevé → débits `None`, `status "ok"` ; second relevé 15 s plus tard → débits calculés ; `total_mbps` = somme des `rx_mbps` des ports actifs, `None` si l'un d'eux est `None` ; port éteint → `label "Éteint"`, débits `None`, `macs []` ;
  - redémarrage (`uptime` plus petit) → débits `None`, aucune erreur comptée ; relevé suivant normal (Review Focus 2) ;
  - erreurs : +3 puis +9 en une heure → `errors_hour 12`, `errors_since` = date du premier relevé tant que l'heure n'est pas écoulée, puis `None` ; un seul évènement `"Port 3 : 12 nouvelles erreurs en réception sur la dernière heure (câble ?)"` ; pas de second avant une heure ; 9 erreurs → aucun évènement ; premier relevé → aucun évènement ;
  - relevé raté (`fast None`) : `status "error"`, `error "switch injoignable (aucune réponse SNMP)"`, `t` inchangé, débits gardés jusqu'à 45 s puis `None` ; à 181 s sans réponse, un seul `("warn", "Switch injoignable", …)` ; au retour, un seul `("ok", "Switch de nouveau joignable", "")` ;
  - table MAC : une MAC absente d'un seul relevé lent garde son port ; absente deux fois de suite → retirée ; `fdb_complete False` publié tel quel ; jamais de relevé lent réussi → `status "error"`, `"relevé du switch incomplet (noms des ports ou table MAC)"` ;
  - `run()` avec `switch.json` absent → `slow.switch == {"t": None, "status": "off", …, "ports": []}`, aucune requête ; communauté refusée → `"error"` ; `snmp.udp_query` remplacé par une fabrique qui rend le `query` du faux switch et note `(host, community)` → hôte `"192.168.2.2"` ; `query` qui lève une exception → `"error"`, `run()` ne lève rien ;
  - **communauté jamais publiée** : `switch.json` = `{"community": "p@ss!#1"}`, relevés réussis puis ratés ; `"p@ss!#1"` absent de `json.dumps(STATE.get("slow", "switch"))`, de `json.dumps(snapshot())` et de chaque évènement noté (Review Focus 1) ;
  - `snapshot(now=t + 45)["fresh"] is True`, `snapshot(now=t + 46)["fresh"] is False` ; `links` = résultat de `device_links` du dernier relevé.

- [ ] **Step 2: lancer** `python3 -I tools/test-switch.py && python3 -I tools/test-wifi.py` — attendu : ÉCHEC sur `read_fast`.

- [ ] **Step 3: écrire** `read_fast`, `read_slow`, `Tracker`, `run`, `snapshot` et `wifi.node_macs()`. `run()` : `load_cfg` → `query = snmp.udp_query(HOST, communauté)` → relevé lent au premier passage, tant qu'aucun n'a réussi, puis un passage sur `SLOW_EVERY` → `ctx = context(STATE.get("slow", "lan_inventory").get("devices"), wifi.node_macs())` → `Tracker.update` → `STATE.set("slow", "switch", …)` et `STATE.event(niveau, "lan", titre, détail, "lan")` pour chaque évènement ; état du module sous un verrou, comme `wifi.py`. `dt` mesuré sur `time.monotonic()`, `t` publié en `time.time()`. Exception inattendue → `status "error"`, `"relevé du switch impossible (NomDuType)"`.

- [ ] **Step 4: brancher** `server.py` (import dans `from infradash import (…)`, boucle `switch` après `wifi`). Lancer C1 et C3.

- [ ] **Step 5: commit** (`infradash/switch.py`, `infradash/wifi.py`, `server.py`, `tools/test-switch.py`, `tools/test-wifi.py`) : « Switch : relevé toutes les 15 s, état publié et journal ».

### Task 4: port du switch de chaque appareil (`lan.py`)

**Files:**
- Modify: `infradash/lan.py` (import `switch`, `_sw_field`, champ `sw` dans `publish`)
- Test: `tools/test-switch.py`

**Interfaces:**
- Consumes : `switch.snapshot()` (Tâche 3).
- Produces : `lan._sw_field(mac: str, snap: dict) -> dict | None` ; champ `"sw"` de chaque appareil de `slow.lan_inventory` = `{"port": int, "role": str, "others": int}` ou `None` (relevé pas frais, switch non configuré, MAC absente de la table). `switch_port` (NetScan) reste publié tel quel.

- [ ] **Step 1: ajouter les tests** : `_sw_field(M, {"fresh": True, "links": {M: {"port": 16, "role": "direct", "others": 0}}}) == {"port": 16, "role": "direct", "others": 0}` ; `fresh False` → `None` ; MAC absente → `None` ; `snap` `{}` → `None` sans exception ; MAC en majuscules dans l'inventaire → trouvée (clé en minuscules).
- [ ] **Step 2: lancer** — attendu : ÉCHEC sur `_sw_field`.
- [ ] **Step 3: écrire** `_sw_field` et l'appel dans `publish()` (une seule lecture de `switch.snapshot()` par publication, à côté de `wifi.snapshot()`).
- [ ] **Step 4: lancer** C1 et C3.
- [ ] **Step 5: commit** (`infradash/lan.py`, `tools/test-switch.py`) : « Réseau local : port du switch de chaque appareil ».

### Task 5: carte « Switch » dans « Réseau local », jeux d'exemple, contrôle visuel

**Files:**
- Modify: `static/index.html` (`<div class="card" id="sw-card" hidden></div>` en premier dans `#v-lan` ; `#ns-kpis` reçoit la classe `mt`)
- Modify: `static/js/lan.js` (`renderSwitch()`, appelé par `renderLan2`)
- Modify: `static/css/lan.css`
- Create: `static/demo/switch-calme.json`, `static/demo/switch-sature.json`
- Create: `tools/visu-switch.js`

**Interfaces:**
- Consumes : `SL().switch` (Tâche 3), `inv()` et son champ `sw` (Tâche 4), `FLOW_DEMOS` (`views.js`), `ago`, `esc`, `nf0`, `nf1`, `fmtMbps`.
- Produces : `#sw-card` ; tuiles `.sw-port[data-port]` (classes `up` / `down`, `err` si `errors_hour >= 1`, `on` si dépliée) dans `.sw-face`, rangée du haut `.sw-row.top` (ports impairs), rangée du bas `.sw-row.bottom` (ports pairs) ; détail `#sw-detail` ; mention `#sw-demo` « données d'exemple ».

- [ ] **Step 1: écrire les jeux d'exemple** (forme exacte de `slow.switch`, `status "ok"`, `t` remplacé à l'affichage par l'heure courante, MAC fictives, 16 ports). `calme` : port 1 `"Inconnu"` (100 Mb/s), 2 `"Routeur"`, 3 `"Boîtier domotique"`, 7 `"clawhost"`, 8 `"Salle de cinéma · 3"`, 13 `"Raspberry"`, 15 `"Répéteur"`, 16 `"Homelab"`, les autres éteints. `sature` : mêmes ports, port 2 reçu 948 Mb/s, port 16 émis 930 Mb/s, port 3 `errors_hour 12`, `errors_total 330`, port 13 `rx_mbps null` (donc `total_mbps null`), `fdb_complete false`.
- [ ] **Step 2: écrire `tools/visu-switch.js`** (même squelette que `tools/visu-flux.js` : dossier de captures hors dépôt, erreurs de page ou de console = échec, « N contrôles passés. ») avec ces contrôles :
  - `/?demo=calme#lan` : `#sw-card` visible, `#sw-demo` dit « données d'exemple », 16 `.sw-port`, rangée du haut `1 3 5 … 15` et du bas `2 4 … 16` dans l'ordre ; tuile 16 contient « Homelab » ; en-tête contient « traversant le switch » ;
  - `/?demo=sature#lan` : tuile 3 porte un badge `.tag.warn` ; tuile 13 et l'en-tête disent « à confirmer » ; « table MAC incomplète » affiché ;
  - clic sur la tuile 8 → `#sw-detail` visible, contient « Port 8 » ; second clic → replié ;
  - `/#lan` sans jeu d'exemple (cloud, aucun `switch.json`) : `#sw-card` caché ;
  - largeur 420 px : `document.documentElement.scrollWidth <= innerWidth` (la façade défile dans sa carte si besoin) ; captures `calme-1500`, `sature-1500`, `calme-420`.
- [ ] **Step 3: lancer** C4 — attendu : ÉCHEC sur `#sw-card`.
- [ ] **Step 4: écrire `renderSwitch()`** et le style. Données : jeu d'exemple si `?demo=` est dans `FLOW_DEMOS` (chargé une fois par `fetch("/demo/switch-<nom>.json")`), sinon `SL().switch` ; carte cachée si absente ou `status "off"`. En-tête : modèle, « relevé il y a … », « traversant le switch : X Mb/s » (`total_mbps`, ou « à confirmer »), « table MAC incomplète » si `fdb_complete` faux. `status "error"` : carte grisée ; si `t` absent ou plus vieux que 180 s, « injoignable depuis HH:MM » (heure de `t`), sinon « relevé il y a … » suivi de l'erreur. Tuile : numéro, voyant, libellé (`esc`), « reçu X · émis Y » (attribut `title` : « vu du switch : reçu = envoyé par l'appareil »), « à confirmer » pour un port actif sans débit, badge « N err./h ». Détail d'un port : nom de chaque appareil de l'inventaire (bouton qui ouvre sa fiche) ou « adresse inconnue » ; port routeur ou répéteur : seulement « N appareils vus derrière ce port » ; ligne « erreurs en réception : X dans l'heure (depuis HH:MM si l'heure n'est pas écoulée), Y depuis le démarrage du switch ». Couleurs du thème existant (accent `#4A9EFF`).
- [ ] **Step 5: lancer** C2 puis C4 — attendu : « N contrôles passés. » pour les deux scripts ; regarder les captures.
- [ ] **Step 6: commit** (fichiers ci-dessus) : « Réseau local : carte Switch (16 ports, rôles, débits, erreurs) ».

### Task 6: fiche d'un appareil, Diagnostics, documentation

**Files:**
- Modify: `static/js/lan.js` (ligne « Switch » de la fiche, repli NetScan)
- Modify: `static/js/views.js` (libellé et état du collecteur `switch` dans Diagnostics)
- Modify: `README.md` (section « Switch : ports, débits et câblage réel (2026-12-21) »)
- Modify: `CLAUDE.md` (tableau des sessions cloud, contrôle visuel, règle du projet)
- Modify: `tools/visu-switch.js` (contrôle de la ligne Diagnostics)

**Interfaces:**
- Consumes : champ `sw` (Tâche 4), `SL().switch` (Tâche 3).

- [ ] **Step 1: ajouter au contrôle visuel** : `/#insights` (vue `#v-insights`, tableau `#in-coll`) : la ligne `switch` dit « Switch : ports, débits et table MAC (15 s) » et « non configuré ». Lancer C4 — attendu : ÉCHEC.
- [ ] **Step 2: écrire** la ligne de fiche, sous la ligne « Point d'accès » : `direct` → « Switch : port 16 · 1 000 Mb/s · reçu 1,2 Mb/s · émis 2,6 Mb/s » (valeurs du port dans `SL().switch.ports`, « à confirmer » si `null`) ; `partagé` → « Switch : port 8, avec 2 autres appareils (petit switch ou point d'accès en aval ?) » ; `routeur` / `répéteur` → « Switch : derrière le port 2 (routeur) » / « (répéteur) ». Sans `sw`, la ligne « Débit NetScan » garde « port switch X » suivi de « (NetScan) ». Diagnostics : libellé `"switch"` et état lu dans `SL().switch` comme pour `wifi` (« non configuré », ou l'erreur en rouge).
- [ ] **Step 3: documenter.** `README.md`, section datée sur le modèle de « Point d'accès Wi-Fi de chaque appareil » : Où le voir ; Ce que ça montre (rôles, « derrière le port », « traversant le switch », erreurs, « à confirmer ») ; Mise en service (interface du switch : Management → SNMP → SNMP Global Settings activé, communauté en lecture seule, **supprimer « private » en lecture-écriture**, Save → Save Configuration ; puis une commande qui écrit `switch.json` en mode 600 avec `read -rs`, sans que la communauté passe par l'écran, l'historique ou la ligne de commande d'un processus) ; Vérifier (`curl` de `/api/state` filtré par `python3` sur `slow.switch` : statut, ports, rôles, sans MAC ; `curl` de `/api/lan/inventory` : `sw` de quelques appareils) ; Retour arrière (supprimer `switch.json`, désactiver SNMP si voulu) ; Pièges (compteurs 32 bits, table MAC dans le désordre, communauté jamais collée dans un message, le répéteur est sur le port 15) ; Ce que la fonction ne fait pas. `CLAUDE.md` : ligne `Switch (switch.py, SNMP 192.168.2.2)` dans le tableau cloud (« Pas de réponse → « non configuré » sans `switch.json`, sinon « injoignable » ») ; `node tools/visu-switch.js <dossier hors dépôt>` à côté de `visu-flux.js` ; dans « Règles du projet » : « **Switch** (`snmp.py`, `switch.py`) : SNMP v2c GetRequest et GetNextRequest seulement, aucune SetRequest fabricable (accord de l'utilisateur du 2026-12-21 pour cet accès en lecture seule) ; communauté dans `~/.config/infradash/switch.json`, jamais affichée, publiée ni journalisée. »
- [ ] **Step 4: lancer** C1, C2, C3, C4 — attendu : tout passe.
- [ ] **Step 5: commit** (fichiers ci-dessus) : « Switch : fiche d'appareil, Diagnostics, documentation ».
