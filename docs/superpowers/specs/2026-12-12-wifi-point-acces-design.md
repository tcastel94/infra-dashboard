# Point d'accès Wi-Fi de chaque appareil (box ou répéteur AiMesh) — design

Date : 2026-12-12. Validé par l'utilisateur (« c'est un nœud AiMesh ASUS, go »), qui donne aussi son accord explicite
pour un nouvel accès SSH **en lecture seule** au routeur ASUS.

## Intention

Pour chaque appareil en Wi-Fi, montrer s'il est accroché à la **box** (routeur ASUS, 192.168.2.1) ou au **répéteur**
(nœud AiMesh ASUS). But (lecture du contrôleur, non démentie) : repérer les appareils qui passent par le répéteur,
souvent plus lents ou plus instables, et comprendre une latence.

## Ce qui existe

- « Filaire / Wi-Fi » est **déduit** d'indices (`lan.classify_link` : NetScan, adresse MAC aléatoire, latence, gigue).
  Aucune source ne connaît le point d'accès.
- InfraDash ne parle jamais au routeur. NetScan (clawhost) le lit en SSH (port 2211), mais seulement pour les baux DHCP et
  le débit WAN ; il n'expose pas le point d'accès.
- Le routeur AiMesh tient `/tmp/clientlist.json` : un objet par **nœud** (clé = adresse MAC du nœud), et dans chaque nœud
  un objet par **bande** (`2G`, `5G`, parfois `5G1`, `5G2`, `6G`) puis par **client** (clé = MAC, valeur `{"ip", "rssi"}`),
  plus `wired_mac` pour les clients filaires du nœud. Format non documenté par ASUS (sources communautaires) : le lecteur
  doit tolérer toute variante.

## Approches

1. **Lire `clientlist.json` sur le routeur en SSH (retenue).** Une commande fixe, en lecture seule, une fois par minute,
   comme pour le NAS. Une seule source, qui donne en plus la bande et le signal. Coût : une clé SSH dédiée à poser sur le
   routeur par l'utilisateur.
2. *Passer par NetScan* : NetScan n'expose pas le point d'accès ; il faudrait modifier NetScan, hors de ce dépôt. Écartée.
3. *API web du routeur* (`appGet.cgi`, `get_clientlist()`) : demande le mot de passe administrateur stocké et une session
   HTTP ; plus fragile selon le firmware. Écartée.

## Design

### Collecte (`infradash/wifi.py`, nouveau)

- Fichier de réglage créé par l'utilisateur : `~/.config/infradash/router.json` `{"user": "<compte admin du routeur>"}`
  (port facultatif, 2211 par défaut). Sans ce fichier : collecteur inactif, état « non configuré ». Clé dédiée
  `~/.ssh/infradash_router` ; rien de tout cela ne va au dépôt.
- Hôte fixe `192.168.2.1`, jamais un paramètre. Client `ssh.SSH` existant (connexion persistante, BatchMode).
- **Une seule commande fixe**, définie dans le code :
  `cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr`
  (la même chaîne sert de `command="…"` imposée côté routeur, voir Mise en service).
- Boucle : `loop("wifi", 60, wifi.run)` ; état publié dans `STATE` (`slow.wifi`) : date du relevé, état, erreur, et pour
  chaque nœud son nom et ses comptes de clients (sans adresse MAC) ; la fiche de chaque client (nœud, bande, signal)
  reste dans le module, lue par `lan.py`.
