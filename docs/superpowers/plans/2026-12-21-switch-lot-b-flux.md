# Switch D-Link, lot B (câblage réel dans « Flux live ») — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** dessiner dans « Flux live » le vrai réseau (Routeur → Switch → serveurs, Home Assistant et Répéteur ; pièces reliées
par leurs vrais chemins), avec le débit que le switch mesure sur chaque câble et des conversations qui suivent le chemin
physique ; faire de « Home Assistant » le boîtier `192.168.2.243` partout.

**Architecture:** un nouveau module pur `infradash/cablage.py` porte les règles du câblage : rattachement de chaque appareil,
mémoire du dernier rattachement, câbles des pièces, chemin d'une conversation, mesures des câbles. `flowmap.inputs()`
rassemble les relevés déjà publiés (switch, routeur, inventaire) et tient la mémoire ; `flowmap.build()` reste pur et publie
pistes physiques, mesures, brin gris « non attribué » et un bloc `switch` (ports, sans MAC). Le navigateur redessine le plan
(objets Switch et Répéteur, tracés à la main vérifiés par un contrôle géométrique automatique) et adapte focus et panneau.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans bibliothèque nouvelle ; tests `tools/test-cablage.py`
(nouveau), `tools/test-flowmap.py`, `tools/test-watch.py`, lancés par `python3 -I` ; contrôle visuel `tools/visu-flux.js`
(Playwright, session cloud seulement).

**Spec:** `docs/superpowers/specs/2026-12-21-switch-lot-b-flux-design.md` (validée par l'utilisateur le 2026-12-21 ; câbles
du switch vers les pièces, Home Assistant = boîtier `192.168.2.243`).

## Arbitrages du plan (ce que la spec laissait ouvert)

1. **Module `cablage.py`** (pur, sans `STATE` ni horloge) pour les règles nouvelles ; `flowmap.py` (742 lignes) les appelle.
   Testé seul par `tools/test-cablage.py`, comme `snmp.py` par `test-switch.py`.
2. **La mémoire des rattachements vit dans `flowmap`** (`_ATTACH`, dictionnaire du module), mise à jour par `inputs()` ;
   `build()` la reçoit dans `inp["attach"]` et reste pur. Jamais publiée telle quelle, jamais écrite sur disque.
