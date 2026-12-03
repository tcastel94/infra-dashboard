"""Pilote : actions autonomes sous mandat signé — état, mandats et conditions de signature (tâche 1).

@author : Jeff Pomponne

Le pilote redémarre seul un conteneur « unhealthy » hors base de données, mais seulement dans le cadre d'un mandat que TU as signé.
Ce module porte le socle : l'état par classe d'action, les mandats scellés et les conditions pour en signer un.

Garde-fous :
1. Chaque classe d'action a un mode : `ombre` (le pilote décide sans rien faire), `préavis` (il annonce, tu peux t'opposer),
   `autonome`. Toute classe démarre en `ombre`. Un fichier absent, vide ou corrompu donne `ombre` partout, sans exception.
2. Un mandat est signé avec la phrase secrète de `remedy.py` (mêmes verrous), jamais par Telegram. Il est scellé (HMAC) avec une clé
   dérivée de la phrase secrète hachée, préfixe distinct de celui de l'agenda : changer la phrase secrète invalide tous les mandats.
   Il dure 90 jours, puis la classe retombe en `ombre`. Une instance de test (`INFRADASH_STAGING=1`) est toujours en `ombre`.
3. Conditions de signature (`can_sign`, fonction pure, vérifiées côté serveur) : jamais d'`ombre` à `autonome` directement ; 14 jours
   d'ombre et 2 réussites manuelles du même genre de commande avant le premier `préavis` ; 7 jours de `préavis` avant `autonome` ;
   renouvellement seulement sans disjonction depuis 30 jours ; réarmement après disjonction pas avant 24 h, et en `préavis`.
4. Le journal d'audit ne compte comme « réussite manuelle » que les exécutions réussies, sur 90 jours, dont toutes les étapes sont
   du genre de la classe et dont l'origine n'est pas le pilote. Une ligne illisible est ignorée.
5. Révoquer un mandat ne demande pas la phrase secrète : ça ne peut rien casser. Un fichier d'arrêt d'urgence existant suspend le pilote.

Fichier : data/pilot.json (droits 600, écriture atomique, jamais versionné).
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

from . import remedy
from .config import DATA_DIR

CLASSES = {"redemarrage": {"label": "Redémarrage d'un conteneur unhealthy", "kinds": ("restart",), "hosts": ("nas", "homelab"),
                           "audit_kinds": ("restart",)}}
FILE = os.path.join(DATA_DIR, "pilot.json")
STOP_FILE = os.environ.get("INFRADASH_PILOT_STOP_FILE", os.path.expanduser("~/.config/infradash/pilot.stop"))
MODES = ("ombre", "préavis", "autonome")

PREAVIS_S = 900               # préavis avant un lancement en mode préavis
MANDATE_DAYS = 90             # durée d'un mandat
SHADOW_MIN_DAYS = 14          # ombre minimale avant le premier préavis
MIN_MANUAL_OK = 2             # réussites manuelles exigées avant le premier préavis
PREAVIS_MIN_DAYS = 7          # préavis minimal avant autonome
REARM_WAIT_S = 86400          # attente après une disjonction avant de réarmer
NO_TRIP_DAYS = 30             # sans disjonction pour renouveler
BUDGET_24H = 2                # lancements du pilote par 24 h
RETRY_S = 3600                # délai avant un nouvel essai sur le même conteneur
MAX_TRIES = 3                 # essais par conteneur
OPPOSE_S = 86400              # une opposition tient 24 h
MASS_COUNT = 5                # conteneurs en panne qui font disjoncter (panne de masse)
MASS_GAP_S = 300
MASS_LOOKBACK_S = 1800
FRESH_S = 90                  # un relevé plus vieux que ça ne prouve rien
BACKUP_MAX_H = 26             # la sauvegarde de la nuit doit dater de moins de 26 h
ENQUETE_GAP_S = 21600         # enquête automatique : au plus une toutes les 6 h
ENQUETE_LINES = 8             # lignes de journal gardées par l'enquête
AUDIT_DAYS = 90               # fenêtre des réussites manuelles
DISAGREE_DAYS = 14            # un « pas d'accord » bloque la première signature pendant 14 jours
DAY = 86400

_mx = threading.RLock()
_P = {"loaded": False, "classes": {}, "disagree": {}}


# ------------------------------------------------------------------------------------------------------- stockage
def _new(now=None):
    now = now or time.time()
    return {"mode": "ombre", "shadow_since": now, "mode_since": now, "tripped_at": None, "mandate": None}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _load():
    with _mx:
        if _P["loaded"]:
            return
        _P["loaded"] = True
        _P["classes"], _P["disagree"] = {}, {}
        try:
            with open(FILE) as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("forme inattendue")
            for c, s in (d.get("classes") or {}).items():
                if c in CLASSES and isinstance(s, dict):
                    base = _new()
                    for k in ("shadow_since", "mode_since"):
                        if _num(s.get(k)) is not None:
                            base[k] = _num(s[k])
                    base["tripped_at"] = _num(s.get("tripped_at"))
                    base["mode"] = s["mode"] if s.get("mode") in MODES else "ombre"
                    base["mandate"] = s["mandate"] if isinstance(s.get("mandate"), dict) else None
                    _P["classes"][c] = base
            _P["disagree"] = {str(k): v for k, v in (d.get("disagree") or {}).items() if _num(v) is not None}
        except (OSError, ValueError, AttributeError):
            _P["classes"], _P["disagree"] = {}, {}   # fichier absent ou corrompu : tout repart en ombre


def _save():
    """Écrit l'état ; renvoie False si l'écriture a échoué (disque plein ou en lecture seule), .tmp nettoyé."""
    tmp = FILE + ".tmp"
    try:
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        with open(tmp, "w") as f:
            json.dump({"classes": _P["classes"], "disagree": _P["disagree"]}, f, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, FILE)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def class_state(classe):
    """Copie de l'état d'une classe ; créée en ombre si elle manque. {mode, shadow_since, mode_since, tripped_at, mandate}."""
    _load()
    with _mx:
        if classe not in _P["classes"]:
            _P["classes"][classe] = _new()
            _save()
        return json.loads(json.dumps(_P["classes"][classe]))


# ------------------------------------------------------------------------------------------------------- mandats
def mandate_key():
    """Clé de scellement des mandats, dérivée de la phrase secrète hachée (préfixe distinct de l'agenda). None sans exec.json."""
    cfg, _ = remedy.config()
    try:
        return hashlib.sha256(b"infradash-mandat:" + bytes.fromhex(cfg["hash"])).digest() if cfg else None
    except (KeyError, ValueError, TypeError):
        return None


def mandate_seal(m, key):
    body = json.dumps([m["id"], m["classe"], m["mode"], round(m["signed"]), round(m["expires"])], ensure_ascii=False)
    return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()


def mandate_ok(classe, mandate_id=None, now=None):
    """(valide, raison) : sceau intact, non expiré, mode ≠ ombre, cohérent avec l'état ; `mandate_id` doit être celui du mandat courant."""
    if classe not in CLASSES:
        return False, "classe inconnue"
    st = class_state(classe)
    m = st["mandate"]
    if not isinstance(m, dict):
        return False, "aucun mandat"
    key = mandate_key()
    if not key:
        return False, "exécution non configurée"
    try:
        if m.get("classe") != classe or m.get("mode") not in MODES or not hmac.compare_digest(str(m.get("mac") or ""), mandate_seal(m, key)):
            return False, "sceau du mandat invalide"
        expires = float(m["expires"])
    except (KeyError, TypeError, ValueError):
        return False, "sceau du mandat invalide"
    if m["mode"] == "ombre" or st["mode"] != m["mode"]:
        return False, "mandat sans effet (mode ombre ou incohérent)"
    if (now or time.time()) >= expires:
        return False, "mandat expiré"
    if mandate_id is not None and mandate_id != m.get("id"):
        return False, "ce n'est plus le mandat courant"
    return True, ""


def _bot_actif():
    from . import tgbot   # import tardif : tgbot dépend de modules qui chargent le pilote
    return tgbot.config()[0] is not None


def effective_mode(classe, now=None):
    """Mode réellement appliqué : `ombre` si mandat invalide, instance de test, ou préavis sans bot Telegram actif."""
    if os.environ.get("INFRADASH_STAGING") or classe not in CLASSES:
        return "ombre"
    try:
        if not mandate_ok(classe, None, now)[0]:
            return "ombre"
        mode = (class_state(classe)["mandate"] or {}).get("mode")
        if mode not in ("préavis", "autonome"):
            return "ombre"
        if mode == "préavis" and not _bot_actif():
            return "ombre"
        return mode
    except Exception:   # en cas de doute, le pilote ne fait rien
        return "ombre"


# ------------------------------------------------------------------------------------------------------- conditions
def can_sign(st, target, now, manual_ok, disagreements):
    """(permis, raisons) : tableau des conditions de signature (§ 5.4). Pure : tout ce qu'elle lit lui est passé."""
    if target not in MODES or target == "ombre":
        return False, ["Mode demandé inconnu : seuls préavis et autonome se signent (le retour en ombre se fait par révocation)."]
    mode, tripped = st.get("mode"), st.get("tripped_at")
    since = st.get("mode_since") or now
    if tripped and tripped > since:   # réarmement après disjonction
        if now - tripped < REARM_WAIT_S:
            return False, [f"Réarmement impossible avant {REARM_WAIT_S // 3600} h après la disjonction (le temps de lire l'enquête)."]
        if target != "préavis":
            return False, ["Après une disjonction, on repasse par le préavis : jamais directement en autonome."]
        return True, []
    if target == "autonome":
        if mode == "autonome":   # renouvellement
            return _renew(tripped, now)
        if mode != "préavis":
            return False, ["Jamais d'ombre à autonome directement : il faut d'abord un mandat en préavis."]
        if now - since < PREAVIS_MIN_DAYS * DAY:
            return False, [f"{PREAVIS_MIN_DAYS} jours de préavis sans disjonction requis ({int((now - since) / DAY)} écoulés)."]
        return True, []
    if mode == "préavis":   # renouvellement du préavis
        return _renew(tripped, now)
    if mode == "autonome":
        return False, ["Passage de autonome à préavis non prévu : révoquer le mandat, puis signer de nouveau."]
    why = []
    shadow = now - (st.get("shadow_since") or now)
    if shadow < SHADOW_MIN_DAYS * DAY:
        why.append(f"{SHADOW_MIN_DAYS} jours d'ombre requis ({int(shadow / DAY)} écoulés).")
    if manual_ok < MIN_MANUAL_OK:
        why.append(f"{MIN_MANUAL_OK} exécutions manuelles réussies requises sur {AUDIT_DAYS} jours ({manual_ok} trouvées).")
    if disagreements:
        why.append("Un « pas d'accord » de moins de 14 jours est en cours : retire-le ou attends.")
    return not why, why


def _renew(tripped, now):
    if tripped and now - tripped < NO_TRIP_DAYS * DAY:
        return False, [f"Renouvellement refusé : une disjonction date de moins de {NO_TRIP_DAYS} jours."]
    return True, []


def manual_ok_count(classe, now=None):
    """Exécutions manuelles réussies de cette classe sur 90 jours, d'après le journal d'audit. Absent ou ligne illisible : ce qui se lit."""
    kinds = CLASSES.get(classe, {}).get("audit_kinds", ())
    limit = (now or time.time()) - AUDIT_DAYS * DAY
    n = 0
    try:
        with open(remedy.AUDIT_FILE, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return 0
    for line in lines:
        try:
            r = json.loads(line)
            steps = r.get("steps")
            if (not isinstance(r, dict) or r.get("ok") is not True or float(r.get("t") or 0) < limit or not isinstance(steps, list) or not steps
                    or str(r.get("origin") or "").startswith("pilote") or any(not isinstance(s, dict) or s.get("kind") not in kinds for s in steps)):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        n += 1
    return n


def _disagreements(now):
    return sum(1 for t in _P["disagree"].values() if now - t < DISAGREE_DAYS * DAY)


# ------------------------------------------------------------------------------------------------------- signature
def sign(classe, mode, pin, ip=""):
    """Signe un mandat : phrase secrète d'abord (mêmes verrous que remedy), puis conditions du tableau. Le navigateur n'envoie que
    la classe, le mode et la phrase."""
    if classe not in CLASSES or mode not in MODES:
        return {"ok": False, "error": "Classe ou mode inconnu.", "reasons": [], "pin": False}
    ok, msg = remedy.verify_pin(pin, ip)
    if not ok:
        return {"ok": False, "error": msg, "reasons": [], "pin": True}
    key = mandate_key()
    if not key:
        return {"ok": False, "error": "Exécution non configurée : pas de phrase secrète.", "reasons": [], "pin": False}
    _load()
    now = time.time()
    st = class_state(classe)
    permis, why = can_sign(st, mode, now, manual_ok_count(classe, now), _disagreements(now))
    if not permis:
        return {"ok": False, "error": "Conditions de signature non remplies.", "reasons": why, "pin": False}
    m = {"id": uuid.uuid4().hex[:12], "classe": classe, "mode": mode, "signed": now, "expires": now + MANDATE_DAYS * DAY}
    m["mac"] = mandate_seal(m, key)
    with _mx:
        cur = _P["classes"][classe]
        avant = dict(cur)
        if cur["mode"] != mode or (cur.get("tripped_at") and cur["tripped_at"] > cur["mode_since"]):   # renouvellement : l'horloge du mode continue
            cur["mode_since"] = now
        cur["mode"], cur["mandate"] = mode, m
        if not _save():   # un mandat qui n'est pas sur disque n'existe pas : on revient à l'état d'avant
            cur.clear()
            cur.update(avant)
            return {"ok": False, "error": "Écriture de pilot.json impossible : mandat non signé.", "reasons": [], "pin": False}
    return {"ok": True, "mandate": dict(m)}


def revoke(classe, ip=""):
    """Retour en ombre, sans phrase secrète. `shadow_since` reste inchangé : l'ancienneté de l'ombre n'est pas perdue."""
    if classe not in CLASSES:
        return {"ok": False, "error": "Classe inconnue."}
    class_state(classe)
    with _mx:
        cur = _P["classes"][classe]
        if cur["mode"] != "ombre":
            cur["mode_since"] = time.time()
        cur["mode"], cur["mandate"] = "ombre", None
        if not _save():   # on garde l'ombre en mémoire (le plus prudent), mais l'ancien mandat reviendrait au redémarrage : on le dit
            return {"ok": False, "error": "Écriture de pilot.json impossible : révoqué en mémoire seulement, l'ancien mandat reviendrait "
                                          "au redémarrage. Libère de la place ou crée le fichier d'arrêt d'urgence."}
    return {"ok": True}


def stopped():
    """Arrêt d'urgence : la présence du fichier suspend le pilote."""
    return os.path.exists(STOP_FILE)


# ------------------------------------------------------------------------------------------------------- décision (§ 5.2, § 5.5)
def class_of(item):
    """Classe d'action d'un élément de maintenance, ou None s'il n'est pas du ressort du pilote. Pure.
    Redémarrage : kind `restart`, machine de la classe, `auto`, une seule action, et aucune base de données dans le titre ni l'image
    (l'élément ne porte pas toujours l'image : on teste ce qu'il porte)."""
    from . import maint   # import tardif, comme le reste du code
    spec = CLASSES["redemarrage"]
    if (item.get("kind") not in spec["kinds"] or item.get("host") not in spec["hosts"] or not item.get("auto")
            or len(item.get("actions") or []) != 1):
        return None
    if maint._DB_RX.search(f"{item.get('title') or ''} {item.get('image') or ''}"):
        return None
    return "redemarrage"


_NOM_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")


def _nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def mass_episode(events, host, now):
    """Vrai si au moins MASS_COUNT conteneurs distincts de cette machine ont un événement `container` dans les MASS_LOOKBACK_S dernières
    secondes, en chaîne : des événements espacés d'au plus MASS_GAP_S (5 min) forment un seul épisode (reboot, mise à jour collective).
    Pure. Prudence : un événement sans date lisible est ignoré (il ne peut pas être situé), mais un événement dont le nom de conteneur
    ne s'extrait pas (vide, ou qui n'a pas la forme d'un nom de conteneur) compte comme un conteneur distinct à lui seul, pour ne jamais sous-compter une panne de masse."""
    from . import forecast   # son extracteur gère « Conteneur recréé/arrêté/supprimé : x » ; watch._ev_name les confond
    evs = sorted((e for e in events if isinstance(e, dict) and e.get("kind") == "container" and e.get("host") == host
                  and _nombre(e.get("t")) and now - MASS_LOOKBACK_S <= e["t"] <= now), key=lambda e: e["t"])
    groupe, dernier = set(), None
    for i, e in enumerate(evs):
        if dernier is not None and e["t"] - dernier > MASS_GAP_S:
            groupe = set()
        titre = e.get("title")
        nom = forecast._ev_name(titre) if isinstance(titre, str) else ""
        groupe.add(nom if _NOM_RX.fullmatch(nom) else ("?", i))   # nom vide ou invraisemblable (ex. « Nouveau conteneur ») : un par événement
        dernier = e["t"]
        if len(groupe) >= MASS_COUNT:
            return True
    return False


_BOOLS = ("stopped", "tripped", "retired", "active_entry", "host_fresh", "mass")
_PARITE_LIBRE = ("aucun",)   # seul état de `actions._parity_state` qui laisse passer : ni contrôle en cours, ni en pause


def _contexte_incomplet(ctx):
    """Nom de la première clé absente ou mal formée de `ctx`, ou None."""
    if not isinstance(ctx, dict):
        return "ctx"
    if not _nombre(ctx.get("now")):
        return "now"
    for k in _BOOLS:
        if not isinstance(ctx.get(k), bool):
            return k
    if not isinstance(ctx.get("acted"), list):
        return "acted"
    if not isinstance(ctx.get("name"), str) or not ctx["name"]:
        return "name"
    for k in ("skip_until", "tries_24h"):
        if not _nombre(ctx.get(k)):
            return k
    return None


def decide(item, ctx):
    """(verdict, raison) : "lancer", "attendre" ou "écarter". Pure : ne lit que ses deux arguments (ni état, ni fichier, ni horloge).
    Ne lève jamais et ne rend jamais "lancer" sur une entrée douteuse : contexte absent ou mal formé, machine inconnue, parité non
    lisible, entrée de `acted` illisible (comptée comme un redémarrage récent). Le mandat (§ 5.5, point 3) n'est pas un refus :
    `ctx["mode"]` le porte, la boucle en fait un dépôt, un préavis ou une ombre. Le premier refus qui échoue donne le verdict,
    dans l'ordre du § 5.5."""
    manque = _contexte_incomplet(ctx)
    if manque:
        return "écarter", f"contexte incomplet : {manque}"
    if not isinstance(item, dict) or item.get("host") not in CLASSES["redemarrage"]["hosts"]:
        return "écarter", "machine inconnue : hors de la classe d'action"
    now, host, name = ctx["now"], item["host"], ctx["name"]
    if ctx["stopped"]:
        return "écarter", "arrêt d'urgence actif"
    if ctx["tripped"]:
        return "écarter", "disjoncteur déclenché : le pilote est suspendu"
    if not item.get("auto"):
        return "écarter", "action non exécutable automatiquement"
    if ctx["retired"]:
        return "écarter", "conteneur déclaré retiré"
    if ctx["active_entry"]:
        return "écarter", "un créneau est déjà planifié ou en cours pour cet élément"
    if ctx["skip_until"] > now:
        return "attendre", "opposition ou report en cours : nouvel essai plus tard"
    if ctx["tries_24h"] >= MAX_TRIES:
        return "écarter", f"{MAX_TRIES} essais déjà faits en 24 h : à traiter à la main"
    if not ctx["host_fresh"]:
        return "attendre", "relevé de la machine trop ancien : état à confirmer"
    if ctx["mass"]:
        return "attendre", "panne de masse en cours : pas de redémarrage isolé"
    if ctx.get("job_now"):
        return "attendre", f"tâche planifiée en cours : {ctx['job_now']}"
    recents, deja = 0, False
    for a in ctx["acted"]:
        lisible = isinstance(a, dict) and _nombre(a.get("t")) and isinstance(a.get("host"), str) and isinstance(a.get("name"), str)
        if not lisible:   # entrée illisible : on suppose le pire (récente, sur cette machine, même conteneur)
            recents, deja = recents + 1, True
        elif a["host"] == host and now - a["t"] < DAY:
            recents += 1
            deja = deja or a["name"] == name
    if deja:
        return "écarter", "redémarré il y a moins de 24 h, de nouveau en panne"
    if recents >= BUDGET_24H:
        return "écarter", f"budget de {BUDGET_24H} redémarrages par 24 h atteint sur cette machine"
    if host == "nas":
        if ctx.get("parity") not in _PARITE_LIBRE:
            return "attendre", "parité du NAS en cours, en pause ou illisible"
        age = ctx.get("backup_age_h")
        if not _nombre(age) or age > BACKUP_MAX_H:
            return "attendre", "sauvegarde du NAS absente ou trop ancienne"
    return "lancer", "toutes les conditions sont réunies"