- **Lecteur pur** `parse(texte) -> dict` (testable sans machine) :
  - JSON invalide, clés inattendues, valeurs absurdes → ignorées, jamais d'exception ;
  - bandes : `2G` → « 2,4 GHz », `5G*` → « 5 GHz », `6G*` → « 6 GHz », avec un suffixe `_N` accepté (`2G_1`, `5G1_1`, relevés sur
    la box le 2026-12-12) ; toute autre clé dont la valeur est une liste de
    clients → bande absente (le client reste rattaché à son nœud). Aucun texte du routeur n'est affiché tel quel ;
  - `rssi` : entier entre −100 et 0, sinon absent ;
  - MAC normalisées en minuscules ; `wired_mac` → client filaire de ce nœud ;
  - nœud dont la MAC égale `lan_hwaddr` (sans casse) → **« Box »** ; les autres → **« Répéteur »** (s'il y en a plusieurs :
    « Répéteur 1 », « Répéteur 2 », dans l'ordre des MAC). Si aucun nœud ne correspond à `lan_hwaddr` : on ne devine
    pas, les nœuds s'appellent « Point d'accès 1 », « Point d'accès 2 ».

### Rattachement aux appareils

- `lan.py` : chaque appareil de l'inventaire gagne `ap` = `{"node": "Box"|"Répéteur"|…, "band", "rssi", "t"}` (`t` = date du relevé) quand
  le dernier relevé du routeur a moins de 3 minutes et que sa MAC y figure.
- **Choix du contrôleur** : la liaison relevée par le routeur devient une source de `classify_link`, juste après le
  réglage manuel (« routeur », confiance forte) : client d'une bande → Wi-Fi ; client de `wired_mac` → filaire.
- `lan.roster()` et la carte des flux (`flowmap`) transmettent `ap` (nœud seulement) aux îlots ; rien de nouveau dans
  VictoriaMetrics.

### Affichage

- **Réseau local, fiche d'un appareil** : « Point d'accès : Répéteur · 5 GHz · signal −62 dBm (relevé il y a 40 s) ».
  **Liste** : badge « Box » ou « Répéteur » sur les appareils en Wi-Fi ; filtre « via le répéteur ».
- **Flux live, focus d'une pièce** :
  - seconde ligne d'un objet : « Wi-Fi répéteur · 4,6 Mo/s » (ou « Wi-Fi box · … ») ; un groupe (« Prises ×3 ») garde
    sa seconde ligne d'aujourd'hui, qui ne montre pas la liaison ;
  - tuile « Filaire / Wi-Fi » : « 2 / 9 » avec, dessous, le compte par point d'accès « Box 5 · Répéteur 4 »
    (suivi de « · 2 à confirmer » s'il y a lieu) ;
  - liste « Appareils » de la fiche : « Wi-Fi répéteur · 12 ms ».
- Le signal n'apparaît que dans la fiche « Réseau local » (pas sur la scène).

### Règles de prudence

- Routeur non configuré : affichage d'aujourd'hui (« Wi-Fi »), sans mention de point d'accès, pour ne pas couvrir l'écran
  de « à confirmer » chez qui n'a pas posé la clé.
- Routeur configuré mais injoignable, relevé de plus de 3 minutes, ou appareil en Wi-Fi absent du relevé : « point
  d'accès à confirmer » (fiche et liste « Réseau local », liste de la pièce, tuile) ; sur la scène, « Wi-Fi » seul (la
  seconde ligne y est courte). Jamais de supposition.
- Un appareil filaire n'affiche rien de plus.
- Lecture seule : une seule chaîne fixe ; aucune entrée du navigateur ne va au routeur ; aucune route nouvelle.
- Session cloud : routeur injoignable → « non configuré » ou « à confirmer » ; ne pas « corriger » le collecteur.

## Mise en service (documentée dans `README.md`, section datée)

- Créer la clé dédiée sur le homelab, la coller dans l'interface du routeur (Administration → Système → SSH, accès LAN
  seulement, port 2211, « Clés autorisées ») **avec la commande imposée**
  `command="cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr",no-port-forwarding,no-pty`, puis créer
  `~/.config/infradash/router.json`.
- Vérifier : une commande SSH qui doit afficher le JSON, et un `curl` de l'état d'InfraDash qui doit lister des appareils
  avec `ap`.
- Retour arrière : retirer la clé dans l'interface du routeur et supprimer `router.json` ; l'affichage revient à
  « Wi-Fi ».

## Tests

- `tools/test-wifi.py` (nouveau, lancé par `python3 -I`) : lecteur sur des exemples écrits à la main (adresses MAC
  fictives `02:00:00:…`) : format nominal box + répéteur, bandes variées, `wired_mac`, JSON abîmé, `lan_hwaddr` absent
  ou ne correspondant à rien, `rssi` absurde, relevé trop vieux. Ajouté à la ligne de vérification de `CLAUDE.md`.
- `tools/test-flowmap.py` : `ap` transmis aux îlots ; jeux d'exemple avec quelques appareils sur le répéteur.
- `tools/visu-flux.js` : seconde ligne « Wi-Fi répéteur », tuile « Box N · Répéteur N », « à confirmer » sans relevé.

## Hors périmètre

Historique du signal, alertes « appareil sur le répéteur », appareils filaires branchés sur le répéteur affichés
comme tels sur la scène, changement de point d'accès forcé.
