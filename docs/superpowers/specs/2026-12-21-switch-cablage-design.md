# Switch : câblage réel et conversations dans Flux live

Date : 2026-12-21. Contexte : homelab perso (InfraDash). Statut : design à valider par l'utilisateur ; aucun code produit écrit.
Deux lots : le **lot A** (relevé du switch et affichage dans « Réseau local ») est conçu en détail ici ; le **lot B** (nouveau
dessin de Flux live) n'est fixé ici que dans ses principes, sa conception détaillée se fera sur les données réelles du lot A.

## 1. Intention

L'utilisateur ne voyait pas son switch D-Link (DGS-1100-16, `192.168.2.2`) dans Flux live : il n'y figurait que comme un
petit appareil de l'îlot « Sous-sol ». Il veut le voir **à sa place, entre le routeur et les serveurs**. En cours de
discussion, il a décidé :

- de dessiner **tous les ports** du switch, pas seulement ceux des serveurs ;
- que les câbles montrent **le câblage réel et les conversations qui circulent dessus** (plutôt que le câblage seul ou deux
  vues séparées) ;
- d'utiliser **SNMP**, que le switch propose : il dit qui est branché sur quel port (sa table d'adresses MAC) et compte les
  octets de chaque port.

Pourquoi : voir le vrai chemin des données, repérer d'un coup d'œil un port chargé, une panne du switch ou un câble qui
fait des erreurs. Gain notable : un port du switch mesure **tout** le trafic de son câble, y compris ce qu'un appareil
envoie directement vers Internet, trafic qu'InfraDash ne pouvait pas mesurer jusqu'ici (non-but du design Flux live du
2026-12-11, § 2).

Analogie : on passe du synoptique « qui parle à qui » au plan de câblage de la baie, sur lequel on fait circuler les
conversations.

## 2. Ce que la reconnaissance a établi (2026-12-21, sondes en lecture seule lancées par l'utilisateur sur le homelab)

- **SNMP v2c** répond, en lecture seule. La communauté utilisée pour l'instant est celle, en lecture seule, déjà créée
  pour NetScan : l'ajout d'une communauté dédiée à InfraDash dans l'interface du switch n'a pas abouti (« Apply » sans
  effet). Une communauté « private » en lecture-écriture existe ; sa suppression est conseillée (§ 6.9).
- **IF-MIB, table de base seulement** (`ifTable`) : nom (`ifDescr`, long : « D-Link Corporation … Port N »), état
  (`ifOperStatus`), vitesse (`ifSpeed`), octets reçus et émis **en 32 bits** (`ifInOctets`, `ifOutOctets`), erreurs en
  réception (`ifInErrors`). **Pas d'`ifXTable`** : ni compteurs 64 bits, ni `ifName`, ni `ifAlias`, ni `ifHighSpeed`.
- **BRIDGE-MIB** : `dot1dBasePortIfIndex` (port du pont → interface) et la table MAC `dot1dTpFdbPort` (et sa jumelle
  Q-BRIDGE) sont lisibles, **mais rendues dans le désordre** : `snmpwalk` s'arrête sur « OID not increasing » après
  4 entrées ; en tolérant le désordre (`-Cc`), on lit les 38 entrées. Aucune boucle observée. `ifTable` et
  `dot1dBasePortIfIndex` sont, eux, rendus **dans l'ordre** (16 entrées sans `-Cc`) : seules les deux tables MAC sont
  dans le désordre. `ifTable` ne liste **que les 16 ports** (ni processeur, ni VLAN, ni agrégat).
- **Sonde n° 6 (motif exact du désordre, rangs seulement, sans adresse)** : la table MAC rend 43 lignes, **43 distinctes**
  (aucune répétition, donc aucune boucle), avec 19 retours en arrière, en 0,3 s, sans délai dépassé. `dot1qTpFdbPort` rend
  exactement le même motif, et GetBulk aussi, en 0,27 s. Le motif ressemble à l'ordre interne d'une table de hachage :
  il change quand des adresses arrivent ou expirent. Celui relevé le 2026-12-21 devient un cas de test (§ 6.10) :
  `11 24 14 29 19 34 20 12 6 39 21 30 25 42 31 9 13 32 40 1 10 15 17 28 2 16 36 4 5 37 38 22 27 23 3 26 8 7 33 41 43 35 18`.
