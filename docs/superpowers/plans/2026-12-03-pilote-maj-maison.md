# Pilote, projet 3a : reconstruction des images maison — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ajouter au pilote une troisième classe, `maj_maison`, qui dépose au plus une reconstruction pure d'image maison du NAS (`build --pull` puis `up` de services nommés, projet sans base) dans le créneau calme de la nuit, en partageant l'unique dépôt de mise à jour de la nuit avec `maj_images`.

**Architecture:** la classe s'ajoute à `pilot.CLASSES`. Tout ce qui est aujourd'hui câblé sur la chaîne `"maj_images"` et vaut pour une mise à jour nocturne passe par un ensemble `pilot.MAJ_CLASSES = ("maj_images", "maj_maison")` et par des réglages lus dans `CLASSES[classe]` ; les règles propres (étapes admises, espace Docker, durée au pire) sont portées par la classe. La mémoire de la soirée (`nights`) porte la classe et n'est prise que par une classe qui peut déposer. L'agenda reste la seule porte d'exécution.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans framework, tests = scripts `tools/test-*.py` lancés par `python3 -I`.

**Spec:** `docs/superpowers/specs/2026-12-03-pilote-maj-maison-design.md` (validé par l'utilisateur le 2026-12-03). Designs dont il hérite : `2026-12-03-pilote-maj-images-design.md`, `2026-12-03-pilote-autonomie-design.md`.

## Global Constraints

- Règles de `CLAUDE.md`, mot pour mot : ne jamais assouplir la grammaire de `remedy.py` (`parse`) ni la liste des chemins autorisés ; aucune commande ajoutée (pas de `--no-deps`). `maint.py` et `vulns.py` ne sont pas modifiés.
- `remedy.execute_approved` et `remedy.undo_approved` ne sont reliées à aucune route HTTP. `via` et `actions` ne sont passés par aucune route HTTP. Aucune nouvelle route ; toute route `POST` exige l'en-tête `X-InfraDash: 1`.
- Le pilote n'agit que sur un élément proposé par `maint.py`, ne passe que par `agenda.approve(via="pilote", proposed=True, actions=…)`, n'appelle jamais `remedy` pour exécuter (`remedy.parse`, `remedy.all_actions`, `remedy._commands`, en lecture, sont permis).
- Seule classe ajoutée : `maj_maison` (accord de l'utilisateur du 2026-12-03). Un mandat d'une classe ne vaut pour aucune autre.
- Python 3 standard uniquement. Code, commentaires, interface et doc en français.
- Jamais de faux « corrigé » : machine non relue = « à confirmer » ; « remise » seulement si le retour arrière est fait et que `result.done` est exactement l'entier 0.
- Telegram et rapport du matin : phrases fixes ; aucune adresse IP, commande, version, nom d'image, détail de faille. Le titre passe par `tgbot.maj_title`.
- `INFRADASH_STAGING=1` : rien de déposé, rien d'exécuté, aucun message.
- Rien de `data/`, `logs/`, `~/.config/infradash` au dépôt ; les tests n'écrivent rien dans le `data/` du dépôt et ne dépendent pas de l'heure réelle.
- **Échec fermé** : entrée absente, illisible ou douteuse → « hors classe », « attendre » ou « écarter », jamais « lancer ».
- **Non-régression** : les contrôles existants (`test-pilot` 947, `test-agenda` 196, `test-tgbot` 130, `test-night` 81) restent verts sans être supprimés ni affaiblis. Verdicts et textes des classes `redemarrage` et `maj_images` inchangés mot pour mot, sauf ce que le partage de la nuit impose (texte « nuit déjà prise », tâche 4) ; toute assertion existante modifiée est justifiée dans le rapport.
- Valeurs fixées par la spec : celles de `maj_images` (plage 20 h – 23 h, préavis 3 h, marge 30 min, créneau dans `maint.NIGHT` et avant 8 h, opposition 7 jours, retenue 30 jours, 3 nuits, cohabitation 30 min, sauvegarde Appdata ≤ 26 h, santé < 150 s, 5 commandes au plus), plus : étapes `cd`/`build`/`up` seulement ; espace Docker libre ≥ 10 Gio (10 × 2³⁰ octets) sur le point de montage `/var/lib/docker`, relevé de 15 min au plus ; durée au pire 50 min par commande, fin avant 8 h.
- Chaque commit se termine par les deux lignes d'attribution données dans la consigne de la tâche. Aucun nom de modèle ailleurs.

## Review Focus

1. **Une suite plus lourde qu'une reconstruction pure, ou un projet avec base, entre dans la classe** (commande avec `sed`, `pull`, `docker pull` ou `rm` ; `up` sans service ; `up` d'un service non reconstruit ; base dans le même projet ; même image reconstruite deux fois dans un lot) → hors classe ou « écarter ». Tâches 1 et 3.
2. **Deux mises à jour la même nuit, une par classe** (les deux classes signées ; `nights` perdu ; redémarrage du serveur entre l'intention et le dépôt ; créneau de l'autre classe annulé dans la soirée) → un seul dépôt. Tâche 4.
3. **Une classe en ombre bloque l'autre, ou un ancien `pilot.json`** (entrées `nights` sans classe, écrites par `maj_images` en ombre) **est mal relu** → la classe signée dépose, l'ombre garde son journal, rien n'est perdu au chargement. Tâche 4.
4. **Le disque Docker** : entrée `/var/lib/docker` absente (Docker en dossier), relevé vieux de 16 min, valeur non numérique, 10 Gio moins un octet → « attendre », jamais « lancer » ; espace insuffisant à l'exécution → « reporté ». Tâches 2 et 3.
5. **Un `build` qui échoue à moitié** (étiquette déjà déplacée) est annoncé comme « rien n'a changé », ou un mandat `maj_images` dépose une reconstruction → disjonction et retenue de la seule classe `maj_maison` ; dépôt refusé sans mandat de la bonne classe. Tâches 2 et 5.

---

### Task 1: classe `maj_maison` — appartenance

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: `class_of`, `_forme_maj`, `_maj_images`, `item_steps`, `item_key`, `_ids_actions`, `_actions_de`, `maint._DB_RX`, `maint._RETIRED_RX`, `config.is_retired`, `remedy.parse` (étapes `build` : `services`, `cwd`).
- Produces:
  - `MAJ_CLASSES = ("maj_images", "maj_maison")` ; `MAISON_STEP_KINDS = ("cd", "build", "up")`.
  - `CLASSES["maj_maison"] = {"label": "Reconstruction d'images maison", "kinds": ("nas-custom", "lot"), "hosts": ("nas",), "audit_kinds": MAISON_STEP_KINDS, "preavis_s": 10800, "oppose_s": 604800, …}` ; chaque classe de `MAJ_CLASSES` porte aussi `"step_kinds"`, `"action_kind"` (`"nas-compose"` / `"nas-custom"`), `"lot_what"` (`"app"` / `"build"`), `"key_prefix"` (`"maj:"` / `"maison:"`), `"remote_ok"` (`True` exigé / non exigé).
  - `class_of(item, actions=None)` rend aussi `"maj_maison"` : genre `nas-custom` (une action, identifiant de l'élément = celui de l'action) ou lot `lot:nas:build:N` ; conditions 1 à 8 du § 5.2 de la spec (la condition 9 se contrôle à la décision, tâche 3, et à l'exécution, tâche 2). Un lot `app` ne peut pas être `maj_maison`, un lot `build` ne peut pas être `maj_images`.
  - `item_key(item)` : préfixe choisi par la classe visée par le genre de l'élément (`lot:nas:build:N` et `nas-custom` → `"maison:"`), même empreinte de la liste triée des actions.
  - `maison_images(steps) -> list | None` : pour chaque commande, les couples (dossier, service) reconstruits ; `None` si illisible (sert au contrôle « pas deux fois la même image »).
- Dans `_decisions`, un élément de classe `maj_maison` est ignoré jusqu'à la tâche 4 (rien dans le journal, aucun dépôt).

- [ ] **Step 1 : tests** (éléments construits par `maint.build_items` à partir d'actions écrites à la main, `remedy.all_actions` remplacé par un témoin) :
  - `nas-custom` simple, `cd X && docker compose build --pull app && docker compose up -d app` → `"maj_maison"` ; lot `lot:nas:build:1` de 2 actions de ce genre → `"maj_maison"` ;
  - `remote_ok` faux ou absent → toujours `"maj_maison"` ; `auto` faux → `None` ; même élément sur `homelab` → `None` ;
  - commande avec `sed`, avec `compose pull`, avec `docker pull`, avec `rm -f`, avec `tar` → `None` ; commande sans `build` (`cd` + `up`) → `None` ;
  - `build --pull` ou `up -d` sans service → `None` ; `build --pull a` puis `up -d a b` → `None` (service relancé sans être reconstruit) ; `build --pull a b` puis `up -d a` → `None` (service reconstruit non relancé) ; `build --pull a b` puis `up -d b a` → `"maj_maison"` (mêmes services, ordre indifférent) ; `build` dans un dossier et `up` dans un autre → `None` ;
  - trace de base (titre en `-db`, image `postgres`, base visible seulement dans une commande) → `None` ; projet retiré → `None` ; 6 commandes → `None` ;
  - lot dont deux commandes reconstruisent le même (dossier, service) → `None` ;
  - lot `build` dont un membre est de genre `nas-compose` → `None` ; lot `app` avec une commande `build` → `None` pour les deux classes ;
  - `item_key` : préfixe `maison:` ; même clé pour deux lots `build` de numéros différents et de mêmes actions ; un lot `app` et un lot `build` n'ont jamais la même clé ;
  - **non-régression** : tous les cas `maj_images` existants donnent le même résultat.
- [ ] **Step 2 :** lancer, constater l'échec. **Step 3 :** écrire (réglages lus dans `CLASSES[classe]`, pas de second `_maj_images` copié). **Step 4 :** `python3 -I tools/test-pilot.py`. **Step 5 :** commit « Pilote : classe maj_maison, appartenance ».

Règle retenue pour `up` et `build` d'une même commande : l'ensemble des services du `up` est **égal** à l'ensemble des services du `build` qui le précède dans le même dossier (c'est la lecture stricte de « `up` ⊇ `build` » : un service partageant l'image doit être nommé dans les deux).

### Task 2: agenda — contrôles étendus à la classe

**Files:** modifier `infradash/agenda.py`, `tools/test-agenda.py`.

**Interfaces:**
- Consumes: `pilot.MAJ_CLASSES`, `pilot.class_of`, `remedy.plan` (liste `checks` de la préparation : libellé, `ok`, `level`).
- Produces:
  - `approve` : la règle « ne se dépose qu'à une heure proposée » (`proposed=True`) vaut pour toute classe de `MAJ_CLASSES` ;
  - `_execute` : « pas de lancement sans retour arrière » vaut pour toute classe de `MAJ_CLASSES` ;
  - pour `maj_maison` seulement : si la préparation signale l'espace Docker insuffisant (contrôle existant de `remedy.preflight`, niveau `warn`), la commande n'est pas lancée — « reporté » si rien n'est parti, sinon arrêt du lot avec le décompte existant. La reconnaissance du contrôle se fait sans modifier la grammaire ni les seuils de `remedy.py` (un champ ajouté au contrôle par `remedy`, ou son libellé : au choix, à dire dans le rapport) ;
  - un échec à l'étape `build` porte `result.launched` vrai (comportement actuel à **prouver** par un test, à corriger sinon).

- [ ] **Step 1 : tests** (témoins de `remedy.plan` / `execute_approved`, comme les tests `maj_images` existants) : dépôt `maj_maison` sans `proposed=True` → refusé ; avec un mandat `maj_images` seul → refusé ; sans retour arrière → « reporté », rien lancé ; espace Docker insuffisant à la préparation → « reporté », rien lancé ; même cas pour `maj_images` → lancé comme aujourd'hui ; échec à l'étape `build` → `échec`, `launched` vrai ; `actions=` différent → refusé ; tous les cas `maj_images` existants inchangés.
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-agenda.py && python3 -I tools/test-remedy.py`. **Step 5 :** commit « Agenda : contrôles du pilote étendus à maj_maison ».

### Task 3: décision pure de la classe `maj_maison`

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: `decide`, `_decide_maj`, `_contexte_maj`, `night_slot`, `maj_targets`, `db_project`.
- Produces:
  - `decide(item, ctx)` avec `ctx["classe"] == "maj_maison"` : mêmes règles et même ordre que `maj_images` (y compris `db_project` : projet sans base, sinon écarter), plus deux clés de contexte **obligatoires pour cette classe seule** :
    - `docker_free` (octets libres, entier, ou `None`) et `docker_age_s` (âge du relevé en secondes, nombre fini, ou `None`) : `None`, mal typé, `docker_age_s > 900` ou `docker_free < 10 * 2**30` → « attendre » (raison fixe « espace Docker du NAS insuffisant ou non relevé ») ;
    - `worst_end_ok` (booléen strict) : faux → « attendre » (raison « le créneau ne finirait pas avant 8 h au pire ») ;
  - constantes `MAISON_DOCKER_MIN = 10 * 2**30`, `MAISON_DOCKER_AGE_S = 900`, `MAISON_WORST_CMD_S = 3000` ;
  - `worst_end_ok(slot, n_cmd, now_local) -> bool` : pure ; vrai si `slot + n_cmd × 3000 s` tombe avant le prochain 8 h local qui suit `slot`.
- `maj_targets` et `db_project` lisent les étapes `build` et `up` comme ils lisent `pull` et `up`.

- [ ] **Step 1 : tests** : contexte complet → « lancer » ; chaque clé nouvelle absente, `None`, booléen à la place d'un nombre, NaN, infini → jamais « lancer » ; 10 Gio moins un octet → « attendre », 10 Gio pile → règle passée ; relevé de 900 s → passé, 901 s → « attendre » ; `worst_end_ok` : 1 commande à 07 h 09 → vrai, à 07 h 11 → faux ; 5 commandes à 03 h 49 → vrai, à 03 h 51 → faux ; nuit du changement d'heure (mars et octobre) sans exception ; base dans le projet → « écarter » ; un contexte `maj_images` avec ou sans les clés nouvelles → verdict inchangé ; `redemarrage` inchangé.
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-pilot.py`. **Step 5 :** commit « Pilote : décision de la classe maj_maison ».

### Task 4: boucle du soir et partage de la nuit

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: `_decisions`, `_decisions_maj`, `_maj_item`, `_ctx_maj`, `_deposit_maj`, `_notice_maj`, `_free_night`, `pending_notices`, `notice_sent`, `oppose`, `public`, `manual_ok_count`, relevé `STATE["slow"]["nas_sched"]` (`df` : liste de `{source, size, used, avail, target}`, date `t`).
- Produces:
  - la boucle du soir traite les éléments de chaque classe de `MAJ_CLASSES` ; ordre dans un même passage : `maj_images` puis `maj_maison` ;
  - `_P["nights"][soirée]` porte `"classe"` ; une entrée sans classe (ancien fichier) se lit `maj_images` ;
  - **nuit commune** : elle n'est écrite dans `nights` que par une classe dont le mode effectif est préavis ou autonome. Une classe en ombre mémorise son élément du soir dans `_P["ombres"][soirée][classe]` (même forme, jamais `deposited`), sans effet sur l'autre classe. Une entrée `nights` non déposée dont la classe est aujourd'hui en ombre ne prend pas la nuit ;
  - `night_taken` pour un élément : une entrée `nights` de la soirée d'une autre clé (toute classe de `MAJ_CLASSES`, déposée ou dont la classe peut déposer), ou un créneau du pilote d'une classe de `MAJ_CLASSES` (ou de classe illisible) créé dans la soirée, même annulé ;
  - premier retenu, premier servi : aucune classe ne déloge une soirée retenue par l'autre ;
  - contexte de `maj_maison` : `docker_free` et `docker_age_s` lus dans `nas_sched` (entrée `target == "/var/lib/docker"`, `avail` ; âge = maintenant − `t`), `worst_end_ok` calculé avec le nombre de commandes de l'élément ; `faits` du journal enrichis de `docker_free` et `worst_end_ok` pour cette classe ;
  - `pending_notices()`, `notice_sent`, `oppose`, `public()["classes"][…]["tonight"]`, l'abandon d'un préavis : valent pour les deux classes, chacune avec sa clé (`item_key`) ;
  - `manual_ok_count("maj_maison")` : ne compte qu'une exécution dont une étape est `build` ; celui de `maj_images` inchangé.

- [ ] **Step 1 : tests** (horloge simulée) : `maj_maison` autonome seule → un `approve(item_id, start=créneau, via="pilote", proposed=True, actions=…)` ; les deux classes autonomes avec un candidat chacune au même passage → un seul dépôt, celui de `maj_images`, et `maj_maison` « attendre : nuit déjà prise » ; `maj_maison` retient à 20 h 05, candidat `maj_images` apparu à 21 h → `maj_maison` garde la nuit ; `maj_images` en ombre + `maj_maison` autonome → `maj_images` journalise « aurait lancé », `maj_maison` dépose ; les deux en ombre → une ligne chacune, aucun dépôt ; `nights` perdu après un dépôt `maj_maison` → pas de dépôt `maj_images` (créneau vu dans l'agenda), et inversement ; créneau de l'autre classe annulé dans la soirée → nuit toujours prise ; ancien `pilot.json` avec `nights` sans classe → relu `maj_images`, rien perdu, `recharger()` stable ; opposition à un préavis `maj_maison` → soirée libérée pour les deux classes ; arrêt d'urgence → rien déposé, préavis retirés ; instance de test → rien ; relevé `nas_sched` sans entrée `/var/lib/docker`, ou vieux de 16 min → « attendre » dans le journal ; `manual_ok_count("maj_maison")` : exécution `cd`+`up` non comptée, `cd`+`build`+`up` comptée ; tous les tests `maj_images` de la boucle du soir inchangés.
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-pilot.py`. **Step 5 :** commit « Pilote : boucle du soir de maj_maison et nuit partagée ».

### Task 5: après le résultat — disjoncteur, retenue, cohabitation

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: `_finished`, `_finished_maj`, `_trip`, `_hold`, `_maj_recent`, `_retour_maj`, `_runs`.
- Produces:
  - `_finished` aiguille toute classe de `MAJ_CLASSES` vers les suites d'une mise à jour, pour **sa** classe : disjonction, mandat et compteurs de cette classe seule ; retenues communes ;
  - textes de `_trip`, de l'abandon à la 3e nuit et de l'essai manqué : phrases fixes avec « reconstruction d'image maison » pour `maj_maison` (constante `MAISON_QUOI`), celles de `maj_images` inchangées mot pour mot ;
  - `maj_recent` (classe `redemarrage`) : compte aussi un créneau `maj_maison` en cours ou fini depuis moins de 30 min ;
  - une action retenue écarte l'élément qui la contient quelle que soit sa classe.

- [ ] **Step 1 : tests** : échec lancé `maj_maison` → `maj_maison` en ombre et mandat effacé, `maj_images` et `redemarrage` intactes (mandat, mode, compteurs), actions retenues ; échec lancé `maj_images` → `maj_maison` intacte ; `à confirmer` → disjonction ; 3 `reporté` → une alerte, « écarter » ensuite ; `fait` → compteur remis à zéro ; message de disjonction : « remise » seulement si `undo == "fait"` et `done` est l'entier 0, ni version, ni image, ni adresse ; un conteneur reconstruit il y a 10 min → `redemarrage` « attendre », 40 min → règles normales ; entrée de classe illisible → comportement existant inchangé.
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-pilot.py && python3 -I tools/test-agenda.py`. **Step 5 :** commit « Pilote : suites d'une reconstruction (disjoncteur par classe, retenue, cohabitation) ».

### Task 6: Telegram et rapport du matin

**Files:** modifier `infradash/tgbot.py`, `infradash/night.py`, `tools/test-tgbot.py`, `tools/test-night.py`.

**Interfaces:**
- Consumes: `pilot.pending_notices()` (`classe`, `at`, `slot`), `pilot._runs()`, `pilot.MAJ_CLASSES`.
- Produces:
  - `notice_text` pour `maj_maison` : « 🤖 <b>{titre par `maj_title`}</b>\nReconstruction prévue cette nuit à {HH:MM du créneau}. Sans opposition avant {HH:MM de l'échéance}, elle sera planifiée. », même bouton ; heure illisible → pas d'envoi ; textes `maj_images` et `redemarrage` inchangés ;
  - accusé d'opposition « 7 jours », comptes rendus de créneau (`entry_text`, `/agenda`) et `/pilote` : mêmes phrases fixes que `maj_images`, avec « reconstruction » pour `maj_maison` ;
  - texte d'aide de `tgbot` (« les images maison se valident dans l'app ») mis en accord avec la nouvelle classe ;
  - `night.pilot_lines` : décisions `maj_maison` prises depuis 20 h, titre fixe « une reconstruction d'image maison », états identiques à `maj_images` (« faite », « défaite », « partiel », « à confirmer », « interrompue après lancement »).

- [ ] **Step 1 : tests** : texte exact du préavis ; titre avec version, tag, CVE, HTML, adresse → rien ne passe ; compte rendu d'un échec dont le détail contient une commande `docker compose build` et une adresse → phrase fixe seule ; préavis et comptes rendus `maj_images` et `redemarrage` inchangés mot pour mot ; `/pilote` à trois classes ; `pilot_lines` : décision `maj_maison` à 20 h 00 incluse, à 19 h 59 exclue ; aucune suite `\d+\.\d+` dans les phrases.
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-tgbot.py && python3 -I tools/test-night.py`. **Step 5 :** commit « Telegram et rapport du matin : reconstructions du pilote ».

### Task 7: interface

**Files:** modifier `static/js/views.js`, `static/css/today.css` si besoin.

**Interfaces:**
- Consumes: `GET /api/pilot` (`classes[]`, `tonight`, `holds`, `decisions[].classe`, `decisions[].faits`, `runs[]`).
- Produces: la carte « Pilote » traite `maj_maison` comme `maj_images` (ligne « Cette nuit », libellé « lancements sur 24 h », états des créneaux, faits de la décision) ; faits propres affichés : « Espace Docker libre : n Gio » et « Fin au pire avant 8 h : oui / non » ; « nuit déjà prise par une autre mise à jour » lisible dans la décision ; sous les boutons de signature de `maj_maison`, le rappel fixe : « Le retour arrière remet l'image d'avant, pas les données. Une reconstruction retélécharge ses dépendances : le résultat n'est pas strictement la même application. » Tout texte venu du serveur est échappé avec l'utilitaire existant.

- [ ] **Step 1 :** écrire. **Step 2 :** `for f in static/js/*.js; do node --check "$f" || echo "ÉCHEC $f"; done`.
- [ ] **Step 3 :** contrôle visuel en instance de test (Playwright, charge d'exemple interceptée : trois classes, `maj_maison` en préavis avec `tonight`, une décision `maj_maison` avec ses faits, une décision « nuit déjà prise », un titre contenant `<script>`), captures bureau et iPad, aucune erreur console, serveur arrêté.
- [ ] **Step 4 :** commit « Pilote : carte pour la classe maj_maison ».

### Task 8: documentation

**Files:** modifier `README.md`, `CLAUDE.md`.

- `README.md` : section datée « Pilote — projet 3a : reconstruction des images maison (2026-12-03) », dans la forme de la section du projet 2 : ce qui entre dans la classe (les 9 conditions) et ce qui reste à la main (projet avec base et pourquoi `--no-deps` manque, correction plus lourde qu'une reconstruction), partage de la nuit (l'ombre ne la prend pas, premier retenu premier servi, `maj_images` d'abord), règles propres (espace Docker, Docker en dossier → la classe attend toujours, durée au pire), suites d'un échec, **limites du § 6 de la spec**, mise en service progressive, commandes de vérification sur le homelab (dont celle qui montre l'entrée `/var/lib/docker` du relevé). Chaque nombre est relu dans le code. La phrase du projet 2 « images maison : hors classe » est mise à jour.
- `CLAUDE.md`, règle « Pilote », « Classes en service » : ajouter « et `maj_maison` (accord de l'utilisateur du 2026-12-03 : reconstruction pure `build --pull` / `up` de services nommés, NAS, projets sans base de données) ».

- [ ] **Step 1 :** rédiger. **Step 2 :** la ligne complète « Vérifications faisables sans réseau » de `CLAUDE.md` — attendu : aucun `ÉCHEC`. **Step 3 :** commit « Pilote, projet 3a : README et règles du projet ».
