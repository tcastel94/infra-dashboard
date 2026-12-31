"""Correctifs rétroportés : une version amont (« OpenSSH 9.6 ») ne dit pas si la distribution a déjà corrigé une CVE.

NetScan cherche les CVE d'après la seule version amont. Debian et Ubuntu gardent cette version et y ajoutent les correctifs :
c'est la révision du paquet qui compte. La bannière SSH la donne (« OpenSSH_9.6p1 Ubuntu-3ubuntu13.20 ») ; on la compare,
CVE par CVE, à la fiche OSV de la distribution (api.osv.dev, GET seulement ; seul l'identifiant de la CVE est envoyé).

Verdicts : "corrigee" (révision >= celle du correctif), "non_concernee" (la distribution a une fiche, mais n'y cite pas cette
version), "ouverte" (aucun correctif, ou révision trop ancienne), "inconnue" (fiche illisible). Seuls les deux premiers
écartent une CVE : dans le doute, elle reste affichée.
"""
import os
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .vulns import DATA_DIR, DAY, _Cache, _http, _range_affects, deb_cmp

CACHE = _Cache(os.path.join(DATA_DIR, "netscan-osv.json"))
TTL = DAY                 # une fiche peut changer : relue chaque jour
STALE_MAX = 7 * DAY       # OSV injoignable : dernière fiche connue acceptée jusqu'à cet âge
RETRY_S = 900             # après un échec, pas de nouvel essai avant 15 min
TIMEOUT = 8
_FAILS = {}

_BANNER = re.compile(r"^SSH-2\.0-OpenSSH_(\d+\.\d+)(p\d+)\s+(Ubuntu|Debian)-(\S+)$")
_UBUNTU = {"8.9p1": "22.04:LTS", "9.6p1": "24.04:LTS", "10.2p1": "26.04:LTS"}   # version amont livrée par chaque version LTS
_DEBIAN = {"8.4p1": "11", "9.2p1": "12", "10.0p2": "13", "10.0p1": "13"}


def paquet(banner):
    """Bannière SSH -> {amont, version, eco, prefixe, distro}, ou None si la distribution ou sa version n'est pas certaine."""
    m = _BANNER.match((banner or "").strip())
    if not m:
        return None
    amont, p, distro, rev = m.groups()
    rel = (_UBUNTU if distro == "Ubuntu" else _DEBIAN).get(amont + p)
    if not rel:
        return None
    return {"amont": amont, "version": f"1:{amont}{p}-{rev}", "eco": f"{distro}:{rel}", "prefixe": distro.upper() + "-",
            "distro": f"{distro} {rel.split(':')[0]}"}


def verdict(rec, pk):
    """Verdict d'une fiche OSV réduite ({"aff": [[écosystème, [plages]]]}) pour ce paquet. Fonction pure."""
    if not isinstance(rec, dict) or not rec.get("aff"):
        return "inconnue"
    ranges = [r for eco, rs in rec["aff"] if eco == pk["eco"] for r in rs]
    if not any(eco == pk["eco"] for eco, _ in rec["aff"]):
        return "non_concernee"
    if not ranges:
        return "inconnue"
    return "ouverte" if any(_range_affects(r, pk["version"], deb_cmp) for r in ranges) else "corrigee"


def reduire(rec, paquet_src="openssh"):
    """Fiche OSV -> seulement les plages du paquet source, par version de distribution."""
    aff = []
    for a in rec.get("affected") or []:
        p = a.get("package") or {}
        if p.get("name") == paquet_src:
            aff.append([p.get("ecosystem"), [[[k, v] for ev in r.get("events") or [] for k, v in ev.items()]
                                             for r in a.get("ranges") or [] if r.get("type") == "ECOSYSTEM"]])
    return {"aff": aff}


def _fiche(oid):
    rec, fresh = CACHE.get(oid, TTL)
    if fresh:
        return rec
    if time.time() - _FAILS.get(oid, 0) >= RETRY_S:
        try:
            rec = reduire(_http(f"https://api.osv.dev/v1/vulns/{urllib.parse.quote(oid)}", timeout=TIMEOUT))
            CACHE.put(oid, rec)
            _FAILS.pop(oid, None)
            return rec
        except Exception:  # noqa — OSV injoignable ou réponse inattendue : dernière fiche connue, sinon « inconnue »
            _FAILS[oid] = time.time()
    old, ok = CACHE.get(oid, STALE_MAX)
    return old if ok else None


def verdicts(cves, pk, fiche=_fiche):
    """{CVE: verdict} pour un paquet identifié."""
    cves = sorted(set(cves))
    with ThreadPoolExecutor(max_workers=8) as ex:
        out = dict(zip(cves, ex.map(lambda c: verdict(fiche(pk["prefixe"] + c), pk), cves)))
    CACHE.save()
    return out


def _s(n, un, plusieurs):
    return f"{n} {un if n == 1 else plusieurs}"


def trier(g, scores, banner, fiche=_fiche):
    """Sépare un groupe de CVE NetScan en (reste ou None, écarté ou None). Sans preuve, le groupe ressort inchangé."""
    pk = paquet(banner) if g.get("product") == "openssh" else None
    if not pk or pk["amont"] != g.get("version"):   # bannière et constat NetScan ne parlent pas de la même version
        return g, None
    v = verdicts(g["cves"], pk, fiche)
    par = {k: [c for c in g["cves"] if v[c] == k] for k in ("corrigee", "non_concernee", "ouverte", "inconnue")}
    hors, reste = [c for c in g["cves"] if v[c] in ("corrigee", "non_concernee")], [c for c in g["cves"] if v[c] in ("ouverte", "inconnue")]

    def sous(cves, why):
        return dict(g, cves=cves, n=len(cves), max_cvss=max(scores.get(c, 0) for c in cves), package=pk["version"], why=why)
    ecarte = actif = None
    if hors:
        t = [_s(len(par["corrigee"]), "corrigée", "corrigées") + f" par {pk['distro']}"] if par["corrigee"] else []
        t += [_s(len(par["non_concernee"]), "non concernée", "non concernées") + f" selon {pk['distro']}"] if par["non_concernee"] else []
        ecarte = sous(hors, f"paquet {pk['version']} : " + ", ".join(t))
    if reste:
        t = [_s(len(par["ouverte"]), "non corrigée", "non corrigées") + " dans cette révision"] if par["ouverte"] else []
        t += [_s(len(par["inconnue"]), "à confirmer", "à confirmer") + " (fiche OSV indisponible)"] if par["inconnue"] else []
        actif = sous(reste, f"paquet {pk['distro']} {pk['version']} : " + ", ".join(t) + " ; appliquer les mises à jour de la distribution")
    return actif, ecarte
