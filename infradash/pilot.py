"""Pilote : actions autonomes sous mandat signé — état, mandats, conditions de signature, décision et boucle.

@author : Jeff Pomponne

Le pilote redémarre seul un conteneur « unhealthy » hors base de données, mais seulement dans le cadre d'un mandat que TU as signé.
Ce module porte le socle : l'état par classe d'action, les mandats scellés et les conditions pour en signer un.

Garde-fous :
1. Chaque classe d'action a un mode : `ombre` (le pilote décide sans rien faire), `préavis` (il annonce, tu peux t'opposer),
   `autonome`. Toute classe démarre en `ombre`. Un fichier absent, vide ou corrompu donne `ombre` partout, sans exception. Un fichier
   présent mais illisible n'est jamais réécrit (l'état vide en mémoire écraserait mandat et ancienneté de l'ombre) : copie
   pilot.json.bad gardée une fois, aucune signature ni retrait possible, nouvel essai de lecture à chaque passage de la boucle.
2. Un mandat est signé avec la phrase secrète de `remedy.py` (mêmes verrous), jamais par Telegram. Il est scellé (HMAC) avec une clé
   dérivée de la phrase secrète hachée, préfixe distinct de celui de l'agenda : changer la phrase secrète invalide tous les mandats.
   Il dure 90 jours, puis la classe retombe en `ombre`. Une instance de test (`INFRADASH_STAGING=1`) est toujours en `ombre`.
3. Conditions de signature (`can_sign`, fonction pure, vérifiées côté serveur) : jamais d'`ombre` à `autonome` directement ; 14 jours
   d'ombre et 2 réussites manuelles du même genre de commande avant le premier `préavis` ; 7 jours de `préavis` avant `autonome` ;
   renouvellement seulement sans disjonction depuis 30 jours ; réarmement après disjonction pas avant 24 h, et en `préavis`.
4. Le journal d'audit ne compte comme « réussite manuelle » que les exécutions réussies, sur 90 jours, dont toutes les étapes sont
   du genre de la classe et dont l'origine n'est pas le pilote. Une ligne illisible est ignorée.
5. Révoquer un mandat ne demande pas la phrase secrète : ça ne peut rien casser. L'arrêt d'urgence suspend le pilote : posé par stop()
   (en mémoire jusqu'au resume, même si le fichier n'a pas pu être écrit), ou fichier existant ou illisible.
6. Boucle (`run`, 60 s) : le pilote ne dépose un créneau que par `agenda.approve(via="pilote")`, qui revérifie le mandat ; jamais en
   ombre, en instance de test, sous arrêt d'urgence, classe disjonctée ou mandat invalide. En préavis, le dépôt attend 15 min après
   l'envoi réel de l'annonce, et un préavis repris plus de 45 min après son échéance est abandonné. Un créneau du pilote qui finit en
   échec ou « à confirmer » après lancement fait disjoncter la classe (ombre, mandat effacé). Chaque alerte est décidée une seule
   fois, y compris après un redémarrage du dashboard, et attend dans pilot.json que Telegram l'accepte ; un message Telegram ne
   contient ni adresse IP, ni commande, ni ligne de log. Le pilote ne décide « lancer » que si le relevé frais montre encore le
   conteneur en marche et « unhealthy ». Le journal dit des décisions ; ce qui a été lancé se lit dans l'agenda (public()["runs"]).
   Mises à jour d'images (`maj_images`, `_decisions_maj`) : décidées de 20 h à 23 h pour la nuit qui vient, un seul élément retenu par
   soirée (`nights`, écrit sur disque avant tout dépôt), dépôt à l'heure annoncée seulement (`proposed=True`), au moins 30 min avant ;
   préavis de 3 h envoyé dans la plage seulement, opposition de 7 jours. Reconstructions d'images maison (`maj_maison`, projet 3a) :
   même boucle, après maj_images dans un même passage ; les deux classes se partagent un seul dépôt par nuit (premier retenu, premier
   servi), et une classe en ombre tient son élément du soir à part (`ombres`), sans jamais prendre la nuit commune.
7. Enquête (`pilot_enquete.py`, § 5.6) : chaque nouvelle ligne de journal d'une classe connue reçoit un relevé du conteneur, ses lignes d'erreur
   Loki expurgées et le contexte de la décision ; chaque boucle de redémarrages du NAS reçoit une enquête seule (une par conteneur et par 6 h,
   30 gardées), sans décision ni dépôt. Lecture seule, aucune commande sur une machine, jamais dans un message Telegram.

Fichiers : data/pilot.json (état, droits 600, écriture atomique) et data/pilot.jsonl (journal des décisions, droits 600), jamais versionnés.
"""
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import threading
import time
import uuid

from . import pilot_enquete, remedy
from .config import DATA_DIR
from .state import STATE

MAJ_STEP_KINDS = ("cd", "pull", "up")   # seuls genres d'étapes admis dans une mise à jour d'images confiée au pilote (§ 5.2 point 5)
MAISON_STEP_KINDS = ("cd", "build", "up")   # seuls genres d'étapes admis dans une reconstruction d'image maison (projet 3a, § 5.2 point 5)
MAJ_CLASSES = ("maj_images", "maj_maison")   # classes de mise à jour nocturne, dans l'ordre où elles sont traitées
MAJ_MAX_CMDS = 5                         # commandes à lancer au plus pour un élément de la classe (limite des lots, § 5.2 point 9)
MAJ_FROM_H = 20                          # plage de décision de maj_images : de 20 h (compris) à 23 h (exclu), heure locale de maint (§ 5.3)
MAJ_TO_H = 23
MAJ_MORNING_H = 8                        # le créneau visé commence avant le lendemain 8 h
MAJ_HOLD_DAYS = 30                       # retenue d'une action après un échec de mise à jour (§ 5.7)
MAJ_MAX_NIGHTS = 3                       # nuits sans lancement pour un élément : abandon, à traiter à la main
MAJ_MIN_LEAD_S = 1800                    # un dépôt de maj_images se fait au moins 30 min avant le début du créneau, sinon abandon pour la nuit
MAJ_COOL_S = 1800                        # redemarrage attend 30 min après la fin d'un créneau maj_images sur les conteneurs concernés (§ 5.7)
MAISON_DOCKER_MIN = 10 * 2**30           # maj_maison : octets libres exigés sur le disque Docker du NAS (10 Gio pile passe, § 5.5 du projet 3a)
MAISON_DOCKER_AGE_S = 900                # maj_maison : âge maximal du relevé de cet espace (15 min pile passe)
MAISON_WORST_CMD_S = 3000                # maj_maison : durée au pire d'une étape build et de son up (40 min + 10 min accordées par l'agenda)
# preavis_s : délai entre l'envoi réel du préavis et le dépôt ; oppose_s : durée d'une opposition (§ 5.4)
# Classes de MAJ_CLASSES, réglages d'appartenance (class_of, item_key) : step_kinds (étapes admises), action_kind (genre de l'élément
# seul et de chaque action du plan), lot_what (lots `lot:<machine>:<lot_what>:N` de maint), key_prefix (préfixe de item_key),
# remote_ok (True : `remote_ok` strictement vrai exigé ; False : non exigé). Réglage de décision (decide) : reconstruction (True : espace
# Docker du NAS et durée au pire exigés en plus des règles de maj_images, clés `docker_free`, `docker_age_s` et `worst_end_ok`).
# Réglages des suites (_trip, _try_failed, _nuit_sans_lancement, _preavis_abandonne) : quoi (désignation fixe dans les alertes, au
# féminin), ancienne (ce que le retour arrière remet, au féminin), abandon_txt (préavis du soir parti puis abandonné), objet (nom
# commun au féminin, sans article : retenue de decide, dépôt abandonné, préavis trop tard, 3e nuit sans lancement). Phrases fixes :
# ni titre, ni image, ni version, ni commande, ni adresse.
MAJ_QUOI = "une mise à jour d'images du NAS"
MAISON_QUOI = "une reconstruction d'image maison"
MAJ_ABANDON_TXT = ("Pilote : la mise à jour annoncée ce soir n'aura pas lieu cette nuit (conditions plus réunies au moment de la "
                   "planifier). Rien n'a été planifié.")
MAISON_ABANDON_TXT = ("Pilote : la reconstruction annoncée ce soir n'aura pas lieu cette nuit (conditions plus réunies au moment de la "
                      "planifier). Rien n'a été planifié.")
CLASSES = {"redemarrage": {"label": "Redémarrage d'un conteneur unhealthy", "kinds": ("restart",), "hosts": ("nas", "homelab"),
                           "audit_kinds": ("restart",), "preavis_s": 900, "oppose_s": 86400},
           # Projet 2 : décidée le soir (20 h – 23 h) pour la nuit qui vient, un seul dépôt par nuit, à l'heure annoncée (_decisions_maj).
           "maj_images": {"label": "Mise à jour d'images hors base de données", "kinds": ("nas-compose", "lot"), "hosts": ("nas",),
                          "audit_kinds": MAJ_STEP_KINDS, "preavis_s": 10800, "oppose_s": 604800,
                          "step_kinds": MAJ_STEP_KINDS, "action_kind": "nas-compose", "lot_what": "app", "key_prefix": "maj:",
                          "remote_ok": True, "reconstruction": False,
                          "quoi": MAJ_QUOI, "ancienne": "ancienne version", "abandon_txt": MAJ_ABANDON_TXT, "objet": "mise à jour"},
           # Projet 3a : reconstruction pure d'images maison du NAS (build --pull puis up des mêmes services, projet sans base).
           # remote_ok non exigé : maint ne le rend vrai, pour une image maison, que si la priorité est haute (§ 5.2 point 3).
           "maj_maison": {"label": "Reconstruction d'images maison", "kinds": ("nas-custom", "lot"), "hosts": ("nas",),
                          "audit_kinds": MAISON_STEP_KINDS, "preavis_s": 10800, "oppose_s": 604800,
                          "step_kinds": MAISON_STEP_KINDS, "action_kind": "nas-custom", "lot_what": "build", "key_prefix": "maison:",
                          "remote_ok": False, "reconstruction": True,
                          "quoi": MAISON_QUOI, "ancienne": "ancienne image", "abandon_txt": MAISON_ABANDON_TXT,
                          "objet": "reconstruction"}}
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
MASS_COUNT = 5                # conteneurs touchés en un même épisode = panne de masse : le pilote attend (ce n'est pas une disjonction)
MASS_GAP_S = 300
MASS_LOOKBACK_S = 1800
FRESH_S = 90                  # un relevé plus vieux que ça ne prouve rien
HEALTH_FRESH_S = 150          # âge maximal de l'état de santé des conteneurs (relevé lent, ~60 s + jusqu'à 40 s de commande) :
                              # un cycle lent est toléré, un cycle manqué fait attendre
BACKUP_MAX_H = 26             # la sauvegarde de la nuit doit dater de moins de 26 h
ENQUETE_GAP_S = 21600         # enquête automatique : au plus une toutes les 6 h
ENQUETE_LINES = 8             # lignes de journal gardées par l'enquête
AUDIT_DAYS = 90               # fenêtre des réussites manuelles
DISAGREE_DAYS = 14            # un « pas d'accord » bloque la première signature pendant 14 jours
DAY = 86400

PREAVIS_LATE_S = 45 * 60      # préavis repris plus de 45 min après son échéance : abandonné (vigilance 3)
KEEP_SEEN_S = 35 * DAY        # créneaux déjà traités : gardés plus longtemps que l'historique de l'agenda (30 jours)
JOURNAL = os.path.join(DATA_DIR, "pilot.jsonl")
JOURNAL_MAX = 2_000_000       # rotation simple du journal des décisions
FINALS = ("fait", "échec", "à confirmer", "reporté", "périmé", "annulé", "simulé", "rappel envoyé")

_mx = threading.RLock()
# État de la boucle (tâche 4), gardé dans pilot.json pour qu'un redémarrage ne relance, ne réalerte ni n'oublie rien :
#   items    {item_id: {"tries": [t…], "skip_until": t}}    essais sans lancement sur 24 h, report ou opposition
#   acted    [{"t", "host", "name", "entry", "uncertain", "classe"}]   actions réellement lancées (budget, anti-acharnement), par classe ;
#            une entrée sans classe (pilot.json du projet 1) vaut « redemarrage », une classe illisible compte pour toutes (« ? »)
#   seen     {entry_id: t}                                  créneaux du pilote finis, déjà traités
#   notices  {item_id: {"tok", "created", "sent_t", "classe", "host", "name", "title"[, "slot"]}}   préavis en cours ; maj_images :
#            clé = item_key(item), `slot` = heure annoncée du créneau (obligatoire pour cette classe)
#   alerts   {clé: t}                                       alertes déjà envoyées (récidive, abandon, mandat invalide)
#   last     {item_id: [verdict, raison]}                   dernière décision journalisée par élément
#   enquetes [{"t", "host", "name", "state", "health", "restarts", "image", "since", "logs", "contexte"}]   enquêtes de boucle, 30 dernières
#   msgs     [{"id", "t", "text"}]                          alertes pour Telegram, retirées seulement une fois l'envoi accepté
#   holds    {action_id: {"t", "titre"}}                    actions retenues après un échec de mise à jour (projet 2, § 5.7), HOLDS_MAX au plus
#   nights   {"AAAA-MM-JJ": {"key", "actions", "slot", "deposited", "title", "classe"[, "names"]}}   nuit commune des classes de
#            MAJ_CLASSES : l'élément retenu pour la soirée de cette date locale (projet 2, § 5.3 ; projet 3a, § 5.4), écrit sur disque avant
#            tout dépôt, par une classe dont le mode effectif est préavis ou autonome seulement ; un seul par soirée, toutes classes
#            confondues. `classe` absente (pilot.json d'avant le projet 3a) : maj_images ; illisible : CLASSE_ILLISIBLE (prend la nuit).
#            Plus de 7 jours : purgé ; NIGHTS_MAX au plus ; `names` : conteneurs concernés relevés à la décision (cohabitation, § 5.7)
#   ombres   {"AAAA-MM-JJ": {classe: {même forme que nights, "deposited" toujours faux}}}   élément du soir d'une classe de MAJ_CLASSES
#            en ombre (projet 3a, § 5.4) : son journal « aurait lancé », un élément par soir et par classe, sans jamais prendre la nuit
#            commune ni bloquer l'autre classe ; absent d'un ancien pilot.json : vide ; purgé et borné comme nights
#   sans_lancement {item_key: {"n", "t"}}                   nuits de suite sans lancement d'un élément de maj_images (§ 5.7) : remis à
#            zéro par un « fait », oublié 30 jours après la dernière nuit comptée ; HOLDS_MAX au plus
#   items, last : pour maj_images, rattachés à item_key(item) (un lot renuméroté garde son identité)
# Hors boucle : classes {classe: {mode, shadow_since, mode_since, tripped_at, mandate}} et disagree {decision_id: {"t", "classe"}}
# (une valeur numérique, format du projet 1, vaut {"t": valeur, "classe": "redemarrage"}).
_LOOP = ("items", "acted", "seen", "notices", "alerts", "last", "enquetes", "msgs", "holds", "nights", "sans_lancement", "ombres")
_P = {"loaded": False, "classes": {}, "disagree": {}, **{k: ([] if k in ("acted", "enquetes", "msgs") else {}) for k in _LOOP}}
MSGS_MAX = 20                 # alertes en attente gardées au plus (bot absent ou Telegram muet) : les plus récentes
MSGS_KEEP_S = 7 * 86400       # une alerte jamais acceptée par Telegram est oubliée après 7 jours (l'événement de l'app reste)
_FLAGS = {"save_warned": False, "item_error": set(), "loki_muet": False,
          "lecture_echouee": False}   # pilot.json présent mais illisible : ombre partout, aucune écriture, relu à chaque passage
_fetch_logs = None            # remplaçable par les tests ; None : requête Loki fixe de pilot_enquete
ENQUETES_MAX = 30
HOLDS_MAX = 200               # retenues gardées au plus (les plus récentes) : un pilot.json abîmé ne fait pas grossir la mémoire
NIGHTS_MAX = 30               # choix de soirée gardés au plus
TITRE_MAX = 200
CLASSE_ILLISIBLE = "?"        # classe d'une entrée qu'on ne sait pas rattacher : comptée pour toutes les classes (le pire)


def _now():
    """Horloge de la boucle ; remplaçable par les tests."""
    return time.time()


def _agenda():
    from . import agenda   # import tardif : agenda importe pilot ; remplaçable par un témoin dans les tests
    return agenda


# ------------------------------------------------------------------------------------------------------- stockage
def _new(now=None):
    now = now or time.time()
    return {"mode": "ombre", "shadow_since": now, "mode_since": now, "tripped_at": None, "mandate": None}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _dict(v):
    return v if isinstance(v, dict) else {}


def _texte_ou_none(v):
    return v if v is None or isinstance(v, str) else False


def _enquete_lue(e):
    """Une enquête relue de pilot.json : forme stricte, sinon écartée (None). Les lignes de log restent des chaînes."""
    if not (isinstance(e, dict) and _num(e.get("t")) is not None and isinstance(e.get("host"), str) and isinstance(e.get("name"), str)
            and isinstance(e.get("state"), str) and isinstance(e.get("logs"), list) and isinstance(e.get("contexte"), list)
            and all(isinstance(x, str) for x in e["logs"] + e["contexte"])
            and all(_texte_ou_none(e.get(k)) is not False for k in ("health", "image"))
            and (e.get("restarts") is None or _num(e.get("restarts")) is not None)
            and (e.get("since") is None or isinstance(e.get("since"), str) or _num(e.get("since")) is not None)):
        return None
    return {k: e.get(k) for k in ("t", "host", "name", "state", "health", "restarts", "image", "since", "logs", "contexte")}


def _classe_lue(c):
    """Classe d'une entrée relue (acted, pas d'accord) : absente → « redemarrage » (format du projet 1) ; connue → elle-même ;
    toute autre valeur → CLASSE_ILLISIBLE, comptée pour toutes les classes."""
    if c is None:
        return "redemarrage"
    return c if isinstance(c, str) and c in CLASSES else CLASSE_ILLISIBLE


def _compte_pour(entree, classe):
    """Vrai si l'entrée (acted, pas d'accord) compte pour `classe` : la sienne, une classe absente (projet 1 : redemarrage) ou
    illisible (toutes). Ne lève jamais (classe non hachable comprise)."""
    c = entree.get("classe", "redemarrage") if isinstance(entree, dict) else None
    return not (isinstance(c, str) and c in CLASSES) or c == classe


def _load_holds(v):
    """Retenues relues : {action_id: {"t", "titre"}} de forme stricte, les HOLDS_MAX plus récentes ; tout le reste écarté."""
    out = {str(k)[:TITRE_MAX]: {"t": _num(h["t"]), "titre": h["titre"][:TITRE_MAX]} for k, h in _dict(v).items()
           if isinstance(h, dict) and _num(h.get("t")) is not None and isinstance(h.get("titre"), str)}
    return dict(sorted(out.items(), key=lambda kv: kv[1]["t"], reverse=True)[:HOLDS_MAX])


def _classe_nuit(n):
    """Classe d'une écriture d'intention de la soirée (nights) : absente (pilot.json d'avant le projet 3a, écrit par maj_images) →
    maj_images ; de MAJ_CLASSES → elle-même ; toute autre valeur → CLASSE_ILLISIBLE (elle prend la nuit : le doute). Ne lève jamais."""
    c = n.get("classe", "maj_images") if isinstance(n, dict) else None
    return c if isinstance(c, str) and c in MAJ_CLASSES else CLASSE_ILLISIBLE


