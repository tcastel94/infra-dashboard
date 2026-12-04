# Pilote, projet 3b : mises à jour des projets avec base de données — design

Date : 2026-12-04. Contexte : homelab perso (InfraDash). Suite de `2026-12-03-pilote-autonomie-design.md` (pilote, classe
`redemarrage`), `2026-12-03-pilote-maj-images-design.md` (classe `maj_images`) et `2026-12-03-pilote-maj-maison-design.md`
(classe `maj_maison`). Deuxième des trois familles du projet 3 (images maison, **bases de données**, puis `apt`).

## 1. Intention

Aujourd'hui, dès qu'un projet compose contient une base de données, le pilote s'écarte : la mise à jour reste à valider à la
main, sans archive et sans retour arrière (le code refuse le retour arrière dans ce cas, parce que remettre l'ancienne image
ne défait pas une migration). C'est le gros du parc (aura, tjm, ao-match, pegasus, homeos, faimilymeal, paperless…).

Le projet 3b donne à ces mises à jour un **vrai filet de données** : une archive à froid du projet prise la minute d'avant,
et une restauration automatique si la mise à jour échoue. Avec ce filet, le pilote peut les déposer de nuit, sous mandat,
comme les deux classes de mise à jour existantes.

Pourquoi maintenant : les classes `maj_images` et `maj_maison` ont posé la mécanique (nuit partagée, préavis, disjoncteur) ;
il ne manque que le filet propre aux données.

## 2. Buts, hors-buts, anti-buts

**Buts**
- Cas 1 — *application d'un projet qui a une base, la base n'étant pas touchée* : `pull` ou `build --pull` d'un service
  applicatif nommé, la base n'est ni recréée ni mise à jour.
- Cas 2 — *moteur de base en mise à jour mineure* : `pull` du service de la base, le fichier compose fixant la version
  majeure.
- Dans les deux cas : archive à froid avant, vérification de **tous** les conteneurs du projet après, restauration
  automatique complète en cas d'échec, sans rien supprimer.
- Le même filet sert quand tu valides toi-même la mise à jour dans l'app : la commande proposée contient l'archive.

**Hors-buts** (restent à la main)
- Version majeure d'un moteur (dump, volume vide, restauration) : jamais automatique.
- Mise à jour d'un projet entier sans service nommé (Immich : `pull` / `up -d` de tout le projet).
- Lots de plusieurs projets avec base dans un même créneau.
- Dumps logiques (`pg_dump`, `mysqldump`) et `docker exec`.
- Machine `homelab`, `apt` (projet 3c).
- Réécriture d'étiquette par `sed` (image épinglée sur une version exacte).

