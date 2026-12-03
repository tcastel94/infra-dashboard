# Pilote, projet 2 : mises à jour d'images — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ajouter au pilote une deuxième classe, `maj_images`, qui dépose chaque nuit au plus une mise à jour d'images du NAS (seule ou en lot « applications »), hors base de données, dans le créneau calme proposé par le plan.

**Architecture:** la classe s'ajoute à `pilot.CLASSES` ; le socle (mandat, modes, disjoncteur, arrêt d'urgence, journal) est partagé, l'état et les compteurs deviennent propres à chaque classe. `decide` est découpée en tronc commun + règles par classe. L'agenda reste la seule porte d'exécution et gagne deux contrôles stricts réservés aux dépôts du pilote.

**Tech Stack:** Python 3 standard (aucun pip), JavaScript sans framework, tests = scripts `tools/test-*.py` lancés par `python3 -I`.

**Spec:** `docs/superpowers/specs/2026-12-03-pilote-maj-images-design.md` (validé par l'utilisateur le 2026-12-03). Design du socle : `docs/superpowers/specs/2026-12-03-pilote-autonomie-design.md`.

## Global Constraints

- Règles de `CLAUDE.md`, mot pour mot : ne jamais assouplir la grammaire de `remedy.py` (`parse`) ni la liste des chemins autorisés ; aucune commande ajoutée.
- `remedy.execute_approved` et `remedy.undo_approved` ne sont reliées à aucune route HTTP. `via` n'est passé par aucune route HTTP. Aucune nouvelle route d'exécution ; toute route `POST` exige l'en-tête `X-InfraDash: 1`.
- Le pilote n'agit que sur un élément proposé par `maint.py`, ne passe que par `agenda.approve(via="pilote")`, n'appelle jamais `remedy` pour exécuter (`remedy.parse` et `remedy.all_actions`, en lecture, sont permis).
- Python 3 standard uniquement. Code, commentaires, interface et doc en français.
- Jamais de faux « corrigé » : machine non relue = « à confirmer ».
- Telegram : seul le `chat_id` configuré ; aucun message avec adresse IP, commande, détail de faille, version vulnérable ni extrait de log.
- `INFRADASH_STAGING=1` : rien de déposé, rien d'exécuté, aucun message.
- Rien de `data/`, `logs/`, `~/.config/infradash` au dépôt ; les tests n'écrivent rien dans le `data/` du dépôt.
- **Échec fermé** : entrée absente, illisible ou douteuse → « hors classe », « attendre » ou « écarter », jamais « lancer ».
- **Non-régression** : les contrôles existants de la classe `redemarrage` (`tools/test-pilot.py`, 414 contrôles) restent verts sans être supprimés ni affaiblis ; une assertion existante modifiée doit être justifiée dans le rapport.
- Valeurs fixées par la spec : plage de décision 20 h – 23 h (heure locale de `maint`) ; préavis 3 h ; dépôt au plus tard 30 min avant le créneau ; créneau dans `maint.NIGHT` et avant le lendemain 8 h ; opposition 7 jours ; un dépôt par nuit ; retenue 30 jours ; 3 nuits sans lancement → abandon ; cohabitation 30 min ; sauvegarde Appdata ≤ 26 h ; relevé de santé < 150 s ; étapes permises `cd`, `pull`, `up` ; 5 commandes au plus ; machine `nas` seulement.
- Chaque commit se termine par les deux lignes d'attribution données dans la consigne de la tâche. Aucun nom de modèle ailleurs.

## Review Focus

1. **Une base cachée dans un lot ou sous un nom neutre** (lot dont un seul membre est une base ; élément de priorité haute, `remote_ok` vrai, qui est une base ; commande `up -d` sans service) → hors classe. Tâche 1.
2. **Le plan change entre le préavis de 20 h et le dépôt de 23 h** (contenu du lot ou créneau différent) → aucun dépôt, la décision repart de zéro. Tâches 3 et 5.
3. **Un ancien `data/pilot.json` du projet 1** (sans classe dans `acted`, « pas d'accord » globaux, pas de retenues) → chargé sans perdre mandat, mode ni compteur d'ombre de `redemarrage`. Tâche 2.
4. **Un échec de mise à jour ne doit ni couper `redemarrage`, ni être retenté la nuit suivante**, y compris si l'action revient dans un lot de numéro différent, y compris après redémarrage du serveur. Tâche 6.
5. **Horloge et bords de plage** : 19 h 59, 20 h 00, 22 h 59, 23 h 00, passage à l'heure d'été ou d'hiver, créneau à 23 h 30 (hors `NIGHT`), créneau du surlendemain → pas de dépôt hors règle. Tâches 4 et 5.

---

### Task 1: classe `maj_images` — appartenance

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: `maint.build_items`, `maint._DB_RX`, `maint._RETIRED_RX`, `remedy.all_actions()`, `remedy._commands(a)`, `remedy.parse(host, cmd)` (lève `remedy.Refused`), `config.is_retired`.
- Produces:
  - `CLASSES["maj_images"] = {"label": "Mise à jour d'images hors base de données", "kinds": ("nas-compose", "lot"), "hosts": ("nas",), "audit_kinds": ("cd", "pull", "up"), ...}` ; les réglages propres (préavis, opposition) sont ajoutés aux tâches 4 et 5.
  - `MAJ_STEP_KINDS = ("cd", "pull", "up")`, `MAJ_MAX_CMDS = 5`.
  - `item_steps(item, actions=None) -> list[dict] | None` : toutes les étapes de toutes les commandes de toutes les actions de l'élément (`[{"aid", "kind", "cwd", "services"}]`), ou `None` si une action manque, si `parse` refuse ou lève. `actions=None` → `remedy.all_actions()`.
  - `class_of(item, actions=None) -> "redemarrage" | "maj_images" | None`, seule porte, conditions 1 à 6, 8 et 9 du § 5.2 de la spec (la condition 7 se contrôle à la décision, tâche 4, et à l'exécution, tâche 3).
  - `item_key(item) -> str` : pour `maj_images`, `"maj:" + sha256` (16 caractères hexadécimaux) de la liste triée des identifiants d'actions ; pour `redemarrage`, l'identifiant de l'élément. `""` si illisible.
- Dans `_decisions`, un élément de classe `maj_images` est ignoré jusqu'à la tâche 5 (rien dans le journal, aucun dépôt).

- [ ] **Step 1 : tests** (éléments construits par `maint.build_items` à partir d'actions écrites à la main, `remedy.all_actions` remplacé par un témoin) :
  - `nas-compose` simple, `cd X && docker compose pull app && docker compose up -d app` → `"maj_images"` ;
  - lot `lot:nas:app:1` de 2 actions de ce genre → `"maj_images"` ; `lot:nas:db:1`, `lot:nas:build:1` → `None` ;
  - même élément sur `homelab` → `None` ; `auto` faux → `None` ; `remote_ok` absent, `False`, `1` → `None` ;
  - priorité haute dont l'image est `postgres:16` (donc `remote_ok` vrai) → `None` ; lot dont un seul membre a un titre en `-db` → `None` ; base visible seulement dans une commande → `None` ;
  - commande avec `sed`, avec `build`, avec `tar` → `None` ; commande refusée par `parse` → `None` ; action absente de `all_actions` → `None` ;
  - `up -d` sans service, ou `pull` sans service → `None` ;
  - projet retiré → `None` ; 6 commandes → `None` ;
  - `item_key` : même clé pour deux lots de numéros différents et de mêmes actions ; clé différente si une action change ; ordre des actions indifférent ;
  - un élément `restart:nas:x` donne toujours `"redemarrage"` et sa clé est son identifiant ;
  - `pilot.run()` avec un élément `maj_images` présent : aucun appel à l'agenda, aucune ligne de journal.
- [ ] **Step 2 :** `python3 -I tools/test-pilot.py` — attendu : échec sur les nouveaux contrôles.
- [ ] **Step 3 :** écrire `item_steps`, étendre `class_of`, écrire `item_key`, ignorer la classe dans `_decisions`.
- [ ] **Step 4 :** `python3 -I tools/test-pilot.py && python3 -I tools/test-agenda.py` — attendu : tout vert.
- [ ] **Step 5 :** commit « Pilote : classe maj_images, appartenance ».

### Task 2: état et compteurs par classe

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: tâche 1.
- Produces:
  - chaque entrée de `_P["acted"]` porte `"classe"` ; une entrée sans classe (ancien fichier) vaut `"redemarrage"` ;
  - le budget et la règle « déjà redémarré il y a moins de 24 h » de `redemarrage` ne comptent que les entrées de sa classe ;
  - `_P["disagree"]` : `{decision_id: {"t": float, "classe": str}}` ; une ancienne valeur numérique vaut `{"t": valeur, "classe": "redemarrage"}` ; `_disagreements(now, classe)` ;
  - `_P["holds"] = {action_id: {"t": float, "titre": str}}` (retenues, tâche 6) et `_P["nights"] = {}` (choix de la soirée, tâche 5), chargés vides si absents, bornés au chargement ;
  - `_trip(classe, …)` ne touche que la classe donnée ; `_finished` prend la classe dans `mandate.classe` de l'entrée ;
  - `public()["classes"]` : une ligne par classe de `CLASSES` ; `budget` propre à la classe ; `can` calculé avec les « pas d'accord » de la classe.
- La classe `maj_images` est créée en ombre au premier chargement, avec `shadow_since` = maintenant, sans toucher à l'état de `redemarrage`.

- [ ] **Step 1 : tests** : un `pilot.json` au format du projet 1 (mandat `redemarrage` scellé en préavis, `acted` sans classe, un « pas d'accord » numérique) est chargé : mode, mandat valide, `shadow_since` et `mode_since` inchangés ; `maj_images` apparaît en ombre avec `shadow_since` récent ; le « pas d'accord » bloque la signature de `redemarrage` et pas celle de `maj_images` ; une disjonction de `maj_images` laisse `redemarrage` en préavis avec son mandat ; une entrée `acted` de classe `maj_images` ne consomme pas le budget de `redemarrage` ; `public()` liste 2 classes ; fichier tronqué ou `holds` non-dictionnaire → chargé sans lever, retenues vides.
- [ ] **Step 2 :** lancer, constater l'échec.
- [ ] **Step 3 :** écrire la migration au chargement et les compteurs par classe.
- [ ] **Step 4 :** `python3 -I tools/test-pilot.py && python3 -I tools/test-tgbot.py && python3 -I tools/test-night.py`.
- [ ] **Step 5 :** commit « Pilote : état, budget et pas d'accord par classe ».

### Task 3: agenda — dépôt à l'heure annoncée, actions exposées, pas de lancement sans retour arrière

**Files:** modifier `infradash/agenda.py`, `tools/test-agenda.py`.

**Interfaces:**
- Consumes: `pilot.class_of`, `pilot.mandate_ok`, `pilot.stopped` (existants).
- Produces:
  - `approve(item_id, start=T, via="pilote", proposed=True)` : refusé (`{"ok": False, "error": …}`) si `T` n'est pas le début (à 1 s près) d'un des créneaux actuellement proposés pour l'élément (`it["slots"]`). `via="pilote"` sans `proposed` (dépôt immédiat de `redemarrage`) : comportement inchangé. Pour un élément de classe `maj_images`, `via="pilote"` sans `proposed=True` est refusé.
  - chaque entrée porte `"actions"` = liste triée des identifiants d'actions de ses unités ; `_pub` l'expose (donc `all_entries()` et `public()`).
  - exécution d'un créneau dont `mandate.classe == "maj_images"` : une commande n'est lancée que si la préparation de `remedy` annonce un retour arrière automatique possible (`p["undo"]` non vide). Sinon rien n'est lancé pour cette commande ni pour les suivantes ; si aucune commande n'a été lancée, le créneau finit `reporté` avec la raison (`p["undo_why"]`) et `result.launched` faux ; si des commandes précédentes ont été faites, elles sont vérifiées normalement et le détail dit ce qui n'a pas été lancé. Les créneaux validés par l'utilisateur et ceux de `redemarrage` ne changent pas.
- Le sceau (`seal`) d'une entrée existante ne doit pas changer : `actions` n'entre pas dans le sceau (le test du MAC figé reste vert).

- [ ] **Step 1 : tests** : dépôt pilote avec l'heure de `slots[0]` → accepté, `origin == "pilote"`, `start` = heure donnée ; heure de `slots[1]` → accepté ; heure décalée de 10 min → refusé ; `slots` vide → refusé ; élément `maj_images` déposé avec `start=now` sans `proposed` → refusé ; mandat de `redemarrage` seul, élément `maj_images` → refusé ; `all_entries()[0]["actions"]` = identifiants triés ; MAC figé inchangé ; exécution `maj_images` avec `undo` vide à la 1re commande → `reporté`, `execute_approved` jamais appelé, `launched` faux ; `undo` vide à la 2e commande → 1re vérifiée, 2e non lancée ; même situation pour un créneau validé par l'utilisateur → lancé comme avant.
- [ ] **Step 2 :** lancer, constater l'échec.
- [ ] **Step 3 :** écrire.
- [ ] **Step 4 :** `python3 -I tools/test-agenda.py && python3 -I tools/test-pilot.py && python3 -I tools/test-tgbot.py`.
- [ ] **Step 5 :** commit « Agenda : dépôt du pilote à l'heure proposée, actions exposées, pas de mise à jour sans retour arrière ».

### Task 4: décision pure de la classe `maj_images`

**Files:** modifier `infradash/pilot.py`, `infradash/nas.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: tâches 1 et 2.
- Produces:
  - constantes `MAJ_FROM_H = 20`, `MAJ_TO_H = 23`, `MAJ_MORNING_H = 8`, `MAJ_HOLD_DAYS = 30`, `MAJ_MAX_NIGHTS = 3` ;
  - `decide(item, ctx)` : même signature, mêmes verdicts ; tronc commun puis règles de la classe (`ctx["classe"]`). Pour `redemarrage`, verdicts et raisons identiques à aujourd'hui, mot pour mot ;
  - `night_slot(item, now_local) -> float | None` : heure de début de `slots[0]` si elle tombe dans `maint.NIGHT`, après maintenant et avant le lendemain `MAJ_MORNING_H` h, et si la confiance de l'élément n'est pas `faible` ; sinon `None`. Pure ; `now_local` est une date avec fuseau (celui de `maint`) ;
  - clés de contexte de la classe, toutes obligatoires (une clé absente ou d'un mauvais type → « écarter, contexte incomplet ») : `hour` (heure locale, 0-23), `slot` (résultat de `night_slot` ou `None`), `held` (une action de l'élément est retenue), `night_taken` (un dépôt de la classe ou un autre élément retenu pour cette nuit), `host_busy_night` (un créneau planifié ou en cours sur le NAS cette nuit, toutes origines), `db_project` (`True`, `False` ou `None` si indéterminable), `targets_ok` (tous les conteneurs concernés relevés en marche et non `unhealthy`, relevé de santé frais), `nights_failed` (nuits sans lancement pour cet élément), plus les clés communes existantes (`stopped`, `tripped`, `retired`, `active_entry`, `skip_until`, `host_fresh`, `mass`, `parity`, `backup_age_h`, `now`) ;
  - ordre des règles : celui du § 5.5 de la spec, précédé de « `db_project` n'est pas `False` → écarter, projet avec base de données ou projet introuvable » et suivi de « `nights_failed >= MAJ_MAX_NIGHTS` → écarter, à traiter à la main » ;
  - `nas.py` : chaque conteneur du relevé porte `"service"` (étiquette `com.docker.compose.service`, `""` si absente), à côté de `"project"` ;
  - `maj_targets(steps, containers) -> list[dict] | None` : conteneurs du relevé dont `(project, service)` correspond aux services nommés des étapes ; `None` si un service est introuvable. `db_project(steps, containers) -> bool | None` : vrai si un conteneur d'un des projets concernés a une image ou un nom reconnu par `maint._DB_RX`.

- [ ] **Step 1 : tests** de `decide` (un contrôle par règle, plus l'ordre : une sauvegarde trop vieille ET une plage horaire fermée → raison de la plage) : heures 19, 20, 22, 23 ; `held` ; `slot` `None` ; `night_taken` ; `host_busy_night` ; sauvegarde 27 h, absente, non numérique ; parité `en_cours`, `en_pause`, `inconnu` ; panne de masse ; `targets_ok` faux ; `db_project` `True` et `None` ; `nights_failed` 3 ; chaque clé retirée tour à tour → « écarter » ; `hour` valant `True`, `"20"`, `24` → « écarter ». Tests de `night_slot` : 03 h 10 cette nuit → heure ; 23 h 30 → `None` ; 03 h 10 dans deux nuits → `None` ; créneau passé → `None` ; `slots` absent, vide, mal formé → `None` ; confiance `faible` → `None` ; nuit du changement d'heure (deux dates construites avec le fuseau) → pas d'exception. Tests de `maj_targets` et `db_project` sur des relevés écrits à la main (service introuvable, projet avec `postgres`, projet sans base, relevé non-liste). Non-régression : tous les contrôles `decide` existants de `redemarrage` passent en ajoutant seulement `classe` au contexte de test.
- [ ] **Step 2 :** lancer, constater l'échec.
- [ ] **Step 3 :** écrire.
- [ ] **Step 4 :** `python3 -I tools/test-pilot.py && python3 -m py_compile infradash/*.py`.
- [ ] **Step 5 :** commit « Pilote : décision de la classe maj_images ».

### Task 5: boucle du soir — choix, ombre, préavis de 3 h, dépôt à l'heure annoncée

**Files:** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: tâches 1 à 4 ; `agenda.approve(item_id, start=T, via="pilote", proposed=True)`.
- Produces:
  - réglages par classe dans `CLASSES` : `"preavis_s"` (900 / 10800) et `"oppose_s"` (86400 / 604800) ; `MAJ_MIN_LEAD_S = 1800` ;
  - `_ctx` construit les clés de la tâche 4 pour un élément `maj_images` (heure locale de `maint.TZ`) ;
  - mémoire de la soirée `_P["nights"][<date locale de la soirée, "AAAA-MM-JJ">] = {"key": item_key, "actions": [...], "slot": T, "deposited": bool}` : le premier élément de la classe dont le verdict est « lancer » est retenu pour la soirée ; les autres reçoivent « attendre : un élément déjà retenu pour cette nuit ». Entrées de plus de 7 jours purgées ;
  - tout ce qui était rattaché à l'identifiant d'élément (essais, opposition, préavis, journal) l'est à `item_key(item)` pour cette classe ;
  - préavis : créé à la décision, `at` = envoi réel + 3 h ; dépôt quand ce délai est écoulé, si le verdict est toujours « lancer », si l'élément présent a la même clé et si `T` figure toujours dans ses créneaux proposés, et si `T - maintenant >= MAJ_MIN_LEAD_S` ; sinon le préavis est retiré et la soirée libérée (pas de dépôt) ;
  - autonome : dépôt dès la décision, mêmes vérifications ;
  - **écriture d'intention** : `nights[...]` (avec les actions) est enregistré sur disque avant l'appel à `agenda.approve` ;
  - `pending_notices()` rend, pour cette classe, `{"item_id", "tok", "title", "host", "classe", "at", "slot"}` (`slot` = heure du créneau) ; `oppose(tok)` applique `oppose_s` de la classe ; `public()["classes"][i]` gagne `"tonight"` (`None` ou `{"title", "slot", "deposited"}`) pour `maj_images` ;
  - hors plage 20 h – 23 h : aucune ligne de journal pour la classe, aucun préavis créé ; un préavis en cours à 23 h suit sa règle de délai.
- La boucle et les préavis de `redemarrage` ne changent pas.

- [ ] **Step 1 : tests** (horloge du test réglée sur une date et une heure locales) : ombre à 20 h 05 → une ligne « aurait lancé » avec le créneau, aucun appel à l'agenda, pas de seconde ligne au passage suivant ; deux éléments éligibles → un seul retenu, l'autre « attendre », choix stable sur 10 passages ; autonome → un seul `approve`, avec `start` = créneau annoncé, `proposed=True` ; second passage → pas de second dépôt ; le lendemain soir → nouveau dépôt possible ; préavis : rien avant l'envoi, rien à 2 h 59 après l'envoi, dépôt à 3 h 01 ; opposition → rien, et rien pendant 7 jours, puis de nouveau candidat ; contenu du lot changé avant le dépôt → pas de dépôt, préavis retiré ; créneau disparu des propositions → pas de dépôt ; préavis envoyé à 22 h 50 pour un créneau à 00 h 10 → abandonné (moins de 30 min de marge au moment du dépôt) ; 19 h 59 et 23 h 00 → aucune décision ; arrêt d'urgence à 21 h → préavis retiré, rien déposé ; instance de test → rien ; `nights` écrit sur disque avant `approve` (témoin qui relit le fichier pendant l'appel) ; `approve` qui refuse ou lève → pas de boucle de dépôts, essai compté.
- [ ] **Step 2 :** lancer, constater l'échec.
- [ ] **Step 3 :** écrire.
- [ ] **Step 4 :** `python3 -I tools/test-pilot.py && python3 -I tools/test-tgbot.py`.
- [ ] **Step 5 :** commit « Pilote : boucle du soir de la classe maj_images ».

### Task 6: après le résultat — disjoncteur, retenue, nuits sans lancement, cohabitation

**Files:** modifier `infradash/pilot.py`, `server.py`, `tools/test-pilot.py`.

**Interfaces:**
- Consumes: entrée d'agenda avec `actions`, `mandate.classe`, `result.launched`, `result.undo` (tâche 3) ; `_P["holds"]`, `_P["nights"]` (tâches 2 et 5).
- Produces:
  - `_finished` pour une entrée `maj_images` : `fait` → compté ; `échec` lancé ou `à confirmer` → disjonction de `maj_images` seule + retenue de chaque action de l'entrée (30 jours) ; `reporté`, `périmé`, `échec` sans lancement → une nuit sans lancement de plus pour la clé de l'élément ; `annulé`, `simulé` → rien. Si l'entrée n'a pas d'`actions` lisibles, les actions sont celles de l'écriture d'intention de la soirée ; si rien n'est lisible, la classe disjoncte quand même ;
  - message de disjonction (texte fixe, sans nom d'image ni version) : dit si l'ancienne version a été remise et relue en marche (`result.undo == "fait"`), ou que l'état est à vérifier dans l'app ;
  - `MAJ_COOL_S = 1800` : la classe `redemarrage` répond « attendre » pour un conteneur concerné par un créneau `maj_images` fini sur le NAS depuis moins de 30 min (nouvelle clé de contexte obligatoire `maj_recent`, booléenne) ;
  - `release_hold(action_id) -> {"ok": bool}` et route `POST /api/pilot/release` (en-tête `X-InfraDash: 1`, corps `{"action": "<id>"}`, sans phrase secrète : cela ne lance rien) ; `public()["holds"] = [{"action", "titre", "until"}]` ;
  - alerte unique « à traiter à la main » à la 3e nuit sans lancement.

- [ ] **Step 1 : tests** : échec lancé → `maj_images` en ombre et mandat effacé, `redemarrage` intacte, actions retenues ; la nuit suivante, après réarmement simulé, un lot de numéro différent contenant une action retenue → « écarter » ; retenue toujours là après `recharger()` ; retenue expirée à 30 jours ; `release_hold` → de nouveau candidat ; `à confirmer` sans `result` → disjonction ; entrée sans `actions` → actions prises dans `nights` ; 3 `reporté` de suite → une seule alerte, « écarter » ensuite ; un `fait` remet le compteur à zéro ; message de disjonction sans adresse IP, sans nom d'image, avec « remise » seulement si `undo == "fait"` ; cohabitation : élément `restart` d'un conteneur mis à jour il y a 10 min → « attendre », il y a 40 min → règles normales ; route `release` sans en-tête → refusée.
- [ ] **Step 2 :** lancer, constater l'échec.
- [ ] **Step 3 :** écrire.
- [ ] **Step 4 :** `python3 -I tools/test-pilot.py && python3 -I tools/test-agenda.py && python3 -m py_compile server.py infradash/*.py`.
- [ ] **Step 5 :** commit « Pilote : suites d'une mise à jour (disjoncteur par classe, retenue, cohabitation) ».

### Task 7: Telegram — préavis du soir

**Files:** modifier `infradash/tgbot.py`, `tools/test-tgbot.py`.

**Interfaces:**
- Consumes: `pilot.pending_notices()` avec `classe`, `at`, `slot` (tâche 5).
- Produces: `notice_text(n)` : pour `classe == "maj_images"`, texte « 🤖 <b>{titre nettoyé}</b>\nMise à jour prévue cette nuit à {HH:MM du créneau}. Sans opposition avant {HH:MM de l'échéance}, elle sera planifiée. », même bouton « ✋ S'opposer » ; texte de `redemarrage` inchangé. Réponse à une opposition : « noté, le pilote n'y touche plus pendant 7 jours » pour cette classe. `/pilote` : une ligne par classe (déjà le cas), plus « cette nuit : … » si `tonight`.

- [ ] **Step 1 : tests** : texte exact du préavis du soir ; titre contenant une adresse IP ou du HTML → nettoyé et échappé ; aucun identifiant d'action, aucune version dans le message ; préavis `redemarrage` inchangé ; opposition → texte « 7 jours » ; `/pilote` avec deux classes.
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-tgbot.py`.
- [ ] **Step 5 :** commit « Telegram : préavis du soir des mises à jour du pilote ».

### Task 8: interface et rapport du matin

**Files:** modifier `static/js/views.js`, `static/js/today.js`, `static/css/today.css`, `infradash/night.py`, `tools/test-night.py`.

**Interfaces:**
- Consumes: `GET /api/pilot` (`classes[].tonight`, `holds`, `decisions[].classe`), `POST /api/pilot/release`.
- Produces: dans la carte « Pilote », pour `maj_images` : ligne « Cette nuit : {titre} à {heure} » ou « Prochaine décision ce soir à 20 h » ; bloc « Retenues » (titre, échéance, bouton « Lever ») ; classe indiquée sur chaque décision ; sous les boutons de signature de cette classe, le rappel fixe : « Le retour arrière remet l'image, pas les données : en cas de migration interne d'une application, le seul recours est la sauvegarde Appdata, restaurée à la main. » `night.pilot_lines` : phrase « mise à jour défaite, à voir » quand un créneau `maj_images` a fini en échec avec retour arrière. Tout texte venu du serveur est échappé avec l'utilitaire existant.

- [ ] **Step 1 :** tests de `pilot_lines` (mise à jour faite, défaite, à confirmer ; aucune adresse IP ni version).
- [ ] **Step 2 à 4 :** échec, écriture, `python3 -I tools/test-night.py` et `for f in static/js/*.js; do node --check "$f" || echo "ÉCHEC $f"; done`.
- [ ] **Step 5 :** contrôle visuel en instance de test (Playwright, charge utile d'exemple interceptée : deux classes, un élément retenu pour la nuit, une retenue dont le titre contient `<script>`), captures bureau et iPad, aucune erreur console.
- [ ] **Step 6 :** commit « Pilote : carte et rapport du matin pour la classe maj_images ».

### Task 9: documentation

**Files:** modifier `README.md`, `CLAUDE.md`.

- `README.md` : section datée « Pilote — projet 2 : mises à jour d'images hors base de données (2026-12-03) », dans la forme de la section du projet 1 : périmètre (les 9 conditions), ce qui est exclu et pourquoi (Immich, Nextcloud…), déroulé d'une soirée, tableau comparatif des deux classes, suites d'un échec (disjoncteur, retenue), **limite connue du § 6 de la spec, mot pour mot dans l'esprit**, mise en service progressive, commandes de vérification sur le homelab. Chaque nombre est relu dans le code.
- `CLAUDE.md`, règle « Pilote » : ajouter « Classes en service : `redemarrage` (2026-12-03) et `maj_images` (accord de l'utilisateur du 2026-12-03 : mises à jour par `pull` / `up` de services nommés, NAS, projets sans base de données). »

- [ ] **Step 1 :** rédiger.
- [ ] **Step 2 :** la ligne complète « Vérifications faisables sans réseau » de `CLAUDE.md` — attendu : aucun `ÉCHEC`.
- [ ] **Step 3 :** commit « Pilote, projet 2 : README et règles du projet ».