- **Pas de LLDP.** Chaque table répond en 0,1 s environ.
- **Câblage relevé** (aucune adresse ici) : port 2 → routeur (sa propre MAC y est apprise ; tout ce qui est côté routeur
  est vu derrière) ; port 15 → répéteur AiMesh (sa MAC de nœud y est apprise, avec ses clients Wi-Fi et des appareils
  câblés du salon) ; port 16 → Homelab ; port 7 → clawhost ; port 3 → un boîtier Home Assistant (318 erreurs en
  réception) ; port 8 → trois appareils de la salle de cinéma (un petit switch en aval, sans doute) ; port 13 → un
  Raspberry ; port 1 → une seule adresse, d'un fabricant ASUS, inconnue de l'inventaire. **Le NAS n'est pas sur le
  switch** : il est vu derrière le port du routeur.
- Un câble mural passe par un panneau de brassage passif (Cat.6, 1U) avant le switch : invisible en SNMP.
- NetScan connaît déjà le port de 4 appareils (champ `switch_port`), cohérent avec la table MAC.

## 3. Buts, non-buts, anti-buts

**Buts — lot A**
- Un relevé SNMP du switch toutes les **15 s** : état, vitesse, débits reçu et émis, erreurs de chaque port ; la table MAC
  toutes les **60 s**.
- Le **rôle de chaque port** est déduit : routeur, répéteur, machine connue, appareils, inconnu, silencieux (§ 6.4).
- « Réseau local » montre le switch (ses 16 ports, comme en façade) et, sur la fiche de chaque appareil, « port N du
  switch » ou « derrière le port du routeur / du répéteur ».
- Un switch injoignable, ou un port dont les erreurs augmentent, se voit (badge, journal), sans faux chiffre.

**Buts — lot B** (principes, § 7)
- Le dessin de Flux live suit le câblage réel ; les conversations circulent sur les câbles qu'elles empruntent vraiment ;
  ce que le port mesure en plus des conversations connues apparaît comme « autre trafic ».

**Non-buts**
- Toute écriture sur le switch : aucune requête SNMP `SET` n'existe dans le code (§ 6.1).
- SNMP v3, réception des traps, configuration du switch (VLAN, ports, PoE), lecture de l'interface web du switch.
- Compteurs du routeur : le routeur n'est pas interrogé en SNMP ; le côté routeur reste mesuré comme aujourd'hui.
- Le panneau de brassage (passif) n'est ni mesuré ni dessiné.
- Lot A : aucune écriture dans VictoriaMetrics, aucune notification Telegram ou Unraid, aucune nouvelle règle de veille.

**Anti-buts (ce serait un échec même si ça marche)**
- Un « 0 Mb/s » affiché alors que le switch n'a pas répondu : c'est « à confirmer ».
- Un compteur 32 bits qui fait le tour, ou un switch qui redémarre, lu comme un pic énorme.
- Une lecture de la table MAC qui tourne sans fin à cause du désordre du firmware.
- La communauté SNMP visible dans l'interface, les journaux, l'état publié ou un message d'erreur.
- Un appareil vu derrière le port du routeur affiché comme « branché sur le port 2 ».
- Un lien existant de l'app qui casse (`#flows`, `#flows/<machine>`, `#flows/lanN`), ou la carte d'accueil qui change.

## 4. Contraintes

- **Python 3 standard uniquement** (pas de pip) ; aucun outil externe en production (`snmpwalk` n'a servi qu'aux sondes).
- Règles de `CLAUDE.md` : lecture seule, chaînes fixes, hôte fixe, aucune entrée du navigateur vers le réseau, aucune
  nouvelle route d'écriture ; « jamais de faux corrigé » ; secrets hors dépôt ; `data/` jamais versionné.
- **Nouvel accès** du homelab vers le switch (UDP 161, SNMP v2c, lecture seule) : à valider explicitement par
  l'utilisateur en même temps que ce document.
- Session cloud : le switch est injoignable ; le collecteur dit « non configuré » (sans fichier) ou « injoignable ».
- Code, commentaires, interface et doc en français ; section datée dans `README.md`.

## 5. Approches

