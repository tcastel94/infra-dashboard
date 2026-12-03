# Pilote (actions autonomes sous mandat) — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**But :** InfraDash redémarre seul un conteneur `unhealthy` hors base de données, au titre d'un mandat signé, avec mode ombre, préavis, disjoncteur, arrêt d'urgence et enquête automatique.

**Architecture :** un nouveau module `infradash/pilot.py` décide par règles fixes (fonctions pures) et dépose un créneau par `agenda.approve(via="pilote")`. L'agenda reste la seule porte d'exécution : il revérifie le mandat, puis suit son chemin existant (grammaire, sceau, contrôles, vérification, audit). Le pilote n'appelle jamais `remedy` pour exécuter.

**Technique :** Python 3 standard (aucun `pip`), JavaScript sans bibliothèque (`static/js`), tests en scripts autonomes `tools/test-*.py` sur le modèle de `tools/test-agenda.py`.

**Spec :** `docs/superpowers/specs/2026-12-03-pilote-autonomie-design.md` — à lire avant chaque tâche ; les numéros « § » ci-dessous y renvoient.

## Contraintes globales

- Python 3 standard uniquement ; code, commentaires, interface et messages en **français** ; en-tête de module avec `@author : Jeff Pomponne` comme les modules voisins.
- **La grammaire de `remedy.py` (`parse`) n'est pas modifiée.** `remedy.execute_approved` et `remedy.undo_approved` restent sans route HTTP.
- Toute route `POST` exige `X-InfraDash: 1` (déjà contrôlé en tête de `do_POST`).
- `INFRADASH_STAGING=1` : le pilote ne dépose rien, tout est traité en `ombre`, aucun message Telegram.
- Messages Telegram : ni adresse IP, ni commande, ni détail de faille, ni extrait de log.
- Jamais de faux « corrigé » : machine non relue = « à confirmer ».
- Rien de `data/` ni de `~/.config/infradash/` dans le dépôt. Fichiers d'état en droits 600, écriture atomique (`.tmp` puis `os.replace`).
- Constantes de la spec, mot pour mot : `PREAVIS_S = 900`, `MANDATE_DAYS = 90`, `SHADOW_MIN_DAYS = 14`, `MIN_MANUAL_OK = 2`, `PREAVIS_MIN_DAYS = 7`, `REARM_WAIT_S = 86400`, `NO_TRIP_DAYS = 30`, `BUDGET_24H = 2`, `RETRY_S = 3600`, `MAX_TRIES = 3`, `OPPOSE_S = 86400`, `MASS_COUNT = 5`, `MASS_GAP_S = 300`, `MASS_LOOKBACK_S = 1800`, `FRESH_S = 90`, `BACKUP_MAX_H = 26`, `ENQUETE_GAP_S = 21600`, `ENQUETE_LINES = 8`.
- Vérification complète après chaque tâche : la ligne « Vérifications faisables sans réseau » de `CLAUDE.md`, plus `python3 -I tools/test-pilot.py`.
- En session cloud, les machines sont injoignables : on ne valide que la syntaxe, les tests et la mise en page.

## Points de vigilance (hors chemin nominal)

Cinq situations que la spec implique sans les détailler ; chacune a son test dans la tâche indiquée.

1. **`data/pilot.json` absent, vide ou corrompu** → toutes les classes en `ombre`, aucune exception, aucun dépôt (tâche 1).
2. **Conteneur redevenu sain pendant le préavis** → le préavis est retiré, rien n'est déposé (tâche 4).
3. **Dashboard redémarré pendant un préavis**, délai dépassé de plus de 45 min à la reprise → préavis abandonné, la décision est refaite de zéro ; jamais de lancement tardif (tâche 4).
4. **Phrase secrète changée** → mandat invalide : la classe se comporte en `ombre` et l'alerte part une seule fois (tâche 4).
5. **`data/remedy-audit.jsonl` absent ou avec une ligne illisible** → le compte des réussites manuelles vaut ce qui est lisible, sans planter (tâche 1).

## Fichiers

| Fichier | Rôle |
|---|---|
| `infradash/pilot.py` (nouveau) | classes, mandats, décision, boucle, enquête, arrêt d'urgence, état public |
| `tools/test-pilot.py` (nouveau) | tests sans réseau du pilote ; l'agenda y est remplacé par un témoin |
| `infradash/agenda.py` | `via="pilote"`, sceau avec mandat, contrôle de mandat, `result.launched` |
| `infradash/remedy.py` | champ `origin` dans le journal d'audit (aucun changement de grammaire) |
| `infradash/tgbot.py` | préavis et bouton S'opposer, `/stop`, `/pilote`, silence sur les reports du pilote |
| `infradash/night.py` | section « Pilote » du rapport du matin |
| `server.py` | boucle `pilot`, `GET /api/pilot`, cinq routes `POST /api/pilot/*` |
| `static/js/views.js`, `static/js/today.js`, `static/css/*` | carte « Pilote », ligne de l'accueil |
| `README.md`, `CLAUDE.md` | section datée, règle amendée, ligne de vérification |