def _load_nights(v):
    """Choix de soirée relus (forme définie par la tâche 5) : valeurs dictionnaires seulement, les NIGHTS_MAX dernières clés ; chacune
    reçoit sa classe (`_classe_nuit` : absente → maj_images), rien d'autre n'est changé. Relire puis réécrire donne le même état."""
    out = {str(k): dict(n, classe=_classe_nuit(n)) for k, n in _dict(v).items() if isinstance(n, dict)}
    return {k: out[k] for k in sorted(out)[-NIGHTS_MAX:]}


def _load_ombres(v):
    """Éléments du soir des classes en ombre relus : {soirée: {classe de MAJ_CLASSES: dictionnaire}}, classe et « jamais déposé »
    reposés ; tout le reste écarté ; les NIGHTS_MAX dernières soirées. Absent (ancien pilot.json) : vide."""
    out = {}
    for d, par in _dict(v).items():
        lus = {c: dict(n, classe=c, deposited=False) for c, n in _dict(par).items() if c in MAJ_CLASSES and isinstance(n, dict)}
        if lus:
            out[str(d)] = lus
    return {k: out[k] for k in sorted(out)[-NIGHTS_MAX:]}


def _load_sans_lancement(v):
    """Nuits sans lancement relues : {clé: {"n" entier ≥ 0, "t"}} de forme stricte, les HOLDS_MAX plus récentes ; le reste écarté."""
    out = {str(k)[:40]: {"n": x["n"], "t": _num(x["t"])} for k, x in _dict(v).items()
           if isinstance(x, dict) and _entier(x.get("n")) and x["n"] >= 0 and _num(x.get("t")) is not None}
    return dict(sorted(out.items(), key=lambda kv: kv[1]["t"], reverse=True)[:HOLDS_MAX])


def _load_disagree(v):
    """« Pas d'accord » relus : {decision_id: {"t", "classe"}} ; nombre seul (projet 1) → classe redemarrage ; classe absente ou
    illisible dans la forme nouvelle → CLASSE_ILLISIBLE (comptée partout) ; t illisible → écarté."""
    out = {}
    for k, x in _dict(v).items():
        if isinstance(x, dict):
            t, c = _num(x.get("t")), _classe_lue(x.get("classe") or ())   # forme nouvelle sans classe : écrite à la main, comptée partout
        else:
            t, c = _num(x), "redemarrage"
        if t is not None:
            out[str(k)[:40]] = {"t": t, "classe": c}
    return out


def _load_loop(d):
    """État de la boucle relu de pilot.json : tout ce qui est mal formé est écarté, jamais cru."""
    items = {}
    for k, v in _dict(d.get("items")).items():
        if isinstance(v, dict) and _num(v.get("skip_until")) is not None and isinstance(v.get("tries"), list):
            tries = [_num(t) for t in v["tries"] if _num(t) is not None]
            items[str(k)] = {"tries": tries, "skip_until": _num(v["skip_until"])}
    acted = [{"t": _num(a["t"]), "host": a["host"], "name": a["name"], "entry": str(a.get("entry") or ""), "uncertain": a.get("uncertain") is True,
              "classe": _classe_lue(a.get("classe"))}
             for a in (d.get("acted") if isinstance(d.get("acted"), list) else [])
             if isinstance(a, dict) and _num(a.get("t")) is not None and isinstance(a.get("host"), str) and isinstance(a.get("name"), str)]
    notices = {}
    for k, n in _dict(d.get("notices")).items():
        if (isinstance(n, dict) and isinstance(n.get("tok"), str) and re.fullmatch(r"[0-9a-f]{8}", n["tok"]) and _num(n.get("created")) is not None
                and (n.get("sent_t") is None or _num(n.get("sent_t")) is not None) and n.get("classe") in CLASSES
                and all(isinstance(n.get(x), str) for x in ("host", "name", "title"))):
            if n["classe"] in MAJ_CLASSES and _num(n.get("slot")) is None:   # heure annoncée illisible : préavis écarté, jamais déposé
                continue
            notices[str(k)] = {x: n[x] for x in ("tok", "created", "sent_t", "classe", "host", "name", "title")}
            if n["classe"] in MAJ_CLASSES:
                notices[str(k)]["slot"] = _num(n["slot"])
    last = {str(k): [v[0], v[1]] for k, v in _dict(d.get("last")).items()
            if isinstance(v, list) and len(v) == 2 and all(isinstance(x, str) for x in v)}
    enquetes = [e for e in (_enquete_lue(x) for x in (d.get("enquetes") if isinstance(d.get("enquetes"), list) else [])) if e][-ENQUETES_MAX:]
    msgs = [{"id": m["id"], "t": _num(m["t"]), "text": m["text"][:400]} for m in (d.get("msgs") if isinstance(d.get("msgs"), list) else [])
            if isinstance(m, dict) and isinstance(m.get("id"), str) and re.fullmatch(r"[0-9a-f]{12}", m["id"]) and isinstance(m.get("text"), str)
            and _num(m.get("t")) is not None][-MSGS_MAX:]
    return {"items": items, "acted": acted, "notices": notices, "last": last, "enquetes": enquetes, "msgs": msgs,
            "seen": {str(k): _num(v) for k, v in _dict(d.get("seen")).items() if _num(v) is not None},
            "alerts": {str(k): _num(v) for k, v in _dict(d.get("alerts")).items() if _num(v) is not None},
            "holds": _load_holds(d.get("holds")), "nights": _load_nights(d.get("nights")),
            "sans_lancement": _load_sans_lancement(d.get("sans_lancement")), "ombres": _load_ombres(d.get("ombres"))}


LECTURE_KO = ("pilot.json n'a pas pu être relu : rien ne peut être enregistré tant qu'il n'est pas lisible (le pilote reste en ombre). "
              "Vérifie le fichier ; il est relu à chaque passage du pilote.")


def _copie_bad():
    """Copie de pilot.json illisible à côté (pilot.json.bad, mêmes droits), une seule fois : une copie existante n'est jamais écrasée.
    Vrai si la copie a été écrite à l'instant."""
    bad = FILE + ".bad"
    try:
        mode = os.stat(FILE).st_mode & 0o777
        with open(FILE, "rb") as f:
            brut = f.read()
        fd = os.open(bad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except (OSError, ValueError):   # copie déjà là (FileExistsError), fichier disparu, dossier en lecture seule
        return False
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(brut)
        return True
    except OSError:
        try:
            os.remove(bad)   # copie partielle : retirée, pour qu'une prochaine panne puisse en écrire une complète
        except OSError:
            pass
        return False


def _load():
    """Relit pilot.json. Absent : état neuf, écrivable. Présent mais illisible (droits, erreur d'entrée-sortie, décodage, JSON invalide,
    forme inattendue) : état neuf EN MÉMOIRE seulement (ombre partout), drapeau « lecture échouée » posé, aucune écriture du fichier
    tant qu'il dure (_save refuse), copie pilot.json.bad gardée si le fichier existe mais ne s'analyse pas, un événement ; `run` relit
    à chaque passage, et une lecture réussie lève le drapeau."""
    alerte = None
    with _mx:
        if _P["loaded"]:
            return
        _P["loaded"] = True
        _P["classes"], _P["disagree"] = {}, {}
        _P.update(_load_loop({}))
        avant = _FLAGS["lecture_echouee"]
        try:
            with open(FILE) as f:
                texte = f.read()
        except FileNotFoundError:   # absent : comportement d'origine, état neuf et écrivable
            _FLAGS["lecture_echouee"] = False
            texte = None
        except (OSError, ValueError, UnicodeError) as ex:   # UnicodeDecodeError est un ValueError : lu mais pas décodable
            texte, alerte = None, (type(ex).__name__, isinstance(ex, ValueError) and _copie_bad())
            _FLAGS["lecture_echouee"] = True
        if texte is not None:
            try:
                d = json.loads(texte)
                if not isinstance(d, dict):
                    raise ValueError("forme inattendue")
                for c, s in _dict(d.get("classes")).items():
                    if c in CLASSES and isinstance(s, dict):
                        base = _new()
                        for k in ("shadow_since", "mode_since"):
                            if _num(s.get(k)) is not None:
                                base[k] = _num(s[k])
                        base["tripped_at"] = _num(s.get("tripped_at"))
                        base["mode"] = s["mode"] if s.get("mode") in MODES else "ombre"
                        base["mandate"] = s["mandate"] if isinstance(s.get("mandate"), dict) else None
                        _P["classes"][c] = base
                _P["disagree"] = _load_disagree(d.get("disagree"))
                _P.update(_load_loop(d))
                _FLAGS["lecture_echouee"] = False
            except (ValueError, AttributeError, TypeError, RecursionError) as ex:
                _P["classes"], _P["disagree"] = {}, {}   # rien n'est cru : tout en ombre, en mémoire seulement
                _P.update(_load_loop({}))
                _FLAGS["lecture_echouee"] = True
                alerte = (type(ex).__name__, _copie_bad())
        apres = _FLAGS["lecture_echouee"]
    nom = os.path.basename(FILE)
    if apres and not avant and alerte:   # un événement par épisode, pas un par passage
        copie = f" Copie gardée dans {nom}.bad." if alerte[1] else ""
        STATE.event("warn", "dashboard", f"Pilote : {nom} illisible",
                    f"{nom} n'a pas pu être relu ({alerte[0]}) : toutes les classes restent en ombre et le fichier n'est plus réécrit "
                    f"tant qu'il n'est pas relu correctement.{copie} Nouvel essai à chaque passage du pilote.", "maint")
    elif avant and not apres:
        STATE.event("info", "dashboard", f"Pilote : {nom} relu", "Lecture rétablie (ou fichier absent : état neuf) : le pilote reprend normalement.", "maint")


def _save():
    """Écrit l'état ; renvoie False si l'écriture a échoué (disque plein ou en lecture seule), .tmp nettoyé. Refusée tant que la dernière
    lecture de pilot.json a échoué : l'état en mémoire est alors un état vide, qui écraserait le mandat et l'ancienneté de l'ombre."""
    if _FLAGS["lecture_echouee"]:
        return False
    tmp = FILE + ".tmp"
    try:
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        with open(tmp, "w") as f:
            json.dump({"classes": _P["classes"], "disagree": _P["disagree"], **{k: _P[k] for k in _LOOP}}, f, ensure_ascii=False)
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
        if not math.isfinite(expires):
            raise ValueError("échéance non finie")
    except (KeyError, TypeError, ValueError, ArithmeticError):   # Infinity écrit à la main : round() lève OverflowError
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
    """Exécutions manuelles réussies de cette classe sur 90 jours, d'après le journal d'audit. Absent ou ligne illisible : ce qui se lit.
    « Manuelle » = décidée par un humain : un créneau validé dans l'app ou par Telegram compte aussi (origine autre que le pilote).
    Classe dont les genres comptent `build` (maj_maison, § 5.8 du projet 3a) : seule une exécution qui contient une étape `build` compte
    (un `cd` + `up` seul n'est pas une reconstruction)."""
    kinds = CLASSES.get(classe, {}).get("audit_kinds", ())
    reconstruit = "build" in kinds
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
                    or str(r.get("origin") or "").startswith("pilote") or any(not isinstance(s, dict) or s.get("kind") not in kinds for s in steps)
                    or (reconstruit and not any(s.get("kind") == "build" for s in steps))):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        n += 1
    return n


def _disagreements(now, classe):
    """« Pas d'accord » de moins de DISAGREE_DAYS jours qui comptent pour cette classe (la sienne, ou une classe illisible)."""
    return sum(1 for d in _P["disagree"].values() if _compte_pour(d, classe) and now - d["t"] < DISAGREE_DAYS * DAY)


# ------------------------------------------------------------------------------------------------------- signature
def sign(classe, mode, pin, ip=""):
    """Signe un mandat : phrase secrète d'abord (mêmes verrous que remedy), puis conditions du tableau. Le navigateur n'envoie que
    la classe, le mode et la phrase."""
    if classe not in CLASSES or mode not in MODES:
        return {"ok": False, "error": "Classe ou mode inconnu.", "reasons": [], "pin": False}
    _load()
    if _FLAGS["lecture_echouee"]:   # rien ne peut être écrit : aucune promesse, et la phrase secrète n'est pas consommée
        return {"ok": False, "error": LECTURE_KO, "reasons": [], "pin": False}
    ok, msg = remedy.verify_pin(pin, ip)
    if not ok:
        return {"ok": False, "error": msg, "reasons": [], "pin": True}
    key = mandate_key()
    if not key:
        return {"ok": False, "error": "Exécution non configurée : pas de phrase secrète.", "reasons": [], "pin": False}
    _load()
    now = time.time()
    class_state(classe)
    mok = manual_ok_count(classe, now)   # lecture du journal d'audit, hors verrou
    m = {"id": uuid.uuid4().hex[:12], "classe": classe, "mode": mode, "signed": now, "expires": now + MANDATE_DAYS * DAY}
    m["mac"] = mandate_seal(m, key)
    with _mx:   # conditions relues sous le verrou : une disjonction tombée entre-temps n'est jamais écrasée par le nouveau mandat
        permis, why = can_sign(json.loads(json.dumps(_P["classes"][classe])), mode, now, mok, _disagreements(now, classe))
        if not permis:
            return {"ok": False, "error": "Conditions de signature non remplies.", "reasons": why, "pin": False}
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
    if _FLAGS["lecture_echouee"]:   # la classe est déjà en ombre en mémoire ; l'ancien mandat, sur disque, ne peut pas être retiré
        return {"ok": False, "error": LECTURE_KO}
    with _mx:
        cur = _P["classes"][classe]
        if cur["mode"] != "ombre":
            cur["mode_since"] = time.time()
        cur["mode"], cur["mandate"] = "ombre", None
        if not _save():   # on garde l'ombre en mémoire (le plus prudent), mais l'ancien mandat reviendrait au redémarrage : on le dit
            return {"ok": False, "error": "Écriture de pilot.json impossible : révoqué en mémoire seulement, l'ancien mandat reviendrait "
                                          "au redémarrage. Libère de la place ou crée le fichier d'arrêt d'urgence."}
    return {"ok": True}


_STOP = {"mem": False}        # arrêt d'urgence tenu en mémoire : posé par stop() à chaque appel, levé seulement par un resume() réussi


def stopped():
    """Arrêt d'urgence : vrai si stop() a été appelé depuis le démarrage sans resume() réussi (même si le fichier n'a pas pu être
    écrit, ou a été supprimé à la main), si le fichier existe, ou s'il ne peut pas être lu (dans le doute, arrêté). Le fichier est
    la partie qui survit à un redémarrage du serveur."""
    if _STOP["mem"]:
        return True
    try:
        os.stat(STOP_FILE)
        return True
    except FileNotFoundError:
        return False
    except (OSError, ValueError):   # dossier illisible, composant qui n'est pas un dossier, chemin invalide : arrêté
        return True


# ------------------------------------------------------------------------------------------------------- décision (§ 5.2, § 5.5)
def class_of(item, actions=None):
    """Classe d'action d'un élément de maintenance (`"redemarrage"`, `"maj_images"`), ou None s'il n'est pas du ressort du pilote.
    Seule porte, utilisée par le pilote et par `agenda.approve`. Ne lève jamais : un doute donne None.

    Redémarrage (pure, `actions` non lu) : kind `restart`, machine de la classe, `auto`, une seule action, `remote_ok` strictement
    vrai, et aucune base de données dans le titre. L'élément publié par maint.build_items ne porte PAS l'image : la base de données
    reconnue à son image n'est visible qu'à travers `remote_ok`, que maint calcule avec le titre, l'image et les commandes.
    `remote_ok` absent ou autre que True : hors de la classe.

    Mise à jour d'images (`maj_images`) et reconstruction d'images maison (`maj_maison`) : la classe visée se lit au genre de
    l'élément (`_classe_visee`), puis ses conditions du § 5.2 (`_maj_images`, réglages lus dans CLASSES[classe]). `actions` : plan de
    correction où relire les commandes de l'élément ; None → `remedy.all_actions()` (lecture de l'état, aucune machine contactée)."""
    try:
        if not isinstance(item, dict):
            return None
        if item.get("kind") in CLASSES["redemarrage"]["kinds"]:
            return _redemarrage(item)
        classe = _classe_visee(item)
        if classe is not None:
            return classe if _maj_images(item, actions, classe) else None
    except Exception:  # noqa — dans le doute, hors de toute classe
        return None
    return None


def _redemarrage(item):
    from . import maint   # import tardif, comme le reste du code
    spec = CLASSES["redemarrage"]
    if (item.get("host") not in spec["hosts"] or not item.get("auto") or item.get("remote_ok") is not True
            or len(item.get("actions") or []) != 1):
        return None
    if maint._DB_RX.search(f"{item.get('title') or ''} {item.get('image') or ''}"):
        return None
    return "redemarrage"


_LOT_RX = re.compile(r"lot:([^:]+):([a-z]+):[1-9][0-9]{0,3}")   # lot de maint : machine, genre (db, build, app), numéro


def _classe_visee(item):
    """Classe de mise à jour visée par le genre de l'élément (rien n'est dit de l'appartenance) : l'`action_kind` d'une classe de
    MAJ_CLASSES, ou un lot dont le genre est son `lot_what`. Tout autre lot (`db`, identifiant illisible ou absent) : `maj_images`,
    comme avant le projet 3a (sa clé reste `maj:` ; class_of le refuse ensuite). Autre genre : None."""
    kind = item.get("kind")
    m = _LOT_RX.fullmatch(item["id"]) if kind == "lot" and isinstance(item.get("id"), str) else None
    for classe in MAJ_CLASSES:
        spec = CLASSES[classe]
        if kind == spec["action_kind"] or (m is not None and m.group(2) == spec["lot_what"]):
            return classe
    return "maj_images" if kind == "lot" else None


def _ids_actions(item):
    """Identifiants d'actions de l'élément : liste non vide de chaînes non vides, sans doublon ; None sinon."""
    ids = item.get("actions") if isinstance(item, dict) else None
    if not isinstance(ids, list) or not ids or not all(isinstance(x, str) and x for x in ids) or len(set(ids)) != len(ids):
        return None
    return ids


def _actions_de(item, actions):
    """Actions du plan pour cet élément, dans son ordre ; None si une manque, est en double dans le plan, mal formée ou sur une autre
    machine que l'élément."""
    ids = _ids_actions(item)
    if ids is None:
        return None
    if actions is None:
        actions = remedy.all_actions()
    if not isinstance(actions, (list, tuple)):
        return None
    out = []
    for aid in ids:
        trouvees = [a for a in actions if isinstance(a, dict) and a.get("id") == aid]
        if len(trouvees) != 1:   # absente, ou deux actions de même identifiant : laquelle lancerait l'agenda ? doute
            return None
        a = trouvees[0]
        if a.get("host") != item.get("host") or not isinstance(a.get("commands"), list):
            return None
        out.append(a)
    return out


