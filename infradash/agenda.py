"""Agenda de maintenance : créneaux validés, ordonnanceur, contrôles avant, exécution, vérification après (phase B).

@author : Jeff Pomponne

`maint.py` propose des créneaux ; ce module gère ce que TU en fais : valider, refuser, décaler, lancer maintenant. Une fois un
créneau validé, l'ordonnanceur exécute l'action à l'heure dite, sans autre intervention.

Garde-fous (aucun ne dépend du navigateur) :
1. Rien ne s'exécute sans validation. Valider une action exécutable exige la phrase secrète de `remedy.py` (mêmes verrous :
   5 échecs → 15 min), ou un mandat du pilote, revérifié ici (`pilot.py` : mandat scellé, classe connue, pas d'arrêt d'urgence ;
   l'identifiant du mandat entre dans le sceau du créneau et le mandat est relu juste avant l'exécution). Le navigateur n'envoie
   jamais de commande : seulement l'identifiant d'une proposition et une heure.
2. À la validation, le serveur relit les commandes dans SON plan de correction, les passe par la grammaire de `remedy.py`
   (inchangée) et scelle l'ensemble (HMAC) avec une clé dérivée de la phrase secrète. À l'heure dite, il refait le chemin :
   si une seule commande a changé (nouvelle version, autre conteneur), le créneau est « périmé » et te revient.
3. Contrôles juste avant (`precheck`) : exécution toujours activée, sceau intact, plan inchangé, machine joignable, sauvegarde
   de la nuit présente, pas de contrôle de parité, personne devant un film, pas d'autre exécution en cours ; pour un créneau du
   pilote, mandat toujours valide et pas d'arrêt d'urgence (sinon « périmé »).
   Activité en cours → on réessaie toutes les 5 min pendant 45 min, puis le créneau est « reporté ». Jamais de passage en force.
4. L'exécution passe par `remedy.plan` puis `remedy.execute_approved` : vérifications préalables SSH, une commande à la fois,
   arrêt à la première erreur, limite de 6 commandes par heure, journal d'audit. L'agenda n'ajoute aucune commande à la grammaire.
5. Vérification après (`verify_after`) : les conteneurs concernés doivent tourner, sans être « unhealthy » ni redémarrer en
   boucle, à deux relevés d'écart. Si la machine n'a pas pu être relue : « à confirmer », jamais « fait ».
6. Retour arrière automatique (phase D) : si une commande échoue, ou si un conteneur est en panne à la vérification, l'agenda
   demande à `remedy.undo_approved` de remettre le fichier d'avant et l'image d'avant, puis revérifie. Jamais pour un projet qui
   contient une base de données, ni pour apt ou un simple redémarrage : là, il s'arrête, alerte et rappelle l'état d'avant.
   Le créneau reste « échec » dans tous les cas ; le détail dit si l'ancienne version tourne de nouveau, et c'est vérifié.
7. Les commandes d'un projet retiré (NEXUS, n8n) sont exclues à la validation. Une action manuelle (redémarrage de machine,
   clawhost) ne s'exécute jamais : son créneau validé n'est qu'un rappel à l'heure dite.
8. Une instance de test (`INFRADASH_STAGING=1`) n'exécute rien : le créneau passe à « simulé ».

États d'un créneau : planifié → en cours → fait | échec | à confirmer ; ou reporté, périmé, annulé, rappel envoyé, simulé.
Fichier : data/agenda.json (droits 600). Boucle `agenda` toutes les 30 s. Routes : POST /api/maint/approve|cancel|refuse.
"""
import hashlib
import hmac
import json
import math
import os
import re
import threading
import time
import uuid
from datetime import datetime

from . import remedy
from .config import DATA_DIR
from .state import STATE
from .util import TZ

FILE = os.path.join(DATA_DIR, "agenda.json")
LATE_S = 45 * 60          # au-delà de 45 min de retard (activité, serveur arrêté), le créneau est reporté
RETRY_S = 300             # nouvel essai toutes les 5 min quand le contrôle demande d'attendre
VERIFY_WAIT_S = 90        # délai avant chaque relevé de vérification
VERIFY_ROUNDS = 2
FRESH_S = 90              # un relevé de conteneurs plus vieux que ça ne prouve rien
BACKUP_MAX_H = 26         # la sauvegarde de la nuit doit dater de moins de 26 h
REFUSE_DAYS = 7           # une proposition refusée ne revient pas avant 7 jours
MAX_AHEAD_S = 14 * 86400  # heure choisie à la main : au plus 14 jours à l'avance
KEEP_S = 30 * 86400       # historique gardé 30 jours
RUN_TIMEOUT_S = 3 * 3600
LAN_BUSY = 0.8e6          # mêmes seuils que maint.SIGNALS : trafic maison → NAS, GPU
GPU_BUSY = 30.0
ACTIVE = ("planifié", "en cours")

_mx = threading.RLock()
_A = {"loaded": False, "entries": [], "refused": {}}
_running = {"id": None}


# ------------------------------------------------------------------------------------------------------- stockage
def _load():
    with _mx:
        if _A["loaded"]:
            return
        try:
            with open(FILE) as f:
                d = json.load(f)
            _A["entries"] = [e for e in d.get("entries") or [] if isinstance(e, dict)]
            _A["refused"] = {k: float(v) for k, v in (d.get("refused") or {}).items()}
        except (OSError, ValueError):
            pass
        for e in _A["entries"]:   # un redémarrage du serveur en pleine exécution : on ne sait pas où elle s'est arrêtée
            if e.get("status") == "en cours":
                _set(e, "à confirmer", "Le dashboard a redémarré pendant l'exécution : état réel à vérifier sur la machine.")
        _A["loaded"] = True


def _save():
    tmp = FILE + ".tmp"
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(tmp, "w") as f:
            json.dump({"entries": _A["entries"], "refused": _A["refused"]}, f, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, FILE)
    except OSError:
        pass


def _set(e, status, msg):
    e["status"] = status
    e.setdefault("history", []).append({"t": time.time(), "status": status, "msg": msg})
    e["detail"] = msg