---

### Tâche 1 : état du pilote, mandats et conditions de signature

**Fichiers :** créer `infradash/pilot.py`, `tools/test-pilot.py` ; modifier `infradash/remedy.py` (`_launch`, `_audit`).

**Interfaces produites** (dans `pilot.py`) :

```python
CLASSES = {"redemarrage": {"label": "Redémarrage d'un conteneur unhealthy", "kinds": ("restart",), "hosts": ("nas", "homelab"), "audit_kinds": ("restart",)}}
FILE = os.path.join(DATA_DIR, "pilot.json")
STOP_FILE = os.environ.get("INFRADASH_PILOT_STOP_FILE", os.path.expanduser("~/.config/infradash/pilot.stop"))
MODES = ("ombre", "préavis", "autonome")

def class_state(classe) -> dict        # {"mode", "shadow_since", "mode_since", "tripped_at", "mandate"} ; créé en ombre s'il manque
def mandate_key() -> bytes | None      # sha256(b"infradash-mandat:" + bytes.fromhex(cfg["hash"])) ; None sans exec.json
def mandate_seal(m: dict, key: bytes) -> str   # HMAC-SHA256 de json.dumps([m["id"], m["classe"], m["mode"], round(m["signed"]), round(m["expires"])])
def mandate_ok(classe, mandate_id=None, now=None) -> tuple[bool, str]   # sceau intact, non expiré, mode ≠ ombre ; si mandate_id est donné il doit être celui du mandat courant
def effective_mode(classe, now=None) -> str    # "ombre" si mandat invalide, instance de test, ou préavis sans bot Telegram actif
def can_sign(st: dict, target: str, now: float, manual_ok: int, disagreements: int) -> tuple[bool, list[str]]   # pure, tableau du § 5.4
def manual_ok_count(classe, now=None) -> int   # lit remedy.AUDIT_FILE
def sign(classe, mode, pin, ip="") -> dict     # {"ok": True, "mandate": {...}} ou {"ok": False, "error", "reasons": [...], "pin": bool}
def revoke(classe, ip="") -> dict              # retour en ombre, sans phrase secrète ; shadow_since inchangé
def stopped() -> bool                          # os.path.exists(STOP_FILE)
```

`remedy.py` : `_launch` range `origin` dans `_RUN` s'il n'y est pas déjà, et `_audit` écrit `"origin": _RUN.get("origin")`.
Une exécution du pilote aura un `origin` commençant par `"pilote"` (tâche 3) ; `manual_ok_count` compte les lignes des 90 derniers jours avec `ok` vrai, dont **tous** les `steps[].kind` sont dans `audit_kinds`, et dont `origin` ne commence pas par `"pilote"`.

- [ ] **Étape 1 : écrire les tests** dans `tools/test-pilot.py` (même ossature que `tools/test-agenda.py` : dossier temporaire, `INFRADASH_EXEC_FILE`, `INFRADASH_PILOT_STOP_FILE`, `pilot.FILE` et `remedy.AUDIT_FILE` redirigés, fonction `check`).

```python
J = 86400
st = {"mode": "ombre", "shadow_since": T - 14 * J, "mode_since": T - 14 * J, "tripped_at": None, "mandate": None}
check("première signature : 14 j d'ombre et 2 réussites", pilot.can_sign(st, "préavis", T, 2, 0)[0])
check("13 jours d'ombre : refusé", not pilot.can_sign(dict(st, shadow_since=T - 13 * J), "préavis", T, 2, 0)[0])
check("1 seule réussite manuelle : refusé", not pilot.can_sign(st, "préavis", T, 1, 0)[0])
check("un « pas d'accord » en cours : refusé", not pilot.can_sign(st, "préavis", T, 2, 1)[0])
check("ombre → autonome : interdit", not pilot.can_sign(st, "autonome", T, 9, 0)[0])
pre = dict(st, mode="préavis", mode_since=T - 7 * J)
check("préavis → autonome après 7 j", pilot.can_sign(pre, "autonome", T, 0, 0)[0])
check("préavis → autonome à 6 j : refusé", not pilot.can_sign(dict(pre, mode_since=T - 6 * J), "autonome", T, 0, 0)[0])
check("renouvellement sans réussite manuelle", pilot.can_sign(pre, "préavis", T, 0, 0)[0])
check("renouvellement refusé si disjonction < 30 j", not pilot.can_sign(dict(pre, tripped_at=T - 29 * J), "préavis", T, 0, 0)[0])
trip = dict(st, tripped_at=T - 23 * 3600)
check("réarmement avant 24 h : refusé", not pilot.can_sign(trip, "préavis", T, 0, 0)[0])
check("réarmement après 24 h : préavis", pilot.can_sign(dict(trip, tripped_at=T - 25 * 3600), "préavis", T, 0, 0)[0])
check("réarmement directement en autonome : refusé", not pilot.can_sign(dict(trip, tripped_at=T - 25 * 3600), "autonome", T, 0, 0)[0])
```