def item_steps(item, actions=None):
    """Toutes les étapes de toutes les commandes de toutes les actions de l'élément, lues comme `agenda.units_for` (commandes de
    `remedy._commands`, analysées par `remedy.parse`, en lecture seule) : [{"aid", "idx", "kind", "cwd", "services"}], `services`
    toujours une liste (vide pour `cd`). None si une action manque, si une action n'a aucune commande, si `parse` refuse ou lève.
    Les commandes d'un projet retiré ne sont PAS sautées ici (l'agenda les saute) : la classe les refuse à part. Ne lève jamais."""
    try:
        acts = _actions_de(item, actions)
        if acts is None:
            return None
        steps = []
        for a in acts:
            cmds = remedy._commands(a)
            if not cmds:
                return None
            for i, c in cmds:
                if not isinstance(c, str):
                    return None
                for s in remedy.parse(a["host"], c):   # Refused ou autre exception : None ci-dessous
                    sv = s.get("services", [])   # absent (cd, sed, tar…) : liste vide ; présent mais mal formé : doute
                    if not isinstance(sv, list) or not all(isinstance(x, str) for x in sv):
                        return None
                    steps.append({"aid": a["id"], "idx": i, "kind": s.get("kind"), "cwd": s.get("cwd"), "services": list(sv)})
        return steps
    except Exception:  # noqa — remedy.Refused compris : commande non exécutable, hors classe
        return None


def _textes(v):
    """Chaînes contenues dans `v` (chaîne, ou liste de chaînes) ; toute autre forme est rendue telle quelle en texte (jamais ignorée)."""
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str) for x in v]
    return [json.dumps(v, ensure_ascii=False, default=str)]


def _forme_maj(item, classe="maj_images"):
    """Conditions du § 5.2 qui se lisent sur l'élément seul, sans le plan de correction, pour une classe de MAJ_CLASSES : machine,
    genre et identifiant, `auto` strictement vrai (et `remote_ok` strictement vrai si la classe l'exige), titres présents, aucune base
    de données dans l'identifiant, le titre, les titres des membres ni l'image, aucune trace de projet retiré. Pure ; toute condition
    illisible → False."""
    from . import maint
    spec = CLASSES[classe]
    if not isinstance(item, dict):
        return False
    # 1. machine ; 2. genre et identifiant : une action seule sous son propre identifiant, ou un lot `lot:<machine>:<lot_what>:N`
    if item.get("host") not in spec["hosts"] or not isinstance(item.get("id"), str):
        return False
    ids = _ids_actions(item)
    if ids is None:
        return False
    if item.get("kind") == spec["action_kind"]:
        if len(ids) != 1 or item["id"] != ids[0] or item["id"].startswith("lot:"):
            return False
    elif item.get("kind") == "lot":
        m = _LOT_RX.fullmatch(item["id"])
        if m is None or m.group(1) != item["host"] or m.group(2) != spec["lot_what"]:
            return False
    else:
        return False
    # 3. exécutable (strictement True) ; validable à distance (strictement True) si la classe l'exige
    if item.get("auto") is not True or (spec["remote_ok"] and item.get("remote_ok") is not True):
        return False
    # 4. (partie élément) aucune trace de base de données : identifiant, titre, titres des membres, image
    titles = item.get("titles")
    if not isinstance(titles, list) or not titles:
        return False
    textes = [item["id"]] + _textes(item.get("title")) + _textes(titles) + _textes(item.get("image"))
    if any(maint._DB_RX.search(t) for t in textes):
        return False
    # 8. (partie élément) pas de projet retiré : note de maint, motif des chemins
    notes = item.get("notes")
    if notes is not None and not isinstance(notes, list):
        return False
    if any("retiré" in str(n) for n in notes or []) or any(maint._RETIRED_RX.search(t) for t in textes):
        return False
    return True


def _maj_images(item, actions, classe="maj_images"):
    """Appartenance à une classe de MAJ_CLASSES, réglages lus dans CLASSES[classe]. `maj_images` : conditions 1 à 6, 8 et 9 du § 5.2
    de son design ; la condition 7 (projet sans base, d'après le relevé) se contrôle à la décision (`db_project`) et à l'exécution
    (pas de lancement sans retour arrière automatique, que remedy refuse à un téléchargement dans un projet avec base).
    `maj_maison` : conditions 1 à 8 du § 5.2 du projet 3a (la 9, projet sans base, se contrôle à la décision par `db_project`, et
    au lancement par l'agenda sur le champ `projet_base` de la préparation de remedy) ; une classe dont les étapes admises comptent
    `build` exige en plus la reconstruction pure (`maison_images`) et jamais deux fois la même image dans l'élément. Toute condition
    illisible → False."""
    from . import maint
    from .config import is_retired
    spec = CLASSES[classe]
    if not _forme_maj(item, classe):   # 1, 2, 3, et 4 et 8 pour ce qui se lit sur l'élément
        return False
    # 4. aucune trace de base de données dans chaque action du plan (titre, image, conteneurs, composant, toutes ses commandes) ;
    #    remote_ok ne suffit pas (une priorité haute est remote_ok même pour une base)
    acts = _actions_de(item, actions)
    if acts is None:
        return False
    if any(a.get("kind") != spec["action_kind"] for a in acts):   # genre de chaque action du plan : autre genre ou absent → hors classe
        return False
    textes = []
    for a in acts:
        textes += [a["id"]] + _textes(a.get("commands"))
        for k in ("title", "image", "container", "containers", "component"):
            textes += _textes(a.get(k))
    if any(maint._DB_RX.search(t) for t in textes):
        return False
    # 8. pas de projet retiré : motif des chemins dans les actions, nom de conteneur retiré (service ou dossier du projet)
    if any(maint._RETIRED_RX.search(t) for t in textes):
        return False
    # 5. étapes admises par la classe seulement (cd, pull, up ; ou cd, build, up) ; 6. services nommés pour pull, build et up
    steps = item_steps(item, acts)
    if not steps:
        return False
    for s in steps:
        if s["kind"] not in spec["step_kinds"]:
            return False
        if s["kind"] != "cd" and not s["services"]:
            return False
        if not isinstance(s["cwd"], str) or not s["cwd"]:
            return False
        if any(is_retired(n) for n in s["services"] + [os.path.basename(s["cwd"].rstrip("/"))]):
            return False
    # 9. au plus MAJ_MAX_CMDS commandes à lancer
    if len({(s["aid"], s["idx"]) for s in steps}) > MAJ_MAX_CMDS:
        return False
    # reconstruction : chaque commande reconstruit puis relance exactement les mêmes services d'un même dossier, et deux commandes
    # de l'élément ne reconstruisent pas la même image (le retour arrière de la seconde relèverait une image déjà changée)
    if "build" in spec["step_kinds"]:
        images = maison_images(steps)
        if images is None:
            return False
        tout = [c for cmd in images for c in cmd]
        if len(set(tout)) != len(tout):
            return False
    return True


def maison_images(steps):
    """Couples (dossier, service) reconstruits par chaque commande des étapes `steps` (forme de `item_steps`), dans l'ordre des
    commandes : [[(dossier, service), …], …]. Une commande ne se lit que comme une suite de paires `build --pull S` puis `up -d S`
    dans le même dossier, avec le même ensemble S de services nommés (ordre indifférent, sans doublon), `cd` admis entre elles ; aucun
    autre genre d'étape. None si une commande ne se lit pas ainsi (aucun `build`, `build` sans `up`, `up` sans `build` qui le
    précède, services différents, dossiers différents), ou si `steps` est illisible. Dossier rendu comparable par `_dossier` (normalisé ;
    /mnt/cache/appdata lu comme /mnt/user/appdata, même dossier sur le NAS) ; chemin non absolu → None.
    Pure ; ne lève jamais."""
    try:
        if not isinstance(steps, list) or not steps:
            return None
        cmds = {}
        for s in steps:
            cmds.setdefault((s["aid"], s["idx"]), []).append(s)   # dict : ordre d'apparition des commandes conservé
        out = []
        for etapes in cmds.values():
            attente, couples = None, []   # attente : (dossier, services) du `build` pas encore relancé
            for s in etapes:
                if s["kind"] == "cd":
                    continue
                sv, cwd = s["services"], s["cwd"]
                if (s["kind"] not in ("build", "up") or not isinstance(cwd, str) or not cwd or not isinstance(sv, list) or not sv
                        or not all(isinstance(x, str) and x for x in sv) or len(set(sv)) != len(sv)):
                    return None
                cle = (_dossier(cwd), frozenset(sv))
                if cle[0] is None:
                    return None
                if s["kind"] == "build":
                    if attente is not None:   # deux `build` de suite : le premier n'est pas relancé tout de suite
                        return None
                    attente = cle
                    couples += [(cle[0], x) for x in sv]
                elif attente != cle:   # `up` sans `build` qui le précède, autre dossier ou autres services
                    return None
                else:
                    attente = None
            if attente is not None or not couples:
                return None
            out.append(couples)
        return out
    except Exception:  # noqa — étapes mal formées : illisible
        return None


def item_key(item):
    """Identité de l'élément pour tout ce que le pilote mémorise. Classes de MAJ_CLASSES : `key_prefix` de la classe visée par le
    genre de l'élément (`_classe_visee` : `nas-compose` et lot `app` → "maj:", `nas-custom` et lot `build` → "maison:", tout autre lot
    → "maj:") + 16 hexadécimaux du sha256 de la liste triée des identifiants d'actions (un lot renuméroté garde sa clé) ;
    `redemarrage` : l'identifiant de l'élément. "" si illisible ou d'un autre genre. Ne lève jamais ; ne dit rien de l'appartenance à
    la classe (voir class_of)."""
    try:
        if not isinstance(item, dict):
            return ""
        if item.get("kind") in CLASSES["redemarrage"]["kinds"]:
            return item["id"] if isinstance(item.get("id"), str) and item["id"] else ""
        classe = _classe_visee(item)
        if classe is not None:
            ids = _ids_actions(item)
            if ids is None:
                return ""
            return CLASSES[classe]["key_prefix"] + hashlib.sha256(json.dumps(sorted(ids), ensure_ascii=False).encode()).hexdigest()[:16]
    except Exception:  # noqa
        return ""
    return ""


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


_BOOLS = ("stopped", "tripped", "retired", "active_entry", "host_fresh", "mass", "unhealthy_now")
_PARITE_LIBRE = ("aucun",)   # seul état de `actions._parity_state` qui laisse passer : ni contrôle en cours, ni en pause


_BOOLS_MAJ = ("stopped", "tripped", "retired", "active_entry", "host_fresh", "mass", "held", "night_taken", "host_busy_night", "targets_ok")