def _phase(e, text, unit=None, status=None, dur=None):
    """Suivi en direct : où en est l'exécution (affiché dans l'app), et l'état de chaque commande du créneau."""
    with _mx:
        e["phase"], e["phase_t"] = text, time.time()
        if unit is not None:
            st = e.setdefault("unit_status", [{"title": u["title"], "status": "attente"} for u in e["units"]])
            st[unit]["status"] = status
            if dur is not None:
                st[unit]["dur"] = round(dur, 1)
    STATE.set("derived", "agenda", public())


def _when(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d/%m à %H:%M")


# ---------------------------------------------------------------------------------------------------------- sceau
def seal(e, key):
    """Empreinte HMAC de ce qui a été validé : l'action, la machine, l'heure et chaque commande avec son empreinte ; pour un créneau
    du pilote, aussi l'identifiant et la classe du mandat. Sans mandat, le corps scellé est celui d'avant le pilote (créneaux déjà
    validés toujours valides)."""
    parts = [e["id"], e["item_id"], e["host"], round(e["start"]), [[u["aid"], u["idx"], u["command"], u["fp"]] for u in e["units"]]]
    if e.get("mandate"):
        parts.append([e["mandate"]["id"], e["mandate"]["classe"]])
    body = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()


def seal_ok(e, key):
    try:
        return bool(key) and hmac.compare_digest(str(e.get("mac") or ""), seal(e, key))
    except (KeyError, TypeError, ValueError):   # créneau mal formé (fichier modifié à la main) : invalide, jamais d'exception
        return False


# ------------------------------------------------------------------------------------------------------- commandes
def _unit_title(a, cmd):
    """Libellé d'une commande : le titre de l'action, suivi du projet visé quand l'action en compte plusieurs (dossier du cd)."""
    title = a.get("title") or a["id"]
    m = re.match(r"cd (\S+)", cmd)
    return f"{title} — {os.path.basename(m.group(1).rstrip('/'))}" if m and len(remedy._commands(a)) > 1 else title


def _unit_actions(units):
    """Identifiants d'actions des unités d'un créneau, triés, sans doublon (un ancien créneau sans champ `actions` se relit ainsi)."""
    return sorted({u["aid"] for u in units or [] if isinstance(u, dict) and isinstance(u.get("aid"), str)})


def units_for(item, actions, retired_rx=None):
    """Commandes à exécuter pour un élément (action ou lot) → (unités, exclues, erreur). Pure hormis `remedy.parse`, qui ne
    contacte aucune machine. Une unité = une commande du plan avec l'empreinte de ses étapes."""
    by = {a["id"]: a for a in actions or []}
    units, skipped = [], []
    for aid in item.get("actions") or []:
        a = by.get(aid)
        if not a:
            return [], [], "Cette action n'est plus dans le plan de correction."
        for i, c in remedy._commands(a):
            if retired_rx is not None and retired_rx.search(c):
                skipped.append(c)
                continue
            try:
                steps = remedy.parse(a["host"], c)
            except remedy.Refused as ex:
                return [], [], f"Commande non exécutable par InfraDash : {ex}"
            units.append({"aid": aid, "idx": i, "command": c, "fp": remedy._fingerprint(a["host"], steps), "title": _unit_title(a, c)})
    if not units:
        return [], skipped, "Aucune commande à exécuter (toutes concernent un projet retiré)."
    if len(units) > remedy.MAX_RUNS_H:
        return [], skipped, f"{len(units)} commandes : au-delà de la limite de {remedy.MAX_RUNS_H} par heure, à faire à la main ou à découper."
    return units, skipped, None


# ------------------------------------------------------------------------------------------- validation, refus
def _item(item_id):
    m = STATE.get("slow", "maint") or {}
    return next((i for i in m.get("items") or [] if i.get("id") == item_id), None), m


_ACTIONS_CHANGEES = "Le contenu de cette proposition a changé depuis son annonce (plan recalculé) : rien déposé."


def _memes_actions(annoncees, relues):
    """Vrai si `annoncees` (liste ou tuple de textes) forme exactement l'ensemble trié `relues`. Échec fermé sur toute autre forme."""
    if not isinstance(annoncees, (list, tuple)) or not all(isinstance(a, str) for a in annoncees):
        return False
    return sorted(set(annoncees)) == relues


def _start_propose(it, start):
    """Vrai si `start` est le début (à 1 s près) d'un des créneaux proposés MAINTENANT pour l'élément. Échec fermé : `slots` absent,
    vide ou dont un créneau est mal formé (pas un dictionnaire, début absent, non numérique, booléen ou non fini) → faux."""
    slots = it.get("slots")
    if not isinstance(slots, list) or not slots:
        return False
    debuts = []
    for s in slots:
        d = s.get("start") if isinstance(s, dict) else None
        if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
            return False
        debuts.append(float(d))
    try:
        t = float(start)
    except (TypeError, ValueError):
        return False
    return math.isfinite(t) and any(abs(t - d) <= 1 for d in debuts)


def approve(item_id, slot=None, start=None, now=False, pin=None, ip="", via=None, proposed=False, actions=None):
    """Valide un créneau : un des 3 proposés (`slot` = 0, 1 ou 2), une heure choisie (`start`, horodatage), ou tout de suite.

    `via="telegram"` : validation à distance par le bot (tgbot.py), sans phrase secrète, réservée aux actions marquées
    `remote_ok` par maint.py ; l'authentification est alors celle du bot (jeton + identifiant de discussion autorisé).
    `via="pilote"` : dépôt par le pilote (pilot.py), sans phrase secrète, au titre d'un mandat que l'agenda revérifie ici : classe
    d'action connue, pas d'arrêt d'urgence, mandat scellé et en vigueur. Le créneau porte `origin = "pilote"` et le mandat, scellé avec lui.
    Les routes HTTP ne passent jamais `via`. `proposed=True` : l'heure donnée dans `start` est un créneau proposé par maint.py.
    Pour le pilote, c'est vérifié : avec `proposed`, `start` doit être le début (à 1 s près) d'un créneau proposé pour l'élément au
    moment de l'appel (ni `now`, ni `slot`) ; les classes de `pilot.MAJ_CLASSES` (`maj_images`, `maj_maison`) ne se déposent
    qu'ainsi. Le dépôt immédiat de `redemarrage` (`start` = maintenant, sans `proposed`) ne change pas.
    `actions` (jamais passé par une route HTTP) : identifiants d'actions de l'élément tel que l'appelant l'a vu ; l'élément relu ici
    doit avoir exactement le même ensemble, sinon refus avant le sceau (le plan a pu être recalculé entre-temps : un lot de même
    identifiant peut avoir changé de contenu). Absent : comportement inchangé (utilisateur, Telegram, `redemarrage`)."""
    from . import maint
    _load()
    it, m = _item(str(item_id)[:200])
    if not it:
        return {"ok": False, "error": "Proposition introuvable (le plan a été recalculé) : rechargez la page."}
    mandate = None
    if via == "pilote":   # l'agenda ne croit pas le pilote sur parole : il relit lui-même classe, arrêt d'urgence et mandat
        from . import pilot   # import tardif : pilot importe agenda
        if os.environ.get("INFRADASH_STAGING"):   # une instance de test ne reçoit aucun dépôt du pilote (et partage peut-être data/)
            return {"ok": False, "error": "Instance de test : aucun dépôt du pilote."}
        classe = pilot.class_of(it)
        if not classe:
            return {"ok": False, "error": "Cette action n'est pas du ressort du pilote."}
        if pilot.stopped():
            return {"ok": False, "error": "Arrêt d'urgence du pilote actif : aucun dépôt."}
        mid = (pilot.class_state(classe).get("mandate") or {}).get("id")
        ok, why = pilot.mandate_ok(classe, mid) if mid else (False, "aucun mandat")
        if not ok:
            return {"ok": False, "error": f"Mandat du pilote invalide : {why}."}
        if classe in pilot.MAJ_CLASSES and proposed is not True:   # une mise à jour ne part qu'à l'heure annoncée, jamais « tout de suite »
            quoi = "Mise à jour d'images" if classe == "maj_images" else pilot.CLASSES[classe]["label"]
            return {"ok": False, "error": f"{quoi} : le pilote ne dépose qu'à l'heure d'un créneau proposé."}
        if proposed and (now or slot is not None or not _start_propose(it, start)):
            return {"ok": False, "error": "Heure annoncée du pilote absente des créneaux proposés pour cette action : rien déposé."}
        mandate = {"id": mid, "classe": classe}
    t = time.time()
    with _mx:
        if any(e["item_id"] == it["id"] and e["status"] in ACTIVE for e in _A["entries"]):
            return {"ok": False, "error": "Cette action a déjà un créneau validé : annulez-le d'abord pour en changer."}
    warns = []
    if now:
        when, origin = t, "maintenant"
    elif slot is not None:
        try:
            s = it["slots"][int(slot)]
        except (ValueError, TypeError, IndexError):
            return {"ok": False, "error": "Créneau proposé introuvable."}
        when, origin = float(s["start"]), "proposé"
    else:
        try:
            when = float(start)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Heure invalide."}
        if not (t - 60 <= when <= t + MAX_AHEAD_S):
            return {"ok": False, "error": "Heure hors plage : entre maintenant et dans 14 jours."}
        origin = "proposé" if proposed and via == "telegram" else "choisi"
    if mandate:
        origin = "pilote"
    end = when + it["duration_min"] * 60
    if origin != "proposé":   # ton choix prime, mais tu es prévenu de ce qu'il croise
        for j in (m.get("jobs") or {}).get(it["host"]) or []:
            if j["start"] - maint.MARGIN_S < end and j["end"] + maint.MARGIN_S > when:
                warns.append(f"Chevauche une tâche planifiée : {j['title']} à {datetime.fromtimestamp(j['start'], TZ).strftime('%H:%M')}.")
    if when < t - 60:
        return {"ok": False, "error": "Ce créneau est déjà passé."}
    e = {"id": uuid.uuid4().hex[:12], "item_id": it["id"], "title": it["title"], "host": it["host"], "auto": bool(it["auto"]),
         "start": when, "end": end, "duration_min": it["duration_min"], "origin": origin, "created": t, "ip": ip, "units": [], "skipped": [],
         "warnings": warns, "titles": it.get("titles") or [it["title"]]}
    if it["auto"]:
        if via == "telegram":
            if not it.get("remote_ok"):
                return {"ok": False, "error": "Cette action se valide dans l'app, avec la phrase secrète."}
            ip = "telegram"
            e["ip"] = ip
        elif mandate:
            ip = "pilote"
            e["ip"], e["mandate"] = ip, mandate
        else:
            ok, msg = remedy.verify_pin(pin, ip)
            if not ok:
                return {"ok": False, "error": msg, "pin": True}
        units, skipped, err = units_for(it, remedy.all_actions(), maint._RETIRED_RX)
        if err:
            return {"ok": False, "error": err}
        if actions is not None and not _memes_actions(actions, _unit_actions(units)):
            return {"ok": False, "error": _ACTIONS_CHANGEES}
        key = remedy.approval_key()
        if not key:
            return {"ok": False, "error": "Exécution désactivée : validation impossible."}
        e.update(units=units, skipped=skipped)
        e["mac"] = seal(e, key)
        e["actions"] = _unit_actions(units)   # après le sceau, qui ne le couvre pas : les sceaux existants restent valides
        _set(e, "planifié", f"Validé depuis {ip or 'le dashboard'} : exécution le {_when(when)} ({len(units)} commande(s)).")
    elif mandate:   # class_of exige `auto` : jamais atteint, mais un dépôt du pilote n'est jamais un simple rappel
        return {"ok": False, "error": "Cette action n'est pas du ressort du pilote."}
    else:
        if actions is not None and not _memes_actions(actions, sorted({a for a in it.get("actions") or [] if isinstance(a, str)})):
            return {"ok": False, "error": _ACTIONS_CHANGEES}
        e["actions"] = []
        _set(e, "planifié", f"Rappel posé pour le {_when(when)} : action manuelle, rien ne sera exécuté.")
    with _mx:
        if mandate:   # arrêt d'urgence traité pendant la validation : le créneau ne doit pas apparaître après coup
            try:
                from . import pilot
                stop = pilot.stopped()
            except Exception:  # noqa
                stop = True
            if stop:
                return {"ok": False, "error": "Arrêt d'urgence du pilote actif : aucun dépôt."}
        _A["entries"].append(e)
        _A["refused"].pop(it["id"], None)
        _save()
    STATE.event("info", it["host"], f"Créneau validé : {it['title']}", e["detail"], "maint")
    _publish()
    return {"ok": True, "entry": _pub(e), "warnings": warns}


def cancel(entry_id, ip=""):
    """Annule un créneau validé qui n'a pas commencé. Sans phrase secrète : annuler ne peut rien casser."""
    _load()
    with _mx:
        e = next((x for x in _A["entries"] if x["id"] == str(entry_id)[:20]), None)
        if not e:
            return {"ok": False, "error": "Créneau introuvable."}
        if e["status"] != "planifié":
            return {"ok": False, "error": f"Ce créneau est « {e['status']} » : il ne peut plus être annulé."}
        _set(e, "annulé", f"Annulé depuis {ip or 'le dashboard'}.")
        _save()
    STATE.event("info", e["host"], f"Créneau annulé : {e['title']}", "", "maint")
    _publish()
    return {"ok": True}


def _classe_visee(e, classe):
    """Créneau du pilote concerné par une annulation de la classe `classe` : la sienne, ou une classe illisible (dans le doute, annulé)."""
    if classe is None:
        return True
    m = e.get("mandate")
    c = m.get("classe") if isinstance(m, dict) else None
    try:
        from . import pilot   # import tardif : pilot importe agenda
        connues = pilot.CLASSES
    except Exception:  # noqa
        return True
    return not isinstance(c, str) or c not in connues or c == classe


def cancel_pilot(reason, classe=None):
    """Annule les créneaux déposés par le pilote encore « planifié » → leur nombre. `classe=None` (arrêt d'urgence) : tous ;
    sinon (disjonction d'une classe) : ceux de cette classe, et ceux dont la classe est illisible.
    Une exécution déjà en cours n'est pas interrompue ; les créneaux validés à la main ne sont pas touchés."""
    _load()
    with _mx:
        hit = [e for e in _A["entries"] if e.get("origin") == "pilote" and e.get("status") == "planifié" and _classe_visee(e, classe)]
        for e in hit:
            _set(e, "annulé", f"Annulé par le pilote : {str(reason)[:200]}.")
        if hit:
            _save()
    for e in hit:
        STATE.event("info", e["host"], f"Créneau du pilote annulé : {e['title']}", e["detail"], "maint")
    if hit:
        _publish()
    return len(hit)


def refuse(item_id, undo=False):
    """Refuse une proposition : elle n'est plus proposée pendant REFUSE_DAYS jours (ou la rétablit avec undo)."""
    _load()
    with _mx:
        if undo:
            _A["refused"].pop(str(item_id)[:200], None)
        else:
            _A["refused"][str(item_id)[:200]] = time.time() + REFUSE_DAYS * 86400
        _save()
    _publish()
    return {"ok": True}


def windows(host=None):
    """Fenêtres déjà réservées par des créneaux validés → [(début, fin, titre)] : `maint.py` ne propose rien par-dessus."""
    _load()
    with _mx:
        return [(e["start"], e["end"], e["title"]) for e in _A["entries"] if e["status"] in ACTIVE and (host is None or e["host"] == host)]


def _pub(e):
    d = {k: e.get(k) for k in ("id", "item_id", "title", "host", "auto", "start", "end", "duration_min", "origin", "status", "detail", "ip",
                               "warnings", "titles", "created", "result", "mandate")}
    d["n_units"], d["n_skipped"] = len(e.get("units") or []), len(e.get("skipped") or [])
    d["phase"], d["phase_t"], d["checks"] = e.get("phase"), e.get("phase_t"), e.get("checks") or []
    d["unit_status"] = e.get("unit_status") or [{"title": u["title"], "status": "attente"} for u in e.get("units") or []]
    d["history"] = (e.get("history") or [])[-8:]
    d["actions"] = _pub_actions(e)
    return d


def _pub_actions(e):
    """Actions exposées d'un créneau : relues dans ses unités, couvertes par le sceau, quand elles sont toutes lisibles ; sinon (pas
    d'unité, unité mal formée) le champ `actions` stocké hors sceau, s'il est une liste de chaînes ; sinon ce qui se lit des unités."""
    units = e.get("units")
    if isinstance(units, list) and units and all(isinstance(u, dict) and isinstance(u.get("aid"), str) and u["aid"] for u in units):
        return _unit_actions(units)
    acts = e.get("actions")
    if isinstance(acts, list) and all(isinstance(a, str) for a in acts):
        return list(acts)
    return _unit_actions(units if isinstance(units, list) else [])


def public():
    _load()
    now = time.time()
    with _mx:
        return {"entries": sorted((_pub(e) for e in _A["entries"]), key=lambda e: -e["start"])[:40],
                "refused": {k: v for k, v in _A["refused"].items() if v > now}, "caps": {"enabled": bool(remedy.approval_key())},
                "staging": bool(os.environ.get("INFRADASH_STAGING")), "t": now}


def all_entries():
    """Tous les créneaux (copies publiques), le plus tardif d'abord, sans la borne de 40 de `public()` : le pilote doit voir chacun
    des siens (créneau actif, créneau fini à traiter)."""
    _load()
    with _mx:
        return sorted((_pub(e) for e in _A["entries"]), key=lambda e: -e["start"])


def _publish():
    STATE.set("derived", "agenda", public())
    try:
        from . import maint
        maint.refresh_soon()   # les propositions tiennent compte des créneaux réservés
    except Exception:  # noqa
        pass


# ------------------------------------------------------------------------------------------------- contrôles avant
def precheck(e, ctx):
    """Contrôles juste avant l'exécution. Fonction pure : tout vient de `ctx`.

    ctx = {now, key, enabled, actions, fp(host, cmd) → empreinte ou None, host_up, backup_age_h, parity, lan_bps, gpu_util,
           remedy_busy, runs_last_hour, max_runs_h, forced, mandate_ok, mandate_text}
    (`mandate_ok`, `mandate_text` : lus seulement pour un créneau du pilote, qui porte `mandate`.)
    Rend (verdict, [{"ok", "text"}]) ; verdict = "go" | "attendre" | "reporter" | "périmé".
    """
    checks, verdict = [], "go"

    def add(ok, text, fail):
        nonlocal verdict
        checks.append({"ok": bool(ok), "text": text})
        order = ["go", "attendre", "reporter", "périmé"]
        if not ok and order.index(fail) > order.index(verdict):
            verdict = fail
    add(ctx.get("enabled"), "Exécution activée" if ctx.get("enabled") else "Exécution désactivée (exec.json)", "périmé")
    add(seal_ok(e, ctx.get("key")), "Validation intacte" if seal_ok(e, ctx.get("key")) else "Validation invalide : créneau modifié ou phrase secrète changée", "périmé")
    if e.get("mandate"):   # créneau du pilote : le mandat doit tenir encore à l'heure dite
        mok = ctx.get("mandate_ok") is True
        add(mok, "Mandat du pilote valide" if mok else (ctx.get("mandate_text") or "Mandat du pilote invalide"), "périmé")
    by = {a["id"]: a for a in ctx.get("actions") or []}
    changed = []
    for u in e.get("units") or []:
        a = by.get(u["aid"])
        cmds = dict(remedy._commands(a)) if a else {}
        if cmds.get(u["idx"]) != u["command"] or ctx["fp"](e["host"], u["command"]) != u["fp"]:
            changed.append(u["title"])
    add(not changed, "Plan de correction inchangé depuis la validation" if not changed
        else "Le plan a changé depuis la validation : " + ", ".join(sorted(set(changed)))[:160], "périmé")
    add(ctx.get("host_up"), "Machine joignable" if ctx.get("host_up") else "Machine injoignable", "reporter")
    if e["host"] == "nas":
        age = ctx.get("backup_age_h")
        add(age is not None and age <= BACKUP_MAX_H, f"Sauvegarde Appdata de {age:.0f} h" if age is not None else "Âge de la sauvegarde Appdata inconnu", "reporter")
        par = ctx.get("parity")
        add(par not in ("en_cours", "inconnu"), "Pas de contrôle de parité en cours" if par not in ("en_cours", "inconnu")
            else ("Contrôle de parité en cours" if par == "en_cours" else "État de la parité illisible"), "reporter")
        if not ctx.get("forced"):   # « maintenant » ou heure choisie à la main : tu assumes l'activité en cours
            lan, gpu = ctx.get("lan_bps"), ctx.get("gpu_util")
            add(lan is not None and lan < LAN_BUSY, "Pas de visionnage en cours" if lan is not None and lan < LAN_BUSY
                else ("Trafic maison → NAS inconnu" if lan is None else f"Visionnage en cours ({lan / 1e6:.1f} Mo/s entre la maison et le NAS)"), "attendre")
            add(gpu is None or gpu < GPU_BUSY, "GPU disponible" if gpu is None or gpu < GPU_BUSY else f"GPU occupé à {gpu:.0f} %", "attendre")
    add(not ctx.get("remedy_busy"), "Aucune autre exécution en cours" if not ctx.get("remedy_busy") else "Une autre exécution est en cours", "attendre")
    room = ctx.get("max_runs_h", 6) - ctx.get("runs_last_hour", 0)
    add(room >= len(e.get("units") or []), f"Limite horaire respectée ({len(e.get('units') or [])} commande(s), {room} possible(s))", "attendre")
    return verdict, checks


def _ctx(e, now):
    """Rassemble l'état réel pour `precheck`. Lecture seule : état en mémoire + deux lectures déjà faites par les collecteurs."""
    from . import actions as act_mod
    live = STATE.get("live", e["host"]) or {}
    chain = next((c for c in (STATE.get("derived", "backups") or {}).get("chains") or [] if c.get("id") == "appdata"), {})
    age = (now - chain["last_time"]) / 3600 if chain.get("last_time") else None
    edge = next((x for x in (STATE.get("derived", "topology") or {}).get("edges") or [] if x.get("from") == "lan" and x.get("to") == "nas"), None)
    parity, gpu = "inconnu", None
    if e["host"] == "nas":
        try:
            parity = act_mod._parity_state(live.get("array") or None)[0] if live.get("array") else "inconnu"
        except Exception:  # noqa
            parity = "inconnu"
        try:
            from . import ai
            g = ai._gpu_reading()
            gpu = g.get("util") if g else None
        except Exception:  # noqa
            gpu = None

    def fp(host, cmd):
        try:
            return remedy._fingerprint(host, remedy.parse(host, cmd))
        except remedy.Refused:
            return None
    with remedy._mx:
        runs = len([x for x in remedy._HIST if now - x < 3600])
    m, mok, mtext = e.get("mandate"), None, None
    if m:   # créneau du pilote : mandat relu à l'heure dite (révoqué, expiré, remplacé, classe en ombre, arrêt d'urgence → refus)
        try:
            from . import pilot   # import tardif : pilot importe agenda
            ok, why = pilot.mandate_ok(m.get("classe"), m.get("id"), now)
            stop = pilot.stopped()
        except Exception:  # noqa
            ok, why, stop = False, "état du pilote illisible", False
        mok = bool(ok) and not stop
        mtext = "Mandat du pilote valide" if mok else ("Arrêt d'urgence du pilote actif" if stop else f"Mandat du pilote invalide : {why}")
    return {"now": now, "key": remedy.approval_key(), "enabled": remedy.config()[0] is not None,
            "actions": remedy.all_actions(), "fp": fp,
            "host_up": bool(live) and not live.get("down") and now - (live.get("t") or 0) < FRESH_S,
            "backup_age_h": age, "parity": parity, "lan_bps": (edge["ab"] + edge["ba"]) if edge else None, "gpu_util": gpu,
            "remedy_busy": (remedy._RUN or {}).get("status") == "en_cours", "runs_last_hour": runs, "max_runs_h": remedy.MAX_RUNS_H,
            "forced": e.get("origin") not in ("proposé", "pilote") and not m,   # le pilote n'est jamais « forcé » : visionnage et GPU s'appliquent
            "mandate_ok": mok, "mandate_text": mtext}


# ---------------------------------------------------------------------------------------------- vérification après
def verify_after(names, rounds):
    """Verdict après exécution. Fonction pure.

    names = conteneurs concernés ; rounds = relevés successifs, chacun {"fresh": bool, "containers": [{name, state, health, restarts}]}.
    Rend (statut, détail) ; statut = "fait" | "échec" | "à confirmer". Sans relevé frais ou sans nom, jamais « fait ».
    """
    if not names:
        return "à confirmer", "Conteneurs concernés inconnus : exécution terminée sans erreur, état à vérifier."
    if not rounds or not all(r.get("fresh") for r in rounds):
        return "à confirmer", "La machine n'a pas pu être relue après l'exécution."
    last = {c["name"]: c for c in rounds[-1]["containers"]}
    first = {c["name"]: c for c in rounds[0]["containers"]}
    bad = []
    for n in names:
        c = last.get(n)
        if not c:
            bad.append(f"{n} absent")
        elif c.get("state") != "running":
            bad.append(f"{n} {c.get('state') or 'arrêté'}")
        elif c.get("health") == "unhealthy":
            bad.append(f"{n} unhealthy")
        elif len(rounds) > 1 and (c.get("restarts") or 0) > ((first.get(n) or {}).get("restarts") or 0):
            bad.append(f"{n} redémarre en boucle")
    if bad:
        return "échec", "Après l'exécution : " + ", ".join(bad) + "."
    return "fait", f"{len(names)} conteneur(s) relu(s) en marche à {len(rounds)} relevés d'écart : " + ", ".join(sorted(names)[:8]) + "."


def _reading(host):
    live = STATE.get("live", host) or {}
    cts = STATE.get("live", f"{host}_containers") or []
    return {"fresh": bool(live) and not live.get("down") and time.time() - (live.get("t") or 0) < FRESH_S,
            "containers": [{k: c.get(k) for k in ("name", "state", "health", "restarts")} for c in cts if isinstance(c, dict)]}


# ----------------------------------------------------------------------------------------------------- exécution
def _wait_run(run_id):
    t0 = time.time()
    while time.time() - t0 < RUN_TIMEOUT_S:
        r = remedy._public() or {}
        if r.get("run_id") == run_id and r.get("status") != "en_cours":
            return r
        time.sleep(3)
    return {"status": "erreur", "error": "délai dépassé"}


def rollback_targets(units_names, rounds):
    """Après une vérification en échec : rangs des commandes dont au moins un conteneur est en panne. Fonction pure."""
    return [k for k, names in enumerate(units_names) if names and verify_after(sorted(names), rounds)[0] == "échec"]


def _rounds(e, what):
    rounds = []
    for i in range(VERIFY_ROUNDS):
        _phase(e, f"{what} {i + 1}/{VERIFY_ROUNDS} : relevé des conteneurs dans {VERIFY_WAIT_S} s")
        time.sleep(VERIFY_WAIT_S)
        rounds.append(_reading(e["host"]))
    return rounds


def _rollback(e, ks, runs, unit_names):
    """Retour arrière des commandes de rangs `ks` (la plus récente d'abord), puis vérification → (état, phrase).
    état = "fait" | "échec" | "à confirmer" | "non" (pas de retour arrière automatique pour ces commandes)."""
    undone, notes, names = [], [], set()
    for k in sorted(ks, reverse=True):
        u = e["units"][k]
        if not runs.get(k):
            continue
        _phase(e, f"Retour arrière — {u['title']}", k, "retour arrière")
        r = remedy.undo_approved(runs[k], f"créneau validé le {_when(e['created'])}")
        if not r.get("ok"):
            if not r.get("nothing"):
                notes.append(f"« {u['title']} » : {r.get('error')}")
            _phase(e, "Retour arrière non joué", k, "erreur")
            continue
        res = _wait_run(r["run"]["run_id"])
        if res.get("status") != "ok":
            step = next((x for x in res.get("steps") or [] if x.get("status") == "erreur"), {})
            _phase(e, "Retour arrière en échec", k, "erreur")
            return "échec", f"Retour arrière en échec pour « {u['title']} » à l'étape « {step.get('text', '?')} » : à reprendre à la main."
        undone.append(k)
        names |= unit_names[k]
        _phase(e, "Ancienne version remise", k, "annulée")
    if not undone:
        return "non", ("Pas de retour arrière automatique : " + " ; ".join(notes)[:300] + ".") if notes else ""
    status, detail = verify_after(sorted(names), _rounds(e, "Vérification après retour arrière"))
    if status == "fait":
        return "fait", "Retour arrière fait : l'ancienne version tourne de nouveau (" + ", ".join(sorted(names)[:6]) + "), relue en marche."
    return status, "Retour arrière joué, mais " + ("l'ancienne version ne tourne pas correctement. " if status == "échec" else "non vérifié. ") + detail


def _espace_docker(p):
    """Créneau `maj_maison` : (bon, phrase) d'après le contrôle d'espace Docker de la préparation, reconnu à son identifiant
    `remedy.CHECK_DOCKER_SPACE` (seuil et niveau de remedy inchangés : `ok` faux au niveau `warn` laisse `preflight_ok` vrai).
    Échec fermé : liste des contrôles absente ou mal formée, contrôle absent (relevé illisible) ou en double, `ok` autre que
    strictement True → (False, raison). Pure."""
    checks = p.get("checks") if isinstance(p, dict) else None
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return False, "contrôles de la préparation illisibles"
    esp = [c for c in checks if c.get("id") == remedy.CHECK_DOCKER_SPACE]
    if len(esp) != 1:
        return False, "espace libre pour Docker non relu par la préparation"
    return esp[0].get("ok") is True, str(esp[0].get("text") or "espace libre pour Docker")[:200]


def _execute(e):
    """Fil d'exécution d'un créneau : chaque commande passe par remedy.plan (vérifications SSH) puis remedy.execute_approved."""
    names, rollback, done, launched = set(), [], 0, False   # launched : au moins une commande acceptée par le moteur (disjoncteur du pilote)
    runs, unit_names, whole, before_run = {}, [set() for _ in e["units"]], False, set()
    m = e.get("mandate")
    classe = m.get("classe") if isinstance(m, dict) else None
    maison = classe == "maj_maison"   # reconstruction maison : pas de lancement non plus dans un projet avec base, ni sans espace Docker
    not_run = ""

    def fail(k, detail):
        """Une commande a échoué en cours de route : retour arrière de celle-ci, les précédentes restent en place."""
        st, txt = _rollback(e, [k], runs, unit_names)
        return _finish(e, "échec", detail + (" " + txt if txt else ""), done, [] if st == "fait" else rollback, undo=st, launched=launched)
    try:
        from . import pilot   # import tardif (pilot importe agenda), dans le try : le verrou « en cours » est toujours rendu
        maj = classe in pilot.MAJ_CLASSES   # mise à jour du pilote (images ou reconstruction maison) : pas de filet, pas de lancement
        origin = f"pilote, mandat {e['mandate']['id']}" if e.get("mandate") else f"créneau validé le {_when(e['created'])}"
        for k, u in enumerate(e["units"]):
            n, t_unit = len(e["units"]), time.time()
            _phase(e, f"Commande {k + 1}/{n} : vérifications préalables sur la machine — {u['title']}", k, "préparation")
            p = None
            for _ in range(5):   # remedy.plan refuse deux préparations à moins de 2 s d'écart
                p = remedy.plan(u["aid"], u["idx"], "agenda")
                if p.get("ok") or "trop rapprochée" not in (p.get("error") or ""):
                    break
                time.sleep(3)
            if not p.get("ok") or p["fingerprint"] != u["fp"] or not p["preflight_ok"]:
                _phase(e, "Arrêt avant exécution", k, "refusée")
            if not p.get("ok"):
                return _finish(e, "échec", f"Préparation refusée pour « {u['title']} » : {p.get('error')}", done, rollback, launched=launched)
            if p["fingerprint"] != u["fp"]:
                return _finish(e, "périmé", f"« {u['title']} » a changé entre la validation et l'exécution : rien n'a été lancé pour elle.", done, rollback, launched=launched)
            if not p["preflight_ok"]:
                ko = "; ".join(c["text"] for c in p["checks"] if not c["ok"])[:300]
                return _finish(e, "échec" if done else "reporté", f"Vérifications préalables en échec pour « {u['title']} » : {ko}", done, rollback, launched=launched)
            bloque = None   # (phase, raison) : commande non lancée, décidé sur la préparation, avant tout lancement
            if maj and not (isinstance(p.get("undo"), list) and p["undo"]):   # § 5.2 point 7 (maj_images) ; aussi pour maj_maison
                why = str(p.get("undo_why") or "retour arrière automatique non annoncé par la préparation")[:300]
                bloque = ("Pas de retour arrière automatique : non lancée", f"pas de retour arrière automatique possible ({why})")
            elif maison and p.get("projet_base") is not False:
                # projet 3a, § 5.2 point 9 (projet sans base), contrôlé au lancement : `undo_steps` garde le retour arrière d'une
                # reconstruction pure dans un projet avec base, il ne protège donc pas ici. La préparation dit si le projet en contient
                # une (`projet_base`) ; True, None, absent ou autre chose que False → non lancée. Raison fixe : ni image, ni chemin.
                bloque = ("Projet avec base de données possible : non lancée",
                          "projet avec base de données, ou non relu par la préparation : pas de reconstruction automatique")
            elif maison:   # projet 3a, § 5.5 : la préparation revérifie l'espace Docker ; insuffisant ou non relu → non lancée
                ok_esp, why = _espace_docker(p)
                if not ok_esp:
                    bloque = ("Espace Docker insuffisant ou non relu : non lancée", f"espace libre pour Docker insuffisant ou non relu ({why})")
            if bloque:
                _phase(e, bloque[0], k, "refusée")
                not_run = (f"« {u['title']} » non lancée : {bloque[1]}."
                           + (" Les commandes suivantes non plus." if k + 1 < n else ""))
                if not launched:
                    return _finish(e, "reporté", not_run + " Rien n'a été lancé.", done, rollback, launched=launched)
                break
            unit_names[k] = set(p.get("names") or [b["line"].split()[0].lstrip("/") for b in p.get("before") or [] if b.get("line")])
            if p.get("whole_host"):   # apt : tout ce qui tournait avant doit tourner après
                whole = True
                before_run = {c["name"] for c in _reading(e["host"])["containers"] if c.get("state") == "running"}
            names |= unit_names[k]
            rollback += [r for r in p.get("rollback") or [] if r not in rollback]
            _phase(e, f"Commande {k + 1}/{n} : exécution — {u['title']}", k, "en cours")
            r = remedy.execute_approved(p["plan_id"], p["fingerprint"], origin)
            if not r.get("ok"):
                _phase(e, "Lancement refusé", k, "refusée")
                return _finish(e, "échec" if done else "reporté", f"Lancement refusé pour « {u['title']} » : {r.get('error')}", done, rollback, launched=launched)
            launched = True
            runs[k] = r["run"]["run_id"]
            res = _wait_run(runs[k])
            _phase(e, f"Commande {k + 1}/{n} terminée", k, "ok" if res.get("status") == "ok" else "erreur", time.time() - t_unit)
            if res.get("status") != "ok":
                step = next((s for s in res.get("steps") or [] if s.get("status") == "erreur"), {})
                return fail(k, f"« {u['title']} » a échoué à l'étape « {step.get('text', '?')} » : {(step.get('out') or res.get('error') or '')[-300:]}")
            done += 1
        rounds = _rounds(e, "Vérification")
        status, detail = verify_after(sorted(names | before_run), rounds)
        if not_run:
            detail += f" {done}/{len(e['units'])} commande(s) lancée(s). " + not_run
        if whole and os.path.exists("/var/run/reboot-required"):
            detail += " Un redémarrage du homelab est nécessaire pour finir (noyau ou bibliothèque) : à faire toi-même, quand tu veux."
        if status == "échec":
            st, txt = _rollback(e, rollback_targets(unit_names, rounds), runs, unit_names)
            return _finish(e, "échec", detail + (" " + txt if txt else ""), done, [] if st == "fait" else rollback, undo=st, launched=launched)
        _finish(e, status, detail, done, rollback, launched=launched)
    except Exception as ex:  # noqa
        _finish(e, "à confirmer", f"Erreur interne pendant l'exécution ({type(ex).__name__}) : état réel à vérifier sur la machine.", done, rollback,
                launched=launched)
    finally:
        _running["id"] = None


def _finish(e, status, detail, done, rollback, undo=None, launched=False):
    """`launched` : au moins une commande a été acceptée par le moteur (un échec sans lancement ne fait pas disjoncter le pilote)."""
    with _mx:
        e["result"] = {"done": done, "total": len(e["units"]), "rollback": rollback[:6], "finished": time.time(), "undo": undo,
                       "launched": bool(launched)}
        e["phase"] = None
        if status in ("échec", "à confirmer") and rollback:
            detail += " Pour revenir en arrière : " + " | ".join(rollback[:3])[:500]
        _set(e, status, detail)
        _save()
    lvl = {"fait": "ok", "échec": "crit", "à confirmer": "warn", "reporté": "warn", "périmé": "warn"}.get(status, "info")
    STATE.event(lvl, e["host"], f"Maintenance {status} : {e['title']}", f"{done}/{len(e['units'])} commande(s). {detail}"[:600], "maint")
    _publish()


def tick():
    """Boucle (30 s) : lance les créneaux arrivés à l'heure, après contrôle. Un seul à la fois."""
    _load()
    now = time.time()
    changed = False
    with _mx:
        n0 = len(_A["entries"])
        _A["entries"] = [e for e in _A["entries"] if e["status"] in ACTIVE or now - e.get("start", now) < KEEP_S]
        _A["refused"] = {k: v for k, v in _A["refused"].items() if v > now}
        changed = len(_A["entries"]) != n0
        due = sorted((e for e in _A["entries"] if e["status"] == "planifié" and e["start"] <= now and e.get("retry_at", 0) <= now), key=lambda e: e["start"])
    for e in due:
        if not e["auto"]:
            with _mx:
                _set(e, "rappel envoyé", "C'est l'heure : action manuelle, les commandes sont dans le plan de correction (Sécurité).")
                changed = True
            STATE.event("warn", e["host"], f"Créneau de maintenance, c'est l'heure : {e['title']}", "Action manuelle : à toi de jouer. " + e["detail"], "maint")
            continue
        if _running["id"]:
            break
        if os.environ.get("INFRADASH_STAGING"):
            with _mx:
                _set(e, "simulé", "Instance de test : contrôles non joués, rien n'a été exécuté.")
                changed = True
            continue
        verdict, checks = precheck(e, _ctx(e, now))
        ko = "; ".join(c["text"] for c in checks if not c["ok"])
        with _mx:
            if e["status"] != "planifié":   # annulé pendant les contrôles (cancel, cancel_pilot) : on n'y touche plus
                continue
            if e.get("mandate"):   # arrêt d'urgence posé pendant les contrôles : relu sous le verrou, juste avant le lancement
                try:
                    from . import pilot   # import tardif : pilot importe agenda
                    stop = pilot.stopped()
                except Exception:  # noqa
                    stop = None
                if stop is not False:
                    st = "annulé" if stop else "périmé"
                    _set(e, st, "Arrêt d'urgence du pilote posé juste avant le lancement : rien n'a été exécuté." if stop
                         else "État du pilote illisible juste avant le lancement : rien n'a été exécuté.")
                    changed = True
                    STATE.event("warn", e["host"], f"Maintenance {st} : {e['title']}", e["detail"], "maint")
                    continue
            e["checks"] = checks
            if verdict == "attendre" and now - e["start"] < LATE_S:
                e["retry_at"] = now + RETRY_S
                e["detail"] = f"En attente, nouvel essai à {datetime.fromtimestamp(e['retry_at'], TZ).strftime('%H:%M')} : {ko}"
                changed = True
                continue
            if verdict != "go":
                status = "périmé" if verdict == "périmé" else "reporté"
                _set(e, status, ("Créneau dépassé de 45 min. " if verdict == "attendre" else "") + ko + " Rien n'a été exécuté : choisis un nouveau créneau.")
                changed = True
                STATE.event("warn", e["host"], f"Maintenance {status} : {e['title']}", e["detail"], "maint")
                continue
            if now - e["start"] > LATE_S:
                _set(e, "reporté", "Créneau dépassé de plus de 45 min (dashboard arrêté ?). Rien n'a été exécuté : choisis un nouveau créneau.")
                changed = True
                continue
            _set(e, "en cours", f"Contrôles réussis, exécution de {len(e['units'])} commande(s).")
            _running["id"] = e["id"]
            changed = True
        STATE.event("warn", e["host"], f"Maintenance lancée : {e['title']}", f"Créneau validé le {_when(e['created'])}, {len(e['units'])} commande(s).", "maint")
        threading.Thread(target=_execute, args=(e,), daemon=True, name="agenda").start()
        break
    if changed:
        with _mx:
            _save()
    if changed or not STATE.get("derived", "agenda"):
        _publish()
