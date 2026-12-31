#!/usr/bin/env python3
"""Tests du tri des CVE déjà corrigées par la distribution (infradash/retroport.py et netscan._digest).
Fiches OSV écrites à la main, aucune machine ni aucun service contacté ; MAC fictives, adresses de documentation (192.0.2.x).

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-retroport.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import netscan, retroport as R  # noqa: E402

R.CACHE.save = lambda *a, **k: None   # aucune écriture dans data/
NB = [0]


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


BAN = "SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13.20"
ECO = "Ubuntu:24.04:LTS"


def fiche(*evs, eco=ECO):
    return {"aff": [[eco, [[list(e) for e in evs]]]]}


FICHES = {
    "UBUNTU-CVE-2024-0001": fiche(("introduced", "0"), ("fixed", "1:9.6p1-3ubuntu13.3")),
    "UBUNTU-CVE-2024-0002": fiche(("introduced", "0"), ("fixed", "1:9.6p1-3ubuntu13.20")),
    "UBUNTU-CVE-2024-0003": fiche(("introduced", "0"), ("fixed", "1:9.6p1-3ubuntu13.21")),
    "UBUNTU-CVE-2024-0004": fiche(("introduced", "0")),
    "UBUNTU-CVE-2024-0005": fiche(("introduced", "0"), eco="Ubuntu:22.04:LTS"),
}
pk = R.paquet(BAN)
check("bannière Ubuntu 24.04", pk and pk["version"] == "1:9.6p1-3ubuntu13.20" and pk["eco"] == ECO)
d = R.paquet("SSH-2.0-OpenSSH_10.0p2 Debian-7+deb13u4")
check("bannière Debian 13", d and d["version"] == "1:10.0p2-7+deb13u4" and d["eco"] == "Debian:13" and d["prefixe"] == "DEBIAN-")
check("sans distribution : inconnu", R.paquet("SSH-2.0-OpenSSH_10.6") is None and R.paquet(None) is None and R.paquet("") is None)
check("version de distribution non répertoriée : inconnu", R.paquet("SSH-2.0-OpenSSH_9.9p1 Ubuntu-3ubuntu3") is None)


def v(n, p=pk):
    return R.verdict(FICHES.get(f"UBUNTU-CVE-2024-{n}"), p)


check("corrigée dans une révision antérieure", v("0001") == "corrigee")
check("corrigée dans cette révision exacte", v("0002") == "corrigee")
check("corrigée seulement dans la révision suivante", v("0003") == "ouverte")
check("aucun correctif", v("0004") == "ouverte")
check("version non citée par la distribution", v("0005") == "non_concernee")
check("fiche absente", v("9999") == "inconnue")
check("fiche sans paquet openssh : pas une preuve", R.verdict({"aff": []}, pk) == "inconnue")
check("version citée sans plage : pas une preuve", R.verdict({"aff": [[ECO, []]]}, pk) == "inconnue")
vieux = R.paquet("SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13.2")
check("même version amont, paquet pas à jour", v("0001", vieux) == "ouverte")
check("réduction d'une fiche OSV", R.verdict(R.reduire({"affected": [
    {"package": {"name": "openssh", "ecosystem": ECO}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "1:9.6p1-3ubuntu13.3"}]}]},
    {"package": {"name": "openssh-ssh1", "ecosystem": ECO}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}]}]}), pk) == "corrigee")

# ---------------------------------------------------------------- de bout en bout, par netscan._digest
MAC = "02:00:00:00:00:01"


def digest(cves, banner, version="9.6", fiches=FICHES):
    lan = [{"mac": MAC, "ns_ip": "192.0.2.10", "ip": "192.0.2.10", "name": "vm", "infra": None, "alive": True}]
    fnd = [{"ip": "192.0.2.10", "cve": {"cveId": f"CVE-2024-{n}", "product": "openssh", "version": version, "cvssScore": s}} for n, s in cves]
    netscan._ssh_banners = lambda: {MAC: banner}
    return netscan._digest(fnd, lan, [], {}, {}, trier=lambda g, s, b: R.trier(g, s, b, fiches.get))


r = digest([("0001", 8.1), ("0002", 7.0), ("0005", 7.0)], BAN)
check("tout est corrigé ou non concerné : plus d'alerte", r["active"] == [] and r["dropped"][0]["n"] == 3)
check("raison lisible", r["dropped"][0]["why"] == "paquet 1:9.6p1-3ubuntu13.20 : 2 corrigées par Ubuntu 24.04, 1 non concernée selon Ubuntu 24.04")
r = digest([("0001", 9.8), ("0003", 5.0), ("9999", 4.0)], BAN)
a = r["active"][0]
check("les CVE ouvertes ou inconnues restent", a["cves"] == ["CVE-2024-9999", "CVE-2024-0003"])
check("CVSS max recalculé sur ce qui reste", a["max_cvss"] == 5.0 and r["dropped"][0]["max_cvss"] == 9.8)
check("totaux conservés", r["n_cve"] == 3 and r["n_cve_dropped"] == 1)
check("OSV injoignable : rien n'est écarté", digest([("0001", 8.1)], BAN, fiches={})["active"][0]["n"] == 1)
check("pas de bannière : inchangé", digest([("0001", 8.1)], None)["active"][0]["why"] is None)
check("bannière d'une autre version que le constat : inchangé", digest([("0001", 8.1)], BAN, version="9.2")["active"][0]["why"] is None)
print(f"{NB[0]} contrôles passés.")
