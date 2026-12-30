"""Résumé pour le widget iPhone (GET /api/widget) : machines, problèmes, failles urgentes, appareils inconnus, dernier téléchargement.

Lecture seule : tout vient de l'état déjà collecté (STATE), aucune machine n'est interrogée ici. Réponse courte et immédiate, car
iOS abandonne au bout de quelques secondes. Les règles ne sont pas réécrites : pannes et failles viennent du centre d'alertes
(alerts.py), une alerte acquittée dans InfraDash disparaît donc aussi du widget.
Le widget lit cette route en HTTPS par « tailscale serve » (voir README, « Widget iPhone »).
"""
import re
import time

from . import night
from .config import WIDGET_IPS, is_retired
from .state import STATE

LABELS = {"nas": "NAS", "clawhost": "clawhost", "homelab": "homelab", "tempo": "tempo-pi", "ha": "Home Assistant", "pc": "PC"}
ORDER = ("nas", "clawhost", "homelab", "tempo", "ha", "pc")
LAN_STALE_S = 900             # inventaire réseau plus vieux : on ne conclut rien
NEW_KEEP_S = 24 * 3600        # un inconnu reparti reste affiché 24 h après son dernier passage
MAX_PROBLEMS = 5
_CONTAINER = re.compile(r"^container:(.+):(unhealthy|restarting|exited)$")
_PKG = (("Paquets Debian", "Paquets Debian"), ("Unraid OS", "Unraid OS"), ("Docker Engine", "Docker"))   # libellés longs de vulns.py -> une ligne de widget
_STATE_FR = {"unhealthy": "en mauvais état", "restarting": "redémarre en boucle", "exited": "arrêté"}


def nice(name):
    """Nom lisible d'un conteneur : « binhex-jellyfin-1 » -> « Jellyfin »."""
    name = str(name or "")
    short = next((s for p, s in _PKG if name.startswith(p)), None)
    if short:
        return short
    n = re.sub(r"[-_](?:web)?server$", "", re.sub(r"-\d+$", "", re.sub(r"^binhex-", "", name)))[:24]
    return n[:1].upper() + n[1:]


def _short(a):
    """Titre court d'une alerte : « 3 domaine(s) public(s) en erreur » -> « 3 domaines publics en erreur »."""
    m = _CONTAINER.match(str(a.get("key") or ""))
    if m:
        return f"{nice(m.group(1))} {_STATE_FR[m.group(2)]}"
    t = re.sub(r" \((?:SSH|AdGuard)\)", "", str(a.get("title") or "Alerte"))
    n = re.match(r"\d+", t)
    return re.sub(r"\(s\)", "s" if n and int(n.group()) > 1 else "", t)[:120]


def device(d):
    """Nom court d'un appareil, ou None s'il n'en a pas d'utile (identifiant technique) : le widget affiche alors son adresse IP."""
    n = re.sub(r"\s*\([0-9A-Fa-f:]{17}\)$", "", str(d.get("name") or ""))                 # « Fabricant (60:32:…) »
    n = re.sub(r"\.(?:home|lan|local)$", "", n)
    n = re.sub(r"[\s,]+(?:Co\.?|Ltd\.?|Inc\.?|GmbH|Corp\.?|Limited)\b.*$", "", n, flags=re.I).strip()
    if not n or "inconnu" in n.lower() or re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-", n, re.I) or re.match(r"^(?:[0-9a-f]{2}[:-]){5}", n, re.I):
        return None
    return n if len(n) <= 28 else n[:27].rstrip() + "…"


def machines(live, devices, lan_ok):
    """live = night.live()["machines"], devices = inventaire réseau. État : ok, down (anormal), off (normal), unknown."""
    st = {m["id"]: ("ok" if m["ok"] else "off" if m.get("prevu") else "down") if m.get("known") else "unknown" for m in live}
    up = {d.get("ip") for d in devices if d.get("alive")}
    for mid, ip in WIDGET_IPS.items():
        st[mid] = "unknown" if not lan_ok else "ok" if ip in up else "off" if mid == "pc" else "down"   # un PC éteint n'est pas une panne
    return [{"id": i, "label": LABELS[i], "state": st.get(i, "unknown")} for i in ORDER]


def problems(alerts):
    """Alertes critiques non acquittées, hors failles et réseau local (elles ont leur propre ligne). Les plus récentes d'abord."""
    if not isinstance(alerts, dict):
        return None
    act = [a for a in alerts.get("active") or [] if not a.get("acked") and not str(a.get("key", "")).startswith(("vuln:", "netscan:"))]
    crit = sorted((a for a in act if a.get("level") == "crit"), key=lambda a: -(a.get("first_seen") or 0))
    return {"crit": len(crit), "warn": len(act) - len(crit),
            "items": [{"title": _short(a), "host": a.get("host"), "since": a.get("first_seen")} for a in crit[:MAX_PROBLEMS]]}


def vulns(alerts, scan):
    """Failles urgentes : mêmes critères que le centre d'alertes (critique, exploitée selon la CISA, ou haute et exposée à Internet)."""
    if not isinstance(alerts, dict) or not isinstance(scan, dict) or not isinstance(scan.get("actions"), list):
        return None
    urgent = {a["key"][5:] for a in alerts.get("active") or []
              if str(a.get("key", "")).startswith("vuln:") and a.get("level") == "crit" and not a.get("acked")}
    acts = sorted((a for a in scan["actions"] if str(a.get("id")) in urgent), key=lambda a: (not a.get("kev"), -(a.get("max_score") or 0)))
    return {"urgent": len(acts), "kev": sum(1 for a in acts if a.get("kev")), "t": scan.get("generated_at"),
            "items": [{"name": nice(a.get("component")), "host": a.get("host"), "kev": bool(a.get("kev")),
                       "internet": a.get("exposure") == "internet"} for a in acts[:MAX_PROBLEMS]]}


def lan(devices, lan_ok, now):
    """Appareils en ligne, et nouveaux jamais classés dans InfraDash (registre lan.py), présents ou vus depuis moins de 24 h."""
    if not lan_ok:
        return None
    new = sorted((d for d in devices if d.get("is_new") and not d.get("trusted")
                  and (d.get("alive") or now - (d.get("last_seen") or 0) < NEW_KEEP_S)), key=lambda d: (not d.get("alive"), -(d.get("first_seen") or 0)))   # présents d'abord
    return {"online": sum(1 for d in devices if d.get("alive")), "unknown": len(new),
            "items": [{"name": device(d) or "Appareil inconnu", "ip": d.get("ip"), "since": d.get("first_seen"),
                       "online": bool(d.get("alive"))} for d in new[:MAX_PROBLEMS]]}


def build(now=None):
    now = now or time.time()
    inv = STATE.get("slow", "lan_inventory") or {}
    devices = [d for d in inv.get("devices") or [] if isinstance(d, dict)]
    lan_ok = bool(devices) and now - (inv.get("t") or 0) < LAN_STALE_S
    alerts = STATE.get("derived", "alerts")
    cont = [c for k in ("nas_containers", "homelab_containers") for c in STATE.get("live", k) or [] if not is_retired(c.get("name"))]
    media = STATE.get("slow", "media") or {}
    return {"v": 1, "t": round(now), "machines": machines(night.live()["machines"], devices, lan_ok), "problems": problems(alerts),
            "containers": sum(1 for c in cont if c.get("state") == "running"), "vulns": vulns(alerts, STATE.get("slow", "vulns")),
            "lan": lan(devices, lan_ok, now), "download": media.get("last"), "download_ready": bool(media.get("configured"))}
