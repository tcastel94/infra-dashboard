"""Jours rouges Tempo : distinguer un arrêt prévu d'une panne, en croisant les machines muettes avec tempo-pi. Lecture seule.

tempo-pi (toujours allumé) éteint le NAS, clawhost et le PC à 05:30 les jours rouges et les rallume à 22:00. Sa page web donne
déjà tout ce qu'il faut : GET /api/status → couleur du jour, annulation, appareils qu'il a lui-même éteints, rallumage fait ou non.
Un seul GET, sur l'adresse fixe URL ; aucune route d'action de tempo-pi n'est appelée.

Verdict sur une machine muette (`juger`, fonction pure) :
  prevu        tempo-pi l'a éteinte et le rallumage n'est pas encore dû : une information, pas une alerte
  retard       tempo-pi l'a éteinte, mais elle n'est pas revenue après le rallumage : alerte
  imprevu      tempo-pi répond et ne l'a pas éteinte (jour bleu ou blanc, extinction annulée…) : alerte
  a_confirmer  tempo-pi ne répond pas, ou son relevé est trop vieux : alerte, jamais « normal » par défaut

`indisponible(hôte)` répond à une autre question : peut-on encore croire les constats qui dépendent de cette machine ? Non si elle
est muette, si l'array du NAS est arrêté, ou si elle est revenue depuis moins de RETOUR_S (le temps que tout soit relu).

Réglage, seulement si la page de tempo-pi a un mot de passe (hors dépôt, mode 600) :
  ~/.config/infradash/tempo.json   {"user": "…", "password": "…"}
Intégration : loop("tempo", 120, tempo.run) ; état publié dans STATE slow.tempo, verdicts dans derived.tempo (`publier`).
"""
import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from .config import WIDGET_IPS
from .state import STATE
from .util import TZ

URL = os.environ.get("INFRADASH_TEMPO_URL", f"http://{WIDGET_IPS['tempo']}:8099") + "/api/status"
CFG_FILE = os.environ.get("INFRADASH_TEMPO_FILE", os.path.expanduser("~/.config/infradash/tempo.json"))
TIMEOUT = 95                 # tempo-pi teste chaque appareil avant de répondre (jusqu'à 90 s quand ils sont éteints)
MAX_BODY = 200_000
FRESH_S = 900                # relevé plus vieux : on ne conclut plus rien
OFF_FROM, OFF_TO = "05:30", "06:00"   # extinction en cours : tempo-pi ne note une machine qu'une fois éteinte
ON_AT, ON_LATE = "22:00", "22:45"     # rallumage prévu ; au-delà de ON_LATE, une machine toujours muette est en retard
ON_GRACE_S = 900             # après « rallumage terminé » : délai laissé à la machine pour répondre
RETOUR_S = 900               # après le retour d'une machine : délai avant de croire de nouveau ce qui dépend d'elle
ARRAY_S = 120                # array arrêté depuis moins longtemps : démarrage ou arrêt en cours, on n'en parle pas
HOTES = ("nas", "clawhost")  # mêmes noms dans tempo-pi (devices.d/<nom>.conf) et dans InfraDash
VIA_NAS = re.compile(r"^(npm-|homepage-|home-assistant$|ip-change:|clawhost-ip$)")   # clés des constats relevés à travers le NAS
_NOM = re.compile(r"^[a-z0-9-]{1,40}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COULEURS = ("bleu", "blanc", "rouge")

_LOCK = threading.Lock()
_S = {"st": None, "t": 0, "on_vu": None, "muet": {}, "array": None}   # état du module, toujours sous _LOCK


# --- fonctions pures ---
def parse(body):
    """Réponse de /api/status → {date, couleur, demain, annule, eteints, rallume, pilotes}, ou None si elle est inexploitable."""
    if not isinstance(body, dict):
        return None
    today, tom, cycle = body.get("today"), body.get("tomorrow"), body.get("cycle")
    if not isinstance(today, dict) or not isinstance(cycle, dict) or not isinstance(cycle.get("off"), list):
        return None
    if not _DATE.match(str(today.get("date") or "")):
        return None
    coul = lambda d: d.get("color") if isinstance(d, dict) and d.get("color") in COULEURS else "inconnu"  # noqa: E731
    devs = body.get("devices") if isinstance(body.get("devices"), list) else []
    noms = lambda xs: [x for x in xs if isinstance(x, str) and _NOM.match(x)]  # noqa: E731
    return {"date": today["date"], "couleur": coul(today), "demain": coul(tom), "annule": today.get("skipped") is True,
            "eteints": noms(cycle["off"]), "rallume": cycle.get("on_done") is True,
            "pilotes": noms([d.get("name") for d in devs if isinstance(d, dict) and d.get("enabled") is True and d.get("off_method") != "none"])}


def juger(nom, st, age, now, on_vu=None):
    """Verdict sur une machine muette : (état, phrase). st = parse(), age = âge du relevé en secondes, on_vu = instant où le
    rallumage a été vu terminé."""
    dt = datetime.fromtimestamp(now, TZ)
    hm = dt.strftime("%H:%M")
    if not st or age > FRESH_S or st["date"] != dt.strftime("%Y-%m-%d"):
        return "a_confirmer", "Cause à confirmer : état de tempo-pi non lu, impossible de savoir si l'arrêt était prévu."
    rouge = st["couleur"] == "rouge"
    pourquoi = "Jour rouge Tempo" if rouge else "Éteint par tempo-pi"
    if nom in st["eteints"]:
        if st["rallume"]:
            if now - (on_vu or now) < ON_GRACE_S:
                return "prevu", f"{pourquoi} : rallumage en cours."
            return "retard", "Éteint par tempo-pi, mais pas revenu après le rallumage."
        if hm >= ON_LATE:
            return "retard", f"Éteint par tempo-pi, rallumage prévu à {ON_AT} mais toujours muet."
        return "prevu", f"{pourquoi} : arrêt prévu, " + (f"rallumage à {ON_AT}." if hm < ON_AT else "rallumage en cours.")
    if rouge and not st["annule"] and nom in st["pilotes"] and OFF_FROM <= hm < OFF_TO:
        return "prevu", "Jour rouge Tempo : extinction en cours."
    if rouge and st["annule"]:
        return "imprevu", "Jour rouge, mais l'extinction était annulée : cet arrêt n'est pas prévu."
    return "imprevu", f"Arrêt non prévu : tempo-pi ne l'a pas éteint (jour {st['couleur']})." if st["couleur"] != "inconnu" \
        else "Arrêt non prévu : tempo-pi ne l'a pas éteint."


# --- lecture de tempo-pi ---
class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # le mot de passe ne doit jamais suivre une redirection
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SansRedirection())


