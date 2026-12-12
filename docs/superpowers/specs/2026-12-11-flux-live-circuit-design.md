# Flux live : circuit en relief, pièces de la maison et retour en arrière

Date : 2026-12-11. Contexte : homelab perso (InfraDash). Statut : design à valider par l'utilisateur ; aucun code produit écrit.
Maquette animée de référence (jetable, données inventées) : dossier `2026-12-11-flux-live-maquette/` à côté de ce document
(ouvrir `index.html` dans un navigateur, aucun serveur nécessaire).
Relu par un constructeur indépendant le 2026-12-11 : ses neuf questions sont tranchées dans le texte et listées au § 9.

## 1. Intention

La vue « Flux live » (`#flows`) montre aujourd'hui des cercles reliés par des traits animés, puis des « galaxies » de
conteneurs. Elle est jolie mais ne répond pas vite aux questions que l'utilisateur se pose devant son réseau :

- **qu'est-ce qui engorge, ou pourrait engorger, le réseau ?**
- **qui parle avec qui, et par quel biais** (SSH, HTTP, SMB, DNS…) ?
- **quelles applications sont les plus bavardes ?**

Il veut ces réponses dans une animation soignée, « travaillée comme par un designer », avec **un effet waouh** assumé comme
priorité. Il veut aussi qu'un **clic sur un nœud ouvre un focus** sur lui : beaucoup plus de détails, des liens vers les autres
rubriques de l'app, et le même soin visuel que la vue d'ensemble.

En cours de route, deux besoins se sont ajoutés :

- **descendre jusqu'aux appareils de la maison** (« les infos réseau de la salle de cinéma ») : quand un lien sature,
  « jellyfin » n'est que la moitié de la réponse, l'autre moitié est « la télé de la salle de cinéma » ;
- **revenir en arrière** : « qui engorgeait hier soir à 21 h ? ».

Analogie : on passe d'un synoptique qui clignote à une supervision qu'on peut interroger, par lieu et dans le temps.

## 2. Buts, non-buts, anti-buts

**Buts**
- La vue d'ensemble dit en un coup d'œil : quel lien est chargé ou saturé, par quelle application, avec quel protocole.
- Un clic sur une machine, sur Internet, sur le routeur ou sur une pièce ouvre son détail, dans le même langage visuel.
- Les appareils de la maison apparaissent regroupés **par pièce** ; une pièce s'ouvre comme une machine.
- Deux calques s'allument à la demande : **latence** et **destinations Internet**.
- Une **frise des dernières 24 h** permet de remonter le temps, de rejouer la journée en accéléré et de revenir au direct.
- Tout chiffre estimé est marqué comme tel ; tout ce qui n'est pas mesurable est dit, jamais remplacé par un zéro.
- La vue reste utilisable au clavier, sur téléphone, et avec le réglage système « réduire les animations ».

**Non-buts (cette version)**
- Compter des paquets : InfraDash mesure des octets par seconde. Le réglage noyau `nf_conntrack_acct` du NAS, qui
  donnerait octets et paquets par connexion, reste une décision et une action de l'utilisateur, hors de ce projet.
- Mesurer ce qu'un appareil envoie **directement vers Internet** (Netflix sur la télé) ou à un autre appareil : ce trafic
  passe par le routeur sans traverser les serveurs. Pas de collecte sur le routeur, pas de lecture du journal AdGuard.
- Aucune nouvelle commande exécutée sur les machines : tout se calcule à partir de ce qui est déjà collecté (§ 6).
- Frise au-delà de 24 h (7 jours, 30 jours), calque « destinations Internet » dans le passé, nouvelles alertes.
- Refonte de la carte d'accueil (`today.js`) : elle garde son schéma actuel (mon choix, § 9).
- Disposition modifiable à la souris : la place de chaque machine sur le plateau est fixée dans le code.

**Anti-buts (ce serait un échec même si ça marche)**
- Un débit estimé affiché comme mesuré, ou un appareil affiché « au repos » alors qu'il n'est simplement pas mesurable.
- Un retour en arrière qui anime une heure pour laquelle rien n'a été enregistré.
- Une « fibre utilisée à 3 % » lue comme « la fibre est libre », alors que le trafic direct des appareils n'y figure pas.
- Un port réseau saturé qui passe inaperçu parce que sa charge est répartie entre plusieurs traits dont aucun n'est rouge.
- Une animation qui fait ramer le navigateur, ou qui continue de tourner quand la vue est cachée.
- Un lien existant de l'app qui casse (`#flows/nas`, `#flows/homelab`, `#flows/lan`), la carte d'accueil ou le schéma
  des sauvegardes qui changent de comportement.
- Une requête d'historique libre envoyée par le navigateur, ou un texte du navigateur qui atteint un shell.

## 3. Contraintes

Règles du projet (`CLAUDE.md`), inchangées :
- **Lecture seule** : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur
  n'est passée à un shell. Ce projet n'ajoute **aucune** commande ; s'il en fallait une, il faudrait l'accord de
  l'utilisateur. Modifier le traitement Python d'une sortie déjà collectée (par exemple additionner des octets par port
  au lieu de compter des connexions) est permis : la commande exécutée ne change pas.
