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
défait. Le pilote gagne une classe et une règle de partage de la nuit ; l'agenda, une ligne (la classe ne se dépose qu'à
l'heure annoncée et jamais sans filet, comme `maj_images`).

### 5.2 La classe `maj_maison` : ce qui en fait partie

Un élément du plan entre dans la classe si **toutes** ces conditions sont vraies (lues sur l'élément et ses actions, sans
contacter de machine) :

1. Machine : le NAS seulement.
2. Genre : `nas-custom`, ou lot `lot:nas:build:N` dont **chaque** action est de genre `nas-custom`.
3. `auto` vrai. (`remote_ok` n'est pas exigé : `maint.py` ne le pose que pour `nas-compose`. Ce qui tient lieu de garde,
   ce sont les conditions 4 à 8.)
4. Aucune trace de base de données dans l'élément ni dans ses actions (motif `maint._DB_RX` sur titre, image, conteneurs,
   composant, commandes) : on ne reconstruit pas une image de base de données, même maison.
5. Étapes `cd`, `build` et `up` seulement, telles que `remedy.parse` les lit. `build` est toujours `build --pull` (seule
   forme admise par la grammaire). Aucun `pull`, `sed`, `rm`, `tar`.
6. Services nommés pour chaque `build` et chaque `up` (jamais « tout le projet »), et les services du `up` sont ceux du
   `build` de la même commande.
7. Pas de projet retiré (mêmes contrôles que `maj_images`).
8. Au plus 5 commandes à lancer (limite des lots existante).

**Différence voulue avec `maj_images` : le projet compose peut contenir une base de données.** Une reconstruction rejoue le
même code applicatif : pas de migration de schéma, et le retour arrière remet la même application (décision de
l'utilisateur du 2026-11-23, déjà dans `remedy.undo_steps`). En échange, deux gardes :
- à la décision : **aucun conteneur visé** (retrouvé dans le relevé du NAS par projet et service, comme `maj_targets`) n'est
  reconnu comme une base par `maint._DB_RX` (nom, image). Une cible introuvable ou un relevé absent → écarter ;
- à l'exécution : rien n'est lancé si la préparation de `remedy` n'annonce pas un **retour arrière automatique possible**
  (elle refuse déjà une commande qui recrée le conteneur de la base). Pas de filet, pas de pilote : créneau « reporté ».

### 5.3 Quand le pilote décide

Comme `maj_images` : de 20 h à 23 h, pour la nuit qui vient, premier créneau proposé entre 0 h et 6 h et avant 8 h,
préavis de 3 h, dépôt à l'heure annoncée, au moins 30 min avant le créneau, opposition tenue 7 jours.

### 5.4 Partage de la nuit entre les deux classes de mise à jour

- La nuit est prise dès qu'**une** des deux classes a retenu ou déposé un élément : l'écriture d'intention de la soirée
  (`nights`) et le contrôle par l'agenda (« un créneau de mise à jour du pilote créé cette nuit, même annulé ») valent
  pour les deux classes.
- Ordre quand les deux ont un candidat le même soir : **`maj_images` d'abord**, puis `maj_maison`. Raison : une image
  téléchargée corrige en général la faille la plus directe, et son déroulé est le plus court.
- Conséquence assumée : tant que `maj_images` a un candidat chaque soir, `maj_maison` attend. Le journal d'ombre et la
  carte le disent (« nuit déjà prise par une mise à jour d'images »).
- Une soirée libérée (opposition, abandon, arrêt levé) l'est pour les deux classes ; une soirée déposée ne l'est jamais.
- La classe `redemarrage` attend 30 min après un créneau `maj_maison` sur les conteneurs concernés, et pendant qu'il est
  en cours, comme pour `maj_images`.

### 5.5 Décision (fonction pure, par classe)

`decide` garde son tronc commun. Les règles de `maj_maison` sont celles de `maj_images` (plage horaire, créneau de nuit,
nuit déjà prise, sauvegarde Appdata de moins de 26 h, parité, relevé de santé de moins de 150 s, cibles en marche et non
`unhealthy`, machine occupée cette nuit, retenue, nuits sans lancement), avec trois différences :

- pas de règle « projet sans base » ; à la place : **aucune cible n'est une base** (§ 5.2), sinon écarter ;
- **espace libre du disque Docker du NAS** (déjà relevé par le collecteur du NAS, section `dockerdf`) : moins de
  10 Go libres, ou valeur absente ou de plus de 150 s → attendre. Une reconstruction garde l'ancienne image (c'est le
  filet) en plus de la nouvelle et des couches intermédiaires ;
- la durée annoncée du créneau est celle du plan (les reconstructions y sont déjà comptées plus longues).

Toute entrée absente, mal typée ou douteuse : jamais « lancer ».

### 5.6 Exécution et vérification

Inchangées : celles de l'agenda. Un `build` qui échoue ne change rien (l'ancien conteneur tourne toujours) ; un `up` qui
échoue ou une vérification mauvaise déclenche le retour arrière existant (étiquette remise sur l'image d'avant, service
recréé), puis une relecture.

### 5.7 Après le résultat

Comme `maj_images`, pour la classe `maj_maison` seule : `fait` compté ; `échec` lancé ou `à confirmer` → disjonction de
`maj_maison` et retenue de 30 jours de chaque action ; `reporté`, `périmé`, `échec` sans lancement → une nuit sans
lancement de plus, abandon « à traiter à la main » à la troisième ; `annulé`, `simulé` → rien. Les retenues sont communes
(une action retenue l'est quelle que soit la classe) et se lèvent dans la carte.

### 5.8 Mandat, modes, arrêt d'urgence

Identiques : mandat propre signé avec la phrase secrète (90 jours), ombre 14 jours comptés à partir du premier chargement
du code, 2 réussites manuelles de la classe avant de pouvoir signer, préavis puis autonome ; l'arrêt d'urgence est global.
Un mandat `maj_images` ne vaut pas pour `maj_maison`, et inversement.

### 5.9 Ce que l'utilisateur voit

- Carte « Pilote » : une troisième classe, « Reconstruction d'images maison (NAS) », avec la même ligne « Cette nuit »,
  les faits de la décision (dont l'espace Docker libre et « aucune cible n'est une base »), et un rappel fixe sous les
  boutons de signature (§ 6).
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

1. **Le projet peut contenir une base** (§ 5.2), sous les deux gardes décrites. Autre choix possible : exclure tout projet
   avec base, comme `maj_images` — plus prudent, mais écarte probablement la plupart des images maison utiles.
2. **`maj_images` passe avant `maj_maison`** quand les deux ont un candidat (§ 5.4).
3. **Seuil de 10 Go libres** sur le disque Docker du NAS (§ 5.5).
4. `remote_ok` n'est pas exigé pour cette classe (§ 5.2 point 3).
5. Les retenues sont communes aux classes (§ 5.7).
6. Clé d'un élément : la même règle que `maj_images` (empreinte de la liste triée des actions), avec un préfixe propre.
