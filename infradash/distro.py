"""Tri des CVE OpenSSH signalées par NetScan : la distribution a-t-elle déjà corrigé la faille ? Lecture seule.

NetScan compare le numéro amont (« 10.2 ») à la base NVD. Or Ubuntu et Debian corrigent les failles SANS changer ce numéro :
seule la révision du paquet bouge (« 2ubuntu3.8 »). La bannière SSH publie cette révision ; on la compare à la version
corrigée que la distribution déclare dans OSV.dev, CVE par CVE.

Règle de prudence : une CVE n'est écartée que si la distribution annonce un correctif et que la révision installée est au
moins aussi récente. Bannière illisible, OSV muet, version inconnue : la CVE reste affichée.
"""
import re
import socket
import time
import urllib.error
import urllib.parse

from .vulns import _http, deb_cmp

BANNER_TTL = 3600           # révision relue toutes les heures (une mise à jour doit se voir vite)
OSV_TTL = 12 * 3600
RETRY = 600                 # après un échec d'OSV.dev, pas de nouvel essai avant 10 min

# Ubuntu ne met pas sa version dans la bannière : elle se déduit de la version amont d'OpenSSH livrée par chaque LTS.
_UBUNTU = {"8.9p1": "Ubuntu:22.04:LTS", "9.6p1": "Ubuntu:24.04:LTS", "10.2p1": "Ubuntu:26.04:LTS"}
# Le paquet 10.0p1 de Debian 13 s'annonce « 10.0p2 » : sans cette correction, toute révision paraîtrait plus récente que le correctif.
_AMONT = {("Debian", "10.0p2"): "10.0p1"}
# CVE que l'éditeur ne reconnaît pas comme une faille d'OpenSSH : aucun correctif n'existera.
_CONTESTEES = {"CVE-2023-51767": "contestée par OpenSSH (attaque matérielle « Rowhammer », jamais démontrée en conditions réelles)"}

_banners, _osv = {}, {}
_S = {"retry_after": 0}


def parse_banner(banner):
    """'SSH-2.0-OpenSSH_10.2p1 Ubuntu-2ubuntu3.8' -> (écosystème OSV, version du paquet, nom affiché), sinon None."""
    m = re.match(r"SSH-2\.0-OpenSSH_(\d[\w.]*) (Ubuntu|Debian)-([\w.+~]+)\s*$", banner or "")
    if not m:
        return None
    amont, distro, rev = m.groups()
    amont = _AMONT.get((distro, amont), amont)
    if distro == "Ubuntu":
        eco = _UBUNTU.get(amont)
    else:
        d = re.search(r"\+deb(\d+)u\d+$", rev)
        eco = f"Debian:{d.group(1)}" if d else None
    return (eco, f"1:{amont}-{rev}", distro) if eco else None


def _read_banner(ip):
    b, t = _banners.get(ip, (None, 0))
    if time.time() - t < BANNER_TTL:
        return b
    try:
        with socket.create_connection((ip, 22), timeout=3) as s:
            s.settimeout(3)
            b = s.recv(200).decode(errors="ignore").split("\n")[0].strip()
    except OSError:
        b = None
    _banners[ip] = (b, time.time())
    return b


def fixed_in(rec, eco):
    """Version corrigée déclarée ; "" si la distribution est touchée sans correctif ; None si elle ne dit rien."""
    out = None
    for a in (rec or {}).get("affected") or []:
        p = a.get("package") or {}
        if p.get("name") != "openssh" or p.get("ecosystem") != eco:
            continue
        out = out or ""
        for r in a.get("ranges") or []:
            for e in r.get("events") or []:
                if r.get("type") == "ECOSYSTEM" and e.get("fixed"):
                    out = e["fixed"] if not out or deb_cmp(e["fixed"], out) > 0 else out
    return out


def _osv_record(eco, cve):
    k = eco.split(":")[0].upper() + "-" + cve
    d, t = _osv.get(k, (None, 0))
    if time.time() - t < OSV_TTL:
        return d
    if time.time() < _S["retry_after"]:
        return None
    try:
        d = _http("https://api.osv.dev/v1/vulns/" + urllib.parse.quote(k), timeout=8)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            _S["retry_after"] = time.time() + RETRY
            return None
        d = {}                      # 404 : CVE inconnue de cette distribution
    except (OSError, ValueError):
        _S["retry_after"] = time.time() + RETRY
        return None
    _osv[k] = (d, time.time())
    return d


def triage(banner, cves, record=_osv_record):
    """{'version', 'distro', 'fixed', 'contested', 'open', 'unknown'} : listes de CVE ; None si la bannière ne dit pas la révision."""
    p = parse_banner(banner)
    if not p:
        return None
    eco, ver, distro = p
    out = {"version": ver, "distro": distro, "fixed": [], "contested": [], "open": [], "unknown": []}
    for c in cves:
        if c in _CONTESTEES:
            out["contested"].append(c)
            continue
        f = fixed_in(record(eco, c), eco)
        out["unknown" if f is None else "fixed" if f and deb_cmp(ver, f) >= 0 else "open"].append(c)
    return out


def split_group(g, read=_read_banner, record=_osv_record):
    """Groupe NetScan OpenSSH -> (groupe restant ou None, [groupes écartés avec la raison])."""
    if g.get("product") != "openssh" or not g.get("ip"):
        return g, []
    t = triage(read(g["ip"]), g["cves"], record)
    if not t:
        return g, []

    def part(cves, why):
        s = {c: g["scores"].get(c, 0) for c in cves}
        return dict(g, cves=cves, n=len(cves), scores=s, max_cvss=max(s.values()), why=why)
    dropped = []
    if t["fixed"]:
        dropped.append(part(t["fixed"], f"déjà corrigées par {t['distro']} dans le paquet installé ({t['version']})"))
    if t["contested"]:
        dropped.append(part(t["contested"], " ; ".join(_CONTESTEES[c] for c in t["contested"])))
    rest = [c for c in g["cves"] if c in t["open"] or c in t["unknown"]]
    if not rest:
        return None, dropped
    why = []
    if t["open"]:
        why.append(f"{len(t['open'])} sans correctif {t['distro']} dans le paquet installé ({t['version']})")
    if t["unknown"]:
        why.append(f"{len(t['unknown'])} à confirmer (pas de réponse exploitable d'OSV.dev)")
    return part(rest, " ; ".join(why)), dropped