**Comment lire le switch**
- **A. Client SNMP v2c écrit en Python standard (retenu, choix du concepteur).** Un socket UDP et un codage BER limité à ce
  qu'il faut. Aucune installation, cohérent avec « sans dépendance », entièrement testable hors réseau sur des octets
  écrits à la main ; le protocole est figé depuis 2002, le code n'aura pas à évoluer. Coût : environ 250 lignes.
- B. `snmpwalk` (paquet `snmp`) en sous-processus : moins de code et `-Cc` tout prêt ; mais un paquet système à installer,
  une sortie texte à analyser, et la communauté visible dans la liste des processus.
- C. Reprendre le `switch_port` de NetScan : aucun nouvel accès, mais 4 ports connus et aucun compteur.

**Ce que montre le dessin (décidé par l'utilisateur)** : le câblage avec les conversations dessus ; écartés : le câblage
seul (perd « qui parle à qui » sur la vue d'ensemble) et deux vues séparées (information coupée en deux, deux plans à
dessiner).

**Découpage (proposé, accepté)** : lot A puis lot B ; le lot B se conçoit en détail sur les données réelles du lot A.

## 6. Lot A — conception détaillée

### 6.1 Client SNMP (`infradash/switch.py`, partie pure)

- **Codage BER** limité aux types utiles : INTEGER, OCTET STRING, NULL, OBJECT IDENTIFIER, SEQUENCE ; en réponse
  seulement : Counter32, Gauge32, TimeTicks, Counter64, IpAddress, et les exceptions `noSuchObject`, `noSuchInstance`,
  `endOfMibView`.
- **Requêtes possibles : GetRequest et GetNextRequest seulement** (choix du concepteur : GetBulk fonctionne sur ce switch,
  mais ne gagne que 0,03 s par table ; un type de requête de moins à coder et à tester). Le codeur ne sait fabriquer
  aucune autre PDU ; un test vérifie qu'aucune `SetRequest` (étiquette `0xA3`) ne peut sortir du module.
- Chaque requête porte un identifiant aléatoire ; une réponse dont l'identifiant ne correspond pas est ignorée. Délai
  2 s, une seule nouvelle tentative.
- **Parcours d'une table tolérant au désordre** : on enchaîne les GetNext ; on garde toute réponse qui reste sous la
  racine de la table, **même si elle ne suit pas l'ordre** ; on s'arrête dès que la réponse sort de la racine, vaut
  `endOfMibView`, répète un OID déjà vu (boucle), ou qu'un plafond est atteint (2 048 lignes ou 5 s par table). Un
  parcours interrompu par un plafond est signalé (« table MAC incomplète »), jamais présenté comme complet. Cette chaîne
  est exactement celle de `snmpwalk -Cc`, qui a lu les 38 entrées sans tourner en rond ; l'arrêt sur OID répété n'est
  qu'un garde-fou.
- **Adresse qui expire pendant la lecture** : la chaîne peut alors sauter une entrée sans le savoir. Choix du concepteur,
  pour éviter qu'un appareil clignote : une MAC absente d'**un seul** relevé de la table garde son port précédent ; elle
  n'est retirée qu'après deux absences de suite (2 min environ).
- Le décodeur ne lève jamais d'exception vers le collecteur : une trame abîmée vaut « réponse illisible ».

### 6.2 Collecte

- Hôte fixe, déclaré dans `config.py` comme les autres machines (entrée `KNOWN_IPS` « switch »), port UDP 161. Le
  fichier de réglage ne contient **que** la communauté.
- **Toutes les 15 s** (`loop("switch", 15, switch.run)`) : `sysUpTime`, et pour chaque interface `ifOperStatus`,
  `ifInOctets`, `ifOutOctets`, `ifInErrors`.
- **Toutes les 60 s** (sur le même fil, un relevé sur quatre) : `sysDescr`, `ifDescr`, `ifSpeed`, `dot1dBasePortIfIndex`,
  la table MAC (`dot1dTpFdbPort` ; si elle est vide, `dot1qTpFdbPort`).
- **Ports retenus** (choix du concepteur) : les interfaces atteintes par `dot1dBasePortIfIndex` ; toute autre interface
  est ignorée. Le nombre de ports dessinés suit ce relevé (16 sur ce switch), sans façade figée dans le code.
- **Numéro de port** affiché : le nombre final de `ifDescr` (« … Port 15 » → 15), à défaut le numéro d'interface.
- **Débits** : (relevé − relevé précédent) modulo 2³², × 8, ÷ durée réelle entre les deux relevés. Le débit est
  « à confirmer » (jamais 0) : au premier relevé, si le switch a redémarré (`sysUpTime` a diminué), si le résultat dépasse
  la vitesse du port de plus de 5 % (deux tours de compteur ou valeur aberrante), ou si l'écart entre relevés dépasse
  45 s (plus d'un tour possible à 1 Gb/s).
  *Note datée 2026-12-21, correction à la relecture : un tour complet à 1 Gb/s prend 34,4 s ; le débit est aussi refusé
  au-delà du temps d'un tour au plafond du port (≈ 32,7 s à 1 Gb/s).*
- **Erreurs** : le cumul depuis le démarrage du switch (tel qu'il le donne) et le nombre de **nouvelles erreurs sur la
  dernière heure** (somme des écarts, même prudence qu'au point précédent).
- Échec d'un relevé : le précédent reste en mémoire mais vieillit ; au-delà de 45 s il n'est plus présenté comme actuel
  (débits « à confirmer ») ; au-delà de 3 min, le switch est « injoignable ».

### 6.3 Réglage (hors dépôt)

- `~/.config/infradash/switch.json` (mode 600 conseillé) : `{"community": "…"}`. Ce fichier existe déjà sur le homelab
  (créé pour les sondes, avec la communauté de NetScan). Communauté acceptée (choix du concepteur) : 1 à 64 caractères
  ASCII visibles, sans espace. Elle ne va que dans des datagrammes UDP, jamais dans un shell : une règle plus stricte
  risquerait de refuser la communauté existante. Fichier présent mais illisible ou communauté refusée : collecteur
  « error », message « communauté illisible dans switch.json », sans jamais la répéter. Sans fichier : collecteur « off »,
  rien n'est affiché du switch.
- La communauté n'apparaît jamais ailleurs que dans les datagrammes envoyés au switch.

### 6.4 Rôle des ports

Pour chaque port actif, à partir des MAC apprises dessus, **le premier rôle de cette liste qui s'applique** (ordre de
priorité, choix du concepteur) :
- **routeur** : la MAC du routeur y est apprise, soit celle de l'appareil `infra == "box"` de l'inventaire, soit la MAC
  de nœud de la box donnée par le routeur (`lan_hwaddr`) ; les deux ont été vues sur le port 2 ;
- **répéteur** : la MAC de nœud d'un nœud AiMesh autre que la box y est apprise. `wifi.py` lit déjà ces MAC (champ `mac`
  de ses nœuds) mais ne les garde pas : il les conserve désormais en mémoire, non publiées, à la disposition de
  `switch.py` ; la dernière liste lue reste valable tant qu'InfraDash tourne (adresses matérielles fixes) ;
- **machine** : une machine suivie (Homelab, NAS, clawhost…) y est apprise, seule ou avec ses propres conteneurs ;
- **appareils** : un ou plusieurs appareils connus (cas d'un petit switch en aval) ;
- **inconnu** : seulement des adresses absentes de l'inventaire ;
- **silencieux** : port actif, aucune adresse apprise.

Lien de chaque appareil avec son port (choix du concepteur) :
- port **routeur** ou **répéteur** : l'appareil est « vu derrière » ce port, jamais « branché dessus » ; sa fiche dit
  « derrière le port 2 (routeur) », et la liste du port n'en donne que le nombre ;
- sinon, **direct** si sa MAC est la seule apprise sur le port ;
- sinon, **partagé** : « port 8, avec 2 autres appareils (petit switch ou point d'accès en aval ?) ».

Repli : si le Wi-Fi n'a encore jamais été lu depuis le démarrage d'InfraDash (routeur non configuré ou injoignable), le
répéteur n'est pas reconnu ; son port tombe en « appareils » et ses appareils en « partagé », ce qui reste vrai. Le
routeur, lui, est reconnu par l'inventaire seul.

### 6.5 État publié

`STATE slow.switch` : `{t, status ("ok" | "off" | "error"), error, model, fdb_complete, total_mbps, ports: [{n, up,
speed_mbps, rx_mbps, tx_mbps, errors_total, errors_hour, errors_since, role, macs}]}` ; un débit inconnu vaut `null`
(affiché « à confirmer »), jamais 0 ; `model` est `sysDescr` nettoyé (64 caractères au plus, caractères
imprimables). Les adresses MAC y figurent comme dans l'inventaire réseau déjà servi par l'API locale ; aucune adresse IP.
Une fonction `snapshot()` (même usage que `wifi.snapshot()`) sert à `lan.publish`.

### 6.6 Rattachement aux appareils (`lan.py`)

- Chaque appareil de l'inventaire reçoit `sw: {port, role}` quand sa MAC est apprise sur le switch et que le relevé est
  frais : `role` vaut « direct », « partagé », « routeur » ou « répéteur » (§ 6.4).
- Le `switch_port` de NetScan reste affiché à défaut, marqué « (NetScan) ».

### 6.7 Affichage (« Réseau local » et « Diagnostics »)

- **Carte « Switch »** en tête de « Réseau local » : les 16 ports dessinés comme en façade (impairs en haut, pairs en bas) ;
  pour chacun, un voyant (actif, éteint), le rôle ou le nom de l'appareil (« Homelab », « Routeur », « Répéteur »,
  « Salle de cinéma · 3 »), le débit reçu / émis ; un badge orange si de nouvelles erreurs sont apparues dans l'heure.
  Un clic sur un port déplie ses appareils. Au-dessus : modèle, « relevé il y a 10 s », et « traversant le switch :
  X Mb/s ».
- **« Traversant le switch »** (choix du concepteur) : somme des débits **reçus** de tous les ports. Chaque trame entre
  une seule fois dans le switch : la somme des reçus la compte une fois, alors que reçus + émis la compterait deux fois.
  Si un port actif est « à confirmer », le total l'est aussi (jamais une somme partielle).
- **Badge d'erreurs** (choix du concepteur) : dès 1 nouvelle erreur dans l'heure glissante, avec le nombre. Le cumul
  depuis le démarrage du switch (318 sur le port 3 aujourd'hui) est affiché à part et ne déclenche rien seul.
- **Fiche d'un appareil** : « Switch : port 16 · 1 000 Mb/s · reçu 1,2 Mb/s · émis 2,6 Mb/s », ou « Switch : derrière le
  port 2 (routeur) ».
- **Diagnostics, santé des collecteurs** : ligne « Switch : ports, débits et table MAC (15 s) », avec « non configuré » ou
  l'erreur, comme pour le routeur.
- Switch configuré mais injoignable : carte grisée, « injoignable depuis HH:MM », débits « à confirmer ».

### 6.8 Journal

Évènements `STATE.event` : « Switch injoignable » (après 3 min sans réponse) et « Switch de nouveau joignable » ;
« Port N : X nouvelles erreurs en réception sur la dernière heure (câble ?) », à partir de **10 nouvelles erreurs dans
l'heure** (choix du concepteur : le badge suffit en dessous), une fois par heure au plus et par port. Aucune notification
extérieure. La fenêtre d'une heure n'est pas enregistrée sur disque : après un redémarrage d'InfraDash, elle repart à
vide, le premier relevé ne produit aucun évènement, et la carte dit « erreurs depuis HH:MM » tant que l'heure n'est pas
écoulée (champ `errors_since`).

### 6.9 Mise en service (documentée dans `README.md`, section datée)

- Dans l'interface du switch : SNMP activé (Management → SNMP → SNMP Global Settings) ; une communauté **en lecture
  seule** ; **supprimer la communauté « private » en lecture-écriture** ; Save → Save Configuration.
- Sur le homelab : créer `switch.json` (commande qui ne met la communauté ni dans l'historique ni à l'écran).
- Vérifier : `curl` de l'état du switch (ports, rôles) et de l'inventaire (`sw` sur quelques appareils).
- Retour arrière : supprimer `switch.json` (le collecteur repasse « off ») et, si voulu, désactiver SNMP sur le switch.

### 6.10 Tests

- `tools/test-switch.py` (nouveau, `python3 -I`, ajouté à la ligne de vérification de `CLAUDE.md`), sur des octets et
  des tables écrits à la main (MAC fictives `02:00:00:…`) : codage et décodage BER (OID à grands sous-identifiants,
  Counter32, Counter64, TimeTicks, exceptions SNMP, trames tronquées) ; parcours avec désordre, boucle, plafond,
  `endOfMibView` (transport simulé) ; débits avec tour de compteur, redémarrage, valeur aberrante, relevé trop espacé ;
  erreurs sur l'heure ; rôles des ports (priorité, direct / partagé, repli sans Wi-Fi) ; validation de la communauté ;
  absence de toute `SetRequest` ; le motif réel de désordre relevé par la sonde n° 6 (43 entrées, rangs du § 2, rejoués
  par le transport simulé), qui doit être lu en entier et marqué complet ; MAC absente d'un seul relevé, puis de deux.
- Contrôle visuel de la carte « Switch » en session cloud (choix du concepteur) : même mécanisme que Flux live, la liste
  fermée `?demo=calme` / `?demo=sature` charge aussi `static/demo/switch-calme.json` / `switch-sature.json` (chiffres
  écrits à la main, MAC fictives) à la place de l'état du switch.

## 7. Lot B — principes (à détailler après le lot A)

- **Graphe physique** : Internet — Routeur — Switch ; côté routeur, les machines qui y sont câblées (le NAS) et son Wi-Fi ;
  côté switch, un câble par port actif : machines (Homelab, clawhost…), Répéteur (port 15), pièces (salle de cinéma),
  appareils isolés ; le Répéteur porte son Wi-Fi et ses appareils câblés.
- **Placement d'un appareil**, dans l'ordre : port direct du switch ; câblé sur le routeur (liste `wired_mac` du routeur) ;
  Wi-Fi de la box ou du répéteur (point d'accès déjà connu).
- **Câbles mesurés** là où un port du switch les mesure ; côté routeur, mesure des serveurs (port du NAS) ou « non
  mesuré », jamais 0.
- **Conversations** routées le long du chemin physique (Homelab → Switch → Routeur → NAS) ; brins par protocole comme
  aujourd'hui ; **« autre trafic »** en gris = mesuré par le port − conversations attribuées (jamais négatif), dit comme
  tel.
- **Îlots** : toujours par pièce ; une pièce alimentée par plusieurs chemins (port du switch, Wi-Fi box, Wi-Fi répéteur)
  reçoit plusieurs câbles.
- Plan refait (nouvelles positions, tracés sans traverser d'objet), contrôle `visu-flux.js` refait, focus adaptés, liens
  existants conservés ; la frise des 24 h enregistre les débits de port avec la carte.
- Questions renvoyées à la conception du lot B : le Home Assistant du port 3 et la VM Home Assistant du NAS (lequel est
  « Home Assistant » sur la carte) ; dessin ou non du petit switch de la salle de cinéma ; nombre de câbles quand il y a
  plus de six pièces.

## 8. Laissé au constructeur

- Découpage interne de `switch.py` (codage, parcours, collecte), noms des fonctions, forme exacte du jeu d'exemple.
- Mise en page fine de la carte « Switch » dans le style existant (mode sombre, accent `#4A9EFF`).

## 9. Décisions

- **De l'utilisateur** : switch dessiné ; tous les ports ; câblage + conversations ; SNMP du switch utilisé ; deux lots.
- **Du concepteur (à relire)** : client SNMP en Python standard (§ 5) ; relevé à 15 s et table MAC à 60 s ; seuils
  45 s / 3 min ; erreurs comptées sur l'heure glissante ; aucune écriture VictoriaMetrics ni notification extérieure au
  lot A ; communauté seule dans le fichier de réglage, hôte fixé dans le code ; carte « Switch » en tête de « Réseau local ».
- **Du concepteur, après relecture par un constructeur (à relire)** : priorité des rôles de port et lien direct / partagé /
  derrière (§ 6.4) ; MAC de nœud AiMesh gardées en mémoire par `wifi.py` ; ports = interfaces du pont, nombre non figé ;
  communauté de 1 à 64 caractères visibles ; « traversant le switch » = somme des reçus ; badge dès 1 erreur dans l'heure,
  journal dès 10 ; fenêtre d'erreurs non enregistrée ; jeu d'exemple par `?demo=`. Après la sonde n° 6 : GetNext seul,
  sans GetBulk ; une MAC n'est retirée d'un port qu'après deux relevés de table sans elle.