def _entier(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _contexte_maj(ctx):
    """Clés d'une classe de MAJ_CLASSES (toutes obligatoires ; `slot`, `backup_age_h` et `db_project` peuvent valoir None) : nom de la
    première absente ou mal formée, ou None. Classe de `reconstruction` (maj_maison) : en plus `docker_free` et `docker_age_s`
    (présence seule ici : leur valeur est jugée par _decide_maj, toute valeur douteuse donne « attendre ») et `worst_end_ok`
    (booléen strict)."""
    for k in _BOOLS_MAJ:
        if not isinstance(ctx.get(k), bool):
            return k
    if not _nombre(ctx.get("skip_until")):
        return "skip_until"
    if not (_entier(ctx.get("hour")) and 0 <= ctx["hour"] <= 23):
        return "hour"
    if "slot" not in ctx or not (ctx["slot"] is None or _nombre(ctx["slot"])):
        return "slot"
    if "db_project" not in ctx or not (ctx["db_project"] is None or isinstance(ctx["db_project"], bool)):
        return "db_project"
    if not (_entier(ctx.get("nights_failed")) and ctx["nights_failed"] >= 0):
        return "nights_failed"
    if not isinstance(ctx.get("parity"), str):
        return "parity"
    if "backup_age_h" not in ctx or not (ctx["backup_age_h"] is None or (_nombre(ctx["backup_age_h"]) and ctx["backup_age_h"] >= 0)):
        return "backup_age_h"   # âge négatif : sauvegarde datée dans le futur (horloge du NAS fausse) → rien n'est cru
    if CLASSES[ctx["classe"]]["reconstruction"]:
        # présence seulement pour l'espace Docker : None ou une valeur douteuse est un fait (« non relevé »), jugé par _decide_maj
        for k in ("docker_free", "docker_age_s"):
            if k not in ctx:
                return k
        if not isinstance(ctx.get("worst_end_ok"), bool):
            return "worst_end_ok"
    return None


def _contexte_incomplet(ctx):
    """Nom de la première clé absente ou mal formée de `ctx`, ou None. `classe` choisit les clés exigées ensuite ; pour
    `redemarrage`, les contrôles d'avant la classe maj_images, dans le même ordre."""
    if not isinstance(ctx, dict):
        return "ctx"
    if not _nombre(ctx.get("now")):
        return "now"
    if not isinstance(ctx.get("classe"), str) or not ctx["classe"]:
        return "classe"
    if ctx["classe"] in MAJ_CLASSES:
        return _contexte_maj(ctx)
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
    if not isinstance(ctx.get("maj_recent"), bool):   # projet 2 : cohabitation avec maj_images (§ 5.7)
        return "maj_recent"
    return None


def decide(item, ctx):
    """(verdict, raison) : "lancer", "attendre" ou "écarter". Pure : ne lit que ses deux arguments (ni état, ni fichier, ni horloge).
    Ne lève jamais et ne rend jamais "lancer" sur une entrée douteuse : contexte absent ou mal formé, machine inconnue, parité non
    lisible, entrée de `acted` illisible (comptée comme un redémarrage récent). Le mandat (§ 5.5, point 3) n'est pas un refus :
    `ctx["mode"]` le porte, la boucle en fait un dépôt, un préavis ou une ombre. Le premier refus qui échoue donne le verdict,
    dans l'ordre du § 5.5. Budget et anti-acharnement : seules comptent les entrées de `acted` de la classe `redemarrage`, sans
    classe (projet 1) ou de classe illisible (le pire).

    `ctx["classe"]` (obligatoire) choisit les règles : `redemarrage` (ci-dessous, inchangées), `maj_images` ou `maj_maison`
    (`_decide_maj`) ; toute autre classe est écartée, et un élément dont la forme contredit la classe annoncée aussi."""
    manque = _contexte_incomplet(ctx)
    if manque:
        return "écarter", f"contexte incomplet : {manque}"
    if ctx["classe"] in MAJ_CLASSES:
        try:
            return _decide_maj(item, ctx)
        except Exception:  # noqa — jamais lever, jamais « lancer » dans le doute
            return "écarter", "décision impossible : élément ou contexte illisible"
    if ctx["classe"] != "redemarrage":
        return "écarter", "classe d'action inconnue : hors du pilote"
    if not isinstance(item, dict) or item.get("host") not in CLASSES["redemarrage"]["hosts"]:
        return "écarter", "machine inconnue : hors de la classe d'action"
    now, host, name = ctx["now"], item["host"], ctx["name"]
    if ctx["stopped"]:
        return "écarter", "arrêt d'urgence actif"
    if ctx["tripped"]:
        return "écarter", "disjoncteur déclenché : le pilote est suspendu"
    if not item.get("auto"):
        return "écarter", "action non exécutable automatiquement"
    # Même porte que l'agenda : base de données (titre ou image, via remote_ok), lot, autre genre. Classe annoncée
    # `redemarrage` : un élément d'une autre forme est écarté ici. Plan vide passé à class_of : decide reste pure (aucune lecture de
    # l'état), et un élément de mise à jour n'y est de toute façon jamais reconnu.
    if class_of(item, ()) != "redemarrage":
        return "écarter", "hors de la classe d'action (base de données ou action à valider dans l'app)"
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
    if not ctx["unhealthy_now"]:   # le plan de maintenance a jusqu'à 2 min de retard : seul le relevé frais prouve la panne
        return "attendre", "conteneur pas relevé en marche et « unhealthy » à l'instant : état à confirmer"
    if ctx["mass"]:
        return "attendre", "panne de masse en cours : pas de redémarrage isolé"
    if ctx.get("job_now"):
        return "attendre", f"tâche planifiée en cours : {ctx['job_now']}"
    if ctx["maj_recent"]:   # § 5.7 : le retour arrière de l'agenda passe avant un redémarrage
        return "attendre", "mise à jour d'images en cours ou finie il y a moins de 30 min sur ce conteneur : le retour arrière éventuel passe d'abord"
    recents, deja = 0, False
    for a in ctx["acted"]:
        lisible = isinstance(a, dict) and _nombre(a.get("t")) and isinstance(a.get("host"), str) and isinstance(a.get("name"), str)
        if not lisible:   # entrée illisible : on suppose le pire (récente, sur cette machine, même conteneur), quelle que soit sa classe
            recents, deja = recents + 1, True
        elif not _compte_pour(a, "redemarrage"):   # action d'une autre classe (mise à jour) : ni budget ni anti-acharnement
            continue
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


def _decide_maj(item, ctx):
    """Règles d'une classe de MAJ_CLASSES (§ 5.5), contexte déjà vérifié complet, réglages lus dans CLASSES[ctx["classe"]]. Tronc
    commun (machine, arrêt d'urgence, disjoncteur de la classe, `auto`, forme de l'élément pour la classe annoncée, projet retiré,
    créneau actif, opposition, relevé frais), puis : projet avec base ou introuvable, plage horaire, retenue, nuits sans lancement,
    créneau de la nuit, nuit déjà prise, NAS déjà occupé, sauvegarde, parité, panne de masse, conteneurs concernés. Les deux règles
    « à traiter à la main » passent avant les règles « attendre » : le journal dit la vraie raison. Classe de `reconstruction`
    (`maj_maison`, § 5.5 du projet 3a) : en dernier, après toutes ces règles (leurs « écarter » et « attendre » gardent le pas),
    espace Docker du NAS puis durée au pire ; « lancer » n'est rendu que si ces deux règles passent aussi."""
    spec = CLASSES[ctx["classe"]]
    if not isinstance(item, dict) or item.get("host") not in spec["hosts"]:
        return "écarter", "machine inconnue : hors de la classe d'action"
    now = ctx["now"]
    if ctx["stopped"]:
        return "écarter", "arrêt d'urgence actif"
    if ctx["tripped"]:
        return "écarter", "disjoncteur déclenché : le pilote est suspendu"
    if not item.get("auto"):
        return "écarter", "action non exécutable automatiquement"
    # Ce qui se lit sur l'élément seul (decide reste pure : le plan de correction n'est pas lu ici, class_of l'a fait en amont)
    if not _forme_maj(item, ctx["classe"]):
        return "écarter", "hors de la classe d'action (base de données, lot non admis ou action à valider dans l'app)"
    if ctx["retired"]:
        return "écarter", "projet déclaré retiré"
    if ctx["active_entry"]:
        return "écarter", "un créneau est déjà planifié ou en cours pour cet élément"
    if ctx["skip_until"] > now:
        return "attendre", "opposition ou report en cours : nouvel essai plus tard"
    if not ctx["host_fresh"]:
        return "attendre", "relevé de la machine trop ancien : état à confirmer"
    # Règles de la classe
    if ctx["db_project"] is not False:
        return "écarter", "projet avec base de données, ou projet introuvable dans le relevé du NAS : hors de la classe"
    if not MAJ_FROM_H <= ctx["hour"] < MAJ_TO_H:
        return "attendre", f"hors de la plage de décision ({MAJ_FROM_H} h – {MAJ_TO_H} h)"
    if ctx["held"]:
        return "écarter", f"{spec['objet']} déjà tentée et défaite : à traiter à la main"
    if ctx["nights_failed"] >= MAJ_MAX_NIGHTS:
        return "écarter", f"{MAJ_MAX_NIGHTS} nuits sans lancement : à traiter à la main"
    if ctx["slot"] is None or ctx["slot"] <= now:
        return "attendre", "pas de créneau proposé utilisable cette nuit"
    if ctx["night_taken"]:
        return "attendre", "un dépôt ou un autre élément déjà retenu pour cette nuit"
    if ctx["host_busy_night"]:
        return "attendre", "une intervention est déjà planifiée ou en cours sur le NAS cette nuit"
    age = ctx["backup_age_h"]
    if age is None or age > BACKUP_MAX_H:
        return "attendre", "sauvegarde Appdata absente ou trop ancienne"
    if ctx["parity"] not in _PARITE_LIBRE:
        return "attendre", "parité du NAS en cours, en pause ou illisible"
    if ctx["mass"]:
        return "attendre", "panne de masse en cours : pas de mise à jour"
    if not ctx["targets_ok"]:
        return "attendre", "conteneurs concernés pas tous relevés en marche et sains à l'instant : état à confirmer"
    if spec["reconstruction"]:
        # Espace libre du disque Docker du NAS (octets, entier) et âge de son relevé (secondes) : None (non relevé), valeur mal typée,
        # booléenne, non finie ou négative, ou hors seuil → attendre (clé absente : contexte incomplet, plus haut)
        libre, age_d = ctx["docker_free"], ctx["docker_age_s"]
        if not (_entier(libre) and libre >= MAISON_DOCKER_MIN and _nombre(age_d) and 0 <= age_d <= MAISON_DOCKER_AGE_S):
            return "attendre", "espace Docker du NAS insuffisant ou non relevé"
        if ctx["worst_end_ok"] is not True:
            return "attendre", "le créneau ne finirait pas avant 8 h au pire"
    return "lancer", "toutes les conditions sont réunies"


def worst_end_ok(slot, n_etapes, now_local):
    """Vrai si le créneau commençant à `slot` (epoch, comme le rend night_slot), allongé de `n_etapes` × MAISON_WORST_CMD_S secondes
    réelles, finit strictement avant le prochain MAJ_MORNING_H h local qui suit `slot`, ce matin-là étant celui de la nuit visée depuis
    `now_local` (même convention que night_slot : datetime avec fuseau, ramenée au fuseau de maint ; avant MAJ_MORNING_H h, le matin
    même, sinon le lendemain). Un créneau qui n'est pas après `now_local` et avant ce matin-là donne faux. Durées en secondes réelles :
    les nuits du changement d'heure sont comptées juste. `n_etapes` : nombre d'étapes `build` de l'élément (au moins une par
    commande), entier ≥ 1. Le temps d'attente, de vérification et de retour arrière de l'agenda n'y est pas compté. Pure ; ne lève
    jamais ; tout doute → faux."""
    from datetime import datetime, timedelta
    from . import maint
    try:
        if not _nombre(slot) or not (_entier(n_etapes) and n_etapes >= 1):
            return False
        if not isinstance(now_local, datetime) or now_local.utcoffset() is None:
            return False
        now_local = now_local.astimezone(maint.TZ)
        jour = now_local.date() + timedelta(days=0 if now_local.hour < MAJ_MORNING_H else 1)
        matin = datetime(jour.year, jour.month, jour.day, MAJ_MORNING_H, tzinfo=maint.TZ).timestamp()
        start = float(slot)
        if not now_local.timestamp() < start < matin:
            return False
        return start + n_etapes * MAISON_WORST_CMD_S < matin
    except Exception:  # noqa — date hors limites, fuseau étrange : faux
        return False


def night_slot(item, now_local):
    """Heure de début (epoch) de `slots[0]` si c'est un créneau de la nuit qui vient : début dans `maint.NIGHT` (heure locale de
    maint, recalculée : le créneau ne porte pas de marque « nuit »), après `now_local` et avant le prochain MAJ_MORNING_H h (le
    lendemain matin quand on décide le soir), et confiance de l'élément lisible et autre que `faible`. Sinon None. Pure, ne lève
    jamais. `now_local` : datetime avec fuseau (ramenée au fuseau de maint)."""
    from datetime import datetime, timedelta
    from . import maint
    try:
        if not isinstance(item, dict) or not isinstance(now_local, datetime) or now_local.utcoffset() is None:
            return None
        conf = item.get("confidence")
        if not isinstance(conf, str) or conf == "faible":
            return None
        slots = item.get("slots")
        if not isinstance(slots, list) or not slots or not isinstance(slots[0], dict) or not _nombre(slots[0].get("start")):
            return None
        start = float(slots[0]["start"])
        now_local = now_local.astimezone(maint.TZ)
        if start <= now_local.timestamp():
            return None
        jour = now_local.date() + timedelta(days=0 if now_local.hour < MAJ_MORNING_H else 1)
        if start >= datetime(jour.year, jour.month, jour.day, MAJ_MORNING_H, tzinfo=maint.TZ).timestamp():
            return None
        if not maint.NIGHT[0] <= datetime.fromtimestamp(start, maint.TZ).hour < maint.NIGHT[1]:
            return None
        return start
    except Exception:  # noqa — date hors limites, fuseau étrange : pas de créneau
        return None


def _dossier(p):
    """Dossier comparable : chemin absolu normalisé ; sur le NAS, /mnt/cache/appdata est le même dossier que /mnt/user/appdata
    (les deux racines de remedy). None si illisible."""
    if not isinstance(p, str) or not p.startswith("/"):
        return None
    p = os.path.normpath(p)
    if p == "/mnt/cache/appdata" or p.startswith("/mnt/cache/appdata/"):
        p = "/mnt/user/appdata" + p[len("/mnt/cache/appdata"):]
    return p


def _nom_compose(dossier):
    """Nom de projet que compose donne à un dossier : minuscules, seuls les caractères [a-z0-9_-] gardés."""
    return re.sub(r"[^a-z0-9_-]", "", dossier.lower()) if isinstance(dossier, str) else None


def maj_targets(steps, containers):
    """Conteneurs du relevé du NAS concernés par les étapes `pull`, `build` et `up` (§ 5.5 point 9 ; `build` : reconstruction de
    maj_maison, lue comme `pull`) : pour chaque service nommé, exactement
    un conteneur dont le service compose (`service`) est ce nom et dont le dossier du projet compose (`workdir`, étiquette
    com.docker.compose.project.working_dir) est le dossier de l'étape. Si aucun conteneur de ce service n'a de dossier dans le relevé,
    le nom de service doit être unique dans tout le relevé et son projet compose doit être le nom du dossier de l'étape, normalisé
    comme le fait compose (`_nom_compose`). Le conteneur doit avoir un projet compose, et si le relevé rattache le
    dossier de l'étape à des conteneurs, ce doit être à ce seul projet. Copies des conteneurs retenus, ou None (service introuvable,
    ambigu, entrée illisible). Pure, ne lève jamais."""
    try:
        if not isinstance(steps, list) or not isinstance(containers, list) or not all(isinstance(c, dict) for c in containers):
            return None
        voulus = []
        for s in steps:
            if not isinstance(s, dict):
                return None
            if s.get("kind") not in ("pull", "build", "up"):
                continue
            d, sv = _dossier(s.get("cwd")), s.get("services")
            if d is None or not isinstance(sv, list) or not sv or not all(isinstance(x, str) and x for x in sv):
                return None
            voulus += [(d, x) for x in sv]
        if not voulus:
            return None
        out = []
        for d, sv in voulus:
            meme = [c for c in containers if c.get("service") == sv]
            par_dossier = [c for c in meme if _dossier(c.get("workdir")) == d]
            if par_dossier:
                cands = par_dossier
            elif (len(meme) == 1 and not meme[0].get("workdir")
                  and meme[0].get("project") == _nom_compose(os.path.basename(d))):   # relevé muet sur le dossier : nom de service
                cands = meme   # unique dans tout le relevé, et projet compose nommé d'après le dossier de l'étape
            else:
                return None
            if len(cands) != 1:   # réplicas ou doublons : lequel vérifier ? doute
                return None
            c = cands[0]
            if not isinstance(c.get("project"), str) or not c["project"]:
                return None
            projets = {x.get("project") for x in containers if _dossier(x.get("workdir")) == d}
            if projets and projets != {c["project"]}:
                return None
            if not any(x is c for x in out):
                out.append(c)
        return [dict(c) for c in out]
    except Exception:  # noqa
        return None


def db_project(steps, containers):
    """Condition 7 du § 5.2, à la décision : True si un conteneur d'un projet compose concerné (projets des conteneurs de
    `maj_targets`) a un nom, une image ou un service reconnu par `maint._DB_RX` ; False seulement si tous les services ont été
    retrouvés et qu'aucun conteneur de leurs projets n'en a ; None sinon (service introuvable ou ambigu, relevé illisible, nom ou
    image illisible dans un projet concerné). Pure, ne lève jamais."""
    from . import maint
    try:
        cibles = maj_targets(steps, containers)
        if cibles is None:
            return None
        projets = {c["project"] for c in cibles}
        douteux = False
        for c in containers:
            if c.get("project") not in projets:
                continue
            textes = [c.get("name"), c.get("image")]
            if not all(isinstance(t, str) for t in textes):
                douteux = True
                continue
            if isinstance(c.get("service"), str):
                textes.append(c["service"])
            if any(maint._DB_RX.search(t) for t in textes):
                return True
        return None if douteux else False
    except Exception:  # noqa
        return None


# ------------------------------------------------------------------------------------------------------- boucle (§ 5.3, § 5.7 à § 5.9)
_IP_RX = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def _staging():
    return bool(os.environ.get("INFRADASH_STAGING"))


def _say(text):
    """Message pour Telegram : jamais en instance de test, jamais d'adresse IP. Les textes sont construits ici, à partir du nom du
    conteneur relu dans l'identifiant de l'élément (jamais d'un détail d'agenda, d'une commande ou d'une ligne de log).
    La file est gardée dans pilot.json (écrite à la fin du passage) : un redémarrage du dashboard ne perd pas une alerte."""
    if _staging():
        return
    with _mx:
        _P["msgs"] = (_P["msgs"] + [{"id": uuid.uuid4().hex[:12], "t": _now(), "text": _IP_RX.sub("[adresse]", str(text))[:400]}])[-MSGS_MAX:]


def pending_messages():
    """Alertes à envoyer sur Telegram (abandon, disjonction, récidive, mandat invalide) : [{"id", "text"}], les plus anciennes d'abord.
    La lecture ne retire rien : `message_sent` seulement une fois l'envoi accepté (comme `notice_sent` pour les préavis)."""
    _load()
    if _staging():
        return []
    with _mx:
        return [{"id": m["id"], "text": m["text"]} for m in _P["msgs"]]


def message_sent(mid):
    """Telegram a accepté l'alerte `mid` : retirée de la file et de pilot.json. Si l'écriture échoue, elle est retirée en mémoire
    (pas de doublon pendant cette exécution) ; elle pourrait repartir une fois après un redémarrage."""
    _load()
    with _mx:
        n = len(_P["msgs"])
        _P["msgs"] = [m for m in _P["msgs"] if m["id"] != mid]
        if len(_P["msgs"]) != n:
            _persist()


def take_messages():
    """Vide la file des alertes et rend leurs textes (outil des tests et de diagnostic ; tgbot utilise pending_messages/message_sent)."""
    _load()
    with _mx:
        out = [] if _staging() else [m["text"] for m in _P["msgs"]]
        if _P["msgs"]:
            _P["msgs"] = []
            _persist()
    return out


def _persist():
    """Écrit pilot.json ; un échec est signalé une fois (l'état en mémoire reste le plus prudent des deux). Lecture en échec : rien
    n'est écrit, sans autre événement que celui de la lecture."""
    if _FLAGS["lecture_echouee"]:
        return False
    if _save():
        _FLAGS["save_warned"] = False
        return True
    if not _FLAGS["save_warned"]:
        _FLAGS["save_warned"] = True
        STATE.event("warn", "dashboard", "Pilote : écriture de pilot.json impossible",
                    "L'état du pilote n'est gardé qu'en mémoire : libère de la place ou crée le fichier d'arrêt d'urgence.", "maint")
    return False


def _name_of(item_id, host):
    """Nom du conteneur, 3e partie de l'identifiant `restart:<machine>:<nom>` ; "" si l'identifiant n'a pas cette forme."""
    parts = item_id.split(":", 2) if isinstance(item_id, str) else []
    if len(parts) == 3 and parts[0] == "restart" and parts[1] == host and _NOM_RX.fullmatch(parts[2]):
        return parts[2]
    return ""


def _label(name):
    return f"le conteneur {name}" if name else "un conteneur"


def _tripped(st):
    """Classe disjonctée : disjonction postérieure à l'entrée dans le mode courant (un réarmement remet mode_since à plus tard)."""
    t = _num(st.get("tripped_at"))
    return t is not None and t >= (_num(st.get("mode_since")) or 0)


def _item_state(item_id):
    return _P["items"].setdefault(item_id, {"tries": [], "skip_until": 0.0})


# -------------------------------------------------------------------- règle 1 : créneaux du pilote finis
def _trip(classe, host, name, status, now, retour=None):
    """Disjonction : retour en ombre, mandat effacé, `tripped_at` posé, écrit sur disque. Si l'écriture échoue, la mémoire reste
    disjonctée (le côté prudent) et un événement le dit. Créneaux du pilote de cette classe encore planifiés (et ceux de classe
    illisible) : annulés ; l'arrêt d'urgence, lui, les annule tous.
    `à confirmer` : exécution interrompue, état réel inconnu (une commande a pu partir) ; le message ne dit pas que le redémarrage
    a échoué, il demande une vérification dans l'app. Textes selon la classe : une classe de MAJ_CLASSES (§ 5.7) est désignée par sa
    phrase fixe (`quoi` de CLASSES), ne nomme ni image, ni version, ni commande, et ne dit « remise » que si `retour == "remise"` (voir
    `_retour_maj`) ; `retour == "partiel"` : seule la commande en échec a été défaite et relue, le reste est à vérifier ; textes de
    redemarrage inchangés."""
    class_state(classe)
    with _mx:
        cur = _P["classes"][classe]
        cur.update(mode="ombre", mandate=None, tripped_at=now)   # mode_since inchangé : tripped_at > mode_since jusqu'au réarmement
        _P["notices"] = {k: v for k, v in _P["notices"].items() if v.get("classe") != classe}
        ok = _save()
    label = CLASSES[classe]["label"]
    maj = classe in MAJ_CLASSES
    if maj:
        designe, ancienne = CLASSES[classe]["quoi"], CLASSES[classe]["ancienne"]
        if status == "à confirmer":
            quoi = f"Exécution d'{designe} par le pilote interrompue, état réel inconnu (une commande a pu partir)"
        else:
            quoi = f"Créneau du pilote « {status} » pour {designe} après lancement"
        if retour == "remise" and status != "à confirmer":
            quoi += f" ; {ancienne} remise et relue en marche"
        elif retour == "partiel" and status != "à confirmer":
            quoi += " ; retour arrière fait pour la commande en échec seulement, le reste est à vérifier dans l'app"
        else:
            quoi += " ; état à vérifier dans l'app"
        quoi += " ; actions retenues 30 jours"
    elif status == "à confirmer":
        quoi = f"Action du pilote sur {_label(name)} interrompue, état réel inconnu (une commande a pu partir)"
    else:
        quoi = f"Créneau du pilote « {status} » pour {_label(name)} après lancement"
    STATE.event("crit", host, f"Pilote disjoncté : {label}", f"{quoi} : retour en ombre, mandat effacé. "
                "Réarmement dans l'app, avec la phrase secrète, pas avant 24 h.", "maint")
    if not ok:
        STATE.event("crit", "dashboard", "Pilote : disjonction non écrite dans pilot.json",
                    "La classe est en ombre en mémoire, mais l'ancien mandat reviendrait au redémarrage : crée le fichier d'arrêt "
                    "d'urgence et libère de la place.", "maint")
    try:
        _agenda().cancel_pilot("disjonction du pilote", classe=classe)   # seulement les créneaux de la classe disjonctée
    except Exception:  # noqa — l'agenda revérifie de toute façon le mandat, désormais effacé
        pass
    if maj:   # texte fixe : ni nom d'image, ni version, ni commande, ni adresse
        if status == "à confirmer":
            debut = f"L'exécution d'{designe} par le pilote a été interrompue : état réel inconnu"
        else:
            debut = f"{designe[0].upper()}{designe[1:]} lancée par le pilote a fini « {status} »"
        if retour == "remise" and status != "à confirmer":
            etat = f"L'{ancienne} a été remise et relue en marche."
        elif retour == "partiel" and status != "à confirmer":
            etat = "Retour arrière fait pour la commande en échec seulement : le reste est à vérifier dans l'app."
        else:
            etat = "État à vérifier dans l'app."
        _say(f"Pilote : disjonction. {debut}. {etat} Classe « {label} » remise en ombre, mandat effacé, actions concernées retenues "
             "30 jours. Réarmement dans l'app, pas avant 24 h.")
    elif status == "à confirmer":
        _say(f"Pilote : disjonction. L'exécution d'une action du pilote sur {_label(name)} a été interrompue : état réel inconnu, "
             f"à vérifier dans l'app. Classe « {label} » remise en ombre, mandat effacé. Réarmement dans l'app, pas avant 24 h.")
    else:
        _say(f"Pilote : disjonction. Le redémarrage de {_label(name)} a fini « {status} » après lancement. Classe « {label} » "
             "remise en ombre, mandat effacé. Réarmement dans l'app, pas avant 24 h.")


def _try_failed(item_id, host, name, why, now, quoi=None):
    """Rien n'a été lancé : ni budget ni anti-acharnement consommés ; report d'une heure, abandon (un seul message) au MAX_TRIES-ième
    essai sur 24 h. `quoi` : désignation dans les messages (par défaut le conteneur)."""
    with _mx:
        st = _item_state(item_id)
        st["tries"] = [t for t in st["tries"] if now - t < DAY] + [now]
        st["skip_until"] = now + RETRY_S
        abandon = len(st["tries"]) >= MAX_TRIES
        key = f"abandon:{item_id}"
        first = abandon and now - (_P["alerts"].get(key) or -1e18) >= DAY
        if abandon:
            st["skip_until"] = now + DAY
        if first:
            _P["alerts"][key] = now
    if first:
        # « une mise à jour … traitée », « une reconstruction … traitée » ; texte du redémarrage inchangé
        traite = "traitée" if quoi is not None and quoi in [CLASSES[c]["quoi"] for c in MAJ_CLASSES] else "traité"
        quoi = quoi or _label(name)
        STATE.event("warn", host, f"Pilote : {quoi} n'a pas pu être {traite}",
                    f"{MAX_TRIES} essais en 24 h sans lancement ({why}) : abandon pour 24 h, à traiter à la main.", "maint")
        _say(f"Pilote : {quoi} n'a pas pu être {traite} : {why}. Abandon pour 24 h, à traiter à la main dans l'app.")


_WHY = {"reporté": "créneau reporté par l'agenda (activité ou machine injoignable)", "périmé": "créneau périmé (plan ou mandat changé)",
        "échec": "échec avant tout lancement"}


def _add_acted(eid, host, name, t, uncertain, classe):
    with _mx:
        if not any(a.get("entry") == eid for a in _P["acted"]):
            _P["acted"].append({"t": t, "host": host, "name": name or "?", "entry": eid, "uncertain": bool(uncertain), "classe": classe})


def _finished(entries, now):
    """Règle 1 : chaque créneau `origin == "pilote"` arrivé dans un état final est traité une seule fois (`seen`, gardé sur disque).
    La classe est celle du mandat de l'entrée ; mandat absent ou classe illisible → CLASSE_ILLISIBLE (`_finished_illisible`).

    redemarrage :
    - `fait` → `acted` ; `échec` avec `result.launched` vrai → `acted` et disjonction ;
    - `à confirmer` (avec ou sans `result`, quoi que dise `launched`) : une commande a pu partir → `acted` (marqué incertain),
      disjonction, aucun essai compté ;
    - `reporté`, `périmé`, `échec` sans lancement → un essai de plus (report 1 h, abandon au 3e) ; `annulé`, `simulé` : rien.
    Un créneau déposé sous un autre mandat que le mandat courant (pilot.json perdu, mandat re-signé ou révoqué entre-temps) est
    marqué traité sans effet, sauf qu'un `fait` ou un `à confirmer`/lancé de moins de 24 h entre encore dans `acted`, et que
    `à confirmer` ou `échec` lancé de moins de 24 h fait disjoncter la classe si elle n'est pas déjà en ombre (mandat absent compris).

    Classes de MAJ_CLASSES (maj_images, maj_maison) : voir `_finished_maj`, pour la classe du mandat de l'entrée (disjonction de cette
    classe seule, retenue des actions, commune à toutes les classes, nuits sans lancement)."""
    for e in entries:
        eid = None
        try:
            if not isinstance(e, dict) or e.get("origin") != "pilote" or e.get("status") not in FINALS:
                continue
            eid = e.get("id")
            if not isinstance(eid, str) or not eid:
                continue
            with _mx:
                if eid in _P["seen"]:
                    continue
                _P["seen"][eid] = now
            status, host = e["status"], e.get("host") if isinstance(e.get("host"), str) else ""
            item_id = e.get("item_id") if isinstance(e.get("item_id"), str) else ""
            name = _name_of(item_id, host)
            res = e.get("result") if isinstance(e.get("result"), dict) else None
            launched = bool(res) and res.get("launched") is True
            m = e.get("mandate") if isinstance(e.get("mandate"), dict) else {}
            classe = _classe_lue(m.get("classe") or ())   # mandat absent ou classe illisible : rattachée à aucune classe connue
            fin = _num((res or {}).get("finished"))
            fin = fin if fin is not None else _num(e.get("start"))
            t = fin if fin is not None and fin <= now else now
            if classe in MAJ_CLASSES:
                _finished_maj(e, eid, status, host, launched, res, m, t, now, classe)
                continue
            if classe == CLASSE_ILLISIBLE:
                _finished_illisible(e, eid, status, host, name, launched, t, now)
                continue
            cur = (class_state(classe).get("mandate") or {})
            courant = isinstance(cur, dict) and bool(m.get("id")) and m.get("id") == cur.get("id")
            possible = status == "fait" or status == "à confirmer" or (status == "échec" and launched)   # une commande a pu partir
            if not courant:   # créneau d'un autre mandat (ou sans mandat lisible) : sans effet, sauf la mémoire d'un redémarrage récent
                if possible and now - t < DAY:
                    _add_acted(eid, host, name, t, status != "fait", classe)
                    # Durcissement : une commande a pu partir il y a moins de 24 h sous un mandat qu'on ne sait pas rattacher au mandat
                    # courant (mandat absent, sans identifiant, ou re-signé pendant l'exécution) : tant que la classe n'est pas en ombre,
                    # elle disjoncte. Déjà en ombre : rien à couper, pas de second message.
                    if status != "fait" and class_state(classe).get("mode") != "ombre":
                        _trip(classe, host, name, status, now)
                continue
            if possible:
                _add_acted(eid, host, name, t, status != "fait", classe)
                if status != "fait":
                    _trip(classe, host, name, status, now)
            elif status in _WHY and item_id:
                _try_failed(item_id, host, name, _WHY[status], now)
        except Exception as ex:  # noqa — un créneau illisible ne bloque pas les autres, mais ne disparaît pas en silence
            if eid is not None:
                STATE.event("warn", "dashboard", "Pilote : créneau du pilote terminé non traité",
                            f"Créneau {str(eid)[:20]} : {type(ex).__name__}. État à vérifier dans l'app (disjonction éventuelle non faite).",
                            "maint")
            continue


def _possible_maj(status, launched):
    """Une commande d'un créneau d'une classe de MAJ_CLASSES a pu partir : `à confirmer` (quoi que dise `launched`), ou un état
    d'échec, de report ou de péremption avec `launched` vrai (un lot peut être périmé à sa 2e commande, après la 1re). `fait` est à part."""
    return status == "à confirmer" or (launched and status in ("échec", "reporté", "périmé"))


def _finished_illisible(e, eid, status, host, name, launched, t, now):
    """Créneau du pilote dont la classe ne se lit pas (mandat absent ou classe inconnue) : compté pour aucune classe connue (rangé
    sous CLASSE_ILLISIBLE, que le budget de chaque classe compte comme le pire) ; ne remet aucun compteur à zéro, ne compte aucun
    essai. Une commande a pu partir il y a moins de 24 h sans « fait » : chaque classe hors ombre disjoncte (le pire), et ses
    actions lisibles sont retenues."""
    possible = status == "fait" or _possible_maj(status, launched) or (status == "échec" and launched)
    if not possible or now - t >= DAY:
        return
    _add_acted(eid, host, name, t, status != "fait", CLASSE_ILLISIBLE)
    if status == "fait":
        return
    _hold(_actions_entree(e), e.get("title"), t)
    for c in CLASSES:
        if class_state(c).get("mode") != "ombre":
            _trip(c, host, name, status, now)


def _actions_entree(e, night=None):
    """Actions d'une entrée d'agenda (champ `actions` de all_entries, recalculé par l'agenda depuis ses unités scellées) ; si elles
    ne se lisent pas, celles de l'écriture d'intention `night` ; sinon []."""
    acts = e.get("actions") if isinstance(e, dict) else None
    if isinstance(acts, list) and acts and all(isinstance(a, str) and a for a in acts):
        return list(acts)
    acts = night.get("actions") if isinstance(night, dict) else None
    if isinstance(acts, list) and acts and all(isinstance(a, str) and a for a in acts):
        return list(acts)
    return []


def _hold(actions, titre, t):
    """Retient ces actions MAJ_HOLD_DAYS jours à partir de `t` (une retenue plus récente n'est jamais raccourcie). HOLDS_MAX au plus."""
    if not actions:
        return
    titre = str(titre or "")[:TITRE_MAX] if isinstance(titre, str) else ""
    with _mx:
        for a in actions:
            h = _P["holds"].get(a[:TITRE_MAX])
            if not (isinstance(h, dict) and _nombre(h.get("t")) and h["t"] >= t):
                _P["holds"][a[:TITRE_MAX]] = {"t": t, "titre": titre}
        _P["holds"] = dict(sorted(_P["holds"].items(), key=lambda kv: kv[1]["t"], reverse=True)[:HOLDS_MAX])


def _nuit_de(e):
    """Écriture d'intention (`nights`) de la soirée d'un créneau d'une classe de MAJ_CLASSES, retrouvée par son heure de début (à 1 s
    près) ; None sinon. Appelé hors `_mx`."""
    start = _num(e.get("start"))
    if start is None:
        return None
    try:   # heure absurde (1e20) : la soirée ne se calcule pas ; rien n'est retrouvé, la disjonction se fait quand même
        soiree = _soiree(start)
    except (OverflowError, OSError, ValueError):
        return None
    with _mx:
        night = _P["nights"].get(soiree)
        if isinstance(night, dict) and _nombre(night.get("slot")) and abs(night["slot"] - start) <= 1:
            return dict(night)
    return None


def _cle_entree(e, night):
    """Clé de l'élément d'un créneau du pilote d'une classe de MAJ_CLASSES, lue au mandat de l'entrée (absent ou illisible : maj_images,
    comme avant le projet 3a) : celle de l'écriture d'intention de sa soirée si elle est de cette classe et porte son préfixe ; à
    défaut, recalculée sur ses actions avec le préfixe de la classe (même calcul que item_key) ; "" si rien n'est lisible."""
    m = e.get("mandate") if isinstance(e, dict) and isinstance(e.get("mandate"), dict) else {}
    classe = _classe_lue(m.get("classe") or ())
    classe = classe if classe in MAJ_CLASSES else "maj_images"
    spec = CLASSES[classe]
    if (isinstance(night, dict) and _classe_nuit(night) == classe and isinstance(night.get("key"), str)
            and night["key"].startswith(spec["key_prefix"])):
        return night["key"]
    acts = _actions_entree(e)
    return item_key({"kind": spec["action_kind"], "actions": acts}) if acts else ""


def _retour_maj(res):
    """Ce que le message peut dire du retour arrière d'un créneau d'une classe de MAJ_CLASSES : "remise" seulement si l'agenda l'a
    fait et relu en marche (`undo == "fait"`) ET qu'aucune commande n'avait réussi avant (`done == 0`, entier strict : l'agenda ne
    défait que la commande en échec, les précédentes restent sur la nouvelle version, non relues) ; "partiel" si le retour arrière est fait mais
    que `done` n'est pas 0 ou ne se lit pas ; None sinon (état à vérifier)."""
    res = res if isinstance(res, dict) else {}
    if res.get("undo") != "fait":
        return None
    done = res.get("done")
    return "remise" if type(done) is int and done == 0 else "partiel"


def _finished_maj(e, eid, status, host, launched, res, m, t, now, classe="maj_images"):
    """Suites d'un créneau du pilote de la classe `classe` de MAJ_CLASSES (§ 5.7 ; projet 3a, § 5.7 pour maj_maison) :
    - `fait` → compté (`acted`, sous cette classe), nuits sans lancement de l'élément remises à zéro ;
    - une commande a pu partir sans « fait » (`_possible_maj` ; pour maj_maison, un `build` en échec arrive `échec` avec `launched`
      vrai) → disjonction de cette classe seule (mandat, mode et compteurs des autres classes intacts), et retenue MAJ_HOLD_DAYS jours de
      chaque action de l'entrée (à défaut, celles de l'écriture d'intention de la soirée ; si rien n'est lisible, la classe
      disjoncte quand même) ; le message dit « remise » seulement si `_retour_maj` le permet ;
    - `reporté`, `périmé`, `échec` sans lancement → un essai compté sous la clé de l'élément, et une nuit sans lancement de plus ;
      à la MAJ_MAX_NIGHTS-ième, une alerte unique « à traiter à la main » (phrases fixes : `quoi` de CLASSES[classe]) ;
    - `annulé`, `simulé` : rien.
    Mandat autre que le courant : comme redemarrage (sans effet, sauf une commande partie il y a moins de 24 h : `acted`, retenue,
    disjonction si la classe n'est pas en ombre)."""
    night = _nuit_de(e)
    key = _cle_entree(e, night)
    retour = _retour_maj(res)
    cur = class_state(classe).get("mandate") or {}
    courant = isinstance(cur, dict) and bool(m.get("id")) and m.get("id") == cur.get("id")
    echec = _possible_maj(status, launched)
    if not courant:
        if (status == "fait" or echec) and now - t < DAY:
            _add_acted(eid, host, "", t, status != "fait", classe)
            if echec:
                _hold(_actions_entree(e, night), e.get("title") or (night or {}).get("title"), t)
                if class_state(classe).get("mode") != "ombre":
                    _trip(classe, host, "", status, now, retour)
        return
    if status == "fait":
        _add_acted(eid, host, "", t, False, classe)
        with _mx:
            if key:
                _P["sans_lancement"].pop(key, None)
        return
    if echec:
        _add_acted(eid, host, "", t, True, classe)
        _hold(_actions_entree(e, night), e.get("title") or (night or {}).get("title"), t)   # avant la disjonction, qui écrit pilot.json
        _trip(classe, host, "", status, now, retour)
        return
    if status in _WHY and key:
        _try_failed(key, host, "", _WHY[status], now, quoi=CLASSES[classe]["quoi"])
        _nuit_sans_lancement(key, host, now, CLASSES[classe]["quoi"], CLASSES[classe]["objet"])


def _nuit_sans_lancement(key, host, now, quoi=MAJ_QUOI, objet="mise à jour"):
    """Une nuit sans lancement de plus pour l'élément `key` ; à la MAJ_MAX_NIGHTS-ième, une alerte unique « à traiter à la main »
    (decide l'écarte ensuite). Texte fixe : ni titre, ni image, ni version, ni commande."""
    with _mx:
        sl = _P["sans_lancement"].get(key)
        n = (sl["n"] if isinstance(sl, dict) and _entier(sl.get("n")) else 0) + 1
        _P["sans_lancement"][key] = {"n": n, "t": now}
    if n != MAJ_MAX_NIGHTS:
        return
    STATE.event("warn", host or "nas", f"Pilote : {MAJ_MAX_NIGHTS} nuits sans lancement pour {quoi}",
                f"Créneau reporté, périmé ou en échec avant lancement {MAJ_MAX_NIGHTS} nuits de suite : le pilote laisse cette {objet}, "
                "à traiter à la main.", "maint")
    _say(f"Pilote : {quoi} n'a pas pu être lancée {MAJ_MAX_NIGHTS} nuits de suite (créneau reporté, périmé ou en échec avant "
         "lancement). Le pilote la laisse : à traiter à la main dans l'app.")


# -------------------------------------------------------------------- règles 2 à 6 : décisions, journal, préavis
def _job_now(jobs, host, now):
    """Titre d'une tâche planifiée en cours sur la machine, marge maint.MARGIN_S comprise des deux côtés ; None sinon."""
    from . import maint
    for j in (jobs or {}).get(host) or []:
        try:
            if float(j["start"]) - maint.MARGIN_S <= now <= float(j["end"]) + maint.MARGIN_S:
                return str(j.get("title") or "tâche planifiée")[:120]
        except (KeyError, TypeError, ValueError):
            return "tâche planifiée illisible"   # dans le doute, on attend
    return None


def _ctx(item, classe, name, mode, now, entries, events, jobs, deposited=()):
    """Contexte de `decide`, construit comme `agenda._ctx` (mêmes faits : fraîcheur, sauvegarde Appdata, parité). Le budget compte
    aussi les créneaux du pilote encore actifs et les dépôts de ce passage : trois pannes simultanées ne font pas trois dépôts."""
    from . import actions as act_mod
    from . import maint
    from .config import is_retired
    host, item_id = item["host"], item["id"]
    live = STATE.get("live", host) or {}
    t_live = _num(live.get("t")) if isinstance(live, dict) else None
    fresh = isinstance(live, dict) and bool(live) and not live.get("down") and t_live is not None and now - t_live < FRESH_S
    chain = next((c for c in _dict(STATE.get("derived", "backups")).get("chains") or [] if isinstance(c, dict) and c.get("id") == "appdata"), {})
    last = _num(chain.get("last_time"))
    parity = "inconnu"
    if host == "nas" and isinstance(live, dict) and live.get("array"):
        try:
            parity = act_mod._parity_state(live.get("array"))[0]
        except Exception:  # noqa
            parity = "inconnu"
    cts = STATE.get("live", f"{host}_containers")
    # I3 : la panne doit se voir dans le relevé des conteneurs de cette machine, par nom exact (pas seulement dans le plan,
    # recalculé toutes les 2 min) ; machine non relue, relevé absent ou illisible → faux, donc « attendre ».
    # `fresh` date la lecture de la machine, pas la santé des conteneurs : celle-ci a sa propre date (`<machine>_containers_t`,
    # posée par le relevé lent). Absente, illisible, dans le futur ou trop vieille → faux. Une machine dont le collecteur ne
    # pose pas cette date (le homelab, qui n'a pas non plus de champ de santé) n'est donc jamais éligible.
    t_cts = STATE.get("live", f"{host}_containers_t")
    t_cts = t_cts if isinstance(t_cts, (int, float)) and not isinstance(t_cts, bool) and math.isfinite(t_cts) else None
    health_fresh = t_cts is not None and 0 <= now - t_cts < HEALTH_FRESH_S
    unhealthy_now = fresh and health_fresh and bool(name) and isinstance(cts, list) and any(
        isinstance(c, dict) and c.get("name") == name and c.get("state") == "running" and c.get("health") == "unhealthy" for c in cts)
    st = _P["items"].get(item_id) or {}
    with _mx:
        acted = [dict(a) for a in _P["acted"]] + [dict(a) for a in deposited]
    for e in entries:
        if isinstance(e, dict) and e.get("origin") == "pilote" and e.get("status") in ("planifié", "en cours") and e.get("item_id") != item_id:
            h = e.get("host") if isinstance(e.get("host"), str) else None
            m = e.get("mandate") if isinstance(e.get("mandate"), dict) else {}
            acted.append({"t": now, "host": h, "name": _name_of(e.get("item_id"), h) or "?", "classe": _classe_lue(m.get("classe") or ())}
                         if h else {"illisible": True})
    text = f"{item.get('title') or ''} {item.get('image') or ''}"
    return {"now": now, "classe": classe, "mode": mode, "stopped": stopped(), "tripped": _tripped(class_state(classe)),
            "retired": bool(is_retired(name) or maint._RETIRED_RX.search(text) or any("retiré" in str(n) for n in item.get("notes") or [])),
            "active_entry": any(isinstance(e, dict) and e.get("item_id") == item_id and e.get("status") in ("planifié", "en cours") for e in entries),
            "host_fresh": fresh, "mass": mass_episode(events, host, now), "job_now": _job_now(jobs, host, now), "acted": acted, "name": name,
            "skip_until": st.get("skip_until", 0.0), "tries_24h": len([t for t in st.get("tries") or [] if now - t < DAY]),
            "parity": parity, "backup_age_h": (now - last) / 3600 if last is not None else None, "unhealthy_now": unhealthy_now,
            "maj_recent": _maj_recent(host, name, entries, now)}


def _noms_nuit(e):
    """Conteneurs concernés par un créneau d'une classe de MAJ_CLASSES, relus dans l'écriture d'intention de sa soirée (même heure de
    début) ; None si on ne sait pas (soirée oubliée, autre heure, noms absents ou mal formés)."""
    start = _num(e.get("start"))
    if start is None:
        return None
    try:
        soiree = _soiree(start)
    except (OverflowError, OSError, ValueError):   # heure absurde : conteneurs inconnus (le pire)
        return None
    with _mx:
        night = _P["nights"].get(soiree)
        if not isinstance(night, dict) or not _nombre(night.get("slot")) or abs(night["slot"] - start) > 1:
            return None
        names = night.get("names")
        return list(names) if isinstance(names, list) and names and all(isinstance(n, str) and n for n in names) else None


def _maj_recent(host, name, entries, now):
    """Vrai si un créneau du pilote d'une classe de MAJ_CLASSES (maj_images, maj_maison : projet 3a, § 5.4) sur cette machine (ou de
    machine illisible) est en cours, ou fini depuis moins de MAJ_COOL_S après qu'une commande a pu partir, et concerne ce conteneur.
    Conteneurs concernés inconnus ou fin illisible : vrai (le pire, tous les conteneurs de la machine attendent). Ne lève jamais."""
    try:
        for e in entries or []:
            if not isinstance(e, dict) or e.get("origin") != "pilote":   # comme _ctx : une entrée non dictionnaire n'est pas un créneau
                continue
            m = e.get("mandate") if isinstance(e.get("mandate"), dict) else {}
            if m.get("classe") not in MAJ_CLASSES:   # classe illisible non comptée ici : comportement de redemarrage inchangé (voir rapport)
                continue
            if isinstance(e.get("host"), str) and e["host"] != host:
                continue
            res = e.get("result") if isinstance(e.get("result"), dict) else {}
            status = e.get("status")
            if status == "en cours":
                recent = True
            elif status in ("fait", "à confirmer") or (status in FINALS and res.get("launched") is True):
                fin = _num(res.get("finished"))
                fin = fin if fin is not None else _num(e.get("start"))
                recent = fin is None or now - fin < MAJ_COOL_S
            else:
                continue
            if recent:
                noms = _noms_nuit(e)
                if noms is None or name in noms:
                    return True
        return False
    except Exception:  # noqa — dans le doute, on attend
        return True


def _fetch(name):
    """Lignes de log pour l'enquête, hors verrou. Un nom qui n'a pas la forme d'un nom de conteneur n'est jamais envoyé à Loki. Après un
    premier échec dans un passage, les suivants sont sautés : un Loki muet coûte un seul délai (45 s) par passage de 60 s, pas un par élément."""
    if not _NOM_RX.fullmatch(name or ""):
        raise ValueError("nom de conteneur invalide")
    if _FLAGS["loki_muet"]:
        raise OSError("Loki muet pendant ce passage")
    try:
        return (_fetch_logs or pilot_enquete.fetch_loki)(name)
    except Exception:
        _FLAGS["loki_muet"] = True
        raise


def _enquete(host, name, now, ctx):
    """Enquête en lecture seule (aucune commande sur une machine) ; ne doit jamais être appelée en tenant `_mx`. None si elle échoue."""
    try:
        cts = STATE.get("live", f"{host}_containers")
        return pilot_enquete.enquete(host, name, now, cts if isinstance(cts, list) else [], ctx, fetch_logs=_fetch)
    except Exception:  # noqa — l'enquête ne bloque jamais le journal
        return None


_FAITS_MAJ = ("slot", "backup_age_h", "parity", "targets_ok", "host_busy_night", "night_taken", "db_project")
_FAITS_RECONSTRUCTION = ("docker_free", "worst_end_ok")   # en plus, pour une classe de `reconstruction` (maj_maison)


def _journal(item, classe, name, mode, verdict, raison, now, ctx=None, cle=None):
    """Règle 3 : une ligne seulement si le couple (verdict, raison) de l'élément a changé, avec l'enquête du moment (§ 5.6).
    Écriture ratée : réessayée au passage suivant. `cle` (classes de MAJ_CLASSES) : identité de l'élément (item_key) ; la ligne la porte
    en `key`, sans enquête (pas de conteneur unique à relever) mais avec `faits`, extrait du contexte (_FAITS_MAJ, plus
    _FAITS_RECONSTRUCTION pour maj_maison)."""
    if mode == "ombre" and verdict == "lancer":
        raison = f"aurait lancé (mode ombre) : {raison}"
    k = cle or item["id"]
    with _mx:
        if _P["last"].get(k) == [verdict, raison]:
            return
    enq = None if cle else _enquete(item["host"], name, now, ctx)   # hors verrou : Loki peut être lent
    line = {"id": uuid.uuid4().hex[:12], "t": now, "classe": classe, "item_id": item["id"], "host": item["host"], "name": name,
            "title": str(item.get("title") or "")[:200], "mode": mode, "verdict": verdict, "raison": raison, "enquete": enq}
    if cle:   # les faits de la décision, relus du contexte (aucun appel à Loki, aucune commande)
        line["key"] = cle
        faits = _FAITS_MAJ + (_FAITS_RECONSTRUCTION if CLASSES.get(classe, {}).get("reconstruction") else ())
        line["faits"] = {k: (ctx or {}).get(k) for k in faits}
    try:
        os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
        fd = os.open(JOURNAL, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        os.chmod(JOURNAL, 0o600)
        if os.path.getsize(JOURNAL) > JOURNAL_MAX:
            with open(JOURNAL, encoding="utf-8", errors="replace") as f:
                keep = f.readlines()[-2000:]
            with open(JOURNAL, "w", encoding="utf-8") as f:
                f.writelines(keep)
    except OSError:
        return
    with _mx:
        _P["last"][k] = [verdict, raison]


def _may_deposit(classe, mode, now):
    """Dernier verrou avant `agenda.approve`, indépendant de `decide` et de `effective_mode` : jamais en instance de test, jamais sous
    arrêt d'urgence, jamais classe disjonctée, jamais sans mandat valide du même mode."""
    if _staging() or stopped() or mode not in ("préavis", "autonome"):
        return False
    st = class_state(classe)
    m = st.get("mandate") if isinstance(st.get("mandate"), dict) else {}
    if _tripped(st) or not m.get("id") or m.get("mode") != mode:
        return False
    return mandate_ok(classe, m["id"], now)[0]


def _deposit(item, name, classe, mode, now, deposited):
    if not _may_deposit(classe, mode, now):
        return
    deposited.append({"t": now, "host": item["host"], "name": name or "?", "classe": classe})   # compté dans le budget dès l'appel, même refusé
    try:
        r = _agenda().approve(item["id"], start=_now(), via="pilote")   # heure relue : l'enquête (Loki) a pu prendre du temps
    except Exception:  # noqa
        r = {"ok": False}
    if not (isinstance(r, dict) and r.get("ok")):
        _try_failed(item["id"], item["host"], name, "dépôt refusé par l'agenda", now)


def _notice(item, name, classe, now, deposited):
    """Règle 4, mode préavis : crée le préavis, puis dépose quand PREAVIS_S est écoulé depuis l'envoi réel ; au-delà de
    l'échéance + 45 min, le préavis est retiré et la décision repart de zéro (vigilance 3)."""
    with _mx:
        n = _P["notices"].get(item["id"])
        if n is None:   # opposition arrivée pendant ce passage : pas de nouveau préavis
            if _may_deposit(classe, "préavis", now) and (_P["items"].get(item["id"]) or {}).get("skip_until", 0) <= now:
                _P["notices"][item["id"]] = {"tok": secrets.token_hex(4), "created": now, "sent_t": None, "classe": classe,
                                             "host": item["host"], "name": name, "title": str(item.get("title") or "")[:200]}
            return
        sent = n.get("sent_t")
        if sent is None or now - sent < PREAVIS_S:
            return
        del _P["notices"][item["id"]]   # retiré avant le dépôt : une opposition qui arrive après trouve « trop tard »
        if now - sent > PREAVIS_S + PREAVIS_LATE_S:
            return
    _deposit(item, name, classe, "préavis", now, deposited)


def _decisions(items, jobs, entries, now, maint_t=None):
    """Règles 2 à 6. Un élément mal formé ou qui lève n'empêche pas les autres d'être traités. `maint_t` : heure du calcul du plan
    de maintenance (un élément d'avant la fin du redémarrage n'est pas une récidive, juste un plan pas encore recalculé)."""
    events = STATE.recent_events(3000)
    modes, present, deposited, majs = {}, set(), [], []
    try:
        plan = remedy.all_actions()   # lu une fois par passage ; illisible → aucun élément de mise à jour reconnu
    except Exception:  # noqa
        plan = []
    for item in items:
        try:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"] or not isinstance(item.get("host"), str):
                continue
            classe = class_of(item, plan)
            if classe in MAJ_CLASSES:   # boucle du soir partagée, après les redémarrages (_decisions_maj), dans l'ordre du plan
                majs.append((classe, item))
                continue
            if classe != "redemarrage":
                continue
            present.add(item["id"])
            if classe not in modes:
                modes[classe] = effective_mode(classe, now)
            mode, name = modes[classe], _name_of(item["id"], item["host"])
            ctx = _ctx(item, classe, name, mode, now, entries, events, jobs, deposited)
            verdict, raison = decide(item, ctx)
            _FLAGS["item_error"].discard(item["id"])
            _journal(item, classe, name, mode, verdict, raison, now, ctx)
            if raison == "redémarré il y a moins de 24 h, de nouveau en panne":
                _recidive(item["host"], name, now, maint_t)
            if verdict != "lancer" or mode != "préavis":
                with _mx:
                    _P["notices"].pop(item["id"], None)   # vigilance 2 : verdict changé, ou mode changé
            if verdict != "lancer" or mode == "ombre":
                continue
            if mode == "autonome":
                _deposit(item, name, classe, mode, now, deposited)
            else:
                _notice(item, name, classe, now, deposited)
        except Exception as ex:  # noqa — signalé une fois par élément, la boucle continue
            iid = item.get("id") if isinstance(item, dict) else None
            present.discard(iid)   # décision impossible : son préavis éventuel est retiré, jamais déposé à l'aveugle
            if isinstance(iid, str) and iid not in _FLAGS["item_error"]:
                _FLAGS["item_error"].add(iid)
                STATE.event("warn", "dashboard", "Pilote : élément de maintenance illisible", f"{type(ex).__name__} : élément ignoré.", "maint")
    _decisions_maj(majs, plan, entries, events, now, present)
    with _mx:   # vigilance 2 : élément disparu (conteneur redevenu sain) → préavis retiré ; mémoire du journal bornée aux présents
        for k, v in _P["notices"].items():
            if k not in present:
                _preavis_abandonne(v)   # préavis du soir parti pour un élément disparu (lot recomposé) : on le dit
        _P["notices"] = {k: v for k, v in _P["notices"].items() if k in present}
        _P["last"] = {k: v for k, v in _P["last"].items() if k in present}


# -------------------------------------------------------------------- boucle du soir de maj_images (§ 5.3, § 5.4)
_ACTIFS = ("planifié", "en cours")
_DATE_RX = re.compile(r"\d{4}-\d{2}-\d{2}")


def _local(t):
    """Date et heure locales (fuseau de maint) de l'instant `t`."""
    from datetime import datetime
    from . import maint
    return datetime.fromtimestamp(t, maint.TZ)


def _soiree(t):
    """Date locale "AAAA-MM-JJ" de la soirée à laquelle appartient l'instant `t` : avant MAJ_MORNING_H h, celle de la veille."""
    from datetime import timedelta
    d = _local(t)
    return (d.date() - timedelta(days=1 if d.hour < MAJ_MORNING_H else 0)).isoformat()


def _soiree_bornes(soiree):
    """(début, fin) de la soirée en epoch : de MAJ_FROM_H h ce jour-là au lendemain MAJ_MORNING_H h, heure locale de maint."""
    from datetime import date, datetime, timedelta
    from . import maint
    j = date.fromisoformat(soiree)
    lendemain = j + timedelta(days=1)
    return (datetime(j.year, j.month, j.day, MAJ_FROM_H, tzinfo=maint.TZ).timestamp(),
            datetime(lendemain.year, lendemain.month, lendemain.day, MAJ_MORNING_H, tzinfo=maint.TZ).timestamp())


def _hhmm(t):
    return _local(t).strftime("%H h %M")


def _start_in(item, t):
    """Vrai si `t` est le début (à 1 s près) d'un créneau proposé MAINTENANT pour l'élément (même règle que l'agenda, échec fermé :
    créneaux absents ou un créneau mal formé → faux)."""
    slots = item.get("slots") if isinstance(item, dict) else None
    if not _nombre(t) or not isinstance(slots, list) or not slots:
        return False
    if not all(isinstance(x, dict) and _nombre(x.get("start")) for x in slots):
        return False
    return any(abs(float(x["start"]) - t) <= 1 for x in slots)


def _free_night(soiree, key):
    """Soirée libérée si l'élément retenu est `key` et que rien n'a été déposé : nuit commune (nights), et élément d'ombre de même clé
    (ombres). Une soirée libérée l'est pour les deux classes de MAJ_CLASSES ; une soirée déposée ne l'est jamais. Appelé sous `_mx`."""
    night = _P["nights"].get(soiree)
    if isinstance(night, dict) and night.get("key") == key and night.get("deposited") is not True:
        del _P["nights"][soiree]
    par = _P["ombres"].get(soiree)
    if isinstance(par, dict):
        for c in [c for c, o in par.items() if isinstance(o, dict) and o.get("key") == key]:
            del par[c]
        if not par:
            del _P["ombres"][soiree]


def _prend_la_nuit(night, modes):
    """Vrai si l'écriture d'intention `night` prend la nuit commune (§ 5.4 du projet 3a) : déposée, de classe illisible (le doute), ou
    d'une classe qui peut déposer aujourd'hui (`modes[classe]`, mode effectif, autre que l'ombre ; classe absente de `modes` : le
    doute, prise). Une entrée non déposée d'une classe aujourd'hui en ombre (ancien pilot.json, mandat retiré) ne la prend pas."""
    if not isinstance(night, dict):
        return False
    if night.get("deposited") is True:
        return True
    c = _classe_nuit(night)
    return c == CLASSE_ILLISIBLE or modes.get(c) != "ombre"


def _retenue(soiree, classe, mode):
    """Élément du soir de `classe` (appelé sous `_mx`) : en ombre, son élément d'ombre ; sinon l'écriture d'intention de la nuit
    commune si elle est de cette classe. None sinon."""
    if mode == "ombre":
        par = _P["ombres"].get(soiree)
        o = par.get(classe) if isinstance(par, dict) else None
        return o if isinstance(o, dict) else None
    night = _P["nights"].get(soiree)
    return night if isinstance(night, dict) and _classe_nuit(night) == classe else None


def _oublier(soiree, classe, mode):
    """Retire l'élément du soir de `classe` (voir `_retenue`), jamais une soirée déposée. Appelé sous `_mx`."""
    if mode == "ombre":
        par = _P["ombres"].get(soiree)
        if isinstance(par, dict):
            par.pop(classe, None)
            if not par:
                del _P["ombres"][soiree]
        return
    night = _P["nights"].get(soiree)
    if isinstance(night, dict) and _classe_nuit(night) == classe and night.get("deposited") is not True:
        del _P["nights"][soiree]


def _preavis_abandonne(n):
    """Préavis du soir (classe de MAJ_CLASSES) retiré sans dépôt : s'il était parti (l'utilisateur a pu le lire), un message FIXE le
    dit — ni titre, ni version, ni commande, ni adresse —, une seule fois par préavis (marque `dit`). Rien pour un préavis jamais parti,
    rien en instance de test (`_say`). Pas appelé pour une opposition ni un arrêt d'urgence : c'est l'utilisateur qui l'a demandé."""
    with _mx:
        if not isinstance(n, dict) or n.get("classe") not in MAJ_CLASSES or n.get("sent_t") is None or n.get("dit"):
            return
        n["dit"] = True
    _say(CLASSES[n["classe"]]["abandon_txt"])


DOCKER_MOUNT = "/var/lib/docker"   # point de montage du disque Docker du NAS (docker.img), relevé par nas.py (`df`)


def _docker_nas(now):
    """(octets libres, âge du relevé en secondes) du disque Docker du NAS, lus dans le relevé lent (`nas_sched` : `df` et sa date `t`) :
    l'entrée unique dont le point de montage est DOCKER_MOUNT. Octets : entier exact ≥ 0 (pas un booléen ; un réel, même entier, donne
    None), sinon None ; âge : maintenant − `t`, ou None. Relevé absent, sans date, `df` illisible, aucune entrée (Docker en dossier) ou
    plusieurs : (None, None). La décision fait attendre sur None (jamais « lancer »). Ne lève jamais."""
    try:
        sched = STATE.get("slow", "nas_sched")
        if not isinstance(sched, dict) or not isinstance(sched.get("df"), list):
            return None, None
        t = _num(sched.get("t"))
        ent = [d for d in sched["df"] if isinstance(d, dict) and d.get("target") == DOCKER_MOUNT]
        if t is None or len(ent) != 1:
            return None, None
        v = ent[0].get("avail")
        # entier exact seulement (nas.py écrit int(...)) : un réel, même entier, est une anomalie → non relevé (échec fermé)
        libre = v if _entier(v) and v >= 0 else None   # booléen, réel, texte, NaN, négatif : non relevé
        return libre, now - t
    except Exception:  # noqa — relevé illisible : non relevé
        return None, None


def _ctx_maj(item, key, steps, mode, now, hour, lead, entries, events, soiree, classe="maj_images", modes=None):
    """Contexte de `decide` pour un élément d'une classe de MAJ_CLASSES (clés de `_contexte_maj`), mêmes faits que `_ctx` (fraîcheur,
    sauvegarde Appdata, parité). `hour` : heure locale de décision (celle de l'envoi du préavis s'il est parti) ; `lead` : marge exigée
    entre maintenant et le début du créneau pour qu'il soit utilisable (30 min, plus le préavis s'il reste à envoyer). `modes` : mode
    effectif de chaque classe de MAJ_CLASSES ce passage (None : aucun connu, toute soirée retenue non déposée compte comme prise).

    Nuit déjà prise (§ 5.4 du projet 3a) : écriture d'intention d'une autre clé qui prend la nuit (`_prend_la_nuit`), soirée déposée,
    ou créneau du pilote d'une classe de MAJ_CLASSES (ou de classe illisible) créé dans la soirée, même annulé. Classe en ombre : en
    plus, son propre élément d'ombre d'une autre clé (un élément par soir) ; l'élément d'ombre d'une classe n'est jamais lu pour
    l'autre (une classe en ombre ne bloque rien).
    Classe de `reconstruction` (maj_maison) : `docker_free`, `docker_age_s` (None sans relevé) et `worst_end_ok` (booléen strict, nombre
    d'étapes `build` de l'élément, au moins une par commande, créneau retenu pour la soirée s'il est à lui, sinon slots[0]) toujours
    posés. Tout doute penche vers « pas lancer »."""
    from . import actions as act_mod
    from . import maint
    from .config import is_retired
    spec = CLASSES[classe]
    modes = modes if isinstance(modes, dict) else {}
    host = item["host"]
    live = STATE.get("live", host) or {}
    t_live = _num(live.get("t")) if isinstance(live, dict) else None
    fresh = isinstance(live, dict) and bool(live) and not live.get("down") and t_live is not None and now - t_live < FRESH_S
    chain = next((c for c in _dict(STATE.get("derived", "backups")).get("chains") or [] if isinstance(c, dict) and c.get("id") == "appdata"), {})
    last = _num(chain.get("last_time"))
    parity = "inconnu"
    if isinstance(live, dict) and live.get("array"):
        try:
            parity = act_mod._parity_state(live.get("array"))[0]
        except Exception:  # noqa
            parity = "inconnu"
    cts = STATE.get("live", f"{host}_containers")
    cts = cts if isinstance(cts, list) else None
    t_cts = _num(STATE.get("live", f"{host}_containers_t"))
    health_fresh = t_cts is not None and 0 <= now - t_cts < HEALTH_FRESH_S
    cibles = maj_targets(steps, cts) if cts is not None and steps else None
    targets_ok = bool(fresh and health_fresh and cibles) and all(
        c.get("state") == "running" and isinstance(c.get("health"), str) and c["health"] != "unhealthy" for c in cibles)
    ids = set(item["actions"])
    debut, fin = _soiree_bornes(soiree)
    active = busy = taken = False
    for e in entries:
        if not isinstance(e, dict):   # entrée illisible : on suppose le NAS occupé
            busy = True
            continue
        acts = e.get("actions")
        acts = {a for a in acts if isinstance(a, str)} if isinstance(acts, list) else set()
        lui = e.get("item_id") == item["id"] or bool(acts & ids)
        if e.get("status") in _ACTIFS:
            if lui:
                active = True
            elif not isinstance(e.get("host"), str) or e["host"] == host:
                st_e = _num(e.get("start"))
                busy = busy or e.get("status") == "en cours" or st_e is None or st_e < fin
        m = e.get("mandate") if isinstance(e.get("mandate"), dict) else {}
        c_e = _classe_lue(m.get("classe") or ())
        if e.get("origin") == "pilote" and (c_e in MAJ_CLASSES or c_e == CLASSE_ILLISIBLE):
            t_ref = _num(e.get("created"))
            t_ref = t_ref if t_ref is not None else _num(e.get("start"))
            taken = taken or t_ref is None or debut <= t_ref < fin   # un dépôt de mise à jour cette nuit (même annulé depuis)
    with _mx:
        night = _P["nights"].get(soiree)
        taken = taken or (isinstance(night, dict) and (((night.get("key") != key or _classe_nuit(night) != classe)
                                                        and _prend_la_nuit(night, modes)) or night.get("deposited") is True))
        if mode == "ombre":   # un élément d'ombre par soir et par classe (jamais celui de l'autre classe)
            o = _retenue(soiree, classe, mode)
            taken = taken or (o is not None and o.get("key") != key)
        propre = _retenue(soiree, classe, mode)
        slot_retenu = propre.get("slot") if isinstance(propre, dict) and propre.get("key") == key and _nombre(propre.get("slot")) else None
        held = any(isinstance(_P["holds"].get(a), dict) and now - _P["holds"][a]["t"] < MAJ_HOLD_DAYS * DAY for a in ids)
        st = _P["items"].get(key) or {}
        sl = _P["sans_lancement"].get(key)
        nights_failed = sl["n"] if isinstance(sl, dict) and _entier(sl.get("n")) and sl["n"] >= 0 else 0
    textes = _textes(item.get("title")) + _textes(item.get("titles"))
    noms = [n for s in steps or [] for n in s["services"] + [os.path.basename(str(s.get("cwd") or "").rstrip("/"))]]
    retired = (any("retiré" in str(n) for n in item.get("notes") or []) or any(maint._RETIRED_RX.search(t) for t in textes)
               or any(is_retired(n) for n in noms if n))
    slot = night_slot(item, _local(now))
    if slot is not None and slot - now < lead:   # le dépôt ne pourrait plus se faire à temps : pas utilisable cette nuit
        slot = None
    ctx = {"now": now, "classe": classe, "mode": mode, "stopped": stopped(), "tripped": _tripped(class_state(classe)),
           "retired": bool(retired), "active_entry": active, "host_fresh": fresh, "mass": mass_episode(events, host, now),
           "held": held, "night_taken": bool(taken), "host_busy_night": busy, "targets_ok": targets_ok,
           "skip_until": st.get("skip_until", 0.0), "hour": hour, "slot": slot,
           "db_project": db_project(steps, cts) if cts is not None and steps else None,
           "nights_failed": nights_failed,   # nuits de suite sans lancement, comptées par les suites d'un créneau (_finished)
           "parity": parity, "backup_age_h": (now - last) / 3600 if last is not None else None,
           "cibles": sorted({c["name"] for c in cibles if isinstance(c.get("name"), str) and c["name"]}) if cibles else None}
    if spec["reconstruction"]:   # les trois clés toujours posées : une clé absente ferait « écarter », None fait « attendre »
        ctx["docker_free"], ctx["docker_age_s"] = _docker_nas(now)
        # durée au pire comptée par étape `build` (une commande peut en avoir plusieurs, chacune avec ses délais de l'agenda : 40 min
        # de build et 10 min d'up), jamais moins d'une par commande
        n_etapes = max(sum(1 for s in steps if s["kind"] == "build"), len({(s["aid"], s["idx"]) for s in steps})) if steps else 0
        vise = slot_retenu if slot_retenu is not None else slot
        ctx["worst_end_ok"] = worst_end_ok(vise, n_etapes, _local(now)) is True if vise is not None else False
    return ctx


def _deposit_maj(item, key, soiree, now, mode, annonce=None, classe="maj_images"):
    """Dépôt à l'heure annoncée de la soirée, par `agenda.approve(via="pilote", proposed=True)` seulement. Vérifié juste avant :
    mandat de la classe (`_may_deposit`), élément retenu = cette clé et pas encore déposé, heure annoncée toujours proposée, au moins
    MAJ_MIN_LEAD_S avant son début ; sinon préavis retiré et soirée libérée. L'agenda reçoit les actions de l'élément décidé et refuse
    si l'élément relu ne les a plus toutes, exactement. Écriture d'intention (`nights`, avec les actions) sur
    disque AVANT l'appel : si elle échoue, rien n'est déposé. Refus ou exception de l'agenda : un essai compté sous la clé.
    `annonce` : le préavis parti (mode préavis) ; s'il n'aboutit pas à un dépôt, `_preavis_abandonne` le dit."""
    depose = False
    try:
        depose = _deposit_maj_(item, key, soiree, now, mode, classe)
    finally:
        if annonce is not None and not depose:
            _preavis_abandonne(annonce)


def _deposit_maj_(item, key, soiree, now, mode, classe):
    """Corps de `_deposit_maj` → vrai si l'agenda a accepté le dépôt."""
    if not _may_deposit(classe, mode, now):
        return False
    abandon, sur_disque = False, False
    with _mx:
        night = _P["nights"].get(soiree)
        if not isinstance(night, dict) or night.get("key") != key or night.get("deposited") is True or _classe_nuit(night) != classe:
            return False
        t_slot = night.get("slot")
        if not _start_in(item, t_slot) or t_slot - _now() < MAJ_MIN_LEAD_S:   # heure relue : l'enquête d'un autre élément a pu durer
            _P["notices"].pop(key, None)
            del _P["nights"][soiree]
            abandon = True
        else:
            night["actions"] = list(item["actions"])
            sur_disque = _persist()
    if abandon:
        STATE.event("info", item["host"], f"Pilote : {CLASSES[classe]['objet']} non déposée",
                    "Heure annoncée plus proposée, ou moins de 30 min avant le créneau : rien n'est déposé, la décision repart de zéro.", "maint")
        return False
    if not sur_disque:   # l'écriture d'intention doit précéder le dépôt
        return False
    try:
        # actions de l'élément décidé : l'agenda refuse si l'élément relu sous ce même identifiant n'a plus le même contenu
        r = _agenda().approve(item["id"], start=t_slot, via="pilote", proposed=True, actions=list(item["actions"]))
    except Exception:  # noqa
        r = {"ok": False}
    if isinstance(r, dict) and r.get("ok"):
        with _mx:
            n = _P["nights"].get(soiree)
            if isinstance(n, dict) and n.get("key") == key:
                n["deposited"] = True
            _persist()
        return True
    _try_failed(key, item["host"], "", "dépôt refusé par l'agenda", now, quoi=CLASSES[classe]["quoi"])
    return False


def _notice_maj(item, key, soiree, now, in_range, classe="maj_images"):
    """Mode préavis d'une classe de MAJ_CLASSES : préavis créé seulement dans la plage 20 h – 23 h, s'il peut encore aboutir (heure
    annoncée à plus de preavis_s + MAJ_MIN_LEAD_S) ; un préavis pas encore parti qui ne peut plus aboutir est retiré ; dépôt quand
    preavis_s s'est écoulé depuis l'envoi réel, pour l'heure annoncée dans le préavis."""
    preavis = CLASSES[classe]["preavis_s"]
    with _mx:
        night = _P["nights"].get(soiree)
        if not isinstance(night, dict) or night.get("key") != key:
            return
        t_slot = night.get("slot")
        n = _P["notices"].get(key)
        if n is None:
            if (in_range and _nombre(t_slot) and t_slot - now >= preavis + MAJ_MIN_LEAD_S and _may_deposit(classe, "préavis", now)
                    and (_P["items"].get(key) or {}).get("skip_until", 0) <= now):
                _P["notices"][key] = {"tok": secrets.token_hex(4), "created": now, "sent_t": None, "classe": classe, "host": item["host"],
                                      "name": "", "title": str(item.get("title") or "")[:200], "slot": t_slot}
            return
        if n.get("slot") != t_slot:   # le préavis n'annonce pas l'heure retenue : retiré, la décision repart de zéro
            del _P["notices"][key]
            _free_night(soiree, key)
            _preavis_abandonne(n)
            return
        sent = n.get("sent_t")
        if sent is None:
            if not in_range or t_slot - now < preavis + MAJ_MIN_LEAD_S:   # ne partira plus, ou ne pourrait plus aboutir
                del _P["notices"][key]
                _free_night(soiree, key)
            return
        if now - sent < preavis:
            return
        del _P["notices"][key]   # retiré avant le dépôt : une opposition qui arrive après trouve « trop tard »
    _deposit_maj(item, key, soiree, now, "préavis", annonce=n, classe=classe)


def _maj_item(item, key, plan, entries, events, now, soiree, in_range, mode, classe="maj_images", modes=None):
    """Un élément d'une classe de MAJ_CLASSES, dans un passage de la boucle (voir `_decisions_maj`). `modes` : mode effectif de chaque
    classe ce passage (nuit commune, § 5.4 du projet 3a). Le premier « lancer » de la soirée est retenu : dans la nuit commune
    (`nights`, avec sa classe) si la classe peut déposer et que la nuit n'est pas prise, dans `ombres` si elle est en ombre."""
    modes = modes if isinstance(modes, dict) else {classe: mode}
    spec = CLASSES[classe]
    with _mx:
        n = _P["notices"].get(key)
        sent = n.get("sent_t") if isinstance(n, dict) else None
    if not in_range and sent is None:   # hors plage : rien n'est décidé ni écrit ; un préavis pas encore parti ne partira plus
        with _mx:
            if n is not None:
                del _P["notices"][key]
                _free_night(soiree, key)
            _P["last"].pop(key, None)   # la soirée suivante aura sa ligne de journal
        return
    steps = item_steps(item, plan)
    hour = _local(sent).hour if sent is not None else _local(now).hour   # préavis parti : décision à l'heure de l'envoi (après 23 h)
    lead = MAJ_MIN_LEAD_S + (spec["preavis_s"] if mode == "préavis" and sent is None else 0)
    ctx = _ctx_maj(item, key, steps, mode, now, hour, lead, entries, events, soiree, classe, modes)
    verdict, raison = decide(item, ctx)
    with _mx:
        night = _retenue(soiree, classe, mode)
        retenu = isinstance(night, dict) and night.get("key") == key and _nombre(night.get("slot"))
    if verdict == "lancer":   # créneau affiché : celui retenu pour la soirée s'il est à cet élément, sinon slots[0] du moment
        raison = f"{raison}, créneau de {_hhmm(night['slot'] if retenu else ctx['slot'])}"
    if in_range:
        _journal(item, classe, "", mode, verdict, raison, now, ctx, cle=key)
    with _mx:
        if mode != "préavis":
            retire = _P["notices"].pop(key, None)
            if mode == "ombre":   # mandat retiré ou classe disjonctée : l'annonce ne sera pas suivie (autonome : le dépôt suit)
                _preavis_abandonne(retire)
        if verdict != "lancer":
            # « attendre » passager (relevé, santé, sauvegarde, parité, panne de masse, NAS occupé) : rien ce passage, mais soirée et
            # préavis gardés (§ 5.3 : pas de changement d'avis à chaque passage). Retirés seulement sur « écarter », opposition ou
            # report (après un dépôt refusé : la nuit ne reste pas bloquée), arrêt d'urgence, plus de créneau utilisable, heure
            # retenue plus proposée — ou si l'échéance du préavis est arrivée sans « lancer » (abandon, jamais de dépôt différé).
            n = _P["notices"].get(key)
            echu = isinstance(n, dict) and n.get("sent_t") is not None and now - n["sent_t"] >= spec["preavis_s"]
            preavis = spec["preavis_s"]
            libere = (verdict == "écarter" or ctx["stopped"] or ctx["skip_until"] > now or ctx["slot"] is None
                      or (retenu and not _start_in(item, night["slot"]))
                      # préavis pas encore parti qui ne peut plus aboutir (heure retenue trop proche)
                      or (retenu and isinstance(n, dict) and sent is None and night["slot"] - now < preavis + MAJ_MIN_LEAD_S))
            if libere or echu:
                _preavis_abandonne(_P["notices"].pop(key, None))
                if not ctx["active_entry"]:   # créneau déposé encore actif : la soirée garde son écriture d'intention
                    _free_night(soiree, key)
            return
        night = _retenue(soiree, classe, mode)
        if night is None:   # premier « lancer » de la soirée pour cette classe, dans l'ordre du plan : retenu pour la nuit
            if mode != "ombre" and _prend_la_nuit(_P["nights"].get(soiree), modes):
                return   # nuit commune prise par l'autre classe (decide l'a vu) : jamais délogée
            entree = {"key": key, "actions": list(item["actions"]), "slot": ctx["slot"], "deposited": False,
                      "title": str(item.get("title") or "")[:TITRE_MAX], "classe": classe}
            if ctx.get("cibles"):   # conteneurs concernés, pour la cohabitation avec redemarrage (§ 5.7)
                entree["names"] = list(ctx["cibles"])
            if mode == "ombre":   # une classe en ombre ne prend jamais la nuit commune : son élément du soir est tenu à part
                _P["ombres"].setdefault(soiree, {})[classe] = entree
            else:
                _P["nights"][soiree] = entree
        elif night.get("key") != key or night.get("deposited") is True:
            return   # decide l'a déjà vu (night_taken) : jamais atteint
        elif not _start_in(item, night.get("slot")):   # heure retenue plus proposée : préavis retiré, la décision repart de zéro
            _preavis_abandonne(_P["notices"].pop(key, None))
            _oublier(soiree, classe, mode)
            return
    if mode == "autonome":
        _deposit_maj(item, key, soiree, now, mode, classe=classe)
    elif mode == "préavis":
        _notice_maj(item, key, soiree, now, in_range, classe=classe)


def _decisions_maj(items, plan, entries, events, now, present):
    """Boucle du soir des classes de MAJ_CLASSES (§ 5.3, § 5.4 ; projet 3a, § 5.4 : nuit partagée). `items` : [(classe, élément)].
    De MAJ_FROM_H h à MAJ_TO_H h (heure locale de maint), chaque élément reçoit une décision ; classes dans l'ordre de MAJ_CLASSES
    (maj_images, puis maj_maison), éléments dans l'ordre du plan. Un seul dépôt par nuit, toutes classes confondues : le premier
    « lancer » d'une classe qui peut déposer (préavis ou autonome) retient la nuit commune (`nights`), les autres attendent ; aucune
    classe ne déloge une soirée retenue par l'autre. Une classe en ombre tient son élément du soir à part (`ombres`), journal seulement,
    sans effet sur l'autre classe. Autonome : dépôt dès la décision, à l'heure annoncée. Préavis : annonce, puis dépôt preavis_s après
    l'envoi réel, en redemandant `decide` avec l'heure d'envoi et tout le reste frais. Hors plage : ni décision ni ligne de journal ;
    un préavis déjà parti suit sa règle de délai. Tout ce qui est mémorisé l'est sous item_key(item)."""
    par_classe = {c: {} for c in MAJ_CLASSES}
    for classe, item in items:
        k = item_key(item)
        if k and classe in par_classe and not any(k in v for v in par_classe.values()):
            par_classe[classe][k] = item
    keys = {k for v in par_classe.values() for k in v}
    present.update(keys)
    try:
        soiree = _soiree(now)
        in_range = MAJ_FROM_H <= _local(now).hour < MAJ_TO_H
        with _mx:   # élément retenu disparu du plan (contenu du lot changé…) : soirée libérée s'il n'a rien déposé
            night = _P["nights"].get(soiree)
            if isinstance(night, dict) and night.get("key") not in keys:
                _free_night(soiree, night.get("key"))
            par = _P["ombres"].get(soiree)
            for o in list(par.values()) if isinstance(par, dict) else []:
                if isinstance(o, dict) and o.get("key") not in keys:
                    _free_night(soiree, o.get("key"))
        modes = {c: effective_mode(c, now) for c in MAJ_CLASSES} if keys else {c: "ombre" for c in MAJ_CLASSES}
    except Exception as ex:  # noqa — rien n'est décidé ce passage ; les préavis des classes sont retirés (filtrage final), jamais
        present.difference_update(keys)   # déposés à l'aveugle, et le reste du passage (nettoyage, alertes) se fait
        if "maj_images:passage" not in _FLAGS["item_error"]:
            _FLAGS["item_error"].add("maj_images:passage")
            STATE.event("warn", "dashboard", "Pilote : mises à jour non décidées", f"{type(ex).__name__} : aucune décision ce passage.", "maint")
        return
    _FLAGS["item_error"].discard("maj_images:passage")
    for classe in MAJ_CLASSES:
        for k, item in par_classe[classe].items():
            try:
                _maj_item(item, k, plan, entries, events, now, soiree, in_range, modes[classe], classe, modes)
                _FLAGS["item_error"].discard(k)
            except Exception as ex:  # noqa — signalé une fois par élément ; son préavis est retiré, jamais déposé à l'aveugle
                present.discard(k)
                with _mx:
                    _free_night(soiree, k)
                if k not in _FLAGS["item_error"]:
                    _FLAGS["item_error"].add(k)
                    STATE.event("warn", "dashboard", "Pilote : élément de maintenance illisible", f"{type(ex).__name__} : élément ignoré.", "maint")


# -------------------------------------------------------------------- règles 6 et 7 : alertes envoyées une fois
def _recidive(host, name, now, maint_t):
    """Règle 6 : « de nouveau en panne », une fois par conteneur et par 24 h, et seulement sur un plan calculé après le redémarrage."""
    key = f"recidive:{host}:{name}"
    with _mx:
        dernier = max((a for a in _P["acted"] if a["host"] == host and a["name"] == name and _compte_pour(a, "redemarrage")),
                      key=lambda a: a["t"], default=None)
        if _num(maint_t) is None or dernier is None or maint_t <= dernier["t"] or now - (_P["alerts"].get(key) or -1e18) < DAY:
            return
        _P["alerts"][key] = now
    if dernier.get("uncertain"):   # action interrompue ou non confirmée : on ne prétend pas qu'il a été redémarré
        quoi = f"une action du pilote sur {_label(name)} s'est terminée sans confirmation il y a moins de 24 h, et il est en panne"
    else:
        quoi = f"{_label(name)} a été redémarré il y a moins de 24 h et il est de nouveau en panne"
    STATE.event("warn", host, f"Pilote : {_label(name)} en panne après une action du pilote", f"{quoi[0].upper()}{quoi[1:]} : "
                "le pilote n'agit plus sur lui, à examiner.", "maint")
    _say(f"Pilote : {quoi}. Le pilote n'y touche plus : à examiner dans l'app.")


def _boucles(entries, jobs, now):
    """Enquête seule sur chaque boucle de redémarrages du NAS (`watch.restart_loops`) : au plus une par conteneur et par ENQUETE_GAP_S,
    rangée dans `_P["enquetes"]` (30 dernières). Aucune décision, aucun dépôt, aucun message : une boucle n'est jamais traitée par le pilote."""
    from . import watch
    events = [e for e in STATE.recent_events(3000) if isinstance(e, dict) and e.get("host") == "nas"]
    for name, n, t0, t1 in watch.restart_loops(events, now):
        try:
            if not isinstance(name, str) or not _NOM_RX.fullmatch(name):
                continue
            with _mx:
                if any(e["host"] == "nas" and e["name"] == name and now - e["t"] < ENQUETE_GAP_S for e in _P["enquetes"]):
                    continue
            item = {"id": f"restart:nas:{name}", "host": "nas", "title": f"Boucle de redémarrages de {name}", "image": "", "notes": []}
            try:
                ctx = _ctx(item, "redemarrage", name, effective_mode("redemarrage", now), now, entries, events, jobs)
            except Exception:  # noqa — contexte illisible : l'enquête se fait sans
                ctx = {}
            enq = _enquete("nas", name, now, ctx)
            if enq is None:
                continue
            hm = lambda t: time.strftime("%H:%M", time.localtime(t))   # noqa: E731
            enq["contexte"].insert(0, f"{n} arrêts ou redémarrages entre {hm(t0)} et {hm(t1)}")
            with _mx:
                _P["enquetes"] = (_P["enquetes"] + [enq])[-ENQUETES_MAX:]
        except Exception:  # noqa — une boucle illisible ne bloque pas les autres
            continue


def _alerts(now):
    """Règle 7 (vigilance 4) : mandat devenu invalide alors que le mode enregistré n'est pas l'ombre → une alerte tant que ça dure."""
    for classe, spec in CLASSES.items():
        st = class_state(classe)
        ok, why = mandate_ok(classe, None, now)
        key = f"mandat:{classe}"
        if st["mode"] != "ombre" and not ok:
            with _mx:
                if key in _P["alerts"]:
                    continue
                _P["alerts"][key] = now
            STATE.event("warn", "dashboard", f"Pilote : mandat invalide ({spec['label']})",
                        f"{why} : la classe se comporte en ombre. Re-signer dans l'app pour reprendre.", "maint")
            _say(f"Pilote : le mandat « {spec['label']} » n'est plus valide ({why}). La classe se comporte en ombre : re-signer dans l'app.")
        else:
            with _mx:
                _P["alerts"].pop(key, None)


def _prune(now):
    with _mx:
        _P["acted"] = [a for a in _P["acted"] if now - a["t"] < 2 * DAY]
        _P["seen"] = {k: t for k, t in _P["seen"].items() if now - t < KEEP_SEEN_S}
        _P["alerts"] = {k: t for k, t in _P["alerts"].items() if k.startswith("mandat:") or now - t < 2 * DAY}
        _P["msgs"] = [m for m in _P["msgs"] if now - m["t"] < MSGS_KEEP_S][-MSGS_MAX:]
        for k in [k for k, v in _P["items"].items() if v["skip_until"] <= now and not any(now - t < DAY for t in v["tries"])]:
            del _P["items"][k]
        try:   # soirées des classes de mise à jour (nuit commune et éléments d'ombre) : 7 jours gardées
            from datetime import timedelta
            limite = (_local(now).date() - timedelta(days=7)).isoformat()
        except Exception:  # noqa
            limite = None
        if limite:
            _P["nights"] = {k: v for k, v in _P["nights"].items() if _DATE_RX.fullmatch(k) and k >= limite}
            _P["ombres"] = {k: v for k, v in _P["ombres"].items() if _DATE_RX.fullmatch(k) and k >= limite}
        _P["holds"] = {k: h for k, h in _P["holds"].items() if now - h["t"] < MAJ_HOLD_DAYS * DAY}   # retenues échues : oubliées
        _P["sans_lancement"] = {k: x for k, x in _P["sans_lancement"].items() if now - x["t"] < MAJ_HOLD_DAYS * DAY}


def run():
    """Boucle (60 s) : créneaux finis, décisions et journal, préavis, alertes, publication. Ne lève jamais ; dans le doute, ne fait rien.
    pilot.json illisible au passage précédent : relu ici, à chaque passage, jusqu'à une lecture réussie."""
    with _mx:
        if _FLAGS["lecture_echouee"]:
            _P["loaded"] = False
    _load()
    now = _now()
    _FLAGS["loki_muet"] = False
    try:
        before = json.dumps({k: _P[k] for k in _LOOP}, sort_keys=True, ensure_ascii=False)
        if stopped():   # arrêt posé en ligne de commande (touch) : mêmes effets que le bouton, au passage suivant
            with _mx:
                _P["notices"] = {}
            try:
                _agenda().cancel_pilot("arrêt d'urgence")
            except Exception:  # noqa — l'agenda relit de toute façon l'arrêt avant de lancer
                pass
        entries = None
        try:
            got = _agenda().all_entries()   # sans la borne de 40 de public() (M10)
            entries = got if isinstance(got, list) else None
        except Exception:  # noqa
            entries = None
        if entries is not None:   # agenda illisible : rien n'est décidé ce passage (créneau actif inconnu)
            _finished(entries, now)
            maint = STATE.get("slow", "maint")
            if isinstance(maint, dict) and isinstance(maint.get("items"), list):   # plan pas encore calculé : on attend
                _decisions(maint["items"], _dict(maint.get("jobs")), entries, now, maint.get("t"))
        try:
            m2 = STATE.get("slow", "maint")
            _boucles(entries or [], _dict(m2.get("jobs")) if isinstance(m2, dict) else {}, now)
        except Exception:  # noqa — l'enquête de boucle ne doit jamais empêcher la suite du passage
            pass
        _alerts(now)
        _prune(now)
        if json.dumps({k: _P[k] for k in _LOOP}, sort_keys=True, ensure_ascii=False) != before:
            _persist()
    except Exception as ex:  # noqa
        STATE.event("warn", "dashboard", "Pilote : passage interrompu", f"{type(ex).__name__} : aucun dépôt ce passage.", "maint")
    try:
        STATE.set("derived", "pilot", public())
    except Exception:  # noqa
        pass


# -------------------------------------------------------------------- préavis, opposition, arrêt d'urgence
def pending_notices():
    """Préavis à envoyer : [{"item_id", "tok", "title", "host", "at"}] ; `at` = heure prévue du dépôt s'il part maintenant.
    Classes de MAJ_CLASSES (maj_images, maj_maison) : en plus `classe` et `slot` (heure annoncée du créneau), `item_id` = item_key(item),
    `at` = maintenant + preavis_s de la classe ; rendus seulement de 20 h à 23 h (un préavis du soir ne part jamais hors de la plage)."""
    _load()
    if _staging():
        return []
    now = _now()
    soir = MAJ_FROM_H <= _local(now).hour < MAJ_TO_H
    out = []
    with _mx:
        for k, n in _P["notices"].items():
            if n.get("sent_t") is not None:
                continue
            if n.get("classe") in MAJ_CLASSES:
                if soir:
                    out.append({"item_id": k, "tok": n["tok"], "title": n["title"], "host": n["host"], "classe": n["classe"],
                                "at": now + CLASSES[n["classe"]]["preavis_s"], "slot": n["slot"]})
            else:
                out.append({"item_id": k, "tok": n["tok"], "title": n["title"], "host": n["host"], "at": now + PREAVIS_S})
    return out


def notice_sent(item_id, now):
    """Le préavis est parti : le délai de préavis de sa classe court à partir d'ici. Un préavis du soir (MAJ_CLASSES) enregistré
    hors de la plage 20 h – 23 h est refusé : retiré, soirée libérée, un événement et un message le disent. `now` est ignoré
    (gardé pour l'interface) : l'heure est celle du pilote, pour qu'aucun appelant ne puisse raccourcir le délai."""
    _load()
    trop_tard = False
    with _mx:
        n = _P["notices"].get(item_id)
        if n is None or n.get("sent_t") is not None:
            return
        t = _now()
        if n.get("classe") in MAJ_CLASSES and not MAJ_FROM_H <= _local(t).hour < MAJ_TO_H:
            # préavis du soir parti hors de la plage : non compté, retiré, et on le dit (le message a pu être lu)
            del _P["notices"][item_id]
            _free_night(_soiree(t), item_id)
            trop_tard = True
        else:
            n["sent_t"] = t
        _persist()
    if trop_tard:
        objet = CLASSES[n["classe"]]["objet"]   # classe de MAJ_CLASSES : seul cas où trop_tard est vrai
        STATE.event("warn", n["host"], f"Pilote : préavis de {objet} envoyé trop tard",
                    f"Envoyé après {MAJ_TO_H} h : non compté, rien ne sera déposé cette nuit pour « {n['title']} ».", "maint")
        _say(f"Pilote : le préavis de {objet} de ce soir est parti trop tard. Rien ne sera planifié cette nuit ; "
             "le pilote reprendra demain soir.")
        _persist()


def oppose(tok):
    """Opposition à un préavis : retiré, et l'élément n'est plus repris pendant `oppose_s` de sa classe (24 h pour un redémarrage,
    7 jours pour une mise à jour). Une opposition après le dépôt est trop tard."""
    _load()
    now = _now()
    with _mx:
        ok_tok = isinstance(tok, str) and re.fullmatch(r"[0-9a-f]{8}", tok)
        k = next((k for k, n in _P["notices"].items() if ok_tok and hmac.compare_digest(n["tok"], tok)), None)
        if k is None:
            return {"ok": False, "error": "Préavis introuvable : déjà déposé, retiré, expiré ou remplacé par un nouveau préavis."}
        n = _P["notices"].pop(k)
        duree = CLASSES.get(n.get("classe"), {}).get("oppose_s", OPPOSE_S)
        st = _item_state(k)
        st["skip_until"] = max(st["skip_until"], now + duree)
        if n.get("classe") in MAJ_CLASSES:   # M5 : la soirée est libérée tout de suite, pour les deux classes, même hors plage
            # (jamais une soirée déposée)
            _free_night(_soiree(now), k)
        _persist()   # en cas d'échec, l'opposition tient en mémoire (le côté prudent)
    texte = f"{duree // DAY} jours" if duree >= 2 * DAY and duree % DAY == 0 else f"{duree // 3600} h"
    STATE.event("info", n["host"], f"Pilote : opposition à « {n['title']} »", f"Élément ignoré par le pilote pendant {texte}.", "maint")
    return {"ok": True, "title": n["title"], "classe": n.get("classe")}


def disagree(decision_id, undo=False):
    """« Pas d'accord » sur une décision d'ombre « lancer » du journal (bloque 14 jours la première signature de la classe de cette
    décision, relue dans sa ligne de journal), ou retrait avec undo."""
    _load()
    if _FLAGS["lecture_echouee"]:
        return {"ok": False, "error": LECTURE_KO}
    did = str(decision_id or "")[:40]
    with _mx:
        if undo:
            _P["disagree"].pop(did, None)
            return {"ok": True} if _save() else {"ok": False, "error": "Écriture de pilot.json impossible."}
    ligne = next((d for d in _read_journal() if d.get("id") == did and d.get("mode") == "ombre" and d.get("verdict") == "lancer"), None)
    if ligne is None:
        return {"ok": False, "error": "Décision introuvable, ou ce n'est pas une décision d'ombre « aurait lancé »."}
    classe = _classe_lue(ligne.get("classe") or ())   # classe absente ou illisible : comptée pour toutes (comme avant, globale)
    with _mx:
        _P["disagree"][did] = {"t": _now(), "classe": classe}
        if not _save():
            return {"ok": False, "error": "Écriture de pilot.json impossible."}
    return {"ok": True}


def stop(origin):
    """Arrêt d'urgence, sans phrase secrète : arrêt en mémoire (immédiat, jusqu'au resume), crée STOP_FILE (droits 600) et annule les
    créneaux du pilote encore planifiés. Si le fichier ne peut pas être créé : arrêté quand même pour cette exécution du serveur,
    créneaux annulés, ok False (un redémarrage du serveur lèverait l'arrêt)."""
    _STOP["mem"] = True   # d'abord : quoi qu'il arrive ensuite, le pilote ne décide ni ne dépose plus
    _load()
    origin = re.sub(r"[^\w .:-]", "", str(origin or ""))[:40] or "inconnu"
    err = None
    try:
        os.makedirs(os.path.dirname(STOP_FILE), mode=0o700, exist_ok=True)
        fd = os.open(STOP_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(f"arrêt d'urgence ({origin}) le {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        os.chmod(STOP_FILE, 0o600)
    except OSError as ex:
        err = (f"Fichier d'arrêt d'urgence impossible à créer ({type(ex).__name__}) : pilote arrêté et créneaux annulés pour cette exécution "
               "du serveur seulement, un redémarrage du serveur lèverait l'arrêt. ")
        if _FLAGS["lecture_echouee"]:   # « Repasser en ombre » serait refusé : pilot.json ne peut pas être réécrit
            err += ("pilot.json est illisible : le mandat ne peut pas être retiré depuis l'app tant qu'il ne l'est pas. Répare pilot.json "
                    "ou libère la place qui manque, puis repasse en ombre.")
        else:
            err += "Retire aussi le mandat : « Repasser en ombre »."
    with _mx:
        _P["notices"] = {}
        # M5 : soirées retenues mais pas déposées libérées (plus de « Cette nuit ») ; une soirée déposée garde son écriture d'intention
        _P["nights"] = {d: v for d, v in _P["nights"].items() if not isinstance(v, dict) or v.get("deposited") is True}
        _P["ombres"] = {}   # éléments du soir des classes en ombre : jamais déposés, tous libérés
        _persist()
    try:
        n = _agenda().cancel_pilot(f"arrêt d'urgence ({origin})")
    except Exception:  # noqa
        n = 0
    STATE.event("crit" if err else "warn", "dashboard", "Pilote : arrêt d'urgence", err or f"Demandé depuis {origin} ; {n} créneau(x) annulé(s).", "maint")
    return {"ok": False, "error": err, "cancelled": n} if err else {"ok": True, "cancelled": n}


def release_hold(action_id):
    """Lève la retenue d'une action (carte du pilote), sans phrase secrète : cela ne lance rien, il faut encore un mandat valide, et
    la classe disjonctée reste disjonctée. Seul l'identifiant d'action est lu, et il doit nommer une retenue existante. Refusé tant
    que pilot.json n'a pas pu être relu ; écriture impossible : la retenue reste (ok False)."""
    _load()
    if not isinstance(action_id, str) or not action_id:
        return {"ok": False, "error": "Retenue introuvable."}
    if _FLAGS["lecture_echouee"]:
        return {"ok": False, "error": LECTURE_KO}
    with _mx:
        h = _P["holds"].get(action_id)
        if not isinstance(h, dict):
            return {"ok": False, "error": "Retenue introuvable : déjà levée ou expirée."}
        del _P["holds"][action_id]
        if not _save():   # une levée qui n'est pas sur disque n'existe pas : la retenue reste (le côté prudent)
            _P["holds"][action_id] = h
            return {"ok": False, "error": "Écriture de pilot.json impossible : retenue gardée."}
    STATE.event("info", "dashboard", "Pilote : retenue levée", f"« {h['titre'] or 'mise à jour'} » redevient candidate (mandat toujours exigé).",
                "maint")
    return {"ok": True}


def resume(pin, ip=""):
    """Lève l'arrêt d'urgence : phrase secrète (mêmes verrous que remedy), jamais par Telegram. Refusé tant que pilot.json n'a pas pu
    être relu : le pilote reste arrêté (le côté prudent)."""
    _load()
    if _FLAGS["lecture_echouee"]:
        return {"ok": False, "error": LECTURE_KO, "pin": False}
    ok, msg = remedy.verify_pin(pin, ip)
    if not ok:
        return {"ok": False, "error": msg, "pin": True}
    try:
        os.remove(STOP_FILE)
    except FileNotFoundError:
        pass
    except OSError as ex:
        return {"ok": False, "error": f"Fichier d'arrêt d'urgence impossible à supprimer ({type(ex).__name__}) : le pilote reste arrêté.",
                "pin": False}
    _STOP["mem"] = False
    STATE.event("info", "dashboard", "Pilote : arrêt d'urgence levé", f"Depuis {ip or 'le dashboard'}.", "maint")
    return {"ok": True}


# -------------------------------------------------------------------- lecture : journal, état public
def _read_journal():
    try:
        with open(JOURNAL, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-2000:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("id"), str):
            out.append(d)
    return out


def decisions(n=40):
    """Dernières lignes du journal des décisions, la plus récente d'abord ; une ligne illisible est ignorée."""
    return list(reversed(_read_journal()[-max(0, int(n)):])) if n else []


def _runs():
    """Créneaux déposés par le pilote, relus dans l'agenda (le plus tardif d'abord, 40 au plus) : seule source de « lancé », « fait »,
    « échec », « à confirmer » ; le journal ne dit que des décisions. None si l'agenda n'a pas pu être lu (état à confirmer)."""
    try:
        got = _agenda().all_entries()
        if not isinstance(got, list):
            return None
    except Exception:  # noqa
        return None
    out = []
    for e in got:
        if not isinstance(e, dict) or e.get("origin") != "pilote":
            continue
        res = e.get("result") if isinstance(e.get("result"), dict) else {}
        out.append({"id": str(e.get("id") or ""), "item_id": str(e.get("item_id") or ""), "title": str(e.get("title") or "")[:200],
                    "host": str(e.get("host") or ""), "start": _num(e.get("start")), "status": str(e.get("status") or ""),
                    "launched": res.get("launched") is True, "finished": _num(res.get("finished")),
                    "classe": _classe_lue((e.get("mandate") or {}).get("classe") or ()) if isinstance(e.get("mandate"), dict) else "",
                    "done": res.get("done"), "total": res.get("total"), "undo": res.get("undo")})   # résultat relu tel quel : l'appelant le valide
    return out[:40]


def public():
    """État lisible par l'app (GET /api/pilot) : classes, décisions (journal : ce que le pilote a décidé), créneaux du pilote relus dans
    l'agenda (`runs` : ce qui a réellement été lancé), enquêtes (tâche 5), préavis en cours."""
    _load()
    now = _now()
    classes = []
    for classe, spec in CLASSES.items():
        st = class_state(classe)
        mok = manual_ok_count(classe, now)
        with _mx:
            dis = _disagreements(now, classe)
            budget = {h: len([a for a in _P["acted"] if a["host"] == h and now - a["t"] < DAY and _compte_pour(a, classe)]) for h in spec["hosts"]}
        eff = effective_mode(classe, now)
        classes.append({"id": classe, "label": spec["label"], "mode": st["mode"], "effective": eff,
                        "mandate_expires": (st.get("mandate") or {}).get("expires") if isinstance(st.get("mandate"), dict) else None,
                        "tripped_at": st["tripped_at"], "shadow_since": st["shadow_since"], "mode_since": st["mode_since"],
                        "can": {m: list(can_sign(st, m, now, mok, dis)) for m in ("préavis", "autonome")},
                        "manual_ok": mok, "budget": budget})
        if classe in MAJ_CLASSES:   # élément retenu pour la soirée en cours (§ 5.10), ou None : la nuit commune si elle est à cette
            with _mx:              # classe (déposée, ou classe hors ombre), sinon, en ombre, son élément d'ombre
                s = _soiree(now)
                n = _P["nights"].get(s)
                if not (isinstance(n, dict) and _classe_nuit(n) == classe and (n.get("deposited") is True or eff != "ombre")):
                    n = (_P["ombres"].get(s) or {}).get(classe) if eff == "ombre" else None
            classes[-1]["tonight"] = ({"title": str(n.get("title") or ""), "slot": _num(n.get("slot")), "deposited": n.get("deposited") is True}
                                      if isinstance(n, dict) else None)
    with _mx:
        enquetes = [dict(e) for e in reversed(_P["enquetes"])]   # la plus récente d'abord
        notices = [{"item_id": k, "title": n["title"], "host": n["host"], "sent": n["sent_t"] is not None,
                    "at": (n["sent_t"] + CLASSES.get(n.get("classe"), {}).get("preavis_s", PREAVIS_S)) if n["sent_t"] is not None else None}
                   for k, n in _P["notices"].items()]
        holds = [{"action": a, "titre": h["titre"], "until": h["t"] + MAJ_HOLD_DAYS * DAY}   # retenues en cours (§ 5.7), les plus récentes d'abord
                 for a, h in sorted(_P["holds"].items(), key=lambda kv: kv[1]["t"], reverse=True) if now - h["t"] < MAJ_HOLD_DAYS * DAY]
    return {"stopped": stopped(), "staging": _staging(), "classes": classes, "decisions": decisions(), "enquetes": enquetes, "notices": notices,
            "runs": _runs(), "holds": holds}
