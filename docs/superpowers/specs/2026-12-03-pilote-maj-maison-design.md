# Pilote — projet 3a : reconstruction des images maison

Date : 2026-12-03. Contexte : homelab perso (InfraDash). Statut : design à valider par l'utilisateur ; aucun code écrit.
Suite de `2026-12-03-pilote-maj-images-design.md` (projet 2, fusionné dans `main`), dont toute la mécanique du soir est
reprise. Première des trois familles du projet 3 (images maison, puis bases de données, puis `apt`).

## 1. Intention

Le pilote sait redémarrer un conteneur `unhealthy` (classe `redemarrage`) et mettre à jour une image téléchargée hors base
de données (classe `maj_images`). Il refuse encore les **images maison** : celles que le NAS construit lui-même à partir
d'un `Dockerfile` (genre `nas-custom` du plan). Leur mise à jour ne télécharge pas une nouvelle version de l'application :
elle **reconstruit la même application sur une image de base à jour** (`docker compose build --pull <service>` puis
`up -d <service>`), pour corriger une faille du système ou du langage embarqué.

Le filet existe déjà : avant de lancer, l'agenda relève l'identifiant de l'image en service ; en cas d'échec il remet
l'étiquette sur cette ancienne image et recrée le service. Il manque seulement celui qui dit « oui » : une **troisième
classe du pilote**, `maj_maison`. Analogie : un troisième changement standard pré-approuvé en CAB, avec sa fiche à lui.

## 2. Buts, non-buts, anti-buts

**Buts**
- Une reconstruction d'image maison du NAS, proposée par le plan, est exécutée seule dans un créneau calme de la nuit,
  vérifiée, et défaite par l'agenda en cas d'échec.
- **Un seul dépôt de mise à jour par nuit, toutes classes confondues** (`maj_images` et `maj_maison` se partagent la
  nuit). Décision de l'utilisateur : un seul changement à démêler au matin.
- La classe est indépendante : mandat, mode, 14 jours d'ombre, disjoncteur et compteurs à elle. Un échec de reconstruction
  ne coupe ni les redémarrages ni les mises à jour d'images téléchargées, et inversement.
- Tout ce que `maj_images` a appris reste vrai ici : décision le soir, préavis de 3 h, dépôt à l'heure annoncée, contenu
  du dépôt identique à celui décidé, retenue de 30 jours, abandon après 3 nuits, messages sans version ni commande.

**Non-buts (ce projet)**
- Mise à jour d'une base de données, `apt`, homelab, clawhost, Unraid OS : hors classe (suite du projet 3).
- Pas de nouvelle commande dans la grammaire de `remedy.py`, pas de changement à `maint.py` ni à `vulns.py`.
- Pas de reconstruction « parce qu'une image de base plus récente existe » : le périmètre reste celui du plan (une faille
  corrigée, calculée par `vulns.py`).
- Pas de refonte du pilote : pas de généralisation au-delà de ce que deux classes de mise à jour demandent.

**Anti-buts (ce serait un échec même si ça marche)**
- Une reconstruction qui remplit le disque Docker du NAS et fait tomber les autres conteneurs.
- Le conteneur d'une base de données recréé parce qu'il était dans le même projet.
- Deux mises à jour la même nuit, une par classe.
- Un mandat `maj_images` déjà signé qui se mettrait à couvrir des reconstructions.
- Une reconstruction ratée présentée comme « faite », ou un retour arrière non vérifié présenté comme réussi.

## 3. Contraintes

- Règles du projet (`CLAUDE.md`) inchangées : le pilote n'agit que sur un élément proposé par `maint.py`, ne passe que par
  `agenda.approve(via="pilote")`, n'appelle jamais `remedy` pour exécuter ; `via` et `actions` ne passent par aucune route
  HTTP ; un mandat ne se signe et un arrêt ne se lève que dans l'app ; Telegram sans adresse, commande, version ni détail
  de faille ; jamais de faux « corrigé » ; une instance de test ne dépose rien.
- **Ajouter une classe à `pilot.CLASSES` demande l'accord explicite de l'utilisateur** : donné le 2026-12-03 pour
  `maj_maison` (ce document). `CLAUDE.md` et le README le consignent.
- Python 3 standard, sans dépendance ; code, interface et doc en français.
- Comportement et textes des classes `redemarrage` et `maj_images` inchangés, hors ce que le partage de la nuit impose (§ 5.4).

## 4. Approches envisagées

1. **Élargir `maj_images`** aux reconstructions. Le plus court. Écarté : un mandat déjà signé couvrirait autre chose que ce
   qui a été signé, et un échec de reconstruction couperait aussi les mises à jour simples.
