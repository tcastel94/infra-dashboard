# Switch D-Link, lot B : le câblage réel dans « Flux live » — conception détaillée

Date : 2026-12-21. Projet : InfraDash (homelab perso). Suite de `2026-12-21-switch-cablage-design.md` (lot A livré et fusionné
dans `main` en `46f9a1b`, validé sur le homelab) ; ce document détaille son § 7 (« Lot B — principes »), que l'utilisateur a
approuvé avec le croquis ci-dessous.

## 1. Intention

« Flux live » dessine aujourd'hui des liaisons logiques : le routeur relié directement à chaque serveur, une ligne droite
Homelab ⇄ NAS, et les pièces reliées au Homelab et au NAS. L'utilisateur veut voir **son vrai réseau** : le switch entre le
routeur et les serveurs, un câble par liaison réelle, chaque câble avec le débit que le switch mesure, et les conversations
qui suivent le chemin physique (Homelab → Switch → Routeur → NAS).

```
                    Internet
                       │
   Wi-Fi box ┄┄┄┄  Routeur ──────────── NAS Unraid
   (pièces)            │ port 2
                Switch D-Link  ●●●○○○●●○○○○●○●●   (un voyant par port, allumé s'il est actif)
   ┌────────┬────────┬───┴────┬──────────────┬──────────┐
  p16      p7       p3       p15            p13         p8
Homelab  clawhost   HA    Répéteur   pièce de tempo-pi  Salle ciné
                            ┊ Wi-Fi : pièces…
```

Le croquis approuvé d'abord tirait un câble par port actif vers sa propre étiquette (p8 « Salle ciné », p13 « tempo-pi »,
p1 « inconnu ») ; le 2026-12-21, l'utilisateur a choisi que **les câbles du switch arrivent dans les pièces** (ci-dessus).

## 2. Décisions de l'utilisateur

- 2026-12-21 : le switch dessiné entre le routeur et les serveurs, tous les ports, « câblage et conversations » ; lots A puis B.
- 2026-12-21 : croquis ci-dessus approuvé ; **le vrai Home Assistant est le boîtier branché sur le port 3** ; **la VM Home
  Assistant du NAS n'est plus utilisée** (elle devient un appareil ordinaire tant qu'elle se montre sur le réseau).
- Le petit switch de la salle de cinéma n'est pas dessiné (proposé par l'assistant, non contesté).
- 2026-12-21 : **les câbles du switch arrivent dans les pièces** (option A), pas sur un emplacement par port (option B :
  une pièce mêlant câble et Wi-Fi aurait été coupée en deux, et jusqu'à 11 emplacements de plus). Chaque port actif reste
  visible sur l'objet Switch et dans son focus.
- 2026-12-21 : **adresse du boîtier Home Assistant : `192.168.2.243`**. Sur le homelab, `INFRADASH_HA_URL` vaut déjà
  `http://192.168.2.243:8123` : la veille sonde déjà le boîtier ; seule la règle « VM arrêtée » parle encore de la VM.
- Relevé de l'inventaire : deux fiches « Homeassistant » portent `192.168.2.243` (deux MAC) ; la reconnaissance se fait donc
  par l'adresse, jamais par le nom ni par une seule MAC.
- À faire par l'utilisateur (hors code) : donner la pièce « Salle ciné » à l'ampli, à la Shield et à la caméra du port 8, pour
  que ce port devienne un seul câble mesuré.

## 3. Buts, non-buts, anti-buts

Buts :
- Graphe physique : Internet, Routeur, Switch, Répéteur, serveurs, Home Assistant (le boîtier), pièces.
- Chaque câble porte une mesure quand un port la donne ; sinon « non mesuré » ou « à confirmer », jamais 0.
- Les conversations suivent le chemin physique ; le reste du trafic mesuré d'un câble apparaît en gris « non attribué ».
- Une pièce desservie par plusieurs chemins (port du switch, Wi-Fi de la box, Wi-Fi du répéteur) reçoit un câble par chemin.
- « Home Assistant » désigne partout le boîtier (cartes, veille, architecte) ; la VM n'est plus nommée Home Assistant nulle
  part.

Non-buts :
- La frise des 24 h (lot 4 de Flux live, pas encore construite) : le lot B **enregistre** seulement les débits des câbles
  mesurés dans VictoriaMetrics, avec la carte, pour qu'elle les retrouve le jour venu.
- Le dessin du petit switch du cinéma ; plusieurs répéteurs dessinés séparément (tous les nœuds AiMesh autres que la box
  sont « le Répéteur ») ; la carte d'accueil (`model.build_topology`, lue aussi par `agenda`, qui n'y lit que l'arête
  `lan → nas`) reste inchangée, **sauf l'entrée Home Assistant** (§ 7).
