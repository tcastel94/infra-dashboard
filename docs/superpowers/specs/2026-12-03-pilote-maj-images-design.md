# Pilote — projet 2 : mises à jour d'images hors base de données

Date : 2026-12-03. Contexte : homelab perso (InfraDash). Statut : design à valider par l'utilisateur ; aucun code écrit.
Suite de `2026-12-03-pilote-autonomie-design.md` (projet 1, fusionné dans `main`), dont tout le socle est repris tel quel.

## 1. Intention

Le projet 1 a donné au pilote un socle (mandat signé par classe, modes ombre / préavis / autonome, disjoncteur, arrêt
d'urgence) et une première classe : le redémarrage d'un conteneur `unhealthy`. L'utilisateur veut « aller au bout » : que les
**mises à jour d'images qui corrigent une faille** se fassent seules la nuit, sans qu'il valide chaque créneau.

Aujourd'hui le plan de maintenance propose déjà ces mises à jour (seules ou en lots), l'agenda sait les exécuter, les
vérifier et remettre l'ancienne image en cas d'échec. Il manque seulement celui qui dit « oui » à sa place : c'est une
**deuxième classe du pilote**, `maj_images`. Analogie : un deuxième changement standard pré-approuvé en CAB, avec sa propre
fiche et ses propres conditions, géré par le même processus.

## 2. Buts, non-buts, anti-buts

**Buts**
- Une mise à jour d'image du NAS, hors base de données, proposée par le plan, est exécutée seule dans un créneau calme de
  la nuit, puis vérifiée ; en cas d'échec l'ancienne image est remise (mécanisme existant de l'agenda).
- **Un seul dépôt par nuit** pour cette classe : un élément du plan, c'est-à-dire une mise à jour seule ou un lot
  (5 commandes au plus, découpage existant). Décision de l'utilisateur.
- Les deux classes sont indépendantes : mandat, mode, disjoncteur et compteurs séparés. Une mise à jour ratée ne coupe pas
  les redémarrages, et inversement.
- L'utilisateur est prévenu **la veille au soir**, pas à 3 h du matin.

**Non-buts (ce projet)**
- Bases de données, images maison reconstruites (`nas-custom`), `apt`, Unraid OS, noyau, clawhost, homelab : rien de tout
  cela n'entre dans la classe (projet 3 pour les trois premiers).
- Pas de « mise à jour de tout ce qui a une image plus récente » : le périmètre reste celui du plan (une faille corrigée
  par une nouvelle image, calculée par `vulns.py`).
- Pas de restauration automatique des données d'une application.
- Pas de nouvelle commande dans la grammaire de `remedy.py`.

**Anti-buts (ce serait un échec même si ça marche)**
- Une mise à jour qui part alors que la sauvegarde Appdata n'est pas récente.
- Une base de données mise à jour parce qu'elle était cachée dans un lot ou sous un nom neutre.
- Un pilote qui retente chaque nuit une mise à jour qui a déjà échoué.
- Une mise à jour ratée présentée comme « faite », ou un retour arrière non vérifié présenté comme réussi.
- Un message Telegram qui cite une faille, une version vulnérable, une adresse ou une commande.

## 3. Contraintes

- Toutes les règles de `CLAUDE.md`, en particulier : grammaire de `remedy.py` (`parse`) et chemins autorisés inchangés ;
  `remedy.execute_approved` / `remedy.undo_approved` sans route HTTP ; aucune route ne passe `via` ; `POST` avec
  `X-InfraDash: 1` ; Python 3 standard ; tout en français ; rien de `data/` versionné ; jamais de faux « corrigé » ;
  instance de test : rien de déposé, rien d'exécuté, aucun message.
- Règle « Pilote » de `CLAUDE.md` : *ajouter une classe à `pilot.CLASSES` demande l'accord explicite de l'utilisateur*.
  Cet accord est donné pour `maj_images` (demande de l'utilisateur du 2026-12-03, « go, attaque le projet 2 », périmètre
  validé le même jour) ; à dater dans `CLAUDE.md` et `README.md`.
- Le pilote ne dépose que par `agenda.approve(via="pilote")` ; l'agenda relit lui-même classe, arrêt d'urgence et mandat au
  dépôt **et** à l'exécution. Rien de cela ne change.
- Le comportement de la classe `redemarrage` ne doit pas changer (ses 414 contrôles restent verts sans être assouplis).

## 4. Approches envisagées

| Approche | Idée | Pour | Contre |
|---|---|---|---|
| **1. Deuxième classe dans le pilote existant (retenue)** | `maj_images` dans `pilot.CLASSES`, règles de décision propres, socle partagé | un seul socle de sécurité ; c'est ce pour quoi le projet 1 a été conçu | `decide`, écrit pour une classe, doit être découpé en « commun + par classe » |
| 2. Second pilote séparé | un module à part pour les mises à jour | isolation totale | mandat, disjoncteur et arrêt d'urgence en double : deux endroits où un garde-fou peut diverger |
| 3. Moteur de règles générique | classes décrites par configuration | élégant pour dix classes | disproportionné pour deux ; réécrit du code tout juste validé |

Choix de l'utilisateur : **1**.

## 5. Fonctionnement

### 5.1 Vue d'ensemble

```
vulns.py ──▶ plan de correction ──▶ maint.py (éléments + créneaux proposés, lots)
                                        │
                              pilot.py, classe maj_images
                    (le soir : choisit UN élément pour la nuit, règles fixes)
                                        │  ombre : note seulement
                                        │  préavis : Telegram à partir de 20 h, dépôt 3 h plus tard sans opposition
                                        │  autonome : dépôt à partir de 20 h
                                        ▼
                     agenda.approve(via="pilote", créneau proposé n° 1)
                                        ▼
        agenda (inchangé) : contrôles, exécution par remedy, vérification, retour arrière si échec
                                        ▼
                    pilote : lit le résultat → disjoncteur, retenue, journal, rapport du matin
```

### 5.2 La classe `maj_images` : ce qui en fait partie

Un élément du plan de maintenance appartient à la classe si **toutes** ces conditions sont vraies ; un doute = hors classe.

1. Machine : `nas` uniquement.
2. Genre : `nas-compose` (mise à jour seule) ou `lot` dont l'identifiant commence par `lot:nas:app:` (lot
   « applications » ; jamais `lot:…:db:` ni `lot:…:build:`).
3. `auto` vrai et `remote_ok is True` (comme la classe `redemarrage`).
4. **Aucune trace de base de données** : `maint._DB_RX` ne trouve rien dans le titre, les titres des membres du lot,
   l'image, ni aucune commande. Ce contrôle est fait par le pilote lui-même, car `remote_ok` ne suffit pas ici : une
   mise à jour de priorité haute est `remote_ok` même pour une base.
5. **Commandes de téléchargement seulement** : chaque commande de chaque action de l'élément, passée par `remedy.parse`
   (lecture seule, aucune exécution), ne donne que des étapes de genre `cd`, `pull` ou `up`. Toute autre étape (`sed` qui
   change une étiquette de version, `build`, `tar`, `rm`, `dpull`…) ou une commande que `parse` refuse → hors classe.
6. **Services nommés** : chaque étape `pull` et `up` porte une liste de services non vide. Une commande qui recrée
   **tout** un projet compose (`docker compose up -d` sans nom de service, cas d'Immich par exemple) est hors classe :
   elle recréerait aussi la base du projet sans que rien ne le montre dans le titre.
7. **Projet sans base de données**, contrôlé deux fois :
   - *à la décision* (sans contacter la machine) : dans le relevé des conteneurs du NAS, aucun conteneur du même projet
     compose (étiquette de projet du relevé) n'a une image ou un nom reconnu par `maint._DB_RX`. Projet du service
     introuvable dans le relevé → hors classe ;
   - *à l'exécution* (filet réel) : pour un créneau du pilote de cette classe, l'agenda ne lance une commande que si la
     préparation de `remedy` (qui lit le fichier compose sur la machine) annonce un **retour arrière automatique
     possible**. Sinon rien n'est lancé pour ce créneau, qui finit « reporté ». Pas de filet, pas de pilote.
8. Pas de projet retiré (note « projet retiré » de `maint`, `_RETIRED_RX`, `config.is_retired`).
9. Au plus 5 commandes à lancer au total (limite des lots existante).

Conséquence assumée des points 6 et 7 : les applications livrées avec leur propre base (Immich, Nextcloud, Paperless…)
ne sont **jamais** mises à jour par le pilote dans ce projet, même pour leur seul conteneur applicatif. Elles relèvent du
projet 3.

**Identité d'un élément.** L'identifiant d'un lot (`lot:nas:app:1`) désigne un contenu qui change à chaque recalcul du
plan. Pour cette classe, tout ce que le pilote mémorise (choix de la soirée, préavis, opposition, retenue, essais) est
rattaché à l'**ensemble trié des identifiants d'actions** de l'élément, jamais à l'identifiant du lot seul.

`pilot.class_of(item)` rend `"redemarrage"`, `"maj_images"` ou `None`. Il reste la **seule** porte, utilisée par le pilote
et par `agenda.approve`. Les éléments nécessaires au point 5 (commandes des actions) se lisent comme le fait déjà l'agenda
pour construire ses unités ; si elles ne sont pas lisibles, hors classe.

Dans `pilot.CLASSES`, la ligne porte : libellé « Mise à jour d'images hors base de données », machines `("nas",)`, genres
d'audit `("cd", "pull", "up")` pour compter les réussites manuelles, et les réglages propres du § 5.4.

### 5.3 Quand le pilote décide : le soir, pour la nuit qui vient

Une mise à jour n'est pas urgente. Le pilote ne s'en occupe que **de 20 h à 23 h** (heure locale, celle de `maint`),
pour un créneau de **la nuit qui vient** :

- le créneau visé est le **premier créneau proposé** par le plan pour cet élément (`slots[0]`) ; son heure de début doit
  tomber dans la plage de nuit de `maint` (`maint.NIGHT`, 0 h – 6 h : le créneau ne porte pas de marque « nuit », on la
  recalcule), après l'instant présent et avant le lendemain 8 h. Sinon : « attendre » (pas cette nuit) ;
- un élément sans créneau proposé, ou de confiance `faible`, n'est pas pris ;
- **un seul élément par nuit** : les éléments de la classe sont examinés dans l'ordre du plan (priorité haute d'abord) ;
  le premier dont le verdict est « lancer » est retenu, les autres reçoivent « attendre : un élément déjà retenu pour
  cette nuit ». Le choix est mémorisé pour la soirée (pas de changement d'avis à chaque passage de la boucle).

Hors de la plage 20 h – 23 h, la classe ne décide rien et n'écrit pas de ligne « attendre » à chaque minute : le journal
reçoit une ligne par élément et par soirée, plus les changements de verdict (comportement existant du journal).

### 5.4 Modes et réglages propres à la classe

| | `redemarrage` (inchangé) | `maj_images` |
|---|---|---|
| Préavis | 15 min | **3 h** (envoyé à partir de 20 h, dépôt au plus tôt à 23 h) |
| Opposition | bloque l'élément 24 h | bloque l'élément **7 jours** |
| Cadence | 2 lancements / 24 h / machine | **1 dépôt par nuit** pour la classe |
| Machines | NAS, homelab | NAS |

- **Ombre** : à 20 h, le pilote note « aurait lancé : <élément>, créneau de 03 h 10 » avec les faits ; rien d'autre.
- **Préavis** : message Telegram avec bouton « S'opposer » ; le dépôt a lieu quand 3 h se sont écoulées depuis l'envoi
  **réel** du message, s'il n'y a pas eu d'opposition et si le verdict est toujours « lancer ». Si le dépôt ne peut plus
  se faire au moins 30 min avant le début du créneau, l'élément est abandonné pour cette nuit (repris le lendemain soir).
  Sans bot Telegram actif, le mode effectif est l'ombre (règle existante).
- **Autonome** : dépôt à partir de 20 h, dans le créneau proposé. Le créneau est visible dans l'agenda toute la soirée ;
  l'utilisateur peut l'annuler dans l'app, et l'arrêt d'urgence l'annule (comportement existant).

**Le dépôt porte l'heure annoncée, pas « le premier créneau du moment ».** Le plan est recalculé toutes les 2 min : entre
le message de 20 h et le dépôt de 23 h, `slots[0]` ou le contenu du lot peuvent avoir changé. Au moment de déposer, le
pilote relit l'élément : même ensemble d'actions que celui annoncé, et l'heure annoncée figure toujours parmi les créneaux
proposés. Sinon il ne dépose pas : la décision repart de zéro (nouveau préavis s'il reste le temps, sinon le lendemain).
Le dépôt se fait par `agenda.approve(item_id, start=<heure annoncée>, via="pilote", proposed=True)`. **Seul changement
demandé à l'agenda**, dans le sens strict : pour `via="pilote"` avec une heure, il refuse si cette heure n'est pas le début
d'un créneau actuellement proposé pour cet élément (aujourd'hui ce contrôle n'existe que pour Telegram). Le dépôt immédiat
de la classe `redemarrage` (`start` = maintenant) n'est pas concerné et ne change pas.
Second changement, strict lui aussi : le refus de lancer sans retour arrière possible (§ 5.2 point 7). Les créneaux validés
par l'utilisateur gardent leur comportement actuel.

### 5.5 Décision (fonction pure, par classe)

`decide(item, ctx)` garde sa signature et ses trois verdicts. Elle est découpée : un tronc commun (contexte complet,
arrêt d'urgence, disjoncteur de **la classe de l'élément**, `auto`, classe reconnue, projet retiré, créneau déjà actif,
opposition en cours, relevé de la machine frais), puis les règles de la classe. Les règles de `redemarrage` restent
celles d'aujourd'hui, mot pour mot. Règles de `maj_images`, dans l'ordre, le premier refus donne le verdict :

1. Hors plage 20 h – 23 h → attendre.
2. Élément **retenu** après un échec (§ 5.7) → écarter, « mise à jour déjà tentée et défaite : à traiter à la main ».
3. Pas de créneau proposé utilisable cette nuit (§ 5.3) → attendre.
4. Un dépôt de la classe a déjà eu lieu cette nuit, ou un autre élément est retenu pour cette nuit → attendre.
5. Un créneau du pilote ou de l'utilisateur est déjà planifié ou en cours **sur le NAS** dans la nuit → attendre (on
   n'empile pas deux interventions la même nuit).
6. **Sauvegarde Appdata** absente ou de plus de 26 h au moment de décider → attendre. La date relue est celle du dernier
   fichier de sauvegarde présent (même source que la classe `redemarrage` et que l'agenda) : elle prouve qu'une
   sauvegarde a été écrite, pas qu'elle est restaurable. L'agenda refait ce contrôle à l'heure du créneau : si la
   sauvegarde de la nuit n'a pas tourné, le créneau est reporté, et c'est le bon résultat.
7. Parité du NAS en cours, en pause ou illisible → attendre.
8. Panne de masse en cours sur le NAS (règle existante) → attendre.
9. Un conteneur concerné par l'élément n'est pas relevé « en marche et non `unhealthy` » dans un relevé de santé frais
   (moins de 150 s, règle du projet 1) → attendre : on ne met pas à jour quelque chose de déjà cassé, la vérification
   d'après ne voudrait plus rien dire. Les conteneurs concernés sont ceux des services nommés dans les commandes
   (§ 5.2 point 6), retrouvés dans le relevé par leur projet et leur service compose ; un service introuvable dans le
   relevé → attendre.
10. Sinon → lancer.

Comme au projet 1 : la fonction ne lève jamais, ne lit ni fichier ni horloge (l'heure locale est passée dans le
contexte), et une clé de contexte absente ou mal formée donne « écarter », jamais « lancer ».

Les contrôles de l'agenda au moment d'exécuter (machine joignable, activité, tâche planifiée, sauvegarde, parité, mandat,
arrêt d'urgence, empreinte des commandes inchangée) restent ce qu'ils sont : le pilote ne les remplace pas, il évite
seulement de déposer ce qui serait reporté.

### 5.6 Exécution et vérification

Rien de nouveau : l'agenda exécute chaque commande de l'élément par `remedy`, s'arrête à la première qui échoue et la
défait, relit les conteneurs en plusieurs passes, et défait ce qui ne tourne pas correctement après coup. Le résultat
(`fait`, `échec`, `à confirmer`, `reporté`, `périmé`, `annulé`) et le sort du retour arrière sont dans l'entrée d'agenda.

### 5.7 Après le résultat : disjoncteur, retenue, cadence

- **`fait`** : compté ; l'élément disparaît du plan au prochain recalcul des failles.
- **`échec` après lancement, ou `à confirmer`** : la classe `maj_images` **disjoncte** (ombre, mandat effacé, alerte
  unique), comme au projet 1. La classe `redemarrage` n'est pas touchée. Le message dit seulement si l'ancienne version a
  été remise et relue en marche, ou si l'état est à vérifier ; jamais « corrigé ».
- **Retenue** : les actions de l'élément qui a échoué (par identifiant d'action) sont retenues **30 jours**. Le pilote
  enregistre l'ensemble des actions dans son état **avant** d'appeler l'agenda (une écriture d'intention : si le serveur
  meurt entre les deux, le lien n'est pas perdu), et l'entrée d'agenda d'un créneau du pilote expose la liste de ses
  actions. Effet : le pilote ne
  les reprend pas, même après réarmement du mandat, même si elles reviennent dans un autre lot (un lot qui contient une
  action retenue est hors jeu en entier). L'utilisateur peut lever une retenue dans la carte, sans phrase secrète (cela
  ne lance rien : il faut encore un mandat valide). Les retenues survivent à un redémarrage du serveur.
- **`reporté`, `périmé`, `annulé` sans lancement** : pas de disjonction ; l'élément redevient candidat le lendemain soir.
  Trois nuits de suite sans lancement pour le même élément → une alerte unique, et le pilote le laisse à la main.
- **Cohabitation des deux classes** : pendant les 30 min qui suivent la fin d'un créneau `maj_images` sur le NAS, la
  classe `redemarrage` attend pour les conteneurs de cet élément (le retour arrière de l'agenda prime sur un redémarrage).

Le budget de la classe `redemarrage` (2 par 24 h et par machine) ne compte pas les mises à jour, et inversement.

### 5.8 Mandat et signature

Mêmes règles qu'au projet 1, comptées **par classe** : 14 jours d'ombre depuis l'entrée en ombre de `maj_images`,
2 exécutions manuelles réussies sur 90 jours (ici : des mises à jour par téléchargement validées par l'utilisateur, dans
l'app ou par Telegram, étapes `cd` / `pull` / `up` seulement), préavis 7 jours avant autonome, réarmement après
disjonction pas avant 24 h et par le préavis, renouvellement refusé si disjonction de moins de 30 jours. L'ombre de
`maj_images` commence à la première exécution du nouveau code : la signature de `redemarrage` n'avance pas celle-ci.

Les « pas d'accord » posés sur une décision d'ombre bloquent la première signature **de la classe de cette décision**
(aujourd'hui ils sont comptés globalement : à rendre par classe).

### 5.9 Arrêt d'urgence

Inchangé et global : fichier, `/stop`, bouton. Il annule les créneaux du pilote planifiés, y compris une mise à jour
déposée à 20 h pour 3 h du matin, retire les préavis et suspend les deux classes.

### 5.10 Ce que l'utilisateur voit

- **Carte « Pilote »** : une deuxième ligne de classe, avec son mode, son mandat, « prochaine décision ce soir à 20 h » ou
  l'élément retenu pour la nuit et son créneau, la liste des retenues (bouton « Lever »), et ses boutons de signature.
  Les décisions des deux classes sont dans la même liste, avec la classe indiquée.
- **Telegram** : préavis du soir « Pilote : mise à jour prévue cette nuit à 03 h 10 — <titre de l'élément>. Sans
  opposition avant 23 h 05, elle sera planifiée. » + bouton « S'opposer ». `/pilote` liste les deux classes. Le compte
  rendu de l'exécution est celui de l'agenda, marqué « (pilote) ». Le titre passe par le nettoyage existant ; aucun nom de
  faille, aucune version, aucune adresse, aucune commande.
- **Rapport du matin et accueil** : phrases existantes (« a décidé de lancer », résultat réel lu dans l'agenda), avec la
  classe ; une ligne « mise à jour défaite, à voir » en cas de retour arrière.

## 6. Limite connue, à dire noir sur blanc dans le README

Le retour arrière remet **l'image**, pas **les données**. Une application qui migre sa base interne au démarrage (les
SQLite de Sonarr, Radarr, Jellyfin…) ne revient pas forcément en arrière avec l'ancienne image, et le motif des bases de
données ne voit pas ces bases embarquées. Le seul recours est la sauvegarde Appdata de la nuit, exigée de moins de 26 h
avant tout dépôt ; **la restauration reste manuelle**. C'est le risque résiduel que l'utilisateur accepte en signant le
mandat de cette classe, et le texte de signature dans la carte le rappelle.

## 7. Mise en service progressive

1. Fusion : la classe apparaît en **ombre**. Rien ne change sur le NAS.
2. Pendant 14 jours au moins : lire chaque matin le « aurait lancé » de la veille ; faire soi-même 2 mises à jour par
   téléchargement depuis l'app.
3. Signer le **préavis** ; au moins 7 jours avec le message du soir.
4. Signer l'**autonome**.

## 8. Tests et documentation

- `tools/test-pilot.py` : appartenance à la classe (chaque condition du § 5.2, avec des éléments construits par
  `maint.build_items` ; une base dans un lot, une base de priorité haute, une commande avec `sed`, un lot `db` ou `build`,
  le homelab → hors classe) ; chaque règle du § 5.5 ; un seul dépôt par nuit ; préavis de 3 h et abandon si trop tard ;
  disjonction de la seule classe concernée ; retenue (y compris dans un autre lot, et après redémarrage) ; indépendance
  des mandats et des « pas d'accord » ; non-régression complète de `redemarrage`.
- `tools/test-agenda.py` : `approve(via="pilote", slot=0)` pour un élément `maj_images`, refus pour un élément hors classe,
  mandat de l'autre classe refusé.
- `tools/test-tgbot.py`, `tools/test-night.py` : textes du préavis du soir et des lignes du matin, sans détail interdit.
- Contrôle visuel de la carte en instance de test.
- `README.md` : section datée « Pilote — projet 2 », avec le § 6 ; `CLAUDE.md` : accord daté pour la classe `maj_images`.

## 9. Laissé à qui construit

- Le découpage interne de `decide` (tronc commun + règles par classe) et la forme des réglages par classe dans `CLASSES`.
- La façon de relire les commandes d'un élément pour le § 5.2 (points 5 à 7) et de rapprocher un service compose d'un
  conteneur du relevé pour le § 5.5 point 9, tant que rien n'est exécuté et qu'un doute donne « hors classe » ou
  « attendre ».
- Le stockage des retenues et du choix de la soirée dans l'état du pilote (`data/pilot.json`), et sa migration : un
  fichier d'état du projet 1 doit se charger sans perdre le mandat ni le compteur d'ombre de `redemarrage`.
- La présentation exacte de la deuxième classe dans la carte.

## 10. Choix faits par Claude, à confirmer à la lecture

1. Plage de décision 20 h – 23 h, préavis de 3 h, abandon si le dépôt tombe à moins de 30 min du créneau.
2. Opposition = 7 jours de silence sur l'élément (24 h pour un redémarrage).
3. Retenue de 30 jours après un échec, levable à la main sans phrase secrète.
4. Trois nuits sans lancement → alerte et abandon de l'élément.
5. Étapes `sed` exclues : une mise à jour qui change l'étiquette de version dans le fichier compose (souvent un saut de
   version majeure) reste à valider à la main.
6. On ne met pas à jour un conteneur déjà `unhealthy` ou arrêté.
7. Pas plus d'une intervention par nuit sur le NAS, toutes origines confondues.
8. La classe `redemarrage` attend 30 min après une mise à jour du pilote sur les mêmes conteneurs.
9. Les « pas d'accord » deviennent propres à chaque classe.
10. Une commande qui recrée tout un projet compose, ou qui vise un projet contenant une base, est hors classe : Immich,
    Nextcloud, Paperless et leurs semblables restent à valider à la main jusqu'au projet 3.
11. Le dépôt porte l'heure annoncée dans le préavis ; si le plan a changé entre-temps, rien n'est déposé.
12. La sauvegarde est contrôlée à l'heure de la décision (pas projetée à l'heure du créneau) : l'agenda la recontrôle à
    l'exécution. Son contenu n'est pas vérifié.