**Anti-buts** (ce qui ferait du projet un échec même s'il « marche »)
- Une restauration qui supprime ou écrase des données sans en garder la copie.
- Dire « restauré » ou « fait » sans relecture qui le confirme.
- Une mise à jour lancée alors que l'archive n'a pas été faite, ou ne couvre pas toutes les données du projet.
- Un moteur qui franchit une version majeure par un simple `pull`.
- Une base recréée par ricochet (`depends_on`) alors qu'elle n'était pas visée.

## 3. Contraintes

- Règles de `CLAUDE.md` : lecture seule par défaut, grammaire de `remedy.py` jamais assouplie sans accord explicite, pilote
  qui ne passe que par `agenda.approve(via="pilote")`, aucune route HTTP vers `remedy.execute_approved` / `undo_approved`,
  Telegram à phrases fixes, jamais de faux « corrigé », Python 3 standard, tout en français, README daté.
- **Accord explicite de l'utilisateur du 2026-12-04** (« le reste me va », après la liste ci-dessous), à inscrire dans
  `CLAUDE.md` à la réalisation :
  1. forme de grammaire `docker compose up -d --no-deps <service…>` (services nommés obligatoires avec `--no-deps`) ;
  2. forme de grammaire `docker compose start [service…]` (relance sans recréer) ;
  3. étapes de restauration **construites par le code**, hors grammaire, comme le retour arrière actuel : renommer un chemin
     archivé en `<chemin>.echec-<horodatage>`, extraire l'archive du créneau (`tar -xzf`) ;
  4. purge : suppression d'une archive **créée par le pilote** (nom à motif fixe), au-delà des 2 dernières par projet ;
  5. deux classes ajoutées à `pilot.CLASSES`.
  Rien d'autre n'est ajouté : ni `exec`, ni dump, ni `mv`/`rm`/`tar -x` dans la grammaire des commandes proposées.
- Session cloud : rien n'est validable ici sur les machines ; toute la validation fonctionnelle se fait sur le homelab.

## 4. Approches

**Filet de données**

| | Principe | Pour | Contre |
|---|---|---|---|
| **A. Archive à froid avant (retenue)** | `stop` du projet, `tar` vers `/mnt/user/backups`, mise à jour, relance | Copie cohérente, même geste pour tous les moteurs, datée de la minute d'avant ; `stop` et `tar` déjà dans la grammaire | Projet coupé pendant l'archive ; chaque archive pèse la taille du projet |
| B. Dump logique avant | `docker exec … pg_dump` | Pas de coupure, fichier petit | Ouvre `docker exec`, un cas par moteur, identifiants à gérer, ne couvre pas les fichiers de l'appli |
| C. Sauvegarde Appdata de la nuit | S'appuyer sur l'archive du plugin | Une seule commande nouvelle | Jusqu'à 26 h de retard, cohérence et contenu non prouvés |

Choix de l'utilisateur : **A**, pour les deux cas.

**En cas d'échec**

| | Principe | Pour | Contre |
|---|---|---|---|
| **1. Restauration automatique complète (retenue)** | Arrêt, mise de côté des données abîmées par renommage, extraction de l'archive, ancienne image, relance | Service rétabli sans intervention | Premier geste automatique sur des dossiers de données |
| 2. Arrêt et restauration à la main | Projet laissé arrêté, archive et commandes affichées | Aucun geste automatique sur les données | Service coupé jusqu'à intervention |
| 3. Ancienne image seulement | Retour arrière actuel | Déjà codé | Faux filet après une migration de schéma |

Choix de l'utilisateur : **1**.

## 5. Design

### 5.1 Deux classes, deux mandats

| | `maj_avec_base` (cas 1) | `maj_moteur` (cas 2) |
|---|---|---|
| Libellé | Mise à jour d'une application avec base de données | Mise à jour mineure d'un moteur de base de données |
| Ce qui est recréé | le ou les services applicatifs nommés | le service du moteur, seul |
| Machine | NAS | NAS |

Chaque classe a son mandat, son mode (ombre, préavis, autonome), son disjoncteur et ses compteurs. Signer l'une ne vaut pas
pour l'autre : la première peut être en service pendant que la seconde reste en ombre. Les quatre classes de mise à jour
partagent l'unique dépôt de la nuit ; dans un même passage, l'ordre est du moins risqué au plus risqué : `maj_images`,
`maj_maison`, `maj_avec_base`, `maj_moteur`. Les règles du partage (une classe en ombre ne prend jamais la nuit, premier
retenu premier servi) sont celles du projet 3a, inchangées.

### 5.2 La commande proposée change pour tout projet avec base

`vulns.py` produit aujourd'hui, pour un service d'un projet avec base, `cd D && docker compose pull S && docker compose up
-d S`. Il produira à la place une séquence complète, **pour le pilote comme pour une validation à la main** :

- cas 1 : `cd D` · `docker compose pull S` (ou `build --pull S`) · `docker compose stop` · `tar -czf <archive> …` ·
  `docker compose start <autres services>` · `docker compose up -d --no-deps S`
- cas 2 : `cd D` · `docker compose pull B` · `docker compose stop` · `tar -czf <archive> …` ·
  `docker compose up -d --no-deps B` · `docker compose start <autres services>`

Pourquoi cet ordre :
- le téléchargement (ou la construction) passe **en premier, projet en marche** : il ne modifie rien, et une panne de
  réseau ou de registre s'arrête là, sans coupure ni restauration ;
- `stop` sans service arrête tout le projet (copie cohérente) ;
- `start` relance des conteneurs existants **sans jamais en recréer** : la base du cas 1 repart telle quelle ;
- `up -d --no-deps S` ne recrée que le service nommé, sans toucher à ses dépendances.

`<autres services>` est la liste nommée des services du projet **dont le conteneur tournait** au moment où la commande est
construite, hors service mis à jour. Un service arrêté exprès, ou une tâche ponctuelle déjà terminée (migration,
initialisation), n'est ni relancé ni attendu à la vérification.

**L'archive** couvre le dossier du projet et **tous les montages en écriture de tous les conteneurs du projet** situés hors
de ce dossier. C'est plus large que l'archive existante de `vulns._backup_cmd`, qui ne regarde qu'un conteneur : la collecte
des montages doit être étendue au projet entier et garder le **type** de montage (dossier ou volume Docker), ce qu'elle
jette aujourd'hui. Un même dossier vu sous `/mnt/user/…` et `/mnt/cache/…` n'est archivé et renommé qu'une fois.

**Nom de l'archive** : il doit rester le même entre la validation (le soir) et l'exécution (la nuit), sinon l'empreinte qui
scelle le créneau ne correspond plus et le créneau tombe en « périmé ». Le motif actuel `$(date +%F)` a déjà ce défaut au
passage de minuit. Exigences : nom stable au sens de l'empreinte, unique par créneau, à motif fixe reconnaissable
(`<projet>-pilote-…tar.gz`), connu de la restauration et de la purge. La façon de l'obtenir est laissée à qui construit.

**Une archive n'est tenue pour faite** que si la commande `tar` s'est terminée d'elle-même avec succès **et** qu'un contrôle
d'intégrité en lecture seule de l'archive passe (étape construite par le code). Un délai dépassé n'est pas un échec propre :
le `tar` peut encore tourner sur le NAS ; l'état est alors « à confirmer » et plus aucune étape automatique n'est lancée.

**Exécution seulement par un créneau de l'agenda.** Aujourd'hui une commande du plan de correction peut aussi être lancée
directement (phrase secrète, sans agenda) : ce chemin s'arrête à la première erreur et n'a aucune restauration. Pour une
commande avec archive il est donc **refusé**, avec un texte qui renvoie à la planification d'un créneau.

**Deux mises à jour dans le même projet** (l'appli et son moteur le même jour) : une seule commande combinée est proposée,
avec la même archive ; elle n'entre dans aucune des deux classes et reste à valider à la main.

**Plus de lots pour les projets avec base** : `maint.py` regroupe aujourd'hui les mises à jour de bases en lots de plusieurs
projets. Chaque projet avec base devient un élément à part (une archive, une restauration, un créneau), sinon presque rien
n'entrerait dans les classes.

Cette séquence n'est produite que si le projet est **archivable** (§ 5.3, conditions 5 à 7). Sinon la commande actuelle est
gardée, l'élément reste hors classe et à valider à la main, comme aujourd'hui.

### 5.3 Ce qui entre dans les classes

Conditions communes :
1. Machine NAS ; élément proposé par `maint.py`, `auto` vrai ; **une seule action, une seule commande** (pas de lot).
2. Commande exactement de la forme du § 5.2 pour la classe ; rien d'autre (`sed`, `docker pull`, `rm`, `sleep`, `logs`…).
   La liste `<autres services>` correspond aux conteneurs du projet relevés en marche.
3. Services nommés ; pas de projet retiré.
4. Le projet contient une base, **relue** (relevé des conteneurs du même projet compose, motif large `maint._DB_RX`). Un
   projet sans base relève des classes existantes ; un projet illisible n'entre nulle part.
5. **Tout** montage en écriture de **tout** conteneur du projet est un dossier monté (bind) sous `/mnt/user/appdata/` ou
   `/mnt/cache/appdata/`. Un volume Docker nommé ou anonyme, ou un chemin ailleurs, met le projet hors classe : l'archive
   ne le couvrirait pas.
6. Taille du projet (dossier + montages archivés) connue et sous le plafond (§ 5.5).
7. Aucun chemin archivé n'est monté par un conteneur **hors du projet**, n'est le parent du dossier d'un autre projet, ni
   une racine d'`appdata` : le renommer à la restauration casserait un service étranger au créneau.

Propres au cas 1 (`maj_avec_base`) :
8. Aucun des services visés n'est lui-même une base (motif large).

Propres au cas 2 (`maj_moteur`) :
9. Le service visé est le moteur, un seul service.
10. Le moteur est dans la liste admise et l'étiquette du fichier compose **fixe ce que ce moteur appelle une majeure** :

| Moteur | Étiquette exigée | Exemples admis | Refusés |
|---|---|---|---|
| postgres | premier nombre | `16`, `16-alpine` | `latest`, `alpine`, `16.4` (épinglée : passe par `sed`) |
| redis, valkey | premier nombre | `7`, `8-alpine` | `latest` |
| mariadb, mysql, mongo | deux nombres | `10.11`, `8.0`, `7.0` | `10`, `latest`, `lts` |

   Tout autre moteur (timescale, pgvector, influx, etc.) : hors classe.
11. Le conteneur du moteur déclare un contrôle de santé (`healthcheck`). Sans lui, rien ne dit que la base est revenue
    utilisable : hors classe.

### 5.4 Prérequis : lire vraiment la santé des conteneurs

Constat vérifié dans le code : la santé d'un conteneur du NAS (`health`) est lue dans une clé `HealthStatus` de `docker ps`
qui n'existe pas (la santé n'y apparaît que dans le texte d'état, « Up 2 hours (healthy) »), et le champ prévu dans
`docker inspect` est laissé vide dans la chaîne de collecte (`nas.py`). `health` est donc **toujours vide** sur le NAS :
aucun conteneur n'y est jamais vu « unhealthy ». Cela touche déjà la classe `redemarrage` (elle ne propose rien sur le NAS)
et la vérification d'après lancement de toutes les classes (un conteneur « unhealthy » passe pour bon).

Le projet 3b corrige la collecte en tête de plan (le champ vide de l'`inspect` reçoit l'état de santé ; chaîne fixe, lecture
seule) : toute sa détection d'échec en dépend. La commande du § 7 permet de le constater sur le homelab.

**Effet de bord à décider** (question posée à l'utilisateur) : le jour où la correction arrive, des conteneurs « unhealthy »
de longue date deviennent visibles d'un coup — alertes, propositions de redémarrage, et redémarrages automatiques si la
classe `redemarrage` est en mode autonome.

### 5.5 Décision du soir

Règles communes aux classes de mise à jour, inchangées (plage 20 h – 23 h, créneau de nuit, nuit non prise, machine libre,
sauvegarde Appdata de moins de 26 h, parité au repos, pas de panne de masse, conteneurs du projet relevés en marche et
sains, retenue, 3 nuits). La règle « projet sans base » est inversée pour ces deux classes : le projet **doit** avoir une
base relue.

Règles propres, toutes à échec fermé (valeur absente, illisible ou trop ancienne → « attendre ») :
- **Taille du projet** : relevée depuis moins de 26 h, au plus **10 Gio**. Au-delà, l'archive et la restauration ne
  tiennent pas dans la nuit : « écarter ».
- **Espace libre sur `/mnt/user/backups`** : au moins 3 fois la taille du projet, et au moins 20 Gio.
- **Espace libre sur le volume d'`appdata`** : au moins 2 fois la taille du projet (la restauration garde les données
  abîmées à côté des données restaurées).
- **Durée au pire** : somme des délais maximaux de chaque étape, **restauration comprise**, fin avant 8 h.
- Cas 2 seulement : espace Docker libre, comme `maj_maison`.

Le relevé des tailles est une collecte nouvelle, en lecture seule (taille des dossiers des projets compose connus du
relevé), peu fréquente. Les plafonds ci-dessus sont des valeurs de départ, à ajuster quand les tailles réelles seront
connues (§ 7).

### 5.6 Exécution par l'agenda

Avant tout lancement, pour ces deux classes, la préparation doit établir, sinon « reporté » sans rien lancer :
- le projet contient bien une base et est archivable (conditions 5 et 7 relues sur la machine) ;
- cas 2 : l'étiquette lue dans le fichier compose est toujours admise (condition 10) ;
- la taille et les espaces libres relus tiennent toujours ;
- la restauration peut être construite (image d'avant relevée pour chaque service recréé, chemins archivés connus).

Pendant le déroulé :
- un échec du téléchargement ou de la construction (avant `stop`) : rien n'a été modifié, `échec` sans coupure ;
- un échec entre `stop` et la fin de l'archive : la suite n'est pas lancée, les services qui tournaient sont relancés tels
  quels (`start`) et le créneau finit en `échec` « rien n'a été modifié » — après relecture, sinon « à confirmer » ;
- la restauration complète (§ 5.7) ne se déclenche qu'**après une archive tenue pour faite** (§ 5.2) ;
- la règle actuelle « une commande qui contient un `tar` n'a pas de retour arrière automatique » ne vaut plus pour une
  archive de cette forme : c'est elle qui rend la restauration possible.

### 5.7 Vérification et restauration

**Vérification** : après la dernière étape, **tous** les conteneurs du projet qui tournaient avant sont relus (pas
seulement ceux visés). Chacun doit tourner, sans redémarrage en boucle ; un conteneur qui déclare un contrôle de santé doit être exactement `healthy`
dans un délai borné (`starting` ne suffit pas). Relevé absent ou trop vieux : « à confirmer », jamais « fait ».

**Restauration** (échec d'une étape après l'archive, ou vérification mauvaise), étapes construites par le code à partir de
ce que le créneau a lui-même relevé et créé :
1. `docker compose stop` du projet ;
2. chaque chemin archivé est renommé en `<chemin>.echec-<horodatage>` (rien n'est supprimé) ;
3. l'archive du créneau est extraite à la place ;
4. l'image d'avant est remise sur son étiquette pour chaque service recréé ;
5. `docker compose up -d --no-deps` des services recréés, puis `docker compose start` des autres services qui tournaient ;
6. nouvelle vérification de tous les conteneurs du projet.

Issues possibles, et seulement celles-ci :
- vérification bonne → `fait` ;
- restauration complète et relue bonne → `échec`, « restauré dans l'état d'avant » ;
- restauration incomplète, ou non confirmée par la relecture → « à confirmer », plus aucune étape automatique, le projet
  est laissé dans l'état atteint, événement critique.

Les dossiers `.echec-…` ne sont jamais supprimés par le pilote : c'est à toi de les regarder puis de les effacer. Le rapport
du matin et la carte les signalent tant qu'ils existent.

### 5.8 Suites, mandat, purge

- Tout échec après l'archive, même restauré, **déclenche le disjoncteur de la classe** (retour en ombre, mandat effacé) et
  retient l'action 30 jours : une mise à jour qui a cassé une fois ne se retente pas seule.
- Mandat propre à chaque classe (phrase secrète, 90 jours), 14 jours d'ombre, préavis de 3 h, opposition 7 jours. Avant de
  signer : **2 réussites manuelles** de la même forme (avec archive) dans la classe.
- Purge : après un créneau `fait`, le pilote ne garde que les **2 archives les plus récentes** de ce projet parmi celles
  qu'il a créées (motif de nom exact) et supprime les plus anciennes. Il ne touche à aucun autre fichier de
  `/mnt/user/backups`.
- Cohabitation : pendant un créneau de ces classes et 30 min après, `redemarrage` attend pour les conteneurs du projet.

### 5.9 Ce que tu vois

- Carte « Pilote » : deux classes de plus ; faits d'une décision : taille du projet, espace libre des sauvegardes, espace
  libre d'`appdata`, fin au pire. Rappel sous les boutons de signature : « Le projet entier est arrêté pendant l'archive.
  En cas d'échec, les données d'avant sont remises et les données abîmées gardées à côté, à effacer à la main. »
- Rapport du matin et Telegram : phrases fixes (« mise à jour avec base faite », « restaurée dans l'état d'avant »,
  « à confirmer »), sans version, image, chemin ni commande. Le chemin de l'archive et des dossiers `.echec-…` n'apparaît
  que dans l'app.

## 6. Limites connues

- **Coupure** : tout le projet est arrêté le temps de l'archive, puis de nouveau en cas de restauration.
- **Arrêt des bases** : `docker compose stop` laisse à chaque conteneur son délai d'arrêt (10 s par défaut) avant de le
  tuer. Une grosse base tuée en cours d'arrêt donne une copie « comme après une coupure de courant » : récupérable par le
  moteur, mais pas propre (question posée à l'utilisateur : délai d'arrêt allongé).
- **Base d'un autre projet compose** : une appli du projet A qui utilise la base du projet B n'est pas reconnue comme
  « avec base » ; elle reste aux classes existantes, sans archive. Limite déjà présente, non levée ici.
- **Volumes Docker nommés** : projet hors classe, à la main.
- **Échec silencieux** : une migration qui « réussit » mais abîme les données n'est pas détectée ; les 2 dernières
  archives du pilote et la sauvegarde Appdata restent les seuls recours.
- **Pas de contrôle de santé** (cas 1) : sans `healthcheck`, « fait » veut dire « tourne et ne redémarre pas », pas
  « répond ».
- **Données écrites entre l'archive et l'échec** : perdues à la restauration (le projet était arrêté ou en cours de mise à
  jour : quelques minutes), mais gardées dans le dossier `.echec-…`.
- **Place** : chaque nuit consomme une archive ; un échec consomme en plus une copie des données sur `appdata`.

## 7. Mise en service

1. Sur le homelab, avant de coder la suite : confirmer le constat du § 5.4 et relever les tailles réelles.
   ```bash
   ssh root@192.168.2.3 "docker ps --format '{{json .}}' | head -n 2"
   ```
   ```bash
   ssh root@192.168.2.3 "du -sh /mnt/user/appdata/* 2>/dev/null | sort -h | tail -n 25; df -h /mnt/user/backups"
   ```
2. Après fusion : les deux classes naissent en ombre. Valider à la main 2 mises à jour par classe (la commande contient
   maintenant l'archive) et **essayer une fois la restauration** sur un projet sans importance.
3. Ombre 14 jours, puis préavis, puis autonome ; `maj_avec_base` d'abord, `maj_moteur` quand tu le décides.

## 8. Laissé à qui construit

- Factorisation des quatre classes de mise à jour par réglages de `CLASSES` (pas de bloc copié).
- Où et à quelle fréquence se fait le relevé des tailles ; noms des champs.
- Construction exacte des étapes de restauration dans `remedy.py` (à côté de `undo_steps`), délais maximaux des étapes
  nouvelles.
- Libellés exacts de l'interface et des phrases fixes, dans les bornes du § 5.9.
- Découpage en tâches ; il est probable que le plan sépare (a) santé et tailles, (b) grammaire et commande proposée,
  (c) restauration, (d) classes et décision, (e) suites, messages, carte, documentation.

## 9. Choix faits par Claude (à relire)

1. Deux classes plutôt qu'une, pour deux mandats séparés.
2. La séquence avec archive remplace la commande proposée **aussi pour la validation à la main**.
3. Une seule action par créneau, pas de lot.
4. Cas 2 : liste de moteurs admis et règle d'étiquette par moteur (§ 5.3, condition 10) ; `healthcheck` exigé.
5. Volumes Docker nommés : hors classe plutôt qu'archivés autrement.
6. Plafonds de départ : 10 Gio par projet, 3 × la taille et 20 Gio libres sur les sauvegardes, 2 × la taille sur `appdata`.
7. Tout échec après l'archive, même restauré, déclenche le disjoncteur et retient l'action 30 jours.
8. Les dossiers `.echec-…` ne sont jamais purgés par le pilote.
9. Correction de la lecture de la santé incluse dans ce projet, parce que sa détection d'échec en dépend.
10. Téléchargement ou construction **avant** l'arrêt du projet ; restauration complète seulement après une archive faite.
11. `start` limité aux services qui tournaient ; les tâches ponctuelles et services arrêtés ne sont ni relancés ni attendus.
12. Exécution directe (hors agenda) refusée pour une commande avec archive.
13. Plus de lots pour les projets avec base : un élément par projet.
14. Appli et moteur à mettre à jour le même jour : commande combinée, à la main, hors des deux classes.
15. Archive contrôlée (fin propre de `tar` + intégrité) avant toute modification ; délai dépassé = « à confirmer ».
16. Un chemin archivé partagé avec un autre projet met le projet hors classe.
