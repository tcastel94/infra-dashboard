"""Dernier téléchargement terminé : historique de Sonarr (séries) et Radarr (films), en lecture seule.

Réglage : fichier JSON créé par l'utilisateur, mode 600 (aucune valeur par défaut) :
  ~/.config/infradash/arr.json
  {"sonarr": {"url": "http://192.168.2.3:8989", "key": "…"}, "radarr": {"url": "http://192.168.2.3:7878", "key": "…"}}
Une seule des deux applis suffit. La clé part uniquement dans l'en-tête X-Api-Key, vers l'adresse du fichier : jamais dans une
adresse, dans l'état publié ni dans le journal. Uniquement des GET sur /api/v3/history, événement 3 (DownloadFolderImported :
fichier téléchargé ET rangé dans la bibliothèque).
Si une appli ne répond pas, son dernier résultat connu est gardé : un redémarrage de Sonarr n'efface pas l'information.
Intégration : loop("media", 300, media.run) ; état publié dans STATE slow.media.
"""
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

from .state import STATE

CFG_FILE = os.environ.get("INFRADASH_ARR_FILE", os.path.expanduser("~/.config/infradash/arr.json"))
TIMEOUT = 8
APPS = {"sonarr": "includeSeries=true&includeEpisode=true", "radarr": "includeMovie=true"}
QUERY = "/api/v3/history?page=1&pageSize=1&sortKey=date&sortDirection=descending&eventType=3&"
MAX_BODY = 2_000_000
_last = {}   # appli -> dernier élément lu


def _cfg():
    """(réglages valides, erreur). Fichier absent : ({}, None), la fonction est simplement éteinte."""
    try:
        with open(CFG_FILE) as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError) as e:
        return {}, f"arr.json illisible ({type(e).__name__})"
    out = {}
    for app in APPS:
        c = d.get(app) if isinstance(d, dict) else None
        if isinstance(c, dict) and str(c.get("url") or "").startswith(("http://", "https://")) and c.get("key"):
            out[app] = {"url": str(c["url"]).rstrip("/"), "key": str(c["key"])}
    return out, None if out else "arr.json incomplet : « url » et « key » sont requis pour sonarr ou radarr"


def _ts(s):
    """Date ISO (UTC) -> horodatage ; None si illisible."""
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


def parse(app, body):
    """Réponse de /api/v3/history -> {"title", "detail", "kind", "t"} ou None. Fonction pure."""
    recs = body.get("records") if isinstance(body, dict) else None
    r = recs[0] if isinstance(recs, list) and recs and isinstance(recs[0], dict) else None
    t = _ts(r.get("date")) if r else None
    if t is None:
        return None
    if app == "radarr":
        m = r.get("movie") or {}
        title, detail = m.get("title"), str(m.get("year") or "")
    else:
        ep = r.get("episode") or {}
        title = (r.get("series") or {}).get("title")
        s, e = ep.get("seasonNumber"), ep.get("episodeNumber")
        detail = f"S{s:02d}E{e:02d}" if isinstance(s, int) and isinstance(e, int) else ""
    title = title or r.get("sourceTitle")
    if not title:
        return None
    return {"title": str(title)[:120], "detail": detail, "kind": "film" if app == "radarr" else "serie", "t": t}


def _get(app, c):
    req = urllib.request.Request(c["url"] + QUERY + APPS[app], headers={"X-Api-Key": c["key"], "User-Agent": "infradash"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read(MAX_BODY))


def run():
    cfg, err = _cfg()
    errors = {}
    for app in list(_last):
        if app not in cfg:
            del _last[app]
    for app, c in cfg.items():
        try:
            item = parse(app, _get(app, c))
        except Exception as e:  # noqa — type seul : le texte d'une exception peut contenir une adresse
            code = getattr(e, "code", None)
            errors[app] = "clé API refusée" if code == 401 else f"HTTP {code}" if code else type(e).__name__
            continue
        if item:
            _last[app] = item
    STATE.set("slow", "media", {"t": time.time(), "configured": bool(cfg), "error": err, "errors": errors,
                                "last": max(_last.values(), key=lambda x: x["t"], default=None)})