3. **Appareil sans rattachement connu** : s'il est dans une pièce « chemin à confirmer », ses conversations prennent ce câble ;
   dans une pièce qui a des câbles connus, elles ne sont pas dessinées (elles restent dans ses liens d'appareil et dans le gris
   des câbles mesurés qu'elles traversent) : jamais un appareil sur un câble qui n'est pas le sien. Cas rare (juste après un
   redémarrage, switch et routeur muets).
4. **Pièce desservie par plusieurs ports du switch** : un seul câble `switch-lanN`, étiqueté « ports 8 · 13 », non mesuré.
5. **Les appareils Switch et Répéteur de l'inventaire sortent des îlots** (ils sont dessinés comme objets, comme les machines) :
   le switch par son adresse (`KNOWN_IPS` de genre `"switch"`), les répéteurs par leurs MAC de nœud (`wifi.node_macs()`, nœuds
   autres que « Box »).
6. **Non attribué par sens** : `max(0, mesure − attribué)` dans chaque sens. Câbles des serveurs (`box-nas`, `switch-homelab`,
   `switch-clawhost`) : « attribué » = flux dont le chemin contient le serveur (l'ensemble d'aujourd'hui, Tailscale compris) et
   `unattributed[h]` devient la somme des deux sens de ce câble (seul changement de sa valeur : l'écrêtage par sens). Autres
   câbles : « attribué » = brins des flux qui empruntent le câble ; Tailscale, arc logique, tombe donc dans leur gris.
7. **Identifiant d'un flux vers une pièce** : suffixe `@<rattachement>` (`h:nas>lan4@box:smb`, `a:nas:jellyfin>lan3@switch:media`),
   pour qu'une pièce à deux câbles ait deux flux distincts. Champ `via` ajouté à chaque flux (`None` hors pièces).
8. **Bloc `switch` publié dans la carte** (ports, rôles, libellés, débits en octets/s, sans MAC) : il alimente les 16 voyants
   de l'objet Switch et la liste des ports du focus `#flows/switch`, jeu d'exemple compris.
9. **Tailscale** : arcs `homelab-vps` et `homelab-mobile` inchangés ; le lien Tailscale vers le PC fixe suit le rattachement
   du PC, comme toute conversation vers sa pièce.
10. **« reçu / émis »** sur un câble : du point de vue du bout `b` de la piste (l'appareil en aval) : `switch-homelab`
    « reçu » = reçu par le homelab ; `box-switch` « reçu » = reçu par le switch.
11. **Contrôle géométrique en coordonnées du sol** (cases de la grille) sur toutes les entrées de `ROUTE`, pas seulement celles
    du jeu affiché : il ne dépend pas de la largeur d'écran (le contrôle des étiquettes, lui, reste à 1500 et 1280 px).
12. **Alerte Home Assistant** rattachée au réseau local (`host` `"lan"`, libellé « Réseau local » déjà connu de l'interface).
13. **`egress.py`** : toutes les branches qui reconnaissent « Home Assistant (VM) » disparaissent (ce nom ne peut plus
    apparaître) ; la VM, si elle parle encore, est un « appareil » ordinaire.
14. **`KINDS["ha"]` vaut `"device"`** (plus `"vm"`). Couleurs : Switch `#C7C7CC`, Répéteur `#7FB8FF`.

## Global Constraints

- `CLAUDE.md`, mot pour mot : « **Lecture seule par défaut** : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur n'est passée à un shell. » Aucun nouvel accès réseau, aucune commande nouvelle : `cablage.py` et `flowmap.py` n'utilisent que `switch.snapshot()`, `STATE slow.switch`, `wifi.snapshot()`, `wifi.node_macs()`, `lan.roster()` et les relevés déjà lus.
- **Aucune route HTTP nouvelle**, aucune route existante modifiée. `remedy.py`, `agenda.py`, `pilot.py`, `tgbot.py`, `maint.py`, `ssh.py`, `nas.py`, `snmp.py`, `switch.py`, `wifi.py`, `lan.py` ne sont pas modifiés. `model.build_topology` : seule l'entrée Home Assistant change (Tâche 1).
- « **Sans dépendance** : Python 3 standard uniquement (pas de pip) » ; aucune bibliothèque JavaScript nouvelle.
- « **Jamais de faux « corrigé »** » : une mesure inconnue vaut `None` et s'affiche « à confirmer » ; un câble sans compteur « non mesuré » ; une pièce sans rattachement connu « chemin à confirmer ». Jamais « 0 » faute de mesure.
- Home Assistant : `KNOWN_IPS["192.168.2.243"] = ("ha", "Home Assistant")`, plus d'entrée `"192.168.2.240"` ; `HA_URL` par défaut `"http://192.168.2.243:8123"` ; `HA_VM_RX` supprimé.
- Valeurs exactes : `MBPS = 125_000` (Mb/s → octets/s), `STALE_S = 45` (égal à `switch.STALE_S`), vitesse de port inconnue → `DEFAULT_SPEED_MBPS = 1000`, seuils de charge inchangés (`LOAD_BUSY`, `LOAD_SAT`).
- Nœuds : `NODES = ("internet", "box", "switch", "repeater", "homelab", "nas", "clawhost", "ha", "vps", "mobile")` ; libellés « Switch », « Répéteur » ; genres `switch` et `repeater` : `"net"`. Squelette, dans cet ordre : `internet-box`, `box-nas`, `box-switch`, `switch-homelab`, `switch-clawhost`, `switch-ha`, `switch-repeater`, `homelab-vps`, `homelab-mobile`. Pistes des pièces ensuite, îlot par îlot (`lan1` … `lan6`), rattachements dans l'ordre `switch`, `box`, `repeater` ; l'îlot toujours en position `b` (`switch-lan3`).
- Textes exacts : « à confirmer », « non mesuré », « chemin à confirmer », « non attribué », « port 16 », « ports 8 · 13 », « reçu », « émis », « Wi-Fi de la box », « Wi-Fi du répéteur », « en transit », « Switch », « Répéteur », « Home Assistant ne répond plus », « boîtier ».
- Nouvelle série VictoriaMetrics `fm_cable_bytes{cable, dir}` (`dir` `ab` ou `ba`), câbles des pièces additionnés sous `switch-lan` ; jamais une valeur `None` ; rien sur une instance de test (`INFRADASH_STAGING`, comportement existant de `vm.push`).
- Jeux d'exemple : générés par `python3 -I tools/test-flowmap.py --demo`, jamais écrits à la main ; ni adresse IP ni MAC ; identifiants d'appareil `ex-…` ; ports, rôles et libellés du bloc `switch` identiques à `static/demo/switch-calme.json`.
- Exemples de test : MAC fictives `02:00:00:00:00:NN` ou identifiants `ex-…`, adresses de documentation `192.0.2.x` hors réseau local ; aucune valeur réelle autre que les adresses fixes déjà dans `config.py`.
- Code, commentaires, interface et doc en français. Nouvelle section datée dans `README.md`.
- Chaque commit se termine par les deux lignes :
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01QJG7oyP1eemGcdohMWGG5p`
- Contrôles (depuis `/home/user/infra-dashboard`) :
  - C1 : `python3 -m py_compile server.py infradash/*.py tools/exec-setup.py && find . -name __pycache__ -type d -prune -exec rm -rf {} + && python3 -I tools/test-cablage.py && python3 -I tools/test-flowmap.py && python3 -I tools/test-watch.py && python3 -I tools/test-switch.py && python3 -I tools/test-wifi.py` (avant la Tâche 2, sans `test-cablage.py`)
  - C2 : `for f in static/js/*.js tools/visu-flux.js tools/visu-switch.js; do node --check "$f" || echo "ÉCHEC $f"; done`
  - C3 : `python3 -I tools/test-night.py && python3 -I tools/test-maint.py && python3 -I tools/test-agenda.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-remedy.py && python3 -I tools/test-pilot.py && python3 -I tools/test-widget.py`
  - C4 (Tâches 5 à 7) : port 7070 libre, `INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py &` puis `SRV=$!`, `node tools/visu-flux.js <dossier hors dépôt>` et `node tools/visu-switch.js <dossier hors dépôt>` (dernière ligne « N contrôles passés. », aucune ligne « ÉCHEC »), puis `kill "$SRV"`. Entre la Tâche 3 et la Tâche 5, `visu-flux.js` échoue (serveur et dessin changent en deux temps) : il n'est pas lancé.
- Les tests ne touchent pas `data/` en écriture ; aucun fichier de `data/` ni `logs/` n'est commité.

## Review Focus

1. **Redémarrage d'InfraDash** : premier relevé du switch avant la première publication de l'inventaire (aucun port « routeur »), routeur pas encore lu. Aucune exception, aucun rattachement mémorisé à partir de ce relevé ; les pièces montrent « chemin à confirmer » jusqu'au premier relevé utilisable (Tâches 2 et 3).
2. **Switch muet après avoir été lu** (relevé de plus de 45 s, ou `status` `"error"`) : les câbles déjà connus restent, ceux que mesure le switch passent « à confirmer » (jamais 0), `ports.clawhost` revient à l'estimation d'aujourd'hui (Tâches 3 et 4).
3. **Un appareil change de chemin** (du Wi-Fi de la box à un port du switch) : son rattachement mémorisé est remplacé ; le câble `box-lanN` disparaît seulement si plus aucun appareil de la pièce n'y est rattaché (Tâche 2).
4. **Deux fiches « Homeassistant » portent `192.168.2.243`** (deux MAC) : aucune des deux dans un îlot, conversations vers cette adresse sur le nœud `ha`, port de Home Assistant = celui où l'une des deux est vue (Tâches 1, 3 et 4).
5. **Port d'une pièce partagé avec une MAC inconnue de l'inventaire** (comme le port 1) : le câble de la pièce n'est pas mesuré, aucun brin gris ; libellé de port hostile (`<b>`) affiché comme du texte dans le focus Switch (Tâches 4 et 6).

---

### Task 1: Home Assistant = le boîtier

**Files:**
- Modify: `infradash/config.py` (`HA_URL`, `HA_VM_RX` supprimé, `KNOWN_IPS`)
- Modify: `infradash/watch.py` (`ha_findings`, `run`, import)
- Modify: `infradash/netscan.py` (`_INFRA["ha"] = "Home Assistant"`)
- Modify: `infradash/egress.py` (`HA_IP`, genre `vm`, branches « Home Assistant (VM) »)
- Modify: `infradash/architect.py:133`, `infradash/model.py:301-305, 332, 579`
- Test: `tools/test-watch.py:107-113`, `tools/test-flowmap.py:121`

**Interfaces:**
- Produces : `watch.ha_findings(fails: int, last_error: str) -> list[dict]` (plus de paramètre `vms` ni `vms_known`) ; `config.KNOWN_IPS["192.168.2.243"] == ("ha", "Home Assistant")`.

- [ ] **Step 1: tests.** Dans `tools/test-watch.py`, remplacer le bloc « Home Assistant » par :

```python
check("HA : tout va bien", watch.ha_findings(0, "") == [])
check("HA : une seule sonde ratée ne suffit pas", watch.ha_findings(1, "timeout") == [])
f = watch.ha_findings(2, "timeout")
check("HA : 2 sondes ratées = critique", f[0]["level"] == "crit" and alerts.insight_key(f[0], []) == "home-assistant")
check("HA : rattachée au réseau local, plus au NAS", f[0]["host"] == "lan" and f[0]["title"] == "Home Assistant ne répond plus")
check("HA : le conseil parle du boîtier, jamais de la VM",
      "boîtier" in f[0]["action"] and "VM" not in f[0]["title"] + f[0]["detail"] + f[0]["action"])
check("HA : plus de règle « VM arrêtée »", list(inspect.signature(watch.ha_findings).parameters) == ["fails", "last_error"]
      and not hasattr(config, "HA_VM_RX"))
check("HA : sonde par défaut sur le boîtier", "INFRADASH_HA_URL" in os.environ or config.HA_URL == "http://192.168.2.243:8123")
check("HA : le boîtier est la machine « ha », la VM n'en est plus une",
      config.KNOWN_IPS.get("192.168.2.243") == ("ha", "Home Assistant") and "192.168.2.240" not in config.KNOWN_IPS)
```
  Dans `tools/test-flowmap.py:121` : `node_of("192.168.2.243", "nas") == "ha"` et `node_of("192.168.2.240", "nas") == "lan"`.

- [ ] **Step 2: lancer** `python3 -I tools/test-watch.py` — attendu : ÉCHEC sur « HA : tout va bien » (signature).

- [ ] **Step 3: code.**
  - `config.py` : `HA_URL` par défaut `http://192.168.2.243:8123` ; `HA_VM_RX` supprimé (et `import re` s'il ne sert plus) ; `KNOWN_IPS` : entrée `"192.168.2.243": ("ha", "Home Assistant")`, entrée `.240` retirée (`.164` « ancienne IP » gardée).
  - `watch.py` : `ha_findings(fails, last_error)` ne rend que l'alerte « Home Assistant ne répond plus » (`HA_FAILS` sondes ratées), `host` `"lan"`, détail `f"{fails} sondes ratées de suite sur {HA_URL} ({last_error})."`, conseil « Vérifier l'alimentation et le câble réseau du boîtier Home Assistant, puis le redémarrer (Paramètres → Système → Redémarrer, ou en le débranchant). », étiquette `"domotique"` ; `run()` l'appelle avec `(_S["ha_fails"], err)` ; `nas_fresh` retiré s'il ne sert plus.
  - `netscan.py` : `_INFRA["ha"] = "Home Assistant"`.
  - `egress.py` : `HA_IP` retiré de la ligne des adresses ; branche `elif src == HA_IP` retirée ; règle `kind == "vm"` (FORWARD sur le NAS) retirée ; branches « Home Assistant (VM) » des réglages applicatif, DNS, AdGuard et du regroupement par machine retirées ; `s["kind"] in ("vm", "appareil")` → `s["kind"] == "appareil"`.
  - `architect.py:133` : `192.168.2.240` → `192.168.2.243`. `model.py:579` : « (Home Assistant est en 192.168.2.243) ».
  - `model.py` (`build_topology`) : l'arête `nas → ha` tirée de l'interface `vnet` disparaît ; nœud `ha` : `{"label": "Home Assistant", "sub": "boîtier"}`.

- [ ] **Step 4: vérifier.** `python3 -I tools/test-watch.py` → « N tests passés. » ; `grep -n "Home Assistant (VM)\|HA_IP\|HA_VM_RX\|192\.168\.2\.240" infradash/*.py` → aucune ligne ; C1 (sans `test-cablage.py`) et C3 passent.

- [ ] **Step 5: commit** : « Home Assistant : le boîtier 192.168.2.243 remplace la VM du NAS ».

### Task 2: règles du câblage (`cablage.py`, partie graphe)

**Files:**
- Create: `infradash/cablage.py`
- Create: `tools/test-cablage.py` (modèle : `tools/test-wifi.py` ; `check()` sort en 1 au premier échec ; dernière ligne « N tests passés. »)
- Modify: `CLAUDE.md` (ligne des tests : ajouter `&& python3 -I tools/test-cablage.py` après `test-switch.py`)

**Interfaces:**
- Produces :
  `VIAS = ("switch", "box", "repeater")` ; `PARENT = {"internet": "box", "nas": "box", "switch": "box", "homelab": "switch", "clawhost": "switch", "ha": "switch", "repeater": "switch"}` (racine : `"box"`) ;
  `switch_usable(sw: dict) -> bool` (`sw` = `switch.snapshot()` : vrai si `configured`, `fresh` et au moins un lien de rôle `"routeur"`) ;
  `attach_one(mac: str, ap: str, sw: dict, wifi: dict) -> dict | None` = `{"via": "switch", "port": 8}`, `{"via": "box", "port": None}` ou `{"via": "repeater", "port": None}` ;
  `attach_all(devices: list, sw: dict, wifi: dict) -> dict[str, dict]` (appareils au format `lan.roster()`, clé = `mac` ; seuls les rattachements connus) ;
  `remember(mem: dict, cur: dict) -> dict` (met `mem` à jour en place et le rend) ;
  `room_cables(isl: list[dict], attach: dict) -> dict[str, dict]` (`isl` = sortie de `flowmap.islets`) = `{"lan3": {"vias": ["switch", "box"], "ports": [8], "unsure": False}}` ; pièce sans rattachement connu → `{"vias": ["box"], "ports": [], "unsure": True}` ;
  `route(a: str, b: str, via: str | None = None) -> list[str]` (chemin unique dans l'arbre ; `via` obligatoire quand `b` est un îlot `lanN` ; `[]` si `b` est un îlot sans `via` valide).

- [ ] **Step 1: tests** (`tools/test-cablage.py`), entrées écrites à la main (`SW` = `{"configured": True, "fresh": True, "t": 1000.0, "links": {...}}`, `WF` = `{"configured": True, "fresh": True, "t": 1000.0, "clients": {...}}`) :
  - ordre des sources : lien `direct` port 16 → `{"via": "switch", "port": 16}` ; `partagé` port 8 → switch 8 ; lien `répéteur` → repeater ; client Wi-Fi de la « Box » → box ; client Wi-Fi ou filaire de « Répéteur » → repeater ; **client filaire de la « Box » ignoré** (sans autre source : `None`) ; lien `routeur` → box ; champ `ap` « Box » → box, « Répéteur 2 » → repeater, « ? » ou `""` → `None` ; un lien `direct` l'emporte sur un client Wi-Fi « Box » de la même MAC ;
  - switch inutilisable : aucun lien `routeur` (premier relevé après démarrage, Review Focus 1), `fresh` faux, `configured` faux → sources 1, 2 et 4 ignorées, les autres restent ; routeur non frais → source 3 ignorée ;
  - `attach_all` : entrées abîmées (non-dict, sans `mac`, `sw` ou `wifi` `None` ou `{}`) → ignorées, jamais d'exception ;
  - `remember` : un `None` ne remplace rien ; un rattachement plus récent remplace l'ancien (Review Focus 3) ; rien n'est jamais retiré ;
  - `room_cables` : union des rattachements de tous les appareils de l'îlot, présents ou non ; ordre `switch`, `box`, `repeater` ; ports triés sans doublon (`[8, 13]`) ; îlot sans rattachement → `unsure` ; appareils hors îlots ignorés ;
  - `route` : `("homelab", "nas") → ["homelab", "switch", "box", "nas"]` ; `("homelab", "internet") → ["homelab", "switch", "box", "internet"]` ; `("nas", "internet") → ["nas", "box", "internet"]` ; `("homelab", "clawhost") → ["homelab", "switch", "clawhost"]` ; `("homelab", "ha") → ["homelab", "switch", "ha"]` ; `("homelab", "box") → ["homelab", "switch", "box"]` ; `("nas", "lan3", "repeater") → ["nas", "box", "switch", "repeater", "lan3"]` ; `("nas", "lan1", "box") → ["nas", "box", "lan1"]` ; `("homelab", "lan1", "switch") → ["homelab", "switch", "lan1"]` ; `("homelab", "lan1") → []` ;
  - le module ne contient ni `STATE`, ni `time.`, ni `import socket`, ni `subprocess` (lecture du fichier source).

- [ ] **Step 2: lancer** `python3 -I tools/test-cablage.py` — attendu : échec à l'import de `infradash.cablage`.

- [ ] **Step 3: écrire `infradash/cablage.py`** : en-tête `@author : Jeff Pomponne`, docstring française (rôle, règles du § 5.3 de la spec, pourquoi la box en filaire est ignorée, pourquoi un relevé sans port « routeur » l'est aussi). Fonctions tolérantes (ne lèvent jamais). `route` : remonter de chaque bout jusqu'à `box` par `PARENT` (un îlot a pour parent son `via`), puis joindre au premier ancêtre commun.

- [ ] **Step 4: lancer** `python3 -I tools/test-cablage.py` → « N tests passés. » ; C1.

- [ ] **Step 5: commit** (`infradash/cablage.py`, `tools/test-cablage.py`, `CLAUDE.md`) : « Flux live : règles du câblage réel (rattachement, mémoire, chemins) ».

### Task 3: graphe physique de la carte des flux

**Files:**
- Modify: `infradash/flowmap.py`
- Modify: `tools/test-flowmap.py` (comptes, pistes, identifiants, jeux d'exemple)
- Regenerate: `static/demo/flowmap-calme.json`, `static/demo/flowmap-sature.json`

**Interfaces:**
- Consumes : `cablage.attach_all`, `remember`, `room_cables`, `route`, `VIAS` (Tâche 2).
- Produces : `NODES`, `SKELETON` (tuples `(a, b)` du squelette, dans l'ordre des Global Constraints ; remplace `TRACKS`) ; `islets(devices, now, skip=frozenset())` (`skip` : identifiants exclus) ; entrées nouvelles de `build` : `inp["attach"]` (`{mac: {"via", "port"}}`), `inp["ap_macs"]` (liste des MAC de nœuds répéteurs) ; flux : champ `via` ; pistes : champ `unsure` (bool) et `ports` (liste d'entiers, vide en Tâche 3, remplie en Tâche 4).

- [ ] **Step 1: tests** (`tools/test-flowmap.py`). Mettre à jour les comptes en dur (`MACHINES8` → 10 nœuds, `FIXED_TRACKS` → squelette, `len(tracks)`, `NAS_TRACKS`, `forme_ilots`, « 22 pistes / 14 nœuds »…) d'après les règles ci-dessous, puis ajouter :
  - `base()` reçoit `"attach": {"ex-tele": {"via": "switch", "port": 8}, "ex-portable": {"via": "box", "port": None}}` → pistes : squelette, puis `switch-lan1`, `box-lan1` (11) ;
  - homelab ⇄ NAS : flux `h:homelab>nas:smb`, chemin `["homelab", "switch", "box", "nas"]` ; homelab → Internet : `["homelab", "switch", "box", "internet"]` ; NAS → Internet : `["nas", "box", "internet"]` ; homelab → clawhost : `["homelab", "switch", "clawhost"]` ;
  - échanges avec les appareils : `h:homelab>lan1@switch:https` (chemin `["homelab", "switch", "lan1"]`, `via` `"switch"`), `h:nas>lan1@box:smb` (`["nas", "box", "lan1"]`) ;
  - un pair `192.168.2.243` du homelab → flux vers `ha`, chemin `["homelab", "switch", "ha"]` ; un pair `192.168.2.2` → flux vers `switch`, chemin `["homelab", "switch"]` ; l'arête de topologie `nas → ha` ne donne plus aucun flux ; un conteneur du NAS qui parle à `.243` donne un flux d'application vers `ha` ;
  - pièce dont aucun appareil n'a de rattachement : piste `box-lanN` avec `unsure` vrai, ses conversations dessus ; pièce à câbles connus avec un appareil sans rattachement qui parle : aucun flux dessiné pour lui, son lien d'appareil reste (arbitrage 3) ;
  - un appareil d'adresse `192.168.2.2` et un appareil dont la MAC est dans `ap_macs` ne sont dans aucun îlot ; deux appareils `infra` `"ha"` à la même adresse (Review Focus 4) : aucun dans un îlot ;
  - le lien Tailscale vers le PC fixe suit le rattachement du PC (`l:homelab>lanN@box:tailscale` dans le jeu « calme ») ;
  - `inputs()` : avec `infradash.switch.snapshot` et `infradash.wifi.snapshot` remplacés par des fonctions de test, deux appels successifs ; la seconde fois la source a disparu → `inputs()["attach"]` garde le rattachement (mémoire) ; les clés `attach`, `switch` (`STATE slow.switch`), `ap_macs` sont présentes ; restaurer les fonctions et vider `flowmap._ATTACH` après le test.
  - Jeux d'exemple, entrées `attach`, `ap_macs` et `switch` ajoutées à `maison_calme()` / `maison_sature()` (bloc `switch` : copie des ports de `static/demo/switch-calme.json`, `macs` remplacées par des `ex-…`) avec, au moins : « calme » — Bureau rattaché à la box (PC fixe compris) ; Salle de cinéma sur le port 8 (seuls ses trois appareils filaires sur ce port) et en Wi-Fi de la box ; Salon en Wi-Fi de la box et du répéteur ; Chambre (tout éteint) rattachée au répéteur par la mémoire ; Mobiles sans aucun rattachement (« chemin à confirmer ») ; une MAC `ex-inconnu` seule sur le port 1 ; « sature » — relevé du switch périmé (`t` de plus de 45 s avant `inp["t"]`).

- [ ] **Step 2: lancer** `python3 -I tools/test-flowmap.py` — attendu : ÉCHEC au premier contrôle de nœuds.

- [ ] **Step 3: code** (`flowmap.py`) :
  - constantes : `NODES`, `SKELETON`, `LABELS` et `KINDS` (switch, repeater `"net"`, ha `"device"`) ; `_NO_TRACK = ("voisins", "autre")` ; `node_of` reconnaît `box`, `ha` et `switch` dans `KNOWN_IPS` ; docstring d'en-tête mise à jour (graphe physique, mémoire, chemins).
  - `inputs()` : `from . import cablage, lan, switch, wifi` ; `sw = switch.snapshot(t)`, `wf = wifi.snapshot(t)`, `roster = lan.roster()` ; `cablage.remember(_ATTACH, cablage.attach_all(roster, sw, wf))` ; ajoute `"attach": dict(_ATTACH)`, `"switch": STATE.get("slow", "switch")`, `"ap_macs": sorted(m for m, lab in wifi.node_macs().items() if lab != "Box")`.
  - `build()` : îlots avec `skip` (adresse de genre `switch`, `ap_macs`) ; `room_cables` ; pistes = squelette + câbles des pièces ; `acc` regroupé par `(machine, nœud, via)` ; `via` d'un appareil = son rattachement si son câble existe dans la pièce, `"box"` si la pièce est `unsure`, sinon pas de flux dessiné ; `add()` calcule le chemin par `cablage.route` (arcs `vps` / `mobile` : `[a, b]`) et rejette en silence un chemin vide ou hors pistes, comme aujourd'hui ; identifiants avec `@via` vers un îlot ; `_apps` reçoit `via_of` et regroupe ses flux par `(nœud, via, protocole)`, ses `peers` restant un par `(nœud, protocole)` et son `est` calculé comme aujourd'hui ; lien de topologie `nas → ha` retiré ; brins d'une piste calculés comme aujourd'hui (segment du chemin) ; charge d'une piste : provisoirement celle de ses bouts serveur ou Internet (règle d'aujourd'hui), remplacée en Tâche 4.
  - `python3 -I tools/test-flowmap.py --demo` pour regénérer les deux jeux.

- [ ] **Step 4: lancer** `python3 -I tools/test-flowmap.py` → « N tests passés. » ; C1 ; C3.

- [ ] **Step 5: commit** (`infradash/flowmap.py`, `tools/test-flowmap.py`, `static/demo/flowmap-*.json`) : « Flux live : graphe physique (switch, répéteur, câbles des pièces) ».

### Task 4: mesures des câbles, non attribué, bloc `switch`, enregistrement

**Files:**
- Modify: `infradash/cablage.py`, `infradash/flowmap.py`, `infradash/vm.py`
- Test: `tools/test-cablage.py`, `tools/test-flowmap.py`
- Regenerate: `static/demo/flowmap-*.json`

**Interfaces:**
- Consumes : `inp["switch"]` = `STATE slow.switch` (`{t, status, ports: [{n, up, speed_mbps, rx_mbps, tx_mbps, role, label, macs}]}`, `rx_mbps` = reçu par le switch).
- Produces (`cablage.py`) : `MBPS = 125_000`, `STALE_S = 45`, `DEFAULT_SPEED_MBPS = 1000` ;
  `switch_rates(state: dict, now: float) -> dict[int, dict]` = `{n: {"rx": int | None, "tx": int | None, "cap": int, "role": str | None, "macs": list[str]}}` pour les ports allumés (octets/s vus du switch ; `None` si relevé de plus de `STALE_S` ou `status` ≠ `"ok"`) ;
  `switch_block(state: dict, now: float) -> dict` = `{"state": "ok" | "stale" | "off", "ports": [{"n", "up", "label", "role", "speed", "rx", "tx"}]}` (16 ports triés, aucune MAC) ;
  `orient(a: str, b: str, rate: dict) -> tuple[int | None, int | None]` (bout `a` = switch : `(tx, rx)` ; bout `b` = switch : `(rx, tx)`) ;
  `na_strand(meas: dict, att_ab: int, att_ba: int, est: bool) -> dict | None` = `{"proto": "na", "ab", "ba", "est"}`, `None` si la mesure manque ou si les deux sens valent 0.
- Produces (carte) : chaque piste a `meas` (`None` ou `{"src": "switch" | "port" | "fibre", "ab": int | None, "ba": int | None, "cap": int | None, "est": bool}`), `ports` (numéros de port du switch qui l'étiquettent), `load`/`state` tirés de sa propre mesure (`None` sans mesure), et un brin `na` parmi ses `strands` quand il y a lieu ; la carte a une clé `switch` (= `switch_block`).

- [ ] **Step 1: tests.**
  - `tools/test-cablage.py` : 8 Mb/s → `1_000_000` o/s ; relevé de 46 s → `rx`/`tx` `None` (45 s : valeurs) ; `status` `"error"` → `None` ; vitesse `0` ou `None` → `cap` `125_000_000` ; 100 Mb/s → `12_500_000` ; `orient("box", "switch", {"rx": 1, "tx": 2}) == (1, 2)`, `orient("switch", "homelab", …) == (2, 1)` ; `switch_block` : état `"off"` sans ports, `"stale"` périmé, aucune MAC dans sa sortie (motif MAC) ; `na_strand` jamais négatif, `est` repris, `None` si `meas["ab"]` est `None`.
  - `tools/test-flowmap.py`, avec le bloc `switch` de `base()` (port 2 routeur 1000 Mb/s `rx 8`, `tx 4` ; port 3 l'appareil `infra` `"ha"` ; port 7 clawhost ; port 8 `ex-tele` seul ; port 15 répéteur ; port 16 homelab) :
    - `box-switch` : `meas` `{"src": "switch", "ab": 1_000_000, "ba": 500_000, "cap": 125_000_000, "est": False}`, `ports == [2]`, `load == 0.008` ; `switch-ha` `ports == [3]`, `switch-repeater` `[15]`, `switch-homelab` `[16]` mesuré par `ports.homelab` (`src` `"port"`), `box-nas` par `ports.nas`, `internet-box` `src` `"fibre"` `est` vrai ;
    - `switch-clawhost` : port 7 frais → `ports.clawhost` réel (`est` faux, `cap` = vitesse du port) ; switch périmé → estimation d'aujourd'hui (Review Focus 2) ; clawhost injoignable → rien ;
    - `switch-lan1` mesuré (port 8 n'a que `ex-tele`) ; avec une MAC inconnue ajoutée sur le port 8 → `meas` `None`, aucun brin `na` (Review Focus 5) ; pièce sur les ports 8 et 13 → `ports == [8, 13]`, `meas` `None` ; switch périmé → `meas` `{"src": "switch", "ab": None, "ba": None, …}` ; `box-lanN` et `repeater-lanN` → `meas` `None` ;
    - non attribué : brin `na` de `box-switch` = mesure − brins attribués par sens, jamais négatif ; Tailscale compté dans le gris de `box-switch` ; `unattributed["homelab"]` = somme des deux sens du brin `na` de `switch-homelab` ; brin `na` absent d'un câble non mesuré ; `est` du brin vrai si un brin soustrait est estimé ;
    - switch non configuré (`inp["switch"]` absent) : squelette entier, `box-switch`, `switch-ha`, `switch-repeater` « à confirmer » (`meas` aux valeurs `None`), jamais 0 ; `fm["switch"]["state"] == "off"` ;
    - séries : `vm.flowmap_series` donne `("fm_cable_bytes", 1_000_000, {"cable": "box-switch", "dir": "ab"})` ; les câbles de pièces mesurés sont additionnés sous `switch-lan` ; aucune série pour une valeur `None` ; le brin `na` apparaît dans `fm_strand_bytes` (proto `na`) ;
    - jeux d'exemple regénérés : « calme » a `switch-lan3` mesuré, au moins un brin `na`, `fm["switch"]["state"] == "ok"` ; « sature » a ses câbles du switch « à confirmer ».

- [ ] **Step 2: lancer** `python3 -I tools/test-cablage.py` puis `python3 -I tools/test-flowmap.py` — attendu : ÉCHEC sur les fonctions et champs nouveaux.

- [ ] **Step 3: code.** `cablage.py` : les quatre fonctions. `flowmap.py` : port de chaque machine = premier port (par numéro) dont `macs` contient un appareil de cet `infra` ; port routeur et port répéteur = premier port de ce rôle ; `ports["clawhost"]` remplacé par la mesure du switch quand elle est fraîche ; mesures et `load` de chaque piste selon le tableau du § 6 de la spec et l'arbitrage 6 ; `switch-lanN` mesuré seulement si la pièce a un seul port et que toutes les `macs` de ce port sont des appareils de cette pièce ; brin `na` ajouté en dernier dans `strands` ; `ab`/`ba`/`rate` de la piste = somme des brins, `na` compris ; `_unattributed` selon l'arbitrage 6 ; clé `switch` publiée. `vm.py` : `fm_cable_bytes` (pistes dont `meas.src == "switch"`, valeurs non `None`, îlots sous `switch-lan`). `--demo`.

- [ ] **Step 4: lancer** C1 ; C3.

- [ ] **Step 5: commit** : « Flux live : débit mesuré de chaque câble, non attribué par câble, enregistrement ».

### Task 5: dessin de la vue d'ensemble

**Files:**
- Modify: `static/js/circuit.js` (`DRAW`, `LABELS`, repli `TRACKS`, `model()`)
- Modify: `static/js/circuit-iso.js` (`GP`, `ROUTE`, `PILL_T`, `DOCK`, `TOPZ`, `LABEL_OFF`, `device()`, `drawOver`, survol, étiquettes de câble)
- Modify: `static/js/views.js` (`FLOW_FOCUS_IDS`, `FL_NODES`, `FLOW_MORE`)
- Modify: `tools/visu-flux.js`

**Interfaces:**
- Consumes : forme de la carte des Tâches 3 et 4 (`tracks[].meas`, `ports`, `unsure`, brin `na`, `switch`).
- Produces : `DRAW.switch = ["switch", "#C7C7CC"]`, `DRAW.repeater = ["ap", "#7FB8FF"]` ; `M.edges[id]` porte `meas` (objet ou `null`), `ports` (tableau), `unsure` (booléen) ; `M.switch = { state, ports }` (normalisé : `state` `"off"` si absent) ; `CX.Iso.ROUTES` (copie gelée de `ROUTE`) et `CX.Iso.feet()` = `{ id: [x0, y0, x1, y1] }`, emprise au sol (en cases) de chaque objet de `GP` et de chaque emplacement de pièce `lan1` … `lan6` ; `CX.Iso.cableText(e)` = texte de l'étiquette d'un câble.

- [ ] **Step 1: tests** (`tools/visu-flux.js`) :
  - comptes tirés du jeu chargé (`fetch('/demo/flowmap-calme.json')` dans la page : nombre de pistes, 10 machines + îlots) au lieu des nombres en dur ;
  - **contrôle géométrique** : pour chaque entrée de `CX.Iso.ROUTES`, aucun segment ne coupe l'emprise d'un objet ou d'une dalle autre que les deux bouts de la piste (intersection segment–rectangle en coordonnées du sol) ; chaque câble de pièce possible (`switch-lanN`, `box-lanN`, `repeater-lanN`, N = 1 … 6) a son entrée dans `ROUTES`, chaque piste du squelette autre que Tailscale aussi ;
  - textes : jamais « 0 o/s » ni « au repos » sur un câble ; « chemin à confirmer » présent dans `calme` (Mobiles) ; « à confirmer » sur un câble du switch dans `sature` ; étiquette de `box-switch` au survol : « port 2 · reçu … · émis … » ;
  - survol du homelab : `box-switch` reste vif (conversation homelab → NAS) ;
  - recouvrement d'étiquettes nul à 1500 et 1280 px ; largeurs 420 → 1920 px sans débordement (contrôles existants, comptes mis à jour) ; voyants du Switch lus dans `M.switch` (16, autant d'allumés que de ports `up` du jeu).

- [ ] **Step 2: lancer** C4 — attendu : ÉCHEC sur les comptes ou le contrôle géométrique.

- [ ] **Step 3: code.** Plan de la spec § 8 : Internet en haut, Routeur dessous avec le NAS à côté, Switch sous le Routeur, Homelab, clawhost et Home Assistant en éventail sous le Switch, Répéteur près des pièces, rangée des 6 emplacements en bas, VPS et Mobiles en arcs. Tracés écrits à la main (squelette + 18 câbles de pièces) sous les règles d'aujourd'hui (aucun tracé ne traverse un objet ni une dalle, deux tracés se croisent plutôt que de se longer, éventail ≥ 12° au départ d'un objet), commentés comme `ROUTE` l'est aujourd'hui. Objets `switch` (boîtier plat, rangée de 16 voyants : allumé = port `up`, tous gris si `M.switch.state === "off"`) et `ap` (petite borne Wi-Fi). Survol : `dimE` garde vives les pistes empruntées par les flux dont le chemin contient le nœud survolé. Brin `na` en `PROTO.na`, sans paquets ; câble `unsure` en tirets. Étiquette de câble (`cableText`) : `meas` `null` → « non mesuré » (« chemin à confirmer » si `unsure`) ; valeurs `null` → « à confirmer » ; sinon « port N · reçu X · émis Y » (« ports 8 · 13 » si plusieurs ; sans port si `ports` est vide), puis « non attribué Z » si un brin `na` existe ; jamais « 0 ». `views.js` : `"switch"` et `"repeater"` dans `FLOW_FOCUS_IDS` et `FL_NODES` (libellés « Switch », « Répéteur », couleurs ci-dessus), `FLOW_MORE.switch` et `FLOW_MORE.repeater` = `[["Réseau local", "lan"]]`.

- [ ] **Step 4: lancer** C2 ; C4 → « N contrôles passés. » ; regarder les captures à 1500 et 1280 px (`calme`, `sature`).

- [ ] **Step 5: commit** : « Flux live : switch, répéteur et câbles réels dans la vue d'ensemble ».

### Task 6: focus et panneau

**Files:**
- Modify: `static/js/circuit.js` (`NEIGH`, `BACKROW`, `neigh`, `roomModel`)
- Modify: `static/js/circuit-iso.js` (focus pièce : `ROOM_PEER`, `ROOM_ROUTE`, `roomPeer`, `scRoom`, fil fantôme)
- Modify: `static/js/views.js` (panneau du focus Switch, Répéteur, pièce ; `FL_ROOM_NOTE`)
- Modify: `tools/visu-flux.js`

**Interfaces:**
- Consumes : `M.switch`, `M.edges[id].meas/ports/unsure`, `CX.Iso.cableText` (Tâche 5).
- Produces : `NEIGH` = `{ homelab: ["internet", "box", "switch", "vps", "mobile", "nas", "clawhost", "ha"], nas: ["internet", "box", "switch", "homelab", "clawhost", "ha"], clawhost: ["homelab", "nas"], box: ["internet", "nas", "switch", "homelab"], switch: ["box", "homelab", "clawhost", "ha", "repeater"], repeater: ["switch"], internet: ["homelab", "nas"], ha: ["homelab", "nas"], vps: ["homelab"], mobile: ["homelab"] }` ; `BACKROW = ["internet", "box", "switch", "repeater", "vps", "mobile"]` ; `neigh(fm, lanN)` = rattachements de la pièce (`switch`, `box`, `repeater`, ceux dont la piste `<via>-lanN` existe) ; `neigh(fm, x)` pour `homelab`, `nas`, `switch`, `box`, `repeater` ajoute les îlots joignables (homelab, NAS : tous ; switch, box, répéteur : ceux qu'ils câblent).

- [ ] **Step 1: tests** (`tools/visu-flux.js`) : `#flows/switch` et `#flows/repeater` s'ouvrent depuis l'adresse ; le focus Switch a des lignes « en transit » et le panneau liste chaque port allumé (« port 8 », son libellé, « reçu », « émis » ou « à confirmer ») ; un libellé de port hostile (`<b>x</b>` injecté dans `fm.switch.ports`) s'affiche en texte ; le focus d'une pièce montre ses câbles comme arrivées (Salle de cinéma : port 8 et Wi-Fi de la box, chacun avec son texte) ; fil fantôme absent quand tous les câbles de la pièce sont mesurés, présent sinon ; `#flows/homelab`, `#flows/nas`, `#flows/clawhost`, `#flows/ha`, `#flows/lanN`, `#flows` fonctionnent toujours ; aucune étiquette ne se recouvre dans ces focus à 1500 et 1280 px.

- [ ] **Step 2: lancer** C4 — attendu : ÉCHEC sur `#flows/switch`.

- [ ] **Step 3: code.** Focus machine inchangé dans son principe (lignes = flux dont le chemin contient le nœud ; un nœud au milieu du chemin donne une ligne « en transit »). Focus pièce : les arrivées fixes deviennent les câbles de la pièce (`ROOM_PEER` et `ROOM_ROUTE` indexés par `switch`, `box`, `repeater`) ; brins tirés de `M.edges[via + "-" + lanN]` ; `roomPeer(f)` = le nœud voisin de la pièce dans le chemin du flux ; fil fantôme « direct vers Internet · non mesuré » seulement si un câble de la pièce n'est pas mesuré. Panneau : focus Switch = liste des ports allumés (`M.switch.ports`) ; focus Répéteur = mesure de son câble et pièces qu'il dessert ; focus pièce = une tuile par câble (`cableText`, « Wi-Fi de la box », « Wi-Fi du répéteur ») et les machines qui lui parlent ; tout texte échappé par `esc()`.

- [ ] **Step 4: lancer** C2 ; C4.

- [ ] **Step 5: commit** : « Flux live : focus Switch, Répéteur et pièces par câble ».

### Task 7: documentation et contrôle complet

**Files:**
- Modify: `README.md` (nouvelle section datée ; section « Switch : ports, débits et câblage réel (2026-12-21) » : renvoi au lot B ; tableau des variables : `INFRADASH_HA_URL` par défaut `http://192.168.2.243:8123` ; veille : plus de règle « VM arrêtée »)
- Modify: `CLAUDE.md` (si une phrase y décrit encore la VM Home Assistant ou les pistes logiques de Flux live)

- [ ] **Step 1: écrire la section** « ## Flux live : le câblage réel du switch (2026-12-21) » avec `### Où le voir`, `### Ce que ça montre` (squelette, câbles des pièces, mesures, non attribué, chemins, voyants, focus), `### Home Assistant : le boîtier` (adresse, veille, flux sortants qui ne le voient plus, VM devenue appareil), `### Vérifier` (commandes de validation sur le homelab, chacune dans son bloc `bash`), `### Retour arrière`, `### Pièges` (mémoire vidée au redémarrage, routeur non configuré et port 15, `INFRADASH_HA_URL` qui l'emporte), `### Ce que la fonction ne fait pas` (frise des 24 h, petit switch du cinéma, plusieurs répéteurs, trafic sortant du boîtier).
  Commandes de validation à y mettre (chacune seule dans son bloc) :

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; [print(t["id"], t.get("ports"), (t.get("meas") or {}).get("ab"), (t.get("meas") or {}).get("ba"), "à confirmer" if t.get("unsure") else "") for t in fm["tracks"]]'
```

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; s=json.load(sys.stdin)["slow"]["watch"]["ha"]; print(s.get("url"), s.get("ok"), s.get("fails"))'
```

- [ ] **Step 2: contrôle complet** : C1, C2, C3, C4 ; `git status` sans fichier de `data/` ni `logs/`.

- [ ] **Step 3: commit** : « Flux live : documentation du câblage réel et de Home Assistant ».