2. **Nouvelle classe `maj_maison`, nuit partagée** (retenue par l'utilisateur) : même mécanique du soir, mandat, ombre et
   disjoncteur à elle, un seul dépôt de mise à jour par nuit au total.
3. **Nouvelle classe avec son propre dépôt par nuit.** Plus de débit, mais deux changements la même nuit. Écarté.

## 5. Fonctionnement

### 5.1 Vue d'ensemble

Rien ne change dans la chaîne : `vulns.py` calcule l'action, `maint.py` la propose (seule, genre `nas-custom`, ou en lot
`lot:nas:build:N`), le pilote décide le soir, dépose un créneau dans l'agenda, et l'agenda prépare, lance, vérifie et
défait. Le pilote gagne une classe et une règle de partage de la nuit ; l'agenda étend à cette classe ses deux contrôles
aujourd'hui réservés à `maj_images` (dépôt seulement à une heure proposée ; pas de lancement sans retour arrière).

Toutes les images maison n'y entrent pas. Selon ce qu'il y a à corriger, `vulns.py` produit une reconstruction pure
(`build --pull` puis `up`) ou une suite plus lourde (changement de l'image de base par `sed`, `pull`, `rm`). **Seule la
reconstruction pure entre dans la classe** ; le reste se valide à la main.

### 5.2 La classe `maj_maison` : ce qui en fait partie

Un élément du plan entre dans la classe si **toutes** ces conditions sont vraies (lues sur l'élément et ses actions, sans
contacter de machine) :

1. Machine : le NAS seulement.
2. Genre : `nas-custom`, ou lot `lot:nas:build:N` dont **chaque** action est de genre `nas-custom`.
3. `auto` vrai. `remote_ok` n'est pas exigé : `maint.py` ne le rend vrai, pour une image maison, que si la priorité est
   haute, ce qui ne dit rien de la sûreté de l'action. Ce qui tient lieu de garde, ce sont les conditions 4 à 9.
4. Aucune trace de base de données dans l'élément ni dans ses actions (motif `maint._DB_RX` sur titre, image, conteneurs,
   composant, commandes) : on ne reconstruit pas une image de base de données, même maison.
5. Étapes `cd`, `build` et `up` seulement, telles que `remedy.parse` les lit. `build` est toujours `build --pull` (seule
   forme admise par la grammaire). Aucun `pull`, `sed`, `rm`, `tar`.
6. Services nommés pour chaque `build` et chaque `up` (jamais « tout le projet »). Dans une même commande, le `up` suit un
   `build` du même dossier et tout service reconstruit est relancé (`up` ⊇ `build` : deux services peuvent partager une
   image, construite une fois). Une commande sans `build` n'entre pas dans la classe.
7. Pas de projet retiré (mêmes contrôles que `maj_images`).
8. Au plus 5 commandes à lancer (limite des lots existante), et deux commandes d'un même lot ne reconstruisent pas la même
   image (sinon le retour arrière de la seconde relèverait une image déjà changée) : élément écarté.
9. **Projet compose sans base de données**, comme `maj_images` : contrôlé à la décision par le relevé du NAS (aucun
   conteneur du même projet reconnu par `maint._DB_RX` ; cible introuvable ou relevé absent → écarter), et à l'exécution
   par « pas de lancement sans retour arrière automatique possible » (créneau « reporté » sinon).

**Pourquoi le point 9, alors que le retour arrière d'une reconstruction est permis dans un projet avec base** (décision
du 2026-11-23) : `docker compose up -d <service>` s'occupe aussi des services dont il dépend (`depends_on`) et les recrée
si leur définition dans le fichier compose ne correspond plus au conteneur en marche (par exemple une version de base
changée dans le fichier mais jamais appliquée). La grammaire n'a pas l'option `--no-deps` qui l'empêcherait, et aucun des
deux contrôles ne regarde les dépendances. Tant que cette option n'existe pas, un projet avec base reste à la main. Elle
sera proposée avec la famille « bases de données » (projet 3b), qui demandera de toute façon ton accord pour de nouvelles
commandes.

### 5.3 Quand le pilote décide

Comme `maj_images` : de 20 h à 23 h, pour la nuit qui vient, premier créneau proposé entre 0 h et 6 h et avant 8 h,
préavis de 3 h, dépôt à l'heure annoncée, au moins 30 min avant le créneau, opposition tenue 7 jours.

### 5.4 Partage de la nuit entre les deux classes de mise à jour