- Toute route d'écriture (`POST`) exige l'en-tête `X-InfraDash: 1`.
- **Sans dépendance** : Python 3 standard, pas de pip ; côté navigateur, pas de bibliothèque nouvelle.
- `data/` (dont `devices.json`, le registre des appareils) n'est jamais versionné ; rien de secret dans le dépôt.
- `INFRADASH_STAGING=1` : aucune écriture dans VictoriaMetrics.
- Code, commentaires, interface et doc en français ; section datée dans `README.md`.
- En session cloud les machines sont injoignables : on vérifie la mise en page et l'absence d'erreur, jamais les valeurs.
  La validation fonctionnelle se fait sur le homelab, par l'utilisateur.

Ce que les données permettent réellement (vérifié dans le code) :

| Information | Source actuelle | Qualité |
|---|---|---|
| Débit de chaque serveur, par sens (tout son trafic) | interfaces (`live.homelab`, `live.nas`, `live.clawhost.metrics`) | mesuré |
| Échanges entre serveurs et avec un appareil, hors conteneurs | sockets hôte (`homelab_peers`, `nas_peers`) : octets par pair, **TCP seulement** ; par port, seul le nombre de connexions est publié aujourd'hui | mesuré (octets par port : à additionner, la donnée brute existe) |
| Débit de chaque conteneur du NAS et du homelab | `nas_containers`, `homelab_containers` (rx, tx de ses interfaces) | mesuré, **échanges avec les conteneurs voisins compris** |
| Conteneur du NAS sur le réseau de l'hôte, ou partageant celui d'un autre | publié à 0 | **non mesuré** |
| Avec qui parle un conteneur du NAS | `nas_conntrack` : nombre de connexions par pair et par port, sans octets | répartition **estimée** |
| Avec qui parle un conteneur du homelab | inconnu, sauf trois cas connus du code (§ 6.1) | non mesuré |
| Applications de clawhost | aucun débit par application | non mesuré |
| Débit Internet (`internet` ⇄ `box`) | pairs publics des serveurs + part publique des conteneurs du NAS | **estimé**, serveurs seulement |
| Appareil du réseau local : présence, filaire ou Wi-Fi, temps de réponse, dernière fois vu | `lan.py` (`slow.lan_inventory`, registre) | mesuré |
| Appareil ⇄ services du NAS | part de connexions (`nas_conntrack`) + sockets hôte du NAS | estimé + mesuré |
| Requêtes DNS des appareils vers AdGuard | total du conteneur seulement, pas par appareil | total estimé, non réparti |
| Latence et pertes vers routeur, NAS, clawhost, Internet | `live.latency` (toutes les 10 s, pertes sur les 60 dernières mesures) | mesuré |
| Capacité de la fibre | dernier test de débit (`slow.speedtest`) | mesuré, par sens |
| Destinations Internet (pays, organisation, conteneur) | `egress.py` : connexions, sans volumes | mesuré, serveurs seulement |

Historique déjà enregistré dans VictoriaMetrics (toutes les 15 s) : `infradash_flow_bytes{src,dst,proto}` (les deux sens
additionnés), `infradash_container_net_bytes{host="nas",container}` (rx + tx), `infradash_ping_ms{host}`,
`infradash_dns_ms`, test de débit. Il manque : le sens, les conteneurs du homelab sous le même nom, les appareils,
la présence, les pertes.

## 4. Approches

### 4.1 L'allure générale (choix de l'utilisateur)

| | A · Cartes et rubans | **B · Circuit en relief (retenu)** |
|---|---|---|
| Machines | cartes à plat avec pictogramme et courbe | objets dessinés en relief sur un plateau (baie, NAS, routeur, globe) |
| Applications bavardes | étiquette qui voyage avec les paquets | barres lumineuses posées près de la machine + étiquette qui voyage |
| Effet waouh | soigné, dans la charte actuelle | nettement plus spectaculaire |
| Entretien | une machine de plus = une carte de plus | une machine de plus = une place et un trajet à lui dessiner |

L'utilisateur a choisi **B** : l'effet waouh passe avant, en acceptant qu'ajouter une machine demande un peu de dessin.

### 4.2 Les appareils de la maison (choix de l'utilisateur)

1. **Des îlots par pièce qui s'ouvrent au clic (retenu).** « Appareils LAN » est remplacé par quelques îlots ; un clic ouvre
   l'îlot comme une machine, appareil par appareil.
2. Les appareils seulement dans le focus d'un serveur : moins cher, mais on ne peut pas partir de la salle de cinéma.
3. Tous les appareils sur la carte : complet mais chargé, et rempli d'objets éteints qu'on lirait « ne fait rien » alors
   que la vérité est « pas mesurable ».

### 4.3 Le temps (choix de l'utilisateur)

Direct seul, ou **direct et retour en arrière (retenu)**. La frise fait partie de la première version.

### 4.4 La fabrication (mes choix : l'utilisateur m'a laissé le « comment »)

- **Dessin** : un `<canvas>` 2D écrit à la main, comme le schéma actuel. Écarté : ECharts (déjà embarqué, mais pas fait
  pour une scène en relief avec particules) ; SVG (trop lent avec plusieurs centaines de paquets animés) ; une
  bibliothèque 3D (interdite par la règle « sans dépendance », et inutile : la perspective est fixe).
- **Calcul des flux** : côté serveur, dans une nouvelle structure dérivée (« carte des flux », § 6), plutôt que dans le
  navigateur. Raisons : le même calcul sert au direct et à l'enregistrement, donc le passé rejoué montre les mêmes
  chiffres que le direct ; et il se teste sans navigateur, sur des exemples écrits à la main (`tools/test-*.py`).
