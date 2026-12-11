# Flux live : circuit en relief, pièces de la maison et retour en arrière

Date : 2026-12-11. Contexte : homelab perso (InfraDash). Statut : design à valider par l'utilisateur ; aucun code produit écrit.
Maquette animée de référence (jetable, données inventées) : dossier `2026-12-11-flux-live-maquette/` à côté de ce document
(ouvrir `index.html` dans un navigateur, aucun serveur nécessaire).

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
- Une animation qui fait ramer le navigateur, ou qui continue de tourner quand la vue est cachée.
- Un lien existant de l'app qui casse (`#flows/nas`, `#flows/homelab`, `#flows/lan`), la carte d'accueil ou le schéma
  des sauvegardes qui changent de comportement.
- Une requête d'historique libre envoyée par le navigateur, ou un texte du navigateur qui atteint un shell.

## 3. Contraintes

Règles du projet (`CLAUDE.md`), inchangées :
- **Lecture seule** : les collecteurs n'exécutent que des chaînes fixes définies dans le code ; aucune entrée du navigateur
  n'est passée à un shell. Ce projet n'ajoute **aucune** commande ; s'il en fallait une, il faudrait l'accord de l'utilisateur.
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
| Débit de chaque machine, par sens | interfaces (`live.homelab`, `live.nas`, `live.clawhost.metrics`) | mesuré |
| Échanges Homelab ⇄ NAS ⇄ clawhost, par port | sockets hôte (`homelab_peers`, `nas_peers`) | mesuré |
| Débit de chaque conteneur du NAS et du homelab | `nas_containers`, `homelab_containers` (rx, tx) | mesuré |
| Avec qui parle un conteneur du NAS | `nas_conntrack` : nombre de connexions par pair et par port, sans octets | répartition **estimée** |
| Avec qui parle un conteneur du homelab | inconnu (seul le total du conteneur est connu) | non mesuré |
| Applications de clawhost | aucun débit par application | non mesuré |
| Débit Internet (`internet` ⇄ `box`) | pairs publics des serveurs + part publique des conteneurs du NAS | **estimé**, serveurs seulement |
| Appareil du réseau local : présence, filaire ou Wi-Fi, temps de réponse | `lan.py` (`slow.lan_inventory`) | mesuré |
| Appareil ⇄ services du NAS | part de connexions (`nas_conntrack`) + sockets hôte du NAS | estimé + mesuré |
| Requêtes DNS des appareils vers AdGuard | total du conteneur seulement, pas par appareil | total estimé |
| Latence et pertes vers routeur, NAS, clawhost, Internet | `live.latency` (toutes les 10 s) | mesuré |
| Capacité de la fibre | dernier test de débit (`slow.speedtest`) | mesuré, par sens |
| Destinations Internet (pays, organisation, conteneur) | `egress.py` : connexions, sans volumes | mesuré, serveurs seulement |