Plus : `sign` avec mauvaise phrase → `{"ok": False, "pin": True}` ; `sign` réussi → `mandate_ok("redemarrage")[0]` vrai, `expires - signed == 90 * J`, fichier en mode 600 ; mandat modifié à la main dans le fichier → `mandate_ok` faux ; mandat expiré → faux ; phrase secrète changée (`exec.json` réécrit) → faux ; `revoke` → mode `ombre` ; classe inconnue → `{"ok": False}` ; **vigilance 1** : `pilot.json` contenant `{pas du json` → `class_state("redemarrage")["mode"] == "ombre"` sans exception ; **vigilance 5** : audit absent → `manual_ok_count == 0` ; audit avec une ligne illisible entre deux lignes valides → 2 ; ligne `origin: "pilote, mandat x"` non comptée ; ligne de plus de 90 jours non comptée ; ligne dont un `kind` n'est pas `restart` non comptée.

- [ ] **Étape 2 : lancer** `python3 -I tools/test-pilot.py` — attendu : échec à l'import (`pilot` n'existe pas).
- [ ] **Étape 3 : écrire `infradash/pilot.py`** (en-tête de module décrivant les garde-fous, comme `agenda.py`) et la modification de `remedy.py`. Un réarmement est le cas `tripped_at` postérieur à `mode_since` ; `sign` y remet `tripped_at` tel quel (il sert au contrôle des 30 jours) et met `mode_since = now`.
- [ ] **Étape 4 : relancer** les tests de `test-pilot.py` et `python3 -I tools/test-remedy.py` — attendu : tout `ok`.
- [ ] **Étape 5 : committer** (`Pilote : état, mandats signés et conditions de signature`).

### Tâche 2 : décision (`decide`), fonctions pures

**Fichiers :** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Interfaces produites :**

```python
def class_of(item: dict) -> str | None   # "redemarrage" si kind == "restart", host dans la classe, item["auto"], une seule action, et pas de base de données (maint._DB_RX sur titre + image) ; sinon None
def mass_episode(events: list, host: str, now: float) -> bool   # ≥ MASS_COUNT conteneurs distincts de cette machine avec un événement kind == "container" à moins de MASS_GAP_S d'écart, dans les MASS_LOOKBACK_S dernières secondes
def decide(item: dict, ctx: dict) -> tuple[str, str]   # ("lancer" | "attendre" | "écarter", raison en français)
```

