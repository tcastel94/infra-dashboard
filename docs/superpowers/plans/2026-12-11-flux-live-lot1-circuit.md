# Flux live, lot 1 : circuit en relief et focus machine, en direct — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** remplacer le schéma de la vue « Flux live » (`#flows`) par le circuit en relief du document de conception, en direct : une « carte des flux » calculée côté serveur (qui parle avec qui, par quel protocole, quel port réseau est chargé, quelles applications sont bavardes), son dessin animé, le focus sur une machine, le panneau latéral, et le début de l'enregistrement qui servira à la frise.

**Architecture:** un nouveau module `infradash/flowmap.py` construit la carte des flux par une fonction pure `build(inp)`, à partir de ce qui est déjà collecté et de `derived.topology` (laissée intacte). L'unité de base est le **flux** (une conversation : une application ou un protocole, entre deux nœuds) ; les **pistes** dessinées et la **charge des ports** s'en déduisent. Le serveur publie la carte à côté de la topologie ; le navigateur la dessine avec un moteur `<canvas>` repris de la maquette (`CX`, `Circuit`), et `views.js` gère le panneau, le focus et les adresses `#flows/<nœud>`.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans framework ni bibliothèque nouvelle, tests = scripts `tools/test-*.py` lancés par `python3 -I` ; contrôle visuel par un script Playwright qui ne tourne qu'en session cloud.