- **Pistes et charge** : les pistes dessinées sont des **conversations** (qui parle avec qui), la charge est mesurée sur
  les **ports réseau** (là où ça sature réellement). Écarté : dessiner le câblage en étoile autour du routeur (exact pour
  la charge, mais « qui parle avec qui » ne se lit plus) ; donner une capacité à chaque conversation, comme la maquette
  (faux : toutes les conversations d'un serveur partagent son unique port).
- **Historique** : VictoriaMetrics, déjà en place, avec des requêtes en liste fermée. Écarté : des instantanés JSON sur
  disque (une deuxième base à purger et à sauvegarder).
- **Retour en arrière** : la fenêtre de 24 h est chargée **en une fois** (un point toutes les 5 min, le pas déjà utilisé
  par InfraDash pour 24 h) ; déplacer la tête de lecture ne déclenche ensuite aucune requête. Écarté : une requête par
  position (lent, et un onglet qui boucle chargerait le serveur).

## 5. Ce que l'utilisateur voit

La maquette fait foi pour l'allure, le rythme et les libellés. Les données de la maquette sont inventées : la place de
chaque chose et son comportement sont à reprendre, pas ses chiffres. Les écarts voulus entre maquette et produit sont
listés au § 5.9.

### 5.1 Vue d'ensemble

```
┌───────────────────────────────────────────────────────────────┬──────────────────────┐
│ [bandeau]              Internet (globe)                       │ Les plus bavardes    │
│ Instant affiché          ║ brins colorés                      │  jellyfin  ≈ 4,2 Mo/s│
│ Débit total            Routeur ═══ VPS · Mobiles (Tailscale)  │  delugevpn   1 Mo/s  │
│ Fibre utilisée        ╱    │    ╲                             │ Liens les plus chargés│
│ Latence Internet  Homelab  NAS   clawhost                     │  Port du NAS  84 %   │
│ Appareils présents  ▮▮▮    ▮▮▮▮   Home Assistant              │ Par protocole        │
│        [Salon]   [Salle de cinéma]   [Maison connectée] [Bureau]                     │
├───────────────────────────────────────────────────────────────┤                      │
│ Débit total · 24 h   [▶ Rejouer]   hier 21:30   [Direct]      │                      │
│ ▁▁▁▁▁▁███▁▁▁▁▁▁▁▁███▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁│                      │
└───────────────────────────────────────────────────────────────┴──────────────────────┘
```

- **Plateau en perspective fixe** (isométrique), fond sombre. Chaque machine est un objet reconnaissable : globe pour
  Internet, boîtier pour le routeur, baie pour le homelab, NAS, mini-PC pour clawhost, maison pour Home Assistant, nuage
  pour le VPS, téléphone pour les mobiles à distance. Chaque pièce est une dalle avec deux murets et ses appareils posés dessus.
- **Pistes** : des tracés au sol, un par **conversation** : Homelab ⇄ NAS est une piste directe, même si le trafic passe
  physiquement par le routeur. La piste entre un serveur et le routeur porte ce qui part vers Internet ou en vient (et,
  pour le homelab, le DNS de toute la maison). Une piste se décompose en **brins**, un par protocole.
  **Épaisseur = débit** (échelle logarithmique, celle du schéma actuel), **couleur = protocole** (palette de l'app).
- **Paquets** : points lumineux qui parcourent les brins dans le sens réel de l'échange, d'autant plus nombreux que le
  débit est fort.
- **Charge** : elle se mesure là où ça peut saturer, sur le **port réseau de chaque serveur** (tout son trafic, par sens,
  contre 1 Gb/s) et sur la **fibre**. Quand un port est chargé, le socle de son serveur passe à l'orange puis au rouge,
  les paquets de **toutes** les pistes qui y aboutissent **ralentissent et s'entassent**, et une pastille nomme le plus
  gros contributeur (« SMB · port du NAS à 84 % »). Une piste hérite de la charge la plus forte de ses deux bouts.
- **Application la plus bavarde** : une étiquette à son nom voyage avec ses paquets ; près de chaque serveur, jusqu'à
  quatre **barres lumineuses** donnent ses applications les plus bavardes (hauteur = débit).
- **Étiquettes** : sous chaque machine, son débit et sa charge processeur ; sous chaque pièce, « 3/4 présents » et son
  débit estimé avec les serveurs.
- **Estimé** : piste en **tirets** et débit précédé de « **≈** ».
- **Survol** d'une machine : elle s'éclaire, le reste s'estompe, seules ses pistes restent vives. Survol d'une ligne du
  panneau : seul le flux de cette application reste vif.
- **Bandeau de chiffres** incrusté : instant affiché (Direct ou l'heure), débit total (≈), fibre utilisée par les
  serveurs (≈), latence Internet (avec les pertes s'il y en a), appareils présents.

Seuils : un port ou la fibre est **chargé au-delà de 60 %** de sa capacité, **saturé au-delà de 85 %** (constantes à un
seul endroit du code, à ajuster sur le homelab).

### 5.2 Focus sur une machine

Le clic déclenche un zoom fondu (environ 0,75 s) : la machine passe en grand à gauche, ses pairs se rangent autour.

- Ses **applications** s'alignent en barres, de la plus bavarde à la moins bavarde (8 au plus), chacune reliée par son brin
  au pair avec lequel elle échange. Les pairs sont d'autres machines, Internet, ou des pièces.
- Cliquer un pair fait passer au focus de ce pair. `Échap` ou « ← Vue d'ensemble » revient en arrière.
- Le panneau latéral devient la fiche de la machine : tuiles (processeur, mémoire, température, conteneurs, débit total,
  charge de son port réseau, temps de réponse, paquets perdus : seulement celles dont la donnée existe), liste de
  ses applications, pastilles « Parle avec » (cliquables), puis « **Aller plus loin** ».
- Trois états possibles pour une application : un **débit** ; « **au repos** » (mesurée, à zéro) ; « **non mesurée** »
  (conteneur sur le réseau de l'hôte ou partageant celui d'un autre : jamais « au repos »).
- La fiche donne aussi la part « **non attribuée** » du trafic de la machine (§ 6.1), quand il y en a une.
- « Aller plus loin » mène vers les rubriques existantes : fiche de la machine (`#machines`), ses conteneurs
  (`#containers`), stockage et sauvegardes pour le NAS (`#storage`, `#backups`), vulnérabilités (`#vulns`), ports
  (`#ports`), planning (`#planning`) ; pour le routeur : réseau local (`#lan`) et réseau (`#network`) ; pour Internet :
  flux sortants (`#egress`). Un lien vers l'interface web d'un service n'est proposé que si son adresse est déjà connue
  de l'app (liens de la page Homepage, `slow.homepage_links`) ; aucune adresse nouvelle n'est écrite en dur.
- Ce que le focus ne sait pas dire est écrit : pour un conteneur du homelab, « destinataire non mesuré » ; pour clawhost,
  « applications non mesurées : seuls ses échanges avec les autres serveurs sont visibles ».

### 5.3 Focus sur une pièce

- Chaque appareil est dessiné en grand dans son emplacement, relié au point d'accès de la pièce : allumé à la couleur du
  protocole quand il échange avec un serveur, estompé quand il est hors ligne.
- Trois états possibles pour un appareil : un **débit « ≈ »** avec un serveur ; « **rien vers les serveurs** » (présent,
  aucun échange vu : on ne dit jamais « au repos », il regarde peut-être Netflix) ; « **hors ligne** ».
- Un fil fantôme rappelle en permanence : « **direct vers Internet · non mesuré** ».
- Panneau : appareils présents, débit avec les serveurs (≈), filaire / Wi-Fi, temps de réponse moyen ; la note
  d'avertissement (débits estimés, trafic direct non mesuré, requêtes DNS non réparties par appareil) ; la liste complète
  des appareils ; « Aller plus loin » vers « Réseau local » (`#lan`).
- Au-delà de 8 appareils, les objets dessinés se limitent aux présents les plus bavards et regroupent les appareils de
  même icône (« Prises ×3 ») ; la liste du panneau, elle, reste complète.

### 5.4 Calques

Deux boutons indépendants, éteints par défaut :
- **Latence** : chaque cible déjà sondée (routeur, NAS, clawhost, Internet) affiche son temps de réponse, coloré ; les
  pistes prennent la couleur de la latence de leur extrémité. Seuils : sur le réseau local, orange au-delà de 5 ms, rouge
  au-delà de 20 ms ; vers Internet, orange au-delà de 30 ms, rouge au-delà de 80 ms ; pertes : orange dès 3 % (deux pings
  perdus sur les soixante derniers), rouge dès 10 %. Une machine non sondée n'affiche rien.
- **Destinations Internet** : autour du globe, une étiquette par pays (les cinq premiers) avec l'usage et le nombre de
  connexions, reliée au globe par un fil où circule un point. Données de `egress.py`. Disponible en direct seulement :
  en retour en arrière, le bouton est grisé avec la mention « en direct seulement ».

### 5.5 Frise des dernières 24 h

Une bande sous la scène :
- la **courbe du débit total** sur 24 h (un point toutes les 5 min), avec sous elle un **trait orange ou rouge** aux
  moments où un port ou la fibre était chargé ou saturé ;
- des **repères** nommés sur ces moments (« Fibre · saturée · delugevpn », « Port du NAS · chargé · SMB »), calculés à
  partir de la fenêtre chargée ; les trois plus marquants servent aussi de raccourcis « Aller à » dans l'en-tête, avec
  « Maintenant » ;
- une **tête de lecture** qu'on fait glisser à la souris, au doigt ou aux flèches du clavier (un pas = 5 min) ;
- au survol, un trait vertical et une bulle : heure, débit, application dominante, port chargé s'il y en a un ;
- « **Rejouer les 24 h** » (la journée défile en 40 s environ, bouton Pause) et « **Revenir au direct** ».

Quand l'instant affiché est dans le passé : toute la scène, le bandeau et le panneau montrent cet instant ; le cadre de
la scène passe au bleu d'accent, le bandeau affiche l'heure (« hier 21:30 »), le titre du panneau devient « à 21:30 hier ».
Le focus ouvert reste ouvert et se met à jour. Aucun doute possible entre passé et direct.

### 5.6 Panneau latéral (vue d'ensemble)

« Les plus bavardes » (six applications, avec trajet et protocole ; les lignes glissent quand le classement change),
« Liens les plus chargés » (les trois plus chargés parmi le port de chaque serveur et la fibre : jauge, pourcentage de la
capacité, plus gros contributeur), « Par protocole » (barre empilée et pastilles, part « non attribué » comprise).
Ce panneau remplace la liste « Flux actifs » actuelle.

Une ligne de diagnostic s'ajoute quand trois conditions sont réunies : la latence Internet est orange ou rouge depuis
au moins une minute, la fibre vue des serveurs est utilisée à moins de 30 %, et aucun test de débit n'est en cours.
Texte : « Latence dégradée sans cause visible côté serveurs : un appareil utilise sans doute la fibre en direct (non mesuré) ».

### 5.7 Téléphone, clavier, animations réduites

- Sous 980 px : scène, frise et panneau s'empilent. Sous 700 px : la scène garde une largeur lisible et se fait glisser au
  doigt ; frise, panneau et bouton retour restent calés sur l'écran ; le bandeau incrusté est masqué.
- Clavier : tout ce qui s'ouvre au clic sur le dessin s'ouvre aussi par un bouton du panneau (liste des machines et des
  pièces dans la vue d'ensemble, pastilles « Parle avec » dans un focus) ; `Échap` referme ; la frise se pilote aux flèches.
- « Réduire les animations » : moins de paquets, pas de glissement de la tête de lecture, pas de pulsation.
- Le dessin s'arrête quand la vue ou l'onglet est caché (mécanisme existant de `flows.js`).

### 5.8 États dégradés

- Machine injoignable : son objet est éteint et étiqueté « injoignable » ; ses pistes sont dessinées au repos, sans chiffre.
- Aucune donnée (démarrage, session cloud) : le plateau s'affiche, sans paquets, avec « en attente de mesures ».
- Pas de test de débit récent : la fibre n'a pas de pourcentage, seulement un débit.
- Historique indisponible (VictoriaMetrics absent) : la frise affiche « historique indisponible » ; le direct fonctionne.
- Instant du passé sans enregistrement (avant la mise en service, ou trou de collecte) : la scène se fige, grisée, avec
  « rien d'enregistré à cette heure » ; la courbe est interrompue à cet endroit, jamais prolongée.

### 5.9 Écarts voulus entre la maquette et le produit

- La maquette donne 1 Gb/s à chaque piste et colore les pistes une par une ; le produit mesure la charge **par port**
  (§ 5.1) : socle du serveur coloré, toutes ses pistes ralenties, « Liens les plus chargés » listant des ports.
- Les raccourcis « Sauvegarde de 3 h » et « Pic d'hier soir » de la maquette deviennent les repères calculés du § 5.5.
  Le produit ne sait pas qu'un flux SMB est « une sauvegarde » : il le nomme par son protocole.
- L'horloge de la maquette est fixe (16 h 10) ; le produit utilise l'heure réelle.
- La maquette montre un flux « openclaw » de clawhost vers Internet, des flux par appareil vers AdGuard et des temps de
  réponse pour le VPS, les mobiles et Home Assistant : le produit ne les mesure pas et ne les affiche donc pas (§ 3).
- La maquette écrit « au repos » sous un appareil sans échange ; le produit écrit « rien vers les serveurs » (§ 5.3).
- « Fibre utilisée » devient « **Fibre utilisée par les serveurs** », toujours précédée de « ≈ » ; « Débit total » aussi.
- La courbe de la frise est tracée en racine carrée du débit dans la maquette, pour garder les heures calmes visibles ;
  le produit garde ce parti pris s'il est annoncé sur la frise (« échelle resserrée »), les valeurs exactes étant dans la bulle.
- Les liens « Aller plus loin » de la maquette sont inactifs ; dans le produit ils naviguent.
- Ton des libellés : tutoiement, comme le reste de l'app (« Clique une machine ou une pièce pour l'ouvrir »).

## 6. Données

### 6.1 Carte des flux (nouvelle structure dérivée)

Calculée côté serveur au rythme de `derived.fast` (3 s), à côté de `derived.topology`, **qui ne change pas** (la carte
d'accueil, le schéma des sauvegardes et l'enregistrement `flow_bytes` continuent de le lire). Elle contient :

- **Nœuds** : `internet`, `box`, `homelab`, `nas`, `clawhost`, `ha`, `vps`, `mobile`, plus les îlots (§ 6.3). Pour chacun :
  libellé, état (joignable ou non), chiffres de sa fiche, latence et pertes s'il est sondé.
- **Ports** : pour chaque serveur, le débit entrant et sortant de son interface (les arêtes `box ⇄ serveur` actuelles),
  sa capacité (1 Gb/s, constante de configuration) et sa charge : le plus fort des deux sens ÷ capacité. Pour la
  **fibre** : le débit Internet estimé, par sens, contre les débits descendant et montant du dernier test de débit ; la
  charge est la plus forte des deux. Sans test de débit récent : pas de charge. Les îlots, Tailscale et Home Assistant
  n'ont pas de capacité.
- **Pistes** (conversations) : serveur ⇄ serveur, serveur ⇄ îlot, NAS ⇄ Home Assistant, homelab ⇄ VPS et mobiles
  (Tailscale), serveur ⇄ routeur (ce qui va vers Internet ou en vient), routeur ⇄ Internet (leur somme). Pour chacune :
  débit par sens, drapeau « estimé », ses **brins**, et la charge héritée de ses bouts.
- **Brins** : la part d'une piste par protocole. Le protocole vient du port, par la table existante `PORT_PROTO` (qu'on
  peut compléter : c'est une table de données) ; un port inconnu donne « autre ». Pour les sockets hôte, la répartition
  est mesurée : on additionne les octets par port (les collecteurs comptent aujourd'hui les connexions ; la commande ne
  change pas, seul le traitement Python de sa sortie). Pour un conteneur du NAS, elle est estimée, au prorata de ses
  connexions par port.
- **Applications** : pour chaque conteneur en marche du NAS et du homelab, son débit par sens. Pour le NAS, ses pairs avec
  la part estimée de chacun (débit du conteneur × connexions vers ce pair ÷ connexions totales : la règle déjà utilisée
  pour les « clients du NAS ») ; un pair peut être « les conteneurs voisins » : cette part ne quitte pas la machine, elle
  n'est dessinée sur aucune piste. Un conteneur qui n'a qu'un pair n'est pas marqué estimé.
- **Classement** (« les plus bavardes », barres) : par le débit qui **quitte la machine** quand on sait le séparer (NAS,
  donc « ≈ ») ; par le débit total du conteneur sinon (homelab), avec la mention « échanges entre conteneurs compris ».
- **Flux hors conteneur** (partages SMB du NAS, collecte SSH, sauvegardes) : ils viennent des sockets hôte et n'ont pas de
  nom d'application. Ils entrent dans le classement et servent de « plus gros contributeur » sous le **nom de leur
  protocole** (« SMB », « SSH »), avec les deux machines en sous-titre.
- **Cas particuliers repris du code actuel** : `adguardhome` (homelab) = le DNS de toute la maison, dessiné comme un brin
  DNS estimé sur la piste routeur ⇄ homelab, jamais réparti entre les îlots ; `unbound` (homelab) et un conteneur « vpn »
  du NAS sans connexion vue = 100 % Internet. S'y ajoute le conteneur de test de débit du homelab (100 % Internet), pour
  que la fibre le compte et que le diagnostic du § 5.6 n'accuse pas un appareil à tort.
- **Non attribué** : débit d'une interface − ce que les pistes expliquent (UDP hors conteneur, conteneurs non mesurés,
  conteneurs du homelab sans destinataire connu). C'est un chiffre de la fiche et une part grise de « Par protocole ».
  Il n'est **jamais** réparti sur les protocoles connus, et n'est dessiné sur aucune piste puisqu'on ignore où il va.
- **Débit total** : somme des débits des interfaces des trois serveurs, moins leurs échanges mutuels (sinon comptés une
  fois sur chaque interface). Ces échanges n'étant connus qu'en partie, le total porte toujours « ≈ », courbe comprise.

### 6.2 Honnêteté des chiffres

Règle unique, appliquée partout (dessin, panneau, bulle, frise) : un chiffre porte « ≈ » et sa piste est en tirets dès
qu'une part de son calcul est estimée. Un total qui mélange mesuré et estimé est estimé. Ce qui n'est pas mesuré n'a pas de
chiffre : un libellé le dit (« non mesurée », « rien vers les serveurs », « destinataire non mesuré »).

### 6.3 Pièces et appareils

- Le registre des appareils (`data/devices.json`, `lan.py`) gagne un champ **`room`** (texte libre, 32 caractères au plus,
  nettoyé comme le nom). Il se saisit dans la fiche d'un appareil de « Réseau local », avec les pièces déjà saisies
  proposées. La route existante `POST /api/lan/device` l'accepte en plus des champs actuels. Ce texte n'est jamais passé
  à un shell : il est stocké, affiché échappé, et sert de clé de regroupement.
- **Composition d'un îlot.** Une **pièce** contient tous les appareils du registre que l'utilisateur y a rangés,
  présents ou non : « 3/4 présents » a donc un sens, et une pièce entièrement éteinte reste visible, estompée. Les
  appareils **sans pièce** sont regroupés par **famille** (les six familles existantes de `lan.py`), mais seulement
  ceux vus dans les dernières 24 h (`last_seen`) : les invités et les adresses aléatoires s'effacent d'eux-mêmes.
  Les appareils déjà dessinés comme machines (les trois serveurs, le routeur, la VM Home Assistant) ne vont dans aucun îlot.
- **Six emplacements au plus.** Les pièces les prennent d'abord, par ordre alphabétique. Les familles prennent ceux qui
  restent si elles y tiennent toutes ; sinon tous les appareils sans pièce vont dans un seul îlot « Sans pièce ». S'il y a
  plus de pièces que d'emplacements, les cinq pièces qui comptent le plus d'appareils rangés gardent le leur (à égalité,
  l'ordre alphabétique) et le sixième devient « Le reste de la maison » (les autres pièces et les appareils sans pièce).
  L'ordre ne dépend jamais de qui est présent ou bavard : il ne bouge que quand l'utilisateur range ses appareils.
- Le **PC fixe** n'est plus un nœud à part ni une adresse écrite en dur dans `model.py` : c'est un appareil comme les
  autres, rangé dans sa pièce. (`derived.topology` garde son nœud `pc` tant que la carte d'accueil s'en sert.)
- Pour chaque appareil : nom, icône, filaire ou Wi-Fi, présent ou non, temps de réponse, et ses échanges avec les serveurs :
  services du NAS (part de connexions, estimé) et sockets hôte du NAS et du homelab (octets réels, mesuré). Aujourd'hui
  seuls les 8 appareils les plus actifs sont publiés (`clients`) : la carte des flux les couvre tous.
- Les icônes du registre (`ICONS`) déterminent l'objet dessiné ; une icône sans dessin dédié prend un boîtier neutre.

### 6.4 Enregistrement pour le retour en arrière

`vm.push` (toutes les 15 s, jamais en instance de test) écrit en plus, à partir de la carte des flux :

| Série | Étiquettes | Sert à |
|---|---|---|
| débit total | aucune | courbe de la frise |
| charge de chaque port et de la fibre | port | trait orange ou rouge, repères, socles |
| débit de chaque brin | piste, protocole, sens, estimé | pistes et paquets |
| débit de chaque application | machine, application, sens | barres, « les plus bavardes » |
| part d'une application vers un pair | machine, application, pair, protocole | brins du focus |
| non attribué | machine | fiche, « Par protocole » |
| débit d'un appareil avec un serveur | appareil, serveur, protocole, estimé | pièces |
| présence d'un appareil ; pertes d'un ping | appareil ; cible | pièces, calque latence |

Rien n'est enregistré **par îlot** : le passé est regroupé à la lecture, avec le rangement d'aujourd'hui (§ 6.5).
Les étiquettes restent en caractères simples, parce que `vm.py` remplace tout le reste par « _ » : identifiant du nœud,
nom du conteneur, adresse MAC de l'appareil (sa clé dans le registre). Ces séries restent dans VictoriaMetrics, sur le
homelab : rien ne va au dépôt. Ordre de grandeur : quelques centaines de séries, négligeable. Les séries existantes
(`flow_bytes`, `container_net_bytes`, `ping_ms`) sont conservées telles quelles.

Lecture : une nouvelle fonction de `vm.py`, exposée par une route `GET`, renvoie la fenêtre de 24 h au pas de 5 min sous
une forme compacte (un axe de temps commun, un tableau de valeurs par série). Les requêtes sont **fixes dans le code** ;
le navigateur ne choisit que la plage, dans une liste fermée (24 h seulement dans cette version). La frise recharge sa
courbe toutes les 5 min en direct.

### 6.5 Ce qui n'est pas rejouable, et ce qui est relu avec les yeux d'aujourd'hui

- Tout ce qui précède la mise en service : seule la courbe peut remonter plus loin (reconstituée depuis `flow_bytes`
  si le constructeur le juge simple ; sinon elle commence à la mise en service). Le détail par application du NAS n'existe
  avant cette date qu'en « rx + tx confondus » : il n'est pas rejoué.
- Les destinations Internet (calque en direct seulement).
- Le nom, l'icône et **la pièce** d'un appareil sont ceux d'aujourd'hui : ranger ou renommer un appareil range ou
  renomme aussi son passé. C'est voulu : juste après la mise en service, l'utilisateur va créer et remplir ses pièces,
  et la frise doit suivre sans attendre 24 h.

## 7. Découpage en lots

Un seul projet, livré en quatre lots dans cet ordre ; chacun est utilisable seul et validé sur le homelab avant le suivant.

1. **Circuit et focus machine, en direct.** Carte des flux côté serveur avec ses tests ; nouveau dessin de la vue
   d'ensemble ; focus machine ; panneau latéral ; **début de l'enregistrement** (§ 6.4, hors appareils), pour que la
   frise ait de la matière à son arrivée. Le réseau local est dessiné comme **un seul îlot provisoire**, « Appareils du
   réseau local » (PC fixe compris), avec ses pistes estimées ; un clic dessus ouvre le mode « Réseau local » actuel, qui
   reste en place avec un bouton de retour, comme `#flows/lan`. Les modes « Galaxie NAS » et « Galaxie homelab »
   disparaissent ; le graphique temps réel et le tableau « Clients du NAS » restent sous la scène en attendant les
   lots 2 et 4.
2. **Pièces.** Champ `room` et sa saisie ; l'îlot provisoire se découpe en îlots ; focus pièce ; enregistrement par
   appareil. Le mode « Réseau local » et le tableau « Clients du NAS » disparaissent ; `#flows/lan` ouvre la vue d'ensemble.
3. **Calques** latence et destinations Internet ; ligne de diagnostic du § 5.6.
4. **Frise** : lecture de l'historique, tête de lecture, relecture, repères, états du passé. Le graphique temps réel
   sous la scène disparaît, la frise le remplace.

## 8. Décisions de l'utilisateur

- Direction **B, circuit en relief**, pour l'effet waouh.
- Clic sur un nœud = focus détaillé, avec des liens vers les autres rubriques et le même soin visuel.
- Descendre jusqu'aux appareils par des **îlots par pièce qui s'ouvrent au clic** ; champ « pièce » à remplir dans
  « Réseau local » ; un appareil sans pièce est rangé dans sa famille.
- **Direct et retour en arrière** dès la première version.

## 9. Mes choix (à vérifier en lisant)

Choix de conception :
- Le focus **remplace les galaxies** (NAS, homelab, réseau local). Les adresses `#flows/nas` et `#flows/homelab` ouvrent le
  focus correspondant ; `#flows/<nœud>` devient l'adresse de tout focus.
- **Ce qui disparaît de la vue** : les modes galaxie, les options « Débits » et « Turbo ×4 », la liste « Flux actifs »,
  le graphique temps réel (remplacé par la frise), le tableau « Clients du NAS » (remplacé par les pièces).
- La **carte d'accueil garde son schéma actuel** ; l'aligner sur le circuit serait une suite, pas cette version.
- Le **code de dessin de la maquette sert de base** (repris et nettoyé) ; ses données d'exemple et son horloge sont jetées.
- Six îlots au plus ; huit objets au plus dans une pièce ouverte.
- Seuils de charge : chargé à 60 %, saturé à 85 %.
- « Fibre utilisée **par les serveurs** », toujours avec « ≈ », et la ligne de diagnostic du § 5.6.
- Calque « destinations Internet » en direct seulement ; frise limitée à 24 h.
- Repères de la frise calculés (ports chargés ou saturés), sans lien avec le journal ni avec les sauvegardes.
- Un **jeu de données d'exemple** écrit à la main, activable seulement par un paramètre d'adresse et affiché avec une
  pastille « données d'exemple » : il sert au contrôle visuel en session cloud, où les machines sont injoignables. Il ne
  se mélange jamais aux vraies données et ne touche ni au serveur ni à l'historique.
- `nf_conntrack_acct` reste hors périmètre : l'activer transformerait une bonne part de l'estimé en mesuré, mais c'est
  un réglage du NAS, donc une décision et une action de l'utilisateur.
- Tutoiement dans les libellés.

Tranché après la relecture du constructeur :
1. **Pistes = conversations, charge = ports** (§ 5.1, § 6.1). La maquette colorait chaque piste séparément : c'était faux,
   une sauvegarde et un film partagent le même port du NAS.
2. **Débit d'une application** = ce qui quitte la machine quand on sait le séparer (NAS), le total du conteneur sinon
   (homelab), avec la mention qui le dit.
3. Les **flux hors conteneur** (SMB, SSH) entrent dans le classement sous le nom de leur protocole.
4. La part **non attribuée** est affichée en gris et jamais répartie ; le **débit total** porte toujours « ≈ ».
5. Additionner les **octets par port** dans les collecteurs existants (même commande, autre traitement Python).
6. Les **cas particuliers** du code actuel sont gardés (AdGuard, Unbound, VPN) et le test de débit s'y ajoute ; le DNS de la
   maison est un brin sur la piste routeur ⇄ homelab, pas dans les îlots.
7. **Composition des îlots** : registre pour les pièces, 24 h pour les appareils sans pièce ; règles de fusion du § 6.3.
8. Le passé est regroupé avec le **rangement d'aujourd'hui** ; aucune série par îlot.
9. « **Rien vers les serveurs** » pour un appareil, « **non mesurée** » pour un conteneur sans compteur : jamais « au repos »
   sans mesure.
10. **Seuils** de latence et de pertes du § 5.4, conditions du diagnostic du § 5.6.
11. **Îlot provisoire** « Appareils du réseau local » au lot 1.

## 10. Laissé au constructeur

- Noms des fichiers, des fonctions, des séries VictoriaMetrics et de la route d'historique ; forme exacte de la carte
  des flux et du paquet d'historique.
- Agrégation au pas de 5 min (moyenne pour les débits ; le maximum est préférable pour la charge, pour ne pas lisser
  un pic court).
- Emplacements des six îlots et tracé de leurs pistes sur le plateau (la maquette en place quatre) ; à 1280 px de large,
  aucune étiquette ne doit en recouvrir une autre.
- Teintes des îlots : elles ne doivent pas se lire comme des couleurs de protocole (dans la maquette, deux sont proches).
- Dessin des appareils pour chaque icône du registre ; dessin du socle coloré d'un serveur dont le port est chargé.
- Nom exact du conteneur de test de débit du homelab (à relever dans `homelab_containers`).
- Interpolation entre deux mesures du direct (3 s) et entre deux points du passé (5 min).
- Budget d'animation : fluide sur un portable ordinaire, nombre de paquets plafonné, résolution du canevas plafonnée.
- Suppression du code des galaxies quand plus rien ne l'utilise.

## 11. Vérifications

- **Sans réseau** : un nouveau `tools/test-*.py` exerce le calcul de la carte des flux sur des exemples écrits à la main
  (connexions, conteneurs, pairs, registre avec pièces) : répartition au prorata, part « conteneurs voisins », drapeaux
  « estimé », charge d'un port partagé par deux conversations, charge de la fibre avec et sans test de débit, part non
  attribuée, débit total sans double compte, cas particuliers (AdGuard, Unbound, VPN, test de débit), conteneur non
  mesuré, composition des îlots (pièce, famille, 24 h, machines exclues) et les trois règles de fusion. Il s'ajoute à la
  commande de vérification de `CLAUDE.md`. Plus `py_compile` et `node --check` habituels.
- **Contrôle visuel en session cloud** : instance de test (`INFRADASH_STAGING=1`), jeu de données d'exemple, captures de
  la vue d'ensemble, d'un focus machine, d'un focus pièce, des calques, de la frise ; fenêtres de 1500, 800 et 420 px ;
  animations réduites ; aucune erreur dans la console. Sans le jeu d'exemple : l'état « en attente de mesures ».
- **Sur le homelab, par l'utilisateur**, après chaque lot : la vue en vrai, puis les `curl` des routes touchées
  (`/api/state` pour la carte des flux, la route d'historique, `POST /api/lan/device` avec et sans `X-InfraDash: 1`).

## 12. Documentation

Une section datée dans `README.md` par lot livré, à la forme habituelle : où le voir, mise en service progressive, ce
que la vue ne fait pas (trafic direct des appareils, paquets, estimé, non attribué), vérifier après mise en service,
retour arrière (revenir au commit précédent ; les séries ajoutées à VictoriaMetrics peuvent rester, elles ne gênent rien).