`ctx` (tout vient de là, aucune lecture d'état dans `decide`) : `now`, `stopped`, `mode` (mode effectif), `tripped` (bool), `retired` (bool), `active_entry` (bool : un créneau `planifié`/`en cours` existe pour cet élément), `host_fresh` (bool), `mass` (bool), `job_now` (titre de la tâche planifiée en cours, marge de 15 min comprise, ou `None`), `acted` (liste `{"t", "host", "name"}` des redémarrages réellement lancés par le pilote), `name` (conteneur visé), `skip_until` (horodatage ou 0), `tries_24h` (int), `parity` (`"en_cours"`, `"inconnu"` ou autre), `backup_age_h` (float ou `None`).

Ordre des refus, celui du § 5.5 (le premier qui échoue donne le verdict et la raison) :

| # | Condition | Verdict |
|---|---|---|
| 1 | `stopped` | écarter |
| 2 | `tripped` | écarter |
| 4 | pas `auto`, `retired`, ou `active_entry` | écarter |
| — | `skip_until > now` (opposition ou attente après report) | attendre |
| — | `tries_24h >= MAX_TRIES` | écarter |
| 5 | pas `host_fresh` | attendre |
| 6 | `mass` | attendre |
| 7 | `job_now` | attendre |
| 8 | `name` déjà dans `acted` sur cette machine depuis moins de 24 h | écarter, raison « redémarré il y a moins de 24 h, de nouveau en panne » |
| 9 | `BUDGET_24H` entrées de `acted` sur cette machine en 24 h | écarter |
| 10 | machine `nas` et (`parity` dans `("en_cours", "inconnu")` ou `backup_age_h` absent ou `> BACKUP_MAX_H`) | attendre |

Le point 3 du § 5.5 (mandat) n'est pas un refus : il est porté par `ctx["mode"]`, que la boucle calcule avec `effective_mode`. `decide` rend son verdict quel que soit le mode ; c'est la boucle (tâche 4) qui en fait un dépôt, un préavis ou une ligne d'ombre.

- [ ] **Étape 1 : écrire les tests** — un `ctx` de base qui donne `("lancer", …)`, puis un test par ligne du tableau en ne changeant qu'une clé, et trois tests d'ordre : `stopped` l'emporte sur tout ; `tripped` l'emporte sur `mass` ; l'anti-acharnement (8) l'emporte sur le budget (9). Tests de `class_of` : `restart` NAS exécutable → `"redemarrage"` ; image `postgres:16` → `None` ; titre contenant `redis` → `None` ; `kind == "nas-compose"` → `None` ; `auto` faux → `None` ; machine `clawhost` → `None`. Tests de `mass_episode` : 5 conteneurs en 4 min → vrai ; 4 conteneurs → faux ; 5 conteneurs étalés sur 30 min → faux ; 5 événements du même conteneur → faux ; épisode vieux de 31 min → faux ; épisode sur l'autre machine → faux.
- [ ] **Étape 2 : lancer** — attendu : échec (`decide` absent).
- [ ] **Étape 3 : écrire** `class_of`, `mass_episode`, `decide`.
- [ ] **Étape 4 : relancer** — attendu : tout `ok`.
- [ ] **Étape 5 : committer** (`Pilote : décision par règles fixes`).

### Tâche 3 : l'agenda accepte un dépôt du pilote

**Fichiers :** modifier `infradash/agenda.py`, `tools/test-agenda.py`.

**Consomme :** `pilot.mandate_ok(classe, mandate_id, now)`, `pilot.stopped()`, `pilot.class_of(item)`, `pilot.class_state(classe)` (import tardif dans les fonctions, comme `maint`).

**Produit :**

- `agenda.approve(item_id, start=…, via="pilote")` : exige `pilot.class_of(it)` non nul, `not pilot.stopped()` et `pilot.mandate_ok(classe)` ; sinon `{"ok": False, "error": …}`. Pas de phrase secrète. Le créneau reçoit `origin = "pilote"`, `ip = "pilote"`, `mandate = {"id": …, "classe": …}`. Les routes HTTP ne passent jamais `via`.
- `seal` : quand `e.get("mandate")` existe, `[e["mandate"]["id"], e["mandate"]["classe"]]` est ajouté à la fin de la liste scellée. Sans mandat, le corps scellé est **octet pour octet** celui d'aujourd'hui.
- `precheck` : pour un créneau avec `mandate`, un contrôle de plus, lu dans `ctx["mandate_ok"]` (bool) et `ctx["mandate_text"]` : « Mandat du pilote valide » ; échec → `périmé`. `_ctx` les remplit avec `pilot.mandate_ok(classe, id)` et `not pilot.stopped()`.
- `_ctx` : `forced = origin not in ("proposé", "pilote")` (les contrôles de visionnage et de GPU s'appliquent au pilote).
- `_execute` : pour un créneau du pilote, l'origine passée à `remedy.execute_approved` est `f"pilote, mandat {e['mandate']['id']}"`.
- `_finish(..., launched=False)` : écrit `result["launched"]`. `_execute` passe `launched=True` dès qu'un `execute_approved` a répondu `ok`. `_pub` expose `mandate` (la clé entière) ; `result` est déjà exposé.
- `agenda.cancel_pilot(reason: str) -> int` : passe à `annulé` tous les créneaux `origin == "pilote"` encore `planifié`, rend leur nombre.

- [ ] **Étape 1 : écrire les tests** dans `test-agenda.py` (le module `pilot` y est configuré avec un mandat de test signé par `pilot.sign`, ou remplacé par un témoin là où c'est plus simple) :

```python
check("sceau inchangé pour un créneau sans mandat", agenda.seal(E_ANCIEN, KEY) == MAC_ATTENDU)   # MAC_ATTENDU calculé AVANT la modification et collé en dur
check("via pilote sans mandat : refusé", not agenda.approve("restart:nas:forgejo", start=T, via="pilote")["ok"])
check("via pilote avec mandat : planifié, origine pilote", r["ok"] and r["entry"]["origin"] == "pilote" and r["entry"]["mandate"]["classe"] == "redemarrage")
check("via pilote sur une mise à jour : refusé", not agenda.approve("a1", start=T, via="pilote")["ok"])
open(pilot.STOP_FILE, "w").close()
check("via pilote, arrêt d'urgence posé : refusé", not agenda.approve("restart:nas:forgejo", start=T, via="pilote")["ok"])
os.remove(pilot.STOP_FILE)
check("mandat révoqué avant l'heure : périmé", agenda.precheck(e, ctx_mandat_ko)[0] == "périmé")
check("identifiant de mandat modifié dans le créneau : sceau invalide", not agenda.seal_ok(e_modifie, KEY))
check("créneau du pilote : visionnage en cours → attendre", agenda.precheck(e, ctx_film)[0] == "attendre")
check("échec avant la première commande : launched faux", e["result"]["launched"] is False)
check("échec après une commande lancée : launched vrai", e2["result"]["launched"] is True)
check("cancel_pilot n'annule que les créneaux du pilote", agenda.cancel_pilot("arrêt d'urgence") == 1 and e_manuel["status"] == "planifié")
```

- [ ] **Étape 2 : lancer** `python3 -I tools/test-agenda.py` — attendu : échec sur le premier nouveau test.
- [ ] **Étape 3 : modifier `agenda.py`** ; mettre à jour son en-tête de module (garde-fou 1 : « ou un mandat du pilote, revérifié ici »).
- [ ] **Étape 4 : relancer** `test-agenda.py`, `test-tgbot.py`, `test-pilot.py` — attendu : tout `ok`, les 79 tests existants compris.
- [ ] **Étape 5 : committer** (`Agenda : dépôt par le pilote sous mandat, résultat « lancé »`).

### Tâche 4 : boucle du pilote, journal, préavis, disjoncteur, arrêt d'urgence

**Fichiers :** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Consomme :** `decide`, `class_of`, `mass_episode`, `effective_mode`, `mandate_ok` ; `agenda.approve(…, via="pilote")`, `agenda.public()`, `agenda.cancel_pilot` ; `STATE slow.maint` (`items`, `jobs`), `STATE.recent_events`.

**Produit :**

```python
JOURNAL = os.path.join(DATA_DIR, "pilot.jsonl")
def run() -> None                 # boucle 60 s
def stop(origin: str) -> dict     # crée STOP_FILE (droits 600), agenda.cancel_pilot, événement ; {"ok": True, "cancelled": n}
def resume(pin, ip="") -> dict    # remedy.verify_pin puis suppression de STOP_FILE
def oppose(tok: str) -> dict      # opposition à un préavis : skip_until = now + OPPOSE_S ; {"ok", "title"}
def disagree(decision_id: str, undo=False) -> dict   # « pas d'accord » sur une décision d'ombre
def pending_notices() -> list     # préavis à envoyer : [{"item_id", "tok", "title", "host", "at"}] (at = heure prévue du dépôt)
def notice_sent(item_id: str, now: float) -> None    # le délai de préavis court à partir d'ici
def take_messages() -> list[str]  # textes à envoyer sur Telegram (abandon, disjonction, récidive), vidés à la lecture
def decisions(n=40) -> list       # dernières lignes du journal
def public() -> dict              # {"stopped", "staging", "classes": [{id, label, mode, effective, mandate_expires, tripped_at, shadow_since, mode_since, can: {"préavis": [ok, raisons], "autonome": [...]}, manual_ok, budget: {host: n}}], "decisions", "enquetes", "notices"}
```

Règles de la boucle, dans l'ordre :

1. Pour chaque créneau `origin == "pilote"` de `agenda.public()` passé dans un état final et pas encore traité (`_P["seen"]`) :
   - `fait` → ajout à `acted` ;
   - `échec` ou `à confirmer` avec `result.launched` vrai → ajout à `acted`, **disjonction** : `mode = "ombre"`, `tripped_at = now`, mandat effacé, `STATE.event("crit", …)`, message dans `take_messages` ;
   - `reporté`, `périmé`, ou `échec` sans `launched` → une tentative de plus pour cet élément, `skip_until = now + RETRY_S` ; à la `MAX_TRIES`-ième sur 24 h, un seul message « n'a pas pu être traité » et `STATE.event("warn", …)`.
2. Pour chaque élément de `slow.maint.items` avec `class_of` non nul : construire `ctx`, appeler `decide`.
3. Journaliser dans `pilot.jsonl` **seulement si** le couple (verdict, raison) de cet élément a changé depuis sa dernière ligne. Ligne : `{"id", "t", "classe", "item_id", "host", "name", "title", "mode", "verdict", "raison", "enquete"}` (`enquete` rempli en tâche 5, `None` ici).
4. Verdict `lancer` : mode `ombre` → rien de plus (la ligne dit « aurait lancé ») ; mode `autonome` → `agenda.approve(item_id, start=now, via="pilote")` ; mode `préavis` → créer le préavis (`tok` = 8 chiffres hexadécimaux), le déposer quand `now - sent_t >= PREAVIS_S`.
5. Un préavis dont l'élément a disparu de `maint.items`, ou dont le verdict n'est plus `lancer`, est retiré sans dépôt (**vigilance 2**). Un préavis dont l'échéance est dépassée de plus de 45 min est retiré et la décision reprend de zéro (**vigilance 3**).
6. Raison « redémarré il y a moins de 24 h, de nouveau en panne » : un message dans `take_messages`, une seule fois par conteneur et par 24 h.
7. Mandat devenu invalide alors que le mode enregistré n'est pas `ombre` : `STATE.event("warn", …)` et un message, **une seule fois** tant que la situation dure (**vigilance 4**).
8. `STATE.set("derived", "pilot", public())` en fin de passage.

`INFRADASH_STAGING` : `effective_mode` vaut `ombre`, donc aucun dépôt ; `take_messages` reste vide.

- [ ] **Étape 1 : écrire les tests** — `agenda` est remplacé par un témoin (`approve` note ses appels, `public` rend des créneaux fabriqués à la main), `STATE` est rempli à la main, l'horloge est passée à `run` par `pilot._now` remplaçable. Tests : ombre → aucun appel à `approve`, une ligne « aurait lancé » ; deuxième passage identique → pas de nouvelle ligne ; autonome → un appel `approve(…, via="pilote")` ; préavis → pas d'appel avant `notice_sent` + 900 s, un appel après ; opposition → pas d'appel, élément ignoré 24 h ; conteneur redevenu sain pendant le préavis → préavis retiré (vigilance 2) ; préavis repris 46 min trop tard → retiré, pas d'appel (vigilance 3) ; créneau `échec` avec `launched` → classe en `ombre`, `tripped_at` posé, un message ; créneau `échec` sans `launched` → pas de disjonction, `skip_until` à +1 h ; trois `reporté` → un seul message d'abandon, plus de dépôt ; `fait` → conteneur dans `acted`, et s'il redevient `unhealthy` : `écarter` + un seul message ; deux actions sur le NAS → la troisième est écartée (budget) ; `stop("test")` → `stopped()` vrai, `cancel_pilot` appelé, plus de dépôt ; `resume` avec mauvaise phrase → refusé ; `resume` correct → fichier supprimé ; phrase secrète changée → un seul événement en trois passages (vigilance 4) ; instance de test → aucun appel à `approve` même en `autonome`.
- [ ] **Étape 2 : lancer** — attendu : échec (`run` absent).
- [ ] **Étape 3 : écrire** la boucle et les fonctions ci-dessus.
- [ ] **Étape 4 : relancer** `test-pilot.py` — attendu : tout `ok`.
- [ ] **Étape 5 : committer** (`Pilote : boucle, préavis, disjoncteur, arrêt d'urgence`).

### Tâche 5 : enquête automatique

**Fichiers :** modifier `infradash/pilot.py`, `tools/test-pilot.py`.

**Consomme :** la requête fixe `erreurs` du catalogue de `infradash/logs_ai.py`, telle que `night.log_extracts` l'utilise déjà (lire cette fonction et réutiliser le même appel ; ne pas écrire de nouvelle requête Loki) ; `util.redact` ; `watch.restart_loops(events, now)`.

**Produit :**

```python
def enquete(host, name, now, containers, ctx, fetch_logs=None) -> dict
# {"t", "host", "name", "state", "health", "restarts", "image", "since", "logs": [≤ ENQUETE_LINES lignes expurgées], "contexte": [phrases]}
```

- `fetch_logs(name) -> list[str]` est injecté pour les tests ; par défaut, l'appel Loki existant. Une erreur ou un Loki muet donne `logs = []` et la phrase « Logs indisponibles » dans `contexte`, jamais d'exception.
- `contexte` : tâche planifiée en cours, contrôle de parité, épisode collectif — repris de `ctx`.
- Boucle : l'enquête est jointe à chaque **nouvelle ligne** de journal d'un élément de classe connue. Pour chaque boucle rendue par `watch.restart_loops(STATE.recent_events(3000), now)` : une enquête seule, au plus une par conteneur et par `ENQUETE_GAP_S`, rangée dans `_P["enquetes"]` (30 dernières), exposée par `public()["enquetes"]`. Aucune décision, aucun dépôt pour une boucle.
- Aucune commande n'est lancée sur une machine.

- [ ] **Étape 1 : écrire les tests** — relevé complet avec un `fetch_logs` témoin rendant 12 lignes → 8 gardées ; une ligne contenant `password=secret` → expurgée ; `fetch_logs` qui lève → `logs == []` et « Logs indisponibles » ; conteneur absent de `containers` → `state == "inconnu"` ; boucle détectée → une enquête, deuxième passage 10 min plus tard → pas de doublon, passage 6 h 01 plus tard → une nouvelle ; boucle détectée → aucun appel à `approve`.
- [ ] **Étape 2 : lancer** — attendu : échec.
- [ ] **Étape 3 : écrire** `enquete` et son branchement dans `run`.
- [ ] **Étape 4 : relancer** — attendu : tout `ok`.
- [ ] **Étape 5 : committer** (`Pilote : enquête automatique en lecture seule`).

### Tâche 6 : routes HTTP et boucle du serveur

**Fichiers :** modifier `server.py`.

- Boucle : `loop("pilot", 60, pilot.run, initial_delay=180)`, après `maint`, avec un commentaire d'une ligne comme les voisines.
- `GET /api/pilot` → `pilot.public()`.
- `POST` (tous derrière le contrôle `X-InfraDash` existant ; corps limité à 4096 octets comme les autres) :

| Route | Corps | Appelle |
|---|---|---|
| `/api/pilot/mandate` | `{"classe", "mode", "pin"}` | `pilot.sign(str(classe)[:40], str(mode)[:20], pin, ip)` |
| `/api/pilot/revoke` | `{"classe"}` | `pilot.revoke(…, ip)` |
| `/api/pilot/stop` | `{}` | `pilot.stop(f"depuis {ip}")` |
| `/api/pilot/resume` | `{"pin"}` | `pilot.resume(pin, ip)` |
| `/api/pilot/disagree` | `{"decision", "undo"}` | `pilot.disagree(str(decision)[:40], undo=undo is True)` |

- Aucune route ne mène à `agenda.approve(via=…)`, `remedy.execute_approved` ni `remedy.undo_approved`.

- [ ] **Étape 1 : ajouter** les routes et la boucle ; compléter le commentaire de `do_POST` qui énumère les écritures possibles.
- [ ] **Étape 2 : vérifier** :

```bash
python3 -m py_compile server.py infradash/*.py && find . -name __pycache__ -type d -prune -exec rm -rf {} +
grep -n 'via=' server.py            # attendu : aucune ligne
grep -n 'execute_approved\|undo_approved' server.py   # attendu : aucune ligne
```

- [ ] **Étape 3 : essai en instance de test** — lancer `INFRADASH_STAGING=1 INFRADASH_HOST=127.0.0.1 python3 -I server.py`, puis :

```bash
curl -fsS http://127.0.0.1:7070/api/pilot | python3 -m json.tool | head -20     # attendu : classes[0].mode == "ombre", staging true
curl -s -X POST http://127.0.0.1:7070/api/pilot/stop                             # attendu : 403 (en-tête manquant)
```

  Arrêter le serveur ; ne rien committer de `data/` ni `logs/`.
- [ ] **Étape 4 : committer** (`Pilote : routes et boucle du serveur`).

### Tâche 7 : Telegram

**Fichiers :** modifier `infradash/tgbot.py`, `tools/test-tgbot.py`.

**Consomme :** `pilot.pending_notices`, `pilot.notice_sent`, `pilot.oppose`, `pilot.take_messages`, `pilot.stop`, `pilot.public`.

- `parse_callback` : la lettre `x` est admise (`[vmorucx]`). `x:<tok>:0` → `pilot.oppose(tok)` ; le message devient « 🚫 Opposition enregistrée : rien ne sera lancé pour cette action pendant 24 h. »
- `notify` : envoie chaque préavis de `pending_notices()` non encore envoyé, puis appelle `notice_sent`. Texte fixé :
  `🤖 <b>{titre}</b>\nLe pilote lancera cette action à {HH:MM}, sauf opposition.` avec un bouton `✋ S'opposer`.
- `notify` : envoie puis vide `pilot.take_messages()`, chaque texte passé par `clean`.
- `changes` : un créneau `origin == "pilote"` n'est **pas** notifié quand il est `reporté` ou `périmé`, ni quand il est `échec` avec `result.launched` faux (c'est le pilote qui annonce l'abandon).
- `entry_text` : pour `origin == "pilote"`, l'en-tête se termine par ` <i>(pilote)</i>`.
- `on_message` : `/stop` → `pilot.stop("telegram")` puis « ⛔ Pilote arrêté. Pour le relancer : dans l'app, avec la phrase secrète. » ; `/pilote` → une ligne par classe (libellé, mode effectif, échéance du mandat, « disjoncté » le cas échéant), plus « ⛔ arrêté » en tête si c'est le cas. `HELP` gagne ces deux commandes.
- Aucune commande Telegram ne signe un mandat ni ne lève l'arrêt.

- [ ] **Étape 1 : écrire les tests** (API Telegram et `pilot` remplacés par des témoins, comme l'API l'est déjà) : préavis envoyé une seule fois, `notice_sent` appelé ; bouton `x` d'un expéditeur inconnu → ignoré ; bouton `x` valide → `oppose` appelé ; `/stop` → `pilot.stop` appelé ; `/stop` d'un inconnu → rien ; `/pilote` rend une ligne par classe ; créneau du pilote `reporté` → aucun message ; créneau du pilote `fait` → un message contenant « (pilote) » ; créneau manuel `reporté` → message comme avant ; message de `take_messages` contenant `192.168.2.3` → l'adresse n'apparaît pas dans l'envoi ; le texte du préavis ne contient ni `docker`, ni adresse IP.
- [ ] **Étape 2 : lancer** `python3 -I tools/test-tgbot.py` — attendu : échec sur le premier nouveau test.
- [ ] **Étape 3 : modifier `tgbot.py`**.
- [ ] **Étape 4 : relancer** — attendu : tout `ok`, les 59 tests existants compris.
- [ ] **Étape 5 : committer** (`Telegram : préavis du pilote, /stop, /pilote`).

### Tâche 8 : interface et rapport du matin

**Fichiers :** modifier `static/js/views.js`, `static/js/today.js`, la feuille de style qui porte les cartes de « Planning & crons », `infradash/night.py`, `tools/test-night.py`.

**Consomme :** `GET /api/pilot`, `STATE derived.pilot`, les cinq routes `POST /api/pilot/*`, `pilot.decisions`, `pilot.public`.

- **Carte « Pilote »** dans Machines & conteneurs → Planning & crons, sous les créneaux, dans le style des cartes existantes (dark, accent `#4A9EFF`) :
  - bandeau rouge « Pilote arrêté » + champ phrase secrète et bouton « Relancer » si `stopped` ; sinon bouton « Arrêter le pilote » (sans phrase secrète) ;
  - par classe : libellé, mode effectif, échéance du mandat, budget consommé par machine, « disjoncté le … » ; boutons « Passer en préavis » / « Passer en autonome » / « Renouveler » qui demandent la phrase secrète ; quand `can[mode][0]` est faux, le bouton est grisé et les raisons sont listées dessous ; bouton « Repasser en ombre » ;
  - « Dernières décisions » : heure, titre, verdict, raison ; un clic déplie l'enquête ; sur une ligne d'ombre « aurait lancé », bouton « Pas d'accord » / « Retirer » ;
  - « Enquêtes » : les enquêtes de boucle de redémarrage.
- Tout texte venu du serveur est échappé avec l'utilitaire d'échappement déjà utilisé dans `views.js` (les lignes de log sont du contenu non sûr).
- **Accueil** (`today.js`) : une ligne « Pilote : N action(s) depuis hier » quand N > 0, « Pilote arrêté » si c'est le cas ; rien sinon.
- **Rapport du matin** : `night.build_report` ajoute `rep["pilot"] = pilot_lines(decisions, enquetes, t0, t1)` ; nouvelle fonction pure `night.pilot_lines(decisions, enquetes, t0, t1) -> list[str]` — une phrase par action lancée, par « aurait lancé » d'ombre et par enquête de la fenêtre ; liste vide s'il n'y a rien. La carte « Depuis hier » et la vue iPad l'affichent sous les changements quand elle n'est pas vide.

- [ ] **Étape 1 : écrire les tests** de `pilot_lines` dans `test-night.py` : fenêtre sans décision → `[]` ; une action faite, une d'ombre et une enquête → trois phrases ; décision hors fenêtre → ignorée ; aucune phrase ne contient d'adresse IP ni de ligne de log.
- [ ] **Étape 2 : lancer** `python3 -I tools/test-night.py` — attendu : échec.
- [ ] **Étape 3 : écrire** `pilot_lines`, son branchement, puis la carte et la ligne de l'accueil.
- [ ] **Étape 4 : vérifier** — `python3 -I tools/test-night.py` ; `for f in static/js/*.js; do node --check "$f" || echo "ÉCHEC $f"; done`.
- [ ] **Étape 5 : contrôle visuel en instance de test** (Playwright préinstallé) : ouvrir `http://127.0.0.1:7070`, aller sur Planning & crons, capturer la carte en largeur bureau et en largeur iPad ; vérifier l'absence d'erreur dans la console ; cliquer « Arrêter le pilote » puis vérifier le bandeau. Supprimer ensuite le drapeau d'arrêt créé par l'essai. On juge la mise en page, pas les valeurs.
- [ ] **Étape 6 : committer** (`Pilote : carte dans Planning & crons, accueil, rapport du matin`).

### Tâche 9 : documentation et règles du projet

**Fichiers :** modifier `README.md`, `CLAUDE.md`.

- `README.md` : section datée « Pilote — actions autonomes sous mandat, projet 1 (2026-12-03) », dans la forme des sections de phases précédentes : principe, classes, modes, tableau des conditions de signature, garde-fous numérotés, arrêt d'urgence (les trois façons, avec la commande `touch ~/.config/infradash/pilot.stop`), mise en service progressive, ce que le projet 1 ne fait pas (mover, mises à jour, bases de données, conteneurs arrêtés), commandes de vérification sur le homelab (`curl -fsS http://127.0.0.1:7070/api/pilot | python3 -m json.tool`), retour arrière du code (`git revert`). Mettre à jour l'arborescence.
- `CLAUDE.md` :
  - règle « Exécution planifiée » amendée, mot pour mot : « seul un créneau validé par l'utilisateur avec la phrase secrète s'exécute, **ou un créneau déposé par le pilote (`pilot.py`) au titre d'un mandat signé avec la phrase secrète, pour une classe listée dans `pilot.CLASSES` (décision de l'utilisateur du 2026-12-03)** » ;
  - nouvelle règle « **Pilote** (`pilot.py`) : il n'agit que sur un élément déjà proposé par `maint.py`, ne passe que par `agenda.approve(via="pilote")`, et n'appelle jamais `remedy` pour exécuter. `via` n'est passé par aucune route HTTP. Ajouter une classe à `pilot.CLASSES` demande l'accord explicite de l'utilisateur. Un mandat ne se signe et un arrêt ne se lève que dans l'app. » ;
  - règle Telegram complétée : « …et `/stop`, qui arrête le pilote » ;
  - `python3 -I tools/test-pilot.py` ajouté à la ligne de vérification.

- [ ] **Étape 1 : rédiger** les deux fichiers.
- [ ] **Étape 2 : vérification complète** — la ligne « Vérifications faisables sans réseau » de `CLAUDE.md` en entier ; attendu : aucun `ÉCHEC`.
- [ ] **Étape 3 : committer** (`Pilote : README et règles du projet`) et pousser la branche.
- [ ] **Étape 4 : donner à l'utilisateur** les commandes de validation sur le homelab (`git pull`, relance par le watchdog, `curl` de `/api/health` et de `/api/pilot`), en rappelant que la classe démarre en `ombre` et que rien ne change tant qu'aucun mandat n'est signé.