def _entetes():
    """En-têtes de la requête ; le mot de passe n'est ajouté que si le fichier de réglage existe."""
    h = {"User-Agent": "infradash"}
    try:
        with open(CFG_FILE) as f:
            d = json.load(f)
    except FileNotFoundError:
        return h
    if not isinstance(d, dict) or not isinstance(d.get("user"), str) or not isinstance(d.get("password"), str):
        raise ValueError("tempo.json incomplet : « user » et « password » sont requis")
    h["Authorization"] = "Basic " + base64.b64encode(f"{d['user']}:{d['password']}".encode()).decode()
    return h


def _lire():
    """(relevé, erreur). Le texte d'une exception n'est jamais repris : il pourrait contenir une adresse."""
    try:
        h = _entetes()
    except (OSError, ValueError) as e:
        return None, str(e) if type(e) is ValueError else "tempo.json illisible"
    try:
        with _OPENER.open(urllib.request.Request(URL, headers=h), timeout=TIMEOUT) as r:
            st = parse(json.loads(r.read(MAX_BODY)))
    except urllib.error.HTTPError as e:
        return None, "mot de passe de tempo-pi requis ou refusé (~/.config/infradash/tempo.json)" if e.code == 401 else f"tempo-pi : HTTP {e.code}"
    except Exception as e:  # noqa — tempo-pi éteint, réponse illisible…
        return None, f"tempo-pi ne répond pas ({type(e).__name__})"
    return (st, None) if st else (None, "réponse de tempo-pi illisible")


def run():
    """Un relevé de tempo-pi. En échec, le précédent est gardé : FRESH_S le périme."""
    st, err = _lire()
    now = time.time()
    with _LOCK:
        if st:
            if not st["rallume"]:
                _S["on_vu"] = None
            elif _S["on_vu"] is None or (_S["st"] or {}).get("date") != st["date"]:
                _S["on_vu"] = now
            _S["st"], _S["t"] = st, now
        cur, t = _S["st"], _S["t"]
    STATE.set("slow", "tempo", {"ok": err is None, "error": err, "t": t or None, **(cur or {})})
    publier()


# --- croisement avec les machines ---
def verdict(hote, now=None):
    """(état, phrase) pour une machine muette. À n'appeler que si elle est muette."""
    now = now or time.time()
    with _LOCK:
        st, t, on_vu = _S["st"], _S["t"], _S["on_vu"]
    return juger(hote, st, now - t, now, on_vu)


def prevu(hote, now=None):
    return verdict(hote, now)[0] == "prevu"


def muet(hote):
    lv = STATE.get("live", hote) or {}
    return lv.get("up") is False if hote == "clawhost" else bool(lv.get("down"))


def array_arrete(now=None):
    """Vrai si le NAS répond mais que son array est arrêté depuis plus de ARRAY_S : la passphrase est sans doute attendue."""
    now = now or time.time()
    arr = (STATE.get("live", "nas") or {}).get("array") or {}
    with _LOCK:
        if arr.get("fsState") != "Stopped":
            _S["array"] = None
            return False
        _S["array"] = _S["array"] or now
        return now - _S["array"] >= ARRAY_S


def indisponible(hote, now=None):
    """Vrai si les constats qui dépendent de cette machine ne valent rien : muette, array arrêté, ou revenue depuis peu."""
    now = now or time.time()
    lv = STATE.get("live", hote) or {}
    off = muet(hote) or (hote == "nas" and (lv.get("array") or {}).get("fsState") in ("Stopped", "Starting", "Stopping"))
    with _LOCK:
        if off:
            _S["muet"][hote] = now
        return now - _S["muet"].get(hote, 0) < RETOUR_S


def publier():
    """Verdicts des machines muettes, pour l'interface (derived.tempo)."""
    hosts = {}
    for h in HOTES:
        if muet(h):
            etat, txt = verdict(h)
            hosts[h] = {"etat": etat, "txt": txt}
    sl = STATE.get("slow", "tempo") or {}
    STATE.set("derived", "tempo", {"hosts": hosts, "couleur": sl.get("couleur"), "demain": sl.get("demain"), "annule": sl.get("annule"),
                                   "ok": sl.get("ok"), "error": sl.get("error"), "suspendus": [h for h in HOTES if indisponible(h)]})
