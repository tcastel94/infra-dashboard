# Pilote — actions autonomes sous mandat (projet 1 : socle, enquête, réactif)

Date : 2026-12-03. Contexte : homelab perso (InfraDash). Statut : design à valider, aucun code écrit.

## 1. Intention

Jusqu'ici, rien ne s'exécute sans une décision humaine **par créneau** (phrase secrète dans l'app, ou bouton Telegram pour les
actions `remote_ok`). L'utilisateur veut aller au bout de la démarche : qu'InfraDash agisse **seul** quand c'est sûr, pour que
la panne de 3 h du matin soit réglée avant le réveil.

Principe retenu : la décision humaine ne disparaît pas, elle **change de niveau**. On ne valide plus une action, on signe un
**mandat** pour une *classe* d'actions (analogie : un changement standard pré-approuvé en CAB). Le reste de la chaîne
(grammaire de `remedy.py`, sceau, contrôles avant, vérification après, retour arrière, audit) est conservé tel quel.

Ce projet est le premier de trois :

1. **Projet 1 (ce document)** : le socle (mandats, mode ombre, préavis, disjoncteur, arrêt d'urgence), l'enquête automatique,
   et une première classe réactive : le redémarrage d'un conteneur `unhealthy`.
2. Projet 2 : mises à jour d'images hors base de données (le retour arrière existe déjà).
3. Projet 3 : un filet par famille pour bases de données, images maison et `apt`.

## 2. Buts, non-buts, anti-buts

**Buts**
- Un conteneur `unhealthy` hors base de données est redémarré sans intervention, de jour comme de nuit, puis vérifié.
- Chaque décision du pilote est explicable après coup : faits constatés, règle appliquée, contrôles, résultat.
- L'utilisateur peut tout arrêter en une seconde, depuis l'app, Telegram ou un shell.
- Ajouter une classe plus tard (projets 2 et 3) = ajouter une ligne à une table, pas réécrire le socle.

**Non-buts (ce projet)**
- Aucune mise à jour, aucun `apt`, aucune base de données, aucun redémarrage de machine en autonomie.
- Aucune action sur clawhost (reste en lecture seule).
- Pas de nouveau canal de notification : Telegram et le rapport du matin suffisent.

**Anti-buts (ce serait un échec même si ça marche)**
- Une IA qui choisit une action. L'IA locale n'intervient pas dans la décision.
- Une route HTTP ou un message Telegram qui déclenche une exécution sans passer par l'agenda et ses contrôles.
- Un « corrigé » affiché sans relecture de la machine.
- Un pilote qui s'acharne : deux redémarrages de suite du même conteneur.

## 3. Contraintes

- Règles de `CLAUDE.md` : Python 3 standard, tout en français, `POST` avec `X-InfraDash: 1`, rien de `data/` versionné,
  jamais de faux « corrigé », messages Telegram sans IP, commande ni détail de faille.
- **La grammaire de `remedy.py` n'est pas modifiée par ce projet.** `docker restart <conteneur connu>` y est déjà (phase D).
- `remedy.execute_approved` et `remedy.undo_approved` restent sans route HTTP.
- Une instance de test (`INFRADASH_STAGING=1`) n'exécute rien et ne parle pas à Telegram.
- **Règle du projet à amender** (décision de l'utilisateur, à dater dans `CLAUDE.md`) : « seul un créneau validé par
  l'utilisateur avec la phrase secrète s'exécute » devient « …ou un créneau déposé par le pilote au titre d'un mandat signé
  avec la phrase secrète, pour une classe listée dans `pilot.CLASSES` ».

## 4. Approches envisagées

| Approche | Idée | Pour | Contre |
|---|---|---|---|
| A. Étendre l'agenda | une action éligible devient un créneau « validé par mandat », le tout dans `agenda.py` | moins de code | décision et exécution mêlées dans un module de 600 lignes déjà chargé ; difficile à tester seul |
| **B. Module `pilot.py` séparé (retenue)** | le pilote décide (règles fixes + mandats) et dépose un créneau ; l'agenda reste la seule porte d'exécution | séparation nette, décision testable en fonction pure, l'agenda rejoue tous ses contrôles | une interface de plus entre deux modules |
| C. L'IA locale choisit l'action | le modèle lit les faits et pioche dans un catalogue | paraît « intelligent » | un modèle qui lit des logs peut se faire dicter une action par une ligne piégée ; non reproductible ; écartée |

Choix de l'utilisateur : **B**. Analogie : Control-M décide quand lancer, le job et ses contrôles ne changent pas.

## 5. Fonctionnement

### 5.1 Vue d'ensemble

```
watch / collecteurs ──► maint.py (propositions, inchangé) ──► pilot.py (décision) ──► agenda.approve(via="pilote")
                                                                    │                        │
                                                         journal data/pilot.jsonl     precheck → remedy → verify_after
```

Le pilote **ne crée aucune action** : il ne regarde que les éléments déjà proposés par `maint.py` (`STATE slow.maint.items`).
Conséquence voulue : tout ce que le pilote peut faire seul, l'utilisateur peut déjà le faire à la main dans l'app.

Nouvelle boucle `pilot` dans `server.py`, toutes les 60 s, démarrée après `maint`.

### 5.2 Classes (`pilot.CLASSES`)

Table fixe dans le code. Une seule classe dans ce projet :

| Classe | Élément concerné | Conditions propres à la classe |
|---|---|---|
| `redemarrage` | élément `maint` de `kind == "restart"`, machine `nas` ou `homelab` | hors base de données (même test que `remote_ok`) ; une seule commande ; conteneur `unhealthy` depuis 10 min au moins (déjà garanti par `maint.restart_actions`) |

Un conteneur en **boucle de redémarrage** ou **arrêté** n'entre pas dans cette classe : relancer ne répare pas une boucle, et
un conteneur arrêté l'est peut-être volontairement. Pour ces cas, le pilote se limite à l'enquête (5.6).

### 5.3 Modes d'une classe

| Mode | Ce que fait le pilote | Mandat signé requis |
|---|---|---|
| `ombre` (défaut) | journalise « j'aurais lancé X à telle heure », n'exécute rien | non |
| `préavis` | annonce sur Telegram, attend le délai de préavis, puis dépose le créneau si personne ne s'oppose | oui |
| `autonome` | dépose le créneau tout de suite, rend compte après | oui |

- Délai de préavis : 15 min (constante `PREAVIS_S`). Le message porte un bouton **S'opposer** ; s'opposer écarte cette
  décision et l'élément n'est plus repris par le pilote pendant 24 h.
- Le mode `préavis` exige un bot Telegram actif ; sinon la classe se comporte comme en `ombre` et l'app le dit.
- La nuit, personne ne lit le préavis : l'action part à l'issue du délai. C'est le sens du mode (droit d'opposition, pas
  validation).

### 5.4 Mandat

- Signé dans l'app avec la phrase secrète : `POST /api/pilot/mandate {"classe", "mode", "pin"}`. Jamais par Telegram.
- Contenu : `{id, classe, mode, signé, expire, mac}`. Durée : 90 jours (`MANDATE_DAYS`), puis retour en `ombre`.
- Scellé HMAC avec une clé dérivée de la phrase secrète hachée, sur le modèle de `remedy.approval_key()` mais avec un
  préfixe distinct. Changer la phrase secrète invalide tous les mandats.
- Fichier `data/pilot.json` (droits 600, non versionné).
- Révocation (retour en `ombre`) : sans phrase secrète, puisqu'elle ne peut rien casser.
- **Conditions pour signer** (vérifiées côté serveur, affichées dans l'app) :
  - la classe est en `ombre` depuis 14 jours au moins (`SHADOW_MIN_DAYS`) ;
  - au moins 2 exécutions manuelles réussies de cette nature de commande dans `data/remedy-audit.jsonl` sur 90 jours
    (`MIN_MANUAL_OK`) ;
  - aucune décision d'ombre marquée « pas d'accord » par l'utilisateur sur la période.
- Limite assumée : la clé dérive d'un fichier lisible par l'utilisateur `jeff` sur le homelab. Quelqu'un qui a déjà un shell
  `jeff` peut forger un mandat ; c'est le même niveau de confiance que les créneaux scellés actuels.

### 5.5 Décision (`pilot.decide`, fonction pure)

Pour chaque élément d'une classe connue, dans l'ordre ; le premier refus arrête et donne la raison journalisée :

1. arrêt d'urgence non levé ;
2. classe non disjonctée ;
3. mandat valide (sceau intact, non expiré) — sinon la décision est traitée en `ombre` ;
4. élément exécutable (`auto`), pas de projet retiré, pas déjà un créneau actif pour lui ;
5. relevé de la machine frais (moins de 90 s) ;
6. **pas d'épisode collectif** : 5 conteneurs ou plus ont changé d'état en moins de 5 min sur la dernière demi-heure
   (reboot, sauvegarde Appdata, mise à jour automatique) → on attend ;
7. **pas de tâche planifiée en cours** sur la machine, marge de 15 min comprise (fenêtres déjà calculées par `maint.py`) ;
8. **anti-acharnement** : ce conteneur n'a pas déjà été redémarré par le pilote dans les 24 h. S'il est de nouveau
   `unhealthy`, le pilote n'agit plus : il alerte (« redémarré cette nuit, de nouveau en panne ») et l'enquête est jointe ;
9. **budget** : au plus 2 actions autonomes par machine sur 24 h glissantes (`BUDGET_24H`).

Verdict : `lancer`, `attendre` (réévalué au passage suivant) ou `écarter` (avec raison).

### 5.6 Enquête automatique (lecture seule)

À chaque décision portant sur un conteneur — y compris en `ombre`, y compris pour une boucle de redémarrage ou un conteneur
resté arrêté — le pilote joint un relevé :

- état, santé, nombre de redémarrages, image, depuis quand ;
- erreurs distinctes récentes de ce conteneur par la requête fixe `erreurs` du catalogue de `logs_ai.py` (Loki), 8 lignes
  au plus, expurgées (`util.redact`) ;
- contexte : tâche planifiée proche, contrôle de parité, épisode collectif.

Aucune commande n'est lancée sur une machine pour l'enquête. Elle s'affiche dans l'app et rejoint le rapport du matin. Elle
n'est **jamais** envoyée sur Telegram (un log peut contenir une adresse IP).

### 5.7 Dépôt dans l'agenda

- `agenda.approve(item_id, start=…, via="pilote")` : nouvelle valeur de `via`. L'agenda **revérifie lui-même** le mandat
  (il ne croit pas le pilote sur parole), puis suit le chemin existant : commandes relues dans le plan, grammaire, sceau.
- Le créneau porte `origin = "pilote"` et l'identifiant du mandat ; ce dernier entre dans le sceau **pour ces créneaux
  seulement**, afin de ne pas invalider les créneaux déjà validés à la main.
- `precheck` gagne un contrôle pour ces créneaux : « Mandat valide, classe non disjonctée, pas d'arrêt d'urgence » (échec →
  `périmé`). Les contrôles d'activité (visionnage, GPU) **s'appliquent** : un créneau du pilote n'est pas « forcé ».
- Aucun appel direct du pilote à `remedy` : il ne connaît que `agenda.approve` et `agenda.cancel`.

### 5.8 Disjoncteur

Un créneau `origin = "pilote"` qui finit en `échec` ou `à confirmer` **disjoncte sa classe** : retour en `ombre`, alerte,
message Telegram. `reporté` et `périmé` ne disjonctent pas (rien n'a été lancé). Réarmer = re-signer le mandat avec la
phrase secrète.

### 5.9 Arrêt d'urgence

Trois façons équivalentes, toutes sans phrase secrète :

- shell : `touch ~/.config/infradash/pilot.stop`
- Telegram : `/stop` (seul le compte autorisé)
- app : bouton « Arrêter le pilote » (`POST /api/pilot/stop`)

Effet : plus aucun dépôt ; les créneaux du pilote encore `planifié` passent à `annulé`. Une exécution **déjà en cours n'est
pas interrompue** (couper un redémarrage au milieu est pire que le laisser finir). Lever l'arrêt : dans l'app, avec la
phrase secrète ; jamais par Telegram.

### 5.10 Ce que l'utilisateur voit

- **Machines & conteneurs → Planning & crons**, nouvelle carte « Pilote » : par classe, le mode, l'échéance du mandat, le
  budget consommé, l'état du disjoncteur ; les dernières décisions avec leur raison et leur enquête ; bouton d'arrêt.
  Sur une décision d'ombre : bouton « Pas d'accord ».
- **Aujourd'hui** : une ligne « Pilote : N action(s) cette nuit » quand il y en a.
- **Rapport du matin** : section « Pilote » (actions faites, décisions d'ombre, enquêtes).
- **Telegram** : préavis avec bouton S'opposer, compte rendu (déjà assuré par les changements d'état de l'agenda),
  disjonction, `/stop`, `/pilote` (état en une ligne par classe). Le libellé distingue « lancé par le pilote ».
- API en lecture : `GET /api/pilot`.

## 6. Mise en service progressive

1. Livraison : la classe `redemarrage` est en `ombre`. Rien ne change dans le comportement.
2. Après 14 jours et 2 redémarrages manuels réussis : signature possible en `préavis`.
3. Passage en `autonome` quand l'utilisateur le décide (nouvelle signature).

## 7. Tests et documentation

- `tools/test-pilot.py`, sans réseau : `decide` (chaque refus, dans l'ordre), sceau et expiration du mandat, conditions de
  signature, budget, anti-acharnement, disjoncteur, arrêt d'urgence, comportement en instance de test. L'agenda y est
  remplacé par un témoin, comme `remedy` l'est dans `test-agenda.py`.
- Compléments dans `test-agenda.py` (`via="pilote"`, sceau avec mandat, contrôle de mandat) et `test-tgbot.py` (`/stop`,
  préavis, opposition, absence d'IP et de commande dans les messages).
- `README.md` : section datée. `CLAUDE.md` : règle amendée (section 3) et `test-pilot.py` ajouté à la ligne de vérification.

## 8. Laissé à qui construit

- Le découpage interne de `pilot.py` et le format exact des lignes de `data/pilot.jsonl`.
- La mise en page de la carte « Pilote » (dans le style des cartes existantes).
- La façon de reconnaître, dans `remedy-audit.jsonl`, une exécution manuelle réussie de nature « redémarrage ».
- Le texte exact des messages Telegram, dans le respect de la règle de confidentialité.

## 9. Choix faits par Claude, à confirmer à la lecture

Ces valeurs ne viennent pas de l'utilisateur ; ce sont des propositions :

- une seule classe dans ce projet (`redemarrage`) ; **le vidage du cache par le mover est repoussé** : il demande un ajout à
  la grammaire et une vérification d'un autre type (taux du cache, pas état d'un conteneur) ;
- boucle de redémarrage et conteneur arrêté : enquête seulement, pas d'action ;
- préavis de 15 min ; mandat de 90 jours ; 14 jours d'ombre ; 2 réussites manuelles ; budget de 2 actions par machine et par
  24 h ; un seul redémarrage autonome par conteneur et par 24 h ;
- les contrôles d'activité (visionnage, GPU) s'appliquent aussi aux actions du pilote ;
- l'arrêt d'urgence n'interrompt pas une exécution en cours ;
- signature et levée d'arrêt uniquement dans l'app, jamais par Telegram.