- La nuit commune n'est prise que par une classe qui **peut déposer** (mode effectif préavis ou autonome) : dès qu'elle a
  retenu un élément pour la soirée, ou déposé un créneau. L'écriture d'intention de la soirée porte la classe, et le
  contrôle par l'agenda (« un créneau de mise à jour du pilote créé cette nuit, même annulé ») vaut pour les deux classes.
- Une classe en **ombre** ne prend jamais la nuit commune : elle tient son journal « aurait lancé » de son côté (un élément
  par soir, comme aujourd'hui) et ne bloque pas l'autre. Sinon `maj_images` en ombre empêcherait chaque soir une
  `maj_maison` signée.
- **Premier retenu, premier servi** : la classe qui a retenu la soirée la garde, même si l'autre trouve un candidat plus
  tard. Pas de délogement (un préavis déjà parti resterait sans suite). Quand les deux ont un candidat au même passage,
  `maj_images` passe d'abord : une image téléchargée corrige en général la faille la plus directe, en moins de temps.
- Conséquence assumée : tant que `maj_images` (en préavis ou autonome) a un candidat chaque soir, `maj_maison` attend. Le
  journal et la carte le disent (« nuit déjà prise par une autre mise à jour »).
- Une soirée libérée (opposition, abandon, arrêt d'urgence) l'est pour les deux classes ; une soirée déposée ne l'est jamais.
- La classe `redemarrage` attend 30 min après un créneau `maj_maison` sur les conteneurs concernés, et pendant qu'il est
  en cours, comme pour `maj_images`.

### 5.5 Décision (fonction pure, par classe)

`decide` garde son tronc commun. Les règles de `maj_maison` sont celles de `maj_images` (plage horaire, créneau de nuit,
nuit déjà prise, sauvegarde Appdata de moins de 26 h, parité, relevé de santé de moins de 150 s, cibles en marche et non
`unhealthy`, machine occupée cette nuit, retenue, nuits sans lancement), avec trois différences :

- **espace libre du disque Docker du NAS** (déjà relevé toutes les 5 min par le collecteur du NAS : entrée dont le point
  de montage est `/var/lib/docker`) : moins de 10 Gio libres, entrée absente, ou relevé de plus de 15 min → attendre. Une
  reconstruction garde l'ancienne image (c'est le filet) en plus de la nouvelle et des couches intermédiaires. Si Docker
  est configuré en dossier plutôt qu'en `docker.img`, l'entrée n'existe pas et la classe attend toujours : c'est dit
  dans le README, et vu dès le journal d'ombre ;
- **durée au pire** : le plan annonce 16 min par reconstruction, mais l'agenda en accorde jusqu'à 50 (40 de `build`, 10 de
  `up`). Le pilote compte 50 min par commande : si le créneau, ainsi allongé, ne finit pas avant 8 h → attendre. Un lot de
  5 doit donc commencer avant 3 h 50.

Le contrôle d'espace a lieu le soir, pour un lancement quelques heures plus tard. À l'exécution, la préparation existante
vérifie de nouveau l'espace Docker ; pour cette classe, un espace jugé insuffisant par cette vérification empêche le
lancement (créneau « reporté »), sans toucher à la grammaire de `remedy.py`.

Toute entrée absente, mal typée ou douteuse : jamais « lancer ».

### 5.6 Exécution et vérification

Celles de l'agenda. Un `build` qui échoue laisse l'ancien conteneur en marche, mais peut avoir déjà déplacé l'étiquette
d'une image (quand il construit plusieurs services) : pour cette classe, **un échec dès l'étape `build` compte comme un
échec après lancement** (état à confirmer, jamais « rien n'a changé »). Un `up` qui échoue ou une vérification mauvaise
déclenche le retour arrière existant (étiquette remise sur l'image d'avant, service recréé), puis une relecture. Le
retour arrière suppose que l'ancienne image existe encore : rien dans InfraDash ne nettoie les images.

### 5.7 Après le résultat

Comme `maj_images`, pour la classe `maj_maison` seule : `fait` compté ; `échec` lancé ou `à confirmer` → disjonction de
`maj_maison` et retenue de 30 jours de chaque action ; `reporté`, `périmé`, `échec` sans lancement → une nuit sans
lancement de plus, abandon « à traiter à la main » à la troisième ; `annulé`, `simulé` → rien. Les retenues sont communes
(une action retenue l'est quelle que soit la classe) et se lèvent dans la carte.

### 5.8 Mandat, modes, arrêt d'urgence

Identiques : mandat propre signé avec la phrase secrète (90 jours), ombre 14 jours comptés à partir du premier chargement
du code, 2 réussites manuelles de la classe avant de pouvoir signer (ne compte qu'une exécution qui contient une étape
`build`), préavis puis autonome ; l'arrêt d'urgence est global.
Un mandat `maj_images` ne vaut pas pour `maj_maison`, et inversement.

### 5.9 Ce que l'utilisateur voit

- Carte « Pilote » : une troisième classe, « Reconstruction d'images maison (NAS) », avec la même ligne « Cette nuit »,
  les faits de la décision (dont l'espace Docker libre et la fin au pire du créneau), et un rappel fixe sous les boutons
  de signature (§ 6).
- Rapport du matin et Telegram : mêmes phrases fixes que `maj_images`, avec le mot « reconstruction ». Le titre passe par
  la même coupe (ni version ni tag).
- `/pilote` : une ligne par classe.

## 6. Limite connue, à dire noir sur blanc dans le README et sur la carte

- Le retour arrière remet **l'image d'avant**, pas les données : si l'application reconstruite a écrit dans sa base ou ses
  fichiers quelque chose que l'ancienne image ne relit pas, le seul recours est la sauvegarde Appdata, restaurée à la
  main. C'est peu probable pour une reconstruction (même code), mais une image de base plus récente peut changer une
  bibliothèque.
- Une reconstruction dépend de ce que le `Dockerfile` télécharge au moment du `build` (paquets, dépendances non
  épinglées) : le résultat n'est pas strictement « la même application ». La vérification après lancement et le retour
  arrière couvrent le cas où elle ne démarre plus, pas une régression silencieuse.
- La nuit étant partagée, les reconstructions passent après les mises à jour d'images téléchargées.
- Une image maison dont le projet contient une base, ou dont la correction demande plus qu'une reconstruction (changement
  d'image de base), reste à valider à la main.
- Comme pour `maj_images`, une base qui tourne dans un **autre** projet compose n'est pas vue.

## 7. Mise en service progressive

1. Fusion : la classe naît en ombre, sans mandat ; rien ne peut partir.
2. 14 jours d'ombre : lire chaque soir le « aurait lancé » et ses faits ; faire 2 reconstructions à la main depuis l'app
   en vérifiant que la préparation annonce « retour arrière automatique possible ».
3. Signature en préavis, puis en autonome quand le préavis a fait ses preuves.

## 8. Tests et documentation

- Tests écrits à la main, sans machine : appartenance (chaque condition du § 5.2, un cas refusé par condition), décision
  (chaque règle, entrées douteuses), partage de la nuit (les deux classes candidates le même soir ; `maj_maison` attend ;
  état `nights` perdu ; soirée libérée), suites d'un résultat, cloisonnement des trois classes, messages sans version.
- Les tests existants de `redemarrage` et `maj_images` restent verts sans être affaiblis.
- README : section datée du projet 3a (périmètre, différence avec `maj_images`, partage de la nuit, limite du § 6, mise en
  service, commandes de vérification). `CLAUDE.md` : la classe ajoutée à « Classes en service », avec la date de l'accord.

## 9. Laissé à qui construit

- Comment factoriser ce que les deux classes de mise à jour partagent dans `pilot.py` (table de réglages par classe plutôt
  que des `if classe == "maj_images"`), tant que les verdicts et textes existants ne changent pas.
- Le nom exact des champs du relevé d'espace Docker et l'endroit où le contexte les lit.
- Les libellés exacts de la carte, hors le rappel du § 6.
- Le nom interne des fonctions.

## 10. Choix faits par Claude, à confirmer à la lecture

1. **Projet avec base exclu pour l'instant** (§ 5.2 point 9), faute de `--no-deps`. Autre choix possible : l'admettre en
   ajoutant `--no-deps` à la grammaire dès maintenant (ton accord explicite, et un changement dans `vulns.py` qui produit
   les commandes).
2. **Une classe en ombre ne prend pas la nuit commune ; premier retenu, premier servi ; `maj_images` d'abord au même
   passage** (§ 5.4).
3. **Seuil de 10 Gio libres** sur le disque Docker, relevé de 15 min au plus (§ 5.5).
4. **Durée au pire de 50 min par commande**, fin avant 8 h (§ 5.5).
5. **Un échec dès le `build` compte comme un échec après lancement** : disjonction et retenue (§ 5.6).
6. `remote_ok` n'est pas exigé pour cette classe (§ 5.2 point 3).
7. Seule la reconstruction pure entre dans la classe ; `up` ⊇ `build` ; pas deux fois la même image dans un lot (§ 5.2).
8. Les retenues sont communes aux classes (§ 5.7) ; une réussite manuelle doit contenir un `build` (§ 5.8).
9. Clé d'un élément : même règle que `maj_images` (empreinte de la liste triée des actions), avec un préfixe propre,
   choisi selon la classe et non selon le genre de l'élément.