**Spec:** `docs/superpowers/specs/2026-12-11-flux-live-circuit-design.md` (validée par l'utilisateur le 2026-12-11), lot 1 du § 7. Maquette de référence pour l'allure et le code de dessin : `docs/superpowers/specs/2026-12-11-flux-live-maquette/` (`iso.js`, `data.js`, `main.js`, `app.css`).

**Périmètre :** ce plan couvre le **lot 1 seulement**. Les lots 2 (pièces), 3 (calques) et 4 (frise) auront chacun leur plan, écrit après validation du lot précédent sur le homelab. Hors de ce plan, donc à ne pas faire : champ `room`, îlots par pièce, focus pièce, enregistrement par appareil, calques latence et destinations, ligne de diagnostic, frise, route d'historique, suppression de la classe `Galaxy`.

## Global Constraints

- Règles de `CLAUDE.md`, mot pour mot : « Lecture seule par défaut : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur n'est passée à un shell. » Ce lot n'ajoute et ne modifie **aucune commande** : dans `nas.py`, `homelab.py` et `ssh.py`, seul le traitement Python de sorties déjà collectées change. `remedy.py`, `agenda.py`, `pilot.py`, `tgbot.py`, `maint.py` ne sont pas modifiés.
- **Aucune route HTTP nouvelle** dans ce lot (ni `GET` ni `POST`). « Toute route d'écriture (`POST`) exige l'en-tête `X-InfraDash: 1` » reste vrai sans changement.
- « Sans dépendance : Python 3 standard uniquement (pas de pip), ECharts embarqué dans `static/vendor` » ; aucune bibliothèque JavaScript ajoutée.
- **Ne pas modifier** : `model.build_topology` et `derived.topology` ; les classes `Topology` et `Galaxy` et la fonction `backupPipe` de `static/js/flows.js` ; `static/js/today.js`. Les séries `flow_bytes`, `container_net_bytes`, `ping_ms` restent écrites telles quelles.
- **Honnêteté des chiffres** (spec § 6.2) : un chiffre porte « ≈ » et son trait est en tirets dès qu'une part de son calcul est estimée ; un total qui mélange mesuré et estimé est estimé ; ce qui n'est pas mesuré n'a pas de chiffre, un libellé le dit. « Jamais de faux « corrigé » » s'applique ici ainsi : jamais « au repos » sans mesure.
- Valeurs fixées par la spec : capacité d'un port 1 Gb/s (`125_000_000` octets par seconde) ; **chargé au-delà de 60 %**, **saturé au-delà de 85 %** (strictement) ; 6 lignes dans « Les plus bavardes » ; 3 lignes dans « Liens les plus chargés » ; 4 barres au plus près d'un serveur ; 8 lignes au plus dans un focus ; zoom du focus d'environ 0,75 s ; mise en page empilée sous 980 px, scène à défilement horizontal sous 700 px.
- Libellés exacts : « Les plus bavardes », « Liens les plus chargés », « Par protocole », « Non attribué », « fluide » / « chargé » / « saturé », « au repos », « non mesurée », « destinataire non mesuré », « applications non mesurées : seuls ses échanges avec les autres serveurs sont visibles », « échanges entre conteneurs compris », « injoignable », « en attente de mesures », « données d'exemple », « Fibre utilisée par les serveurs », « Appareils du réseau local », « ← Vue d'ensemble », « Parle avec », « Aller plus loin », « Clique une machine pour l'ouvrir ». Tutoiement partout.
- Code, commentaires, interface et doc en **français**. Chaque fichier créé commence par un commentaire d'en-tête disant à quoi il sert.
- JavaScript : les fichiers de `static/js` partagent un seul espace de noms global. Les deux nouveaux fichiers n'y ajoutent que **deux noms**, `CX` et `Circuit` ; tout le reste vit dans une fonction englobante par fichier (sinon `const TAU`, `sprite`, `PROTO`… de la maquette entrent en collision avec ceux de l'app et le fichier entier ne se charge plus ; `node --check` ne le voit pas, seul le navigateur le voit). CSS : tout nouveau sélecteur commence par `.fl-` ou `#fl-`.
- « `data/` contient l'inventaire réseau réel (MAC, IP, ports, journal d'audit) : ne jamais le versionner » ; rien de `data/` ni `logs/` au dépôt. Les jeux d'exemple ne contiennent ni adresse IP ni adresse MAC, et seulement des noms inventés ou déjà présents dans `config.py`. Les captures d'écran vont hors du dépôt.
- `INFRADASH_STAGING=1` : aucune écriture dans VictoriaMetrics (la boucle `vm.push` n'est déjà pas lancée ; ne pas la lancer).
- Session cloud : les machines sont injoignables ; on vérifie la mise en page et l'absence d'erreur, **jamais les valeurs**. La validation fonctionnelle se fait sur le homelab, par l'utilisateur.
- Les tests n'écrivent rien dans `data/` et ne dépendent ni de l'heure réelle ni du réseau ; aucune machine ni IA contactée.
- **Non-régression** : les sept tests existants (`test-watch`, `test-night`, `test-maint`, `test-agenda`, `test-tgbot`, `test-remedy`, `test-pilot`) restent verts sans être modifiés.
- Branche `claude/clever-turing-fofzeh`, aucune pull request. Chaque commit se termine par les deux lignes d'attribution données dans la consigne de la tâche. Aucun nom de modèle ailleurs.

**Contrôles communs** (cités par les tâches) :

```bash
# C1 — Python
python3 -m py_compile server.py infradash/*.py tools/exec-setup.py && find . -name __pycache__ -type d -prune -exec rm -rf {} + && python3 -I tools/test-flowmap.py
# C2 — JavaScript
for f in static/js/*.js tools/visu-flux.js; do node --check "$f" || echo "ÉCHEC $f"; done
# C3 — non-régression
python3 -I tools/test-watch.py && python3 -I tools/test-night.py && python3 -I tools/test-maint.py && python3 -I tools/test-agenda.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-remedy.py && python3 -I tools/test-pilot.py
# C4 — contrôle visuel (session cloud seulement) : serveur de test, contrôle, arrêt du serveur ; le résultat se lit sur la dernière ligne (« N contrôles passés. »)
INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py >/dev/null 2>&1 & SRV=$!
until curl -fsS http://127.0.0.1:7070/api/health >/dev/null 2>&1; do sleep 1; done
node tools/visu-flux.js "${TMPDIR:-/tmp}/visu-flux"; kill "$SRV"
```

## Review Focus

1. **Entrées vides, partielles ou abîmées** (démarrage, session cloud, un serveur injoignable, clés de port devenues des chaînes après un passage en JSON, ligne `conntrack` incomplète, débit à `None`, test de débit absent) → la carte se construit toujours avec ses 9 nœuds et ses 12 pistes, sans exception, et la boucle `derived.fast` continue de publier la topologie. Tâches 2, 3 et 5.
2. **Un chiffre estimé ou absent lu comme une mesure** (piste qui mélange mesuré et estimé ; conteneur sans compteur affiché « au repos » ; application du homelab dont on ignore le destinataire dessinée vers un pair ; fibre sans test de débit affichée à 0 %) → drapeau « estimé » propagé, « non mesurée », pas de trait, pas de pourcentage. Tâches 3, 4, 7 et 8.
3. **Un port saturé qui passe inaperçu** parce que sa charge est répartie entre plusieurs conversations dont aucune ne dépasse le seuil → toutes les pistes du port héritent de sa charge et le port est en tête des « Liens les plus chargés ». Tâches 2 et 7.
4. **Un lien existant qui casse** (`#flows/nas`, `#flows/homelab`, `#flows/lan`, `#flows/topo`, une adresse `#flows/inconnu`, la carte d'accueil, le schéma des sauvegardes) → chacun ouvre quelque chose de sensé, sans erreur. Tâche 8.
5. **Un nom hostile ou une animation qui s'emballe** (conteneur nommé `a<b>&"c`, lien en `javascript:`, vue cachée, « réduire les animations », fenêtre de 420 px) → nom affiché tel quel sans créer d'élément, lien refusé, dessin arrêté quand la vue est cachée, 900 paquets au plus, pas de débordement horizontal de la page. Tâches 3, 5, 6 et 8.

## Fichiers

| Fichier | Rôle |
|---|---|
| `infradash/flowmap.py` (créé) | Carte des flux : `build(inp)` pure, `inputs()` qui lit l'état partagé |
| `tools/test-flowmap.py` (créé) | Exemples écrits à la main et contrôles ; avec `--demo`, réécrit les jeux d'exemple |
| `static/demo/flowmap-calme.json`, `flowmap-sature.json` (créés) | Jeux d'exemple, produits par `flowmap.build` sur les exemples du test |
| `static/js/circuit.js` (créé) | `CX` : outils, modèle de travail, paquets ; classe `Circuit` (canevas, boucle, souris) |
| `static/js/circuit-iso.js` (créé) | `CX.Iso` : projection, objets en relief, pistes, vue d'ensemble, focus, transitions |
| `static/css/flows.css` (créé) | Mise en page de la vue : scène, bandeau, panneau, fiche |
| `tools/visu-flux.js` (créé) | Contrôle visuel Playwright, session cloud seulement |
| `infradash/procfs.py`, `homelab.py`, `nas.py` | Octets par port dans les pairs ; conteneur du NAS « mesuré » ou non |
| `infradash/config.py` | Capacité, seuils, cas particuliers, complément de `PORT_PROTO` |
| `server.py`, `infradash/vm.py`, `static/js/core.js` | Publication de la carte, enregistrement, réception côté navigateur |
| `static/js/views.js`, `static/index.html` | Vue `#flows` : montage, panneau, focus, adresses |
| `README.md`, `CLAUDE.md` | Section datée ; commande de vérification complétée |

---

### Task 1: collecteurs — octets par port, conteneur mesuré ou non

**Files:** modifier `infradash/procfs.py`, `infradash/homelab.py:52-66`, `infradash/nas.py:99-134` ; créer `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: l'agrégation des pairs écrite deux fois à l'identique dans `homelab.fast()` et `nas.fast()`.
- Produces:
  - `procfs.agg_peers(rows) -> dict` : `rows` est un itérable de `(pip: str, lport: int, pport: int, out: float, in_: float)` (débits déjà calculés) ; rend `{pip: {"out", "in", "conns", "ports": {svc: nombre}, "pbytes": {svc: [out, in]}}}` avec `svc = min(lport, pport)`.
  - `live.homelab_peers` et `live.nas_peers` sont la sortie de `agg_peers` : champs actuels inchangés, `pbytes` en plus.
  - chaque conteneur de `live.nas_containers` porte `"net_measured": bool` : vrai si son débit vient de son propre espace réseau (même condition que le calcul de `nr` en `nas.py:99`, sans dépendre de la présence d'un échantillon).

- [ ] **Step 1 : test.** Créer `tools/test-flowmap.py` au format de `tools/test-maint.py` (en-tête, `sys.path.insert`, compteur `N`, `check(name, cond)`, ligne finale `N tests passés.`) :
  - `agg_peers([("10.0.0.1", 445, 51000, 100.0, 10.0), ("10.0.0.1", 52000, 445, 50.0, 5.0), ("10.0.0.1", 22, 40000, 1.0, 2.0)])["10.0.0.1"]` → `out == 151.0`, `in == 17.0`, `conns == 3`, `ports == {445: 2, 22: 1}`, `pbytes == {445: [150.0, 15.0], 22: [1.0, 2.0]}` ;
  - `agg_peers([]) == {}` ; deux pairs distincts donnent deux entrées.
- [ ] **Step 2 :** `python3 -I tools/test-flowmap.py` → échec (`agg_peers` absent).
- [ ] **Step 3 :** écrire `agg_peers` ; remplacer les deux agrégations par un appel (dans `nas.py`, un port non numérique reste converti en `99999` par l'appelant) ; ajouter `net_measured`. Aucune chaîne de commande ne change : `git diff` ne doit montrer aucune ligne contenant `ss `, `awk`, `conntrack` ou `docker`.
- [ ] **Step 4 :** C1 et C3 passent.
- [ ] **Step 5 :** commit « Flux live : octets par port dans les pairs, conteneur du NAS mesuré ou non ».

### Task 2: carte des flux — nœuds, ports, flux mesurés, pistes

**Files:** créer `infradash/flowmap.py` ; modifier `infradash/config.py`, `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: `agg_peers` (tâche 1) ; `config.HOSTS`, `KNOWN_IPS`, `PORT_PROTO` ; `util.is_private`, `util.is_tailscale` ; les arêtes de `derived.topology` (`from`, `to`, `ab`, `ba`, `proto`, `kind`, `estimated`).
- Produces, dans `config.py` : `PORT_CAPACITY = 125_000_000` ; `LOAD_BUSY = 0.60` ; `LOAD_SAT = 0.85` ; `LAN_PREFIX = "192.168.2."` ; `PORT_PROTO[21] = "ftp"` ; `FLOW_DNS_APP = ("homelab", "adguardhome")` ; `FLOW_WAN_APPS = {"homelab": {"unbound": "dns", "speedtest-tracker": "https"}}`.
- Produces, dans `flowmap.py` :
  - `SERVERS = ("homelab", "nas", "clawhost")` ; `NODES = ("internet", "box", "homelab", "nas", "clawhost", "ha", "vps", "mobile", "lan")` ;
  - `TRACKS` : les 12 pistes, dans cet ordre et ce sens : `internet-box`, `box-homelab`, `box-nas`, `box-clawhost`, `homelab-nas`, `homelab-clawhost`, `nas-clawhost`, `nas-ha`, `homelab-vps`, `homelab-mobile`, `homelab-lan`, `nas-lan` ;
  - `load_state(load) -> "ok" | "busy" | "sat" | None` (`None` pour `None`) ;
  - `node_of(ip, host) -> str` : `"internet"` (adresse publique), un serveur (autre que `host`), `"box"` ou `"ha"` (d'après `KNOWN_IPS`), `"lan"` (toute autre adresse de `LAN_PREFIX`, PC fixe compris : plus d'adresse en dur), `"voisins"` (adresse de `host` lui-même, boucle locale, autre adresse privée), `"autre"` (adresse Tailscale, valeur vide ou illisible) ;
  - `build(inp: dict) -> dict`, **pure** (ni `STATE`, ni horloge, ni réseau, ni exception quelle que soit l'entrée). Entrée, toutes clés facultatives : `t`, `homelab`, `nas`, `clawhost` (états `live`), `homelab_peers`, `nas_peers`, `homelab_containers`, `nas_containers`, `conntrack`, `latency`, `speedtest`, `links`, `lan_present`, `topology`. Sortie à cette tâche :

```python
{"t": float, "waiting": bool,          # waiting : aucun port de serveur ne rapporte de débit
 "nodes": {id: {"label", "kind", "up", "rate", "est", ...}},   # kind : net | server | vm | remote | islet ; up : True | False | None
 "ports": {"homelab" | "nas" | "clawhost": {"rx", "tx", "cap", "load", "state", "est"},
           "fibre": {"rx", "tx", "cap_rx", "cap_tx", "load", "state", "est": True}},
 "flows": [{"id", "kind", "host", "app", "a", "b", "path", "proto", "ab", "ba", "rate", "est"}],
 "tracks": [{"id", "a", "b", "ab", "ba", "rate", "est", "load", "state", "strands": [{"proto", "ab", "ba", "est"}]}]}
```

  Règles, toutes tirées de la spec § 6.1 :
  - **Nœuds** : libellés « Internet », « Routeur », « Homelab », « NAS Unraid », « clawhost », « Home Assistant », « VPS », « Mobiles », « Appareils du réseau local ». Aucune adresse IP dans la carte. `up` : comme `build_topology` pour les trois serveurs et le VPS, `None` ailleurs. Champs de fiche présents seulement si la donnée existe : `cpu`, `mem` (pourcentages de l'état `live`), `temp` (`homelab.temps.cpu` s'il est > 0), `containers` (conteneurs en marche), `ms` et `loss` (`latency` : `box`, `nas`, `clawhost`, `internet`), `present` (`lan_present`, pour `lan`). `rate` : débit du port pour un serveur, somme des flux qui passent par le nœud sinon ; `est` : celui du port, ou vrai si un de ces flux est estimé.
  - **Ports** : arêtes `box → serveur` de genre `uplink` (`rx = ab`, `tx = ba`, `est = estimated`), `cap = PORT_CAPACITY`, `load = max(rx, tx) / cap`. **Fibre** : `rx` = somme de ce qui vient d'Internet, `tx` = somme de ce qui y part, sur tous les flux dont `b == "internet"` ; `cap_rx = download / 8`, `cap_tx = upload / 8` si `speedtest` donne deux nombres > 0, alors `load = max(rx / cap_rx, tx / cap_tx)` ; sinon `cap_rx`, `cap_tx`, `load` et `state` valent `None`.
  - **Flux** : `a` est la machine qui mesure, `ab` le débit de `a` vers `b`, `rate = ab + ba`, valeurs arrondies à l'entier ; seuls les flux de `rate > 0` sont gardés. `path = [a, b]`, sauf vers Internet : `[a, "box", "internet"]`. Un flux dont un segment n'est pas dans `TRACKS` est écarté.
    - genre `hote` (sockets des serveurs, mesuré, `est False`, `host` et `app` à `None`, `id = "h:{a}>{b}:{proto}"`) : pour chaque pair, les octets de `pbytes` regroupés par protocole (`PORT_PROTO`, `"tcp"` pour un port inconnu ou un pair sans `pbytes`). Entre homelab et NAS, les deux vues existent : par port, `ab = max(sortant vu du homelab, entrant vu du NAS)` et `ba = max(entrant vu du homelab, sortant vu du NAS)`. `nas ⇄ clawhost` vient de la vue du NAS, `homelab ⇄ clawhost` de celle du homelab. Un pair `lan`, `box` ou `internet` donne un flux vers ce nœud (les appareils du réseau local sont additionnés) ; un pair `ha`, `voisins` ou `autre` n'en donne pas.
    - genre `lien` (repris tel quel de la topologie, mesuré, `id = "l:{a}>{b}:{proto}"`) : l'arête `nas → ha`, et chaque arête de genre `tailscale` partant du homelab (le nœud `pc` devient `lan`).
  - **Pistes** : les 12 de `TRACKS`, toujours présentes. Les brins sont les flux qui empruntent le segment, additionnés par protocole dans le sens de la piste, triés par débit décroissant ; un brin est estimé si l'un de ses flux l'est, une piste si l'un de ses brins l'est. `load` = la plus forte charge parmi ses bouts qui ont une capacité (port d'un serveur ; fibre pour `internet`), `None` s'il n'y en a pas ; `state = load_state(load)`.

- [ ] **Step 1 : tests.** Ajouter au test les exemples écrits à la main (ils serviront aussi aux tâches 3 à 5) :

```python
H, N, C = (HOSTS[k]["ip"] for k in ("homelab", "nas", "clawhost"))
BOX, D1, D2, PUB1, PUB2 = "192.168.2.1", "192.168.2.50", "192.168.2.51", "203.0.113.7", "198.51.100.9"
peer = lambda pb: {"out": sum(v[0] for v in pb.values()), "in": sum(v[1] for v in pb.values()), "conns": len(pb), "ports": {p: 1 for p in pb}, "pbytes": pb}
cont = lambda name, rx, tx, ip, state="running", net_measured=True, ports="": {"name": name, "state": state, "rx": rx, "tx": tx, "ips": ["br=" + ip] if ip else [], "net_measured": net_measured, "ports": ports}
hc = lambda name, rx, tx: {"name": name, "state": "running", "rx": rx, "tx": tx}
ct = lambda n, src, dst, dport, rsrc: {"n": n, "proto": "tcp", "src": src, "dst": dst, "dport": dport, "rsrc": rsrc}
up = lambda to, rx, tx: {"from": "box", "to": to, "ab": rx, "ba": tx, "proto": "lan", "kind": "uplink", "estimated": False}
ts = lambda to, ab, ba: {"from": "homelab", "to": to, "ab": ab, "ba": ba, "proto": "tailscale", "kind": "tailscale", "estimated": False}

def base():
    """Situation calme. Débits en octets par seconde."""
    return {"t": 1000.0, "homelab": {"cpu": 6, "mem": 41, "temps": {"cpu": 47}}, "nas": {"cpu": 16, "mem": 63},
            "clawhost": {"up": True, "metrics": {"cpu": 29, "mem": 52}},
            "topology": {"nodes": {"vps": {"up": True}}, "edges": [
                up("homelab", 2_000_000, 6_000_000), up("nas", 5_000_000, 45_000_000), up("clawhost", 300_000, 100_000),
                {"from": "nas", "to": "ha", "ab": 20_000, "ba": 10_000, "proto": "domotique", "kind": "lan", "estimated": False},
                ts("vps", 4_000, 1_000), ts("mobile", 50_000, 5_000),
                {"from": "lan", "to": "nas", "ab": 7, "ba": 7, "proto": "http", "kind": "lan", "estimated": True}]},   # ignorée : recalculée ici
            "homelab_peers": {N: peer({22: [1_000, 3_000], 445: [4_000_000, 20_000]}), C: peer({2211: [500, 1_500]}),
                              D1: peer({443: [200_000, 10_000]}), PUB1: peer({443: [2_000, 30_000]}), "100.100.1.1": peer({22: [9_999, 9_999]})},
            "nas_peers": {H: peer({22: [3_500, 900], 445: [18_000, 3_900_000]}), C: peer({445: [250_000, 50_000]}), D2: peer({445: [30_000_000, 100_000]})},
            "nas_containers": [cont("jellyfin", 200_000, 8_000_000, "172.18.0.2", ports="0.0.0.0:8096->8096/tcp"), cont("delugevpn", 4_000_000, 1_000_000, "172.18.0.3"),
                               cont("immich", 100_000, 300_000, "172.18.0.4"), cont("plex-host", 0, 0, "", net_measured=False),
                               cont("muet", 0, 0, "172.18.0.6"), cont("arret", 0, 0, "172.18.0.7", state="exited")],
            "conntrack": [ct(3, D1, N, 8096, "172.18.0.2"), ct(1, "172.18.0.2", PUB2, 443, PUB2),
                          ct(3, D1, N, 2283, "172.18.0.4"), ct(1, "172.18.0.4", "172.18.0.9", 5432, "172.18.0.9")],
            "homelab_containers": [hc("adguardhome", 40_000, 60_000), hc("unbound", 15_000, 5_000), hc("speedtest-tracker", 0, 0), hc("grafana", 2_000, 8_000)],
            "latency": {"internet": {"ms": 9.0, "loss": 0}, "box": {"ms": 0.4, "loss": 0}, "nas": {"ms": 0.4, "loss": 0}, "clawhost": {"ms": 0.5, "loss": 0}},
            "speedtest": {"download": 800e6, "upload": 400e6}, "lan_present": 23,
            "links": [{"url": "http://tcastelnas:8096/", "host": "tcastelnas", "port": 8096, "ok": True}]}

def nu():
    """base() sans conteneur : seuls les sockets des serveurs et la topologie parlent."""
    return dict(base(), nas_containers=[], homelab_containers=[], conntrack=[])
```

  Contrôles (`fm = flowmap.build(nu())`, `F` = flux par `id`, `T` = pistes par `id`) :
  - `load_state` : `0.60 → "ok"`, `0.6000001 → "busy"`, `0.85 → "busy"`, `0.8500001 → "sat"`, `None → None` ;
  - `node_of` : `(PUB1, "nas") → "internet"`, `(H, "nas") → "homelab"`, `(N, "nas") → "voisins"`, `("172.18.0.9", "nas") → "voisins"`, `(BOX, "nas") → "box"`, `("192.168.2.240", "nas") → "ha"`, `(D1, "homelab") → "lan"`, `("192.168.2.208", "nas") → "lan"`, `("100.100.1.1", "nas") → "autre"`, `("", "nas")` et `(None, "nas") → "autre"` ;
  - `list(fm["nodes"]) == list(NODES)` ; `[t["id"] for t in fm["tracks"]]` = les 12 identifiants dans l'ordre ; aucune valeur de la carte ne contient `192.168.` (contrôle sur `json.dumps(fm)`) ;
  - ports : `nas` → `rx 5_000_000`, `tx 45_000_000`, `load == 0.36`, `state "ok"` ; `homelab` → `load == 0.048` ; fibre → `rx 30_000`, `tx 2_000`, `cap_rx 100_000_000`, `cap_tx 50_000_000`, `state "ok"`, `est True` ; `fm["waiting"] is False` ;
  - flux : `F["h:homelab>nas:ssh"]` → `ab 1_000`, `ba 3_500` (le plus fort des deux vues) ; `F["h:homelab>nas:smb"]` → `ab 4_000_000`, `ba 20_000` ; `F["h:homelab>clawhost:ssh"]` → `500 / 1_500` ; `F["h:nas>clawhost:smb"]` → `250_000 / 50_000` ; `F["h:nas>lan:smb"]` → `30_000_000 / 100_000` ; `F["h:homelab>lan:https"]` → `200_000 / 10_000` ; `F["h:homelab>internet:https"]` → `2_000 / 30_000`, `path == ["homelab", "box", "internet"]` ; `F["l:nas>ha:domotique"]` → `20_000 / 10_000` ; `F["l:homelab>mobile:tailscale"]` → `50_000 / 5_000` ; aucun flux pour le pair Tailscale `100.100.1.1` ; tous `est False` ; 10 flux en tout ;
  - pistes : `T["homelab-nas"]` → brins `smb (4_000_000 / 20_000)` puis `ssh (1_000 / 3_500)`, `load == 0.36` (le plus chargé de ses deux ports) ; `T["box-homelab"]` → brin `https` avec `ab 30_000` (du routeur vers le homelab), `ba 2_000` ; `T["internet-box"]` → `ab 30_000`, `ba 2_000` ; `T["homelab-vps"]["load"] is None` ; `T["box-clawhost"]["rate"] == 0` et `strands == []` ;
  - nœuds : `nodes["nas"]` → `up True`, `rate 50_000_000`, `cpu 16`, `ms 0.4` ; `nodes["homelab"]["temp"] == 47` ; `nodes["lan"]` → `present 23`, `rate 30_310_000` ; `"cpu" not in nodes["box"]` ; `nodes["vps"]["up"] is True` ;
  - **port partagé (Review Focus 3)** : dans `nu()`, port du NAS à `up("nas", 5_000_000, 110_000_000)` et `nas_peers[D2] = peer({445: [90_000_000, 100_000]})` → `ports["nas"]` : `load == 0.88`, `state "sat"` ; les cinq pistes qui touchent le NAS (`box-nas`, `homelab-nas`, `nas-clawhost`, `nas-ha`, `nas-lan`) ont `load == 0.88` et `state "sat"`, alors qu'aucun flux ne dépasse à lui seul 85 % de la capacité ;
  - une seule vue : `nas_peers = {}` → `F["h:homelab>nas:smb"]` vaut `4_000_000 / 20_000`, `F["h:homelab>nas:ssh"]` `1_000 / 3_000` ; pair sans `pbytes` → un seul flux de protocole `tcp` portant `out` et `in` ;
  - arête Tailscale `ts("pc", 800, 200)` → `F["l:homelab>lan:tailscale"]` ;
  - `nas: {"down": True}` → `nodes["nas"]["up"] is False` ; `clawhost: {}` → `up False` ;
  - **entrées abîmées (Review Focus 1)** : `build({})` et `build({"t": 5})` → 9 nœuds, 12 pistes, `flows == []`, `waiting True`, fibre `load None` ; `build(json.loads(json.dumps(nu())))["flows"] == fm["flows"]` (clés de port devenues chaînes) ; `build({"nas_peers": {N: None, "x": {"pbytes": {"abc": [1, 2], 445: "zz"}}}, "homelab_peers": [], "topology": {"edges": [None, {"from": "box"}, {"from": "box", "to": "nas", "ab": "x", "kind": "uplink"}]}, "speedtest": {"download": "x"}, "latency": {"nas": None}, "nas": "?", "lan_present": None})` ne lève pas et rend 12 pistes.
- [ ] **Step 2 :** le test échoue (`flowmap` absent).
- [ ] **Step 3 :** écrire les constantes de `config.py` puis `flowmap.py`. Toute lecture d'une entrée passe par de petites fonctions tolérantes (nombre ou 0, dictionnaire ou vide) : c'est ce qui garantit « jamais d'exception ».
- [ ] **Step 4 :** C1 et C3 passent.
- [ ] **Step 5 :** commit « Flux live : carte des flux, ports et pistes mesurés ».

### Task 3: carte des flux — applications, Internet, fibre

**Files:** modifier `infradash/flowmap.py`, `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: `build`, `node_of`, `FLOW_DNS_APP`, `FLOW_WAN_APPS` (tâche 2) ; `nas_containers` (`name`, `state`, `rx`, `tx`, `ips` au format `réseau=ip`, `net_measured`, `ports`), `homelab_containers`, `conntrack` (`n`, `src`, `dst`, `dport`, `rsrc`), `links` (`url`, `host`, `port`).
- Produces: `build` rend en plus `"apps"`, et ajoute ses flux de genre `app` (`id = "a:{host}:{app}>{b}:{proto}"`, `host` et `app` renseignés) :

```python
{"id": "nas:jellyfin", "host": "nas", "name": "jellyfin", "state": "on" | "idle" | "unmeasured",
 "rx", "tx", "rate",        # None si state == "unmeasured"
 "out",                     # débit qui quitte la machine ; None si on ne sait pas le séparer
 "est": bool, "peers": [{"node", "proto", "rate", "est"}], "url": str | None}
```

  Règles (spec § 6.1) :
  - une entrée par conteneur **en marche** du NAS et du homelab, dans l'ordre des listes ; `state` : `"unmeasured"` si `net_measured` est faux (jamais `"idle"`), sinon `"on"` si `rate > 0`, sinon `"idle"` ;
  - **NAS** : le conteneur d'une ligne `conntrack` et son pair se déterminent comme dans `build_topology` (conteneur = celui dont l'adresse est `rsrc`, pair `src` ; à défaut celui dont l'adresse est `src`, pair `dst`) ; le protocole vient de `dport`. Les connexions sont comptées par `(node_of(pair, "nas"), protocole)` ; la part de chaque clé est `n / total` ; `ab = tx × part`, `ba = rx × part`. `est` (application, pairs et flux) est vrai dès qu'il y a plus d'une clé. Les clés `voisins`, `autre` et `ha` restent dans `peers` mais ne donnent aucun flux. `out = rate × (1 − part des voisins)`. Sans aucune connexion : si le nom contient `vpn`, un seul pair `internet` de protocole `tcp`, `est True`, `out = rate` ; sinon `peers == []`, `out None`.
  - **Homelab** : `adguardhome` → un pair `box`, protocole `dns`, `est True`, `out = rate`, flux `a:homelab:adguardhome>box:dns` (`ab = tx`, `ba = rx`) ; chaque conteneur de `FLOW_WAN_APPS["homelab"]` → un pair `internet` avec le protocole indiqué, `est True`, `out = rate` ; tout autre conteneur : `peers == []`, `out None`.
  - `url` : seulement pour le NAS, le premier lien dont `host` est l'adresse ou le nom d'hôte de la machine (sans tenir compte de la casse), dont `port` est publié par le conteneur (`":{port}->"` présent dans `ports`) et dont l'adresse commence par `http://` ou `https://` ; sinon `None`.

- [ ] **Step 1 : tests** (`fm = flowmap.build(base())`, `A` = applications par `id`) :
  - `[a["id"] for a in fm["apps"]]` == `["nas:jellyfin", "nas:delugevpn", "nas:immich", "nas:plex-host", "nas:muet", "homelab:adguardhome", "homelab:unbound", "homelab:speedtest-tracker", "homelab:grafana"]` (`arret` absent) ;
  - `A["nas:jellyfin"]` → `state "on"`, `rate 8_200_000`, `out 8_200_000`, `est True`, `peers == [{"node": "lan", "proto": "media", "rate": 6_150_000, "est": True}, {"node": "internet", "proto": "https", "rate": 2_050_000, "est": True}]`, `url == "http://tcastelnas:8096/"` ;
  - `F["a:nas:jellyfin>lan:media"]` → `ab 6_000_000`, `ba 150_000`, `est True` ; `F["a:nas:jellyfin>internet:https"]` → `2_000_000 / 50_000`, `path == ["nas", "box", "internet"]` ;
  - `A["nas:immich"]` → `out 300_000`, pairs `lan / tcp / 300_000` puis `voisins / db / 100_000` ; `F["a:nas:immich>lan:tcp"]` → `225_000 / 75_000` ; aucun flux dont `b == "voisins"` ;
  - `A["nas:delugevpn"]` → `out 5_000_000`, `est True`, un pair `internet` ; `F["a:nas:delugevpn>internet:tcp"]` → `ab 1_000_000`, `ba 4_000_000` ;
  - **non mesuré (Review Focus 2)** : `A["nas:plex-host"]` → `state "unmeasured"`, `rate is None`, `rx is None`, `out is None`, `peers == []` ; le même conteneur avec des lignes `conntrack` sur une adresse → toujours `"unmeasured"`, aucun flux ; `A["nas:muet"]` → `state "idle"`, `rate 0` ;
  - `A["homelab:adguardhome"]` → pair `box / dns / 100_000`, `est True` ; `A["homelab:unbound"]` → pair `internet / dns / 20_000` ; `A["homelab:speedtest-tracker"]` → `state "idle"`, aucun flux ; avec `hc("speedtest-tracker", 9_000_000, 500_000)` → `F["a:homelab:speedtest-tracker>internet:https"]` vaut `500_000 / 9_000_000` et la fibre le compte ; `A["homelab:grafana"]` → `state "on"`, `rate 10_000`, `out is None`, `peers == []`, et aucun flux dont `app == "grafana"` ;
  - un seul pair : conteneur `solo` avec une seule ligne `ct(2, D1, N, 8096, …)` → application, pair et flux `est False` ; `delugevpn` **avec** des connexions vues → réparti selon elles, plus de 100 % Internet ;
  - `url` : lien en `javascript:alert(1)` sur le bon port → `None` ; lien sur un port non publié → `None` ; `host` égal à l'adresse du NAS → accepté ; aucune application du homelab n'a d'`url` ;
  - fibre : `rx 4_095_000`, `tx 3_007_000`, `abs(load − 0.06014) < 1e-9`, `state "ok"` ; `speedtest: {}` → `load`, `state`, `cap_rx` à `None` et `T["internet-box"]["load"] is None` ; `speedtest: {"download": 40e6, "upload": 20e6}` → `abs(load − 1.2028) < 1e-9`, `state "sat"`, et `T["internet-box"]["state"] == "sat"` ;
  - pistes : `T["box-nas"]` → brins `tcp (ab 4_000_000, ba 1_000_000)` puis `https (ab 50_000, ba 2_000_000)`, `est True`, `rate 7_050_000` ; `T["box-homelab"]` → brins `dns (ab 55_000, ba 65_000, est True)` puis `https (ab 30_000, ba 2_000, est False)`, piste `est True` ; `T["internet-box"]` → brins `tcp (ab 4_000_000, ba 1_000_000)`, puis `https (ab 80_000, ba 2_002_000, est True)` (mesuré et estimé mélangés donnent estimé), puis `dns (ab 15_000, ba 5_000)` ; `rate 7_102_000 == fibre rx + tx` ; `T["nas-lan"]` → `smb (30_000_000 / 100_000, est False)`, `media (6_000_000 / 150_000, est True)`, `tcp (225_000 / 75_000, est True)` ;
  - `nodes["internet"]` → `rate 7_102_000`, `est True` ; `nodes["box"]["rate"] == 7_202_000` ; `nodes["nas"]["containers"] == 5`, `nodes["homelab"]["containers"] == 4` ;
  - entrées abîmées : `conntrack: [{"n": 1}, None, "x", ct("z", D1, N, "p", "172.18.0.2")]`, `nas_containers: [None, {"name": "c"}, {"name": "d", "state": "running", "rx": None, "tx": "x", "ips": None}]`, `links: [None, {"url": 5}]` → aucune exception.
- [ ] **Step 2 :** le test échoue (clé `apps` absente).
- [ ] **Step 3 :** implémenter. Les tests de la tâche 2 restent verts sans être modifiés (ils portent sur `nu()`).
- [ ] **Step 4 :** C1 et C3 passent.
- [ ] **Step 5 :** commit « Flux live : applications, part Internet et charge de la fibre ».

### Task 4: carte des flux — non attribué, total, protocoles, classement

**Files:** modifier `infradash/flowmap.py`, `tools/test-flowmap.py`.

**Interfaces:**
- Consumes: `flows`, `apps`, `ports` (tâches 2 et 3).
- Produces: `build` rend en plus :
  - `"unattributed": {serveur: int}` = `max(0, rx + tx du port − somme des flux dont le chemin contient ce serveur)` ;
  - `"total": {"rate": int, "est": True}` = somme des `rx + tx` des trois ports − somme des flux dont les deux bouts sont des serveurs (jamais négatif) ;
  - `"protos": [{"proto", "rate", "est"}]` : chaque flux compté une fois, additionné par protocole, trié par débit décroissant ; en dernier `{"proto": "na", "rate": somme du non attribué, "est": False}` si elle est > 0 ;
  - `"rank": [...]`, 12 entrées au plus, triées par `(−rate, id)`, `rate > 0` seulement :
    - application en marche : `{"kind": "app", "id": id de l'application, "name", "host", "a": host, "b": nœud de son plus gros pair hors voisins ou None, "proto": protocole de ce pair ou None, "rate": out s'il est connu sinon rate, "est": celui de l'application si out est connu sinon False, "inner": out is None}` (`inner` vrai = « échanges entre conteneurs compris ») ;
    - flux de genre `hote` ou `lien` : `{"kind": "flux", "id": id du flux, "name": None, "host": None, "a", "b", "proto", "rate", "est", "inner": False}` (le navigateur le nomme par son protocole) ;
  - dans chaque port, `"top"` : le plus gros contributeur parmi les flux qui passent par lui (pour la fibre : ceux dont `b == "internet"`), les flux d'une même application étant additionnés, les autres additionnés par protocole : `{"kind": "app" | "proto", "name", "host", "proto", "rate", "est"}`, ou `None` si rien ne passe.

- [ ] **Step 1 : tests** (`fm = flowmap.build(base())`) :
  - `unattributed == {"homelab": 3_551_500, "nas": 2_045_500, "clawhost": 98_000}` ; un port plus petit que ses flux donne `0`, jamais un négatif ;
  - `total == {"rate": 54_073_500, "est": True}` (58 400 000 − 4 326 500 d'échanges entre serveurs, comptés une seule fois) ; `build({})["total"] == {"rate": 0, "est": True}` ;
  - `protos` == `smb 34_420_000 (False)`, `media 6_150_000 (True)`, `tcp 5_300_000 (True)`, `https 2_292_000 (True)`, `dns 120_000 (True)`, `tailscale 60_000 (False)`, `domotique 30_000 (False)`, `ssh 6_500 (False)`, `na 5_695_000 (False)`, dans cet ordre ;
  - `[r["id"] for r in fm["rank"]]` == `["h:nas>lan:smb", "nas:jellyfin", "nas:delugevpn", "h:homelab>nas:smb", "h:nas>clawhost:smb", "nas:immich", "h:homelab>lan:https", "homelab:adguardhome", "l:homelab>mobile:tailscale", "h:homelab>internet:https", "l:nas>ha:domotique", "homelab:unbound"]` ; l'entrée `nas:jellyfin` → `rate 8_200_000`, `est True`, `b "lan"`, `proto "media"`, `inner False` ; `nas:immich` → `rate 300_000` (ce qui quitte la machine, pas 400 000) ; l'égalité à 300 000 est départagée par `id` ;
  - avec `hc("grafana", 500_000, 500_000)` : une entrée `homelab:grafana` → `rate 1_000_000`, `est False`, `inner True`, `b None`, `proto None` ; `plex-host` et `muet` n'apparaissent jamais ;
  - `ports["nas"]["top"] == {"kind": "proto", "name": None, "host": None, "proto": "smb", "rate": 34_420_000, "est": False}` ; `ports["homelab"]["top"]["proto"] == "smb"` et `rate 4_020_000` ; `ports["fibre"]["top"] == {"kind": "app", "name": "delugevpn", "host": "nas", "proto": "tcp", "rate": 5_000_000, "est": True}` ; `build({})["ports"]["nas"]["top"] is None`.
- [ ] **Step 2 :** le test échoue (clé `total` absente).
- [ ] **Step 3 :** implémenter ; les tests des tâches 2 et 3 restent verts sans être modifiés.
- [ ] **Step 4 :** C1 et C3 passent.
- [ ] **Step 5 :** commit « Flux live : non attribué, débit total, protocoles et classement ».

### Task 5: publication, enregistrement, jeux d'exemple

**Files:** modifier `infradash/flowmap.py`, `server.py:57-58` et `:122`, `infradash/vm.py`, `static/js/core.js:4` et `:314`, `tools/test-flowmap.py` ; créer `static/demo/flowmap-calme.json`, `static/demo/flowmap-sature.json`.

**Interfaces:**
- Consumes: `flowmap.build` (tâches 2 à 4) ; `STATE` ; `vm._l`, `vm.push`.
- Produces:
  - `flowmap.inputs() -> dict` : lit `live` (`homelab`, `nas`, `clawhost`, `homelab_peers`, `nas_peers`, `homelab_containers`, `nas_containers`, `nas_conntrack`, `latency`), `slow` (`speedtest`, `homepage_links.links`, `lan_inventory.devices` : `lan_present` = appareils présents hors machines d'infrastructure) et `derived.topology` ; `t = time.time()`.
  - `server.derived_fast` publie `derived.flowmap = flowmap.build(flowmap.inputs())` **après** la topologie ; `payload` ajoute `"flowmap"` au même niveau que `"topology"` (donc à chaque envoi).
  - `core.js` : `S.flowmap` (`null` au départ), mis à jour comme `S.topology`.
  - `vm._line(metric, value, labels) -> str | None` : la ligne `infradash_<metric>{…} <valeur>` (sans accolades quand il n'y a pas d'étiquette), `None` si la valeur n'est pas un nombre ; `push` l'utilise à la place de sa fonction interne.
  - `vm.flowmap_series(fm) -> list[tuple[str, float, dict]]` (pure), écrite par `push` seulement si la carte a moins de 30 s :

    | Série | Étiquettes | Valeur |
    |---|---|---|
    | `fm_total_bytes` | aucune | `total.rate` (toujours écrite) |
    | `fm_port_load` | `port` (`homelab`, `nas`, `clawhost`, `fibre`) | `load` (omise si `None`) |
    | `fm_strand_bytes` | `track`, `proto`, `dir` (`ab`, `ba`), `est` (`"0"`, `"1"`) | débit du brin dans ce sens (omise si 0) |
    | `fm_app_bytes` | `host`, `app`, `dir` (`rx`, `tx`) | débit de l'application en marche |
    | `fm_app_peer_bytes` | `host`, `app`, `peer`, `proto` | part vers ce pair, voisins compris |
    | `fm_unattributed_bytes` | `host` | non attribué (toujours écrite) |

    `push` écrit aussi `ping_loss_percent{host}` à partir de `live.latency` (champ `loss`), à côté de `ping_ms`.
  - `tools/test-flowmap.py --demo` écrit les deux jeux d'exemple (`json.dumps(fm, ensure_ascii=False, indent=1, sort_keys=True)`, avec `fm["t"] = 0` et `fm["demo"] = "calme"` ou `"sature"`) ; sans option, le test vérifie que les fichiers du dépôt sont identiques à ce qu'il régénère. `sature()` = `base()` avec : port du NAS `up("nas", 5_000_000, 110_000_000)`, `nas_peers[D2] = peer({445: [90_000_000, 100_000]})`, `speedtest = {"download": 40e6, "upload": 20e6}`, `clawhost = {"up": False}`, et un conteneur du NAS de plus, `cont('a<b>&"c', 1_000, 2_000, "172.18.0.8")`.

- [ ] **Step 1 : tests.**
  - `flowmap.build(flowmap.inputs())` sur l'état vide du test → aucune exception, `waiting True`, 12 pistes ; après `STATE.set("live", "nas_peers", base()["nas_peers"])`, `inputs()["nas_peers"]` les contient ;
  - `vm._line("fm_total_bytes", 5, {}) == "infradash_fm_total_bytes 5.0"` ; `vm._line("x", None, {}) is None` ; `vm._line("x", "abc", {}) is None` ; **nom hostile (Review Focus 5)** : `vm._line("fm_app_bytes", 1, {"app": 'a<b>&"c'}) == 'infradash_fm_app_bytes{app="a_b___c"} 1.0'` ;
  - `s = vm.flowmap_series(flowmap.build(base()))` contient `("fm_total_bytes", 54_073_500, {})`, `("fm_port_load", 0.36, {"port": "nas"})`, `("fm_strand_bytes", 30_000_000, {"track": "nas-lan", "proto": "smb", "dir": "ab", "est": "0"})`, `("fm_strand_bytes", 6_000_000, {"track": "nas-lan", "proto": "media", "dir": "ab", "est": "1"})`, `("fm_app_bytes", 8_000_000, {"host": "nas", "app": "jellyfin", "dir": "tx"})`, `("fm_app_peer_bytes", 6_150_000, {"host": "nas", "app": "jellyfin", "peer": "lan", "proto": "media"})`, `("fm_app_peer_bytes", 100_000, {"host": "nas", "app": "immich", "peer": "voisins", "proto": "db"})`, `("fm_unattributed_bytes", 2_045_500, {"host": "nas"})` ; 4 séries `fm_port_load`, et 3 avec `speedtest: {}` ; aucune série ne nomme `plex-host` ni `muet` ; `vm.flowmap_series(None) == []` et `vm.flowmap_series({}) == []` ;
  - `flowmap.build(sature())` : `ports["nas"]["state"] == "sat"`, `ports["fibre"]["state"] == "sat"`, `nodes["clawhost"]["up"] is False`, une application nommée `a<b>&"c` ;
  - jeux d'exemple : les deux fichiers existent, sont à jour (sinon « jeu d'exemple périmé : relancer avec --demo »), et ne contiennent ni `192.168.` ni `172.18.`.
- [ ] **Step 2 :** le test échoue (`inputs` absent).
- [ ] **Step 3 :** implémenter, puis `python3 -I tools/test-flowmap.py --demo` pour écrire les deux jeux d'exemple.
- [ ] **Step 4 :** C1 et C3 passent ; puis, serveur de test lancé comme en C4 et 6 s d'attente (la première carte est publiée 5 s après le démarrage) : `curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; assert len(fm["tracks"]) == 12 and len(fm["nodes"]) == 9; print("ok")'` → `ok` ; `curl -fsS http://127.0.0.1:7070/demo/flowmap-calme.json | head -c 20` répond ; `curl -fsS http://127.0.0.1:7070/api/health` répond et la boucle `derived.fast` n'est pas en erreur dans `collectors`. Arrêter le serveur ; `git status --short` ne montre rien de `data/` ni `logs/`.
- [ ] **Step 5 :** commit « Flux live : carte publiée, séries enregistrées, jeux d'exemple ».

### Task 6: dessin — la vue d'ensemble

**Files:** créer `static/js/circuit.js`, `static/js/circuit-iso.js`, `static/css/flows.css`, `tools/visu-flux.js` ; modifier `static/index.html` (feuille de style, scripts, section `v-flows`), `static/js/core.js:11-16` (palette), `static/js/views.js:40-107`.

**Interfaces:**
- Consumes: la carte des flux (`S.flowmap`, tâche 5) ; de l'app : `ENGINES` et sa boucle (`flows.js` : un moteur a `el` et `frame(dt, t)`, il n'est appelé que si `el` est visible), `PROTO`, `fmtRate`, `esc`, `segment`, `Galaxy`. De la maquette : `iso.js` (projection, géométrie, briques 3D, `device`, `label`, `bar`, `gridFloor`, `line`, `idle`, `buildOver`, `drawOver`, `particles`, `pick`), `data.js:101-150` (outils) et `:318-341` (paquets), `main.js:11-41` (canevas, souris).
- Produces:
  - `core.js` : `PROTO.https` devient `["#64D2FF", "HTTPS"]`, `PROTO.tcp` `["#7F9CC4", "Autre"]` ; ajouts `ftp: ["#F7A8D8", "FTP"]` et `na: ["#6E7681", "Non attribué"]`.
  - `CX` (objet global, `circuit.js`) : outils de la maquette (`lerp`, `clamp`, `smooth`, `ease`, `inten`, `strandW`, `rgba`, `mix`, `sprite`, `pill`, `heatCol`…) ; `CX.W = 1360`, `CX.H = 850` ; `CX.REDUCED` ; `CX.model(fm, prev) -> M` : le modèle de travail du dessin (`M.nodes[id]` = nœud de la carte + `kind` de dessin + `col` + `port` ; `M.flows` = flux + `edges` (ses pistes dans l'ordre du chemin) + `shown` (débit affiché) ; `M.edges` = pistes par identifiant, brins décalés côte à côte ; `M.bars[serveur]` = ses 4 applications les plus bavardes ; `M.top` = premier du classement) ; `CX.step(M, dt)` : le débit affiché rejoint la mesure en 1 s environ (pas de saut toutes les 3 s) ; `CX.parts` : les paquets, repris de `partStep` (900 au plus ; émission × 0,3 si `CX.REDUCED`).
  - `CX.Iso` (`circuit-iso.js`) : `init()`, `setModel(M)`, `draw(g, V, dt, t)`, `pick(x, y) -> id | null`.
  - `class Circuit` (`circuit.js`) : `constructor(el, opts = {})` (`opts.onPick(id)` ; crée le `<canvas>`, s'inscrit dans `ENGINES`, suit la taille de `el`, résolution plafonnée à 2) ; `setData(fm)` (accepte `null`) ; `setHover(sel)` (`null`, `{node}`, `{app}` ou `{flow}`) ; `frame(dt, t)` ; `stats() -> {tracks, particles, frames, focus, hover, reduced, ports: {id: state}}`.
  - `views.js` : `let FLOW_CIRCUIT` ; `flowsData()` (le jeu d'exemple s'il est chargé, sinon `S.flowmap`) ; `renderFlows(first)` monte `Circuit` dans `#fl-stage` et lui passe les données à chaque appel.
  - `index.html`, section `v-flows` : barre du haut avec `#fl-hint` (« Clique une machine pour l'ouvrir ») et `#fl-demo` (pastille « données d'exemple », cachée par défaut) ; `.fl-wrap` contenant la scène `#fl-stage` et le panneau `#fl-rail` (vide à cette tâche) ; dessous, la grille actuelle avec `#ch-net-live` et `#flow-clients`, inchangée. Disparaissent : `#flow-mode`, `#flow-opts`, `#flow-topo`, `#flow-list`, `#flow-total` ; dès cette tâche `renderFlows` n'appelle plus `setFlowMode` ni `Galaxy` (le mode « Réseau local » revient à la tâche 8, d'ici là `#flows/lan` ouvre la vue d'ensemble). Ordre des scripts : `flows.js`, `circuit.js`, `circuit-iso.js`, puis les autres.

  Décisions de dessin :
  - objet par nœud : `internet` globe, `box` routeur, `homelab` baie, `nas` NAS, `clawhost` mini-PC, `ha` maison, `vps` nuage, `mobile` téléphone (positions et couleurs de la maquette) ; `lan` : une dalle à deux murets (celle des pièces de la maquette, sans appareils détaillés), teinte neutre `#D7DBE2`, à l'emplacement `cine` de la maquette ; tracés au sol de la maquette pour les pistes qu'elle a, `nas-lan` = son `nas|cine`, `homelab-lan` et `homelab-clawhost` à tracer (au sol, sans traverser un objet ni recouvrir un autre tracé) ; `homelab-vps` et `homelab-mobile` en arc, comme la maquette. Ne pas reprendre : pièces détaillées, appareils, calques, frise, simulation, horloge.
  - brin : épaisseur `strandW(débit)`, couleur du protocole, **tirets si `est`** ; paquets dans le sens réel, ralentis par la charge de la piste (`slow = 1 − 0.72 × smooth(0.55, 1, load)`) ; étiquette au nom du premier du classement qui voyage avec ses paquets ;
  - port `busy` ou `sat` : socle du serveur orange (`#FF9F0A`) ou rouge (`#FF453A`) et pastille « {contributeur} · {port} à {N} % » ({port} = « port du homelab », « port du NAS », « port de clawhost ») ; fibre : même pastille près du globe (« fibre à N % », plafonné à 100) ;
  - étiquette sous une machine : débit (« ≈ » si estimé) et processeur s'il existe ; sous l'îlot : « N présents » et son débit ; `up === false` : objet éteint, « injoignable », pistes au repos sans chiffre ; `waiting` : aucun paquet ;
  - survol d'un objet : il s'éclaire, le reste s'estompe, ses pistes restent vives ; curseur en main ; clic → `opts.onPick(id)` ;
  - `CX.REDUCED` : pas de pulsation ; sous 700 px la scène garde 780 px de large dans un conteneur à défilement horizontal.
  - Jeu d'exemple : si l'adresse porte `?demo=calme` ou `?demo=sature` (liste fermée, lue par `new URLSearchParams(location.search)`), `views.js` charge `/demo/flowmap-<nom>.json`, l'utilise à la place de `S.flowmap` et affiche `#fl-demo`. Toute autre valeur est ignorée.

- [ ] **Step 1 : contrôle visuel.** Créer `tools/visu-flux.js` (Playwright préinstallé en session cloud ; `node tools/visu-flux.js [dossier]` ; adresse `http://127.0.0.1:7070` ; même forme que les tests Python : `ok` / `ÉCHEC`, arrêt au premier échec, ligne finale « N contrôles passés. » ; captures dans le dossier donné, jamais dans le dépôt). Toute erreur de page ou de console fait échouer le contrôle en cours. Contrôles de cette tâche :
  - `/?demo=calme#flows` à 1500 × 900 : `#fl-stage canvas` existe et a une largeur > 0 ; `#fl-demo` est visible et contient « données d'exemple » ; `FLOW_CIRCUIT.stats().tracks === 12` ; après 2 s, `particles > 0` et `particles <= 900`, et `frames` augmente ; capture ;
  - `/?demo=sature#flows` : `stats().ports.nas === "sat"`, `stats().ports.fibre === "sat"` ; capture ;
  - **vue cachée (Review Focus 5)** : passer à `#machines`, attendre 500 ms : `frames` n'augmente plus sur 500 ms ;
  - `/#flows` sans jeu d'exemple : aucune erreur, `#fl-demo` caché ; `/?demo=nimporte#flows` : idem ;
  - animations réduites (`page.emulateMedia({ reducedMotion: "reduce" })`) : `stats().reduced === true`, aucune erreur ;
  - fenêtres de 1280, 800 et 420 px de large : `document.documentElement.scrollWidth <= innerWidth` ; captures ;
  - `/#today` : `#td-topo canvas` existe ; `/#backups` : aucune erreur.
- [ ] **Step 2 :** C4 → échec au premier contrôle (`#fl-stage` absent).
- [ ] **Step 3 :** implémenter. Chaque fichier JavaScript créé est une seule fonction englobante ; seuls `CX` et `Circuit` sont globaux.
- [ ] **Step 4 :** C2 et C4 passent. Regarder les captures : à 1280 px aucune étiquette n'en recouvre une autre, aucune piste ne traverse un objet, les brins estimés sont en tirets, le socle du NAS est rouge dans le jeu « sature ». Ne rien conclure des valeurs affichées sans jeu d'exemple.
- [ ] **Step 5 :** commit « Flux live : circuit en relief, vue d'ensemble ».

### Task 7: panneau latéral et bandeau

**Files:** modifier `static/js/views.js`, `static/index.html`, `static/css/flows.css`, `tools/visu-flux.js`.

**Interfaces:**
- Consumes: `flowsData()`, `FLOW_CIRCUIT.setHover` (tâche 6) ; `rank`, `ports`, `protos`, `total`, `nodes` de la carte ; de la maquette : `syncList` et les lignes du panneau (`main.js:82-175`), les styles correspondants de `app.css`.
- Produces, dans `views.js` :
  - `flRate(rate, est) -> string` : `fmtRate(rate)`, précédé de « ≈ » si `est` ; `FL_STATE = { ok: "fluide", busy: "chargé", sat: "saturé" }` ; `FL_PORT = { homelab: "Port du homelab", nas: "Port du NAS", clawhost: "Port de clawhost", fibre: "Fibre" }` ; `flName(x)` : nom d'une entrée du classement ou d'un contributeur (`name` sans le préfixe `binhex-`, sinon le libellé de son protocole dans `PROTO`) ;
  - `flowsHud(fm)` → `#fl-hud`, incrusté dans la scène, masqué sous 700 px : « Instant affiché · Direct » ; « Débit total · ≈ … » ; « Fibre utilisée par les serveurs · ≈ N % » (sans test de débit : « ≈ » suivi du débit, pas de pourcentage) ; « Latence Internet · N ms » avec « · P % perdus » s'il y en a (cellule absente sans mesure) ; « Appareils présents · N » ; si `waiting` : « en attente de mesures » ;
  - `flowsRail(fm)` → `#fl-rail`, trois blocs et une liste :
    - « Les plus bavardes » (`#fl-rank`) : les 6 premiers de `rank` ; par ligne : pastille de la couleur du protocole, nom, sous-titre « {libellé de a} → {libellé de b} · {protocole} » (pour une application sans pair connu : « destinataire non mesuré » ; avec `inner` : « échanges entre conteneurs compris »), débit par `flRate`, barre proportionnelle ; les lignes glissent quand l'ordre change (`syncList`) ; survol ou focus clavier d'une ligne → `setHover({app})` ou `{flow}` ;
    - « Liens les plus chargés » (`#fl-links`) : les 3 plus chargés parmi les trois ports et la fibre (un `load` à `None` passe en dernier et s'affiche sans jauge, « pas de test de débit récent ») ; par ligne : nom (`FL_PORT`), jauge, pourcentage (plafonné à 100), mot d'état (`FL_STATE`, jamais la couleur seule), contributeur (`flName(top)`) ;
    - « Par protocole » (`#fl-protos`) : barre empilée et pastilles avec libellé et débit, « Non attribué » en gris à la fin ;
    - `#fl-nodes` : un bouton par nœud, portant `data-id` (les 8 machines puis « Appareils du réseau local »), pour ouvrir au clavier ce que le dessin ouvre au clic ; à cette tâche ils appellent le même `onPick`.
  - sous 980 px : scène puis panneau, empilés.

- [ ] **Step 1 : contrôles** ajoutés à `tools/visu-flux.js` :
  - `calme` : `#fl-rank li` → 6 lignes ; la première contient « SMB » et « NAS Unraid » ; la ligne de `jellyfin` contient « ≈ », celle du premier flux SMB n'en contient pas **(Review Focus 2)** ; `#fl-links li` → 3 lignes, chacune avec un mot parmi fluide, chargé, saturé ; `#fl-protos` contient « Non attribué » ; `#fl-nodes button` → 9 ; `#fl-hud` contient « Direct », « Fibre utilisée par les serveurs » et deux « ≈ » au moins ;
  - `sature` **(Review Focus 3)** : la première ligne de `#fl-links` contient « Fibre » ou « Port du NAS », les deux premières contiennent « saturé », et celle du NAS contient « SMB » ; un pourcentage affiché ne dépasse jamais 100 ;
  - survol de la deuxième ligne de `#fl-rank` : `stats().hover` n'est plus `null` ; souris sortie : `null` ;
  - sans jeu d'exemple : `#fl-rail` s'affiche sans erreur (listes vides admises) ;
  - à 800 px : `#fl-rail` est sous `#fl-stage` (son bord haut est plus bas que le bord bas de la scène) ; à 420 px : `#fl-hud` n'est pas visible.
- [ ] **Step 2 :** C4 → échec (`#fl-rank` absent).
- [ ] **Step 3 :** implémenter ; tout texte venant des données passe par `esc`.
- [ ] **Step 4 :** C2 et C4 passent ; captures relues (1500, 800 et 420 px).
- [ ] **Step 5 :** commit « Flux live : panneau latéral et bandeau de chiffres ».

### Task 8: focus sur une machine, adresses, îlot provisoire

**Files:** modifier `static/js/circuit.js`, `static/js/circuit-iso.js`, `static/js/views.js`, `static/index.html` (section `v-flows` ; boutons de la carte d'accueil, ligne 104), `static/css/flows.css`, `tools/visu-flux.js`.

**Interfaces:**
- Consumes: tâches 6 et 7 ; `apps`, `flows`, `unattributed`, `ports`, `nodes` de la carte ; de la maquette : `focusModel` (`data.js:291-316`), `buildFocus`, `drawFocus`, `setFocus`, `scene`, `draw` (`iso.js:328-467`), `setFocus` et `buildFocusRail` (`main.js:43-64`, `:177-190`) ; `Galaxy` et `galaxyData("lan")` existants ; `UI.machHost`.
- Produces:
  - `CX.focusModel(M, id)` : les lignes du focus = les flux qui touchent le nœud, plus les applications en marche du nœud qui n'ont aucun flux (barre sans brin), triés par débit, **8 au plus** ; pairs répartis à gauche et à droite comme dans la maquette ; pour le routeur, les flux en transit ont le local à gauche et Internet à droite.
  - `Circuit.setFocus(id | null)` : zoom fondu d'environ 0,75 s (immédiat si `CX.REDUCED`) ; `stats().focus` ; clic sur un pair dans le focus → `opts.onPick(pair)`.
  - `views.js` : `setFlowFocus(id)` est le seul point d'entrée : il écrit l'adresse (`#flows` ou `#flows/<id>`), et c'est la lecture de l'adresse qui applique l'état. Grammaire : `#flows` et `#flows/topo` → vue d'ensemble ; `#flows/<id>` avec `id` parmi `internet`, `box`, `homelab`, `nas`, `clawhost`, `ha`, `vps`, `mobile` → focus ; `#flows/lan` → mode « Réseau local » ; toute autre valeur → vue d'ensemble. `Échap` et le bouton `#fl-back` (« ← Vue d'ensemble ») ramènent à `#flows`. `#fl-hint` devient « Clique un pair pour passer à lui · Échap pour revenir » dans un focus. `UI.flowMode` disparaît.
  - Mode « Réseau local » (îlot provisoire, spec § 7.1) : un clic sur l'îlot ou sur son bouton ouvre `#flows/lan` ; la scène laisse la place au schéma actuel (`Galaxy` avec `galaxyData("lan")`, dans `#fl-lan`), avec son texte d'aide actuel et le bouton `#fl-back`. `galaxyData` ne garde que cette branche ; `setFlowMode`, les modes « Galaxie NAS » et « Galaxie homelab » et les options « Débits » et « Turbo ×4 » sont supprimés. La classe `Galaxy` reste.
  - `flowsFocusRail(fm, id)` → `#fl-focus`, qui remplace les trois blocs du panneau pendant un focus :
    - titre (libellé du nœud) et, si `up === false`, « injoignable » ;
    - tuiles (`#fl-tiles`), **seulement celles dont la donnée existe** : processeur, mémoire, température, conteneurs, débit total (`flRate`), charge de son port réseau (pourcentage et mot d'état), temps de réponse, paquets perdus ; pour `internet` : débit et « Fibre utilisée par les serveurs » ; « Non attribué · … » pour un serveur dont la part est > 0 ;
    - applications (`#fl-apps`, serveurs seulement, toutes, triées par débit) : nom ; débit par `flRate(out ?? rate, est)`, ou « au repos » (`idle`), ou « non mesurée » (`unmeasured`) ; sous-titre : ses pairs (« → Appareils du réseau local · Média »), « destinataire non mesuré » si elle n'en a pas, « échanges entre conteneurs compris » si `out` est inconnu ; lien « ouvrir » (`target="_blank" rel="noopener"`) seulement si `url` existe ; pour clawhost, à la place de la liste : « applications non mesurées : seuls ses échanges avec les autres serveurs sont visibles » ;
    - « Parle avec » (`#fl-peers`) : une pastille-bouton par pair, portant `data-id`, qui ouvre son focus ;
    - « Aller plus loin » (`#fl-more`), table `FLOW_MORE` : homelab et NAS → fiche de la machine (`#machines`, en réglant `UI.machHost`), conteneurs (`#containers`), vulnérabilités (`#vulns`), ports (`#ports`), planning (`#planning`), et pour le NAS stockage (`#storage`) et sauvegardes (`#backups`) ; clawhost → fiche, vulnérabilités, ports ; routeur → réseau local (`#lan`), réseau (`#network`) ; Internet → flux sortants (`#egress`), réseau ; Home Assistant → réseau local ; VPS et mobiles → réseau. Chaque cible doit exister dans `VIEWS` (`core.js`).
  - `index.html:104` : les boutons « Galaxie NAS » et « Galaxie homelab » de la carte d'accueil deviennent « NAS » et « Homelab » (mêmes adresses).

- [ ] **Step 1 : contrôles** ajoutés à `tools/visu-flux.js` (jeu `calme` sauf mention) :
  - clic sur `#fl-nodes button[data-id="nas"]` → adresse `#flows/nas`, `stats().focus === "nas"`, `#fl-focus` visible avec « NAS Unraid », `#fl-rank` caché, au moins 4 tuiles ; capture après 1 s ;
  - **(Review Focus 2)** dans `#fl-apps` : la ligne `plex-host` contient « non mesurée » et pas « au repos » ; la ligne `muet` contient « au repos » ; la ligne `jellyfin` contient « ≈ » et un lien « ouvrir » ; focus `homelab` : la ligne `grafana` contient « destinataire non mesuré » ; focus `clawhost` : « applications non mesurées » ; jeu `sature`, focus `clawhost` : « injoignable » ;
  - **(Review Focus 5)** jeu `sature`, focus `nas` : le texte de `#fl-apps` contient `a<b>&"c` et `#fl-apps b` n'existe pas ;
  - pastille `#fl-peers [data-id="homelab"]` → `#flows/homelab` ; `Échap` → `#flows`, `stats().focus === null`, `#fl-rank` visible ; `#fl-back` fait de même ;
  - « Aller plus loin » : focus `nas` → liens vers `#storage` et `#backups` ; `box` → `#lan` et `#network` ; `internet` → `#egress` ; clic sur « fiche de la machine » depuis `nas` → vue `#machines` ;
  - **(Review Focus 4)** chargement direct de `/?demo=calme#flows/homelab` → focus homelab ; `#flows/nas` → focus NAS ; `#flows/lan` → `#fl-lan` visible, scène cachée, `#fl-back` visible, puis retour à la vue d'ensemble ; `#flows/topo` et `#flows/inconnu` → vue d'ensemble, aucune erreur ; `/#today` : les boutons « NAS » et « Homelab » existent et mènent à `#flows/nas` et `#flows/homelab` ; `/#backups` : aucune erreur ;
  - focus à 420 px et en animations réduites : aucune erreur, pas de débordement de la page.
- [ ] **Step 2 :** C4 → échec (`#fl-focus` absent).
- [ ] **Step 3 :** implémenter ; tout texte venant des données passe par `esc`, une adresse `url` n'est posée que dans un attribut `href` échappé.
- [ ] **Step 4 :** C2 et C4 passent ; captures relues (focus NAS, focus routeur, mode « Réseau local »).
- [ ] **Step 5 :** commit « Flux live : focus sur une machine, adresses et îlot provisoire ».

### Task 9: documentation et contrôle complet

**Files:** modifier `README.md` (nouvelle section à la fin des sections datées), `CLAUDE.md`.

**Interfaces:**
- Consumes: tout ce qui précède.
- Produces:
  - `README.md`, section « Flux live : circuit en relief, lot 1 (AAAA-MM-JJ du commit) », à la forme des sections existantes : **Où le voir** (`#flows`, `#flows/<machine>`) ; **Ce que la vue montre** (pistes = conversations, charge = ports à 1 Gb/s et fibre, seuils 60 % et 85 %, « ≈ » et tirets, focus, îlot provisoire) ; **Ce que la vue ne fait pas** (trafic direct des appareils vers Internet, paquets, UDP hors conteneur, destinataire des conteneurs du homelab, applications de clawhost ; « Fibre utilisée par les serveurs » n'est pas « la fibre est libre » ; pièces, calques et frise : lots suivants) ; **Mise en service progressive** (la vue marche dès le redémarrage ; les séries `infradash_fm_*` s'accumulent pour la future frise) ; **Vérifier après mise en service** (les commandes ci-dessous) ; **Retour arrière** (revenir au commit précédent ; les séries ajoutées peuvent rester).
  - `CLAUDE.md` : `python3 -I tools/test-flowmap.py` ajouté à la commande des tests ; sous « Lancer l'interface dans le cloud », deux lignes : le jeu d'exemple (`http://127.0.0.1:7070/?demo=calme#flows`, ou `sature`) et le contrôle `node tools/visu-flux.js <dossier hors dépôt>` (session cloud seulement).

  Commandes à donner à l'utilisateur pour le homelab (dans le README et dans le message final) :

```bash
cd ~/infra-dashboard && git pull origin claude/clever-turing-fofzeh
```

```bash
kill "$(cat ~/infra-dashboard/data/infradash.pid)"
```

```bash
curl -fsS http://127.0.0.1:7070/api/state | python3 -c 'import json,sys; fm=json.load(sys.stdin)["flowmap"]; print("total", fm["total"]); print({k: (v["load"], v["state"]) for k, v in fm["ports"].items()}); [print(r["name"] or r["proto"], r["rate"], "≈" if r["est"] else "") for r in fm["rank"][:6]]; print("non attribué", fm["unattributed"])'
```

```bash
curl -fsS 'http://127.0.0.1:8428/api/v1/query?query=infradash_fm_total_bytes'
```

- [ ] **Step 1 :** écrire les deux documents.
- [ ] **Step 2 :** C1, C2, C3 et C4 passent d'un bout à l'autre.
- [ ] **Step 3 :** `git status --short` ne montre que des fichiers voulus ; `git diff 2ef68a5 --stat -- infradash/model.py static/js/flows.js static/js/today.js infradash/remedy.py infradash/agenda.py infradash/pilot.py` est vide.
- [ ] **Step 4 :** commit « Flux live : documentation du lot 1 », puis `git push -u origin claude/clever-turing-fofzeh`.

---

## Lots suivants (hors de ce plan)

Chacun aura son plan après validation du précédent sur le homelab : **lot 2**, pièces (champ `room`, îlots, focus pièce, enregistrement par appareil ; le mode « Réseau local » et le tableau « Clients du NAS » disparaissent) ; **lot 3**, calques latence et destinations Internet, ligne de diagnostic ; **lot 4**, frise des dernières 24 h (lecture des séries `infradash_fm_*` par une route `GET` à requêtes fixes ; le graphique temps réel disparaît).