- Le trafic sortant du boîtier Home Assistant : il ne traverse plus le NAS, donc le suivi de connexions du NAS ne le voit
  plus ; Home Assistant **sort de la liste « Flux sortants »** (perte acceptée, signalée à l'utilisateur). Le lire sur le
  routeur demanderait une commande nouvelle : hors lot.
- Aucun nouvel accès réseau, aucune nouvelle commande, aucune route HTTP nouvelle : on n'utilise que ce que publient déjà le
  switch (lot A), le routeur (lot Wi-Fi) et l'inventaire.

Anti-buts (échecs même si « ça marche ») :
- Un câble qui affiche « 0 » faute de mesure.
- Un appareil dessiné sur un câble qui n'est pas le sien (un client Wi-Fi de la box tiré depuis le switch).
- Des câbles qui apparaissent et disparaissent au gré de la présence des appareils (« la place dit qui c'est »).
- Un tracé qui traverse un objet ou une dalle.
- Un lien existant cassé : `#flows/homelab`, `#flows/nas`, `#flows/clawhost`, `#flows/ha`, `#flows/lanN`, `#flows`.
- Une veille qui sonde encore la VM abandonnée, ou une alerte « VM arrêtée » si l'utilisateur l'éteint.

## 4. Approches

1. **Squelette fixe dans le code + câbles des pièces tirés des données (retenue).** Les liaisons d'infrastructure
   (Internet–Routeur, Routeur–NAS, Routeur–Switch, Switch–Homelab, Switch–clawhost, Switch–Home Assistant, Switch–Répéteur) sont
   écrites dans le code, comme les pistes d'aujourd'hui ; les **numéros de port** et les mesures viennent du switch ; les câbles
   des pièces viennent du rattachement relevé de leurs appareils. Avantage : plan stable, dessin à la main possible, rien de
   faux quand le switch se tait (câbles « à confirmer »). Coût : un recâblage d'un serveur demande une retouche du code
   (comme aujourd'hui).
2. Graphe entièrement déduit des tables du switch et du routeur : plus juste en théorie, mais le plan saute à chaque
   redémarrage et devient vide quand le switch ne répond pas (cas du cloud).
3. Garder la carte logique d'aujourd'hui quand le switch n'est pas relevé, la carte physique sinon : deux plans à maintenir et
   un saut de disposition ~15 s après chaque démarrage.

## 5. Le graphe

### 5.1 Nœuds
`internet` « Internet », `box` « Routeur », `switch` « Switch » (nouveau), `repeater` « Répéteur » (nouveau), `homelab`,
`nas`, `clawhost`, `ha` « Home Assistant » (**le boîtier**, objet maison), `vps`, `mobile`, puis les îlots `lan1`…`lan6`
(inchangés : pièces, sinon familles, 6 au plus, ids = emplacements).

### 5.2 Squelette (fixe)
`internet-box`, `box-nas`, `box-switch`, `switch-homelab`, `switch-clawhost`, `switch-ha`, `switch-repeater`. Les arcs
Tailscale `homelab-vps` et `homelab-mobile` restent des arcs logiques (non routés ; leur débit compte dans le « non attribué »
des câbles qu'il traverse). Les pistes logiques d'aujourd'hui (`box-homelab`, `box-clawhost`, `homelab-nas`,
`homelab-clawhost`, `nas-clawhost`, `nas-ha`, `homelab-lanN`, `nas-lanN`) disparaissent.

### 5.3 Rattachement d'un appareil (`attach`)
Dans l'ordre, pour chaque appareil de l'inventaire (id = MAC) :
1. lien du switch (`switch.snapshot().links`) de rôle `direct` ou `partagé` → `switch` (avec son numéro de port) ;
2. lien du switch de rôle `répéteur` → `repeater` ;
3. client du routeur (`wifi.snapshot().clients`) : Wi-Fi de la box → `box` ; Wi-Fi **ou câble** d'un autre nœud →
   `repeater` ; **câble de la box : ignoré** (la box range parmi ses clients « filaires » tout ce qui est derrière ses ports,
   switch compris ; s'y fier tirerait un appareil du switch depuis la box) ;
4. lien du switch de rôle `routeur` → `box` (derrière le routeur : Wi-Fi de la box, NAS, machines du NAS) ;
5. champ `ap` de l'inventaire, avec la même règle que 3 (« Box » en Wi-Fi → `box`, « Répéteur… » → `repeater`, câble de la
   box ignoré) ;
6. sinon inconnu.

**Relevé du switch utilisable** (sources 1, 2 et 4) : relevé frais (≤ 45 s) **et** rôles réglés, c'est-à-dire au moins un port
de rôle `routeur`. Sinon le switch est ignoré pour ce tour. Cela évite le premier relevé après un démarrage (11 s, avant la
première publication de l'inventaire à 12 s), où le port 2 n'est pas encore reconnu comme le routeur et où tout ce qui est
derrière lui paraîtrait « partagé » sur le port 2. *(Call de l'assistant.)*

**Mémoire** : le dernier rattachement connu de chaque appareil est gardé en mémoire tant qu'InfraDash tourne (jamais publié,
jamais écrit sur disque, jamais vidé), et remplacé seulement par un rattachement connu plus récent, issu des seules sources
ci-dessus. Les câbles d'une pièce sont l'ensemble des rattachements mémorisés de **tous** ses appareils, présents ou non :
ils ne clignotent pas.

### 5.4 Câbles des pièces

Décision de l'utilisateur (2026-12-21) : les câbles arrivent dans les pièces ; le numéro de port est porté par le câble.
Un port dont aucun appareil n'est dans l'inventaire (port 1 aujourd'hui) n'a pas de câble : il reste visible par son voyant
et dans le focus du Switch, et son trafic compte dans le « non attribué » de `box-switch`.

- `switch-lanN`, `box-lanN`, `repeater-lanN` : un câble par chemin réellement utilisé par au moins un appareil de la pièce.
- Pièce dont aucun appareil n'a de rattachement connu : un seul câble `box-lanN` marqué **« chemin à confirmer »** (tireté,
  non mesuré), pour que ses conversations restent visibles sans affirmer un chemin.
- L'îlot reste toujours en position `b` de l'id de piste (`switch-lan3`), comme l'exige l'enregistrement.

### 5.5 Chemin d'une conversation
Le squelette plus les câbles des pièces forment un arbre : le chemin entre deux bouts est unique. Les conversations vers une
pièce sont regroupées par (machine, pièce, rattachement) et suivent le câble de ce rattachement. Exemples :
Homelab → NAS : `homelab, switch, box, nas` ; Homelab → Internet : `homelab, switch, box, internet` ; NAS → Internet :
`nas, box, internet` ; Homelab ⇄ clawhost : `homelab, switch, clawhost` ; Homelab → Home Assistant : `homelab, switch, ha` ;
NAS → un appareil du Wi-Fi du répéteur : `nas, box, switch, repeater, lanN` ; DNS AdGuard depuis le Homelab :
`homelab, switch, box`. Les conversations vers Home Assistant ne sont plus ignorées.

## 6. Mesures des câbles

| Câble | Source de la mesure |
|---|---|
| `internet-box` | fibre, comme aujourd'hui (estimée) |
| `box-nas` | carte réseau du NAS (`ports.nas`), comme aujourd'hui |
| `switch-homelab` | carte réseau du Homelab (`ports.homelab`), comme aujourd'hui |
| `switch-clawhost` | port du switch de clawhost s'il est frais (mesure réelle) ; sinon l'estimation d'aujourd'hui |
| `box-switch` | port du switch de rôle `routeur` |
| `switch-ha` | port du switch où se trouve Home Assistant |
| `switch-repeater` | port du switch de rôle `répéteur` |
| `switch-lanN` | le port qui dessert la pièce, **seulement** si un seul port la dessert et que tous les appareils vus sur ce port sont dans cette pièce ; sinon « non mesuré » |
| `box-lanN`, `repeater-lanN` | « non mesuré » (Wi-Fi ou câble du routeur : aucun compteur) |

- Unités : le switch donne des Mb/s, la carte travaille en octets/s (× 125 000).
- Sens : un port du switch voit l'inverse de l'appareil (« reçu » par le switch = « émis » par l'appareil) ; le sens est
  ramené à l'orientation de la piste (`box-switch` : box → switch = « reçu » du port 2).
- Fraîcheur : la carte compare elle-même l'heure du relevé du switch à la sienne : plus de 45 s → `None` (« à confirmer »).
- Capacité : la vitesse du port (100 ou 1 000 Mb/s ; inconnue → 1 000) ; charge et seuils (60 % / 85 %) comme aujourd'hui.
- **Non attribué** : sur chaque câble mesuré, et dans chaque sens, `max(0, mesure − Σ conversations attribuées sur ce câble)`,
  brin gris `na` (« Non attribué », couleur existante), sans paquets ; estimé dès qu'une conversation soustraite l'est. Sur les
  câbles des serveurs, c'est le `unattributed` d'aujourd'hui (une seule valeur, pas deux gris différents). Câble non mesuré :
  pas de brin gris.
- Enregistrement : les câbles mesurés par le switch sont écrits dans VictoriaMetrics avec la carte (nouvelle série,
  octets/s par câble et par sens ; câbles des pièces regroupés sous `switch-lan` comme les brins d'aujourd'hui) ; jamais une
  valeur `None`, jamais sur une instance de test.

## 7. Home Assistant = le boîtier

- `config.KNOWN_IPS["192.168.2.243"] = ("ha", "Home Assistant")` ; l'entrée de la VM (`192.168.2.240`) est retirée (la VM
  devient un appareil ordinaire de l'inventaire). Adresse supposée réservée dans le routeur *(call de l'assistant : déjà
  utilisée dans `INFRADASH_HA_URL`)*.
- Veille (`watch.py`) : `HA_URL` par défaut devient `http://192.168.2.243:8123` (sonde `/manifest.json`) ; la règle « VM arrêtée »
  et sa lecture de `virsh` disparaissent ; les conseils parlent du boîtier, plus de la console de la VM. `HA_VM_RX` est retiré.
- `INFRADASH_HA_URL`, s'il est réglé (`~/.config/infradash/env`), l'emporte sur la valeur par défaut : la validation sur le
  homelab vérifie qu'il ne pointe pas sur la VM.
- `egress.py` : `HA_IP`, le genre `vm` (« Home Assistant (VM) ») et sa règle `iptables -I FORWARD` sur le NAS sont retirés ;
  la VM, si elle parle encore, apparaît comme un appareil ordinaire du LAN. `architect.py`, `model.py` (note « ancienne IP »),
  textes : l'adresse du boîtier remplace celle de la VM.
- Carte d'accueil (`model.build_topology`) : l'arête `nas → ha` (interface `vnet` de la VM) disparaît ; le nœud `ha` garde son
  id et prend le sous-titre « boîtier » au lieu de « VM sur le NAS ». *(Call de l'assistant.)*
- Flux live : `node_of` renvoie `ha` pour l'adresse du boîtier ; la piste `nas-ha` disparaît ; la VM, si elle se montre, est
  un appareil d'îlot rattaché à la box.
- `infradash/nas.py` n'est **pas** touché : sa lecture de `virsh list` alimente toujours le panneau NAS et le chat (et le
  homelab porte une modification locale de ce fichier, qu'un changement ici ferait entrer en conflit au `git pull`).

## 8. Dessin (navigateur)

- Nouveau plan de la vue d'ensemble : Internet en haut, Routeur dessous avec le NAS à côté, Switch sous le Routeur, Homelab,
  clawhost et Home Assistant en éventail sous le Switch, Répéteur près des pièces, rangée des 6 emplacements de pièces en
  bas ; VPS et Mobiles gardent leurs arcs.
- Deux objets nouveaux : le **Switch** (boîtier plat à rangée de 16 voyants, allumé = port actif, lu dans l'état du switch
  déjà publié par le lot A ; tous éteints-gris si le switch n'est pas relevé) et le **Répéteur** (petite borne Wi-Fi).
- Tracés au sol écrits à la main (squelette + jusqu'à 3 câbles × 6 emplacements), avec les règles d'aujourd'hui : aucun tracé
  ne traverse un objet ni une dalle, deux tracés se croisent plutôt que de se longer, éventail ≥ 12° au départ d'un objet.
  **Nouveau contrôle automatique** dans `tools/visu-flux.js` : aucun segment de tracé ne coupe l'emprise d'un objet ou d'une
  dalle (vue d'ensemble, 1500 et 1280 px), pour toutes les combinaisons de câbles possibles du jeu d'exemple.
- Survol : un nœud survolé garde vifs les câbles des conversations qui le touchent (chemin), pas seulement ceux qui le
  touchent par un bout.
- Étiquettes de câble : « port 16 · reçu X · émis Y », « non attribué Z » ; « à confirmer », « non mesuré » ou « chemin à
  confirmer » selon le cas, jamais « 0 ».
- Focus : `#flows/switch` et `#flows/repeater` (nouveaux) montrent les conversations qui les traversent (« en transit ») ;
  `#flows/switch` liste en plus **chaque port actif** (numéro, étiquette du lot A, reçu, émis), port « inconnu » compris ;
  le focus d'une pièce montre ses câbles (port N du switch, Wi-Fi box, Wi-Fi répéteur) comme points d'arrivée, chacun avec sa
  mesure, et les machines qui lui parlent ; le fil « direct vers Internet · non mesuré » disparaît quand le câble de la pièce
  est mesuré (son non attribué en tient lieu).
- Panneau et bandeau : le Switch et le Répéteur ont leur bouton « Ouvrir » ; « Débit total » garde sa définition (ports des
  serveurs) ; « traversant le switch » reste sur la carte Switch de Réseau local.

## 9. États dégradés

- Switch non configuré, jamais relevé ou relevé périmé : le squelette est dessiné, ses câbles mesurés par le switch sont
  « à confirmer » ; les rattachements mémorisés restent ; sans aucun rattachement connu, les pièces ont leur câble « chemin à
  confirmer ». Rien n'affiche 0.
- Routeur non configuré : aucune mention de point d'accès (comme le lot Wi-Fi). Le lot A ne donne le rôle `répéteur` au port 15
  qu'avec la liste des nœuds du routeur : sans elle, le port 15 est un port d'« appareils » ; ses appareils sont dessinés sur le
  switch (port 15), ce qui est vrai de ce qu'on sait, et `switch-repeater` est « à confirmer ». Aucun numéro de port écrit
  dans le code. *(Call de l'assistant.)*
- Serveur injoignable : comme aujourd'hui (ses câbles éteints, relevés en mémoire).
- Cloud : seul le jeu `?demo=` montre le switch ; il est regénéré par le code avec des entrées de switch et de routeur
  écrites à la main (ids `ex-…`, aucune MAC ni IP), cohérentes avec `static/demo/switch-calme.json`.

## 10. Tests

- `tools/test-flowmap.py` : rattachement (ordre des sources, mémoire, rôle `routeur` / `répéteur`, Wi-Fi d'un nœud), câbles
  des pièces (un par chemin, « chemin à confirmer »), chemins (exemples du § 5.5), mesures (unités, sens, fraîcheur, port
  unique de pièce, clawhost mesuré, capacité), non attribué (jamais négatif, estimé, absent si non mesuré), Home Assistant
  (adresse du boîtier → `ha`, VM → appareil), séries VictoriaMetrics, jeux d'exemple regénérés ; comptes de pistes refaits.
- `tools/test-watch.py` : la veille HA sans VM (sonde du boîtier seule).
- `tools/visu-flux.js` : comptes, contrôle géométrique des tracés, focus Switch / Répéteur / pièce, liens existants, textes
  (« à confirmer », jamais « 0 »), étiquettes sans recouvrement (1500 et 1280 px), largeurs 420→1920 px.

## 11. Laissé au constructeur

Positions exactes de la grille et polylignes des tracés (sous les règles du § 8 et le contrôle géométrique) ; dessin des deux
objets ; découpage du code entre `flowmap.py` et un éventuel module voisin si `flowmap.py` grossit trop.

## 12. Calls de l'assistant (à vérifier par l'utilisateur)

- Squelette fixe dans le code (§ 4) ; un seul nœud Répéteur ; Tailscale en arcs logiques.
- « Non attribué » réutilisé pour le gris des câbles (le mot « Autre » désigne déjà le TCP divers dans la légende).
- Pièce sans rattachement connu : câble `box-lanN` « chemin à confirmer ».
- clawhost mesuré par le switch quand il est frais (aujourd'hui seulement estimé).
- Veille HA basculée sur le boîtier et règle « VM arrêtée » retirée (conséquence de « la VM n'est plus utilisée »).
- Rattachement : clients « filaires » de la box ignorés ; relevé du switch utilisé seulement frais et avec un port `routeur`
  reconnu (§ 5.3) ; routeur non configuré → appareils du port 15 dessinés sur le switch (§ 9).
- Carte d'accueil : seule l'entrée Home Assistant change (sous-titre « boîtier », arête `vnet` retirée) ; `nas.py` intact.
- Home Assistant sort de « Flux sortants » (son trafic ne traverse plus le NAS).
- `192.168.2.243` supposée réservée dans le routeur.