Historique déjà enregistré dans VictoriaMetrics (toutes les 15 s) : `infradash_flow_bytes{src,dst,proto}` (les deux sens
additionnés), `infradash_container_net_bytes{host="nas",container}` (rx + tx), `infradash_ping_ms{host}`,
`infradash_dns_ms`, test de débit. Il manque : le sens, les conteneurs du homelab sous le même nom, les pièces, les appareils,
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
│ Latence Internet  Homelab  NAS   clawhost                     │  Routeur ⇄ Internet  │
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
- **Liens** : des pistes au sol. Un lien se décompose en **brins**, un par protocole. **Épaisseur = débit** (échelle
  logarithmique, celle du schéma actuel), **couleur = protocole** (palette existante de l'app).
- **Paquets** : points lumineux qui parcourent les brins dans le sens réel de l'échange, d'autant plus nombreux que le
  débit est fort. Quand un lien est chargé, ils **ralentissent et s'entassent**, et la piste prend un halo orange puis rouge.
- **Application la plus bavarde** : une étiquette à son nom voyage avec ses paquets ; près de chaque serveur, jusqu'à
  quatre **barres lumineuses** donnent ses applications les plus bavardes (hauteur = débit).
- **Étiquettes** : sous chaque machine, son débit et sa charge processeur ; sous chaque pièce, « 3/4 présents » et son
  débit estimé. Sur un lien chargé, une pastille « delugevpn · 84 % chargé ».
- **Estimé** : piste en **tirets** et débit précédé de « **≈** ».
- **Survol** d'une machine : elle s'éclaire, le reste s'estompe, seuls ses liens restent vifs. Survol d'une ligne du
  panneau : seul le flux de cette application reste vif.
- **Bandeau de chiffres** incrusté : instant affiché (Direct ou l'heure), débit total, fibre utilisée, latence Internet
  (avec les pertes s'il y en a), appareils présents.

Seuils : un lien est **chargé au-delà de 60 %** de sa capacité, **saturé au-delà de 85 %** (constantes à un seul endroit).

### 5.2 Focus sur une machine

Le clic déclenche un zoom fondu (environ 0,75 s) : la machine passe en grand à gauche, ses pairs se rangent autour.

- Ses **applications** s'alignent en barres, de la plus bavarde à la moins bavarde (8 au plus), chacune reliée par son brin
  au pair avec lequel elle échange. Les pairs sont d'autres machines, Internet, ou des pièces.
- Cliquer un pair fait passer au focus de ce pair. `Échap` ou « ← Vue d'ensemble » revient en arrière.
- Le panneau latéral devient la fiche de la machine : tuiles (processeur, mémoire, température, conteneurs, débit total,
  charge du lien vers le routeur, temps de réponse, paquets perdus : seulement celles dont la donnée existe), liste de
  ses applications, pastilles « Parle avec » (cliquables), puis « **Aller plus loin** ».
- « Aller plus loin » mène vers les rubriques existantes : fiche de la machine (`#machines`), ses conteneurs
  (`#containers`), stockage et sauvegardes pour le NAS (`#storage`, `#backups`), vulnérabilités (`#vulns`), ports
  (`#ports`), planning (`#planning`) ; pour le routeur : réseau local (`#lan`) et réseau (`#network`) ; pour Internet :
  flux sortants (`#egress`). Un lien vers l'interface web d'un service n'est proposé que si son adresse est déjà connue
  de l'app (liens de la page Homepage, `slow.homepage_links`) ; aucune adresse nouvelle n'est écrite en dur.
- Ce que le focus ne sait pas dire est écrit : pour un conteneur du homelab, « destinataire non mesuré » ; pour clawhost,
  « applications non mesurées : seuls ses liens avec les autres serveurs sont visibles ».

### 5.3 Focus sur une pièce

- Chaque appareil est dessiné en grand dans son emplacement, relié au point d'accès de la pièce : allumé à la couleur du
  protocole quand il échange avec un serveur, estompé quand il est hors ligne.
- Étiquette par appareil : nom, filaire ou Wi-Fi, « au repos » ou débit « ≈ ».
- Un fil fantôme rappelle en permanence : « **direct vers Internet · non mesuré** ».
- Panneau : appareils présents, débit avec les serveurs (≈), filaire / Wi-Fi, temps de réponse moyen ; la note
  d'avertissement sur l'estimé ; la liste complète des appareils ; « Aller plus loin » vers « Réseau local » (`#lan`).
- Au-delà de 8 appareils, les objets dessinés se limitent aux présents les plus bavards et regroupent les appareils de
  même icône (« Prises ×3 ») ; la liste du panneau, elle, reste complète.

### 5.4 Calques

Deux boutons indépendants, éteints par défaut :
- **Latence** : chaque machine joignable par ping affiche son temps de réponse, coloré (vert, orange au-delà de 30 ms,
  rouge au-delà de 80 ms ou dès 1 % de pertes) ; les liens prennent la couleur de la latence de leur extrémité.
- **Destinations Internet** : autour du globe, une étiquette par pays (les cinq premiers) avec l'usage et le nombre de
  connexions, reliée au globe par un fil où circule un point. Données de `egress.py`. Disponible en direct seulement :
  en retour en arrière, le bouton est grisé avec la mention « en direct seulement ».

### 5.5 Frise des dernières 24 h

Une bande sous la scène :
- la **courbe du débit total** sur 24 h (un point toutes les 5 min), avec sous elle un **trait orange ou rouge** aux
  moments où un lien était chargé ou saturé ;
- des **repères** nommés sur ces moments (« Routeur ⇄ Internet · saturé · delugevpn »), calculés à partir de la fenêtre
  chargée ; les trois plus marquants servent aussi de raccourcis « Aller à » dans l'en-tête, avec « Maintenant » ;
- une **tête de lecture** qu'on fait glisser à la souris, au doigt ou aux flèches du clavier (un pas = 5 min) ;
- au survol, un trait vertical et une bulle : heure, débit, application dominante, lien chargé s'il y en a un ;
- « **Rejouer les 24 h** » (la journée défile en 40 s environ, bouton Pause) et « **Revenir au direct** ».

Quand l'instant affiché est dans le passé : toute la scène, le bandeau et le panneau montrent cet instant ; le cadre de
la scène passe au bleu d'accent, le bandeau affiche l'heure (« hier 21:30 »), le titre du panneau devient « à 21:30 hier ».
Le focus ouvert reste ouvert et se met à jour. Aucun doute possible entre passé et direct.

### 5.6 Panneau latéral (vue d'ensemble)

« Les plus bavardes » (six applications, avec trajet et protocole ; les lignes glissent quand le classement change),
« Liens les plus chargés » (trois liens, jauge, pourcentage de la capacité, application dominante), « Par protocole »
(barre empilée et pastilles). Ce panneau remplace la liste « Flux actifs » actuelle.

Une ligne de diagnostic s'ajoute quand la situation l'exige : si la latence Internet est dégradée alors que la fibre
vue des serveurs est peu utilisée, « Latence dégradée sans cause visible côté serveurs : un appareil utilise sans
doute la fibre en direct (non mesuré) ».

### 5.7 Téléphone, clavier, animations réduites

- Sous 980 px : scène, frise et panneau s'empilent. Sous 700 px : la scène garde une largeur lisible et se fait glisser au
  doigt ; frise, panneau et bouton retour restent calés sur l'écran ; le bandeau incrusté est masqué.
- Clavier : tout ce qui s'ouvre au clic sur le dessin s'ouvre aussi par un bouton du panneau (liste des machines et des
  pièces dans la vue d'ensemble, pastilles « Parle avec » dans un focus) ; `Échap` referme ; la frise se pilote aux flèches.
- « Réduire les animations » : moins de paquets, pas de glissement de la tête de lecture, pas de pulsation.
- Le dessin s'arrête quand la vue ou l'onglet est caché (mécanisme existant de `flows.js`).

### 5.8 États dégradés

- Machine injoignable : son objet est éteint et étiqueté « injoignable » ; ses liens sont dessinés au repos, sans chiffre.
- Aucune donnée (démarrage, session cloud) : le plateau s'affiche, sans paquets, avec « en attente de mesures ».
- Historique indisponible (VictoriaMetrics absent) : la frise affiche « historique indisponible » ; le direct fonctionne.
- Instant du passé sans enregistrement (avant la mise en service, ou trou de collecte) : la scène se fige, grisée, avec
  « rien d'enregistré à cette heure » ; la courbe est interrompue à cet endroit, jamais prolongée.

### 5.9 Écarts voulus entre la maquette et le produit

- Les raccourcis « Sauvegarde de 3 h » et « Pic d'hier soir » de la maquette deviennent les repères calculés du § 5.5.
- L'horloge de la maquette est fixe (16 h 10) ; le produit utilise l'heure réelle.
- La maquette montre un flux « openclaw » de clawhost vers Internet et des flux par appareil vers AdGuard : le produit ne
  les mesure pas et ne les dessine donc pas (§ 3).
- « Fibre utilisée » devient « **Fibre utilisée par les serveurs** », toujours précédée de « ≈ ».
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
- **Liens** : les mêmes paires de nœuds qu'aujourd'hui, les nœuds `lan` et `pc` étant remplacés par les îlots. Pour chaque
  lien : débit par sens, capacité si elle est connue, charge (débit ÷ capacité), drapeau « estimé », et ses **brins**.
- **Brins** : la part du lien par protocole. Le protocole vient du port, par la table existante `PORT_PROTO` (qu'on peut
  compléter : c'est une table de données), et des cas déjà présents dans le code ; un port inconnu donne « autre ».
  Répartition mesurée quand elle vient des sockets hôte (octets par port), estimée quand elle vient des parts de
  connexions d'un conteneur. Si aucune répartition n'est connue : un seul brin, au protocole dominant, comme aujourd'hui.
- **Applications** : pour chaque conteneur en marche du NAS et du homelab : débit par sens (mesuré) et, pour le NAS, ses
  pairs avec la part estimée de chacun (débit du conteneur × connexions vers ce pair ÷ connexions totales : la règle déjà
  utilisée pour les « clients du NAS »). Un conteneur qui n'a qu'un pair n'est pas marqué estimé.
- **Débit total** : somme des débits des interfaces des trois serveurs, moins leurs échanges mutuels, qui sinon seraient
  comptés deux fois (une fois sur chaque interface).
- **Capacités** : 1 Gb/s pour les liens filaires des serveurs (constante de configuration) ; pour la fibre, les débits
  descendant et montant du dernier test de débit, la charge étant la plus forte des deux. Sans test de débit récent :
  pas de pourcentage, seulement le débit. Pas de capacité pour les liens Tailscale.

### 6.2 Honnêteté des chiffres

Règle unique, appliquée partout (dessin, panneau, bulle, frise) : un chiffre porte « ≈ » et sa piste est en tirets dès
qu'une part de son calcul est estimée. Un total qui mélange mesuré et estimé est estimé. Ce qui n'est pas mesuré n'a pas de
chiffre : un libellé le dit.

### 6.3 Pièces et appareils

- Le registre des appareils (`data/devices.json`, `lan.py`) gagne un champ **`room`** (texte libre, 32 caractères au plus,
  nettoyé comme le nom). Il se saisit dans la fiche d'un appareil de « Réseau local », avec les pièces déjà saisies
  proposées. La route existante `POST /api/lan/device` l'accepte en plus des champs actuels. Ce texte n'est jamais passé
  à un shell : il est stocké, affiché échappé, et sert de clé de regroupement.
- **Îlot** = une pièce, ou, pour les appareils sans pièce, leur **famille** (les six familles existantes de `lan.py`).
  Les appareils déjà dessinés comme machines (les trois serveurs, le routeur, la VM Home Assistant) ne vont dans aucun îlot.
- Le **PC fixe** n'est plus un nœud à part ni une adresse écrite en dur dans `model.py` : c'est un appareil comme les
  autres, rangé dans sa pièce. (`derived.topology` garde son nœud `pc` tant que la carte d'accueil s'en sert.)
- **Six îlots au plus** sur le plateau : les pièces d'abord (ordre alphabétique), puis les familles ; au-delà, les
  moins peuplés fusionnent dans un îlot « Autres appareils ». L'ordre est stable d'un affichage à l'autre.
- Pour chaque appareil : nom, icône, filaire ou Wi-Fi, présent ou non, temps de réponse, et ses échanges avec les serveurs :
  services du NAS (part de connexions, estimé) et sockets hôte du NAS et du homelab (octets réels, mesuré). Aujourd'hui
  seuls les 8 appareils les plus actifs sont publiés (`clients`) : la carte des flux les couvre tous.
- Les icônes du registre (`ICONS`) déterminent l'objet dessiné ; une icône sans dessin dédié prend un boîtier neutre.

### 6.4 Enregistrement pour le retour en arrière

`vm.push` (toutes les 15 s, jamais en instance de test) écrit en plus, à partir de la carte des flux :

| Série | Étiquettes | Sert à |
|---|---|---|
| débit total | aucune | courbe de la frise |
| charge de chaque lien | lien | trait orange ou rouge, repères, halos |
| débit de chaque brin | lien, protocole, sens, estimé | pistes et paquets |
| débit de chaque application | machine, application, sens | barres, « les plus bavardes » |
| part d'une application vers un pair | machine, application, pair, protocole | brins du focus |
| débit d'un îlot, d'un appareil | îlot ou appareil, pair | pièces |
| présence d'un appareil, pertes d'un ping | appareil ; cible | pièces, calque latence |

L'étiquette d'un appareil est son adresse MAC (sa clé dans le registre) ; celle d'un îlot est son nom. Ces séries restent
dans VictoriaMetrics, sur le homelab : rien ne va au dépôt. Ordre de grandeur : quelques centaines de séries, négligeable.
Les séries existantes (`flow_bytes`, `container_net_bytes`, `ping_ms`) sont conservées telles quelles.

Lecture : une nouvelle fonction de `vm.py`, exposée par une route `GET`, renvoie la fenêtre de 24 h au pas de 5 min sous
une forme compacte (un axe de temps commun, un tableau de valeurs par série). Les requêtes sont **fixes dans le code** ;
le navigateur ne choisit que la plage, dans une liste fermée (24 h seulement dans cette version). La frise recharge sa
courbe toutes les 5 min en direct.

### 6.5 Ce qui n'est pas rejouable

- Tout ce qui précède la mise en service : seule la courbe peut remonter plus loin (reconstituée depuis `flow_bytes`
  si le constructeur le juge simple ; sinon elle commence à la mise en service). Le détail par application du NAS n'existe
  avant cette date qu'en « rx + tx confondus » : il n'est pas rejoué.
- Les destinations Internet (calque en direct seulement).
- Le nom, l'icône et la pièce d'un appareil sont ceux d'aujourd'hui : renommer un appareil renomme aussi son passé.

## 7. Découpage en lots

Un seul projet, livré en quatre lots dans cet ordre ; chacun est utilisable seul et validé sur le homelab avant le suivant.

1. **Circuit et focus machine, en direct.** Carte des flux côté serveur (sans les îlots) avec ses tests ; nouveau dessin
   de la vue d'ensemble ; focus machine ; panneau latéral ; **début de l'enregistrement** (§ 6.4, hors pièces), pour que
   la frise ait de la matière à son arrivée. Les modes « Galaxie NAS » et « Galaxie homelab » disparaissent ; le
   graphique temps réel et le tableau « Clients du NAS » restent en place sous la scène en attendant les lots 2 et 4.
2. **Pièces.** Champ `room` et sa saisie ; îlots ; focus pièce ; enregistrement des îlots et des appareils. Le mode
   « Réseau local » et le tableau « Clients du NAS » disparaissent.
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

- Le focus **remplace les galaxies** (NAS, homelab, réseau local). Les adresses `#flows/nas` et `#flows/homelab` ouvrent le
  focus correspondant, `#flows/lan` la vue d'ensemble ; `#flows/<nœud>` devient l'adresse de tout focus.
- **Ce qui disparaît de la vue** : les modes galaxie, les options « Débits » et « Turbo ×4 », la liste « Flux actifs »,
  le graphique temps réel (remplacé par la frise), le tableau « Clients du NAS » (remplacé par les pièces).
- La **carte d'accueil garde son schéma actuel** ; l'aligner sur le circuit serait une suite, pas cette version.
- Le **code de dessin de la maquette sert de base** (repris et nettoyé) ; ses données d'exemple et son horloge sont jetées.
- Six îlots au plus, puis « Autres appareils » ; huit objets au plus dans une pièce ouverte.
- Seuils : chargé à 60 %, saturé à 85 % ; latence orange à 30 ms, rouge à 80 ms ou 1 % de pertes.
- « Fibre utilisée **par les serveurs** », toujours avec « ≈ », et la ligne de diagnostic du § 5.6.
- Définition du débit total (§ 6.1) et capacité de la fibre tirée du test de débit.
- Calque « destinations Internet » en direct seulement ; frise limitée à 24 h.
- Repères de la frise calculés (liens chargés ou saturés), sans lien avec le journal ni avec les sauvegardes.
- Un **jeu de données d'exemple** écrit à la main, activable seulement par un paramètre d'adresse et affiché avec une
  pastille « données d'exemple » : il sert au contrôle visuel en session cloud, où les machines sont injoignables. Il ne
  se mélange jamais aux vraies données et ne touche ni au serveur ni à l'historique.
- `nf_conntrack_acct` reste hors périmètre : l'activer transformerait une bonne part de l'estimé en mesuré, mais c'est
  un réglage du NAS, donc une décision et une action de l'utilisateur.
- Tutoiement dans les libellés.

## 10. Laissé au constructeur

- Noms des fichiers, des fonctions, des séries VictoriaMetrics et de la route d'historique ; forme exacte de la carte
  des flux et du paquet d'historique.
- Agrégation au pas de 5 min (moyenne pour les débits ; le maximum est préférable pour la charge, pour ne pas lisser
  un pic court).
- Emplacements des six îlots et tracé de leurs pistes sur le plateau (la maquette en place quatre) ; à 1280 px de large,
  aucune étiquette ne doit en recouvrir une autre.
- Teintes des îlots : elles ne doivent pas se lire comme des couleurs de protocole (dans la maquette, deux sont proches).
- Dessin des appareils pour chaque icône du registre.
- Interpolation entre deux mesures du direct (3 s) et entre deux points du passé (5 min).
- Budget d'animation : fluide sur un portable ordinaire, nombre de paquets plafonné, résolution du canevas plafonnée.
- Suppression du code des galaxies quand plus rien ne l'utilise.

## 11. Vérifications

- **Sans réseau** : un nouveau `tools/test-*.py` exerce le calcul de la carte des flux sur des exemples écrits à la main
  (connexions, conteneurs, pairs, registre avec pièces) : répartition au prorata, drapeaux « estimé », pièce puis famille,
  fusion au-delà de six îlots, débit total sans double compte, charge avec et sans test de débit, appareils déjà dessinés
  comme machines exclus des îlots. Il s'ajoute à la commande de vérification de `CLAUDE.md`. Plus `py_compile` et
  `node --check` habituels.
- **Contrôle visuel en session cloud** : instance de test (`INFRADASH_STAGING=1`), jeu de données d'exemple, captures de
  la vue d'ensemble, d'un focus machine, d'un focus pièce, des calques, de la frise ; fenêtres de 1500, 800 et 420 px ;
  animations réduites ; aucune erreur dans la console. Sans le jeu d'exemple : l'état « en attente de mesures ».
- **Sur le homelab, par l'utilisateur**, après chaque lot : la vue en vrai, puis les `curl` des routes touchées
  (`/api/state` pour la carte des flux, la route d'historique, `POST /api/lan/device` avec et sans `X-InfraDash: 1`).

## 12. Documentation

Une section datée dans `README.md` par lot livré, à la forme habituelle : où le voir, mise en service progressive, ce
que la vue ne fait pas (trafic direct des appareils, paquets, estimé), vérifier après mise en service, retour arrière
(revenir au commit précédent ; les séries ajoutées à VictoriaMetrics peuvent rester, elles ne gênent rien).
